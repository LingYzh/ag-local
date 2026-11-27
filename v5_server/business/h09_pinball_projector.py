"""Detached finite Projector bridge for Hella Pinball (activity 3840801).

This module does not register RPCs, write SQL storage, mutate wallets, grant
permanent rewards, or emit shared 28007 task rows.  Root owns connection
retry/idx, 54030/54032 battle session leases, typed task observation, and the
single role CAS commit.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h09_pinball as engine
from v5_server.business import h09_pinball_rules as rules
from v5_server.business import h09_pinball_battle_rules as battle_rules


PROVIDER_COMMAND = 89401
REPLAY_KEY = (89401, "pinball-v1")
TRANSACTION_KINDS = frozenset({"pinball_v1"})
RPC_SPECS = {}
NO_TASK_EFFECT = True
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
RENDER_LAST = True

WIRE_ACTIONS = frozenset({engine.ACTION_FINISH, engine.ACTION_EQUIP})
WIRE_RPC_COMMANDS = MappingProxyType({89402: engine.ACTION_FINISH, 89404: engine.ACTION_EQUIP})
MAX_STATE_BYTES = 128 * 1024

_CONTEXT_KEY = -89
_FRESH_POLICY_VERSION = 10
_CONTEXT_FIELDS = frozenset({"version", "save_id", "legacy_task_progress"})
_TASK_ROW_REQUIRED = ("progress",)
_TASK_ROW_OPTIONAL = ("id", "complete_flag", "expired_timestamp")
_REPEATED_PROVIDER_FIELDS = ("stage_list", "skills", "select_active_skills")
_PROJECTOR_FIELDS = frozenset({
    "_provider",
    "_fresh",
    "_state",
    "_provider_updates",
    "_effects",
    "_changed",
})
_STATE_FIELDS = frozenset(engine.STATE_KEYS)
_ACTIONS = frozenset(engine.ACTIONS)
_NORMAL_STAGE_SET = frozenset(rules.NORMAL_STAGES)
_UNLOCKABLE_SKILL_SET = frozenset(rules.UNLOCKABLE_SKILL_IDS)
_EFFECT_FIELDS = frozenset({
    "action",
    "revision",
    "performance_sequence",
    "before_sha256",
    "after_sha256",
    "provider_changed",
    "provider_89401",
    "response_kind",
    "ack",
    "notifications",
    "items",
    "stage_cleared",
    "unlocked_skill",
    "delta_story_harm",
    "delta_challenge_points",
    "challenge_score_improved",
})
_RESPONSE_KINDS = {
    engine.ACTION_FINISH: "sc_89403",
    engine.ACTION_EQUIP: "sc_89405",
    engine.ACTION_BOSS_FINISH: "boss_battle_lease",
}

RULES_DOCUMENT = {
    "format": 1,
    "kind": "pinball_v1",
    "target_id": rules.ACTIVITY_ID,
    "policy": engine.POLICY["version"],
    "engine_rules_sha256": rules.RULES_SHA256,
    "schema_sha256": rules.SCHEMA_SHA256,
    "boss_bridge": {
        "rules_sha256": battle_rules.RULES_SHA256,
        "team": "native locked trial235 only; slots2/3 empty, no permanent acquisition",
        "lease": "actual owner/bid/save/current-projector; zero entry cost/exp; all frames before sole win CAS",
        "result": "ModeReport win clears40605 and shared tasks; loss/exit no mode progress; same-state repeat only54033",
    },
    "context": (
        "server-only values[-89]={'version':1,'save_id':UUID4,'legacy_task_progress':dict}; "
        "strictly <=39 pinball task IDs, int or task row dict, strict uint without bool; "
        "never accepted from wire; never traverses HistoryView"
    ),
    "adoption": (
        "constructor keeps raw 89401 and fresh flag without adopting; current(values,now) returns "
        "cloned state; policy10 without 89401 uses engine.fresh_state(..., fresh=True); present "
        "89401 fills only missing protobuf repeated lists (stage_list/skills/select_active_skills=[]) "
        "and calls engine.adopt_state(legacy_task_progress=...); unknown cumulative stats preserve "
        "max-per-condition lower bounds without fabricating totals from best/clears"
    ),
    "wire_vs_boss": (
        "wire RPCs only admit finish (89402) and equip (89404); boss_finish belongs to root "
        "54030/54032 battle-session lease settlement (pure projector does not claim battle_id verification)"
    ),
    "equip_same_selection": (
        "retains engine.apply_intent causal semantics: revision increments by 1, last_time updates, "
        "performance_sequence unchanged, provider_changed=False (no 89401 notification), "
        "ack=sc_89405 {result:0}, cumulatives unchanged, no rewards"
    ),
    "replay_and_accumulation": (
        "new accepted finish/boss_finish reports accumulate; replaying identical durable event against "
        "exact before state is deterministic; applying against after state rejects as stale_intent; "
        "performance_sequence is not a cross-reconnect retry nonce"
    ),
    "wallet_and_tasks": (
        "never mutates own/balances/sources; preview returns cloned projector plus equal-value wallet/source "
        "copies; apply returns []; strips auto-generated 28007 notifications and 39-task rows; root owns "
        "typed task consumer and unique CAS"
    ),
    "effects_shape": {
        "action": "finish | boss_finish | equip",
        "revision": "uint64 after revision",
        "performance_sequence": "uint64 after performance_sequence",
        "before_sha256": "64-hex before state sha256",
        "after_sha256": "64-hex after state sha256",
        "provider_changed": "bool",
        "provider_89401": "canonical rendered sc_89401 dict",
        "response_kind": "sc_89403 | sc_89405 | boss_battle_lease",
        "ack": "{'cmd':89403|89405,'schema':'p89_pb.sc_89403'|'p89_pb.sc_89405','body':{'result':0}} | None",
        "notifications": "[] or [{'cmd':89401,'schema':'p89_pb.sc_89401','body':provider_89401}]",
        "items": "always []",
        "stage_cleared": "int stage_id | None",
        "unlocked_skill": "int skill_id | None",
        "delta_story_harm": "uint32",
        "delta_challenge_points": "uint32",
        "challenge_score_improved": "bool",
    },
    "max_state_bytes": MAX_STATE_BYTES,
}
RULES_SHA256 = sha256(
    json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
).hexdigest()


def _fail(code: str) -> None:
    raise rules.PinballError("pinball-" + code, code=code)


def _is_hex64(value) -> bool:
    return type(value) is str and len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def _check_basic_tree(value, *, label: str, max_bytes: int = MAX_STATE_BYTES) -> None:
    active: set[int] = set()

    def walk(node, depth: int) -> None:
        if depth > 64:
            _fail(label + "-invalid")
        typ = type(node)
        if typ in (type(None), bool, int, str):
            return
        if typ not in (list, dict):
            _fail(label + "-invalid")
        ident = id(node)
        if ident in active:
            _fail(label + "-invalid")
        active.add(ident)
        try:
            if typ is list:
                for item in node:
                    walk(item, depth + 1)
            else:
                for key, item in node.items():
                    if type(key) is not str:
                        _fail(label + "-invalid")
                    walk(item, depth + 1)
        finally:
            active.remove(ident)

    walk(value, 0)
    try:
        encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        _fail(label + "-invalid")
    if len(encoded) > max_bytes:
        _fail("state-size")


def _context(values) -> tuple[str, dict]:
    ctx = values.get(_CONTEXT_KEY) if type(values) is dict else None
    if (
        type(ctx) is not dict
        or set(ctx) != _CONTEXT_FIELDS
        or type(ctx["version"]) is not int
        or ctx["version"] != 1
    ):
        _fail("context-invalid")
    save_id = rules.require_save_id(ctx["save_id"], "context.save_id")
    raw_progress = ctx["legacy_task_progress"]
    if type(raw_progress) is not dict or len(raw_progress) > len(rules.TASKS):
        _fail("context-task-progress-invalid")

    clean_progress: dict[int, int | dict[str, int]] = {}
    for task_id, entry in raw_progress.items():
        if type(task_id) is not int or task_id not in rules.TASKS:
            _fail("context-task-progress-invalid")
        if type(entry) is int:
            clean_progress[task_id] = rules.uint64(entry, f"context.legacy_task_progress[{task_id}]")
        elif type(entry) is dict:
            rules.require_keys(
                entry,
                _TASK_ROW_REQUIRED,
                optional=_TASK_ROW_OPTIONAL,
                label=f"context.legacy_task_progress[{task_id}]",
            )
            if "id" in entry and (type(entry["id"]) is not int or entry["id"] != task_id):
                _fail("context-task-progress-invalid")
            clean_row = {
                "progress": rules.uint64(
                    entry["progress"], f"context.legacy_task_progress[{task_id}].progress"
                )
            }
            if "id" in entry:
                clean_row["id"] = task_id
            if "complete_flag" in entry:
                clean_row["complete_flag"] = rules.uint32(
                    entry["complete_flag"], f"context.legacy_task_progress[{task_id}].complete_flag"
                )
            if "expired_timestamp" in entry:
                clean_row["expired_timestamp"] = rules.uint32(
                    entry["expired_timestamp"],
                    f"context.legacy_task_progress[{task_id}].expired_timestamp",
                )
            clean_progress[task_id] = clean_row
        else:
            _fail("context-task-progress-invalid")
    return save_id, clean_progress


def _normalize_provider_for_adopt(raw_provider: dict) -> dict:
    if type(raw_provider) is not dict:
        _fail("provider-unavailable")
    normalized = deepcopy(raw_provider)
    for field in _REPEATED_PROVIDER_FIELDS:
        if field not in normalized:
            normalized[field] = []
    return normalized


def _is_fresh_marker(marker) -> bool:
    return (
        type(marker) is dict
        and set(marker) == {"fresh_policy_version"}
        and type(marker["fresh_policy_version"]) is int
        and marker["fresh_policy_version"] == _FRESH_POLICY_VERSION
    )


def allowed_targets(values) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {"pinball_v1": set()}
    provider = values.get(PROVIDER_COMMAND)
    fresh = _is_fresh_marker(values.get(0))
    enabled = type(provider) is dict or (provider is None and fresh)
    return {"pinball_v1": {rules.ACTIVITY_ID} if enabled else set()}


def validate_intent(tx) -> None:
    if (
        type(tx) is not dict
        or set(tx) != {"kind", "target_id", "items", "timestamp", "request"}
        or type(tx.get("kind")) is not str
        or tx["kind"] not in TRANSACTION_KINDS
        or type(tx.get("target_id")) is not int
        or tx["target_id"] != rules.ACTIVITY_ID
        or type(tx.get("items")) is not list
        or tx["items"] != []
        or type(tx.get("request")) is not dict
        or set(tx["request"]) != {"intent"}
    ):
        _fail("role-intent-invalid")
    ts = rules.uint32(rules.positive_int(tx["timestamp"], "tx.timestamp"), "tx.timestamp")
    checked_event = engine.validate_intent(tx["request"]["intent"])
    if checked_event["timestamp"] != ts:
        _fail("role-intent-invalid")


validate_transaction = validate_intent


def _validate_effects(effects: dict, state: dict, rendered_provider: dict) -> None:
    if type(effects) is not dict or set(effects) != _EFFECT_FIELDS:
        _fail("state-invalid")
    action = effects["action"]
    if type(action) is not str or action not in _ACTIONS:
        _fail("state-invalid")
    if (
        type(effects["revision"]) is not int
        or effects["revision"] != state["revision"]
        or type(effects["performance_sequence"]) is not int
        or effects["performance_sequence"] != state["performance_sequence"]
        or not _is_hex64(effects["before_sha256"])
        or not _is_hex64(effects["after_sha256"])
        or effects["after_sha256"] != engine.state_sha256(state)
        or type(effects["provider_changed"]) is not bool
        or type(effects["provider_89401"]) is not dict
        or effects["provider_89401"] != rendered_provider
        or effects["items"] != []
        or type(effects["challenge_score_improved"]) is not bool
    ):
        _fail("state-invalid")
    rules.uint32(effects["delta_story_harm"], "effects.delta_story_harm")
    rules.uint32(effects["delta_challenge_points"], "effects.delta_challenge_points")

    if effects["response_kind"] != _RESPONSE_KINDS[action]:
        _fail("state-invalid")
    expected_ack = (
        {"cmd": 89403, "schema": "p89_pb.sc_89403", "body": {"result": 0}}
        if action == engine.ACTION_FINISH
        else {"cmd": 89405, "schema": "p89_pb.sc_89405", "body": {"result": 0}}
        if action == engine.ACTION_EQUIP
        else None
    )
    if effects["ack"] != expected_ack:
        _fail("state-invalid")

    expected_notifications = (
        [{"cmd": PROVIDER_COMMAND, "schema": "p89_pb.sc_89401", "body": rendered_provider}]
        if effects["provider_changed"]
        else []
    )
    if effects["notifications"] != expected_notifications:
        _fail("state-invalid")

    cleared = effects["stage_cleared"]
    if cleared is not None and (
        type(cleared) is not int or cleared not in _NORMAL_STAGE_SET or cleared not in state["cleared_stage_list"]
    ):
        _fail("state-invalid")
    unlocked = effects["unlocked_skill"]
    if unlocked is not None and (
        type(unlocked) is not int or unlocked not in _UNLOCKABLE_SKILL_SET or unlocked not in state["unlock_skill_list"]
    ):
        _fail("state-invalid")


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

    def validate_current(self) -> None:
        actual = vars(self)
        if set(actual) != _PROJECTOR_FIELDS:
            _fail("state-invalid")
        if (
            type(self._fresh) is not bool
            or type(self._changed) is not bool
            or type(self._provider_updates) is not dict
            or self._provider_updates
        ):
            _fail("state-invalid")

        if self._state is None:
            if self._provider is not None:
                if type(self._provider) is not dict:
                    _fail("state-invalid")
                _check_basic_tree(self._provider, label="state")
            elif not self._fresh:
                _fail("state-invalid")
            if self._effects != {} or self._changed is not False:
                _fail("state-invalid")
            return

        state = self._state
        if type(state) is not dict or set(state) != _STATE_FIELDS:
            _fail("state-invalid")
        _check_basic_tree(state, label="state")
        _check_basic_tree(self._effects, label="state")
        if type(self._provider) is not dict:
            _fail("state-invalid")
        _check_basic_tree(self._provider, label="state")
        _check_basic_tree(actual, label="state")

        canonical = engine.validate_state(state)
        if canonical != state:
            _fail("state-invalid")
        rendered = engine.render(canonical)
        if self._provider != rendered:
            _fail("state-invalid")
        _validate_effects(self._effects, canonical, rendered)

    def current(self, values, now: int) -> dict:
        self.validate_current()
        save_id, legacy_task_progress = _context(values)
        ts = rules.uint64(rules.positive_int(now, "now"), "now")
        if self._state is None:
            if self._provider is None:
                if not self._fresh:
                    _fail("provider-unavailable")
                return engine.fresh_state(save_id, ts, fresh=True)
            adopted_provider = _normalize_provider_for_adopt(self._provider)
            return engine.adopt_state(
                save_id,
                adopted_provider,
                ts,
                legacy_task_progress=legacy_task_progress,
            )
        if self._state["save_id"] != save_id:
            _fail("save-mismatch")
        return deepcopy(self._state)

    def _apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        if type(own) is not dict:
            _fail("owned-invalid")
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("wallet-source")
        before = self.current(values, tx["timestamp"])
        if tx["target_id"] != before["activity_id"]:
            _fail("activity-mismatch")
        event = tx["request"]["intent"]
        if event["save_id"] != before["save_id"]:
            _fail("save-mismatch")

        after, raw_effects = engine.apply_intent(before, event, existing_tasks=None)
        action = raw_effects["action"]
        provider_89401 = deepcopy(raw_effects["provider_89401"])
        notifications = (
            [{"cmd": PROVIDER_COMMAND, "schema": "p89_pb.sc_89401", "body": deepcopy(provider_89401)}]
            if raw_effects["provider_changed"]
            else []
        )
        effects = {
            "action": action,
            "revision": raw_effects["revision"],
            "performance_sequence": raw_effects["performance_sequence"],
            "before_sha256": raw_effects["before_sha256"],
            "after_sha256": raw_effects["after_sha256"],
            "provider_changed": raw_effects["provider_changed"],
            "provider_89401": provider_89401,
            "response_kind": _RESPONSE_KINDS[action],
            "ack": deepcopy(raw_effects["ack"]),
            "notifications": notifications,
            "items": [],
            "stage_cleared": raw_effects["stage_cleared"],
            "unlocked_skill": raw_effects["unlocked_skill"],
            "delta_story_harm": raw_effects["delta_story_harm"],
            "delta_challenge_points": raw_effects["delta_challenge_points"],
            "challenge_score_improved": raw_effects["challenge_score_improved"],
        }

        trial = deepcopy(self)
        trial._state = after
        trial._provider = deepcopy(provider_89401)
        trial._provider_updates = {}
        trial._effects = effects
        trial._changed = before != after
        trial.validate_current()
        return trial, deepcopy(balances), deepcopy(sources)

    def preview(self, tx, own, values, balances, sources):
        return self._apply(tx, own, values, balances, sources)

    def apply(self, tx, own, values, balances, sources) -> list:
        trial, _next_balances, _next_sources = self._apply(tx, own, values, balances, sources)
        self.__dict__.update(trial.__dict__)
        return []

    def private_response_dto(self) -> dict:
        self.validate_current()
        return {
            "effects": deepcopy(self._effects),
            "changed": self._changed,
            "state": deepcopy(self._state),
        }

    def private_state_dto(self) -> dict | None:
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
    if type(projector) is not Projector or type(action) is not str or action not in _ACTIONS or type(body) is not dict:
        _fail("role-intent-invalid")
    ts = rules.uint32(rules.positive_int(now, "now"), "now")
    state = projector.current(values, ts)
    event = engine.prepare_intent(state, action, deepcopy(body), ts)
    tx = {
        "kind": "pinball_v1",
        "target_id": state["activity_id"],
        "items": [],
        "timestamp": ts,
        "request": {"intent": event},
    }
    validate_intent(tx)
    projector.preview(tx, {}, values, {}, {})
    return tx


__all__ = [
    "PROVIDER_COMMAND",
    "REPLAY_KEY",
    "TRANSACTION_KINDS",
    "RPC_SPECS",
    "NO_TASK_EFFECT",
    "DEPENDENCY_PROVIDER_COMMANDS",
    "EXTRA_PROVIDER_COMMANDS",
    "RENDER_LAST",
    "WIRE_ACTIONS",
    "WIRE_RPC_COMMANDS",
    "MAX_STATE_BYTES",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "allowed_targets",
    "validate_intent",
    "validate_transaction",
    "Projector",
    "make_intent",
]
