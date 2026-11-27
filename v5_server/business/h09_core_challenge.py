"""Settled clears and awards for the native Core Challenge activity windows."""
from collections import Counter
from copy import deepcopy

from . import h09_core_challenge_scope as scope
from . import h09_core_verification_conditions as conditions
from . import h09_core_verification_data as catalog

PUSH_COMMANDS = {1: 89013, 2: 89025, 3: 89431, 4: 89801}
ACTIONS = frozenset({'result', 'settle', 'claim', 'award', 'reset', 'select_affixes', 'season_tip'})
BADGE_COMMAND = 89021
_BADGE_KEY = '_badges'
MODE2_BASE_COST = 4
_TIME_SCORE_BASE, _TIME_SCORE_BONUS, _TIME_SCORE_PER_SECOND = 10_000, 3_000, 20
_NORMAL_SCORE_FLOOR, _NORMAL_SCORE_CEILING = 4_000, 5_060
_BADGES = tuple((row, conditions.get_condition(row['unlock_condition']))
                for ident in sorted(catalog.CHALLENGE_BADGE_IDS)
                for row in (catalog.get_challenge_badge(ident),))
_TASKS = tuple((task, conditions.get_condition(task['condition']))
               for ident in sorted(catalog.CHALLENGE_REWARD_IDS)
               for task in (catalog.get_challenge_reward(ident),))
_AFFIX_CONDITIONS = tuple(conditions.get_conditions_by_type(11306))


def require(condition, reason):
    if not condition:
        raise ValueError('core-challenge-' + reason)


def uint(value, minimum=0, maximum=0xffffffff):
    return type(value) is int and minimum <= value <= maximum


def stage_identity(mode, stage_id, window):
    identity = scope.get_stage_identity(mode, stage_id)
    require(identity is not None and identity[3:] == (
        window['child_activity_id'], window['parent_activity_id']), 'stage-out-of-scope')
    return identity


def team_count(mode, stage_id):
    return catalog.get_challenge_stage(mode, stage_id)['native_mode']['stage_team'] if mode == 4 else 1


def window_progress(state, window):
    previous = state.get(str(window['child_activity_id']))
    start = window['absolute_start']
    require(previous is None or previous['start'] <= start, 'window-regressed')
    if previous is not None and previous['start'] == start:
        return deepcopy(previous)
    return {'start': start, 'stages': {}, 'claims': []}


def verify_team(state, window, stage_id, team_index, hero_ids):
    mode = window['mode']
    stage_identity(mode, stage_id, window)
    require(uint(team_index, 0, team_count(mode, stage_id) - 1), 'team-index')
    require(type(hero_ids) in (list, tuple) and 1 <= len(hero_ids) <= 3
            and all(uint(hero, 1) for hero in hero_ids)
            and len(set(hero_ids)) == len(hero_ids), 'team-heroes')
    progress = window_progress(state, window)
    if mode == 4:
        teams = progress['stages'].get(str(stage_id), {})
        for index, team in teams.items():
            if index == str(team_index):
                require(list(hero_ids) == team['hero_ids'], 'team-locked')
            else:
                require(not set(team['hero_ids']).intersection(hero_ids), 'hero-locked')


def _clears(mode, stages):
    return [int(ident) for ident, teams in stages.items() if len(teams) == team_count(mode, int(ident))]


def _stage_configs(window):
    mode, child = window['mode'], window['child_activity_id']
    return [catalog.get_challenge_stage(mode, stage)['native_mode']
            for _, stage, _, activity, _ in scope.get_stage_identities(mode) if activity == child]


