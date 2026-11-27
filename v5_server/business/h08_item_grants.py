"""Atomic deterministic routing for frozen shop and fixed-package rewards."""
from __future__ import annotations

from collections import Counter
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from dataclasses import dataclass
from typing import Iterable

from v5_server.business import h08_equip_battles
from v5_server.business import h08_item_grant_rules as rules
from v5_server.business import h07_servants_rules

_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_MAX_ROWS = 256
_MAX_INSTANCES = 256

_PROFILE_ROUTES = {
    11: ("icon_list", "lasted_item_info"),
    12: ("icon_frame_list", "lasted_item_info"),
    13: ("all_sticker_list", "uint32"),
    18: ("all_background_list", "uint32"),
    21: ("poster_background_list", "lasted_item_info"),
    22: ("tag_info_list", "lasted_item_info"),
    23: ("information_background_list", "lasted_item_info"),
    25: ("all_foreground_list", "uint32"),
    26: ("chat_bubble_list", "lasted_item_info"),
}
_WALLET_TYPES = {1: 15009, 4: 17009, 5: 17009, 6: 17009, 10: 17009, 14: 17009, 20: 17009}
_PROVIDER_FIELDS = {15009: ("currency_list", "id"),
                    17009: ("material_list", "id"),
                    58001: ("furnitures", "furniture_id")}


@dataclass(frozen=True)
class GrantResult:
    own: dict
    provider_updates: dict[int, dict]
    wallet_rewards: dict[int, int]
    wallet_sources: dict[int, int]
    notifications: list[tuple[int, str, dict]]


def _fail(code: str) -> None:
    raise ValueError("item-grant-" + code)


def _uint(value: object, *, maximum: int = _UINT32_MAX,
          positive: bool = False) -> bool:
    return (type(value) is int and (value > 0 if positive else value >= 0)
            and value <= maximum)


def _validated_rewards(rewards: object) -> list[tuple[int, int, dict]]:
    if type(rewards) is not list or len(rewards) > _MAX_ROWS:
        _fail("reward-list-invalid")
    result = []
    for row in rewards:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("num"), positive=True)):
            _fail("reward-row-invalid")
        item_id = row["id"]
        rule = rules.ITEM_RULES.get(item_id)
        if type(rule) is not dict:
            _fail("unknown-item")
        if rule.get("type") not in rules.SUPPORTED_TYPES:
            _fail("unsupported-item-type")
        result.append((item_id, row["num"], rule))
    return result


def _type_counts(rewards: object, item_type: int) -> int:
    rows = _validated_rewards(rewards)
    count = sum(num for _item_id, num, rule in rows if rule["type"] == item_type)
    if count > _MAX_INSTANCES:
        _fail("instance-count-limit")
    return count


def servant_reward_count(rewards: object) -> int:
    """Return the exact number of new servant instances described by rewards."""
    return _type_counts(rewards, 9)


def equipment_reward_count(rewards: object) -> int:
    """Return the exact number of equipment instances described by rewards."""
    return _type_counts(rewards, 7)


