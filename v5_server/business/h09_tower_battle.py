"""Tower type-7 battles through the original bounded BattleSession lease."""

from copy import deepcopy

from . import h09_tower as engine
from . import h09_tower_data as data
from .h08_battle_session import BattleSessionError
from ..network.battle_report import ModeReport


MODE = "tower"
BATTLE_TYPE = 7
ACTIVITY_ID = 0
STAGES = frozenset(data.STAGE_IDS)
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_PROJECTOR_STATE_FIELDS = frozenset({"_provider", "_fresh", "_state", "_effects", "_changed"})


def reserved(common):
    """Claim type-7 requests and Tower destinations before generic routing."""
    return type(common) is dict and (
        common.get("type") == BATTLE_TYPE
        or type(common.get("dest")) is int and common["dest"] in STAGES
    )


def _fail(code):
    raise BattleSessionError("tower-battle-" + code)


def _uint(value, maximum=_UINT32_MAX, *, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def _request_common(request):
    if (type(request) is not dict
            or type(request.get("is_restarted_battle")) is not int
            or request["is_restarted_battle"] != 0):
        _fail("restart-invalid")
    return request.get("common_info")


def _same_exact_tree(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return (set(left) == set(right)
                and all(_same_exact_tree(left[key], right[key]) for key in left))
    if type(left) in (list, tuple):
        return (len(left) == len(right)
                and all(_same_exact_tree(a, b) for a, b in zip(left, right)))
    return left == right


def _selection(values, state, common, player_id):
    """Validate the native Tower common info against live owned state."""
    from . import h08_battle_player as original

    if not original._uint(player_id, _UINT64_MAX, minimum=1):
        _fail("player-identity-invalid")
    if type(values) is not dict or type(common) is not dict:
        _fail("common-invalid")
    for field, expected in {
        "type": BATTLE_TYPE,
        "activity_id": ACTIVITY_ID,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
    }.items():
        value = common.get(field, 0 if field == "index" else None)
        if type(value) is not int or value != expected:
            _fail("common-invalid")
    opts = common.get("opts", [])
    if type(opts) is not list or opts:
        _fail("opts-invalid")

    stage_id = common.get("dest")
    if type(stage_id) is not int or stage_id not in STAGES:
        _fail("stage-invalid")
    refs = common.get("hero_list")
    if type(refs) is not list or not 1 <= len(refs) <= engine.MAX_TEAM_HEROES:
        _fail("selection-invalid")

    hero_ids = []
    for ref in refs:
        if (type(ref) is not dict or set(ref) - {"hero_id", "hero_type", "owner_id"}
                or not _uint(ref.get("hero_id"), minimum=1)
                or type(ref.get("hero_type")) is not int or ref["hero_type"] != 1):
            _fail("team-invalid")
        owner_id = ref.get("owner_id", 0)
        if type(owner_id) is not int or owner_id not in (0, player_id):
            _fail("team-owner-invalid")
        if ref["hero_id"] in hero_ids:
            _fail("team-duplicate-base-hero")
        hero_ids.append(ref["hero_id"])

    heroes = original._owned_heroes(original._provider(values, 14009, "heroes"))
    for hero_id in hero_ids:
        row = heroes.get(hero_id)
        if row is None or type(row.get("unlock")) is not int or row["unlock"] != 1:
            _fail("hero-not-owned")

    user = original._provider(values, 12009, "user")
    user_level = user.get("user_level")
    if type(user_level) is not int or not 1 <= user_level <= 100:
        _fail("user-level-invalid")
    plan = engine.entry_plan(state, stage_id, user_level)
    if type(plan) is not dict or type(plan.get("allowed")) is not bool:
        _fail("entry-plan-invalid")
    if not plan["allowed"]:
        _fail("entry-denied")
    return stage_id, user_level, tuple(hero_ids)


def _player(values, state, common, player_id, *, channel, server):
    from . import h08_battle_player as original
    from .h09_polyhedron_battle import _mimir

    stage_id, user_level, hero_ids = _selection(values, state, common, player_id)
    # Reuse the same installed-kernel/chip checks as other original battle
    # paths, then let the original builder produce actual hero/equipment /
    # servant and training payloads for p54_pb.sc_54003.
    _mimir(common, values)
    player = original.build_player(
        values, common, player_id, channel=channel, server=server
    )
    return player, stage_id, user_level, hero_ids


def build_player(values, state, common, player_id, *, channel, server):
    """Build the actual owned-team p54 payload after Tower unlock admission."""
    player, _stage_id, _user_level, _hero_ids = _player(
        values, state, common, player_id, channel=channel, server=server
    )
    return player


def _projected_state(dto):
    if type(dto) is not dict or type(dto.get("state")) is not dict:
        _fail("preview-state-invalid")
    wrapper = dto["state"]
    if set(wrapper) != _PROJECTOR_STATE_FIELDS or type(wrapper.get("_state")) is not dict:
        _fail("preview-state-invalid")
    try:
        return engine.validate(wrapper["_state"])
    except (TypeError, ValueError) as error:
        _fail("preview-state-invalid")


def _preview_effects(dto):
    effects = dto.get("effects") if type(dto) is dict else None
    if type(effects) is not dict or type(effects.get("items")) is not list:
        _fail("preview-effects-invalid")
    return effects


def _check_started_identity(pending, *, battle_id, stage_id, hero_ids, user_level):
    if (type(pending) is not dict or set(pending) != engine.PENDING_KEYS
            or type(pending.get("battle_id")) is not int
            or pending["battle_id"] != battle_id
            or type(pending.get("stage_id")) is not int
            or pending["stage_id"] != stage_id
            or type(pending.get("hero_ids")) is not list
            or not _same_exact_tree(pending["hero_ids"], list(hero_ids))
            or type(pending.get("user_level")) is not int
            or pending["user_level"] != user_level):
        _fail("prepared-lease-invalid")
    return deepcopy(pending)


def _validate_lease(session, connection, player_id, state):
    """Bind the current raw reducer state to the original session snapshot."""
    try:
        current = engine.validate(state)
    except (TypeError, ValueError):
        _fail("state-invalid")
    selected = getattr(session, "selection_snapshot", None)
    identity = selected.get("identity") if type(selected) is dict else None
    if (type(identity) is not dict or set(identity) != engine.PENDING_KEYS
            or type(identity.get("battle_id")) is not int or identity["battle_id"] <= 0
            or type(identity.get("stage_id")) is not int or identity["stage_id"] not in STAGES
            or type(identity.get("area_id")) is not int
            or type(identity.get("revision")) is not int or identity["revision"] <= 0
            or type(identity.get("user_level")) is not int
            or not 1 <= identity["user_level"] <= 100
            or type(identity.get("begin_time")) is not int
            or not 0 <= identity["begin_time"] <= _UINT32_MAX
            or type(identity.get("hero_ids")) is not list
            or not identity["hero_ids"]
            or any(not _uint(ident, minimum=1) for ident in identity["hero_ids"])
            or len(set(identity["hero_ids"])) != len(identity["hero_ids"])
            or type(identity.get("token")) is not str
            or len(identity["token"]) != 64
            or any(ch not in "0123456789abcdef" for ch in identity["token"])
            or type(getattr(session, "settled", None)) is not bool
            or type(getattr(session, "battle_id", None)) is not int
            or type(getattr(session, "player_id", None)) is not int
            or type(getattr(session, "stage_id", None)) is not int
            or type(getattr(session, "wire_dest", None)) is not int
            or type(getattr(session, "mode", None)) is not str
            or selected.get("owner") is not connection
            or type(selected.get("player_id")) is not int
            or selected.get("player_id") != player_id
            or type(selected.get("save_id")) is not str
            or selected.get("save_id") != current["save_id"]
            or getattr(session, "owner", None) is not connection
            or getattr(session, "player_id", None) != player_id
            or getattr(session, "mode", None) != MODE
            or getattr(session, "battle_id", None) != identity.get("battle_id")
            or getattr(session, "stage_id", None) != identity.get("stage_id")
            or getattr(session, "wire_dest", None) != identity.get("stage_id")
            or type(getattr(session, "battle_times", None)) is not int
            or session.battle_times != 1
            or type(getattr(session, "hero_ids", None)) is not tuple
            or list(session.hero_ids) != identity.get("hero_ids")
            or identity.get("save_id") != current["save_id"]):
        _fail("lease-invalid")

    if session.settled:
        resolution = current["last_resolution"]
        if (not _same_exact_tree(current, selected.get("settled_state"))
                or type(resolution) is not dict
                or not _same_exact_tree(resolution.get("attempt"), identity)
                or type(session.response) is not tuple or not session.response
                or type(session.response[-1]) not in (tuple, list)
                or len(session.response[-1]) != 3
                or session.response[-1][0] != 54033):
            _fail("cached-result-stale")
    elif not _same_exact_tree(current["pending"], identity):
        _fail("pending-lease-stale")
    return identity


def _report_body(report, session, identity):
    if (type(report) is not ModeReport
            or report.battle_id != session.battle_id
            or report.player_id != session.player_id
            or report.outcome not in (engine.OUTCOME_WIN, engine.OUTCOME_LOSS)):
        _fail("report-invalid")
    return {
        "token": identity["token"],
        "outcome": report.outcome,
        "elapsed_ms": report.elapsed_ms,
        "dead_count": report.dead_count,
    }


def _battle_result(session, report, now, items):
    if not _uint(now, minimum=1):
        _fail("result-time-invalid")
    if type(items) is not list:
        _fail("result-items-invalid")
    delivered = []
    for row in items:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"), minimum=1)):
            _fail("result-items-invalid")
        delivered.append(deepcopy(row))
    if report.outcome == engine.OUTCOME_LOSS and delivered:
        _fail("loss-has-rewards")
    return {
        "battle_id": session.battle_id,
        "result": report.outcome,
        "dest": session.wire_dest,
        "timestamp": now,
        "clear_times": int(report.outcome == engine.OUTCOME_WIN),
        "target_times": 1,
        "use_seconds": report.elapsed_ms // 1000,
        "star_list": [],
        "all_drop_list": [{
            "battle_times": 1,
            "gain_list": delivered,
            "extra_list": [],
        }],
        "hero_id_list": list(session.hero_ids),
    }


def _business_rejection(error):
    from .h08_battle_player import BattlePlayerError

    tower_error = getattr(engine, "TowerError", None)
    if isinstance(tower_error, type) and isinstance(error, tower_error):
        return True
    if isinstance(error, (BattleSessionError, BattlePlayerError)):
        return True
    return type(error) is ValueError and str(error).startswith("tower-")


def _check_begin_receipt(plan, save_id, battle_id):
    from . import h09_tower_receipts as receipts
    from .h09_sqlite_store import canonical

    runtime = getattr(plan, "_sqlite_runtime", None)
    store = getattr(runtime, "store", None)
    if store is None or not callable(getattr(store, "receipt", None)):
        _fail("receipt-store-unavailable")
    receipt_key = canonical(receipts.battle_key(save_id, "begin", battle_id)).decode("ascii")
    if store.receipt(receipt_key) is not None:
        _fail("battle-id-already-used")


def enter(connection, frame, request, sessions):
    from .h08_seizure_battle import _batch, _failure
    from . import h09_tower_adapter as adapter

    session = None
    try:
        plan = connection._plan
        common = _request_common(request)
        if not adapter.available(plan):
            _fail("entry-invalid")
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now, player=True)
        config = connection._base._broker._config
        player, stage_id, user_level, hero_ids = _player(
            observed["values"], observed["state"], common, config.user_id,
            channel=config.channel_id, server=config.server_id,
        )
        session = sessions.issue(
            connection, config.user_id, stage_id=stage_id, mode=MODE,
            selection_snapshot={}, wire_dest=stage_id,
        )
        session.hero_ids = hero_ids
        session.battle_times = 1
        _check_begin_receipt(plan, observed["state"]["save_id"], session.battle_id)
        body = {
            "stage_id": stage_id,
            "battle_id": session.battle_id,
            "hero_ids": list(hero_ids),
            "user_level": user_level,
        }
        tx, dto, notes = adapter.preview(
            plan, settings, now, "begin", body, observation=observed
        )
        next_state = _projected_state(dto)
        pending = _check_started_identity(
            next_state["pending"], battle_id=session.battle_id,
            stage_id=stage_id, hero_ids=hero_ids, user_level=user_level,
        )
        if (pending["save_id"] != observed["state"]["save_id"]
                or pending["begin_time"] != now):
            _fail("prepared-lease-invalid")
        session.selection_snapshot = {
            "owner": connection,
            "player_id": config.user_id,
            "save_id": pending["save_id"],
            "identity": pending,
        }
        if type(tx) is not dict or type(notes) is not list:
            _fail("preview-invalid")
        rows = [
            *notes,
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0,
                "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1",
                "battle_server_port": str(plan._battle_udp_port),
            }}),
        ]
        return _batch(connection, frame, rows, transaction=tx, revision=settings["revision"])
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if _business_rejection(error):
            return _failure(connection, frame)
        raise


