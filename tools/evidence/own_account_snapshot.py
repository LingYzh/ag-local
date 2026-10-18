"""Build a bounded, offline snapshot from explicitly decoded capture rows.

This module is deliberately pure: it does not open captures, import game code,
write files, or contact any service. Callers must provide decoded rows and the
hashes of the capture and schema used to produce them.
"""

from __future__ import annotations

from datetime import datetime, time, timezone
from copy import deepcopy
import re
from typing import Any, Iterable, Mapping


_SHA256_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_AUTH_COMMANDS = frozenset({10038, 10039, 10042, 10043, 10050, 10051, 38014})
_REPEATABLE_INITIAL = frozenset({24009, 25009, 16015, 68151, 68161, 64031, 60201})
_BASELINE_COMMANDS = (17009, 15009, 53001, 11013, 11015, 34023)
_MAX_ROWS = 4096
_MAX_VALUE_NODES = 200_000
_MAX_VALUE_DEPTH = 32
_MAX_STRING_LENGTH = 1_048_576
_MAX_TOTAL_STRING_LENGTH = 16 * 1024 * 1024
_SIGN_RESPONSE_WINDOW_SECONDS = 300
_SIGN_REFRESH_BOUNDARY_SECONDS = 5 * 60 * 60
_SIGN_REFRESH_AMBIGUITY_SECONDS = 120
_NANOSECONDS_PER_SECOND = 1_000_000_000


class SnapshotInputError(ValueError):
    """Input is incomplete, ambiguous, or outside the supported snapshot rules."""


def _fail(message: str) -> None:
    # Keep errors structural; never interpolate account values into diagnostics.
    raise SnapshotInputError(message)


def _int(value: Any, label: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        _fail(f"invalid {label}")
    return value


def _mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail(f"invalid {label}")
    return value


def _validate_value_tree(value: Any, budget: list[int], depth: int = 0) -> None:
    if depth > _MAX_VALUE_DEPTH:
        _fail("decoded values exceed maximum nesting depth")
    budget[0] += 1
    if budget[0] > _MAX_VALUE_NODES:
        _fail("decoded values exceed maximum node count")
    if value is None or isinstance(value, (bool, int, float, bytes)):
        return
    if isinstance(value, str):
        if len(value) > _MAX_STRING_LENGTH:
            _fail("decoded string exceeds maximum length")
        budget[1] += len(value)
        if budget[1] > _MAX_TOTAL_STRING_LENGTH:
            _fail("decoded strings exceed maximum aggregate length")
        return
    if isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str) or len(key) > _MAX_STRING_LENGTH:
                _fail("invalid decoded mapping key")
            budget[1] += len(key)
            if budget[1] > _MAX_TOTAL_STRING_LENGTH:
                _fail("decoded strings exceed maximum aggregate length")
            _validate_value_tree(child, budget, depth + 1)
        return
    if isinstance(value, (list, tuple)):
        for child in value:
            _validate_value_tree(child, budget, depth + 1)
        return
    _fail("unsupported decoded value type")


def _list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        _fail(f"invalid {label}")
    return value


def _row_copy(row: Mapping[str, Any], budget: list[int]) -> dict[str, Any]:
    required = {"direction", "ordinal", "command", "index", "message", "values"}
    if not required.issubset(row):
        _fail("row missing required fields")
    if row["direction"] not in ("client_to_server", "server_to_client"):
        _fail("invalid row direction")
    _int(row["ordinal"], "row ordinal")
    _int(row["command"], "row command")
    _int(row["index"], "row index")
    if row["direction"] == "server_to_client":
        _int(row.get("server_index"), "row server index")
    elif row.get("ack") is not None:
        _int(row["ack"], "row acknowledgement")
    if "timestamp_ns" not in row:
        _fail("row missing timestamp")
    _int(row["timestamp_ns"], "row timestamp")
    if not isinstance(row.get("wire_sha256"), str) or not _SHA256_RE.fullmatch(row["wire_sha256"]):
        _fail("invalid wire sha256")
    if not isinstance(row.get("flow"), str) or not row["flow"]:
        _fail("invalid flow identifier")
    if not isinstance(row["message"], str) or not row["message"]:
        _fail("invalid row message")
    _validate_value_tree(_mapping(row["values"], "row values"), budget)
    return {
        **{key: deepcopy(row[key]) for key in required},
        "server_index": deepcopy(row.get("server_index")),
        "ack": deepcopy(row.get("ack")),
        "timestamp_ns": deepcopy(row["timestamp_ns"]),
        "wire_sha256": row["wire_sha256"],
        "flow": row["flow"],
    }


