"""Atomic 68156 skin-story finish-pop reward claims."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_item_grants
from v5_server.business import h08_skin_story_reward_rules as rules


PROVIDER_COMMAND = 68155
DEPENDENCY_PROVIDER_COMMANDS = (17009,)
EXTRA_PROVIDER_COMMANDS = ()
TRANSACTION_KINDS = frozenset({"skin_story_reward"})
RPC_SPECS = {
    68156: ("skin_story_reward", "p68_pb.cs_68156", "p68_pb.sc_68157",
            {"skin_id"}, set()),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = True

_UINT32_MAX = 0xFFFFFFFF
_MAX_PENDING_SKINS = 4096
_COMMAND_BY_KIND = {spec[0]: command for command, spec in RPC_SPECS.items()}
_REWARDS = {
    skin_id: [{"id": item_id, "num": amount}
              for item_id, amount in reward_rows]
    for skin_id, reward_rows in rules.REWARDS_BY_SKIN.items()
}

RULES_DOCUMENT = {
    "rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "transaction_kind": "skin_story_reward",
    "rpc": RPC_SPECS[68156][:3],
    "ownership_cap": "known skin 108502 when 68155 is structurally valid, regardless of pending entitlement",
    "provider_effect": "consume every pending skin_id occurrence for the requested skin; preserve other entries and metadata",
    "qualification": "supported skin must currently be pending in projected 68155.skin_id",
    "wallet_effect": "10009 x 1 through h08_item_grants; canonical source 17009",
    "response": "68157 result-only ACK; client applies the configured story_item itself",
    "failure": "result=2 and no provider, wallet, or ledger write",
    "notifications": "17023 absolute inventory update before 68157; no provider or hero notification",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("skin-story-reward-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"skin_id"}
            or not _uint(request.get("skin_id"), positive=True)):
        return None
    return {"skin_id": request["skin_id"]}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    transaction = {
        "kind": RPC_SPECS[command][0],
        "target_id": normalized["skin_id"],
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    """Keep context construction provider-aware but leave entitlement to replay.

    The cap is static for every structurally valid provider. Qualification must
    run against the current replay projection, not a potentially stale seed.
    """
    if type(values) is not dict:
        return None
    try:
        _read_provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return None
    return make_transaction(command, request, now)


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    command = _COMMAND_BY_KIND[transaction["kind"]]
    normalized = _normalized_request(command, transaction.get("request"))
    if (normalized is None or normalized != transaction["request"]
            or normalized["skin_id"] != transaction["target_id"]):
        _fail("intent-invalid")


validate_transaction = validate_intent


def _read_provider(value: object) -> tuple[dict, list[int], set[int]]:
    if type(value) is not dict:
        _fail("provider-missing-or-invalid")
    pending = value.get("skin_id", [])
    if (type(pending) is not list or len(pending) > _MAX_PENDING_SKINS
            or any(not _uint(skin_id, positive=True) for skin_id in pending)):
        _fail("provider-pending-invalid")
    return deepcopy(value), list(pending), set(pending)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    value = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    try:
        _read_provider(value)
    except ValueError:
        return targets
    # SettingsStore owns a cold-start cap, so keep it independent of pending
    # state. Projector.preview validates the live entitlement on every replay.
    targets["skin_story_reward"].add(rules.SUPPORTED_SKIN_ID)
    return targets


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _normalized_request(command, request)
    return (normalized is not None
            and normalized["skin_id"] in _REWARDS
            and type(response) is dict and set(response) == {"result"}
            and type(response.get("result")) is int and response["result"] == 0)


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if _uint(result, positive=True) else 2
    return {"result": code}


class Projector:
    """Replay pending finish-pop entitlements and their fixed stack reward."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        value = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(value) if type(value) is dict else None
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        value = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        provider, pending_ids, pending_set = _read_provider(value)
        skin_id = transaction["target_id"]
        if skin_id not in _REWARDS:
            _fail("skin-unsupported")
        if skin_id not in pending_set:
            _fail("skin-not-pending")
        # The client stores pending as a boolean map. Remove all duplicate list
        # encodings of this same entitlement while granting it exactly once.
        provider["skin_id"] = [pending_id for pending_id in pending_ids
                               if pending_id != skin_id]
        trial = deepcopy(self)
        trial._provider = provider
        trial._response = {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("projection-state-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        skin_id = transaction["target_id"]
        rewards = deepcopy(_REWARDS[skin_id])
        grant = h08_item_grants.grant_rewards(
            own, values, rewards, transaction["timestamp"],
        )
        expected_rewards = {rules.REWARD_ITEM_ID: rules.REWARD_AMOUNT}
        expected_sources = {
            rules.REWARD_ITEM_ID: h08_item_grants.wallet_provider(rules.REWARD_ITEM_ID),
        }
        if (grant.own != own or grant.provider_updates or grant.notifications
                or grant.wallet_rewards != expected_rewards
                or grant.wallet_sources != expected_sources
                or expected_sources[rules.REWARD_ITEM_ID] != 17009):
            _fail("reward-has-secondary-effects")

        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in grant.wallet_rewards.items():
            source = grant.wallet_sources[item_id]
            current = next_balances.get(item_id, 0)
            if (not _uint(current) or current > _UINT32_MAX - amount
                    or (item_id in next_sources and next_sources[item_id] != source)):
                _fail("wallet-overflow-or-source-conflict")
            next_balances[item_id] = current + amount
            next_sources[item_id] = source

        # Commit after all qualification, item-route, and wallet checks passed.
        self._provider = trial._provider
        self._response = trial._response
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return rewards

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is None:
            _fail("authoritative-provider-missing")
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: object) -> dict:
        return self.render_into(values)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "Projector",
    "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "TRANSACTION_KINDS", "allowed_targets", "failure_response", "make_transaction",
    "make_transaction_from_seed", "validate_intent", "validate_response",
    "validate_transaction",
]
