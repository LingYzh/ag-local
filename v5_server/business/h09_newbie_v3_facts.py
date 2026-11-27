"""Current-stock facts for modern assignments, without invented lifetime events.

Only current authoritative provider fields are read. No clock, history, wallet,
network request, inferred sweep provenance or query-view counter is consumed.
"""
from hashlib import sha256
import json

from . import h07_character_growth as growth
from . import h07_archive_texts as archive_texts
from . import h07_equipment as equipment
from . import h07_equipment_enchant_rules as equipment_enchant_rules
from . import h07_astrolabe as astrolabe
from . import h07_astrolabe_rules
from . import h08_transition
from . import h08_transition_rules
from . import h09_newbie_v3_tasks as tasks
from . import h09_warchess as warchess
from . import h09_tower_tasks as tower_tasks
from . import h09_teaching_tasks as teaching_tasks

STOCK_CONDITIONS = frozenset((2, 102, 106, 109, 120, 200, 206, 213, 215, 216, 217, 401, 405, 406, 440, 442, 463))
_STOCK_ROWS = tuple((ident, rule, row['condition'],
                     tuple(row['additional_parameter']) if type(row['additional_parameter']) is list else ())
                    for ident, rule in tasks.TASK_RULES.items()
                    for row in (tasks.native_task(ident),) if row['condition'] in STOCK_CONDITIONS
                    and (row['condition'] != 405 or row['additional_parameter'] == [402]))
_ARCHIVE_TEXT_RULES_DOCUMENT = {
    'current_bundle_sha256': archive_texts.CURRENT_BUNDLE_SHA256,
    'source_sha256': dict(archive_texts.SOURCE_SHA256),
    'archive_hero_ids': {
        str(archive_id): list(hero_ids)
        for archive_id, hero_ids in archive_texts.ARCHIVE_HERO_IDS.items()
    },
    'minimum_exp': list(archive_texts.MINIMUM_EXP),
    'semantics': 'one_shared_archive_per_archive_id; any_unlocked_configured_form_owns_it',
}
ARCHIVE_TEXT_RULES_SHA256 = sha256(json.dumps(
    _ARCHIVE_TEXT_RULES_DOCUMENT, sort_keys=True, separators=(',', ':')
).encode('ascii')).hexdigest()
_FROZEN_APC_ACHIEVEMENT_SHA256 = '8dac2dfe9c35c31ea4d4c49176adc69bf0a472e9f3ea7385162c18b9f058eed5'
RULES_DOCUMENT = {
    'version': 6,
    'task_rules_sha256': tasks.RULES_SHA256,
    'warchess_rules_sha256': warchess.RULES_SHA256,
    'condition463': 'distinct_canonical_49001_chapters_at_100_percent_from_validated_box_counts; empty_or_zero_param_means_all_chapters; never_unlocks_or_selected_chapter',
    'tower_rules_sha256': tower_tasks.RULES_SHA256,
    'condition440_442': 'validated_41001_cleared_prefix_count_and_exact_native_area_stage_membership; missing_provider_proves_nothing',
    'teaching_rules_sha256': teaching_tasks.RULES_SHA256,
    'condition405_406': 'only_chapter402_native_base_counts_and_exact_distinct_hero_teaching_owners; missing_provider_proves_nothing',
    'growth_rules_sha256': growth.RULES_SHA256,
    'equipment_rules_sha256': equipment.RULES_SHA256,
    'equipment_enchant_rules_sha256': equipment_enchant_rules.RULES_SHA256,
    'transition_rules_sha256': h08_transition_rules.RULES_SHA256,
    'transition_validator_sha256': h08_transition.RULES_SHA256,
    'astrolabe_rules_sha256': h07_astrolabe_rules.RULES_SHA256,
    'astrolabe_validator_sha256': astrolabe.RULES_SHA256,
    'archive_texts_rules_sha256': ARCHIVE_TEXT_RULES_SHA256,
    'frozen_apc_achievement_service_sha256': _FROZEN_APC_ACHIEVEMENT_SHA256,
    'stock_conditions': sorted(STOCK_CONDITIONS),
    'level': 'current_original_TaskProjector.user_level',
    'hero': '14009_unlocked_unique_hero_base_info',
    'skills': 'hero_base_info.skill_only; exclude_transition_and_intensify_additions',
    'equipment_rebuild': {
        'provider': '13009.equip_list[].race',
        'positive_evidence': 'known_prefab row race is an exact hero-id key in HERO_RACES',
        'conservative_unknown_prefab_policy': 'do_not_count_for_level_or_rebuild',
        'excluded': 'ordinary RACE_IDS and race_preview',
    },
    'transition_skills': {
        'provider': '14009.hero_info_list[].hero_base_info.exclusive_skill_list',
        'validator': 'original_h08_transition._transition_rows',
        'count': 'sum current skill_list entries across configured slots; ignore skill_level and talent_points',
        'hero_gate': 'unlocked hero with configured six-slot transition rules',
    },
    'complete_astrolabe_lines': {
        'provider': '14009.hero_info_list[].hero_base_info.unlock_astrolabe union using_astrolabe',
        'validator': 'original_h07_astrolabe._hero_astrolabe_state',
        'group_source': 'HEROES[hero_id][4]',
        'line': 'one configured group with its owner-matching NODES at exact pos 1,2,3 all present',
        'count': 'complete lines per unlocked configured hero, then qualifying hero count',
    },
    'archive_favor': {
        'provider': '14009.hero_info_list[].{hero_base_info.id,unlock} plus own.archives[].{archive_id,exp}',
        'owned_archive': 'deduplicate archive IDs with any unlocked form in ARCHIVE_HERO_IDS',
        'shared_progress': 'archive exp compared with MINIMUM_EXP[param[1]-1]',
        'native_parameter': '[0,3]; need=1; level3 minimum exp=300',
        'frozen_apc_compatibility': 'condition109 uses owned_archive_ids and archive_exp_map; shared archive favor per body',
        'exclude': 'hero.trust.level is unrelated to archive favor',
    },
    'weapon_level': 'original_h07_character_growth._weapon_level_from_actual_exp',
    'equipment_level': 'original_h07_equipment._equip_config_from_actual_exp_and_break',
    'all_astrolabe': 'original_node_validation; at_least9_distinct_unlocked_or_using_nodes',
    'stage_clear': 'exact_native_parameter_in_24009_with_positive_clear_times',
    'no_lifetime_inference': True,
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
                                separators=(',', ':')).encode('ascii')).hexdigest()