def validate_mainline_instance_transaction(transaction: object) -> None:
    """Validate the fixed 1030106 first-clear equipment allocation."""
    if (type(transaction) is not dict or set(transaction) !=
            {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or transaction.get('kind') != 'mainline_instance_reward'
            or transaction.get('target_id') != 1030106
            or transaction.get('items') != [{'id': 410029, 'num': 1}]):
        _fail('mainline-instance-invalid')
    _timestamp(transaction['timestamp'])
    request = transaction['request']
    if type(request) is not dict or set(request) != {'equipment_uids'} or type(request['equipment_uids']) is not list:
        _fail('mainline-instance-invalid')
    _uids(request['equipment_uids'], 1, maximum=_UINT32_MAX, kind='equipment')


def validate_mainline_instance_pair(battle: object, transaction: object) -> None:
    """Require a matching immediately preceding first-clear fact."""
    validate_mainline_instance_transaction(transaction)
    if (type(battle) is not dict or battle.get('kind') != 'chapter_mainline_clear'
            or battle.get('target_id') != 1030106 or battle.get('timestamp') != transaction['timestamp']
            or type(battle.get('request')) is not dict
            or battle['request'].get('first_clear') is not True
            or battle['request'].get('outcome') != 1):
        _fail('mainline-instance-pair-invalid')


def task_instance_rewards(task_id: int) -> list[dict]:
    """Return only the configured equipment and servant rows for a task."""
    from v5_server.business.h07_task_rewards import TASK_RULES
    if type(task_id) is not int or task_id not in TASK_RULES:
        _fail("task-unknown")
    rows = [{"id": item_id, "num": count} for item_id, count in TASK_RULES[task_id][2]]
    parsed = _validated_rewards(rows)
    result = []
    provider_ids = {row['id'] for row in task_provider_rewards(task_id)}
    from .h09_autochess_progress_data import TASKS as chess_tasks
    for item_id, count, rule in parsed:
        if rule["type"] in (7, 9):
            result.append({"id": item_id, "num": count})
        elif task_id in chess_tasks and rule["type"] == 15 and wallet_provider(item_id) == 58001:
            continue
        elif rule["type"] not in _WALLET_TYPES and item_id not in provider_ids:
            _fail("task-reward-type-unsupported")
    return result


def task_provider_rewards(task_id: int) -> list[dict]:
    """Only exact frozen provider-routed task profile rewards."""
    from v5_server.business.h07_task_rewards import TASK_RULES
    from v5_server.business.h09_resident_music_rules import TASKS
    if type(task_id) is not int or task_id not in TASK_RULES:
        _fail('task-unknown')
    configured = TASKS.get(task_id)
    from .h09_ash_data import TASKS as ASH_TASKS
    ash = task_id in ASH_TASKS
    from .h09_skuld_data import TASKS as SKULD_TASKS
    skuld = task_id in SKULD_TASKS
    from .h09_osiris_data import TASKS as OSIRIS_TASKS
    osiris = task_id in OSIRIS_TASKS
    from .h09_newbie_v3_tasks import ALL_IDS as MODERN_TASK_IDS, native_task
    modern = task_id in MODERN_TASK_IDS
    from v5_server.business.h09_vehicle_ball_rules import (
        TASKS as VEHICLE_BALL_TASKS, PROFILE_TASK_REWARDS as VEHICLE_BALL_PROFILE_REWARDS)
    vehicle_ball = task_id in VEHICLE_BALL_TASKS
    from v5_server.business.h09_kadas_task_rules import (
        TASKS as KADAS_TASKS, PROFILE_TASK_REWARDS as KADAS_PROFILE_TASK_REWARDS)
    kadas = task_id in KADAS_TASKS
    from .h09_summer_pub_data import TASKS as summer_tasks
    from .h09_autochess_progress_data import TASKS as chess_tasks
    from v5_server.business.h09_rogue_card_rules import TASKS as ROGUE_CARD_TASKS
    rogue_card = task_id in ROGUE_CARD_TASKS
    if task_id in chess_tasks:
        configured = chess_tasks[task_id]
    elif task_id in summer_tasks:
        configured = summer_tasks[task_id]
    elif ash:
        configured = ASH_TASKS[task_id]
    elif skuld:
        configured = SKULD_TASKS[task_id]
    elif osiris:
        configured = OSIRIS_TASKS[task_id]
    elif modern:
        configured = native_task(task_id)
    elif vehicle_ball:
        configured = VEHICLE_BALL_TASKS[task_id]
    elif kadas:
        configured = KADAS_TASKS[task_id]
    elif rogue_card:
        configured = ROGUE_CARD_TASKS[task_id]
    if configured is None and rogue_card:
        configured = ROGUE_CARD_TASKS[task_id]
    if configured is None:
        return []
    expected = (configured['type'], configured['need'], tuple(tuple(row) for row in configured['reward']), configured['activity_id'])
    if TASK_RULES[task_id] != expected:
        _fail('music-task-rule-mismatch')
    rows = _validated_rewards([{'id': item, 'num': count} for item, count in expected[2]])
    result = []
    for item, count, rule in rows:
        if task_id in chess_tasks:
            if (task_id,item,count) in {(40501017,2200105,1), (40502009,7024,1)}:
                result.append({'id':item,'num':count})
            elif wallet_provider(item) is None:
                _fail('autochess-task-reward-unsupported')
            continue
        if task_id in summer_tasks:
            if rule['type'] in _PROFILE_ROUTES or rule['type'] == 8:
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('summer-pub-task-reward-unsupported')
            continue
        if vehicle_ball:
            if rule['type'] in _PROFILE_ROUTES:
                if (item, count) not in VEHICLE_BALL_PROFILE_REWARDS.get(task_id, ()):
                    _fail('vehicle-ball-task-provider-unsupported')
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('vehicle-ball-task-reward-unsupported')
            continue
        if kadas:
            if rule['type'] in _PROFILE_ROUTES:
                if (item, count) not in KADAS_PROFILE_TASK_REWARDS.get(task_id, ()):
                    _fail('kadas-task-provider-unsupported')
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('kadas-task-reward-unsupported')
            continue
        if rogue_card:
            if rule['type'] == 8:
                if (task_id, item, count) != (50005130, 105401, 1) or not rule.get('permanent'):
                    _fail('rogue-card-task-skin-unsupported')
                result.append({'id': item, 'num': count})
            elif rule['type'] in _PROFILE_ROUTES:
                expected_profile = {(50005007, 9019, 1), (50005131, 6053, 1)}
                if (task_id, item, count) not in expected_profile or rule.get('time_configured'):
                    _fail('rogue-card-task-profile-unsupported')
                if rule['type'] == 21 and not rule.get('permanent'):
                    _fail('rogue-card-task-scene-unsupported')
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('rogue-card-task-reward-unsupported')
            continue
        if modern:
            # Exact native330 rows only. Fragments and skins retain their
            # existing own/profile router, never a made-up wallet namespace.
            if rule['type'] in (3, 8):
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('newbie-task-provider-unsupported')
            continue
        if osiris:
            if rule['type'] in _PROFILE_ROUTES:
                if (task_id, item, count) != (40103004, 2928, 1):
                    _fail('osiris-task-provider-unsupported')
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('osiris-task-reward-unsupported')
            continue
        if skuld:
            if rule['type'] in _PROFILE_ROUTES:
                if (task_id, item, count) != (40001024, 2924, 1):
                    _fail('skuld-task-provider-unsupported')
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('skuld-task-reward-unsupported')
            continue
        if ash:
            if rule['type'] in _PROFILE_ROUTES:
                if (task_id, item, count) not in ((40401020, 7023, 1),
                        (40401022, 2200017, 1), (40401024, 2931, 1)):
                    _fail('ash-task-provider-unsupported')
                result.append({'id': item, 'num': count})
            elif rule['type'] not in _WALLET_TYPES:
                _fail('ash-task-reward-unsupported')
            continue
        if rule['type'] == 22:
            if (task_id, item, count) != (40601008, 7025, 1):
                _fail('music-task-provider-unsupported')
            result.append({'id': item, 'num': count})
        elif rule['type'] not in _WALLET_TYPES:
            _fail('music-task-reward-unsupported')
    return result


def validate_task_provider_transaction(tx: object) -> None:
    if (type(tx) is not dict or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or tx.get('kind') != 'task_provider_reward' or tx.get('items') != [] or tx.get('request') != {}):
        _fail('task-provider-transaction-invalid')
    _timestamp(tx.get('timestamp'))
    if not task_provider_rewards(tx.get('target_id')):
        _fail('task-provider-reward-required')


def validate_task_instance_transaction(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "task_instance_reward"
            or transaction.get("items") != []):
        _fail("task-transaction-invalid")
    _timestamp(transaction.get("timestamp"))
    rows = task_instance_rewards(transaction.get("target_id"))
    if not rows:
        _fail("task-instance-reward-required")
    request = transaction.get("request")
    if type(request) is not dict or set(request) != {"servant_uids", "equipment_uids"}:
        _fail("task-request-invalid")
    if type(request["servant_uids"]) is not list or type(request["equipment_uids"]) is not list:
        _fail("task-request-invalid")
    _uids(request["servant_uids"], servant_reward_count(rows), maximum=_UINT64_MAX, kind="servant")
    _uids(request["equipment_uids"], equipment_reward_count(rows), maximum=_UINT32_MAX, kind="equipment")


def build_task_grant_transactions(plan, settings, task_ids, now) -> list[dict]:
    from v5_server.business.h07_gear_rpc import next_instance_ids
    _timestamp(now)
    if (type(task_ids) is not list or any(type(task_id) is not int for task_id in task_ids)
            or len(task_ids) != len(set(task_ids))):
        _fail("task-ids-invalid")
    rewards = [task_instance_rewards(task_id) for task_id in task_ids]
    provider_rewards = [task_provider_rewards(task_id) for task_id in task_ids]
    servant_counts = [servant_reward_count(rows) for rows in rewards]
    equipment_counts = [equipment_reward_count(rows) for rows in rewards]
    servants = next_instance_ids(plan, settings, sum(servant_counts), namespace="servant") if sum(servant_counts) else []
    equipment = next_instance_ids(plan, settings, sum(equipment_counts), namespace="equip") if sum(equipment_counts) else []
    result, si, ei = [], 0, 0
    for task_id, rows, provider, sc, ec in zip(task_ids, rewards, provider_rewards, servant_counts, equipment_counts):
        if rows and provider:
            _fail('task-mixed-provider-instance-unsupported')
        tx = {"kind": "task_instance_reward" if rows else "task_provider_reward" if provider else "task_reward",
              "target_id": task_id, "items": [], "timestamp": now}
        if rows:
            tx["request"] = {"servant_uids": servants[si:si + sc],
                             "equipment_uids": equipment[ei:ei + ec]}
            validate_task_instance_transaction(tx)
        elif provider:
            tx['request'] = {}
            validate_task_provider_transaction(tx)
        result.append(tx)
        si += sc
        ei += ec
    return result


def wallet_provider(item_id: int) -> int | None:
    """Return the durable wallet provider for a supported, non-expiring stack."""
    rule = rules.ITEM_RULES.get(item_id) if type(item_id) is int else None
    if type(rule) is not dict or rule.get("time_configured"):
        return None
    if rule.get("type") == 15:
        return 58001
    return _WALLET_TYPES.get(rule.get("type"))


def permanent_selections(rewards: object) -> tuple[dict[int, set[int]], set[int]]:
    """Read permanent hero-skin and scene selections without state or mutation."""
    skins_by_hero: dict[int, set[int]] = {}
    scenes: set[int] = set()
    for _item_id, _num, rule in _validated_rewards(rewards):
        item_type = rule["type"]
        if item_type == 8:
            if rule.get("permanent"):
                skins_by_hero.setdefault(rule["hero_id"], set()).add(rule["skin_id"])
        elif item_type == 21:
            if rule.get("permanent"):
                scenes.add(rule["scene_id"])
    return skins_by_hero, scenes


def _timestamp(value: object) -> int:
    if not _uint(value, maximum=_UINT32_MAX, positive=True):
        _fail("timestamp-invalid")
    return value


def _provider(values: dict, command: int, field: str) -> dict:
    value = values.get(command)
    if type(value) is not dict or type(value.get(field)) is not list:
        _fail(f"provider-{command}-unavailable")
    return value


def _wallet_rows(values: dict, provider_id: int, item_id: int) -> tuple[list, int, int]:
    field, id_field = _PROVIDER_FIELDS[provider_id]
    value = _provider(values, provider_id, field)
    rows = value[field]
    matches = []
    for row in rows:
        if type(row) is dict and row.get(id_field) == item_id:
            matches.append(row)
    if len(matches) > 1:
        _fail("wallet-item-duplicate")
    if not matches:
        return rows, 0, 0
    row = matches[0]
    if provider_id == 58001:
        if (set(row) != {"furniture_id", "num", "give_num"}
                or not _uint(row.get("furniture_id"), positive=True)
                or not _uint(row.get("num")) or not _uint(row.get("give_num"))):
            _fail("furniture-row-invalid")
        return rows, row["num"], row["give_num"]
    if (set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
            or not _uint(row.get("id"), positive=True)
            or not _uint(row.get("num"))
            or ("time_valid" in row
                and (type(row["time_valid"]) is not int or row["time_valid"] != 0))):
        _fail("wallet-row-invalid")
    return rows, row["num"], 0


def _existing_piece_counts(own: dict) -> tuple[list, dict[int, int]]:
    rows = own.get("piece_list")
    if type(rows) is not list:
        _fail("piece-list-unavailable")
    counts: dict[int, int] = {}
    for row in rows:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("num")) or row["id"] in counts):
            _fail("piece-row-invalid")
        counts[row["id"]] = row["num"]
    return rows, counts


