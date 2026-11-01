"""Atomic local 73022 relation-story reward claims."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_relation_story_reward_rules as rules


PROVIDER_COMMAND = 73007
DEPENDENCY_PROVIDER_COMMANDS = (14009, 15009)
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = "h08_relation_story_rewards"
TRANSACTION_KINDS = frozenset({"relation_story_reward"})
RPC_SPECS = {
    73022: ("relation_story_reward", "p73_pb.cs_73022", "p73_pb.sc_73023",
            {"id"}, set()),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = False

_UINT32_MAX = 0xFFFFFFFF
_MAX_RECEIPTS = 4096
_SOURCE_FIELDS = {15009: "currency_list"}
_COMMAND_BY_KIND = {spec[0]: command for command, spec in RPC_SPECS.items()}

RULES_DOCUMENT = {
    "rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "dependencies": list(DEPENDENCY_PROVIDER_COMMANDS),
    "transaction_kind": "relation_story_reward",
    "rpc": RPC_SPECS[73022][:3],
    "ownership_cap": "all statically supported reward IDs when 73007 is a dict and got_reward_id_list is omitted or a valid repeated uint32 list",
    "provider_effect": "append the requested HeroRelationCfg.id once; preserve provider fields and existing receipts",
    "wallet_effect": "grant currency item 1 x 30 through 15009 int32 balance projection",
    "failure": "result=2, empty reward_list, no provider or wallet writes",
    "notifications": "absolute 17023 then 73023 ACK; no 73007 push, hero push, or task effects",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("relation-story-reward-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"id"}
            or not _uint(request.get("id"), positive=True)):
        return None
    # Unknown positive uint32 IDs remain well-formed intents. Projector.preview
    # rejects them as a soft result=2 business response before anything commits.
    return {"id": request["id"]}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    transaction = {
        "kind": RPC_SPECS[command][0],
        "target_id": normalized["id"],
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    validate_intent(transaction)
    return transaction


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
            or normalized["id"] != transaction["target_id"]):
        _fail("intent-invalid")


validate_transaction = validate_intent


def _read_provider(value: object) -> tuple[dict, set[int]]:
    if type(value) is not dict:
        _fail("provider-missing-or-invalid")
    receipts = value.get("got_reward_id_list", [])
    if type(receipts) is not list:
        _fail("provider-receipts-invalid")
    if (len(receipts) > _MAX_RECEIPTS
            or any(not _uint(reward_id) for reward_id in receipts)):
        _fail("provider-receipts-invalid")
    # Keep unknown historical IDs and duplicate legacy entries intact. The
    # receipt list is a protobuf repeated uint32; when the legal empty field is
    # omitted, normalize it locally before appending the first successful claim.
    provider = deepcopy(value)
    provider.setdefault("got_reward_id_list", [])
    return provider, set(receipts)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    try:
        _read_provider(provider)
    except ValueError:
        return targets
    # Capability is static for a structurally valid initialized provider. A
    # currently claimed or temporarily ineligible ID remains a valid target.
    return {"relation_story_reward": set(rules.SUPPORTED_REWARD_IDS)}


def allowed_role_targets(values: object) -> dict[str, set[int]]:
    """Compatibility alias for account initialization capability builders."""
    return allowed_targets(values)


def _owned_heroes(own: object) -> dict[int, dict]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("hero-provider-invalid")
    rows = own["hero_info_list"]
    if len(rows) > _MAX_RECEIPTS:
        _fail("hero-list-too-long")
    heroes: dict[int, dict] = {}
    for row in rows:
        if type(row) is not dict:
            _fail("hero-row-invalid")
        base = row.get("hero_base_info")
        hero_id, unlocked = (base.get("id") if type(base) is dict else None,
                             row.get("unlock"))
        if (not _uint(hero_id, positive=True) or type(unlocked) is not int
                or unlocked not in (0, 1) or hero_id in heroes):
            _fail("hero-row-invalid")
        heroes[hero_id] = row
    return heroes


def _qualify(reward_id: int, own: object, receipts: set[int]) -> None:
    rule = rules.STORY_RULES.get(reward_id)
    if rule is None:
        _fail("reward-unknown")
    if reward_id in receipts:
        _fail("reward-already-claimed")
    if (rule.story_id <= 0 or rule.condition_id != 0
            or rule.relation_index <= 0):
        _fail("static-rule-invalid")
    hero = _owned_heroes(own).get(rule.main_hero_id)
    if hero is None or hero.get("unlock") != 1:
        _fail("main-hero-not-owned")
    trust = hero.get("trust")
    level = trust.get("level") if type(trust) is dict else None
    if not _uint(level):
        _fail("main-hero-trust-invalid")
    if level < rule.relation_index:
        _fail("main-hero-trust-insufficient")
    # The bounded ArchiveAction calls IsConditionAchieved(0, {heroId=main}).
    # P08Support proto 24 returns true for this missing ConditionCfg row.
    # Related-hero ownership and a separate story-read flag are not gates.


def _expected_reward() -> list[dict[str, int]]:
    return [{"id": rules.REWARD_ITEM_ID, "num": rules.REWARD_AMOUNT}]


def _validate_inventory_route(values: dict, item_id: int) -> int:
    provider_id = 15009
    field = _SOURCE_FIELDS[provider_id]
    provider = values.get(provider_id)
    if type(provider) is not dict or type(provider.get(field)) is not list:
        _fail("wallet-provider-invalid")
    rows = provider[field]
    matches = [row for row in rows
               if type(row) is dict and row.get("id") == item_id]
    if len(matches) > 1:
        _fail("wallet-item-duplicate")
    if matches:
        row = matches[0]
        if (set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
                or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("num"))
                or ("time_valid" in row
                    and (type(row["time_valid"]) is not int
                         or row["time_valid"] != 0))):
            _fail("wallet-item-invalid")
    return provider_id


def _grant_reward(values: dict, balances: dict, sources: dict) -> tuple[dict, dict]:
    item_id, amount = rules.REWARD_ITEM_ID, rules.REWARD_AMOUNT
    source = _validate_inventory_route(values, item_id)
    next_balances, next_sources = dict(balances), dict(sources)
    has_balance, has_source = item_id in next_balances, item_id in next_sources
    if has_balance != has_source:
        _fail("wallet-source-missing")
    if has_source and next_sources[item_id] != source:
        _fail("wallet-source-conflict")
    current = next_balances.get(item_id, 0)
    if not _uint(current) or current > 0x7FFFFFFF - amount:
        _fail("wallet-overflow")
    next_balances[item_id] = current + amount
    next_sources[item_id] = source
    return next_balances, next_sources


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _normalized_request(command, request)
    if (normalized is None or normalized["id"] not in rules.STORY_RULES
            or type(response) is not dict
            or set(response) != {"result", "reward_list"}
            or type(response.get("result")) is not int
            or response["result"] != 0
            or type(response.get("reward_list")) is not list):
        return False
    actual = response["reward_list"]
    if any(type(row) is not dict or set(row) != {"id", "num"}
           or not _uint(row.get("id"), positive=True)
           or not _uint(row.get("num"), positive=True) for row in actual):
        return False
    return actual == _expected_reward()


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if _uint(result, positive=True) else 2
    return {"result": code, "reward_list": []}


class Projector:
    """Replay a 73022 claim over 73007 receipts and the standard item wallet."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._response = {"result": 0, "reward_list": []}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        provider, receipts = _read_provider(
            self._provider if self._provider is not None else values.get(PROVIDER_COMMAND),
        )
        reward_id = transaction["target_id"]
        _qualify(reward_id, own, receipts)
        provider["got_reward_id_list"].append(reward_id)
        trial = deepcopy(self)
        trial._provider = provider
        trial._response = {"result": 0, "reward_list": _expected_reward()}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("projection-state-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        next_balances, next_sources = _grant_reward(values, balances, sources)
        reward_list = deepcopy(trial._response["reward_list"])
        # Publish only after qualification, wallet source validation, and the
        # uint32 overflow check have all succeeded.
        self._provider = trial._provider
        self._response = trial._response
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return reward_list

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is None:
            _fail("authoritative-provider-missing")
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
