"""Replay and serve bounded station shop 99 and fixed Shop10/Shop11 SKUs.

Transactions contain only the SKU and requested quantity. Prices, rewards,
refresh periods, and station-exploration level requirements are pinned from
the current client configuration; inventory and shop metadata are projected
from cloned providers.
"""
from __future__ import annotations

from v5_server.network.framing import server_window_end
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from v5_server.business.h06_session import SessionError, SessionEvent


_UINT32_MAX = 0xFFFFFFFF
_LOCAL_ZONE = timezone(timedelta(hours=8))
_SHOP_ID = 99
_GENERAL_SHOP_ID = 10
_FIXED_SHOP_ID = 11
_MAX_BUY_NUM = 999
_MAX_BATCH_SIZE = 19
_MAX_LOGGED_ROW_COUNT = _MAX_BATCH_SIZE + 1
_EXPLORATION_THRESHOLDS = (0, 2400, 22400, 82400, 232400)
_CURRENCY_IDS = frozenset({2, 5, 36, 38, 54, 55, 56})
_PROVIDER_BY_ITEM = {
    2: 15009, 5: 15009, 36: 15009, 38: 15009,
    54: 15009, 55: 15009, 56: 15009,
    40802: 17009, 22002: 17009, 40202: 17009, 40102: 17009,
    40103: 17009, 40203: 17009, 40803: 17009, 22003: 17009,
    41301: 17009, 41302: 17009, 40504: 17009, 40603: 17009,
    40701: 17009, 41303: 17009, 41401: 17009, 40414: 17009,
    40413: 17009, 40412: 17009, 40411: 17009, 41601: 17009,
    40301: 17009, 53014: 17009,
}

SOURCE_SHA256 = {
    "ShopCfg3.lua": "23b9ab656bf22400a777519f39f563264dfd25621918930f0b215df4822fad01",
    "ItemCfg.lua": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "ExploreLevelCfg.lua": "b6da5e58f696151ee7a8a24064bc6a1c5d2f029cf83c4be877a92886a034433f",
}
TRACE_SHA256 = {
    "ShopAction.lua": "5a4e7a0c8471eabfd2171b7db4d30d47230098e81c5dac6039913b180144a311",
    "ShopData.lua": "f9a3306f9c6d85d618fecaaa74c4ff61c4acc86a8423954572c6e02b2fe6f797",
    "ShopItemView.lua": "228a2909cf87b64f0ad204d03dcadab4118d75d71ba5c2ed18198e03085649d4",
    "ShopTools.lua": "4f7261667d575a34c9e9976f50c3358afc45621ca15c3e35c462eb0e45ede156",
    "AdminCatExploreData.lua": "538b683d655f23d96300180704ddd3f9909972275aac5f5a26333f05eca15fcf7",
}
SAMPLE_PCAP_SHA256 = "015f3fb22fc27f4fbc6f02f281093fb87aee450c54e85e36972066a8c17a80f0"
GENERAL_SHOP_SOURCE_SHA256 = "7db074971db4146e5450312c14f89f9d6958f532ac3c0d11b9b17d8b1e5f00ba"


_RULE_ROWS = (
    (99000001, 40802, 1, 54, 300, 15, 2, 1),
    (99000002, 22002, 1, 54, 1000, 10, 2, 1),
    (99000003, 40202, 1, 54, 400, 10, 2, 1),
    (99000004, 40102, 1, 54, 400, 10, 2, 1),
    (99000005, 40103, 1, 54, 2000, 8, 2, 2),
    (99000006, 40203, 1, 54, 2000, 8, 2, 2),
    (99000007, 40803, 1, 54, 1500, 10, 2, 3),
    (99000008, 22003, 1, 54, 2500, 5, 2, 3),
    (99000009, 41301, 1, 54, 2500, 10, 2, 4),
    (99000010, 41302, 1, 54, 4500, 10, 2, 4),
    (99000011, 40504, 1, 55, 1000, 20, 2, 5),
    (99000012, 40603, 1, 55, 2000, 10, 2, 5),
    (99000013, 40701, 1, 55, 1600, 20, 2, 5),
    (99000014, 41303, 1, 55, 2400, 10, 2, 5),
    (99000015, 55, 1, 56, 30, -1, 1, 5),
    (99000016, 54, 1, 56, 10, -1, 1, 5),
    (99000017, 2, 100, 55, 100, -1, 1, 1),
    (99000018, 2, 100, 54, 300, -1, 1, 1),
    (99000019, 41401, 1, 54, 8000, 20, 2, 4),
)

SHOP_RULES = {
    goods_id: {
        "reward_id": reward_id,
        "reward_num": reward_num,
        "cost_id": cost_id,
        "cost_num": cost_num,
        "limit_num": limit_num,
        "refresh_cycle": refresh_cycle,
        "level_limit": station_level,
    }
    for (goods_id, reward_id, reward_num, cost_id, cost_num,
         limit_num, refresh_cycle, station_level) in _RULE_ROWS
}

_GENERAL_SHOP_ROWS = (
    (10000001, 2, 400, 5, -1),
    (10000002, 22002, 1, 5, 40),
    (10000003, 40414, 1, 20, 5),
    (10000004, 40413, 1, 10, 5),
    (10000005, 40412, 1, 5, 10),
    (10000006, 40411, 2, 5, 10),
    (10000007, 40203, 1, 20, 20),
    (10000008, 40103, 1, 20, 30),
    (10000009, 40803, 1, 20, 25),
    (10000010, 41601, 1, 20, 25),
    (10000011, 40603, 1, 30, 20),
    (10000012, 5, 1, 100, 6),
    (10000013, 38, 1, 100, 4),
    (10000014, 41401, 1, 40, 15),
)
GENERAL_SHOP_RULES = {
    goods_id: {
        "shop_id": _GENERAL_SHOP_ID,
        "reward_id": reward_id,
        "reward_num": reward_num,
        "cost_id": 36,
        "cost_num": cost_num,
        "limit_num": limit_num,
        "refresh_cycle": 2,
    }
    for goods_id, reward_id, reward_num, cost_num, limit_num in _GENERAL_SHOP_ROWS
}

