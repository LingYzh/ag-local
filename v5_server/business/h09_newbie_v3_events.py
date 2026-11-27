"""Accepted cultivation facts for modern tasks, derived from original previews.

The caller must first accept the original preview and consume these facts once
inside that same transition. This module does not authorize a transaction, read
historical rows, infer spending from a balance or store a parallel counter.
"""
from hashlib import sha256
import json

from . import h07_character_growth as growth
from . import h07_equipment as equipment
from . import h07_equipment_enchant as enchant
from . import h07_favor_gifts as favor_gifts
from . import h07_local_resources as local_resources
from . import h07_station_shop as station_shop
from . import h07_servants as servants
from . import h07_servants_rules as servant_rules
from . import h07_station as station
from . import h08_configured_shop as configured_shop
from . import h08_daily_shop as daily_shop
from . import h08_draw_queries as draw_queries
from . import h08_equip_battles as equip_battles
from . import h08_item_grant_rules as item_grant_rules
from . import h08_item_use as item_use
from . import h08_joint_rotation as joint_rotation
from . import h08_resource_battles as resource_battles
from . import h08_shop_read_marks as shop_read_marks
from . import h08_seizure_rewards as seizure
from . import h08_weekly_mode_rules as weekly_modes
from . import h09_dream_normal_rules as dream_normal
from . import h09_newbie_v3_tasks as tasks

_EVENT_ROWS = tuple((ident, row['condition'], tuple(row['additional_parameter'])
                     if type(row['additional_parameter']) is list else ())
                    for ident in tasks.ALL_IDS for row in (tasks.native_task(ident),)
                    if row['condition'] in (9, 103, 207, 301, 350, 405, 481, 600, 700, 112))
_WEEKLY_BATTLE_ROWS = tuple((ident, row['condition'], tuple(row['additional_parameter']))
                            for ident in sorted(tasks.ALL_IDS) for row in (tasks.native_task(ident),)
                            if row['condition'] in (454, 472))
_SERVANT_REFINE_ROWS = tuple((ident, tuple(row['additional_parameter'])
                              if type(row['additional_parameter']) is list else ())
                             for ident in tasks.ALL_IDS
                             for row in (tasks.native_task(ident),)
                             if row['condition'] == 209)
_ACTION_ROWS = tuple((ident, row['condition'], tuple(row['additional_parameter'])
                     if type(row['additional_parameter']) is list else ())
                    for ident in sorted(tasks.ALL_IDS)
                    for row in (tasks.native_task(ident),)
                    if row['condition'] in (114, 115, 201, 204, 205, 500))
