"""Persist captured mythic difficulty selections as bounded provider intents.

The client captures show 44016/44024 as deterministic selection settings.
Selection IDs are checked against the active seed's 44019/44023 providers;
this module does not unlock stages or change any reward/battle state.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 44019
DEPENDENCY_PROVIDER_COMMANDS = (44023,)
EXTRA_PROVIDER_COMMANDS = (44023,)
TRANSACTION_KINDS = frozenset({"mythic_difficulty", "mythic_final_difficulty"})
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False

_UINT32_MAX = 0xFFFFFFFF
_PRIMARY_CHOICE_FIELD = "open_difficulty_list"
_PRIMARY_VALUE_FIELD = "difficulty"
_SECONDARY_CHOICE_FIELD = "difficulty_id_can_choose"
_SECONDARY_VALUE_FIELD = "now_difficulty"

RULES_DOCUMENT = {
    "format": 1,
    "provider_command": PROVIDER_COMMAND,
    "secondary_provider_command": 44023,
    "rpc": {
        "44016": {"request": "p44_pb.cs_44016", "response": "p44_pb.sc_44017",
                  "field": "difficulty", "provider_field": _PRIMARY_VALUE_FIELD,
                  "choices_field": _PRIMARY_CHOICE_FIELD},
        "44024": {"request": "p44_pb.cs_44024", "response": "p44_pb.sc_44025",
                  "field": "difficulty_id", "provider_field": _SECONDARY_VALUE_FIELD,
                  "choices_field": _SECONDARY_CHOICE_FIELD},
    },
    "success": "persist selected value only when it is in the current provider choice list",
    "other_state": "no unlock, battle, reward, or random-state mutation",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

RPC_SPECS = {
    44016: ("mythic_difficulty", "p44_pb.cs_44016", "p44_pb.sc_44017",
            {"difficulty"}, set()),
    44024: ("mythic_final_difficulty", "p44_pb.cs_44024", "p44_pb.sc_44025",
            {"difficulty_id"}, set()),
}


def _fail(code: str) -> None:
    raise ValueError(f"captured-selection-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _validated_choices(provider: object, *, list_field: str, value_field: str,
                       label: str) -> tuple[dict, list[int]]:
    if type(provider) is not dict:
        _fail(f"{label}-provider-missing")
    choices = provider.get(list_field)
    current = provider.get(value_field)
    if (type(choices) is not list or not choices or len(choices) > 4096
            or any(not _uint(item, positive=True) for item in choices)
            or len(choices) != len(set(choices))):
        _fail(f"{label}-choices-invalid")
    if not _uint(current):
        _fail(f"{label}-current-invalid")
    return deepcopy(provider), list(choices)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is not dict:
        return targets
    try:
        _primary, primary_choices = _validated_choices(
            values.get(PROVIDER_COMMAND), list_field=_PRIMARY_CHOICE_FIELD,
            value_field=_PRIMARY_VALUE_FIELD, label="mythic",
        )
        _secondary, secondary_choices = _validated_choices(
            values.get(44023), list_field=_SECONDARY_CHOICE_FIELD,
            value_field=_SECONDARY_VALUE_FIELD, label="mythic-final",
        )
    except ValueError:
        return targets
    targets["mythic_difficulty"] = set(primary_choices)
    targets["mythic_final_difficulty"] = set(secondary_choices)
    return targets


def _normalized_request(command: object, request: object) -> tuple[str, int, str] | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if (repeated or set(request) != fields):
        return None
    field = next(iter(fields))
    target_id = request[field]
    if not _uint(target_id, positive=True):
        return None
    return kind, target_id, field


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    kind, target_id, field = normalized
    transaction = {
        "kind": kind,
        "target_id": target_id,
        "items": [],
        "timestamp": now,
        "request": {field: target_id},
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != fields
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []):
        _fail("intent-invalid")
    request = transaction["request"]
    field = ("difficulty" if transaction["kind"] == "mythic_difficulty"
             else "difficulty_id")
    if (type(request) is not dict or set(request) != {field}
            or not _uint(request.get(field), positive=True)
            or request[field] != transaction["target_id"]):
        _fail("request-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


class Projector:
    """Replay primary and secondary choice updates from role transaction intents."""

    def __init__(self, values: object):
        values = values if type(values) is dict else {}
        self._provider = (deepcopy(values.get(PROVIDER_COMMAND))
                          if type(values.get(PROVIDER_COMMAND)) is dict else None)
        self._provider_updates: dict[int, dict] = {}
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        if type(values) is not dict:
            _fail("projection-values-invalid")
        kind = transaction["kind"]
        target_id = transaction["target_id"]
        trial = deepcopy(self)
        trial._provider_updates = {}

        if kind == "mythic_difficulty":
            provider, choices = _validated_choices(
                trial._provider if trial._provider is not None else values.get(PROVIDER_COMMAND),
                list_field=_PRIMARY_CHOICE_FIELD, value_field=_PRIMARY_VALUE_FIELD,
                label="mythic",
            )
            if target_id not in choices:
                _fail("mythic-choice-not-open")
            provider[_PRIMARY_VALUE_FIELD] = target_id
            trial._provider = provider
        else:
            provider, choices = _validated_choices(
                values.get(44023), list_field=_SECONDARY_CHOICE_FIELD,
                value_field=_SECONDARY_VALUE_FIELD, label="mythic-final",
            )
            if target_id not in choices:
                _fail("mythic-final-choice-not-open")
            provider[_SECONDARY_VALUE_FIELD] = target_id
            trial._provider_updates = {44023: provider}

        trial._response = {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-inventory-effect")
        self._provider = trial._provider
        self._provider_updates = trial._provider_updates
        self._response = trial._response
        return []

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            provider, _choices = _validated_choices(
                self._provider, list_field=_PRIMARY_CHOICE_FIELD,
                value_field=_PRIMARY_VALUE_FIELD, label="mythic",
            )
            values[PROVIDER_COMMAND] = provider
        return values


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NOTIFY_PROVIDER",
    "PROVIDER_COMMAND", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "TRANSACTION_KINDS", "Projector", "allowed_targets", "make_transaction",
    "validate_intent", "validate_transaction",
]
