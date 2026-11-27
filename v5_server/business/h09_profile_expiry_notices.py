"""Native profile-expiry notice delivery and per-kind acknowledgement facts."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

PROVIDER_COMMAND = 32009
TRANSACTION_KIND = "profile_expiry_notice_ack_v1"
TARGET_ID = 1

# (request, response, source list on p32_pb.sc_32009, notice field on sc)
RPC_SPECS = {
    32040: ("p32_pb.cs_32040", "p32_pb.sc_32041", "icon_frame_list", "icon_frame_list"),
    32060: ("p32_pb.cs_32060", "p32_pb.sc_32061", "icon_list", "icon_list"),
    32064: ("p32_pb.cs_32064", "p32_pb.sc_32065", "chat_bubble_list", "chat_bubble_list"),
    32112: ("p32_pb.cs_32112", "p32_pb.sc_32113", "poster_background_list", "poster_background_list"),
    32206: ("p32_pb.cs_32206", "p32_pb.sc_32207", "information_background_list", "information_background_list"),
    32208: ("p32_pb.cs_32208", "p32_pb.sc_32209", "tag_info_list", "tags_list"),
}
NOTICE_COMMANDS = {32040: 32007, 32060: 32063, 32064: 32067,
                  32112: 32107, 32206: 32203, 32208: 32205}
REQUEST_FIELDS = {
    32040: set(),
    32060: {"nothing"},
    32064: {"nothing"},
    32112: set(),
    32206: {"nothing"},
    32208: {"nothing"},
}
RULES_DOCUMENT = {
    "format_version": 1,
    "transaction_kind": TRANSACTION_KIND,
    "provider_command": PROVIDER_COMMAND,
    "acknowledgement": "latest role fact contains per-RPC item_id -> time_valid map",
    "due": "lasted_time > 0 and lasted_time <= request/login timestamp",
    "renewal": "different time_valid for an existing id is a new notice",
    "permanent_rows": "lasted_time == 0; never notified or removed",
    "rewards": "none",
    "rpc_specs": {
        str(command): {"request": request, "response": response,
                       "source_list": source, "notification_list": output,
                       "request_fields": sorted(REQUEST_FIELDS[command])}
        for command, (request, response, source, output) in RPC_SPECS.items()
    },
    "evidence": {
        "static_contract": "qa/resume-20261118/lobby-settings-staging/pending-profile-native-contract.json",
        "expiry_player_action": "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834",
        "expiry_player_data": "92a08572c3e413bc7ffa539489ceca92ea35a7a8c12503e2d66180510b6f9d4c",
        "profile_expiry_helper": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"profile-expiry-notice-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value > 0 if positive else value >= 0)
            and value <= 0xFFFFFFFF)


def normalize_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    if set(request) != REQUEST_FIELDS[command]:
        return None
    if "nothing" in request and not _uint(request["nothing"]):
        return None
    return dict(request)


def _rows(provider: object, command: int, now: int) -> list[dict[str, int]]:
    if type(provider) is not dict:
        _fail("provider-invalid")
    source_field = RPC_SPECS[command][2]
    source = provider.get(source_field)
    if source is None:
        return []
    if type(source) is not list:
        _fail("asset-list-invalid")
    seen = set()
    result = []
    for row in source:
        if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("obtain_time", 0))
                or not _uint(row.get("lasted_time"))
                or row["id"] in seen):
            _fail("asset-row-invalid")
        seen.add(row["id"])
        expires = row["lasted_time"]
        if row.get("obtain_time", 0) <= now and 0 < expires <= now:
            result.append({"id": row["id"], "num": 1, "time_valid": expires})
    return sorted(result, key=lambda row: (row["id"], row["time_valid"]))


def _validated_ack_map(value: object, timestamp: int | None = None) -> dict[str, list[dict[str, int]]]:
    if type(value) is not dict or set(value) - {str(command) for command in RPC_SPECS}:
        _fail("ack-map-invalid")
    normalized = {}
    for command_key, rows in value.items():
        if type(rows) is not list:
            _fail("ack-list-invalid")
        previous = 0
        clean = []
        for row in rows:
            if (type(row) is not dict or set(row) != {"id", "time_valid"}
                    or not _uint(row.get("id"), positive=True)
                    or not _uint(row.get("time_valid"), positive=True)
                    or (timestamp is not None and row["time_valid"] > timestamp)
                    or row["id"] <= previous):
                _fail("ack-row-invalid")
            previous = row["id"]
            clean.append({"id": row["id"], "time_valid": row["time_valid"]})
        normalized[command_key] = clean
    return normalized


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != TRANSACTION_KIND
            or transaction.get("target_id") != TARGET_ID
            or type(transaction.get("target_id")) is not int
            or transaction.get("items") != [] or type(transaction.get("items")) is not list
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    request = transaction.get("request")
    if (type(request) is not dict or set(request) != {"acknowledgements", "rules_sha256"}
            or request.get("rules_sha256") != RULES_SHA256
            or _validated_ack_map(request.get("acknowledgements"), transaction["timestamp"])
            != request.get("acknowledgements")):
        _fail("request-invalid")


def acknowledgement_state_from_store(store: object) -> dict[str, list[dict[str, int]]]:
    """Fetch one indexed latest fact; never scan the role transaction history."""
    backend = getattr(store, "backend", None)
    if callable(getattr(backend, "query_latest_facts", None)):
        store = backend
    if store is None:
        _fail("store-unavailable")
    try:
        rows = store.query_latest_facts("role", kinds=[TRANSACTION_KIND], limit=1)
    except RuntimeError:
        _fail("store-index-unavailable")
    if type(rows) is not list or len(rows) > 1:
        _fail("store-index-invalid")
    if not rows:
        return {}
    row = rows[0]
    transaction = row[1] if type(row) is tuple and len(row) == 2 else None
    validate_intent(transaction)
    return deepcopy(transaction["request"]["acknowledgements"])


def pending_notifications(provider, now, store):
    """Return outstanding expiries from the login snapshot in native category order."""
    if not _uint(now, positive=True):
        _fail("timestamp-invalid")
    acknowledged = None
    result = []
    for command, (_, _, _, field) in RPC_SPECS.items():
        due = _rows(provider, command, now)
        if not due:
            continue
        if acknowledged is None:
            acknowledged = acknowledgement_state_from_store(store)
        previous = {row["id"]: row["time_valid"] for row in acknowledged.get(str(command), [])}
        pending = [row for row in due if previous.get(row["id"]) != row["time_valid"]]
        if pending:
            notice = NOTICE_COMMANDS[command]
            result.append((notice, f"p32_pb.sc_{notice}", {field: pending}))
    return result


def make_ack_transaction(command: object, request: object, provider: object,
                         now: object, store: object) -> dict | None:
    normalized_request = normalize_request(command, request)
    if normalized_request is None or not _uint(now, positive=True):
        return None
    current = _rows(provider, command, now)
    if not current:
        return None
    state = acknowledgement_state_from_store(store)
    category = str(command)
    previous = {row["id"]: row["time_valid"] for row in state.get(category, [])}
    newly_acknowledged = [row for row in current
                          if previous.get(row["id"]) != row["time_valid"]]
    if not newly_acknowledged:
        return None
    for row in newly_acknowledged:
        previous[row["id"]] = row["time_valid"]
    state[category] = [
        {"id": item_id, "time_valid": expires}
        for item_id, expires in sorted(previous.items())
    ]
    transaction = {
        "kind": TRANSACTION_KIND,
        "target_id": TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": {"acknowledgements": state, "rules_sha256": RULES_SHA256},
    }
    validate_intent(transaction)
    return transaction


def preview(projector: object, transaction: object, own: object, values: object,
            *, shared: bool = False):
    """Acknowledgements are durable role facts and have no profile/inventory effects."""
    validate_intent(transaction)
    if type(own) is not dict or type(values) is not dict or type(shared) is not bool:
        _fail("projection-invalid")
    from v5_server.business import h08_profile
    if type(projector) is not h08_profile.Projector:
        _fail("projector-invalid")
    return deepcopy(projector), own if shared else deepcopy(own), {}, {}


__all__ = ["RPC_SPECS", "RULES_SHA256", "TRANSACTION_KIND", "acknowledgement_state_from_store",
           "make_ack_transaction", "pending_notifications", "normalize_request", "preview", "validate_intent"]
