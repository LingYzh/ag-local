"""Local deterministic ordinary shop-2 purchases and daily refreshes.

This module is an independent gear-domain projector.  It owns only the shop-2
row inside provider 20009; the existing station/shop-10 projector owns its
existing behavior and is merged before this domain's partial provider patch.
"""
from __future__ import annotations

from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256

from v5_server.business import h08_daily_shop_rules as rules


PROVIDER_COMMAND = rules.PROVIDER_COMMAND
EXTRA_PROVIDER_COMMANDS = (13009,)
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009, 10503, 13009)
TRANSACTION_KINDS = frozenset({
    "daily_shop_assets_buy", "daily_shop_buy", "daily_shop_refresh",
})
TASK_TRANSACTION_KINDS = frozenset({"daily_shop_assets_buy"})
REPLAY_TASK_STATE = True
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RPC_SPECS = {}

UINT32_MAX = rules.UINT32_MAX
_LOCAL_ZONE = timezone(timedelta(hours=8))
_SHOP_FIELDS = frozenset({"shop_id", "refresh_times", "goods_list", "is_need_tag"})
_GOOD_FIELDS = frozenset({"goods_id", "buy_times", "next_refresh_timestamp"})
_ITEM_FIELDS = frozenset({"id", "num"})
_BUY_REQUEST_FIELDS = frozenset({"buy_goods_list", "shop_id", "buy_source"})
_ASSET_REQUEST_FIELDS = frozenset({"servant_uids", "equipment_uids"})
_SAFE_RPC_REASONS = frozenset({
    "unsupported-source", "invalid-rows", "duplicate-rows", "unknown-sku",
    "unsupported-buy-type", "invalid-quantity", "cost-mismatch", "store-unavailable",
    "projection-rejected", "insufficient-balance", "purchase-limit", "refresh-limit",
    "commit-rejected", "updated",
})


def _fail(code: str) -> None:
    raise ValueError(f"daily-shop-{code}")


