"""Configured shop purchases backed by frozen client tables and provider 20009.

The rule catalog contains reviewed static and captured remote shop rows.
Tracked stock comes from provider 20009. Permanent engraving research uses the
fixed client shelf and has no purchase counter on the wire.
"""
from __future__ import annotations

from contextlib import nullcontext

from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from datetime import datetime, time, timedelta, timezone

from v5_server.business import h08_configured_shop_rules as rules


PROVIDER_COMMAND = 20009
REPLAY_KEY = (20009, "configured_shop")
TRANSIENT_PROVIDER_UPDATES = True
TRANSACTION_KINDS = frozenset({"configured_shop_purchase"})
DEPENDENCY_PROVIDER_COMMANDS = (10503, 11001, 12009, 13009, 15009, 17009, 32009, 46011, 58001)
EXTRA_PROVIDER_COMMANDS = (13009, 46011, 32009, 58001)
RPC_SPECS = {}
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
RULES_SHA256 = rules.RULES_SHA256

_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_THOTH_DISCOUNT_COUPON_ID = 41721
_THOTH_DISCOUNT_COUPON_SKUS = frozenset({15000047, 15000052})
_LOCAL_ZONE = timezone(timedelta(hours=8))
_MAX_BATCH_SIZE = 128
_MAX_BUY_NUM = 999
_ITEM_FIELDS = frozenset({"id", "num"})
_SHOP_FIELDS = frozenset({"shop_id", "refresh_times", "goods_list", "is_need_tag"})
_GOOD_FIELDS = frozenset({"goods_id", "buy_times", "next_refresh_timestamp"})
_PERIOD_CYCLES = frozenset({2, 3, 4})


def _fail(code: str) -> None:
    raise ValueError(f"configured-shop-{code}")


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _aggregate(rows: list[dict]) -> list[dict]:
    totals: dict[int, int] = {}
    for row in rows:
        item_id, amount = row["id"], row["num"]
        total = totals.get(item_id, 0) + amount
        if not _uint(total):
            _fail("aggregate-overflow")
        totals[item_id] = total
    return [{"id": item_id, "num": totals[item_id]} for item_id in sorted(totals)]


def _shop_rules(shop_id: int) -> dict:
    return rules.SKU_RULES[shop_id]


def _validated_items(transaction: dict) -> tuple[int, list[tuple[int, int]]]:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "configured_shop_purchase"
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] not in rules.SHOP_IDS
            or not _uint(transaction.get("timestamp"), minimum=1)
            or type(transaction.get("request")) is not dict
            or type(transaction["items"]) is not list
            or not 1 <= len(transaction["items"]) <= _MAX_BATCH_SIZE):
        _fail("intent-invalid")
    shop_id = transaction["target_id"]
    request_fields = ({"servant_uids", "equipment_uids"}
                      if shop_id == rules.STATIC_ENGRAVING_SHOP_ID else {"servant_uids"})
    if set(transaction["request"]) != request_fields:
        _fail("intent-invalid")
    items = []
    last_id = 0
    for item in transaction["items"]:
        if (type(item) is not dict or set(item) != _ITEM_FIELDS
                or not _uint(item.get("id"), minimum=1)
                or item["id"] <= last_id
                or item["id"] not in _shop_rules(shop_id)
                or not _uint(item.get("num"), minimum=1, maximum=_MAX_BUY_NUM)):
            _fail("buy-intent-invalid")
        last_id = item["id"]
        items.append((item["id"], item["num"]))
    return shop_id, items


def _main_rewards_for_items(shop_id: int, items: list[tuple[int, int]]) -> list[dict]:
    rows = []
    for goods_id, quantity in items:
        rule = _shop_rules(shop_id)[goods_id]
        if rule.get("blocked_reason"):
            _fail("fulfillment-unsupported")
        rewards = rule.get("purchase_rewards")
        if rewards is None:
            rewards = [{"id": rule.get("reward_id"), "num": rule.get("reward_num")}]
        if type(rewards) is not list or not 1 <= len(rewards) <= 256:
            _fail("reward-rule-invalid")
        for reward in rewards:
            if (type(reward) is not dict or set(reward) != _ITEM_FIELDS
                    or not _uint(reward.get("id"), minimum=1)
                    or not _uint(reward.get("num"), minimum=1)):
                _fail("reward-rule-invalid")
            total = reward["num"] * quantity
            if not _uint(total, minimum=1):
                _fail("reward-rule-invalid")
            rows.append({"id": reward["id"], "num": total})
    return _aggregate(rows)


def _give_back_for_items(shop_id: int, items: list[tuple[int, int]]) -> list[dict]:
    rows = []
    for goods_id, quantity in items:
        config = _shop_rules(shop_id)[goods_id].get("config")
        if type(config) is not dict:
            _fail("config-rule-invalid")
        give_back = config.get("give_back_list")
        if give_back in (None, ""):
            continue
        if type(give_back) is not list:
            _fail("give-back-rule-invalid")
        for reward in give_back:
            if (type(reward) is not dict or set(reward) != _ITEM_FIELDS
                    or not _uint(reward.get("id"), minimum=1)
                    or not _uint(reward.get("num"), minimum=1)):
                _fail("give-back-rule-invalid")
            amount = reward["num"] * quantity
            if not _uint(amount, minimum=1):
                _fail("give-back-overflow")
            rows.append({"id": reward["id"], "num": amount})
    return rows


def transaction_rewards(transaction: object) -> list[dict]:
    """Return configured primary rewards plus proven give-back rewards."""
    if type(transaction) is not dict:
        _fail("intent-invalid")
    shop_id, items = _validated_items(transaction)
    rows = _main_rewards_for_items(shop_id, items)
    rows.extend(_give_back_for_items(shop_id, items))
    return _aggregate(rows)


def _thoth_discount_coupon_count(transaction: object, rewards: list[dict] | None = None) -> int:
    """Validate the configured shop rows that grant timed item 41721."""
    if type(transaction) is not dict or transaction.get("target_id") != 15:
        return 0
    shop_id, items = _validated_items(transaction)
    expected = sum(quantity for goods_id, quantity in items
                   if goods_id in _THOTH_DISCOUNT_COUPON_SKUS)
    if not expected:
        return 0
    rewards = transaction_rewards(transaction) if rewards is None else rewards
    count = sum(row["num"] for row in rewards
                if row["id"] == _THOTH_DISCOUNT_COUPON_ID)
    if count != expected:
        _fail("timed-shop-reward-rule-mismatch")
    return count


def _timed_coupon_grant_transaction(transaction: dict, rewards: list[dict]) -> dict | None:
    count = _thoth_discount_coupon_count(transaction, rewards)
    if not count:
        return None
    from v5_server.business import h08_item_use
    now = transaction["timestamp"]
    grant = h08_item_use.make_timed_material_transaction([{
        "id": _THOTH_DISCOUNT_COUPON_ID,
        "num": count,
        "time_valid": h08_item_use.thoth_discount_coupon_expiry(now),
    }], now)
    if grant is None:
        _fail("timed-shop-reward-invalid")
    return grant


def _timed_coupon_notification(before_values: dict, transaction: dict):
    row = transaction["request"]["rows"][0]
    provider = before_values.get(17009)
    materials = provider.get("material_list", []) if type(provider) is dict else []
    current = sum(item["num"] for item in materials
                  if type(item) is dict and item.get("id") == row["id"]
                  and item.get("time_valid") == row["time_valid"]
                  and _uint(item.get("num")))
    total = current + row["num"]
    if not _uint(total, minimum=1):
        _fail("timed-shop-reward-overflow")
    return (17023, "p17_pb.sc_17023", {"normal_items": [{
        "id": row["id"], "num": total, "time_valid": row["time_valid"],
    }]})


