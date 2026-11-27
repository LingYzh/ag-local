"""Fixed type-902 tasks. Ticket balances carry over while the earning cap resets weekly."""

from datetime import datetime, time, timedelta, timezone

TICKET = 61
COIN = 39
CAP = 100
MEALS = frozenset({"canteen_single_meal", "canteen_group_meal"})
INCOME = frozenset({"canteen_business_claim", "canteen_human_claim"})
COOKING = MEALS | INCOME | {"canteen_task_claim"}
HOME_EVENTS = COOKING | {"rhythm_game_settlement"}
TZ = timezone(timedelta(hours=8))
# AssignmentCfg: condition, target, awarded tickets. Every row also grants 800 coins.
TASKS = {
    10003: (2009, 12, 20),
    10004: (2009, 18, 25),
    10005: (2011, 3, 15),
    10006: (2011, 6, 20),
    10007: (2010, 3, 20),
    10008: (2021, 10000, 20),
    10009: (2021, 40000, 30),
    10010: (2008, 3, 20),
    10011: (2002, 6, 30),
    10012: (2003, 10, 30),
}


def week_end(now):
    from .h07_task_rewards import WEEKLY_REFRESH_HOUR, _weekly_epoch

    return int(
        datetime.combine(_weekly_epoch(now) + timedelta(days=7), time(WEEKLY_REFRESH_HOUR), TZ).timestamp()
    )


def synchronize(tasks, now, *, previous_end):
    end = week_end(now)
    if previous_end == end:
        return
    for ident, (_, need, _) in TASKS.items():
        row = tasks.get(ident)
        if previous_end is None and row is not None and row.get("expired_timestamp") in (0, end):
            tasks[ident] = dict(row, progress=min(need, row["progress"]), expired_timestamp=end)
        else:
            tasks[ident] = {"id": ident, "progress": 0, "complete_flag": 0, "expired_timestamp": end}


def advance(tasks, now, condition, amount):
    if type(amount) is not int or amount < 1:
        return []
    end = week_end(now)
    changes = []
    for ident, (event, target, _) in TASKS.items():
        if event != condition:
            continue
        row = tasks.get(ident)
        if row is None or row["expired_timestamp"] != end or row["complete_flag"]:
            continue
        progress = min(target, row["progress"] + amount)
        if progress != row["progress"]:
            tasks[ident] = updated = dict(row, progress=progress)
            changes.append(dict(updated))
    return changes


def points(tasks, values, now):
    end = week_end(now)
    captured = values.get(10503, {}).get("timestamp", 0)
    baseline = 0
    previous = set()
    if 0 < captured <= now and week_end(captured) == end:
        baseline = values.get(58191, {}).get("point", 0)
        previous = {
            r["id"]
            for r in values.get(28001, {}).get("assignment_list", ())
            if r["id"] in TASKS and r["complete_flag"]
        }
    if type(baseline) is not int or not 0 <= baseline <= CAP:
        raise ValueError("idol-weekly-baseline-invalid")
    return min(
        CAP,
        baseline
        + sum(
            award
            for i, (_, _, award) in TASKS.items()
            if i not in previous
            and tasks.get(i, {}).get("expired_timestamp") == end
            and tasks[i]["complete_flag"]
        ),
    )


def collect(tasks, ident, now, weekly_points, balances, sources):
    """Apply to trial copies; caller owns coupled task/wallet/weekly-point commit."""
    _, required, award = TASKS[ident]
    row = tasks.get(ident)
    if (
        type(weekly_points) is not int
        or not 0 <= weekly_points <= CAP
        or row is None
        or row["expired_timestamp"] != week_end(now)
        or row["progress"] < required
        or row["complete_flag"]
    ):
        raise ValueError("idol-weekly-not-claimable")
    gain = min(award, CAP - weekly_points)
    rewards = [{"id": COIN, "num": 800}]
    if gain:
        rewards.append({"id": TICKET, "num": gain})
    for item in rewards:
        i = item["id"]
        if (
            sources.get(i, 15009) != 15009
            or type(balances.get(i, 0)) is not int
            or not 0 <= balances.get(i, 0) <= 0xFFFFFFFF - item["num"]
        ):
            raise ValueError("idol-weekly-wallet-invalid")
    for item in rewards:
        i = item["id"]
        sources[i] = 15009
        balances[i] = balances.get(i, 0) + item["num"]
    tasks[ident] = dict(row, complete_flag=1)
    return rewards, weekly_points + gain


def notification(plan, projector, seed_values, now):
    owner = plan._sqlite_runtime.role_state["gear_projectors"].get(58191)
    provider = owner._provider if owner is not None else seed_values[58191]
    return 58191, "p58_pb.sc_58191", dict(provider, point=points(projector.tasks, seed_values, now))


def active(tasks, now):
    return tasks.get(10003, {}).get("expired_timestamp", 0) == week_end(now)


def meals_served(projector, home):
    return sum(
        projector._feed.get(r["archives_id"], {}).get("total_feed_times", r.get("total_feed_times", 0))
        for r in home["backhome_hero"]
    )


def home_event(tx, owner, home, before_meals):
    kind = tx["kind"]
    if kind in MEALS:
        return 2003, meals_served(owner, home) - before_meals
    if kind in INCOME:
        return 2021, owner._response["earnings"]
    if kind == "canteen_task_claim":
        return 2002, len(tx["request"]["claims"])
    if kind == "rhythm_game_settlement":
        return 2008, int(bool(owner._response["reward_list"]))
    raise ValueError("idol-weekly-unknown-home-event")