USER_ACTION_KIND = 'newbie_task_observation'
USER_ACTION_COMMANDS = {32042: 114, 32044: 115}
WEEKLY_CLEAR_KINDS = frozenset({
    'weekly_normal_complete', 'weekly_black_zone_stage_complete', 'weekly_black_zone_complete',
    'weekly_dream_normal_complete', 'weekly_boss_complete',
})
MODE_COUNTER_KINDS = WEEKLY_CLEAR_KINDS | {'weekly_dream_normal_claim', 'seizure_battle_result'}
_BATTLE_C405_CHAPTERS = frozenset({2011, 2012, 2013, 2014, 2015, 2016, 202, 203, 204})
RULES_DOCUMENT = {
    'version': 9, 'task_rules_sha256': tasks.RULES_SHA256,
    'seizure_rules_sha256': seizure.RULES_SHA256,
    'condition405_seizure': 'fixed_chapter205_type53_single_battle; accepted_original_new_battle_id_signature_and_outcome1_only; failure_score_reports_do_not_count',
    'weekly_rules_sha256': weekly_modes.RULES_SHA256,
    'condition454': 'accepted_normal_core_or_edge_clear_and_new_omega_tier_clear_at_required_or_higher_difficulty',
    'condition472': 'accepted_boss_win_minimum_area_or_advance_and_exact_named_difficulty',
    'condition473': 'actual_accepted_weekly_dream_normal_claim_star6_with_original_before_after_claimed_set_delta; no_stars_readiness_or_advanced_points',
    'growth_rules_sha256': growth.RULES_SHA256,
    'servant_rules_sha256': servant_rules.RULES_SHA256,
    'servant_validator_sha256': servants.RULES_SHA256,
    'station_rules_sha256': station.RULES_SHA256,
    'equipment_rules_sha256': equipment.RULES_SHA256,
    'enchant_rules_sha256': enchant.RULES_SHA256,
    'draw_rules_sha256': draw_queries.RULES_SHA256,
    'station_shop_rules_sha256': station_shop.RULES_SHA256,
    'configured_shop_rules_sha256': configured_shop.RULES_SHA256,
    'daily_shop_rules_sha256': daily_shop.RULES_SHA256,
    'resource_battle_rules_sha256': resource_battles.RULES_SHA256,
    'equipment_battle_rules_sha256': equip_battles.RULES_SHA256,
    'joint_rotation_rules_sha256': joint_rotation.RULES_SHA256,
    'item_use_rules_sha256': item_use.RULES_SHA256,
    'item_grant_rules_sha256': item_grant_rules.RULES_SHA256,
    'resource_rules_sha256': local_resources.RULES_SHA256,
    'shop_read_rules_sha256': shop_read_marks.RULES_SHA256,
    'favor_gift_rules_sha256': favor_gifts.RULES_SHA256,
    'source': 'accepted_original_domain_preview_before_fact_extraction_with_actual_bounded_facts',
    'condition103': 'actual_increase_of_target_hero_base_info.break_level',
    'condition207': 'actual_increase_of_target_hero_base_info.weapon.breakthrough',
    'condition350': 'actual_accepted_currency_cost; never_current_balance_or_refund',
    'condition201': 'local_compat_actual_target_break_delta; one_key_counts_actual_steps; not_official_rule',
    'condition204': 'APC503_achievement_EQUIP_REFORGE_oper_enchant_after_roll_or_directional; not_confirm',
    'condition205': 'APC503_achievement_EQUIP_REFORGE_oper_race_refresh_after_race_roll; not_confirm',
    'condition500': 'actual_successful_type6_task_claim_once; native_[6,0]; no_box_or_passport_claim',
    'condition700': 'APC503_achievement_service.DRAW_PERFORM_draw_count; accepted_local_draw_execute.request.rows_length; no_confirm_or_selection',
    'condition600': 'APC503_task_listener.SHOP_BUY_after_shop_service_purchase; accepted_local_purchase_intent_once_for_native_need1_[0,0]; no_refresh_read_or_currency_purchase',
    'condition112': 'APC503_achievement_service_owned_archive_gift_list_counts; accepted_local_favor_gift_archive_gift_list_delta; never_favor_exp_delta',
    'condition9': 'APC503_admin_cat_dispatch_progress_condition9; accepted_local_station_dispatch_intent_once; finish_skill_unlock_weekly_and_reads_excluded',
    'condition405': 'APC503_task_listener.STAGE_PASS_condition405_times; accepted_local_battle_request.battle_times_from_resource_equip_and_joint_validators; exact_supported_chapter_mapping_only',
    'condition301': 'local_native_condition301_[5]_actual_new_13009_uid_set_star_count; no_owned_total_or_nonacquisition_equipment_mutations',
    'condition481': 'local_native_condition481_[0]_sweep_acquisition; one_only_for_equip_sweep_chapter202_with_at_least_one_actual_new_5star_gear',
    'battle_c405_supported_chapters': sorted(_BATTLE_C405_CHAPTERS),
    'equipment_acquisition_scope': {
        'positive_kinds': ['equip_battle', 'equip_sweep', 'daily_shop_assets_buy'],
        'asset_item_use': 'validated_noop_current_asset_choice_outputs_have_no_type7_equipment',
        'uid_fact': 'new_13009_equip_id_set_difference_must_equal_original_request_uids',
        'star_fact': 'original_h07_equipment._equip_config_known_prefab_star',
    },
    'business_source_pins': {
        'qa/upstream-20261109/v5_server/achievement_service.py': '8dac2dfe9c35c31ea4d4c49176adc69bf0a472e9f3ea7385162c18b9f058eed5',
        'qa/upstream-20261109/v5_server/draw_service.py': 'c2eee22808542d3837db4d6a37216ef569573ae769c9bf1926fdf28db328d973',
        'qa/upstream-20261109/v5_server/task_listener.py': '421429f47f1fbf4f168edf66373adae4272deaff78a084191a720ba04023bc4d',
        'qa/upstream-20261109/v5_server/admin_cat_dispatch_progress.py': 'd4cbb524dac3927b7963f73c5501a2a8a9737152a4db055c622ba5c5c27c9892',
        'qa/upstream-20261109/v5_server/shop_service.py': '9737285b1235043cb9f8383234cd9568e88ece519a674b84782f21efe5aff45d',
    },
    'native_user_action_policy': 'explicit_accepted_owned_hero_check_32042_recommend_32044_voice; not_generic_queries_or_full_audio_completion',
    'native_user_action_sources': {
        'PlayerAction.lua': '33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834',
        'CultureGravureView.lua': '970b579ca19eaa32f9d9f5da9a722972e29adfbbf965e3974b148fac62486faf',
        'HeroFileVoicePage.lua': '07aa27a9b51df1ed2e8706a60f5203d58909be780f0fa3f5e6ec143dd245769a',
    },
    'condition209': {
        'source': 'original_h07_servants.servant_refine accepted preview and provider before_after',
        'increment': 'one per transaction iff target uid row stage increases by exactly one',
        'refined_type': [0, 1],
        'donor': 'type0 donor must be consumed; donor stage never adds extra increments',
        'no_stage_sum': True,
        'caller_context': 'invoke only after original servant-refine preview is accepted',
    },
    'one_key': 'actual_counter_difference_not_requested_level_or_declared_break_list',
    'assignment': 'task_owner_applies_once_only_to_preexisting_assigned_rows',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
                                separators=(',', ':')).encode('ascii')).hexdigest()


