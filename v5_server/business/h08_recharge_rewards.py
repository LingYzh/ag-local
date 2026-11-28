"""Atomic local claims for the pinned 34012/34013 and 34118/34119 rewards."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_item_grants
from v5_server.business import h08_recharge_rewards_rules as rules


PROVIDER_COMMAND = 34007
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009, 32009)
EXTRA_PROVIDER_COMMANDS = (32009,)
REPLAY_KEY = "h08_recharge_rewards"
TRANSACTION_KINDS = frozenset({
    "total_recharge_claim", "total_recharge_append", "version_recharge_claim",
})
RPC_SPECS = {
    34012: ("total_recharge_claim", "p34_pb.cs_34012", "p34_pb.sc_34013",
            {"id_list"}, {"id_list"}),
    34118: ("version_recharge_claim", "p34_pb.cs_34118", "p34_pb.sc_34119",
            {"id_list"}, {"id_list"}),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
USE_ITEM_GRANT_NOTIFICATIONS = True
RESULT_ONLY_RESPONSE = False

_UINT32_MAX = 0xFFFFFFFF
_MAX_TOTAL_IDS = len(rules.TOTAL_RECHARGE_ROWS)
_MAX_VERSION_IDS = len(rules.VERSION_RECHARGE_ROWS)
_COMMAND_BY_KIND = {
    "total_recharge_claim": 34012,
    "total_recharge_append": 34012,
    "version_recharge_claim": 34118,
}

RULES_DOCUMENT = {
    "provider_command": PROVIDER_COMMAND,
    "replay_key": REPLAY_KEY,
    "wire_contract": {
        "34012_request": ["id_list"],
        "34013_success": ["result", "receive_total_recharge_list", "reward_list"],
        "34118_request": ["id_list"],
        "34119_success": ["result", "receive_time_limit_recharge_list", "reward_list"],
        "append_marker": "isAppend is local callback state and is not a wire field",
    },
    "total_recharge": {
        "ordinary": "only current config version 2; unique current-version IDs; all thresholds met; none already received",
        "append": "only provider version 1; received list contains unique known version-1 IDs only; request exactly equals the new version-2 IDs mapped by each old threshold; every mapped threshold is met; append IDs and advance total_recharge_version to 2 atomically",
        "claimable_rows": "all version-2 rows route through durable wallet stacks or supported permanent 32009 profile unlocks",
    },
    "version_recharge": {
        "qualification": "request IDs belong to now_time_limit_version, are unique and unclaimed, and meet time_limit_recharge_num",
        "claimable_rows": "all rows in versions 1 and 2 route through durable wallet stacks or supported permanent 32009 profile unlocks",
        "version_update": "none",
    },
    "batch_policy": "reject the whole request on unknown, duplicate, mixed, claimed, unqualified, unsupported, or stale-version IDs; no partial state or wallet changes",
    "settings_store_caps": "for structurally valid 34007, expose all supported v2 total IDs for both total transaction kinds and all supported v1/v2 version IDs; projector checks current version, threshold, exact append set, and prior receipts",
    "wallet": "use h08_item_grants for durable 15009/17009 stacks and supported permanent 32009 profile unlocks; 15009 balances are int32 and 17009 balances uint32; preserve complete ledger source IDs; unsupported new equipment/servant instances fail closed",
    "effects": {
        "provider": "append the request IDs; total append additionally advances only total_recharge_version; return the projected full receive list",
        "payment": "none; this is reward claiming only",
        "tasks": "none",
        "notifications": "no 34007/14007/task push; forward h08_item_grants 17023 normal_items for permanent profile unlocks, then the shared wallet absolute delta",
        "client": "callback records request id_list; reads reward_list; does not consume the response receive list",
    },
    "source": {
        "bundle_sha256": rules.BUNDLE_SHA256,
        "schema_sha256": rules.SCHEMA_SHA256,
        "PayAction_sha256": rules.PAY_ACTION_SHA256,
        "PayAction_trace_sha256": rules.PAY_ACTION_TRACE_SHA256,
        "RechargeData_sha256": rules.RECHARGE_DATA_SHA256,
        "RechargeData_trace_sha256": rules.RECHARGE_DATA_TRACE_SHA256,
        "TotalRechargeCfg_sha256": rules.TOTAL_RECHARGE_CFG_SHA256,
        "TotalRechargeCfg_trace_sha256": rules.TOTAL_RECHARGE_CFG_TRACE_SHA256,
        "VersionRechargeCfg_sha256": rules.VERSION_RECHARGE_CFG_SHA256,
        "VersionRechargeCfg_trace_sha256": rules.VERSION_RECHARGE_CFG_TRACE_SHA256,
    },
    "total_recharge_rows": {
        str(key): {"version": row[0], "threshold": row[1], "reward": [
            {"id": item_id, "num": amount} for item_id, amount in row[2]
        ]} for key, row in rules.TOTAL_RECHARGE_ROWS.items()
    },
    "version_recharge_rows": {
        str(key): {"version": row[0], "threshold": row[1], "reward": [
            {"id": item_id, "num": amount} for item_id, amount in row[2]
        ]} for key, row in rules.VERSION_RECHARGE_ROWS.items()
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _grantable(command: int, reward_id: int) -> bool:
    rows = rules.TOTAL_RECHARGE_ROWS if command == 34012 else rules.VERSION_RECHARGE_ROWS
    row = rows.get(reward_id)
    if type(row) is not tuple or not row[2]:
        return False
    for item_id, amount in row[2]:
        item = h08_item_grants.ITEM_RULES.get(item_id)
        if (not _uint(item_id, positive=True) or not _uint(amount, positive=True)
                or type(item) is not dict or item.get("time_configured")):
            return False
        if h08_item_grants.wallet_provider(item_id) in (15009, 17009):
            continue
        # Fixed profile unlocks are persisted and notified by the existing grant router.
        if item.get("type") not in {11, 12, 23, 26}:
            return False
    return True


def _normalize_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"id_list"}):
        return None
    ids = request["id_list"]
    maximum = _MAX_TOTAL_IDS if command == 34012 else _MAX_VERSION_IDS
    rows = rules.TOTAL_RECHARGE_ROWS if command == 34012 else rules.VERSION_RECHARGE_ROWS
    if (type(ids) is not list or not 1 <= len(ids) <= maximum
            or any(not _uint(item_id, positive=True) or item_id not in rows for item_id in ids)
            or len(ids) != len(set(ids))
            or any(not _grantable(command, item_id) for item_id in ids)):
        return None
    return {"id_list": list(ids)}


def _read_received(value: object, rows: dict, field: str, maximum: int) -> tuple[dict, list[int]]:
    if type(value) is not dict:
        raise ValueError("recharge-provider-invalid")
    provider = deepcopy(value)
    received = provider.get(field, [])
    if (type(received) is not list or len(received) > maximum
            or any(not _uint(item_id, positive=True) or item_id not in rows
                   for item_id in received)
            or len(received) != len(set(received))):
        raise ValueError("recharge-received-list-invalid")
    if field in provider:
        provider[field] = list(received)
    return provider, list(received)


def _read_total_provider(value: object) -> tuple[dict, int, int, list[int]]:
    provider, received = _read_received(
        value, rules.TOTAL_RECHARGE_ROWS, "receive_total_recharge_list", _MAX_TOTAL_IDS,
    )
    total_num, version = provider.get("total_recharge_num"), provider.get("total_recharge_version")
    if not _uint(total_num) or not _uint(version):
        raise ValueError("recharge-total-provider-fields-invalid")
    return provider, total_num, version, received


def _read_version_provider(value: object) -> tuple[dict, int, int, list[int]]:
    provider, received = _read_received(
        value, rules.VERSION_RECHARGE_ROWS, "receive_time_limit_recharge_list", _MAX_VERSION_IDS,
    )
    total_num = provider.get("time_limit_recharge_num")
    version = provider.get("now_time_limit_version")
    configured_versions = {row[0] for row in rules.VERSION_RECHARGE_ROWS.values()}
    if (not _uint(total_num) or not _uint(version, positive=True)
            or version not in configured_versions):
        raise ValueError("recharge-version-provider-fields-invalid")
    return provider, total_num, version, received


def _reward_list(command: int, ids: list[int]) -> list[dict[str, int]]:
    rows = rules.TOTAL_RECHARGE_ROWS if command == 34012 else rules.VERSION_RECHARGE_ROWS
    return [
        {"id": item_id, "num": amount}
        for reward_id in ids
        for item_id, amount in rows[reward_id][2]
    ]


def _total_append_ids(received: list[int]) -> list[int]:
    target_ids = rules.TOTAL_IDS_BY_VERSION[rules.TOTAL_TARGET_VERSION]
    target_by_threshold = {}
    for item_id in target_ids:
        _version, threshold, _rewards = rules.TOTAL_RECHARGE_ROWS[item_id]
        if threshold in target_by_threshold:
            raise ValueError("recharge-target-threshold-duplicate")
        target_by_threshold[threshold] = item_id
    result = []
    for old_id in received:
        old_version, old_threshold, _old_rewards = rules.TOTAL_RECHARGE_ROWS[old_id]
        if old_version >= rules.TOTAL_TARGET_VERSION:
            raise ValueError("recharge-append-received-version-invalid")
        new_id = target_by_threshold.get(old_threshold)
        if new_id is None:
            raise ValueError("recharge-append-threshold-unmapped")
        result.append(new_id)
    if not result or len(result) != len(set(result)):
        raise ValueError("recharge-append-candidate-invalid")
    return result


def _validate_total_claim(ids: list[int], provider: dict) -> tuple[dict, list[int], bool]:
    candidate, total_num, version, received = _read_total_provider(provider)
    if version == rules.TOTAL_TARGET_VERSION:
        if any(rules.TOTAL_RECHARGE_ROWS[item_id][0] != version for item_id in ids):
            raise ValueError("recharge-total-id-version-invalid")
        if any(item_id in received for item_id in ids):
            raise ValueError("recharge-total-already-claimed")
        if any(total_num < rules.TOTAL_RECHARGE_ROWS[item_id][1] for item_id in ids):
            raise ValueError("recharge-total-qualification-insufficient")
        return candidate, received, False
    if version != rules.TOTAL_TARGET_VERSION - 1:
        raise ValueError("recharge-total-version-unsupported")
    expected = _total_append_ids(received)
    if ids != expected:
        raise ValueError("recharge-total-append-request-mismatch")
    if any(total_num < rules.TOTAL_RECHARGE_ROWS[item_id][1] for item_id in ids):
        raise ValueError("recharge-total-qualification-insufficient")
    return candidate, received, True


def _validate_version_claim(ids: list[int], provider: dict) -> tuple[dict, list[int]]:
    candidate, total_num, version, received = _read_version_provider(provider)
    for item_id in ids:
        row_version, threshold, _rewards = rules.VERSION_RECHARGE_ROWS[item_id]
        if row_version != version:
            raise ValueError("recharge-version-id-invalid")
        if item_id in received:
            raise ValueError("recharge-version-already-claimed")
        if total_num < threshold:
            raise ValueError("recharge-version-qualification-insufficient")
    return candidate, received


def _make_transaction(command: int, request: dict, now: int, kind: str) -> dict:
    transaction = {
        "kind": kind,
        "target_id": request["id_list"][0],
        "items": [],
        "timestamp": now,
        "request": deepcopy(request),
    }
    validate_intent(transaction)
    return transaction


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalize_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    kind = "total_recharge_claim" if command == 34012 else "version_recharge_claim"
    return _make_transaction(command, normalized, now, kind)


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None or type(values) is not dict:
        return None
    provider = values.get(PROVIDER_COMMAND)
    ids = transaction["request"]["id_list"]
    try:
        if command == 34012:
            _candidate, _received, append = _validate_total_claim(ids, provider)
            if append:
                transaction["kind"] = "total_recharge_append"
                validate_intent(transaction)
        else:
            _validate_version_claim(ids, provider)
    except ValueError:
        return None
    return transaction


def make_transaction_for_plan(command: object, request: object, now: object,
                              plan: object, settings: object) -> dict | None:
    """Classify the request against the provider state after committed replay."""
    if (type(settings) is not dict or not callable(getattr(plan, "_daily_sign_snapshot", None))
            or not callable(getattr(plan, "_role_projection", None))):
        return None
    try:
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays = {}
        plan._role_projection(
            now, settings, balances, sources, provider_overlays=overlays,
            provider_commands={PROVIDER_COMMAND},
        )
        provider = overlays.get(PROVIDER_COMMAND)
        if provider is None:
            seed = getattr(plan, "_seed", None)
            records = seed.get("records") if type(seed) is dict else None
            if type(records) is list:
                provider = next((row.get("values") for row in records
                                 if type(row) is dict and row.get("command") == PROVIDER_COMMAND), None)
    except (TypeError, ValueError):
        return None
    if type(provider) is not dict:
        return None
    return make_transaction_from_seed(command, request, now, {PROVIDER_COMMAND: provider})


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"), positive=True)):
        raise ValueError("recharge-reward-intent-invalid")
    command = _COMMAND_BY_KIND[transaction["kind"]]
    normalized = _normalize_request(command, transaction.get("request"))
    if (normalized is None or normalized != transaction["request"]
            or transaction["target_id"] != normalized["id_list"][0]):
        raise ValueError("recharge-reward-request-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    result = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is not dict:
        return result
    provider = values.get(PROVIDER_COMMAND)
    try:
        _candidate, _total_num, version, _received = _read_total_provider(provider)
        if version in {1, rules.TOTAL_TARGET_VERSION}:
            supported = {
                item_id for item_id in rules.TOTAL_IDS_BY_VERSION[rules.TOTAL_TARGET_VERSION]
                if _grantable(34012, item_id)
            }
            result["total_recharge_claim"].update(supported)
            result["total_recharge_append"].update(supported)
    except (TypeError, ValueError):
        pass
    try:
        _candidate, _total_num, _version, _received = _read_version_provider(provider)
        result["version_recharge_claim"].update(
            item_id for item_id in rules.VERSION_RECHARGE_ROWS
            if _grantable(34118, item_id)
        )
    except (TypeError, ValueError):
        pass
    return result


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _normalize_request(command, request)
    if (normalized is None or type(response) is not dict
            or type(response.get("result")) is not int or response.get("result") != 0
            or type(response.get("reward_list")) is not list):
        return False
    ids = normalized["id_list"]
    if command == 34012:
        field, rows, maximum = "receive_total_recharge_list", rules.TOTAL_RECHARGE_ROWS, _MAX_TOTAL_IDS
    elif command == 34118:
        field, rows, maximum = "receive_time_limit_recharge_list", rules.VERSION_RECHARGE_ROWS, _MAX_VERSION_IDS
    else:
        return False
    if set(response) != {"result", field, "reward_list"}:
        return False
    received = response.get(field)
    if (type(received) is not list or len(received) > maximum
            or any(not _uint(item_id, positive=True) or item_id not in rows for item_id in received)
            or len(received) != len(set(received)) or not set(ids).issubset(received)):
        return False
    rewards = response["reward_list"]
    if any(type(row) is not dict or set(row) != {"id", "num"}
           or not _uint(row.get("id"), positive=True)
           or not _uint(row.get("num"), positive=True) for row in rewards):
        return False
    return rewards == _reward_list(command, ids)


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if _uint(result, positive=True) else 2
    if command == 34012:
        return {"result": code, "receive_total_recharge_list": [], "reward_list": []}
    return {"result": code, "receive_time_limit_recharge_list": [], "reward_list": []}


class Projector:
    """Replay claim state over 34007 and route fixed rewards through item grants."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._response = {"result": 0, "reward_list": []}
        self._touched_fields: set[str] = set()
        self._provider_updates: dict[int, dict] = {}
        self._notifications: list[tuple[int, str, dict]] = []
        self._grant_notifications: list[tuple[int, str, dict]] = []
        self._wallet_rewards: dict[int, int] = {}
        self._wallet_sources: dict[int, int] = {}

    @staticmethod
    def _grant(own: dict, values: dict, rewards: list[dict[str, int]], timestamp: int):
        grant = h08_item_grants.grant_rewards(own, values, rewards, timestamp)
        expected_rewards: dict[int, int] = {}
        expected_sources: dict[int, int] = {}
        for row in rewards:
            item_id, amount = row["id"], row["num"]
            item_rule = h08_item_grants.ITEM_RULES.get(item_id)
            source = h08_item_grants.wallet_provider(item_id)
            if source in (15009, 17009):
                expected_rewards[item_id] = expected_rewards.get(item_id, 0) + amount
                expected_sources[item_id] = source
            elif (type(item_rule) is not dict or item_rule.get("type") not in {11, 12, 23, 26}
                    or item_rule.get("time_configured")):
                raise ValueError("recharge-reward-route-unsupported")
        updates = grant.provider_updates
        if (grant.own != own or type(updates) is not dict
                or any(command != 32009 or type(provider) is not dict
                       for command, provider in updates.items())
                or grant.wallet_rewards != expected_rewards
                or grant.wallet_sources != expected_sources
                or type(grant.notifications) is not list
                or any(type(note) is not tuple or len(note) != 3
                       or note[0] != 17023 or note[1] != "p17_pb.sc_17023"
                       or type(note[2]) is not dict for note in grant.notifications)):
            raise ValueError("recharge-reward-secondary-effect")
        return grant

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            raise ValueError("recharge-projection-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        candidate = deepcopy(source) if type(source) is dict else None
        if candidate is None:
            raise ValueError("recharge-provider-missing")
        kind = transaction["kind"]
        ids = transaction["request"]["id_list"]
        command = _COMMAND_BY_KIND[kind]
        touched = set(self._touched_fields)
        if command == 34012:
            candidate, received, append = _validate_total_claim(ids, candidate)
            if append != (kind == "total_recharge_append"):
                raise ValueError("recharge-total-claim-kind-mismatch")
            received = [*received, *ids]
            candidate["receive_total_recharge_list"] = received
            touched.add("receive_total_recharge_list")
            if append:
                candidate["total_recharge_version"] = rules.TOTAL_TARGET_VERSION
                touched.add("total_recharge_version")
            response = {
                "result": 0,
                "receive_total_recharge_list": list(received),
                "reward_list": _reward_list(command, ids),
            }
        else:
            candidate, received = _validate_version_claim(ids, candidate)
            received = [*received, *ids]
            candidate["receive_time_limit_recharge_list"] = received
            touched.add("receive_time_limit_recharge_list")
            response = {
                "result": 0,
                "receive_time_limit_recharge_list": list(received),
                "reward_list": _reward_list(command, ids),
            }
        grant = self._grant(own, values, response["reward_list"], transaction["timestamp"])
        trial = deepcopy(self)
        trial._provider = candidate
        trial._response = response
        trial._touched_fields = touched
        trial._provider_updates = deepcopy(grant.provider_updates)
        trial._notifications = deepcopy(grant.notifications)
        trial._grant_notifications = deepcopy(grant.notifications)
        trial._wallet_rewards = deepcopy(grant.wallet_rewards)
        trial._wallet_sources = deepcopy(grant.wallet_sources)
        return trial, grant.own if shared else deepcopy(grant.own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            raise ValueError("recharge-wallet-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            raise ValueError("recharge-unexpected-cost")
        rewards = deepcopy(trial._response["reward_list"])
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in trial._wallet_rewards.items():
            source = trial._wallet_sources.get(item_id)
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            current = next_balances.get(item_id, 0)
            existing_source = next_sources.get(item_id)
            maximum = 0x7FFFFFFF if source == 15009 else _UINT32_MAX
            if (has_balance != has_source or not _uint(current)
                    or (has_source and existing_source != source)
                    or amount > maximum - current):
                raise ValueError("recharge-wallet-overflow-or-source")
            next_balances[item_id] = current + amount
            next_sources[item_id] = source
        self._provider = trial._provider
        self._response = trial._response
        self._touched_fields = trial._touched_fields
        self._provider_updates = trial._provider_updates
        self._notifications = trial._notifications
        self._grant_notifications = trial._grant_notifications
        self._wallet_rewards = trial._wallet_rewards
        self._wallet_sources = trial._wallet_sources
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return rewards

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            raise ValueError("recharge-render-values-invalid")
        if not self._touched_fields:
            return values
        if self._provider is None:
            raise ValueError("recharge-provider-missing")
        source = values.get(PROVIDER_COMMAND)
        if type(source) is dict:
            provider = deepcopy(source) if detached else dict(source)
        else:
            provider = deepcopy(self._provider)
        for field in self._touched_fields:
            provider[field] = deepcopy(self._provider[field])
        values[PROVIDER_COMMAND] = provider
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "Projector",
    "REPLAY_KEY", "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT",
    "RULES_SHA256", "TRANSACTION_KINDS", "USE_ITEM_GRANT_NOTIFICATIONS",
    "allowed_targets", "failure_response",
    "make_transaction", "make_transaction_from_seed", "validate_intent",
    "make_transaction_for_plan",
    "validate_response", "validate_transaction",
]


def local_month_card(plan):
    seed = getattr(plan, '_month_card_seed', None) or {}
    runtime = getattr(plan, '_sqlite_runtime', None)
    if runtime is None:
        return seed
    local = runtime.store.index_map('local-order-rights').get('monthly')
    if local is None:
        return seed
    return {**seed, 'monthly_card_num': 1, 'monthly_card_timestamp': local['until']}


def _renew_month(plan, timestamp, old_end):
    today = plan._logical_daily_sign_day(timestamp)
    start = plan._claim_day_start(today)
    # Inclusive expiry: purchase day plus the following 29 business days.
    end = max(old_end, start - 1) + 30 * 86400
    if end > 2**32 - 1:
        raise ValueError('order-month-expiry-overflow')
    return end


def month_card_after_purchase(plan, timestamp):
    card = local_month_card(plan)
    end = card['monthly_card_timestamp'] if card['monthly_card_num'] else 0
    day = plan._logical_daily_sign_day(timestamp)
    settings = plan._settings_store.snapshot()
    is_signed = plan._continuous_reward_state(day, settings)[2]
    return {'monthly_card_num': 1, 'monthly_card_timestamp': _renew_month(plan, timestamp, end),
            'is_sign': is_signed}


def extend_order_indexes(store, indexes, transactions, plan):
    for tx in transactions:
        if tx['kind'] != 'local_product_order':
            continue
        ident = tx['request']['product_id']
        if ident not in rules.MONTH_PRODUCTS:
            continue
        view = indexes.get('local-order-rights')
        if view is None:
            view = store.index_map('local-order-rights')
        previous = view.get('monthly')
        now = tx['timestamp']
        seed = plan._month_card_seed
        end = (previous['until'] if previous else
               seed['monthly_card_timestamp'] if seed['monthly_card_num'] else 0)
        view['monthly'] = {'until': _renew_month(plan, now, end)}
        indexes[view.namespace] = view


def build_fulfillment(plan, product, order_id, timestamp, settings):
    from . import h07_passport as passport
    txs = []
    if product['kind'] == 'costume_voucher':
        from .h08_configured_shop import _permanent_asset_owned
        _, _, base, sources = plan._daily_sign_snapshot(timestamp, settings, include_role_transactions=False)
        own, wallet, _, _ = plan._role_projection(timestamp, settings, base, sources)
        if wallet.get(1037011, 0) or _permanent_asset_owned((8, 1037, 103701), own, {}, timestamp):
            raise ValueError('order-costume-already-owned')
    if product['kind'] == 'passport':
        projector = plan._sqlite_runtime.role_state.get('passport_projector')
        if projector is None:
            values = {r['command']: r['values'] for r in plan._seed['records']}
            projector = passport.PassportProjector(values)
        if not projector.enabled:
            raise ValueError('order-pass-season-unavailable')
        period = passport.period_maintenance_intents(projector, timestamp)
        txs.extend(period)
        ident = product['product_id']
        tier = (3 if ident in rules.UPGRADE_PASS_PRODUCTS else
                2 if ident in rules.DEEP_PASS_PRODUCTS else 1)
        projector.require_local_tier(tier, timestamp, period=period)
        txs.append({'kind': 'passport_local_entitlement', 'target_id': tier,
                    'items': [], 'timestamp': timestamp})
    return {'items': [{'id': ident, 'num': count} for ident, count in product['items']],
            'transactions': txs}