def _record(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "command": row["command"],
        "message": row["message"],
        "values": deepcopy(row["values"]),
        "index": row["index"],
        "server_index": row["server_index"],
        "ack": row["ack"],
        "source_ordinal": row["ordinal"],
        "source_timestamp_ns": row["timestamp_ns"],
        "source_wire_sha256": row["wire_sha256"],
        "source_flow": row["flow"],
    }


def _message_values(row: Mapping[str, Any], expected: str) -> Mapping[str, Any]:
    if row["message"] != expected:
        _fail("message name does not match command")
    return _mapping(row["values"], "message values")


def _indexed_items(values: Any, label: str, *, achievement: bool = False) -> dict[int, dict[str, Any]]:
    items: dict[int, dict[str, Any]] = {}
    for item in _list(values, label):
        item = _mapping(item, label + " item")
        item_id = _int(item.get("id"), label + " id")
        if item_id in items:
            _fail("duplicate id in initial state")
        if achievement:
            for field in ("progress", "achieve_time"):
                _int(item.get(field), label + " field")
            if "complete_flag" in item:
                _int(item["complete_flag"], label + " field")
        else:
            _int(item.get("num"), label + " quantity")
        items[item_id] = deepcopy(dict(item))
    return items


def _copy_state(state: Mapping[str, Any]) -> dict[str, Any]:
    return deepcopy(dict(state))


def _apply_achievement_progress(
    state: dict[str, Any], row: Mapping[str, Any], unresolved: list[dict[str, Any]]
) -> None:
    values = _message_values(row, "p53_pb.sc_53003")
    updates = _indexed_items(values.get("achievement_progress"), "achievement progress", achievement=True)
    existing = state["achievements"]
    for item_id, patch in updates.items():
        if item_id not in existing:
            unresolved.append({
                "kind": "achievement_progress",
                "reason": "id_not_present_in_initial_achievement_list",
                "source_command": row["command"],
                "source_ordinal": row["ordinal"],
                "achievement_id": item_id,
            })
            continue
        existing[item_id].update(patch)


def _apply_normal_items(state: dict[str, Any], row: Mapping[str, Any], unresolved: list[dict[str, Any]]) -> None:
    values = _message_values(row, "p17_pb.sc_17023")
    for field, field_value in values.items():
        if field != "normal_items" and field_value:
            unresolved.append({
                "kind": "inventory_update_field",
                "reason": "nonempty_17023_field_not_reduced",
                "field": field,
                "source_command": row["command"],
                "source_ordinal": row["ordinal"],
            })
    patches = _indexed_items(values.get("normal_items"), "normal items")
    material = state["materials"]
    currency = state["currencies"]
    for item_id, patch in patches.items():
        matches = [bucket[item_id] for bucket in (material, currency) if item_id in bucket]
        if len(matches) != 1:
            unresolved.append({
                "kind": "inventory_item",
                "reason": "id_not_present_or_ambiguous_in_initial_materials_and_currencies",
                "source_command": row["command"],
                "source_ordinal": row["ordinal"],
                "item_id": item_id,
            })
            continue
        matches[0]["num"] = patch["num"]


def _initial_state(initial: Mapping[int, dict[str, Any]]) -> dict[str, Any]:
    state = {
        "materials": _indexed_items(
            _message_values(initial[17009], "p17_pb.sc_17009").get("material_list"), "material list"
        ),
        "currencies": _indexed_items(
            _message_values(initial[15009], "p15_pb.sc_15009").get("currency_list"), "currency list"
        ),
        "achievements": _indexed_items(
            _message_values(initial[53001], "p53_pb.sc_53001").get("achievement_list"),
            "achievement list", achievement=True,
        ),
        "daily_sign": deepcopy(dict(_message_values(initial[11013], "p11_pb.sc_11013"))),
        "weekly_sign": deepcopy(dict(_message_values(initial[11015], "p11_pb.sc_11015"))),
        "monthly_card": deepcopy(dict(_message_values(initial[34023], "p34_pb.sc_34023"))),
    }
    daily = state["daily_sign"]
    for key in ("year", "month", "day"):
        _int(daily.get(key), "daily sign date", minimum=1)
    sign_days = _list(daily.get("sign_list"), "daily sign list")
    for value in sign_days:
        _int(value, "daily sign day", minimum=1)
    weekly = state["weekly_sign"]
    _int(weekly.get("activity_id"), "weekly sign activity id")
    _int(weekly.get("sign_count"), "weekly sign count")
    _int(weekly.get("last_sign_time"), "weekly sign time")
    if "is_sign" in state["monthly_card"]:
        _int(state["monthly_card"]["is_sign"], "monthly card sign status")
    return state