def _uint(value, label):
    if type(value) is not int or not 0 <= value <= 0xffffffff:
        raise ValueError('newbie-events-invalid-' + label)
    return value


def _actor(own, ident):
    if type(own) is not dict or type(own.get('hero_info_list')) is not list:
        raise ValueError('newbie-events-invalid-own')
    matches = [row for row in own['hero_info_list'] if type(row) is dict
               and type(row.get('hero_base_info')) is dict
               and row['hero_base_info'].get('id') == ident]
    if len(matches) != 1 or type(matches[0].get('unlock')) is not int or matches[0]['unlock'] != 1:
        raise ValueError('newbie-events-invalid-actor')
    return matches[0]['hero_base_info']


def currency_cost_increments(costs):
    """Consume the gross cost map from an already accepted original preview.

    A level-up stamina grant is an independent reward, so it cannot erase the
    successful battle's cost. This function never authorizes wallet spending.
    """
    if type(costs) is not dict:
        raise ValueError('newbie-events-invalid-cost')
    for item, amount in costs.items():
        if not _uint(item, 'cost-id'):
            raise ValueError('newbie-events-invalid-cost')
        _uint(amount, 'cost-amount')
    return {ident: costs[param[0]] for ident, condition, param in _EVENT_ROWS
            if condition == 350 and len(param) == 1 and costs.get(param[0], 0)}


def equipment_increments(transaction, before_values, after_values):
    """Facts after original equipment/enchant acceptance, never RPC receipt."""
    if type(transaction) is not dict:
        raise ValueError('newbie-events-invalid-equipment')
    kind = transaction.get('kind')
    module = equipment if kind in equipment.TRANSACTION_KINDS else enchant
    module.validate_intent(transaction)
    if kind not in ('equip_break', 'equip_one_key', 'equip_enchant_roll',
                    'equip_directional', 'race_roll'):
        return {}
    if type(before_values) is not dict or type(after_values) is not dict:
        raise ValueError('newbie-events-invalid-equipment-provider')
    _, before_rows = module._provider_rows(before_values.get(13009))
    _, after_rows = module._provider_rows(after_values.get(13009))
    target = transaction['target_id']
    before, after = before_rows.get(target), after_rows.get(target)
    if before is None or after is None or before.get('prefab_id') != after.get('prefab_id'):
        raise ValueError('newbie-events-invalid-equipment-target')
    delta = (_uint(after.get('now_break_level', 0), 'equipment-break')
             - _uint(before.get('now_break_level', 0), 'equipment-break'))
    if delta < 0 or (kind == 'equip_break' and delta != 1):
        raise ValueError('newbie-events-equipment-counter-mismatch')
    if kind not in ('equip_break', 'equip_one_key') and delta:
        raise ValueError('newbie-events-equipment-counter-mismatch')
    condition, amount = None, 0
    if kind in ('equip_break', 'equip_one_key'):
        condition, amount = 201, delta
    elif kind in ('equip_enchant_roll', 'equip_directional'):
        condition, amount = 204, 1
    elif kind == 'race_roll':
        condition, amount = 205, 1
    return {ident: amount for ident, cond, param in _ACTION_ROWS
            if cond == condition and not param and amount}


def daily_claim_increments(task_id, task_type):
    """Call once only after the original task owner marks the claim accepted."""
    _uint(task_id, 'claimed-task-id')
    _uint(task_type, 'claimed-task-type')
    return {ident: 1 for ident, condition, param in _ACTION_ROWS
            if condition == 500 and param == (6, 0) and task_type == 6}


