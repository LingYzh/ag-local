"""Replay bounded local role transactions and serve archive/trust RPCs.

The save records intent, never caller-selected experience or reward amounts.
Inventory and hero state are recomputed from the bound snapshot and current
client rules before a response is encoded or a transaction is committed.
"""
from __future__ import annotations

from copy import copy
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from hashlib import sha256
import json

from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
from v5_server.business import h07_favor_gifts as favor_rules
from v5_server.business import h07_trust_gifts as trust_rules
from v5_server.business import h07_role_stories as story_rules
from v5_server.business import h07_role_collections as collections
from v5_server.business import h07_role_archive_rules as archive_rules
from v5_server.business import h07_task_rewards as task_rules
from v5_server.business.h09_newbie_v3_events import MODE_COUNTER_KINDS
from v5_server.business import h07_local_resources as resource_rules
from v5_server.business import h07_station_shop as shop_rules
from v5_server.business import h07_mail_attachments as mail_rules
from v5_server.business import h07_character_growth as growth_rules
from v5_server.business import h07_passport as passport_rules
from v5_server.business import h09_local_orders as local_order_rules
from v5_server.business import h07_client_guides as guide_rules
from v5_server.business import h07_gear_rpc as gear_rules
from v5_server.business import h07_mimir_plans as mimir_plan_rules
from v5_server.business import h07_equipment as equipment_rules
from v5_server.business import h08_item_grant_rules as item_grant_rules
from v5_server.business.h09_history import is_history
from v5_server.business import h09_polyhedron_projector as polyhedron_rules
from v5_server.business import h09_pinball_projector as pinball_rules
from . import h09_summer_pub_projector as summer_rules
from . import h09_summer_board_projector as board_rules
from . import h09_autochess_projector as chess_rules
from v5_server.business import h09_vehicle_ball_projector as vehicle_ball_rules
from v5_server.business import h09_kadas_projector as kadas_rules
from v5_server.business import h09_rogue_card_projector as rogue_card_rules
from v5_server.business import h09_rogue_card_rules as rogue_card_context_rules
from v5_server.business import h09_quanzhou_projector as quanzhou_rules
from v5_server.business import h09_rogueteam_projector as rogue_rules
from v5_server.business import h09_ash_projector as ash_rules
from v5_server.business import h09_skuld_projector as skuld_rules
from v5_server.business import h09_osiris_projector as osiris_rules
from v5_server.business import h09_hodur_projector as hodur_rules
from v5_server.business import h09_tower_projector as tower_rules
from v5_server.business import h09_teaching_owner as teaching_rules
from v5_server.business import h09_newbie_v3_projector as newbie_rules
from v5_server.business import h09_core_normal_projector as core_normal
from v5_server.business import h09_core_challenge_projector as core_challenge
from v5_server.business import h09_sphero_projector as sphero_rules

from v5_server.business.h09_rogue_card_rules import TASKS as _rogue_card_task_catalog
ROGUE_CARD_UNROUTED_TASK_REWARD_IDS = frozenset(
    ident for ident, row in _rogue_card_task_catalog.items()
    if any(item_id not in item_grant_rules.ITEM_RULES for item_id, _amount in row['reward']))
if ROGUE_CARD_UNROUTED_TASK_REWARD_IDS:
    raise ValueError('rogue-card-unrouted-task-reward-set-unreviewed')


_UINT32_MAX = 0xFFFFFFFF


def _ash_task_rows(projector):
    from .h09_ash_data import TASKS
    if projector is None:
        return []
    return [deepcopy(projector.tasks[ident]) for ident in sorted(TASKS) if ident in projector.tasks]


def _osiris_task_rows(projector):
    from .h09_osiris_data import TASKS
    if projector is None:
        return []
    return [deepcopy(projector.tasks[ident]) for ident in sorted(TASKS) if ident in projector.tasks]


def _hodur_task_rows(projector):
    from .h09_hodur_tasks import TASK_IDS
    if projector is None:
        return []
    return [deepcopy(projector.tasks[ident]) for ident in sorted(TASK_IDS) if ident in projector.tasks]


def _tower_task_rows(projector):
    from .h09_tower_tasks import TASK_IDS
    from .h07_task_rewards import MODERN_NEWBIE_TASK_IDS
    if projector is None:
        return []
    return [deepcopy(projector.tasks[ident])
            for ident in sorted(TASK_IDS | MODERN_NEWBIE_TASK_IDS) if ident in projector.tasks]


def _teaching_task_rows(projector):
    from .h09_teaching_tasks import TASK_IDS
    from .h07_task_rewards import MODERN_NEWBIE_TASK_IDS
    if projector is None:
        return []
    return [deepcopy(projector.tasks[ident])
            for ident in sorted(TASK_IDS | MODERN_NEWBIE_TASK_IDS) if ident in projector.tasks]


def core_normal_task_projection(projector):
    if not isinstance(projector, task_rules.TaskProjector):
        _fail('core-normal-task-owner-invalid')
    return {
        'best_alpha': projector.core_normal_fact(),
        'rows': [deepcopy(projector.tasks[ident])
                 for ident in sorted(task_rules.CORE_NORMAL_C495_TASK_IDS)
                 if ident in projector.tasks],
    }


def _skuld_task_rows(projector):
    from .h09_skuld_data import TASKS
    if projector is None:
        return []
    return [deepcopy(projector.tasks[ident]) for ident in sorted(TASKS) if ident in projector.tasks]


def _newbie_task_rows(projector):
    from .h09_newbie_v3_adapter import task_rows
    return task_rows(projector)


