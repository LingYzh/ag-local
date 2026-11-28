"""Record a local hall-touch event without mutating account providers."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 32009
TRANSACTION_KINDS = frozenset({"hall_interaction"})
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
_UINT32_MAX = 0xFFFFFFFF
_TARGET_ID = 1
_TOUCH_COMMAND = 32054
_ASSIGNMENT_SOURCE_SHA256 = "732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612"

RPC_SPECS = {
    _TOUCH_COMMAND: (
        "hall_interaction", "p32_pb.cs_32054", "p32_pb.sc_32055", set(), set(),
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    "provider_command": PROVIDER_COMMAND,
    "transaction_kind": "hall_interaction",
    "rpc": {
        "32054": {
            "request": "p32_pb.cs_32054",
            "request_fields": [],
            "response": "p32_pb.sc_32055",
            "response_fields": ["result"],
        },
    },
    "target_id": _TARGET_ID,
    "assignment_cfg": {
        "source": "qa/h07/current-assets-20261017-b/AssignmentCfg.lua.bytes",
        "sha256": _ASSIGNMENT_SOURCE_SHA256,
        "task_id": 6013,
        "type": 6,
        "condition": 8,
        "additional_parameter": [0],
        "need": 1,
        "activity_id": 0,
        "reward": [[22, 10], [12, 10]],
    },
    "local_compatibility": {
        "event": "one accepted 32054 hall touch advances existing daily task 6013 by one",
        "official_event_reconstruction": False,
        "actor_capture": "pin the effective poster hero as request.hero_id when accepting the touch; legacy events without an actor retain profile-based replay",
        "oath_total_touch_count_supported": True,
        "eligibility": "existing TaskProjector checks task presence, completion, period, and expiry",
    },
    "effects": {
        "provider": "preserve the complete current provider 32009 without changes",
        "own_account": "unchanged",
        "inventory_balances": "unchanged",
        "inventory_sources": "unchanged",
        "task_progress": {"6013": 1},
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"hall-interaction-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if (type(command) is not int or command != _TOUCH_COMMAND
            or type(request) is not dict or set(request)
            or not _uint(now, positive=True)):
        return None
    transaction = {
        "kind": "hall_interaction",
        "target_id": _TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": {},
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def make_transaction_for_plan(command: object, request: object, now: object,
                              plan: object, settings: object) -> dict | None:
    """Pin the poster shown when the client accepted this empty hall RPC."""
    transaction = make_transaction(command, request, now)
    if transaction is None or type(settings) is not dict:
        return transaction

    poster = settings.get("poster")
    if poster is None:
        records = getattr(plan, "_provider_records", None)
        if records is None:
            seed = getattr(plan, "_seed", None)
            records = seed.get("records", []) if type(seed) is dict else []
        profile = next((row.get("values") for row in records
                        if type(row) is dict and row.get("command") == PROVIDER_COMMAND), None)
        poster = profile.get("poster_girl") if type(profile) is dict else None

    if poster is not None:
        if not _uint(poster, positive=True):
            return None
        transaction["request"] = {"hero_id": poster}
        try:
            validate_intent(transaction)
        except ValueError:
            return None
    return transaction


def validate_intent(transaction: object) -> None:
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or type(transaction.get("kind")) is not str
            or transaction.get("kind") not in TRANSACTION_KINDS
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != _TARGET_ID
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or type(transaction.get("request")) is not dict
            or set(transaction["request"]) not in (set(), {"hero_id"})
            or ("hero_id" in transaction["request"]
                and not _uint(transaction["request"]["hero_id"], positive=True))):
        _fail("intent-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is dict and type(values.get(PROVIDER_COMMAND)) is dict:
        targets["hall_interaction"] = {_TARGET_ID}
    return targets


class Projector:
    """Preserve the complete hall profile while projecting no account changes."""

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        if (type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict
                or type(own) is not dict):
            _fail("projection-context-invalid")
        trial = deepcopy(self)
        # The shared 32009 key can be projected by profile modules. Always
        # snapshot the full value currently visible to this replay step.
        trial._provider = deepcopy(values[PROVIDER_COMMAND])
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
        return []

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def task_progress(transaction: object, refunds: object) -> dict[int, int]:
    validate_intent(transaction)
    if type(refunds) is not dict or refunds:
        _fail("refunds-invalid")
    return {6013: 1}