def draw_increments(transaction):
    """Return c700 from an accepted original draw intent's persisted rows.

    Callers must first accept ``h08_draw_queries.Projector.preview``. The
    original intent validator bounds the transaction to draw query kinds and
    checks the execute row count; this function never samples, reads history,
    or counts the later confirmation.
    """
    draw_queries.validate_intent(transaction)
    if transaction['kind'] != 'draw_execute':
        return {}
    amount = len(transaction['request']['rows'])
    return {ident: amount for ident, condition, param in _EVENT_ROWS
            if condition == 700 and param == (0,) and amount}


def shop_increments(transaction):
    """Return c600 once per validated accepted original purchase intent.

    The trusted caller must first accept the owning original projector. This
    helper only recognizes explicit purchase kinds and validates their native
    transaction shape; it does not authorize price, stock, wallet, or grants.
    Current c600 has one native row with need=1, so a multi-item purchase
    intent contributes one event. Refresh/read and currency purchases are
    validated but contribute no shop-purchase fact.
    """
    if type(transaction) is not dict or type(transaction.get('kind')) is not str:
        raise ValueError('newbie-events-invalid-shop-transaction')
    kind = transaction['kind']
    if kind in station_shop.TRANSACTION_KINDS:
        station_shop._validate_transaction(transaction)
        is_purchase = True
    elif kind in configured_shop.TRANSACTION_KINDS:
        configured_shop.validate_intent(transaction)
        is_purchase = True
    elif kind in daily_shop.TRANSACTION_KINDS:
        daily_shop.validate_intent(transaction)
        is_purchase = kind in {'daily_shop_assets_buy', 'daily_shop_buy'}
    elif kind == 'shop_read_mark':
        shop_read_marks.validate_intent(transaction)
        is_purchase = False
    elif kind in {'gold_purchase', 'stamina_purchase'}:
        local_resources._validate_transaction(transaction)
        is_purchase = False
    else:
        raise ValueError('newbie-events-invalid-shop-transaction')
    if not is_purchase:
        return {}
    return {ident: 1 for ident, condition, param in _EVENT_ROWS
            if condition == 600 and param == (0, 0)}


def station_dispatch_increments(transaction):
    """Return c9 only for one validated original station dispatch intent.

    The caller must first accept ``h07_station.Projector.preview``. This helper
    treats finish, skill, unlock, and weekly-reward intents as valid but
    non-dispatch facts. The station domain has no read transaction kind.
    """
    station.validate_intent(transaction)
    if transaction['kind'] != 'station_dispatch':
        return {}
    native = tasks.native_task(160145)
    if (native['condition'] != 9
            or type(native['additional_parameter']) is not str
            or native['additional_parameter'] != ''
            or type(native['need']) is not int
            or native['need'] != 1):
        raise ValueError('newbie-events-station-dispatch-rule-mismatch')
    return {160145: 1}


def dream_star_claim_increments(transaction, before_projector, after_projector):
    """Observe the accepted original six-star claim, never point rewards."""
    weekly_modes.validate_intent(transaction)
    if transaction['kind'] != 'weekly_dream_normal_claim':
        return {}
    if (type(before_projector) is not weekly_modes.Projector
            or type(after_projector) is not weekly_modes.Projector):
        raise ValueError('newbie-events-invalid-dream-claim-proof')
    before = dream_normal.validate(before_projector._dream_normal_state)
    after = dream_normal.validate(after_projector._dream_normal_state)
    target = transaction['target_id']
    expected, _ = dream_normal.claim(before, target)
    if after != expected:
        raise ValueError('newbie-events-dream-claim-state-mismatch')
    if target != 6:
        return {}
    native = tasks.native_task(160195)
    if native['condition'] != 473 or native['additional_parameter'] != [0, 6] or native['need'] != 1:
        raise ValueError('newbie-events-dream-claim-rule-mismatch')
    return {160195: 1}


