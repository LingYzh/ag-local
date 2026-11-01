"""Clear the current polyhedron new-season marker from owned provider state."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 18001
TRANSACTION_KINDS = frozenset({"polyhedron_redpoint"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False

_UINT32_MAX = 0xFFFFFFFF
_COMMAND = 18034
_REQUEST_MESSAGE = "p18_pb.cs_18034"
_RESPONSE_MESSAGE = "p18_pb.sc_18035"

RPC_SPECS = {
    _COMMAND: (
        "polyhedron_redpoint", _REQUEST_MESSAGE, _RESPONSE_MESSAGE, set(), set(),
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    "provider_command": PROVIDER_COMMAND,
    "transaction_kind": "polyhedron_redpoint",
    "rpc": {
        "18034": {
            "request": _REQUEST_MESSAGE,
            "request_fields": [],
            "response": _RESPONSE_MESSAGE,
            "response_fields": ["result"],
        },
    },
    "provider_fields": {
        "activity_id": "positive uint32; authoritative current activity identity",
        "is_new": "strict integer 0 or 1; clear only when it is 1",
        "preservation": "preserve every other field and all provider-level metadata",
    },
    "transaction": {
        "target_id": "activity_id from the current owned 18001 provider",
        "items": [],
        "request": {},
        "timestamp": "server clock, positive uint32",
        "duplicate": "is_new=0 is a successful no-op and adds no ledger entry",
    },
    "effects": {
        "provider": "only matching activity_id is_new 1 becomes 0",
        "own_account": "unchanged",
        "wallet": "unchanged",
        "tasks": "unchanged",
        "notifications": "none; 18034 returns result in 18035",
    },
    "source_sha256": {
        "official_decoded_capture": "f13fdf95e5257c372d31fee2b0d4a1ab0c4b39e2a6e926d0fe435bccd8b694fc",
        "full_upstream_operations_py": "99643f41b164ac88072d70b8a32b33623a379cdc572a71c76742079f21893394",
        "full_schema_json": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "full_seed_json": "2c5a3c0c576e33160ec2acb10c257f195d7a46db6b1f3671f7ad52ddf15c2cfc",
    },
    "source_paths": {
        "official_decoded_capture": "official-sdk/general-business-analysis-v1/decoded.json",
        "full_upstream_operations_py": "qa/upstream-next-20261022/source/operations.py",
        "full_schema_json": "v5_server/artifacts/app307-resource321-static/schema.json",
        "full_seed_json": "qa/h05/local-token-login-20261014-a/local-hall-seed-v5.json",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _provider_identity(provider: object) -> tuple[int, int] | None:
    if type(provider) is not dict:
        return None
    activity_id = provider.get("activity_id")
    is_new = provider.get("is_new")
    if (not _uint(activity_id, positive=True)
            or type(is_new) is not int or is_new not in (0, 1)):
        return None
    return activity_id, is_new


def _valid_seed_provider(values: object) -> tuple[int, int] | None:
    if type(values) is not dict:
        return None
    return _provider_identity(values.get(PROVIDER_COMMAND))


def _fail(code: str) -> None:
    raise ValueError(f"polyhedron-redpoint-{code}")


def make_transaction(command: object, request: object, now: object) -> dict | None:
    """A request without its seed-bound activity identity is not actionable."""
    return None


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    if (type(command) is not int or command != _COMMAND
            or type(request) is not dict or request
            or not _uint(now, positive=True)):
        return None
    identity = _valid_seed_provider(values)
    if identity is None:
        return None
    activity_id, _is_new = identity
    transaction = {
        "kind": "polyhedron_redpoint",
        "target_id": activity_id,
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
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or type(transaction.get("kind")) is not str
            or transaction["kind"] not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("request")) is not dict
            or transaction["request"] != {}):
        _fail("intent-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    identity = _valid_seed_provider(values)
    if identity is not None:
        targets["polyhedron_redpoint"].add(identity[0])
    return targets


class Projector:
    """Project the one owned marker while preserving the complete provider."""

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-context-invalid")
        source = values.get(PROVIDER_COMMAND)
        identity = _provider_identity(source)
        if identity is None:
            _fail("provider-identity-invalid")
        activity_id, is_new = identity
        if transaction["target_id"] != activity_id:
            _fail("activity-mismatch")

        trial = deepcopy(self)
        candidate = deepcopy(source)
        if is_new == 1:
            candidate["is_new"] = 0
        trial._provider = candidate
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