def _permanent_asset_key(item_id: int) -> tuple | None:
    from v5_server.business.h08_item_grants import ITEM_RULES
    rule = ITEM_RULES.get(item_id)
    if type(rule) is not dict:
        _fail("reward-rule-invalid")
    if rule.get("type") == 8 and rule.get("permanent") is True:
        hero_id, skin_id = rule.get("hero_id"), rule.get("skin_id")
        if not _uint(hero_id, minimum=1) or not _uint(skin_id, minimum=1):
            _fail("skin-rule-invalid")
        return (8, hero_id, skin_id)
    if rule.get("type") == 21 and rule.get("permanent") is True:
        scene_id = rule.get("scene_id")
        if not _uint(scene_id, minimum=1):
            _fail("scene-rule-invalid")
        return (21, scene_id)
    return None


def _permanent_asset_owned(key: tuple, own: dict, values: dict,
                           timestamp: int) -> bool:
    if key[0] == 8:
        _heroes = own.get("hero_info_list")
        if type(_heroes) is not list:
            _fail("hero-provider-missing")
        matches = []
        for hero in _heroes:
            if type(hero) is not dict or type(hero.get("hero_base_info")) is not dict:
                _fail("hero-row-invalid")
            hero_id = hero["hero_base_info"].get("id")
            if not _uint(hero_id, minimum=1):
                _fail("hero-row-invalid")
            if hero_id == key[1]:
                matches.append(hero)
        if len(matches) > 1:
            _fail("hero-row-duplicate")
        if not matches:
            return False
        skins = matches[0].get("unlocked_skin", [])
        if type(skins) is not list:
            _fail("hero-skin-list-invalid")
        seen = set()
        owned = False
        for skin in skins:
            if (type(skin) is not dict
                    or not _uint(skin.get("skin_id"), minimum=1)
                    or not _uint(skin.get("time"))
                    or skin["skin_id"] in seen):
                _fail("hero-skin-row-invalid")
            seen.add(skin["skin_id"])
            if skin["skin_id"] == key[2] and skin["time"] == 0:
                owned = True
        return owned

    if key[0] == 21:
        profile = values.get(32009)
        if type(profile) is not dict:
            _fail("profile-provider-unavailable")
        rows = profile.get("poster_background_list", [])
        if type(rows) is not list:
            _fail("profile-list-invalid")
        seen = set()
        owned = False
        for row in rows:
            if (type(row) is not dict
                    or not _uint(row.get("id"), minimum=1)
                    or not _uint(row.get("lasted_time"))
                    or not _uint(row.get("obtain_time", 0))
                    or row.get("obtain_time", 0) > timestamp
                    or row["id"] in seen):
                _fail("profile-row-invalid")
            seen.add(row["id"])
            if row["id"] == key[1] and row["lasted_time"] == 0:
                owned = True
        return owned

    _fail("profile-asset-route-unsupported")


def _validate_unowned_permanent_rewards(own: dict, values: dict,
                                        rewards: list[dict], timestamp: int) -> None:
    claimed = set()
    for reward in rewards:
        key = _permanent_asset_key(reward["id"])
        if key is None:
            continue
        if reward["num"] != 1 or key in claimed:
            _fail("duplicate-permanent-asset")
        claimed.add(key)
        if _permanent_asset_owned(key, own, values, timestamp):
            _fail("permanent-asset-already-owned")


def _servant_reward_count(rewards: list[dict]) -> int:
    from v5_server.business.h08_item_grants import servant_reward_count
    count = servant_reward_count(rewards)
    if not _uint(count, maximum=4096):
        _fail("servant-reward-count-invalid")
    return count


def validate_intent(transaction: object) -> None:
    shop_id, items = _validated_items(transaction)
    servant_uids = transaction["request"]["servant_uids"]
    if (type(servant_uids) is not list
            or any(not _uint(uid, minimum=1, maximum=_UINT64_MAX) for uid in servant_uids)
            or servant_uids != sorted(set(servant_uids))):
        _fail("servant-uids-invalid")
    rewards = transaction_rewards(transaction)
    if len(servant_uids) != _servant_reward_count(rewards):
        _fail("servant-uids-count-invalid")
    if shop_id == rules.STATIC_ENGRAVING_SHOP_ID:
        from v5_server.business.h08_item_grants import equipment_reward_count

        equipment_uids = transaction["request"]["equipment_uids"]
        if (type(equipment_uids) is not list or len(equipment_uids) > 4096
                or any(not _uint(uid, minimum=1) for uid in equipment_uids)
                or equipment_uids != sorted(set(equipment_uids))
                or len(equipment_uids) != equipment_reward_count(rewards)):
            _fail("equipment-uids-invalid")
    # Validate every configured quote against the timestamp and frozen price
    # fields before either replay or RPC projection.
    for goods_id, _quantity in items:
        _cost_components(_shop_rules(shop_id)[goods_id], transaction["timestamp"])


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def allowed_targets(values: dict | None = None) -> dict[str, set[int]]:
    """Expose the fixed engraving shelf and stores with validated 20009 stock."""
    if type(values) is not dict:
        return {}
    try:
        provider = values.get(PROVIDER_COMMAND)
        if type(provider) is not dict or type(provider.get("shop_item_list")) is not list:
            return {}
        found = {}
        for row in provider["shop_item_list"]:
            if type(row) is not dict:
                return {}
            shop_id = row.get("shop_id")
            if type(shop_id) is not int or shop_id not in rules.STOCKED_SHOP_IDS:
                continue
            if shop_id in found or set(row) != _SHOP_FIELDS:
                return {}
            _shop_goods_map(row, shop_id)
            found[shop_id] = row
        return {"configured_shop_purchase": {rules.STATIC_ENGRAVING_SHOP_ID, *found}}
    except (KeyError, TypeError, ValueError):
        return {}


def _shop_goods_map(shop: object, shop_id: int) -> dict[int, dict]:
    if (type(shop) is not dict or set(shop) != _SHOP_FIELDS
            or type(shop.get("shop_id")) is not int or shop["shop_id"] != shop_id
            or not _uint(shop.get("refresh_times"))
            or type(shop.get("goods_list")) is not list
            or type(shop.get("is_need_tag")) not in (int, bool)):
        _fail("provider-shop-invalid")
    goods = {}
    for row in shop["goods_list"]:
        if (type(row) is not dict or set(row) != _GOOD_FIELDS
                or not _uint(row.get("goods_id"), minimum=1)
                or row["goods_id"] not in _shop_rules(shop_id)
                or not _uint(row.get("buy_times"))
                or not _uint(row.get("next_refresh_timestamp"))
                or row["goods_id"] in goods):
            _fail("provider-good-invalid")
        goods[row["goods_id"]] = row
    return goods


def _owned_shop_rows(values: dict) -> tuple[dict, set[int]]:
    provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict or type(provider.get("shop_item_list")) is not list:
        _fail("provider-unavailable")
    rows = []
    ids = set()
    for row in provider["shop_item_list"]:
        if type(row) is not dict or type(row.get("shop_id")) is not int:
            _fail("provider-shop-invalid")
        shop_id = row["shop_id"]
        if shop_id not in rules.STOCKED_SHOP_IDS:
            continue
        if shop_id in ids:
            _fail("provider-shop-duplicate")
        _shop_goods_map(row, shop_id)
        rows.append(deepcopy(row))
        ids.add(shop_id)
    return {"shop_item_list": rows}, ids


def _period_key(timestamp: int, cycle: int) -> tuple[int, ...]:
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    if cycle == 2:
        if local.day == 1 and local.time() < time(5):
            if local.month == 1:
                return (local.year - 1, 12)
            return (local.year, local.month - 1)
        return (local.year, local.month)
    shifted_date = (local - timedelta(hours=5)).date()
    if cycle == 3:
        monday = shifted_date - timedelta(days=shifted_date.weekday())
        return (monday.year, monday.month, monday.day)
    if cycle == 4:
        return (shifted_date.year, shifted_date.month, shifted_date.day)
    _fail("period-cycle-invalid")