def _hero_rows(own: dict) -> tuple[list, dict[int, dict]]:
    rows = own.get("hero_info_list")
    if type(rows) is not list:
        _fail("hero-list-unavailable")
    by_id: dict[int, dict] = {}
    for row in rows:
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("hero-row-invalid")
        hero_id = row["hero_base_info"].get("id")
        if not _uint(hero_id, positive=True) or hero_id in by_id:
            _fail("hero-id-invalid-or-duplicate")
        by_id[hero_id] = row
    return rows, by_id


def _locked_hero_row(hero_id: int, *, template: dict | None = None) -> dict:
    if template is None:
        template = rules.HERO_TEMPLATES.get(hero_id)
    if type(template) is not dict:
        _fail("hero-template-unavailable")
    base = {
        "id": hero_id,
        "level": 1,
        "star": template["star"],
        "exp": 0,
        "skill": [{"skill_id": skill_id, "skill_level": 1}
                  for skill_id in template["skill_ids"]],
        "weapon": {"exp": 0, "breakthrough": 0},
        "using_astrolabe": [],
        "unlock_astrolabe": [],
        "using_skin": 0,
        "break_level": 0,
        "exclusive_skill_list": [],
        "weapon_module_level": 0,
        "skill_intensify_attribute_list": [],
        "battle_using_skin": 0,
    }
    return {
        "hero_base_info": base,
        "unlock": 0,
        "equip": [],
        "clear_times": 0,
        "clear_mission_list": [],
        "unlocked_skin": [],
        "weapon_module_assignment": 0,
        "trust": {"level": 0, "exp": 0, "mood": 1, "relation": {"tier_list": []}},
    }


