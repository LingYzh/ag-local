"""Pure, bounded RogueTeam task and achievement progress rules.

This module derives progress from validated lifetime stats, validated outside
state, and facts already accepted by the outer run reducer. It does not read
storage, register projectors, grant rewards, or treat caller supplied payloads
as proof.
"""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogueteam_outside as outside_rules
from . import h09_rogueteam_task_data as catalog


UINT32_MAX = 0xffffffff
VERSION = 1
STATS_FIELDS = frozenset((
    'version', 'gold_acquired', 'programs_acquired', 'camp_programs',
    'tactics_acquired', 'tactics_total', 'single_cast_max', 'win_relic_max',
    'win_program_max',
))
_CAMPS = tuple(str(camp) for camp in range(1, 7))
_FACT_FIELDS = frozenset((
    'gold_gain', 'program_ids', 'tactic_camps', 'single_cast_max', 'victory_held',
))
_TASK_ROW_FIELDS = frozenset(('id', 'progress', 'complete_flag', 'expired_timestamp'))
_ACHIEVEMENT_ROW_FIELDS = frozenset(('id', 'progress', 'complete_flag', 'achieve_time'))

# The native task metadata names each phase and its three children indirectly.
# Keep this finite relationship explicit so task-row presence is never treated
# as a prerequisite for counting progress.
PHASE_CHILDREN = {
    30602001: (30602002, 30602003, 30602004),
    30602005: (30602006, 30602007, 30602008),
    30602009: (30602010, 30602011, 30602012),
    30602013: (30602014, 30602015, 30602016),
    30602017: (30602018, 30602019, 30602020),
}

_TASKS = {ident: catalog.get_task(ident) for ident in catalog.TASK_IDS}
_ACHIEVEMENTS = {ident: catalog.get_achievement(ident) for ident in catalog.ACHIEVEMENT_IDS}
_PROGRAM_CAMPS = {
    ident: tuple(catalog.get_program(ident)['camp']) for ident in catalog.PROGRAM_IDS
}
_PROGRAM_ID_SET = frozenset(catalog.PROGRAM_IDS)
_TASK_ID_SET = frozenset(catalog.TASK_IDS)
_ACHIEVEMENT_ID_SET = frozenset(catalog.ACHIEVEMENT_IDS)
_EVENT_ROOTS = outside_rules.ILLUSTRATED_EVENT_IDS
_GOLD_TASK_IDS = tuple(
    ident for ident, row in _TASKS.items()
    if row['type'] == 1006 and row['condition'] == 300002
)
_TOTAL_PROGRAM_TASK_IDS = (30602004, 30602012)
_CAMP4_PROGRAM_TASK_ID = 30602003
_TOTAL_TACTIC_TASK_IDS = (30602015, 30602019)
_TACTIC_ACHIEVEMENT_BY_CAMP = {
    row['parameter'][1]: ident for ident, row in _ACHIEVEMENTS.items()
    if row['condition'] == 300009 and row['parameter'][0] == 100001
}
_SINGLE_CAST_ACHIEVEMENT_ID = 63016
_WIN_RELIC_ACHIEVEMENT_ID = 63009
_WIN_PROGRAM_ACHIEVEMENT_ID = 63010

if (len(_TASKS) != 77 or len(_ACHIEVEMENTS) != 23 or len(_PROGRAM_CAMPS) != 105
        or len(catalog.TACTIC_IDS) != 6 or len(_EVENT_ROOTS) != 49
        or len(_GOLD_TASK_IDS) != 5 or set(_TACTIC_ACHIEVEMENT_BY_CAMP) != set(range(1, 7))
        or any(type(camps) is not tuple or not camps
               or any(type(camp) is not int or camp not in range(1, 7) for camp in camps)
               for camps in _PROGRAM_CAMPS.values())):
    raise RuntimeError('RogueTeam task rules catalog shape mismatch')

_KNOWN_TASK_CONDITIONS = frozenset((300001, 300002, 300003, 300004, 300005, 300006, 300008, 300009))
if any(row['condition'] not in _KNOWN_TASK_CONDITIONS for row in _TASKS.values()):
    raise RuntimeError('RogueTeam task rules contain an unmapped native condition')
if set(PHASE_CHILDREN) != {
    ident for ident, row in _TASKS.items()
    if row['type'] == 1006 and row['condition'] == 300001
}:
    raise RuntimeError('RogueTeam phase task map does not match native data')