def _sign_clock(marker: Mapping[str, Any]) -> tuple[int, int, int]:
    values = _message_values(marker, "p10_pb.sc_10201")
    timestamp = _int(values.get("timestamp"), "initial server timestamp")
    verify_timestamp = _int(values.get("verify_timestamp"), "initial verify timestamp")
    # TimeMgr.SetServerTime anchors STimeDescS at verify_timestamp - 4 days.
    anchor_delta = verify_timestamp - 345_600
    return timestamp, verify_timestamp, anchor_delta


def _sign_processing_time(
    marker: Mapping[str, Any], response: Mapping[str, Any], anchor_delta: int
) -> tuple[int | None, datetime | None, int | None, str | None]:
    if response["flow"] != marker["flow"]:
        return None, None, None, "sign_response_not_in_initial_marker_flow"

    elapsed_ns = response["timestamp_ns"] - marker["timestamp_ns"]
    if elapsed_ns < 0:
        return None, None, None, "sign_response_precedes_initial_marker_capture_time"
    if elapsed_ns > _SIGN_RESPONSE_WINDOW_SECONDS * _NANOSECONDS_PER_SECOND:
        return None, None, None, "sign_response_outside_processing_time_window"

    elapsed_seconds = elapsed_ns // _NANOSECONDS_PER_SECOND
    server_timestamp = _int(_message_values(marker, "p10_pb.sc_10201").get("timestamp"), "initial server timestamp")
    estimated_server_timestamp = server_timestamp + elapsed_seconds
    # GetDeltaToday calls GetToday(GetServerTime() - 5h). STimeDescS first
    # subtracts _AnchorDelta, so this is also the date used for the logical day.
    adjusted_timestamp = estimated_server_timestamp - anchor_delta
    seconds_from_refresh = (adjusted_timestamp - _SIGN_REFRESH_BOUNDARY_SECONDS) % 86_400
    boundary_distance = min(seconds_from_refresh, 86_400 - seconds_from_refresh)
    if boundary_distance <= _SIGN_REFRESH_AMBIGUITY_SECONDS:
        return estimated_server_timestamp, None, elapsed_seconds, "sign_response_near_daily_refresh_boundary"

    logical_day = datetime.fromtimestamp(
        adjusted_timestamp - _SIGN_REFRESH_BOUNDARY_SECONDS, timezone.utc
    ).date()
    return estimated_server_timestamp, datetime.combine(logical_day, time(5), timezone.utc), elapsed_seconds, None


