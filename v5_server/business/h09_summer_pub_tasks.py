"""Project SummerPub facts onto the task rows visible to the current account."""
from .h09_summer_pub import passed, validate_provider
from .h09_summer_pub_data import BALLS, HEROES, LEVELS, LIMITED_TASK_IDS, TASKS


def limited_active(activities, now):
    parents = [row for row in activities.get('activity_list', ())
               if row.get('activity_id') == 3510001]
    if len(parents) != 1:
        return False
    row = parents[0]
    return (row.get('state') == 1 and type(row.get('start_time')) is int
            and type(row.get('stop_time')) is int and row['start_time'] <= now < row['stop_time'])


def claimable(task_id, activities, now):
    return task_id not in LIMITED_TASK_IDS or limited_active(activities, now)


def activity_overlay(activities, now, *, fresh):
    """Restore the captured resident entry on fresh saves and retire expired event tabs."""
    rows = activities['activity_list']
    updated = list(rows)
    if fresh and not any(row['activity_id'] == 3539101 for row in rows):
        updated.append({'activity_id': 3539101, 'template': 391, 'theme': 35, 'state': 1,
                        'start_time': 0, 'stop_time': 0, 'sub_activity_id_list': [3500401, 3500407]})
    if not limited_active(activities, now):
        for pos, row in enumerate(rows):
            if row['activity_id'] in (3500401, 3500402, 3500403, 3500404, 3500405) and row['state']:
                updated[pos] = dict(row, state=0)
    return dict(activities, activity_list=updated) if updated != rows else activities


def visible_rows(rows, activities, now):
    if limited_active(activities, now):
        return rows
    return [row for row in rows if row['id'] not in LIMITED_TASK_IDS]


def progress_updates(provider, rows, *, now, limited_open, claimed=()):
    """Return increases only. The caller supplies visible task rows and durable claims."""
    validate_provider(provider)
    completed_levels = {level for level in LEVELS if passed(provider, level)}
    hard_stages = {stage for stage in provider.get('stage_list', ()) if BALLS[stage]['type'] == 2}
    recruits = sum(hero['type'] == 3 and hero['recruit_level'] in completed_levels
                   for hero in HEROES.values())
    dishes = len(provider.get('cook_stage_list', ()))
    completed = set(claimed)
    eligible = []
    for ident, row in rows.items():
        if ident not in TASKS or ident in LIMITED_TASK_IDS and not limited_open:
            continue
        rule = TASKS[ident]
        if row['complete_flag'] or row['progress'] >= rule['need']:
            completed.add(ident)
        expiry = row.get('expired_timestamp', 0)
        if ident not in completed and (not expiry or now < expiry):
            eligible.append((ident, rule))
    updates = {}
    # Aggregate tasks see achievements earned by this very transaction.
    for ident, rule in sorted(eligible, key=lambda pair: pair[1]['condition'] == 501):
        condition, params = rule['condition'], rule['additional_parameter']
        if condition == 350001:
            value = int(params[0] in completed_levels)
        elif condition == 350002:
            value = int(params[0] in hard_stages) if params else len(hard_stages)
        elif condition == 350003:
            value = recruits
        elif condition == 350005:
            value = dishes
        elif condition == 501:
            value = sum(task in completed for task in params)
        else:
            raise ValueError('summer-pub-task-condition-invalid')
        progress = min(value, rule['need'])
        if progress > rows[ident]['progress']:
            updates[ident] = progress
            if progress == rule['need']:
                completed.add(ident)
    return updates
