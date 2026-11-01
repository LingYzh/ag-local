"""Configuration-driven local projection for the 321 exploration station."""
from __future__ import annotations

from copy import copy, deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import secrets

from v5_server.business import h07_station_rules as rules


PROVIDER_COMMAND = 67001
TRANSACTION_KINDS = frozenset({
    "station_dispatch", "station_finish", "station_weekly_reward",
    "station_skill", "station_unlock",
})
RULES_SHA256 = rules.RULES_SHA256
_UINT32_MAX = 0xFFFFFFFF
_UTC8 = timezone(timedelta(hours=8))
_AREA_FIELDS = {"area_id", "hour_time", "mimir_id"}
_FINISH_FIELDS = {"area_id"}

RPC_SPECS = {
    67002: ("station_skill", "p67_pb.cs_67002", "p67_pb.sc_67003",
            {"mimir_id", "skill_id"}, set()),
    67010: ("station_unlock", "p67_pb.cs_67010", "p67_pb.sc_67011",
            {"mimir_id"}, set()),
    67004: ("station_dispatch", "p67_pb.cs_67004", "p67_pb.sc_67005",
            _AREA_FIELDS, set()),
    67006: ("station_finish", "p67_pb.cs_67006", "p67_pb.sc_67007",
            _FINISH_FIELDS, set()),
    67008: ("station_weekly_reward", "p67_pb.cs_67008", "p67_pb.sc_67009",
            set(), set()),
}


