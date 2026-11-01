"""Replay the two Mythic menu read flags over their initialized providers.

The frozen MythicData closures prove that SetIsNewDifficulty shares its
backing value with ``44019.is_new_difficulty``, while SetIsNewHotLevel shares
its backing value with ``44023.is_new_difficulty``. Each read request is empty
and its callback is result-only. These intents clear only the relevant local
field; the 44023 overlay is rendered after the weekly provider projector.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 44019
REPLAY_KEY = (44019, "weekly_read_marks")
DEPENDENCY_PROVIDER_COMMANDS = (44023,)
EXTRA_PROVIDER_COMMANDS = (44023,)
TRANSACTION_KINDS = frozenset({
    "mythic_difficulty_read_mark",
    "mythic_hot_level_read_mark",
})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False

_UINT32_MAX = 0xFFFFFFFF
_READS = {
    44014: ("mythic_difficulty_read_mark", 44019),
    44032: ("mythic_hot_level_read_mark", 44023),
}
_COMMANDS_BY_KIND = {kind: command for command, (kind, _provider) in _READS.items()}
_FIELD = "is_new_difficulty"

RULES_DOCUMENT = {
    "format": 1,
    "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "source": {
        "MythicAction_sha256": "521b2982482752bc50ac86a4d109f88b84b192b83beec682936b5efc4a08457a",
        "MythicData_sha256": "b9f8255be72c9052cd56dce4357f5b6e3cd2d1f9bbc2f8e06dd18143bef4fc91",
        "MythicView_sha256": "d08a271f0b7148ec661c0a851df687672af5a4f2db7d601c1a2afaeeca3e4a77",
        "MythicUltimateView_sha256": "ca48907061586e4d0d3a9c7dd832bbcc1baa9dc21deca3e4676a846d55f13daf",
        "MythicFinalTeamView_sha256": "1206988ea5a2f4c88e12993491fbb5e3f64c1be5bce3390ed1b63111363b7c4b",
        "MythicAction_trace_sha256": "4b03e01b2e29f0ff7068dda2e816da107925e918141736ce21ca19aea6ccb440",
        "MythicData_trace_sha256": "87d24a01f1e1bcd9c1bd5077b6662fee979b1d9a90d2a23ca19dd2bc77f88af3",
    },
    "rpcs": {
        "44014": {
            "request": "p44_pb.cs_44014 {}",
            "response": "p44_pb.sc_44015 {result:uint32}",
            "effect": "SetIsNewDifficulty(false) before sending; the success callback only reads result.",
            "provider": "44019.is_new_difficulty",
        },
        "44032": {
            "request": "p44_pb.cs_44032 {}",
            "response": "p44_pb.sc_44033 {result:uint32}",
            "effect": "SetIsNewHotLevel(false) before sending; the success callback only reads result.",
            "provider": "44023.is_new_difficulty",
        },
    },
    "data_mapping": {
        "difficulty": "InitMythicUserPublicData proto 4 reads is_new_difficulty into upvalue 2. Set/GetIsNewDifficulty use the same closure descriptor 32784.",
        "hot_level": "InitFinalMythicUserData proto 3 reads is_new_difficulty into upvalue 6. Get/SetIsNewHotLevel use the same closure descriptor 32790.",
    },
    "state": "Clear only a currently true boolean. An already false field is a successful no-op. Preserve all other provider fields and metadata; never grant rewards or alter challenge/settlement state.",
    "integration": "Use a unique REPLAY_KEY and render the boolean overlays after whole-provider projectors. 44023 is also published through EXTRA_PROVIDER_COMMANDS so subsequent weekly intents receive the changed provider.",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

RPC_SPECS = {
    44014: ("mythic_difficulty_read_mark", "p44_pb.cs_44014", "p44_pb.sc_44015",
            set(), set()),
    44032: ("mythic_hot_level_read_mark", "p44_pb.cs_44032", "p44_pb.sc_44033",
            set(), set()),
}


def _fail(code: str) -> None:
    raise ValueError("weekly-read-mark-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _normalized_request(command: object, request: object) -> tuple[str, int] | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or request):
        return None
    kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if fields or repeated:
        return None
    return kind, command


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    kind, target_id = normalized
    transaction = {
        "kind": kind,
        "target_id": target_id,
        "items": [],
        "timestamp": now,
        "request": {},
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or type(transaction.get("request")) is not dict
            or transaction["request"] != {}):
        _fail("intent-invalid")
    command = _COMMANDS_BY_KIND[transaction["kind"]]
    if transaction["target_id"] != command:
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


def _validated_provider(value: object, command: int) -> dict:
    if type(value) is not dict or type(value.get(_FIELD)) is not bool:
        _fail(f"provider-{command}-invalid")
    return deepcopy(value)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is not dict:
        return targets
    for command, (kind, provider_command) in _READS.items():
        provider = values.get(provider_command)
        # Capabilities describe an initialized owned provider, not its current
        # unread value. A later weekly update may make a false flag true.
        if type(provider) is dict and type(provider.get(_FIELD)) is bool:
            targets[kind].add(command)
    return targets


class Projector:
    """Replay field-level read marks after the providers that own full state."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = True

    def __init__(self, values: object):
        values = values if type(values) is dict else {}
        self._provider = None  # h07_gear_rpc checkpoint compatibility.
        self._provider_cache = {
            command: deepcopy(values[command])
            for command in (44019, 44023) if type(values.get(command)) is dict
        }
        self._cleared_provider_commands: set[int] = set()
        self._provider_updates: dict[int, dict] = {}
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(values) is not dict:
            _fail("projection-values-invalid")
        command = transaction["target_id"]
        _kind, provider_command = _READS[command]
        provider = _validated_provider(values.get(provider_command), provider_command)
        trial = deepcopy(self)
        trial._provider_cache[provider_command] = deepcopy(provider)
        trial._provider_updates = {}
        trial._response = {"result": 0}
        if provider[_FIELD] is True:
            provider[_FIELD] = False
            trial._provider_cache[provider_command] = deepcopy(provider)
            trial._cleared_provider_commands.add(provider_command)
            if provider_command != PROVIDER_COMMAND:
                # Publish the full secondary provider in ledger order. The
                # render-last projector below still overlays only this flag.
                trial._provider_updates = {provider_command: deepcopy(provider)}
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

    def _merge(self, values: object, *, partial: bool):
        if type(values) is not dict:
            _fail("render-values-invalid")
        if not self._cleared_provider_commands:
            return values
        for command in sorted(self._cleared_provider_commands):
            if command in values:
                provider = _validated_provider(values[command], command)
                self._provider_cache[command] = deepcopy(provider)
            elif partial and command in self._provider_cache:
                provider = _validated_provider(self._provider_cache[command], command)
            else:
                _fail(f"provider-{command}-unavailable")
            provider[_FIELD] = False
            values[command] = provider
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, partial=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, partial=True)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "REPLAY_KEY",
    "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "TRANSACTION_KINDS", "Projector", "allowed_targets", "failure_response",
    "make_transaction", "validate_intent", "validate_response", "validate_transaction",
]