def _next_period_boundary(timestamp: int, cycle: int) -> int:
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    if cycle == 2:
        if local.day == 1 and local.time() < time(5):
            boundary = datetime(local.year, local.month, 1, 5, tzinfo=_LOCAL_ZONE)
        elif local.month == 12:
            boundary = datetime(local.year + 1, 1, 1, 5, tzinfo=_LOCAL_ZONE)
        else:
            boundary = datetime(local.year, local.month + 1, 1, 5, tzinfo=_LOCAL_ZONE)
    elif cycle == 3:
        shifted_date = (local - timedelta(hours=5)).date()
        monday = shifted_date - timedelta(days=shifted_date.weekday())
        next_monday = monday + timedelta(days=7)
        boundary = datetime.combine(next_monday, time(5), tzinfo=_LOCAL_ZONE)
    elif cycle == 4:
        shifted_date = (local - timedelta(hours=5)).date()
        boundary = datetime.combine(shifted_date + timedelta(days=1), time(5), tzinfo=_LOCAL_ZONE)
    else:
        _fail("period-cycle-invalid")
    result = int(boundary.timestamp())
    if not _uint(result, minimum=1):
        _fail("period-boundary-invalid")
    return result


def _clock_timestamp(values: dict) -> int | None:
    clock = values.get(10503)
    timestamp = clock.get("timestamp") if type(clock) is dict else None
    return timestamp if _uint(timestamp, minimum=1) else None


def _datetime_from_config(value: object) -> int | None:
    if value in (None, "", {}):
        return None
    if (type(value) is not dict
            or set(value) != {"year", "month", "day", "hour", "minute", "second"}
            or any(type(value[key]) is not int for key in value)):
        _fail("time-rule-invalid")
    try:
        return int(datetime(
            value["year"], value["month"], value["day"], value["hour"],
            value["minute"], value["second"], tzinfo=_LOCAL_ZONE,
        ).timestamp())
    except (OverflowError, ValueError):
        _fail("time-rule-invalid")


def _time_available(config: dict, timestamp: int) -> bool:
    start = _datetime_from_config(config.get("open_time"))
    stop = _datetime_from_config(config.get("close_time"))
    if start is None and stop is None:
        return True
    if start is None or stop is None:
        return False
    return start <= timestamp <= stop


def _activity_available(values: dict, shop_id: int, timestamp: int) -> bool:
    activity_id = rules.SHOP_LIST[shop_id].get("activity_id", 0)
    if activity_id in (None, 0):
        return True
    provider = values.get(11001)
    rows = provider.get("activity_list") if type(provider) is dict else None
    if type(rows) is not list:
        _fail("activity-provider-missing")
    matches = [row for row in rows if type(row) is dict
               and row.get("activity_id") == activity_id]
    if len(matches) != 1:
        _fail("activity-evidence-missing")
    row = matches[0]
    if type(row.get("state")) is not int or row["state"] != 1:
        return False
    start, stop = row.get("start_time", 0), row.get("stop_time", 0)
    if (type(start) is not int or type(stop) is not int
            or start < 0 or stop < 0):
        _fail("activity-time-invalid")
    if start and timestamp < start:
        return False
    if stop and timestamp > stop:
        return False
    return True


def _hero_unlocked(own: dict, hero_id: int) -> bool:
    heroes = own.get("hero_info_list")
    if type(heroes) is not list:
        _fail("hero-provider-missing")
    matching = []
    for row in heroes:
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("hero-row-invalid")
        if row["hero_base_info"].get("id") == hero_id:
            matching.append(row)
    if len(matching) > 1:
        _fail("hero-row-duplicate")
    return bool(matching and matching[0].get("unlock") == 1)


def _level_available(own: dict, config: dict, values: dict | None = None) -> bool:
    conditions = config.get("level_limit")
    if conditions in (None, "", {}):
        return True
    if type(conditions) is not list:
        _fail("level-rule-invalid")
    for condition in conditions:
        if type(condition) is list and len(condition) == 2:
            condition_type, parameter = condition
        elif type(condition) is dict and set(condition) == {"type", "num"}:
            condition_type, parameter = condition["type"], condition["num"]
        else:
            _fail("level-rule-invalid")
        if (not _uint(condition_type, minimum=1)
                or not _uint(parameter, minimum=0)):
            _fail("level-rule-invalid")
        if condition_type == 1:
            level_provider = values.get(12009) if type(values) is dict else None
            level = level_provider.get("user_level") if type(level_provider) is dict else None
            if not _uint(level, minimum=1):
                _fail("level-provider-missing")
            if level < parameter:
                return False
        elif condition_type == 4:
            if not _hero_unlocked(own, parameter):
                return False
        elif condition_type == 6:
            # ShopData.IsGoodUnlock has no type-6 branch; the loop continues
            # and its final return is true, so this condition imposes no gate.
            continue
        else:
            _fail("level-condition-unsupported")
    return True


def _cost_components(rule: dict, timestamp: int) -> dict[int, int]:
    config = rule.get("config")
    if type(config) is not dict:
        _fail("config-rule-invalid")
    if rule.get("price_policy") in ("remote_shop", "static_free"):
        return _remote_cost_components(rule, timestamp)
    if (not _uint(timestamp, minimum=1)
            or config.get("discount", 0) != 0
            or config.get("is_limit_time_discount_2", 0) != 0
            or config.get("cheap_cost_2", 0) != 0
            or config.get("cheap_cost_id_2", 0) != 0):
        _fail("price-contract-unsupported")
    pairs = [
        (config.get("cost_id"), config.get("cost")),
        (config.get("cost_id_2", 0), config.get("cost_2", 0)),
    ]
    limited_discount = config.get("is_limit_time_discount", 0)
    if type(limited_discount) is not int or limited_discount not in (0, 1):
        _fail("price-contract-unsupported")
    cheap_fields = (
        config.get("cheap_cost", 0), config.get("cheap_cost_id", 0),
        config.get("cheap_open_time"), config.get("cheap_close_time"),
    )
    if limited_discount == 1:
        cheap_cost, cheap_id, cheap_open, cheap_close = cheap_fields
        start = _datetime_from_config(cheap_open)
        stop = _datetime_from_config(cheap_close)
        if (start is None or stop is None or start > stop
                or not _uint(cheap_id, minimum=1)
                or not _uint(cheap_cost)):
            _fail("price-contract-invalid")
        # ShopTools.GetPrice/GetDiscountPrice use the limited cheap quote only
        # while its own window is active; after close, the original cost is
        # returned. This is independent of goods open_time/close_time.
        if start <= timestamp <= stop:
            if cheap_cost == 0:
                _fail("price-contract-unsupported")
            pairs[0] = (cheap_id, cheap_cost)
    elif (cheap_fields[0] not in (None, 0, "")
          or cheap_fields[1] not in (None, 0, "")
          or cheap_fields[2] not in (None, "", {})
          or cheap_fields[3] not in (None, "", {})):
        _fail("price-contract-unsupported")
    result: dict[int, int] = {}
    for item_id, amount in pairs:
        if item_id in (None, 0) and amount in (None, 0):
            continue
        if (not _uint(item_id, minimum=1) or not _uint(amount, minimum=1)):
            _fail("cost-rule-invalid")
        total = result.get(item_id, 0) + amount
        if not _uint(total, minimum=1):
            _fail("cost-overflow")
        result[item_id] = total
    if not result:
        _fail("free-price-unverified")
    return result


