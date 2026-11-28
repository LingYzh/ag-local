"""Project bounded local currency, stamina and weekly-station actions.

The module owns only resource metadata and the rules pinned below.  Callers
provide balances from the immutable 15009/17009 providers; no game code or QA
assets are imported at runtime.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from v5_server.network.framing import server_window_end


_UINT32_MAX = 0xFFFFFFFF
_LOCAL_ZONE = timezone(timedelta(hours=8))
_DAILY_REFRESH_HOUR = 5
_MAX_STAMINA = 999

SOURCE_SHA256 = {
    "GameCurrencyBuySetting.lua": "da6e24dc045f34a508dc35daadc11f077c7eca8b2a517d704dbb3b0f7764d24b",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "ItemCfg.lua": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "CommonAction.lua": "f96a0255507825cbed11e07102b33473241b87ccb03052ac3bbdd4cf90e3b655",
    "CurrencyAction.lua": "9a9ba02dde2a52f750b04e36b7587fe51980355c9e2361fe1c7c67ca80edf9fe",
    "DailyFatigueData.lua": "f1f9bdbcde5b19c5898f1f5dd4f6c9af697a1026638ad388d5cb7dc614d15c06",
    "ItemAction.lua": "7118f99de45e513b7e8039511b13320508697fa48d39d33caa340e961ce815d5",
    "TimeTools.lua": "36f7b30c8547facc8dc4e59c9e59c3291a8e24a68739f971e73fbb121fc930f8",
}
TRACE_SHA256 = {
    "CommonAction.lua": "c5a8e181bcc81f4d832bf8de983399df9c29319dd4475656415ec77d116f67f2",
    "CurrencyAction.lua": "a3ff28dfd0a01aa1e70331145078be3c3b09b966df0a3d0c075fb9a5ab60ffd7",
    "DailyFatigueData.lua": "baec603f60597266636bff316218d77bf251e81910daf8bf21d6069c4a2b408d",
    "ItemAction.lua": "0219d739a6e29c33b20c129c1b5166010aa274522bf93b8bb3fd52dd73e1ba07",
    "TimeTools.lua": "b925ece4a9c33079f655cb17a4a48d7a2adc05712c22fc7110b32586fe6dc74a",
}

# Mechanically filtered from the 321 ItemCfg table: type=4, use=1, and
# param=[[4, amount]].  Items with a different nested effect are excluded.
POTION_RULES = {
    20001: 30,
    20002: 60,
    20003: 120,
    20004: 30,
    20005: 60,
    20006: 120,
    20007: 120,
    20008: 60,
    20009: 120,
    20010: 120,
    20011: 120,
    20012: 120,
    20022: 120,
    20023: 120,
    20024: 120,
    20025: 120,
    20026: 120,
    20027: 120,
    20028: 120,
}

# The current client table gives both daily bonuses as item 4 x 30.  A claim is
# available strictly after its configured local deadline, with the prior
# refresh day's unclaimed window preserved from 00:00 until the 05:00 reset.
DAILY_DESSERT_RULES = {
    11: {"id": 4, "num": 30},
    18: {"id": 4, "num": 30},
}
DAILY_DESSERT_OPEN_HOURS = {11: 11, 18: 18}

# These are the first ten rows selected by the current client's 10-purchase
# limit.  Rows beyond the limit are deliberately not extrapolated.
STAMINA_PURCHASE_RULES = (
    {"cost": 25, "reward": 60},
    {"cost": 25, "reward": 60},
    {"cost": 50, "reward": 60},
    {"cost": 50, "reward": 60},
    {"cost": 50, "reward": 60},
    {"cost": 100, "reward": 60},
    {"cost": 100, "reward": 60},
    {"cost": 100, "reward": 60},
    {"cost": 100, "reward": 60},
    {"cost": 200, "reward": 60},
)
STAMINA_PURCHASE_LIMIT = 10

# Current GameCurrencyBuySetting rows 1..10, selected by purchases + 1.
# cs_15012.id=2 selects gold; it is not the pricing-row index.
GOLD_PURCHASE_RULES = tuple(
    {"cost": cost, "reward": 10000} for cost in (10, 20, 30, 40, 50, 50, 50, 50, 50, 100)
)
GOLD_PURCHASE_LIMIT = 10

TRANSACTION_KINDS = frozenset({
    "stamina_purchase",
    "gold_purchase",
    "stamina_dessert",
    "stamina_item",
    "station_weekly_open",
})

_TARGETS = {
    "stamina_purchase": {1},
    "gold_purchase": {2},
    "stamina_dessert": {11, 18},
    "stamina_item": set(POTION_RULES),
    "station_weekly_open": {1},
}

_RESOURCE_STATE_COMMANDS = (10503, 12045, 15007, 12089, 67001, 15009, 17009)
_OVERLAY_COMMANDS = (12045, 15007, 12089, 67001)
_INVENTORY_PROVIDER = {1: 15009, 2: 15009, 4: 15009}


def _rules_document() -> dict:
    return {
        "source_sha256": SOURCE_SHA256,
        "trace_sha256": TRACE_SHA256,
        "potion_rules": POTION_RULES,
        "daily_dessert_rules": DAILY_DESSERT_RULES,
        "daily_dessert_open_hours": DAILY_DESSERT_OPEN_HOURS,
        "stamina_purchase_rules": STAMINA_PURCHASE_RULES,
        "stamina_purchase_limit": STAMINA_PURCHASE_LIMIT,
        "gold_purchase_rules": GOLD_PURCHASE_RULES,
        "gold_purchase_limit": GOLD_PURCHASE_LIMIT,
        "gold_purchase_daily_counter": "15007.left_time_coin; daily-reset-utc8-05:00",
        "gold_purchase_contract": "15012 id=2; 17023 and complete15007 before result/reward_list15013",
        "stamina_cap": _MAX_STAMINA,
        "daily_refresh_hour_utc8": _DAILY_REFRESH_HOUR,
        "weekly_refresh": "monday-05:00-utc8",
        "purchase_daily_counter": "15007.left_time_fatigue; daily-reset-utc8-05:00",
    }


RULES_SHA256 = sha256(json.dumps(
    _rules_document(), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str):
    raise ValueError(code)


def allowed_resource_targets() -> dict[str, set[int]]:
    """Return the exact target ids stored in resource role transactions."""
    return {kind: set(targets) for kind, targets in _TARGETS.items()}


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _period_keys(timestamp: int) -> tuple[int, int]:
    """Return daily 05:00 and weekly Monday 05:00 UTC+8 boundary epochs."""
    if not _uint(timestamp, minimum=1):
        _fail("resource-time-invalid")
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    daily = local.replace(hour=_DAILY_REFRESH_HOUR, minute=0, second=0, microsecond=0)
    if local < daily:
        daily -= timedelta(days=1)
    weekly = daily - timedelta(days=daily.weekday())
    return int(daily.timestamp()), int(weekly.timestamp())


def daily_dessert_is_eligible(
    timestamp: int,
    dessert_type: int,
    *,
    open_hours: dict[int, int] | None = None,
) -> bool:
    """Check current-client UTC+8 dessert deadlines and the pre-reset carryover."""
    rules = DAILY_DESSERT_OPEN_HOURS if open_hours is None else open_hours
    hour = rules.get(dessert_type) if type(rules) is dict else None
    if type(hour) is not int or not 0 <= hour <= 23 or dessert_type not in DAILY_DESSERT_RULES:
        return False
    if not _uint(timestamp, minimum=1):
        return False
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    if local.hour < _DAILY_REFRESH_HOUR:
        return True
    deadline = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    return timestamp > int(deadline.timestamp())


def _purchase_daily_count(values: dict) -> int:
    """Read today's stamina purchases from CurrencyData.CurrencyBuyTimes."""
    record = values.get(15007) if type(values) is dict else None
    count = record.get("left_time_fatigue") if type(record) is dict else None
    if not _uint(count, maximum=STAMINA_PURCHASE_LIMIT):
        _fail("resource-purchase-state-invalid")
    return count


