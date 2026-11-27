"""SP Hero battle and activity projections on the shared SQLite role stream."""
from copy import deepcopy

from . import h09_sphero_data as data
from . import h09_sphero_projector as mode


def available(plan):
    return (getattr(plan, "_sqlite_runtime", None) is not None
            and getattr(plan, "_role_transactions_enabled", False))


def current(plan):
    if not available(plan):
        return None
    projector = plan._sqlite_runtime.role_state.get("gear_projectors", {}).get(mode.REPLAY_KEY)
    if projector is None:
        records = getattr(plan, '_provider_records', ())
        source = {row['command']: row['values'] for row in records
                  if row['command'] in (83016, 83017, 10201)}
        projector = mode.Projector(source)
    if type(projector) is not mode.Projector:
        raise ValueError("sphero-projector-invalid")
    schedules = projector._schedules
    if projector._day != plan._logical_daily_sign_day(plan._now()).isoformat():
        schedules = []
    return {"story": list(projector._story), "training_passed": list(projector._training_passed),
            "schedules": deepcopy(schedules)}


def activity_overlay(plan, provider):
    """Expose Sphero in native activity navigation only for admitted accounts."""
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:
        raise ValueError("sphero-activity-provider-invalid")
    result = deepcopy(provider)
    rows = result['activity_list']
    positions = {}
    for index, row in enumerate(rows):
        ident = row.get('activity_id') if type(row) is dict else None
        if type(ident) is not int or ident <= 0 or ident in positions:
            raise ValueError("sphero-activity-row-invalid")
        positions[ident] = index
    projector_present = (getattr(plan, '_sqlite_runtime', None) is not None
        and mode.REPLAY_KEY in plan._sqlite_runtime.role_state.get('gear_projectors', {}))
    if not getattr(plan, '_sphero_admitted', False) and not projector_present:
        return result
    # Existing native activity rows are source data: keep every field and its slot.
    for ident, template, children in data.ACTIVITY_ROWS:
        if ident not in positions:
            rows.append({'activity_id': ident, 'start_time': 1715814000,
                         'stop_time': 2440962000, 'state': 1, 'theme': 24,
                         'template': template, 'sub_activity_id_list': list(children)})
    return result


def entry_allowed(state, stage_id):
    return mode.entry_allowed(state, stage_id)


def preview(plan, settings, now, event):
    from .h07_gear_rpc import _seed_values
    from .h07_role_transactions import inventory_notification
    from .h07_task_rewards import task_progress_notifications

    tx = {"kind": mode.KIND, "target_id": data.ACTIVITY_ID, "items": [],
          "timestamp": now, "request": deepcopy(event)}
    tx["request"]["logical_day"] = plan._logical_daily_sign_day(now).isoformat()
    mode._bind_boss_equipment_reward(tx, plan, settings, now)
    candidate = deepcopy(settings)
    candidate["role_transactions"].append(tx)
    _, _, initial, initial_sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    private = {mode.REPLAY_KEY: None}
    _, balances, sources, _ = plan._role_projection(
        now, candidate, initial, initial_sources,
        private_projectors=private, provider_commands=set())
    dto = private[mode.REPLAY_KEY]
    if (type(dto) is not dict or set(dto) != {"effects", "changed", "notifications", "response", "state"}
            or type(dto["state"]) is not dict or type(dto["changed"]) is not bool
            or type(dto["effects"]) is not dict):
        raise ValueError("sphero-private-response-invalid")
    rewards = dto["effects"].get("items")
    if type(rewards) is not list:
        raise ValueError("sphero-reward-response-invalid")
    notes = []
    wallet_items = {row["id"] for row in rewards if row["id"] in balances}
    if wallet_items:
        notes.append(inventory_notification(wallet_items,
                                             balances, sources, _seed_values(plan)))
    notes.extend(dto["notifications"])
    state = dto['state']
    notes.append((83016, 'p83_pb.sc_83016', {
        'activity_id': data.ACTIVITY_ID,
        'begin_entrust_list': state['begin_entrust_list'],
        'entrust_id_list': state['entrust_id_list'],
        'entrust_refresh_times': state['entrust_refresh_times'],
        'passed_chapter_level_list': state['passed_stage_ids'],
        'train_list': state['training_list'], 'challenge_times': state['challenge_times']}))
    notes.append((83017, 'p83_pb.sc_83017', {
        'activity_id': data.ACTIVITY_ID, 'schedule_list': state['schedule_list']}))
    task_note = task_progress_notifications(_seed_values(plan), settings, candidate, now,
        checkpoint=plan._sqlite_runtime.task_checkpoint)
    if task_note is not None:
        notes.append(task_note)
    return tx, dto, notes