def _uint(value, label, *, positive=False):
    if type(value) is not int or not int(positive) <= value <= 0xffffffff:
        raise ValueError('newbie-facts-invalid-' + label)
    return value


def _list(provider, field):
    if provider is None:
        return None
    if type(provider) is not dict:
        raise ValueError('newbie-facts-invalid-provider')
    result = provider.get(field)
    if result is None:
        return None
    if type(result) is not list:
        raise ValueError('newbie-facts-invalid-' + field)
    return result


def _archive_exp_by_id(provider):
    if provider is None:
        return None
    if type(provider) is not dict:
        raise ValueError('newbie-facts-invalid-provider')
    if 'archives' not in provider:
        return None
    rows = provider['archives']
    if type(rows) is not list:
        raise ValueError('newbie-facts-invalid-archives')
    result = {}
    for row in rows:
        if type(row) is not dict:
            raise ValueError('newbie-facts-invalid-archive')
        archive_id = _uint(row.get('archive_id'), 'archive-id', positive=True)
        if archive_id in result:
            raise ValueError('newbie-facts-duplicate-archive')
        exp = row.get('exp')
        if type(exp) is not int or not 0 <= exp <= 0xffffffff:
            raise ValueError('newbie-facts-invalid-archive-exp')
        result[archive_id] = exp
    return result


def _owned_archive_ids(owned_hero_ids):
    owned = set(owned_hero_ids)
    return {
        archive_id for archive_id, hero_ids in archive_texts.ARCHIVE_HERO_IDS.items()
        if owned.intersection(hero_ids)
    }


def _complete_astrolabe_lines(hero_id, unlocked):
    """Count only configured 3-node lines, never arbitrary node triples."""
    hero_rules = h07_astrolabe_rules.HEROES.get(hero_id)
    if hero_rules is None:
        return None
    complete = 0
    for group_id in hero_rules[4]:
        by_position = {}
        for node_id, node in h07_astrolabe_rules.NODES.items():
            owners, node_group, position = node[:3]
            if hero_id not in owners or node_group != group_id:
                continue
            if position not in (1, 2, 3) or position in by_position:
                raise ValueError('newbie-facts-invalid-astrolabe-line-rules')
            by_position[position] = node_id
        if set(by_position) != {1, 2, 3}:
            raise ValueError('newbie-facts-invalid-astrolabe-line-rules')
        if all(by_position[position] in unlocked for position in (1, 2, 3)):
            complete += 1
    return complete


