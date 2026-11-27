"""Bounded local model for the frozen recharge-diamond conversion RPC."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 15009
REPLAY_KEY = "diamond_exchange"
TRANSACTION_KINDS = frozenset({"diamond_exchange"})
DEPENDENCY_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = False
NOTIFY_PROVIDER = False
NOTIFY_HERO = False

RPC_SPECS = {
    15020: (
        "diamond_exchange", "p15_pb.cs_15020", "p15_pb.sc_15021",
        {"num"}, set(),
    ),
}

UINT32_MAX = 0xFFFFFFFF
INT32_MAX = 0x7FFFFFFF
_MAX_CURRENCY_ROWS = 100000
_CURRENCY_FIELDS = frozenset({"id", "num"})
_TIMED_CURRENCY_FIELDS = _CURRENCY_FIELDS | {"time_valid"}
_INPUT_ORDER = (32, 31, 30)
_OUTPUT_ID = 1
_MANAGED_CURRENCY_IDS = frozenset((*_INPUT_ORDER, _OUTPUT_ID))
_MANAGED_CURRENCY_TEXT_IDS = frozenset(map(str, _MANAGED_CURRENCY_IDS))
_STATIC_TARGET_ID = 1

SOURCE_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
SOURCE_SHA256 = {
    "CurrencyAction.lua": "9a9ba02dde2a52f750b04e36b7587fe51980355c9e2361fe1c7c67ca80edf9fe",
    "CurrencyConst.lua": "f05cb355a35ceb79026da3d907b034d0a6d18a0b0506afb6f8be7037b5ced040",
    "CurrencyIdMapCfg.lua": "e2e53d1b44096630dd1db818419cba8937b39a95d8e9f3a803ba302e8b439fb6",
    "RechargeDiamondExchangeView.lua": "db207dfc0e0c539e5ded6ef3b699f82e89c7440291c63cef932d2751d4c00bcd",
    "ShopTools.lua": "0ae2a3873784f60e6a9bed3b1a83df24076f276ecd23286fd254efdde75f4d60",
}
SOURCE_TRACE_SHA256 = {
    "CurrencyAction.lua": "a3ff28dfd0a01aa1e70331145078be3c3b09b966df0a3d0c075fb9a5ab60ffd7",
    "CurrencyConst.lua": "b8f9dfc1b92a64d12773340690d45e13fffde8ec52174dd8c39270210422a71d",
    "CurrencyIdMapCfg.lua": "d677c643b3f433bca8035261d0622550863587251043a09f9a77d0d8ca0334f6",
    "RechargeDiamondExchangeView.lua": "19b32477705853ef9d043fedde0601ab1a5ad6719c46095931056c9bff5cf1fd",
}


def _rules_document() -> dict:
    return {
        "scope": (
            "Offline local-compatibility model for CurrencyAction.BuyDiamond. "
            "No official successful exchange capture was retained; this does not "
            "perform or represent real-money payment."
        ),
        "source_bundle_sha256": SOURCE_BUNDLE_SHA256,
        "source_sha256": SOURCE_SHA256,
        "source_trace_sha256": SOURCE_TRACE_SHA256,
        "schema_sha256": SCHEMA_SHA256,
        "evidence": {
            "currency_action": {
                "asset": "CurrencyAction.lua",
                "prototype": 10,
                "pcs": {"15020": 4, "request_num": 6, "15021": 7,
                        "callback": 9},
                "callback_prototype": 11,
                "success_pcs": [5, 6, 8, 9, 12, 13, 14, 16, 17, 18],
                "success_effect": "local ON_BUY_DIAMOND and SHOP_BUY_CALLBACK notifications",
            },
            "shop_popup_constant": {
                "asset": "ShopTools.lua",
                "prototype": 26,
                "gc_index": 9,
                "useId": "CurrencyConst.RECHARGE_DIAMOND_FREE",
                "useBaseNum": 1,
                "getId": "CurrencyConst.DIAMOND",
                "getBaseNum": 1,
            },
            "currency_ids": {
                "asset": "CurrencyIdMapCfg.lua",
                "ids": {"RECHARGE_DIAMOND_FREE": 32, "RECHARGE_DIAMOND_NOT_IOS": 31,
                        "RECHARGE_DIAMOND_IOS": 30, "DIAMOND": 1},
            },
        },
        "provider_command": PROVIDER_COMMAND,
        "transaction_kind": "diamond_exchange",
        "exchange": {
            "input_order": list(_INPUT_ORDER),
            "output_id": _OUTPUT_ID,
            "rate": [1, 1],
            "local_deduction_policy": (
                "Use 32 then 31 then 30. This is a bounded Windows local-compatibility "
                "policy, not an observed official-server deduction order."
            ),
            "real_payment": False,
        },
        "rpc": {
            "request_command": 15020,
            "request_fields": ["num"],
            "response_command": 15021,
            "response_fields": ["result", "reward_list"],
            "provider_notification": False,
            "hero_notification": False,
            "local_callback_only": True,
        },
        "intent": {
            "kind": "diamond_exchange",
            "target_id": _STATIC_TARGET_ID,
            "items": [],
            "request": {"num": "positive uint32"},
        },
        "limits": {
            "num": [1, UINT32_MAX],
            "currency_rows": _MAX_CURRENCY_ROWS,
            "balances": [0, INT32_MAX],
        },
        "task_effect": False,
    }


RULES_DOCUMENT = _rules_document()
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("diamond-exchange-" + code)


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= UINT32_MAX


def _currency_rows(values: object) -> list:
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    rows = provider.get("currency_list") if type(provider) is dict else None
    if type(rows) is not list or len(rows) > _MAX_CURRENCY_ROWS:
        _fail("currency-provider-invalid")
    return rows


def _relevant_currency_rows(values: object) -> dict[int, dict]:
    by_id: dict[int, dict] = {}
    for row in _currency_rows(values):
        if type(row) is not dict:
            continue
        raw_id = row.get("id")
        if type(raw_id) is str and raw_id in _MANAGED_CURRENCY_TEXT_IDS:
            _fail("currency-row-invalid")
        if raw_id not in _MANAGED_CURRENCY_IDS:
            continue
        currency_id = raw_id
        if currency_id in by_id:
            _fail("currency-row-duplicate")
        if (set(row) not in (_CURRENCY_FIELDS, _TIMED_CURRENCY_FIELDS)
                or not _uint(currency_id, minimum=1)
                or not _uint(row.get("num")) or row["num"] > INT32_MAX):
            _fail("currency-row-invalid")
        if "time_valid" in row:
            if not _uint(row["time_valid"]):
                _fail("currency-expiry-invalid")
            if row["time_valid"] != 0:
                _fail("currency-not-permanent")
        by_id[currency_id] = row
    return by_id


def allowed_targets(_values: object) -> dict[str, set[int]]:
    return {"diamond_exchange": {_STATIC_TARGET_ID}}


def _normalize_request(command: object, request: object) -> int | None:
    if (type(command) is not int or command != 15020
            or type(request) is not dict or set(request) != {"num"}):
        return None
    amount = request.get("num")
    if not _uint(amount, minimum=1):
        return None
    return amount


def make_transaction(command: object, request: object, now: object) -> dict | None:
    amount = _normalize_request(command, request)
    if amount is None or not _uint(now, minimum=1):
        return None
    transaction = {
        "kind": "diamond_exchange",
        "target_id": _STATIC_TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": {"num": amount},
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "diamond_exchange"
            or transaction.get("target_id") != _STATIC_TARGET_ID
            or type(transaction.get("target_id")) is not int
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    amount = _normalize_request(15020, transaction.get("request"))
    if amount is None or transaction["request"] != {"num": amount}:
        _fail("intent-invalid")


def _costs_for(amount: int, balances: dict[int, int]) -> dict[int, int]:
    remaining = amount
    costs: dict[int, int] = {}
    for currency_id in _INPUT_ORDER:
        used = min(remaining, balances.get(currency_id, 0))
        if used:
            costs[currency_id] = used
            remaining -= used
        if remaining == 0:
            break
    if remaining:
        _fail("currency-insufficient")
    return costs


def _response_for(amount: int) -> dict:
    return {"result": 0, "reward_list": [{"id": _OUTPUT_ID, "num": amount}]}


def _preview_wallet(values: object) -> dict[int, int]:
    rows = _relevant_currency_rows(values)
    return {currency_id: row["num"] for currency_id, row in rows.items()}


def _validate_wallet(values: object, balances: object, sources: object) -> dict[int, int]:
    if (type(balances) is not dict or type(sources) is not dict
            or balances is sources or set(balances) != set(sources)):
        _fail("wallet-invalid")
    for mapping in (balances, sources):
        for currency_id in mapping:
            if currency_id in _MANAGED_CURRENCY_IDS and type(currency_id) is not int:
                _fail("wallet-id-invalid")

    rows = _relevant_currency_rows(values)
    wallet: dict[int, int] = {}
    for currency_id in _MANAGED_CURRENCY_IDS:
        has_balance = currency_id in balances
        if has_balance:
            value = balances[currency_id]
            source = sources[currency_id]
            if (not _uint(value) or value > INT32_MAX
                    or type(source) is not int or source != PROVIDER_COMMAND):
                _fail("wallet-source-conflict")
        else:
            value = 0

        row = rows.get(currency_id)
        if row is None:
            if has_balance and value != 0:
                _fail("wallet-provider-row-missing")
        elif has_balance:
            if value != row["num"]:
                _fail("wallet-provider-conflict")
        elif row["num"] != 0:
            _fail("wallet-provider-missing")
        wallet[currency_id] = value
    return wallet


class Projector:
    """Apply the local 1:1 conversion against the shared 15009 wallet."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        _currency_rows(values)
        self._provider = None
        self._response = {"result": 0, "reward_list": []}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        amount = transaction["request"]["num"]
        wallet = _preview_wallet(values)
        costs = _costs_for(amount, wallet)
        if amount > INT32_MAX - wallet.get(_OUTPUT_ID, 0):
            _fail("diamond-overflow")
        rewards = {_OUTPUT_ID: amount}
        trial = deepcopy(self)
        trial._response = _response_for(amount)
        return trial, own if shared else deepcopy(own), costs, rewards

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        wallet = _validate_wallet(values, balances, sources)
        amount = transaction["request"]["num"]
        costs = _costs_for(amount, wallet)
        current_diamonds = wallet[_OUTPUT_ID]
        if amount > INT32_MAX - current_diamonds:
            _fail("diamond-overflow")

        next_balances, next_sources = dict(balances), dict(sources)
        for currency_id, cost in costs.items():
            next_balances[currency_id] = wallet[currency_id] - cost
        next_balances[_OUTPUT_ID] = current_diamonds + amount
        next_sources[_OUTPUT_ID] = PROVIDER_COMMAND

        response = _response_for(amount)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._response = response
        return deepcopy(response["reward_list"])

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        return values

    def replay_into(self, values: dict) -> dict:
        return self.render_into(values)