def _mythic_clear_increments(transaction, before, after, before_values):
    request = transaction['request']
    if transaction['kind'] == 'weekly_normal_complete':
        difficulty, partition, main = weekly_modes.normal_rules.partition(transaction['target_id'])
        previous, current = before._normal_state, after._normal_state
        if (type(previous) is not dict or type(current) is not dict
                or previous['difficulty'] != difficulty or current['difficulty'] != difficulty
                or previous['generation'] != request['generation']
                or current['generation'] != request['generation'] + 1
                or partition not in current['cleared']):
            raise ValueError('newbie-events-mythic-normal-proof-mismatch')
        return {ident: 1 for ident, condition, params in _WEEKLY_BATTLE_ROWS
                if condition == 454 and params[0] == 0 and difficulty >= params[1]
                and params[2] == (2 if main else 1)}

    difficulty = request['difficulty_id']
    previous = weekly_modes.validate_black_zone_provider(before_values.get(44023))
    current = weekly_modes.validate_black_zone_provider(after._provider_updates.get(44023))
    if (previous['now_difficulty'] != difficulty or current['now_difficulty'] != difficulty
            or set(current['clear_list']) - set(previous['clear_list']) - {difficulty}):
        raise ValueError('newbie-events-mythic-omega-proof-mismatch')
    if difficulty in previous['clear_list'] or difficulty not in current['clear_list']:
        return {}
    return {ident: 1 for ident, condition, params in _WEEKLY_BATTLE_ROWS
            if condition == 454 and params[0] == 1 and difficulty >= params[1] and params[2] == 0}


def _dream_clear_increments(transaction, before, after):
    request = transaction['request']
    if transaction['kind'] == 'weekly_dream_normal_complete':
        group = dream_normal.STAGE_TO_GROUP[transaction['target_id']]
        stages = weekly_modes.dream_normal_data.GROUPS[group]['stages']
        difficulty = stages.index(transaction['target_id']) + 1
        previous = dream_normal.validate(before._dream_normal_state)
        current = dream_normal.validate(after._dream_normal_state)
        area = request['area_id']
        row = current['groups'].get(str(group), {})
        if (previous['area_id'] != area or current['area_id'] != area
                or previous['period_id'] != request['period_id'] or current['period_id'] != request['period_id']
                or previous['generation'] != request['generation']
                or current['generation'] != request['generation'] + 1
                or current['use_times'] != previous['use_times'] + 1
                or row.get('finish_stage') != transaction['target_id']):
            raise ValueError('newbie-events-dream-normal-proof-mismatch')
        return {ident: 1 for ident, condition, params in _WEEKLY_BATTLE_ROWS
                if condition == 472 and params[0] == 0 and area >= params[1] and difficulty == params[2]}

    previous = weekly_modes.validate_mode_provider(before._provider)
    current = weekly_modes.validate_mode_provider(after._provider)
    advance = previous['advance_id']
    difficulty = request['diffculty_index']
    target = transaction['target_id']
    old_boss = next((row for row in previous['boss_list'] if row['id'] == target), None)
    new_boss = next((row for row in current['boss_list'] if row['id'] == target), None)
    points = weekly_modes.score_for_selection(target, difficulty, request['affix_index_list'],
                                              request['time_index_list'])
    if (old_boss is None or new_boss is None or current['advance_id'] != advance
            or new_boss['max_point'] != max(old_boss['max_point'], points)
            or after._attempt_generation.get('dream') != before._attempt_generation.get('dream', 0) + 1):
        raise ValueError('newbie-events-dream-advance-proof-mismatch')
    return {ident: 1 for ident, condition, params in _WEEKLY_BATTLE_ROWS
            if condition == 472 and params[0] == 1 and advance >= params[1] and difficulty == params[2]}


def weekly_clear_increments(transaction, before_projector, after_projector, before_values):
    """Read weekly clear facts from the accepted domain transition."""
    weekly_modes.validate_intent(transaction)
    kind = transaction['kind']
    if kind not in WEEKLY_CLEAR_KINDS or transaction['request']['outcome'] != 1:
        return {}
    if (type(before_projector) is not weekly_modes.Projector
            or type(after_projector) is not weekly_modes.Projector or type(before_values) is not dict):
        raise ValueError('newbie-events-weekly-clear-proof-invalid')
    if kind in ('weekly_dream_normal_complete', 'weekly_boss_complete'):
        return _dream_clear_increments(transaction, before_projector, after_projector)
    return _mythic_clear_increments(transaction, before_projector, after_projector, before_values)


