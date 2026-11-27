"""Persist ordinary client-guide completion IDs through the gear RPC pipeline."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_normal_guides_rules as rules


PROVIDER_COMMAND = 12011
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (PROVIDER_COMMAND, "normal_guide_finish")
TRANSACTION_KINDS = frozenset({"normal_guide_finish"})
RPC_SPECS = {
    12012: (
        "normal_guide_finish",
        "p12_pb.cs_12012",
        "p12_pb.sc_12013",
        {"mod_guide_id"},
        set(),
    ),
}
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False

_UINT32_MAX = 0xFFFFFFFF
_PROVIDER_FIELDS = frozenset({"mod_guide_list"})
_MAX_PROVIDER_GUIDES = 4096
_MAX_ROLE_TRANSACTIONS = 1024
_COMMAND_BY_KIND = {spec[0]: command for command, spec in RPC_SPECS.items()}

RULES_DOCUMENT = {
    "rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "transaction_kind": "normal_guide_finish",
    "replay_key": list(REPLAY_KEY),
    "rpc": [12012, *RPC_SPECS[12012][:3]],
    "configured_guide_count": len(rules.NORMAL_GUIDE_IDS),
    "provider_history_limit": _MAX_PROVIDER_GUIDES,
    "provider_effect": "append only mod_guide_list IDs; preserve every existing ID",
    "response": "12013 result-only ACK; no client provider, hero, inventory, or task notification",
    "side_effects": "completion marker only; no wallet, reward, cost, battle progress, or task progression",
    "client_side_bypasses": "SDK telemetry and local group cooldown remain client-owned; neither is replayed or persisted by this server module",
    "idempotence": "an ID already present in seed or replayed provider succeeds without another ledger write",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("normal-guide-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _checked_provider(value: object) -> tuple[dict, list[int]]:
    if type(value) is not dict or set(value) != _PROVIDER_FIELDS:
        _fail("provider-shape-invalid")
    guide_ids = value["mod_guide_list"]
    if type(guide_ids) is not list or len(guide_ids) > _MAX_PROVIDER_GUIDES:
        _fail("provider-list-invalid")
    seen = set()
    for guide_id in guide_ids:
        if not _uint(guide_id, positive=True) or guide_id in seen:
            _fail("provider-id-invalid")
        seen.add(guide_id)
    return value, guide_ids


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"mod_guide_id"}):
        return None
    guide_id = request.get("mod_guide_id")
    if not _uint(guide_id, positive=True) or not rules.supports_guide_id(guide_id):
        return None
    return {"mod_guide_id": guide_id}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    guide_id = normalized["mod_guide_id"]
    transaction = {
        "kind": RPC_SPECS[command][0],
        "target_id": guide_id,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) != {
            "kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str
            or transaction["kind"] not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or not rules.supports_guide_id(transaction["target_id"])
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    command = _COMMAND_BY_KIND[transaction["kind"]]
    normalized = _normalized_request(command, transaction.get("request"))
    if (normalized is None or normalized != transaction["request"]
            or normalized["mod_guide_id"] != transaction["target_id"]):
        _fail("intent-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {"normal_guide_finish": set()}
    try:
        _checked_provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return {"normal_guide_finish": set()}
    return {"normal_guide_finish": set(rules.NORMAL_GUIDE_IDS)}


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
    """Replay ordinary completion IDs onto only provider 12011."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(_checked_provider(provider)[0]) if provider is not None else None
        self._finished_ids: list[int] = []
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-input-invalid")
        provider = values.get(PROVIDER_COMMAND)
        if provider is None:
            provider = self._provider
        provider, current_ids = _checked_provider(provider)

        trial = deepcopy(self)
        target_id = transaction["target_id"]
        projected_ids = set(current_ids)
        projected_ids.update(trial._finished_ids)
        projected_ids.add(target_id)
        if len(projected_ids) > _MAX_PROVIDER_GUIDES:
            _fail("provider-list-limit")
        if target_id not in current_ids and target_id not in trial._finished_ids:
            trial._finished_ids.append(target_id)
        trial._provider = deepcopy(provider)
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

    def _merge(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if not self._finished_ids:
            return values

        provider_value = values.get(PROVIDER_COMMAND)
        if provider_value is None:
            provider_value = self._provider
        provider_value, history = _checked_provider(provider_value)
        projected = list(history)
        seen = set(history)
        for guide_id in self._finished_ids:
            if guide_id not in seen:
                projected.append(guide_id)
                seen.add(guide_id)
        if len(projected) > _MAX_PROVIDER_GUIDES:
            _fail("provider-list-limit")

        provider = dict(provider_value)
        provider["mod_guide_list"] = projected
        values[PROVIDER_COMMAND] = provider
        return values

    def render_into(self, values: object) -> dict:
        """Overlay the owned provider into the root mapping in place."""
        return self._merge(values)

    def replay_into(self, values: object) -> dict:
        """Overlay only completion IDs into the private replay view."""
        return self._merge(values)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS",
    "EXTRA_PROVIDER_COMMANDS",
    "NO_TASK_EFFECT",
    "NOTIFY_HERO",
    "NOTIFY_PROVIDER",
    "PROVIDER_COMMAND",
    "REPLAY_KEY",
    "RESULT_ONLY_RESPONSE",
    "RPC_SPECS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "TRANSACTION_KINDS",
    "Projector",
    "allowed_targets",
    "failure_response",
    "make_transaction",
    "validate_intent",
    "validate_response",
    "validate_transaction",
]
