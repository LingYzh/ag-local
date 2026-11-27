"""Local compatibility for the month-card expiry-tip acknowledgement (34116)."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 34101
TRANSACTION_KINDS = frozenset({"month_card_expiry_tip_clear"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = True

_UINT32_MAX = 0xFFFFFFFF
_TARGET = 1

RPC_SPECS = {
    34116: ("month_card_expiry_tip_clear", "p34_pb.cs_34116",
            "p34_pb.sc_34117", set(), set()),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "Clear only the is_expire_tip field on an initialized 34101 provider.",
    "provider_command": PROVIDER_COMMAND,
    "provider_field": "is_expire_tip",
    "qualification": "No client-proven expiry or card-ownership predicate; require only a valid initialized provider and empty request.",
    "effects": {
        "34116": "empty request; successful 34117 result=0; set is_expire_tip=0; already zero is a success no-op",
        "preservation": "preserve buy_timestamp, is_sign, total_sign_times, template_id and all provider extensions",
        "reward_cost_notification": "none; no item, wallet, task, 34101 provider push, or extra notification",
    },
    "source": {
        "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "BigMonthCardAction_sha256": "a6e2676b3a5141eff8e8a5b652c5fd0c829c8bc573c918c1a652651260339d41",
        "BigMonthCardData_sha256": "f784850b520606591790a44faf29fe6c2fbfccf4e0afea14d39c732371e69428",
        "BigMonthCardPage_sha256": "a9fe35e48baaabe97f20a810700ba2cf20bc14de14ac9074d80eca07b9ff23ba",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _provider(value: object) -> dict:
    if type(value) is not dict:
        raise ValueError("month-card-tip-provider-invalid")
    provider = deepcopy(value)
    if not _uint(provider.get("is_expire_tip")):
        raise ValueError("month-card-tip-provider-field-invalid")
    return provider


def make_transaction(command: object, request: object, now: object) -> dict | None:
    # This action has no wire target. The seed-aware factory below binds the
    # intent to the initialized provider without inventing an expiry predicate.
    return None


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    if (type(command) is not int or command != 34116 or type(request) is not dict
            or request or not _uint(now, positive=True) or type(values) is not dict):
        return None
    try:
        _provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return None
    transaction = {
        "kind": "month_card_expiry_tip_clear",
        "target_id": _TARGET,
        "items": [],
        "timestamp": now,
        "request": {},
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "month_card_expiry_tip_clear"
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != _TARGET
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("request")) is not dict
            or transaction["request"]):
        raise ValueError("month-card-tip-intent-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {"month_card_expiry_tip_clear": set()}
    try:
        _provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return {"month_card_expiry_tip_clear": set()}
    return {"month_card_expiry_tip_clear": {_TARGET}}


def validate_response(command: object, request: object, response: object) -> bool:
    return (type(command) is int and command == 34116 and type(request) is dict and not request
            and type(response) is dict and set(response) == {"result"}
            and type(response["result"]) is int and response["result"] == 0)


def failure_response(command: object, request: object, result: object) -> dict[str, int]:
    code = result if _uint(result, positive=True) else 2
    return {"result": code}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        source = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(source) if type(source) is dict else None

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            raise ValueError("month-card-tip-context-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        candidate = _provider(source)
        candidate["is_expire_tip"] = 0
        trial = deepcopy(self)
        trial._provider = candidate
        trial._response = {"result": 0}
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            raise ValueError("month-card-tip-wallet-invalid")
        trial, _own, _costs, _refunds = self.preview(
            transaction, own, values, shared=True,
        )
        self._provider = trial._provider
        self._response = trial._response
        return []

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            raise ValueError("month-card-tip-render-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: dict) -> dict:
        return self.render_into(values)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "Projector",
    "RESULT_ONLY_RESPONSE", "RULES_DOCUMENT", "RULES_SHA256", "RPC_SPECS",
    "TRANSACTION_KINDS", "allowed_targets", "failure_response",
    "make_transaction", "make_transaction_from_seed", "validate_intent",
    "validate_response", "validate_transaction",
]
