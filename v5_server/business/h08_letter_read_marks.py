"""Replay the client's local read mark for an initialized special letter.

Frozen LetterData bytecode sets ``isViewed`` to true: proto 5 PC 6 loads
``KPRI d=2`` and PC 7 stores ``isViewed``; initialization proto 1 PC 20 reads
the provider's ``is_viewed`` and PC 21 copies it to ``isViewed``. ReadLetter
sends 30018 and immediately calls CacheReadFlag without waiting for or
consulting the 30019 callback. This projector preserves that deterministic
client behavior across local role-transaction replay. It does not claim that
the official service persists the changed flag.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

PROVIDER_COMMAND = 30017
REPLAY_KEY = (30017, "letter_read_marks")
TRANSACTION_KINDS = frozenset({"letter_read_mark"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False

RPC_SPECS = {
    30018: ("letter_read_mark", "p30_pb.cs_30018", "p30_pb.sc_30019",
            {"id"}, set()),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "Existing 30017.letter_list rows only; set is_viewed to true and preserve row metadata.",
    "duplicate": "An existing true mark is a successful no-op with no ledger append; unknown ids and invalid source flags reject atomically.",
    "client_effect": "ReadLetter sends 30018(id), then immediately calls CacheReadFlag(id) without awaiting or checking 30019. CacheReadFlag sets isViewed=true (frozen LetterData proto 5 PC 6 KPRI d=2=true, PC 7 TSETS isViewed) and emits LETTER_READ_UPDATE(id). Initialization proto 1 PC 20 reads is_viewed and PC 21 copies it to isViewed.",
    "response": "30019 result only; OnCheckLetter is empty; no reward, cost, provider push, task event or 14007 notification.",
    "persistence": "Local compatibility replay over the authoritative 30017 initial list. No evidence is claimed for official server persistence of this mutation.",
    "source": {
        "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "LetterAction_sha256": "241df211ed4728bf3feb1944cefa151ea2c638a34bb5d0231e97a1ca28b0af1d",
        "LetterAction_trace_sha256": "d8b0b18306f856e0b376097d7ff58749a26d00001d2c2e9cd86b59247f0eb2c3",
        "LetterData_sha256": "ba5d38ecca8fcb2efd47da521e28a1f1c0e7ae6f8f061a9b9d9815a7bc1ad8be",
        "LetterData_trace_sha256": "a24dc9d83a2b51335e7bbc65fe4e33606b0c5653d2ce2fc16ee14af530c7205f",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

_UINT32_MAX = 0xFFFFFFFF
_MAX_LETTERS = 4096


def _fail(code: str) -> None:
    raise ValueError("letter-read-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return type(value) is int and (1 if positive else 0) <= value <= _UINT32_MAX


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"id"}
            or not _uint(request["id"], positive=True)):
        return None
    return {"id": request["id"]}


def _letters(value: object) -> tuple[dict, list[dict], dict[int, dict]]:
    if type(value) is not dict or type(value.get("letter_list")) is not list:
        _fail("provider-invalid")
    provider = deepcopy(value)
    rows = provider["letter_list"]
    if len(rows) > _MAX_LETTERS:
        _fail("provider-too-long")
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                or row["id"] in by_id or type(row.get("is_viewed")) is not bool):
            _fail("row-invalid")
        by_id[row["id"]] = row
    return provider, rows, by_id


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {"letter_read_mark": set()}
    try:
        return {"letter_read_mark": set(_letters(values.get(PROVIDER_COMMAND))[2])}
    except ValueError:
        return {"letter_read_mark": set()}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    return {
        "kind": "letter_read_mark",
        "target_id": normalized["id"],
        "items": [],
        "timestamp": now,
        "request": normalized,
    }


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "letter_read_mark"
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    normalized = _normalized_request(30018, transaction.get("request"))
    if normalized is None or normalized != transaction["request"]:
        _fail("intent-invalid")
    if normalized["id"] != transaction["target_id"]:
        _fail("intent-invalid")


validate_transaction = validate_intent


def validate_response(command: object, request: object, response: object) -> bool:
    return (
        _normalized_request(command, request) is not None
        and type(response) is dict and set(response) == {"result"}
        and type(response["result"]) is int and response["result"] == 0
    )


def failure_response(command: object, request: object, result: object) -> dict[str, int]:
    code = result if _uint(result, positive=True) else 2
    return {"result": code}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    # The main 30017 provider projector must run before this field-level overlay.
    RENDER_LAST = True

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._read_ids: set[int] = set()

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        _provider, _rows, by_id = _letters(values.get(PROVIDER_COMMAND))
        target = transaction["target_id"]
        if target not in by_id:
            _fail("letter-not-initialized")
        trial = deepcopy(self)
        trial._read_ids.add(target)
        candidate = dict(values)
        trial._merge(candidate, detached=True)
        trial._provider = deepcopy(candidate[PROVIDER_COMMAND])
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("wallet-invalid")
        trial, _own, costs, refunds = self.preview(transaction, own, values, shared=True)
        if costs or refunds:
            _fail("unexpected-cost")
        self.__dict__.update(trial.__dict__)
        return []

    def _merge(self, values: object, *, detached: bool, partial: bool = False):
        if type(values) is not dict:
            _fail("render-invalid")
        if not self._read_ids:
            return values
        if PROVIDER_COMMAND in values:
            provider, rows, by_id = _letters(values[PROVIDER_COMMAND])
        elif partial and self._provider is not None:
            provider, rows, by_id = _letters(self._provider)
        else:
            _fail("provider-unavailable")
        missing = self._read_ids - by_id.keys()
        if missing and not partial:
            _fail("letter-disappeared")
        if missing:
            cached_provider, _cached_rows, cached_by_id = _letters(self._provider)
            if not missing.issubset(cached_by_id):
                _fail("letter-disappeared")
            provider = dict(provider, letter_list=[
                *rows, *(deepcopy(cached_by_id[ident]) for ident in sorted(missing)),
            ])
            rows = provider["letter_list"]
            by_id = {row["id"]: row for row in rows}
        candidate = dict(provider)
        candidate["letter_list"] = [
            dict(row, is_viewed=True) if row["id"] in self._read_ids else row
            for row in rows
        ]
        values[PROVIDER_COMMAND] = deepcopy(candidate) if detached else candidate
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True, partial=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)
