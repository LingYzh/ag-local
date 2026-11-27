"""Atomic local replay for the 52022 hero-race collection reward claim."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_race_collect_rules as rules


PROVIDER_COMMAND = 52025
DEPENDENCY_PROVIDER_COMMANDS = (14009,)
REPLAY_KEY = "h08_race_collect"
TRANSACTION_KINDS = frozenset({"race_collect_reward"})
RPC_SPECS = {
    52022: ("race_collect_reward", "p52_pb.cs_52022", "p52_pb.sc_52023",
            {"collect_info_list"}, {"collect_info_list"}),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = False

_UINT32_MAX = 0xFFFFFFFF
_TARGET_ID = 1
_MAX_PROVIDER_RACES = 128

RULES_DOCUMENT = {
    "race_collect_rules_sha256": rules.RULES_SHA256,
    "transaction_kind": "race_collect_reward",
    "provider_state": "52025.hero_race_collect",
    "hero_qualification": "unlocked 14009 hero ids joined to frozen HeroCfg.race",
    "batch_atomicity": rules.RULES_DOCUMENT["batch_policy"],
    "reward_inventory": "shared absolute inventory projection; preserve item namespaces and uint32 overflow checks",
    "response": "52023 result/item_list only; shared boundary emits absolute 17023 first",
    "notifications": "no 52025 or 14007 push; client callback updates claim flag from request",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("race-collect-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return type(value) is int and (1 if positive else 0) <= value <= _UINT32_MAX


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS or type(request) is not dict
            or set(request) != {"collect_info_list"}):
        return None
    rows = request["collect_info_list"]
    if type(rows) is not list or not 1 <= len(rows) <= len(rules.REWARDS):
        return None
    seen_races: set[int] = set()
    total_claims = 0
    normalized_rows = []
    for row in rows:
        if type(row) is not dict or set(row) != {"race_type", "cnt_list"}:
            return None
        race, counts = row["race_type"], row["cnt_list"]
        if (not _uint(race, positive=True) or race not in rules.REWARDS
                or race in seen_races or type(counts) is not list or not counts):
            return None
        configured = rules.REWARDS[race]
        if (any(not _uint(cnt, positive=True) or cnt not in configured for cnt in counts)
                or len(counts) != len(set(counts))):
            return None
        seen_races.add(race)
        total_claims += len(counts)
        if total_claims > rules.MAX_BATCH_CLAIMS:
            return None
        normalized_rows.append({"race_type": race, "cnt_list": list(counts)})
    return {"collect_info_list": normalized_rows}


def _request_claims(request: dict) -> list[tuple[int, int]]:
    return [(row["race_type"], cnt)
            for row in request["collect_info_list"] for cnt in row["cnt_list"]]


def _client_reward_list(claims: list[tuple[int, int]]) -> list[dict[str, int]]:
    return [
        {"id": item_id, "num": amount}
        for race, cnt in claims
        for item_id, amount in rules.REWARDS[race][cnt]
    ]


def _reward_totals(reward_list: list[dict[str, int]]) -> dict[int, int]:
    totals: dict[int, int] = {}
    for row in reward_list:
        item_id, amount = row["id"], row["num"]
        totals[item_id] = totals.get(item_id, 0) + amount
        if totals[item_id] > _UINT32_MAX:
            _fail("reward-overflow")
    return totals


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "race_collect_reward"
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != _TARGET_ID
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    normalized = _normalized_request(52022, transaction.get("request"))
    if normalized is None or normalized != transaction["request"]:
        _fail("request-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    transaction = {
        "kind": "race_collect_reward",
        "target_id": _TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    validate_intent(transaction)
    return transaction


def _read_provider(value: object) -> tuple[dict, list[dict], dict[int, dict]]:
    if type(value) is not dict or type(value.get("hero_race_collect")) is not list:
        _fail("authoritative-provider-missing")
    provider = deepcopy(value)
    rows = provider["hero_race_collect"]
    if len(rows) > _MAX_PROVIDER_RACES:
        _fail("provider-list-too-long")
    by_race: dict[int, dict] = {}
    for row in rows:
        if type(row) is not dict:
            _fail("provider-row-invalid")
        race, counts = row.get("race_type"), row.get("cnt_list")
        if (not _uint(race, positive=True) or type(counts) is not list
                or race in by_race
                or any(not _uint(cnt, positive=True) for cnt in counts)
                or len(counts) != len(set(counts))):
            _fail("provider-row-invalid")
        by_race[race] = row
    return provider, rows, by_race


def _owned_race_counts(own: object) -> dict[int, int]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("hero-state-unavailable")
    rows = own["hero_info_list"]
    if len(rows) > 4096:
        _fail("hero-list-too-long")
    counts = {race: 0 for race in rules.REWARDS}
    seen_heroes: set[int] = set()
    for row in rows:
        if type(row) is not dict:
            _fail("hero-row-invalid")
        unlock = row.get("unlock")
        if type(unlock) is not int or unlock not in (0, 1):
            _fail("hero-unlock-invalid")
        if unlock != 1:
            continue
        base = row.get("hero_base_info")
        if type(base) is not dict or not _uint(base.get("id"), positive=True):
            _fail("hero-base-invalid")
        hero_id = base["id"]
        if hero_id in seen_heroes:
            _fail("hero-duplicate-id")
        seen_heroes.add(hero_id)
        race = rules.HERO_RACE.get(hero_id)
        if race not in rules.REWARDS:
            _fail("hero-config-unavailable")
        counts[race] += 1
    return counts


def _qualified_claims(own: object, request: dict,
                      claimed_by_race: dict[int, dict]) -> list[tuple[int, int]]:
    counts = _owned_race_counts(own)
    claims = _request_claims(request)
    for race, cnt in claims:
        if cnt in claimed_by_race.get(race, {}).get("cnt_list", []):
            _fail("already-claimed")
        if counts[race] < cnt:
            _fail("heroes-insufficient")
    return claims


def _mark_claimed(provider: dict, rows: list[dict], by_race: dict[int, dict],
                  claims: list[tuple[int, int]]) -> None:
    for race, cnt in claims:
        row = by_race.get(race)
        if row is None:
            row = {"race_type": race, "cnt_list": []}
            rows.append(row)
            by_race[race] = row
        row["cnt_list"].append(cnt)
    provider["hero_race_collect"] = rows


def _validate_inventory_route(values: dict, item_id: int) -> int:
    provider_id = rules.ITEM_SOURCES.get(item_id)
    field = rules.SOURCE_FIELDS.get(provider_id)
    provider = values.get(provider_id) if provider_id is not None else None
    if type(provider) is not dict or type(provider.get(field)) is not list:
        _fail("inventory-provider-missing")
    rows = provider[field]
    matches = [row for row in rows
               if type(row) is dict and row.get("id") == item_id]
    if len(matches) > 1:
        _fail("inventory-item-duplicate")
    if matches:
        row = matches[0]
        if (not _uint(row.get("id"), positive=True)
                or not _uint(row.get("num"))
                or (provider_id == 15009 and set(row) not in
                    ({"id", "num"}, {"id", "num", "time_valid"}))
                or ("time_valid" in row and
                    (type(row["time_valid"]) is not int or row["time_valid"] != 0))):
            _fail("inventory-item-not-permanent")
    return provider_id


def _grant_rewards(values: dict, balances: dict, sources: dict,
                   reward_list: list[dict[str, int]]) -> tuple[dict, dict]:
    next_balances, next_sources = dict(balances), dict(sources)
    for item_id, amount in sorted(_reward_totals(reward_list).items()):
        expected_source = _validate_inventory_route(values, item_id)
        has_balance, has_source = item_id in next_balances, item_id in next_sources
        if has_balance != has_source:
            _fail("inventory-source-missing")
        if has_source and next_sources[item_id] != expected_source:
            _fail("inventory-source-conflict")
        current = next_balances.get(item_id, 0)
        if not _uint(current) or current > _UINT32_MAX - amount:
            _fail("inventory-overflow")
        next_balances[item_id] = current + amount
        next_sources[item_id] = expected_source
    return next_balances, next_sources


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {"race_collect_reward": set()}
    try:
        _read_provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return {"race_collect_reward": set()}
    return {"race_collect_reward": {_TARGET_ID}}


def validate_response(command: int, request: object, response_values: object) -> bool:
    normalized = _normalized_request(command, request)
    if (normalized is None or type(response_values) is not dict
            or set(response_values) != {"result", "item_list"}
            or type(response_values.get("result")) is not int
            or response_values["result"] != 0
            or type(response_values.get("item_list")) is not list):
        return False
    expected = _client_reward_list(_request_claims(normalized))
    actual = response_values["item_list"]
    if any(type(row) is not dict or set(row) != {"id", "num"}
           or not _uint(row.get("id"), positive=True)
           or not _uint(row.get("num"), positive=True) for row in actual):
        return False
    return actual == expected


def failure_response(command: int, request: object, result: int) -> dict:
    code = result if _uint(result, positive=True) else 2
    return {"result": code, "item_list": []}


class Projector:
    """Replay 52022 against the captured 52025 claimed-count state."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._response = {"result": 0, "item_list": []}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        provider, rows, by_race = _read_provider(
            self._provider if self._provider is not None else values.get(PROVIDER_COMMAND),
        )
        claims = _qualified_claims(own, transaction["request"], by_race)
        _mark_claimed(provider, rows, by_race, claims)
        trial = deepcopy(self)
        trial._provider = provider
        trial._response = {"result": 0, "item_list": _client_reward_list(claims)}
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, _own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        reward_list = deepcopy(trial._response["item_list"])
        next_balances, next_sources = _grant_rewards(
            values, balances, sources, reward_list,
        )
        self._provider = trial._provider
        self._response = trial._response
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return reward_list

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is None:
            _fail("authoritative-provider-missing")
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

