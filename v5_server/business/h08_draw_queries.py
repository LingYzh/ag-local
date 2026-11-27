"""Local draw queries and deterministic UP/new-tag provider selections."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from typing import Any

from v5_server.business.h08_draw_details_rules import (
    POOL_IDS as _DETAIL_POOL_IDS,
    build_response_values as _build_draw_details_response,
)
from v5_server.business.h09_draw_rules import POLICY, POLICY_SHA256
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


PROVIDER_COMMAND = 16015
TRANSACTION_KINDS = frozenset({"draw_up_select", "draw_new_tag_read", "draw_execute", "draw_confirm"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = (32009, 46011)
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False

_UINT32_MAX = 0xFFFFFFFF
_DRAW_STATE_FIELDS = ("id", "ssr_draw_times", "up", "up_times", "is_new")

_POOL_CANDIDATES = {
    5030601: (1095, 1284, 1197, 1022, 1021, 1020, 1156, 1089, 1248, 1133, 1034, 1012,
              1085, 1073, 1211, 1047, 1083, 1044, 1043, 1194, 1137, 1053, 1170, 1054,
              1077, 1166),
    5030301: (1095, 1284, 1197, 1022, 1021, 1020, 1156, 1089, 1248, 1133, 1034, 1012,
              1085, 1073, 1211, 1047, 1083, 1044, 1043, 1194, 1137, 1053, 1170, 1054,
              1077, 1166),
    4080101: (1066, 1093, 1058, 1139, 1013, 1032, 1119, 1067, 1024, 1127, 1071, 1072,
              1070, 1199, 1111, 1094, 1138, 1081, 1042, 1041, 1052, 1028, 1132, 1075,
              1076, 1074, 1055, 1049, 1158, 1060, 1061, 1150, 1015),
    3200901: (1066, 1093, 1094, 1199, 1058, 1139, 1138, 1013, 1111, 1032, 1041, 1042,
              1119, 1067, 1024, 1028, 1052, 1127, 1132, 1071, 1072, 1070, 1081, 1074,
              1075, 1076, 1158, 1049, 1055, 1060, 1061, 1150, 1015, 1095, 1284, 1197,
              1022, 1021, 1020, 1156, 1089, 1248),
    3000801: (1199, 1111, 1094, 1041, 1067, 1071, 1028),
    10002: (2510000, 2520000, 2530000, 2540000, 2550000, 2590000),
}
_POOL_CHANGE_LIMITS = {
    5030601: 0,
    5030301: 0,
    4080101: 0,
    3200901: 0,
    3000801: 3,
    10002: 0,
}

RPC_SPECS = {
    16016: (
        "draw_up_select", "p16_pb.cs_16016", "p16_pb.sc_16017",
        {"id", "up"}, set(),
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    "provider_command": PROVIDER_COMMAND,
    "draw_policy": {"id": POLICY, "sha256": POLICY_SHA256},
    "transaction_kinds": sorted(TRANSACTION_KINDS),
    "rpc": {
        "16018": {
            "kind": "draw_pool_details_read",
            "request": "p16_pb.cs_16018",
            "request_fields": ["id"],
            "response": "p16_pb.sc_16019",
            "response_fields": ["result", "pool_details"],
            "success_source": "current projected 16015 row plus pinned DrawPoolCfg/DrawItemCfg",
            "unsupported": "result 2 when pool, provider, or UP mapping is unavailable",
            "side_effects": "read-only; no ledger, history, wallet, task, or draw mutation",
        },
        "16016": {
            "kind": "draw_up_select",
            "request": "p16_pb.cs_16016",
            "request_fields": ["id", "up"],
            "response": "p16_pb.sc_16017",
            "response_fields": ["result"],
            "response_mode": "result-only; no provider echo or notification",
        },
        "16020": {
            "kind": "draw_new_tag_read",
            "request": "p16_pb.cs_16020",
            "request_fields": ["pool_id"],
            "frame_index": 0,
            "response": None,
            "response_mode": "one-way Push; no 16021 or 16015 response",
        },
    },
    "pools": {
        str(pool_id): {
            "pool_change": _POOL_CHANGE_LIMITS[pool_id],
            "optional_detail_item_ids": list(candidates),
        }
        for pool_id, candidates in sorted(_POOL_CANDIDATES.items())
    },
    "provider": {
        "state_fields": list(_DRAW_STATE_FIELDS),
        "duplicate_rows": "duplicate 16015 values must agree completely",
        "target_scope": "only a configured row already present in 16015",
    },
    "transactions": {
        "draw_up_select": {
            "shape": {"kind": "draw_up_select", "target_id": "pool_id",
                      "items": [], "request": {"up": "optional_detail item id"}},
            "effects": "only selected row up changes and up_times increments by one",
            "same_value": "successful no-op with no ledger append",
            "pool_change_zero": "unlimited except uint32 counter overflow",
            "positive_pool_change": "different choices reject at or above the configured counter limit",
            "same_choice_after_limit": "successful no-op",
            "grouping": "no parent/group synchronization",
        },
        "draw_new_tag_read": {
            "shape": {"kind": "draw_new_tag_read", "target_id": "pool_id",
                      "items": [], "request": {}},
            "effects": "only selected row is_new 1 changes to 0",
            "same_value": "successful no-op with no ledger append",
        },
        "side_effects": "selection/new-tag operations have no draw or wallet effects; draw_execute and draw_confirm use the local APC503 policy and durable pending intent",
    },
    "source_sha256": {
        "client_bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "DrawPoolCfg.lua.bytes": "bfb46f52b2926b3fe66cf556f10a0c541dc806ab76820de3e5426add8e136639",
        "DrawItemCfg.lua.bytes": "f61d13cf542d2cfde3f6d6055aa92ec81f547aaf28d719195370fcc3674afbc4",
        "DrawAction.lua.bytes": "ec00a4b03935b2160c2094c6c2ddae63e3c88d741ce8730740fedaa265b65b91",
        "DrawData.lua.bytes": "6fb1689472e95da560b855e9e2282af982e2faa183c4cdc2ca61247fb98c21c5",
        "NetManager.lua.bytes": "8a61e28dd0264a2ace1b5ebccc8aa2365492e37313bcb0218ae18f2147dbf849",
        "NetManager.lua.traces.json": "decb918ed7b724415ab9bb56705fdd56bdf4f515574b4e1ecb8b1a542ee417d7",
        "StreamConnection.lua.bytes": "fb979a8ad36f1c73c451b9fe40a09dbdaee2041994b7b03029589bca6a968330",
        "StreamConnection.lua.traces.json": "c1eb505217e4a9435e997e4800bd7b92d1762e191498bb99e4e0145914f64738",
        "schema.json": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _is_settings_store_fault(error: BaseException) -> bool:
    code = getattr(error, "code", None)
    return type(code) is str and code.startswith("settings-store-")


def _business_failure(connection: Any, frame: ClientFrame, command: int,
                      message: str, event_code: str) -> tuple:
    return connection._encode_owned_rpc_reply(
        frame, command, message, event_code, response_values={"result": 2},
    )


def _draw_state_by_pool(provider: object) -> dict[int, dict] | None:
    if type(provider) is not dict:
        return None
    rows = provider.get("draw_info_list")
    if type(rows) is not list:
        return None

    result: dict[int, dict] = {}
    for row in rows:
        if type(row) is not dict:
            return None
        values = tuple(row.get(field) for field in _DRAW_STATE_FIELDS)
        pool_id = values[0]
        if (not _uint(pool_id, positive=True)
                or any(not _uint(value) for value in values[1:])
                or pool_id in result):
            return None
        result[pool_id] = row
    return result


def _draw_provider_pairs(connection: Any, *, require_equal: bool = True
                         ) -> list[tuple[dict, dict]] | None:
    plan = getattr(connection, "_plan", None)
    seed = getattr(plan, "_seed", None)
    seed_records = seed.get("records") if type(seed) is dict else None
    if type(seed_records) is not list:
        return None
    # Login-only supplements have no corresponding row in the signed seed.
    # The runtime projects values in the order of its effective provider records.
    records = getattr(plan, "_provider_records", seed_records)
    items = getattr(plan, "_items", None)
    now = getattr(plan, "_now", None)
    project = getattr(plan, "_provider_values", None)
    if (type(records) not in (list, tuple) or type(items) is not tuple
            or len(records) != len(items) or not callable(now) or not callable(project)):
        return None

    provider_indexes: list[int] = []
    for index, (record, item) in enumerate(zip(records, items, strict=True)):
        if (type(record) is not dict or type(item) is not tuple or not item
                or type(record.get("command")) is not int or item[0] != record["command"]):
            return None
        if record["command"] == PROVIDER_COMMAND:
            provider_indexes.append(index)
    if not provider_indexes:
        return None

    seed_draws = [row for row in seed_records
                  if type(row) is dict and row.get("command") == PROVIDER_COMMAND]
    if seed_draws != [records[index] for index in provider_indexes]:
        return None

    try:
        projected = project(now())
    except ValueError as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        if isinstance(error, InitializationError):
            if _is_settings_store_fault(error):
                raise
            return None
        return None
    if type(projected) is not tuple or len(projected) != len(records):
        return None

    providers = []
    for index in provider_indexes:
        record = records[index]
        if items[index][0] != PROVIDER_COMMAND:
            return None
        seed_provider = record.get("values")
        projected_provider = projected[index]
        if (_draw_state_by_pool(seed_provider) is None
                or _draw_state_by_pool(projected_provider) is None):
            return None
        providers.append((seed_provider, projected_provider))
    if (require_equal and
            (any(seed != providers[0][0] for seed, _projected in providers[1:])
             or any(projected != providers[0][1] for _seed, projected in providers[1:]))):
        return None
    return providers


def _local_ssr_draw_times(connection: Any, pool_id: int) -> int | None:
    # Preserve 16012's existing contract: duplicate rows are compared by draw
    # state, while the mutating 16016/16020 paths require whole-value equality.
    providers = _draw_provider_pairs(connection, require_equal=False)
    if not providers:
        return None
    seed_states, projected_states = [], []
    for seed_provider, projected_provider in providers:
        seed_by_pool = _draw_state_by_pool(seed_provider)
        projected_by_pool = _draw_state_by_pool(projected_provider)
        seed_row = None if seed_by_pool is None else seed_by_pool.get(pool_id)
        projected_row = None if projected_by_pool is None else projected_by_pool.get(pool_id)
        if seed_row is None or projected_row is None:
            return None
        seed_states.append(tuple(seed_row[field] for field in _DRAW_STATE_FIELDS))
        projected_states.append(tuple(projected_row[field] for field in _DRAW_STATE_FIELDS))
    if (any(state != seed_states[0] for state in seed_states[1:])
            or any(state != projected_states[0] for state in projected_states[1:])):
        return None
    return projected_states[0][1]


def _seed_draw_provider(values: object) -> dict | None:
    if type(values) is not dict:
        return None
    provider = values.get(PROVIDER_COMMAND)
    return provider if _draw_state_by_pool(provider) is not None else None


def make_transaction(command: object, request: object, now: object) -> dict | None:
    """Contextual requests require the bound seed provider identity."""
    return None


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    if (type(command) is not int or type(request) is not dict
            or not _uint(now, positive=True)):
        return None
    provider = _seed_draw_provider(values)
    states = _draw_state_by_pool(provider) if provider is not None else None
    if states is None:
        return None
    if command == 16016 and set(request) == {"id", "up"}:
        pool_id, item_id = request["id"], request["up"]
        if (not _uint(pool_id, positive=True) or not _uint(item_id, positive=True)
                or pool_id not in states or pool_id not in _POOL_CANDIDATES
                or item_id not in _POOL_CANDIDATES[pool_id]):
            return None
        return {
            "kind": "draw_up_select", "target_id": pool_id, "items": [],
            "timestamp": now, "request": {"up": item_id},
        }
    if command == 16020 and set(request) == {"pool_id"}:
        pool_id = request["pool_id"]
        if (not _uint(pool_id, positive=True) or pool_id not in states
                or pool_id not in _POOL_CANDIDATES):
            return None
        return {
            "kind": "draw_new_tag_read", "target_id": pool_id, "items": [],
            "timestamp": now, "request": {},
        }
    return None


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != fields
            or type(transaction.get("kind")) is not str
            or transaction["kind"] not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("request")) is not dict):
        raise ValueError("draw-selection-intent-invalid")
    pool_id = transaction["target_id"]
    if pool_id not in _POOL_CANDIDATES:
        raise ValueError("draw-selection-pool-invalid")
    request = transaction["request"]
    if transaction["kind"] == "draw_execute":
        from v5_server.business import h09_draw_rules as rules
        if (set(request) != {"intent_id", "policy", "up", "cost", "rows", "servant_uids"}
                or type(request["intent_id"]) is not str or len(request["intent_id"]) != 32
                or any(c not in '0123456789abcdef' for c in request["intent_id"])
                or request["policy"] != rules.POLICY or not _uint(request["up"])
                or type(request["rows"]) is not list or len(request["rows"]) not in (1, 10)
                or not rules.valid_cost(pool_id, len(request["rows"]), request["cost"], len(request["rows"]))
                or type(request["servant_uids"]) is not list):
            raise ValueError("draw-intent-invalid")
        return
    if transaction["kind"] == "draw_confirm":
        if (set(request) != {"intent_id"} or type(request["intent_id"]) is not str
                or len(request["intent_id"]) != 32
                or any(c not in '0123456789abcdef' for c in request["intent_id"])):
            raise ValueError("draw-confirm-invalid")
        return
    if transaction["kind"] == "draw_up_select":
        if (set(request) != {"up"} or not _uint(request.get("up"), positive=True)
                or request["up"] not in _POOL_CANDIDATES[pool_id]):
            raise ValueError("draw-selection-choice-invalid")
    elif request:
        raise ValueError("draw-selection-request-invalid")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    provider = _seed_draw_provider(values)
    states = _draw_state_by_pool(provider) if provider is not None else None
    if states is not None:
        available = set(states) & set(_POOL_CANDIDATES)
        for kind in targets:
            targets[kind] = available.copy()
    return targets


def _fail(message: str) -> None:
    raise ValueError(f"draw-selection-{message}")


class Projector:
    """Replay only a selected UP item or one pool's hidden-new marker."""

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None

    def private_response_dto(self):
        return {"groups": deepcopy(getattr(self, "_draw_groups", {})),
                "pending": deepcopy(getattr(self, "_draw_pending", None))}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-context-invalid")
        if transaction["kind"] == "draw_confirm":
            pending = getattr(self, "_draw_pending", None)
            if (type(pending) is not dict or pending.get("pool") != transaction["target_id"]
                    or pending.get("intent_id") != transaction["request"]["intent_id"]):
                _fail("pending-invalid")
            trial = deepcopy(self)
            trial._draw_pending = None
            trial._provider_updates = {}
            trial._notifications = []
            trial._grant_sources = {}
            return trial, own if shared else deepcopy(own), {}, {}
        if transaction["kind"] == "draw_execute":
            from v5_server.business import h09_draw_rules as rules
            projected = rules.project_draw(
                values.get(PROVIDER_COMMAND), getattr(self, "_draw_groups", {}),
                getattr(self, "_draw_history_counts", {}), getattr(self, "_draw_history", {}),
                getattr(self, "_draw_pending", None), own, values, transaction,
            )
            trial = deepcopy(self)
            grant = projected["grant"]
            trial._provider = projected["provider"]
            trial._draw_groups = projected["groups"]
            trial._draw_history_counts = projected["counts"]
            trial._draw_history = projected["history"]
            trial._provider_updates = grant["provider_updates"]
            trial._notifications = grant["notifications"]
            trial._grant_sources = grant["wallet_sources"]
            trial._response = {"result": 0, "item": grant["items"],
                               "first_ssr_draw_flag": projected["provider"].get("first_ssr_draw_flag", False),
                               "newbie_choose_draw_flag": projected["provider"].get("newbie_choose_draw_flag", True),
                               "ssr_draw_times": projected["pity"]["since_ssr"]}
            trial._draw_pending = {"intent_id": transaction["request"]["intent_id"],
                                   "pool": transaction["target_id"],
                                   "count": len(transaction["request"]["rows"]),
                                   "response": deepcopy(trial._response)}
            return trial, grant["own"], {projected["cost"]["id"]: projected["cost"]["num"]}, grant["wallet_rewards"]
        source = values.get(PROVIDER_COMMAND)
        states = _draw_state_by_pool(source)
        if states is None:
            _fail("provider-invalid")
        pool_id = transaction["target_id"]
        row = states.get(pool_id)
        if row is None:
            _fail("pool-unavailable")

        candidate = deepcopy(source)
        target = next(item for item in candidate["draw_info_list"] if item["id"] == pool_id)
        if transaction["kind"] == "draw_up_select":
            item_id = transaction["request"]["up"]
            current_up, count = row["up"], row["up_times"]
            if item_id != current_up:
                limit = _POOL_CHANGE_LIMITS[pool_id]
                if ((limit > 0 and count >= limit) or count == _UINT32_MAX):
                    _fail("change-limit-exceeded")
                target["up"] = item_id
                target["up_times"] = count + 1
        elif row["is_new"] == 1:
            target["is_new"] = 0

        trial = deepcopy(self)
        trial._provider = candidate
        for field in ("_provider_updates", "_grant_sources"):
            if hasattr(trial, field):
                setattr(trial, field, {})
        if hasattr(trial, "_notifications"):
            trial._notifications = []
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(transaction, own, values, shared=True)
        if transaction["kind"] in ("draw_execute", "draw_confirm"):
            from v5_server.business.h08_configured_shop import _apply_wallet_delta
            updated, updated_sources = _apply_wallet_delta(
                balances, sources, costs, refunds, getattr(trial, "_grant_sources", {}), values,
            )
            if transaction["kind"] == "draw_execute":
                from v5_server.business.h07_role_transactions import inventory_notification
                old_heroes = {r["hero_base_info"]["id"]: r for r in own["hero_info_list"]}
                notes = list(trial._notifications)
                gained = []
                for hero in _own["hero_info_list"]:
                    ident = hero["hero_base_info"]["id"]
                    old = old_heroes.get(ident)
                    if hero.get("unlock") == 1 and (old is None or old.get("unlock") != 1):
                        notes.append((14007, "p14_pb.sc_14007", {"hero": hero}))
                        gained.append({"id": ident, "num": 1})
                if gained:
                    notes.append((17023, "p17_pb.sc_17023", {"normal_items": gained}))
                changed = sorted(k for k in set(balances) | set(updated)
                                 if balances.get(k, 0) != updated.get(k, 0))
                inventory = inventory_notification(changed, updated, updated_sources, values) if changed else None
                if inventory is not None:
                    notes.append(inventory)
                if 46011 in trial._provider_updates:
                    notes.append((46011, 'p46_pb.sc_46011', deepcopy(trial._provider_updates[46011])))
                trial._notifications = deepcopy(notes)
                trial._draw_pending["notifications"] = [list(note) for note in deepcopy(notes)]
            self.__dict__.update(trial.__dict__)
            if _own is not own:
                own.clear()
                own.update(_own)
            balances.clear()
            balances.update(updated)
            sources.clear()
            sources.update(updated_sources)
            return deepcopy(trial._response.get("item", [])) if transaction["kind"] == "draw_execute" else []
        if costs or refunds:
            _fail("unexpected-inventory-effect")
        self._provider = trial._provider
        return []

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def _new_tag_unavailable(connection: Any, frame: ClientFrame, event_code: str) -> tuple:
    return connection._accept_auxiliary_push(frame, event_code)