FIXED_SHOP_SOURCE_SHA256 = {
    "ShopCfg2.lua": "7db074971db4146e5450312c14f89f9d6958f532ac3c0d11b9b17d8b1e5f00ba",
    "ShopListCfg.lua": "de5391dd407548c6bb462475a7aa0bf9bea7a296b7841ee98e318cbf2445b0e0",
}
_FIXED_SHOP_ROWS = (
    (11000001, 40301, 10, 53014, 16),
    (11000002, 40803, 1, 53014, 60),
    (11000003, 40203, 1, 53014, 80),
    (11000004, 40103, 1, 53014, 80),
    (11000038, 40603, 1, 53014, 120),
)
FIXED_SHOP_RULES = {
    goods_id: {
        "shop_id": _FIXED_SHOP_ID,
        "reward_id": reward_id,
        "reward_num": reward_num,
        "cost_id": cost_id,
        "cost_num": cost_num,
        "limit_num": -1,
        "refresh_cycle": 1,
        "shop_refresh": 1,
        "activity_id": 0,
        "cost_type": 0,
        "cost_item_type": 6,
        "reward_item_type": 6,
    }
    for goods_id, reward_id, reward_num, cost_id, cost_num in _FIXED_SHOP_ROWS
}
TRANSACTION_KINDS = frozenset({
    "station_shop_purchase", "general_shop_purchase", "fixed_shop_purchase",
})

_SAFE_SHOP_DIAGNOSTIC_REASONS = frozenset({
    "unsupported-shop", "unsupported-source", "invalid-rows", "duplicate-rows",
    "unknown-sku", "unsupported-buy-type", "invalid-quantity", "cost-mismatch",
    "store-unavailable", "projection-rejected", "insufficient-balance", "purchase-limit",
    "commit-rejected", "updated",
})
_SAFE_PROJECTION_REASON_BY_CODE = {
    "station-shop-inventory-insufficient": "insufficient-balance",
    "station-shop-purchase-limit": "purchase-limit",
}


@dataclass(frozen=True)
class ShopDiagnosticEvent(SessionEvent):
    """A shop branch event containing only immutable, bounded numeric metadata."""

    shop_id: int | None
    buy_source: int | None
    buy_rows: tuple[tuple[int | None, int | None, int | None], ...]
    row_count: int | None
    reason: str


@dataclass(frozen=True)
class _ShopRequestSummary:
    shop_id: int | None
    buy_source: int | None
    buy_rows: tuple[tuple[int | None, int | None, int | None], ...]
    row_count: int | None


def _rules_document() -> dict:
    return {
        "source_sha256": SOURCE_SHA256,
        "trace_sha256": TRACE_SHA256,
        "sample_pcap_sha256": SAMPLE_PCAP_SHA256,
        "shop_id": _SHOP_ID,
        "shop_state": {"taken_down": 0, "activity_id": 0, "time_limited": False},
        "rules": SHOP_RULES,
        "general_shop": {
            "source_sha256": GENERAL_SHOP_SOURCE_SHA256,
            "shop_id": _GENERAL_SHOP_ID,
            "state": {"taken_down": 0, "activity_id": 0, "manual_refresh": False},
            "rules": GENERAL_SHOP_RULES,
            "monthly_refresh": "utc8-month-day-1-05:00",
        },
        "fixed_shop": {
            "source_sha256": FIXED_SHOP_SOURCE_SHA256,
            "item_source_sha256": SOURCE_SHA256["ItemCfg.lua"],
            "shop_id": _FIXED_SHOP_ID,
            "state": {"taken_down": 0, "activity_id": 0, "refresh_cycle": 1},
            "rules": FIXED_SHOP_RULES,
            "transaction_kind": "fixed_shop_purchase",
            "transaction_shape": "one-sorted-sku-quantity-list-per-batch",
            "batch_task_event": "one-per-accepted-batch",
            "monthly_rollover": False,
        },
        "exploration_level_thresholds": _EXPLORATION_THRESHOLDS,
        "level_currency": {"item_id": 53, "provider": 15009},
        "shop_provider": 20009,
        "monthly_refresh": "utc8-month-day-1-05:00",
        "unlimited_cycle": "cycle-1-no-reset",
        "max_buy_num": _MAX_BUY_NUM,
        "max_distinct_skus_per_batch": _MAX_BATCH_SIZE,
        "allowed_buy_type": 0,
        "allowed_buy_source": 0,
        "inventory_sources": _PROVIDER_BY_ITEM,
    }