def _affix_options(window, progress):
    mode = window['mode']
    require(mode in (1, 2), 'affix-mode')
    configs = _stage_configs(window)
    main, = [row for row in configs if row['stage_type'] == 2]
    cleared = [row for row in configs if row['stage_type'] == 1
               and str(row['stage_id']) in progress['stages']]
    if mode == 1:
        unlocked = {ident for row in cleared for ident, _ in row['stage_buff']}
        options = {ident: 1 for ident, _ in main['stage_buff'] if ident in unlocked}
        options.update({ident: 2 for ident, _ in main['stage_debuff']})
        return options, None
    options = {ident: 1 for ident in main['stage_affix_buff']}
    options.update({ident: 2 for ident in main['stage_affix_debuff']})
    return options, MODE2_BASE_COST + sum(row['cost_limit_up'] for row in cleared)


def _validate_affix_ids(ids, window, progress):
    require(type(ids) is list and all(uint(ident, 1) for ident in ids)
            and len(ids) == len(set(ids)), 'affix-ids')
    if window['mode'] not in (1, 2):
        require(not ids, 'affix-mode')
        return []
    options, capacity = _affix_options(window, progress)
    require(set(ids) <= options.keys(), 'affix-locked-or-unknown')
    if capacity is not None:
        cost = sum(catalog.get_activity_affix_pool(ident)['point'] for ident in ids)
        require(cost <= capacity, 'affix-capacity')
    return sorted(ids)


def _select_affixes(progress, window, rows):
    mode = window['mode']
    require(mode in (1, 2) and type(rows) is list and len(rows) <= 10, 'affix-list')
    if mode == 1:
        options, _ = _affix_options(window, progress)
        require(all(type(row) is dict and set(row) == {'buff_id', 'level', 'type'}
                    and uint(row['buff_id'], 1) and uint(row['level'], 1, 1)
                    and uint(row['type'], 1, 2) and options.get(row['buff_id']) == row['type']
                    for row in rows), 'affix-rows')
        rows = [row['buff_id'] for row in rows]
    selected = _validate_affix_ids(rows, window, progress)
    if selected:
        progress['selected_affixes'] = selected
    else:
        progress.pop('selected_affixes', None)


def verify_battle_affixes(state, window, ids):
    progress = window_progress(state, window)
    require(_validate_affix_ids(ids, window, progress) == progress.get('selected_affixes', []),
            'affix-selection-mismatch')


