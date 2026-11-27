"""Atomic local claims for the frozen activity 3639701 point rewards."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_activity_point_reward_rules as rules


PROVIDER_COMMAND = 60201
DEPENDENCY_PROVIDER_COMMANDS = (11001, 15009, 17009)
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = "activity_point_reward"
TRANSACTION_KINDS = frozenset({"activity_point_reward"})
RPC_SPECS = {
    60054: (
        "activity_point_reward", "p60_pb.cs_60054", "p60_pb.sc_60055",
        {"point_reward_id_list"}, {"point_reward_id_list"},
    ),
}

NO_TASK_EFFECT = True
NOTIFY_HERO = False
NOTIFY_PROVIDER = False
RESULT_ONLY_RESPONSE = False

UINT32_MAX = 0xFFFFFFFF
INT32_MAX = 0x7FFFFFFF
_MAX_ACTIVITY_ROWS = 100000
_MAX_WALLET_ROWS = 100000
_MAX_RECEIPTS = 100000
_ACTIVITY_REQUIRED_FIELDS = frozenset({
    "activity_id", "start_time", "stop_time", "state", "theme", "template",
})
_WALLET_FIELDS = {
    15009: ("currency_list", INT32_MAX),
    17009: ("material_list", UINT32_MAX),
}
_WALLET_ROUTES = {
    1: (15009, "currency_list", INT32_MAX),
    2: (15009, "currency_list", INT32_MAX),
    40103: (17009, "material_list", UINT32_MAX),
}
_TARGET_ITEM_IDS = frozenset(_WALLET_ROUTES)
_TARGET_ITEM_ORDER = tuple(_WALLET_ROUTES)


RULES_DOCUMENT = {
    "scope": (
        "Local compatibility for ActivityPointRewardCfg rows with activity_id=3639701 only. "
        "The other activity families are not inferred from this branch."
    ),
    "source": {
        "bundle_sha256": rules.BUNDLE_SHA256,
        "schema_sha256": rules.SCHEMA_SHA256,
        "ActivityPointRewardCfg_sha256": rules.ACTIVITY_POINT_REWARD_CFG_SHA256,
        "ActivityPointRewardCfg_trace_sha256": rules.ACTIVITY_POINT_REWARD_CFG_TRACE_SHA256,
        "ActivityAccumulativeData_sha256": rules.ACTIVITY_ACCUMULATIVE_DATA_SHA256,
        "ActivityAccumulativeData_trace_sha256": rules.ACTIVITY_ACCUMULATIVE_DATA_TRACE_SHA256,
        "ActivityAccumulativeAction_sha256": rules.ACTIVITY_ACCUMULATIVE_ACTION_SHA256,
        "ActivityAccumulativeAction_trace_sha256": rules.ACTIVITY_ACCUMULATIVE_ACTION_TRACE_SHA256,
        "ActivityDataTemplate_sha256": rules.ACTIVITY_DATA_TEMPLATE_SHA256,
        "ActivityDataTemplate_trace_sha256": rules.ACTIVITY_DATA_TEMPLATE_TRACE_SHA256,
    },
    "activity_id": rules.ACTIVITY_ID,
    "reward_rows": {
        str(reward_id): {
            "need": row["need"],
            "need_item_id": row["need_item_id"],
            "reward_item_list": [
                {"id": item_id, "num": amount}
                for item_id, amount in row["reward_item_list"]
            ],
        }
        for reward_id, row in rules.REWARD_ROWS.items()
    },
    "wire": {
        "request_command": 60054,
        "request_fields": ["point_reward_id_list"],
        "response_command": 60055,
        "response_fields": ["result", "reward_list"],
        "batch": "1..10 unique IDs; preserve request order; all-or-nothing",
    },
    "provider": {
        "command": PROVIDER_COMMAND,
        "dependencies": list(DEPENDENCY_PROVIDER_COMMANDS),
        "receipt_field": "reward_list",
        "qualification": "60201.activity_id=3639701 and 60201.point >= each configured need",
        "receipt_effect": "append requested IDs only; omitted repeated reward_list is []",
        "economy": "do not consume point or need_item_id=79",
        "seed_owner": (
            "Select only seed records with command=60201 and values.activity_id=3639701; "
            "ignore other 60201 activities and reject duplicate Ash rows."
        ),
        "point_sync": (
            "Observe actual item-79 balance as strict int 0..INT32_MAX. "
            "For an existing Ash provider, update only point while preserving reward_list "
            "and other fields. Create the empty provider only when fresh=True; never "
            "reconstruct legacy claim history from a missing provider."
        ),
        "activity_window": (
            "Require one schema-valid 11001 activity row for 3639701. "
            "stop_time=0 is active; otherwise now<=stop_time and state=1. "
            "Do not add a start_time check."
        ),
    },
    "wallet": {
        "rewards": {
            "1": {"provider": 15009, "field": "currency_list", "wire_max": INT32_MAX},
            "2": {"provider": 15009, "field": "currency_list", "wire_max": INT32_MAX},
            "40103": {"provider": 17009, "field": "material_list", "wire_max": UINT32_MAX},
        },
        "notifications": "one absolute 17023 inventory update before 60055; no 60201 push",
        "overflow": "validate the complete wallet delta and receipt candidate before publishing either",
    },
    "effects": {
        "tasks": False,
        "hero_notification": False,
        "provider_notification": False,
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("activity-point-reward-" + code)


def _uint(value: object, *, maximum: int = UINT32_MAX,
          positive: bool = False) -> bool:
    return (type(value) is int and (value > 0 if positive else value >= 0)
            and value <= maximum)


def _normalize_request(command: object, request: object) -> list[int] | None:
    if (type(command) is not int or command != 60054
            or type(request) is not dict
            or set(request) != {"point_reward_id_list"}):
        return None
    ids = request["point_reward_id_list"]
    if (type(ids) is not list or not 1 <= len(ids) <= len(rules.REWARD_IDS)
            or any(not _uint(reward_id, positive=True)
                   or reward_id not in rules.REWARD_ROWS for reward_id in ids)
            or len(ids) != len(set(ids))):
        return None
    return list(ids)


def make_transaction(command: object, request: object, now: object) -> dict | None:
    ids = _normalize_request(command, request)
    if ids is None or not _uint(now, positive=True):
        return None
    transaction = {
        "kind": "activity_point_reward",
        "target_id": ids[0],
        "items": [],
        "timestamp": now,
        "request": {"point_reward_id_list": ids},
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "activity_point_reward"
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    ids = _normalize_request(60054, transaction.get("request"))
    if (ids is None or transaction["target_id"] != ids[0]
            or transaction["request"] != {"point_reward_id_list": ids}):
        _fail("intent-invalid")


validate_transaction = validate_intent


def _activity_rows(values: object) -> tuple[dict, list[dict]]:
    provider = values.get(11001) if type(values) is dict else None
    rows = provider.get("activity_list") if type(provider) is dict else None
    if type(rows) is not list or len(rows) > _MAX_ACTIVITY_ROWS:
        _fail("activity-provider-invalid")
    matches = []
    for row in rows:
        if type(row) is not dict:
            _fail("activity-row-invalid")
        activity_id = row.get("activity_id")
        if not _uint(activity_id):
            _fail("activity-id-invalid")
        if (not _ACTIVITY_REQUIRED_FIELDS.issubset(row)
                or any(not _uint(row.get(field)) for field in _ACTIVITY_REQUIRED_FIELDS)
                or ("sub_activity_id_list" in row
                    and (type(row["sub_activity_id_list"]) is not list
                         or len(row["sub_activity_id_list"]) > _MAX_ACTIVITY_ROWS
                         or any(not _uint(item) for item in row["sub_activity_id_list"])) )):
            _fail("activity-row-invalid")
        if activity_id == rules.ACTIVITY_ID:
            matches.append(row)
    if len(matches) != 1:
        _fail("activity-row-missing-or-duplicate")
    return provider, matches


def _activity_is_open(values: object, now: object) -> bool:
    if not _uint(now, positive=True):
        _fail("timestamp-invalid")
    _provider, matches = _activity_rows(values)
    activity = matches[0]
    stop_time = activity["stop_time"]
    # ActivityDataTemplate.IsActivitying returns true immediately for stopTime == 0.
    if stop_time == 0:
        return True
    return now <= stop_time and activity["state"] == 1


def _read_activity_provider(value: object) -> tuple[dict, int, list[int]]:
    if type(value) is not dict:
        _fail("provider-missing-or-invalid")
    activity_id, point = value.get("activity_id"), value.get("point")
    if activity_id != rules.ACTIVITY_ID or not _uint(activity_id, positive=True):
        _fail("provider-activity-id-invalid")
    if not _uint(point):
        _fail("provider-point-invalid")
    receipts = value.get("reward_list", [])
    if (type(receipts) is not list or len(receipts) > _MAX_RECEIPTS
            or any(not _uint(reward_id) for reward_id in receipts)):
        _fail("provider-receipts-invalid")
    candidate = deepcopy(value)
    candidate.setdefault("reward_list", [])
    return candidate, point, list(receipts)


def select_seed_provider(records: object) -> dict | None:
    """Return the detached Ash 3639701 provider from seed records, if present."""
    if type(records) is not list:
        _fail("seed-records-invalid")
    selected = None
    for record in records:
        if (type(record) is not dict
                or type(record.get("command")) is not int
                or record.get("command") != PROVIDER_COMMAND):
            continue
        provider = record.get("values")
        if type(provider) is not dict:
            _fail("seed-provider-invalid")
        if provider.get("activity_id") != rules.ACTIVITY_ID:
            continue
        if selected is not None:
            _fail("seed-provider-duplicate")
        selected, _point, _receipts = _read_activity_provider(provider)
    return selected


def allowed_targets(values: object) -> dict[str, set[int]]:
    try:
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        _read_activity_provider(provider)
        _activity_rows(values)
    except (TypeError, ValueError):
        return {"activity_point_reward": set()}
    # Expose all ten configured IDs when the activity context is structurally
    # available; point thresholds, receipts, and the activity clock are gates
    # evaluated by the transaction projector.
    return {"activity_point_reward": set(rules.REWARD_IDS)}


def _reward_list(ids: list[int]) -> list[dict[str, int]]:
    return [
        {"id": item_id, "num": amount}
        for reward_id in ids
        for item_id, amount in rules.REWARD_ROWS[reward_id]["reward_item_list"]
    ]


def _qualify(ids: list[int], provider: object, values: object,
             now: object) -> tuple[dict, list[dict[str, int]]]:
    candidate, point, receipts = _read_activity_provider(provider)
    if not _activity_is_open(values, now):
        _fail("activity-inactive")
    receipt_set = set(receipts)
    for reward_id in ids:
        if reward_id in receipt_set:
            _fail("already-claimed")
        row = rules.REWARD_ROWS.get(reward_id)
        if (type(row) is not dict or row.get("activity_id") != rules.ACTIVITY_ID
                or row.get("need_item_id") != rules.NEED_ITEM_ID
                or point < row.get("need", UINT32_MAX + 1)):
            _fail("point-insufficient-or-rule-invalid")
    candidate["reward_list"].extend(ids)
    return candidate, _reward_list(ids)


def _wallet_rows(values: object) -> dict[tuple[int, int], dict]:
    if type(values) is not dict:
        _fail("wallet-values-invalid")
    result = {}
    for command, (field, maximum) in _WALLET_FIELDS.items():
        provider = values.get(command)
        rows = provider.get(field) if type(provider) is dict else None
        if type(rows) is not list or len(rows) > _MAX_WALLET_ROWS:
            _fail(f"wallet-provider-{command}-invalid")
        for row in rows:
            if type(row) is not dict:
                _fail("wallet-row-invalid")
            item_id, amount = row.get("id"), row.get("num")
            if (not _uint(item_id, positive=True) or not _uint(amount, maximum=maximum)
                    or (command == 15009
                        and set(row) not in ({"id", "num"}, {"id", "num", "time_valid"}))
                    or (command == 17009 and set(row) != {"id", "num"})
                    or ("time_valid" in row and not _uint(row["time_valid"]))):
                _fail("wallet-row-invalid")
            if item_id not in _TARGET_ITEM_IDS:
                continue
            route, _wallet_field, _max_amount = _WALLET_ROUTES[item_id]
            if route != command:
                _fail("wallet-item-source-conflict")
            if "time_valid" in row and row["time_valid"] != 0:
                _fail("wallet-item-expiring")
            key = (command, item_id)
            if key in result:
                _fail("wallet-item-duplicate")
            result[key] = row
    return result


def _validate_wallet(values: object, balances: object,
                     sources: object) -> dict[int, int]:
    if (type(balances) is not dict or type(sources) is not dict
            or balances is sources or set(balances) != set(sources)):
        _fail("wallet-state-invalid")
    rows = _wallet_rows(values)
    wallet = {}
    for item_id, (command, _field, maximum) in _WALLET_ROUTES.items():
        has_balance = item_id in balances
        has_source = item_id in sources
        if has_balance != has_source:
            _fail("wallet-source-missing")
        current = balances.get(item_id, 0)
        source = sources.get(item_id)
        if not _uint(current, maximum=maximum):
            _fail("wallet-amount-invalid")
        if has_source and (type(source) is not int or source != command):
            _fail("wallet-source-conflict")
        row = rows.get((command, item_id))
        if row is None:
            if has_balance and current != 0:
                _fail("wallet-provider-row-missing")
        elif has_balance:
            if current != row["num"]:
                _fail("wallet-provider-conflict")
        elif row["num"] != 0:
            _fail("wallet-provider-row-missing")
        wallet[item_id] = current
    return wallet


def _wallet_additions(rewards: list[dict[str, int]]) -> dict[int, int]:
    additions = {item_id: 0 for item_id in _TARGET_ITEM_ORDER}
    for row in rewards:
        item_id, amount = row["id"], row["num"]
        if item_id not in _WALLET_ROUTES or not _uint(amount, positive=True):
            _fail("reward-route-invalid")
        total = additions[item_id] + amount
        if total > _WALLET_ROUTES[item_id][2]:
            _fail("reward-overflow")
        additions[item_id] = total
    return {item_id: amount for item_id, amount in additions.items() if amount}


def _next_wallet(wallet: dict[int, int], balances: dict,
                 sources: dict, rewards: list[dict[str, int]]) -> tuple[dict, dict]:
    additions = _wallet_additions(rewards)
    next_balances, next_sources = dict(balances), dict(sources)
    for item_id, amount in additions.items():
        command, _field, maximum = _WALLET_ROUTES[item_id]
        current = wallet[item_id]
        if amount > maximum - current:
            _fail("wallet-overflow")
        next_balances[item_id] = current + amount
        next_sources[item_id] = command
    return next_balances, next_sources


def validate_response(command: object, request: object, response: object) -> bool:
    ids = _normalize_request(command, request)
    if (ids is None or type(response) is not dict
            or set(response) != {"result", "reward_list"}
            or type(response.get("result")) is not int or response["result"] != 0
            or type(response.get("reward_list")) is not list):
        return False
    rows = response["reward_list"]
    if any(type(row) is not dict or set(row) != {"id", "num"}
           or not _uint(row.get("id"), positive=True)
           or not _uint(row.get("num"), positive=True) for row in rows):
        return False
    return rows == _reward_list(ids)


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if _uint(result, positive=True) else 2
    return {"result": code, "reward_list": []}


class Projector:
    """Replay point-reward receipts over provider 60201 and wallet rewards."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = None
        if (type(provider) is dict
                and provider.get("activity_id") == rules.ACTIVITY_ID):
            _validated, _point, _receipts = _read_activity_provider(provider)
            self._provider = deepcopy(provider)
        self._response = {"result": 0, "reward_list": []}

    def observe_ash_balance(self, point: object, *, fresh: bool = False) -> bool:
        """Synchronize an observed item-79 balance without rebuilding legacy claims."""
        if type(fresh) is not bool:
            _fail("provider-fresh-flag-invalid")
        if not _uint(point, maximum=INT32_MAX):
            _fail("provider-point-invalid")
        if self._provider is None:
            if not fresh:
                return False
            candidate = {
                "activity_id": rules.ACTIVITY_ID,
                "point": point,
                "reward_list": [],
            }
        else:
            _validated, _old_point, _receipts = _read_activity_provider(self._provider)
            candidate = deepcopy(self._provider)
            candidate["point"] = point
        self._provider = candidate
        return True

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        provider, response_rows = _qualify(
            transaction["request"]["point_reward_id_list"], source, values,
            transaction["timestamp"],
        )
        trial = deepcopy(self)
        trial._provider = provider
        trial._response = {"result": 0, "reward_list": response_rows}
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("projection-state-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        wallet = _validate_wallet(values, balances, sources)
        rewards = deepcopy(trial._response["reward_list"])
        next_balances, next_sources = _next_wallet(wallet, balances, sources, rewards)

        # Publish only after the activity gate, claim batch, wallet source rows,
        # and all three resource overflow checks have succeeded.
        self._provider = trial._provider
        self._response = trial._response
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return rewards

    def render_into(self, values: object) -> dict:
        if type(values) is not dict or self._provider is None:
            _fail("render-provider-invalid")
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: object) -> dict:
        return self.render_into(values)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "INT32_MAX",
    "NO_TASK_EFFECT", "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND",
    "REPLAY_KEY", "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT",
    "RULES_SHA256", "TRANSACTION_KINDS", "UINT32_MAX", "Projector",
    "allowed_targets", "failure_response", "make_transaction", "select_seed_provider",
    "validate_intent",
    "validate_response",
]