RULES_SHA256 = sha256(json.dumps(
    _rules_document(), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"station-shop-{code}")


def allowed_shop_targets() -> dict[str, set[int]]:
    """Return the only SKU targets that can be stored in local role intents."""
    return {
        "station_shop_purchase": set(SHOP_RULES),
        "general_shop_purchase": set(GENERAL_SHOP_RULES),
        "fixed_shop_purchase": {_FIXED_SHOP_ID},
    }


def _rule_for_kind(kind: object, target_id: object) -> tuple[int, dict] | None:
    if kind == "station_shop_purchase":
        rule = SHOP_RULES.get(target_id) if _uint(target_id, minimum=1) else None
        return (_SHOP_ID, rule) if rule is not None else None
    if kind == "general_shop_purchase":
        rule = GENERAL_SHOP_RULES.get(target_id) if _uint(target_id, minimum=1) else None
        return (_GENERAL_SHOP_ID, rule) if rule is not None else None
    return None


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _next_monthly_boundary(timestamp: int) -> int:
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    if local.month == 12:
        next_month = datetime(local.year + 1, 1, 1, 5, tzinfo=_LOCAL_ZONE)
    else:
        next_month = datetime(local.year, local.month + 1, 1, 5, tzinfo=_LOCAL_ZONE)
    if next_month.timestamp() <= timestamp:
        if next_month.month == 12:
            next_month = datetime(next_month.year + 1, 1, 1, 5, tzinfo=_LOCAL_ZONE)
        else:
            next_month = datetime(next_month.year, next_month.month + 1, 1, 5, tzinfo=_LOCAL_ZONE)
    result = int(next_month.timestamp())
    if not _uint(result, minimum=1):
        _fail("monthly-refresh-time-invalid")
    return result


def _valid_month_boundary(timestamp: int) -> bool:
    if not _uint(timestamp, minimum=1):
        return False
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    return (local.day == 1 and local.hour == 5 and local.minute == 0
            and local.second == 0 and local.microsecond == 0)


def _shop_items(
    provider: object, *, required: bool, shop_id: int = _SHOP_ID,
) -> tuple[dict, dict[int, dict]] | None:
    if shop_id == _SHOP_ID:
        rules = SHOP_RULES
    elif shop_id == _GENERAL_SHOP_ID:
        rules = GENERAL_SHOP_RULES
    elif shop_id == _FIXED_SHOP_ID:
        rules = FIXED_SHOP_RULES
    else:
        rules = None
    if rules is None:
        _fail("shop-id-unsupported")
    if type(provider) is not dict:
        if required:
            _fail("shop-provider-missing")
        return None
    rows = provider.get("shop_item_list")
    if type(rows) is not list:
        if required:
            _fail("shop-provider-invalid")
        return None
    matches = [row for row in rows if type(row) is dict and row.get("shop_id") == shop_id]
    if not matches:
        if required:
            _fail("shop-state-missing")
        return None
    if len(matches) != 1:
        _fail("shop-state-duplicate")
    shop = matches[0]
    if (set(shop) != {"shop_id", "refresh_times", "goods_list", "is_need_tag"}
            or shop["shop_id"] != shop_id
            or (shop_id == _FIXED_SHOP_ID and type(shop["shop_id"]) is not int)
            or not _uint(shop["refresh_times"])
            or type(shop["is_need_tag"]) is not bool
            or type(shop["goods_list"]) is not list):
        _fail("shop-state-invalid")
    goods = {}
    seen_goods_ids = set()
    for row in shop["goods_list"]:
        if (type(row) is not dict
                or set(row) != {"goods_id", "buy_times", "next_refresh_timestamp"}
                or not _uint(row["goods_id"], minimum=1)
                or not _uint(row["buy_times"])
                or not _uint(row["next_refresh_timestamp"])
                or row["goods_id"] in seen_goods_ids):
            _fail("goods-state-invalid")
        goods_id = row["goods_id"]
        seen_goods_ids.add(goods_id)
        if goods_id not in rules and shop_id != _FIXED_SHOP_ID:
            _fail("goods-state-invalid")
        if goods_id in rules:
            goods[goods_id] = row
    if shop_id != _FIXED_SHOP_ID and set(goods) != set(rules):
        _fail("goods-state-incomplete")
    return shop, goods


def _validate_transaction(transaction: object) -> dict:
    if type(transaction) is not dict or set(transaction) != {
        "kind", "target_id", "items", "timestamp",
    }:
        _fail("transaction-invalid")
    kind = transaction["kind"]
    target_id = transaction["target_id"]
    items = transaction["items"]
    timestamp = transaction["timestamp"]
    if kind == "fixed_shop_purchase":
        supported_ids = set(FIXED_SHOP_RULES)
        if (type(target_id) is not int or target_id != _FIXED_SHOP_ID
                or type(items) is not list or not 1 <= len(items) <= len(supported_ids)):
            _fail("transaction-items-invalid")
        previous_id = 0
        normalized_items = []
        for item in items:
            if (type(item) is not dict or set(item) != {"id", "num"}
                    or not _uint(item["id"], minimum=1)
                    or item["id"] not in supported_ids
                    or item["id"] <= previous_id
                    or not _uint(item["num"], minimum=1, maximum=_MAX_BUY_NUM)):
                _fail("transaction-items-invalid")
            previous_id = item["id"]
            normalized_items.append({"id": item["id"], "num": item["num"]})
        if not _uint(timestamp, minimum=1):
            _fail("transaction-time-invalid")
        return {
            "kind": kind,
            "target_id": _FIXED_SHOP_ID,
            "items": normalized_items,
            "timestamp": timestamp,
        }
    selected = _rule_for_kind(kind, target_id)
    if type(kind) is not str or kind not in TRANSACTION_KINDS or selected is None:
        _fail("transaction-unsupported")
    _shop_id, rule = selected
    if (type(items) is not list or len(items) != 1
            or type(items[0]) is not dict or set(items[0]) != {"id", "num"}
            or type(items[0]["id"]) is not int or items[0]["id"] != rule["reward_id"]
            or not _uint(items[0]["num"], minimum=1, maximum=_MAX_BUY_NUM)):
        _fail("transaction-items-invalid")
    if not _uint(timestamp, minimum=1):
        _fail("transaction-time-invalid")
    return {
        "kind": kind,
        "target_id": target_id,
        "items": deepcopy(items),
        "timestamp": timestamp,
    }


def _currency_53_from_provider(provider: object) -> int:
    rows = provider.get("currency_list") if type(provider) is dict else None
    if type(rows) is not list:
        _fail("level-currency-provider-missing")
    found = [row for row in rows if type(row) is dict and row.get("id") == 53]
    if len(found) != 1 or not _uint(found[0].get("num")):
        _fail("level-currency-missing")
    time_valid = found[0].get("time_valid", 0)
    if not _uint(time_valid) or time_valid != 0:
        _fail("level-currency-expiring")
    return found[0]["num"]


def _exploration_level(currency_53: int) -> int:
    if not _uint(currency_53):
        _fail("level-currency-invalid")
    level = 1
    for threshold in _EXPLORATION_THRESHOLDS[1:]:
        if currency_53 < threshold:
            break
        level += 1
    return level


class ShopProjector:
    """Project the supported shop counters and inventory effects."""

    def __init__(self, values: dict):
        if type(values) is not dict:
            _fail("provider-values-invalid")
        clock = values.get(10503)
        self._anchor = clock.get("timestamp") if type(clock) is dict else None
        if self._anchor is not None and not _uint(self._anchor, minimum=1):
            _fail("clock-provider-invalid")
        self._last_timestamp = self._anchor or 0
        provider = values.get(20009)
        self._shop_provider = deepcopy(provider) if type(provider) is dict else None
        currency_provider = values.get(15009)
        material_provider = values.get(17009)
        self._currency_provider = (
            deepcopy(currency_provider) if type(currency_provider) is dict else None
        )
        self._has_currency_provider = (
            type(currency_provider) is dict
            and type(currency_provider.get("currency_list")) is list
        )
        self._has_material_provider = (
            type(material_provider) is dict
            and type(material_provider.get("material_list")) is list
        )

    def values(self) -> dict:
        return {} if self._shop_provider is None else {20009: deepcopy(self._shop_provider)}

    def _require_clock(self) -> None:
        if self._anchor is None:
            _fail("clock-provider-missing")

    def _shop_and_goods(
        self, shop_id: int = _SHOP_ID, *, required: bool = True,
    ) -> tuple[dict, dict[int, dict]] | None:
        return _shop_items(self._shop_provider, required=required, shop_id=shop_id)

    def _advance_inplace(
        self, timestamp: int, *, shop_ids: tuple[int, ...] | None = None,
        required_shop_ids: frozenset[int] = frozenset(),
    ) -> None:
        if not _uint(timestamp, minimum=1):
            _fail("time-invalid")
        if self._last_timestamp and timestamp < self._last_timestamp:
            _fail("time-regressed")
        selected_shop_ids = shop_ids or (_SHOP_ID, _GENERAL_SHOP_ID, _FIXED_SHOP_ID)
        for shop_id in selected_shop_ids:
            state = self._shop_and_goods(
                shop_id, required=shop_id in required_shop_ids,
            )
            if state is None:
                continue
            if self._anchor is None:
                _fail("clock-provider-missing")
            _shop, goods = state
            rules = (SHOP_RULES if shop_id == _SHOP_ID else
                     GENERAL_SHOP_RULES if shop_id == _GENERAL_SHOP_ID else
                     FIXED_SHOP_RULES)
            for goods_id, row in goods.items():
                rule = rules[goods_id]
                if rule["refresh_cycle"] != 2:
                    continue
                next_refresh = row["next_refresh_timestamp"]
                if not _valid_month_boundary(next_refresh):
                    _fail("monthly-refresh-state-invalid")
                iterations = 0
                while timestamp >= next_refresh:
                    row["buy_times"] = 0
                    next_refresh = _next_monthly_boundary(next_refresh)
                    iterations += 1
                    if iterations > 1000:
                        _fail("monthly-refresh-range-invalid")
                row["next_refresh_timestamp"] = next_refresh
        self._last_timestamp = timestamp

    def advance(self, timestamp: int) -> None:
        """Reset only supported 20009 shop rows with proven monthly cycle 2."""
        trial = deepcopy(self)
        trial._advance_inplace(timestamp)
        self._shop_provider = trial._shop_provider
        self._anchor = trial._anchor
        self._last_timestamp = trial._last_timestamp

    def _current_exploration_level(
        self, balances: dict | None, sources: dict | None,
    ) -> int:
        if balances is None:
            if self._currency_provider is None:
                _fail("level-currency-provider-missing")
            value = _currency_53_from_provider(self._currency_provider)
        else:
            if type(balances) is not dict or type(sources) is not dict:
                _fail("inventory-invalid")
            if sources.get(53) != 15009 or 53 not in balances:
                _fail("level-currency-source-missing")
            value = balances[53]
        return _exploration_level(value)

    def _inventory_candidates(
        self,
        rule: dict,
        quantity: int,
        rewards: list[dict],
        balances: dict,
        sources: dict,
    ) -> tuple[dict, dict]:
        if type(balances) is not dict or type(sources) is not dict:
            _fail("inventory-invalid")
        required_providers = {
            _PROVIDER_BY_ITEM[rule["cost_id"]],
            _PROVIDER_BY_ITEM[rule["reward_id"]],
        }
        if 15009 in required_providers and not self._has_currency_provider:
            _fail("currency-provider-missing")
        if 17009 in required_providers and not self._has_material_provider:
            _fail("material-provider-missing")

        cost_total = rule["cost_num"] * quantity
        reward_total = rule["reward_num"] * quantity
        deltas = {}
        deltas[rule["cost_id"]] = deltas.get(rule["cost_id"], 0) - cost_total
        deltas[rule["reward_id"]] = deltas.get(rule["reward_id"], 0) + reward_total
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, delta in deltas.items():
            expected_source = _PROVIDER_BY_ITEM.get(item_id)
            if expected_source is None:
                _fail("inventory-item-source-unknown")
            existing_source = next_sources.get(item_id)
            if item_id in next_balances and existing_source != expected_source:
                _fail("inventory-namespace-conflict")
            if item_id not in next_balances and existing_source is not None and existing_source != expected_source:
                _fail("inventory-namespace-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("inventory-value-invalid")
            updated = current + delta
            if updated < 0:
                _fail("inventory-insufficient")
            if updated > _UINT32_MAX:
                _fail("inventory-overflow")
            next_balances[item_id] = updated
            next_sources[item_id] = expected_source
        return next_balances, next_sources

    def _fixed_inventory_candidates(
        self,
        transaction_items: list[dict],
        balances: dict,
        sources: dict,
    ) -> tuple[dict, dict]:
        if type(balances) is not dict or type(sources) is not dict:
            _fail("inventory-invalid")
        if not self._has_material_provider:
            _fail("material-provider-missing")
        deltas = {}
        for item in transaction_items:
            rule = FIXED_SHOP_RULES[item["id"]]
            quantity = item["num"]
            cost_total = rule["cost_num"] * quantity
            reward_total = rule["reward_num"] * quantity
            if cost_total > _UINT32_MAX or reward_total > _UINT32_MAX:
                _fail("aggregate-overflow")
            deltas[rule["cost_id"]] = deltas.get(rule["cost_id"], 0) - cost_total
            deltas[rule["reward_id"]] = deltas.get(rule["reward_id"], 0) + reward_total
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, delta in deltas.items():
            expected_source = _PROVIDER_BY_ITEM.get(item_id)
            if expected_source != 17009:
                _fail("inventory-item-source-unknown")
            existing_source = next_sources.get(item_id)
            if item_id in next_balances and existing_source != expected_source:
                _fail("inventory-namespace-conflict")
            if (item_id not in next_balances and existing_source is not None
                    and existing_source != expected_source):
                _fail("inventory-namespace-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("inventory-value-invalid")
            updated = current + delta
            if updated < 0:
                _fail("inventory-insufficient")
            if updated > _UINT32_MAX:
                _fail("inventory-overflow")
            next_balances[item_id] = updated
            next_sources[item_id] = expected_source
        return next_balances, next_sources

    def _apply_fixed_batch_inplace(
        self,
        transaction: dict,
        balances: dict | None,
        sources: dict | None,
    ) -> tuple[list[dict], dict | None, dict | None]:
        self._require_clock()
        self._advance_inplace(
            transaction["timestamp"], shop_ids=(_FIXED_SHOP_ID,),
            required_shop_ids=frozenset({_FIXED_SHOP_ID}),
        )
        state = self._shop_and_goods(_FIXED_SHOP_ID, required=True)
        _shop, goods = state
        rewards = []
        for item in transaction["items"]:
            goods_id, quantity = item["id"], item["num"]
            row = goods.get(goods_id)
            if row is None:
                _fail("goods-state-missing")
            rule = FIXED_SHOP_RULES[goods_id]
            count = row["buy_times"]
            if count > _UINT32_MAX - quantity:
                _fail("buy-times-overflow")
            reward_total = rule["reward_num"] * quantity
            if reward_total > _UINT32_MAX:
                _fail("reward-overflow")
            rewards.append({"id": rule["reward_id"], "num": reward_total})
            row["buy_times"] = count + quantity
        next_balances, next_sources = balances, sources
        if balances is not None:
            next_balances, next_sources = self._fixed_inventory_candidates(
                transaction["items"], balances, sources,
            )
        return rewards, next_balances, next_sources

    def _apply_inplace(
        self,
        transaction: dict,
        balances: dict | None,
        sources: dict | None,
    ) -> tuple[list[dict], dict | None, dict | None]:
        transaction = _validate_transaction(transaction)
        if transaction["kind"] == "fixed_shop_purchase":
            return self._apply_fixed_batch_inplace(transaction, balances, sources)
        selected = _rule_for_kind(transaction["kind"], transaction["target_id"])
        if selected is None:
            _fail("transaction-unsupported")
        shop_id, rule = selected
        self._require_clock()
        self._advance_inplace(
            transaction["timestamp"], shop_ids=(shop_id,),
            required_shop_ids=frozenset({shop_id}),
        )
        state = self._shop_and_goods(shop_id, required=True)
        shop, goods = state
        target_id = transaction["target_id"]
        row = goods[target_id]
        count, quantity = row["buy_times"], transaction["items"][0]["num"]
        if rule["limit_num"] != -1 and count > rule["limit_num"] - quantity:
            _fail("purchase-limit")
        if count > _UINT32_MAX - quantity:
            _fail("buy-times-overflow")
        if shop_id == _SHOP_ID:
            level = self._current_exploration_level(balances, sources)
            if level < rule["level_limit"]:
                _fail("exploration-level-required")
        reward_total = rule["reward_num"] * quantity
        if reward_total > _UINT32_MAX:
            _fail("reward-overflow")
        rewards = [{"id": rule["reward_id"], "num": reward_total}]
        next_balances, next_sources = balances, sources
        if balances is not None:
            next_balances, next_sources = self._inventory_candidates(
                rule, quantity, rewards, balances, sources,
            )
        row["buy_times"] = count + quantity
        return rewards, next_balances, next_sources

    def apply(
        self,
        transaction: dict,
        balances: dict | None = None,
        sources: dict | None = None,
    ) -> list[dict]:
        """Apply one validated intent; any metadata or inventory failure is atomic."""
        if (balances is None) != (sources is None):
            _fail("inventory-invalid")
        trial = deepcopy(self)
        next_balances = None if balances is None else dict(balances)
        next_sources = None if sources is None else dict(sources)
        rewards, next_balances, next_sources = trial._apply_inplace(
            transaction, next_balances, next_sources,
        )
        self._shop_provider = trial._shop_provider
        self._anchor = trial._anchor
        self._last_timestamp = trial._last_timestamp
        if balances is not None:
            balances.clear()
            balances.update(next_balances)
            sources.clear()
            sources.update(next_sources)
        return deepcopy(rewards)

    def render_into(self, values: dict) -> dict:
        """Mutate the provided values map with this projector's cloned provider."""
        if type(values) is not dict:
            _fail("provider-values-invalid")
        if self._shop_provider is not None:
            current = values.get(20009)
            replacement = deepcopy(self._shop_provider)
            if type(current) is dict:
                current.clear()
                current.update(replacement)
            else:
                values[20009] = replacement
        return values


def render_shop_overlay(values: dict, settings: dict, now: int) -> dict:
    """Replay shop intents and mutate `values[20009]` without touching its seed."""
    if type(values) is not dict or type(settings) is not dict:
        _fail("overlay-input-invalid")
    if not _uint(now, minimum=1):
        _fail("time-invalid")
    ledger = settings.get("role_transactions", [])
    if type(ledger) is not list:
        if type(ledger).__module__ != "v5_server.business.h09_history":
            _fail("transaction-ledger-invalid")
        from v5_server.business.h09_history import HistoryView
        from v5_server.business.h09_runtime_state import lookup_runtime
        if not isinstance(ledger, HistoryView):
            _fail("transaction-ledger-invalid")
        runtime = lookup_runtime(ledger)
        if runtime is None or runtime.role_state.get("prior_time", 0) > now:
            _fail("transaction-time-invalid")
        pending = list(ledger.iter_pending())
        projector = deepcopy(runtime.role_state.get("shop_projector"))
        if projector is None:
            if not any(type(row) is dict and row.get("kind") in TRANSACTION_KINDS for row in pending):
                if (type(values.get(20009)) is not dict or type(values.get(10503)) is not dict
                        or not _uint(values[10503].get("timestamp"), minimum=1)
                        or not any(_shop_items(values.get(20009), required=False, shop_id=shop_id) is not None
                                   for shop_id in (_SHOP_ID, _GENERAL_SHOP_ID, _FIXED_SHOP_ID))):
                    return values
            projector = ShopProjector(values)
        else:
            # Keep unrelated shops and current provider fields from the caller;
            # this domain only owns the supported goods counters and deadlines.
            previous = projector._shop_provider
            current = deepcopy(values.get(20009)) if type(values.get(20009)) is dict else None
            for shop_id in (_SHOP_ID, _GENERAL_SHOP_ID, _FIXED_SHOP_ID):
                old_state = _shop_items(previous, required=False, shop_id=shop_id)
                new_state = _shop_items(current, required=False, shop_id=shop_id)
                if old_state is None or new_state is None:
                    continue
                old_goods, new_goods = old_state[1], new_state[1]
                for goods_id in old_goods.keys() & new_goods.keys():
                    for field in ("buy_times", "next_refresh_timestamp"):
                        new_goods[goods_id][field] = deepcopy(old_goods[goods_id][field])
            projector._shop_provider = current
            currency = values.get(15009)
            material = values.get(17009)
            projector._currency_provider = deepcopy(currency) if type(currency) is dict else None
            projector._has_currency_provider = type(currency) is dict and type(currency.get("currency_list")) is list
            projector._has_material_provider = type(material) is dict and type(material.get("material_list")) is list
        prior = runtime.role_state.get("prior_time", 0)
        for transaction in pending:
            timestamp = transaction.get("timestamp") if type(transaction) is dict else None
            if not _uint(timestamp, minimum=1, maximum=min(now, _UINT32_MAX)) or timestamp < prior:
                _fail("transaction-time-invalid")
            prior = timestamp
            if transaction.get("kind") in TRANSACTION_KINDS:
                projector.apply(transaction)
        projector.advance(now)
        return projector.render_into(values)
    if type(ledger) is not list or len(ledger) > 1024:
        _fail("transaction-ledger-invalid")
    shop_transactions = []
    previous_timestamp = 0
    for transaction in ledger:
        if type(transaction) is not dict:
            _fail("transaction-ledger-invalid")
        timestamp = transaction.get("timestamp")
        if (not _uint(timestamp, minimum=1, maximum=min(now, _UINT32_MAX))
                or timestamp < previous_timestamp):
            _fail("transaction-time-invalid")
        previous_timestamp = timestamp
        if transaction.get("kind") in TRANSACTION_KINDS:
            shop_transactions.append(transaction)

    if not shop_transactions and (type(values.get(20009)) is not dict
                                  or type(values.get(10503)) is not dict
                                  or not _uint(values[10503].get("timestamp"), minimum=1)):
        return values
    if not shop_transactions and not any(
        _shop_items(values.get(20009), required=False, shop_id=shop_id) is not None
        for shop_id in (_SHOP_ID, _GENERAL_SHOP_ID, _FIXED_SHOP_ID)
    ):
        return values

    projector = ShopProjector(values)
    for transaction in shop_transactions:
        projector.apply(transaction)
    projector.advance(now)
    return projector.render_into(values)


def _request_u32(value: object) -> bool:
    return _uint(value)


def _safe_request_u32(value: object) -> int | None:
    return value if _request_u32(value) else None


def _shop_request_summary(shop_id: object, buy_source: object, rows: object) -> _ShopRequestSummary:
    safe_shop_id = _safe_request_u32(shop_id)
    safe_buy_source = _safe_request_u32(buy_source)
    if type(rows) is not list:
        return _ShopRequestSummary(safe_shop_id, safe_buy_source, (), None)
    row_count = min(len(rows), _MAX_LOGGED_ROW_COUNT)
    safe_rows = ()
    if len(rows) <= _MAX_BATCH_SIZE:
        safe_rows = tuple(
            (
                _safe_request_u32(row.get("buy_id")) if type(row) is dict else None,
                _safe_request_u32(row.get("buy_num")) if type(row) is dict else None,
                _safe_request_u32(row.get("buy_type")) if type(row) is dict else None,
            )
            for row in rows
        )
    return _ShopRequestSummary(safe_shop_id, safe_buy_source, safe_rows, row_count)


def _shop_diagnostic_event(record: SessionEvent, summary: _ShopRequestSummary,
                           reason: str) -> ShopDiagnosticEvent:
    safe_reason = reason if reason in _SAFE_SHOP_DIAGNOSTIC_REASONS else "projection-rejected"
    return ShopDiagnosticEvent(
        phase=record.phase,
        command=record.command,
        code=record.code,
        shop_id=summary.shop_id,
        buy_source=summary.buy_source,
        buy_rows=summary.buy_rows,
        row_count=summary.row_count,
        reason=safe_reason,
    )


def _attach_shop_diagnostic_to_rejection(connection, frame, summary: _ShopRequestSummary,
                                         reason: str, code: str) -> None:
    """Replace the just-recorded fixed rejection with its safe shop subtype."""
    try:
        events = connection._events
        if type(events) is not list or not events:
            return
        record = events[-1]
        if (type(record) is SessionEvent and record.command == frame.command
                and record.code == code):
            events[-1] = _shop_diagnostic_event(record, summary, reason)
    except Exception:
        # Diagnostics must never change the established rejection behavior.
        pass


def _reject_malformed_shop_request(connection, frame, code: str,
                                   summary: _ShopRequestSummary) -> None:
    try:
        connection._reject(frame.command, code)
    except SessionError:
        _attach_shop_diagnostic_to_rejection(
            connection, frame, summary, "invalid-rows", code,
        )
        raise


def _parse_shop_request(connection, frame):
    try:
        request = connection._decode_owned_rpc(
            frame, "p20_pb.cs_20012", "station-shop-payload-invalid",
            {"buy_goods_list", "shop_id", "buy_source"},
        )
    except SessionError:
        empty_summary = _ShopRequestSummary(None, None, (), None)
        _attach_shop_diagnostic_to_rejection(
            connection, frame, empty_summary, "invalid-rows", "station-shop-payload-invalid",
        )
        raise
    shop_id, buy_source, rows = request["shop_id"], request["buy_source"], request["buy_goods_list"]
    summary = _shop_request_summary(shop_id, buy_source, rows)
    safe_shop_id, safe_buy_source = summary.shop_id, summary.buy_source
    if (safe_shop_id is None or safe_buy_source is None
            or type(rows) is not list or not 1 <= len(rows) <= _MAX_BATCH_SIZE):
        return safe_shop_id, safe_buy_source, [], summary, None
    parsed = []
    seen = set()
    for row in rows:
        if type(row) is not dict or set(row) != {"buy_id", "buy_num", "cost_items", "buy_type"}:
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
            "goods_id": goods_id,
            "quantity": quantity,
            "cost_items": deepcopy(cost_items),
            "buy_type": buy_type,
        })
    return safe_shop_id, safe_buy_source, parsed, summary, None


def _cost_matches(items: object, rule: dict, quantity: int) -> bool:
    if type(items) is not list or len(items) != 1 or type(items[0]) is not dict:
        return False
    row = items[0]
    if set(row) not in ({"id", "num"}, {"id", "num", "time_valid"}):
        return False
    if (not _request_u32(row.get("id")) or not _request_u32(row.get("num"))
            or row["id"] != rule["cost_id"]
            or row["num"] != rule["cost_num"] * quantity):
        return False
    return "time_valid" not in row or (type(row["time_valid"]) is int and row["time_valid"] == 0)


def _shop_rpc_frames(
    connection,
    frame,
    response_values: dict,
    *,
    before: list[tuple[int, str, dict]] | None = None,
    transactions: list[dict] | None = None,
    revision: int | None = None,
    summary: _ShopRequestSummary | None = None,
    reason: str | None = None,
    event_code: str,
) -> tuple:
    """Prepare the complete push/reply batch before atomically saving intents."""
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError
    from v5_server.network.codec import CodecError

    ordered = [(*entry, 0) for entry in (before or [])]
    ordered.append((20013, "p20_pb.sc_20013", response_values, frame.index))
    server_index = connection._next_server_index
    if server_index + len(ordered) - 1 > server_window_end(connection._last_ack):
        connection._reject(frame.command, "server-index-exhausted")
    try:
        prepared = []
        for offset, (command, message, values, request_index) in enumerate(ordered):
            body = connection._plan._codec.encode(message, values)
            prepared.append(connection._server_frame(
                command, body, server_index + offset, index=request_index,
            ))
    except CodecError:
        connection._reject(frame.command, "station-shop-response-invalid")
    if transactions is not None:
        try:
            if len(transactions) == 1:
                connection._plan._save_setting(
                    "role_transaction", transactions[0], revision,
                )
            else:
                connection._plan._save_setting(
                    "role_transactions", transactions, revision,
                )
        except (InitializationError, SettingsStoreError):
            return _shop_rpc_frames(
                connection, frame, {"result": 2}, summary=summary,
                reason="commit-rejected", event_code="station_shop_rejected",
            )
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    connection._highest_server_index = server_index + len(prepared) - 1
    connection._next_server_index = server_index + len(prepared)
    record = SessionEvent("initialization", frame.command, event_code)
    if summary is not None and reason is not None:
        try:
            record = _shop_diagnostic_event(record, summary, reason)
        except Exception:
            # An optional diagnostic must never suppress a prepared business reply.
            pass
    connection._events.append(record)
    return tuple(prepared)


def _failure(connection, frame, summary: _ShopRequestSummary, reason: str):
    return _shop_rpc_frames(
        connection, frame, {"result": 2}, summary=summary, reason=reason,
        event_code="station_shop_rejected",
    )


def _projection_rejection_reason(error: Exception) -> str:
    if type(error) is ValueError and len(error.args) == 1 and type(error.args[0]) is str:
        return _SAFE_PROJECTION_REASON_BY_CODE.get(error.args[0], "projection-rejected")
    return "projection-rejected"


def _seed_values(plan) -> dict:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        _fail("seed-provider-missing")
    values = {}
    for record in records:
        if (type(record) is dict and type(record.get("command")) is int
                and type(record.get("values")) is dict):
            values[record["command"]] = deepcopy(record["values"])
    from v5_server.business.h07_gear_rpc import with_chapter_progress
    return with_chapter_progress(values, records)


def _aggregate(items: list[dict]) -> list[dict]:
    totals = {}
    for item in items:
        totals[item["id"]] = totals.get(item["id"], 0) + item["num"]
    if any(not 0 <= count <= _UINT32_MAX for count in totals.values()):
        _fail("aggregate-overflow")
    return [{"id": item_id, "num": totals[item_id]} for item_id in sorted(totals)]


def _shop_inventory_notifications(
    kind, changed, balances, sources, seed_values,
):
    from v5_server.business.h07_role_transactions import inventory_notification
    if kind not in {"general_shop_purchase", "fixed_shop_purchase"}:
        return [inventory_notification(changed, balances, sources, seed_values)] if changed else []
    notifications = []
    for item_id in sorted(changed):
        notifications.append((
            17023, "p17_pb.sc_17023",
            {"normal_items": [{"id": item_id, "num": balances[item_id]}]},
        ))
    return notifications


def handle_shop_rpc(connection, frame):
    """Handle bounded shop-99 and fixed Shop10/Shop11 purchases (20012)."""
    if frame.command != 20012:
        return None
    if not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    try:
        shop_id, buy_source, rows, summary, parse_reason = _parse_shop_request(connection, frame)
    except LookupError:
        return None
    if parse_reason is not None:
        return _failure(connection, frame, summary, parse_reason)
    if shop_id not in (_SHOP_ID, _GENERAL_SHOP_ID, _FIXED_SHOP_ID):
        return _failure(connection, frame, summary, "unsupported-shop")
    if buy_source != 0:
        return _failure(connection, frame, summary, "unsupported-source")
    if not rows:
        return _failure(connection, frame, summary, "invalid-rows")
    if getattr(connection._plan, "_settings_store", None) is None:
        return _failure(connection, frame, summary, "store-unavailable")

    transactions = []
    cost_items = []
    now = connection._plan._now()
    if shop_id == _SHOP_ID:
        rules = SHOP_RULES
        kind = "station_shop_purchase"
    elif shop_id == _GENERAL_SHOP_ID:
        rules = GENERAL_SHOP_RULES
        kind = "general_shop_purchase"
    else:
        rules = FIXED_SHOP_RULES
        kind = "fixed_shop_purchase"
    fixed_items = []
    for row in rows:
        rule = rules.get(row["goods_id"])
        quantity = row["quantity"]
        if rule is None:
            return _failure(connection, frame, summary, "unknown-sku")
        if row["buy_type"] != 0:
            return _failure(connection, frame, summary, "unsupported-buy-type")
        if not 1 <= quantity <= _MAX_BUY_NUM:
            return _failure(connection, frame, summary, "invalid-quantity")
        if not _cost_matches(row["cost_items"], rule, quantity):
            return _failure(connection, frame, summary, "cost-mismatch")
        if shop_id == _FIXED_SHOP_ID:
            fixed_items.append({"id": row["goods_id"], "num": quantity})
        else:
            transactions.append({
                "kind": kind,
                "target_id": row["goods_id"],
                "items": [{"id": rule["reward_id"], "num": quantity}],
                "timestamp": now,
            })
        cost_items.append({
            "id": rule["cost_id"], "num": rule["cost_num"] * quantity,
        })
    if shop_id == _FIXED_SHOP_ID:
        transactions.append({
            "kind": kind,
            "target_id": _FIXED_SHOP_ID,
            "items": sorted(fixed_items, key=lambda item: item["id"]),
            "timestamp": now,
        })

    plan = connection._plan
    try:
        settings = plan._settings_store.snapshot()
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, before_balances, before_sources, _before_rewards = plan._role_projection(
            now, settings, base_balances, base_sources,
        )
        candidate = deepcopy(settings)
        candidate["role_transactions"].extend(transactions)
        _own, after_balances, after_sources, row_rewards = plan._role_projection(
            now, candidate, base_balances, base_sources,
        )
        if len(row_rewards) != len(candidate["role_transactions"]):
            return _failure(connection, frame, summary, "projection-rejected")
        projected_rewards = [
            reward for row in row_rewards[-len(transactions):] for reward in row
        ]

        seed_values = _seed_values(plan)
        changed = sorted(
            item_id for item_id in set(before_balances) | set(after_balances)
            if before_balances.get(item_id, 0) != after_balances.get(item_id, 0)
        )
        notifications = []
        if changed:
            notifications.extend(_shop_inventory_notifications(
                kind, changed, after_balances, after_sources, seed_values,
            ))
        from v5_server.business.h07_gear_rpc import (
            ReplayCheckpoint, _seed_values as task_seed_values,
        )
        task_values = task_seed_values(plan)
        task_checkpoint = getattr(plan, "_task_replay_checkpoint", None)
        if task_checkpoint is None:
            task_checkpoint = ReplayCheckpoint()
            plan._task_replay_checkpoint = task_checkpoint
        from v5_server.business.h07_task_rewards import task_progress_notifications
        progress_notification = task_progress_notifications(
            task_values, settings, candidate, now,
            checkpoint=task_checkpoint,
        )
        if progress_notification is not None:
            notifications.append(progress_notification)
        return _shop_rpc_frames(
            connection,
            frame,
            {"result": 0, "give_items": _aggregate(projected_rewards),
             "cost_items": _aggregate(cost_items)},
            before=notifications,
            transactions=transactions,
            revision=settings["revision"],
            summary=summary,
            reason="updated",
            event_code="station_shop_updated",
        )
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (ValueError, InitializationError, SettingsStoreError)):
            reason = (
                "store-unavailable" if isinstance(error, SettingsStoreError)
                else _projection_rejection_reason(error)
            )
            return _failure(connection, frame, summary, reason)
        raise