def failure_response(command: object, request: object, result: object) -> dict:
    return {"result": result if _uint(result, minimum=1) else 2, "reward_list": []}


def validate_response(command: object, request: object, response: object) -> bool:
    amount = _normalize_request(command, request)
    if (amount is None or type(response) is not dict
            or set(response) != {"result", "reward_list"}
            or type(response.get("result")) is not int or response["result"] != 0
            or type(response.get("reward_list")) is not list):
        return False
    rows = response["reward_list"]
    return (len(rows) == 1 and type(rows[0]) is dict
            and set(rows[0]) == {"id", "num"}
            and type(rows[0].get("id")) is int and rows[0]["id"] == _OUTPUT_ID
            and type(rows[0].get("num")) is int and rows[0]["num"] == amount)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "NO_TASK_EFFECT", "NOTIFY_HERO", "NOTIFY_PROVIDER",
    "PROVIDER_COMMAND", "REPLAY_KEY", "RESULT_ONLY_RESPONSE", "RPC_SPECS",
    "RULES_DOCUMENT", "RULES_SHA256", "SCHEMA_SHA256", "SOURCE_BUNDLE_SHA256",
    "SOURCE_SHA256", "SOURCE_TRACE_SHA256", "TRANSACTION_KINDS", "UINT32_MAX", "Projector", "allowed_targets",
    "failure_response", "make_transaction", "validate_intent", "validate_response",
]
