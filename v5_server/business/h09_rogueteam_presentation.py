"""Bind RogueTeam actions to a current scene frame that was actually drained.

The transport owner must call :func:`record_presented` only after its
``response_sent`` path confirms a successful drain.  This module validates the
frame against the current committed bounded DTO; it does not observe sockets,
acknowledgements, clocks, SQL, RNG, or request history itself.
"""
from v5_server.network.framing import ClientFrame, ServerFrame

from . import h09_rogueteam as engine
from . import h09_rogueteam_active as active_rules
from . import h09_rogueteam_projector as mode
from . import h09_rogueteam_run_state as run_state


RUN_MUTATION_ACTIONS = frozenset((
    'start', 'settle', 'retire_legacy', 'node', 'event', 'claim', 'recruit',
    'shop_buy', 'shop_refresh', 'reroll', 'floor', 'plot', 'battle_enter',
    'battle_result', 'event_discard', 'discard',
))
READ_ONLY_ACTIONS = frozenset(('query', 'technology', 'point_claim', 'last_score'))
PRESENTATION_COMMANDS = frozenset((88001, 88003, 88015, 88023, 88027, 88217, 88219, 88307))

_MAX_SERVER_INDEX = 0xffff
_MISSING = object()


def state_key(state):
    """Return an immutable bounded identity for the current V2 display owner.

    Battle lease details, HP, and other reducer-local data are intentionally
    excluded.  Pending revision and kind bind a reusable slot to its exact head.
    """
    if (type(state) is not dict or type(state.get('version')) is not int
            or state['version'] != 2):
        raise ValueError('rogueteam-presentation-state-not-v2')
    try:
        run_state.validate_state(state)
    except ValueError:
        raise
    except (TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
        raise ValueError('rogueteam-presentation-state-invalid') from exc

    metadata = state['metadata']
    current = metadata['active']
    if current is None:
        recent = state['recent_report']
        return ('v2', state['save_id'], 'no-active',
                recent['run_id'] if recent is not None else 0)

    pending = current['pending']
    return (
        'v2', state['save_id'], 'active', current['run_id'], current['floor'],
        current['map_id'], current['hidden'], current['node_id'],
        current['floor_state'], current['phase'],
        pending['revision'] if pending is not None else None,
        pending['kind'] if pending is not None else None,
    )


def _valid_server_frame(response):
    return (
        type(response) is ServerFrame
        and type(response.command) is int and 1 <= response.command <= 131071
        and type(response.index) is int and 0 <= response.index <= _MAX_SERVER_INDEX
        and type(response.server_index) is int and 1 <= response.server_index <= _MAX_SERVER_INDEX
        and type(response.body) is bytes
        and type(response.compress) is int and response.compress in (0, 1)
    )


def _current_committed_state(connection):
    plan = getattr(connection, '_plan', None)
    runtime = getattr(plan, '_sqlite_runtime', None)
    role_state = getattr(runtime, 'role_state', None)
    if type(role_state) is not dict:
        return None, None
    projectors = role_state.get('gear_projectors')
    if type(projectors) is not dict:
        return None, None
    projector = projectors.get(mode.REPLAY_KEY)
    if type(projector) is not mode.Projector:
        return None, None
    state = getattr(projector, '_state', None)
    if (type(state) is not dict or type(state.get('version')) is not int
            or state['version'] != 2):
        return None, None
    return plan, state


def _legacy_retired_report(state):
    collections = state['outside']['collections']
    return {
        'result': 0,
        'end_info_list': [],
        'collection_list': [
            {'type': int(kind), 'item_list': list(items)}
            for kind, items in sorted(collections.items(), key=lambda row: int(row[0]))
        ],
        'unlock_collection': [],
        'total_time': 0,
    }


def _expected_body(plan, state, command):
    codec = getattr(plan, '_codec', None)
    encode = getattr(codec, 'encode', None)
    if not callable(encode):
        return None

    metadata = state['metadata']
    current = metadata['active']
    if current is None:
        if command != 88307:
            return None
        recent = state['recent_report']
        if recent is not None:
            values = recent['report']
        elif state['outside']['legacy_active'] is False:
            values = _legacy_retired_report(state)
        else:
            return None
        return encode('p88_pb.sc_88307', values)

    if current['phase'] in ('ending_plot', 'ready_settle'):
        allowed = {88217}
        if current['phase'] == 'ready_settle':
            allowed.add(88219)
    elif current['pending'] is None:
        allowed = {88003, 88001}
    else:
        allowed = {
            'event': {88023},
            'reward': {88015, 88001},
            'recruit': {88015, 88001},
            'mechanism': {88015, 88001},
            'discard': {88015, 88001},
            'shop': {88027, 88001},
            'battle': {88003, 88001},
        }.get(current['pending']['kind'], set())
    if command not in allowed:
        return None

    if command == 88219:
        # A ready-settle success ACK is the only allowed non-renderer body.
        return encode('p88_pb.sc_88219', {'result': 0})

    rendered = engine.initialization_notifications(
        active_rules.cold_render_metadata(metadata))
    matches = [payload for rendered_command, payload in rendered
               if rendered_command == command]
    if len(matches) != 1:
        return None
    return encode(f'p88_pb.sc_{command}', matches[0])


def _well_formed_binding(value):
    return (
        type(value) is tuple and len(value) == 2
        and type(value[0]) is tuple
        and type(value[1]) is int and value[1] >= 1
    )


def record_presented(connection, response):
    """Record one current scene frame after a successful transport drain.

    The caller owns the successful ``response_sent``/drain precondition.  A
    direct call with a synthetic frame is useful in unit tests, but cannot
    establish that transport fact on its own.
    """
    try:
        if (type(response) is not ServerFrame
                or type(response.command) is not int
                or response.command not in PRESENTATION_COMMANDS):
            return False
        if not _valid_server_frame(response):
            return False
        plan, state = _current_committed_state(connection)
        if state is None:
            return False
        key = state_key(state)
        body = _expected_body(plan, state, response.command)
        if body is None or body != response.body:
            return False

        from v5_server.network.framing import logical_server_index
        cursor = logical_server_index(response.server_index, getattr(connection, '_highest_server_index', 0))
        previous = getattr(connection, '_rogueteam_presented', _MISSING)
        if previous is not _MISSING:
            if not _well_formed_binding(previous) or cursor <= previous[1]:
                return False

        connection._rogueteam_presented = (key, cursor)
        return True
    except Exception:
        # The response has already gone out; presentation bookkeeping must not
        # turn a successful send into a failed request.
        return False


def require_presented(connection, frame, state, action):
    """Require an ACK at or beyond the current state's proven display frame."""
    if type(action) is not str:
        raise ValueError('rogueteam-presentation-action-invalid')
    if action in READ_ONLY_ACTIONS:
        return None
    if action not in RUN_MUTATION_ACTIONS:
        raise ValueError('rogueteam-presentation-action-invalid')
    if state is None:
        return None
    if (type(state) is dict and type(state.get('version')) is int
            and state['version'] == 1):
        # V1 remains under its existing admission boundary until explicitly
        # adopted by a V2 mutation.
        return None

    key = state_key(state)
    if action == 'start' and state['metadata']['active'] is None:
        # The cold no-active scene has no mode frame to ACK (initialization
        # publishes only outside providers, and 88030 publishes 88211).  The
        # existing start admission remains authoritative until a run is active.
        return None
    if (action == 'settle' and state['metadata']['active'] is None
            and state['recent_report'] is not None):
        # Exact indexed duplicate settlement is an immutable report replay.
        return None

    if (type(frame) is not ClientFrame
            or type(frame.server_index) is not int
            or not 0 <= frame.server_index <= max(_MAX_SERVER_INDEX, getattr(connection, '_highest_server_index', 0))):
        raise ValueError('rogueteam-presentation-frame-invalid')
    binding = getattr(connection, '_rogueteam_presented', _MISSING)
    if (not _well_formed_binding(binding) or binding[0] != key
            or frame.server_index < binding[1]):
        raise ValueError('rogueteam-presentation-required')
    return None


__all__ = ('RUN_MUTATION_ACTIONS', 'READ_ONLY_ACTIONS', 'PRESENTATION_COMMANDS', 'state_key',
           'record_presented', 'require_presented')
