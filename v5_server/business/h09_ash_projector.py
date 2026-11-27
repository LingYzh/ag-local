"""Detached finite Projector bridge for the Ash shooting activity (3639701 / type 89).

Connects pure reducer state transitions in ``v5_server.business.h09_ash`` to the
role transaction protocol without registering RPCs, reading clocks/RNG/history,
writing SQL, mutating ``own``/``60201``, or emitting task side effects.  Permanent
item 79 currency grants route strictly through ``h08_item_grants.grant_rewards``
on a ``preview_values_with_balances`` projection, while outer root adapters own
``BattleSessions``, task observers, receipts, and CAS commits.
"""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any
from uuid import UUID

from v5_server.business import h08_item_grants as grants
from v5_server.business import h09_ash as engine
from v5_server.business import h09_ash_data
from v5_server.business.h07_gear_rpc import preview_values_with_balances

PROVIDER_COMMAND = 68181
NOTICES_PROVIDER_COMMAND = 12119
REPLAY_KEY = (68181, "ash-v1")
TRANSACTION_KINDS = frozenset({"ash_v1"})
RPC_SPECS: dict[int, Any] = {}
NO_TASK_EFFECT = True
RENDER_LAST = True
DEPENDENCY_PROVIDER_COMMANDS = (12119, 15009)
EXTRA_PROVIDER_COMMANDS = (12119,)

INT32_MAX = 0x7FFFFFFF
UINT32_MAX = engine.UINT32_MAX
UINT64_MAX = engine.UINT64_MAX
MAX_STATE_BYTES = 128 * 1024

ACTION_BEGIN = "begin"
ACTION_SETTLE = "settle"
ACTION_NOTICE = "notice"
ACTIONS = frozenset((ACTION_BEGIN, ACTION_SETTLE, ACTION_NOTICE))

ACTIVITY_ID = engine.ACTIVITY_ID
HERO_REF_ID = engine.HERO_REF_ID
FILM_ITEM_ID = engine.FILM_ITEM_ID
FILM_PROVIDER_COMMAND = engine.FILM_WALLET_PROVIDER

_CONTEXT_KEY = -68
_FRESH_POLICY_VERSION = 10
_CONTEXT_FIELDS = frozenset(("version", "save_id", "receipt_stages"))
_TX_FIELDS = frozenset(("kind", "target_id", "items", "timestamp", "request"))
_REQUEST_FIELDS = frozenset(
    (
        "action",
        "body",
        "context",
        "before_sha256",
        "after_sha256",
        "effect_sha256",
    )
)
_EFFECT_FIELDS = frozenset(
    (
        "action",
        "changed",
        "before_sha256",
        "after_sha256",
        "context_sha256",
        "rewards",
        "items",
        "first_receipts",
        "notifications",
        "film_after",
    )
)
_PROJECTOR_FIELDS = frozenset(
    (
        "_provider",
        "_notices_provider",
        "_fresh",
        "_state",
        "_provider_updates",
        "_effects",
        "_changed",
    )
)
_KNOWN_ASH_NOTICES = frozenset(engine.NOTICES)
_NORMAL_STAGE_IDS = engine.NORMAL_STAGE_IDS
_WALLET_OTHER_COMMANDS = (17009,)


def _fail(code: str) -> None:
    raise ValueError("ash-" + code)


def _canonical_sha256(document: Any) -> str:
    payload = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return sha256(payload.encode("ascii")).hexdigest()