def _uint(value: object, *, minimum: int = 0, maximum: int = UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _logical_day(timestamp: int) -> date:
    if not _uint(timestamp, minimum=1):
        _fail("time-invalid")
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    return (local - timedelta(hours=rules.DAILY_RESET_LOCAL_HOUR)).date()


def _next_boundary(timestamp: int) -> int:
    day = _logical_day(timestamp)
    next_day = day + timedelta(days=1)
    result = int(datetime.combine(
        next_day, time(rules.DAILY_RESET_LOCAL_HOUR), tzinfo=_LOCAL_ZONE,
    ).timestamp())
    if not _uint(result, minimum=1):
        _fail("refresh-boundary-invalid")
    return result


def _valid_boundary(timestamp: object) -> bool:
    if not _uint(timestamp, minimum=1):
        return False
    local = datetime.fromtimestamp(timestamp, _LOCAL_ZONE)
    return (local.hour == rules.DAILY_RESET_LOCAL_HOUR and local.minute == 0
            and local.second == 0 and local.microsecond == 0)


def _shop_info_from_provider(provider: object, *, required: bool = True) -> dict | None:
    if type(provider) is not dict:
        if required:
            _fail("provider-missing")
        return None
    rows = provider.get("shop_item_list")
    if type(rows) is not list:
        if required:
            _fail("provider-invalid")
        return None
    matches = [row for row in rows if type(row) is dict and row.get("shop_id") == rules.SHOP_ID]
    if len(matches) != 1:
        if required or matches:
            _fail("shop-state-missing" if not matches else "shop-state-duplicate")
        return None
    shop = matches[0]
    if (set(shop) != _SHOP_FIELDS or shop.get("shop_id") != rules.SHOP_ID
            or not _uint(shop.get("refresh_times"), maximum=rules.CONFIGURED_REFRESH_LIMIT)
            or type(shop.get("is_need_tag")) is not bool
            or type(shop.get("goods_list")) is not list
            or not shop["goods_list"]):
        _fail("shop-state-invalid")
    seen = set()
    for row in shop["goods_list"]:
        if (type(row) is not dict or set(row) != _GOOD_FIELDS
                or not _uint(row.get("goods_id"), minimum=1)
                or not _uint(row.get("buy_times"))
                or not _uint(row.get("next_refresh_timestamp"))
                or row["goods_id"] in seen):
            _fail("goods-state-invalid")
        seen.add(row["goods_id"])
    return shop


def _partial_provider(shop: dict) -> dict:
    return {"shop_item_list": [deepcopy(shop)]}


def merge_provider(base20009: object, patch20009: object) -> dict:
    """Merge the one-shop patch into the latest full provider, preserving others."""
    patch_shop = _shop_info_from_provider(patch20009)
    if type(base20009) is not dict:
        return _partial_provider(patch_shop)
    merged = deepcopy(base20009)
    base_rows = merged.get("shop_item_list")
    if base_rows is None:
        merged["shop_item_list"] = [deepcopy(patch_shop)]
        return merged
    if type(base_rows) is not list:
        _fail("provider-list-invalid")
    matches = [index for index, row in enumerate(base_rows)
               if type(row) is dict and row.get("shop_id") == rules.SHOP_ID]
    if len(matches) > 1:
        _fail("shop-state-duplicate")
    if matches:
        base_rows[matches[0]] = deepcopy(patch_shop)
    else:
        base_rows.append(deepcopy(patch_shop))
    return merged


def allowed_targets(values: dict | None = None) -> dict[str, set[int]]:
    """Enable this domain only when the seed has one valid shop-2 row."""
    if type(values) is not dict:
        return {}
    try:
        shop = _shop_info_from_provider(values.get(PROVIDER_COMMAND), required=False)
    except ValueError:
        return {}
    if shop is None:
        return {}
    return {kind: {rules.SHOP_ID} for kind in TRANSACTION_KINDS}


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str
            or transaction["kind"] not in TRANSACTION_KINDS
            or transaction.get("target_id") != rules.SHOP_ID
            or type(transaction.get("target_id")) is not int
            or not _uint(transaction.get("timestamp"), minimum=1)
            or type(transaction.get("request")) is not dict):
        _fail("intent-invalid")
    items = transaction.get("items")
    if transaction["kind"] == "daily_shop_refresh":
        if items != [] or transaction["request"] != {}:
            _fail("refresh-intent-invalid")
        return
    if (type(items) is not list or not 1 <= len(items) <= rules.MAX_BATCH_SIZE):
        _fail("buy-intent-invalid")
    seen = set()
    for item in items:
        if (type(item) is not dict or set(item) != _ITEM_FIELDS
                or not _uint(item.get("id"), minimum=1)
                or item["id"] not in rules.SHOP_RULES
                or not _uint(item.get("num"), minimum=1, maximum=rules.MAX_BUY_NUM)
                or item["id"] in seen):
            _fail("buy-intent-invalid")
        seen.add(item["id"])
    if transaction["kind"] == "daily_shop_buy":
        if transaction["request"] != {}:
            _fail("buy-intent-invalid")
        return
    if (set(transaction["request"]) != _ASSET_REQUEST_FIELDS
            or type(transaction["request"].get("servant_uids")) is not list
            or transaction["request"]["servant_uids"] != []
            or type(transaction["request"].get("equipment_uids")) is not list):
        _fail("buy-intent-invalid")
    equipment_count = sum(
        rules.SHOP_RULES[item["id"]].get("equipment_num", 0) * item["num"]
        for item in items
    )
    equipment_uids = transaction["request"]["equipment_uids"]
    if (len(equipment_uids) != equipment_count
            or any(not _uint(uid, minimum=1, maximum=(1 << 32) - 1)
                   for uid in equipment_uids)
            or equipment_uids != sorted(set(equipment_uids))):
        _fail("buy-intent-invalid")


def _seeded_candidate(seed_day: date, refresh_times: int, position: int) -> dict:
    candidates = rules.RULES_BY_POSITION.get(position)
    if not candidates:
        _fail("candidate-position-invalid")
    key = (f"{rules.SEED_ARTIFACT_SHA256}:{rules.SHOP_ID}:"
           f"{seed_day.isoformat()}:{refresh_times}:{position}").encode("ascii")
    ticket = int.from_bytes(sha256(key).digest(), "big") % sum(
        row["weight"] for row in candidates
    )
    for row in candidates:
        if ticket < row["weight"]:
            return row
        ticket -= row["weight"]
    _fail("candidate-weight-invalid")