def _profile_rows(provider: dict, field: str, wire: str,
                  timestamp: int) -> tuple[list, dict[int, object]]:
    if field not in provider:
        provider[field] = []
    rows = provider[field]
    if type(rows) is not list:
        _fail("profile-list-invalid")
    by_id: dict[int, object] = {}
    for row in rows:
        if wire == "uint32":
            if not _uint(row, positive=True):
                _fail("profile-id-invalid")
            item_id = row
        else:
            if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                    or not _uint(row.get("lasted_time"))
                    or not _uint(row.get("obtain_time", 0))
                    or row.get("obtain_time", 0) > timestamp):
                _fail("profile-row-invalid")
            item_id = row["id"]
        if item_id in by_id:
            _fail("profile-item-duplicate")
        by_id[item_id] = row
    return rows, by_id


def _grant_profile_item(provider: dict, item_id: int, route: tuple[str, str],
                        timestamp: int) -> bool:
    field, wire = route
    rows, by_id = _profile_rows(provider, field, wire, timestamp)
    existing = by_id.get(item_id)
    if wire == "uint32":
        if existing is not None:
            return False
        rows.append(item_id)
        return True
    if existing is not None and existing["lasted_time"] == 0:
        return False
    if existing is not None:
        existing["lasted_time"] = 0
        existing["obtain_time"] = timestamp
    else:
        rows.append({"id": item_id, "lasted_time": 0, "obtain_time": timestamp})
    return True