def _settlement_score(mode, stage, elapsed_ms, affixes):
    config = catalog.get_challenge_stage(mode, stage)['native_mode']
    challenge = config['stage_type'] == 2
    bonus = max(0, (_TIME_SCORE_BONUS * 1000 - _TIME_SCORE_PER_SECOND * elapsed_ms) // 1000)
    apc_score = _TIME_SCORE_BASE + bonus
    if mode == 1 and challenge:
        modifier = sum(weight for ident, weight in [*config['stage_buff'], *config['stage_debuff']]
                       if ident in affixes)
        return apc_score * (100 + modifier) // 100
    if mode == 2 and challenge:
        points = sum(catalog.get_activity_affix_pool(ident)['point'] for ident in affixes
                     if ident in config['stage_affix_debuff'])
        return apc_score * (10 + points) // 10
    if mode in (1, 2):
        return 0
    if challenge:
        # Each successful slot contributes its own timed share of a single
        # challenge stage's score budget in the offline compatibility curve.
        return apc_score // team_count(mode, stage)
    span = _NORMAL_SCORE_CEILING - _NORMAL_SCORE_FLOOR
    return _NORMAL_SCORE_FLOOR + span * bonus // _TIME_SCORE_BONUS


def _current_points(stages):
    return sum(team.get('score', 0) for teams in stages.values() for team in teams.values())


def active_windows(mode, provider, now):
    windows = []
    for child in sorted({row[3] for row in scope.get_stage_identities(mode)}):
        try:
            windows.append(scope.active_window(mode, child, provider, now))
        except ValueError:
            continue
    return windows


def active_window(mode, activity_id, provider, now, *, for_reward=False):
    window = scope.active_window(mode, activity_id, provider, now, for_reward=for_reward)
    require(active_windows(mode, provider, now) == [window], 'ambiguous-window')
    return window


def verify_legacy(values, window):
    mode = window['mode']
    legacy = values.get(PUSH_COMMANDS[mode])
    if legacy is None:
        return
    # Captured snapshots have no absolute window identity. Adopt only when
    # they contain no progress, assignments, buffs or prior score.
    fields = {'first_enter', 'max_point', 'cur_point', 'finish_assignment_list',
              'common_stages', 'common_stage', 'buff_list'}
    require(type(legacy) is dict and set(legacy) <= fields
            and not any(value for key, value in legacy.items() if key != 'first_enter'),
            'unmigrated-progress')


def apply(state, action, body, *, save_id, activity_provider, now, existing_badges=None):
    """Evaluate one transition from the current Role projection and 11001."""
    require(type(state) is dict and type(body) is dict and action in ACTIONS, 'action')
    claim = action in ('claim', 'award')
    result_fields = {'stage_id', 'battle_id', 'outcome', 'elapsed_ms', 'hero_ids', 'team_index'}
    fields = {
        'claim': {'assignment_id'},
        'award': {'assignment_id'},
        'result': result_fields,
        'settle': result_fields | {'active_affixes'},
        'reset': {'stage_id', 'team_index'},
        'select_affixes': {'buff_list'},
        'season_tip': set(),
    }[action]
    require(set(body) == {'mode', 'activity_id'} | fields, 'body')
    mode = body['mode']
    window = active_window(mode, body['activity_id'], activity_provider, now,
                           for_reward=claim or (mode == 4 and action == 'reset'))
    progress = window_progress(state, window)
    awards = []
    score = 0
    if claim:
        tasks = body['assignment_id']
        limit = scope.MODE_STAGE_COUNTS[mode] if action == 'claim' else len(_TASKS)
        require(type(tasks) is list and 0 < len(tasks) <= limit
                and all(uint(task, 1) for task in tasks) and len(set(tasks)) == len(tasks), 'claim-ids')
        for task in sorted(tasks):
            require(task not in progress['claims'], 'already-claimed')
            if action == 'claim':
                award = scope.clear_claim(window, task, _clears(mode, progress['stages']), save_id=save_id)
            else:
                award = _qualified_award(window, progress, task, save_id)
            awards.append(award)
        progress['claims'] = sorted([*progress['claims'], *tasks])
    elif action == 'reset':
        _reset(progress, window, body['stage_id'], body['team_index'])
    elif action == 'select_affixes':
        _select_affixes(progress, window, body['buff_list'])
    elif action == 'season_tip':
        require(mode in (1, 2, 3), 'season-tip-mode')
        progress['season_tip_seen'] = True
    else:
        stage = body['stage_id']
        require(uint(stage, 1) and uint(body['battle_id'], 1, (1 << 52) - 1)
                and uint(body['elapsed_ms']) and body['outcome'] in ('clear', 'fail'), 'result')
        heroes, team_index = body['hero_ids'], body['team_index']
        require(type(heroes) is list, 'result-heroes')
        verify_team(state, window, stage, team_index, heroes)
        if action == 'settle':
            verify_battle_affixes(state, window, body['active_affixes'])
        if body['outcome'] == 'clear':
            require(body['elapsed_ms'] > 0, 'result-time')
            teams = progress['stages'].setdefault(str(stage), {})
            previous = teams.get(str(team_index))
            best = min(previous['elapsed_ms'], body['elapsed_ms']) if previous else body['elapsed_ms']
            teams[str(team_index)] = {'hero_ids': heroes[:], 'elapsed_ms': best}
            if action == 'settle':
                score = _settlement_score(mode, stage, body['elapsed_ms'], body['active_affixes'])
                previous_best = previous.get('best_score', 0) if previous else 0
                teams[str(team_index)].update(score=score, best_score=max(score, previous_best),
                                              last_elapsed_ms=body['elapsed_ms'])
                if mode in (3, 4):
                    points = _current_points(progress['stages'])
                    progress['best_points'] = max(progress.get('best_points', 0), points)
                _record_affix_clear(progress, stage, body['active_affixes'])

    items = Counter()
    for award in awards:
        items.update(dict(award['reward']))
    after = dict(state)
    after[str(window['child_activity_id'])] = progress
    effect = {'window': window, 'awards': awards,
              'items': [{'id': ident, 'num': amount} for ident, amount in sorted(items.items())]}
    if action == 'settle':
        effect['score'] = score
        if body['outcome'] == 'clear':
            effect['badges'] = _unlock_badges(after, window, progress, now, existing_badges or {}, body['stage_id'])
    return after, effect


def badge_times(provider):
    if provider is None:
        return {}
    require(type(provider) is dict and set(provider) <= {'illustrated'}, 'badge-provider')
    rows = provider.get('illustrated', [])
    require(type(rows) is list, 'badge-provider-rows')
    result = {}
    for row in rows:
        require(type(row) is dict and set(row) == {'illustrated_id', 'time'}
                and uint(row['illustrated_id'], 1) and uint(row['time']), 'badge-provider-row')
        ident = str(row['illustrated_id'])
        require(ident not in result, 'badge-provider-duplicate')
        result[ident] = row['time']
    return result


def render_badges(state, provider):
    times = {**state.get(_BADGE_KEY, {}), **badge_times(provider)}
    return {'illustrated': [{'illustrated_id': ident, 'time': times[str(ident)]}
                            for ident in sorted(map(int, times))]}


def has_badges(state):
    return bool(state.get(_BADGE_KEY))


def _condition_stage(condition):
    return condition['params'][1 if condition['type'] == 11306 else 0]


def _condition_satisfied(mode, progress, condition):
    stage = _condition_stage(condition)
    if stage not in _clears(mode, progress['stages']):
        return False
    condition_type = condition['type']
    if condition_type == 11304:
        return True
    if condition_type == 11305:
        return progress['stages'][str(stage)]['0'].get('best_score', 0) >= condition['params'][1]
    if condition_type == 11306:
        return condition['id'] in progress.get('affix_clears', {}).get(str(stage), ())
    if condition_type == 11307:
        return _current_points(progress['stages']) > condition['params'][1]
    return False


def _qualified_award(window, progress, task_id, save_id):
    mode, child = window['mode'], window['child_activity_id']
    task = catalog.get_challenge_reward(task_id)
    require(task is not None and task['activity_id'] == child, 'task-out-of-scope')
    condition = conditions.get_condition(task['condition'])
    require(condition is not None, 'task-condition-undefined')
    if condition['type'] == 11304:
        # Keep the original receipt key for existing saves.
        return scope.clear_claim(window, task_id, _clears(mode, progress['stages']), save_id=save_id)
    stage = _condition_stage(condition)
    stage_identity(mode, stage, window)
    require(_condition_satisfied(mode, progress, condition), 'task-condition-unsatisfied')
    return {'task_id': task_id, 'condition_id': condition['id'], 'condition_type': condition['type'],
            'mode': mode, 'stage_id': stage, 'child_activity_id': child, 'reward': task['reward'],
            'receipt_identity': ['core-cl-condition-award-v1', save_id, mode, child,
                                 window['absolute_start'], task_id]}


def _unlock_badges(state, window, progress, now, inherited, settled_stage):
    times = dict(state.get(_BADGE_KEY, {}))
    unlocked = []
    for badge, condition in _BADGES:
        ident = str(badge['id'])
        if (badge['activity_id'] in (window['parent_activity_id'], window['child_activity_id'])
                and ident not in inherited and ident not in times and condition is not None
                and (condition['type'] == 11307 or _condition_stage(condition) == settled_stage)
                and _condition_satisfied(window['mode'], progress, condition)):
            times[ident] = now
            unlocked.append({'illustrated_id': badge['id'], 'time': now})
    if unlocked:
        state[_BADGE_KEY] = times
    return unlocked


def _reset(progress, window, stage_id, team_index):
    mode, stages = window['mode'], progress['stages']
    require(uint(stage_id), 'reset-stage')
    if stage_id:
        stage_identity(mode, stage_id, window)
    if team_index is None:
        if mode == 3:
            for ident, rows in stages.items():
                if not stage_id or ident == str(stage_id):
                    progress.setdefault('reset_scores', {})[ident] = rows['0'].get('score', 0)
        if stage_id:
            stages.pop(str(stage_id), None)
            progress.get('affix_clears', {}).pop(str(stage_id), None)
        else:
            stages.clear()
            progress.pop('affix_clears', None)
        progress.pop('selected_affixes', None)
        return
    require(mode == 4 and stage_id and uint(team_index, 0, team_count(mode, stage_id) - 1), 'reset-team')
    teams = stages.get(str(stage_id))
    if teams is not None:
        teams.pop(str(team_index), None)
        if not teams:
            del stages[str(stage_id)]


def _record_affix_clear(progress, stage, ids):
    qualified = [row['id'] for row in _AFFIX_CONDITIONS
                 if row['params'][1] == stage and set(row['params'][0]).issubset(ids)]
    if qualified:
        completed = progress.setdefault('affix_clears', {})
        completed[str(stage)] = sorted(set(completed.get(str(stage), ())) | set(qualified))


def render(state, window):
    mode, child = window['mode'], window['child_activity_id']
    progress = window_progress(state, window)
    stages = progress['stages']
    assignments = []
    for task, condition in _TASKS:
        if task['activity_id'] != child or condition is None:
            continue
        if task['task_id'] in progress['claims']:
            assignments.append({'assignment_id': task['task_id'], 'state': 2})
        elif _condition_satisfied(mode, progress, condition):
            assignments.append({'assignment_id': task['task_id'], 'state': 1})
    result = {'finish_assignment_list': assignments,
              'first_enter': mode in (1, 2, 3) and not progress.get('season_tip_seen', False)}
    if mode == 4:
        result.update(common_stages=[{'stage_id': int(ident), 'common_locks': [{
            'index': int(index), 'hero_id_list': team['hero_ids'], 'cur_value': team.get('score', 0),
            'seconds': max(1, team.get('last_elapsed_ms', team['elapsed_ms']) // 1000),
        } for index, team in sorted(teams.items())]} for ident, teams in sorted(stages.items())],
            max_point=progress.get('best_points', 0))
        return result

    common, challenge = [], None
    for config in _stage_configs(window):
        ident = config['stage_id']
        progress_row = stages.get(str(ident), {}).get('0', {})
        heroes = progress_row.get('hero_ids', [])
        score = progress_row.get('score', 0)
        best = progress_row.get('best_score', 0)
        if mode == 3:
            seconds = max(1, progress_row['elapsed_ms'] // 1000) if progress_row else 0
            reset_score = progress.get('reset_scores', {}).get(str(ident), 0)
        if config['stage_type'] == 1:
            if progress_row or (mode == 3 and reset_score):
                row = {'stage_id': ident, 'common_lock_id': heroes}
                if mode == 3:
                    row.update(max_value=best, min_seconds=seconds, recently_normal_value=score,
                               reset_normal_value=reset_score)
                common.append(row)
        else:
            require(challenge is None, 'challenge-stage-ambiguous')
            challenge = {'stage_id': ident, 'max_challenge_value': best,
                         'recently_challenge_value': score, 'challenge_lock': heroes}
            if mode == 3:
                challenge.update(min_seconds=seconds, reset_challenge_value=reset_score)
            else:
                challenge['challenge_buff'] = progress.get('selected_affixes', [])
    require(challenge is not None, 'challenge-stage-missing')
    result.update(challenge_stage=challenge, common_stage=common)
    if mode == 1:
        options, _ = _affix_options(window, progress)
        result['buff_list'] = [{'buff_id': ident, 'level': 1, 'type': 1}
                               for ident in sorted(options) if options[ident] == 1]
    if mode == 3:
        result.update(cur_point=_current_points(stages), max_point=progress.get('best_points', 0))
    return result
