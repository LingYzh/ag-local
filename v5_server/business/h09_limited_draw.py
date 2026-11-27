"""SQLite-backed, finite skin and oath draw pools for frozen PC RPCs."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from secrets import SystemRandom

from .h09_limited_draw_data import (
    ACTIVITY_THEME,
    CONFIG_SHA256,
    MAIN_ACTIVITY_ID,
    MAIN_ACTIVITY_TEMPLATE,
    POOL_ACTIVITY_IDS,
    POOL_ACTIVITY_TEMPLATE,
    POOLS as _POOL_DATA,
    STORY_IDS,
)


PROVIDER_COMMAND = -68152
REPLAY_KEY = "limited_draw_pools"
TRANSACTION_KINDS = frozenset({"skin_limited_draw", "oath_limited_draw"})
EXTRA_PROVIDER_COMMANDS = (13009, 17009, 32009, 46011, 58001)
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009, 32009, 14009)
NO_TASK_EFFECT = True
NOTIFY_HERO = True
NOTIFY_PROVIDER = False
RPC_SPECS = {}
_UINT32_MAX = 0xFFFFFFFF
_TICKET_PRICE = 120


def _fail(code: str) -> None:
    raise ValueError("limited-draw-" + code)


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _load_pools() -> dict[int, dict]:
    if type(_POOL_DATA) is not dict:
        _fail("pool-config-invalid")
    pools = {}
    for key, pool in _POOL_DATA.items():
        try:
            pool_id = int(key)
        except (TypeError, ValueError):
            _fail("pool-config-invalid")
        if (not _uint(pool_id, minimum=1) or type(pool) is not dict
                or pool.get("pool_id") != pool_id
                or pool.get("pool_type") not in (1, 2)
                or type(pool.get("activity_id")) is not list
                or not pool["activity_id"]
                or any(not _uint(item, minimum=1) for item in pool["activity_id"])
                or type(pool.get("drops")) is not dict or not pool["drops"]):
            _fail("pool-config-invalid")
        drops = {}
        for drop_key, row in pool["drops"].items():
            try:
                drop_id = int(drop_key)
            except (TypeError, ValueError):
                _fail("pool-config-invalid")
            if (not _uint(drop_id, minimum=1) or type(row) is not dict
                    or row.get("drop_id") != drop_id or row.get("pool_id") != pool_id
                    or not _uint(row.get("total"), minimum=1)
                    or not _uint(row.get("weight"), minimum=1)
                    or row.get("is_core") not in (0, 1)
                    or type(row.get("reward")) is not list or not row["reward"]):
                _fail("pool-config-invalid")
            rewards = []
            for reward in row["reward"]:
                if (type(reward) is not list or len(reward) != 2
                        or not _uint(reward[0], minimum=1)
                        or not _uint(reward[1], minimum=1)):
                    _fail("pool-config-invalid")
                rewards.append([reward[0], reward[1]])
            drops[drop_id] = dict(row, reward=rewards)
        pool = dict(pool, drops=drops)
        if pool["pool_type"] == 1:
            _cost(pool.get("cost_once"))
            _cost(pool.get("cost_ten_times"))
        else:
            _cost(pool.get("cost_once"))
        pools[pool_id] = pool
    if (len(pools) != 2 or pools.get(1025, {}).get("pool_type") != 1
            or pools.get(1026, {}).get("pool_type") != 2):
        _fail("pool-config-scope-invalid")
    return pools


def _cost(value: object) -> tuple[int, int]:
    if (type(value) is not list or len(value) != 2
            or not _uint(value[0], minimum=1) or not _uint(value[1], minimum=1)):
        _fail("pool-cost-invalid")
    return value[0], value[1]


POOLS = _load_pools()
RULES_DOCUMENT = {
    "config_sha256": CONFIG_SHA256,
    "pools": {pool_id: {
        "activity_id": pool["activity_id"],
        "pool_type": pool["pool_type"],
        "drop_ids": sorted(pool["drops"]),
    } for pool_id, pool in sorted(POOLS.items())},
    "ticket_fallback": {"currency_order": [1, 32], "per_missing_ticket": _TICKET_PRICE},
    "stock": "finite, weighted without replacement; skin pool guarantees a core drop every tenth draw",
    "activity_tree": {
        "main": MAIN_ACTIVITY_ID,
        "pool_activities": list(POOL_ACTIVITY_IDS),
        "theme": ACTIVITY_THEME,
        "main_template": MAIN_ACTIVITY_TEMPLATE,
        "pool_template": POOL_ACTIVITY_TEMPLATE,
        "story_ids": list(STORY_IDS),
    },
    "rpc": {"skin": 68152, "skin_reply": 68153, "skin_state": 68151,
            "oath": 68186, "oath_reply": 68187, "oath_state": 68185},
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _kind(pool: dict) -> str:
    return "skin_limited_draw" if pool["pool_type"] == 1 else "oath_limited_draw"


def allowed_targets(_values: object) -> dict[str, set[int]]:
    return {"skin_limited_draw": {1025}, "oath_limited_draw": {1026}}


def _initial_stock(pool_id: int) -> dict[int, int]:
    return {drop_id: row["total"] for drop_id, row in POOLS[pool_id]["drops"].items()}


def _remaining_rows(stock: dict[int, int]) -> list[list[int]]:
    return [[drop_id, stock[drop_id]] for drop_id in sorted(stock)]


def _requested_count(request: dict) -> int:
    return request["drop_type"] if request["command"] == 68152 else 1


def _advance_stock(pool_id: int, stock: dict[int, int], drop_ids: list[int],
                   requested: int) -> dict[int, int]:
    pool = POOLS[pool_id]
    remaining = dict(stock)
    total_available = sum(remaining.values())
    if requested <= 0 or requested > total_available or len(drop_ids) != requested:
        _fail("pool-empty-or-draw-count-invalid")
    for drop_id in drop_ids:
        available = [ident for ident, count in remaining.items() if count > 0]
        if not available:
            _fail("pool-stock-exhausted")
        total_drawn = sum(POOLS[pool_id]["drops"][ident]["total"] - count
                          for ident, count in remaining.items())
        core = [ident for ident in available if pool["drops"][ident]["is_core"] == 1]
        if (pool["pool_type"] == 1 and (total_drawn + 1) % 10 == 0 and core):
            available = core
        if drop_id not in available:
            _fail("draw-result-invalid")
        remaining[drop_id] -= 1
    return remaining


def _validate_request(pool_id: object, kind: object, request: object) -> None:
    pool = POOLS.get(pool_id) if type(pool_id) is int else None
    if type(pool) is not dict or kind != _kind(pool) or type(request) is not dict:
        _fail("intent-invalid")
    command = 68152 if kind == "skin_limited_draw" else 68186
    fields = ({"command", "activity_id", "drop_type", "drop_ids", "payment",
               "remaining_after", "request_id"} if command == 68152 else
              {"command", "activity_id", "card_index", "drop_ids", "payment",
               "remaining_after", "request_id"})
    if (set(request) != fields or request.get("command") != command
            or type(request.get("command")) is not int
            or request.get("activity_id") not in pool["activity_id"]
            or not _uint(request.get("activity_id"), minimum=1)):
        _fail("intent-invalid")
    requested = request.get("drop_type") if command == 68152 else 1
    if command == 68152 and (type(requested) is not int or requested not in (1, 10)):
        _fail("intent-invalid")
    if command == 68186 and (type(request.get("card_index")) is not int
                             or not 1 <= request["card_index"] <= _UINT32_MAX):
        _fail("intent-invalid")
    drops = request.get("drop_ids")
    if (type(drops) is not list or len(drops) != requested
            or any(not _uint(drop_id, minimum=1) or drop_id not in pool["drops"]
                   for drop_id in drops)):
        _fail("intent-invalid")
    payment = request.get("payment")
    if type(payment) is not list or not 1 <= len(payment) <= 3:
        _fail("intent-invalid")
    seen_payment = set()
    for row in payment:
        if (type(row) is not list or len(row) != 3
                or not _uint(row[0], minimum=1) or not _uint(row[1], minimum=1)
                or not _uint(row[2]) or (row[0], row[2]) in seen_payment):
            _fail("intent-invalid")
        seen_payment.add((row[0], row[2]))
        if row[0] not in (1, 32, *_cost(pool.get("cost_once"))[0:1]):
            _fail("intent-invalid")
    remaining_after = request.get("remaining_after")
    if (type(remaining_after) is not list or len(remaining_after) != len(pool["drops"])
            or any(type(row) is not list or len(row) != 2
                   or not _uint(row[0], minimum=1) or not _uint(row[1])
                   for row in remaining_after)
            or [row[0] for row in remaining_after] != sorted(pool["drops"])):
        _fail("intent-invalid")
    request_id = request.get("request_id")
    if (type(request_id) is not str or len(request_id) != 64
            or any(ch not in "0123456789abcdef" for ch in request_id)):
        _fail("intent-invalid")


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), minimum=1)
            or transaction.get("items") != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("transaction-invalid")
    _validate_request(transaction["target_id"], transaction["kind"], transaction["request"])


def validate_transaction(transaction: object) -> bool:
    try:
        validate_intent(transaction)
        return True
    except ValueError:
        return False


def _ticket_rows(values: dict, ticket_id: int, now: int) -> list[tuple[int, int]]:
    provider = values.get(17009) if type(values) is dict else None
    rows = provider.get("material_list") if type(provider) is dict else None
    if type(rows) is not list:
        _fail("ticket-provider-unavailable")
    counts: dict[int, int] = {}
    for row in rows:
        if type(row) is not dict or row.get("id") != ticket_id:
            continue
        valid = row.get("time_valid", 0)
        amount = row.get("num")
        if (not _uint(valid) or not _uint(amount) or not valid
                or (valid and valid <= now)):
            continue
        counts[valid] = counts.get(valid, 0) + amount
    return sorted((valid, amount) for valid, amount in counts.items() if amount)


def _payment_for(pool_id: int, requested: int, balances: dict[int, int],
                 sources: dict[int, int], values: dict, now: int) -> list[list[int]]:
    pool = POOLS[pool_id]
    costs = _cost(pool.get("cost_ten_times") if pool_id == 1025 and requested == 10
                  else pool.get("cost_once"))
    ticket_id, needed = costs
    payment: list[list[int]] = []
    permanent = balances.get(ticket_id, 0)
    if permanent and sources.get(ticket_id) != 17009:
        _fail("ticket-source-invalid")
    if ticket_id in sources and sources[ticket_id] != 17009:
        _fail("ticket-source-invalid")
    used = min(permanent, needed)
    if used:
        payment.append([ticket_id, used, 0])
    missing = needed - used
    for valid, amount in _ticket_rows(values, ticket_id, now):
        if not missing:
            break
        take = min(amount, missing)
        if take:
            payment.append([ticket_id, take, valid])
            missing -= take
    if missing:
        price = missing * _TICKET_PRICE
        gem = balances.get(1, 0)
        flower = balances.get(32, 0)
        if (1 in balances and sources.get(1) != 15009) or (32 in balances and sources.get(32) != 15009):
            _fail("currency-source-invalid")
        if gem >= price:
            payment.append([1, price, 0])
        elif flower >= price:
            payment.append([32, price, 0])
        else:
            _fail("inventory-insufficient")
    return payment


def _apply_payment(payment: list[list[int]], balances: dict[int, int],
                   sources: dict[int, int], values: dict) -> tuple[dict, dict, dict]:
    from v5_server.business.h08_configured_shop import _apply_wallet_delta

    next_balances, next_sources = dict(balances), dict(sources)
    currency_costs: dict[int, int] = {}
    timed = [row for row in payment if row[0] == 53219 or row[0] == 53220]
    for item_id, amount, valid in payment:
        if item_id in (1, 32):
            currency_costs[item_id] = currency_costs.get(item_id, 0) + amount
        elif valid == 0:
            if (sources.get(item_id) != 17009 or next_balances.get(item_id, 0) < amount):
                _fail("ticket-insufficient")
            next_balances[item_id] -= amount
        else:
            timed_row = _find_material_row(values, item_id, valid)
            if timed_row is None or timed_row.get("num", 0) < amount:
                _fail("timed-ticket-insufficient")
    next_balances, next_sources = _apply_wallet_delta(
        next_balances, next_sources, currency_costs, {}, {}, values,
    )
    timed_provider = None
    if any(valid for item_id, _amount, valid in timed):
        timed_provider = deepcopy(values[17009])
        for item_id, amount, valid in timed:
            if not valid:
                continue
            row = _find_material_row({17009: timed_provider}, item_id, valid)
            if row is None or row["num"] < amount:
                _fail("timed-ticket-insufficient")
            row["num"] -= amount
    grant_values = values
    if next_balances != balances or timed_provider is not None:
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        grant_values = preview_values_with_balances(values, next_balances, next_sources)
    if timed_provider is not None:
        grant_values[17009] = timed_provider
    return next_balances, next_sources, grant_values


def _find_material_row(values: dict, item_id: int, valid: int):
    provider = values.get(17009) if type(values) is dict else None
    rows = provider.get("material_list") if type(provider) is dict else None
    if type(rows) is not list:
        return None
    matches = [row for row in rows if type(row) is dict and row.get("id") == item_id
               and row.get("time_valid", 0) == valid]
    return matches[0] if len(matches) == 1 else None


def _pick_drop(pool: dict, stock: dict[int, int], total_drawn: int,
               rng: SystemRandom) -> int:
    available = [ident for ident, amount in stock.items() if amount > 0]
    if pool["pool_type"] == 1 and (total_drawn + 1) % 10 == 0:
        core = [ident for ident in available if pool["drops"][ident]["is_core"] == 1]
        if core:
            available = core
    weighted = [(ident, pool["drops"][ident]["weight"] * stock[ident]) for ident in available]
    total = sum(weight for _ident, weight in weighted)
    if total <= 0:
        _fail("pool-weight-invalid")
    ticket = rng.randrange(1, total + 1)
    for ident, weight in weighted:
        ticket -= weight
        if ticket <= 0:
            return ident
    _fail("pool-weight-invalid")


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, _values: object):
        self._provider = None
        self._remaining = {pool_id: _initial_stock(pool_id) for pool_id in POOLS}
        self._last_draw = {}
        self._provider_updates = {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        validate_intent(transaction)
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("projection-invalid")
        pool_id = transaction["target_id"]
        request = transaction["request"]
        pool = POOLS[pool_id]
        requested = _requested_count(request)
        payment = _payment_for(pool_id, requested, balances, sources, values,
                               transaction["timestamp"])
        if payment != request["payment"]:
            _fail("payment-fact-invalid")
        remaining = _advance_stock(pool_id, self._remaining[pool_id],
                                   request["drop_ids"], requested)
        if _remaining_rows(remaining) != request["remaining_after"]:
            _fail("stock-fact-invalid")

        paid_balances, paid_sources, grant_values = _apply_payment(
            payment, balances, sources, values,
        )
        rewards = [{"id": pair[0], "num": pair[1]}
                   for drop_id in request["drop_ids"]
                   for pair in pool["drops"][drop_id]["reward"]]
        from v5_server.business.h08_item_grants import grant_rewards
        grant = grant_rewards(own, grant_values, rewards, transaction["timestamp"])
        from v5_server.business.h08_configured_shop import _apply_wallet_delta
        final_balances, final_sources = _apply_wallet_delta(
            paid_balances, paid_sources, {}, grant.wallet_rewards,
            grant.wallet_sources, grant_values,
        )
        updates = dict(grant.provider_updates)
        if grant_values is not values and grant_values.get(17009) != values.get(17009):
            updates[17009] = grant_values[17009]

        self._remaining[pool_id] = remaining
        self._last_draw[pool_id] = list(request["drop_ids"])
        self._provider_updates = updates
        own.clear()
        own.update(grant.own)
        balances.clear()
        balances.update(final_balances)
        sources.clear()
        sources.update(final_sources)
        return deepcopy(rewards)

    def render_into(self, values: dict) -> dict:
        return values


def receipt_specs(transaction: object, proof: object, result: object) -> list[dict]:
    validate_intent(transaction)
    if (type(proof) is not dict or type(proof.get("before_projector")) is not Projector
            or type(proof.get("after_projector")) is not Projector
            or type(proof.get("values")) is not dict):
        _fail("receipt-proof-invalid")
    values = proof["values"]
    own = values.get("limited_draw_before_own")
    balances = values.get("limited_draw_before_balances")
    sources = values.get("limited_draw_before_sources")
    if (type(own) is not dict or type(balances) is not dict or type(sources) is not dict):
        _fail("receipt-before-state-invalid")
    trial = deepcopy(proof["before_projector"])
    trial_own, trial_balances, trial_sources = deepcopy(own), dict(balances), dict(sources)
    expected = trial.apply(transaction, trial_own, values, trial_balances, trial_sources)
    if (expected != result
            or vars(trial) != vars(proof["after_projector"])
            or trial_own != values.get("limited_draw_after_own")
            or trial_balances != values.get("limited_draw_after_balances")
            or trial_sources != values.get("limited_draw_after_sources")):
        _fail("receipt-transition-invalid")
    kind = transaction["kind"]
    request = transaction["request"]
    return [{
        "family": kind,
        "key": [kind + "-v1", request["request_id"]],
        "input": {"pool_id": transaction["target_id"], "request": deepcopy(request)},
        "result": {"items": deepcopy(expected)},
    }]


def remaining_from_ledger(settings: dict, pool_id: int, *, projector=None) -> dict[int, int]:
    if type(settings) is not dict or pool_id not in POOLS:
        _fail("state-unavailable")
    if isinstance(projector, Projector):
        return deepcopy(projector._remaining[pool_id])
    ledger = settings.get("role_transactions", [])
    if type(ledger) is not list:
        # The caller has just run the authoritative replay. Its lack of a
        # limited-draw projector means the pool has no persisted draw facts.
        return _initial_stock(pool_id)
    remaining = {ident: _initial_stock(ident) for ident in POOLS}
    for transaction in ledger:
        if type(transaction) is not dict or transaction.get("kind") not in TRANSACTION_KINDS:
            continue
        validate_intent(transaction)
        ident = transaction["target_id"]
        request = transaction["request"]
        stock = _advance_stock(ident, remaining[ident], request["drop_ids"],
                               _requested_count(request))
        if _remaining_rows(stock) != request["remaining_after"]:
            _fail("ledger-stock-invalid")
        remaining[ident] = stock
    return remaining[pool_id]


def _request_id(command: int, index: int, body: bytes) -> str:
    data = json.dumps({"command": command, "index": index,
                       "body_sha256": sha256(body).hexdigest()},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(data.encode("ascii")).hexdigest()


def _stored_request(settings: dict, request_id: str):
    ledger = settings.get("role_transactions", [])
    # HistoryView only permits bounded reads on the request path. A recent
    # ticket retry stays within this hot tail; full-history reconstruction is
    # already handled by the normal role projector.
    recent = ledger if type(ledger) is list else ledger[-128:]
    for transaction in reversed(recent):
        if (type(transaction) is dict and transaction.get("kind") in TRANSACTION_KINDS
                and type(transaction.get("request")) is dict
                and transaction["request"].get("request_id") == request_id):
            validate_intent(transaction)
            return transaction
    return None


def handle_story_read_rpc(connection, frame):
    if frame.command != 68162:
        return None
    request = connection._decode_owned_rpc(
        frame, "p68_pb.cs_68162", "limited-draw-story-payload-invalid",
        {"activity_id", "story_id"},
    )
    story_id = request.get("story_id")
    activity_id = request.get("activity_id")
    result = 2
    if (activity_id == MAIN_ACTIVITY_ID and _uint(story_id, minimum=1)
            and story_id in STORY_IDS):
        result = 0
    return connection._encode_owned_rpc_reply(
        frame, 68163, "p68_pb.sc_68163",
        "limited_draw_story_read_completed" if result == 0 else "limited_draw_story_read_rejected",
        response_values={"result": result}, response_position=0,
    )


def handle_rpc(connection, frame):
    if frame.command not in (68152, 68186):
        return None
    plan = connection._plan
    if (not getattr(plan, "_role_transactions_enabled", False)
            or getattr(plan, "_settings_store", None) is None
            or getattr(plan, "_sqlite_runtime", None) is None):
        return connection._encode_owned_rpc_reply(
            frame, frame.command + 1, "p68_pb.sc_%d" % (frame.command + 1),
            "limited_draw_unavailable", response_values={"result": 2},
        )
    fields = {"activity_id", "pool_id", "drop_type"} if frame.command == 68152 else {
        "activity_id", "pool_id", "card_index",
    }
    request = connection._decode_owned_rpc(
        frame, "p68_pb.cs_%d" % frame.command, "limited-draw-payload-invalid", fields,
    )

    def reply(result, *, transaction=None, revision=None, notifications=(), response_values=None):
        return connection._encode_owned_rpc_reply(
            frame, frame.command + 1, "p68_pb.sc_%d" % (frame.command + 1),
            "limited_draw_completed" if result == 0 else "limited_draw_rejected",
            setting=("role_transaction", (transaction, revision)) if transaction is not None else None,
            response_values={"result": result} if response_values is None else response_values,
            notifications=list(notifications), response_position=0,
        )

    try:
        settings = plan._settings_store.snapshot()
        now = plan._now()
        activity_id, pool_id = request.get("activity_id"), request.get("pool_id")
        pool = POOLS.get(pool_id) if type(pool_id) is int else None
        expected_type = 1 if frame.command == 68152 else 2
        if (type(pool) is not dict or pool["pool_type"] != expected_type
                or activity_id not in pool["activity_id"] or not _uint(activity_id, minimum=1)):
            return reply(2)
        if frame.command == 68152:
            drop_type = request.get("drop_type")
            if type(drop_type) is not int or drop_type not in (1, 10):
                return reply(2)
            card_index = None
        else:
            drop_type = None
            card_index = request.get("card_index")
            if not _uint(card_index, minimum=1):
                return reply(2)
        request_id = _request_id(frame.command, frame.index, frame.body)
        from v5_server.business.h07_gear_rpc import _seed_values, preview_values_with_balances
        from v5_server.business.h07_role_transactions import inventory_notification
        base_values = _seed_values(plan)
        _day, _signed, initial_balances, initial_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        before_overlays = {}
        before_own, before_balances, before_sources, _before_rewards = plan._role_projection(
            now, settings, initial_balances, initial_sources,
            provider_overlays=before_overlays,
            provider_commands={15009, 17009, 32009, 14009, 46011, 13009, 58001},
        )
        current_values = dict(base_values)
        current_values.update(before_overlays)
        current_values = preview_values_with_balances(current_values, before_balances, before_sources)
        projectors = getattr(getattr(plan, "_sqlite_runtime", None), "role_state", {}).get("gear_projectors", {})
        current_projector = projectors.get(REPLAY_KEY) if type(projectors) is dict else None
        duplicate = _stored_request(settings, request_id)
        if duplicate is not None:
            current_stock = remaining_from_ledger(
                settings, duplicate["target_id"], projector=current_projector,
            )
            command = duplicate["request"]["command"]
            notes = []
            result = (duplicate["request"]["drop_ids"] if command == 68152 else
                      [{"card_index": duplicate["request"]["card_index"],
                        "drop_id": duplicate["request"]["drop_ids"][0]}])
            return reply(0, notifications=notes,
                         response_values={"result": 0, "drop_list": result})
        current_stock = remaining_from_ledger(settings, pool_id, projector=current_projector)
        total_stock = sum(current_stock.values())
        actual_draws = drop_type or 1
        if actual_draws > total_stock:
            return reply(2)
        payment = _payment_for(pool_id, drop_type or 1, before_balances,
                               before_sources, current_values, now)
        chosen = []
        stock = dict(current_stock)
        rng = SystemRandom()
        for _ in range(actual_draws):
            total_drawn = sum(POOLS[pool_id]["drops"][ident]["total"] - count
                              for ident, count in stock.items())
            selected = _pick_drop(pool, stock, total_drawn, rng)
            chosen.append(selected)
            stock[selected] -= 1
        kind = _kind(pool)
        tx_request = {
            "command": frame.command,
            "activity_id": activity_id,
            "drop_type": drop_type,
            "drop_ids": chosen,
            "payment": payment,
            "remaining_after": _remaining_rows(stock),
            "request_id": request_id,
        } if frame.command == 68152 else {
            "command": frame.command,
            "activity_id": activity_id,
            "card_index": card_index,
            "drop_ids": chosen,
            "payment": payment,
            "remaining_after": _remaining_rows(stock),
            "request_id": request_id,
        }
        transaction = {"kind": kind, "target_id": pool_id, "items": [],
                       "timestamp": now, "request": tx_request}
        validate_intent(transaction)
        from v5_server.business.h08_configured_shop import _candidate_settings_with_transaction
        candidate = _candidate_settings_with_transaction(
            settings, settings["role_transactions"], transaction,
        )
        after_overlays = {}
        after_own, after_balances, after_sources, _after_rewards = plan._role_projection(
            now, candidate, initial_balances, initial_sources,
            provider_overlays=after_overlays,
            provider_commands={15009, 17009, 32009, 14009, 46011, 13009, 58001},
        )
        if len(after_overlays) > 7:
            return reply(2)
        notes = []
        changed_items = sorted(item_id for item_id in set(before_balances) | set(after_balances)
                               if before_balances.get(item_id, 0) != after_balances.get(item_id, 0))
        inventory = inventory_notification(changed_items, after_balances, after_sources, current_values) if changed_items else None
        if inventory is not None:
            notes.append(inventory)
        before_profile = before_overlays.get(32009, base_values.get(32009))
        after_profile = after_overlays.get(32009, before_profile)
        if after_profile != before_profile and type(after_profile) is dict:
            notes.append((32009, "p32_pb.sc_32009", after_profile))
        old_heroes = {row["hero_base_info"]["id"]: row for row in before_own.get("hero_info_list", [])}
        for hero in after_own.get("hero_info_list", []):
            hero_id = hero.get("hero_base_info", {}).get("id")
            if old_heroes.get(hero_id) != hero:
                notes.append((14007, "p14_pb.sc_14007", {"hero": hero}))
        if len(notes) > 8:
            return reply(2)
        response = ({"result": 0, "drop_list": chosen} if frame.command == 68152 else
                    {"result": 0, "drop_list": [{"card_index": card_index,
                                                   "drop_id": chosen[0]}]})
        return reply(0, transaction=transaction, revision=settings["revision"],
                     notifications=notes, response_values=response)
    except ValueError as error:
        from v5_server.business.h07_initialization import InitializationError
        if isinstance(error, InitializationError):
            raise
        if str(error).startswith("settings-store-"):
            raise
        return reply(2)
