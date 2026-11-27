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
from v5_server.business import h07_local_resources as resource_rules
from v5_server.business import h07_station_shop as shop_rules
from v5_server.business import h07_mail_attachments as mail_rules
from v5_server.business import h07_character_growth as growth_rules
from v5_server.business import h07_passport as passport_rules
from v5_server.business import h07_client_guides as guide_rules
from v5_server.business import h07_gear_rpc as gear_rules
from v5_server.business import h07_mimir_plans as mimir_plan_rules
from v5_server.business import h07_equipment as equipment_rules
from v5_server.business import h08_item_grant_rules as item_grant_rules
from v5_server.business.h09_history import is_history


_UINT32_MAX = 0xFFFFFFFF
RULES_SHA256 = sha256(json.dumps(
    {"trust": trust_rules.RULES_SHA256, "favor": favor_rules.RULES_SHA256,
     "stories": story_rules.RULES_SHA256, "archive": archive_rules.RULES_SHA256,
     "tasks": task_rules.RULES_SHA256, "resources": resource_rules.RULES_SHA256,
     "station_shop": shop_rules.RULES_SHA256, "mail": mail_rules.RULES_SHA256,
     "growth": growth_rules.RULES_SHA256, "passport": passport_rules.RULES_SHA256,
     "hero_star": growth_rules.star_rules.RULES_SHA256,
     "mail_delete": mail_rules.DELETE_RULES_SHA256,
     "mimir_apply": mimir_plan_rules.APPLY_RULES_SHA256,
     "equip_unload_all": equipment_rules.EQUIP_UNLOAD_ALL_RULES_SHA256,
     "weak_guides": guide_rules.RULES_SHA256,
     "item_grants": item_grant_rules.RULES_SHA256,
     "wallet_wire_maximum": {"15009": 0x7FFFFFFF, "17009": _UINT32_MAX},
     "gear": {module.__name__: module.RULES_SHA256 for module in gear_rules.modules()}},
    sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code):
    raise ValueError(code)


def _archive_for(own, hero_id):
    archive_id = next((aid for aid, forms in ARCHIVE_HERO_IDS.items() if hero_id in forms), None)
    return next((row for row in own.get("archives", []) if row.get("archive_id") == archive_id), None)


def allowed_role_targets(own):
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
        "task_activity_reward": set(task_rules.ACTIVITY_BOX_TARGETS),
        **resource_rules.allowed_resource_targets(),
        **shop_rules.allowed_shop_targets(),
        **growth_rules.allowed_growth_targets(own),
    }


