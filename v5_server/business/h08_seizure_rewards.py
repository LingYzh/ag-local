"""Atomic, fixed-config reward claims for equip seizure."""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone

from v5_server.business import h08_seizure_rules as rules
from v5_server.network.battle_report import BattleReport


PROVIDER_COMMAND = 35011
LOCAL_SCHEDULE_SEED_KEY = -83
TRANSACTION_KINDS = frozenset({"seizure_reward", "seizure_battle_result"})
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = True
RULES_SHA256 = rules.RULES_SHA256
_UINT32_MAX = 0xFFFFFFFF
_COLLECTION_TARGET = 1
_UTC8 = timezone(timedelta(seconds=rules.UTC8_OFFSET_SECONDS))
_UNIX_DAY = date(1970, 1, 1)
_STAGE_EPOCH = (date(2026, 1, 1) - _UNIX_DAY).days
_AFFIX_EPOCH = (date(2026, 1, 5) - _UNIX_DAY).days
_DAY_SECONDS = rules.WEEK_SECONDS // 7
_SOURCE_FIELDS = {15009: "currency_list", 17009: "material_list"}

RPC_SPECS = {
    35014: ("seizure_reward", "p35_pb.cs_35014", "p35_pb.sc_35015",
            {"id_list"}, {"id_list"}),
}