def _handle_new_tag_push(connection: Any, frame: ClientFrame) -> tuple | None:
    if not isinstance(frame, ClientFrame) or frame.command != 16020:
        return None
    connection._ensure_current_game_lease(frame.command)
    connection._validate_auxiliary_push_header(frame)
    try:
        request = connection._plan._codec.decode("p16_pb.cs_16020", frame.body)
    except CodecError:
        connection._reject(frame.command, "draw-new-tag-payload-invalid")
    if (type(request) is not dict or set(request) != {"pool_id"}
            or not _uint(request.get("pool_id"))):
        connection._reject(frame.command, "draw-new-tag-payload-invalid")

    plan = connection._plan
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return _new_tag_unavailable(connection, frame, "draw_new_tag_unavailable")
    settings = store.snapshot()
    try:
        now = plan._now()
        from v5_server.business.h07_gear_rpc import _seed_values
        from v5_server.business.h07_account_snapshot import InitializationError

        _day, _days, initial_balances, initial_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        before_providers = {}
        before_own, before_balances, _before_sources, _rewards = plan._role_projection(
            now, settings, initial_balances, initial_sources,
            provider_overlays=before_providers, provider_commands={PROVIDER_COMMAND},
        )
        provider = before_providers.get(PROVIDER_COMMAND, _seed_values(plan).get(PROVIDER_COMMAND))
        states = _draw_state_by_pool(provider)
        pool_id = request["pool_id"]
        if (states is None or pool_id not in _POOL_CANDIDATES
                or pool_id not in states):
            return _new_tag_unavailable(connection, frame, "draw_new_tag_unavailable")
        row = states[pool_id]
        if row["is_new"] == 0:
            return _new_tag_unavailable(connection, frame, "draw_new_tag_unchanged")

        # Repeated 16015 records are a duplicated wire snapshot, not separate
        # state. Refuse the mutation unless their full current projected values
        # agree with the complete provider selected by role replay.
        provider_pairs = _draw_provider_pairs(connection)
        if (not provider_pairs or provider_pairs[0][1] != provider):
            return _new_tag_unavailable(connection, frame, "draw_new_tag_unavailable")

        transaction = {
            "kind": "draw_new_tag_read", "target_id": pool_id, "items": [],
            "timestamp": now, "request": {},
        }
        validate_intent(transaction)
        ledger = settings.get("role_transactions")
        if type(ledger) is list:
            if len(ledger) >= 1024:
                return _new_tag_unavailable(connection, frame, "draw_new_tag_ledger_limit")
        else:
            if type(ledger).__module__ != "v5_server.business.h09_history":
                return _new_tag_unavailable(connection, frame, "draw_new_tag_ledger_limit")
            from v5_server.business.h09_history import HistoryView
            if not isinstance(ledger, HistoryView):
                return _new_tag_unavailable(connection, frame, "draw_new_tag_ledger_limit")

        candidate_settings = deepcopy(settings)
        candidate_settings["role_transactions"].append(transaction)
        after_providers = {}
        after_own, after_balances, after_sources, _rewards = plan._role_projection(
            now, candidate_settings, initial_balances, initial_sources,
            provider_overlays=after_providers, provider_commands={PROVIDER_COMMAND},
        )
        after_provider = after_providers.get(PROVIDER_COMMAND, _seed_values(plan).get(PROVIDER_COMMAND))
        expected_provider = deepcopy(provider)
        expected_row = next(item for item in expected_provider["draw_info_list"]
                            if item["id"] == pool_id)
        expected_row["is_new"] = 0
        if (after_provider != expected_provider or after_own != before_own
                or after_balances != before_balances
                or after_sources != _before_sources):
            connection._reject(frame.command, "draw-new-tag-projection-invalid")
        if len(after_providers) > 1:
            connection._reject(frame.command, "draw-new-tag-projection-invalid")
    except (ValueError, InitializationError) as error:
        if isinstance(error, InitializationError) and _is_settings_store_fault(error):
            raise
        return _new_tag_unavailable(connection, frame, "draw_new_tag_unavailable")

    try:
        plan._save_setting("role_transaction", transaction, settings["revision"])
    except InitializationError as error:
        if error.code == "settings-store-role-revision-conflict":
            return _new_tag_unavailable(connection, frame, "draw_new_tag_conflict")
        if error.code == "settings-store-role-ledger-limit":
            return _new_tag_unavailable(connection, frame, "draw_new_tag_ledger_limit")
        raise
    return connection._accept_auxiliary_push(frame, "draw_new_tag_cleared")