def battle_clear_increments(transaction):
    """Return c405 from a validated, preview-accepted battle transaction.

    This reads only the owning original intent fields. The caller must first
    accept its original resource/equipment/joint projector preview; this
    helper does not infer wins from generic queries, failed reports, or any
    historical clear state. Only the frozen chapter-to-native-param mapping
    in ``_BATTLE_C405_CHAPTERS`` can produce a fact.
    """
    if type(transaction) is not dict or type(transaction.get('kind')) is not str:
        raise ValueError('newbie-events-invalid-battle-transaction')
    kind = transaction['kind']
    if kind in resource_battles.TRANSACTION_KINDS:
        module = resource_battles
        rules = resource_battles.rules
    elif kind in equip_battles.TRANSACTION_KINDS:
        module = equip_battles
        rules = equip_battles.rules
    elif kind in {'joint_battle', 'joint_sweep'}:
        module = joint_rotation
        rules = joint_rotation.rules
    else:
        raise ValueError('newbie-events-invalid-battle-transaction')
    module.validate_intent(transaction)
    stage = rules.STAGES.get(transaction['target_id'])
    if type(stage) is not dict:
        raise ValueError('newbie-events-invalid-battle-stage')
    expected_battle_type = (2 if module is resource_battles else
                            9 if module is equip_battles else 8)
    if stage.get('battle_type') != expected_battle_type:
        raise ValueError('newbie-events-invalid-battle-stage')
    chapter_id = stage.get('chapter_id')
    if type(chapter_id) is not int or chapter_id not in _BATTLE_C405_CHAPTERS:
        return {}
    amount = transaction['request']['battle_times']
    return {ident: amount for ident, condition, param in _EVENT_ROWS
            if condition == 405 and chapter_id in param and amount}


def seizure_clear_increments(transaction, before_projector, after_projector):
    """Count one accepted chapter205 victory from the original keyed proof."""
    seizure.validate_intent(transaction)
    if transaction['kind'] != 'seizure_battle_result':
        return {}
    if type(before_projector) is not seizure.Projector or type(after_projector) is not seizure.Projector:
        raise ValueError('newbie-events-invalid-seizure-proof')
    request = transaction['request']
    battle_id = request['battle_id']
    expected = (request['wave_index'], request['elapsed_ms'], request['outcome'], transaction['timestamp'])
    actual = after_projector._settled_battles.get(battle_id)
    if (before_projector._settled_battles.get(battle_id) is not None
            or type(actual) not in (list, tuple)
            or any(type(value) is not int for value in actual) or tuple(actual) != expected):
        raise ValueError('newbie-events-seizure-battle-proof-mismatch')
    if request['outcome'] != 1:
        return {}
    return {ident: 1 for ident, condition, param in _EVENT_ROWS
            if condition == 405 and 205 in param}


def equipment_acquisition_increments(transaction, before_values, after_values):
    """Return c301/c481 from actual new equipment rows after original preview.

    The caller must first accept the original preview for an equipment battle
    or daily-shop asset purchase and pass its exact provider-13009 result.
    This helper never allocates UIDs, replays a battle, reads historical
    ownership, or counts wear/inherit/EXP/race changes. Current
    ``asset_item_use`` choices are validated and explicitly contribute no
    equipment facts because their frozen outputs contain no equipment items.
    """
    if type(transaction) is not dict or type(transaction.get('kind')) is not str:
        raise ValueError('newbie-events-invalid-equipment-acquisition')
    kind = transaction['kind']
    if kind in equip_battles.TRANSACTION_KINDS:
        equip_battles.validate_intent(transaction)
        expected_uids = transaction['request']['new_equip_ids']
    elif kind == 'daily_shop_assets_buy':
        daily_shop.validate_intent(transaction)
        expected_uids = transaction['request']['equipment_uids']
    elif kind == 'asset_item_use':
        item_use.validate_intent(transaction)
        return {}
    else:
        raise ValueError('newbie-events-invalid-equipment-acquisition')

    if type(before_values) is not dict or type(after_values) is not dict:
        raise ValueError('newbie-events-invalid-equipment-provider')
    try:
        _, before_by_uid = equipment._provider_rows(before_values.get(13009))
        _, after_by_uid = equipment._provider_rows(after_values.get(13009))
    except (TypeError, ValueError) as error:
        raise ValueError('newbie-events-invalid-equipment-provider') from error
    before_uids, after_uids = set(before_by_uid), set(after_by_uid)
    if not before_uids.issubset(after_uids):
        raise ValueError('newbie-events-equipment-uid-removed')
    added_uids = after_uids - before_uids
    if added_uids != set(expected_uids):
        raise ValueError('newbie-events-equipment-uid-mismatch')

    five_star_count = 0
    for uid in sorted(added_uids):
        try:
            config, _level, _cap, _owner = equipment._equip_config(after_by_uid[uid])
        except (TypeError, ValueError) as error:
            raise ValueError('newbie-events-invalid-new-equipment') from error
        if config.get('star') == 5:
            five_star_count += 1

    result = {ident: five_star_count for ident, condition, param in _EVENT_ROWS
              if condition == 301 and param == (5,) and five_star_count}
    if (kind == 'equip_sweep'
            and equip_battles.rules.STAGES[transaction['target_id']]['chapter_id'] == 202
            and five_star_count):
        result.update({ident: 1 for ident, condition, param in _EVENT_ROWS
                       if condition == 481 and param == (0,)})
    return result


