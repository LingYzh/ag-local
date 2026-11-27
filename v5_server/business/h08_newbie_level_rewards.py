"""Atomic local claims for the five captured 59004 newbie level rewards."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_item_grants
from v5_server.business import h08_newbie_level_reward_rules as rules


PROVIDER_COMMAND = 59001
DEPENDENCY_PROVIDER_COMMANDS = (14009, 12009, 15009, 17009, 46011)
EXTRA_PROVIDER_COMMANDS = (46011,)
REPLAY_KEY = "h08_newbie_level_rewards"
TRANSACTION_KINDS = frozenset({"newbie_level_reward"})
RPC_SPECS = {
    59004: ("newbie_level_reward", "p59_pb.cs_59004", "p59_pb.sc_59005",
            {"level"}, set()),
}
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = False
USE_ITEM_GRANT_NOTIFICATIONS = True
RENDER_LAST = True

_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_MAX_RECEIPTS = 256
_COMMAND_BY_KIND = {spec[0]: command for command, spec in RPC_SPECS.items()}

RULES_DOCUMENT = {
    "rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "dependencies": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "transaction_kind": "newbie_level_reward",
    "rpc": RPC_SPECS[59004][:3],
    "ownership_cap": "all five fixed levels when 59001 has a structurally valid required is_completed field; current eligibility is checked only during replay",
    "ownership_policy": (
        "partial owner of 59001 (owns newbie_level_reward.received_level_list only; replay_key=h08_newbie_level_rewards); "
        "preview merges incoming 59001 via detached _merge before _read_provider, falling back to self._provider only when incoming 59001 is absent, "
        "preserving sibling updates (trigger_time/newbie_sign/newbie_recharge_reward) while enforcing self._received_levels against duplicate claims"
    ),
    "provider_effect": "append requested level to 59001.newbie_level_reward.received_level_list and preserve all sibling fields",
    "qualification": "is_completed in {0,1}; trigger_time is positive and <= server now; now < trigger_time + 60 days; 12009.user_level >= level; level is unclaimed",
    "reward_router": "h08_item_grants; type 3 fragments in 14009 and type 9 servant in 46011, with absolute 17023 notification; no wallet delta",
    "servant_uids": "server-reserved next ordered UID; request wire contains level only",
    "failure": "result=2, empty reward_list, no provider, own, wallet, or UID-target writes",
    "tasks": "NO_TASK_EFFECT; replay TaskProjector only to materialize the secondary 46011 provider state; no task_progress callback",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("newbie-level-reward-" + code)


def _uint(value: object, *, maximum: int = _UINT32_MAX,
          positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= maximum)


def _wire_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"level"}
            or not _uint(request.get("level"), positive=True)):
        return None
    return {"level": request["level"]}


def _normalized_intent_request(command: object, request: object) -> dict | None:
    wire = _wire_request(command, {"level": request.get("level")}
                         if type(request) is dict else request)
    if (wire is None or type(request) is not dict
            or set(request) != {"level", "servant_uids"}
            or wire["level"] not in rules.REWARD_ROWS):
        return None
    uids = request["servant_uids"]
    expected = h08_item_grants.servant_reward_count(_reward_rows(wire["level"]))
    if (type(uids) is not list or len(uids) != expected
            or any(not _uint(uid, maximum=_UINT64_MAX, positive=True) for uid in uids)
            or len(uids) != len(set(uids))):
        return None
    return {"level": wire["level"], "servant_uids": list(uids)}


def _reward_rows(level: int) -> list[dict[str, int]]:
    item_id, amount = rules.REWARD_ROWS[level]
    return [{"id": item_id, "num": amount}]


def _supported_reward(level: int) -> bool:
    row = rules.REWARD_ROWS.get(level)
    if type(row) is not tuple or len(row) != 2:
        return False
    item_id, amount = row
    rule = h08_item_grants.ITEM_RULES.get(item_id)
    if (not _uint(item_id, positive=True) or not _uint(amount, positive=True)
            or type(rule) is not dict or rule.get("time_configured")):
        return False
    if item_id == 11084:
        return rule.get("type") == 3 and rule.get("hero_id") == 1084
    if item_id == 2540999:
        return (rule.get("type") == 9
                and rule.get("servant_id") == 2540999
                and h08_item_grants.servant_reward_count(_reward_rows(level)) == 1)
    return False


def make_transaction(command: object, request: object, now: object) -> dict | None:
    """Build a non-instance transaction for direct callers and test fixtures.

    The level-60 claim requires a plan-backed UID reservation and is therefore
    created only by :func:`make_transaction_for_plan`.
    """
    wire = _wire_request(command, request)
    if (wire is None or not _uint(now, positive=True)
            or wire["level"] not in rules.REWARD_ROWS
            or not _supported_reward(wire["level"])):
        return None
    servant_count = h08_item_grants.servant_reward_count(_reward_rows(wire["level"]))
    if servant_count:
        return None
    return _make_transaction(command, wire, now, [])


def _make_transaction(command: int, wire: dict, now: int,
                      servant_uids: list[int]) -> dict | None:
    if (wire["level"] not in rules.REWARD_ROWS
            or not _supported_reward(wire["level"])):
        return None
    transaction = {
        "kind": RPC_SPECS[command][0],
        "target_id": wire["level"],
        "items": [],
        "timestamp": now,
        "request": {"level": wire["level"], "servant_uids": list(servant_uids)},
    }
    validate_intent(transaction)
    return transaction


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    """Compatibility factory; instance rewards stay unavailable without a plan."""
    if type(values) is not dict:
        return None
    return make_transaction(command, request, now)


def _current_values(plan: object, settings: dict, now: int) -> dict | None:
    getter = getattr(plan, "_role_replay_values", None)
    if not callable(getter):
        return None
    values = getter(settings, now)
    if type(values) is not dict:
        return None
    # Task replay derives the current account level from any earlier durable
    # account-experience rewards. It shares the same project_task_state path
    # used by account overlays and does not award or persist anything here.
    try:
        from v5_server.business import h07_task_rewards
        task_projection = h07_task_rewards.project_task_state(
            values, settings, now,
            checkpoint=getattr(plan, "_task_replay_checkpoint", None),
        )
    except (TypeError, ValueError):
        return None
    level = task_projection.user_level
    if level is None:
        provider = values.get(12009)
        level = provider.get("user_level") if type(provider) is dict else None
    if not _uint(level):
        return None
    values = dict(values)
    provider = values.get(12009)
    if type(provider) is not dict:
        return None
    values[12009] = dict(provider, user_level=level)
    return values


def make_transaction_for_plan(command: object, request: object, now: object,
                              plan: object, settings: object) -> dict | None:
    """Use replayed provider state and server-owned ordered servant UIDs."""
    wire = _wire_request(command, request)
    if (wire is None or not _uint(now, positive=True)
            or type(settings) is not dict or not _supported_reward(wire["level"])):
        return None
    level = wire["level"]
    reward_rows = _reward_rows(level)
    count = h08_item_grants.servant_reward_count(reward_rows)
    try:
        servant_uids = []
        if count:
            from v5_server.business import h07_gear_rpc
            servant_uids = h07_gear_rpc.next_instance_ids(
                plan, settings, count, "servant",
            )
        daily_snapshot = getattr(plan, "_daily_sign_snapshot", None)
        if not callable(daily_snapshot):
            return None
        _day, _days, balances, sources = daily_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays = {}
        plan._role_projection(
            now, settings, balances, sources, provider_overlays=overlays,
            provider_commands={PROVIDER_COMMAND},
        )
        values = _current_values(plan, settings, now)
        if values is None:
            return None
        provider = overlays.get(PROVIDER_COMMAND, values.get(PROVIDER_COMMAND))
        values[PROVIDER_COMMAND] = provider
        _read_provider(provider)
    except (AttributeError, TypeError, ValueError):
        return None
    return _make_transaction(command, wire, now, servant_uids)


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    command = _COMMAND_BY_KIND[transaction["kind"]]
    normalized = _normalized_intent_request(command, transaction.get("request"))
    if (normalized is None or normalized != transaction["request"]
            or normalized["level"] != transaction["target_id"]):
        _fail("intent-invalid")


validate_transaction = validate_intent


def _read_provider(value: object) -> tuple[dict, dict, list[int]]:
    if type(value) is not dict or not _uint(value.get("is_completed")):
        _fail("provider-invalid")
    trigger_time = value.get("trigger_time")
    if trigger_time is not None and not _uint(trigger_time):
        _fail("provider-trigger-time-invalid")
    reward_state = value.get("newbie_level_reward", {})
    if type(reward_state) is not dict:
        _fail("provider-level-reward-invalid")
    received = reward_state.get("received_level_list", [])
    if (type(received) is not list or len(received) > _MAX_RECEIPTS
            or any(not _uint(level) for level in received)):
        _fail("provider-received-list-invalid")
    provider = deepcopy(value)
    return provider, deepcopy(reward_state), list(received)


def allowed_targets(values: object) -> dict[str, set[int]]:
    empty = {kind: set() for kind in TRANSACTION_KINDS}
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    try:
        _read_provider(provider)
    except ValueError:
        return empty
    # Keep capability structural and static. Graduation, trigger window, level,
    # and claim receipts are contextual rules and do not shrink this cap.
    return {"newbie_level_reward": set(rules.SUPPORTED_LEVELS)}


def allowed_role_targets(values: object) -> dict[str, set[int]]:
    return allowed_targets(values)


def _qualify(level: int, timestamp: int, own: object, values: dict,
             provider: dict, received: list[int]) -> None:
    if level not in rules.REWARD_ROWS or not _supported_reward(level):
        _fail("level-unsupported")
    if provider.get("is_completed") not in (0, 1):
        _fail("activity-not-claimable")
    trigger_time = provider.get("trigger_time")
    if (not _uint(trigger_time, positive=True) or trigger_time > timestamp
            or timestamp >= trigger_time + rules.NEWBIE_WINDOW_SECONDS):
        _fail("newbie-window-closed")
    player = values.get(12009)
    user_level = player.get("user_level") if type(player) is dict else None
    if not _uint(user_level) or user_level < level:
        _fail("account-level-insufficient")
    if level in received:
        _fail("level-already-claimed")
    if type(own) is not dict:
        _fail("own-provider-invalid")


def _grant(own: dict, values: dict, rewards: list[dict[str, int]], timestamp: int,
           servant_uids: list[int]):
    grant = h08_item_grants.grant_rewards(
        own, values, rewards, timestamp, servant_uids=servant_uids,
    )
    if (grant.wallet_rewards or grant.wallet_sources
            or type(grant.provider_updates) is not dict
            or any(command != 46011 or type(provider) is not dict
                   for command, provider in grant.provider_updates.items())
            or type(grant.notifications) is not list
            or any(type(note) is not tuple or len(note) != 3
                   or note[0] != 17023 or note[1] != "p17_pb.sc_17023"
                   or type(note[2]) is not dict for note in grant.notifications)):
        _fail("grant-router-effect-invalid")
    return grant


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _wire_request(command, request)
    if (normalized is None or normalized["level"] not in rules.REWARD_ROWS
            or type(response) is not dict
            or set(response) != {"result", "reward_list"}
            or type(response.get("result")) is not int or response["result"] != 0
            or type(response.get("reward_list")) is not list):
        return False
    expected = _reward_rows(normalized["level"])
    actual = response["reward_list"]
    if any(type(row) is not dict or set(row) != {"id", "num"}
           or not _uint(row.get("id"), positive=True)
           or not _uint(row.get("num"), positive=True) for row in actual):
        return False
    return actual == expected


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if _uint(result, positive=True) else 2
    return {"result": code, "reward_list": []}


class Projector:
    """Replay fixed newbie rewards, preserving provider metadata and item grants."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = True

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._received_levels: list[int] | None = None
        self._response = {"result": 0, "reward_list": []}
        self._touched = False
        self._provider_updates: dict[int, dict] = {}
        self._notifications: list[tuple[int, str, dict]] = []
        self._grant_notifications: list[tuple[int, str, dict]] = []

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        merged = self._merge(dict(values), detached=True)
        source = merged.get(PROVIDER_COMMAND)
        if source is None:
            source = self._provider
        provider, reward_state, received = _read_provider(source)
        level = transaction["target_id"]
        _qualify(level, transaction["timestamp"], own, values, provider, received)
        rewards = _reward_rows(level)
        grant = _grant(
            own, values, rewards, transaction["timestamp"],
            transaction["request"]["servant_uids"],
        )
        received.append(level)
        reward_state["received_level_list"] = list(received)
        provider["newbie_level_reward"] = reward_state

        trial = deepcopy(self)
        trial._provider = provider
        trial._received_levels = list(received)
        trial._response = {"result": 0, "reward_list": rewards}
        trial._touched = True
        trial._provider_updates = deepcopy(grant.provider_updates)
        trial._notifications = deepcopy(grant.notifications)
        trial._grant_notifications = deepcopy(grant.notifications)
        if grant.own == own:
            own_candidate = own if shared else deepcopy(own)
        else:
            own_candidate = grant.own if shared else deepcopy(grant.own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("projection-state-invalid")
        trial, next_own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        rewards = deepcopy(trial._response["reward_list"])
        # Commit the copied own-provider grant only after every route validated.
        if next_own is not own:
            own.clear()
            own.update(next_own)
        self._provider = trial._provider
        self._received_levels = trial._received_levels
        self._response = trial._response
        self._touched = trial._touched
        self._provider_updates = trial._provider_updates
        self._notifications = trial._notifications
        self._grant_notifications = trial._grant_notifications
        return rewards

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if not self._touched:
            return values
        if self._provider is None or self._received_levels is None:
            _fail("provider-overlay-invalid")
        source = values.get(PROVIDER_COMMAND)
        if type(source) is dict:
            provider = deepcopy(source) if detached else dict(source)
        else:
            provider = deepcopy(self._provider) if detached else dict(self._provider)
        reward_source = provider.get("newbie_level_reward")
        if type(reward_source) is dict:
            reward_state = deepcopy(reward_source) if detached else dict(reward_source)
        else:
            reward_state = {}
        reward_state["received_level_list"] = list(self._received_levels)
        provider["newbie_level_reward"] = reward_state
        values[PROVIDER_COMMAND] = provider
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)

    render_into_shared = render_into


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "Projector",
    "REPLAY_KEY", "REPLAY_TASK_STATE", "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT",
    "RULES_SHA256", "TRANSACTION_KINDS", "USE_ITEM_GRANT_NOTIFICATIONS",
    "allowed_role_targets", "allowed_targets", "failure_response", "make_transaction",
    "make_transaction_for_plan", "make_transaction_from_seed", "validate_intent",
    "validate_response", "validate_transaction",
]