def confirm_pending_if_ack(connection: Any, frame: ClientFrame) -> None:
    """Confirm only an ACK on the same currently authenticated connection."""
    marker = getattr(connection, "_draw_ack_pending", None)
    if marker is None or frame.server_index < marker[1]:
        return
    import sys
    from v5_server.business.h07_gear_rpc import projector_key
    plan = connection._plan
    runtime = getattr(plan, "_sqlite_runtime", None)
    if runtime is None:
        raise ValueError("draw-confirm-runtime-missing")
    projector = runtime.role_state.get("gear_projectors", {}).get(projector_key(sys.modules[__name__]))
    pending = getattr(projector, "_draw_pending", None)
    if (type(pending) is not dict or pending.get("intent_id") != marker[0]
            or pending.get("pool") != marker[2]):
        raise ValueError("draw-confirm-pending-mismatch")
    store = plan._settings_store
    settings = store.snapshot()
    tx = {"kind": "draw_confirm", "target_id": marker[2], "items": [],
          "timestamp": plan._now(), "request": {"intent_id": marker[0]}}
    plan._save_setting('role_transaction', tx, settings["revision"])
    connection._draw_ack_pending = None
    connection._draw_request_cache = None


def _refresh_pending_notifications(notes, own, balances, values):
    """Rebase stored absolute notifications on current state before recovery."""
    from v5_server.business import h08_item_grant_rules as item_rules, h09_draw_rules as rules
    heroes = {row['hero_base_info']['id']: row for row in own['hero_info_list']}
    pieces = {row['id']: row['num'] for row in own.get('piece_list', [])}
    servants = {row['uid']: row for row in values.get(46011, {}).get('servant_list', [])}
    known_heroes = rules.STANDARD_S + rules.LIMITED_S + rules.A_HEROES + rules.B_HEROES
    result = []
    for note in notes:
        if type(note) not in (list, tuple) or len(note) != 3 or type(note[2]) is not dict:
            raise ValueError('draw-pending-notification-invalid')
        command, message, payload = note
        payload = deepcopy(payload)
        if (command, message) == (14007, 'p14_pb.sc_14007'):
            ident = payload['hero']['hero_base_info']['id']
            if ident not in heroes:
                raise ValueError('draw-pending-hero-missing')
            payload['hero'] = deepcopy(heroes[ident])
        elif (command, message) == (53003, 'p53_pb.sc_53003'):
            rows = values.get(53001, {}).get('achievement_list')
            if type(rows) is not list:
                raise ValueError('draw-pending-achievement-missing')
            by_id = {row['id']: row for row in rows}
            for i, row in enumerate(payload.get('achievement_progress', [])):
                if row['id'] not in by_id:
                    raise ValueError('draw-pending-achievement-missing')
                payload['achievement_progress'][i] = {key: by_id[row['id']][key]
                    for key in ('id', 'progress', 'achieve_time', 'complete_flag')}
        elif (command, message) == (46011, 'p46_pb.sc_46011'):
            if type(values.get(46011)) is not dict:
                raise ValueError('draw-pending-servant-provider-missing')
            payload = deepcopy(values[46011])
        elif (command, message) == (17023, 'p17_pb.sc_17023'):
            if set(payload) - {'normal_items', 'weapon_list'}:
                raise ValueError('draw-pending-notification-invalid')
            for item in payload.get('normal_items', []):
                ident = item['id']
                if ident in known_heroes:
                    item['num'] = int(ident in heroes and heroes[ident].get('unlock') == 1)
                elif item_rules.ITEM_RULES.get(ident, {}).get('type') == 3:
                    item['num'] = pieces.get(item_rules.ITEM_RULES[ident]['hero_id'], 0)
                elif ident in balances:
                    item['num'] = balances[ident]
                elif item_rules.ITEM_RULES.get(ident, {}).get('type') != 11:
                    raise ValueError('draw-pending-item-unknown')
            for item in payload.get('weapon_list', []):
                current = servants.get(item['uid'])
                item['item']['num'] = 0 if current is None else 1
                if current is not None and current['id'] != item['item']['id']:
                    raise ValueError('draw-pending-servant-mismatch')
        else:
            raise ValueError('draw-pending-notification-invalid')
        result.append((command, message, payload))
    return result


