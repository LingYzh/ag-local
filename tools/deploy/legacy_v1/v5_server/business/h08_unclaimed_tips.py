"""Replay client-local reads of initialized unclaimed-tip entries.

The frozen client sends 12024 with an ``id`` and removes that entry from its
12023 map only after a successful 12025 result. This module records that local
read mark over the initialization-time provider rows. It does not infer what
the stage means and does not grant mail, items, currency, or other rewards.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 12023
REPLAY_KEY = (12023, "unclaimed_tip_read")
TRANSACTION_KINDS = frozenset({"unclaimed_tip_read"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False

RPC_SPECS = {
    12024: ("unclaimed_tip_read", "p12_pb.cs_12024", "p12_pb.sc_12025",
            {"id"}, set()),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "Remove only an id already present in the initialization-time 12023.reward list; preserve every other row and provider field.",
    "eligibility": "A row with {id,stage} establishes local read-mark capability even when stage is 0. Stage semantics are unknown and are not treated as reward eligibility. Empty or malformed initialization provider yields no allowed targets.",
    "duplicate": "Reading an already removed initialized id is a successful no-op; a no-op does not append another transaction. Unknown or uninitialized ids reject atomically.",
    "state": "The 12024 request carries only id. On successful 12025 the frozen client removes that id from its local unclaimed map. The projector overlays that deletion after complete-provider projectors and preserves unrelated rows and fields.",
    "effects": "Result-only 12025. No reward, cost, mail creation, provider push, hero notification, or task progress is inferred or produced.",
    "persistence": "A local role transaction with the plan's local timestamp replays the client read mark across SettingsStore reload. The official server-side effect is not inferred from client code or one successful wire response.",
    "rpcs": {
        "12023": "p12_pb.sc_12023.reward[] rows {id:uint32, stage:uint32}; initialize the fixed capability set from these rows.",
        "12024": "p12_pb.cs_12024 {id:uint32}.",
        "12025": "p12_pb.sc_12025 {result:uint32}; accepted local response is result=0 only.",
    },
    "source": {
        "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "PlayerAction_sha256": "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834",
        "PlayerAction_trace_sha256": "780c163889455b70c42de46d4d36cb1ae844d760beffdb43940c9ddfb6bf4aab",
        "PlayerData_sha256": "92a08572c3e413bc7ffa539489ceca92ea35a7a8c12503e2d66180510b6f9d4c",
        "PlayerData_trace_sha256": "66f365cd849abafd0209ef2ba242a241bc075ce0066ac8d22e30cbbe770ae7ef",
        "BossAdvanceSwitchView_sha256": "3e8b5f02c165cb11cfd2bc2247f73fc59e135e5d1a8407c0e3b7d9913a4dec69",
        "BossAdvanceSwitchView_trace_sha256": "9b519f56fdeaa9f03a6b1ed38812fff0b887d4cb3e3de3c9bcdfe7317274383e",
        "BossSwitchView_sha256": "4a1bec4aada66cb222cee3b7799ae92962aa273d9895b8cbc853d59450d88a25",
        "BossSwitchView_trace_sha256": "af35e157669717b83abdbf9b8b0e52570c29895cb1b79651a5376bd3be7a04d7",
        "MailConst_sha256": "8c87ca32a191b819627ead80ad1ac49efd4f3ed729d4e2b1a8e24a0f58ce8181",
        "MailConst_trace_sha256": "ea8e550f89a017f3a62826bea89369f2baba6b517727ef4321006165d3272d53",
    },
    "sample": {
        "run_id": "812b111c-ac9e-4005-9324-ccf373a04da5",
        "decoded_sha256": "6f212ced80c6470eeb544ec959af23275c801234aff94d2744953aa04246d4d4",
        "observation": "Initialization included id=2, stage=0; one 12024 {id:2} received 12025 {result:0}. This verifies wire shape and one client-visible success only; it does not establish reward or mail behavior.",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

_UINT32_MAX = 0xFFFFFFFF
_MAX_REWARD_ROWS = 4096
_KIND = "unclaimed_tip_read"


def _fail(code: str) -> None:
    raise ValueError("unclaimed-tip-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    minimum = 1 if positive else 0
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"id"}
            or not _uint(request["id"], positive=True)):
        return None
    return {"id": request["id"]}


def _validated_provider(value: object) -> tuple[dict, list[dict], dict[int, dict]]:
    if type(value) is not dict or type(value.get("reward")) is not list:
        _fail("provider-invalid")
    provider = deepcopy(value)
    rows = provider["reward"]
    if len(rows) > _MAX_REWARD_ROWS:
        _fail("provider-too-long")
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict or set(row) != {"id", "stage"}
                or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("stage")) or row["id"] in by_id):
            _fail("row-invalid")
        by_id[row["id"]] = row
    return provider, rows, by_id


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {_KIND: set()}
    if type(values) is not dict or PROVIDER_COMMAND not in values:
        return targets
    try:
        _provider, _rows, by_id = _validated_provider(values[PROVIDER_COMMAND])
    except ValueError:
        return targets
    targets[_KIND] = set(by_id)
    return targets


def make_transaction(command: object, request: object, now: object) -> dict | None:
    """A seed-bound provider is required; the generic factory cannot grant access."""
    return None


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True) or type(values) is not dict:
        return None
    try:
        _provider, _rows, by_id = _validated_provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return None
    target = normalized["id"]
    if target not in by_id:
        return None
    transaction = {
        "kind": _KIND,
        "target_id": target,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != _KIND
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    normalized = _normalized_request(12024, transaction.get("request"))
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
    """Overlay local removals after complete-provider projectors."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = True

    def __init__(self, values: object):
        self._provider: dict | None = None
        self._initialized_ids: set[int] = set()
        self._read_ids: set[int] = set()
        self._provider_updates: dict = {}
        self._response = {"result": 0}
        if type(values) is dict and PROVIDER_COMMAND in values:
            provider, _rows, by_id = _validated_provider(values[PROVIDER_COMMAND])
            self._provider = provider
            self._initialized_ids = set(by_id)

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        target = transaction["target_id"]
        if target not in self._initialized_ids:
            _fail("target-not-initialized")
        if PROVIDER_COMMAND in values:
            provider, _rows, by_id = _validated_provider(values[PROVIDER_COMMAND])
        elif self._provider is not None:
            provider, _rows, by_id = _validated_provider(self._provider)
        else:
            _fail("provider-unavailable")
        if target not in by_id and target not in self._read_ids:
            _fail("target-missing")

        trial = deepcopy(self)
        trial._read_ids.add(target)
        trial._provider = deepcopy(provider)
        candidate = dict(values)
        trial._merge(candidate, detached=True)
        trial._provider = deepcopy(candidate[PROVIDER_COMMAND])
        trial._response = {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("wallet-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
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
            provider, rows, _by_id = _validated_provider(values[PROVIDER_COMMAND])
        elif partial and self._provider is not None:
            provider, rows, _by_id = _validated_provider(self._provider)
        else:
            _fail("provider-unavailable")
        candidate = dict(provider)
        candidate["reward"] = [
            row for row in rows if row["id"] not in self._read_ids
        ]
        values[PROVIDER_COMMAND] = deepcopy(candidate) if detached else candidate
        self._provider = deepcopy(candidate)
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True, partial=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False, partial=True)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "REPLAY_KEY",
    "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "TRANSACTION_KINDS", "Projector", "allowed_targets", "failure_response",
    "make_transaction", "make_transaction_from_seed", "validate_intent",
    "validate_response", "validate_transaction",
]