def _fail(code: str) -> None:
    raise ValueError(f"station-{code}")


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _normalized_request(command: int, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    _kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if repeated or set(request) != fields:
        return None
    normalized = dict(request)
    if command == 67008:
        return normalized
    if command in (67002, 67010):
        mimir_id = normalized["mimir_id"]
        if not _uint(mimir_id, minimum=1) or mimir_id not in rules.MEOW_CONFIG:
            return None
        if command == 67002 and (not _uint(normalized["skill_id"], minimum=1) or
                normalized["skill_id"] != rules.MEOW_CONFIG[mimir_id]["skill_id"]):
            return None
        return normalized
    area_id = normalized.get("area_id")
    if not _uint(area_id, minimum=1) or area_id not in rules.AREA_CONFIG:
        return None
    if command == 67004:
        mimir_id = normalized.get("mimir_id")
        hours = normalized.get("hour_time")
        max_hours = max(row["time"] for row in rules.LEVEL_CONFIG.values())
        if (not _uint(mimir_id, minimum=1) or mimir_id not in rules.MEOW_CONFIG or
                not _uint(hours, minimum=1, maximum=max_hours)):
            return None
    return normalized


def validate_intent(transaction: object) -> None:
    if type(transaction) is not dict:
        _fail("intent-invalid")
    kind = transaction.get("kind")
    if type(kind) is not str or kind not in TRANSACTION_KINDS:
        _fail("intent-invalid")
    expected_fields = {"kind", "target_id", "items", "timestamp", "request"}
    if kind in ("station_dispatch", "station_finish"):
        expected_fields.add("rng_seed")
    if set(transaction) != expected_fields:
        _fail("intent-invalid")
    target_id, items, timestamp, request = (
        transaction["target_id"], transaction["items"],
        transaction["timestamp"], transaction["request"],
    )
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    normalized = _normalized_request(command, request)
    if (type(kind) is not str or kind not in TRANSACTION_KINDS or
            not _uint(target_id, minimum=1) or type(items) is not list or items != [] or
            not _uint(timestamp, minimum=1) or normalized is None or normalized != request):
        _fail("intent-invalid")
    if kind == "station_weekly_reward":
        if target_id != 1:
            _fail("target-request-mismatch")
        return
    if kind in ("station_skill", "station_unlock"):
        if target_id != request["mimir_id"]:
            _fail("target-request-mismatch")
        return
    seed = transaction["rng_seed"]
    if (type(seed) is not str or len(seed) != 32 or
            any(char not in "0123456789abcdef" for char in seed)):
        _fail("intent-invalid")
    if target_id != request["area_id"]:
        _fail("target-request-mismatch")
    if kind == "station_dispatch" and timestamp + request["hour_time"] * 3600 > _UINT32_MAX:
        _fail("stop-time-overflow")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    kind = RPC_SPECS[command][0]
    transaction = {
        "kind": kind,
        "target_id": (1 if command == 67008 else normalized["mimir_id"]
                      if command in (67002, 67010) else normalized["area_id"]),
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    if command in (67004, 67006):
        # The entropy belongs to the trusted receiver; no wire field can set it.
        transaction["rng_seed"] = secrets.token_hex(16)
    return transaction


def task_progress(transaction: object, rewards: object = None) -> dict[int, int]:
    if type(transaction) is not dict:
        return {}
    if transaction.get("kind") == "station_dispatch":
        return {6014: 1}
    if transaction.get("kind") == "station_finish":
        count = rewards.get(39, 0) if type(rewards) is dict else 0
        return {100016: count if _uint(count) else 0}
    return {}


def _queue_row(row: object) -> dict:
    fields = {"area_id", "mimir_id", "start_time", "stop_time",
              "target_explore_hour", "explore_event"}
    if type(row) is not dict or set(row) != fields:
        _fail("queue-row-invalid")
    area_id, mimir_id = row["area_id"], row["mimir_id"]
    start, stop, hours = row["start_time"], row["stop_time"], row["target_explore_hour"]
    events = row["explore_event"]
    if (not _uint(area_id, minimum=1) or area_id not in rules.AREA_CONFIG or
            not _uint(mimir_id, minimum=1) or mimir_id not in rules.MEOW_CONFIG or
            not _uint(start, minimum=1) or not _uint(stop, minimum=1) or
            not _uint(hours, minimum=1, maximum=max(row["time"] for row in rules.LEVEL_CONFIG.values())) or
            not 0 < stop - start <= hours * 3600 or
            type(events) is not list):
        _fail("queue-row-invalid")
    for event in events:
        if (type(event) is not dict or set(event) != {"time", "address_id", "content_id"} or
                any(not _uint(event.get(field)) for field in ("time", "address_id", "content_id"))):
            _fail("queue-event-invalid")
    return row


def _provider_rows(provider: object) -> tuple[list[dict], dict[int, dict], dict[int, dict]]:
    required = {"mimir", "explore_queue", "weekly_time", "daily_time",
                "weekly_reward_state", "weekly_scene_open", "total_explore_c"}
    if type(provider) is not dict or not required.issubset(provider):
        _fail("provider-invalid")
    mimir_rows, queue_rows = provider["mimir"], provider["explore_queue"]
    if type(mimir_rows) is not list or type(queue_rows) is not list:
        _fail("provider-invalid")
    for field in ("weekly_time", "daily_time", "weekly_reward_state",
                  "weekly_scene_open", "total_explore_c"):
        if not _uint(provider[field]):
            _fail("provider-counter-invalid")

    mimir_by_id: dict[int, dict] = {}
    for row in mimir_rows:
        if (type(row) is not dict or set(row) != {"mimir_id", "skill"} or
                not _uint(row.get("mimir_id"), minimum=1) or
                row["mimir_id"] not in rules.MEOW_CONFIG or
                row["mimir_id"] in mimir_by_id or type(row.get("skill")) is not list):
            _fail("mimir-row-invalid")
        seen_skills = set()
        for skill in row["skill"]:
            if (type(skill) is not dict or set(skill) != {"skill_id", "skill_level"} or
                    not _uint(skill.get("skill_id"), minimum=1)):
                _fail("mimir-skill-invalid")
            skill_id, skill_level = skill["skill_id"], skill["skill_level"]
            config = rules.SKILL_CONFIG.get(skill_id)
            if (config is None or skill_id in seen_skills or
                    not _uint(skill_level, maximum=len(config["effect"]))):
                _fail("mimir-skill-invalid")
            seen_skills.add(skill_id)
        mimir_by_id[row["mimir_id"]] = row

    area_by_id: dict[int, dict] = {}
    cat_ids = set()
    for row in queue_rows:
        _queue_row(row)
        if row["area_id"] in area_by_id or row["mimir_id"] in cat_ids:
            _fail("queue-duplicate")
        area_by_id[row["area_id"]] = row
        cat_ids.add(row["mimir_id"])
    return queue_rows, area_by_id, mimir_by_id


def _logical_period_keys(timestamp: int) -> tuple[str, str]:
    try:
        local_day = (datetime.fromtimestamp(timestamp, _UTC8) - timedelta(
            hours=rules.HOUR_RESET_LOCAL,
        )).date()
    except (OverflowError, OSError, ValueError):
        _fail("time-invalid")
    monday = local_day - timedelta(days=local_day.weekday())
    return local_day.isoformat(), monday.isoformat()


def _currency_amount(values: dict, item_id: int) -> int:
    provider = values.get(rules.INVENTORY_ITEM_SOURCES[item_id])
    if type(provider) is not dict or type(provider.get("currency_list")) is not list:
        _fail("currency-provider-missing")
    found = []
    for row in provider["currency_list"]:
        if type(row) is not dict or not _uint(row.get("id"), minimum=1) or not _uint(row.get("num")):
            _fail("currency-row-invalid")
        if row["id"] == item_id:
            found.append(row)
    if len(found) != 1:
        _fail("currency-row-missing-or-duplicate")
    if item_id == rules.EXPERIENCE_ITEM_ID:
        time_valid = found[0].get("time_valid", 0)
        if not _uint(time_valid) or time_valid != 0:
            _fail("experience-currency-expiring")
    return found[0]["num"]


def _exploration_level(experience: int) -> int:
    result = 1
    for level, row in sorted(rules.LEVEL_CONFIG.items()):
        if experience >= row["minimum_exp"]:
            result = level
    return result


def _exploration_experience(values: dict, balances: dict | None,
                            sources: dict | None) -> int:
    if balances is None:
        return _currency_amount(values, rules.EXPERIENCE_ITEM_ID)
    if type(balances) is not dict or type(sources) is not dict:
        _fail("inventory-invalid")
    # Match the station shop's level rule: item 53 must be the single,
    # non-expiring 15009 currency. Use projected balances for replayed intents.
    _currency_amount(values, rules.EXPERIENCE_ITEM_ID)
    item_id = rules.EXPERIENCE_ITEM_ID
    amount = balances.get(item_id, 0)
    if not _uint(amount):
        _fail("inventory-value-invalid")
    if item_id in balances and sources.get(item_id) != rules.INVENTORY_ITEM_SOURCES[item_id]:
        _fail("inventory-source-conflict")
    if item_id not in balances and item_id in sources:
        _fail("inventory-source-conflict")
    return amount


def _mimir_skill_level(mimir: dict) -> tuple[int, int]:
    config = rules.MEOW_CONFIG[mimir["mimir_id"]]
    skill_id = config["skill_id"]
    skill_type = rules.SKILL_CONFIG[skill_id]["skill_type"]
    skill = next((row for row in mimir["skill"] if row["skill_id"] == skill_id), None)
    return skill_type, 0 if skill is None else skill["skill_level"]


class _CounterRng:
    """Versioned SHA-256 counter stream with unbiased u64 range reduction."""

    def __init__(self, seed_hex: str):
        self._seed = bytes.fromhex(seed_hex)
        self._counter = 0

    def below(self, upper: int) -> int:
        if type(upper) is not int or upper <= 0:
            _fail("rng-range-invalid")
        space = 1 << 64
        limit = space - (space % upper)
        while True:
            material = (rules.RNG_DOMAIN.encode("ascii") + b"\x00" + self._seed +
                        self._counter.to_bytes(8, "big"))
            self._counter += 1
            sample = int.from_bytes(hashlib.sha256(material).digest()[:8], "big")
            if sample < limit:
                return sample % upper


def _draw_event(area_id: int, seed: str) -> int:
    area = rules.AREA_CONFIG[area_id]
    rng = _CounterRng(seed)
    if rng.below(100) >= area["event_probability"]:
        return 0
    pool = area["event"]
    return pool[rng.below(len(pool))]


def _reward_items(area_id: int, mimir: dict, hours: int, event_id: int) -> dict[int, int]:
    area = rules.AREA_CONFIG[area_id]
    mimir_id = mimir["mimir_id"]
    bonuses: dict[int, int] = {}
    inborn = rules.INBORN_CONFIG[mimir_id]
    if inborn["area_id"] == area_id:
        for item_id, _per_hour in area["reward"]:
            bonuses[item_id] = bonuses.get(item_id, 0) + inborn["percent"]

    skill_type, skill_level = _mimir_skill_level(mimir)
    if hours > 8 and skill_level > 0:
        effect = rules.SKILL_CONFIG[rules.MEOW_CONFIG[mimir_id]["skill_id"]]["effect"]
        percent = effect[skill_level - 1]
        for item_id in rules.SKILL_TYPE_ITEMS.get(skill_type, frozenset()):
            bonuses[item_id] = bonuses.get(item_id, 0) + percent

    event = rules.EVENT_CONFIG.get(event_id)
    if event is not None:
        for item_id in rules.EVENT_TYPE_ITEMS.get(event["effect_type"], frozenset()):
            bonuses[item_id] = bonuses.get(item_id, 0) + event["percent"]

    result = {}
    for item_id, per_hour in area["reward"]:
        amount = per_hour * hours * (100 + bonuses.get(item_id, 0)) // 100
        if not _uint(amount, minimum=1):
            _fail("reward-overflow")
        result[item_id] = amount
    return result


class Projector:
    """Clone and replay station intents using the pinned local approximation."""

    def __init__(self, values: object):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        clock = values.get(10503) if type(values) is dict else None
        timestamp = clock.get("timestamp") if type(clock) is dict else None
        if _uint(timestamp, minimum=1):
            self._last_timestamp = timestamp
            self._daily_key, self._weekly_key = _logical_period_keys(timestamp)
        else:
            self._last_timestamp = None
            self._daily_key = None
            self._weekly_key = None
        self._response = {"result": 0}

    def _candidate_provider(self, values: object) -> dict:
        provider = self._provider
        if provider is None:
            provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        if type(provider) is not dict:
            _fail("provider-missing")
        candidate = deepcopy(provider)
        _provider_rows(candidate)
        return candidate

    def _advance_inplace(self, timestamp: int) -> None:
        if not _uint(timestamp, minimum=1) or self._last_timestamp is None:
            _fail("clock-provider-missing")
        if timestamp < self._last_timestamp:
            _fail("time-regressed")
        if self._provider is None:
            _fail("provider-missing")
        _provider_rows(self._provider)
        day_key, week_key = _logical_period_keys(timestamp)
        if self._daily_key != day_key:
            self._provider["daily_time"] = 0
        if self._weekly_key != week_key:
            self._provider["weekly_time"] = 0
            self._provider["weekly_reward_state"] = 0
            self._provider["weekly_scene_open"] = 0
        self._daily_key, self._weekly_key = day_key, week_key
        self._last_timestamp = timestamp

    def advance(self, timestamp: int) -> None:
        """Apply period resets only; existing exploration queues remain intact."""
        trial = deepcopy(self)
        trial._advance_inplace(timestamp)
        self._provider = trial._provider
        self._last_timestamp = trial._last_timestamp
        self._daily_key, self._weekly_key = trial._daily_key, trial._weekly_key

    def _preview(
        self, transaction: object, own: object, values: object,
        balances: dict | None = None, sources: dict | None = None,
        *, shared: bool = False,
    ) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        trial = copy(self)
        trial._response = deepcopy(self._response)
        provider = trial._candidate_provider(values)
        queue, area_rows, mimir_rows = _provider_rows(provider)
        if trial._last_timestamp is None:
            _fail("clock-provider-missing")
        trial._provider = provider
        trial._advance_inplace(transaction["timestamp"])
        queue, area_rows, mimir_rows = _provider_rows(trial._provider)
        own_candidate = own if shared else deepcopy(own)
        costs: dict[int, int] = {}
        refunds: dict[int, int] = {}
        request, kind = transaction["request"], transaction["kind"]

        experience = _exploration_experience(values, balances, sources)
        level_id = _exploration_level(experience)
        level = rules.LEVEL_CONFIG[level_id]
        if kind == "station_weekly_reward":
            weekly_time = provider["weekly_time"]
            if (not _uint(weekly_time, minimum=1, maximum=7) or
                    provider["weekly_reward_state"] != 0):
                _fail("weekly-reward-unavailable")
            multiplier = rules.WEEKLY_TIME_MULTIPLIERS[weekly_time]
            refunds = {
                item_id: amount * multiplier
                for item_id, amount in rules.WEEKLY_REWARD_CONFIG[level_id]
            }
            if any(not _uint(amount, minimum=1) for amount in refunds.values()):
                _fail("weekly-reward-overflow")
            provider["weekly_reward_state"] = 1
            trial._response = {
                "result": 0,
                "reward_list": [
                    {"id": item_id, "num": amount}
                    for item_id, amount in refunds.items()
                ],
            }
        elif kind in ("station_skill", "station_unlock"):
            mimir_id = request["mimir_id"]
            config = rules.MEOW_CONFIG[mimir_id]
            if kind == "station_unlock":
                if mimir_id in mimir_rows:
                    _fail("mimir-already-unlocked")
                if mimir_id not in level["meow"]:
                    _fail("mimir-level-locked")
                if any(item_id != rules.TOTAL_EXPLORE_C_ITEM_ID or
                       provider["total_explore_c"] < required
                       for item_id, required in rules.MEOW_UNLOCK_CONDITIONS[mimir_id]):
                    _fail("mimir-condition-locked")
                costs = dict(config["unlock_consume"])
                provider["mimir"].append({"mimir_id": mimir_id, "skill": [
                    {"skill_id": config["skill_id"], "skill_level": 1},
                ]})
            else:
                mimir = mimir_rows.get(mimir_id)
                if mimir is None:
                    _fail("mimir-locked")
                if any(row["mimir_id"] == mimir_id for row in queue):
                    _fail("mimir-already-exploring")
                skills = [row for row in mimir["skill"]
                          if row["skill_id"] == request["skill_id"]]
                if len(skills) != 1:
                    _fail("mimir-skill-missing")
                skill = skills[0]
                current_level = skill["skill_level"]
                levels = rules.SKILL_UP_COSTS[request["skill_id"]]
                if not 1 <= current_level <= len(levels):
                    _fail("mimir-skill-max-or-invalid")
                costs = dict(levels[current_level - 1])
                skill["skill_level"] += 1
            trial._response = {"result": 0}
        elif kind == "station_dispatch":
            area_id = request["area_id"]
            mimir_id, hours = request["mimir_id"], request["hour_time"]
            if area_id not in level["area"]:
                _fail("area-locked")
            if mimir_id not in level["meow"] or mimir_id not in mimir_rows:
                _fail("mimir-locked")
            if len(queue) >= level["amount"]:
                _fail("queue-capacity")
            if area_id in area_rows:
                _fail("area-already-exploring")
            if any(row["mimir_id"] == mimir_id for row in queue):
                _fail("mimir-already-exploring")
            if hours > level["time"]:
                _fail("hour-time-locked")
            start_time = transaction["timestamp"]
            stop_time = start_time + hours * 3600
            if not _uint(stop_time, minimum=1):
                _fail("stop-time-overflow")
            queue.append({
                "area_id": area_id,
                "mimir_id": mimir_id,
                "start_time": start_time,
                "stop_time": stop_time,
                "target_explore_hour": hours,
                # Client trace exposes these as display-only timeline rows.
                "explore_event": [],
            })
            trial._response = {"result": 0}
        else:
            area_id = request["area_id"]
            row = area_rows.get(area_id)
            if row is None:
                _fail("queue-not-found")
            if transaction["timestamp"] < row["stop_time"]:
                _fail("queue-not-finished")
            mimir = mimir_rows.get(row["mimir_id"])
            if mimir is None:
                _fail("finish-mimir-unavailable")
            event_id = _draw_event(area_id, transaction["rng_seed"])
            refunds = _reward_items(area_id, mimir, row["target_explore_hour"], event_id)
            queue.remove(row)
            if provider["daily_time"] >= _UINT32_MAX:
                _fail("daily-counter-overflow")
            provider["daily_time"] += 1
            if provider["daily_time"] == 1:
                if provider["weekly_time"] >= 7:
                    _fail("weekly-counter-overflow")
                provider["weekly_time"] += 1
            explore_currency = refunds.get(rules.TOTAL_EXPLORE_C_ITEM_ID, 0)
            if provider["total_explore_c"] > _UINT32_MAX - explore_currency:
                _fail("total-explore-overflow")
            provider["total_explore_c"] += explore_currency
            trial._response = {
                "result": 0,
                "event_id": event_id,
                "reward_list": [
                    {"id": item_id, "num": amount}
                    for item_id, amount in sorted(refunds.items())
                ],
            }

        trial._provider = provider
        return trial, own_candidate, costs, refunds

    def preview(
        self, transaction: object, own: object, values: object,
        *, shared: bool = False,
    ) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        return self._preview(transaction, own, values, shared=shared)

    @staticmethod
    def _inventory_candidates(
        costs: dict[int, int], rewards: dict[int, int], values: dict,
        balances: dict, sources: dict,
    ) -> tuple[dict[int, int], dict[int, int]]:
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        next_balances, next_sources = dict(balances), dict(sources)
        for delta_items, is_reward in ((costs, False), (rewards, True)):
            for item_id, amount in sorted(delta_items.items()):
                expected_source = rules.INVENTORY_ITEM_SOURCES.get(item_id)
                source_provider = values.get(expected_source) if expected_source is not None else None
                if (expected_source is None or not _uint(amount, minimum=1) or
                        type(source_provider) is not dict or
                        type(source_provider.get("currency_list")) is not list):
                    _fail("inventory-source-invalid")
                current = next_balances.get(item_id, 0)
                if not _uint(current):
                    _fail("inventory-value-invalid")
                source = next_sources.get(item_id)
                if item_id in next_balances and source != expected_source:
                    _fail("inventory-source-conflict")
                if item_id not in next_balances and source is not None and source != expected_source:
                    _fail("inventory-source-conflict")
                if not is_reward:
                    if current < amount:
                        _fail("inventory-insufficient")
                    updated = current - amount
                else:
                    if current > _UINT32_MAX - amount:
                        _fail("inventory-overflow")
                    updated = current + amount
                next_balances[item_id] = updated
                next_sources[item_id] = expected_source
        return next_balances, next_sources

    def apply(
        self, transaction: object, own: dict, values: dict,
        balances: dict, sources: dict,
    ) -> list[dict]:
        """Commit station, account and wallet candidates only after all checks."""
        if own is balances or own is sources:
            _fail("inventory-invalid")
        trial, own_candidate, costs, refunds = self._preview(
            transaction, own, values, balances, sources, shared=True,
        )
        next_balances, next_sources = self._inventory_candidates(
            costs, refunds, values, balances, sources,
        )
        self._provider = trial._provider
        self._last_timestamp = trial._last_timestamp
        self._daily_key, self._weekly_key = trial._daily_key, trial._weekly_key
        self._response = deepcopy(trial._response)
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return [{"id": item_id, "num": amount}
                for item_id, amount in sorted(refunds.items())]

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def allowed_targets(values: object) -> dict[str, set[int]]:
    """Expose only configured areas when station and own-account seeds exist."""
    if (type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict or
            type(values.get(14009)) is not dict):
        return {}
    result = {kind: set() for kind in TRANSACTION_KINDS}
    try:
        _provider_rows(values[PROVIDER_COMMAND])
    except ValueError:
        return result
    areas = set(rules.AREA_CONFIG)
    result["station_dispatch"] = set(areas)
    result["station_finish"] = set(areas)
    result["station_weekly_reward"] = {1}
    result["station_skill"] = set(rules.MEOW_CONFIG)
    result["station_unlock"] = set(rules.MEOW_CONFIG)
    return result