def handle_draw_retransmission(connection: Any, frame: ClientFrame) -> tuple:
    cache = getattr(connection, '_draw_request_cache', None)
    if (type(cache) is not tuple or len(cache) != 2 or frame.command != 16010
            or frame.index != cache[0] or frame.body != cache[1]):
        connection._reject(frame.command, 'invalid-owned-rpc-request-index')
    return _handle_draw_rpc(connection, frame, retransmission=True)


def _handle_draw_rpc(connection: Any, frame: ClientFrame, *, retransmission=False) -> tuple:
    """Prepare one fixed intent or recover the durable, unconfirmed intent."""
    from secrets import SystemRandom
    from uuid import uuid4
    import sys
    from v5_server.business import h09_draw_rules as rules
    from v5_server.business.h07_gear_rpc import _seed_values, next_instance_ids, projector_key
    from v5_server.business.h07_account_snapshot import InitializationError

    if retransmission:
        try:
            request = connection._plan._codec.decode("p16_pb.cs_16010", frame.body)
        except CodecError:
            connection._reject(frame.command, "draw-payload-invalid")
        if type(request) is not dict or set(request) != {"type", "pool", "cost"}:
            connection._reject(frame.command, "draw-payload-invalid")
    else:
        request = connection._decode_owned_rpc(
            frame, "p16_pb.cs_16010", "draw-payload-invalid", {"type", "pool", "cost"})
    plan = connection._plan
    store = getattr(plan, "_settings_store", None)
    runtime = getattr(plan, "_sqlite_runtime", None)
    def reject(code):
        return _business_failure(connection, frame, 16011, "p16_pb.sc_16011", code)
    if store is None or runtime is None:
        return reject("draw_sqlite_required")
    if (type(request["type"]) is not int or request["type"] not in (1, 10)
            or type(request["pool"]) is not int or request["pool"] not in rules.POOL_GROUP):
        return reject("draw_request_invalid")
    try:
        settings = store.snapshot()
        now = plan._now()
        _, _, initial, initial_sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
        overlays, private = {}, {projector_key(sys.modules[__name__]): None}
        own, balances, sources, _ = plan._role_projection(
            now, settings, initial, initial_sources, provider_overlays=overlays,
            private_projectors=private)
        dto = private[projector_key(sys.modules[__name__])]
        pending = dto["pending"]
        if pending is not None:
            if request["pool"] != pending["pool"] or request["type"] != pending["count"]:
                return reject("draw_recovery_requires_original_pool_and_count")
            current_values = dict(_seed_values(plan))
            current_values.update(overlays)
            notes = _refresh_pending_notifications(pending["notifications"], own, balances, current_values)
            from .h07_task_rewards import draw_regression_task_notification
            task_note = draw_regression_task_notification(
                _seed_values(plan), settings, now, checkpoint=plan._task_replay_checkpoint,
            )
            if task_note is not None:
                notes.append(task_note)
            result = connection._encode_owned_rpc_reply(
                frame, 16011, "p16_pb.sc_16011", "draw_pending_recovered",
                response_values=pending["response"], notifications=notes)
            connection._draw_ack_pending = (pending["intent_id"], result[-1].server_index, pending["pool"])
            connection._draw_request_cache = (frame.index, frame.body)
            return result
        provider = overlays.get(PROVIDER_COMMAND, _seed_values(plan).get(PROVIDER_COMMAND))
        pairs = _draw_provider_pairs(connection)
        if not pairs or pairs[0][1] != provider:
            return reject("draw_provider_inconsistent")
        states = _draw_state_by_pool(provider)
        row = None if states is None else states.get(request["pool"])
        if row is None or not rules.valid_cost(request["pool"], request["type"], request["cost"],
                                               balances.get(request["cost"].get("id"), 0)
                                               if type(request["cost"]) is dict else 0):
            return reject("draw_cost_or_pool_invalid")
        group = rules.POOL_GROUP[request["pool"]]
        group_state = dto["groups"].get(group)
        initial_pity = ({"since_ssr": row["ssr_draw_times"], "since_sr": 0, "up_guaranteed": False}
                        if group_state is None else {k: group_state[k] for k in
                            ("since_ssr", "since_sr", "up_guaranteed")})
        rows, _ = rules.sample(request["pool"], row["up"], initial_pity, request["type"], SystemRandom())
        servant_count = sum(item["id"] >= 2000000 for item in rows)
        uids = next_instance_ids(plan, settings, servant_count, namespace="servant") if servant_count else []
        transaction = {"kind": "draw_execute", "target_id": request["pool"], "items": [],
                       "timestamp": now, "request": {"intent_id": uuid4().hex, "policy": rules.POLICY,
                       "up": row["up"], "cost": request["cost"], "rows": rows, "servant_uids": uids}}
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        private = {projector_key(sys.modules[__name__]): None}
        plan._role_projection(now, candidate, initial, initial_sources, private_projectors=private)
        pending = private[projector_key(sys.modules[__name__])]["pending"]
        if type(pending) is not dict or pending.get("intent_id") != transaction["request"]["intent_id"]:
            raise ValueError("draw-candidate-invalid")
        notes = [tuple(note) for note in pending["notifications"]]
        from .h07_task_rewards import draw_regression_task_notification
        task_note = draw_regression_task_notification(
            _seed_values(plan), candidate, now, checkpoint=plan._task_replay_checkpoint,
        )
        if task_note is not None:
            notes.append(task_note)
        result = connection._encode_owned_rpc_reply(
            frame, 16011, "p16_pb.sc_16011", "draw_executed",
            response_values=pending["response"], notifications=notes,
            setting=("role_transaction", (transaction, settings["revision"])))
        connection._draw_ack_pending = (pending["intent_id"], result[-1].server_index, pending["pool"])
        connection._draw_request_cache = (frame.index, frame.body)
        return result
    except InitializationError:
        # A storage outcome can be unknown after the commit boundary. Never
        # turn it into a business refusal that invites an automatic redraw.
        raise
    except ValueError:
        return reject("draw_unavailable")


