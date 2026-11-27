"""Fixed PC 游园街贴票 tier rewards and native 58191 progress."""

from copy import deepcopy
from hashlib import sha256
import json
import secrets

from .h08_item_grants import grant_rewards

PROVIDER_COMMAND = 58191
KIND = "idol_rank_claim"
OPEN = "idol_weekly_open"
TRANSACTION_KINDS = frozenset({KIND, OPEN})
RPC_SPECS = {58192: (KIND, "p58_pb.cs_58192", "p58_pb.sc_58193", {"id", "select_list"}, {"select_list"})}
NO_TASK_EFFECT = True
TASK_TRANSACTION_KINDS = frozenset({OPEN})
NOTIFY_PROVIDER = True
USE_ITEM_GRANT_NOTIFICATIONS = True
TICKET = 61
THRESHOLDS = (100, 200, 300, 400)
PIECES = (
    11075,
    11076,
    11074,
    11055,
    11049,
    11158,
    11060,
    11061,
    11150,
    11015,
    11066,
    11093,
    11013,
    11058,
    11139,
    11032,
    11132,
    11127,
    11119,
    11067,
    11070,
    11071,
    11072,
    11052,
    11138,
    11081,
    11199,
    11111,
    11042,
    11094,
    11041,
    11024,
    11028,
)
RULES_DOCUMENT = {
    "request": 58192,
    "thresholds": THRESHOLDS,
    "fragments": PIECES,
    "count": 5,
    "currency": TICKET,
    "cycle": "fourth claim spends 400 then starts the next set",
}
from . import h08_idol_weekly as weekly

RULES_DOCUMENT.update(
    weekly_tasks=weekly.TASKS,
    weekly_cap=weekly.CAP,
    weekly_refresh="Monday 05:00 UTC+8",
    sources=["training", "completed food commissions", "restaurant earnings collected", "meals consumed"],
)
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def selection(rows):
    if type(rows) is not list or not 1 <= len(rows) <= 5:
        raise ValueError("idol-rank-selection-invalid")
    totals = {}
    for row in rows:
        if (
            type(row) is not dict
            or set(row) != {"id", "num"}
            or type(row["id"]) is not int
            or row["id"] not in PIECES
            or type(row["num"]) is not int
            or not 1 <= row["num"] <= 5
        ):
            raise ValueError("idol-rank-selection-invalid")
        totals[row["id"]] = totals.get(row["id"], 0) + row["num"]
    if sum(totals.values()) != 5:
        raise ValueError("idol-rank-selection-invalid")
    return [{"id": i, "num": num} for i, num in sorted(totals.items())]


def allowed_targets(values):
    enabled = type(values.get(PROVIDER_COMMAND)) is dict or values.get(0) == {"fresh_policy_version": 10}
    return {KIND: set(range(1, 5)) if enabled else set(), OPEN: {1} if enabled else set()}


def open_intent(now):
    from .h08_idol_weekly import week_end

    return {
        "kind": OPEN,
        "target_id": 1,
        "timestamp": now,
        "items": [],
        "request": {"week_end": week_end(now)},
    }


def make_transaction_for_plan(command, request, now, plan, settings):
    if command != 58192 or type(request) is not dict or set(request) != {"id", "select_list"}:
        return None
    rank = request["id"]
    if type(rank) is not int or rank not in (1, 2, 3, 4):
        return None
    role = plan._sqlite_runtime.role_state
    if role["balances"].get(TICKET, 0) < THRESHOLDS[rank - 1]:
        return None
    owner = role["gear_projectors"].get(PROVIDER_COMMAND)
    if rank == 4:
        items = selection(request["select_list"])
    elif request["select_list"]:
        return None
    else:
        items = [{"id": secrets.choice(PIECES), "num": 5}]
    return {
        "kind": KIND,
        "target_id": rank,
        "timestamp": now,
        "items": items,
        "request": {"cycle": owner._cycle if owner is not None else 0},
    }


def validate_intent(tx):
    if type(tx) is dict and tx.get("kind") == OPEN:
        if (
            type(tx.get("timestamp")) is not int
            or not 0 < tx["timestamp"] <= 0xFFFFFFFF
            or tx != open_intent(tx["timestamp"])
        ):
            raise ValueError("idol-weekly-open-invalid")
        return
    if (
        type(tx) is not dict
        or set(tx) != {"kind", "target_id", "timestamp", "items", "request"}
        or tx["kind"] != KIND
        or type(tx["target_id"]) is not int
        or tx["target_id"] not in (1, 2, 3, 4)
        or type(tx["timestamp"]) is not int
        or not 0 < tx["timestamp"] <= 0xFFFFFFFF
        or type(tx["request"]) is not dict
        or set(tx["request"]) != {"cycle"}
        or type(tx["request"]["cycle"]) is not int
        or tx["request"]["cycle"] < 0
        or selection(tx["items"]) != tx["items"]
        or tx["target_id"] != 4
        and len(tx["items"]) != 1
    ):
        raise ValueError("idol-rank-transaction-invalid")


class Projector:
    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND))
        if self._provider is None and values.get(0) == {"fresh_policy_version": 10}:
            self._provider = {"point": 0}
        self._cycle = 0
        self._end = 0
        self._response = {}
        self._notifications = []

    def preview(self, tx, own, values, *, shared=False):
        validate_intent(tx)
        rank = tx["target_id"]
        data = self._provider
        if type(data) is not dict:
            raise ValueError("idol-rank-cycle-invalid")
        if tx["kind"] == OPEN:
            trial = deepcopy(self)
            if tx["request"]["week_end"] <= self._end:
                raise ValueError("idol-weekly-clock-invalid")
            trial._end = tx["request"]["week_end"]
            return trial, own, {}, {}
        claimed = data.get("get_id_list", [])
        if type(claimed) is not list or sorted(claimed) != list(range(1, rank)):
            raise ValueError("idol-rank-tier-unavailable")
        grant = grant_rewards(own, values, tx["items"], tx["timestamp"], share_unchanged_own=shared)
        if grant.provider_updates or grant.wallet_rewards:
            raise ValueError("idol-rank-fragment-owner-invalid")
        trial = deepcopy(self)
        trial._provider["get_id_list"] = [] if rank == 4 else [*claimed, rank]
        trial._cycle += int(rank == 4)
        trial._response = {
            "result": 0,
            "get_id_list": list(trial._provider["get_id_list"]),
            "reward_list": deepcopy(tx["items"]),
        }
        trial._notifications = grant.notifications
        return trial, grant.own, {TICKET: 400} if rank == 4 else {}, {}

    def apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        if tx["kind"] == OPEN:
            trial, _, _, _ = self.preview(tx, own, values, shared=True)
            self._end = trial._end
            return []
        if tx["request"]["cycle"] != self._cycle:
            raise ValueError("idol-rank-cycle-invalid")
        balance = balances.get(TICKET, 0)
        if (
            sources.get(TICKET) != 15009
            or type(balance) is not int
            or balance < THRESHOLDS[tx["target_id"] - 1]
        ):
            raise ValueError("idol-rank-tickets-insufficient")
        trial, next_own, costs, _ = self.preview(tx, own, values, shared=True)
        if next_own is not own:
            own.clear()
            own.update(next_own)
        if costs:
            balances[TICKET] = balance - costs[TICKET]
        self.__dict__.update(trial.__dict__)
        return deepcopy(tx["items"])

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