def _goods_for_day(day: date, refresh_times: int, next_refresh: int) -> list[dict]:
    goods = []
    for position in rules.POSITIONS:
        selected = _seeded_candidate(day, refresh_times, position)
        goods.append({
            "goods_id": selected["goods_id"],
            "buy_times": 0,
            "next_refresh_timestamp": next_refresh,
        })
    goods.sort(key=lambda row: (
        rules.SHOP_RULES[row["goods_id"]]["shop_sort"], row["goods_id"],
    ))
    return goods


def _provider_has_list(values: dict, command: int, field: str) -> bool:
    provider = values.get(command)
    rows = provider.get(field) if type(provider) is dict else None
    if type(rows) is not list:
        return False
    ids = []
    for row in rows:
        if (type(row) is not dict or type(row.get("id")) is not int
                or not _uint(row.get("id"), minimum=1)):
            return False
        ids.append(row["id"])
    return len(ids) == len(set(ids))


def _provider_contains(values: dict, command: int, field: str, item_id: int) -> bool:
    provider = values.get(command)
    rows = provider.get(field) if type(provider) is dict else None
    return (type(rows) is list and any(
        type(row) is dict and type(row.get("id")) is int and row["id"] == item_id
        for row in rows
    ))


def _aggregate(rows: list[dict]) -> list[dict]:
    totals: dict[int, int] = {}
    for row in rows:
        ident, amount = row["id"], row["num"]
        total = totals.get(ident, 0) + amount
        if not _uint(total):
            _fail("aggregate-overflow")
        totals[ident] = total
    return [{"id": ident, "num": totals[ident]} for ident in sorted(totals)]


def _wallet_delta(value: object, sources: object) -> dict[int, int]:
    if type(value) is not dict or type(sources) is not dict:
        _fail("grant-wallet-invalid")
    result = {}
    for item_id, amount in value.items():
        if (not _uint(item_id, minimum=1) or not _uint(amount, minimum=1)
                or not _uint(sources.get(item_id), minimum=1)):
            _fail("grant-wallet-invalid")
        result[item_id] = amount
    if set(sources) < set(result):
        _fail("grant-wallet-source-missing")
    return result


def _grant_notifications(value: object) -> list[tuple[int, str, dict]]:
    if type(value) is not list:
        _fail("grant-notifications-invalid")
    result = []
    for row in value:
        if (type(row) not in (tuple, list) or len(row) != 3
                or not _uint(row[0], minimum=1)
                or type(row[1]) is not str or type(row[2]) is not dict):
            _fail("grant-notifications-invalid")
        result.append((row[0], row[1], deepcopy(row[2])))
    return result


def _merge_inventory_notifications(
    notifications: list[tuple[int, str, dict]],
) -> list[tuple[int, str, dict]]:
    """Combine entity and wallet deltas into one absolute p17 inventory push."""
    inventory_indexes = [index for index, row in enumerate(notifications) if row[0] == 17023]
    if len(inventory_indexes) < 2:
        return notifications
    index = inventory_indexes[0]
    command, message, base = notifications[index]
    merged = deepcopy(base)
    for other_index in inventory_indexes[1:]:
        other_command, other_message, other_values = notifications[other_index]
        if other_command != command or other_message != message:
            _fail("grant-notification-conflict")
        for field, value in other_values.items():
            if field not in merged:
                merged[field] = deepcopy(value)
                continue
            prior = merged[field]
            if prior == value:
                continue
            if type(prior) is not list or type(value) is not list:
                _fail("grant-notification-conflict")
            key = "equip_id" if field == "equip_list" else "id"
            by_id = {}
            for item in prior + value:
                if type(item) is not dict or type(item.get(key)) is not int:
                    _fail("grant-notification-conflict")
                ident = item[key]
                if ident in by_id and by_id[ident] != item:
                    _fail("grant-notification-conflict")
                by_id[ident] = deepcopy(item)
            merged[field] = [by_id[ident] for ident in sorted(by_id)]
    result = [row for row_index, row in enumerate(notifications)
              if row_index not in inventory_indexes]
    result.insert(index, (command, message, merged))
    return result