RULES_SHA256 = sha256(json.dumps(
    {"trust": trust_rules.RULES_SHA256, "favor": favor_rules.RULES_SHA256,
     "stories": story_rules.RULES_SHA256, "archive": archive_rules.RULES_SHA256,
     "tasks": task_rules.RULES_SHA256, "resources": resource_rules.RULES_SHA256,
     "fresh_task_time": "policy10 zero seed: bound creation lower limit for claims; actual authenticated login adopts day/week DTO once; inherited unknown clock remains refused",
     "station_shop": shop_rules.RULES_SHA256, "mail": mail_rules.RULES_SHA256,
     "growth": growth_rules.RULES_SHA256, "passport": passport_rules.RULES_SHA256,
     "hero_star": growth_rules.star_rules.RULES_SHA256,
     "mail_delete": mail_rules.DELETE_RULES_SHA256,
     "mimir_apply": mimir_plan_rules.APPLY_RULES_SHA256,
     "equip_unload_all": equipment_rules.EQUIP_UNLOAD_ALL_RULES_SHA256,
     "weak_guides": guide_rules.RULES_SHA256,
     "item_grants": item_grant_rules.RULES_SHA256,
     "local_orders": local_order_rules.RULES_SHA256,
     "wallet_wire_maximum": {"15009": 0x7FFFFFFF, "17009": _UINT32_MAX},
     "gear": {module.__name__: module.RULES_SHA256 for module in gear_rules.modules()}},
    sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code):
    raise ValueError(code)


def _rogue_task_rows(projector):
    from v5_server.business.h09_rogueteam_task_data import TASK_IDS
    return [deepcopy(projector.tasks[ident]) for ident in TASK_IDS if ident in projector.tasks]

def _rogue_card_task_rows(projector):
    from v5_server.business.h09_rogue_card_task_rules import select_rows
    if projector is None:
        return []
    return select_rows(projector.tasks)


def _rogue_achievement_rows(provider):
    from v5_server.business.h09_rogueteam_task_data import ACHIEVEMENT_IDS
    if provider is None:
        return []
    if type(provider) is not dict or type(provider.get('achievement_list')) is not list:
        _fail('rogueteam-achievement-provider-invalid')
    result = []
    for row in provider['achievement_list']:
        if type(row) is not dict or type(row.get('id')) is not int:
            _fail('rogueteam-achievement-row-invalid')
        if row['id'] in ACHIEVEMENT_IDS:
            if any(field not in row for field in ('progress', 'complete_flag', 'achieve_time')):
                _fail('rogueteam-achievement-row-invalid')
            result.append({field: deepcopy(row[field]) for field in
                           ('id', 'progress', 'complete_flag', 'achieve_time')})
    return sorted(result, key=lambda row: row['id'])


_PROFICIENCY_BATTLES = frozenset({
    'chapter_mainline_clear', 'resource_battle', 'equip_battle', 'joint_battle',
    core_normal.KIND, core_challenge.KIND,
})


def validate_proficiency_transaction(tx):
    if (type(tx) is not dict or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or tx['kind'] != 'hero_proficiency' or tx['items'] != []
            or type(tx['target_id']) is not int or tx['target_id'] <= 0
            or type(tx['timestamp']) is not int or not 1 <= tx['timestamp'] <= _UINT32_MAX):
        _fail('hero-proficiency-invalid')
    req = tx['request']
    if (type(req) is not dict or set(req) != {'battle_kind', 'battle_id', 'hero_ids', 'battle_times'}
            or req['battle_kind'] not in _PROFICIENCY_BATTLES
            or type(req['battle_id']) is not int or not 1 <= req['battle_id'] <= 0xffffffffffffffff
            or type(req['battle_times']) is not int or not 1 <= req['battle_times'] <= 100
            or type(req['hero_ids']) is not list or not 1 <= len(req['hero_ids']) <= 3
            or any(type(hero) is not int or hero <= 0 for hero in req['hero_ids'])
            or len(set(req['hero_ids'])) != len(req['hero_ids'])):
        _fail('hero-proficiency-invalid')


def validate_proficiency_pair(battle, tx, *, core_normal_state=None):
    validate_proficiency_transaction(tx)
    if type(battle) is not dict or battle.get('kind') not in _PROFICIENCY_BATTLES:
        _fail('hero-proficiency-battle-invalid')
    request = battle.get('request')
    kind = battle['kind']
    paired = tx['request']
    if (type(request) is not dict or kind != paired['battle_kind']
            or battle.get('target_id') != tx['target_id'] or battle.get('timestamp') != tx['timestamp']):
        _fail('hero-proficiency-battle-invalid')
    if kind in (core_normal.KIND, core_challenge.KIND):
        body = request.get('body')
        expected_action = 'result' if kind == core_normal.KIND else 'settle'
        expected_outcome = 1 if kind == core_normal.KIND else 'clear'
        if (request.get('action') != expected_action or type(body) is not dict
                or body.get('battle_id') != paired['battle_id']
                or body.get('outcome') != expected_outcome
                or paired['battle_times'] != 1):
            _fail('hero-proficiency-battle-invalid')
        if kind == core_challenge.KIND:
            if body.get('hero_ids') != paired['hero_ids']:
                _fail('hero-proficiency-battle-invalid')
        elif body.get('hero_ids') is not None and body.get('hero_ids') != paired['hero_ids']:
            _fail('hero-proficiency-battle-invalid')
        if kind == core_normal.KIND and core_normal_state is not None:
            resolution = core_normal_state.get('last_resolution')
            if (type(resolution) is not dict or resolution.get('battle_id') != paired['battle_id']
                    or resolution.get('outcome') != expected_outcome
                    or resolution.get('hero_ids') != paired['hero_ids']):
                _fail('hero-proficiency-battle-invalid')
        return
    if (request.get('battle_id') != paired['battle_id']
            or request.get('hero_ids') != paired['hero_ids']
            or (1 if kind == 'chapter_mainline_clear' else request.get('battle_times')) != paired['battle_times']
            or (kind == 'chapter_mainline_clear' and request.get('outcome') != 1)):
        _fail('hero-proficiency-battle-invalid')


def proficiency_transaction(battle, *, hero_ids=None):
    request = battle.get('request', {})
    kind = battle.get('kind')
    if kind in (core_normal.KIND, core_challenge.KIND):
        body = request.get('body') if type(request) is dict else None
        action = 'result' if kind == core_normal.KIND else 'settle'
        outcome = 1 if kind == core_normal.KIND else 'clear'
        if (request.get('action') != action or type(body) is not dict
                or body.get('outcome') != outcome):
            return None
        if kind == core_challenge.KIND:
            battle_heroes = body.get('hero_ids')
            if hero_ids is not None and hero_ids != battle_heroes:
                return None
            hero_ids = battle_heroes
        elif hero_ids is None:
            hero_ids = body.get('hero_ids')
        battle_id = body.get('battle_id')
        battle_times = 1
    elif kind in _PROFICIENCY_BATTLES:
        hero_ids = request.get('hero_ids')
        battle_id = request.get('battle_id')
        battle_times = 1 if kind == 'chapter_mainline_clear' else request.get('battle_times')
    else:
        return None
    if not hero_ids:
        return None
    tx = {'kind': 'hero_proficiency', 'target_id': battle['target_id'], 'items': [],
          'timestamp': battle['timestamp'], 'request': {'battle_kind': battle['kind'],
          'battle_id': battle_id, 'hero_ids': list(hero_ids), 'battle_times': battle_times}}
    validate_proficiency_pair(battle, tx)
    return tx


def _archive_for(own, hero_id):
    archive_id = next((aid for aid, forms in ARCHIVE_HERO_IDS.items() if hero_id in forms), None)
    return next((row for row in own.get("archives", []) if row.get("archive_id") == archive_id), None)


def _settle_human_canteen(now, values, projectors, balances, sources, own):
    """Settle just the home-related candidate overlays, never other providers."""
    from v5_server.business import h08_canteen_business as business_rules, h08_canteen_claim as claim_rules, h08_dorm_preferences as dorm_rules
    business = projectors.get(business_rules.REPLAY_KEY)
    if business is None or getattr(business, '_human_state', None) is None:
        return
    relevant = {business_rules.REPLAY_KEY, claim_rules.REPLAY_KEY, dorm_rules.REPLAY_KEY, 58001, 58003, 58169}
    selected = {key: obj for key, obj in projectors.items()
                if key in relevant or getattr(obj, '_command', None) in (58001, 58003, 58169)}
    context = {key: values[key] for key in (0, 10503, 58001, 58003, 58169) if key in values}
    context = gear_rules.replay_provider_values(context, selected)
    home = context.get(58001)
    changes = business.advance_human(now, balances, sources, home, own)
    if changes:
        claim = projectors.get(claim_rules.REPLAY_KEY)
        if claim is None:
            claim = claim_rules.Projector(context)
            projectors[claim_rules.REPLAY_KEY] = claim
        claim.apply_canteen_work_fatigue(home, changes)


def observe_human_canteen_claim(now, values, projectors, balances, sources, own):
    """Clone and settle only human-canteen home state to observe current claim.

    Never renders unrelated providers, never traverses history, and never mutates
    the caller's confirmed projectors, values, balances, or sources.
    """
    from v5_server.business import (
        h08_canteen_business as business_rules,
        h08_canteen_claim as claim_rules,
        h08_dorm_preferences as dorm_rules,
    )
    if type(projectors) is not dict:
        return None
    business = projectors.get(business_rules.REPLAY_KEY)
    if business is None or getattr(business, '_human_state', None) is None:
        return None
    relevant = {business_rules.REPLAY_KEY, claim_rules.REPLAY_KEY, dorm_rules.REPLAY_KEY, 58001, 58003, 58169}
    scoped_projectors = {
        key: deepcopy(obj)
        for key, obj in projectors.items()
        if key in relevant or getattr(obj, '_command', None) in (58001, 58003, 58169)
    }
    scoped_values = {
        key: deepcopy(values[key])
        for key in (0, 10503, 58001, 58003, 58169)
        if key in values
    }
    scoped_balances = dict(balances)
    scoped_sources = dict(sources)
    _settle_human_canteen(now, scoped_values, scoped_projectors, scoped_balances, scoped_sources, own)
    claim = scoped_projectors.get(claim_rules.REPLAY_KEY)
    if claim is None:
        context = gear_rules.replay_provider_values(scoped_values, scoped_projectors)
        if type(context.get(58001)) is dict:
            claim = claim_rules.Projector(context)
    if claim is not None:
        claim.advance(now)
    return claim


def allowed_role_targets(own):
    from v5_server.business.h08_item_grants import task_instance_rewards, task_provider_rewards
    own = deepcopy(own)
    favor_rules.ensure_owned_archives(own)
    owned_heroes = {
        row["hero_base_info"]["id"] for row in own.get("hero_info_list", [])
        if row.get("unlock") == 1
    }
    heroes = owned_heroes & trust_rules.supported_hero_ids()
    owned_favor_archives = {
        archive_id
        for archive_id, forms in ARCHIVE_HERO_IDS.items()
        if archive_id in favor_rules.supported_archive_ids()
        and owned_heroes.intersection(forms)
        and any(row.get("archive_id") == archive_id for row in own.get("archives", []))
    }
    pictures = collections.allowed_picture_targets(own)
    return {
        "trust_gift": heroes,
        "trust_upgrade": heroes,
        "favor_gift": owned_favor_archives,
        "picture_view": pictures,
        "picture_reward": pictures,
        "super_story_read": {story for story, rule in story_rules.SUPER_STORY_PICTURES.items()
                             if rule[0] in owned_favor_archives},
        "hero_story_reward": owned_heroes & set(archive_rules.HERO_STORY_REWARDS),
        "archive_wallpaper_hero": owned_heroes,
        "newbie_task_observation": {3},
        "task_instance_reward": {task_id for task_id in task_rules.TASK_RULES
                                 if task_id not in ROGUE_CARD_UNROUTED_TASK_REWARD_IDS
                                 and task_instance_rewards(task_id)},
        "task_provider_reward": {task_id for task_id in task_rules.TASK_RULES
                                 if task_id not in ROGUE_CARD_UNROUTED_TASK_REWARD_IDS
                                 and task_provider_rewards(task_id)},
        "task_activity_reward": set(task_rules.ACTIVITY_BOX_TARGETS),
        **resource_rules.allowed_resource_targets(),
        **shop_rules.allowed_shop_targets(),
        **growth_rules.allowed_growth_targets(own),
    }


def project_role_transactions(values, settings, now, balances, sources, *, navigation_catalog=None,
                              provider_overlays=None, checkpoint=None, provider_commands=None,
                              private_projectors=None, transition_observer=None, checkpoint_only=False,
                              mainline_store=None):
    """Return a fresh own-account value, inventory, and per-row derived rewards."""
    balances, sources = dict(balances), dict(sources)
    initial_balances, initial_sources = dict(balances), dict(sources)
    ledger = settings.get("role_transactions", [])
    if not is_history(ledger) or (type(ledger) is list and len(ledger) > 1024):
        _fail("role-transaction-ledger-invalid")
    prior_time = 0
    row_rewards = []
    pictures = None
    task_projector = None
    resource_projector = None
    shop_projector = None
    mail_projector = None
    passport_projector = None
    guide_seen = None
    gear_projectors = {}
    context = None
    restored = None
    offset = 0
    detached_public_own = False
    state_fields = ("own", "balances", "sources", "prior_time", "row_rewards", "pictures",
                    "task_projector", "resource_projector", "shop_projector", "mail_projector",
                    "passport_projector", "guide_seen", "gear_projectors")
    if checkpoint is not None:
        # Mail read/collection state only drives navigation UI metadata. It
        # does not affect role replay; command 30001 is a mail-summary overlay.
        context_values = {key: value for key, value in values.items() if key != 30001}
        context_settings = {key: value for key, value in settings.items()
                            if key not in ("role_transactions", "revision",
                                           "mail_reads", "mail_collection")}
        context = {"values": context_values, "settings": context_settings,
                   "balances": balances, "sources": sources, "catalog": id(navigation_catalog),
                   "rules": RULES_SHA256}
        # Context balances must remain the initial wallet, not the replay wallet.
        context["balances"], context["sources"] = dict(balances), dict(sources)
        if checkpoint_only:
            restored = checkpoint.restore(context, ledger, now, private_candidate=True, skip_completed=True)
            if restored is not None and restored[0] is None:
                return
        else:
            restored = checkpoint.restore(context, ledger, now, read_only=True)
        if restored is not None:
            state, offset = restored
            if offset == len(ledger) and not checkpoint_only:
                # A read of the already validated prefix needs only detached
                # public outputs and small period-aware station/resource views.
                # Do not clone every historical business projector merely to
                # inspect the current wallet before applying the next request.
                state = {
                    **state,
                    "own": gear_rules.clone_json_provider(state["own"]),
                    "balances": dict(state["balances"]),
                    "sources": dict(state["sources"]),
                    "row_rewards": deepcopy(state["row_rewards"]),
                    "gear_projectors": {key: copy(projector) for key, projector
                                        in state["gear_projectors"].items()},
                    "resource_projector": deepcopy(state["resource_projector"]),
                }
                detached_public_own = True
            elif not checkpoint_only:
                state = deepcopy(state, checkpoint._readonly_memo(state))
            (own, balances, sources, prior_time, row_rewards, pictures, task_projector,
             resource_projector, shop_projector, mail_projector, passport_projector,
             guide_seen, gear_projectors) = (state[key] for key in state_fields)
    if restored is None:
        # A matching checkpoint already owns the normalized role and picture
        # state. Build seed copies only when cold replay actually needs them.
        own = deepcopy(values[14009])
        favor_rules.ensure_owned_archives(own)
        archive_rules.sync_archive_unlocks(own)
        pictures = collections.initial_picture_state(values)
        achievement_seed = values.get(53001)
        clock_seed = values.get(10503)
        seed_timestamp = clock_seed.get("timestamp") if type(clock_seed) is dict else None
        if (type(achievement_seed) is dict and type(seed_timestamp) is int
                and 1 <= seed_timestamp <= min(now, _UINT32_MAX)):
            from v5_server.business import h08_achievement
            projector = h08_achievement.Projector(values)
            if projector._provider is not None:
                projector.observe_owned(own, seed_timestamp)
                gear_projectors[h08_achievement.PROVIDER_COMMAND] = projector
    observation_cache = None
    observation_key = None
    observation_trace = None
    if checkpoint is not None and offset == 0 and restored is None and len(ledger) >= task_rules._TASK_OBSERVATION_MIN_LEDGER:
        try:
            observation_key = task_rules._task_observation_key(values, ledger, RULES_SHA256)
        except (TypeError, ValueError, OverflowError, RecursionError):
            pass
        else:
            observation_cache = getattr(checkpoint, "_task_observation_cache", None)
            if observation_cache is None:
                observation_cache = task_rules.TaskObservationCache()
                checkpoint._task_observation_cache = observation_cache
            entry = observation_cache.get(observation_key)
            # A hit is usable only at or after the validated ledger boundary.
            if entry is not None and entry[3] <= now:
                observation_trace = task_rules.TaskObservationTrace(entry)
            else:
                observation_trace = task_rules.TaskObservationTrace()

    from v5_server.business.h08_oath_story_read_rules import WEEKLY_WIN_KINDS
    from v5_server.business import h09_warchess
    if any(type(tx) is dict and tx.get('kind') in h09_warchess.TRANSACTION_KINDS
           for tx in getattr(ledger, 'pending', ())):
        observation_trace = None

    def observe_task(transaction):
        if observation_trace is None:
            task_projector.observe_transaction(transaction)
        else:
            observation_trace.observe(task_projector, transaction)

    def observe_oath(transaction):
        from v5_server.business import h08_oath_story_reads as oath
        oath_key = gear_rules.projector_key(oath)
        oath_values = gear_rules.replay_provider_values(values, gear_projectors)
        oath_values[14009] = own
        if oath_values.get(14501) is None and oath_values.get(0) != {'fresh_policy_version': 10}:
            return
        current_oath = gear_projectors.get(oath_key)
        candidate_oath = deepcopy(current_oath) if isinstance(current_oath, oath.Projector) else oath.Projector(oath_values)
        if oath.observe_accepted_event(candidate_oath, transaction, own, oath_values):
            gear_projectors[oath_key] = candidate_oath
            gear_rules.accept_provider_updates(oath, candidate_oath, gear_projectors)

    for transaction_position, transaction in enumerate(ledger[offset:], offset + 1):
        polyhedron = gear_projectors.get(polyhedron_rules.REPLAY_KEY)
        if type(polyhedron) is polyhedron_rules.Projector:
            polyhedron.reconcile_wallet(balances, sources)
        if type(transaction) is not dict:
            _fail("role-transaction-invalid")
        # v2 food and fatigue settle before every accepted fact, including
        # special battle/grant branches that return early below.
        from v5_server.business import h08_canteen_business
        current_business = gear_projectors.get(h08_canteen_business.REPLAY_KEY)
        if current_business is not None and getattr(current_business, '_human_state', None) is not None:
            timestamp = transaction.get('timestamp')
            if type(timestamp) is not int or not 1 <= timestamp <= min(now, _UINT32_MAX) or timestamp < prior_time:
                _fail('role-transaction-time-invalid')
            _settle_human_canteen(timestamp, values, gear_projectors, balances, sources, own)
        if transaction.get('kind') == 'chapter_map_advance':
            from v5_server.business.h08_chapter_v2_map import validate_advance_chain
            validate_advance_chain(ledger[transaction_position - 3] if transaction_position > 2 else None,
                ledger[transaction_position - 2] if transaction_position > 1 else None, transaction)
        if transaction.get('kind') == 'pt_scroll_mainline_clear':
            from . import h09_pt_scroll
            h09_pt_scroll.validate_mainline_chain(ledger, transaction_position)
        if (transaction.get('kind') == 'chapter_mainline_clear'
                and transaction.get('target_id') == 1030106
                and transaction.get('request', {}).get('first_clear') is True):
            from v5_server.business.h08_item_grants import validate_mainline_instance_pair
            validate_mainline_instance_pair(transaction,
                ledger[transaction_position] if transaction_position < len(ledger) else None)
        if transaction.get('kind') == 'mainline_instance_reward':
            from v5_server.business import h08_item_grants
            h08_item_grants.validate_mainline_instance_pair(
                ledger[transaction_position - 2] if transaction_position > 1 else None, transaction)
            timestamp = transaction['timestamp']
            if timestamp > now or timestamp < prior_time:
                _fail('role-transaction-time-invalid')
            prior_time = timestamp
            gear_values = gear_rules.replay_provider_values(values, gear_projectors)
            granted = h08_item_grants.grant_rewards(own, gear_values, transaction['items'], timestamp,
                equipment_uids=transaction['request']['equipment_uids'])
            own = granted.own
            for command, provider in granted.provider_updates.items():
                gear_projectors[command] = gear_rules._GrantedProvider(command, provider)
            row_rewards.append(deepcopy(transaction['items']))
            continue
        if transaction.get('kind') == 'hero_proficiency':
            if transaction_position < 2:
                _fail('hero-proficiency-battle-invalid')
            preceding = ledger[transaction_position - 2]
            core_normal_state = None
            if type(preceding) is dict and preceding.get('kind') == core_normal.KIND:
                owner = gear_projectors.get(core_normal.REPLAY_KEY)
                core_normal_state = getattr(owner, '_state', None)
                if not isinstance(owner, core_normal.Projector) or type(core_normal_state) is not dict:
                    _fail('hero-proficiency-battle-invalid')
            validate_proficiency_pair(preceding, transaction, core_normal_state=core_normal_state)
            timestamp = transaction['timestamp']
            if timestamp > now or timestamp < prior_time:
                _fail('role-transaction-time-invalid')
            prior_time = timestamp
            for hero_id in transaction['request']['hero_ids']:
                matches = [row for row in own.get('hero_info_list', [])
                           if type(row) is dict and type(row.get('hero_base_info')) is dict
                           and row['hero_base_info'].get('id') == hero_id and row.get('unlock') == 1]
                if len(matches) != 1:
                    _fail('hero-proficiency-hero-invalid')
                row = matches[0]
                current = row.get('clear_times', 0)
                if type(current) is not int or current < 0:
                    _fail('hero-proficiency-value-invalid')
                if current < 100:
                    row['clear_times'] = min(100, current + transaction['request']['battle_times'])
            row_rewards.append([])
            observe_oath(transaction)
            continue
        # Business consumes ingredients at each ledger boundary, before any
        # other domain can spend or grant the same inventory.
        from v5_server.business import h08_canteen_business
        business_key = h08_canteen_business.REPLAY_KEY
        business = gear_projectors.get(business_key)
        if business is not None:
            timestamp = transaction.get("timestamp")
            if type(timestamp) is not int or not 1 <= timestamp <= min(now, _UINT32_MAX) or timestamp < prior_time:
                _fail("role-transaction-time-invalid")
            if getattr(business, '_human_state', None) is None:
                business.advance_inventory(timestamp, balances, sources)
        gear_module = gear_rules.module_for_kind(transaction.get("kind"))
        if gear_module is not None:
            gear_rules.validate_transaction(transaction)
            timestamp = transaction["timestamp"]
            if type(timestamp) is not int or not 1 <= timestamp <= min(now, _UINT32_MAX) or timestamp < prior_time:
                _fail("role-transaction-time-invalid")
            prior_time = timestamp
            key = gear_rules.projector_key(gear_module)
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            if transaction['kind'] in polyhedron_rules.TRANSACTION_KINDS:
                relevant = {15009, 17009, 18001, polyhedron_rules.REPLAY_KEY}
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in relevant or getattr(projector, '_command', None) in (15009, 17009, 18001)}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in ash_rules.TRANSACTION_KINDS:
                from .h08_activity_point_rewards import REPLAY_KEY as point_key
                relevant = {ash_rules.REPLAY_KEY, point_key, 12119, 60201, 15009, 17009, 17007}
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in relevant or getattr(projector, '_command', None) in (12119, 60201, 15009, 17009, 17007)}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in osiris_rules.TRANSACTION_KINDS:
                relevant = {osiris_rules.REPLAY_KEY, 32009, 15009, 17009, 17007}
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in relevant or getattr(projector, '_command', None) in (32009, 15009, 17009, 17007)}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in hodur_rules.TRANSACTION_KINDS:
                relevant = {hodur_rules.REPLAY_KEY, 15009, 17009, 17007}
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in relevant or getattr(projector, '_command', None) in (15009, 17009, 17007)}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] == teaching_rules.KIND:
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in (47003, 15009) or getattr(projector, '_command', None) == 15009}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] == core_normal.KIND:
                relevant = {key, 15009, 17009, 32009}
                if transaction.get('request', {}).get('action') == 'result':
                    relevant.add(53001)
                selected = {ident: projector for ident, projector in gear_projectors.items()
                            if ident in relevant or getattr(projector, '_command', None) in relevant}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] == core_challenge.KIND:
                gear_values = dict(values)
            elif transaction['kind'] in tower_rules.TRANSACTION_KINDS:
                relevant = {tower_rules.REPLAY_KEY, 13009, 32009, 46011, 15009, 17009, 17007}
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in relevant or getattr(projector, '_command', None) in (13009, 32009, 46011, 15009, 17009, 17007)}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in newbie_rules.TRANSACTION_KINDS:
                relevant = {newbie_rules.REPLAY_KEY, 32009, 46011, 15009, 17009, 17007}
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in relevant or getattr(projector, '_command', None) in (32009, 46011, 15009, 17009, 17007)}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in skuld_rules.TRANSACTION_KINDS:
                relevant = {skuld_rules.REPLAY_KEY, 24043, 32009, 15009, 17009, 17007}
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in relevant or getattr(projector, '_command', None) in (24043, 32009, 15009, 17009, 17007)}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in pinball_rules.TRANSACTION_KINDS:
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in {89401, pinball_rules.REPLAY_KEY}
                    or getattr(projector, '_command', None) == 89401}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in vehicle_ball_rules.TRANSACTION_KINDS:
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in {vehicle_ball_rules.PROVIDER_COMMAND, vehicle_ball_rules.REPLAY_KEY}
                    or getattr(projector, '_command', None) == vehicle_ball_rules.PROVIDER_COMMAND}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in quanzhou_rules.TRANSACTION_KINDS:
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in {*quanzhou_rules.PROVIDER_COMMANDS, quanzhou_rules.REPLAY_KEY}
                    or getattr(projector, '_command', None) in quanzhou_rules.PROVIDER_COMMANDS}
                gear_values = gear_rules.replay_provider_values(values, selected)
            elif transaction['kind'] in kadas_rules.TRANSACTION_KINDS:
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in {kadas_rules.PROVIDER_COMMAND, kadas_rules.REPLAY_KEY}
                    or getattr(projector, '_command', None) == kadas_rules.PROVIDER_COMMAND}
                gear_values = gear_rules.replay_provider_values(values, selected)
                source_context = values.get(-91) if type(values.get(-91)) is dict else {}
                save_id = (checkpoint.runtime.store.save_id if getattr(checkpoint, 'strict', False)
                           else source_context.get('save_id'))
                gear_values[-91] = kadas_rules.context_for_rows(save_id, task_projector.tasks)
            elif transaction['kind'] in rogue_card_rules.TRANSACTION_KINDS:
                selected = {key: projector for key, projector in gear_projectors.items()
                    if key in {rogue_card_rules.PROVIDER_COMMAND, rogue_card_rules.REPLAY_KEY}
                    or getattr(projector, '_command', None) == rogue_card_rules.PROVIDER_COMMAND}
                gear_values = gear_rules.replay_provider_values(values, selected)
            else:
                gear_values = gear_rules.replay_provider_values(values, gear_projectors)
            if transaction['kind'] in {
                    'pt_scroll_login', 'pt_scroll_battle', 'pt_scroll_ticket_claim',
                    'pt_scroll_mainline_clear'}:
                if mainline_store is not None:
                    from . import h09_pt_scroll
                    gear_values = h09_pt_scroll.with_mainline_clear_context(
                        gear_values, mainline_store, timestamp, transaction_position)
            if transaction['kind'] == 'return_resource_retrieve' and 'credit_task' in transaction['request']:
                task = task_projector.tasks.get(60401)
                if (not task or not task['complete_flag'] or task['expired_timestamp'] != transaction['request']['window_end']):
                    _fail('return-retrieval-credit-missing')
            wallet_sources = (sources if transaction["kind"] in {
                "configured_shop_purchase", "daily_shop_assets_buy", "asset_item_use",
                "trust_gift_exchange", "module_material_resolve", "weapon_module_upgrade", "servant_decompose", "servant_merge",
                "item_exchange",
                "accumulate_sign_reward", "canteen_task_claim", "rhythm_game_settlement", "return_sign_claim", "return_resource_retrieve",
                *h08_canteen_business.TRANSACTION_KINDS,
                "equip_decompose",
                "diamond_exchange",
                "total_recharge_claim", "total_recharge_append", "version_recharge_claim",
                "relation_story_reward",
                "newbie_level_reward",
                "activity_point_reward",
                "skin_story_reward", "draw_execute", "big_month_card_daily", "big_month_card_purchase", "resident_music_claim", "weekly_normal_claim", "weekly_dream_normal_claim", "newbie_sign_claim", "newbie_paid_claim", "dorm_open", "dorm_deploy", "dorm_recall", "dorm_gift", "dorm_layout_save", "dorm_template_mutation", "dorm_room_positions",
                *h09_warchess.TRANSACTION_KINDS,
                *polyhedron_rules.TRANSACTION_KINDS,
                *rogue_card_rules.TRANSACTION_KINDS,
                *rogue_rules.TRANSACTION_KINDS,
                *ash_rules.TRANSACTION_KINDS,
                *skuld_rules.TRANSACTION_KINDS,
                *osiris_rules.TRANSACTION_KINDS,
                *hodur_rules.TRANSACTION_KINDS,
                *vehicle_ball_rules.TRANSACTION_KINDS, *summer_rules.TRANSACTION_KINDS, *board_rules.TRANSACTION_KINDS, *chess_rules.TRANSACTION_KINDS, *quanzhou_rules.TRANSACTION_KINDS, *sphero_rules.TRANSACTION_KINDS,
                *tower_rules.TRANSACTION_KINDS,
                teaching_rules.KIND,
                'core_normal_v1',
                *newbie_rules.TRANSACTION_KINDS,
            } else None)
            gear_values = gear_rules.preview_values_with_balances(gear_values, balances, wallet_sources)
            from . import h09_cultivate_hero as cultivate_hero
            if transaction['kind'] == cultivate_hero.DAILY_KIND:
                from .h09_cultivate_adapter import daily_point_provider
                gear_values[12119] = daily_point_provider(task_projector)
            if transaction['kind'] in rogue_card_rules.TRANSACTION_KINDS:
                gear_values[28001] = {'assignment_list': _rogue_card_task_rows(task_projector)}
            if transaction['kind'] in rogue_rules.TRANSACTION_KINDS:
                # Bind one mode intent to its actual current shared task rows,
                # using 77 fixed lookups rather than scanning a lifetime index.
                gear_values[28001] = {'assignment_list': _rogue_task_rows(task_projector)}
            if (transaction['kind'] == 'newbie_paid_claim' and transaction['target_id'] == 3
                    and passport_projector is not None and type(passport_projector.status) is dict):
                gear_values[34031] = deepcopy(passport_projector.status)
                passport_week = getattr(passport_projector, '_weekly_state', None)
                if passport_week is not None and timestamp > passport_week['premium_until']:
                    gear_values[34031]['pay_level'] = 0
            if task_projector.user_level is not None and type(values.get(12009)) is dict:
                gear_values[12009] = dict(values[12009], user_level=task_projector.user_level)
            if task_projector.total_exp is not None and type(values.get(23009)) is dict:
                account_provider = gear_values.get(23009)
                if type(account_provider) is not dict:
                    account_provider = values[23009]
                gear_values[23009] = dict(account_provider, total_exp=task_projector.total_exp)
            # Multiple domains can update the same provider (equipment growth
            # and enchantment). Always start from the previous complete value.
            if key not in gear_projectors or not isinstance(gear_projectors[key], gear_module.Projector):
                gear_projectors[key] = gear_rules.replay_projector(gear_module, gear_values)
            if getattr(checkpoint, 'strict', False):
                checkpoint.runtime.bind_projector(gear_module,gear_projectors[key])
            core_result = (transaction['kind'] == core_normal.KIND
                           and transaction.get('request', {}).get('action') == 'result')
            observe_transition = (transition_observer is not None and transaction['kind'] in {
                'canteen_task_claim','canteen_business_claim','canteen_human_claim','canteen_human_settlement','expired_material_claim','seizure_reward',
                'chapter_story_replay','chapter_battle','chapter_mainline_clear',
                'resource_battle','resource_sweep','equip_battle','equip_sweep',
                'joint_battle','joint_sweep','station_finish',
                'oath_create','oath_task_claim','draw_execute','draw_confirm','dorm_open','big_month_card_daily','resident_music_claim','weekly_normal_claim','newbie_sign_claim','newbie_paid_claim','skin_limited_draw','oath_limited_draw', *MODE_COUNTER_KINDS,
                'core_normal_v1', core_challenge.KIND, *h09_warchess.TRANSACTION_KINDS, *polyhedron_rules.TRANSACTION_KINDS,
                *pinball_rules.TRANSACTION_KINDS, *vehicle_ball_rules.TRANSACTION_KINDS, *quanzhou_rules.TRANSACTION_KINDS, *kadas_rules.TRANSACTION_KINDS, *rogue_card_rules.TRANSACTION_KINDS, *rogue_rules.TRANSACTION_KINDS, *ash_rules.TRANSACTION_KINDS, *skuld_rules.TRANSACTION_KINDS, *osiris_rules.TRANSACTION_KINDS, *hodur_rules.TRANSACTION_KINDS, *newbie_rules.TRANSACTION_KINDS, *sphero_rules.TRANSACTION_KINDS, *cultivate_hero.TRANSACTION_KINDS})
            # Tower also needs a finite proof for its original Task owner when
            # projecting an offline candidate without a receipt observer.
            observe_transition = observe_transition or transaction['kind'] in (tower_rules.TRANSACTION_KINDS | summer_rules.TRANSACTION_KINDS | chess_rules.TRANSACTION_KINDS | board_rules.TRANSACTION_KINDS)
            observe_transition = observe_transition or transaction['kind'] in sphero_rules.TRANSACTION_KINDS
            observe_transition = observe_transition or transaction['kind'] == teaching_rules.KIND
            observe_transition = observe_transition or core_result
            before_transition = deepcopy(gear_projectors[key]) if observe_transition else None
            proof_commands = ((28001,51001,85035) if transaction["kind"] in board_rules.TRANSACTION_KINDS else (11001,15009,28001,89201) if transaction["kind"] in chess_rules.TRANSACTION_KINDS else (11001,17009,28001,89011) if transaction['kind'] in summer_rules.TRANSACTION_KINDS else
                (0,quanzhou_rules.REPLAY_KEY,*quanzhou_rules.PROVIDER_COMMANDS,12009,15009,17009,17007)
                if transaction['kind'] in quanzhou_rules.TRANSACTION_KINDS else
                (0,-91,11001,12009,15009,17009,17007,28001,84331)
                if transaction['kind'] in kadas_rules.TRANSACTION_KINDS else
                (0,rogue_card_context_rules.CONTEXT_KEY,rogue_card_rules.PROVIDER_COMMAND,28001,10503,11001,12009,15009,17009,32009)
                if transaction['kind'] in rogue_card_rules.TRANSACTION_KINDS else
                (0,-90,11001,12009,15009,17009,17007,28001,89701)
                if transaction['kind'] in vehicle_ball_rules.TRANSACTION_KINDS else
                (0,-68,11001,12009,12119,15009,17009,17007,60201,68181)
                if transaction['kind'] in ash_rules.TRANSACTION_KINDS else
                (0,-70,-71,11001,12009,15009,17009,17007,68171,32009)
                if transaction['kind'] in osiris_rules.TRANSACTION_KINDS else
                (0,-75,12009,89421)
                if transaction['kind'] in hodur_rules.TRANSACTION_KINDS else
                (0,-77,12009,15009,47001,47003)
                if transaction['kind'] == teaching_rules.KIND else
                (0,-79,12009,15009,17009,32009,75009)
                if transaction['kind'] == 'core_normal_v1' else
                (core_challenge.CONTEXT_KEY, 11001, 15009, 17009, 89021,
                 *core_challenge.PROVIDER_COMMANDS.values())
                if transaction['kind'] == core_challenge.KIND else
                (0,-76,10503,12009,13009,15009,17009,17007,32009,46011,41001)
                if transaction['kind'] in tower_rules.TRANSACTION_KINDS else
                (0,-72,-73,-74,12009,15009,17009,17007,59011,32009,46011)
                if transaction['kind'] in newbie_rules.TRANSACTION_KINDS else
                (0,-69,11001,12009,15009,17009,17007,24043,24051,32009)
                if transaction['kind'] in skuld_rules.TRANSACTION_KINDS else
                (0,-68,-49,-18,-89,-88,11001,12009,12119,60201,68181,88305,88309,14009,14501,14503,15009,16015,17009,17007,18001,28001,32009,34023,34031,34101,35011,44009,44019,44023,45001,45201,46011,49001,53001,58001,58003,58169,59001,61047,67001,89401,10503))
            proof_values = (deepcopy({command:gear_values[command]
                for command in proof_commands if command in gear_values})
                if observe_transition else None)
            if observe_transition and transaction['kind'] in cultivate_hero.TRANSACTION_KINDS:
                companion = (ledger[transaction_position]
                             if transaction_position < len(ledger) else None)
                proof_values.update(
                    cultivate_before_own=deepcopy(own),
                    cultivate_before_balances=dict(balances),
                    cultivate_before_sources=dict(sources),
                    cultivate_companion_transaction=(deepcopy(companion)
                        if type(companion) is dict and companion.get('kind') == 'timed_material_grant' else None),
                )
                proof_values[11001] = deepcopy(gear_values.get(11001, {}))
                if 12119 in gear_values:
                    proof_values[12119] = deepcopy(gear_values[12119])
            if observe_transition and transaction['kind'] in rogue_card_rules.TRANSACTION_KINDS:
                proof_values['rogue_card_before_tasks'] = _rogue_card_task_rows(task_projector)
            if observe_transition and transaction['kind'] in rogue_rules.TRANSACTION_KINDS:
                proof_values['rogueteam_before_own'] = deepcopy(own)
                proof_values['rogueteam_before_balances'] = dict(balances)
                proof_values['rogueteam_before_sources'] = dict(sources)
                proof_values['rogueteam_before_tasks'] = _rogue_task_rows(task_projector)
                proof_values['rogueteam_before_achievements'] = _rogue_achievement_rows(gear_values.get(53001))
            if observe_transition and transaction['kind'] in {'oath_create', 'oath_task_claim', 'draw_execute', 'draw_confirm'}:
                proof_values[14009] = deepcopy(own)
            if observe_transition and transaction['kind'] in {'skin_limited_draw', 'oath_limited_draw'}:
                proof_values['limited_draw_before_own'] = deepcopy(own)
                proof_values['limited_draw_before_balances'] = dict(balances)
                proof_values['limited_draw_before_sources'] = dict(sources)
            if observe_transition and transaction['kind'] == 'resident_music_claim':
                proof_values['music_before_own'] = deepcopy(own)
            if observe_transition and transaction['kind'] in h09_warchess.TRANSACTION_KINDS:
                proof_values['warchess_before_own'] = deepcopy(own)
            if observe_transition and transaction['kind'] in ('newbie_sign_claim','newbie_paid_claim'):
                proof_values['newbie_before_own'] = deepcopy(own)
            if observe_transition and transaction['kind'] in polyhedron_rules.TRANSACTION_KINDS:
                proof_values['polyhedron_before_own'] = deepcopy(own)
                proof_values['polyhedron_before_balances'] = dict(balances)
                proof_values['polyhedron_before_sources'] = dict(sources)
            if observe_transition and transaction['kind'] in {'canteen_human_claim', 'canteen_human_settlement'}:
                proof_values['canteen_human_before_own'] = deepcopy(own)
                proof_values['canteen_human_before_balances'] = dict(balances)
                proof_values['canteen_human_before_sources'] = dict(sources)
            if observe_transition and transaction['kind'] in pinball_rules.TRANSACTION_KINDS:
                proof_values['pinball_before_own'] = deepcopy(own)
                proof_values['pinball_before_balances'] = dict(balances)
                proof_values['pinball_before_sources'] = dict(sources)
            if transaction['kind'] in board_rules.TRANSACTION_KINDS and transaction['request']['command']==60054:
                proof_values['board_wallet_before'] = (dict(balances),dict(sources))
            if transaction['kind'] in chess_rules.TRANSACTION_KINDS:
                proof_values['autochess_before_balances'] = dict(balances)
                proof_values['autochess_before_sources'] = dict(sources)
            if transaction['kind'] in summer_rules.TRANSACTION_KINDS:
                proof_values['summer_pub_before_balances'] = dict(balances)
                proof_values['summer_pub_before_sources'] = dict(sources)
            if transaction['kind'] in sphero_rules.TRANSACTION_KINDS:
                proof_values['sphero_before_balances'] = dict(balances)
                proof_values['sphero_before_sources'] = dict(sources)
                proof_values['sphero_before_own'] = deepcopy(own)
                proof_values['sphero_before_equipment'] = deepcopy(gear_values.get(13009))
            if observe_transition and transaction['kind'] in vehicle_ball_rules.TRANSACTION_KINDS:
                proof_values['vehicle_ball_before_own'] = deepcopy(own)
                proof_values['vehicle_ball_before_balances'] = dict(balances)
                proof_values['vehicle_ball_before_sources'] = dict(sources)
            if observe_transition and transaction['kind'] in quanzhou_rules.TRANSACTION_KINDS:
                proof_values['quanzhou_before_own'] = deepcopy(own)
                proof_values['quanzhou_before_balances'] = dict(balances)
                proof_values['quanzhou_before_sources'] = dict(sources)
            if observe_transition and transaction['kind'] in ash_rules.TRANSACTION_KINDS:
                proof_values['ash_before_own'] = deepcopy(own)
                proof_values['ash_before_balances'] = dict(balances)
                proof_values['ash_before_sources'] = dict(sources)
                proof_values['ash_before_tasks'] = _ash_task_rows(task_projector)
            if observe_transition and transaction['kind'] in osiris_rules.TRANSACTION_KINDS:
                proof_values['osiris_before_own'] = deepcopy(own)
                proof_values['osiris_before_balances'] = dict(balances)
                proof_values['osiris_before_sources'] = dict(sources)
                proof_values['osiris_before_tasks'] = _osiris_task_rows(task_projector)
            if observe_transition and transaction['kind'] in hodur_rules.TRANSACTION_KINDS:
                proof_values['hodur_before_own'] = deepcopy(own)
                proof_values['hodur_before_balances'] = dict(balances)
                proof_values['hodur_before_sources'] = dict(sources)
                proof_values['hodur_before_tasks'] = _hodur_task_rows(task_projector)
            if observe_transition and transaction['kind'] in tower_rules.TRANSACTION_KINDS:
                proof_values['tower_before_own'] = deepcopy(own)
                proof_values['tower_before_balances'] = dict(balances)
                proof_values['tower_before_sources'] = dict(sources)
                proof_values['tower_before_task_owner'] = deepcopy(task_projector,
                    gear_rules.ReplayCheckpoint._readonly_memo({'task_projector': task_projector}))
            if observe_transition and transaction['kind'] == teaching_rules.KIND:
                proof_values['teaching_before_own'] = deepcopy(own)
                proof_values['teaching_before_balances'] = dict(balances)
                proof_values['teaching_before_sources'] = dict(sources)
                proof_values['teaching_before_task_owner'] = deepcopy(task_projector,
                    gear_rules.ReplayCheckpoint._readonly_memo({'task_projector': task_projector}))
            if observe_transition and transaction['kind'] == 'core_normal_v1':
                proof_values.update(core_before_own=deepcopy(own),
                    core_before_balances=dict(balances), core_before_sources=dict(sources))
            if observe_transition and transaction['kind'] == core_challenge.KIND:
                proof_values.update(cl_own=deepcopy(own), cl_before_balances=dict(balances),
                                    cl_before_sources=dict(sources))
            if core_result and transition_observer is not None:
                proof_values['core_before_task_owner'] = deepcopy(task_projector,
                    gear_rules.ReplayCheckpoint._readonly_memo({'task_projector': task_projector}))
            if observe_transition and transaction['kind'] in newbie_rules.TRANSACTION_KINDS:
                proof_values['newbie_before_own'] = deepcopy(own)
                proof_values['newbie_before_balances'] = dict(balances)
                proof_values['newbie_before_sources'] = dict(sources)
                proof_values['newbie_before_tasks'] = _newbie_task_rows(task_projector)
                proof_values['newbie_before_user_level'] = task_projector.user_level
            if observe_transition and transaction['kind'] in skuld_rules.TRANSACTION_KINDS:
                proof_values['skuld_before_own'] = deepcopy(own)
                proof_values['skuld_before_balances'] = dict(balances)
                proof_values['skuld_before_sources'] = dict(sources)
                proof_values['skuld_before_tasks'] = _skuld_task_rows(task_projector)
            from . import h08_idol_weekly as idol_weekly
            weekly_home_event = transaction['kind'] in idol_weekly.HOME_EVENTS and idol_weekly.active(task_projector.tasks, transaction['timestamp'])
            if weekly_home_event and transaction['kind'] in idol_weekly.MEALS:
                before_meals = idol_weekly.meals_served(gear_projectors[key], gear_values[58001])
            else:
                before_meals = 0
            previous_canteen_form = None
            if transaction['kind'] == 'canteen_human_job':
                previous_canteen_form = next((row['hero_id'] for row in gear_projectors[key]._careers
                    if row['type'] == transaction['request']['type']), 0)
            if (transaction['kind'] == 'configured_shop_purchase'
                    and gear_module.__name__ ==
                    'v5_server.business.h08_configured_shop'):
                row_rewards.append(gear_projectors[key]._apply_from_role_replay(
                    transaction, own, gear_values, balances, sources,
                    equipment_owner=gear_projectors.get(13009),
                ))
            else:
                row_rewards.append(gear_projectors[key].apply(
                    transaction, own, gear_values, balances, sources,
                ))
            if transaction['kind'] in cultivate_hero.TRANSACTION_KINDS and observe_transition:
                proof_values.update(cultivate_after_own=deepcopy(own),
                    cultivate_after_balances=dict(balances),
                    cultivate_after_sources=dict(sources))
            if weekly_home_event:
                event = idol_weekly.home_event(transaction, gear_projectors[key], gear_values[58001], before_meals)
                idol_weekly.advance(task_projector.tasks, transaction['timestamp'], *event)
                if observe_transition:
                    proof_values['idol_weekly_credit'] = event
                elif transition_observer is not None:
                    transition_observer(transaction_position, transaction, None, None, {'idol_weekly_credit':event})
            if observe_transition and transaction['kind'] in {'skin_limited_draw', 'oath_limited_draw'}:
                proof_values['limited_draw_after_own'] = deepcopy(own)
                proof_values['limited_draw_after_balances'] = dict(balances)
                proof_values['limited_draw_after_sources'] = dict(sources)
            if transaction['kind'] in ash_rules.TRANSACTION_KINDS:
                from . import h08_activity_point_rewards as point_rules
                point_key = gear_rules.projector_key(point_rules)
                point_owner = gear_projectors.get(point_key)
                if type(point_owner) is not point_rules.Projector:
                    point_owner = point_rules.Projector(gear_values)
                actual = gear_rules.preview_values_with_balances(gear_values, balances, sources)
                film = ash_rules._wallet_value(actual, balances, sources, 79)
                if point_owner.observe_ash_balance(film, fresh=gear_values.get(0) == {'fresh_policy_version': 10}):
                    gear_projectors[point_key] = point_owner
                elif point_owner._provider is not None:
                    gear_projectors[point_key] = point_owner
                if observe_transition:
                    proof_values['ash_after_point'] = deepcopy(point_owner._provider)
            if transaction['kind'] == 'canteen_human_job':
                from v5_server.business import h08_dorm_preferences as dorm_rules
                next_form = next(row['hero_id'] for row in gear_projectors[key]._careers
                    if row['type'] == transaction['request']['type'])
                dorm = gear_projectors.get(dorm_rules.REPLAY_KEY)
                if dorm is None:
                    dorm = dorm_rules.Projector(gear_values)
                    gear_projectors[dorm_rules.REPLAY_KEY] = dorm
                if dorm.apply_canteen_occupancy(gear_values.get(58001), gear_values.get(58003),
                                               previous_canteen_form, next_form):
                    gear_rules.accept_provider_updates(dorm_rules, dorm, gear_projectors)
            if transaction["kind"] in {"hero_fragment_unlock", "draw_execute", "newbie_sign_claim"}:
                achievement = gear_projectors.get(53001)
                if achievement is None and transaction['kind'] in ('draw_execute','newbie_sign_claim') and type(gear_values.get(53001)) is dict:
                    from v5_server.business import h08_achievement
                    achievement = h08_achievement.Projector(gear_values)
                    gear_projectors[53001] = achievement
                if achievement is not None and hasattr(achievement, "observe_owned"):
                    old_achievement = deepcopy(achievement._provider) if transaction['kind'] == 'draw_execute' else None
                    achievement.observe_owned(own, timestamp)
                    if transaction['kind'] == 'draw_execute':
                        from v5_server.business.h08_achievement import progress_notification
                        achievement.observe_draw(transaction['request']['rows'], timestamp)
                        note = progress_notification(old_achievement, achievement._provider)
                        if note is not None:
                            draw_projector = gear_projectors[key]
                            draw_projector._notifications.append(note)
                            draw_projector._draw_pending['notifications'].append(list(deepcopy(note)))
            if getattr(checkpoint, 'strict', False):
                checkpoint.runtime.accept_projector(gear_module,gear_projectors[key])
            sources_paid = None
            if transaction.get('kind') == 'expired_material_claim':
                from v5_server.business import h08_item_use
                timed_key = gear_rules.projector_key(h08_item_use)
                timed = gear_projectors.get(timed_key)
                if isinstance(timed,h08_item_use.Projector):
                    timed,sources_paid = h08_item_use.consume_expired_queue(timed,gear_values.get(17007))
                    # The queue's current owner is the successfully applied
                    # claim projector. Never let an old secondary grant restore it.
                    # consume_expired_queue shallow-copies the projector, so
                    # detach its published overlay before removing the stale row.
                    timed._provider_updates = {
                        command: update for command, update in timed._provider_updates.items()
                        if command != 17007
                    }
                    gear_projectors[timed_key] = timed
            if observe_transition and transaction['kind'] not in rogue_rules.TRANSACTION_KINDS:
                if transaction['kind'] == core_challenge.KIND:
                    proof_values.update(cl_after_balances=dict(balances), cl_after_sources=dict(sources))
                if transaction['kind'] == teaching_rules.KIND:
                    proof_values['teaching_after_own'] = deepcopy(own)
                    proof_values['teaching_after_balances'] = dict(balances)
                    proof_values['teaching_after_sources'] = dict(sources)
                if transaction['kind'] in tower_rules.TRANSACTION_KINDS:
                    proof_values['tower_after_own'] = deepcopy(own)
                    proof_values['tower_after_balances'] = dict(balances)
                    proof_values['tower_after_sources'] = dict(sources)
                if transaction['kind'] in hodur_rules.TRANSACTION_KINDS:
                    proof_values['hodur_after_own'] = deepcopy(own)
                    proof_values['hodur_after_balances'] = dict(balances)
                    proof_values['hodur_after_sources'] = dict(sources)
                if transaction['kind'] in osiris_rules.TRANSACTION_KINDS:
                    proof_values['osiris_after_own'] = deepcopy(own)
                    proof_values['osiris_after_balances'] = dict(balances)
                    proof_values['osiris_after_sources'] = dict(sources)
                if transaction['kind'] in newbie_rules.TRANSACTION_KINDS:
                    proof_values['newbie_after_own'] = deepcopy(own)
                    proof_values['newbie_after_balances'] = dict(balances)
                    proof_values['newbie_after_sources'] = dict(sources)
                if transaction['kind'] in skuld_rules.TRANSACTION_KINDS:
                    proof_values['skuld_after_own'] = deepcopy(own)
                    proof_values['skuld_after_balances'] = dict(balances)
                    proof_values['skuld_after_sources'] = dict(sources)
                if transaction['kind'] in ash_rules.TRANSACTION_KINDS:
                    proof_values['ash_after_own'] = deepcopy(own)
                    proof_values['ash_after_balances'] = dict(balances)
                    proof_values['ash_after_sources'] = dict(sources)
                if transaction['kind'] in {'canteen_human_claim', 'canteen_human_settlement'}:
                    proof_values['canteen_human_after_balances'] = dict(balances)
                    proof_values['canteen_human_after_sources'] = dict(sources)
                if transaction['kind'] in board_rules.TRANSACTION_KINDS and transaction['request']['command']==60054:
                    proof_values['board_wallet_after'] = (dict(balances),dict(sources))
                if transaction['kind'] in chess_rules.TRANSACTION_KINDS:
                    proof_values['autochess_after_balances'] = dict(balances)
                    proof_values['autochess_after_sources'] = dict(sources)
                if transaction['kind'] in summer_rules.TRANSACTION_KINDS:
                    proof_values['summer_pub_after_balances'] = dict(balances)
                    proof_values['summer_pub_after_sources'] = dict(sources)
                if transaction['kind'] in sphero_rules.TRANSACTION_KINDS:
                    proof_values['sphero_after_balances'] = dict(balances)
                    proof_values['sphero_after_sources'] = dict(sources)
                if transaction['kind'] in vehicle_ball_rules.TRANSACTION_KINDS:
                    proof_values['vehicle_ball_after_own'] = deepcopy(own)
                    proof_values['vehicle_ball_after_balances'] = dict(balances)
                    proof_values['vehicle_ball_after_sources'] = dict(sources)
                if transaction['kind'] in quanzhou_rules.TRANSACTION_KINDS:
                    proof_values['quanzhou_after_own'] = deepcopy(own)
                    proof_values['quanzhou_after_balances'] = dict(balances)
                    proof_values['quanzhou_after_sources'] = dict(sources)
                if transaction['kind'] in sphero_rules.TRANSACTION_KINDS:
                    proof_values['sphero_after_own'] = deepcopy(own)
                if transaction['kind'] in {'draw_execute', 'draw_confirm'}:
                    proof_values['draw_after_own'] = deepcopy(own)
                if transaction['kind'] == 'resident_music_claim':
                    proof_values['music_after_own'] = deepcopy(own)
                if transaction['kind'] in h09_warchess.TRANSACTION_KINDS:
                    proof_values['warchess_after_own'] = deepcopy(own)
                if transaction['kind'] in ('newbie_sign_claim','newbie_paid_claim'):
                    proof_values['newbie_after_own'] = deepcopy(own)
                if sources_paid is not None:
                    proof_values['timed_sources'] = sources_paid
                if (transition_observer is not None and transaction['kind'] not in tower_rules.TRANSACTION_KINDS
                        and transaction['kind'] != 'core_normal_v1'):
                    transition_observer(transaction_position,transaction,before_transition,
                        deepcopy(gear_projectors[key]),proof_values)
            if sources_paid is not None and getattr(checkpoint,'strict',False):
                relative = transaction_position-checkpoint.runtime.store.heads['role'].count
                checkpoint.runtime.event_proofs.setdefault(('role',relative),{})['timed_sources'] = sources_paid
            gear_rules.accept_provider_updates(
                gear_module, gear_projectors[key], gear_projectors,
                transfer_updates=(transaction.get('kind') == 'configured_shop_purchase'
                                 and gear_module.__name__ ==
                                 'v5_server.business.h08_configured_shop'),
            )
            if transaction['kind'] in sphero_rules.TRANSACTION_KINDS:
                published = gear_rules.replay_provider_values(values, gear_projectors)
                proof_values['sphero_after_equipment'] = deepcopy(published.get(13009))
            if observe_transition and transaction['kind'] == 'core_normal_v1':
                owner = gear_projectors[key]
                if core_result:
                    progress_proof = {'transaction': transaction, 'after_projector': owner, 'values': proof_values}
                    task_projector.observe_core_normal_transition(transaction, progress_proof)
                    proof_values['core_after_tasks'] = core_normal_task_projection(task_projector)
                    if core_normal.accepted_alpha_difficulty(transaction, owner) is not None:
                        from v5_server.business import h08_achievement
                        achievement = gear_projectors.get(h08_achievement.PROVIDER_COMMAND)
                        if not isinstance(achievement, h08_achievement.Projector):
                            achievement = h08_achievement.Projector(gear_values)
                        proof_values['core_before_achievements'] = deepcopy(
                            h08_achievement.core_normal_rows(achievement._provider))
                        if achievement.observe_core_normal_transition(transaction, progress_proof):
                            gear_projectors[h08_achievement.PROVIDER_COMMAND] = achievement
                            if getattr(checkpoint, 'strict', False):
                                checkpoint.runtime.accept_projector(h08_achievement, achievement)
                        proof_values['core_after_achievements'] = deepcopy(
                            h08_achievement.core_normal_rows(achievement._provider))
                proof_values.update(core_after_own=deepcopy(own), core_after_balances=dict(balances),
                    core_after_sources=dict(sources), core_after_providers={
                        int(command): deepcopy(gear_projectors[int(command)]._provider)
                        for command in owner._effects['updates']})
                if transition_observer is not None:
                    transition_observer(transaction_position, transaction, before_transition,
                                        deepcopy(owner), proof_values)
            if transaction['kind'] in tower_rules.TRANSACTION_KINDS:
                # Publication consumes the transient asset carrier. The proof
                # reads only the finite set of actual secondary owners.
                scope = gear_projectors[key]._effects['provider_updates_sha256']
                proof_values['tower_after_providers'] = {
                    int(command): deepcopy(gear_projectors[int(command)]._provider)
                    for command in scope}
                if transition_observer is not None:
                    transition_observer(transaction_position, transaction, before_transition,
                        deepcopy(gear_projectors[key]), proof_values)
            if transaction['kind'] in {'hall_interaction', 'chapter_mainline_clear', 'chapter_battle',
                                        'resource_battle', 'equip_battle', 'joint_battle',
                                        'hero_fragment_unlock', 'dorm_deploy', 'dorm_gift'}:
                observe_oath(transaction)
            elif transaction['kind'] in WEEKLY_WIN_KINDS and 'oath_hero_ids' in transaction['request']:
                observe_oath(transaction)
            if transaction['kind'] == 'chip_unlock':
                from v5_server.business import h08_achievement
                achievement_key = h08_achievement.PROVIDER_COMMAND
                achievement = gear_projectors.get(achievement_key)
                if not isinstance(achievement, h08_achievement.Projector):
                    achievement = h08_achievement.Projector(gear_values)
                if achievement._provider is not None:
                    mimir_values = gear_rules.replay_provider_values(values, gear_projectors)
                    if achievement.observe_mimir_owned(mimir_values, timestamp):
                        gear_projectors[achievement_key] = achievement
                        if getattr(checkpoint, 'strict', False):
                            checkpoint.runtime.accept_projector(h08_achievement, achievement)
            if transaction['kind'] in rogue_rules.TRANSACTION_KINDS:
                mode_projector = gear_projectors[key]
                task_projector.observe_rogueteam_transition(transaction, mode_projector)
                mode_state = mode_projector._state
                if mode_state is not None and mode_state['version'] == 2:
                    from v5_server.business import h08_achievement
                    achievement = gear_projectors.get(53001)
                    if achievement is None:
                        achievement = h08_achievement.Projector(gear_values)
                    if type(achievement) is not h08_achievement.Projector:
                        _fail('rogueteam-achievement-owner-invalid')
                    achievement.observe_rogueteam_transition(transaction, mode_projector)
                    gear_projectors[53001] = achievement
                    if getattr(checkpoint, 'strict', False):
                        checkpoint.runtime.accept_projector(h08_achievement, achievement)
                if observe_transition:
                    proof_values['rogueteam_after_own'] = deepcopy(own)
                    proof_values['rogueteam_after_balances'] = dict(balances)
                    proof_values['rogueteam_after_sources'] = dict(sources)
                    published = gear_rules.replay_provider_values(gear_values, {
                        command: gear_projectors[command] for command in (32009, 53001)
                        if command in gear_projectors})
                    proof_values['rogueteam_after_profile'] = deepcopy(published.get(32009))
                    proof_values['rogueteam_after_tasks'] = _rogue_task_rows(task_projector)
                    proof_values['rogueteam_after_achievements'] = _rogue_achievement_rows(published.get(53001))
                    transition_observer(transaction_position, transaction, before_transition,
                        deepcopy(mode_projector), proof_values)
            elif transaction['kind'] in ash_rules.TRANSACTION_KINDS:
                task_projector.observe_ash_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
                if observe_transition:
                    proof_values['ash_after_tasks'] = _ash_task_rows(task_projector)
            elif transaction['kind'] in osiris_rules.TRANSACTION_KINDS:
                task_projector.observe_osiris_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
                if observe_transition:
                    proof_values['osiris_after_tasks'] = _osiris_task_rows(task_projector)
                    published = gear_rules.replay_provider_values(gear_values, {
                        32009: gear_projectors[32009]} if 32009 in gear_projectors else {})
                    proof_values['osiris_after_profile'] = deepcopy(published.get(32009))
            elif transaction['kind'] in hodur_rules.TRANSACTION_KINDS:
                task_projector.observe_hodur_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
                if observe_transition:
                    proof_values['hodur_after_tasks'] = _hodur_task_rows(task_projector)
            elif transaction['kind'] in tower_rules.TRANSACTION_KINDS:
                task_projector.observe_tower_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
                proof_values['tower_after_tasks'] = _tower_task_rows(task_projector)
            elif transaction['kind'] == teaching_rules.KIND:
                task_projector.observe_teaching_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
                proof_values['teaching_after_tasks'] = _teaching_task_rows(task_projector)
            elif transaction['kind'] in newbie_rules.TRANSACTION_KINDS:
                task_projector.observe_newbie_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
                if observe_transition:
                    proof_values['newbie_after_tasks'] = _newbie_task_rows(task_projector)
                    published = gear_rules.replay_provider_values(gear_values, {
                        32009: gear_projectors[32009]} if 32009 in gear_projectors else {})
                    proof_values['newbie_after_profile'] = deepcopy(published.get(32009))
            elif transaction['kind'] in skuld_rules.TRANSACTION_KINDS:
                task_projector.observe_skuld_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
                if observe_transition:
                    proof_values['skuld_after_tasks'] = _skuld_task_rows(task_projector)
                    published = gear_rules.replay_provider_values(gear_values, {
                        32009: gear_projectors[32009]} if 32009 in gear_projectors else {})
                    proof_values['skuld_after_profile'] = deepcopy(published.get(32009))
            elif transaction['kind'] in pinball_rules.TRANSACTION_KINDS:
                task_projector.observe_pinball_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
            elif transaction['kind'] in board_rules.TRANSACTION_KINDS:
                task_projector.observe_summer_board(transaction,{'after_projector':gear_projectors[key]})
            elif transaction['kind'] in chess_rules.TRANSACTION_KINDS:
                task_projector.observe_autochess(transaction, {
                    'transaction':transaction, 'before_projector':before_transition,
                    'after_projector':gear_projectors[key], 'values':proof_values})
            elif transaction['kind'] in summer_rules.TRANSACTION_KINDS:
                task_projector.observe_summer_pub(transaction, {
                    'transaction': transaction, 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
            elif transaction['kind'] == sphero_rules.KIND:
                task_projector.observe_sphero(transaction, {
                    'transaction': transaction, 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
            elif transaction['kind'] in sphero_rules.TRANSACTION_KINDS:
                pass
            elif transaction['kind'] in kadas_rules.TRANSACTION_KINDS:
                task_projector.observe_kadas_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
            elif transaction['kind'] in rogue_card_rules.TRANSACTION_KINDS:
                task_projector.observe_rogue_card_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
            elif transaction['kind'] in vehicle_ball_rules.TRANSACTION_KINDS:
                task_projector.observe_vehicle_ball_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
            elif transaction['kind'] in polyhedron_rules.TRANSACTION_KINDS:
                task_projector.observe_polyhedron_transition(transaction, {
                    'transaction': deepcopy(transaction), 'before_projector': before_transition,
                    'after_projector': gear_projectors[key], 'values': proof_values})
            elif transaction['kind'] in h09_warchess.TRANSACTION_KINDS:
                task_projector.observe_warchess_transition(transaction, gear_projectors[key])
            elif transaction['kind'] in MODE_COUNTER_KINDS:
                task_projector.observe_modern_mode_counter(
                    transaction, before_transition, gear_projectors[key], proof_values)
            else:
                observe_task(transaction)
            if transaction['kind'] == 'chapter_mainline_clear':
                from .h09_newbie_v3_adapter import activate_after_clear
                activate_after_clear(transaction, own, gear_values, balances, sources,
                                      gear_projectors, task_projector)
            continue
        fields = {"kind", "target_id", "items", "timestamp"}
        if transaction.get("kind") == "hero_one_key":
            fields |= {"level", "break_list"}
        elif transaction.get("kind") == "weapon_one_key":
            fields |= {"level", "breakthrough_times"}
        elif transaction.get("kind") in ("task_instance_reward", "task_provider_reward",
                                          *passport_rules.PERIOD_TRANSACTION_KINDS,
                                          "local_product_order"):
            fields |= {"request"}
        elif (transaction.get("kind") == "task_reward"
              and type(transaction.get("target_id")) is int
              and transaction.get("target_id") in task_rules._draw_regression_tasks.TASK_IDS):
            fields |= {"request"}
        elif transaction.get('kind') == 'newbie_task_observation':
            fields |= {'request'}
        if set(transaction) != fields:
            _fail("role-transaction-invalid")
        timestamp = transaction["timestamp"]
        if type(timestamp) is not int or not 1 <= timestamp <= min(now, _UINT32_MAX) or timestamp < prior_time:
            _fail("role-transaction-time-invalid")
        prior_time = timestamp
        target_id, kind, items = transaction["target_id"], transaction["kind"], transaction["items"]
        if kind == "local_product_order":
            local_order_rules.validate_pair(
                ledger[transaction_position - 2] if transaction_position > 1 else None,
                transaction,
            )
            coupon_item = transaction["request"]["coupon_item_id"]
            if coupon_item == 41720:
                current = balances.get(41720, 0)
                if current < 1 or sources.get(41720) not in (None, 17009):
                    _fail("local-order-coupon-insufficient")
                balances[41720] = current - 1
                sources[41720] = 17009
            from v5_server.business import h08_item_grants
            gear_values = gear_rules.replay_provider_values(values, gear_projectors)
            gear_values = gear_rules.preview_values_with_balances(gear_values, balances, sources)
            granted = h08_item_grants.grant_rewards(own, gear_values, items, timestamp)
            own = granted.own
            for command, provider in granted.provider_updates.items():
                gear_projectors[command] = gear_rules._GrantedProvider(command, provider)
            for item_id, amount in granted.wallet_rewards.items():
                source = granted.wallet_sources[item_id]
                if item_id in sources and sources[item_id] != source:
                    _fail("local-order-wallet-namespace-conflict")
                current = balances.get(item_id, 0)
                if current > _UINT32_MAX - amount:
                    _fail("local-order-wallet-overflow")
                balances[item_id] = current + amount
                sources[item_id] = source
            row_rewards.append(deepcopy(items))
            continue
        if kind == 'newbie_task_observation':
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            task_projector.observe_modern_user_action(transaction, actual_own=own)
            row_rewards.append([])
            continue
        if kind in guide_rules.TRANSACTION_KINDS:
            guide_rules.validate_guide_transaction(transaction)
            provider = values.get(12111)
            if type(provider) is not dict or type(provider.get("mod_guide_list")) is not list:
                _fail("weak-guide-provider-unavailable")
            if guide_seen is None:
                guide_seen = set(provider["mod_guide_list"])
            if target_id in guide_seen:
                _fail("weak-guide-duplicate-transaction")
            guide_seen.add(target_id)
            row_rewards.append([])
            continue
        if kind in growth_rules.TRANSACTION_KINDS:
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            growth_values = values
            if task_projector.user_level is not None and type(values.get(12009)) is dict:
                growth_values = dict(values)
                growth_values[12009] = dict(values[12009], user_level=task_projector.user_level)
            row_rewards.append(growth_rules.apply_growth_transaction(
                transaction, own, growth_values, balances, sources,
            ))
            if kind in {"hero_exp", "hero_one_key", "hero_skill", "hero_star"}:
                projector = gear_projectors.get(53001)
                if projector is not None and hasattr(projector, "observe_owned"):
                    projector.observe_owned(own, timestamp)
            observe_oath(transaction)
            observe_task(transaction)
            continue
        if kind in passport_rules.TRANSACTION_KINDS:
            if passport_projector is None:
                passport_projector = passport_rules.PassportProjector(values)
            passport_before = deepcopy(passport_projector) if kind == 'passport_reward_v2' and transition_observer is not None else None
            passport_proof_values = ({'balances': deepcopy(balances), 'sources': deepcopy(sources)}
                                     if passport_before is not None else None)
            row_rewards.append(passport_projector.apply(transaction, balances, sources))
            if kind == 'passport_period_adopt':
                if task_projector is None:
                    task_projector = task_rules.TaskProjector(values)
                task_projector._ensure_passport_season_tasks()
            elif kind == 'passport_period_rollover':
                if task_projector is None:
                    task_projector = task_rules.TaskProjector(values)
                task_projector._reset_passport_season_tasks()
            if passport_before is not None:
                transition_observer(transaction_position, transaction, passport_before,
                                    deepcopy(passport_projector), passport_proof_values)
            continue
        if kind in mail_rules.TRANSACTION_KINDS:
            if navigation_catalog is None:
                _fail("mail-catalog-unavailable")
            if mail_projector is None:
                mail_projector = mail_rules.MailProjector(values, navigation_catalog)
            row_rewards.append(mail_projector.apply(transaction, balances, sources))
            continue
        if kind in shop_rules.TRANSACTION_KINDS:
            if shop_projector is None:
                shop_projector = shop_rules.ShopProjector(values)
            rewards = shop_projector.apply(transaction, balances, sources)
            gear_rules.observe_legacy_shop(gear_projectors, values, transaction)
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            observe_task(transaction)
            row_rewards.append(rewards)
            continue
        if kind in resource_rules.TRANSACTION_KINDS:
            if resource_projector is None:
                resource_projector = resource_rules.ResourceProjector(values)
            rewards = resource_projector.apply(transaction, balances, sources)
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            observe_task(transaction)
            row_rewards.append(rewards)
            continue
        if kind in {"task_reward", "task_instance_reward", "task_provider_reward"}:
            from v5_server.business import h08_item_grants
            if items != [] or type(target_id) is not int or target_id not in task_rules.TASK_RULES:
                _fail("task-transaction-invalid")
            instance_rows = h08_item_grants.task_instance_rewards(target_id)
            provider_rows = h08_item_grants.task_provider_rewards(target_id)
            if kind == "task_instance_reward":
                h08_item_grants.validate_task_instance_transaction(transaction)
            elif instance_rows:
                _fail("task-instance-transaction-required")
            if kind == 'task_provider_reward':
                h08_item_grants.validate_task_provider_transaction(transaction)
            elif provider_rows:
                _fail('task-provider-transaction-required')
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            if target_id in task_rules._draw_regression_tasks.TASK_IDS:
                request = transaction.get("request")
                window_end = request.get("window_end") if type(request) is dict else None
                row = task_projector.tasks.get(target_id)
                from . import h08_return_rewards_rules
                duration = h08_return_rewards_rules.TRIGGER_TIME_DAYS[2] * 86400
                if (type(window_end) is not int or row is None
                        or set(request) != {"window_end"}
                        or row.get("expired_timestamp") != window_end
                        or not window_end - duration <= timestamp < window_end):
                    _fail("draw-regression-reward-window-invalid")
            rewards, _progress = task_projector.claim_task(
                {"id": target_id, "timestamp": timestamp}, balances, sources,
                passport_owner=passport_projector,
            )
            if instance_rows:
                gear_values = gear_rules.replay_provider_values(values, gear_projectors)
                request = transaction["request"]
                granted = h08_item_grants.grant_rewards(
                    own, gear_values, instance_rows, timestamp,
                    servant_uids=request["servant_uids"], equipment_uids=request["equipment_uids"])
                own = granted.own
                for command, provider in granted.provider_updates.items():
                    gear_projectors[command] = gear_rules._GrantedProvider(command, provider)
            if provider_rows:
                gear_values = gear_rules.replay_provider_values(values, gear_projectors)
                granted = h08_item_grants.grant_rewards(own, gear_values, provider_rows, timestamp)
                own = granted.own
                for command, provider in granted.provider_updates.items():
                    gear_projectors[command] = gear_rules._GrantedProvider(command, provider)
            if 34031 in values:
                if passport_projector is None:
                    passport_projector = passport_rules.PassportProjector(values)
                passport_projector.observe_rewards(transaction, rewards)
            row_rewards.append(rewards)
            continue
        if kind == "task_activity_reward":
            if items != [] or type(target_id) is not int or target_id not in task_rules.ACTIVITY_BOX_TARGETS:
                _fail("task-activity-transaction-invalid")
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            rewards = task_projector.claim_activity_box(target_id, timestamp, balances, sources)
            row_rewards.append(rewards)
            continue
        if kind in ("super_story_read", "hero_story_reward", "archive_wallpaper_hero"):
            if (items != [] or type(target_id) is not int or
                    target_id not in allowed_role_targets(own)[kind]):
                _fail("role-archive-target-invalid")
            rewards = []
            if kind == "super_story_read":
                if not archive_rules.super_story_eligible(own, target_id):
                    _fail("role-super-story-locked")
                archive_id, index, _pictures = story_rules.SUPER_STORY_PICTURES[target_id]
                if target_id not in settings.get("story_completions", []) and not any(
                        row.get("id") == target_id and row.get("is_view") == 1
                        for row in values.get(52001, {}).get("plot_info", [])):
                    _fail("role-super-story-not-completed")
                archive = next(row for row in own["archives"] if row["archive_id"] == archive_id)
                flag = next(row for row in archive["super_heart_link_list"] if row["index"] == index)
                if flag["is_viewed"]:
                    _fail("role-super-story-duplicate-read")
                flag["is_viewed"] = True
            elif kind == "hero_story_reward":
                if not archive_rules.hero_story_eligible(own, target_id):
                    _fail("role-hero-story-locked")
                archive = _archive_for(own, target_id)
                flag = next(row for row in archive["hero_story_list"] if row["hero_id"] == target_id)
                if flag["is_viewed"]:
                    _fail("role-hero-story-duplicate-reward")
                for item_id, amount in archive_rules.HERO_STORY_REWARDS[target_id]:
                    if balances.get(item_id, 0) > _UINT32_MAX - amount:
                        _fail("role-hero-story-inventory-overflow")
                    if item_id in sources and sources[item_id] != 17009:
                        _fail("role-inventory-namespace-conflict")
                    balances[item_id] = balances.get(item_id, 0) + amount
                    sources[item_id] = 17009
                    rewards.append({"id": item_id, "num": amount})
                flag["is_viewed"] = True
            else:
                archive = _archive_for(own, target_id)
                if archive is None or not archive_rules.wallpaper_eligible(own, archive["archive_id"], 1, target_id):
                    _fail("role-wallpaper-not-owned")
                archive["selected_picture"] = {"type": 1, "id": target_id}
            row_rewards.append(rewards)
            continue
        if kind in ("picture_view", "picture_reward"):
            if type(target_id) is not int or target_id not in allowed_role_targets(own)[kind]:
                _fail("role-picture-not-owned")
            row_rewards.append(collections.apply_picture_transaction(transaction, pictures, balances, sources))
            continue
        if kind == "favor_gift":
            archive_id = target_id
            if type(archive_id) is not int or archive_id not in allowed_role_targets(own)["favor_gift"]:
                _fail("role-transaction-archive-not-owned")
            archive = next(
                row for row in own.get("archives", [])
                if row.get("archive_id") == archive_id
            )
            projected_archive = favor_rules.favor_gift(archive_id, archive, items)
            for item in items:
                if balances.get(item["id"], 0) < item["num"]:
                    _fail("role-gift-inventory-insufficient")
            for item in items:
                balances[item["id"]] -= item["num"]
            archive.clear()
            archive.update(projected_archive)
            projector = gear_projectors.get(53001)
            if projector is not None and hasattr(projector, "observe_owned"):
                projector.observe_owned(own, timestamp)
            observe_oath(transaction)
            if -72 in values:
                if task_projector is None:
                    task_projector = task_rules.TaskProjector(values)
                observe_task(transaction)
            row_rewards.append([])
            continue

        hero_id = target_id
        heroes = {row["hero_base_info"]["id"]: row for row in own["hero_info_list"]}
        if type(hero_id) is not int or hero_id not in heroes or heroes[hero_id].get("unlock") != 1:
            _fail("role-transaction-hero-not-owned")
        hero = heroes[hero_id]
        rewards = []
        if kind == "trust_gift":
            trust = trust_rules.trust_gift(hero_id, hero["trust"], items)
            for item in items:
                if balances.get(item["id"], 0) < item["num"]:
                    _fail("role-gift-inventory-insufficient")
            for item in items:
                balances[item["id"]] -= item["num"]
        elif kind == "trust_upgrade":
            if items != []:
                _fail("role-upgrade-items-invalid")
            archive = _archive_for(own, hero_id)
            if archive is None:
                _fail("role-upgrade-archive-unavailable")
            trust, rewards = trust_rules.trust_upgrade(
                hero_id, hero, archive, hero["trust"], context=values,
            )
            seen = set()
            for reward in rewards:
                if (type(reward) is not dict or set(reward) != {"id", "num"} or
                        type(reward["id"]) is not int or not 1 <= reward["id"] <= _UINT32_MAX or
                        reward["id"] in seen or type(reward["num"]) is not int or
                        not 1 <= reward["num"] <= _UINT32_MAX):
                    _fail("role-upgrade-reward-invalid")
                seen.add(reward["id"])
                if balances.get(reward["id"], 0) > _UINT32_MAX - reward["num"]:
                    _fail("role-upgrade-inventory-overflow")
                balances[reward["id"]] = balances.get(reward["id"], 0) + reward["num"]
                furniture = reward["id"] in trust_rules.FURNITURE_REWARD_IDS
                if furniture and type(values.get(58001)) is not dict:
                    _fail("role-furniture-state-unavailable")
                expected_source = 58001 if furniture else 15009
                if reward["id"] in sources and sources[reward["id"]] != expected_source:
                    _fail("role-inventory-namespace-conflict")
                sources[reward["id"]] = expected_source
        else:
            _fail("role-transaction-kind-not-supported")
        hero["trust"] = trust
        archive_rules.sync_archive_unlocks(own)
        observe_oath(transaction)
        row_rewards.append(deepcopy(rewards))
    if offset != len(ledger):
        polyhedron = gear_projectors.get(polyhedron_rules.REPLAY_KEY)
        if type(polyhedron) is polyhedron_rules.Projector:
            polyhedron.reconcile_wallet(balances, sources)
    # Inventory pushes use unsigned item counts, but cold sc15009 currency
    # balances are signed int32. Reject an unencodable wallet before caching
    # or committing an otherwise valid reward intent.
    for item_id, balance in balances.items():
        maximum = 0x7FFFFFFF if sources.get(item_id) == 15009 else _UINT32_MAX
        if type(balance) is not int or not 0 <= balance <= maximum:
            _fail("role-inventory-wire-overflow")
    if observation_trace is not None and task_projector is not None:
        if observation_trace.entry is not None:
            if not observation_trace.matches(task_projector):
                observation_cache._mismatches += 1
                observation_cache._entries.remove(observation_trace.entry)
                # Re-run without either cache if a public invariant ever differs.
                return project_role_transactions(
                    values, settings, now, initial_balances, initial_sources,
                    navigation_catalog=navigation_catalog, provider_overlays=provider_overlays,
                    provider_commands=provider_commands,
                )
            frozen = observation_trace.entry[4]
            detached = deepcopy(frozen, checkpoint._readonly_memo({"task_projector": frozen}))
            for name in task_rules._TASK_PRIVATE_FIELDS:
                setattr(task_projector, name, getattr(detached, name))
            observation_cache.remember(observation_trace.entry)
    if checkpoint is not None and (restored is None or offset != len(ledger)):
        # Capture before advancing to the observation clock: a later read may
        # cross a day/week boundary, or use a clock earlier than the last read.
        state = dict(zip(state_fields, (own, balances, sources, prior_time, row_rewards, pictures,
            task_projector, resource_projector, shop_projector, mail_projector,
            passport_projector, guide_seen, gear_projectors), strict=True))
        previous_entry = getattr(checkpoint, "_entry", None)
        if checkpoint_only:
            checkpoint.remember(context, ledger, state, take_ownership=True)
            return
        checkpoint.remember(context, ledger, state)
        if (observation_trace is not None and observation_trace.entry is None
                and task_projector is not None):
            # A successful base ReplayCheckpoint remember freezes the complete
            # state once. Only borrow its newly published, detached task root;
            # unknown checkpoint implementations keep the independent copy.
            entry = getattr(checkpoint, "_entry", None)
            frozen = None
            if (isinstance(checkpoint, gear_rules.ReplayCheckpoint)
                    and getattr(checkpoint.remember, "__func__", None)
                        is gear_rules.ReplayCheckpoint.remember
                    and type(entry) is tuple and len(entry) == 5
                    and entry is not previous_entry
                    and any(item is entry for item in checkpoint._entries)
                    and type(entry[3]) is dict):
                candidate = entry[3].get("task_projector")
                if isinstance(candidate, task_rules.TaskProjector) and candidate is not task_projector:
                    frozen = candidate
            if frozen is None:
                frozen = deepcopy(task_projector)
            observation_cache.remember((observation_key, observation_trace.deltas,
                task_rules._task_public_snapshot(task_projector), prior_time, frozen))
    if checkpoint_only:
        return
    # The checkpoint above represents only the ledger boundary. Advance a
    # detached business projector and wallet to this read's observation time.
    from v5_server.business import h08_canteen_business
    business_key = h08_canteen_business.REPLAY_KEY
    if business_key in gear_projectors:
        business = gear_projectors[business_key]
        if getattr(business, '_human_state', None) is None:
            if business.inventory_ticks(now):
                gear_projectors[business_key] = deepcopy(business)
                gear_projectors[business_key].advance_inventory(now, balances, sources)
        else:
            gear_projectors[business_key] = deepcopy(business)
            from v5_server.business import h08_canteen_claim
            claim_key = h08_canteen_claim.REPLAY_KEY
            if claim_key in gear_projectors:
                gear_projectors[claim_key] = deepcopy(gear_projectors[claim_key])
            _settle_human_canteen(now, values, gear_projectors, balances, sources, own)
    if provider_overlays is not None:
        # An explicitly requested account-level dependency must reflect XP
        # earned by earlier intents, including during the response preview.
        if (task_projector is not None and provider_commands is not None
                and 12009 in provider_commands and type(values.get(12009)) is dict
                and task_projector.user_level is not None):
            provider_overlays[12009] = dict(values[12009], user_level=task_projector.user_level)
        from v5_server.business import h08_configured_shop
        configured_key = gear_rules.projector_key(h08_configured_shop)
        if ((provider_commands is None or 20009 in provider_commands) and configured_key not in gear_projectors
                and any(h08_configured_shop.allowed_targets(values).values())):
            gear_projectors[configured_key] = h08_configured_shop.Projector(values)
        if (provider_commands is None or 20009 in provider_commands) and 20009 not in gear_projectors:
            # Shop 2 owns only one row of this shared provider. Its render is
            # merged after the existing station/shop-10 overlay by the plan.
            from v5_server.business import h08_daily_shop
            if any(h08_daily_shop.allowed_targets(values).values()):
                gear_projectors[20009] = h08_daily_shop.Projector(values)
        if (provider_commands is None or 42001 in provider_commands) and 42001 in values and 42001 not in gear_projectors:
            # Daily refresh counters also expire before the first new local
            # joint operation. Old resource intents retain their old semantics.
            from v5_server.business import h08_joint_rotation
            gear_projectors[42001] = h08_joint_rotation.Projector(values)
        from v5_server.business import h08_canteen_claim
        canteen_key = gear_rules.projector_key(h08_canteen_claim)
        if ((provider_commands is None or 58001 in provider_commands)
                and canteen_key not in gear_projectors and type(values.get(58001)) is dict
                and h08_canteen_claim._clock(values) is not None
                and h08_canteen_claim._daily_provider_valid(values[58001])):
            gear_projectors[canteen_key] = h08_canteen_claim.Projector(values)
        elif ((provider_commands is None or 58001 in provider_commands) and canteen_key in gear_projectors
              and gear_projectors[canteen_key].daily_reset_due(now)):
            # Observation-time resets must not mutate the ledger checkpoint.
            gear_projectors[canteen_key] = deepcopy(gear_projectors[canteen_key])
        if (provider_commands is None or 35011 in provider_commands) and 35011 in values and 35011 not in gear_projectors:
            # Weekly expiry also applies before the first local reward claim.
            from v5_server.business import h08_seizure_rewards
            gear_projectors[35011] = h08_seizure_rewards.Projector(values)
        if (provider_commands is None or 67001 in provider_commands) and 67001 not in gear_projectors:
            from v5_server.business import h07_station
            if any(h07_station.allowed_targets(values).values()):
                gear_projectors[67001] = h07_station.Projector(values)
        if (73005 in values and (provider_commands is None or 73005 in provider_commands)):
            from v5_server.business import h07_trust_exchange
            trust_key = gear_rules.projector_key(h07_trust_exchange)
            clock = values.get(10503)
            seed_time = clock.get("timestamp") if type(clock) is dict else None
            # A missing clock removes this operation's capability. Ordinary
            # reads remain available; any stored exchange row still fails at
            # projector construction during replay.
            if (trust_key not in gear_projectors and type(seed_time) is int
                    and 1 <= seed_time <= 0xFFFFFFFF):
                gear_projectors[trust_key] = h07_trust_exchange.Projector(values)
        for key, projector in gear_rules.ordered_projectors(gear_projectors):
            command = getattr(projector, "PROVIDER_COMMAND", key)
            if (provider_commands is not None and command not in provider_commands
                    and not (key == business_key and 58003 in provider_commands)
                    and not (key == quanzhou_rules.REPLAY_KEY and
                             provider_commands.intersection(quanzhou_rules.PROVIDER_COMMANDS))):
                continue
            if command == 35011:
                from .h08_seizure_rewards import LOCAL_SCHEDULE_SEED_KEY
                projector.advance(now, local_schedule=values.get(LOCAL_SCHEDULE_SEED_KEY) is True)
            elif hasattr(projector, "advance"):
                projector.advance(now)
            if key == 24061 and hasattr(projector, 'payload'):
                map_values = dict(values)
                map_values.update(provider_overlays)
                provider_overlays[24061] = projector.payload(map_values)
            elif key == quanzhou_rules.REPLAY_KEY:
                projector.render_into(provider_overlays, commands=provider_commands, source=values)
            elif key == business_key and provider_commands is not None:
                projector.render_into(provider_overlays, commands=provider_commands)
            else:
                projector.render_into(provider_overlays)
        if 24051 in provider_overlays:
            # The wire point is always actual item76, including unrelated
            # accepted inventory mutations after the last Skuld intent.
            provider_overlays[24051] = dict(provider_overlays[24051], point=balances.get(76, 0))
        # Existing entry-open intents own only this weekly flag. Their seed
        # queues must never overwrite queues changed by station transactions.
        if resource_projector is not None and 67001 in provider_overlays:
            resource_projector.advance(now)
            # Only the weekly-open flag is needed here; cloning every seed
            # provider would copy the whole account once more on every replay.
            resource_values = resource_projector.render_into({67001: values[67001]})
            if 67001 in resource_values and "weekly_scene_open" in resource_values[67001]:
                provider_overlays[67001]["weekly_scene_open"] = resource_values[67001]["weekly_scene_open"]
        from v5_server.business import h08_item_use
        timed = gear_projectors.get(h08_item_use.REPLAY_KEY)
        if isinstance(timed, h08_item_use.Projector):
            own = h08_item_use.project_timed_own(timed, own, now, detached=detached_public_own)
            if provider_commands is None or 17009 in provider_commands:
                provider = deepcopy(provider_overlays.get(17009, values.get(17009)))
                if type(provider) is dict and type(provider.get('material_list')) is list:
                    rows = provider['material_list']
                    by_timed = {(row['id'], row['time_valid']): row for row in rows
                                if type(row) is dict and type(row.get('time_valid')) is int and row['time_valid'] > 0}
                    for item in h08_item_use.active_material_rows(timed, now):
                        key = (item['id'], item['time_valid'])
                        if key in by_timed:
                            current = by_timed[key]['num']
                            if type(current) is not int or current > _UINT32_MAX - item['num']:
                                _fail('timed-material-overflow')
                            by_timed[key]['num'] = current + item['num']
                        else:
                            rows.append(item)
                            by_timed[key] = item
                    provider_overlays[17009] = provider
            if provider_commands is None or 32009 in provider_commands:
                scene_values = {32009: provider_overlays.get(32009, values.get(32009))}
                rendered = h08_item_use.project_timed_scenes(timed, scene_values, now)
                if type(rendered.get(32009)) is dict:
                    provider_overlays[32009] = rendered[32009]
    else:
        from v5_server.business import h08_item_use
        timed = gear_projectors.get(h08_item_use.REPLAY_KEY)
        if isinstance(timed, h08_item_use.Projector):
            own = h08_item_use.project_timed_own(timed, own, now, detached=detached_public_own)
    if private_projectors is not None:
        from v5_server.business import h08_idol_pve, h08_canteen_claim, h08_item_use, h07_chips, h08_oath_story_reads, h08_draw_queries, h08_chapter19_map, h08_chapter_v2_map, h08_month_card_tip, h09_resident_music, h09_warchess, h09_newbie_sign
        allowed = {gear_rules.projector_key(module): module
                   for module in (h08_idol_pve, h08_canteen_claim, h08_canteen_business,
                                  h08_item_use,h07_chips,h08_oath_story_reads,h08_draw_queries,
                                  h08_chapter19_map,h08_chapter_v2_map,h08_month_card_tip,h09_resident_music,h09_warchess,h09_newbie_sign,polyhedron_rules,pinball_rules,vehicle_ball_rules,kadas_rules,quanzhou_rules,rogue_card_rules,rogue_rules,ash_rules,skuld_rules,osiris_rules,hodur_rules,tower_rules,newbie_rules,summer_rules,chess_rules,board_rules,sphero_rules)}
        if type(private_projectors) is not dict or len(private_projectors) != 1:
            _fail("role-private-projector-request-invalid")
        key = next(iter(private_projectors))
        module = allowed.get(key)
        if module is None:
            _fail("role-private-projector-request-invalid")
        projector = gear_projectors.get(key)
        if projector is None and module in (h08_item_use,h07_chips,h08_oath_story_reads,h08_draw_queries,
                                            h08_chapter19_map,h08_chapter_v2_map,h08_month_card_tip,h09_resident_music,h09_warchess,h09_newbie_sign,polyhedron_rules,pinball_rules,vehicle_ball_rules,kadas_rules,quanzhou_rules,rogue_card_rules,rogue_rules,ash_rules,skuld_rules,osiris_rules,hodur_rules,tower_rules,newbie_rules,summer_rules,chess_rules,board_rules,sphero_rules):
            projector = module.Projector(values)
        if projector is None and module is h08_canteen_business:
            private_projectors[key] = {"active": False}
            return own, balances, sources, row_rewards
        if not isinstance(projector, module.Projector):
            _fail("role-private-projector-missing")
        dto = deepcopy(projector.private_response_dto())
        if module is h09_resident_music and (type(dto) is not dict or set(dto) != {'response','notifications','changed'}
                or type(dto['response']) is not dict or type(dto['notifications']) is not list or type(dto['changed']) is not bool):
            _fail('role-private-projector-invalid')
        if module is h09_warchess and (type(dto) is not dict or set(dto) != {'response','notifications','claims','rewards','changed'}
                or type(dto['response']) is not dict or any(type(dto[field]) is not list for field in ('notifications','claims','rewards'))
                or type(dto['changed']) is not bool):
            _fail('role-private-projector-invalid')
        if module is h09_newbie_sign and (type(dto) is not dict or set(dto) != {'response','notifications'}
                or type(dto['response']) is not dict or type(dto['notifications']) is not list):
            _fail('role-private-projector-invalid')
        if module in (polyhedron_rules,pinball_rules,vehicle_ball_rules,kadas_rules,quanzhou_rules,rogue_card_rules,rogue_rules,ash_rules,skuld_rules,osiris_rules,newbie_rules) and (type(dto) is not dict or set(dto) != {'effects','changed','state'}
                or type(dto['effects']) is not dict or type(dto['changed']) is not bool
                or type(dto['state']) not in (dict, type(None))):
            _fail('role-private-projector-invalid')
        if module is sphero_rules and (type(dto) is not dict or set(dto) != {'effects','changed','notifications','response','state'}
                or type(dto['effects']) is not dict or type(dto['changed']) is not bool
                or type(dto['notifications']) is not list or type(dto['response']) is not dict
                or type(dto['state']) is not dict):
            _fail('role-private-projector-invalid')
        limit = (1024*1024 if module in (h08_item_use,polyhedron_rules,rogue_card_rules,rogue_rules,chess_rules,board_rules) else
                 128*1024 if module in (pinball_rules,vehicle_ball_rules,kadas_rules,quanzhou_rules) else 65536)
        if (type(dto) is not dict or len(json.dumps(dto, ensure_ascii=True,
                separators=(",", ":")).encode("ascii")) > limit):
            _fail("role-private-projector-invalid")
        private_projectors[key] = dto
    return own, balances, sources, row_rewards


def _hero_push(hero):
    # Both sc_14009.hero_info_list and sc_14007.hero use p14_pb.hero_net_rec.
    return {"hero": deepcopy(hero)}


def archive_unlock_notifications(before, after):
    previous = {row["archive_id"]: row for row in before.get("archives", [])}
    result, heroes = [], set()
    for archive in after.get("archives", []):
        prior = previous.get(archive["archive_id"], {})
        prior_slots = {row["index"] for row in prior.get("super_heart_link_list", [])}
        slots = sorted({row["index"] for row in archive.get("super_heart_link_list", [])} - prior_slots)
        if slots:
            result.append((71113, "p71_pb.sc_71113", {
                "archive_id": archive["archive_id"], "index_list": slots,
            }))
        old_heroes = {row["hero_id"] for row in prior.get("hero_story_list", [])}
        heroes.update({row["hero_id"] for row in archive.get("hero_story_list", [])} - old_heroes)
    if heroes:
        result.append((71111, "p71_pb.sc_71111", {"hero_id_list": sorted(heroes)}))
    return result


def inventory_notification(changed, balances, sources, values):
    """Preserve the distinct normal-item and dorm-furniture namespaces."""
    normal, furniture = [], []
    old_furniture = {row["furniture_id"]: row for row in values.get(58001, {}).get("furnitures", [])}
    for item_id in sorted(changed):
        if sources.get(item_id) in (15009, 17009):
            normal.append({"id": item_id, "num": balances[item_id]})
        elif sources.get(item_id) == 58001:
            furniture.append({"id": item_id, "num": balances[item_id],
                              "give_num": old_furniture.get(item_id, {}).get("give_num", 0)})
        else:
            _fail("role-inventory-namespace-invalid")
    result = {}
    if normal:
        result["normal_items"] = normal
    if furniture:
        result["back_home_list"] = furniture
    return 17023, "p17_pb.sc_17023", result


def handle_archive_rpc(connection, frame):
    """Persist the evidenced archive selections and one-time story reads."""
    from v5_server.business.h07_account_snapshot import InitializationError
    fields = {71106: {"archive_id", "type", "id"},
              71108: {"hero_id"}, 71114: {"archive_id", "index"}}
    if frame.command not in fields or not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    plan = connection._plan
    request = connection._decode_owned_rpc(
        frame, f"p71_pb.cs_{frame.command}", "role-archive-payload-invalid", fields[frame.command],
    )
    settings, now = plan._settings_store.snapshot(), plan._now()
    _day, _days, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    own, before, _sources, _rewards = plan._role_projection(now, settings, balances, sources)
    hero_id, duplicate = None, False
    if frame.command == 71106:
        archive_id, item_id = request["archive_id"], request["id"]
        if request["type"] != 1 or not archive_rules.wallpaper_eligible(own, archive_id, 1, item_id):
            connection._reject(frame.command, "role-wallpaper-not-supported")
        archive = _archive_for(own, item_id)
        if archive is None or archive["archive_id"] != archive_id:
            connection._reject(frame.command, "role-wallpaper-not-supported")
        duplicate = archive.get("selected_picture") == {"type": 1, "id": item_id}
        kind, target_id = "archive_wallpaper_hero", item_id
    elif frame.command == 71108:
        hero_id = request["hero_id"]
        if hero_id not in archive_rules.HERO_STORY_REWARDS or not archive_rules.hero_story_eligible(own, hero_id):
            connection._reject(frame.command, "role-hero-story-not-supported")
        archive = _archive_for(own, hero_id)
        duplicate = any(row["hero_id"] == hero_id and row["is_viewed"]
                        for row in archive.get("hero_story_list", [])) if archive else False
        kind, target_id = "hero_story_reward", hero_id
    else:
        archive_id, index = request["archive_id"], request["index"]
        target_id = next((story for story, rule in story_rules.SUPER_STORY_PICTURES.items()
                          if rule[:2] == (archive_id, index)), None)
        if target_id is None:
            connection._reject(frame.command, "role-super-story-not-supported")
        archive = next((row for row in own.get("archives", []) if row["archive_id"] == archive_id), None)
        duplicate = any(row["index"] == index and row["is_viewed"]
                        for row in archive.get("super_heart_link_list", [])) if archive else False
        kind = "super_story_read"
    transaction = {"kind": kind, "target_id": target_id, "items": [], "timestamp": now}
    notifications, rewards = [], []
    if not duplicate:
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        try:
            _own, after, final_sources, row_rewards = plan._role_projection(now, candidate, balances, sources)
        except (ValueError, InitializationError) as error:
            connection._reject(frame.command, str(error))
        changed = {item_id for item_id in after if after[item_id] != before.get(item_id, 0)}
        if changed:
            values = {row["command"]: row["values"] for row in plan._seed["records"]} if hasattr(plan, "_seed") else {}
            notifications.append(inventory_notification(changed, after, final_sources, values))
        rewards = row_rewards[-1]
    response = {"result": 0}
    if frame.command == 71108:
        response["reward_list"] = rewards
    return connection._encode_owned_rpc_reply(
        frame, frame.command + 1, f"p71_pb.sc_{frame.command + 1}",
        "local_role_archive_updated", response_values=response,
        notifications=notifications,
        setting=None if duplicate else ("role_transaction", (transaction, settings["revision"])),
    )


def handle_role_rpc(connection, frame):
    from v5_server.business.h07_account_snapshot import InitializationError
    if frame.command not in (73012, 73014, 14100) or not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    plan = connection._plan
    if frame.command == 73012:
        fields = {"hero_id", "item_list"}
        request_message = "p73_pb.cs_73012"
    elif frame.command == 73014:
        fields = {"hero_id"}
        request_message = "p73_pb.cs_73014"
    else:
        fields = {"archive_id", "gift_list"}
        request_message = "p14_pb.cs_14100"
    request = connection._decode_owned_rpc(
        frame, request_message, "role-rpc-payload-invalid", fields,
    )
    settings = plan._settings_store.snapshot()
    favor_gift = frame.command == 14100
    hero_id = None if favor_gift else request["hero_id"]
    target_id = request["archive_id"] if favor_gift else hero_id
    items = request["gift_list"] if favor_gift else request.get("item_list", [])
    if type(items) is not list or len(items) > 32:
        connection._reject(frame.command, "role-gift-items-invalid")
    # Validate before sorting; malformed keys and booleans must not leak errors.
    if any(type(row) is not dict or set(row) != {"id", "num"} or
           type(row["id"]) is not int or type(row["num"]) is not int for row in items):
        connection._reject(frame.command, "role-gift-items-invalid")
    transaction = {
        "kind": ("favor_gift" if favor_gift else
                 "trust_gift" if frame.command == 73012 else "trust_upgrade"),
        "target_id": target_id,
        "items": sorted(deepcopy(items), key=lambda row: row["id"]),
        "timestamp": plan._now(),
    }
    candidate = deepcopy(settings)
    candidate["role_transactions"].append(transaction)
    seed_values = ({row["command"]: row["values"] for row in plan._seed["records"]}
                   if hasattr(plan, "_seed") else {})
    achievement_enabled = favor_gift and type(seed_values.get(53001)) is dict
    before_achievements, after_achievements = {}, {}
    try:
        _day, _days, initial_balances, initial_sources = plan._daily_sign_snapshot(
            transaction["timestamp"], settings, include_role_transactions=False,
        )
        own, balances, projected_sources, rewards = plan._role_projection(
            transaction["timestamp"], candidate, initial_balances, initial_sources,
            **({"provider_overlays": after_achievements, "provider_commands": {53001}}
               if achievement_enabled else {}),
        )
    except (ValueError, InitializationError) as error:
        connection._reject(frame.command, str(error))
    changed = sorted(item_id for item_id in balances if balances[item_id] != initial_balances.get(item_id, 0))
    # Existing prior transactions are already reflected in the client inventory.
    previous_own, previous, _sources, _rewards = plan._role_projection(
        transaction["timestamp"], settings, initial_balances, initial_sources,
        **({"provider_overlays": before_achievements, "provider_commands": {53001}}
           if achievement_enabled else {}),
    )
    changed = sorted(item_id for item_id in balances if balances[item_id] != previous.get(item_id, 0))
    notifications = []
    if changed:
        values = {row["command"]: row["values"] for row in plan._seed["records"]} if hasattr(plan, "_seed") else {}
        notifications.append(inventory_notification(changed, balances, projected_sources, values))
    if frame.command == 73012:
        hero = next(row for row in own["hero_info_list"] if row["hero_base_info"]["id"] == hero_id)
        notifications.append((14007, "p14_pb.sc_14007", _hero_push(hero)))
    elif frame.command == 73014:
        notifications.extend(archive_unlock_notifications(previous_own, own))
    if favor_gift:
        if achievement_enabled:
            from v5_server.business.h08_achievement import progress_notification
            update = progress_notification(
                before_achievements.get(53001, seed_values[53001]),
                after_achievements.get(53001, seed_values[53001]),
            )
            if update is not None:
                notifications.append(update)
        response_command = 14101
        response_message = "p14_pb.sc_14101"
        event_code = "local_favor_gift_sent"
        response_values = {"result": 0}
    else:
        response_command = frame.command + 1
        response_message = f"p73_pb.sc_{frame.command + 1}"
        event_code = "local_trust_gift_sent" if frame.command == 73012 else "local_trust_upgraded"
        response_values = {"result": 0} if frame.command == 73012 else {"result": 0, "reward_list": rewards[-1]}
    return connection._encode_owned_rpc_reply(
        frame, response_command, response_message, event_code,
        setting=("role_transaction", (transaction, settings["revision"])),
        response_values=response_values,
        notifications=notifications,
    )