def handle_draw_query_rpc(connection: Any, frame: ClientFrame) -> tuple | None:
    """Handle local history, UP selection, hidden-new Push, and pool details."""
    if not isinstance(frame, ClientFrame):
        return None
    if frame.command == 16020:
        return _handle_new_tag_push(connection, frame)
    if frame.command == 16010:
        return _handle_draw_rpc(connection, frame)
    if frame.command not in (16012, 16016, 16018):
        return None

    if frame.command == 16012:
        request = connection._decode_owned_rpc(
            frame, "p16_pb.cs_16012", "draw-history-query-payload-invalid", {"id"},
        )
        pool_id = request["id"]
        if not _uint(pool_id, positive=True):
            return _business_failure(
                connection, frame, 16013, "p16_pb.sc_16013",
                "draw_history_query_invalid_pool",
            )
        ssr_draw_times = _local_ssr_draw_times(connection, pool_id)
        if ssr_draw_times is None:
            return _business_failure(
                connection, frame, 16013, "p16_pb.sc_16013",
                "draw_history_query_local_pool_unavailable",
            )
        history = []
        runtime = getattr(connection._plan, "_sqlite_runtime", None)
        if runtime is not None and pool_id in _DETAIL_POOL_IDS:
            from v5_server.business import h09_draw_rules as rules
            from v5_server.business.h07_gear_rpc import projector_key
            import sys
            projector = runtime.role_state.get("gear_projectors", {}).get(projector_key(sys.modules[__name__]))
            if projector is not None:
                history = rules.history_page(getattr(projector, "_draw_history", {}),
                                             getattr(projector, "_draw_history_counts", {}),
                                             rules.POOL_GROUP[pool_id])
        return connection._encode_owned_rpc_reply(
            frame, 16013, "p16_pb.sc_16013", "draw_history_local_seed_query",
            response_values={
                "result": 0,
                "ssr_draw_times": ssr_draw_times,
                "draw_record_list": history,
            },
        )

    if frame.command == 16016:
        from v5_server.business import h07_gear_rpc

        # Decode before classifying a provider gap as an ordinary business
        # refusal. Corrupt protobuf and bad request ordering remain strict.
        h07_gear_rpc._decode_request(
            connection, frame, "p16_pb.cs_16016", {"id", "up"}, set(),
        )
        if not _draw_provider_pairs(connection):
            return _business_failure(
                connection, frame, 16017, "p16_pb.sc_16017",
                "draw_up_select_provider_unavailable",
            )
        return h07_gear_rpc.handle_gear_rpc(connection, frame)

    request = connection._decode_owned_rpc(
        frame, "p16_pb.cs_16018", "draw-pool-details-query-payload-invalid", {"id"},
    )
    pool_id = request["id"]
    if not _uint(pool_id, positive=True):
        return _business_failure(
            connection, frame, 16019, "p16_pb.sc_16019",
            "draw_pool_details_invalid_pool",
        )
    if pool_id not in _DETAIL_POOL_IDS or pool_id not in _POOL_CANDIDATES:
        return _business_failure(
            connection, frame, 16019, "p16_pb.sc_16019",
            "draw_pool_details_not_configured",
        )

    providers = _draw_provider_pairs(connection)
    if not providers:
        return _business_failure(
            connection, frame, 16019, "p16_pb.sc_16019",
            "draw_pool_details_provider_unavailable",
        )
    projected_states = _draw_state_by_pool(providers[0][1])
    projected_row = None if projected_states is None else projected_states.get(pool_id)
    if projected_row is None:
        return _business_failure(
            connection, frame, 16019, "p16_pb.sc_16019",
            "draw_pool_details_projected_pool_unavailable",
        )
    response_values = _build_draw_details_response(
        pool_id, projected_row["up"], _POOL_CANDIDATES[pool_id],
    )
    if response_values is None:
        return _business_failure(
            connection, frame, 16019, "p16_pb.sc_16019",
            "draw_pool_details_up_unavailable",
        )
    return connection._encode_owned_rpc_reply(
        frame, 16019, "p16_pb.sc_16019", "draw_pool_details_local_projection",
        response_values=response_values,
    )


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "NO_TASK_EFFECT", "NOTIFY_PROVIDER",
    "PROVIDER_COMMAND", "Projector", "RESULT_ONLY_RESPONSE", "RULES_DOCUMENT",
    "RULES_SHA256", "RPC_SPECS", "TRANSACTION_KINDS", "allowed_targets",
    "handle_draw_query_rpc", "make_transaction", "make_transaction_from_seed",
    "validate_intent", "validate_transaction",
]