def _fail(code: str) -> None:
    raise ValueError(f"seizure-reward-{code}")


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _uint64(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= 0xFFFF_FFFF_FFFF_FFFF


def _logical_score_day(timestamp: int) -> int:
    """Return the logical UTC+8 day whose boundary is 05:00."""
    return (timestamp + rules.SCORE_DAY_SHIFT_SECONDS) // 86400


def _challenge_rate_for_day(day: int) -> float:
    # Unix logical day 0 was Thursday (ISO weekday 4).
    iso_weekday = ((day + 3) % 7) + 1
    return (rules.WEEKEND_CHALLENGE_RATE if iso_weekday in (6, 7)
            else rules.WEEKDAY_CHALLENGE_RATE)


def _local_schedule(day: int) -> dict:
    """APC 5.0.5 stage and affix rotations using the fixed UTC+8 score day."""
    week, weekday = divmod(day - _AFFIX_EPOCH, 7)
    period = 0 if weekday < 3 else 1 if weekday < 5 else 2
    element = (week * 3 + period) % 8
    next_affix_day = day - weekday + (3, 5, 7)[period]
    return {
        "stage_id": rules.SUPPORTED_STAGE_IDS[(day - _STAGE_EPOCH) % len(rules.SUPPORTED_STAGE_IDS)],
        "affix_info": {
            "affix_id_list": [9201 + element, 9215 + element],
            "refresh_timestamp": next_affix_day * _DAY_SECONDS - rules.SCORE_DAY_SHIFT_SECONDS,
        },
    }


def fresh_provider(timestamp: int) -> dict:
    if not _uint(timestamp, minimum=1):
        _fail("timestamp-invalid")
    day = _logical_score_day(timestamp)
    weekday = (day + 3) % 7
    next_reset_day = day + ((rules.WEEKLY_RESET_WEEKDAY - weekday) % 7 or 7)
    return _validated_provider({
        **_local_schedule(day),
        "challenge_rate": _challenge_rate_for_day(day),
        "today_max_score": 0,
        "sum_score": 0,
        "refresh_timestamp": next_reset_day * _DAY_SECONDS - rules.SCORE_DAY_SHIFT_SECONDS,
        "got_reward_id_list": [],
    })


def _score_for_wave(wave_index: int, day: int) -> int | None:
    base = rules.SCORE_PER_WAVE * wave_index
    iso_weekday = ((day + 3) % 7) + 1
    numerator, denominator = (6, 5) if iso_weekday in (6, 7) else (1, 1)
    score, remainder = divmod(base * numerator, denominator)
    if remainder or score > _UINT32_MAX:
        return None
    return score


def _normalized_score_request(request: object) -> dict | None:
    fields = {"battle_id", "wave_index", "elapsed_ms", "outcome"}
    if type(request) is not dict or set(request) != fields:
        return None
    battle_id = request["battle_id"]
    wave_index = request["wave_index"]
    elapsed_ms = request["elapsed_ms"]
    outcome = request["outcome"]
    if (not _uint64(battle_id, minimum=1) or not _uint(wave_index)
            or wave_index > _UINT32_MAX // rules.SCORE_PER_WAVE
            or not _uint(elapsed_ms) or type(outcome) is not int or outcome not in (1, 2, 3)
            or (outcome == 1 and wave_index == 0)):
        return None
    return {"battle_id": battle_id, "wave_index": wave_index,
            "elapsed_ms": elapsed_ms, "outcome": outcome}


def _score_response(score: int, provider: dict) -> dict[str, int | bool]:
    return {"score": score, "today_max_score": provider["today_max_score"],
            "sum_score": provider["sum_score"], "is_valid": True}


def _normalized_ids(value: object) -> list[int] | None:
    if type(value) is not list or not value or len(value) > len(rules.REWARD_RULES):
        return None
    seen = set()
    result = []
    for reward_id in value:
        if (not _uint(reward_id, minimum=1) or reward_id not in rules.REWARD_RULES
                or reward_id in seen):
            return None
        seen.add(reward_id)
        result.append(reward_id)
    return result


def _normalized_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    _kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if set(request) - fields or not (fields - repeated).issubset(request):
        return None
    normalized = dict(request)
    for field in repeated:
        normalized.setdefault(field, [])
    ids = _normalized_ids(normalized["id_list"])
    if ids is None:
        return None
    normalized["id_list"] = ids
    return normalized


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if type(transaction) is not dict or set(transaction) != fields:
        _fail("intent-invalid")
    kind, target_id, items, timestamp, request = (
        transaction["kind"], transaction["target_id"], transaction["items"],
        transaction["timestamp"], transaction["request"],
    )
    if kind == "seizure_battle_result":
        normalized = _normalized_score_request(request)
        if (normalized is None or normalized != request
                or type(target_id) is not int or target_id not in rules.SUPPORTED_STAGE_IDS
                or type(items) is not list or items != []
                or not _uint(timestamp, minimum=1)):
            _fail("score-intent-invalid")
        return
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    normalized = _normalized_request(command, request)
    if (command is None or normalized is None or normalized != request
            or type(target_id) is not int or target_id != _COLLECTION_TARGET
            or type(items) is not list or items != [] or not _uint(timestamp, minimum=1)):
        _fail("intent-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    return {
        "kind": RPC_SPECS[command][0],
        "target_id": _COLLECTION_TARGET,
        "items": [],
        "timestamp": now,
        "request": deepcopy(normalized),
    }


def make_score_transaction(report: BattleReport, now: int, *,
                           stage_id: int = rules.DEFAULT_SCORE_STAGE_ID) -> dict | None:
    """Create a persisted score intent from a server-bound parsed result."""
    if (type(report) is not BattleReport or not _uint(now, minimum=1)
            or type(stage_id) is not int or stage_id not in rules.SUPPORTED_STAGE_IDS):
        return None
    request = _normalized_score_request({
        "battle_id": report.battle_id,
        "wave_index": report.seizure_wave_index,
        "elapsed_ms": report.elapsed_ms,
        "outcome": report.outcome,
    })
    if request is None or _score_for_wave(request["wave_index"],
                                          _logical_score_day(now)) is None:
        return None
    transaction = {
        "kind": "seizure_battle_result",
        "target_id": stage_id,
        "items": [],
        "timestamp": now,
        "request": request,
    }
    validate_intent(transaction)
    return transaction


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
        return {kind: set() for kind in TRANSACTION_KINDS}
    provider = values[PROVIDER_COMMAND]
    result = {kind: set() for kind in TRANSACTION_KINDS}
    result["seizure_reward"] = {_COLLECTION_TARGET}
    if values.get(LOCAL_SCHEDULE_SEED_KEY) is True:
        result["seizure_battle_result"] = set(rules.SUPPORTED_STAGE_IDS)
    elif (type(provider.get("stage_id")) is int
            and provider["stage_id"] in rules.SUPPORTED_STAGE_IDS):
        result["seizure_battle_result"] = {provider["stage_id"]}
    return result


def _is_reset_anchor(timestamp: object) -> bool:
    if not _uint(timestamp, minimum=1):
        return False
    try:
        local = datetime.fromtimestamp(timestamp, _UTC8)
    except (OverflowError, OSError, ValueError):
        return False
    return (local.weekday() == rules.WEEKLY_RESET_WEEKDAY
            and local.hour == rules.WEEKLY_RESET_HOUR_UTC8
            and local.minute == rules.WEEKLY_RESET_MINUTE
            and local.second == 0 and local.microsecond == 0)


def _validated_provider(value: object) -> dict:
    if type(value) is not dict:
        _fail("provider-missing")
    provider = deepcopy(value)
    if (not _uint(provider.get("sum_score"))
            or not _is_reset_anchor(provider.get("refresh_timestamp"))):
        _fail("provider-clock-or-score-invalid")
    if "today_max_score" in provider and not _uint(provider["today_max_score"]):
        _fail("provider-score-invalid")
    got = provider.get("got_reward_id_list", [])
    if (type(got) is not list
            or any(not _uint(reward_id, minimum=1) or reward_id not in rules.REWARD_RULES
                   for reward_id in got)
            or len(got) != len(set(got))):
        _fail("provider-claims-invalid")
    provider["got_reward_id_list"] = list(got)
    return provider


def _advance_provider_clock(value: object, timestamp: int) -> dict:
    """Advance an evidenced Thursday 05:00 UTC+8 anchor without guessing a clock."""
    if not _uint(timestamp, minimum=1):
        _fail("timestamp-invalid")
    provider = _validated_provider(value)
    deadline = provider["refresh_timestamp"]
    if timestamp < deadline - rules.WEEK_SECONDS:
        _fail("provider-clock-stale")
    if timestamp >= deadline:
        periods = (timestamp - deadline) // rules.WEEK_SECONDS + 1
        next_deadline = deadline + periods * rules.WEEK_SECONDS
        if not _uint(next_deadline, minimum=1) or not _is_reset_anchor(next_deadline):
            _fail("provider-clock-overflow")
        provider["refresh_timestamp"] = next_deadline
        provider["sum_score"] = 0
        provider["got_reward_id_list"] = []
        if "today_max_score" in provider:
            provider["today_max_score"] = 0
    return provider


def _advance_score_clock(value: object, timestamp: int, score_day: int | None,
                         *, require_score_day: bool) -> tuple[dict, int | None]:
    """Apply weekly and UTC+8 daily resets to one shared seizure projector."""
    if not _uint(timestamp, minimum=1):
        _fail("timestamp-invalid")
    old_anchor = value.get("refresh_timestamp") if type(value) is dict else None
    provider = _advance_provider_clock(value, timestamp)
    if provider["refresh_timestamp"] != old_anchor:
        # The weekly anchor proves the daily maximum and cumulative score reset.
        score_day = None

    daily_max = provider.get("today_max_score")
    if daily_max is not None and not _uint(daily_max):
        _fail("provider-score-invalid")
    current_day = _logical_score_day(timestamp)
    if score_day is None:
        if daily_max == 0:
            # A zero record has no historical high to misattribute. The
            # validated weekly refresh anchor bounds this initialization.
            score_day = current_day
        elif require_score_day:
            _fail("score-day-unavailable")
    elif current_day < score_day:
        _fail("score-clock-stale")
    elif current_day > score_day:
        if daily_max is None:
            if require_score_day:
                _fail("provider-daily-score-missing")
        else:
            provider["today_max_score"] = 0
        score_day = current_day

    provider["challenge_rate"] = _challenge_rate_for_day(current_day)
    if require_score_day and (score_day != current_day or
                              not _uint(provider.get("today_max_score"))):
        _fail("score-day-unavailable")
    return provider, score_day


def _reward_list(reward_ids: list[int]) -> list[dict[str, int]]:
    totals: dict[int, int] = {}
    for reward_id in reward_ids:
        for item_id, amount in rules.REWARD_RULES[reward_id]["items"]:
            totals[item_id] = totals.get(item_id, 0) + amount
    return [{"id": item_id, "num": totals[item_id]} for item_id in sorted(totals)]


def validate_response(command: int, request: object, response_values: object) -> bool:
    normalized = _normalized_request(command, request)
    if (normalized is None or type(response_values) is not dict
            or set(response_values) != {"result", "reward_list"}
            or type(response_values.get("result")) is not int
            or response_values["result"] != 0):
        return False
    actual = response_values.get("reward_list")
    if type(actual) is not list:
        return False
    for row in actual:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"), minimum=1)):
            return False
    return actual == _reward_list(normalized["id_list"])


def failure_response(command: int, request: object, result: int) -> dict:
    code = result if _uint(result, minimum=1) else 2
    return {"result": code, "reward_list": []}


def _validate_inventory_route(values: dict, item_id: int) -> int:
    source = rules.ITEM_SOURCES.get(item_id)
    field = _SOURCE_FIELDS.get(source)
    provider = values.get(source) if source is not None else None
    if type(provider) is not dict or type(provider.get(field)) is not list:
        _fail("inventory-provider-missing")
    return source


class Projector:
    def __init__(self, values: object):
        self._provider = (deepcopy(values.get(PROVIDER_COMMAND))
                          if type(values) is dict else None)
        clock = values.get(10503) if type(values) is dict else None
        seed_timestamp = clock.get("timestamp") if type(clock) is dict else None
        self._score_day = (_logical_score_day(seed_timestamp)
                           if _uint(seed_timestamp, minimum=1) else None)
        self._settled_battles: dict[int, tuple[int, int, int, int]] = {}
        self._response: dict = {"result": 0, "reward_list": []}

    def advance(self, now: int, *, local_schedule: bool = False) -> None:
        """Advance detached weekly/daily score metadata to the observation clock."""
        self._provider, self._score_day = _advance_score_clock(
            self._provider, now, self._score_day, require_score_day=False,
        )
        if local_schedule:
            self._provider.update(_local_schedule(_logical_score_day(now)))

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        battle_result = transaction["kind"] == "seizure_battle_result"
        timestamp = transaction["timestamp"]
        provider, score_day = _advance_score_clock(
            source, timestamp, self._score_day, require_score_day=battle_result,
        )
        if values.get(LOCAL_SCHEDULE_SEED_KEY) is True:
            provider.update(_local_schedule(_logical_score_day(timestamp)))
        if battle_result:
            if (type(provider.get("stage_id")) is not int
                    or provider["stage_id"] not in rules.SUPPORTED_STAGE_IDS
                    or transaction["target_id"] != provider["stage_id"]):
                _fail("score-stage-mismatch")
            request = transaction["request"]
            battle_id = request["battle_id"]
            signature = (request["wave_index"], request["elapsed_ms"],
                         request["outcome"], transaction["timestamp"])
            previous = self._settled_battles.get(battle_id)
            if previous is not None:
                _fail("score-battle-conflicting" if previous != signature
                      else "score-battle-duplicate")
            # The cap preserves the legacy JSON projector's bounded in-memory
            # compatibility path. SQLite stores this ledger in a persistent
            # keyed index, so its lifetime count is not a gameplay limit.
            if (type(self._settled_battles) is dict
                    and len(self._settled_battles) >= rules.SCORE_SETTLED_BATTLE_LIMIT):
                _fail("score-battle-ledger-limit")
            score = _score_for_wave(request["wave_index"], score_day)
            if score is None:
                _fail("score-overflow")
            daily_max = provider["today_max_score"]
            increment = max(0, score - daily_max)
            if provider["sum_score"] > _UINT32_MAX - increment:
                _fail("score-weekly-sum-overflow")
            provider["today_max_score"] = max(daily_max, score)
            provider["sum_score"] += increment
            trial = deepcopy(self)
            trial._provider = provider
            trial._score_day = score_day
            if type(self._settled_battles) is dict:
                trial._settled_battles = dict(self._settled_battles)
            else:
                from v5_server.business.h09_runtime_state import copy_index
                trial._settled_battles = copy_index(self._settled_battles)
            trial._settled_battles[battle_id] = signature
            trial._response = _score_response(score, provider)
            own_candidate = own if shared else deepcopy(own)
            return trial, own_candidate, {}, {}

        request_ids = transaction["request"]["id_list"]
        claimed = set(provider["got_reward_id_list"])
        if any(reward_id in claimed for reward_id in request_ids):
            _fail("already-claimed")
        score = provider["sum_score"]
        if any(score < rules.REWARD_RULES[reward_id]["need"] for reward_id in request_ids):
            _fail("score-insufficient")
        rewards = _reward_list(request_ids)
        provider["got_reward_id_list"].extend(request_ids)
        trial = deepcopy(self)
        trial._provider = provider
        trial._score_day = score_day
        trial._response = {"result": 0, "reward_list": rewards}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict[str, int]]:
        if (type(transaction) is dict
                and transaction.get("kind") == "seizure_battle_result"):
            if (type(balances) is not dict or type(sources) is not dict
                    or type(values) is not dict):
                _fail("score-projection-invalid")
            trial, _own_candidate, costs, refunds = self.preview(
                transaction, own, values, shared=True,
            )
            if costs or refunds:
                _fail("unexpected-cost")
            self._provider = trial._provider
            self._score_day = trial._score_day
            self._settled_battles = trial._settled_battles
            self._response = trial._response
            return []
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources or type(values) is not dict):
            _fail("inventory-invalid")
        trial, _own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        next_balances = deepcopy(balances)
        next_sources = deepcopy(sources)
        rewards = deepcopy(trial._response["reward_list"])
        for row in rewards:
            item_id, amount = row["id"], row["num"]
            expected_source = _validate_inventory_route(values, item_id)
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("inventory-source-missing")
            if has_source:
                source = next_sources[item_id]
                if type(source) is not int or source != expected_source:
                    _fail("inventory-source-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or current > _UINT32_MAX - amount:
                _fail("inventory-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = expected_source
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._provider = trial._provider
        self._score_day = trial._score_day
        self._settled_battles = trial._settled_battles
        self._response = trial._response
        return rewards

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