def _set_purchase_daily_count(values: dict, count: int) -> None:
    """Store today's stamina purchase count in its source provider field."""
    if not _uint(count, maximum=STAMINA_PURCHASE_LIMIT):
        _fail("resource-purchase-state-invalid")
    record = values.get(15007) if type(values) is dict else None
    if type(record) is not dict or "left_time_fatigue" not in record:
        _fail("resource-purchase-state-invalid")
    record["left_time_fatigue"] = count


def _gold_daily_count(values: dict) -> int:
    record = values.get(15007) if type(values) is dict else None
    count = record.get("left_time_coin") if type(record) is dict else None
    if not _uint(count, maximum=GOLD_PURCHASE_LIMIT):
        _fail("resource-gold-purchase-state-invalid")
    return count


def _validate_transaction(transaction: object) -> dict:
    if type(transaction) is not dict or set(transaction) != {
        "kind", "target_id", "items", "timestamp",
    }:
        _fail("resource-transaction-invalid")
    kind = transaction["kind"]
    target_id = transaction["target_id"]
    items = transaction["items"]
    timestamp = transaction["timestamp"]
    if type(kind) is not str or kind not in TRANSACTION_KINDS:
        _fail("resource-kind-invalid")
    if not _uint(target_id, minimum=1) or target_id not in _TARGETS[kind]:
        _fail("resource-target-invalid")
    if not _uint(timestamp, minimum=1):
        _fail("resource-time-invalid")
    if type(items) is not list:
        _fail("resource-items-invalid")
    if kind == "stamina_item":
        if (len(items) != 1 or type(items[0]) is not dict or
                set(items[0]) != {"id", "num"} or
                items[0]["id"] != target_id or
                not _uint(items[0]["num"], minimum=1, maximum=999)):
            _fail("resource-item-shape-invalid")
    elif items:
        _fail("resource-items-invalid")
    return {
        "kind": kind,
        "target_id": target_id,
        "items": deepcopy(items),
        "timestamp": timestamp,
    }


