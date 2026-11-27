"""Native backhome rhythm settlement rules for RPC 58154."""
from __future__ import annotations

from copy import deepcopy

COMMAND = 58154
RESPONSE_COMMAND = 58155
KIND = "rhythm_game_settlement"
PROVIDER_COMMAND = 58001
DAILY_STATE_KEY = "_rhythm_game_daily_claim_key"
UINT32_MAX = 0xFFFFFFFF
MAX_PERCENTAGE_COMPLETE = 200
REWARD = [{"id": 39, "num": 1000}]
VALID_STAGE_IDS = frozenset({1, 2, 3})
REPLAY_KEY = (PROVIDER_COMMAND, "canteen_task_claim")
RPC_SPEC = (
    KIND,
    "p58_pb.cs_58154",
    "p58_pb.sc_58155",
    {"stage_id", "percentage_complete", "hero_id"},
    set(),
)


def uint32(value: object, *, positive: bool = False) -> bool:
    return (
        type(value) is int
        and 0 <= value <= UINT32_MAX
        and (not positive or value > 0)
    )


def _request_valid(request: object) -> bool:
    return (
        type(request) is dict
        and set(request) == {"stage_id", "percentage_complete", "hero_id"}
        and type(request["stage_id"]) is int
        and request["stage_id"] in VALID_STAGE_IDS
        and type(request["percentage_complete"]) is int
        and 0 <= request["percentage_complete"] <= MAX_PERCENTAGE_COMPLETE
        and uint32(request["hero_id"], positive=True)
    )


def daily_cycle_key(timestamp: object) -> int:
    if not uint32(timestamp, positive=True):
        raise ValueError("rhythm-timestamp-invalid")
    from datetime import datetime, timedelta, timezone

    utc8 = timezone(timedelta(hours=8))
    current = datetime.fromtimestamp(timestamp, utc8)
    today_5am = current.replace(hour=5, minute=0, second=0, microsecond=0)
    cycle = today_5am if current >= today_5am else today_5am - timedelta(days=1)
    cycle_key = int(cycle.timestamp())
    if not uint32(cycle_key, positive=True):
        raise ValueError("rhythm-daily-cycle-invalid")
    return cycle_key


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if command != COMMAND or not _request_valid(request) or not uint32(now, positive=True):
        return None
    cycle_key = daily_cycle_key(now)
    return {
        "kind": KIND,
        "target_id": 1,
        "items": [],
        "timestamp": now,
        "daily_cycle_key": cycle_key,
        "request": deepcopy(request),
    }


def validate_intent(transaction: object) -> None:
    if (
        type(transaction) is not dict
        or set(transaction)
        != {"kind", "target_id", "items", "timestamp", "daily_cycle_key", "request"}
        or transaction.get("kind") != KIND
        or type(transaction.get("target_id")) is not int
        or transaction["target_id"] != 1
        or transaction.get("items") != []
        or type(transaction.get("items")) is not list
        or not uint32(transaction.get("timestamp"), positive=True)
        or not _request_valid(transaction.get("request"))
        or not uint32(transaction.get("daily_cycle_key"), positive=True)
    ):
        raise ValueError("rhythm-intent-invalid")
    expected = make_transaction(COMMAND, transaction["request"], transaction["timestamp"])
    if expected != transaction:
        raise ValueError("rhythm-intent-invalid")


def allowed_targets(values: object) -> dict[str, set[int]]:
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    rows = provider.get("backhome_hero") if type(provider) is dict else None
    return {KIND: {1} if type(rows) is list and rows else set()}


def validate_response(command: object, request: object, response: object) -> bool:
    if command != COMMAND or type(response) is not dict or response.get("result") != 0:
        return False
    if set(response) != {"result", "reward_list", "fatigue"}:
        return False
    rewards = response["reward_list"]
    if type(rewards) is not list or not uint32(response["fatigue"]):
        return False
    return rewards in ([], REWARD)


