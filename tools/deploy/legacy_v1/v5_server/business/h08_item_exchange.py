"""Bounded local implementation of frozen activity-free item exchanges."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 17009
REPLAY_KEY = "item_exchange"
TRANSACTION_KINDS = frozenset({"item_exchange"})
DEPENDENCY_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = False
NOTIFY_PROVIDER = False
RPC_SPECS = {
    15022: (
        "item_exchange", "p15_pb.cs_15022", "p15_pb.sc_15023",
        {"exchange_id", "num"}, set(),
    ),
}

UINT32_MAX = 0xFFFFFFFF
_MAX_MATERIAL_ROWS = 100000
_MATERIAL_FIELDS = frozenset({"id", "num"})
_TIMED_MATERIAL_FIELDS = _MATERIAL_FIELDS | {"time_valid"}

# exchange_id: (config type, output item, output per exchange,
#               input item, input per exchange)
STATIC_RECIPES = {
    3001301: (2, 30013, 1, 30012, 2),
    3001302: (3, 30012, 2, 30013, 1),
    3001401: (2, 30014, 1, 30013, 2),
    3001402: (3, 30013, 2, 30014, 1),
    3001501: (2, 30015, 1, 30014, 2),
    3001502: (3, 30014, 2, 30015, 1),
    4041102: (3, 40411, 2, 40412, 1),
    4041201: (2, 40412, 1, 40411, 2),
    4041202: (3, 40412, 2, 40413, 1),
    4041301: (2, 40413, 1, 40412, 2),
    4041302: (3, 40413, 2, 40414, 1),
    4041401: (2, 40414, 1, 40413, 2),
    4050102: (3, 40501, 2, 40502, 1),
    4050201: (2, 40502, 1, 40501, 2),
    4050202: (3, 40502, 2, 40503, 1),
    4050301: (2, 40503, 1, 40502, 2),
    4060201: (2, 40602, 1, 40601, 3),
    4060301: (2, 40603, 1, 40602, 3),
}
BLOCKED_ACTIVITY_RECIPES = {
    5309501: 232761,
    5309601: 232761,
    5309603: 232761,
    5309703: 232761,
    6010114: 171941,
}
PERMANENT_ITEM_IDS = frozenset(
    item_id
    for _kind, output_id, _output_num, input_id, _input_num in STATIC_RECIPES.values()
    for item_id in (input_id, output_id)
)

SOURCE_SHA256 = {
    "ItemExchangeCfg.lua": "4a6b697b1b4c1e3b945b6a0eb42df66192ea4bc362bf8d04cbe63c0be0b2da03",
    "ItemCfg.lua": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "ItemExchangeView.lua": "af3ae47216d2fff7a246df8fbb48b808dc1c9890430de8034cc5c95fd7a9469f",
    "p15_pb.lua": "a63577c203940649febb784b2d2ac330ecd01faaa46e0e09e254951f93b4632b",
}
SOURCE_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"


def _rules_document() -> dict:
    rows = [
        [exchange_id, *recipe]
        for exchange_id, recipe in sorted(STATIC_RECIPES.items())
    ]
    return {
        "scope": "Local compatibility for the 18 frozen activity_id=0 material recipes; no official success capture was retained.",
        "source_bundle_sha256": SOURCE_BUNDLE_SHA256,
        "source_sha256": SOURCE_SHA256,
        "schema_sha256": SCHEMA_SHA256,
        "provider_command": PROVIDER_COMMAND,
        "transaction_kind": "item_exchange",
        "recipes": rows,
        "blocked_activity_recipes": sorted(
            [exchange_id, activity_id]
            for exchange_id, activity_id in BLOCKED_ACTIVITY_RECIPES.items()
        ),
        "permanent_item_ids": sorted(PERMANENT_ITEM_IDS),
        "rpc": {
            "request_command": 15022,
            "request_fields": ["exchange_id", "num"],
            "response_command": 15023,
            "response_fields": ["result", "reward_list"],
            "notification": "17023 absolute normal_items before 15023; no 17009 provider push",
        },
        "intent": {
            "kind": "item_exchange",
            "target_id": "exchange_id",
            "items": [],
            "request": {"exchange_id": "exchange_id", "num": "positive count"},
        },
        "limits": {"num": [1, UINT32_MAX], "material_count": UINT32_MAX},
        "task_effect": False,
        "provider_notification": False,
    }


RULES_DOCUMENT = _rules_document()
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("item-exchange-" + code)


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= UINT32_MAX


def _provider_rows(values: object) -> list:
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    rows = provider.get("material_list") if type(provider) is dict else None
    if type(rows) is not list or len(rows) > _MAX_MATERIAL_ROWS:
        _fail("material-provider-invalid")
    return rows


def _relevant_material_rows(values: object, item_ids: set[int]) -> dict[int, dict]:
    by_id = {}
    for row in _provider_rows(values):
        if type(row) is not dict or row.get("id") not in item_ids:
            continue
        item_id = row["id"]
        if item_id in by_id:
            _fail("material-row-duplicate")
        if (set(row) not in (_MATERIAL_FIELDS, _TIMED_MATERIAL_FIELDS)
                or not _uint(item_id, minimum=1)
                or not _uint(row.get("num"))):
            _fail("material-row-invalid")
        if "time_valid" in row:
            if not _uint(row["time_valid"]):
                _fail("material-expiry-invalid")
            if row["time_valid"] != 0:
                _fail("material-not-permanent")
        by_id[item_id] = row
    return by_id


def allowed_targets(values: object) -> dict[str, set[int]]:
    try:
        rows = _provider_rows(values)
        if type(rows) is not list:
            return {}
    except ValueError:
        return {}
    return {"item_exchange": set(STATIC_RECIPES)}


def _normalize_request(command: object, request: object) -> tuple[int, int] | None:
    if (type(command) is not int or command != 15022
            or type(request) is not dict or set(request) != {"exchange_id", "num"}):
        return None
    exchange_id, count = request.get("exchange_id"), request.get("num")
    if (not _uint(exchange_id, minimum=1) or exchange_id not in STATIC_RECIPES
            or not _uint(count, minimum=1)):
        return None
    _kind, _output_id, output_per, _input_id, input_per = STATIC_RECIPES[exchange_id]
    if output_per * count > UINT32_MAX or input_per * count > UINT32_MAX:
        return None
    return exchange_id, count


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalize_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    exchange_id, count = normalized
    transaction = {
        "kind": "item_exchange",
        "target_id": exchange_id,
        "items": [],
        "timestamp": now,
        "request": {"exchange_id": exchange_id, "num": count},
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "item_exchange"
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    request = transaction.get("request")
    normalized = _normalize_request(15022, request)
    if (normalized is None
            or not _uint(transaction.get("target_id"), minimum=1)
            or transaction.get("target_id") != normalized[0]
            or request != {"exchange_id": normalized[0], "num": normalized[1]}):
        _fail("intent-invalid")


def _effects(transaction: object) -> tuple[dict[int, int], dict[int, int]]:
    validate_intent(transaction)
    exchange_id = transaction["request"]["exchange_id"]
    count = transaction["request"]["num"]
    _kind, output_id, output_per, input_id, input_per = STATIC_RECIPES[exchange_id]
    cost = input_per * count
    reward = output_per * count
    if cost > UINT32_MAX or reward > UINT32_MAX:
        _fail("quantity-overflow")
    return {input_id: cost}, {output_id: reward}


class Projector:
    """Apply material-only exchange intents to the shared 17009 wallet."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        _provider_rows(values)
        # ReplayCheckpoint treats provider-free wallet projectors uniformly
        # and borrows this read-only provider attribute when freezing state.
        self._provider = None
        self._response = {"result": 0, "reward_list": []}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        costs, rewards = _effects(transaction)
        _relevant_material_rows(values, set(costs) | set(rewards))
        trial = deepcopy(self)
        trial._response = {
            "result": 0,
            "reward_list": [
                {"id": item_id, "num": amount}
                for item_id, amount in sorted(rewards.items())
            ],
        }
        return trial, own if shared else deepcopy(own), costs, rewards

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("wallet-invalid")
        trial, _own_candidate, costs, rewards = self.preview(
            transaction, own, values, shared=False,
        )
        material_rows = _relevant_material_rows(values, set(costs) | set(rewards))
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id in set(costs) | set(rewards):
            has_balance = item_id in next_balances
            if has_balance:
                current = next_balances[item_id]
                source = next_sources[item_id]
                if not _uint(current) or type(source) is not int or source != PROVIDER_COMMAND:
                    _fail("wallet-source-conflict")
            provider_row = material_rows.get(item_id)
            if provider_row is not None:
                if has_balance and next_balances[item_id] != provider_row["num"]:
                    _fail("wallet-provider-conflict")
                if not has_balance and provider_row["num"] != 0:
                    _fail("wallet-provider-missing")

        for item_id, amount in sorted(costs.items()):
            if item_id not in next_balances or next_sources.get(item_id) != PROVIDER_COMMAND:
                _fail("input-balance-missing")
            if next_balances[item_id] < amount:
                _fail("input-insufficient")
            next_balances[item_id] -= amount

        for item_id, amount in sorted(rewards.items()):
            current = next_balances.get(item_id, 0)
            if not _uint(current) or amount > UINT32_MAX - current:
                _fail("output-overflow")
            if item_id in next_sources and next_sources[item_id] != PROVIDER_COMMAND:
                _fail("output-source-conflict")
            next_balances[item_id] = current + amount
            next_sources[item_id] = PROVIDER_COMMAND

        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._response = trial._response
        return deepcopy(trial._response["reward_list"])

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        return values

    def replay_into(self, values: dict) -> dict:
        return self.render_into(values)


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _normalize_request(command, request)
    if (normalized is None or type(response) is not dict
            or set(response) != {"result", "reward_list"}
            or type(response.get("result")) is not int
            or response["result"] != 0
            or type(response.get("reward_list")) is not list):
        return False
    exchange_id, count = normalized
    _kind, output_id, output_per, _input_id, _input_per = STATIC_RECIPES[exchange_id]
    rows = response["reward_list"]
    return (len(rows) == 1 and type(rows[0]) is dict
            and set(rows[0]) == {"id", "num"}
            and type(rows[0]["id"]) is int and rows[0]["id"] == output_id
            and type(rows[0]["num"]) is int
            and rows[0]["num"] == output_per * count)


__all__ = [
    "BLOCKED_ACTIVITY_RECIPES", "DEPENDENCY_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PERMANENT_ITEM_IDS", "PROVIDER_COMMAND", "REPLAY_KEY",
    "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "SOURCE_BUNDLE_SHA256", "SOURCE_SHA256", "STATIC_RECIPES", "TRANSACTION_KINDS",
    "Projector", "allowed_targets", "make_transaction", "validate_intent",
    "validate_response",
]
