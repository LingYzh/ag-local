"""SQLite role projection for the v5.0.6 PC Cultivate Hero activity."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from hashlib import sha256
from .h09_cultivate_data import RULES

PROVIDER_COMMAND = 64077
REPLAY_KEY = (PROVIDER_COMMAND, "cultivate_hero_v1")
DEPENDENCY_PROVIDER_COMMANDS = (11001, 14009, 17009)
EXTRA_PROVIDER_COMMANDS = (14009, 17009)
RENDER_LAST = True
TASK_KIND = "cultivate_hero_task_v1"
DAILY_KIND = "cultivate_hero_daily_v1"
TRANSACTION_KINDS = frozenset({TASK_KIND, DAILY_KIND})
RPC_SPECS = {
    64078: (TASK_KIND, "p64_pb.cs_64078", "p64_pb.sc_64079",
            {"activity_id", "task_id_list"}, {"task_id_list"}),
    64084: (DAILY_KIND, "p64_pb.cs_64084", "p64_pb.sc_64085",
            {"activity_id"}, set()),
}
NO_TASK_EFFECT = True
TASK_TRANSACTION_KINDS = frozenset()
RULES_DOCUMENT = RULES
RULES_SHA256 = sha256(json.dumps(RULES, sort_keys=True, separators=(",", ":"),
                                ensure_ascii=True).encode("ascii")).hexdigest()
ACTIVITY_ID = RULES["activity_id"]
CATALOG = RULES["config"]
TASKS = {int(k): v for k, v in CATALOG["tasks"].items()}
COMPAT_START = int(datetime.fromisoformat(
    RULES["rotation_anchor_utc"].replace("Z", "+00:00")).timestamp())
ROTATION_SECONDS = RULES["rotation_days"] * 24 * 60 * 60
COMPAT_STOP = COMPAT_START + ROTATION_SECONDS
TIMED_ITEM_ACTIVITY = {54096: ACTIVITY_ID}


def _fail(code):
    raise ValueError("cultivate-hero-" + code)


def visible_activity_ids(activity_provider, now):
    rows = activity_provider.get("activity_list", []) if type(activity_provider) is dict else []
    return {r["activity_id"] for r in rows if type(r) is dict
            and type(r.get("activity_id")) is int and r["activity_id"] in {ACTIVITY_ID}
            and r.get("state") == 1 and type(r.get("start_time")) is int
            and type(r.get("stop_time")) is int and r["start_time"] <= now < r["stop_time"]}


def rotation_window(now):
    if type(now) is not int or now < COMPAT_START:
        return None
    cycle = (now - COMPAT_START) // ROTATION_SECONDS
    start = COMPAT_START + cycle * ROTATION_SECONDS
    return start, start + ROTATION_SECONDS


def _active_window(activity_provider, now):
    rows = activity_provider.get("activity_list", []) if type(activity_provider) is dict else None
    if type(rows) is not list:
        return None
    matches = [row for row in rows if type(row) is dict and row.get("activity_id") == ACTIVITY_ID]
    if (len(matches) != 1 or matches[0].get("state") != 1
            or type(matches[0].get("start_time")) is not int
            or type(matches[0].get("stop_time")) is not int
            or matches[0]["start_time"] >= matches[0]["stop_time"]
            or matches[0]["start_time"] > now or now >= matches[0]["stop_time"]):
        return None
    return matches[0]["start_time"], matches[0]["stop_time"]


def activity_overlay(activity_provider, *, fresh_v13, now, supported_sqlite=None):
    if type(activity_provider) is not dict or type(activity_provider.get("activity_list")) is not list:
        _fail("activity-provider-invalid")
    result = deepcopy(activity_provider)
    rows = result["activity_list"]
    positions = {}
    for i, row in enumerate(rows):
        if (type(row) is not dict or type(row.get("activity_id")) is not int
                or row["activity_id"] <= 0 or row["activity_id"] in positions):
            _fail("activity-row-invalid")
        positions[row["activity_id"]] = i
    if _active_window(result, now) is not None:
        return result
    if supported_sqlite is None:
        supported_sqlite = fresh_v13
    if type(fresh_v13) is not bool or type(supported_sqlite) is not bool:
        _fail("activity-support-invalid")
    window = rotation_window(now) if fresh_v13 or supported_sqlite else None
    if window is not None:
        row = {"activity_id": ACTIVITY_ID, "start_time": window[0],
               "stop_time": window[1], "state": 1, "theme": 0,
               "template": 1, "sub_activity_id_list": []}
        if ACTIVITY_ID in positions:
            rows[positions[ACTIVITY_ID]] = row
        else:
            rows.append(row)
    return result


def _pick_int(row, *names, default=0):
    for name in names:
        value = row.get(name)
        if type(value) is int and value >= 0:
            return value
    return default


def hero_progress(own, task_subset=None):
    """Read only account-owned unlocked hero facts from the canonical 14009 snapshot."""
    cfg = TASKS if task_subset is None else task_subset
    needed = {task["hero"] for task in cfg.values()}
    rows = own.get("hero_info_list") if type(own) is dict else None
    if type(rows) is not list:
        _fail("hero-source-invalid")
    levels = {}
    for row in rows:
        if (type(row) is not dict or row.get("unlock") != 1
                or type(row.get("hero_base_info")) is not dict):
            continue
        base = row["hero_base_info"]
        hid = base.get("id")
        if type(hid) is not int or hid not in needed:
            continue
        skill_sum = 0
        skills = row.get("skill_info_list", row.get("skill_list", base.get("skill", [])))
        if type(skills) is list:
            for skill in skills:
                value = (skill.get("skill_level", skill.get("level", 0)) if type(skill) is dict
                         else skill[1] if type(skill) is list and len(skill) > 1 else 0)
                if type(value) is int and value > 0:
                    skill_sum += value
        weapon = base.get("weapon", {})
        weapon_exp = _pick_int(weapon, "exp") if type(weapon) is dict else 0
        from .h07_character_growth import _weapon_level
        weapon_level = _weapon_level(weapon_exp)
        levels[hid] = {1: _pick_int(base, "level", default=1), 2: weapon_level, 3: skill_sum}
    return {tid: levels.get(task["hero"], {}).get(task["type"], 0) for tid, task in cfg.items()}


def _day5(now):
    local = datetime.fromtimestamp(now, timezone(timedelta(hours=8)))
    return (local - timedelta(hours=5)).date().isoformat()


def _task_claim_key(period_start, task_id):
    return f"{period_start}:{task_id}"


def _daily_claim_key(_period_start, logical_day):
    return logical_day


def make_transaction(command, request, now, logical_day=None, active_point=None,
                     activity_window=None):
    if type(request) is not dict or request.get("activity_id") != ACTIVITY_ID:
        return None
    if activity_window is None:
        activity_window = rotation_window(now)
    if (type(activity_window) is not tuple or len(activity_window) != 2
            or type(activity_window[0]) is not int or type(activity_window[1]) is not int
            or activity_window[0] >= activity_window[1]
            or type(now) is not int or not activity_window[0] <= now < activity_window[1]):
        return None
    if command == 64078:
        ids = request.get("task_id_list")
        if (set(request) != {"activity_id", "task_id_list"} or type(ids) is not list or not ids
                or len(ids) != len(set(ids)) or any(type(t) is not int or t not in TASKS for t in ids)):
            return None
        kind = TASK_KIND
    elif command == 64084:
        if set(request) != {"activity_id"}:
            return None
        if type(active_point) is not int or active_point < 0:
            return None
        ids = []
        kind = DAILY_KIND
    else:
        return None
    logical_day = _day5(now) if logical_day is None else logical_day
    if type(logical_day) is not str or logical_day != _day5(now):
        return None
    return {"kind": kind, "target_id": ACTIVITY_ID, "items": [], "timestamp": now,
            "request": {"command": command, "activity_id": ACTIVITY_ID,
                        "task_id_list": list(ids), "logical_day": logical_day,
                        "activity_start_time": activity_window[0],
                        "activity_stop_time": activity_window[1],
                        **({"active_point": active_point} if command == 64084 else {})}}


def make_transaction_for_plan(command, request, now, plan, settings):
    day = plan._logical_daily_sign_day(now).isoformat()
    values = {item[0]: value for item, value in zip(
        plan._items, plan._provider_values(now), strict=True)}
    activity_window = _active_window(values.get(11001), now)
    if activity_window is None:
        return None
    active_point = None
    if command == 64084:
        runtime = getattr(plan, "_sqlite_runtime", None)
        task_projector = (runtime.role_state.get("task_projector") if runtime is not None else None)
        from .h09_cultivate_adapter import daily_point_provider
        active_point = daily_point_provider(task_projector)["active_point"]
    return make_transaction(command, request, now, day, active_point, activity_window)


def validate_transaction(tx):
    if (type(tx) is not dict or set(tx) != {"kind", "target_id", "items", "timestamp", "request"}
            or tx["kind"] not in TRANSACTION_KINDS or tx["target_id"] != ACTIVITY_ID
            or tx["items"] != [] or type(tx["timestamp"]) is not int
            or type(tx["request"]) is not dict):
        _fail("transaction-invalid")


    req = tx["request"]
    command = 64078 if tx["kind"] == TASK_KIND else 64084
    if command == 64084 and set(req) != {"command", "activity_id", "task_id_list", "logical_day",
                                       "activity_start_time", "activity_stop_time", "active_point"}:
        _fail("transaction-invalid")
    if command == 64078 and set(req) != {"command", "activity_id", "task_id_list", "logical_day",
                                       "activity_start_time", "activity_stop_time"}:
        _fail("transaction-invalid")
    if make_transaction(command, {"activity_id": ACTIVITY_ID, "task_id_list": req.get("task_id_list", [])}
                        if command == 64078 else {"activity_id": ACTIVITY_ID},
                        tx["timestamp"], req.get("logical_day"), req.get("active_point"),
                        (req.get("activity_start_time"), req.get("activity_stop_time"))) != tx:
        _fail("transaction-invalid")


validate_intent = validate_transaction


def allowed_targets(values):
    return {kind: {ACTIVITY_ID} for kind in TRANSACTION_KINDS}


def _reward_rows(transaction):
    validate_transaction(transaction)
    if transaction["kind"] == TASK_KIND:
        source = [row for task_id in transaction["request"]["task_id_list"]
                  for row in TASKS[task_id]["reward"]]
    else:
        source = CATALOG["daily_reward"]
    from collections import Counter
    totals = Counter()
    for item, amount in source:
        totals[item] += amount
    return [{"id": item, "num": amount} for item, amount in sorted(totals.items())]


def _timed_rows(transaction):
    request = transaction["request"]
    return [{"id": row["id"], "num": row["num"], "activity_id": ACTIVITY_ID,
             "time_valid": request["activity_stop_time"]}
            for row in _reward_rows(transaction) if row["id"] in TIMED_ITEM_ACTIVITY]


def _same_projector_state(left, right, transaction):
    left_claim_count = len(left._claimed)
    right_claim_count = len(right._claimed)
    request = transaction["request"]
    claim_keys = ([_task_claim_key(request["activity_start_time"], task_id)
                   for task_id in request["task_id_list"]]
                  if transaction["kind"] == TASK_KIND else [])
    if (right_claim_count != left_claim_count
            or any(key not in left._claimed or key not in right._claimed for key in claim_keys)):
        return False
    return (left._daily_claim_day == right._daily_claim_day
            and left._response == right._response
            and left._changed == right._changed
            and left._notifications == right._notifications)


def supplemental_transactions(command, request, transaction, values, now):
    """Put activity coin into the shared expiry-aware SQLite owner atomically."""
    validate_transaction(transaction)
    if (command not in (64078, 64084) or transaction["request"]["command"] != command
            or transaction["timestamp"] != now):
        raise ValueError("cultivate-hero-supplemental-scope-invalid")
    native = {"activity_id": ACTIVITY_ID}
    if command == 64078:
        native["task_id_list"] = request.get("task_id_list") if type(request) is dict else None
    if request != native:
        raise ValueError("cultivate-hero-supplemental-request-invalid")
    activities = activity_overlay(values.get(11001), fresh_v13=True,
                                  supported_sqlite=True, now=now)
    if _active_window(activities, now) != (
            transaction["request"]["activity_start_time"],
            transaction["request"]["activity_stop_time"]):
        raise ValueError("cultivate-hero-supplemental-window-invalid")
    rows = _timed_rows(transaction)
    if not rows:
        return []
    from . import h08_item_use
    extra = h08_item_use.make_timed_material_transaction(rows, now)
    if extra is None:
        raise ValueError("cultivate-hero-timed-grant-invalid")
    return [extra]


class Projector:
    def __init__(self, values):
        self._claimed = set()
        self._daily_claim_day = None
        self._response = {"result": 0, "reward_list": []}
        self._changed = False
        self._notifications = []

    def preview(self, tx, own, values, *, shared=False):
        validate_transaction(tx)
        if type(own) is not dict or type(values) is not dict:
            _fail("state-invalid")
        req = tx["request"]
        aid = req["activity_id"]
        now = tx["timestamp"]
        provider = values.get(11001)
        window = _active_window(provider, now)
        if (aid not in visible_activity_ids(provider, now) or window is None
                or window != (req["activity_start_time"], req["activity_stop_time"])):
            _fail("activity-closed")
        rewards = []
        if tx["kind"] == TASK_KIND:
            ids = req["task_id_list"]
            if any(_task_claim_key(window[0], task_id) in self._claimed for task_id in ids):
                _fail("task-already-claimed")
            progress = hero_progress(own, {tid: TASKS[tid] for tid in ids})
            if any(progress[tid] < TASKS[tid]["condition"] for tid in ids):
                _fail("task-not-complete")
            for tid in ids:
                rewards.extend(TASKS[tid]["reward"])
        else:
            pt = values.get(12119, {})
            captured_points = req.get("active_point") if type(pt) is not dict else pt.get("active_point")
            if (type(captured_points) is not int or captured_points < 100
                    or (type(pt) is dict and (pt.get("activity_pt_id") != 1
                        or req.get("active_point") != pt.get("active_point")))):
                _fail("daily-point-not-met")
            if self._daily_claim_day == _daily_claim_key(window[0], req["logical_day"]):
                _fail("daily-already-claimed")
            rewards = CATALOG["daily_reward"]
        from collections import Counter
        totals = Counter()
        for item, amount in rewards:
            totals[item] += amount
        from . import h08_item_grants as grants
        reward_rows = [{"id": item, "num": amount} for item, amount in sorted(totals.items())]
        ordinary_rows = [row for row in reward_rows if row["id"] not in TIMED_ITEM_ACTIVITY]
        granted = grants.grant_rewards(own, values, ordinary_rows, now)
        trial = deepcopy(self)
        if tx["kind"] == TASK_KIND:
            trial._claimed.update(_task_claim_key(window[0], task_id)
                                  for task_id in req["task_id_list"])
        else:
            trial._daily_claim_day = _daily_claim_key(window[0], req["logical_day"])
        trial._changed = True
        trial._response = {"result": 0, "reward_list": reward_rows}
        trial._notifications = deepcopy(granted.notifications)
        return trial, granted.own, {}, dict(granted.wallet_rewards)

    def apply(self, tx, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("wallet-invalid")
        from .h07_gear_rpc import preview_values_with_balances
        trial, next_own, costs, refunds = self.preview(
            tx, own, preview_values_with_balances(values, balances, sources), shared=True)
        if costs:
            _fail("unexpected-cost")
        from . import h08_item_grants as grants
        next_balances, next_sources = dict(balances), dict(sources)
        for item, amount in refunds.items():
            source = grants.wallet_provider(item)
            if source not in (15009, 17009) or (item in next_sources and next_sources[item] != source):
                _fail("reward-wallet-source-invalid")
            maximum = 0x7FFFFFFF if source == 15009 else 0xFFFFFFFF
            current = next_balances.get(item, 0)
            if type(current) is not int or not 0 <= current <= maximum - amount:
                _fail("reward-wallet-overflow")
            next_balances[item] = current + amount
            next_sources[item] = source
        self.__dict__.update(trial.__dict__)
        own.clear(); own.update(next_own)
        balances.clear(); balances.update(next_balances)
        sources.clear(); sources.update(next_sources)
        return deepcopy(self._response.get("reward_list", []))

    def private_response_dto(self):
        return {"response": deepcopy(self._response), "changed": self._changed,
                "notifications": deepcopy(getattr(self, "_notifications", []))}

    @staticmethod
    def response_for_transition(command, request, transaction, dto):
        response = dto.get("response") if type(dto) is dict else None
        if type(response) is dict and response.get("result") == 0:
            return deepcopy(response)
        return {"result": 2, "reward_list": []} if command == 64078 else {"result": 2}

    def render_into(self, values):
        return values

    replay_into = render_into

    def login_payload(self, own, activity, now):
        ids = visible_activity_ids(activity, now)
        window = _active_window(activity, now)
        if ACTIVITY_ID not in ids or window is None:
            raise ValueError("cultivate-hero-activity-closed")
        progress = hero_progress(own)
        return {"activity_id": ACTIVITY_ID,
                "task_info_list": [{"id": tid, "progress": progress[tid]} for tid in TASKS],
                "got_reward_task_id_list": [tid for tid in sorted(TASKS)
                                             if _task_claim_key(window[0], tid) in self._claimed],
                "daily_pt_task_got_flag": self._daily_claim_day ==
                    _daily_claim_key(window[0], _day5(now)),
                "got_point_id_list": []}


def receipt_specs(transaction, proof, event_result):
    """Create one typed voucher per newly claimed task or daily threshold."""
    from copy import deepcopy

    validate_transaction(transaction)
    if (type(proof) is not dict
            or type(proof.get("before_projector")) is not Projector
            or type(proof.get("after_projector")) is not Projector
            or type(proof.get("values")) is not dict):
        raise ValueError("cultivate-hero-proof-invalid")
    values = proof["values"]
    for name in ("before_own", "before_balances", "before_sources",
                 "after_own", "after_balances", "after_sources"):
        expected_type = dict
        if type(values.get("cultivate_" + name)) is not expected_type:
            raise ValueError("cultivate-hero-proof-wallet-missing")
    before, after = proof["before_projector"], proof["after_projector"]
    transaction_request = transaction["request"]
    command = transaction_request["command"]
    native_request = {"activity_id": ACTIVITY_ID}
    if command == 64078:
        native_request["task_id_list"] = list(transaction_request["task_id_list"])
    expected_companion = supplemental_transactions(
        command, native_request, transaction, values, transaction["timestamp"])
    companion = values.get("cultivate_companion_transaction")
    if (len(expected_companion) != 1 or type(companion) is not dict
            or companion != expected_companion[0]):
        raise ValueError("cultivate-hero-timed-reward-proof-invalid")

    trial = deepcopy(before)
    own = deepcopy(values["cultivate_before_own"])
    balances = dict(values["cultivate_before_balances"])
    sources = dict(values["cultivate_before_sources"])
    rewards = trial.apply(transaction, own, values, balances, sources)
    if (not _same_projector_state(trial, after, transaction)
            or rewards != event_result
            or own != values["cultivate_after_own"]
            or balances != values["cultivate_after_balances"]
            or sources != values["cultivate_after_sources"]):
        raise ValueError("cultivate-hero-transition-proof-mismatch")

    timed_rewards = _timed_rows(transaction)
    voucher_result = {"items": timed_rewards}
    request = transaction_request
    if transaction["kind"] == TASK_KIND:
        return [{"family": "cultivate_hero_task",
                 "key": ["cultivate-hero-task-v1", ACTIVITY_ID,
                         request["activity_start_time"], task_id],
                 "input": {"activity_id": ACTIVITY_ID, "task_id": task_id,
                           "activity_start_time": request["activity_start_time"],
                           "activity_stop_time": request["activity_stop_time"]},
                 "result": deepcopy(voucher_result)}
                for task_id in request["task_id_list"]]
    if (request["active_point"] < 100 or request["logical_day"] != _day5(transaction["timestamp"])):
        raise ValueError("cultivate-hero-daily-receipt-invalid")
    return [{"family": "cultivate_hero_daily",
             "key": ["cultivate-hero-daily-v1", ACTIVITY_ID,
                     request["activity_start_time"], request["logical_day"]],
             "input": {"activity_id": ACTIVITY_ID, "threshold": 100,
                       "active_point": request["active_point"], "day": request["logical_day"],
                       "activity_start_time": request["activity_start_time"],
                       "activity_stop_time": request["activity_stop_time"]},
             "result": deepcopy(voucher_result)}]


def login_frame(plan, now):
    """Native 64077 DTO for authenticated initialization, source activity gated."""
    values = {item[0]: value for item, value in zip(plan._items, plan._provider_values(now), strict=True)}
    own = values.get(14009, {})
    activity = values.get(11001, {})
    if ACTIVITY_ID not in visible_activity_ids(activity, now):
        return None
    state = plan._sqlite_runtime.role_state.get("gear_projectors", {}).get(REPLAY_KEY)
    if state is None:
        state = Projector(values)
    return state.login_payload(own, activity, now)