def build_snapshot(
    rows: Iterable[Mapping[str, Any]], *, capture_sha256: str, schema_sha256: str
) -> dict[str, Any]:
    """Return a deterministic baseline plus bounded, provenance-linked updates.

    `rows` must already be decoded by a trusted offline analysis step. All
    account values remain in the returned object and are never printed/written.
    """
    if not isinstance(capture_sha256, str) or not _SHA256_RE.fullmatch(capture_sha256):
        _fail("invalid capture sha256")
    if not isinstance(schema_sha256, str) or not _SHA256_RE.fullmatch(schema_sha256):
        _fail("invalid schema sha256")
    try:
        iterator = iter(rows)
    except TypeError:
        _fail("rows must be iterable")
    normalized = []
    node_budget = [0, 0]
    for position, row in enumerate(iterator):
        if position >= _MAX_ROWS:
            _fail("row count exceeds maximum")
        normalized.append(_row_copy(row, node_budget))
    ordinals = [(row["direction"], row["ordinal"]) for row in normalized]
    if len(ordinals) != len(set(ordinals)):
        _fail("duplicate direction ordinal")

    markers = [
        row for row in normalized
        if row["direction"] == "server_to_client" and row["command"] == 10201
    ]
    if len(markers) != 1:
        _fail("capture must contain exactly one initial 10201")
    marker = markers[0]
    marker_timestamp, marker_verify_timestamp, marker_anchor_delta = _sign_clock(marker)
    before_rows = sorted(
        (row for row in normalized
         if row["direction"] == "server_to_client" and row["ordinal"] < marker["ordinal"]),
        key=lambda row: row["ordinal"],
    )
    initial: dict[int, dict[str, Any]] = {}
    occurrences: dict[int, int] = {}
    for row in before_rows:
        command = row["command"]
        if command in _AUTH_COMMANDS:
            continue
        occurrences[command] = occurrences.get(command, 0) + 1
        if occurrences[command] > 1 and command not in _REPEATABLE_INITIAL:
            _fail("unexpected duplicate initial command")
        if command in _BASELINE_COMMANDS:
            initial[command] = row
    if set(initial) != set(_BASELINE_COMMANDS):
        _fail("initial snapshot is missing required records")

    state = _initial_state(initial)
    before_claim = {
        "records": [_record(row) for row in before_rows if row["command"] not in _AUTH_COMMANDS],
        "state": _copy_state(state),
    }
    after = _copy_state(state)
    unresolved: list[dict[str, Any]] = []
    ephemeral: list[dict[str, Any]] = []
    applied: list[dict[str, Any]] = []
    post_rows = sorted(
        (row for row in normalized
         if row["direction"] == "server_to_client" and row["ordinal"] > marker["ordinal"]),
        key=lambda row: row["ordinal"],
    )
    outbound_rows = sorted(
        (row for row in normalized if row["direction"] == "client_to_server"),
        key=lambda row: row["ordinal"],
    )

    requests_by_index: dict[int, list[dict[str, Any]]] = {}
    for row in outbound_rows:
        if row["command"] == 11010:
            request_values = _message_values(row, "p11_pb.cs_11010")
            _int(request_values.get("activity_id"), "sign activity id")
            requests_by_index.setdefault(row["index"], []).append(row)
    responses_by_index: dict[int, list[dict[str, Any]]] = {}
    for row in post_rows:
        cmd = row["command"]
        if cmd == 17023:
            _apply_normal_items(after, row, unresolved)
            applied.append({"kind": "absolute_inventory_patch", "source_command": cmd, "source_ordinal": row["ordinal"]})
        elif cmd == 53003:
            _apply_achievement_progress(after, row, unresolved)
            applied.append({"kind": "achievement_field_patch", "source_command": cmd, "source_ordinal": row["ordinal"]})
        elif cmd == 34025:
            values = _message_values(row, "p34_pb.sc_34025")
            result = _int(values.get("result"), "monthly card result")
            if result == 0:
                after["monthly_card"]["is_sign"] = 1
                applied.append({"kind": "monthly_card_sign", "source_command": cmd, "source_ordinal": row["ordinal"]})
            else:
                unresolved.append({"kind": "monthly_card_sign", "reason": "nonzero_result_semantics_unverified", "source_command": cmd, "source_ordinal": row["ordinal"]})
        elif cmd == 11011:
            index = row["index"]
            response_values = _message_values(row, "p11_pb.sc_11011")
            _int(response_values.get("result"), "sign response result")
            responses_by_index.setdefault(index, []).append(row)
        elif cmd in (27013, 27005):
            ephemeral.append({"kind": "nonpersistent_observation", "source_command": cmd, "source_ordinal": row["ordinal"]})
        elif cmd in _AUTH_COMMANDS:
            continue
        else:
            unresolved.append({"kind": "unhandled_post_initial_update", "source_command": cmd, "source_ordinal": row["ordinal"], "record": _record(row)})

    resolved_transactions = []
    pending_transactions = []
    for index in sorted(set(requests_by_index) | set(responses_by_index)):
        requests = requests_by_index.get(index, [])
        responses = responses_by_index.get(index, [])
        request_records = []
        for request in requests:
            request_values = _mapping(request["values"], "sign request values")
            request_records.append({
                "command": request["command"],
                "message": request["message"],
                "activity_id": request_values["activity_id"],
                "source_ordinal": request["ordinal"],
                "source_timestamp_ns": request["timestamp_ns"],
                "source_wire_sha256": request["wire_sha256"],
                "source_flow": request["flow"],
            })
        response_records = [_record(response) for response in responses]
        tx = {
            "index": index,
            "requests": sorted(request_records, key=lambda item: item["source_ordinal"]),
            "responses": sorted(response_records, key=lambda item: item["source_ordinal"]),
        }

        if len(requests) != 1 or len(responses) != 1:
            if len(requests) == 1 and not responses:
                reason = "request_without_response"
            elif not requests and len(responses) == 1:
                reason = "response_without_request"
            else:
                reason = "request_response_correlation_not_unique"
            source_rows = requests + responses
            for source_row in source_rows:
                unresolved.append({
                    "kind": "sign_transaction",
                    "reason": reason,
                    "source_command": source_row["command"],
                    "source_ordinal": source_row["ordinal"],
                    "correlation_index": index,
                })
            tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
            pending_transactions.append(tx)
            continue

        request = requests[0]
        response = responses[0]
        response_values = _mapping(response["values"], "sign response values")
        result = _int(response_values.get("result"), "sign response result")
        if request["flow"] != marker["flow"] or request["flow"] != response["flow"]:
            unresolved.append({
                "kind": "sign_transaction",
                "reason": "sign_request_response_not_in_initial_marker_flow",
                "source_command": 11011,
                "source_ordinal": response["ordinal"],
                "request_source_ordinal": request["ordinal"],
                "correlation_index": index,
                "initial_marker_source_ordinal": marker["ordinal"],
            })
            tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
            pending_transactions.append(tx)
            continue
        if request["timestamp_ns"] < marker["timestamp_ns"]:
            unresolved.append({
                "kind": "sign_transaction",
                "reason": "sign_request_precedes_initial_marker_capture_time",
                "source_command": 11010,
                "source_ordinal": request["ordinal"],
                "correlation_index": index,
                "initial_marker_source_ordinal": marker["ordinal"],
            })
            tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
            pending_transactions.append(tx)
            continue
        if request["timestamp_ns"] > response["timestamp_ns"]:
            unresolved.append({
                "kind": "sign_transaction",
                "reason": "sign_request_capture_time_follows_response",
                "source_command": 11011,
                "source_ordinal": response["ordinal"],
                "request_source_ordinal": request["ordinal"],
                "correlation_index": index,
                "initial_marker_source_ordinal": marker["ordinal"],
            })
            tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
            pending_transactions.append(tx)
            continue
        if result != 0:
            unresolved.append({
                "kind": "sign_transaction",
                "reason": "unsuccessful_response",
                "source_command": 11011,
                "source_ordinal": response["ordinal"],
                "request_source_ordinal": request["ordinal"],
                "correlation_index": index,
                "initial_marker_source_ordinal": marker["ordinal"],
            })
            tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
            pending_transactions.append(tx)
            continue

        activity_id = _int(request["values"]["activity_id"], "sign activity id")
        is_daily = activity_id == 3
        is_weekly = activity_id == after["weekly_sign"]["activity_id"]
        if is_daily == is_weekly:
            reason = "activity_id_matches_both_sign_flows" if is_daily else "activity_id_semantics_unrecognized"
            unresolved.append({
                "kind": "sign_transaction",
                "reason": reason,
                "activity_id": activity_id,
                "source_command": 11011,
                "source_ordinal": response["ordinal"],
                "request_source_ordinal": request["ordinal"],
                "correlation_index": index,
                "initial_marker_source_ordinal": marker["ordinal"],
            })
            tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
            pending_transactions.append(tx)
            continue

        estimated_timestamp, fresh_time, elapsed_seconds, clock_error = _sign_processing_time(
            marker, response, marker_anchor_delta
        )
        if clock_error is not None:
            unresolved.append({
                "kind": "sign_transaction",
                "reason": clock_error,
                "activity_id": activity_id,
                "source_command": 11011,
                "source_ordinal": response["ordinal"],
                "correlation_index": index,
                "initial_marker_source_ordinal": marker["ordinal"],
                "request_source_ordinal": request["ordinal"],
            })
            tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
            pending_transactions.append(tx)
            continue

        assert estimated_timestamp is not None and fresh_time is not None and elapsed_seconds is not None
        logical_day = fresh_time.date()
        if is_daily:
            daily = after["daily_sign"]
            if logical_day.year != daily["year"] or logical_day.month != daily["month"]:
                reason = "initial_daily_sign_year_month_does_not_match_logical_day"
                unresolved.append({
                    "kind": "sign_transaction",
                    "reason": reason,
                    "activity_id": activity_id,
                    "logical_day": logical_day.isoformat(),
                    "source_command": 11011,
                    "source_ordinal": response["ordinal"],
                    "request_source_ordinal": request["ordinal"],
                    "correlation_index": index,
                    "initial_marker_source_ordinal": marker["ordinal"],
                })
                tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
                pending_transactions.append(tx)
                continue
            if logical_day.day in daily["sign_list"]:
                unresolved.append({
                    "kind": "sign_transaction",
                    "reason": "daily_sign_logical_day_already_present",
                    "activity_id": activity_id,
                    "logical_day": logical_day.isoformat(),
                    "source_command": 11011,
                    "source_ordinal": response["ordinal"],
                    "request_source_ordinal": request["ordinal"],
                    "correlation_index": index,
                    "initial_marker_source_ordinal": marker["ordinal"],
                })
                tx["classification"] = "sign_transaction_pending_correlation_or_safe_inference"
                pending_transactions.append(tx)
                continue
            daily["sign_list"].append(logical_day.day)
            resolution = {
                "kind": "daily_sign_recovery",
                "activity_id": activity_id,
                "logical_day": logical_day.isoformat(),
                "source_command": 11011,
                "source_ordinal": response["ordinal"],
                "request_source_ordinal": request["ordinal"],
                "correlation_index": index,
                "processing_time_basis": (
                    "10201.timestamp + floor((11011.timestamp_ns - 10201.timestamp_ns) / 1e9); "
                    "same capture flow; 0..300 seconds; outside the 120-second window around "
                    "the TimeMgr 05:00 daily refresh boundary"
                ),
                "source_marker": {
                    "command": 10201,
                    "source_ordinal": marker["ordinal"],
                    "server_timestamp": marker_timestamp,
                    "verify_timestamp": marker_verify_timestamp,
                    "elapsed_capture_seconds": elapsed_seconds,
                },
            }
        else:
            weekly = after["weekly_sign"]
            weekly["sign_count"] += 1
            weekly["last_sign_time"] = int(fresh_time.timestamp()) + marker_anchor_delta
            resolution = {
                "kind": "weekly_sign_recovery",
                "activity_id": activity_id,
                "logical_day": logical_day.isoformat(),
                "last_sign_time": weekly["last_sign_time"],
                "source_command": 11011,
                "source_ordinal": response["ordinal"],
                "request_source_ordinal": request["ordinal"],
                "correlation_index": index,
                "processing_time_basis": (
                    "10201.timestamp + floor((11011.timestamp_ns - 10201.timestamp_ns) / 1e9); "
                    "same capture flow; 0..300 seconds; outside the 120-second window around "
                    "the TimeMgr 05:00 daily refresh boundary"
                ),
                "last_sign_time_basis": "logical day at 05:00 in TimeMgr's anchored calendar, converted back to server timestamp seconds",
                "source_marker": {
                    "command": 10201,
                    "source_ordinal": marker["ordinal"],
                    "server_timestamp": marker_timestamp,
                    "verify_timestamp": marker_verify_timestamp,
                    "elapsed_capture_seconds": elapsed_seconds,
                },
            }
        tx["classification"] = "resolved"
        tx["resolution"] = resolution
        resolved_transactions.append(tx)
        applied.append(resolution)

    pending_transactions.sort(key=lambda item: item["index"])
    resolved_transactions.sort(key=lambda item: item["index"])

    return {
        "snapshot_version": 1,
        "source": {"capture_sha256": capture_sha256, "schema_sha256": schema_sha256},
        "initial_marker": _record(marker),
        "before_claim": before_claim,
        "after_observed_updates": {
            "completeness": (
                "observed_updates_recovered"
                if not unresolved and not pending_transactions
                else "partial_not_final"
            ),
            "state": after,
            "applied_updates": applied,
            "resolved_transactions": resolved_transactions,
            "pending_transactions": pending_transactions,
            "unresolved": unresolved,
            "ephemeral": ephemeral,
        },
    }