RULES_DOCUMENT: dict[str, Any] = {
    "format": 1,
    "kind": "ash_v1",
    "target_id": ACTIVITY_ID,
    "provider_command": PROVIDER_COMMAND,
    "notices_provider_command": NOTICES_PROVIDER_COMMAND,
    "replay_key": list(REPLAY_KEY),
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "no_task_effect": NO_TASK_EFFECT,
    "render_last": RENDER_LAST,
    "data_sha256": h09_ash_data.DATA_SHA256,
    "engine_rules_sha256": engine.RULES_SHA256,
    "actions": sorted(ACTIONS),
    "allowed_targets_policy": {
        "returned": {"ash_v1": [ACTIVITY_ID]},
        "eligibility_owned_by_root_adapter": True,
    },
    "fresh_policy": {
        "marker_key": 0,
        "marker_shape": {"fresh_policy_version": _FRESH_POLICY_VERSION},
        "missing_legacy_allowed_when_provider_absent_and_not_fresh": True,
    },
    "context_contract": {
        "server_only_key": _CONTEXT_KEY,
        "exact_keys": sorted(_CONTEXT_FIELDS),
        "version": 1,
        "receipt_stages_policy": "strictly_ascending_at_most_12_normal_logical_ids",
        "wire_context_forbidden": True,
        "history_view_forbidden": True,
        "durable_replay_uses_frozen_event_context_receipts": True,
    },
    "wallet_contract": {
        "item_id": FILM_ITEM_ID,
        "item_type": engine.FILM_ITEM_TYPE,
        "wallet_provider": FILM_PROVIDER_COMMAND,
        "max_balance": INT32_MAX,
        "missing_item_treated_as_zero": True,
        "grant_route": "h08_item_grants.grant_rewards_on_preview_values_with_balances",
        "no_seed_balance_reinjection": True,
        "no_permanent_hero_614201_grant": True,
        "no_60201_or_task_mutation": True,
    },
    "notices_contract": {
        "command": NOTICES_PROVIDER_COMMAND,
        "preserve_global_non_ash_momotalk_ids": True,
        "initial_filters_to_known_ash_ids_only": True,
        "provider_updates_only_on_notice_state_change": True,
        "duplicate_notice_is_noop_with_changed_false": True,
    },
    "effects_shape": {
        "exact_keys": sorted(_EFFECT_FIELDS),
        "notification_entry_keys": ["cmd", "schema", "body"],
        "allowed_notification_commands": [68183],
        "items_equals_rewards": True,
    },
    "max_state_bytes": MAX_STATE_BYTES,
}

RULES_SHA256: str = _canonical_sha256(RULES_DOCUMENT)


def _is_uint(value: Any, *, positive: bool = False, maximum: int = UINT32_MAX) -> bool:
    min_val = 1 if positive else 0
    return type(value) is int and min_val <= value <= maximum