def _stock_map(shop: dict) -> dict[int, dict]:
    result = {}
    for row in shop["goods_list"]:
        if row["goods_id"] not in rules.SHOP_RULES:
            _fail("stock-contains-unsupported-good")
        result[row["goods_id"]] = row
    if len(result) != len(rules.POSITIONS):
        _fail("stock-position-count-invalid")
    positions = [rules.SHOP_RULES[ident]["position"] for ident in result]
    if set(positions) != set(rules.POSITIONS) or len(set(positions)) != len(positions):
        _fail("stock-position-invalid")
    return result


class Projector:
    """Replay-local shop-2 state; `_provider` always contains only shop 2."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: dict):
        if type(values) is not dict:
            _fail("projection-invalid")
        shop = _shop_info_from_provider(values.get(PROVIDER_COMMAND))
        self._seed_refresh_times = shop["refresh_times"]
        self._seed_next_refresh = min(
            row["next_refresh_timestamp"] for row in shop["goods_list"]
        )
        self._provider = _partial_provider(shop)
        self._cycle_day: date | None = None
        self._last_advance = 0
        clock = values.get(10503)
        self._seed_timestamp = (
            clock.get("timestamp") if type(clock) is dict
            and _uint(clock.get("timestamp"), minimum=1) else None
        )

    @property
    def shop_info(self) -> dict:
        return deepcopy(_shop_info_from_provider(self._provider))

    @property
    def response(self) -> dict:
        return {"result": 0, "changed_shop_info": self.shop_info}

    def values(self) -> dict:
        return {PROVIDER_COMMAND: deepcopy(self._provider)}

    def _set_shop(self, shop: dict) -> None:
        self._provider = _partial_provider(shop)

    def advance(self, timestamp: int) -> None:
        if not _uint(timestamp, minimum=1):
            _fail("time-invalid")
        if self._last_advance and timestamp < self._last_advance:
            return
        day = _logical_day(timestamp)
        next_refresh = _next_boundary(timestamp)
        current = self.shop_info
        if self._cycle_day is None:
            # Keep a seed count only when the imported provider's next daily
            # boundary agrees with this observation. Otherwise start a clean
            # local cycle. Stock and buys are always deterministic/local.
            seed_count = self._seed_refresh_times
            preserve_count = (
                timestamp < self._seed_next_refresh
                and _valid_boundary(self._seed_next_refresh)
                and self._seed_next_refresh == next_refresh
            )
            count = seed_count if preserve_count else 0
            current["refresh_times"] = count
            current["goods_list"] = _goods_for_day(day, count, next_refresh)
            self._cycle_day = day
        elif day > self._cycle_day:
            # A cold replay can skip several dates; the state is a function of
            # the current cycle, so one deterministic reset is sufficient.
            current["refresh_times"] = 0
            current["goods_list"] = _goods_for_day(day, 0, next_refresh)
            self._cycle_day = day
        else:
            # Keep the current stock and purchase counters within the cycle,
            # while normalizing every row to its common next boundary.
            for row in current["goods_list"]:
                row["next_refresh_timestamp"] = next_refresh
        self._set_shop(current)
        self._last_advance = timestamp

    def _preview(self, transaction: dict, own: dict, values: dict):
        trial = deepcopy(self)
        trial.advance(transaction["timestamp"])
        candidate = deepcopy(own)
        shop = trial.shop_info
        costs: dict[int, int] = {}
        rewards: list[dict] = []
        if transaction["kind"] == "daily_shop_refresh":
            refresh_times = shop["refresh_times"]
            if refresh_times >= rules.CONFIGURED_REFRESH_LIMIT:
                _fail("refresh-limit")
            costs[rules.MANUAL_REFRESH_COST_ID] = rules.MANUAL_REFRESH_COST_BY_COUNT[refresh_times]
            shop["refresh_times"] = refresh_times + 1
            shop["goods_list"] = _goods_for_day(
                trial._cycle_day, refresh_times + 1,
                _next_boundary(transaction["timestamp"]),
            )
            trial._set_shop(shop)
            trial._wallet_rewards = {}
            trial._wallet_sources = {}
            trial._provider_updates = {}
            trial._grant_notifications = []
            return trial, candidate, costs, rewards

        stock = _stock_map(shop)
        reward_items = []
        for requested in transaction["items"]:
            goods_id, quantity = requested["id"], requested["num"]
            rule = rules.SHOP_RULES[goods_id]
            row = stock.get(goods_id)
            if row is None:
                _fail("good-not-in-current-stock")
            if (rule["limit_num"] != -1
                    and row["buy_times"] > rule["limit_num"] - quantity):
                _fail("purchase-limit")
            if row["buy_times"] > UINT32_MAX - quantity:
                _fail("buy-times-overflow")
            total_cost = rule["cost_num"] * quantity
            total_reward = rule["reward_num"] * quantity
            if not _uint(total_cost, minimum=1) or not _uint(total_reward, minimum=1):
                _fail("purchase-overflow")
            costs[rule["cost_id"]] = costs.get(rule["cost_id"], 0) + total_cost
            if not _uint(costs[rule["cost_id"]], minimum=1):
                _fail("aggregate-overflow")
            reward_items.append({"id": rule["reward_id"], "num": total_reward})
            row["buy_times"] += quantity
        rewards = _aggregate(reward_items)
        if any(not _provider_has_list(values, command, field) for command, field in (
            (15009, "currency_list"), (17009, "material_list"),
        )):
            _fail("inventory-provider-missing")
        trial._wallet_rewards = {}
        trial._wallet_sources = {}
        trial._provider_updates = {}
        trial._grant_notifications = []
        if transaction["kind"] == "daily_shop_assets_buy":
            from v5_server.business.h08_item_grants import grant_rewards
            grant = grant_rewards(
                candidate, values, rewards, transaction["timestamp"],
                servant_uids=transaction["request"]["servant_uids"],
                equipment_uids=transaction["request"]["equipment_uids"],
            )
            if (type(grant.own) is not dict or type(grant.provider_updates) is not dict
                    or any(type(command) is not int or type(provider) is not dict
                           or command not in EXTRA_PROVIDER_COMMANDS
                           for command, provider in grant.provider_updates.items())):
                _fail("grant-provider-invalid")
            trial._wallet_rewards = _wallet_delta(
                grant.wallet_rewards, grant.wallet_sources,
            )
            trial._wallet_sources = deepcopy(grant.wallet_sources)
            trial._provider_updates = deepcopy(grant.provider_updates)
            trial._grant_notifications = _grant_notifications(grant.notifications)
            candidate = deepcopy(grant.own)
        trial._set_shop(shop)
        return trial, candidate, costs, rewards

    def preview(self, transaction: dict, own: dict, values: dict, *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        if PROVIDER_COMMAND in values:
            normalized = dict(values)
            normalized[PROVIDER_COMMAND] = merge_provider(
                values[PROVIDER_COMMAND], self._provider,
            )
        else:
            normalized = values
        return self._preview(transaction, own, normalized)

    def preview_for_tasks(self, transaction: dict, own: dict, values: dict,
                          *, shared: bool = False):
        trial, candidate, costs, _rewards = self.preview(
            transaction, own, values, shared=shared,
        )
        if transaction.get("kind") in {"daily_shop_buy", "daily_shop_refresh"}:
            # These two legacy intents used to be entirely invisible to task
            # projection. Keep replaying stock, but do not backfill gold spend.
            return trial, candidate, {}, {}
        return trial, candidate, costs, deepcopy(trial._wallet_rewards)

    def apply(self, transaction: dict, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, candidate, costs, rewards = self.preview(
            transaction, own, values, shared=True,
        )
        if not _provider_has_list(values, 15009, "currency_list"):
            _fail("currency-provider-missing")
        if not _provider_has_list(values, 17009, "material_list"):
            _fail("material-provider-missing")
        updated_balances, updated_sources = dict(balances), dict(sources)
        for item_id, amount in costs.items():
            if (item_id not in (1, 2) or updated_sources.get(item_id) != 15009
                    or not _uint(updated_balances.get(item_id))
                    or updated_balances[item_id] < amount
                    or not _provider_contains(values, 15009, "currency_list", item_id)):
                _fail("currency-insufficient")
            updated_balances[item_id] -= amount
        if transaction["kind"] == "daily_shop_assets_buy":
            for item_id, amount in trial._wallet_rewards.items():
                source = trial._wallet_sources[item_id]
                current = updated_balances.get(item_id, 0)
                if (source not in (15009, 17009, 58001)
                        or updated_sources.get(item_id, source) != source
                        or not _uint(current) or current > UINT32_MAX - amount):
                    _fail("grant-wallet-invalid")
                updated_balances[item_id] = current + amount
                updated_sources[item_id] = source
        else:
            for item in rewards:
                item_id, amount = item["id"], item["num"]
                if (item_id not in {row["reward_id"] for row in rules.SHOP_RULES.values()}
                        or any(row["reward_provider"] != 17009
                               for row in rules.SHOP_RULES.values()
                               if row["reward_id"] == item_id)):
                    _fail("reward-provider-invalid")
                source = updated_sources.get(item_id)
                current = updated_balances.get(item_id, 0)
                if (source not in (None, 17009) or not _uint(current)
                        or current > UINT32_MAX - amount):
                    _fail("reward-provider-invalid")
                updated_balances[item_id] = current + amount
                updated_sources[item_id] = 17009
        own.clear()
        own.update(candidate)
        balances.clear()
        balances.update(updated_balances)
        sources.clear()
        sources.update(updated_sources)
        self.__dict__.update(trial.__dict__)
        return deepcopy(rewards)

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        values[PROVIDER_COMMAND] = merge_provider(
            values.get(PROVIDER_COMMAND), self._provider,
        )
        return values

    def replay_into(self, values: dict) -> dict:
        from v5_server.business.h07_gear_rpc import merge_shop_provider
        values[PROVIDER_COMMAND] = merge_shop_provider(
            values.get(PROVIDER_COMMAND), self._provider, {rules.SHOP_ID},
            detached=False,
        )
        return values


def _intent(kind: str, items: list[dict], now: int,
            request: dict | None = None) -> dict:
    transaction = {
        "kind": kind,
        "target_id": rules.SHOP_ID,
        "items": deepcopy(items),
        "timestamp": now,
        "request": {} if request is None else deepcopy(request),
    }
    validate_intent(transaction)
    return transaction


def task_progress(transaction: object, wallet_rewards: object = None) -> dict[int, int]:
    if type(transaction) is not dict:
        return {}
    if transaction.get("kind") == "daily_shop_assets_buy":
        validate_intent(transaction)
        return {6005: 1}
    return {}


def _safe_cost_matches(items: object, rule: dict, quantity: int) -> bool:
    if type(items) is not list or len(items) != 1 or type(items[0]) is not dict:
        return False
    row = items[0]
    if set(row) not in ({"id", "num"}, {"id", "num", "time_valid"}):
        return False
    return (type(row.get("id")) is int and row["id"] == rule["cost_id"]
            and type(row.get("num")) is int
            and row["num"] == rule["cost_num"] * quantity
            and ("time_valid" not in row or row["time_valid"] == 0
                 and type(row["time_valid"]) is int))


def _rpc_failure(connection, frame, response_command: int,
                  response_message: str, *, timestamp: int | None = None):
    values = {"result": 2}
    if response_command == 20017:
        values["timestamp"] = timestamp or 1
    return connection._encode_owned_rpc_reply(
        frame, response_command, response_message, "daily_shop_rejected",
        response_values=values,
    )


def _shop_info_from_overlay(overlays: dict) -> dict | None:
    provider = overlays.get(PROVIDER_COMMAND)
    return _shop_info_from_provider(provider, required=False)


def _seed_values(plan) -> dict:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        _fail("seed-provider-missing")
    values = {
        row["command"]: deepcopy(row["values"])
        for row in records if type(row) is dict
        and type(row.get("command")) is int and type(row.get("values")) is dict
    }
    from v5_server.business.h07_gear_rpc import with_chapter_progress
    return with_chapter_progress(values, records)


def _project(plan, settings, now, balances, sources):
    overlays = {}
    plan._role_projection(
        now, settings, balances, sources,
        provider_overlays=overlays, provider_commands={PROVIDER_COMMAND},
    )
    shop = _shop_info_from_overlay(overlays)
    if shop is None:
        _fail("projection-rejected")
    return shop


def _reply(connection, frame, response_command: int, response_message: str,
           response_values: dict, *, notifications: list[tuple[int, str, dict]] | None = None,
           transaction: dict | None = None, revision: int | None = None):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError
    try:
        return connection._encode_owned_rpc_reply(
            frame, response_command, response_message, "daily_shop_updated",
            setting=("role_transaction", (transaction, revision)) if transaction is not None else None,
            response_values=response_values,
            notifications=notifications,
        )
    except (InitializationError, SettingsStoreError):
        return _rpc_failure(
            connection, frame, response_command, response_message,
            timestamp=response_values.get("timestamp"),
        )


def _inventory_push(before: dict, after: dict, sources: dict, seed_values: dict):
    from v5_server.business.h07_role_transactions import inventory_notification
    changed = sorted(item_id for item_id in set(before) | set(after)
                     if before.get(item_id, 0) != after.get(item_id, 0))
    if not changed:
        return None
    return inventory_notification(changed, after, sources, seed_values)


def _handle_buy(connection, frame, request: dict):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    if request.get("buy_source") != 0:
        return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
    rows = request.get("buy_goods_list")
    if type(rows) is not list or not 1 <= len(rows) <= rules.MAX_BATCH_SIZE:
        return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
    seen = set()
    intents = []
    costs = []
    for row in rows:
        if type(row) is not dict or set(row) != {"buy_id", "buy_num", "cost_items", "buy_type"}:
            return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
        goods_id, quantity, buy_type = row["buy_id"], row["buy_num"], row["buy_type"]
        if (not _uint(goods_id, minimum=1) or not _uint(quantity, minimum=1, maximum=rules.MAX_BUY_NUM)
                or not _uint(buy_type) or goods_id in seen):
            return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
        seen.add(goods_id)
        rule = rules.SHOP_RULES.get(goods_id)
        if rule is None:
            return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
        if buy_type != 0:
            return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
        if not _safe_cost_matches(row["cost_items"], rule, quantity):
            return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
        intents.append({"id": goods_id, "num": quantity})
        costs.append({"id": rule["cost_id"], "num": rule["cost_num"] * quantity})

    plan = connection._plan
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
    now = plan._now()
    try:
        settings = store.snapshot()
        equipment_count = sum(
            rules.SHOP_RULES[row["id"]].get("equipment_num", 0) * row["num"]
            for row in intents
        )
        equipment_uids = []
        if equipment_count:
            from v5_server.business.h07_gear_rpc import next_instance_ids
            equipment_uids = next_instance_ids(
                plan, settings, equipment_count, namespace="equip",
            )
        transaction = _intent(
            "daily_shop_assets_buy", sorted(intents, key=lambda row: row["id"]), now,
            {"servant_uids": [], "equipment_uids": equipment_uids},
        )
        _day, _days, initial, initial_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        provider_commands = {
            PROVIDER_COMMAND, *DEPENDENCY_PROVIDER_COMMANDS,
            *EXTRA_PROVIDER_COMMANDS,
        }
        before_overlays = {}
        before_own, before, before_sources, _before_rewards = plan._role_projection(
            now, settings, initial, initial_sources,
            provider_overlays=before_overlays, provider_commands=provider_commands,
        )
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        after_overlays = {}
        _own, after, after_sources, row_rewards = plan._role_projection(
            now, candidate, initial, initial_sources,
            provider_overlays=after_overlays, provider_commands=provider_commands,
        )
        if len(row_rewards) != len(candidate["role_transactions"]):
            return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")
        rewards = row_rewards[-1]
        seed_values = _seed_values(plan)
        preview_values = dict(seed_values)
        preview_values.update(before_overlays)
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        preview_values = preview_values_with_balances(
            preview_values, before, before_sources,
        )
        preview_values[14009] = before_own
        preview_projector = Projector(preview_values)
        grant_projection, _grant_own, _grant_costs, _grant_rewards = preview_projector.preview(
            transaction, before_own, preview_values, shared=True,
        )
        notifications = list(grant_projection._grant_notifications)
        wallet = _inventory_push(before, after, after_sources, seed_values)
        if wallet is not None:
            notifications.append(wallet)
        from v5_server.business.h07_task_rewards import task_progress_notifications
        task_notification = task_progress_notifications(
            seed_values, settings, candidate, now,
            checkpoint=getattr(plan, "_task_replay_checkpoint", None),
        )
        if task_notification is not None:
            notifications.append(task_notification)
        notifications = _merge_inventory_notifications(notifications)
        return _reply(
            connection, frame, 20013, "p20_pb.sc_20013",
            {"result": 0, "give_items": _aggregate(rewards),
             "cost_items": _aggregate(costs)},
            notifications=notifications, transaction=transaction,
            revision=settings["revision"],
        )
    except (ValueError, InitializationError, SettingsStoreError):
        return _rpc_failure(connection, frame, 20013, "p20_pb.sc_20013")


def _handle_refresh(connection, frame, request: dict):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    plan = connection._plan
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return _rpc_failure(connection, frame, 20015, "p20_pb.sc_20015")
    now = plan._now()
    transaction = _intent("daily_shop_refresh", [], now)
    try:
        settings = store.snapshot()
        _day, _days, initial, initial_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, before, _before_sources, _before_rewards = plan._role_projection(
            now, settings, initial, initial_sources,
        )
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        _own, after, after_sources, row_rewards = plan._role_projection(
            now, candidate, initial, initial_sources,
        )
        if len(row_rewards) != len(candidate["role_transactions"]):
            return _rpc_failure(connection, frame, 20015, "p20_pb.sc_20015")
        shop = _project(plan, candidate, now, initial, initial_sources)
        seed_values = _seed_values(plan)
        wallet = _inventory_push(before, after, after_sources, seed_values)
        notifications = [] if wallet is None else [wallet]
        notifications.append((20005, "p20_pb.sc_20005", {"changed_shop_info": shop}))
        return _reply(
            connection, frame, 20015, "p20_pb.sc_20015", {"result": 0},
            notifications=notifications, transaction=transaction,
            revision=settings["revision"],
        )
    except (ValueError, InitializationError, SettingsStoreError):
        return _rpc_failure(connection, frame, 20015, "p20_pb.sc_20015")


def _handle_shop_query(connection, frame):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    plan = connection._plan
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return _rpc_failure(connection, frame, 20017, "p20_pb.sc_20017", timestamp=plan._now())
    now = plan._now()
    try:
        settings = store.snapshot()
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        shop = _project(plan, settings, now, balances, sources)
        return connection._encode_owned_rpc_reply(
            frame, 20017, "p20_pb.sc_20017", "daily_shop_queried",
            response_values={"timestamp": now, "result": 0},
            notifications=[(20005, "p20_pb.sc_20005", {"changed_shop_info": shop})],
        )
    except (ValueError, InitializationError, SettingsStoreError):
        return _rpc_failure(connection, frame, 20017, "p20_pb.sc_20017", timestamp=now)


def handle_daily_shop_rpc(connection, frame):
    """Handle supported shop-2 purchase/refresh/synchronization RPCs."""
    command = getattr(frame, "command", None)
    if command not in (20012, 20014, 20016):
        return None
    if not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    if command == 20012:
        request = connection._decode_owned_rpc(
            frame, "p20_pb.cs_20012", "daily-shop-payload-invalid",
            _BUY_REQUEST_FIELDS, repeated_fields={"buy_goods_list"},
        )
        if request["shop_id"] != rules.SHOP_ID:
            return None
        return _handle_buy(connection, frame, request)
    if command == 20014:
        request = connection._decode_owned_rpc(
            frame, "p20_pb.cs_20014", "daily-shop-payload-invalid", {"shop_id"},
        )
        if request["shop_id"] != rules.SHOP_ID:
            return None
        return _handle_refresh(connection, frame, request)
    connection._decode_owned_rpc(frame, "p20_pb.cs_20016", "daily-shop-payload-invalid", set())
    return _handle_shop_query(connection, frame)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "Projector", "RESULT_ONLY_RESPONSE",
    "RPC_SPECS", "RULES_SHA256", "TASK_TRANSACTION_KINDS", "TRANSACTION_KINDS",
    "allowed_targets", "handle_daily_shop_rpc", "merge_provider", "task_progress",
    "validate_intent",
]

RULES_SHA256 = rules.RULES_SHA256
