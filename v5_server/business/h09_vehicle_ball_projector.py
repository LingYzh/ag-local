"""SQLite role-ledger projector for VehicleBall progression and buff claims."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h09_vehicle_ball as engine
from v5_server.business import h09_vehicle_ball_rules as rules

PROVIDER_COMMAND = 89701
REPLAY_KEY = (89701, "vehicle-ball-v1")
TRANSACTION_KINDS = frozenset({"vehicle_ball_v1"})
RPC_SPECS = {}
NO_TASK_EFFECT = False
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009, 28001, 11001)
EXTRA_PROVIDER_COMMANDS = ()
RENDER_LAST = True
WIRE_ACTIONS = frozenset(engine.ACTIONS)
WIRE_RPC_COMMANDS = MappingProxyType({
    89702: engine.ACTION_SETTLE,
    89704: engine.ACTION_SELECT,
    89706: engine.ACTION_CLAIM_BUFF,
    89708: engine.ACTION_UNLOCK_BUFF,
})
RULES_DOCUMENT = {
    "engine_rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "replay_key": list(REPLAY_KEY),
    "rpc_actions": sorted(WIRE_RPC_COMMANDS.items()),
    "wallet": "buff claims use generic item grants and share the role transaction CAS",
    "replay": "same payload at later accepted request indices is a separate performance",
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()

_CONTEXT_KEY = -90
_CONTEXT_FIELDS = frozenset({"version", "save_id", "legacy_task_progress"})
_PROJECTOR_FIELDS = frozenset({"_provider", "_state", "_provider_updates", "_effects", "_changed"})


def _fail(code: str) -> None:
    raise ValueError("vehicle-ball-" + code)


def _context(values: dict) -> tuple[str, dict]:
    value = values.get(_CONTEXT_KEY) if type(values) is dict else None
    if (type(value) is not dict or set(value) != _CONTEXT_FIELDS
            or type(value.get("version")) is not int or value["version"] != 1
            or type(value.get("save_id")) is not str
            or type(value.get("legacy_task_progress")) is not dict):
        _fail("context-invalid")
    engine._save_id(value["save_id"])
    if len(value["legacy_task_progress"]) > len(rules.TASK_IDS):
        _fail("context-task-progress-invalid")
    return value["save_id"], deepcopy(value["legacy_task_progress"])


def allowed_targets(values: dict) -> dict[str, set[int]]:
    # VehicleBall is a frozen resident activity on every SQLite account; the
    # adapter still requires the modern transaction store before accepting RPCs.
    return {"vehicle_ball_v1": {rules.ACTIVITY_ID}} if type(values) is dict else {"vehicle_ball_v1": set()}


def validate_intent(transaction: dict) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != rules.ACTIVITY_ID
            or transaction.get("items") != []
            or type(transaction.get("request")) is not dict
            or set(transaction["request"]) != {"intent"}):
        _fail("intent-invalid")
    engine._uint(transaction.get("timestamp"), engine.UINT32_MAX, positive=True)
    event = engine.validate_intent(transaction["request"]["intent"])
    if event["timestamp"] != transaction["timestamp"]:
        _fail("intent-invalid")


validate_transaction = validate_intent


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = RENDER_LAST

    def __init__(self, values):
        if type(values) is not dict:
            _fail("provider-unavailable")
        provider = values.get(PROVIDER_COMMAND)
        if provider is not None and type(provider) is not dict:
            _fail("provider-invalid")
        self._provider = deepcopy(provider)
        self._state = None
        self._provider_updates = {}
        self._effects = {}
        self._changed = False
        self.validate_current()

    def current(self, values: dict, now: int) -> dict:
        self.validate_current()
        save_id, legacy = _context(values)
        timestamp = engine._uint(now, engine.UINT64_MAX, positive=True)
        if self._state is not None:
            if self._state["save_id"] != save_id:
                _fail("save-mismatch")
            return deepcopy(self._state)
        if self._provider is None:
            return engine.fresh_state(save_id, timestamp, fresh=True)
        return engine.adopt_state(save_id, self._provider, timestamp, legacy)

    def validate_current(self) -> None:
        if set(vars(self)) != _PROJECTOR_FIELDS:
            _fail("projector-fields-invalid")
        if type(self._provider_updates) is not dict or self._provider_updates:
            _fail("projector-updates-invalid")
        if type(self._changed) is not bool:
            _fail("projector-changed-invalid")
        if self._state is None:
            if self._effects != {} or self._changed:
                _fail("projector-empty-state-invalid")
            if self._provider is not None and type(self._provider) is not dict:
                _fail("provider-invalid")
            return
        normalized = engine.validate_state(self._state)
        if normalized != self._state:
            _fail("state-invalid")
        if type(self._provider) is not dict or self._provider != engine.render(self._state):
            _fail("provider-state-mismatch")
        if (type(self._effects) is not dict or set(self._effects) != {
                "action", "before_sha256", "after_sha256", "provider_changed",
                "provider_89701", "stage_added", "buff_added", "reward_list",
                "notifications", "grant_notifications", "response"}
                or self._effects["after_sha256"] != engine.state_sha256(self._state)
                or type(self._effects["provider_changed"]) is not bool
                or self._effects["provider_89701"] != self._provider
                or type(self._effects["reward_list"]) is not list
                or type(self._effects["notifications"]) is not list
                or type(self._effects["grant_notifications"]) is not list
                or self._effects["response"] not in ({"result": 0},
                    {"result": 0, "reward_list": self._effects["reward_list"]})):
            _fail("effects-invalid")
        if len(engine.canonical_json(vars(self))) > 128 * 1024:
            _fail("state-too-large")

    def _apply(self, transaction, own, values, balances, sources):
        validate_intent(transaction)
        if (type(own) is not dict or type(values) is not dict or type(balances) is not dict
                or type(sources) is not dict or balances is sources):
            _fail("economic-context-invalid")
        before = self.current(values, transaction["timestamp"])
        event = transaction["request"]["intent"]
        after, raw_effects = engine.apply_intent(before, event)
        next_own, next_balances, next_sources = deepcopy(own), dict(balances), dict(sources)
        provider_updates, reward_notifications = {}, []
        response = {"result": 0}
        if raw_effects["action"] == engine.ACTION_CLAIM_BUFF:
            from v5_server.business.h08_item_grants import grant_rewards, wallet_provider
            granted = grant_rewards(own, values, raw_effects["reward_list"], transaction["timestamp"])
            if granted.provider_updates or granted.notifications:
                _fail("unexpected-buff-reward-route")
            next_own = granted.own
            reward_notifications = []
            for item_id, amount in granted.wallet_rewards.items():
                source = wallet_provider(item_id)
                if source not in (15009, 17009) or (item_id in next_sources and next_sources[item_id] != source):
                    _fail("wallet-source-invalid")
                current = next_balances.get(item_id, 0)
                if type(current) is not int or current < 0 or current > engine.UINT32_MAX - amount:
                    _fail("wallet-overflow")
                next_balances[item_id] = current + amount
                next_sources[item_id] = source
            response["reward_list"] = deepcopy(raw_effects["reward_list"])
        notification = ([{"cmd": PROVIDER_COMMAND, "schema": "p89_pb.sc_89701",
                           "body": deepcopy(raw_effects["provider_89701"])}]
                        if raw_effects["provider_changed"] else [])
        effects = {**raw_effects, "notifications": notification,
                   "grant_notifications": deepcopy(reward_notifications), "response": response}
        trial = deepcopy(self)
        trial._state = after
        trial._provider = engine.render(after)
        trial._provider_updates = {}
        trial._effects = effects
        trial._changed = before != after
        trial.validate_current()
        return trial, next_own, next_balances, next_sources

    def preview(self, transaction, own, values, balances, sources):
        return self._apply(transaction, own, values, balances, sources)

    def apply(self, transaction, own, values, balances, sources) -> list:
        trial, next_own, next_balances, next_sources = self._apply(
            transaction, own, values, balances, sources)
        own.clear()
        own.update(next_own)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self.__dict__.update(trial.__dict__)
        return deepcopy(self._effects["reward_list"])

    def private_response_dto(self) -> dict:
        self.validate_current()
        return {"effects": deepcopy(self._effects), "changed": self._changed,
                "state": deepcopy(self._state)}

    def private_state_dto(self):
        self.validate_current()
        return deepcopy(self._state)

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = self._provider
        return values


def make_intent(projector: Projector, action: str, body: dict, now: int, values: dict) -> dict:
    if type(projector) is not Projector:
        _fail("projector-invalid")
    state = projector.current(values, now)
    event = engine.prepare_intent(state, action, body, now)
    transaction = {"kind": "vehicle_ball_v1", "target_id": rules.ACTIVITY_ID,
                   "items": [], "timestamp": now, "request": {"intent": event}}
    validate_intent(transaction)
    return transaction


__all__ = ["PROVIDER_COMMAND", "REPLAY_KEY", "TRANSACTION_KINDS", "RPC_SPECS",
    "NO_TASK_EFFECT", "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS",
    "RENDER_LAST", "WIRE_ACTIONS", "WIRE_RPC_COMMANDS", "RULES_DOCUMENT", "RULES_SHA256",
    "allowed_targets", "validate_intent", "validate_transaction", "Projector", "make_intent"]
