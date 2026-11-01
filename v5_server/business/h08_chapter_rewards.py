"""Fixed chapter-star reward claims for the observed 10300 chapter."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_task_rewards


PROVIDER_COMMAND = 24017
TRANSACTION_KINDS = frozenset({"chapter_star_reward"})
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
RESULT_ONLY_RESPONSE = False
DEPENDENCY_PROVIDER_COMMANDS = (24009,)
_PROGRESS_COMMAND = 24009
_UINT32_MAX = 0xFFFF_FFFF
_CHAPTER_ID = 10300
_STAGE_IDS = frozenset(range(1030001, 1030008))
_STAR_THRESHOLDS = (6, 15, 21)
_REWARDS = {
    1: ((1, 20), (40301, 15), (40802, 1)),
    2: ((1, 30), (40301, 25), (40802, 2)),
    3: ((1, 40), (40301, 30), (40802, 3)),
}
_SOURCE_FIELDS = {15009: "currency_list", 17009: "material_list"}

RPC_SPECS = {
    24014: ("chapter_star_reward", "p24_pb.cs_24014", "p24_pb.sc_24015",
            {"id", "treasure_id"}, set()),
}

RULES_DOCUMENT = {
    "format": 1,
    "capture_sha256": "a351703df70e85706759a42ff8b8021d25d4452df1f5b5a9c48a5dbb0719e5ea",
    "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    "chapter_cfg_sha256": "858712a01355e8b64b3dd5e4f4f14f300104000ec65c505793753b53a6024743",
    "inventory_source_rules_sha256": "5986caaad3b751a8ff0b7041bbc3596723e590d9b327b2ce147c3efbe0dfca71",
    "chapter_id": _CHAPTER_ID,
    "provider_command": PROVIDER_COMMAND,
    "progress_command": _PROGRESS_COMMAND,
    "rpc": 24014,
    "response": 24015,
    "star_thresholds": list(_STAR_THRESHOLDS),
    "rewards": {str(key): [list(row) for row in value] for key, value in _REWARDS.items()},
    "supported_stages": sorted(_STAGE_IDS),
    "claim_policy": "missing 10300 provider row means unclaimed; preserve all other rows; once only",
    "provider_notification": "disabled; persist 24017 state and return the captured 24015 reward list",
    "inventory_sources": {"1": 15009, "40301": 17009, "40802": 17009},
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _fail(reason: str) -> None:
    raise ValueError(f"chapter-star-reward-{reason}")


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"id", "treasure_id"}):
        return None
    chapter_id, treasure_id = request["id"], request["treasure_id"]
    if (not _uint(chapter_id, minimum=1) or chapter_id != _CHAPTER_ID
            or not _uint(treasure_id, minimum=1) or treasure_id not in _REWARDS):
        return None
    return {"id": chapter_id, "treasure_id": treasure_id}


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != fields
            or transaction.get("kind") != "chapter_star_reward"
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != _CHAPTER_ID
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    normalized = _normalized_request(24014, transaction.get("request"))
    if normalized is None or normalized != transaction["request"]:
        _fail("request-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    transaction = {
        "kind": "chapter_star_reward",
        "target_id": _CHAPTER_ID,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    validate_intent(transaction)
    return transaction


def _validated_claim_provider(value: object) -> dict:
    if type(value) is not dict:
        _fail("claim-provider-missing")
    provider = deepcopy(value)
    gain_list = provider.get("gain_list", [])
    if type(gain_list) is not list:
        _fail("claim-provider-list-invalid")
    chapter_ids: set[int] = set()
    for chapter in gain_list:
        if type(chapter) is not dict or not _uint(chapter.get("id"), minimum=1):
            _fail("claim-provider-row-invalid")
        chapter_id = chapter["id"]
        if chapter_id in chapter_ids:
            _fail("claim-provider-duplicate-chapter")
        chapter_ids.add(chapter_id)
        rewards = chapter.get("reward_list", [])
        if type(rewards) is not list:
            _fail("claim-provider-rewards-invalid")
        orders: set[int] = set()
        for reward in rewards:
            if (type(reward) is not dict
                    or not _uint(reward.get("reward_order"), minimum=1)
                    or type(reward.get("is_received")) is not int
                    or reward["is_received"] not in (0, 1)):
                _fail("claim-provider-reward-invalid")
            order = reward["reward_order"]
            if order in orders:
                _fail("claim-provider-duplicate-order")
            orders.add(order)
    return provider


def _validated_progress(value: object) -> tuple[dict, int]:
    if type(value) is not dict or type(value.get("user_chapter_list")) is not list:
        _fail("progress-provider-missing")
    provider = deepcopy(value)
    target_rows: dict[int, dict] = {}
    for row in provider["user_chapter_list"]:
        if type(row) is not dict or not _uint(row.get("id"), minimum=1):
            _fail("progress-row-invalid")
        stage_id = row["id"]
        if stage_id not in _STAGE_IDS:
            continue
        if stage_id in target_rows:
            _fail("progress-duplicate-stage")
        if not _uint(row.get("clear_times")):
            _fail("progress-clear-times-invalid")
        stars = row.get("star_list")
        if (type(stars) is not list or len(stars) != 3
                or any(type(star) is not int or star not in (0, 1) for star in stars)):
            _fail("progress-star-list-invalid")
        target_rows[stage_id] = row
    return provider, sum(
        sum(row["star_list"]) for row in target_rows.values()
    )


def _claim_row(provider: dict, *, create: bool) -> dict:
    gain_list = provider.get("gain_list", [])
    matches = [row for row in gain_list if row.get("id") == _CHAPTER_ID]
    if len(matches) > 1:
        _fail("claim-provider-duplicate-chapter")
    if not matches:
        if not create:
            _fail("claim-provider-chapter-missing")
        row = {
            "id": _CHAPTER_ID,
            "reward_list": [
                {"reward_order": order, "is_received": 0}
                for order in (1, 2, 3)
            ],
        }
        gain_list.append(row)
        provider["gain_list"] = gain_list
        return row
    row = matches[0]
    rewards = row.get("reward_list", [])
    by_order = {reward["reward_order"]: reward for reward in rewards}
    if set(by_order) != {1, 2, 3}:
        _fail("claim-provider-short-reward-state")
    return row


def _reward_list(treasure_id: int) -> list[dict[str, int]]:
    return [{"id": item_id, "num": amount}
            for item_id, amount in _REWARDS[treasure_id]]


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {"chapter_star_reward": set()}
    try:
        _validated_claim_provider(values.get(PROVIDER_COMMAND))
        _validated_progress(values.get(_PROGRESS_COMMAND))
    except ValueError:
        return {"chapter_star_reward": set()}
    return {"chapter_star_reward": {_CHAPTER_ID}}


def validate_response(command: int, request: object, response_values: object) -> bool:
    normalized = _normalized_request(command, request)
    if (normalized is None or type(response_values) is not dict
            or set(response_values) != {"result", "reward_list"}
            or type(response_values.get("result")) is not int
            or response_values["result"] != 0):
        return False
    actual = response_values.get("reward_list")
    if type(actual) is not list:
        return False
    for row in actual:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"), minimum=1)):
            return False
    return actual == _reward_list(normalized["treasure_id"])


def failure_response(command: int, request: object, result: int) -> dict:
    code = result if _uint(result, minimum=1) else 2
    return {"result": code, "reward_list": []}


def _validate_inventory_route(values: dict, item_id: int) -> int:
    source = h07_task_rewards.ITEM_SOURCES.get(item_id)
    field = _SOURCE_FIELDS.get(source)
    provider = values.get(source) if source is not None else None
    if type(provider) is not dict or type(provider.get(field)) is not list:
        _fail("inventory-provider-missing")
    return source


class Projector:
    def __init__(self, values: object):
        self._provider = (deepcopy(values.get(PROVIDER_COMMAND))
                          if type(values) is dict else None)
        self._response: dict = {"result": 0, "reward_list": []}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        provider = _validated_claim_provider(source)
        progress_provider, stars = _validated_progress(values.get(_PROGRESS_COMMAND))
        del progress_provider
        treasure_id = transaction["request"]["treasure_id"]
        if stars < _STAR_THRESHOLDS[treasure_id - 1]:
            _fail("stars-insufficient")
        claim = _claim_row(provider, create=True)
        reward_rows = {row["reward_order"]: row for row in claim["reward_list"]}
        if reward_rows[treasure_id]["is_received"] == 1:
            _fail("already-claimed")
        rewards = _reward_list(treasure_id)
        reward_rows[treasure_id]["is_received"] = 1
        trial = deepcopy(self)
        trial._provider = provider
        trial._response = {"result": 0, "reward_list": rewards}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict[str, int]]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources or type(values) is not dict):
            _fail("inventory-invalid")
        trial, _own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        next_balances = deepcopy(balances)
        next_sources = deepcopy(sources)
        rewards = deepcopy(trial._response["reward_list"])
        for row in rewards:
            item_id, amount = row["id"], row["num"]
            expected_source = _validate_inventory_route(values, item_id)
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("inventory-source-missing")
            if has_source:
                source = next_sources[item_id]
                if type(source) is not int or source != expected_source:
                    _fail("inventory-source-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or current > _UINT32_MAX - amount:
                _fail("inventory-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = expected_source
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._provider = trial._provider
        self._response = trial._response
        return rewards

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