def settle(connection, frame, session, sessions):
    from .h08_seizure_battle import _batch, _failure
    from . import h09_tower_adapter as adapter

    try:
        plan = connection._plan
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now)
        config = connection._base._broker._config
        identity = _validate_lease(session, connection, config.user_id, observed["state"])
        if session.settled:
            return _batch(connection, frame, [deepcopy(session.response[-1])])

        body = _report_body(session.report, session, identity)
        tx, dto, notes = adapter.preview(
            plan, settings, now, "settle", body, observation=observed
        )
        next_state = _projected_state(dto)
        effects = _preview_effects(dto)
        resolution = next_state["last_resolution"]
        if (next_state["pending"] is not None or type(resolution) is not dict
                or resolution.get("attempt") != identity
                or resolution.get("outcome") != body["outcome"]):
            _fail("settled-state-invalid")
        if type(tx) is not dict or type(notes) is not list:
            _fail("preview-invalid")
        result = _battle_result(session, session.report, now, effects["items"])
        rows = [*notes, (54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result})]
        frames = _batch(connection, frame, rows, transaction=tx, revision=settings["revision"])
        selected = session.selection_snapshot
        selected["settled_state"] = deepcopy(next_state)
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except Exception as error:
        if _business_rejection(error):
            return _failure(connection, frame)
        raise


__all__ = [
    "ACTIVITY_ID",
    "BATTLE_TYPE",
    "MODE",
    "STAGES",
    "build_player",
    "enter",
    "reserved",
    "settle",
]
