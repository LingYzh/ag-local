"""Persist only the observed auto-decompose preference state.

The official 307/321 capture showed `cs_13054 {type=2, sign=0|1}` with a
`sc_13055` success result and `sc_13057.type_list` carrying enabled types.
This module updates that preference provider only; it does not settle battles,
convert equipment, or make any drop decision.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 13057
TRANSACTION_KINDS = frozenset({"battle_auto_decompose"})
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
NOTIFY_PROVIDER = True

# Only type 2 had both on/off writes in the official capture. Other values in
# the provider are preserved as unrelated state, but an unobserved request
# type is rejected until its wire behavior is evidenced.
CAPTURED_REQUEST_TYPES = frozenset({2})
CAPTURE_DECODED_SHA256 = "a351703df70e85706759a42ff8b8021d25d4452df1f5b5a9c48a5dbb0719e5ea"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
_UINT32_MAX = 0xFFFF_FFFF

RULES_SHA256 = sha256(json.dumps({
    "provider_command": PROVIDER_COMMAND,
    "transaction_kind": "battle_auto_decompose",
    "captured_request_types": sorted(CAPTURED_REQUEST_TYPES),
    "sign_semantics": {"0": "remove enabled type", "1": "add enabled type"},
    "provider_field": "type_list",
    "provider_list": "positive uint32 values, unique, sorted on projection; unrelated values preserved",
    "capture_decoded_sha256": CAPTURE_DECODED_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "battle_rewards_or_conversion": False,
}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()

RPC_SPECS = {
    13054: ("battle_auto_decompose", "p13_pb.cs_13054", "p13_pb.sc_13055",
            {"type", "sign"}, set()),
}


def _fail(code: str) -> None:
    raise ValueError(f"battle-preference-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _request_values(request: object) -> tuple[int, int] | None:
    if (type(request) is not dict or set(request) != {"type", "sign"}
            or not _uint(request.get("type"), positive=True)
            or request["type"] not in CAPTURED_REQUEST_TYPES
            or type(request.get("sign")) is not int
            or request["sign"] not in (0, 1)):
        return None
    return request["type"], request["sign"]


def _validated_provider(value: object) -> dict:
    if type(value) is not dict or type(value.get("type_list")) is not list:
        _fail("provider-invalid")
    rows = value["type_list"]
    if any(not _uint(item, positive=True) for item in rows) or len(rows) != len(set(rows)):
        _fail("provider-type-list-invalid")
    provider = deepcopy(value)
    # sc_13057 has one semantic repeated field. Sorting makes replay output
    # canonical while retaining types this implementation does not modify.
    provider["type_list"] = sorted(rows)
    return provider


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if command != 13054 or not _uint(now, positive=True):
        return None
    normalized = _request_values(request)
    if normalized is None:
        return None
    type_value, sign = normalized
    return {
        "kind": "battle_auto_decompose",
        "target_id": type_value,
        "items": [],
        "timestamp": now,
        "request": {"type": type_value, "sign": sign},
    }


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != fields
            or transaction.get("kind") != "battle_auto_decompose"
            or not _uint(transaction.get("target_id"), positive=True)
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []):
        _fail("intent-invalid")
    normalized = _request_values(transaction.get("request"))
    if normalized is None or normalized[0] != transaction["target_id"]:
        _fail("intent-invalid")


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
        return {}
    try:
        _validated_provider(values[PROVIDER_COMMAND])
    except ValueError:
        return {}
    return {"battle_auto_decompose": set(CAPTURED_REQUEST_TYPES)}


class Projector:
    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        provider = _validated_provider(self._provider)
        type_value, sign = _request_values(transaction["request"])
        enabled = set(provider["type_list"])
        if sign == 1:
            enabled.add(type_value)
        else:
            enabled.discard(type_value)

        trial = deepcopy(self)
        trial._provider = deepcopy(provider)
        trial._provider["type_list"] = sorted(enabled)
        trial._response = {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-inventory-effect")
        self._provider = trial._provider
        self._response = trial._response
        return []

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = _validated_provider(self._provider)
        return values