def project_role_transactions(values, settings, now, balances, sources, *, navigation_catalog=None,
                              provider_overlays=None, checkpoint=None, provider_commands=None,
                              private_projectors=None, transition_observer=None):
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
        restored = checkpoint.restore(context, ledger, now, read_only=True)
        if restored is not None:
            state, offset = restored
            if offset == len(ledger):
                # A read of the already validated prefix needs only detached
                # public outputs and small period-aware station/resource views.
                # Do not clone every historical business projector merely to
                # inspect the current wallet before applying the next request.
                state = {
                    **state,
                    **deepcopy({key: state[key] for key in ("own", "balances", "sources", "row_rewards")}),
                    "gear_projectors": {key: copy(projector) for key, projector
                                        in state["gear_projectors"].items()},
                    "resource_projector": deepcopy(state["resource_projector"]),
                }
            else:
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

    def observe_task(transaction):
        if observation_trace is None:
            task_projector.observe_transaction(transaction)
        else:
            observation_trace.observe(task_projector, transaction)

    for transaction_position, transaction in enumerate(ledger[offset:], offset + 1):
        if type(transaction) is not dict:
            _fail("role-transaction-invalid")
        # Business consumes ingredients at each ledger boundary, before any
        # other domain can spend or grant the same inventory.
        from v5_server.business import h08_canteen_business
        business_key = h08_canteen_business.REPLAY_KEY
        business = gear_projectors.get(business_key)
        if business is not None:
            timestamp = transaction.get("timestamp")
            if type(timestamp) is not int or not 1 <= timestamp <= min(now, _UINT32_MAX) or timestamp < prior_time:
                _fail("role-transaction-time-invalid")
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
            gear_values = gear_rules.replay_provider_values(values, gear_projectors)
            wallet_sources = (sources if transaction["kind"] in {
                "configured_shop_purchase", "daily_shop_assets_buy", "asset_item_use",
                "trust_gift_exchange", "module_material_resolve", "weapon_module_upgrade", "servant_decompose", "servant_merge",
                "item_exchange",
                "accumulate_sign_reward", "canteen_task_claim",
                *h08_canteen_business.TRANSACTION_KINDS,
                "equip_decompose",
                "diamond_exchange",
                "total_recharge_claim", "total_recharge_append", "version_recharge_claim",
                "relation_story_reward",
                "newbie_level_reward",
                "activity_point_reward",
                "skin_story_reward",
            } else None)
            gear_values = gear_rules.preview_values_with_balances(gear_values, balances, wallet_sources)
            if task_projector.user_level is not None and type(values.get(12009)) is dict:
                gear_values[12009] = dict(values[12009], user_level=task_projector.user_level)
            if task_projector.total_exp is not None and type(values.get(23009)) is dict:
                gear_values[23009] = dict(values[23009], total_exp=task_projector.total_exp)
            # Multiple domains can update the same provider (equipment growth
            # and enchantment). Always start from the previous complete value.
            if key not in gear_projectors or not isinstance(gear_projectors[key], gear_module.Projector):
                gear_projectors[key] = gear_rules.replay_projector(gear_module, gear_values)
            if getattr(checkpoint, 'strict', False):
                checkpoint.runtime.bind_projector(gear_module,gear_projectors[key])
            observe_transition = (transition_observer is not None and transaction['kind'] in {
                'canteen_task_claim','canteen_business_claim','expired_material_claim','seizure_reward',
                'chapter_story_replay','chapter_battle','chapter_mainline_clear',
                'resource_battle','resource_sweep','equip_battle','equip_sweep',
                'joint_battle','joint_sweep','seizure_battle_result','station_finish'})
            before_transition = deepcopy(gear_projectors[key]) if observe_transition else None
            proof_values = (deepcopy({command:gear_values[command]
                for command in (15009,17009,17007,35011,58001,58003,67001,10503) if command in gear_values})
                if observe_transition else None)
            row_rewards.append(gear_projectors[key].apply(transaction, own, gear_values, balances, sources))
            if getattr(checkpoint, 'strict', False):
                checkpoint.runtime.accept_projector(gear_module,gear_projectors[key])
            if observe_transition:
                transition_observer(transaction_position,transaction,before_transition,
                    deepcopy(gear_projectors[key]),proof_values)
            gear_rules.accept_provider_updates(gear_module, gear_projectors[key], gear_projectors)
            observe_task(transaction)
            continue
        fields = {"kind", "target_id", "items", "timestamp"}
        if transaction.get("kind") == "hero_one_key":
            fields |= {"level", "break_list"}
        elif transaction.get("kind") == "weapon_one_key":
            fields |= {"level", "breakthrough_times"}
        if set(transaction) != fields:
            _fail("role-transaction-invalid")
        timestamp = transaction["timestamp"]
        if type(timestamp) is not int or not 1 <= timestamp <= min(now, _UINT32_MAX) or timestamp < prior_time:
            _fail("role-transaction-time-invalid")
        prior_time = timestamp
        target_id, kind, items = transaction["target_id"], transaction["kind"], transaction["items"]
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
            observe_task(transaction)
            continue
        if kind in passport_rules.TRANSACTION_KINDS:
            if passport_projector is None:
                passport_projector = passport_rules.PassportProjector(values)
            row_rewards.append(passport_projector.apply(transaction, balances, sources))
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
        if kind == "task_reward":
            if items != [] or type(target_id) is not int or target_id not in task_rules.TASK_RULES:
                _fail("task-transaction-invalid")
            task_rules.validate_claim_period(values, timestamp, task_id=target_id)
            if task_projector is None:
                task_projector = task_rules.TaskProjector(values)
            rewards, _progress = task_projector.claim_task(
                {"id": target_id, "timestamp": timestamp}, balances, sources,
            )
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
        row_rewards.append(deepcopy(rewards))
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
    # The checkpoint above represents only the ledger boundary. Advance a
    # detached business projector and wallet to this read's observation time.
    from v5_server.business import h08_canteen_business
    business_key = h08_canteen_business.REPLAY_KEY
    if business_key in gear_projectors:
        gear_projectors[business_key] = deepcopy(gear_projectors[business_key])
        gear_projectors[business_key].advance_inventory(now, balances, sources)
    if provider_overlays is not None:
        # An explicitly requested account-level dependency must reflect XP
        # earned by earlier intents, including during the response preview.
        if (task_projector is not None and provider_commands is not None
                and 12009 in provider_commands and type(values.get(12009)) is dict
                and task_projector.user_level is not None):
            provider_overlays[12009] = dict(values[12009], user_level=task_projector.user_level)
        from v5_server.business import h08_configured_shop
        configured_key = gear_rules.projector_key(h08_configured_shop)
        if (configured_key not in gear_projectors
                and any(h08_configured_shop.allowed_targets(values).values())):
            gear_projectors[configured_key] = h08_configured_shop.Projector(values)
        if 20009 not in gear_projectors:
            # Shop 2 owns only one row of this shared provider. Its render is
            # merged after the existing station/shop-10 overlay by the plan.
            from v5_server.business import h08_daily_shop
            if any(h08_daily_shop.allowed_targets(values).values()):
                gear_projectors[20009] = h08_daily_shop.Projector(values)
        if 42001 in values and 42001 not in gear_projectors:
            # Daily refresh counters also expire before the first new local
            # joint operation. Old resource intents retain their old semantics.
            from v5_server.business import h08_joint_rotation
            gear_projectors[42001] = h08_joint_rotation.Projector(values)
        from v5_server.business import h08_canteen_claim
        canteen_key = gear_rules.projector_key(h08_canteen_claim)
        if (canteen_key not in gear_projectors and type(values.get(58001)) is dict
                and h08_canteen_claim._clock(values) is not None
                and h08_canteen_claim._daily_provider_valid(values[58001])):
            gear_projectors[canteen_key] = h08_canteen_claim.Projector(values)
        elif canteen_key in gear_projectors:
            # Observation-time resets must not mutate the ledger checkpoint.
            gear_projectors[canteen_key] = deepcopy(gear_projectors[canteen_key])
        if 35011 in values and 35011 not in gear_projectors:
            # Weekly expiry also applies before the first local reward claim.
            from v5_server.business import h08_seizure_rewards
            gear_projectors[35011] = h08_seizure_rewards.Projector(values)
        if 67001 not in gear_projectors:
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
                    and not (key == business_key and 58003 in provider_commands)):
                continue
            if hasattr(projector, "advance"):
                projector.advance(now)
            if key == business_key and provider_commands is not None:
                business_overlays = dict(provider_overlays)
                projector.render_into(business_overlays)
                for business_command in (58001, 58003):
                    if business_command in provider_commands and business_command in business_overlays:
                        provider_overlays[business_command] = business_overlays[business_command]
            else:
                projector.render_into(provider_overlays)
        # Existing entry-open intents own only this weekly flag. Their seed
        # queues must never overwrite queues changed by station transactions.
        if resource_projector is not None and 67001 in provider_overlays:
            resource_projector.advance(now)
            # Only the weekly-open flag is needed here; cloning every seed
            # provider would copy the whole account once more on every replay.
            resource_values = resource_projector.render_into({67001: values[67001]})
            if 67001 in resource_values and "weekly_scene_open" in resource_values[67001]:
                provider_overlays[67001]["weekly_scene_open"] = resource_values[67001]["weekly_scene_open"]
    if private_projectors is not None:
        from v5_server.business import h08_idol_pve, h08_canteen_claim
        allowed = {gear_rules.projector_key(module): module
                   for module in (h08_idol_pve, h08_canteen_claim, h08_canteen_business)}
        if type(private_projectors) is not dict or len(private_projectors) != 1:
            _fail("role-private-projector-request-invalid")
        key = next(iter(private_projectors))
        module = allowed.get(key)
        if module is None:
            _fail("role-private-projector-request-invalid")
        projector = gear_projectors.get(key)
        if projector is None and module is h08_canteen_business:
            private_projectors[key] = {"active": False}
            return own, balances, sources, row_rewards
        if not isinstance(projector, module.Projector):
            _fail("role-private-projector-missing")
        dto = deepcopy(projector.private_response_dto())
        if (type(dto) is not dict or len(json.dumps(dto, ensure_ascii=True,
                separators=(",", ":")).encode("ascii")) > 65536):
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