RULES_DOCUMENT = {
    'version': VERSION,
    'kind': 'rogueteam-task-progress-v1',
    'task_data_sha256': catalog.DATA_SHA256,
    'counts': {'tasks': len(_TASKS), 'achievements': len(_ACHIEVEMENTS),
               'programs': len(_PROGRAM_CAMPS), 'tactics': len(catalog.TACTIC_IDS)},
    'stats_fields': sorted(STATS_FIELDS),
    'facts_fields': sorted(_FACT_FIELDS),
    'program_camp_source': 'native program.camp list; each acquired ordinary program adds one total acquisition and one to each listed camp',
    'outside_source': 'validate_outside state only; collections 1=program illustration, 2=event illustration, 3=relic illustration; difficulty_clears and ending_clears are actual clears',
    'legacy_adoption': {
        'gold_acquired': 'maximum progress of the five phase gold task rows',
        'programs_acquired': 'maximum of cumulative all-program task rows, actual unique type-1 illustration count, and the largest per-camp lower bound',
        'camp_programs': 'unique type-1 illustrated native program ids by native camps, plus a camp-4 lower bound from the legacy Blade task; dual-camp ids count once in each camp',
        'tactics_acquired': 'progress of the six camp-specific native 300009 achievement rows',
        'tactics_total': 'maximum of sum of six known camp tactic counts and the two generic phase tactic task rows; generic legacy progress stays unattributed',
        'single_cast_max': '5 only when achievement 63016 progress reaches its native need',
        'win_relic_max': '10 only when achievement 63009 progress reaches its native need',
        'win_program_max': '20 only when achievement 63010 progress reaches its native need',
        'evidence': 'read only bounded current rows and validated outside collections; ignore complete_flag and achieve_time as statistical evidence; never scan history or reconstruct progress from rewards, unlock/view state, or program count divided by two',
        'scope': 'these are finite published snapshot lower bounds; historical totals may be larger than the snapshot proves, and later accepted acquisitions increment the adopted lower bound',
    },
    'task_progress': {
        '300001': 'five explicit phases count each child once if max(derived progress, existing shared task progress) reaches native need or its shared task complete_flag is 1; child rows need not be claimed or present',
        '300002': 'gold_acquired',
        '300003': 'unique relic collection ids in outside.collections[3]',
        '300004': 'type 1006 uses cumulative programs_acquired or cumulative camp_programs; type 1007 uses unique illustrated programs in native camp lists',
        '300005': 'actual nonzero difficulty_clears for the exact configured difficulty; unlock state is not a clear',
        '300006': 'actual ending_clears for the exact configured ending',
        '300008': 'unique outside.collections[2] event ids intersected with the 49 native group-1 illustrated roots',
        '300009': 'type 1006 uses tactics_total when parameter is zero, otherwise the exact configured camp count',
        'all': 'each returned progress is capped at native need; output contains all 77 native task ids only; task completion and reward claims are owned by the caller',
    },
    'achievement_progress': {
        '300005': 'actual difficulty clear count, capped at native need',
        '300006': 'actual ending clear count, capped at native need',
        '300009': 'acquisition count for the configured camp, capped at native need',
        '300012': 'one when single_cast_max is at least the configured record threshold',
        '300013': 'one when win_relic_max is at least the configured held-relic threshold',
        '300014': 'one when win_program_max is at least the configured held-program threshold',
        '300011': 'all six passive tactical-kill achievements are closed and omitted: no trusted per-tactic kill fact exists; aggregate enemy-dead values and record 88 are not substitutes',
        'all': 'all 17 mapped achievement ids are emitted, including zero; progress does not grant or claim rewards',
    },
    'local_corrections': [
        'Task condition 300003 counts unique relic ids from outside collection type 3, never programs.',
        'Task condition 300009 counts tactic acquisitions, never half the mechanism/program inventory.',
        'Task condition 300005 reads exact actual difficulty clear history, never maximum unlocked difficulty.',
        'Permanent task condition 300004 uses unique illustrated native program ids; cumulative task condition 300004 uses accepted acquisition facts.',
        'Event progress counts only the 49 illustrated group-1 root ids, excluding legacy child branch ids.',
        'Victory-held maxima change only from explicitly supplied accepted victory facts; tactic and single-cast facts do not require victory.',
    ],
    'facts_boundary': 'reduce_facts accepts only exact bounded facts emitted by a future accepted-run reducer; this helper itself is not a typed proof, run acceptance check, replay deduplicator, or reward authorization',
    'bounds': 'all stats are exact uint32; each reducer addition is overflow checked before returning; each camp program count is at most programs_acquired; tactics_total is at least the sum of six camp counts; win maxima are bounded by 64 relics and 105 programs; program ids may repeat up to 105 per run; tactic camps are unique ids 1..6; victory held facts use those same item bounds',
    'phase_children': {str(key): list(values) for key, values in sorted(PHASE_CHILDREN.items())},
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('rogueteam-task-progress-' + code)


def _uint(value):
    return type(value) is int and 0 <= value <= UINT32_MAX


def fresh_stats():
    """Return a fresh version-1 lifetime progress DTO with all six camps."""
    return {
        'version': VERSION,
        'gold_acquired': 0,
        'programs_acquired': 0,
        'camp_programs': {camp: 0 for camp in _CAMPS},
        'tactics_acquired': {camp: 0 for camp in _CAMPS},
        'tactics_total': 0,
        'single_cast_max': 0,
        'win_relic_max': 0,
        'win_program_max': 0,
    }


def validate_stats(stats):
    """Validate the exact bounded lifetime DTO; returns None and never mutates."""
    if (type(stats) is not dict or set(stats) != STATS_FIELDS
            or type(stats['version']) is not int or stats['version'] != VERSION
            or type(stats['camp_programs']) is not dict
            or type(stats['tactics_acquired']) is not dict
            or set(stats['camp_programs']) != set(_CAMPS)
            or set(stats['tactics_acquired']) != set(_CAMPS)
            or any(not _uint(stats[field]) for field in (
                'gold_acquired', 'programs_acquired', 'tactics_total', 'single_cast_max',
                'win_relic_max', 'win_program_max'))
            or any(not _uint(value) for field in ('camp_programs', 'tactics_acquired')
                   for value in stats[field].values())
            or any(stats['camp_programs'][camp] > stats['programs_acquired'] for camp in _CAMPS)
            or stats['tactics_total'] < sum(stats['tactics_acquired'].values())
            or stats['win_relic_max'] > 64 or stats['win_program_max'] > 105):
        _fail('stats-invalid')


def _validate_facts(facts):
    if type(facts) is not dict or set(facts) != _FACT_FIELDS:
        _fail('facts-invalid')
    if not _uint(facts['gold_gain']):
        _fail('gold-fact-invalid')
    program_ids = facts['program_ids']
    if (type(program_ids) is not list or len(program_ids) > len(_PROGRAM_ID_SET)
            or any(type(ident) is not int or ident not in _PROGRAM_ID_SET for ident in program_ids)):
        _fail('program-facts-invalid')
    tactic_camps = facts['tactic_camps']
    if (type(tactic_camps) is not list or len(tactic_camps) > 6
            or any(type(camp) is not int or camp not in range(1, 7) for camp in tactic_camps)
            or len(set(tactic_camps)) != len(tactic_camps)):
        _fail('tactic-facts-invalid')
    single_cast_max = facts['single_cast_max']
    if single_cast_max is not None and not _uint(single_cast_max):
        _fail('single-cast-fact-invalid')
    victory_held = facts['victory_held']
    if victory_held is not None:
        if (type(victory_held) is not dict or set(victory_held) != {'relics', 'programs'}
                or type(victory_held['relics']) is not int or not 0 <= victory_held['relics'] <= 64
                or type(victory_held['programs']) is not int or not 0 <= victory_held['programs'] <= 105):
            _fail('victory-fact-invalid')


def _add_uint(target, field, amount):
    if target[field] > UINT32_MAX - amount:
        _fail('stats-overflow')
    target[field] += amount


def reduce_facts(stats, facts):
    """Return a new stats DTO after applying exact facts from an accepted run.

    The caller must establish the accepted-run and fact-provenance boundary.
    This function only validates shape/bounds and applies additive or maximum
    updates; it does not authenticate facts or deduplicate a run.
    """
    validate_stats(stats)
    _validate_facts(facts)
    candidate = deepcopy(stats)
    _add_uint(candidate, 'gold_acquired', facts['gold_gain'])
    for ident in facts['program_ids']:
        _add_uint(candidate, 'programs_acquired', 1)
        for camp in _PROGRAM_CAMPS[ident]:
            _add_uint(candidate['camp_programs'], str(camp), 1)
    for camp in facts['tactic_camps']:
        _add_uint(candidate['tactics_acquired'], str(camp), 1)
        _add_uint(candidate, 'tactics_total', 1)
    if facts['single_cast_max'] is not None:
        candidate['single_cast_max'] = max(candidate['single_cast_max'], facts['single_cast_max'])
    if facts['victory_held'] is not None:
        candidate['win_relic_max'] = max(candidate['win_relic_max'], facts['victory_held']['relics'])
        candidate['win_program_max'] = max(candidate['win_program_max'], facts['victory_held']['programs'])
    validate_stats(candidate)
    return candidate


def _validate_task_rows(task_rows):
    if type(task_rows) is not list:
        _fail('task-rows-invalid')
    rows = {}
    for row in task_rows:
        if type(row) is not dict or set(row) != _TASK_ROW_FIELDS:
            _fail('task-row-invalid')
        if (not _uint(row['id']) or not _uint(row['progress'])
                or type(row['complete_flag']) is not int or row['complete_flag'] not in (0, 1)
                or not _uint(row['expired_timestamp'])):
            _fail('task-row-invalid')
        ident = row['id']
        if ident in _TASK_ID_SET:
            if ident in rows:
                _fail('duplicate-rogueteam-task-row')
            rows[ident] = row
    return rows


def _validate_achievement_rows(achievement_rows):
    if type(achievement_rows) is not list:
        _fail('achievement-rows-invalid')
    rows = {}
    for row in achievement_rows:
        if (type(row) is not dict or not _ACHIEVEMENT_ROW_FIELDS <= set(row)
                or type(row['id']) is not int or not 1 <= row['id'] <= UINT32_MAX
                or any(not _uint(row[field]) for field in (
                    'progress', 'complete_flag', 'achieve_time'))):
            _fail('achievement-row-invalid')
        ident = row['id']
        if ident in rows:
            _fail('duplicate-achievement-row')
        rows[ident] = row
    return rows


def adopt_stats(outside, task_rows, achievement_rows):
    """Adopt finite progress lower bounds from already published snapshots.

    This is for a future writer's one-time v1 DTO upgrade only. It deliberately
    ignores claim flags and timestamps as statistical evidence and cannot
    recover lifetime history that the current bounded snapshots do not expose.
    """
    outside_rules.validate_outside(outside)
    old_tasks = _validate_task_rows(task_rows)
    old_achievements = _validate_achievement_rows(achievement_rows)
    candidate = fresh_stats()

    def task_progress(ident):
        row = old_tasks.get(ident)
        return row['progress'] if row is not None else 0

    def achievement_progress(ident):
        row = old_achievements.get(ident)
        return row['progress'] if row is not None else 0

    candidate['gold_acquired'] = max((task_progress(ident) for ident in _GOLD_TASK_IDS), default=0)
    illustrated_programs = outside['collections'].get('1', ())
    for ident in illustrated_programs:
        for camp in _PROGRAM_CAMPS[ident]:
            key = str(camp)
            candidate['camp_programs'][key] += 1
    candidate['camp_programs']['4'] = max(
        candidate['camp_programs']['4'], task_progress(_CAMP4_PROGRAM_TASK_ID))
    candidate['programs_acquired'] = max(
        task_progress(ident) for ident in _TOTAL_PROGRAM_TASK_IDS
    )
    candidate['programs_acquired'] = max(
        candidate['programs_acquired'], len(illustrated_programs),
        max(candidate['camp_programs'].values()),
    )

    for camp in range(1, 7):
        aid = _TACTIC_ACHIEVEMENT_BY_CAMP[camp]
        candidate['tactics_acquired'][str(camp)] = achievement_progress(aid)
    generic_tactics = max((task_progress(ident) for ident in _TOTAL_TACTIC_TASK_IDS), default=0)
    camp_tactics_total = sum(candidate['tactics_acquired'].values())
    if camp_tactics_total > UINT32_MAX:
        _fail('stats-overflow')
    candidate['tactics_total'] = max(
        camp_tactics_total, generic_tactics)

    single = _ACHIEVEMENTS[_SINGLE_CAST_ACHIEVEMENT_ID]
    if achievement_progress(_SINGLE_CAST_ACHIEVEMENT_ID) >= single['need']:
        candidate['single_cast_max'] = single['parameter'][2]
    relic = _ACHIEVEMENTS[_WIN_RELIC_ACHIEVEMENT_ID]
    if achievement_progress(_WIN_RELIC_ACHIEVEMENT_ID) >= relic['need']:
        candidate['win_relic_max'] = relic['parameter'][1]
    programs = _ACHIEVEMENTS[_WIN_PROGRAM_ACHIEVEMENT_ID]
    if achievement_progress(_WIN_PROGRAM_ACHIEVEMENT_ID) >= programs['need']:
        candidate['win_program_max'] = programs['parameter'][2]

    validate_stats(candidate)
    return candidate


def _event_progress(outside):
    return len(set(outside['collections'].get('2', ())) & _EVENT_ROOTS)


def _illustrated_program_progress(outside, camp_parameter):
    ids = outside['collections'].get('1', ())
    if camp_parameter == 0:
        return len(ids)
    return sum(1 for ident in ids if camp_parameter in _PROGRAM_CAMPS[ident])


def _task_derived(row, outside, stats):
    condition = row['condition']
    params = row['additional_parameter']
    task_type = row['type']
    if condition == 300001:
        return 0  # Computed after all children.
    if condition == 300002:
        return stats['gold_acquired']
    if condition == 300003:
        return len(outside['collections'].get('3', ()))
    if condition == 300004:
        camp = params[1] if len(params) > 1 else 0
        if task_type == 1006:
            if camp == 0:
                return stats['programs_acquired']
            return stats['camp_programs'][str(camp)]
        return _illustrated_program_progress(outside, camp)
    if condition == 300005:
        return outside['difficulty_clears'].get(str(params[1]), 0)
    if condition == 300006:
        return outside['ending_clears'].get(str(params[1]), 0)
    if condition == 300008:
        return _event_progress(outside)
    if condition == 300009:
        camp = params[1] if len(params) > 1 else 0
        if camp == 0:
            return stats['tactics_total']
        return stats['tactics_acquired'][str(camp)]
    _fail('unmapped-task-condition')


def evaluate_tasks(outside, stats, task_rows):
    """Return capped derived progress for the 77 native tasks, keyed by ID.

    ``task_rows`` is the shared four-field assignment protocol. Only existing
    RogueTeam child ``complete_flag`` values affect phase-meta progress; the
    caller remains responsible for preserving all unrelated task rows and for
    completion/claim flags.
    """
    outside_rules.validate_outside(outside)
    validate_stats(stats)
    stored_rows = _validate_task_rows(task_rows)
    result = {}
    for ident in catalog.TASK_IDS:
        task = _TASKS[ident]
        if ident in PHASE_CHILDREN:
            done = 0
            for child_id in PHASE_CHILDREN[ident]:
                child = _TASKS[child_id]
                derived = _task_derived(child, outside, stats)
                stored = stored_rows.get(child_id)
                stored_progress = stored['progress'] if stored is not None else 0
                if (max(derived, stored_progress) >= child['need']
                        or (stored is not None and stored['complete_flag'] == 1)):
                    done += 1
            derived = done
        else:
            derived = _task_derived(task, outside, stats)
        result[ident] = min(task['need'], derived)
    return result


def _achievement_derived(row, outside, stats):
    condition = row['condition']
    params = row['parameter']
    if condition == 300005:
        return outside['difficulty_clears'].get(str(params[1]), 0)
    if condition == 300006:
        return outside['ending_clears'].get(str(params[1]), 0)
    if condition == 300009:
        return stats['tactics_acquired'][str(params[1])]
    if condition == 300012:
        return row['need'] if stats['single_cast_max'] >= params[2] else 0
    if condition == 300013:
        return row['need'] if stats['win_relic_max'] >= params[1] else 0
    if condition == 300014:
        return row['need'] if stats['win_program_max'] >= params[2] else 0
    _fail('unmapped-achievement-condition')


def evaluate_achievements(outside, stats):
    """Return capped progress for the 17 achievements with trusted sources.

    The six native 300011 passive tactical-kill achievements are deliberately
    omitted because the available battle records do not prove per-tactic kills.
    """
    outside_rules.validate_outside(outside)
    validate_stats(stats)
    result = {}
    for ident in catalog.ACHIEVEMENT_IDS:
        achievement = _ACHIEVEMENTS[ident]
        if achievement['condition'] == 300011:
            continue
        derived = _achievement_derived(achievement, outside, stats)
        result[ident] = min(achievement['need'], derived)
    return result
