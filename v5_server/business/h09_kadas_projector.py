"""Durable Kadas projector for the shared SQLite role transaction stream."""
from copy import deepcopy
from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h09_kadas_race as engine
from v5_server.business import h09_kadas_task_rules as task_rules

PROVIDER_COMMAND = 84331
REPLAY_KEY = (84331, "kadas-race-v1")
KIND = "kadas_race_v1"
TRANSACTION_KINDS = frozenset({KIND})
RPC_SPECS = {}
NO_TASK_EFFECT = False
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
RENDER_LAST = True
MAX_STATE_BYTES = 128 * 1024
_CONTEXT_KEY = -91
_CONTEXT_FIELDS = frozenset({"version", "save_id", "legacy_task_progress"})
_PROJECTOR_FIELDS = frozenset({"_provider", "_fresh", "_state", "_provider_updates", "_effects", "_changed"})
WIRE_ACTIONS = frozenset({"settle", "modify"})
WIRE_RPC_COMMANDS = MappingProxyType({84332: "settle", 84334: "modify"})

RULES_DOCUMENT = {
    "format": 1,
    "kind": KIND,
    "provider_command": PROVIDER_COMMAND,
    "contract_sha256": engine.RULES_SOURCE_SHA256,
    "mounts_sha256": engine.MOUNTS_SOURCE_SHA256,
    "task_rules_sha256": task_rules.RULES_SHA256,
    "context": "server-only -91 values with SQLite save ID and bounded legacy Kadas task progress; never accepted from wire",
    "old_provider": "keep raw 84331 byte-value on reads/login; calculations fill only missing mission_list/tank_info and nested challenge defaults; first accepted write renders the full current provider",
    "replay": "every newly accepted 84332 report is a distinct play because the native schema has no action ID; 84334 contains the current loadout only",
    "transport": "the connection monotonic request index rejects same-frame transport replays; payload equality at a new request index is not deduplicated",
    "wallet": "stage rewards unlock only local Kadas bodies/options; task rewards remain in the shared task claim projector; mode settlement never grants wallet items",
    "effects": {
        "action": "settle | modify",
        "provider": "canonical sc_84331 body after this transaction",
        "provider_notification": "settle only; native order is task diff, sc_84333, sc_84331",
        "changed": "whether the durable state changed",
        "stage_cleared": "stage id on a successful settlement, else null",
        "challenge_score": "reported score only for challenge mode",
        "kills": "reported kill_num for settlement",
    },
    "max_state_bytes": MAX_STATE_BYTES,
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


def _fail(code):
    raise engine.KadasError("kadas-" + code)


def _is_fresh_marker(marker):
    return type(marker) is dict and set(marker) == {"fresh_policy_version"} and type(marker["fresh_policy_version"]) is int and marker["fresh_policy_version"] == 10


def _context(values):
    context = values.get(_CONTEXT_KEY) if type(values) is dict else None
    if (type(context) is not dict or set(context) != _CONTEXT_FIELDS
            or type(context.get("version")) is not int or context["version"] != 1):
        _fail("context-invalid")
    save_id = engine._save_id(context["save_id"])
    progress = context["legacy_task_progress"]
    if type(progress) is not dict or len(progress) > len(task_rules.TASK_IDS):
        _fail("legacy-task-progress-invalid")
    clean = {}
    for ident, entry in progress.items():
        if type(ident) is not int or ident not in task_rules.TASK_IDS:
            _fail("legacy-task-progress-invalid")
        if type(entry) is int:
            if entry < 0 or entry > engine.MAX_UINT64:
                _fail("legacy-task-progress-invalid")
            clean[ident] = entry
        elif type(entry) is dict:
            if set(entry) - {"id", "progress", "complete_flag", "expired_timestamp"} or "progress" not in entry:
                _fail("legacy-task-progress-invalid")
            if "id" in entry and (type(entry["id"]) is not int or entry["id"] != ident):
                _fail("legacy-task-progress-invalid")
            row = {"progress": engine._uint(entry["progress"], "legacy-task-progress-invalid", engine.MAX_UINT64)}
            for field in ("complete_flag", "expired_timestamp"):
                if field in entry:
                    row[field] = engine._uint(entry[field], "legacy-task-progress-invalid")
            if "id" in entry:
                row["id"] = ident
            clean[ident] = row
        else:
            _fail("legacy-task-progress-invalid")
    return save_id, clean


def context_for_rows(save_id, rows):
    if type(rows) is not dict:
        _fail("legacy-task-progress-invalid")
    return {"version": 1, "save_id": engine._save_id(save_id),
            "legacy_task_progress": {ident: deepcopy(rows[ident])
                for ident in task_rules.TASK_IDS if ident in rows}}


def allowed_targets(values):
    if type(values) is not dict:
        return {KIND: set()}
    provider = values.get(PROVIDER_COMMAND)
    fresh = _is_fresh_marker(values.get(0))
    enabled = type(provider) is dict or (provider is None and fresh)
    return {KIND: {engine.ACTIVITY} if enabled else set()}


def validate_intent(transaction):
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != KIND
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != engine.ACTIVITY
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or type(transaction.get("timestamp")) is not int
            or not 1 <= transaction["timestamp"] <= engine.MAX_UINT32
            or type(transaction.get("request")) is not dict
            or set(transaction["request"]) != {"intent"}):
        _fail("transaction-invalid")
    engine._intent_fields(transaction["request"]["intent"])


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values):
        if type(values) is not dict:
            _fail("provider-unavailable")
        self._fresh = _is_fresh_marker(values.get(0))
        provider = values.get(PROVIDER_COMMAND)
        if type(provider) is not dict and not (provider is None and self._fresh):
            _fail("provider-unavailable")
        self._provider = deepcopy(provider)
        self._state = None
        self._provider_updates = {}
        self._effects = {}
        self._changed = False
        self.validate_current()

    def validate_current(self):
        actual = vars(self)
        if set(actual) != _PROJECTOR_FIELDS:
            _fail("state-invalid")
        if (type(self._fresh) is not bool or type(self._changed) is not bool
                or type(self._provider_updates) is not dict or self._provider_updates):
            _fail("state-invalid")
        if self._state is None:
            if self._provider is None:
                if not self._fresh:
                    _fail("state-invalid")
            elif type(self._provider) is not dict:
                _fail("state-invalid")
            else:
                engine._checked_state_tree(self._provider)
            if self._effects != {} or self._changed:
                _fail("state-invalid")
            return
        state = engine.validate_state(self._state)
        if state != self._state or type(self._provider) is not dict:
            _fail("state-invalid")
        if self._provider != engine.render(state):
            _fail("state-provider-mismatch")
        if (type(self._effects) is not dict
                or set(self._effects) != {"action", "provider", "provider_notification", "changed",
                                          "stage_cleared", "challenge_score", "kills"}
                or type(self._effects["action"]) is not str
                or self._effects["action"] not in WIRE_ACTIONS
                or self._effects["provider"] != self._provider
                or type(self._effects["provider_notification"]) is not bool
                or type(self._effects["changed"]) is not bool
                or self._effects["changed"] != self._changed
                or self._effects["provider_notification"] != (self._effects["action"] == "settle")):
            _fail("effects-invalid")
        engine._checked_state_tree(self._effects)

    def current(self, values, now):
        self.validate_current()
        save_id, legacy_progress = _context(values)
        ts = engine._uint(now, "now-invalid", engine.MAX_UINT64)
        if self._state is None:
            if self._provider is None:
                if not self._fresh:
                    _fail("provider-unavailable")
                return engine.fresh_state(save_id, ts)
            return engine.adopt_state(save_id, self._provider, ts,
                                      legacy_task_progress=legacy_progress)
        if self._state["save_id"] != save_id:
            _fail("save-mismatch")
        return deepcopy(self._state)

    def _apply(self, transaction, own, values, balances, sources):
        validate_intent(transaction)
        if type(own) is not dict or type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("role-state-invalid")
        before = self.current(values, transaction["timestamp"])
        intent = transaction["request"]["intent"]
        if transaction["target_id"] != before["activity_id"] or intent["save_id"] != before["save_id"]:
            _fail("activity-or-save-mismatch")
        after, effects = engine.apply_intent(before, intent, transaction["timestamp"])
        trial = deepcopy(self)
        trial._state = after
        trial._provider = deepcopy(effects["provider"])
        trial._provider_updates = {}
        trial._effects = effects
        trial._changed = effects["changed"]
        trial.validate_current()
        return trial, deepcopy(balances), deepcopy(sources)

    def preview(self, transaction, own, values, balances, sources):
        return self._apply(transaction, own, values, balances, sources)

    def apply(self, transaction, own, values, balances, sources):
        candidate, _balances, _sources = self._apply(transaction, own, values, balances, sources)
        self.__dict__.update(candidate.__dict__)
        return []

    def private_response_dto(self):
        self.validate_current()
        return {"effects": deepcopy(self._effects), "changed": self._changed,
                "state": deepcopy(self._state)}

    def private_state_dto(self):
        self.validate_current()
        return deepcopy(self._state)

    def render_into(self, values):
        if type(values) is not dict:
            _fail("values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values):
        if type(values) is not dict:
            _fail("values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = self._provider
        return values


def make_intent(projector, action, body, now, values):
    if type(projector) is not Projector or action not in WIRE_ACTIONS or type(body) is not dict:
        _fail("intent-invalid")
    timestamp = engine._uint(now, "now-invalid")
    state = projector.current(values, timestamp)
    intent = {"action": action, "save_id": state["save_id"], **deepcopy(body)}
    transaction = {"kind": KIND, "target_id": engine.ACTIVITY, "items": [],
                   "timestamp": timestamp, "request": {"intent": intent}}
    validate_intent(transaction)
    projector.preview(transaction, {}, values, {}, {})
    return transaction


def validate_transition(transaction, proof):
    return engine.validate_transition_request(transaction, proof,
        proof.get("after_projector") if type(proof) is dict else None)