def _same_typed_value(left, right):
    """Compare JSON-like archive values without Python bool/int equivalence."""
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        if len(left) != len(right):
            return False
        for key, value in left.items():
            matches = [other_value for other_key, other_value in right.items()
                       if type(key) is type(other_key) and key == other_key]
            if len(matches) != 1 or not _same_typed_value(value, matches[0]):
                return False
        return True
    if type(left) is list:
        return (len(left) == len(right)
                and all(_same_typed_value(a, b) for a, b in zip(left, right)))
    return left == right


def favor_gift_increments(transaction, before_archive, after_archive):
    """Return c112 from a validated accepted ordinary archive-gift delta.

    ``favor_gifts.favor_gift`` is the original projection. Its full expected
    archive must match the actual after value exactly, including types. The
    increment comes from persisted gift-count growth, so capped EXP cannot
    hide gifts actually consumed. This does not model inventory debit.
    """
    if (type(transaction) is not dict
            or set(transaction) != {'kind', 'target_id', 'items', 'timestamp'}
            or transaction.get('kind') != 'favor_gift'
            or not _uint(transaction.get('target_id'), 'favor-archive')
            or not _uint(transaction.get('timestamp'), 'favor-time')
            or transaction['timestamp'] == 0
            or type(transaction.get('items')) is not list):
        raise ValueError('newbie-events-invalid-favor-gift')
    archive_id = transaction['target_id']
    try:
        expected = favor_gifts.favor_gift(
            archive_id, before_archive, transaction['items'],
        )
    except (TypeError, ValueError) as error:
        raise ValueError('newbie-events-invalid-favor-gift') from error
    if (type(after_archive) is not dict
            or not _same_typed_value(expected, after_archive)):
        raise ValueError('newbie-events-favor-archive-mismatch')
    try:
        before_counts, _before_representation = favor_gifts._read_gift_counts(
            before_archive.get('gift_list', []),
        )
        after_counts, _after_representation = favor_gifts._read_gift_counts(
            after_archive.get('gift_list', []),
        )
    except (TypeError, ValueError) as error:
        raise ValueError('newbie-events-invalid-favor-archive') from error
    amount = sum(count - before_counts.get(item_id, 0)
                 for item_id, count in after_counts.items())
    if amount < 0:
        raise ValueError('newbie-events-favor-gift-count-regressed')
    return {ident: amount for ident, condition, param in _EVENT_ROWS
            if condition == 112 and param == (0,) and amount}


def validate_user_observation(transaction):
    if (type(transaction) is not dict
            or set(transaction) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or transaction.get('kind') != USER_ACTION_KIND
            or type(transaction.get('target_id')) is not int or transaction['target_id'] != 3
            or type(transaction.get('items')) is not list or transaction['items'] != []
            or type(transaction.get('request')) is not dict
            or set(transaction['request']) != {'command', 'hero_id'}):
        raise ValueError('newbie-events-invalid-user-observation')
    _uint(transaction.get('timestamp'), 'observation-time')
    request = transaction['request']
    if (not transaction['timestamp'] or type(request['command']) is not int
            or request['command'] not in USER_ACTION_COMMANDS
            or not _uint(request['hero_id'], 'observation-hero')):
        raise ValueError('newbie-events-invalid-user-observation')


def user_action_increments(transaction, own):
    validate_user_observation(transaction)
    # Original accepted ownership is required on both Role and Task replay.
    _actor(own, transaction['request']['hero_id'])
    condition = USER_ACTION_COMMANDS[transaction['request']['command']]
    return {ident: 1 for ident, cond, param in _ACTION_ROWS
            if cond == condition and param == (0,)}