def failure_response(command: object, request: object, result: object) -> dict:
    if command == COMMAND and uint32(result):
        return {"result": result, "reward_list": []}
    return {"result": result if uint32(result) else 2}


def _archive_id(hero_id: int) -> int:
    if hero_id == 0:
        return 1084
    from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS

    return next(
        (archive_id for archive_id, forms in ARCHIVE_HERO_IDS.items() if hero_id in forms),
        None,
    )


def mutate(projector, transaction, own, values, balances, sources):
    """Apply the upstream daily item and fatigue effects to the shared projector."""
    validate_intent(transaction)
    if type(own) is not dict or type(values) is not dict:
        raise ValueError("rhythm-state-invalid")
    if type(balances) is not dict or type(sources) is not dict or balances is sources:
        raise ValueError("rhythm-wallet-invalid")

    cycle_key = transaction["daily_cycle_key"]
    states = getattr(projector, "_recovery_state", None)
    if type(states) is not dict:
        raise ValueError("rhythm-daily-state-invalid")
    prior_key = states.get(DAILY_STATE_KEY)
    if prior_key is not None and not uint32(prior_key, positive=True):
        raise ValueError("rhythm-daily-state-invalid")

    home_values = projector.render_into(deepcopy(values))
    home = home_values.get(PROVIDER_COMMAND)
    rows = home.get("backhome_hero") if type(home) is dict else None
    if type(rows) is not list:
        raise ValueError("rhythm-home-invalid")
    by_archive = {}
    for row in rows:
        if (
            type(row) is not dict
            or not uint32(row.get("archives_id"), positive=True)
            or not uint32(row.get("hero_id"), positive=True)
            or not uint32(row.get("fatigue"))
            or row["archives_id"] in by_archive
        ):
            raise ValueError("rhythm-home-invalid")
        by_archive[row["archives_id"]] = row

    archive = _archive_id(transaction["request"]["hero_id"])
    owned_archives = own.get("archives")
    if archive is None or type(owned_archives) is not list or not any(
        type(row) is dict and row.get("archive_id") == archive for row in owned_archives
    ):
        raise ValueError("rhythm-hero-not-owned")
    hero = by_archive.get(archive)
    current_fatigue = 120 if hero is None else hero["fatigue"]
    already_claimed = prior_key is not None and prior_key >= cycle_key
    reward_list = []
    next_fatigue = current_fatigue

    if not already_claimed:
        from v5_server.business import h08_item_grants
        from v5_server.business.h07_gear_rpc import preview_values_with_balances

        wallet_values = preview_values_with_balances(home_values, balances, sources)
        granted = h08_item_grants.grant_rewards(own, wallet_values, REWARD, transaction["timestamp"])
        expected_source = h08_item_grants.wallet_provider(39)
        if (
            expected_source != 15009
            or granted.wallet_rewards != {39: 1000}
            or granted.wallet_sources != {39: expected_source}
            or granted.provider_updates
            or granted.own != own
        ):
            raise ValueError("rhythm-wallet-route-invalid")
        if 39 in sources and sources[39] != expected_source:
            raise ValueError("rhythm-wallet-source-conflict")
        current_balance = balances.get(39, 0)
        if not uint32(current_balance) or current_balance > UINT32_MAX - granted.wallet_rewards[39]:
            raise ValueError("rhythm-wallet-overflow")
        balances[39] = current_balance + granted.wallet_rewards[39]
        sources[39] = expected_source

        next_fatigue = max(0, current_fatigue - 10)
        if hero is not None:
            projector._fatigue[hero["hero_id"]] = next_fatigue
        states[DAILY_STATE_KEY] = cycle_key
        reward_list = deepcopy(REWARD)

    notifications = []
    if hero is not None and next_fatigue != current_fatigue:
        notifications.append(
            (58027, "p58_pb.sc_58027", {
                "fatigue_list": [{"archives_id": archive, "fatigue": next_fatigue}],
            })
        )
    projector._response = {
        "result": 0,
        "reward_list": reward_list,
        "fatigue": next_fatigue,
    }
    projector._notifications = notifications
    return []
