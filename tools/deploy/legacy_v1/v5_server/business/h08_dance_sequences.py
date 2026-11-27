"""Delete an existing private Idol Dance DIY sequence by its saved position."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 58195
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (58195, "dance_diy_sequence")
TRANSACTION_KINDS = frozenset({"dance_diy_sequence_delete"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RENDER_LAST = True

_COMMAND = 58200
_UINT32_MAX = 0xFFFFFFFF
_MAX_SEQUENCE_ROWS = 4096
_REQUEST_FIELDS = {"pos"}
RPC_SPECS = {
    _COMMAND: (
        "dance_diy_sequence_delete", "p58_pb.cs_58200", "p58_pb.sc_58201",
        _REQUEST_FIELDS, set(),
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "Delete only an existing private 58195.sequence_list row selected by 58200.pos; the frozen GetDanceDIYAvailableSlotIdx starts at position 1 and scans through DanceDIYSlotLimit, so supported positions are positive. shared_sequence_list is outside the operation.",
    "duplicate": "A missing position is rejected; the client sends an existing MyData row once and its success callback removes it locally.",
    "effects": {
        "provider": "58195.sequence_list row removal only; all other rows and fields are preserved.",
        "wallet": "unchanged",
        "tasks": "unchanged",
        "timers": "none",
        "notifications": "result only; successful client callback invokes SetDanceDIYSequence(pos,nil) and OnDanceDIYUpdate locally.",
    },
    "source_sha256": {
        "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "IdolTraineeAction": "7d62667839164fb976c1dd3e2e90c0336755428b985bd354b9e388a8ac961e0a",
        "IdolTraineeData": "36f53ec0f65d6f46354f9ef1ccb759970bea7374faee00eb7127a7eec897217a",
        "IdolTraineeConst": "df3715e60c4cde178fe32110bfb0b7f8605cfb0375b27b5479e6ed5327718d22",
        "DanceDIYMainView": "a881de479534df7cb2bf14c4203e99f13ea852914df501216b70d8bf17ad264d",
        "IdolTraineeData": "36f53ec0f65d6f46354f9ef1ccb759970bea7374faee00eb7127a7eec897217a",
    },
    "wire": {
        "cs_58200": ["pos:uint32 required"],
        "sc_58201": ["result:uint32 required"],
        "ui_scope": "DanceDIYMainView.OnDelItem sends only when item.source == DataSource.MyData (1); IdolTraineeData.GetDanceDIYAvailableSlotIdx starts at pos=1 and checks through DanceDIYSlotLimit.",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _sequence_rows(values: object) -> tuple[dict, dict[int, dict]]:
    if type(values) is not dict:
        raise ValueError("dance-sequence-values-invalid")
    provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict:
        raise ValueError("dance-sequence-provider-invalid")
    rows_value = provider.get("sequence_list", [])
    if type(rows_value) is not list or len(rows_value) > _MAX_SEQUENCE_ROWS:
        raise ValueError("dance-sequence-list-invalid")
    rows: dict[int, dict] = {}
    for row in rows_value:
        if (type(row) is not dict or not _uint(row.get("pos"), positive=True)
                or type(row.get("base_sequence")) is not dict
                or row["pos"] in rows):
            raise ValueError("dance-sequence-row-invalid")
        rows[row["pos"]] = row
    return provider, rows


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if (type(command) is not int or command != _COMMAND
            or type(request) is not dict or set(request) != _REQUEST_FIELDS
            or not _uint(request.get("pos"), positive=True)
            or not _uint(now, positive=True)):
        return None
    pos = request["pos"]
    return {
        "kind": "dance_diy_sequence_delete",
        "target_id": pos,
        "items": [],
        "timestamp": now,
        "request": {"pos": pos},
    }


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None:
        return None
    try:
        _provider, rows = _sequence_rows(values)
    except ValueError:
        return None
    return transaction if transaction["target_id"] in rows else None


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "dance_diy_sequence_delete"
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("request")) is not dict
            or set(transaction["request"]) != _REQUEST_FIELDS
            or transaction["request"].get("pos") != transaction["target_id"]
            or type(transaction["request"].get("pos")) is not int
            or not _uint(transaction["request"].get("pos"), positive=True)):
        raise ValueError("dance-sequence-intent-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    try:
        _provider, rows = _sequence_rows(values)
    except ValueError:
        rows = {}
    return {"dance_diy_sequence_delete": set(rows)}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._delete_positions: set[int] = set()

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        _provider, rows = _sequence_rows(values)
        pos = transaction["target_id"]
        if pos not in rows:
            raise ValueError("dance-sequence-position-not-owned")
        trial = deepcopy(self)
        trial._delete_positions.add(pos)
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            raise ValueError("dance-sequence-inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            raise ValueError("dance-sequence-unexpected-inventory-effect")
        self._delete_positions = trial._delete_positions
        return []

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            raise ValueError("dance-sequence-render-invalid")
        if not self._delete_positions:
            return values
        provider = values.get(PROVIDER_COMMAND)
        if provider is None:
            provider = self._provider
        if type(provider) is not dict:
            raise ValueError("dance-sequence-provider-invalid")
        rows = provider.get("sequence_list", [])
        if type(rows) is not list:
            raise ValueError("dance-sequence-list-invalid")
        # Validate before filtering so malformed rows cannot silently disappear.
        _provider, by_pos = _sequence_rows({PROVIDER_COMMAND: provider})
        candidate = deepcopy(provider) if detached else dict(provider)
        candidate["sequence_list"] = [
            row for row in rows if row["pos"] not in self._delete_positions
        ]
        values[PROVIDER_COMMAND] = candidate
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "RENDER_LAST", "REPLAY_KEY",
    "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "TRANSACTION_KINDS", "Projector", "allowed_targets", "make_transaction",
    "make_transaction_from_seed", "validate_intent", "validate_transaction",
]