def _servant_provider(values: dict) -> tuple[dict, list, set[int]]:
    provider = values.get(46011)
    if type(provider) is not dict or type(provider.get("servant_list")) is not list:
        _fail("servant-provider-unavailable")
    rows = provider["servant_list"]
    uids: set[int] = set()
    for row in rows:
        if (type(row) is not dict
                or not _uint(row.get("uid"), maximum=_UINT64_MAX, positive=True)
                or ("id" in row and not _uint(row.get("id"), positive=True))
                or row["uid"] in uids):
            _fail("servant-row-invalid")
        uids.add(row["uid"])
    return provider, rows, uids


def _equipment_provider(values: dict) -> tuple[dict, list, set[int]]:
    provider = values.get(13009)
    if type(provider) is not dict or type(provider.get("equip_list")) is not list:
        _fail("equipment-provider-unavailable")
    rows = provider["equip_list"]
    uids: set[int] = set()
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("equip_id"), positive=True)
                or row["equip_id"] in uids):
            _fail("equipment-row-invalid")
        uids.add(row["equip_id"])
    return provider, rows, uids


def _uids(value: object, count: int, *, maximum: int, kind: str) -> list[int]:
    if type(value) not in (tuple, list) or len(value) != count:
        _fail(f"{kind}-uid-count-mismatch")
    result = list(value)
    if (any(not _uint(uid, maximum=maximum, positive=True) for uid in result)
            or len(set(result)) != len(result)):
        _fail(f"{kind}-uid-invalid")
    return result


