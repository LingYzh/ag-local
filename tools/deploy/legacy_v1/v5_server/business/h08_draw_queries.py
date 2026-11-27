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
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


PROVIDER_COMMAND = 16015
TRANSACTION_KINDS = frozenset({"draw_up_select", "draw_new_tag_read"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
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
        "side_effects": "no draw/RNG, pity, history, wallet, own-account, task, or reward effects",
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
    records = seed.get("records") if type(seed) is dict else None
    items = getattr(plan, "_items", None)
    now = getattr(plan, "_now", None)
    project = getattr(plan, "_provider_values", None)
    if (type(records) is not list or type(items) is not tuple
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

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-context-invalid")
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
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(transaction, own, values, shared=True)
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


def handle_draw_query_rpc(connection: Any, frame: ClientFrame) -> tuple | None:
    """Handle local history, UP selection, hidden-new Push, and pool details."""
    if not isinstance(frame, ClientFrame):
        return None
    if frame.command == 16020:
        return _handle_new_tag_push(connection, frame)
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
        return connection._encode_owned_rpc_reply(
            frame, 16013, "p16_pb.sc_16013", "draw_history_local_seed_query",
            response_values={
                "result": 0,
                "ssr_draw_times": ssr_draw_times,
                "draw_record_list": [],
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