def stock_lower_bounds(values, user_level, *, own=None):
    """Return bounded row-ID lower bounds, never a second task-state store.

    The actual role own/provider overlays must be supplied, not seed-only copies
    after a cultivation intent. Missing optional providers prove nothing. A
    returned zero is merely a lower bound and never resets a task's progress.
    """
    if type(values) is not dict:
        raise ValueError('newbie-facts-invalid-values')
    if user_level is not None:
        _uint(user_level, 'user-level', positive=True)
    own_provider = values.get(14009) if own is None else own
    heroes = _list(own_provider, 'hero_info_list')
    archive_exp = _archive_exp_by_id(own_provider)
    hero_facts = []
    owned_hero_ids = set()
    if heroes is not None:
        seen = set()
        for hero in heroes:
            if type(hero) is not dict or type(hero.get('hero_base_info')) is not dict:
                raise ValueError('newbie-facts-invalid-hero')
            base = hero['hero_base_info']
            ident = _uint(base.get('id'), 'hero-id', positive=True)
            if ident in seen or type(hero.get('unlock')) is not int or hero['unlock'] not in (0, 1):
                raise ValueError('newbie-facts-invalid-hero-identity')
            seen.add(ident)
            if not hero['unlock']:
                continue
            owned_hero_ids.add(ident)
            level = _uint(base.get('level'), 'hero-level', positive=True)
            skills, skill_ids, levels = base.get('skill', []), set(), []
            if type(skills) is not list:
                raise ValueError('newbie-facts-invalid-skills')
            for skill in skills:
                if type(skill) is not dict:
                    raise ValueError('newbie-facts-invalid-skill')
                skill_id = _uint(skill.get('skill_id'), 'skill-id', positive=True)
                if skill_id in skill_ids:
                    raise ValueError('newbie-facts-duplicate-skill')
                skill_ids.add(skill_id)
                levels.append(_uint(skill.get('skill_level'), 'skill-level', positive=True))
            weapon = base.get('weapon')
            weapon_level = None
            if weapon is not None:
                if type(weapon) is not dict:
                    raise ValueError('newbie-facts-invalid-weapon')
                if 'exp' in weapon:
                    weapon_level = growth._weapon_level(weapon['exp'])
            all_astrolabe = False
            astrolabe_lines = None
            if ident in h07_astrolabe_rules.HEROES:
                _, unlocked, _, _ = astrolabe._hero_astrolabe_state(ident, hero)
                all_astrolabe = len(unlocked) >= 9
                astrolabe_lines = _complete_astrolabe_lines(ident, unlocked)
            transition_skill_count = None
            if ident in h08_transition_rules.HERO_SLOT_SKILLS:
                transition_rows = h08_transition._transition_rows(base, ident)
                transition_skill_count = sum(
                    len(slot['skill_list']) for slot in transition_rows.values()
                )
            hero_facts.append((ident, level, sum(levels), max(levels, default=0),
                               weapon_level, all_astrolabe, transition_skill_count,
                               astrolabe_lines))
    equip_rows = _list(values.get(13009), 'equip_list')
    equip_levels = None
    rebuilt_equipment = None
    if equip_rows is not None:
        equip_levels, rebuilt_equipment, seen = [], 0, set()
        for row in equip_rows:
            if type(row) is not dict:
                raise ValueError('newbie-facts-invalid-equipment')
            ident = _uint(row.get('equip_id'), 'equip-id', positive=True)
            if ident in seen:
                raise ValueError('newbie-facts-duplicate-equipment')
            seen.add(ident)
            prefab = _uint(row.get('prefab_id'), 'prefab-id', positive=True)
            if prefab not in equipment.rules.PREFABS:
                # Conservatively ignore unknown prefabs for both level and
                # rebuild evidence, without discarding unrelated known rows.
                continue
            _, level, _, _ = equipment._equip_config(row)
            equip_levels.append(level)
            race = row.get('race')
            if type(race) is int and race in equipment_enchant_rules.HERO_RACES:
                rebuilt_equipment += 1
    chapter_rows = _list(values.get(24009), 'user_chapter_list')
    cleared = None
    if chapter_rows is not None:
        cleared, seen = set(), set()
        for row in chapter_rows:
            if type(row) is not dict:
                raise ValueError('newbie-facts-invalid-chapter')
            ident = _uint(row.get('id'), 'stage-id', positive=True)
            count = _uint(row.get('clear_times'), 'clear-times')
            if ident in seen:
                raise ValueError('newbie-facts-duplicate-stage')
            seen.add(ident)
            if count:
                cleared.add(ident)
    chess_completed = None
    if values.get(49001) is not None:
        provider = warchess.Projector({49001: values[49001]})._provider
        completed = set()
        for group in provider['chess_map_list']:
            for row in group['chapter_info']:
                config = warchess.CFG['levels'][str(row['chapter_id'])]
                progress = sum(box['num'] * config[
                    'sbox_progress' if box['id'] == 10203 else 'lbox_progress']
                    for box in row.get('box', []))
                if progress >= 100:
                    completed.add(row['chapter_id'])
        chess_completed = len(completed)
    tower_bounds = tower_tasks.lower_bounds(values.get(41001))
    teaching_bounds = teaching_tasks.lower_bounds(values)
    result = {}
    for ident, rule, condition, param in _STOCK_ROWS:
        value = None
        if condition == 2:
            value = user_level
        elif condition in (102, 106, 217) and heroes is not None:
            if len(param) != 2 or param[0] != 0:
                raise ValueError('newbie-facts-unsupported-hero-parameter')
            column = {102: 1, 106: 2, 217: 3}[condition]
            value = sum(fact[column] >= param[1] for fact in hero_facts)
        elif condition == 120 and heroes is not None:
            value = sum(fact[5] for fact in hero_facts)
        elif condition == 109 and heroes is not None and archive_exp is not None:
            if (len(param) != 2 or param[0] != 0
                    or type(param[1]) is not int
                    or not 1 <= param[1] <= len(archive_texts.MINIMUM_EXP)):
                raise ValueError('newbie-facts-unsupported-archive-favor-parameter')
            minimum_exp = archive_texts.MINIMUM_EXP[param[1] - 1]
            owned_archives = _owned_archive_ids(owned_hero_ids)
            value = sum(
                archive_id in archive_exp and archive_exp[archive_id] >= minimum_exp
                for archive_id in owned_archives
            )
        elif condition == 213 and rebuilt_equipment is not None:
            if param:
                raise ValueError('newbie-facts-unsupported-rebuild-parameter')
            value = rebuilt_equipment
        elif condition == 206 and heroes is not None:
            if len(param) != 1:
                raise ValueError('newbie-facts-unsupported-weapon-parameter')
            value = sum(fact[4] is not None and fact[4] >= param[0] for fact in hero_facts)
        elif condition == 200 and equip_levels is not None:
            if len(param) != 1:
                raise ValueError('newbie-facts-unsupported-equipment-parameter')
            value = sum(level >= param[0] for level in equip_levels)
        elif condition == 215 and heroes is not None:
            if len(param) != 1 or param[0] not in (1, 3, 6, 12):
                raise ValueError('newbie-facts-unsupported-transition-parameter')
            value = sum(
                fact[6] is not None and fact[6] >= param[0]
                for fact in hero_facts
            )
        elif condition == 216 and heroes is not None:
            if len(param) != 1 or param[0] not in (1, 3):
                raise ValueError('newbie-facts-unsupported-astrolabe-line-parameter')
            value = sum(
                fact[7] is not None and fact[7] >= param[0]
                for fact in hero_facts
            )
        elif condition == 401 and cleared is not None:
            if not param:
                raise ValueError('newbie-facts-unsupported-stage-parameter')
            value = int(bool(cleared.intersection(param)))
        elif condition == 463 and chess_completed is not None:
            if param not in ((), (0,)):
                raise ValueError('newbie-facts-unsupported-warchess-parameter')
            value = chess_completed
        elif condition in (440, 442):
            value = tower_bounds.get(ident)
        elif condition in (405, 406):
            value = teaching_bounds.get(ident)
        if value is not None:
            result[ident] = min(rule[1], value)
    return result
