"""Original-writer transaction projector for the finite Hodur engine.

The projector records hash-bound intents and engine effects only. It does not
award inventory, modify wallet/roster inputs, query receipts, or write storage.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any

from . import h09_hodur as engine


PROVIDER_COMMAND = 89421
TARGET_ID = 3941101
REPLAY_KEY = (PROVIDER_COMMAND, "hodur-v1")
TRANSACTION_KINDS = frozenset({"hodur_v1"})
RPC_SPECS: dict[int, Any] = {}
NO_TASK_EFFECT = True
RENDER_LAST = True
DEPENDENCY_PROVIDER_COMMANDS: tuple[int, ...] = ()
EXTRA_PROVIDER_COMMANDS: tuple[int, ...] = ()

UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
MAX_STATE_BYTES = 128 * 1024

_CONTEXT_KEY = -75
_FRESH_KEY = 0
_FRESH_POLICY_VERSION = 10
_DUMMY_SAVE_ID = "00000000-0000-4000-8000-000000000000"
_MAX_TREE_DEPTH = 64

_CONTEXT_FIELDS = frozenset({"version", "save_id", "initial_time", "origin"})
_TX_FIELDS = frozenset({"kind", "target_id", "items", "timestamp", "request"})
_REQUEST_FIELDS = frozenset({"action", "body", "context", "before_sha256", "after_sha256", "effect_sha256"})
_EFFECT_FIELDS = frozenset({
    "action", "changed", "before_sha256", "after_sha256", "context_sha256",
    "context", "engine_effect", "items",
})
_ENGINE_EFFECT_FIELDS = frozenset({
    "action", "changed", "response", "push_89421", "task_lower_bounds", "pending_token",
})
_PROJECTOR_FIELDS = frozenset({"_provider", "_fresh", "_state", "_effects", "_changed"})
ACTIONS = (
    "normal_select", "normal_reset", "normal_begin", "normal_result",
    "challenge_begin", "challenge_result", "challenge_settle",
)
_ACTIONS = frozenset(ACTIONS)

_PROJECTIONS = engine.get_native_projections()
_CHAPTERS = {int(key): row for key, row in _PROJECTIONS["chapters"].items()}
_STAGES = {int(key): row for key, row in _PROJECTIONS["stages"].items()}
_EVENTS = {int(key): row for key, row in _PROJECTIONS["events"].items()}
_OPTIONS = {int(key): row for key, row in _PROJECTIONS["options"].items()}
_AFFIXES = {int(key) for key in _PROJECTIONS["affixes"]}
_NORMAL_CHAPTERS = frozenset(chapter for chapter, row in _CHAPTERS.items() if row["chapter_type"] == 1)
_NORMAL_STAGES = frozenset(stage for stage, row in _STAGES.items() if row["chapter_id"] in _NORMAL_CHAPTERS)
_CHALLENGE_STAGES = frozenset(_CHAPTERS[4]["stages"])
_OPTION_EVENT = {option: event for event, row in _EVENTS.items() for option in row["options"]}
_EVENT_CHAPTER = {
    int(row["event_lock"]): int(row["chapter_id"])
    for row in _STAGES.values() if row["event_lock"]
}
_TASKS = tuple(engine.get_resident_tasks())

ENGINE_RULES_SHA256 = engine.RULES_SHA256

RULES_DOCUMENT = {
    "version": 1,
    "provider_command": PROVIDER_COMMAND,
    "target_id": TARGET_ID,
    "replay_key": list(REPLAY_KEY),
    "transaction_kinds": sorted(TRANSACTION_KINDS),
    "context_key": _CONTEXT_KEY,
    "context_fields": sorted(_CONTEXT_FIELDS),
    "fresh_policy_version": _FRESH_POLICY_VERSION,
    "actions": list(ACTIONS),
    "tx_fields": sorted(_TX_FIELDS),
    "request_fields": sorted(_REQUEST_FIELDS),
    "effect_fields": sorted(_EFFECT_FIELDS),
    "engine_effect_fields": sorted(_ENGINE_EFFECT_FIELDS),
    "projector_fields": sorted(_PROJECTOR_FIELDS),
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "max_state_bytes": MAX_STATE_BYTES,
    "no_task_effect": NO_TASK_EFFECT,
    "render_last": RENDER_LAST,
    "engine_rules_sha256": ENGINE_RULES_SHA256,
    "no_awards_or_economic_mutation": True,
    "no_receipt_lookup": True,
}
RULES_SHA256 = hashlib.sha256(
    json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("hodur-projector-" + code)


def _is_int(value: Any) -> bool:
    return type(value) is int


def _uint(value: Any, *, positive: bool = False, maximum: int = UINT32_MAX) -> bool:
    minimum = 1 if positive else 0
    return type(value) is int and minimum <= value <= maximum


def _sha256_hex(value: Any) -> bool:
    return type(value) is str and len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def _uuid4(value: Any) -> bool:
    if type(value) is not str or len(value) != 36:
        return False
    parts = value.split("-")
    if [len(part) for part in parts] != [8, 4, 4, 4, 12]:
        return False
    if not all(ch in "0123456789abcdef" for ch in "".join(parts)):
        return False
    return parts[2][0] == "4" and parts[3][0] in "89ab"


def _check_tree(value: Any, label: str, *, depth: int = 0) -> None:
    if depth > _MAX_TREE_DEPTH:
        _fail("tree-too-deep-" + label)
    if value is None or type(value) is bool or type(value) is int:
        return
    if type(value) is str:
        if not value.isascii():
            _fail("tree-non-ascii-" + label)
        return
    if type(value) is list:
        for item in value:
            _check_tree(item, label, depth=depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str or not key.isascii():
                _fail("tree-dict-key-invalid-" + label)
            _check_tree(item, label, depth=depth + 1)
        return
    _fail("tree-type-invalid-" + label)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _sha256(value: Any) -> str:
    _check_tree(value, "hash")
    return hashlib.sha256(_canonical_json(value).encode("ascii")).hexdigest()


def _bounded(value: Any, label: str) -> None:
    _check_tree(value, label)
    try:
        encoded = _canonical_json(value).encode("ascii")
    except (TypeError, ValueError, OverflowError):
        _fail("json-invalid-" + label)
    if len(encoded) > MAX_STATE_BYTES:
        _fail("size-exceeded-" + label)


def _context(value: Any) -> dict[str, Any]:
    if type(value) is not dict or set(value) != _CONTEXT_FIELDS:
        _fail("context-invalid")
    if type(value["version"]) is not int or value["version"] != 1:
        _fail("context-version-invalid")
    if not _uuid4(value["save_id"]):
        _fail("context-save-id-invalid")
    if not _uint(value["initial_time"], positive=True):
        _fail("context-initial-time-invalid")
    if type(value["origin"]) is not str or value["origin"] not in {"fresh", "captured", "missing_legacy"}:
        _fail("context-origin-invalid")
    clean = deepcopy(value)
    _bounded(clean, "context")
    return clean


def _live_context(values: Any) -> dict[str, Any]:
    if type(values) is not dict or _CONTEXT_KEY not in values:
        _fail("context-missing")
    return _context(values[_CONTEXT_KEY])


def _trusted_fresh(values: dict[Any, Any]) -> bool:
    if _FRESH_KEY not in values:
        return False
    marker = values[_FRESH_KEY]
    if type(marker) is not dict:
        _fail("fresh-marker-invalid")
    return marker == {"fresh_policy_version": _FRESH_POLICY_VERSION}


def _read_provider(values: dict[Any, Any]) -> dict[str, Any] | None:
    if PROVIDER_COMMAND not in values:
        return None
    provider = values[PROVIDER_COMMAND]
    if type(provider) is not dict:
        _fail("provider-invalid")
    _bounded(provider, "provider")
    try:
        # Use the engine's own capture parser so current rows, options, HP,
        # scores, and challenge-resume limitations stay source-bound.
        engine.init(_DUMMY_SAVE_ID, 1, origin="captured", captured=provider)
    except (TypeError, ValueError) as exc:
        _fail("provider-capture-invalid:" + str(exc))
    return deepcopy(provider)


def _origin_compatible(projector: Projector, context: dict[str, Any]) -> None:
    origin = context["origin"]
    if origin == "fresh" and (not projector._fresh or projector._provider is not None):
        _fail("origin-not-trusted-fresh")
    if origin == "captured" and (projector._provider is None or projector._fresh):
        _fail("origin-capture-source-mismatch")
    if origin == "missing_legacy" and (projector._fresh or projector._provider is not None):
        _fail("origin-missing-legacy-source-mismatch")


def _seed_state(save_id: str, initial_time: int, origin: str, provider: dict[str, Any] | None) -> dict[str, Any]:
    if provider is None:
        return engine.init(save_id, initial_time, origin=origin)
    state = engine.init(save_id, initial_time, origin="captured", captured=provider)
    if origin != "captured":
        # The 89421 wire snapshot has no durable-origin field. A validated
        # adapter context preserves fresh/missing-legacy origin after replay.
        state["origin"] = origin
        engine.validate(state)
    return state


def _normal_hp(rows: Any, name: str, *, allow_empty: bool = True) -> None:
    if type(rows) is not list or len(rows) > 3 or (not allow_empty and not rows):
        _fail(name + "-invalid")
    seen: set[int] = set()
    for row in rows:
        if type(row) is not dict or set(row) != {"hero_id", "hero_blood", "hero_max_blood"}:
            _fail(name + "-row-invalid")
        hero, hp, maximum = row["hero_id"], row["hero_blood"], row["hero_max_blood"]
        if (not _uint(hero, positive=True) or not _uint(hp) or not _uint(maximum, positive=True)
                or hp > maximum or hero in seen):
            _fail(name + "-values-invalid")
        seen.add(hero)


def _refs(value: Any, label: str, *, allow_empty: bool = False) -> None:
    if type(value) is not list or len(value) > 3 or (not allow_empty and not value):
        _fail(label + "-invalid")
    seen: set[int] = set()
    for ref in value:
        if not _uint(ref, positive=True) or ref in seen:
            _fail(label + "-invalid")
        seen.add(ref)


def _affixes(value: Any, label: str) -> None:
    if type(value) is not list or len(value) > len(_AFFIXES):
        _fail(label + "-invalid")
    seen: set[int] = set()
    for affix in value:
        if not _uint(affix, positive=True) or affix not in _AFFIXES or affix in seen:
            _fail(label + "-invalid")
        seen.add(affix)


def _action_body(action: Any, body: Any) -> None:
    if type(action) is not str or action not in _ACTIONS or type(body) is not dict:
        _fail("action-body-invalid")
    if action == "normal_select":
        required, optional = {"activity_id", "chapter_id", "option_id"}, set()
    elif action == "normal_reset":
        required, optional = {"activity_id", "chapter_id"}, set()
    elif action == "normal_begin":
        required, optional = {"activity_id", "stage_id", "battle_id"}, {"team"}
    elif action == "normal_result":
        required, optional = {"token", "result"}, {"hp"}
    elif action == "challenge_begin":
        required, optional = {"activity_id", "stage_id", "battle_id", "team", "affixes"}, set()
    elif action == "challenge_result":
        required, optional = {"token", "result", "hp"}, {"battle_time", "total_hitted_num"}
    else:
        required, optional = {"activity_id"}, set()
    if not required <= set(body) or set(body) - required - optional:
        _fail("action-body-fields-invalid-" + action)

    if action in {"normal_select", "normal_reset", "normal_begin", "challenge_begin", "challenge_settle"}:
        if not _uint(body["activity_id"], positive=True) or body["activity_id"] != TARGET_ID:
            _fail("action-body-activity-invalid")
    if action == "normal_select":
        chapter, option = body["chapter_id"], body["option_id"]
        if type(chapter) is not int or chapter not in _NORMAL_CHAPTERS:
            _fail("action-body-normal-chapter-invalid")
        if not _uint(option, positive=True) or option not in _OPTIONS:
            _fail("action-body-normal-option-invalid")
        event = _OPTION_EVENT[option]
        if _EVENT_CHAPTER.get(event) != chapter:
            _fail("action-body-option-chapter-mismatch")
    elif action == "normal_reset":
        if type(body["chapter_id"]) is not int or body["chapter_id"] not in _NORMAL_CHAPTERS:
            _fail("action-body-normal-chapter-invalid")
    elif action == "normal_begin":
        stage, battle = body["stage_id"], body["battle_id"]
        if type(stage) is not int or stage not in _NORMAL_STAGES:
            _fail("action-body-normal-stage-invalid")
        if not _uint(battle, positive=True, maximum=UINT64_MAX):
            _fail("action-body-battle-id-invalid")
        if "team" in body:
            _refs(body["team"], "action-body-normal-team")
    elif action == "normal_result":
        token, result = body["token"], body["result"]
        if not _sha256_hex(token) or type(result) is not int or result not in (0, 1):
            _fail("action-body-normal-result-invalid")
        if "hp" in body:
            if result == 0:
                _fail("action-body-normal-loss-hp-invalid")
            _normal_hp(body["hp"], "action-body-normal-hp")
    elif action == "challenge_begin":
        stage, battle = body["stage_id"], body["battle_id"]
        if type(stage) is not int or stage not in _CHALLENGE_STAGES:
            _fail("action-body-challenge-stage-invalid")
        if not _uint(battle, positive=True, maximum=UINT64_MAX):
            _fail("action-body-battle-id-invalid")
        _refs(body["team"], "action-body-challenge-team")
        _affixes(body["affixes"], "action-body-challenge-affixes")
    elif action == "challenge_result":
        token, result = body["token"], body["result"]
        if not _sha256_hex(token) or type(result) is not int or result not in (0, 1):
            _fail("action-body-challenge-result-invalid")
        _normal_hp(body["hp"], "action-body-challenge-hp", allow_empty=False)
        for key in ("battle_time", "total_hitted_num"):
            if key in body and not _uint(body[key]):
                _fail("action-body-score-metric-invalid")


def _validate_intent(tx: Any) -> None:
    if type(tx) is not dict or set(tx) != _TX_FIELDS:
        _fail("intent-invalid")
    if type(tx["kind"]) is not str or tx["kind"] not in TRANSACTION_KINDS:
        _fail("intent-kind-invalid")
    if type(tx["target_id"]) is not int or tx["target_id"] != TARGET_ID:
        _fail("intent-target-invalid")
    if type(tx["items"]) is not list or tx["items"]:
        _fail("intent-items-must-be-empty")
    if not _uint(tx["timestamp"], positive=True):
        _fail("intent-timestamp-invalid")
    request = tx["request"]
    if type(request) is not dict or set(request) != _REQUEST_FIELDS:
        _fail("intent-request-invalid")
    _action_body(request["action"], request["body"])
    context = _context(request["context"])
    if context["initial_time"] > tx["timestamp"]:
        _fail("intent-before-initial-time")
    for key in ("before_sha256", "after_sha256", "effect_sha256"):
        if not _sha256_hex(request[key]):
            _fail("intent-sha-invalid-" + key)
    _bounded(tx, "intent")


def validate_intent(tx: Any) -> None:
    """Validate the strict finite transaction envelope without applying it."""
    _validate_intent(tx)


validate_transaction = validate_intent


def allowed_targets(values: dict[Any, Any] | None = None) -> dict[str, set[int]]:
    if values is not None and type(values) is not dict:
        _fail("values-invalid")
    return {"hodur_v1": {TARGET_ID}}


def _task_lower_bounds(state: dict[str, Any]) -> list[dict[str, int]]:
    historical = {
        stage
        for chapter in _NORMAL_CHAPTERS
        for stage in state["normal"][str(chapter)]["clears"]
    }
    result = []
    for task in _TASKS:
        parameters = task.get("additional_parameter")
        if (task.get("condition") == 400004 and task.get("need") == 1 and type(parameters) is list
                and len(parameters) == 1 and _is_int(parameters[0]) and str(parameters[0]) in historical):
            result.append({"task_id": task["id"], "progress": 1})
    return result


def _validate_engine_effect(effect: Any, state: dict[str, Any], action: str) -> None:
    if type(effect) is not dict or set(effect) != _ENGINE_EFFECT_FIELDS:
        _fail("engine-effect-invalid")
    if effect["action"] != action or type(effect["action"]) is not str:
        _fail("engine-effect-action-invalid")
    if effect["changed"] is not True:
        _fail("engine-effect-noop")
    expected_tasks = _task_lower_bounds(state)
    if effect["task_lower_bounds"] != expected_tasks:
        _fail("engine-effect-task-lower-bounds-invalid")
    if effect["pending_token"] is not None and not _sha256_hex(effect["pending_token"]):
        _fail("engine-effect-pending-token-invalid")
    if action in {"normal_begin", "challenge_begin"}:
        pending = state["pending"]
        if pending is None or effect["pending_token"] != pending["token"]:
            _fail("engine-effect-pending-token-mismatch")
    elif effect["pending_token"] is not None:
        _fail("engine-effect-unexpected-pending-token")

    response = effect["response"]
    if action == "normal_select":
        if (type(response) is not dict or set(response) != {"result", "round"}
                or type(response["result"]) is not int or response["result"] != 0
                or not _uint(response["round"], positive=True)):
            _fail("engine-effect-normal-select-response-invalid")
    elif action in {"normal_reset", "challenge_settle"}:
        if type(response) is not dict or response != {"result": 0}:
            _fail("engine-effect-simple-response-invalid")
    elif response is not None:
        _fail("engine-effect-unexpected-response")

    push = effect["push_89421"]
    if push is not None:
        if type(push) is not dict or push != engine.render(state):
            _fail("engine-effect-native-push-invalid")
    if action in {"normal_select", "normal_reset", "challenge_settle"} and push is not None:
        _fail("engine-effect-unexpected-native-push")
    if action in {"challenge_begin", "challenge_result"} and push is None:
        _fail("engine-effect-required-native-push-missing")
    if action == "normal_result" and not (push is None or push == engine.render(state)):
        _fail("engine-effect-normal-push-invalid")
    _bounded(effect, "engine-effect")


def _validate_effects(effects: Any, *, state: dict[str, Any] | None = None) -> None:
    if type(effects) is not dict or set(effects) != _EFFECT_FIELDS:
        _fail("effects-invalid")
    if type(effects["action"]) is not str or effects["action"] not in _ACTIONS:
        _fail("effects-action-invalid")
    if effects["changed"] is not True:
        _fail("effects-changed-invalid")
    for name in ("before_sha256", "after_sha256", "context_sha256"):
        if not _sha256_hex(effects[name]):
            _fail("effects-sha-invalid-" + name)
    context = _context(effects["context"])
    if _sha256(context) != effects["context_sha256"]:
        _fail("effects-context-hash-invalid")
    if type(effects["items"]) is not list or effects["items"]:
        _fail("effects-items-must-be-empty")
    if state is None:
        _fail("effects-state-required")
    engine.validate(state)
    _validate_engine_effect(effects["engine_effect"], state, effects["action"])
    if effects["after_sha256"] != _sha256(state):
        _fail("effects-after-state-mismatch")
    if effects["context"]["save_id"] != state["save_id"] or effects["context"]["origin"] != state["origin"]:
        _fail("effects-context-state-mismatch")
    _bounded(effects, "effects")


def _check_adapter_inputs(own: Any, values: Any, balances: Any, sources: Any) -> None:
    if any(type(value) is not dict for value in (own, values, balances, sources)):
        _fail("adapter-inputs-must-be-maps")
    if len({id(own), id(values), id(balances), id(sources)}) != 4:
        _fail("adapter-input-maps-aliased")


class Projector:
    """Finite detached projector for the original Hodur 89421 provider."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: dict[Any, Any]) -> None:
        if type(values) is not dict:
            _fail("values-invalid")
        self._provider = _read_provider(values)
        # A captured 89421 snapshot establishes captured origin even if a
        # stale internal fresh marker is also present in the adapter map.
        self._fresh = _trusted_fresh(values) and self._provider is None
        self._state: dict[str, Any] | None = None
        self._effects: dict[str, Any] = {}
        self._changed = False
        self.validate_current()

    def validate_current(self) -> None:
        if set(vars(self)) != _PROJECTOR_FIELDS:
            _fail("projector-attrs-invalid")
        if type(self._fresh) is not bool or type(self._changed) is not bool:
            _fail("projector-flags-invalid")
        if self._provider is not None:
            if type(self._provider) is not dict:
                _fail("provider-invalid")
            _bounded(self._provider, "provider")
        if type(self._effects) is not dict:
            _fail("effects-invalid")

        if self._state is None:
            if self._changed or self._effects:
                _fail("cold-projector-dirty")
            if self._fresh and self._provider is not None:
                _fail("fresh-provider-source-mismatch")
            if self._provider is not None:
                try:
                    engine.init(_DUMMY_SAVE_ID, 1, origin="captured", captured=self._provider)
                except (TypeError, ValueError) as exc:
                    _fail("provider-capture-invalid:" + str(exc))
            return

        engine.validate(self._state)
        canonical = self._state
        if self._fresh != (canonical["origin"] == "fresh"):
            _fail("state-origin-fresh-flag-mismatch")
        if self._provider is None or self._provider != engine.render(canonical):
            _fail("provider-state-mismatch")
        if self._changed is not True:
            _fail("materialized-projector-not-changed")
        _validate_effects(self._effects, state=canonical)

    def _initial_state(self, context: dict[str, Any]) -> dict[str, Any]:
        _origin_compatible(self, context)
        return _seed_state(context["save_id"], context["initial_time"], context["origin"], self._provider)

    def current(
        self,
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
        now: int,
    ) -> dict[str, Any]:
        self.validate_current()
        if not _uint(now, positive=True):
            _fail("now-invalid")
        if type(values) is not dict or type(balances) is not dict or type(sources) is not dict:
            _fail("current-inputs-invalid")
        context = _live_context(values)
        if self._state is None:
            if context["initial_time"] > now:
                _fail("current-before-initial-time")
            return deepcopy(self._initial_state(context))
        engine.validate(self._state)
        canonical = self._state
        if canonical["save_id"] != context["save_id"]:
            _fail("save-id-mismatch")
        if canonical["origin"] != context["origin"]:
            _fail("origin-state-mismatch")
        return deepcopy(canonical)

    def _before_state(self, tx: dict[str, Any], live_context: dict[str, Any]) -> dict[str, Any]:
        frozen = tx["request"]["context"]
        if live_context["save_id"] != frozen["save_id"]:
            _fail("save-id-mismatch")
        if self._state is not None:
            engine.validate(self._state)
            canonical = self._state
            if canonical["save_id"] != live_context["save_id"]:
                _fail("save-id-mismatch")
            if canonical["origin"] != frozen["origin"]:
                _fail("origin-state-mismatch")
            return canonical
        _origin_compatible(self, frozen)
        if frozen["initial_time"] > tx["timestamp"]:
            _fail("intent-before-initial-time")
        return self._initial_state(frozen)

    def _run_transaction(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        self.validate_current()
        _validate_intent(tx)
        _check_adapter_inputs(own, values, balances, sources)
        live_context = _live_context(values)
        before = self._before_state(tx, live_context)
        request = tx["request"]
        frozen_context = request["context"]
        if _sha256(before) != request["before_sha256"]:
            _fail("before-hash-mismatch")

        after, engine_effect = engine.apply(before, request["action"], deepcopy(request["body"]), tx["timestamp"])
        engine.validate(after)
        if engine_effect["changed"] is not True:
            _fail("engine-noop")
        effects = {
            "action": request["action"],
            "changed": True,
            "before_sha256": _sha256(before),
            "after_sha256": _sha256(after),
            "context_sha256": _sha256(frozen_context),
            "context": deepcopy(frozen_context),
            "engine_effect": deepcopy(engine_effect),
            "items": [],
        }
        _validate_effects(effects, state=after)
        if effects["after_sha256"] != request["after_sha256"]:
            _fail("after-hash-mismatch")
        if _sha256(effects) != request["effect_sha256"]:
            _fail("effect-hash-mismatch")
        if tx["items"] != effects["items"]:
            _fail("intent-items-mismatch")

        trial = deepcopy(self)
        trial._state = after
        trial._provider = engine.render(after)
        trial._effects = effects
        trial._changed = True
        trial.validate_current()
        return trial, deepcopy(balances), deepcopy(sources)

    def preview(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        return self._run_transaction(tx, own, values, balances, sources)

    def apply(
        self,
        tx: dict[str, Any],
        own: dict[str, Any],
        values: dict[Any, Any],
        balances: dict[int, int],
        sources: dict[int, int],
    ) -> list[Any]:
        trial, _balances, _sources = self._run_transaction(tx, own, values, balances, sources)
        self._provider = trial._provider
        self._fresh = trial._fresh
        self._state = trial._state
        self._effects = trial._effects
        self._changed = trial._changed
        return []

    def private_state_dto(self) -> dict[str, Any] | None:
        self.validate_current()
        return None if self._state is None else deepcopy(self._state)

    def private_response_dto(self) -> dict[str, Any]:
        self.validate_current()
        dto = {"effects": deepcopy(self._effects), "changed": self._changed, "state": self.private_state_dto()}
        _bounded(dto, "private-response-dto")
        return dto

    def last_effects(self) -> dict[str, Any]:
        self.validate_current()
        return deepcopy(self._effects)

    def changed(self) -> bool:
        self.validate_current()
        return self._changed

    def _merge(self, values: dict[Any, Any]) -> dict[Any, Any]:
        if type(values) is not dict:
            _fail("render-values-invalid")
        self.validate_current()
        if self._state is None:
            if self._provider is not None and values.get(PROVIDER_COMMAND) != self._provider:
                values[PROVIDER_COMMAND] = deepcopy(self._provider)
            return values
        values[PROVIDER_COMMAND] = engine.render(self._state)
        return values

    def render_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)

    def replay_into(self, values: dict[Any, Any]) -> dict[Any, Any]:
        return self._merge(values)


def make_intent(
    projector: Projector,
    action: str,
    body: dict[str, Any],
    now: int,
    own: dict[str, Any],
    values: dict[Any, Any],
    balances: dict[int, int],
    sources: dict[int, int],
) -> dict[str, Any]:
    if type(projector) is not Projector:
        _fail("projector-invalid")
    projector.validate_current()
    if not _uint(now, positive=True):
        _fail("now-invalid")
    _action_body(action, body)
    _check_adapter_inputs(own, values, balances, sources)
    context = _live_context(values)
    if context["initial_time"] > now:
        _fail("make-intent-before-initial-time")
    if projector._state is None:
        _origin_compatible(projector, context)
        before = projector._initial_state(context)
    else:
        engine.validate(projector._state)
        canonical = projector._state
        if canonical["save_id"] != context["save_id"]:
            _fail("save-id-mismatch")
        if canonical["origin"] != context["origin"]:
            _fail("origin-state-mismatch")
        before = canonical
    after, engine_effect = engine.apply(before, action, deepcopy(body), now)
    engine.validate(after)
    effects = {
        "action": action,
        "changed": True,
        "before_sha256": _sha256(before),
        "after_sha256": _sha256(after),
        "context_sha256": _sha256(context),
        "context": deepcopy(context),
        "engine_effect": deepcopy(engine_effect),
        "items": [],
    }
    _validate_effects(effects, state=after)
    tx = {
        "kind": "hodur_v1",
        "target_id": TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": {
            "action": action,
            "body": deepcopy(body),
            "context": deepcopy(context),
            "before_sha256": effects["before_sha256"],
            "after_sha256": effects["after_sha256"],
            "effect_sha256": _sha256(effects),
        },
    }
    _validate_intent(tx)
    return deepcopy(tx)


__all__ = [
    "ACTIONS",
    "DEPENDENCY_PROVIDER_COMMANDS",
    "ENGINE_RULES_SHA256",
    "EXTRA_PROVIDER_COMMANDS",
    "MAX_STATE_BYTES",
    "NO_TASK_EFFECT",
    "PROVIDER_COMMAND",
    "Projector",
    "REPLAY_KEY",
    "RENDER_LAST",
    "RPC_SPECS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "TARGET_ID",
    "TRANSACTION_KINDS",
    "allowed_targets",
    "make_intent",
    "validate_intent",
    "validate_transaction",
]