def _is_hex64(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _require_uuid4(value: Any, code: str = "context-invalid") -> str:
    if type(value) is not str:
        _fail(code)
    try:
        parsed = UUID(value)
    except ValueError:
        _fail(code)
    if parsed.version != 4 or str(parsed) != value:
        _fail(code)
    return value


def _check_basic_tree(
    value: Any, *, label: str, max_bytes: int = MAX_STATE_BYTES
) -> None:
    active: set[int] = set()

    def walk(node: Any, depth: int) -> None:
        if depth > 64:
            _fail(f"{label}-invalid")
        typ = type(node)
        if typ in (type(None), bool, int, str):
            return
        if typ not in (list, dict):
            _fail(f"{label}-invalid")
        ident = id(node)
        if ident in active:
            _fail(f"{label}-invalid")
        active.add(ident)
        try:
            if typ is list:
                for item in node:
                    walk(item, depth + 1)
            else:
                for key, item in node.items():
                    if type(key) is not str:
                        _fail(f"{label}-invalid")
                    walk(item, depth + 1)
        finally:
            active.remove(ident)

    walk(value, 0)
    try:
        encoded = json.dumps(
            value, ensure_ascii=True, separators=(",", ":"), allow_nan=False
        ).encode("ascii")
    except (TypeError, ValueError, RecursionError):
        _fail(f"{label}-invalid")
    if len(encoded) > max_bytes:
        _fail(f"{label}-size")


def _is_fresh(values: Any) -> bool:
    zero = values.get(0) if type(values) is dict else None
    return (
        type(zero) is dict
        and set(zero) == {"fresh_policy_version"}
        and type(zero["fresh_policy_version"]) is int
        and zero["fresh_policy_version"] == _FRESH_POLICY_VERSION
    )


def _validate_context_dict(
    ctx: Any, *, code: str = "context-invalid"
) -> tuple[str, list[int]]:
    if (
        type(ctx) is not dict
        or set(ctx) != _CONTEXT_FIELDS
        or type(ctx["version"]) is not int
        or ctx["version"] != 1
    ):
        _fail(code)
    save_id = _require_uuid4(ctx["save_id"], code)
    raw_receipts = ctx["receipt_stages"]
    if type(raw_receipts) is not list or len(raw_receipts) > len(_NORMAL_STAGE_IDS):
        _fail(code)
    prev: int | None = None
    for stage_id in raw_receipts:
        if type(stage_id) is not int or stage_id not in _NORMAL_STAGE_IDS:
            _fail(code)
        if prev is not None and stage_id <= prev:
            _fail(code)
        prev = stage_id
    return save_id, list(raw_receipts)


def _context(values: Any) -> tuple[str, list[int]]:
    ctx = values.get(_CONTEXT_KEY) if type(values) is dict else None
    return _validate_context_dict(ctx, code="context-invalid")


def _parse_notices_provider(
    raw: Any, *, label: str = "notices-provider-invalid"
) -> dict[str, list[int]] | None:
    if raw is None:
        return None
    if type(raw) is not dict:
        _fail(label)
    for key in raw:
        if type(key) is not str:
            _fail(label)
    if not set(raw).issubset({"momotalk_list"}):
        _fail(label)
    raw_list = raw.get("momotalk_list", [])
    if type(raw_list) is not list:
        _fail(label)
    for item in raw_list:
        if not _is_uint(item):
            _fail(label)
    return deepcopy(raw)


def _filter_ash_notices(notices_provider: dict[str, Any] | None) -> dict[str, Any] | None:
    if notices_provider is None:
        return None
    raw_list = notices_provider.get("momotalk_list", [])
    return {
        "momotalk_list": [nid for nid in raw_list if nid in _KNOWN_ASH_NOTICES]
    }


def _merge_notices_provider(
    base_12119: dict[str, Any] | None, ash_notices: list[int]
) -> dict[str, list[int]]:
    raw_list = (
        base_12119.get("momotalk_list", [])
        if type(base_12119) is dict
        else []
    )
    non_ash = [nid for nid in raw_list if nid not in _KNOWN_ASH_NOTICES]
    return {"momotalk_list": [*non_ash, *ash_notices]}


def _wallet_value(
    values: Any, balances: Any, sources: Any, ident: int = FILM_ITEM_ID
) -> int:
    expected = grants.wallet_provider(ident)
    if expected != FILM_PROVIDER_COMMAND:
        _fail("wallet-source")
    if (
        type(values) is not dict
        or type(balances) is not dict
        or type(sources) is not dict
        or balances is sources
    ):
        _fail("wallet-source")
    if (ident in balances) != (ident in sources):
        _fail("wallet-source")
    if ident in sources and sources[ident] != expected:
        _fail("wallet-source")

    value = balances.get(ident, 0)
    if not _is_uint(value, maximum=INT32_MAX):
        _fail("wallet-balance-invalid")

    provider = values.get(expected)
    if type(provider) is not dict or type(provider.get("currency_list")) is not list:
        _fail(f"provider-{expected}-unavailable")

    for other_cmd in _WALLET_OTHER_COMMANDS:
        other_provider = values.get(other_cmd)
        if other_provider is not None:
            if (
                type(other_provider) is not dict
                or type(other_provider.get("material_list")) is not list
            ):
                _fail(f"provider-{other_cmd}-invalid")
            for row in other_provider["material_list"]:
                if type(row) is not dict or type(row.get("id")) is bool:
                    _fail("wallet-row-invalid")
                if type(row.get("id")) is int and row["id"] == ident:
                    _fail("wallet-source-conflict")

    matches: list[dict[str, Any]] = []
    for row in provider["currency_list"]:
        if type(row) is not dict or type(row.get("id")) is bool:
            _fail("wallet-row-invalid")
        if type(row.get("id")) is int and row["id"] == ident:
            matches.append(row)
    if len(matches) > 1:
        _fail("wallet-item-duplicate")
    if matches:
        row = matches[0]
        if (
            set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
            or not _is_uint(row.get("id"), positive=True)
            or not _is_uint(row.get("num"), maximum=INT32_MAX)
        ):
            _fail("wallet-row-invalid")
        if "time_valid" in row and (
            type(row["time_valid"]) is not int or row["time_valid"] != 0
        ):
            _fail("wallet-expiring")
        if row["num"] != 0 and ident not in balances:
            _fail("wallet-balance-missing")
        if row["num"] != value:
            _fail("wallet-provider-mismatch")
    elif value != 0:
        _fail("wallet-provider-mismatch")

    return value


def _validate_body_shape(action: str, body: Any) -> None:
    if type(body) is not dict or "context" in body:
        _fail("role-intent-invalid")
    if action == ACTION_BEGIN:
        if set(body) != set(engine.REQUEST_KEYS):
            _fail("role-intent-invalid")
        if (
            type(body["real_stage_id"]) is not int
            or type(body["activity_id"]) is not int
            or body["activity_id"] != ACTIVITY_ID
            or not _is_uint(body["bid"], positive=True, maximum=(1 << 52) - 1)
            or body["hero_ids"] != [HERO_REF_ID]
            or type(body["hero_ids"][0]) is not int
        ):
            _fail("role-intent-invalid")
        opts = body["opts"]
        if type(opts) is not list or len(opts) > 1:
            _fail("role-intent-invalid")
        if opts:
            row = opts[0]
            if (
                type(row) is not dict
                or set(row) != {"key", "value"}
                or type(row["key"]) is not int
                or row["key"] != 1
                or type(row["value"]) is not list
                or len(row["value"]) > 1
                or (row["value"] and type(row["value"][0]) is not int)
            ):
                _fail("role-intent-invalid")
    elif action == ACTION_SETTLE:
        if set(body) != {"identity", "report"}:
            _fail("role-intent-invalid")
        ident = body["identity"]
        if type(ident) is not dict or set(ident) != set(engine.PENDING_KEYS):
            _fail("role-intent-invalid")
        if (
            not _is_uint(ident["attempt"], positive=True, maximum=UINT64_MAX)
            or type(ident["logical_stage_id"]) is not int
            or type(ident["real_stage_id"]) is not int
            or type(ident["activity_id"]) is not int
            or ident["activity_id"] != ACTIVITY_ID
            or not _is_uint(ident["bid"], positive=True, maximum=(1 << 52) - 1)
            or ident["hero_ids"] != [HERO_REF_ID]
            or type(ident["hero_ids"][0]) is not int
        ):
            _fail("role-intent-invalid")
        opts = ident["opts"]
        if type(opts) is not list or len(opts) > 1:
            _fail("role-intent-invalid")
        if opts:
            row = opts[0]
            if (
                type(row) is not dict
                or set(row) != {"key", "value"}
                or type(row["key"]) is not int
                or row["key"] != 1
                or type(row["value"]) is not list
                or len(row["value"]) > 1
                or (row["value"] and type(row["value"][0]) is not int)
            ):
                _fail("role-intent-invalid")
        rep = body["report"]
        if type(rep) is not dict or set(rep) != set(engine.REPORT_KEYS):
            _fail("role-intent-invalid")
        if (
            type(rep["outcome"]) is not int
            or rep["outcome"] not in (1, 3)
            or not _is_uint(rep["elapsed_ms"])
        ):
            _fail("role-intent-invalid")
        if rep["enemy_dead_num"] is not None and not _is_uint(rep["enemy_dead_num"]):
            _fail("role-intent-invalid")
    elif action == ACTION_NOTICE:
        if (
            set(body) != {"notice_id"}
            or type(body["notice_id"]) is not int
            or body["notice_id"] not in _KNOWN_ASH_NOTICES
        ):
            _fail("role-intent-invalid")
    else:
        _fail("role-intent-invalid")


def allowed_targets(values: Any = None) -> dict[str, set[int]]:
    """Return unconditional finite Ash target capability; root restricts eligibility."""
    return {"ash_v1": {ACTIVITY_ID}}


def validate_intent(tx: Any) -> None:
    """Strictly validate the role transaction envelope and Ash request tree."""
    if (
        type(tx) is not dict
        or set(tx) != _TX_FIELDS
        or type(tx.get("kind")) is not str
        or tx["kind"] not in TRANSACTION_KINDS
        or type(tx.get("target_id")) is not int
        or tx["target_id"] != ACTIVITY_ID
        or type(tx.get("items")) is not list
        or tx["items"] != []
        or not _is_uint(tx.get("timestamp"), positive=True)
    ):
        _fail("role-intent-invalid")
    req = tx["request"]
    if type(req) is not dict or set(req) != _REQUEST_FIELDS:
        _fail("role-intent-invalid")
    action = req["action"]
    if type(action) is not str or action not in ACTIONS:
        _fail("role-intent-invalid")
    if (
        not _is_hex64(req["before_sha256"])
        or not _is_hex64(req["after_sha256"])
        or not _is_hex64(req["effect_sha256"])
    ):
        _fail("role-intent-invalid")
    _validate_context_dict(req["context"], code="role-intent-invalid")
    _validate_body_shape(action, req["body"])
    _check_basic_tree(tx, label="role-intent")


validate_transaction = validate_intent


def _normalize_notifications(
    raw_notifications: list[tuple[int, str, dict[str, Any]]],
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for entry in raw_notifications:
        if type(entry) is not tuple or len(entry) != 3:
            _fail("notification-invalid")
        cmd, schema, body = entry
        if (
            type(cmd) is not int
            or cmd != 68183
            or type(schema) is not str
            or schema != "p68_pb.sc_68183"
            or type(body) is not dict
        ):
            _fail("notification-invalid")
        normalized.append({"cmd": cmd, "schema": schema, "body": deepcopy(body)})
    return normalized


def _execute_action(
    before: dict[str, Any],
    action: str,
    body: dict[str, Any],
    timestamp: int,
    film: int,
    *,
    context: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], str, str, str]:
    before_sha256 = _canonical_sha256(before)
    context_sha256 = _canonical_sha256(context)
    receipt_stages = context["receipt_stages"]
    if action == ACTION_BEGIN:
        after = engine.begin(before, body, timestamp, film)
        raw_effects = {
            "rewards": [],
            "first_receipts": [],
            "notifications": [],
            "film_after": film,
        }
    elif action == ACTION_SETTLE:
        after, raw_effects = engine.settle(
            before,
            body["identity"],
            body["report"],
            timestamp,
            film,
            receipt_stages=tuple(receipt_stages),
        )
    elif action == ACTION_NOTICE:
        after, raw_effects = engine.read_notice(
            before, body["notice_id"], timestamp, film
        )
    else:
        _fail("role-intent-invalid")

    after_sha256 = _canonical_sha256(after)
    changed = before != after
    rewards = deepcopy(raw_effects["rewards"])
    effects = {
        "action": action,
        "changed": changed,
        "before_sha256": before_sha256,
        "after_sha256": after_sha256,
        "context_sha256": context_sha256,
        "rewards": rewards,
        "items": deepcopy(rewards),
        "first_receipts": deepcopy(raw_effects["first_receipts"]),
        "notifications": _normalize_notifications(raw_effects["notifications"]),
        "film_after": raw_effects["film_after"],
    }
    effect_sha256 = _canonical_sha256(effects)
    return after, effects, before_sha256, after_sha256, effect_sha256


def _validate_effects(effects: Any, state: dict[str, Any]) -> None:
    if type(effects) is not dict or set(effects) != _EFFECT_FIELDS:
        _fail("state-invalid")
    if (
        type(effects["action"]) is not str
        or effects["action"] not in ACTIONS
        or type(effects["changed"]) is not bool
        or not _is_hex64(effects["before_sha256"])
        or not _is_hex64(effects["after_sha256"])
        or not _is_hex64(effects["context_sha256"])
        or effects["after_sha256"] != _canonical_sha256(state)
        or effects["items"] != effects["rewards"]
        or not _is_uint(effects["film_after"], maximum=INT32_MAX)
    ):
        _fail("state-invalid")
    if type(effects["rewards"]) is not list or type(effects["first_receipts"]) is not list:
        _fail("state-invalid")
    if type(effects["notifications"]) is not list:
        _fail("state-invalid")
    for note in effects["notifications"]:
        if (
            type(note) is not dict
            or set(note) != {"cmd", "schema", "body"}
            or type(note["cmd"]) is not int
            or note["cmd"] != 68183
            or type(note["schema"]) is not str
            or note["schema"] != "p68_pb.sc_68183"
            or type(note["body"]) is not dict
        ):
            _fail("state-invalid")


class Projector:
    """Finite detached Ash projector for the existing role transaction engine."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: Any) -> None:
        if type(values) is not dict:
            _fail("provider-unavailable")
        self._fresh: bool = _is_fresh(values)
        raw_68181 = values.get(PROVIDER_COMMAND)
        if raw_68181 is not None and type(raw_68181) is not dict:
            _fail("provider-invalid")
        raw_12119 = _parse_notices_provider(values.get(NOTICES_PROVIDER_COMMAND))
        self._provider: dict[str, Any] | None = (
            deepcopy(raw_68181) if raw_68181 is not None else None
        )
        self._notices_provider: dict[str, list[int]] | None = raw_12119
        self._state: dict[str, Any] | None = None
        self._provider_updates: dict[int, dict[str, Any]] = {}
        self._effects: dict[str, Any] = {}
        self._changed: bool = False
        self.validate_current()

    def validate_current(self) -> None:
        actual = vars(self)
        if set(actual) != _PROJECTOR_FIELDS:
            _fail("state-invalid")
        if type(self._fresh) is not bool or type(self._changed) is not bool:
            _fail("state-invalid")
        if type(self._provider_updates) is not dict:
            _fail("state-invalid")

        if self._provider is not None:
            if type(self._provider) is not dict:
                _fail("state-invalid")
            _check_basic_tree(self._provider, label="state")
        if self._notices_provider is not None:
            _parse_notices_provider(self._notices_provider, label="state")
            _check_basic_tree(self._notices_provider, label="state")

        if self._state is None:
            if (
                self._provider_updates != {}
                or self._effects != {}
                or self._changed is not False
            ):
                _fail("state-invalid")
            return

        _check_basic_tree(self._state, label="state")
        _check_basic_tree(self._effects, label="state")
        canonical = engine.validate(self._state)
        if canonical != self._state:
            _fail("state-invalid")
        rendered_68181 = engine.render(canonical)
        if self._provider != rendered_68181:
            _fail("state-invalid")
        _validate_effects(self._effects, canonical)

        if self._provider_updates:
            if set(self._provider_updates) != {NOTICES_PROVIDER_COMMAND}:
                _fail("state-invalid")
            if self._effects["action"] != ACTION_NOTICE or not self._changed:
                _fail("state-invalid")
            raw_update = self._provider_updates[NOTICES_PROVIDER_COMMAND]
            _check_basic_tree(raw_update, label="state")
            updated_12119 = _parse_notices_provider(raw_update, label="state")
            if updated_12119 is None or [
                nid for nid in updated_12119.get("momotalk_list", [])
                if nid in _KNOWN_ASH_NOTICES
            ] != canonical["notices"]:
                _fail("state-invalid")

    def current(
        self,
        values: Any,
        balances: Any,
        sources: Any,
        now: Any,
    ) -> dict[str, Any]:
        self.validate_current()
        if not _is_uint(now, positive=True):
            _fail("timestamp-invalid")
        save_id, _receipt_stages = _context(values)
        _wallet_value(values, balances, sources, FILM_ITEM_ID)

        if self._state is None:
            filtered_notices = _filter_ash_notices(self._notices_provider)
            return engine.initial(
                save_id,
                now,
                provider=self._provider,
                fresh=self._fresh,
                notices=filtered_notices,
            )
        if self._state["save_id"] != save_id:
            _fail("save-mismatch")
        return deepcopy(self._state)

    def _apply(
        self,
        tx: Any,
        own: Any,
        values: Any,
        balances: Any,
        sources: Any,
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        validate_intent(tx)
        if type(own) is not dict:
            _fail("owned-invalid")
        if (
            type(values) is not dict
            or type(balances) is not dict
            or type(sources) is not dict
            or balances is sources
        ):
            _fail("wallet-source")

        ts = tx["timestamp"]
        before = self.current(values, balances, sources, ts)
        req = tx["request"]
        event_save_id, event_receipt_stages = _validate_context_dict(
            req["context"], code="context-invalid"
        )
        if event_save_id != before["save_id"]:
            _fail("save-mismatch")
        if req["before_sha256"] != _canonical_sha256(before):
            _fail("stale-state")

        film = _wallet_value(values, balances, sources, FILM_ITEM_ID)
        action = req["action"]
        event_context = {
            "version": 1,
            "save_id": event_save_id,
            "receipt_stages": event_receipt_stages,
        }
        after, effects, _before_sha, actual_after_sha, actual_effect_sha = (
            _execute_action(
                before,
                action,
                req["body"],
                ts,
                film,
                context=event_context,
            )
        )
        if (
            actual_after_sha != req["after_sha256"]
            or actual_effect_sha != req["effect_sha256"]
        ):
            _fail("intent-tamper")

        next_balances = dict(balances)
        next_sources = dict(sources)
        rewards = effects["rewards"]
        if rewards:
            if action != ACTION_SETTLE or not effects["changed"]:
                _fail("wallet-reward-invalid")
            if len(rewards) != 1 or rewards[0].get("id") != FILM_ITEM_ID:
                _fail("wallet-reward-invalid")
            gain = rewards[0].get("num")
            if not _is_uint(gain, positive=True, maximum=INT32_MAX):
                _fail("wallet-reward-invalid")
            if film > INT32_MAX - gain:
                _fail("wallet-overflow")

            projected = preview_values_with_balances(
                values, next_balances, next_sources
            )
            result = grants.grant_rewards(own, projected, rewards, ts)
            if result.own != own:
                _fail("unexpected-account-hero-grant")
            if result.provider_updates or result.notifications:
                _fail("unexpected-provider-update")
            if (
                set(result.wallet_rewards) != {FILM_ITEM_ID}
                or result.wallet_sources != {FILM_ITEM_ID: FILM_PROVIDER_COMMAND}
                or result.wallet_rewards[FILM_ITEM_ID] != gain
            ):
                _fail("wallet-source")
            current_film = _wallet_value(
                projected, next_balances, next_sources, FILM_ITEM_ID
            )
            if current_film > INT32_MAX - gain or current_film + gain != effects["film_after"]:
                _fail("wallet-overflow")
            next_balances[FILM_ITEM_ID] = current_film + gain
            next_sources[FILM_ITEM_ID] = FILM_PROVIDER_COMMAND

        updates: dict[int, dict[str, Any]] = {}
        if action == ACTION_NOTICE and effects["changed"]:
            incoming_12119 = _parse_notices_provider(
                values.get(NOTICES_PROVIDER_COMMAND)
            )
            base_12119 = (
                incoming_12119
                if incoming_12119 is not None
                else self._notices_provider
            )
            updates[NOTICES_PROVIDER_COMMAND] = _merge_notices_provider(
                base_12119, after["notices"]
            )

        trial = deepcopy(self)
        trial._state = after
        trial._provider = engine.render(after)
        trial._provider_updates = updates
        trial._effects = effects
        trial._changed = bool(effects["changed"])
        trial.validate_current()
        return trial, next_balances, next_sources

    def preview(
        self,
        tx: Any,
        own: Any,
        values: Any,
        balances: Any,
        sources: Any,
    ) -> tuple[Projector, dict[int, int], dict[int, int]]:
        return self._apply(tx, own, values, balances, sources)

    def apply(
        self,
        tx: Any,
        own: Any,
        values: Any,
        balances: Any,
        sources: Any,
    ) -> list[dict[str, int]]:
        trial, next_balances, next_sources = self._apply(
            tx, own, values, balances, sources
        )
        self.__dict__.update(trial.__dict__)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return deepcopy(self._effects["items"])

    def private_response_dto(self) -> dict[str, Any]:
        self.validate_current()
        return {
            "effects": deepcopy(self._effects),
            "changed": self._changed,
            "state": deepcopy(self._state),
        }

    def private_state_dto(self) -> dict[str, Any] | None:
        self.validate_current()
        return deepcopy(self._state)

    def _merge(self, values: Any, *, detached: bool) -> dict[Any, Any]:
        self.validate_current()
        if type(values) is not dict:
            _fail("render-invalid")
        if self._state is None:
            if (
                values.get(PROVIDER_COMMAND) is None
                and self._provider is not None
            ):
                values[PROVIDER_COMMAND] = (
                    deepcopy(self._provider) if detached else self._provider
                )
            if (
                values.get(NOTICES_PROVIDER_COMMAND) is None
                and self._notices_provider is not None
            ):
                values[NOTICES_PROVIDER_COMMAND] = (
                    deepcopy(self._notices_provider)
                    if detached
                    else self._notices_provider
                )
            return values

        rendered_68181 = engine.render(self._state)
        incoming_12119 = _parse_notices_provider(
            values.get(NOTICES_PROVIDER_COMMAND), label="render-invalid"
        )
        base_12119 = (
            incoming_12119
            if incoming_12119 is not None
            else self._notices_provider
        )
        rendered_12119 = _merge_notices_provider(
            base_12119, self._state["notices"]
        )
        values[PROVIDER_COMMAND] = (
            deepcopy(rendered_68181) if detached else rendered_68181
        )
        values[NOTICES_PROVIDER_COMMAND] = (
            deepcopy(rendered_12119) if detached else rendered_12119
        )
        return values

    def render_into(self, values: Any) -> dict[Any, Any]:
        return self._merge(values, detached=True)

    def replay_into(self, values: Any) -> dict[Any, Any]:
        return self._merge(values, detached=False)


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
    """Construct, digest, and preview-verify a durable ash_v1 role transaction."""
    if type(projector) is not Projector or type(action) is not str or action not in ACTIONS:
        _fail("role-intent-invalid")
    if not _is_uint(now, positive=True):
        _fail("timestamp-invalid")
    _validate_body_shape(action, body)
    if type(own) is not dict:
        _fail("owned-invalid")

    ctx_save_id, ctx_receipt_stages = _context(values)
    before = projector.current(values, balances, sources, now)
    if before["save_id"] != ctx_save_id:
        _fail("save-mismatch")
    film = _wallet_value(values, balances, sources, FILM_ITEM_ID)

    event_context = {
        "version": 1,
        "save_id": ctx_save_id,
        "receipt_stages": list(ctx_receipt_stages),
    }
    _after, _effects, before_sha256, after_sha256, effect_sha256 = _execute_action(
        before,
        action,
        body,
        now,
        film,
        context=event_context,
    )
    tx: dict[str, Any] = {
        "kind": "ash_v1",
        "target_id": ACTIVITY_ID,
        "items": [],
        "timestamp": now,
        "request": {
            "action": action,
            "body": deepcopy(body),
            "context": event_context,
            "before_sha256": before_sha256,
            "after_sha256": after_sha256,
            "effect_sha256": effect_sha256,
        },
    }
    validate_intent(tx)
    projector.preview(tx, own, values, balances, sources)
    return tx


__all__ = [
    "ACTIONS",
    "ACTION_BEGIN",
    "ACTION_NOTICE",
    "ACTION_SETTLE",
    "ACTIVITY_ID",
    "DEPENDENCY_PROVIDER_COMMANDS",
    "EXTRA_PROVIDER_COMMANDS",
    "FILM_ITEM_ID",
    "FILM_PROVIDER_COMMAND",
    "HERO_REF_ID",
    "MAX_STATE_BYTES",
    "NOTICES_PROVIDER_COMMAND",
    "NO_TASK_EFFECT",
    "PROVIDER_COMMAND",
    "Projector",
    "RENDER_LAST",
    "REPLAY_KEY",
    "RPC_SPECS",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "TRANSACTION_KINDS",
    "allowed_targets",
    "make_intent",
    "validate_intent",
    "validate_transaction",
]