class ResourceProjector:
    """Replay stamina actions against cloned provider metadata and balances."""

    def __init__(self, values: dict):
        if type(values) is not dict:
            _fail("resource-provider-values-invalid")
        self._records = {
            command: deepcopy(values[command])
            for command in _RESOURCE_STATE_COMMANDS
            if type(values.get(command)) is dict
        }
        clock = self._records.get(10503)
        anchor = clock.get("timestamp") if type(clock) is dict else None
        if anchor is not None and not _uint(anchor, minimum=1):
            _fail("resource-clock-provider-invalid")
        self._anchor = anchor
        self._last_timestamp = anchor or 0
        if anchor is None:
            self._daily_key = None
            self._weekly_key = None
        else:
            self._daily_key, self._weekly_key = _period_keys(anchor)

    def values(self) -> dict:
        return deepcopy(self._records)

    def _require_state(self, command: int, field: str | None = None) -> dict:
        record = self._records.get(command)
        if type(record) is not dict or (field is not None and field not in record):
            _fail("resource-provider-missing")
        return record

    def _dessert_rows(self, *, require_both: bool = True) -> dict[int, dict]:
        record = self._require_state(12045, "daily_fatigue_dessert_list")
        rows = record["daily_fatigue_dessert_list"]
        if type(rows) is not list:
            _fail("resource-dessert-state-invalid")
        by_type = {}
        for row in rows:
            if type(row) is not dict or set(row) != {"type", "is_got"}:
                _fail("resource-dessert-state-invalid")
            dessert_type = row["type"]
            if (type(dessert_type) is not int or dessert_type not in DAILY_DESSERT_RULES or
                    type(row["is_got"]) is not bool or dessert_type in by_type):
                _fail("resource-dessert-state-invalid")
            by_type[dessert_type] = row
        if require_both and set(by_type) != set(DAILY_DESSERT_RULES):
            _fail("resource-dessert-state-missing")
        return by_type

    def _reset_daily(self) -> None:
        if 12045 in self._records:
            for row in self._dessert_rows(require_both=False).values():
                row["is_got"] = False
        purchase_state = self._records.get(15007)
        if type(purchase_state) is dict and "left_time_fatigue" in purchase_state:
            _purchase_daily_count(self._records)
            _set_purchase_daily_count(self._records, 0)
        if type(purchase_state) is dict and "left_time_coin" in purchase_state:
            if not _uint(purchase_state["left_time_coin"]):
                _fail("resource-gold-purchase-state-invalid")
            purchase_state["left_time_coin"] = 0

    def _advance_inplace(self, timestamp: int) -> None:
        if not _uint(timestamp, minimum=1):
            _fail("resource-time-invalid")
        if self._last_timestamp and timestamp < self._last_timestamp:
            _fail("resource-time-regressed")
        if self._anchor is None:
            self._last_timestamp = timestamp
            return
        daily, weekly = _period_keys(timestamp)
        if self._daily_key != daily:
            self._reset_daily()
            self._daily_key = daily
        if self._weekly_key != weekly:
            state = self._records.get(67001)
            if type(state) is dict and "weekly_scene_open" in state:
                if not _uint(state["weekly_scene_open"], maximum=1):
                    _fail("resource-station-state-invalid")
                state["weekly_scene_open"] = 0
            self._weekly_key = weekly
        self._last_timestamp = timestamp

    def advance(self, timestamp: int) -> None:
        """Advance only daily/weekly flags; natural stamina recovery is external."""
        trial = deepcopy(self)
        trial._advance_inplace(timestamp)
        self._records = trial._records
        self._anchor = trial._anchor
        self._last_timestamp = trial._last_timestamp
        self._daily_key = trial._daily_key
        self._weekly_key = trial._weekly_key

    def _inventory_candidates(
        self,
        kind: str,
        target_id: int,
        items: list,
        rewards: list[dict],
        balances: dict,
        sources: dict,
        *,
        purchase_cost: int | None = None,
    ) -> tuple[dict, dict]:
        if type(balances) is not dict or type(sources) is not dict:
            _fail("resource-inventory-invalid")
        if kind in {"stamina_purchase", "gold_purchase"}:
            required = {15009}
            if not _uint(purchase_cost, minimum=1):
                _fail("resource-purchase-state-invalid")
            deltas = ({1: -purchase_cost, 4: 60} if kind == "stamina_purchase" else
                      {1: -purchase_cost, 2: 10000})
        elif kind == "stamina_dessert":
            required = {15009}
            reward = DAILY_DESSERT_RULES[target_id]
            deltas = {reward["id"]: reward["num"]}
        elif kind == "stamina_item":
            required = {15009, 17009}
            item_count = items[0]["num"]
            deltas = {target_id: -item_count, 4: POTION_RULES[target_id] * item_count}
        else:
            return dict(balances), dict(sources)
        if any(type(self._records.get(command)) is not dict for command in required):
            _fail("resource-inventory-provider-missing")

        next_balances, next_sources = dict(balances), dict(sources)
        expected_sources = dict(_INVENTORY_PROVIDER)
        if kind == "stamina_item":
            expected_sources[target_id] = 17009
        for item_id, delta in deltas.items():
            expected = expected_sources.get(item_id)
            if expected not in required and expected is not None:
                _fail("resource-inventory-provider-missing")
            if item_id in next_balances:
                if next_sources.get(item_id) != expected:
                    _fail("resource-inventory-namespace-conflict")
            elif item_id in next_sources and next_sources[item_id] != expected:
                _fail("resource-inventory-namespace-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("resource-inventory-invalid")
            updated = current + delta
            if updated < 0:
                _fail("resource-inventory-insufficient")
            if item_id == 4 and updated > _MAX_STAMINA:
                _fail("resource-stamina-cap")
            if updated > _UINT32_MAX:
                _fail("resource-inventory-overflow")
            next_balances[item_id] = updated
            next_sources[item_id] = expected
        return next_balances, next_sources

    def _apply_inplace(
        self,
        transaction: dict,
        balances: dict | None,
        sources: dict | None,
    ) -> tuple[list[dict], dict | None, dict | None]:
        transaction = _validate_transaction(transaction)
        kind, target_id, items, timestamp = (
            transaction["kind"], transaction["target_id"],
            transaction["items"], transaction["timestamp"],
        )
        if self._anchor is None:
            _fail("resource-clock-provider-missing")
        self._require_state(10503, "timestamp")
        self._advance_inplace(timestamp)

        rewards: list[dict] = []
        purchase_cost = None
        if kind == "station_weekly_open":
            station = self._require_state(67001, "weekly_scene_open")
            if not _uint(station["weekly_scene_open"], maximum=1):
                _fail("resource-station-state-invalid")
            if station["weekly_scene_open"]:
                return rewards, balances, sources
            station["weekly_scene_open"] = 1
        elif kind == "stamina_dessert":
            rows = self._dessert_rows()
            if rows[target_id]["is_got"]:
                return rewards, balances, sources
            if not daily_dessert_is_eligible(timestamp, target_id):
                _fail("resource-not-available")
            self._require_state(17009)
            reward = DAILY_DESSERT_RULES[target_id]
            rewards = [{"id": reward["id"], "num": reward["num"]}]
            rows[target_id]["is_got"] = True
        elif kind == "gold_purchase":
            self._require_state(15007, "left_time_coin")
            currency_rows = self._require_state(15009, "currency_list")["currency_list"]
            if type(currency_rows) is not list:
                _fail("resource-gold-currency-state-invalid")
            for currency_id in (1, 2):
                matching = [row for row in currency_rows if type(row) is dict
                            and type(row.get("id")) is int and row["id"] == currency_id]
                # Canonical wallet rendering appends absent permanent currency
                # rows from the fixed inventory route. Existing rows must not
                # hide a duplicate or an expiring balance.
                if len(matching) > 1 or (matching and (
                        type(matching[0].get("time_valid", 0)) is not int
                        or matching[0].get("time_valid", 0) != 0)):
                    _fail("resource-gold-currency-state-invalid")
            count = _gold_daily_count(self._records)
            if count >= GOLD_PURCHASE_LIMIT:
                _fail("resource-gold-purchase-limit")
            rule = GOLD_PURCHASE_RULES[count]
            purchase_cost = rule["cost"]
            self._records[15007]["left_time_coin"] = count + 1
            rewards = [{"id": 2, "num": rule["reward"]}]
        elif kind == "stamina_purchase":
            self._require_state(15007, "left_time_fatigue")
            self._require_state(12089, "total_buy_fatigue_times")
            count = _purchase_daily_count(self._records)
            if count >= STAMINA_PURCHASE_LIMIT:
                _fail("resource-purchase-limit")
            if not _uint(self._records[12089]["total_buy_fatigue_times"], maximum=_UINT32_MAX - 1):
                _fail("resource-purchase-state-invalid")
            rule = STAMINA_PURCHASE_RULES[count]
            purchase_cost = rule["cost"]
            _set_purchase_daily_count(self._records, count + 1)
            self._records[12089]["total_buy_fatigue_times"] += 1
            rewards = [{"id": 4, "num": rule["reward"]}]
        elif kind == "stamina_item":
            self._require_state(17009)
            count = items[0]["num"]
            gain = POTION_RULES[target_id] * count
            if gain > _UINT32_MAX:
                _fail("resource-reward-overflow")
            rewards = [{"id": 4, "num": gain}]

        next_balances, next_sources = balances, sources
        if balances is not None:
            next_balances, next_sources = self._inventory_candidates(
                kind, target_id, items, rewards, balances, sources,
                purchase_cost=purchase_cost,
            )
        return rewards, next_balances, next_sources

    def apply(
        self,
        transaction: dict,
        balances: dict | None = None,
        sources: dict | None = None,
    ) -> list[dict]:
        """Apply one intent; copy and validate every inventory change before commit.

        With no balance arguments this replays only metadata and derived rewards.
        If balances are supplied they are updated in place only after all metadata,
        provider, affordability, and cap checks pass.
        """
        if (balances is None) != (sources is None):
            _fail("resource-inventory-invalid")
        trial = deepcopy(self)
        balance_copy = None if balances is None else dict(balances)
        source_copy = None if sources is None else dict(sources)
        rewards, next_balances, next_sources = trial._apply_inplace(
            transaction, balance_copy, source_copy,
        )
        self._records = trial._records
        self._anchor = trial._anchor
        self._last_timestamp = trial._last_timestamp
        self._daily_key = trial._daily_key
        self._weekly_key = trial._weekly_key
        if balances is not None:
            balances.clear()
            balances.update(next_balances)
            sources.clear()
            sources.update(next_sources)
        return deepcopy(rewards)

    def render_into(self, values: dict) -> dict:
        """Return a new values map with cloned resource metadata overlaid."""
        if type(values) is not dict:
            _fail("resource-provider-values-invalid")
        rendered = deepcopy(values)
        for command in _OVERLAY_COMMANDS:
            if command in self._records:
                rendered[command] = deepcopy(self._records[command])
        return rendered


def render_resource_overlay(values: dict, settings: dict, now: int) -> dict:
    """Replay resource intents over copied seed providers without inventory writes."""
    if type(values) is not dict or type(settings) is not dict:
        _fail("resource-overlay-input-invalid")
    if not _uint(now, minimum=1):
        _fail("resource-time-invalid")
    transactions = settings.get("role_transactions", [])
    if type(transactions) is not list:
        if type(transactions).__module__ != "v5_server.business.h09_history":
            _fail("resource-transaction-ledger-invalid")
        from v5_server.business.h09_history import HistoryView
        from v5_server.business.h09_runtime_state import lookup_runtime
        if not isinstance(transactions, HistoryView):
            _fail("resource-transaction-ledger-invalid")
        runtime = lookup_runtime(transactions)
        if runtime is None or runtime.role_state.get("prior_time", 0) > now:
            _fail("resource-transaction-time-invalid")
        pending = list(transactions.iter_pending())
        projector = deepcopy(runtime.role_state.get("resource_projector"))
        if projector is None:
            clock = values.get(10503)
            anchor = clock.get("timestamp") if type(clock) is dict else None
            if not any(type(row) is dict and row.get("kind") in TRANSACTION_KINDS for row in pending) and not _uint(anchor, minimum=1):
                return deepcopy(values)
            projector = ResourceProjector(values)
        else:
            # Other domain projectors own the remainder of these shared
            # providers. Rebase their latest values and retain only the fields
            # that resource actions/reset logic actually change.
            committed = projector._records
            records = {command: deepcopy(values[command]) for command in _RESOURCE_STATE_COMMANDS
                       if type(values.get(command)) is dict}
            for command, fields in ((12045, ("daily_fatigue_dessert_list",)),
                                    (15007, ("left_time_coin", "left_time_fatigue")),
                                    (12089, ("total_buy_fatigue_times",)),
                                    (67001, ("weekly_scene_open",))):
                if command not in records or command not in committed:
                    continue
                for field in fields:
                    if field in committed[command] and field in records[command]:
                        records[command][field] = deepcopy(committed[command][field])
            projector._records = records
        prior = runtime.role_state.get("prior_time", 0)
        for transaction in pending:
            timestamp = transaction.get("timestamp") if type(transaction) is dict else None
            if not _uint(timestamp, minimum=1, maximum=min(now, _UINT32_MAX)) or timestamp < prior:
                _fail("resource-transaction-time-invalid")
            prior = timestamp
            if transaction.get("kind") in TRANSACTION_KINDS:
                projector.apply(transaction)
        projector.advance(now)
        return projector.render_into(values)
    previous_timestamp = 0
    resource_transactions = []
    for transaction in transactions:
        if type(transaction) is not dict:
            _fail("resource-transaction-ledger-invalid")
        timestamp = transaction.get("timestamp")
        if (not _uint(timestamp, minimum=1, maximum=min(now, _UINT32_MAX)) or
                timestamp < previous_timestamp):
            _fail("resource-transaction-time-invalid")
        previous_timestamp = timestamp
        if transaction.get("kind") in TRANSACTION_KINDS:
            resource_transactions.append(transaction)
    clock = values.get(10503)
    anchor = clock.get("timestamp") if type(clock) is dict else None
    if not resource_transactions and not _uint(anchor, minimum=1):
        return deepcopy(values)
    projector = ResourceProjector(values)
    for transaction in resource_transactions:
        projector.apply(transaction)
    projector.advance(now)
    return projector.render_into(values)


def _seed_values(plan) -> dict:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        _fail("resource-seed-provider-missing")
    # Generated V13 seeds predate the two purchase counters. The login plan
    # supplies them as effective wire providers while retaining the seed digest.
    effective = getattr(plan, "_provider_records", ())
    counter_defaults = {row["command"]: row["values"] for row in effective
                        if row["command"] in (15007, 12089)}
    values = {}
    for record in records:
        if (type(record) is dict and type(record.get("command")) is int and
                type(record.get("values")) is dict):
            values[record["command"]] = deepcopy(record["values"])
    for command, provider in counter_defaults.items():
        if command not in values:
            values[command] = deepcopy(provider)
    from v5_server.business.h07_gear_rpc import with_chapter_progress
    return with_chapter_progress(values, records)


def _resource_rpc_frames(
    connection,
    frame,
    response_command: int,
    response_message: str,
    response_values: dict,
    *,
    before: list[tuple[int, str, dict]] | None = None,
    after: list[tuple[int, str, dict]] | None = None,
    setting: tuple[str, tuple] | None = None,
    event_code: str,
) -> tuple:
    """Encode an ordered response/push batch before committing its ledger row."""
    from v5_server.business.h06_session import SessionEvent
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.network.codec import CodecError

    plan = connection._plan
    ordered = [(*entry, 0) for entry in (before or [])]
    ordered.append((response_command, response_message, response_values, frame.index))
    ordered.extend((*entry, 0) for entry in (after or []))
    server_index = connection._next_server_index
    if server_index + len(ordered) - 1 > server_window_end(connection._last_ack):
        connection._reject(frame.command, "server-index-exhausted")
    try:
        prepared = []
        for offset, entry in enumerate(ordered):
            command, message, values, request_index = entry
            body = plan._codec.encode(message, values)
            prepared.append(connection._server_frame(
                command, body, server_index + offset, index=request_index,
            ))
    except CodecError:
        connection._reject(frame.command, "resource-response-invalid")
    if setting is not None:
        kind, values = setting
        try:
            plan._save_setting(kind, *values)
        except InitializationError:
            return _resource_rpc_frames(
                connection, frame, response_command, response_message,
                {"result": 2}, event_code="local_resource_rejected",
            )
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    connection._highest_server_index = server_index + len(prepared) - 1
    connection._next_server_index = server_index + len(prepared)
    connection._events.append(SessionEvent("initialization", frame.command, event_code))
    return tuple(prepared)


def _resource_failure(connection, frame, response_command: int, response_message: str) -> tuple:
    return _resource_rpc_frames(
        connection, frame, response_command, response_message,
        {"result": 2}, event_code="local_resource_rejected",
    )


def _already_applied(values: dict, kind: str, target_id: int) -> bool:
    if kind == "station_weekly_open":
        state = values.get(67001)
        if type(state) is not dict or type(state.get("weekly_scene_open")) is not int:
            _fail("resource-provider-missing")
        if state["weekly_scene_open"] not in (0, 1):
            _fail("resource-station-state-invalid")
        return state["weekly_scene_open"] == 1
    if kind == "stamina_dessert":
        record = values.get(12045)
        if type(record) is not dict or type(record.get("daily_fatigue_dessert_list")) is not list:
            _fail("resource-provider-missing")
        rows = [row for row in record["daily_fatigue_dessert_list"]
                if type(row) is dict and row.get("type") == target_id]
        if len(rows) != 1 or type(rows[0].get("is_got")) is not bool:
            _fail("resource-dessert-state-invalid")
        return rows[0]["is_got"]
    return False


def _parse_resource_request(connection, frame, decoded_request=None) -> tuple[str, int, list[dict]]:
    command = frame.command
    if command == 15012:
        request = connection._decode_owned_rpc(
            frame, "p15_pb.cs_15012", "resource-payload-invalid", {"id"},
        )
        return "gold_purchase", (2 if type(request["id"]) is int and request["id"] == 2 else 0), []
    if command == 12046:
        request = connection._decode_owned_rpc(
            frame, "p12_pb.cs_12046", "resource-payload-invalid", {"type"},
        )
        dessert_type = request["type"]
        if type(dessert_type) is not int or dessert_type not in DAILY_DESSERT_RULES:
            connection._reject(command, "resource-type-unsupported")
        return "stamina_dessert", dessert_type, []
    if command == 15016:
        request = connection._decode_owned_rpc(
            frame, "p15_pb.cs_15016", "resource-payload-invalid", {"num"},
        )
        if type(request["num"]) is not int or request["num"] not in (0, 1):
            connection._reject(command, "resource-purchase-shape-invalid")
        return "stamina_purchase", 1, []
    if command == 17012:
        request = decoded_request if decoded_request is not None else connection._decode_owned_rpc(
            frame, "p17_pb.cs_17012", "resource-payload-invalid", {"use_item_list"},
        )
        rows = request["use_item_list"]
        if type(rows) is not list or not 1 <= len(rows) <= 128:
            return "stamina_item", 0, []
        parsed_items = []
        seen_item_ids = set()
        for row in rows:
            if type(row) is not dict or set(row) not in ({"item_info"}, {"item_info", "use_list"}):
                connection._reject(command, "resource-item-shape-invalid")
            info, use_list = row["item_info"], row.get("use_list", [])
            if type(info) is not dict or set(info) not in ({"id", "num"}, {"id", "num", "time_valid"}):
                connection._reject(command, "resource-item-shape-invalid")
            if (type(info.get("id")) is not int or type(info.get("num")) is not int or
                    ("time_valid" in info and type(info["time_valid"]) is not int) or
                    type(use_list) is not list):
                connection._reject(command, "resource-item-shape-invalid")
            if (use_list or ("time_valid" in info and info["time_valid"] != 0) or
                    info["id"] not in POTION_RULES or
                    not 1 <= info["num"] <= 999):
                return "stamina_item", 0, []
            if info["id"] in seen_item_ids:
                return "stamina_item", 0, []
            seen_item_ids.add(info["id"])
            parsed_items.append({"id": info["id"], "num": info["num"]})
        return "stamina_item", parsed_items[0]["id"], parsed_items
    if command == 67012:
        connection._decode_owned_rpc(
            frame, "p67_pb.cs_67012", "resource-payload-invalid", set(),
        )
        return "station_weekly_open", 1, []
    raise LookupError("resource-command-unknown")


def handle_resource_rpc(connection, frame):
    """Handle the bounded local resource commands when enabled."""
    response_spec = {
        12046: (12047, "p12_pb.sc_12047"),
        15012: (15013, "p15_pb.sc_15013"),
        15016: (15017, "p15_pb.sc_15017"),
        17012: (17013, "p17_pb.sc_17013"),
        67012: (67013, "p67_pb.sc_67013"),
    }
    if frame.command not in response_spec:
        return None
    if not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    decoded_request = None
    if frame.command == 17012:
        decoded_request = connection._decode_owned_rpc(
            frame, "p17_pb.cs_17012", "resource-payload-invalid", {"use_item_list"},
        )
        rows = decoded_request["use_item_list"]
        if type(rows) is list and any(
            type(row) is dict and type(row.get("item_info")) is dict and
            row["item_info"].get("id") not in POTION_RULES for row in rows
        ):
            from v5_server.business.h08_item_use import handle_item_use_rpc
            return handle_item_use_rpc(connection, frame, decoded_request)
    response_command, response_message = response_spec[frame.command]
    try:
        kind, target_id, items = _parse_resource_request(connection, frame, decoded_request)
    except LookupError:
        return None
    invalid_request = kind not in TRANSACTION_KINDS
    if kind == "stamina_item":
        invalid_request = invalid_request or (
            not 1 <= len(items) <= 128 or target_id != items[0]["id"] or
            len({row["id"] for row in items}) != len(items) or
            any(row["id"] not in POTION_RULES for row in items)
        )
    else:
        invalid_request = invalid_request or target_id not in _TARGETS.get(kind, set())
    if invalid_request:
        return _resource_failure(connection, frame, response_command, response_message)

    plan = connection._plan
    try:
        if getattr(plan, "_settings_store", None) is None:
            return _resource_failure(connection, frame, response_command, response_message)
        settings = plan._settings_store.snapshot()
        now = plan._now()
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, before_balances, before_sources, _before_rewards = plan._role_projection(
            now, settings, base_balances, base_sources,
        )
        seed_values = _seed_values(plan)
        resource_values = {cmd: seed_values[cmd] for cmd in _RESOURCE_STATE_COMMANDS if cmd in seed_values}
        before_values = render_resource_overlay(resource_values, settings, now)
        if _already_applied(before_values, kind, target_id):
            response_values = {"result": 0}
            if frame.command == 15016:
                response_values["reward_list"] = []
            if frame.command == 17012:
                response_values["drop_list"] = []
            return _resource_rpc_frames(
                connection, frame, response_command, response_message,
                response_values, event_code="local_resource_already_applied",
            )
        if kind == "stamina_dessert" and not daily_dessert_is_eligible(now, target_id):
            return _resource_failure(connection, frame, response_command, response_message)

        if kind == "stamina_item":
            transactions = [{
                "kind": kind,
                "target_id": item["id"],
                "items": [deepcopy(item)],
                "timestamp": now,
            } for item in items]
        else:
            transactions = [{
                "kind": kind,
                "target_id": target_id,
                "items": deepcopy(items),
                "timestamp": now,
            }]
        candidate = deepcopy(settings)
        candidate["role_transactions"].extend(transactions)
        _own, after_balances, after_sources, row_rewards = plan._role_projection(
            now, candidate, base_balances, base_sources,
        )
        after_values = render_resource_overlay(resource_values, candidate, now)
        reward_totals = {}
        for reward_row in row_rewards[-len(transactions):]:
            for reward in reward_row:
                reward_totals[reward["id"]] = reward_totals.get(reward["id"], 0) + reward["num"]
        rewards = [
            {"id": item_id, "num": reward_totals[item_id]}
            for item_id in sorted(reward_totals)
        ]
        changed = sorted(
            item_id for item_id in set(before_balances) | set(after_balances)
            if before_balances.get(item_id, 0) != after_balances.get(item_id, 0)
        )
        notifications_before = []
        if changed:
            from v5_server.business.h07_role_transactions import inventory_notification
            notifications_before.append(inventory_notification(
                changed, after_balances, after_sources, seed_values,
            ))
        if frame.command in (15012, 15016):
            notifications_before.append((15007, "p15_pb.sc_15007", after_values[15007]))
            if frame.command == 15016:
                notifications_before.append((12089, "p12_pb.sc_12089", after_values[12089]))
        notifications_after = []
        response_values = {"result": 0}
        if frame.command in (15012, 15016):
            response_values["reward_list"] = rewards
        if frame.command == 15016:
            from v5_server.business.h07_task_rewards import task_progress_notifications
            progress_notification = task_progress_notifications(
                seed_values, settings, candidate, now,
            )
            if progress_notification is not None:
                notifications_after.append(progress_notification)
        elif frame.command == 17012:
            response_values["drop_list"] = rewards
        elif frame.command == 12046:
            notifications_after.append((
                12045, "p12_pb.sc_12045", after_values[12045],
            ))
        return _resource_rpc_frames(
            connection, frame, response_command, response_message,
            response_values,
            before=notifications_before,
            after=notifications_after,
            setting=(
                "role_transactions" if len(transactions) > 1 else "role_transaction",
                (transactions, settings["revision"]) if len(transactions) > 1 else
                (transactions[0], settings["revision"]),
            ),
            event_code="local_resource_updated",
        )
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (ValueError, InitializationError, SettingsStoreError)):
            return _resource_failure(connection, frame, response_command, response_message)
        raise