def _grant_rewards_impl(own: object, values: object, rewards: object, timestamp: object,
                        *, servant_uids: Iterable[int] = (),
                        equipment_uids: Iterable[int] = (),
                        include_equipment_provider_update: bool = True,
                        _reusable_equipment_provider: dict | None = None,
                        share_unchanged_own: bool = False) -> GrantResult:
    """Route a set of deterministic rewards atomically into canonical providers."""
    if type(own) is not dict or type(values) is not dict:
        _fail("state-invalid")
    if type(include_equipment_provider_update) is not bool:
        _fail("equipment-provider-update-flag-invalid")
    if (_reusable_equipment_provider is not None
            and type(_reusable_equipment_provider) is not dict):
        _fail("equipment-reuse-owner-invalid")
    if type(share_unchanged_own) is not bool:
        _fail("share-unchanged-own-flag-invalid")
    now = _timestamp(timestamp)
    parsed = _validated_rewards(rewards)
    mutates_own = any(rule["type"] in (3, 8) for _item_id, _num, rule in parsed)
    own_result = own if share_unchanged_own and not mutates_own else deepcopy(own)
    updates: dict[int, dict] = {}
    wallet_rewards: dict[int, int] = {}
    wallet_sources: dict[int, int] = {}
    notification: dict[str, list] = {}

    # Reject every unsupported or expiring item before producing any result.
    for item_id, _num, rule in parsed:
        item_type = rule["type"]
        if rule.get("time_configured"):
            _fail("expiring-item")
        if item_type == 8 and not rule.get("permanent"):
            _fail("nonpermanent-skin")
        if item_type == 21 and not rule.get("permanent"):
            _fail("nonpermanent-scene")
        if item_type not in (set(_WALLET_TYPES) | {3, 7, 8, 9, 15}
                             | set(_PROFILE_ROUTES)):
            _fail("unsupported-item-route")

    # Ordinary stack rewards are deltas only; the caller emits final balances.
    stack_totals: Counter[int] = Counter()
    furniture_totals: Counter[int] = Counter()
    for item_id, num, rule in parsed:
        provider_id = wallet_provider(item_id)
        if provider_id == 58001:
            furniture_totals[item_id] += num
        elif provider_id in (15009, 17009):
            stack_totals[item_id] += num
        elif rule["type"] == 3:
            continue
        elif rule["type"] in (7, 8, 9) or rule["type"] in _PROFILE_ROUTES:
            continue
        else:
            _fail("wallet-provider-unavailable")

    for item_id, delta in sorted(stack_totals.items()):
        if delta > _UINT32_MAX:
            _fail("wallet-delta-overflow")
        provider_id = wallet_provider(item_id)
        _rows, current, _give_num = _wallet_rows(values, provider_id, item_id)
        if current + delta > _UINT32_MAX:
            _fail("wallet-balance-overflow")
        wallet_rewards[item_id] = delta
        wallet_sources[item_id] = provider_id

    for item_id, delta in sorted(furniture_totals.items()):
        if delta > _UINT32_MAX:
            _fail("furniture-delta-overflow")
        _rows, current, give_num = _wallet_rows(values, 58001, item_id)
        if current + delta > _UINT32_MAX:
            _fail("furniture-balance-overflow")
        furniture = updates.get(58001)
        if furniture is None:
            furniture = deepcopy(values[58001])
        rows = furniture["furnitures"]
        matches = [row for row in rows if type(row) is dict and row.get("furniture_id") == item_id]
        if matches:
            matches[0]["num"] = current + delta
        else:
            rows.append({"furniture_id": item_id, "num": current + delta, "give_num": 0})
        updates[58001] = furniture
        wallet_rewards[item_id] = delta
        wallet_sources[item_id] = 58001

    # Hero fragments persist in 14009.piece_list keyed by hero id.
    fragment_totals: Counter[int] = Counter()
    fragment_items: dict[int, set[int]] = {}
    for item_id, num, rule in parsed:
        if rule["type"] == 3:
            hero_id = rule.get("hero_id")
            if not _uint(hero_id, positive=True):
                _fail("fragment-hero-invalid")
            fragment_totals[hero_id] += num
            fragment_items.setdefault(hero_id, set()).add(item_id)
    if fragment_totals:
        piece_rows, piece_counts = _existing_piece_counts(own_result)
        for hero_id, delta in sorted(fragment_totals.items()):
            current = piece_counts.get(hero_id, 0)
            if delta > _UINT32_MAX or current + delta > _UINT32_MAX:
                _fail("fragment-balance-overflow")
            if hero_id in piece_counts:
                for row in piece_rows:
                    if row["id"] == hero_id:
                        row["num"] = current + delta
                        break
            else:
                piece_rows.append({"id": hero_id, "num": delta})
            for item_id in sorted(fragment_items[hero_id]):
                notification.setdefault("normal_items", []).append({
                    "id": item_id,
                    "num": piece_counts.get(hero_id, 0) + delta,
                })

    # Permanent skins persist on the hero and grant their linked portrait once.
    skin_notification: list[dict] = []
    skin_totals = {item_id for item_id, _num, rule in parsed if rule["type"] == 8}
    profile_source: dict | None = None
    profile: dict | None = None
    if skin_totals:
        hero_rows, hero_by_id = _hero_rows(own_result)
        profile_source = values.get(32009)
        if type(profile_source) is not dict:
            _fail("profile-provider-unavailable")
        profile = deepcopy(profile_source)
        for item_id in sorted(skin_totals):
            rule = rules.ITEM_RULES[item_id]
            hero_id, skin_id = rule["hero_id"], rule["skin_id"]
            hero = hero_by_id.get(hero_id)
            if hero is None:
                hero = _locked_hero_row(hero_id)
                hero_rows.append(hero)
                hero_by_id[hero_id] = hero
            unlocked = hero.get("unlocked_skin", [])
            if type(unlocked) is not list:
                _fail("hero-skin-list-invalid")
            hero["unlocked_skin"] = unlocked
            owned: dict[int, dict] = {}
            for row in unlocked:
                if (type(row) is not dict or not _uint(row.get("skin_id"), positive=True)
                        or not _uint(row.get("time")) or row["skin_id"] in owned):
                    _fail("hero-skin-row-invalid")
                owned[row["skin_id"]] = row
            existing_skin = owned.get(skin_id)
            if existing_skin is not None and existing_skin["time"] == 0:
                continue
            if existing_skin is None:
                unlocked.append({"skin_id": skin_id, "time": 0})
            else:
                existing_skin["time"] = 0
            skin_notification.append({"id": item_id, "num": 1, "time_valid": 0})
            _grant_profile_item(profile, rule["portrait_id"], _PROFILE_ROUTES[11], now)
    if skin_notification:
        notification.setdefault("normal_items", []).extend(skin_notification)

    # Other permanent profile assets use the frozen 32009 route and live callback.
    profile_items = [(item_id, rule) for item_id, _num, rule in parsed
                     if rule["type"] in _PROFILE_ROUTES]
    if any(rule["type"] != 21 or rule.get("permanent") for _item_id, rule in profile_items):
        if profile is None:
            profile_source = values.get(32009)
            if type(profile_source) is not dict:
                _fail("profile-provider-unavailable")
            profile = deepcopy(profile_source)
        gained = []
        for item_id, rule in profile_items:
            item_type = rule["type"]
            if item_type == 21 and not rule.get("permanent"):
                _fail("nonpermanent-scene")
            persisted_id = rule["scene_id"] if item_type == 21 else item_id
            if _grant_profile_item(profile, persisted_id, _PROFILE_ROUTES[item_type], now):
                gained.append(item_id)
        if gained:
            notification.setdefault("normal_items", []).extend(
                {"id": item_id, "num": 1, "time_valid": 0}
                for item_id in sorted(gained)
            )
    if profile is not None and profile != profile_source:
        updates[32009] = profile

    # New equipment instances are built by the existing deterministic prefab constructor.
    equipment_count = equipment_reward_count(rewards)
    supplied_equipment_uids = _uids(equipment_uids, equipment_count,
                                    maximum=_UINT32_MAX, kind="equipment")
    if equipment_count:
        if (not include_equipment_provider_update
                and equipment_count != sum(num for _item_id, num, _rule in parsed)):
            _fail("equipment-provider-update-required")
        provider_source, existing_rows, existing_ids = _equipment_provider(values)
        if existing_ids.intersection(supplied_equipment_uids):
            _fail("equipment-uid-collision")
        provider = None
        if include_equipment_provider_update:
            from .h07_gear_rpc import clone_provider_value
            if (_reusable_equipment_provider is not None
                    and _reusable_equipment_provider is not provider_source):
                _fail("equipment-reuse-owner-mismatch")
            if (_reusable_equipment_provider is provider_source
                    and set(provider_source) == {"equip_list", "is_init"}
                    and type(provider_source.get("is_init")) is int
                    and provider_source["is_init"] == 0):
                # Configured-shop grants only append fresh rows. Keep each
                # source owner's existing rows read-only and give the update
                # its own provider/list containers. Other provider shapes use
                # the established detached deep-copy path.
                provider = {**provider_source, "equip_list": list(existing_rows)}
            else:
                provider = clone_provider_value(provider_source)
        live_rows = []
        uid_index = 0
        for item_id, num, rule in parsed:
            if rule["type"] != 7:
                continue
            candidate = {"prefab_id": rule["prefab_id"], "star": rule["star"],
                         "position": rule["position"], "race": rule["race"]}
            for _ in range(num):
                row = h08_equip_battles._fresh_equipment(
                    supplied_equipment_uids[uid_index], candidate,
                )
                uid_index += 1
                if provider is not None:
                    provider["equip_list"].append(row)
                live_rows.append({
                    "equip_id": row["equip_id"],
                    "prefab_id": row["prefab_id"],
                    "num": 1,
                    "enchant_slot_list": deepcopy(row["enchant_slot_list"]),
                    "race": row["race"],
                })
        if provider is not None:
            updates[13009] = provider
        notification["equip_list"] = live_rows

    # New servants are separate instances, with externally supplied server UIDs.
    servant_count = servant_reward_count(rewards)
    supplied_servant_uids = _uids(servant_uids, servant_count,
                                  maximum=_UINT64_MAX, kind="servant")
    if servant_count:
        provider_source, existing_rows, existing_ids = _servant_provider(values)
        if existing_ids.intersection(supplied_servant_uids):
            _fail("servant-uid-collision")
        provider = deepcopy(provider_source)
        live_rows = []
        uid_index = 0
        for item_id, num, rule in parsed:
            if rule["type"] != 9:
                continue
            if rule.get("servant_id") != item_id:
                _fail("servant-config-mismatch")
            if item_id not in h07_servants_rules.SERVANT_CONFIG:
                _fail("servant-config-unavailable")
            for _ in range(num):
                uid = supplied_servant_uids[uid_index]
                uid_index += 1
                provider["servant_list"].append({
                    "uid": uid, "id": item_id, "stage": 1, "is_locked": 0,
                })
                live_rows.append({"uid": uid, "item": {"id": item_id, "num": 1}})
        updates[46011] = provider
        notification["weapon_list"] = live_rows

    notes = ([(17023, "p17_pb.sc_17023", notification)] if notification else [])
    return GrantResult(own_result, updates, dict(wallet_rewards),
                       dict(wallet_sources), notes)


def grant_rewards(own: object, values: object, rewards: object, timestamp: object,
                  *, servant_uids: Iterable[int] = (),
                  equipment_uids: Iterable[int] = (),
                  include_equipment_provider_update: bool = True,
                  share_unchanged_own: bool = False) -> GrantResult:
    """Public grant path; provider rows are always detached from caller input."""
    return _grant_rewards_impl(
        own, values, rewards, timestamp,
        servant_uids=servant_uids, equipment_uids=equipment_uids,
        include_equipment_provider_update=include_equipment_provider_update,
        _reusable_equipment_provider=None,
        share_unchanged_own=share_unchanged_own,
    )


__all__ = [
    "GrantResult", "ITEM_RULES", "equipment_reward_count", "grant_rewards",
    "permanent_selections", "servant_reward_count", "wallet_provider",
]

ITEM_RULES = rules.ITEM_RULES