def _remote_cost_components(rule: dict, timestamp: int) -> dict[int, int]:
    """Resolve the frozen non-RMB primary quote, including explicit zero prices.

    ShopTools.GetDiscountPrice uses cheap_cost for a non-timed row discount;
    discount is display metadata, never another multiplication of cheap_cost.
    A timed quote falls back to the ordinary price outside its own window.
    """
    config = rule["config"]
    if (not _uint(timestamp, minimum=1)
            or config.get("cost_type", 0) not in (0, 2)
            or config.get("cost_id_2", 0) not in (None, 0)
            or config.get("cost_2", 0) not in (None, 0)
            or config.get("cheap_cost_id_2", 0) not in (None, 0)
            or config.get("cheap_cost_2", 0) not in (None, 0)
            or config.get("is_limit_time_discount_2", 0) not in (None, 0)):
        _fail("price-contract-unsupported")
    item_id, amount = config.get("cost_id"), config.get("cost")
    discount = config.get("discount", 0)
    timed = config.get("is_limit_time_discount", 0)
    if (not _uint(discount, maximum=100) or type(timed) is not int
            or timed not in (0, 1)):
        _fail("price-contract-invalid")
    cheap_id, cheap_amount = config.get("cheap_cost_id", 0), config.get("cheap_cost", 0)
    if timed:
        start = _datetime_from_config(config.get("cheap_open_time"))
        stop = _datetime_from_config(config.get("cheap_close_time"))
        if start is None or stop is None or start > stop:
            _fail("price-contract-invalid")
        if start <= timestamp <= stop:
            item_id, amount = cheap_id, cheap_amount
    elif 0 < discount < 100:
        # Reviewed remote rows use the same currency on both sides. Other
        # mixed discount contracts require their own GetCostId evidence.
        if cheap_id != item_id:
            _fail("price-contract-unsupported")
        amount = cheap_amount
    if not _uint(item_id, minimum=1) or not _uint(amount):
        _fail("cost-rule-invalid")
    if amount == 0 and rule.get("free_price") is not True:
        _fail("free-price-unverified")
    return {item_id: amount}


def _scaled_costs(shop_id: int, goods_id: int, quantity: int,
                  timestamp: int) -> dict[int, int]:
    rule = _shop_rules(shop_id)[goods_id]
    result = {}
    for item_id, amount in _cost_components(rule, timestamp).items():
        total = amount * quantity
        if not _uint(total, minimum=0 if rule.get("free_price") is True else 1):
            _fail("cost-overflow")
        result[item_id] = total
    return result


def _currency_held(values: dict, item_id: int) -> int:
    provider = values.get(15009)
    rows = provider.get("currency_list") if type(provider) is dict else None
    if type(rows) is not list:
        _fail("currency-provider-missing")
    matches = [row for row in rows if type(row) is dict and row.get("id") == item_id]
    if len(matches) > 1:
        _fail("currency-row-duplicate")
    if not matches:
        return 0
    row = matches[0]
    if (not _uint(row.get("num")) or row.get("time_valid", 0) != 0):
        _fail("currency-row-invalid")
    return row["num"]


def _purchase_quote(shop_id: int, goods_id: int, quantity: int,
                    timestamp: int, values: dict) -> list[dict]:
    """Return exactly the client's cost_items model, including zero rows."""
    rule = _shop_rules(shop_id)[goods_id]
    costs = _scaled_costs(shop_id, goods_id, quantity, timestamp)
    if rule.get("price_policy") == "remote_shop" and rule["config"].get("cost_type") == 2:
        if len(costs) != 1 or 1 not in costs:
            _fail("mixed-price-contract-unsupported")
        total = costs[1]
        ordinary = min(_currency_held(values, 1), total)
        result = [{"id": 1, "num": ordinary}]
        if total > ordinary:
            result.append({"id": 32, "num": total - ordinary})
        return result
    return [{"id": item_id, "num": amount} for item_id, amount in sorted(costs.items())]


def _purchase_costs(shop_id: int, items: list[tuple[int, int]],
                    timestamp: int, values: dict) -> dict[int, int]:
    """Recompute wallet debits independently of caller supplied cost_items.

    The client treats currency 32 as a recharge balance. Local settlement uses
    free 32 before non-iOS paid 31, matching the frozen local server policy.
    No recharge product ID or payment order can enter this wallet path.
    """
    nominal: dict[int, int] = {}
    pooled = 0
    mixed_total = 0
    for goods_id, quantity in items:
        rule = _shop_rules(shop_id)[goods_id]
        if rule.get("price_policy") == "remote_shop" and rule["config"].get("cost_type") == 2:
            components = _scaled_costs(shop_id, goods_id, quantity, timestamp)
            if len(components) != 1 or 1 not in components:
                _fail("mixed-price-contract-unsupported")
            mixed_total += components[1]
            if not _uint(mixed_total):
                _fail("cost-overflow")
            continue
        rows = _purchase_quote(shop_id, goods_id, quantity, timestamp, values)
        for row in rows:
            amount = row["num"]
            if not amount:
                continue
            if rule.get("price_policy") == "remote_shop" and row["id"] == 32:
                pooled += amount
                if not _uint(pooled):
                    _fail("cost-overflow")
            else:
                _aggregate_map(nominal, {row["id"]: amount})
    if mixed_total:
        # ShopAction quotes each line from the same pre-request balance.
        # Settlement allocates that balance once across the entire batch.
        available = max(0, _currency_held(values, 1) - nominal.get(1, 0))
        ordinary = min(available, mixed_total)
        if ordinary:
            _aggregate_map(nominal, {1: ordinary})
        pooled += mixed_total - ordinary
        if not _uint(pooled):
            _fail("cost-overflow")
    if pooled:
        free = min(_currency_held(values, 32), pooled)
        paid = pooled - free
        if paid > _currency_held(values, 31):
            _fail("wallet-cost-unavailable")
        if free:
            _aggregate_map(nominal, {32: free})
        if paid:
            _aggregate_map(nominal, {31: paid})
    return nominal


def _aggregate_map(target: dict[int, int], source: dict[int, int]) -> None:
    for item_id, amount in source.items():
        total = target.get(item_id, 0) + amount
        if not _uint(total):
            _fail("aggregate-overflow")
        target[item_id] = total


def _wallet_rows(values: dict, provider_id: int, item_id: int) -> bool:
    provider = values.get(provider_id)
    if type(provider) is not dict:
        return False
    field = {15009: "currency_list", 17009: "material_list"}.get(provider_id)
    rows = provider.get(field) if field else None
    return type(rows) is list and any(
        type(row) is dict and row.get("id") == item_id for row in rows
    )


def _candidate_settings_with_transaction(
    settings: dict, ledger, transaction: dict | list[dict],
) -> dict:
    transactions = transaction if type(transaction) is list else [transaction]
    candidate_settings = dict(settings)
    if type(ledger) is list:
        # Task projection only reads history. Reuse immutable rows and copy the
        # list shell instead of cloning every historical purchase.
        candidate_ledger = [*ledger, *transactions]
    else:
        # HistoryView keeps committed rows behind a reader; deepcopy only
        # forks its small pending tail, then append the candidate rows.
        candidate_ledger = deepcopy(ledger)
        for row in transactions:
            candidate_ledger.append(row)
    candidate_settings["role_transactions"] = candidate_ledger
    return candidate_settings


def _apply_wallet_delta(
    balances: dict,
    sources: dict,
    costs: dict[int, int],
    rewards: dict[int, int],
    reward_sources: dict[int, int],
    values: dict,
) -> tuple[dict, dict]:
    updated_balances, updated_sources = dict(balances), dict(sources)
    from v5_server.business.h08_item_grants import wallet_provider
    for item_id, amount in sorted(costs.items()):
        provider_id = wallet_provider(item_id)
        if (provider_id not in (15009, 17009)
                or updated_sources.get(item_id) != provider_id
                or not _uint(updated_balances.get(item_id))
                or updated_balances[item_id] < amount
                or not _wallet_rows(values, provider_id, item_id)):
            _fail("wallet-cost-unavailable")
        updated_balances[item_id] -= amount
    for item_id, amount in sorted(rewards.items()):
        provider_id = reward_sources.get(item_id)
        if (provider_id not in (15009, 17009, 58001)
                or provider_id != wallet_provider(item_id)
                or not _uint(amount, minimum=1)):
            _fail("wallet-reward-invalid")
        has_balance, has_source = item_id in updated_balances, item_id in updated_sources
        if has_balance != has_source:
            _fail("wallet-source-missing")
        if has_source and updated_sources[item_id] != provider_id:
            _fail("wallet-source-conflict")
        current = updated_balances.get(item_id, 0)
        if not _uint(current) or current > _UINT32_MAX - amount:
            _fail("wallet-reward-overflow")
        updated_balances[item_id] = current + amount
        updated_sources[item_id] = provider_id
    return updated_balances, updated_sources