def growth_increments(transaction, before_own, after_own, costs):
    if not growth.validate_intent_shape(transaction) or type(costs) is not dict:
        raise ValueError('newbie-events-invalid-growth')
    ident, kind = transaction['target_id'], transaction['kind']
    before, after = _actor(before_own, ident), _actor(after_own, ident)
    for item, amount in costs.items():
        if not _uint(item, 'cost-id'):
            raise ValueError('newbie-events-invalid-cost')
        _uint(amount, 'cost-amount')
    hero_delta = (_uint(after.get('break_level'), 'hero-break')
                  - _uint(before.get('break_level'), 'hero-break'))
    old_weapon, new_weapon = before.get('weapon'), after.get('weapon')
    if type(old_weapon) is not dict or type(new_weapon) is not dict:
        raise ValueError('newbie-events-invalid-weapon')
    weapon_delta = (_uint(new_weapon.get('breakthrough'), 'weapon-break')
                    - _uint(old_weapon.get('breakthrough'), 'weapon-break'))
    if (hero_delta < 0 or weapon_delta < 0
            or (kind == 'hero_break' and hero_delta != 1)
            or (kind == 'weapon_break' and weapon_delta != 1)
            or (kind not in ('hero_break', 'hero_one_key') and hero_delta)
            or (kind not in ('weapon_break', 'weapon_one_key') and weapon_delta)):
        raise ValueError('newbie-events-growth-counter-mismatch')
    result = {}
    for task_id, condition, param in _EVENT_ROWS:
        amount = 0
        if condition == 103 and param == (0,):
            amount = hero_delta
        elif condition == 207 and not param:
            amount = weapon_delta
        elif condition == 350 and len(param) == 1:
            amount = costs.get(param[0], 0)
        if amount:
            result[task_id] = amount
    return result


def servant_refine_increments(transaction, before_values, after_values):
    """Return c209 deltas for one accepted original 46012 refine preview.

    The trusted caller invokes this only after h07_servants.Projector.preview
    has accepted the transaction. The function validates the original intent
    shape and the target's committed provider-stage delta; it neither previews
    the transaction itself nor authorizes or mutates provider or wallet state.
    """
    if (type(transaction) is not dict
            or set(transaction) != {'kind', 'target_id', 'items', 'timestamp', 'request'}):
        raise ValueError('newbie-events-invalid-servant-transaction')
    try:
        servants.validate_intent(transaction)
    except (TypeError, ValueError) as error:
        raise ValueError('newbie-events-invalid-servant-transaction') from error
    if transaction.get('kind') != 'servant_refine':
        raise ValueError('newbie-events-invalid-servant-transaction')

    request = transaction['request']
    uid = request.get('uid')
    if type(uid) is not int or not 1 <= uid <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError('newbie-events-invalid-servant-uid')
    if (type(before_values) is not dict or type(after_values) is not dict
            or type(before_values.get(46011)) is not dict
            or type(after_values.get(46011)) is not dict):
        raise ValueError('newbie-events-invalid-servant-provider')
    try:
        _before_rows, before_by_uid = servants._provider_rows(before_values[46011])
        _after_rows, after_by_uid = servants._provider_rows(after_values[46011])
    except (TypeError, ValueError) as error:
        raise ValueError('newbie-events-invalid-servant-provider') from error
    before_target = before_by_uid.get(uid)
    after_target = after_by_uid.get(uid)
    if before_target is None or after_target is None:
        raise ValueError('newbie-events-invalid-servant-target')

    servant_id = before_target.get('id')
    config = servant_rules.SERVANT_CONFIG.get(servant_id) if type(servant_id) is int else None
    if config is None or after_target.get('id') != servant_id:
        raise ValueError('newbie-events-invalid-servant-target')
    starlevel, servant_type, _race, _exclusive_hero = config
    max_stage = servant_rules.PROMOTE_MAX_BY_STAR.get(starlevel)
    if (servant_type == servant_rules.SLEEP_SERVANT_TYPE or max_stage is None):
        raise ValueError('newbie-events-invalid-servant-target')
    max_stage += 1
    before_stage, after_stage = before_target.get('stage'), after_target.get('stage')
    if (type(before_stage) is not int or type(after_stage) is not int
            or not 1 <= before_stage < max_stage
            or after_stage != before_stage + 1):
        raise ValueError('newbie-events-servant-stage-mismatch')

    if request['refined_type'] == 0:
        donor_uid = request['cost_uid']
        donor = before_by_uid.get(donor_uid)
        if (donor is None or donor.get('id') != servant_id
                or donor_uid in after_by_uid):
            raise ValueError('newbie-events-servant-donor-mismatch')

    if any(param for _task_id, param in _SERVANT_REFINE_ROWS):
        raise ValueError('newbie-events-unsupported-servant-task-parameter')
    return {task_id: 1 for task_id, _param in _SERVANT_REFINE_ROWS}
