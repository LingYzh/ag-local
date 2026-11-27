"""Owned SummerPub wire requests and the authoritative provider sent at login."""
from copy import deepcopy

from . import h09_summer_pub as game
from . import h09_summer_pub_projector as mode
from .h07_gear_rpc import _seed_values


def current(plan):
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None or not plan._role_transactions_enabled:
        return None
    projector = runtime.role_state['gear_projectors'].get(mode.REPLAY_KEY)
    if projector is None:
        projector = mode.Projector(_seed_values(plan))
    if type(projector) is not mode.Projector:
        raise ValueError('summer-pub-projector-invalid')
    game.validate_provider(projector._provider)
    return projector._provider


def preview(plan, settings, now, event, expected):
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications

    transaction = {'kind': 'summer_pub_v1', 'items': [], 'target_id': game.ACTIVITY_ID,
                   'timestamp': now, 'request': event}
    candidate = deepcopy(settings)
    candidate['role_transactions'].append(transaction)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    private = {mode.REPLAY_KEY: None}
    _, balances, sources, _ = plan._role_projection(now, candidate, initial, initial_sources,
                                                    private_projectors=private, provider_commands=set())
    if private[mode.REPLAY_KEY] != {'provider': expected.provider, 'first_clear': expected.first_clear}:
        raise ValueError('summer-pub-replay-diverged')
    seed = _seed_values(plan)
    notes = []
    if expected.rewards:
        notes.append(inventory_notification({item for item, _ in expected.rewards}, balances, sources, seed))
    progress = task_progress_notifications(seed, settings, candidate, now, checkpoint=plan._sqlite_runtime.task_checkpoint)
    if progress is not None:
        notes.append(progress)
    return transaction, notes


def handle_rpc(connection, frame):
    command = frame.command
    if command not in game.REQUEST_FIELDS:
        return None
    repeated = {'illustrated'} if command == 89002 else set()
    request = connection._decode_owned_rpc(frame, f'p89_pb.cs_{command}', 'summer-pub-payload-invalid',
                                           game.REQUEST_FIELDS[command], repeated_fields=repeated)
    plan = connection._plan

    def reply(result, setting=None, notes=()):
        return connection._encode_owned_rpc_reply(frame, command + 1, f'p89_pb.sc_{command + 1}',
            'summer-pub-updated' if result == 0 else 'summer-pub-rejected', setting=setting,
            notifications=list(notes), response_values={'result': result})

    if getattr(plan, '_settings_store', None) is None:
        return reply(2)
    settings = plan._settings_store.snapshot()
    provider = current(plan)
    if provider is None:
        return reply(2)
    try:
        transition = game.transition(provider, command, request)
    except game.SummerPubError:
        return reply(2)
    if transition.provider is provider:
        return reply(0)
    transaction, notes = preview(plan, settings, plan._now(), {'command': command, 'body': request}, transition)
    # Native success callbacks update the selected value. A provider push here
    # would make the time-state callback toggle a second time.
    return reply(0, ('role_transaction', (transaction, settings['revision'])), notes)