def _grant(own: dict, values: dict, transaction: dict, *, share_unchanged_own: bool = False,
           reusable_equipment_provider: dict | None = None
           ) -> tuple[tuple[dict, dict, dict, list], dict]:
    from v5_server.business.h08_item_grants import _grant_rewards_impl
    rewards = transaction_rewards(transaction)
    coupon_count = _thoth_discount_coupon_count(transaction, rewards)
    if coupon_count:
        rewards = [row for row in rewards if row["id"] != _THOTH_DISCOUNT_COUPON_ID]
    result = _grant_rewards_impl(
        own, values, rewards, transaction["timestamp"],
        servant_uids=transaction["request"]["servant_uids"],
        equipment_uids=transaction["request"].get("equipment_uids", []),
        share_unchanged_own=share_unchanged_own,
        _reusable_equipment_provider=reusable_equipment_provider,
    )
    if (type(result.own) is not dict or type(result.provider_updates) is not dict
            or type(result.wallet_rewards) is not dict
            or type(result.wallet_sources) is not dict
            or type(result.notifications) is not list):
        _fail("grant-result-invalid")
    return (result.own, result.wallet_rewards, result.wallet_sources,
            result.notifications), result.provider_updates


def _verified_reusable_equipment_provider(values: dict, owner: object) -> dict | None:
    """Return an append-only source only when the reducer borrows its exact owner."""
    from .h07_gear_rpc import _GrantedProvider

    if type(owner) is not _GrantedProvider or owner._command != 13009:
        return None
    provider = owner._provider
    if (type(provider) is not dict
            or set(provider) != {"equip_list", "is_init"}
            or type(provider.get("equip_list")) is not list
            or type(provider.get("is_init")) is not int
            or provider["is_init"] != 0
            or type(values) is not dict
            or values.get(13009) is not provider):
        return None
    return provider


