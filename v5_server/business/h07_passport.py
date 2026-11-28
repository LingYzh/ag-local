"""Pure current-season passport reward and level-buy projection."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any

# Generated from inert current-client BattlePassCfg extraction; do not edit by hand.
SOURCE_SHA256 = {
    'bundle': 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
    'BattlePassCfg.lua': 'afd609330c5e06b25656e2501615b91680ac0588f9a22fb8f8aa0f94beefcaae',
    'BattlePassListCfg.lua': '1a531057fc6ef5d6a527f67bd4d066bb8402547a2b042cadd87aeb3070dc6d16',
    'GameSetting.lua': '42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81',
    'GameLevelSetting.lua': 'abb05af2e7541892f47d399b9a0ea383a044c3adb2ad52c54399d639ced0a4b6',
}
CURRENT_LIST_ID = 20033
CURRENT_TYPE = 33
CURRENT_ACTIVITY_ID = 4410001
MAX_LEVEL = 70
XP_ITEM_ID = 14
XP_PER_LEVEL = 1000
BUY_COST_ITEM_ID = 1
BUY_COST_PER_LEVEL = 150
WEEKLY_EXP_LIMIT = 15000
PAID_ENTITLEMENT_LEVEL = 201
LEVEL_REWARDS = {
    33001: (((20003,2),), ((1,1000),)),
    33002: (((53014,80),), ((53193,5),)),
    33003: (((53014,80),), ((53014,500),)),
    33004: (((53014,200),), ((53014,700),)),
    33005: (((38,1),), ((38,2),)),
    33006: (((53014,80),), ((40604,1),)),
    33007: (((53014,80),), ((53014,250),)),
    33008: (((20003,1),), ((53015,30),)),
    33009: (((53014,80),), ((53014,250),)),
    33010: (((41201,1),), ((41201,3),)),
    33011: (((53014,80),), ((53014,250),)),
    33012: (((53014,80),), ((40604,1),)),
    33013: (((53014,80),), ((53014,250),)),
    33014: (((53014,200),), ((53014,700),)),
    33015: (((53015,20),), ((38,1),)),
    33016: (((53014,80),), ((53014,250),)),
    33017: (((53014,80),), ((40604,1),)),
    33018: (((20003,1),), ((53015,30),)),
    33019: (((53014,80),), ((53014,250),)),
    33020: (((41201,1),), ((41201,2),)),
    33021: (((53014,80),), ((53014,250),)),
    33022: (((53014,80),), ((53014,250),)),
    33023: (((53014,80),), ((40604,1),)),
    33024: (((53014,200),), ((53014,700),)),
    33025: (((38,1),), ((38,2),)),
    33026: (((53014,80),), ((53014,250),)),
    33027: (((53014,80),), ((53014,250),)),
    33028: (((20003,1),), ((53015,30),)),
    33029: (((53014,80),), ((53014,250),)),
    33030: (((53015,20),), ((30070,1),)),
    33031: (((53014,80),), ((53014,250),)),
    33032: (((53014,80),), ((53014,250),)),
    33033: (((53014,80),), ((53014,250),)),
    33034: (((53014,200),), ((53014,700),)),
    33035: (((41201,1),), ((41201,2),)),
    33036: (((53014,80),), ((53014,250),)),
    33037: (((53014,80),), ((53014,250),)),
    33038: (((53014,80),), ((53014,250),)),
    33039: (((20003,1),), ((53015,30),)),
    33040: (((53015,20),), ((41201,2),)),
    33041: (((53014,80),), ((53014,250),)),
    33042: (((53014,200),), ((53014,700),)),
    33043: (((53014,200),), ((53014,700),)),
    33044: (((53014,200),), ((53014,700),)),
    33045: (((38,1),), ((38,2),)),
    33046: (((53014,80),), ((53014,250),)),
    33047: (((53014,200),), ((53014,700),)),
    33048: (((53014,200),), ((53014,700),)),
    33049: (((20003,1),), ((53015,30),)),
    33050: (((41201,1),), ((41201,2),)),
    33051: (((53014,40),), ((53014,80),)),
    33052: (((53014,40),), ((53014,80),)),
    33053: (((40415,16),), ((40415,16),)),
    33054: (((30091,20),), ((30091,20),)),
    33055: (((53014,40),), ((53014,80),)),
    33056: (((53014,40),), ((53014,80),)),
    33057: (((53014,40),), ((53014,80),)),
    33058: (((40415,8),), ((40415,8),)),
    33059: (((30091,10),), ((30091,10),)),
    33060: (((53015,4),), ((53015,10),)),
    33061: (((53014,40),), ((53014,80),)),
    33062: (((53014,40),), ((53014,80),)),
    33063: (((40415,8),), ((40415,8),)),
    33064: (((30091,10),), ((30091,10),)),
    33065: (((53014,40),), ((53014,80),)),
    33066: (((53014,40),), ((53014,80),)),
    33067: (((53014,40),), ((53014,80),)),
    33068: (((40415,8),), ((40415,8),)),
    33069: (((30091,10),), ((30091,10),)),
    33070: (((53015,4),), ((53015,10),)),
}



_UINT32_MAX = 0xFFFFFFFF
_STATUS_FIELDS = frozenset({
    "battlepass_list_id", "end_timestamp", "is_start", "next_refresh_timestamp",
    "pay_level", "start_timestamp", "weekly_gain_exp", "receive_info",
})
_REQUIRED_STATUS_FIELDS = _STATUS_FIELDS - {"receive_info"}
_RECEIVE_FIELDS = frozenset({"id", "is_pay"})
_PASSPORT_KIND_TARGETS = {
    "passport_level_buy": frozenset({1}),
    "passport_reward": frozenset(LEVEL_REWARDS),
    "passport_level_buy_v2": frozenset({1}),
    "passport_reward_v2": frozenset(LEVEL_REWARDS),
    "passport_local_entitlement": frozenset({1, 2, 3}),
    "passport_period_adopt": frozenset({1}),
    "passport_period_rollover": frozenset({1}),
    "passport_period_free_track": frozenset({1}),
}
TRANSACTION_KINDS = frozenset(_PASSPORT_KIND_TARGETS)
PERIOD_TRANSACTION_KINDS = frozenset({
    "passport_period_adopt", "passport_period_rollover", "passport_period_free_track",
})

# ItemCfg currency and material rewards all use existing normal inventory
# providers. Item 14 is the passport XP currency and is stored beside ID 1.
ITEM_SOURCES = {
    1: 15009,
    14: 15009,
    38: 15009,
    20003: 17009,
    30070: 17009,
    30091: 17009,
    40415: 17009,
    40604: 17009,
    41201: 17009,
    53014: 17009,
    53015: 17009,
    53193: 17009,
}


def _rules_metadata() -> dict[str, Any]:
    return {
        "source_sha256": SOURCE_SHA256,
        "list_id": CURRENT_LIST_ID,
        "type": CURRENT_TYPE,
        "activity_id": CURRENT_ACTIVITY_ID,
        "max_level": MAX_LEVEL,
        "xp_item_id": XP_ITEM_ID,
        "xp_per_level": XP_PER_LEVEL,
        "buy_cost_item_id": BUY_COST_ITEM_ID,
        "buy_cost_per_level": BUY_COST_PER_LEVEL,
        "weekly_exp_limit": WEEKLY_EXP_LIMIT,
        "paid_entitlement_level": PAID_ENTITLEMENT_LEVEL,
        "period_default_advanced_track": "explicit-free-track-after-legacy-adopt-or-rollover;preserve-valid-202-until-legacy-premium-expiry;old-transactions-keep-original-semantics",
        "passport_xp_task_types": [7, 8],
        "bulk_claim_policy": {
            "command": 34034,
            "response_command": 34035,
            "target_ids": [min(LEVEL_REWARDS), max(LEVEL_REWARDS)],
            "maximum_targets": MAX_LEVEL,
            "eligibility": "reached-current-level",
            "requested_track": "paid-if-entitled-else-free",
            "intent_kind": "passport_reward",
            "empty_batch_writes": False,
            "reward_aggregation": "sorted-item-id-u32",
        },
        "item_sources": sorted(ITEM_SOURCES.items()),
        "level_rewards": [
            [target, [list(item) for item in free], [list(item) for item in paid]]
            for target, (free, paid) in sorted(LEVEL_REWARDS.items())
        ],
    }


RULES_SHA256 = sha256(json.dumps(
    _rules_metadata(), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"passport-{code}")


def _uint(value: Any, code: str, *, positive: bool = False) -> int:
    if type(value) is not int or value < (1 if positive else 0) or value > _UINT32_MAX:
        _fail(code)
    return value


def _checked_status(values: Any) -> dict[str, Any] | None:
    if type(values) is not dict:
        _fail("projection-values")
    status = values.get(34031)
    if status is None:
        return None
    if (type(status) is not dict or not _REQUIRED_STATUS_FIELDS.issubset(status)
            or set(status) - _STATUS_FIELDS):
        _fail("status-shape")
    for field in ("battlepass_list_id", "end_timestamp", "is_start",
                  "next_refresh_timestamp", "pay_level", "start_timestamp",
                  "weekly_gain_exp"):
        _uint(status[field], f"status-{field}")
    if status["is_start"] not in (0, 1):
        _fail("status-is-start")
    if status["end_timestamp"] < status["start_timestamp"]:
        _fail("status-window")
    if status["weekly_gain_exp"] > WEEKLY_EXP_LIMIT:
        _fail("weekly-exp-range")
    if "receive_info" in status:
        rows = status["receive_info"]
        if type(rows) is not list or len(rows) > MAX_LEVEL * 2:
            _fail("receive-list")
        seen = set()
        for row in rows:
            if type(row) is not dict or set(row) != _RECEIVE_FIELDS:
                _fail("receive-row")
            target = _uint(row["id"], "receive-id", positive=True)
            is_pay = _uint(row["is_pay"], "receive-track")
            if target not in LEVEL_REWARDS or is_pay not in (0, 1) or (target, is_pay) in seen:
                _fail("receive-value")
            seen.add((target, is_pay))
    return status


def allowed_passport_targets(values: Any) -> dict[str, set[int]]:
    """Return typed-intent target allowlists for the currently bound passport."""
    if type(values) is not dict:
        return {}
    status = values.get(34031)
    if type(status) is not dict or status.get("battlepass_list_id") != CURRENT_LIST_ID:
        return {}
    return {kind: set(targets) for kind, targets in _PASSPORT_KIND_TARGETS.items()}


def _current_level(xp: int) -> int:
    return min(MAX_LEVEL, xp // XP_PER_LEVEL)


def weekly_period_start(timestamp: int) -> int:
    """Return Monday 05:00 UTC+8, independent of the machine timezone."""
    timestamp = _uint(timestamp, "timestamp", positive=True)
    # 1970-01-05 05:00 UTC+8 is the first Monday boundary after the epoch.
    return 334800 + ((timestamp - 334800) // 604800) * 604800


def weekly_period_intent(projector: Any, timestamp: int) -> dict | None:
    """Prepare an explicit cycle fact without mutating a projector or wallet.

    Adoption keeps the observed XP and claims; premium evidence is bounded by
    the old status's actual end.  A later week opens a free track only.
    """
    timestamp = _uint(timestamp, "timestamp", positive=True)
    if not isinstance(projector, PassportProjector) or not projector.enabled:
        return None
    status = projector.status
    if type(status) is not dict:
        return None
    period = weekly_period_start(timestamp)
    state = getattr(projector, "_weekly_state", None)
    if state is None:
        premium_until = 0
        if (status["is_start"] == 1 and status["pay_level"] in (PAID_ENTITLEMENT_LEVEL, 202)
                and status["start_timestamp"] <= timestamp <= status["end_timestamp"]):
            premium_until = status["end_timestamp"]
        return {"kind": "passport_period_adopt", "target_id": 1, "items": [],
                "timestamp": timestamp, "request": {"period_start": period,
                "premium_until": premium_until}}
    if type(state) is not dict or type(state.get("period_start")) is not int:
        _fail("weekly-state")
    if period < state["period_start"]:
        _fail("weekly-clock-backward")
    if period == state["period_start"]:
        return None
    return {"kind": "passport_period_rollover", "target_id": 1, "items": [],
            "timestamp": timestamp, "request": {"period_start": period}}


def free_track_period_intent(projector: Any, timestamp: int) -> dict | None:
    """Open the default 201 track once for an already-adopted local period.

    This separate event deliberately follows legacy period facts, so old
    adoption, rollover, purchase, and reward rows keep their recorded rules.
    """
    timestamp = _uint(timestamp, "timestamp", positive=True)
    if not isinstance(projector, PassportProjector) or not projector.enabled:
        return None
    status = projector.status
    state = getattr(projector, "_weekly_state", None)
    if (type(status) is not dict or type(state) is not dict
            or type(state.get("period_start")) is not int
            or state["period_start"] != weekly_period_start(timestamp)
            or state.get("free_track_open") is True
            or status["is_start"] != 1
            or not status["start_timestamp"] <= timestamp <= status["end_timestamp"]
            or status["pay_level"] not in (0, PAID_ENTITLEMENT_LEVEL, 202)):
        return None
    return {"kind": "passport_period_free_track", "target_id": 1, "items": [],
            "timestamp": timestamp, "request": {"period_start": state["period_start"]}}


def period_maintenance_intents(projector: Any, timestamp: int) -> list[dict]:
    """Return the pending period fact and its explicit default-track upgrade."""
    period = weekly_period_intent(projector, timestamp)
    if period is None:
        free_track = free_track_period_intent(projector, timestamp)
        return [] if free_track is None else [free_track]
    shadow = deepcopy(projector)
    shadow._apply_shadow_transaction(period)
    free_track = free_track_period_intent(shadow, timestamp)
    if free_track is not None:
        return [period, free_track]
    return [period]


def _transaction(value: Any) -> tuple[str, int, list, int]:
    if type(value) is not dict or set(value) != {"kind", "target_id", "items", "timestamp"}:
        _fail("transaction-shape")
    kind = value["kind"]
    if type(kind) is not str or kind not in TRANSACTION_KINDS:
        _fail("transaction-kind")
    target = _uint(value["target_id"], "target", positive=True)
    timestamp = _uint(value["timestamp"], "timestamp", positive=True)
    items = value["items"]
    if type(items) is not list or len(items) > 1:
        _fail("transaction-items")
    if target not in _PASSPORT_KIND_TARGETS[kind]:
        _fail("target-unsupported")
    return kind, target, items, timestamp


def _request_track(kind: str, items: list) -> int:
    if kind in {"passport_level_buy", "passport_level_buy_v2"}:
        if (len(items) != 1 or type(items[0]) is not dict
                or set(items[0]) != {"id", "num"}
                or type(items[0]["id"]) is not int
                or items[0]["id"] != XP_ITEM_ID
                or type(items[0]["num"]) is not int
                or not 1 <= items[0]["num"] <= MAX_LEVEL):
            _fail("buy-items")
        return items[0]["num"]
    if items == []:
        return 0
    if (len(items) == 1 and type(items[0]) is dict
            and set(items[0]) == {"id", "num"}
            and type(items[0]["id"]) is int and items[0]["id"] == BUY_COST_ITEM_ID
            and type(items[0]["num"]) is int and items[0]["num"] == 1):
        return 1
    _fail("reward-items")


def _aggregate(rows: tuple[tuple[int, int], ...]) -> list[dict[str, int]]:
    totals: dict[int, int] = {}
    order: list[int] = []
    for item_id, amount in rows:
        if item_id not in totals:
            totals[item_id] = 0
            order.append(item_id)
        totals[item_id] += amount
    return [{"id": item_id, "num": totals[item_id]} for item_id in order]


def _aggregate_bulk_rewards(rows: Any) -> list[dict[str, int]]:
    """Aggregate only newly derived rows into the bounded bulk RPC shape."""
    if type(rows) is not list:
        _fail("bulk-reward-rows")
    totals: dict[int, int] = {}
    for row in rows:
        if type(row) is not dict or set(row) != {"id", "num"}:
            _fail("bulk-reward-row")
        item_id = _uint(row["id"], "bulk-reward-id", positive=True)
        amount = _uint(row["num"], "bulk-reward-num", positive=True)
        current = totals.get(item_id, 0)
        if current > _UINT32_MAX - amount:
            _fail("bulk-reward-overflow")
        totals[item_id] = current + amount
    return [{"id": item_id, "num": totals[item_id]}
            for item_id in sorted(totals)]


class PassportProjector:
    """Replay current-season passport intents over caller-owned inventory copies."""

    def __init__(self, values: Any):
        status = _checked_status(values)
        self.enabled = status is not None and status["battlepass_list_id"] == CURRENT_LIST_ID
        self.status = deepcopy(status) if status is not None else None
        self.providers = frozenset(
            command for command in (15009, 17009) if type(values.get(command)) is dict
        )
        self.xp_balance = self._initial_xp(values) if self.enabled else 0
        self.weekly_gain_exp = 0 if status is None else status["weekly_gain_exp"]
        self.receive_info = [] if status is None else deepcopy(status.get("receive_info", []))

    @staticmethod
    def _initial_xp(values: dict[str, Any]) -> int:
        provider = values.get(15009)
        if provider is None:
            return 0
        if type(provider) is not dict or type(provider.get("currency_list")) is not list:
            _fail("currency-provider")
        found = []
        for row in provider["currency_list"]:
            if type(row) is not dict or set(row) != {"id", "num"}:
                _fail("currency-row")
            item_id = _uint(row["id"], "currency-id", positive=True)
            amount = _uint(row["num"], "currency-num")
            if item_id == XP_ITEM_ID:
                found.append(amount)
        if len(found) > 1:
            _fail("currency-duplicate")
        return found[0] if found else 0

    def _current_pay_level(self, timestamp: int) -> int:
        if not self.enabled or self.status is None:
            _fail("season-unsupported")
        if self.status["is_start"] != 1:
            _fail("season-inactive")
        if timestamp < self.status["start_timestamp"]:
            _fail("before-season")
        if timestamp > self.status["end_timestamp"]:
            _fail("season-expired")
        pay_level = self.status["pay_level"]
        weekly_state = getattr(self, "_weekly_state", None)
        if weekly_state is not None and timestamp > weekly_state["premium_until"]:
            if weekly_state.get("free_track_open") is True:
                if pay_level in (0, 202):
                    pay_level = PAID_ENTITLEMENT_LEVEL
            else:
                pay_level = 0
        return pay_level

    def validate_current(self, timestamp: int) -> None:
        """Check the effective period without changing the materialized owner."""
        timestamp = _uint(timestamp, "timestamp", positive=True)
        self._current_pay_level(timestamp)

    def validate_current_period(self, timestamp: int) -> None:
        """Check that an adopted owner still belongs to this Monday cycle."""
        timestamp = _uint(timestamp, "timestamp", positive=True)
        self._current_pay_level(timestamp)
        weekly_state = getattr(self, "_weekly_state", None)
        if (type(weekly_state) is not dict
                or weekly_period_start(timestamp) != weekly_state.get("period_start")):
            _fail("season-expired")

    def _require_current(self, timestamp: int) -> None:
        self.status["pay_level"] = self._current_pay_level(timestamp)

    def require_local_tier(self, target, timestamp, *, period=None):
        if period:
            advanced = deepcopy(self)
            intents = period if type(period) is list else [period]
            for intent in intents:
                advanced._apply_shadow_transaction(intent)
            return advanced.require_local_tier(target, timestamp)
        self._require_current(timestamp)
        current = self.status["pay_level"]
        default_track_open = (getattr(self, "_weekly_state", None) or {}).get("free_track_open") is True
        if default_track_open:
            if target == 1:
                _fail("order-pass-already-entitled")
            eligible = current == PAID_ENTITLEMENT_LEVEL
        else:
            eligible = current == (PAID_ENTITLEMENT_LEVEL if target == 3 else 0)
        if not eligible:
            _fail("order-pass-tier-ineligible")
        if getattr(self, '_weekly_state', None) is None:
            _fail("order-pass-period-uninitialized")

    def _activate_local_tier(self, target, timestamp):
        self.require_local_tier(target, timestamp)
        self.status["pay_level"] = 201 if target == 1 else 202
        self._weekly_state["premium_until"] = self.status["end_timestamp"]
        return (0 if target == 1 else
                min(10 * XP_PER_LEVEL, max(0, MAX_LEVEL * XP_PER_LEVEL - self.xp_balance)))

    def _source(self, item_id: int, sources: dict[int, int]) -> int:
        expected = ITEM_SOURCES.get(item_id)
        if expected is None:
            _fail("item-unsupported")
        if expected not in self.providers:
            _fail("item-provider")
        actual = sources.get(item_id)
        if actual is None:
            sources[item_id] = expected
        elif actual != expected:
            _fail("item-source")
        return expected

    def _apply_deltas(self, balances: Any, sources: Any,
                      deltas: dict[int, int]) -> None:
        if type(balances) is not dict or type(sources) is not dict:
            _fail("inventory-state")
        planned = {}
        for item_id, delta in deltas.items():
            self._source(item_id, sources)
            current = _uint(balances.get(item_id, 0), "item-balance")
            updated = current + delta
            if updated < 0:
                _fail("insufficient-currency")
            if updated > _UINT32_MAX:
                _fail("item-overflow")
            planned[item_id] = updated
        balances.update(planned)

    def _claim_tracks(self, target: int, is_pay: int, xp_balance: int) -> list[dict[str, int]]:
        level = _current_level(xp_balance)
        level_id = target - 33000
        if level_id > level:
            _fail("level-required")
        if is_pay and self.status["pay_level"] not in (PAID_ENTITLEMENT_LEVEL, 202):
            _fail("paid-track-locked")
        existing = {(row["id"], row["is_pay"]) for row in self.receive_info}
        claimed_tracks = []
        if (target, 0) not in existing:
            claimed_tracks.append(0)
        if is_pay and (target, 1) not in existing:
            claimed_tracks.append(1)
        if not claimed_tracks:
            _fail("already-claimed")
        for track in claimed_tracks:
            self.receive_info.append({"id": target, "is_pay": track})
        rows = []
        if 0 in claimed_tracks:
            rows.extend(LEVEL_REWARDS[target][0])
        if 1 in claimed_tracks:
            rows.extend(LEVEL_REWARDS[target][1])
        return _aggregate(tuple(rows))

    def apply(self, transaction: Any, balances: dict[int, int],
              sources: dict[int, int]) -> list[dict[str, int]]:
        """Apply on trial copies and commit projector and inventory together."""
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-state")
        trial = deepcopy(self)
        next_balances = deepcopy(balances)
        next_sources = deepcopy(sources)
        rewards = trial._apply_in_place(transaction, next_balances, next_sources)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self.__dict__.update(trial.__dict__)
        return rewards

    def _apply_in_place(self, transaction: Any, balances: dict[int, int],
                        sources: dict[int, int]) -> list[dict[str, int]]:
        if type(transaction) is dict and transaction.get("kind") in PERIOD_TRANSACTION_KINDS:
            from v5_server.business.h09_sqlite_store import canonical
            if transaction["kind"] == "passport_period_free_track":
                expected = free_track_period_intent(self, transaction.get("timestamp"))
                if canonical(expected) != canonical(transaction):
                    state = getattr(self, "_weekly_state", None)
                    request = transaction.get("request")
                    if (type(state) is dict and state.get("free_track_open") is True
                            and type(request) is dict
                            and request == {"period_start": state.get("period_start")}
                            and type(transaction.get("timestamp")) is int
                            and weekly_period_start(transaction["timestamp"]) == state.get("period_start")):
                        return []
                    _fail("weekly-free-track-intent")
                state = self._weekly_state
                if (self.status["pay_level"] == PAID_ENTITLEMENT_LEVEL
                        and state.get("adopted_pay_level") == 202
                        and transaction["timestamp"] <= state["premium_until"]):
                    self.status["pay_level"] = 202
                elif self.status["pay_level"] == 0:
                    self.status["pay_level"] = PAID_ENTITLEMENT_LEVEL
                state["free_track_open"] = True
                return []
            expected = weekly_period_intent(self, transaction.get("timestamp"))
            if canonical(expected) != canonical(transaction):
                _fail("weekly-intent")
            request = transaction["request"]
            start = request["period_start"]
            adopted_pay_level = self.status["pay_level"]
            if transaction["kind"] == "passport_period_rollover":
                self._source(XP_ITEM_ID, sources)
                balances[XP_ITEM_ID] = 0
                self.xp_balance = 0
                self.weekly_gain_exp = 0
                self.receive_info = []
            self._weekly_state = {"period_start": start,
                                  "premium_until": request.get("premium_until", 0)}
            if (transaction["kind"] == "passport_period_adopt"
                    and adopted_pay_level == 202):
                self._weekly_state["adopted_pay_level"] = 202
            self.status.update(start_timestamp=start, end_timestamp=start + 604799,
                               next_refresh_timestamp=start + 604800, is_start=1,
                               pay_level=(PAID_ENTITLEMENT_LEVEL
                                          if self._weekly_state["premium_until"] >= transaction["timestamp"]
                                          else 0))
            return []
        kind, target, items, timestamp = _transaction(transaction)
        if kind == "passport_local_entitlement":
            gain = self._activate_local_tier(target, timestamp)
            if gain:
                self._apply_deltas(balances, sources, {XP_ITEM_ID: gain})
                self._record_gain(gain)
            return [{"id": XP_ITEM_ID, "num": gain}] if gain else []
        if (kind.endswith('_v2')) != (getattr(self, '_weekly_state', None) is not None):
            _fail('weekly-intent-version')
        self._require_current(timestamp)
        request = _request_track(kind, items)
        if kind in {"passport_level_buy", "passport_level_buy_v2"}:
            xp_balance = _uint(balances.get(XP_ITEM_ID, 0), "xp-balance")
            level = _current_level(xp_balance)
            accepted = min(request, max(0, MAX_LEVEL - level))
            if accepted <= 0:
                _fail("level-maxed")
            cost = accepted * BUY_COST_PER_LEVEL
            gain = accepted * XP_PER_LEVEL
            self._apply_deltas(balances, sources, {
                BUY_COST_ITEM_ID: -cost,
                XP_ITEM_ID: gain,
            })
            self.xp_balance = _uint(balances[XP_ITEM_ID], "xp-balance")
            self.weekly_gain_exp = min(WEEKLY_EXP_LIMIT, self.weekly_gain_exp + gain)
            return [{"id": XP_ITEM_ID, "num": gain}]

        is_pay = request
        xp_balance = _uint(balances.get(XP_ITEM_ID, 0), "xp-balance")
        existing_before = deepcopy(self.receive_info)
        rewards = self._claim_tracks(target, is_pay, xp_balance)
        try:
            deltas = {}
            for row in rewards:
                self._source(row["id"], sources)
                deltas[row["id"]] = deltas.get(row["id"], 0) + row["num"]
            self._apply_deltas(balances, sources, deltas)
        except Exception:
            self.receive_info = existing_before
            raise
        return rewards

    def _record_gain(self, amount: int) -> None:
        amount = _uint(amount, "xp-gain")
        if self.xp_balance > _UINT32_MAX - amount:
            _fail("xp-overflow")
        self.xp_balance += amount
        self.weekly_gain_exp = min(WEEKLY_EXP_LIMIT, self.weekly_gain_exp + amount)

    def observe_rewards(self, transaction: Any, rewards: Any) -> None:
        """Observe already-projected task rewards without changing its wallet."""
        if (not self.enabled or type(transaction) is not dict
                or transaction.get("kind") != "task_reward"):
            return
        fields = {"kind", "target_id", "items", "timestamp"}
        if set(transaction) != fields | ({"request"} if "request" in transaction else set()) or transaction["items"] != []:
            _fail("task-transaction-shape")
        task_id = _uint(transaction.get("target_id"), "task-id", positive=True)
        timestamp = _uint(transaction.get("timestamp"), "timestamp", positive=True)
        if "request" in transaction:
            from v5_server.business.h09_draw_regression_tasks import TASK_IDS
            request = transaction["request"]
            if (task_id not in TASK_IDS or type(request) is not dict
                    or set(request) != {"window_end"}
                    or not _uint(request["window_end"], "window-end", positive=True)):
                _fail("task-transaction-shape")
            from v5_server.business.h08_return_rewards_rules import TRIGGER_TIME_DAYS
            duration = TRIGGER_TIME_DAYS[2] * 86400
            if not request["window_end"] - duration <= timestamp < request["window_end"]:
                _fail("task-transaction-window")
        if type(rewards) is not list:
            _fail("task-rewards")
        gained = 0
        for row in rewards:
            if type(row) is not dict or set(row) != {"id", "num"}:
                _fail("task-reward-row")
            item_id = _uint(row["id"], "task-reward-id", positive=True)
            amount = _uint(row["num"], "task-reward-num", positive=True)
            if item_id == XP_ITEM_ID:
                gained += amount
        if gained == 0:
            return
        self._require_current(timestamp)
        from v5_server.business import h07_task_rewards as task_rules
        rule = task_rules.TASK_RULES.get(task_id)
        expected = (sum(amount for item_id, amount in rule[2] if item_id == XP_ITEM_ID)
                    if rule is not None else 0)
        supported_type = (rule is not None and (rule[0] in (7, 8)
                           or (task_id in task_rules.PASSPORT_SEASON_TASK_IDS
                               and rule[0] == task_rules.PASSPORT_SEASON_TASK_TYPE)))
        if not supported_type or expected != gained:
            _fail("task-xp-derived-reward")
        self._record_gain(gained)

    def render(self, values: dict[int, Any]) -> None:
        if self.status is None or type(values.get(34031)) is not dict:
            return
        provider = values[34031]
        if getattr(self, "_weekly_state", None) is not None:
            for field in ("start_timestamp", "end_timestamp", "next_refresh_timestamp",
                          "is_start", "pay_level"):
                provider[field] = self.status[field]
        provider["weekly_gain_exp"] = self.weekly_gain_exp
        if "receive_info" in provider or self.receive_info:
            provider["receive_info"] = deepcopy(self.receive_info)

    def _apply_shadow_transaction(self, transaction: Any) -> None:
        if type(transaction) is dict and transaction.get("kind") in PERIOD_TRANSACTION_KINDS:
            self._apply_in_place(transaction, {XP_ITEM_ID: self.xp_balance}, {XP_ITEM_ID: 15009})
            return
        kind, target, items, timestamp = _transaction(transaction)
        if kind == "passport_local_entitlement":
            gain = self._activate_local_tier(target, timestamp)
            if gain:
                self._record_gain(gain)
            return
        if (kind.endswith('_v2')) != (getattr(self, '_weekly_state', None) is not None):
            _fail('weekly-intent-version')
        self._require_current(timestamp)
        request = _request_track(kind, items)
        if kind in {"passport_level_buy", "passport_level_buy_v2"}:
            level = _current_level(self.xp_balance)
            accepted = min(request, max(0, MAX_LEVEL - level))
            if accepted <= 0:
                _fail("level-maxed")
            self._record_gain(accepted * XP_PER_LEVEL)
            return
        self._claim_tracks(target, request, self.xp_balance)


def render_passport_overlay(values: dict[int, Any], settings: Any,
                            now: int | None = None) -> None:
    """Replay XP/claim metadata and update only provider 34031."""
    if type(values) is not dict or type(values.get(34031)) is not dict:
        return
    projector = PassportProjector(values)
    if not projector.enabled:
        return
    _replay_passport_history(projector, settings, now)
    if now is not None and getattr(projector, '_weekly_state', None) is not None:
        if projector.status['start_timestamp'] <= now <= projector.status['end_timestamp']:
            projector._require_current(now)
    projector.render(values)


def _replay_passport_history(projector: PassportProjector, settings: Any,
                             now: int | None) -> PassportProjector:
    """Replay only the passport shadow state needed for level and claim status."""
    from v5_server.business import h07_task_rewards as task_rules
    transactions = settings.get("role_transactions", []) if type(settings) is dict else []
    if type(transactions) is not list:
        if type(transactions).__module__ != "v5_server.business.h09_history":
            _fail("transaction-ledger")
        from v5_server.business.h09_history import HistoryView
        from v5_server.business.h09_runtime_state import lookup_runtime
        if not isinstance(transactions, HistoryView):
            _fail("transaction-ledger")
        runtime = lookup_runtime(transactions)
        if runtime is None or (now is not None and runtime.role_state.get("prior_time", 0) > now):
            _fail("transaction-order")
        source = runtime.role_state.get("passport_projector")
        if source is not None:
            projector.__dict__.clear()
            projector.__dict__.update(deepcopy(source.__dict__))
        prior_time = runtime.role_state.get("prior_time", 0)
        for transaction in transactions.iter_pending():
            if type(transaction) is not dict:
                _fail("transaction-shape")
            timestamp = _uint(transaction.get("timestamp"), "timestamp", positive=True)
            if timestamp < prior_time or (now is not None and timestamp > now):
                _fail("transaction-order")
            prior_time = timestamp
            kind = transaction.get("kind")
            if type(kind) is str and kind in TRANSACTION_KINDS:
                projector._apply_shadow_transaction(transaction)
            elif kind == "task_reward":
                target = _uint(transaction.get("target_id"), "task-id", positive=True)
                rule = task_rules.TASK_RULES.get(target)
                if rule is not None:
                    gained = sum(amount for item_id, amount in rule[2] if item_id == XP_ITEM_ID)
                    if gained:
                        projector._require_current(timestamp)
                        projector._record_gain(gained)
        return projector
    if type(transactions) is not list or len(transactions) > 1024:
        _fail("transaction-ledger")
    prior_time = 0
    for transaction in transactions:
        if type(transaction) is not dict:
            _fail("transaction-shape")
        timestamp = _uint(transaction.get("timestamp"), "timestamp", positive=True)
        if timestamp < prior_time or (now is not None and timestamp > now):
            _fail("transaction-order")
        prior_time = timestamp
        kind = transaction.get("kind")
        if type(kind) is str and kind in TRANSACTION_KINDS:
            projector._apply_shadow_transaction(transaction)
        elif kind == "task_reward":
            target = _uint(transaction.get("target_id"), "task-id", positive=True)
            timestamp = _uint(transaction.get("timestamp"), "timestamp", positive=True)
            rule = task_rules.TASK_RULES.get(target)
            if rule is not None:
                gained = sum(amount for item_id, amount in rule[2] if item_id == XP_ITEM_ID)
                if gained:
                    projector._require_current(timestamp)
                    projector._record_gain(gained)
    return projector


def handle_passport_rpc(connection: Any, frame: Any):
    """Handle current passport status, claim, and level-buy messages."""
    from copy import deepcopy as clone
    from v5_server.business.h07_account_snapshot import InitializationError

    commands = (34030, 34032, 34034, 34036)
    if (frame.command not in commands or
            not getattr(connection._plan, "_role_transactions_enabled", False)):
        return None
    plan = connection._plan
    request_fields = {
        34030: ("p34_pb.cs_34030", set()),
        34032: ("p34_pb.cs_34032", {"id", "is_pay"}),
        34034: ("p34_pb.cs_34034", set()),
        34036: ("p34_pb.cs_34036", {"num"}),
    }
    request_message, fields = request_fields[frame.command]
    request = connection._decode_owned_rpc(
        frame, request_message, "passport-payload-invalid", fields,
    )
    now = plan._now()
    if frame.command == 34030:
        try:
            provider_rows = plan._provider_values(now)
        except (ValueError, InitializationError) as error:
            connection._reject(frame.command, str(error))
        values = {
            item[0]: value for item, value in zip(plan._items, provider_rows, strict=True)
        }
        passport = values.get(34031)
        if type(passport) is not dict:
            connection._reject(frame.command, "passport-status-unavailable")
        return connection._encode_owned_rpc_reply(
            frame, 34031, "p34_pb.sc_34031", "local_passport_status",
            response_values=passport,
        )

    if frame.command == 34032:
        response_command = 34033
        response_message = "p34_pb.sc_34033"
        success_event = "local_passport_reward_claimed"
    elif frame.command == 34034:
        response_command = 34035
        response_message = "p34_pb.sc_34035"
        success_event = "local_passport_bulk_reward_claimed"
    else:
        response_command = 34037
        response_message = "p34_pb.sc_34037"
        success_event = "local_passport_level_bought"

    def reply_result(result: int, *, receive_info=None, reward_list=None, event: str):
        values = {"result": result}
        if receive_info is not None:
            values["receive_info"] = receive_info
        if reward_list is not None:
            values["reward_list"] = reward_list
        return connection._encode_owned_rpc_reply(
            frame, response_command, response_message, event,
            response_values=values,
        )

    settings = plan._settings_store.snapshot()
    seed_values = {record["command"]: record["values"] for record in plan._seed["records"]}
    if allowed_passport_targets(seed_values) == {}:
        return reply_result(2, event="local_passport_rejected")
    if frame.command == 34034:
        try:
            shadow = PassportProjector(seed_values)
            _replay_passport_history(shadow, settings, now)
            shadow._require_current(now)
            requested_track = (
                1 if shadow.status["pay_level"] in (PAID_ENTITLEMENT_LEVEL, 202) else 0
            )
            claimed = {(row["id"], row["is_pay"]) for row in shadow.receive_info}
            wanted_tracks = ((0, 1) if requested_track else (0,))
            pending = []
            reached_level = _current_level(shadow.xp_balance)
            for target in sorted(LEVEL_REWARDS):
                if target - 33000 > reached_level:
                    continue
                if all((target, track) in claimed for track in wanted_tracks):
                    continue
                pending.append({
                    "kind": ("passport_reward_v2" if getattr(shadow, "_weekly_state", None) is not None
                             else "passport_reward"),
                    "target_id": target,
                    "items": ([{"id": BUY_COST_ITEM_ID, "num": 1}]
                              if requested_track else []),
                    "timestamp": now,
                })

            existing_transactions = settings.get("role_transactions", [])
            candidate = clone(settings)
            candidate["role_transactions"].extend(pending)
            _day, _days, initial, sources = plan._daily_sign_snapshot(
                now, settings, include_role_transactions=False,
            )
            _own, after, final_sources, row_rewards = plan._role_projection(
                now, candidate, initial, sources,
            )
            projected_values = deepcopy(seed_values)
            render_passport_overlay(projected_values, candidate, now)
            if len(row_rewards) != len(candidate["role_transactions"]):
                _fail("bulk-projection-rewards")
            new_row_rewards = row_rewards[len(existing_transactions):]
            bulk_rewards = _aggregate_bulk_rewards([
                row for transaction_rewards in new_row_rewards
                for row in transaction_rewards
            ])
            response_values = {
                "result": 0,
                "receive_info": projected_values[34031].get("receive_info", []),
                "reward_list": bulk_rewards,
            }
            notifications = []
            setting = None
            if pending:
                changed = {row["id"] for row in bulk_rewards}
                if changed:
                    from v5_server.business.h07_role_transactions import inventory_notification
                    notifications.append(inventory_notification(
                        changed, after, final_sources, seed_values,
                    ))
                setting = ("role_transactions", (pending, settings["revision"]))
        except (ValueError, InitializationError):
            return reply_result(2, event="local_passport_rejected")
        try:
            return connection._encode_owned_rpc_reply(
                frame, response_command, response_message,
                (success_event if pending else "local_passport_bulk_reward_repeat"),
                response_values=response_values,
                notifications=notifications,
                setting=setting,
            )
        except InitializationError as error:
            if error.code in {
                "settings-store-role-revision-conflict",
                "settings-store-role-ledger-limit",
            }:
                return reply_result(2, event="local_passport_rejected")
            raise

    try:
        version_projector = PassportProjector(seed_values)
        _replay_passport_history(version_projector, settings, now)
        weekly_active = getattr(version_projector, '_weekly_state', None) is not None
    except ValueError:
        return reply_result(2, event='local_passport_rejected')
    if frame.command == 34032:
        target, is_pay = request["id"], request["is_pay"]
        if type(target) is not int or target not in LEVEL_REWARDS:
            return reply_result(2, event="local_passport_rejected")
        if type(is_pay) is not int or is_pay not in (0, 1):
            return reply_result(2, event="local_passport_rejected")
        items = ([{"id": BUY_COST_ITEM_ID, "num": 1}] if is_pay else [])
        transaction = {
            "kind": "passport_reward_v2" if weekly_active else "passport_reward", "target_id": target,
            "items": items, "timestamp": now,
        }
    else:
        amount = request["num"]
        if type(amount) is not int or not 1 <= amount <= MAX_LEVEL:
            return reply_result(2, event="local_passport_rejected")
        transaction = {
            "kind": "passport_level_buy_v2" if weekly_active else "passport_level_buy", "target_id": 1,
            "items": [{"id": XP_ITEM_ID, "num": amount}], "timestamp": now,
        }

    candidate = clone(settings)
    candidate["role_transactions"].append(transaction)
    try:
        _day, _days, initial, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, before, _before_sources, _before_rewards = plan._role_projection(
            now, settings, initial, sources,
        )
        _own, after, final_sources, row_rewards = plan._role_projection(
            now, candidate, initial, sources,
        )
        projected_values = deepcopy(seed_values)
        render_passport_overlay(projected_values, candidate, now)
    except (ValueError, InitializationError) as error:
        code = getattr(error, "code", str(error))
        if code == "passport-already-claimed" and frame.command == 34032:
            current_values = deepcopy(seed_values)
            try:
                render_passport_overlay(current_values, settings, now)
            except ValueError as render_error:
                connection._reject(frame.command, str(render_error))
            receive_info = current_values.get(34031, {}).get("receive_info", [])
            return reply_result(
                0, receive_info=receive_info, reward_list=[],
                event="local_passport_reward_repeat",
            )
        if type(code) is str and code.startswith("passport-"):
            return reply_result(2, event="local_passport_rejected")
        connection._reject(frame.command, str(error))

    changed = {item_id for item_id in after if after[item_id] != before.get(item_id, 0)}
    notifications = []
    if changed:
        from v5_server.business.h07_role_transactions import inventory_notification
        notifications.append(inventory_notification(changed, after, final_sources, seed_values))
    response_values = {"result": 0}
    if frame.command == 34032:
        response_values["receive_info"] = projected_values[34031].get("receive_info", [])
        response_values["reward_list"] = row_rewards[-1]
    try:
        return connection._encode_owned_rpc_reply(
            frame, response_command, response_message, success_event,
            response_values=response_values, notifications=notifications,
            setting=("role_transaction", (transaction, settings["revision"])),
        )
    except InitializationError as error:
        if error.code in {
            "settings-store-role-revision-conflict",
            "settings-store-role-ledger-limit",
        }:
            return reply_result(2, event="local_passport_rejected")
        raise


__all__ = [
    "ITEM_SOURCES",
    "LEVEL_REWARDS",
    "MAX_LEVEL",
    "PassportProjector",
    "PAID_ENTITLEMENT_LEVEL",
    "RULES_SHA256",
    "SOURCE_SHA256",
    "TRANSACTION_KINDS",
    "allowed_passport_targets",
    "handle_passport_rpc",
    "render_passport_overlay",
]
