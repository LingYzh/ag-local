"""Replay bounded local role transactions and serve archive/trust RPCs.

The save records intent, never caller-selected experience or reward amounts.
Inventory and hero state are recomputed from the bound snapshot and current
client rules before a response is encoded or a transaction is committed.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
from v5_server.business import h07_favor_gifts as favor_rules
from v5_server.business import h07_trust_gifts as trust_rules
from v5_server.business import h07_role_stories as story_rules
from v5_server.business import h07_role_collections as collections
from v5_server.business import h07_role_archive_rules as archive_rules
from v5_server.business import h07_task_rewards as task_rules


_UINT32_MAX = 0xFFFFFFFF
RULES_SHA256 = sha256(json.dumps(
    {"trust": trust_rules.RULES_SHA256, "favor": favor_rules.RULES_SHA256,
     "stories": story_rules.RULES_SHA256, "archive": archive_rules.RULES_SHA256,
     "tasks": task_rules.RULES_SHA256},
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
    }


def project_role_transactions(values, settings, now, balances, sources):
    """Return a fresh own-account value, inventory, and per-row derived rewards."""
    own = deepcopy(values[14009])
    favor_rules.ensure_owned_archives(own)
    archive_rules.sync_archive_unlocks(own)
    heroes = {row["hero_base_info"]["id"]: row for row in own["hero_info_list"]}
    balances, sources = dict(balances), dict(sources)
    ledger = settings.get("role_transactions", [])
    if type(ledger) is not list or len(ledger) > 1024:
        _fail("role-transaction-ledger-invalid")
    prior_time = 0
    row_rewards = []
    pictures = collections.initial_picture_state(values)
    tasks = task_rules.initial_task_state(values.get(28001, {}).get("assignment_list", []))
    for transaction in ledger:
        if type(transaction) is not dict or set(transaction) != {"kind", "target_id", "items", "timestamp"}:
            _fail("role-transaction-invalid")
        timestamp = transaction["timestamp"]
        if type(timestamp) is not int or not 1 <= timestamp <= min(now, _UINT32_MAX) or timestamp < prior_time:
            _fail("role-transaction-time-invalid")
        prior_time = timestamp
        target_id, kind, items = transaction["target_id"], transaction["kind"], transaction["items"]
        if kind == "task_reward":
            if items != [] or type(target_id) is not int or target_id not in task_rules.TASK_RULES:
                _fail("task-transaction-invalid")
            task_rules.validate_claim_period(values, timestamp)
            for item_id, _amount in task_rules.TASK_RULES[target_id][2]:
                expected = task_rules.ITEM_SOURCES[item_id]
                if item_id in sources and sources[item_id] != expected:
                    _fail("task-item-source")
                sources.setdefault(item_id, expected)
            rewards, _progress = task_rules.apply_task_claim(
                {"id": target_id, "timestamp": timestamp}, tasks, balances, sources,
            )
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
            row_rewards.append([])
            continue

        hero_id = target_id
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
    try:
        _day, _days, initial_balances, initial_sources = plan._daily_sign_snapshot(
            transaction["timestamp"], settings, include_role_transactions=False,
        )
        own, balances, projected_sources, rewards = plan._role_projection(
            transaction["timestamp"], candidate, initial_balances, initial_sources,
        )
    except (ValueError, InitializationError) as error:
        connection._reject(frame.command, str(error))
    changed = sorted(item_id for item_id in balances if balances[item_id] != initial_balances.get(item_id, 0))
    # Existing prior transactions are already reflected in the client inventory.
    previous_own, previous, _sources, _rewards = plan._role_projection(
        transaction["timestamp"], settings, initial_balances, initial_sources,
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