class Projector:
    """Project the owned portion of provider 20009 and configured purchases."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: dict):
        if type(values) is not dict:
            _fail("projection-invalid")
        provider, self._shop_ids = _owned_shop_rows(values)
        self._provider = provider
        # A generated seed has no observed clock yet. Keep the established
        # integer-zero sentinel in the closed checkpoint DTO, while retaining
        # unknown period keys until the first actual observation.
        self._seed_timestamp = _clock_timestamp(values) or 0
        self._last_advance = self._seed_timestamp or 0
        self._period_keys: dict[tuple[int, int], tuple[int, ...] | None] = {}
        shops = {row["shop_id"]: row for row in provider["shop_item_list"]}
        for shop_id, shop in shops.items():
            for goods_id in _shop_goods_map(shop, shop_id):
                cycle = _shop_rules(shop_id)[goods_id]["config"].get("refresh_cycle")
                if cycle in _PERIOD_CYCLES:
                    self._period_keys[(shop_id, goods_id)] = (
                        _period_key(self._seed_timestamp, cycle)
                        if self._seed_timestamp else None
                    )
        self._provider_updates: dict[int, dict] = {}
        self._notifications: list[tuple[int, str, dict]] = []
        self._grant_sources: dict[int, int] = {}
        self._grant_wallet_rewards: dict[int, int] = {}

    @property
    def response(self) -> dict:
        shops = self._provider.get("shop_item_list", [])
        return {"result": 0, "changed_shop_info": deepcopy(shops[0]) if shops else {}}

    @property
    def shop_info(self) -> dict:
        shops = self._provider.get("shop_item_list", [])
        return deepcopy(shops[0]) if shops else {}

    def values(self) -> dict:
        return {PROVIDER_COMMAND: deepcopy(self._provider)}

    def _shops(self) -> dict[int, dict]:
        return {row["shop_id"]: row for row in self._provider["shop_item_list"]}

    def advance(self, timestamp: int) -> None:
        if not _uint(timestamp, minimum=1):
            _fail("time-invalid")
        if self._last_advance and timestamp < self._last_advance:
            return
        candidate = deepcopy(self._provider)
        # Read-only role replay shallow-copies a historical projector. Detach
        # its period keys too, so one read cannot advance the checkpoint clock
        # while leaving that checkpoint's purchase counters in the old period.
        period_keys = dict(self._period_keys)
        periods = {}
        for shop in candidate["shop_item_list"]:
            shop_id = shop["shop_id"]
            goods = _shop_goods_map(shop, shop_id)
            for goods_id, row in goods.items():
                rule = _shop_rules(shop_id)[goods_id]
                cycle = rule["config"].get("refresh_cycle")
                if cycle in _PERIOD_CYCLES:
                    if cycle not in periods:
                        periods[cycle] = (_period_key(timestamp, cycle),
                                          _next_period_boundary(timestamp, cycle))
                    current_key, next_boundary = periods[cycle]
                    seed_key = period_keys.get((shop_id, goods_id))
                    if seed_key is not None and current_key != seed_key:
                        row["buy_times"] = 0
                    period_keys[(shop_id, goods_id)] = current_key
                    row["next_refresh_timestamp"] = next_boundary
        self._provider = candidate
        self._period_keys = period_keys
        self._last_advance = timestamp

    def _advance_copy(self, timestamp: int) -> "Projector":
        # advance() already detaches the provider before changing refresh
        # counters. Clone only the projector shell here so previews do not
        # deep-copy the full provider twice.
        trial = object.__new__(type(self))
        trial.__dict__ = self.__dict__.copy()
        if self._last_advance and timestamp < self._last_advance:
            # advance() is a no-op for an older timestamp, but preview will
            # still mutate the purchased row on the trial projector.
            trial._provider = deepcopy(self._provider)
            trial._period_keys = dict(self._period_keys)
        else:
            trial.advance(timestamp)
        return trial

    def _check_row(self, shop_id: int, goods_id: int, own: dict, values: dict,
                   timestamp: int, *, check_activity: bool) -> dict | None:
        goods = {}
        row = None
        if shop_id != rules.STATIC_ENGRAVING_SHOP_ID:
            shop = self._shops().get(shop_id)
            if shop is None:
                _fail("shop-not-in-current-provider")
            goods = _shop_goods_map(shop, shop_id)
            row = goods.get(goods_id)
            if row is None:
                _fail("good-not-in-current-stock")
        rule = _shop_rules(shop_id)[goods_id]
        config = rule.get("config")
        if type(config) is not dict:
            _fail("config-rule-invalid")
        if config.get("taken_down", 0) != 0:
            _fail("good-taken-down")
        if not _time_available(config, timestamp):
            _fail("good-outside-time-window")
        if not _level_available(own, config, values):
            _fail("good-level-locked")
        parent_skin = rule.get("parent_skin_item")
        if parent_skin is not None:
            # Shop17 type-6 data pairs these free scenes with a paid skin.
            # The client has no type-6 evaluator. This explicit local policy
            # requires the permanent parent entitlement before granting its
            # free companion scene; old shop rules retain their exact policy.
            parent_key = _permanent_asset_key(parent_skin)
            if parent_key is None or parent_key[0] != 8:
                _fail("parent-skin-rule-invalid")
            if not _permanent_asset_owned(parent_key, own, values, timestamp):
                _fail("parent-skin-not-owned")
        prerequisites = config.get("pre_goods_id")
        if prerequisites not in (None, "", {}):
            if (type(prerequisites) is not list
                    or any(not _uint(ident, minimum=1) for ident in prerequisites)
                    or len(prerequisites) != len(set(prerequisites))):
                _fail("prerequisite-rule-invalid")
            for predecessor in prerequisites:
                prior = goods.get(predecessor)
                prior_rule = _shop_rules(shop_id).get(predecessor)
                limit = prior_rule["config"].get("limit_num") if prior_rule else None
                if (prior is None or not _uint(limit, minimum=1)
                        or prior["buy_times"] < limit):
                    _fail("prerequisite-not-purchased")
        if check_activity and not _activity_available(values, shop_id, timestamp):
            _fail("shop-activity-closed")
        cycle = config.get("refresh_cycle")
        if (cycle == 5 and row is not None and row["next_refresh_timestamp"]
                and timestamp >= row["next_refresh_timestamp"]):
            _fail("good-expired")
        return row

    def _preview(self, transaction: dict, own: dict, values: dict,
                 *, shared: bool, check_activity: bool, settle_wallet: bool = True,
                 reusable_equipment_provider: dict | None = None):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        shop_id, items = _validated_items(transaction)
        _validate_unowned_permanent_rewards(
            own, values, transaction_rewards(transaction), transaction["timestamp"],
        )
        trial = self._advance_copy(transaction["timestamp"])
        if settle_wallet:
            costs = _purchase_costs(shop_id, items, transaction["timestamp"], values)
        else:
            # Task replay tracks owned assets and shop counters, but only the
            # role replay owns the complete historical wallet. Gold task
            # progress needs the nominal quote; pooled diamonds cannot be
            # checked against an unrelated seed-time balance here.
            costs = {}
            for goods_id, quantity in items:
                _aggregate_map(costs, {ident: amount for ident, amount in
                    _scaled_costs(shop_id, goods_id, quantity, transaction["timestamp"]).items()
                    if amount})
        for goods_id, quantity in items:
            row = trial._check_row(
                shop_id, goods_id, own, values, transaction["timestamp"],
                check_activity=check_activity,
            )
            if row is None:
                continue
            rule = _shop_rules(shop_id)[goods_id]
            limit = rule["config"].get("limit_num", -1)
            if type(limit) is not int or limit < -1:
                _fail("limit-rule-invalid")
            if limit != -1 and row["buy_times"] > limit - quantity:
                _fail("purchase-limit")
            if row["buy_times"] > _UINT32_MAX - quantity:
                _fail("buy-times-overflow")
            row["buy_times"] += quantity
        grant_tuple, provider_updates = _grant(
            own, values, transaction, share_unchanged_own=shared,
            reusable_equipment_provider=reusable_equipment_provider,
        )
        own_candidate, wallet_rewards, wallet_sources, notifications = grant_tuple
        trial._provider_updates = provider_updates
        trial._notifications = notifications
        trial._grant_sources = wallet_sources
        trial._grant_wallet_rewards = wallet_rewards
        trial._main_rewards = _main_rewards_for_items(shop_id, items)
        if type(wallet_rewards) is not dict or type(wallet_sources) is not dict:
            _fail("grant-wallet-invalid")
        return trial, own_candidate, costs, wallet_rewards

    def preview(self, transaction: dict, own: dict, values: dict, *, shared: bool = False):
        return self._preview(
            transaction, own, values, shared=shared, check_activity=True,
        )

    def discard_provider_updates(self):
        # Each asset owner now holds its grant. The next purchase starts fresh.
        self._provider_updates = {}

    def preview_for_tasks(self, transaction: dict, own: dict, values: dict,
                          *, shared: bool = True):
        return self._preview(
            transaction, own, values, shared=shared, check_activity=False, settle_wallet=False,
        )

    def _preview_for_task_replay(self, transaction: dict, own: dict, values: dict,
                                 *, equipment_owner: object, shared: bool = True):
        return self._preview(
            transaction, own, values, shared=shared, check_activity=False,
            settle_wallet=False,
            reusable_equipment_provider=_verified_reusable_equipment_provider(
                values, equipment_owner,
            ),
        )

    def _apply_candidate(self, transaction: dict, own: dict, values: dict,
                         balances: dict, sources: dict, *,
                         reusable_equipment_provider: dict | None) -> list[dict]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, own_candidate, costs, wallet_rewards = self._preview(
            transaction, own, values, shared=False, check_activity=True,
            reusable_equipment_provider=reusable_equipment_provider,
        )
        updated_balances, updated_sources = _apply_wallet_delta(
            balances, sources, costs, wallet_rewards, trial._grant_sources, values,
        )
        self.__dict__.update(trial.__dict__)
        own.clear()
        own.update(own_candidate)
        balances.clear()
        balances.update(updated_balances)
        sources.clear()
        sources.update(updated_sources)
        return deepcopy(trial._main_rewards)

    def apply(self, transaction: dict, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict]:
        return self._apply_candidate(
            transaction, own, values, balances, sources,
            reusable_equipment_provider=None,
        )

    def _apply_from_role_replay(self, transaction: dict, own: dict, values: dict,
                                balances: dict, sources: dict, *,
                                equipment_owner: object) -> list[dict]:
        # Only reducers pass their published owner. The identity check rejects
        # raw seed values, detached public inputs, and copied provider roots.
        reusable_provider = _verified_reusable_equipment_provider(values, equipment_owner)
        return self._apply_candidate(
            transaction, own, values, balances, sources,
            reusable_equipment_provider=reusable_provider,
        )

    def observe_legacy_transaction(self, transaction: dict) -> None:
        """Carry old Shop10/11 purchase counts into the configured period state."""
        if type(transaction) is not dict or type(transaction.get("timestamp")) is not int:
            _fail("legacy-transaction-invalid")
        kind = transaction.get("kind")
        updates: list[tuple[int, int, int]] = []
        if kind == "general_shop_purchase":
            goods_id = transaction.get("target_id")
            old_rule = rules.SKU_RULES.get(10, {}).get(goods_id)
            if old_rule is not None and self._goods_row_exists(10, goods_id):
                items = transaction.get("items")
                if (type(items) is list and len(items) == 1 and type(items[0]) is dict
                        and items[0].get("id") == old_rule["reward_id"]
                        and _uint(items[0].get("num"), minimum=1)):
                    updates.append((10, goods_id, items[0]["num"]))
        elif kind == "fixed_shop_purchase" and transaction.get("target_id") == 11:
            items = transaction.get("items")
            if type(items) is list:
                for item in items:
                    if (type(item) is dict and _uint(item.get("id"), minimum=1)
                            and _uint(item.get("num"), minimum=1)
                            and item["id"] in rules.SKU_RULES[11]
                            and self._goods_row_exists(11, item["id"])):
                        updates.append((11, item["id"], item["num"]))
        if not updates:
            return
        timestamp = transaction["timestamp"]
        if not _uint(timestamp, minimum=1):
            _fail("legacy-transaction-time-invalid")
        trial = deepcopy(self)
        trial.advance(timestamp)
        for shop_id, goods_id, quantity in updates:
            row = trial._shops()[shop_id]
            goods = _shop_goods_map(row, shop_id)
            current = goods[goods_id]["buy_times"]
            if current > _UINT32_MAX - quantity:
                _fail("legacy-buy-times-overflow")
            goods[goods_id]["buy_times"] = current + quantity
        self.__dict__.update(trial.__dict__)

    def _goods_row_exists(self, shop_id: int, goods_id: int) -> bool:
        shop = self._shops().get(shop_id)
        return shop is not None and goods_id in _shop_goods_map(shop, shop_id)

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        if self._shop_ids:
            from v5_server.business.h07_gear_rpc import merge_shop_provider
            values[PROVIDER_COMMAND] = merge_shop_provider(
                values.get(PROVIDER_COMMAND), self._provider,
                set(self._shop_ids), detached=True,
            )
        return values

    def replay_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        if self._shop_ids:
            from v5_server.business.h07_gear_rpc import merge_shop_provider
            values[PROVIDER_COMMAND] = merge_shop_provider(
                values.get(PROVIDER_COMMAND), self._provider,
                set(self._shop_ids), detached=False,
            )
        return values


def task_progress(transaction: dict, refunds: dict) -> dict[int, int]:
    return {6005: 1}


def _failure(connection, frame, summary, reason: str):
    from v5_server.business.h07_station_shop import _shop_rpc_frames
    return _shop_rpc_frames(
        connection, frame, {"result": 2}, summary=summary,
        reason=reason, event_code="configured_shop_rejected",
    )


def _seed_values(plan) -> dict:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        _fail("seed-provider-missing")
    values = {}
    for record in records:
        if (type(record) is dict and type(record.get("command")) is int
                and type(record.get("values")) is dict):
            values[record["command"]] = record["values"]
    from v5_server.business.h07_gear_rpc import with_chapter_progress
    return with_chapter_progress(values, records)


def _parse_configured_shop_request(connection, frame):
    """Parse the same 20012 shape while allowing every configured SKU row."""
    from v5_server.business.h06_session import SessionError
    from v5_server.business.h07_station_shop import (
        _ShopRequestSummary, _attach_shop_diagnostic_to_rejection,
        _reject_malformed_shop_request, _request_u32, _safe_request_u32,
        _shop_request_summary,
    )
    try:
        request = connection._decode_owned_rpc(
            frame, "p20_pb.cs_20012", "station-shop-payload-invalid",
            {"buy_goods_list", "shop_id", "buy_source"},
        )
    except SessionError:
        empty = _ShopRequestSummary(None, None, (), None)
        _attach_shop_diagnostic_to_rejection(
            connection, frame, empty, "invalid-rows", "station-shop-payload-invalid",
        )
        raise
    shop_id, buy_source, rows = (
        request["shop_id"], request["buy_source"], request["buy_goods_list"],
    )
    summary = _shop_request_summary(shop_id, buy_source, rows)
    safe_shop_id, safe_buy_source = (
        _safe_request_u32(shop_id), _safe_request_u32(buy_source),
    )
    if (safe_shop_id is None or safe_buy_source is None
            or type(rows) is not list or not 1 <= len(rows) <= _MAX_BATCH_SIZE):
        return safe_shop_id, safe_buy_source, [], summary, None
    parsed, seen = [], set()
    for row in rows:
        if type(row) is not dict or set(row) != {
            "buy_id", "buy_num", "cost_items", "buy_type",
        }:
            _reject_malformed_shop_request(
                connection, frame, "station-shop-item-shape-invalid", summary,
            )
        goods_id, quantity, cost_items, buy_type = (
            row["buy_id"], row["buy_num"], row["cost_items"], row["buy_type"],
        )
        if (not _request_u32(goods_id) or not _request_u32(quantity)
                or not _request_u32(buy_type) or type(cost_items) is not list):
            _reject_malformed_shop_request(
                connection, frame, "station-shop-item-shape-invalid", summary,
            )
        if goods_id in seen:
            return safe_shop_id, safe_buy_source, [], summary, "duplicate-rows"
        seen.add(goods_id)
        parsed.append({
            "goods_id": goods_id, "quantity": quantity,
            "cost_items": deepcopy(cost_items), "buy_type": buy_type,
        })
    return safe_shop_id, safe_buy_source, parsed, summary, None


def handle_configured_shop_rpc(connection, frame):
    """Handle the configured subset of 20012; other shops fall through."""
    if (getattr(frame, "command", None) != 20012
            or not getattr(connection._plan, "_role_transactions_enabled", False)):
        return None
    from v5_server.network.codec import CodecError
    plan = connection._plan
    try:
        peek = plan._codec.decode("p20_pb.cs_20012", frame.body)
    except CodecError:
        peek = None
    if (type(peek) is dict and type(peek.get("shop_id")) is int
            and peek["shop_id"] not in rules.SHOP_IDS):
        return None

    from v5_server.business.h07_account_snapshot import InitializationError, role_wallet_inputs
    from v5_server.business.h07_gear_rpc import (
        ReplayCheckpoint, _seed_values as task_seed_values,
        borrow_equipment_provider_for_readonly_lookup, next_instance_ids,
        preview_values_with_balances,
    )
    from v5_server.business.h07_settings_store import SettingsStoreError
    from v5_server.business.h07_station_shop import (
        _shop_rpc_frames,
    )
    try:
        shop_id, buy_source, rows, summary, parse_reason = _parse_configured_shop_request(
            connection, frame,
        )
    except LookupError:
        return None
    if parse_reason is not None:
        return _failure(connection, frame, summary, parse_reason)
    if shop_id not in rules.SHOP_IDS:
        return None
    if buy_source != 0:
        return _failure(connection, frame, summary, "unsupported-source")
    if not rows:
        return _failure(connection, frame, summary, "invalid-rows")
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return _failure(connection, frame, summary, "store-unavailable")
    if shop_id == rules.STATIC_ENGRAVING_SHOP_ID and getattr(store, "runtime", None) is None:
        return _failure(connection, frame, summary, "store-unavailable")

    now = plan._now()
    items: dict[int, int] = {}
    quoted_rows: dict[int, list[dict]] = {}
    for row in rows:
        goods_id, quantity = row["goods_id"], row["quantity"]
        rule = _shop_rules(shop_id).get(goods_id)
        if rule is None:
            return _failure(connection, frame, summary, "unknown-sku")
        if row["buy_type"] != 0:
            return _failure(connection, frame, summary, "unsupported-buy-type")
        if not 1 <= quantity <= _MAX_BUY_NUM:
            return _failure(connection, frame, summary, "invalid-quantity")
        provided = row["cost_items"]
        if (type(provided) is not list
                or any(type(item) is not dict
                       or set(item) not in (_ITEM_FIELDS, _ITEM_FIELDS | {"time_valid"})
                       or not _uint(item.get("id"), minimum=1)
                       or not _uint(item.get("num"))
                       or ("time_valid" in item and item["time_valid"] != 0)
                       for item in provided)):
            return _failure(connection, frame, summary, "cost-mismatch")
        canonical_provided = [{"id": item["id"], "num": item["num"]}
                              for item in provided]
        if goods_id in items:
            return _failure(connection, frame, summary, "duplicate-rows")
        items[goods_id] = quantity
        quoted_rows[goods_id] = canonical_provided

    transaction = {
        "kind": "configured_shop_purchase",
        "target_id": shop_id,
        "items": [{"id": goods_id, "num": items[goods_id]}
                  for goods_id in sorted(items)],
        "timestamp": now,
        "request": {"servant_uids": []},
    }
    if shop_id == rules.STATIC_ENGRAVING_SHOP_ID:
        transaction["request"]["equipment_uids"] = []
    try:
        settings = store.snapshot()
        ledger = settings.get("role_transactions") if type(settings) is dict else None
        if type(ledger) is not list:
            if type(ledger).__module__ != "v5_server.business.h09_history":
                raise ValueError("configured-shop-settings-invalid")
            from v5_server.business.h09_history import HistoryView
            if not isinstance(ledger, HistoryView):
                raise ValueError("configured-shop-settings-invalid")
        if (type(settings) is not dict
                or type(settings.get("revision")) is not int
                or settings["revision"] < 0
                or (type(ledger) is list and len(ledger) >= 1024)):
            raise ValueError("configured-shop-settings-invalid")
        main_rewards = _main_rewards_for_items(
            shop_id, [(goods_id, items[goods_id]) for goods_id in sorted(items)],
        )
        rewards = transaction_rewards(transaction)
        transactions = [transaction]
        timed_coupon_transaction = _timed_coupon_grant_transaction(transaction, rewards)
        if timed_coupon_transaction is not None:
            transactions.append(timed_coupon_transaction)
        from v5_server.business.h08_item_grants import servant_reward_count
        servant_count = servant_reward_count(rewards)
        if not _uint(servant_count, maximum=4096):
            raise ValueError("configured-shop-servant-count-invalid")
        transaction["request"]["servant_uids"] = next_instance_ids(
            plan, settings, servant_count, "servant",
        )
        equipment_count = 0
        if shop_id == rules.STATIC_ENGRAVING_SHOP_ID:
            from v5_server.business.h08_item_grants import equipment_reward_count

            equipment_count = equipment_reward_count(rewards)
            if not _uint(equipment_count, maximum=4096):
                raise ValueError("configured-shop-equipment-count-invalid")
            transaction["request"]["equipment_uids"] = next_instance_ids(
                plan, settings, equipment_count, "equip",
            )
        # Revalidate after server-generated instance IDs are attached.
        validate_intent(transaction)

        base_balances, base_sources = role_wallet_inputs(plan, now, settings)
        seed_values = _seed_values(plan)
        runtime = getattr(plan, "_sqlite_runtime", None)
        if (shop_id == rules.STATIC_ENGRAVING_SHOP_ID and runtime is not None
                and type(ledger) is not list and ledger.head == runtime.store.heads["role"]
                and len(ledger) == ledger.head.count):
            # daily_wallet already includes this committed role and pending sign
            # gains. The quote only reads currency/material rows. The purchase
            # candidate below validates the equipment, eligibility and final wallet.
            before_balances, before_sources = base_balances, base_sources
            if len(runtime.role_state["row_rewards"]) != len(ledger):
                raise ValueError("configured-shop-before-projection-incomplete")
            before_values = {cmd: seed_values[cmd] for cmd in (15009, 17009) if cmd in seed_values}
        else:
            before_overlays = {}
            provider_read = (borrow_equipment_provider_for_readonly_lookup()
                             if equipment_count else nullcontext())
            with provider_read:
                before_own, before_balances, before_sources, before_rewards = plan._role_projection(
                    now, settings, base_balances, base_sources,
                    provider_overlays=before_overlays,
                    provider_commands={PROVIDER_COMMAND, *DEPENDENCY_PROVIDER_COMMANDS,
                                       *EXTRA_PROVIDER_COMMANDS},
                )
            if len(before_rewards) != len(ledger):
                raise ValueError("configured-shop-before-projection-incomplete")
            before_values = {**seed_values, **before_overlays}
        task_values = task_seed_values(plan)
        live_values = preview_values_with_balances(before_values, before_balances, before_sources)
        task_checkpoint = getattr(plan, "_task_replay_checkpoint", None)
        if task_checkpoint is None:
            task_checkpoint = ReplayCheckpoint()
            plan._task_replay_checkpoint = task_checkpoint
        if any(condition.get("type") == 1
               for goods_id in items
               for condition in _shop_rules(shop_id)[goods_id]["config"].get("level_limit", [])
               if type(condition) is dict):
            from v5_server.business.h07_task_rewards import project_task_state
            progress = project_task_state(
                task_values, settings, now, checkpoint=task_checkpoint,
            )
            if progress.user_level is not None:
                live_values[12009] = dict(seed_values[12009], user_level=progress.user_level)
        for goods_id, quantity in sorted(items.items()):
            expected_rows = _purchase_quote(shop_id, goods_id, quantity, now, live_values)
            if quoted_rows[goods_id] != expected_rows:
                return _failure(connection, frame, summary, "cost-mismatch")
        costs = _purchase_costs(shop_id, sorted(items.items()), now, live_values)

        candidate_settings = _candidate_settings_with_transaction(
            settings, ledger, transactions,
        )

        if shop_id == rules.STATIC_ENGRAVING_SHOP_ID and runtime is not None:
            # The request's canonical candidate is also the writer's input.
            # Its shop projector already ran grant validation and retained the
            # grant summary; use those results instead of running a second
            # standalone shop preview.
            plan._role_projection(
                now, candidate_settings, base_balances, base_sources,
                checkpoint_only=True,
            )
            from v5_server.business.h09_runtime_state import RewardRows

            entry = runtime.role_checkpoint._entry
            candidate_role = (entry[3] if type(entry) is tuple and len(entry) == 5
                              else None)
            candidate_rows = (candidate_role.get("row_rewards")
                              if type(candidate_role) is dict else None)
            projectors = (candidate_role.get("gear_projectors")
                          if type(candidate_role) is dict else None)
            grant_trial = (projectors.get(REPLAY_KEY)
                           if type(projectors) is dict else None)
            if (type(candidate_role) is not dict
                    or type(candidate_rows) not in (list, RewardRows)
                    or len(candidate_rows) != len(candidate_settings["role_transactions"])
                    or candidate_rows[-len(transactions)] != main_rewards
                    or type(grant_trial) is not Projector
                    or grant_trial._main_rewards != main_rewards
                    or type(grant_trial._notifications) is not list
                    or type(grant_trial._grant_sources) is not dict
                    or type(grant_trial._grant_wallet_rewards) is not dict):
                raise ValueError("configured-shop-candidate-grant-invalid")
            if (timed_coupon_transaction is not None
                    and candidate_rows[-1] != timed_coupon_transaction["request"]["rows"]):
                raise ValueError("configured-shop-candidate-timed-reward-invalid")
            projected_refunds = grant_trial._grant_wallet_rewards
        else:
            grant_trial, _own_candidate, projected_costs, projected_refunds = Projector(
                live_values,
            ).preview(transaction, before_own, live_values)
            if projected_costs != costs:
                raise ValueError("configured-shop-cost-projection-mismatch")
        if grant_trial._main_rewards != main_rewards:
            raise ValueError("configured-shop-main-reward-mismatch")
        grant_notifications = grant_trial._notifications
        grant_sources = grant_trial._grant_sources

        after_balances, after_sources = _apply_wallet_delta(
            before_balances, before_sources, costs, projected_refunds,
            grant_sources, live_values,
        )
        if (runtime is not None and shop_id == rules.STATIC_ENGRAVING_SHOP_ID
                and (candidate_role.get("balances") != after_balances
                     or candidate_role.get("sources") != after_sources)):
            raise ValueError("configured-shop-candidate-wallet-mismatch")

        expected_delta = dict(projected_refunds)
        for item_id, amount in costs.items():
            expected_delta[item_id] = expected_delta.get(item_id, 0) - amount
        relevant = set(expected_delta)
        for item_id in relevant:
            if (after_balances.get(item_id, 0) - before_balances.get(item_id, 0)
                    != expected_delta[item_id]):
                raise ValueError("configured-shop-wallet-delta-mismatch")
            expected_source = grant_sources.get(item_id)
            if expected_source is None:
                from v5_server.business.h08_item_grants import wallet_provider
                expected_source = wallet_provider(item_id)
            if expected_source is not None and after_sources.get(item_id) != expected_source:
                raise ValueError("configured-shop-wallet-source-mismatch")

        changed = sorted(item_id for item_id in set(before_balances) | set(after_balances)
                         if before_balances.get(item_id, 0) != after_balances.get(item_id, 0))
        notifications = list(grant_notifications)
        if timed_coupon_transaction is not None:
            notifications.append(_timed_coupon_notification(
                before_values, timed_coupon_transaction,
            ))
        if changed:
            from v5_server.business.h07_role_transactions import inventory_notification
            notifications.append(inventory_notification(
                changed, after_balances, after_sources, seed_values,
            ))
        from v5_server.business.h07_task_rewards import task_progress_notifications
        task_notification = task_progress_notifications(
            task_values, settings, candidate_settings, now,
            checkpoint=task_checkpoint,
        )
        if task_notification is not None:
            notifications.append(task_notification)
        if shop_id == rules.STATIC_ENGRAVING_SHOP_ID:
            if runtime is not None:
                # The writer commits this exact pending transaction under the
                # same request lock. prepare() consumes this already-validated
                # candidate without reducing the purchase again.
                runtime.role_checkpoint.mark_role_preview(candidate_settings, now)
        return _shop_rpc_frames(
            connection, frame,
            {"result": 0, "give_items": main_rewards,
             "cost_items": [{"id": item_id, "num": costs[item_id]}
                            for item_id in sorted(costs)]},
            before=notifications,
            transactions=transactions, revision=settings["revision"],
            summary=summary, reason="updated",
            event_code="configured_shop_updated",
        )
    except (ValueError, InitializationError, SettingsStoreError) as error:
        reason = "store-unavailable" if isinstance(error, SettingsStoreError) else "projection-rejected"
        return _failure(connection, frame, summary, reason)
