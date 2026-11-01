"""Bounded local compatibility for the frozen cumulative-sign contracts.

Versions 1 and 2 of the pinned ``AccumulateLoginCfg`` table are admitted.
The client sends open/read (17028) and fixed reward-claim (17030) intents;
this projector updates the shared 17027 provider and routes its configured
stack rewards through the existing deterministic item-grant catalog.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_item_grants


PROVIDER_COMMAND = 17027
TRANSACTION_KINDS = frozenset({"accumulate_sign_open", "accumulate_sign_reward"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = False

_UINT32_MAX = 0xFFFFFFFF
_VERSIONS = frozenset({1, 2})
_DEFAULT_OPEN_TARGET = 2
_MAX_REWARD_IDS = 8

_REWARDS_BY_VERSION = {
    1: {
        1: (40, ((38, 10),)),
        2: (80, ((41201, 20),)),
        3: (120, ((38, 10),)),
        4: (160, ((41201, 20),)),
        5: (200, ((38, 10), (24, 30))),
        6: (240, ((41201, 20),)),
        7: (280, ((24, 30),)),
        8: (320, ((30082, 1),)),
    },
    2: {
        9: (40, ((38, 10),)),
        10: (80, ((41201, 20),)),
        11: (120, ((38, 10),)),
        12: (160, ((41201, 20),)),
        13: (200, ((38, 10), (24, 30))),
        14: (240, ((41201, 20),)),
        15: (280, ((24, 30),)),
        16: (320, ((30206, 1),)),
    },
}
_REWARDS = {reward_id: rule for version_rows in _REWARDS_BY_VERSION.values()
            for reward_id, rule in version_rows.items()}
_REWARD_VERSION = {reward_id: version for version, rows in _REWARDS_BY_VERSION.items()
                   for reward_id in rows}

RPC_SPECS = {
    17028: ("accumulate_sign_open", "p17_pb.cs_17028", "p17_pb.sc_17029",
            set(), set()),
    17030: ("accumulate_sign_reward", "p17_pb.cs_17030", "p17_pb.sc_17031",
            {"id_list"}, {"id_list"}),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "Version 1 IDs 1..8 and version 2 IDs 9..16; no cross-version claims.",
    "provider_command": PROVIDER_COMMAND,
    "provider": {
        "source": "17027 version/open_sign/login_days/award_ids",
        "award_ids_absent": "treat protobuf repeated default as []; preserve omission unless a reward is claimed",
        "preserve": "all unrelated provider fields; never change version or login_days",
    },
    "qualification": {
        "open": "initialized provider version=1 or 2; target is the current version; set open_sign=true, already true is a success no-op",
        "reward": "every requested ID belongs to the initialized provider version, meets login_days, and is absent from award_ids; reject the whole batch on any failure",
        "no_open_sign_gate": "the frozen GetRewardState reads award_ids, versioned config and login_days, but not open_sign",
    },
    "rewards_v1": {str(key): {"login_days": value[0], "items": [
        {"id": item_id, "num": num} for item_id, num in value[1]
    ]} for key, value in _REWARDS_BY_VERSION[1].items()},
    "rewards_v2": {str(key): {"login_days": value[0], "items": [
        {"id": item_id, "num": num} for item_id, num in value[1]
    ]} for key, value in _REWARDS_BY_VERSION[2].items()},
    "effects": {
        "17028": "success response 17029 result=0; open_sign false->true only; no reward, cost, task, or provider push",
        "17030": "success response 17031 item[] in requested ID/config order; append all IDs to award_ids; no login-day change and no extra 17027 push",
        "wallet": "fixed stack rewards only; use h08_item_grants; 38/24 use 15009 and 41201/30082/30206 use 17009; package rewards add the unopened package item",
        "notification": "gear RPC inventory delta only (17023 before 17031); no 17009 full-provider notification",
    },
    "source": {
        "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "AccumulateSignAction_sha256": "262abf9940da95b53043f76c74d543fc59bc438d99d14eb2cefcaf6e5cd558db",
        "AccumulateSignData_sha256": "b3c4b1c8e04d9173a5177e59812dafe151e1ef557bfff9fd163394926d3d3a66",
        "AccumulateSignView_sha256": "7b3fd10df4603c39d581b51b2b978ca2fa9abd61ad663a614cdf98140c60097a",
        "AccumulateSignItem_sha256": "2cf9a47929017fd94f9a7552706bae4565b7bac57421ce3eb7bd4424d2490875",
        "AccumulateLoginCfg_sha256": "ae84514d32cbd3376ffecec989b8630ca393cb4830b570d95562deb7bf859a6a",
        "grant_rules_sha256": "916325fc91db22b4d3e4d67d6478a0a33287be3a02fda0a9174bd3df2ea2d860",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _provider(value: object) -> dict:
    if type(value) is not dict:
        raise ValueError("accumulate-sign-provider-invalid")
    provider = deepcopy(value)
    version = provider.get("version")
    open_sign = provider.get("open_sign")
    login_days = provider.get("login_days")
    award_ids = provider.get("award_ids", [])
    if (not _uint(version, positive=True) or type(open_sign) is not bool
            or not _uint(login_days) or type(award_ids) is not list
            or len(award_ids) > 4096
            or any(not _uint(item_id, positive=True) for item_id in award_ids)
            or len(set(award_ids)) != len(award_ids)):
        raise ValueError("accumulate-sign-provider-fields-invalid")
    if "award_ids" in provider:
        provider["award_ids"] = list(award_ids)
    return provider


def _request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    if command == 17028:
        return {} if not request else None
    if set(request) != {"id_list"}:
        return None
    ids = request["id_list"]
    if (type(ids) is not list or not 1 <= len(ids) <= _MAX_REWARD_IDS
            or any(not _uint(value, positive=True) or value not in _REWARDS for value in ids)
            or len(set(ids)) != len(ids)):
        return None
    return {"id_list": list(ids)}


def _eligible_ids(provider: dict) -> set[int]:
    try:
        provider = _provider(provider)
    except ValueError:
        return set()
    if provider["version"] not in _REWARDS_BY_VERSION:
        return set()
    claimed = set(provider.get("award_ids", []))
    return {
        reward_id for reward_id, (days, _items)
        in _REWARDS_BY_VERSION[provider["version"]].items()
        if reward_id not in claimed and provider["login_days"] >= days
    }


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is not dict:
        return targets
    try:
        provider = _provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return targets
    if provider["version"] in _VERSIONS:
        targets["accumulate_sign_open"].add(provider["version"])
        targets["accumulate_sign_reward"].update(_eligible_ids(provider))
    return targets


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    if command == 17028:
        kind, target_id = "accumulate_sign_open", _DEFAULT_OPEN_TARGET
    else:
        kind, target_id = "accumulate_sign_reward", normalized["id_list"][0]
    transaction = {"kind": kind, "target_id": target_id, "items": [],
                   "timestamp": now, "request": normalized}
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None or type(values) is not dict:
        return None
    try:
        provider = _provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return None
    if provider["version"] not in _VERSIONS:
        return None
    if transaction["kind"] == "accumulate_sign_open":
        transaction["target_id"] = provider["version"]
        try:
            validate_intent(transaction)
        except ValueError:
            return None
    else:
        eligible = _eligible_ids(provider)
        if not set(transaction["request"]["id_list"]).issubset(eligible):
            return None
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"), positive=True)):
        raise ValueError("accumulate-sign-intent-invalid")
    kind = transaction["kind"]
    command = 17028 if kind == "accumulate_sign_open" else 17030
    normalized = _request(command, transaction.get("request"))
    target = (_DEFAULT_OPEN_TARGET if command == 17028 else
              normalized["id_list"][0] if normalized is not None else None)
    if (normalized is None or normalized != transaction["request"]
            or (command == 17028 and transaction["target_id"] not in _VERSIONS)
            or (command == 17030 and target != transaction["target_id"])
            or (command == 17030 and any(
                _REWARD_VERSION[reward_id] != _REWARD_VERSION[target]
                for reward_id in normalized["id_list"]
            ))):
        raise ValueError("accumulate-sign-intent-invalid")


validate_transaction = validate_intent


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _request(command, request)
    if normalized is None or type(response) is not dict or type(response.get("result")) is not int:
        return False
    if command == 17028:
        return set(response) == {"result"} and response["result"] == 0
    if set(response) != {"result", "item"} or response["result"] != 0:
        return False
    expected = [
        {"id": item_id, "num": num}
        for reward_id in normalized["id_list"]
        for item_id, num in _REWARDS[reward_id][1]
    ]
    actual = response.get("item")
    return (type(actual) is list and len(actual) == len(expected)
            and all(type(row) is dict and set(row) == {"id", "num"}
                    and _uint(row.get("id"), positive=True)
                    and _uint(row.get("num"), positive=True) for row in actual)
            and actual == expected)


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if _uint(result, positive=True) else 2
    if command == 17030:
        return {"result": code, "item": []}
    return {"result": code}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        source = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(source) if type(source) is dict else None
        # 17028 is result-only on the frozen wire; 17030 returns item[].
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            raise ValueError("accumulate-sign-context-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        provider = _provider(source)
        if (provider["version"] not in _VERSIONS
                or (transaction["kind"] == "accumulate_sign_open"
                    and transaction["target_id"] != provider["version"])):
            raise ValueError("accumulate-sign-version-invalid")
        trial = deepcopy(self)
        candidate = deepcopy(provider)
        response = {"result": 0}
        if transaction["kind"] == "accumulate_sign_open":
            candidate["open_sign"] = True
        else:
            reward_ids = transaction["request"]["id_list"]
            claimed = set(candidate.get("award_ids", []))
            if any(reward_id in claimed for reward_id in reward_ids):
                raise ValueError("accumulate-sign-already-claimed")
            if any(_REWARD_VERSION[reward_id] != candidate["version"]
                   for reward_id in reward_ids):
                raise ValueError("accumulate-sign-version-invalid")
            if any(candidate["login_days"] <
                   _REWARDS_BY_VERSION[candidate["version"]][reward_id][0]
                   for reward_id in reward_ids):
                raise ValueError("accumulate-sign-login-days-insufficient")
            response["item"] = [
                {"id": item_id, "num": num}
                for reward_id in reward_ids
                for item_id, num in
                _REWARDS_BY_VERSION[candidate["version"]][reward_id][1]
            ]
            candidate["award_ids"] = [*candidate.get("award_ids", []), *reward_ids]
        trial._provider = candidate
        trial._response = response
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            raise ValueError("accumulate-sign-wallet-invalid")
        trial, _own, _costs, _refunds = self.preview(
            transaction, own, values, shared=True,
        )
        response_items = deepcopy(trial._response.get("item", []))
        next_balances, next_sources = dict(balances), dict(sources)
        if response_items:
            grant = h08_item_grants.grant_rewards(
                own, values, response_items, transaction["timestamp"],
            )
            expected_wallet_rewards: dict[int, int] = {}
            expected_wallet_sources: dict[int, int] = {}
            for row in response_items:
                item_id, amount = row["id"], row["num"]
                source = h08_item_grants.wallet_provider(item_id)
                if source not in (15009, 17009):
                    raise ValueError("accumulate-sign-reward-has-secondary-effects")
                expected_wallet_rewards[item_id] = (
                    expected_wallet_rewards.get(item_id, 0) + amount
                )
                expected_wallet_sources[item_id] = source
            if (grant.own != own or grant.provider_updates or grant.notifications
                    or grant.wallet_rewards != expected_wallet_rewards
                    or grant.wallet_sources != expected_wallet_sources):
                raise ValueError("accumulate-sign-reward-has-secondary-effects")
            for item_id, amount in grant.wallet_rewards.items():
                source = grant.wallet_sources.get(item_id)
                current = next_balances.get(item_id, 0)
                existing_source = next_sources.get(item_id)
                if (not _uint(current) or type(source) is not int
                        or (existing_source is not None and existing_source != source)
                        or amount > _UINT32_MAX - current):
                    raise ValueError("accumulate-sign-wallet-overflow-or-source")
                next_balances[item_id] = current + amount
                next_sources[item_id] = source
        self._provider = trial._provider
        self._response = trial._response
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return response_items

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            raise ValueError("accumulate-sign-render-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: dict) -> dict:
        return self.render_into(values)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "Projector",
    "RESULT_ONLY_RESPONSE", "RULES_DOCUMENT", "RULES_SHA256", "RPC_SPECS",
    "TRANSACTION_KINDS", "allowed_targets", "failure_response", "make_transaction",
    "make_transaction_from_seed", "validate_intent", "validate_response",
    "validate_transaction",
]
