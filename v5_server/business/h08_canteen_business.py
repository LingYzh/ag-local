"""Typed, evidence-bounded local NPC canteen business replay.

The frozen captured bank is never an opening balance. New activity starts at
zero phases and zero bank only after an explicit local business intent.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from v5_server.business import (
    h09_backhome_skills as _skills_rules,
    h09_canteen_human as _human_rules,
    h09_canteen_staff as _staff_rules,
    h09_dorm_skill_effects as _dorm_skill_effects,
)
from v5_server.business.h08_canteen_business_rules import RULES_DOCUMENT, RULES_SHA256

PROVIDER_COMMAND = 58001
DEPENDENCY_PROVIDER_COMMANDS = (58003, 15009)
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (58001, "canteen_business")
RENDER_LAST = True
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
CUSTOM_INVENTORY_NOTIFICATIONS = True
MUST_COMMIT_KINDS = frozenset({"canteen_business_job", "canteen_business_menu",
                               "canteen_business_start", "canteen_business_claim"})
TRANSACTION_KINDS = frozenset({"canteen_business_job", "canteen_business_menu",
                               "canteen_business_start", "canteen_business_claim"})
HUMAN_TRANSACTION_KINDS = frozenset({
    "canteen_human_job",
    "canteen_human_menu",
    "canteen_human_claim",
    "canteen_human_mode",
    "canteen_human_settlement",
})
_ALL_TRANSACTION_KINDS = TRANSACTION_KINDS | HUMAN_TRANSACTION_KINDS
_CANTEEN_FURNITURE_COSTS = {
    **{uid: {2: 50000, 3: 80000} for uid in (1, 2, 3, 4)},
    **{uid: {1: 10000, 2: 20000, 3: 40000} for uid in range(10, 18)},
}
_CANTEEN_FURNITURE_KIND = "canteen_furniture_upgraded"
_ALL_TRANSACTION_KINDS = TRANSACTION_KINDS | HUMAN_TRANSACTION_KINDS | {_CANTEEN_FURNITURE_KIND}
_CANTEEN_FURNITURE_POLICY = {
    "source": "fixed PC 5.3.1 BackHomeCanteenFurnitureCfg and APC v5.0.6 CANTEEN_FUR_UPGRADE_COSTS",
    "asset_sha256": {
        "BackHomeCanteenFurnitureCfg": "852e06d3616504bad367494e762d8fdb7ecb1701d4a2f18c02c8273cc8a61eb3",
        "BackHomeCanteenFurnitureIDCfg": "63d3f142660453dcf39bfbadaae915665837802f5cbd6410a26da311007742ff",
    },
    "currency": {"item_id": 2, "provider": 15009},
    "max_level": 3,
    "costs_by_uid": {
        **{str(uid): {"2": 50000, "3": 80000} for uid in (1, 2, 3, 4)},
        **{str(uid): {"1": 10000, "2": 20000, "3": 40000} for uid in range(10, 18)},
    },
    "authorization": "upgrade only one existing 58001.canteen_furnitures uid; skip furniture unlock conditions for local single-player",
    "rejection": "unknown or unowned uid, duplicate uid, invalid level, max level, wrong currency source, or insufficient item 2 returns result 2 without a ledger write",
    "update": "increment native level, debit exact item 2 cost, and render the changed 58001 row so native canteen coefficients use the new level",
}
V2_RULES_DOCUMENT = {
    "format_version": 1,
    "architecture_id": 4,
    "v1_rules_sha256": RULES_SHA256,
    "skills_rules_sha256": _skills_rules.RULES_SHA256,
    "dorm_skill_effects_rules_sha256": _dorm_skill_effects.RULES_SHA256,
    "staff_rules_sha256": _staff_rules.RULES_SHA256,
    "human_rules_sha256": _human_rules.RULES_SHA256,
    "physical_denominator": _human_rules.PHYSICAL_Q,
    "income_denominator": _human_rules.INCOME_Q,
    "v1_physical_denominator": _human_rules.V1_PHYSICAL_Q,
    "v1_income_denominator": _human_rules.V1_INCOME_Q,
    "transaction_kinds": sorted(HUMAN_TRANSACTION_KINDS | {_CANTEEN_FURNITURE_KIND}),
    "canteen_furniture_upgrade": _CANTEEN_FURNITURE_POLICY,
}
V2_RULES_SHA256 = sha256(
    json.dumps(V2_RULES_DOCUMENT, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()
V1_RULES_SHA256 = RULES_SHA256
RULES_SHA256 = V2_RULES_SHA256
TRANSACTION_KINDS = _ALL_TRANSACTION_KINDS
MUST_COMMIT_KINDS = TRANSACTION_KINDS
# Candidate manual mode uses the same transactional canteen projector.
RPC_SPECS = {
    58108: ("canteen_human_mode", "p58_pb.cs_58108", "p58_pb.sc_58109",
            {"architecture_id", "cmd"}, set()),
    58120: ("canteen_human_settlement", "p58_pb.cs_58120", "p58_pb.sc_58121",
            {"architecture_id", "oper_list"}, {"oper_list"}),
    58104: ("canteen_business_job", "p58_pb.cs_58104", "p58_pb.sc_58105",
            {"architecture_id", "type", "hero_id"}, set()),
    58114: ("canteen_business_menu", "p58_pb.cs_58114", "p58_pb.sc_58115",
            {"architecture_id", "food_id", "sell_num"}, set()),
    58106: ("canteen_business_claim", "p58_pb.cs_58106", "p58_pb.sc_58107",
            {"architecture_id"}, set()),
    58116: (_CANTEEN_FURNITURE_KIND, "p58_pb.cs_58116", "p58_pb.sc_58117",
            {"uid"}, set()),
}
_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_RECIPES = RULES_DOCUMENT["recipes"]
_PHYSICAL_DEN = RULES_DOCUMENT["physical_denominator"]
_INCOME_DEN = RULES_DOCUMENT["income_denominator"]
_MANUAL_MAX_OPERATIONS = 128
_MANUAL_QUALITY_PERCENT = {1: 50, 2: 70, 3: 100, 4: 120, 5: 130, 6: 140}
_MANUAL_MASTERY = {1: 0, 2: 1, 3: 2, 4: 0, 5: 0, 6: 0}
_MANUAL_POPULARITY = {1: -10, 2: 0, 3: 10, 4: 30, 5: 35, 6: 40}
_MANUAL_POPULARITY_HOLD_PERCENT = 50
_MANUAL_OPERATION_KEYS = frozenset({
    "food_id", "quality", "guest_uid", "guest_id", "special_event", "evaluate",
})


def _valid_manual_oper_list(value):
    return (type(value) is list and len(value) <= _MANUAL_MAX_OPERATIONS
            and all(type(row) is dict and set(row) == _MANUAL_OPERATION_KEYS
                    and all(_uint(row.get(key)) for key in _MANUAL_OPERATION_KEYS)
                    and row["food_id"] in _RECIPES
                    and row["quality"] in _MANUAL_QUALITY_PERCENT
                    for row in value))


def allowed_targets(values):
    try:
        _row(values.get(58001), "canteens", "id", 4)
    except (AttributeError, ValueError):
        targets = set()
    else:
        targets = {4}
    return {kind: set(targets) for kind in TRANSACTION_KINDS}


def human_allowed_targets(values):
    """Return allowed architecture targets for explicit v2 human canteen facts."""
    targets = next(iter(allowed_targets(values).values()), set())
    return {kind: set(targets) for kind in HUMAN_TRANSACTION_KINDS}


def _uint(value, positive=False):
    return type(value) is int and 0 <= value <= _MAX and (not positive or value > 0)


def _uint64(value):
    return type(value) is int and 0 <= value <= _UINT64_MAX


def _fail(code):
    raise ValueError("canteen-business-" + code)


def _fill_default_careers(careers):
    """Return all 3 NPC jobs with missing defaults filled; reject invalid rows."""
    if type(careers) is not list:
        _fail("human-v1-jobs-invalid")
    rows = {}
    for row in careers:
        if (type(row) is not dict or set(row) != {"type", "hero_id"}
                or row["type"] not in (1, 2, 3) or row["type"] in rows
                or RULES_DOCUMENT["npc_jobs"].get(row["type"]) != row["hero_id"]):
            _fail("human-v1-jobs-invalid")
        rows[row["type"]] = row["hero_id"]
    return [{"type": job, "hero_id": rows.get(job, RULES_DOCUMENT["npc_jobs"][job])}
            for job in (1, 2, 3)]


def _human_job_levels(own, jobs):
    """Read each assigned human's exact selected-form level; unknown means 0."""
    from v5_server.business import h09_backhome_skill_rules as skill_data
    if type(own) is not dict or type(jobs) is not dict:
        _fail("human-own-invalid")
    if any(not _uint(form, True) for form in jobs.values()):
        _fail("human-jobs-invalid")
    levels = {}
    for form in set(jobs.values()):
        if form in skill_data.RULES_DOCUMENT["npcs"]:
            continue
        if form not in skill_data.RULES_DOCUMENT["heroes"]:
            continue
        try:
            levels[form] = _dorm_skill_effects.owned_level(own, form)
        except ValueError as exc:
            # A missing/unknown numeric level is fail-closed for skills while
            # retaining the assigned worker's base canteen behavior.
            if str(exc) != "dorm-skill-level-invalid":
                raise
            levels[form] = 0
    return levels


def make_transaction(command, request, now):
    specs = {58104: ("canteen_business_job", {"architecture_id", "type", "hero_id"}),
             58114: ("canteen_business_menu", {"architecture_id", "food_id", "sell_num"}),
             58106: ("canteen_business_claim", {"architecture_id"}),
             58116: (_CANTEEN_FURNITURE_KIND, {"uid"})}
    if (command not in specs or type(request) is not dict or set(request) != specs[command][1]
            or not _uint(now, True) or any(not _uint(v) for v in request.values())):
        return None
    if command == 58116 and not _uint(request["uid"], True):
        return None
    target_id = 4 if command == 58116 else request["architecture_id"]
    return {"kind": specs[command][0], "target_id": target_id,
            "items": [], "timestamp": now, "request": deepcopy(request)}


def make_human_transaction(command, request, now, *, claim_sequence=0):
    """Build a strict Human Canteen v2 transaction from a wire request."""
    specs = {
        58104: ("canteen_human_job", {"architecture_id", "type", "hero_id"}),
        58114: ("canteen_human_menu", {"architecture_id", "food_id", "sell_num"}),
        58106: ("canteen_human_claim", {"architecture_id"}),
        58108: ("canteen_human_mode", {"architecture_id", "cmd"}),
        58120: ("canteen_human_settlement", {"architecture_id", "oper_list"}),
    }
    if (command not in specs or type(request) is not dict or set(request) != specs[command][1]
            or not _uint(now, True) or not _uint64(claim_sequence)
            or not _uint(request.get("architecture_id"), True)):
        return None
    if command == 58108:
        if type(request.get("cmd")) is not int or request["cmd"] not in (0, 1):
            return None
    elif command == 58120:
        if not _valid_manual_oper_list(request.get("oper_list")):
            return None
    elif any(not _uint(v) for v in request.values()):
        return None
    payload = deepcopy(request)
    if command in (58106, 58120):
        payload["claim_sequence"] = claim_sequence
    return {"kind": specs[command][0], "target_id": request["architecture_id"],
            "items": [], "timestamp": now, "request": payload}


def make_transaction_for_plan(command, request, now, plan, settings):
    transaction = (make_human_transaction(command, request, now)
                   if command in (58108, 58120)
                   else make_transaction(command, request, now))
    if transaction is None:
        return None
    if command == 58116:
        return transaction
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    private = {REPLAY_KEY: None}
    overlays = {} if command == 58104 else None
    commands = ({58001, 58169} if command == 58104 else
                {58001, 58003, 58169} if command in (58108, 58120) else {58001})
    own, _b, _s, _r = plan._role_projection(
        now, settings, balances, sources,
        provider_overlays=overlays, provider_commands=commands,
        private_projectors=private)
    dto = private.get(REPLAY_KEY)
    if command == 58108:
        if type(dto) is dict and dto.get("adopted") is True:
            mode = dto.get("manual_mode", "auto")
            if request["cmd"] == 1 and mode == "pending":
                return None
            return make_human_transaction(58108, request, now)
        if request.get("cmd") == 1:
            return make_human_transaction(58108, request, now)
        return None
    if command == 58120:
        if (type(dto) is not dict or dto.get("adopted") is not True
                or dto.get("manual_mode") != "pending"):
            return None
        return make_human_transaction(
            58120, request, now, claim_sequence=dto["claim_sequence"])
    if type(dto) is dict and dto.get("adopted") is True:
        claim_sequence = dto["claim_sequence"] if command == 58106 else 0
        return make_human_transaction(command, request, now, claim_sequence=claim_sequence)
    if command == 58106:
        if type(dto) is dict and not dto.get("active"):
            transaction["kind"] = "canteen_business_start"
        return transaction
    if command == 58114:
        return transaction
    arch, job, hero = request["architecture_id"], request["type"], request["hero_id"]
    if (arch != 4 or job not in (1, 2, 3) or hero == 0
            or hero in RULES_DOCUMENT["npc_jobs"].values()
            or not isinstance(overlays, dict) or 58001 not in overlays
            or type(dto) is not dict):
        return transaction
    try:
        home = deepcopy(overlays[58001])
        canteen = _row(home, "canteens", "id", 4)
        careers = _fill_default_careers(canteen.get("careers", []))
        canteen["careers"] = careers
        jobs = {row["type"]: row["hero_id"] for row in careers}
        coeff = _skills_rules.canteen_coefficients(
            jobs, home.get("canteen_furnitures"), next(iter(_RECIPES.values())),
            levels=_human_job_levels(own, jobs))
        if dto.get("active") and (
                now < dto["clock"] or now - dto["clock"] >= RULES_DOCUMENT["tick_seconds"]
                or coeff["tick_seconds"] != RULES_DOCUMENT["tick_seconds"]):
            return transaction
        eligibility = _staff_rules.staff_eligibility(own, home, overlays.get(58169), job, hero)
        if eligibility["allowed"]:
            return make_human_transaction(58104, request, now)
    except (ValueError, KeyError, TypeError):
        return transaction
    return transaction


def validate_intent(transaction):
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str or transaction.get("kind") not in _ALL_TRANSACTION_KINDS
            or type(transaction.get("items")) is not list or transaction.get("items") != []
            or not _uint(transaction.get("target_id"), True)
            or not _uint(transaction.get("timestamp"), True)):
        _fail("intent-invalid")
    kind = transaction["kind"]
    req = transaction["request"]
    if kind in HUMAN_TRANSACTION_KINDS:
        if kind == "canteen_human_claim":
            if (type(req) is not dict or set(req) != {"architecture_id", "claim_sequence"}
                    or not _uint(req.get("architecture_id"), True)
                    or req["architecture_id"] != transaction["target_id"]
                    or not _uint64(req.get("claim_sequence"))):
                _fail("intent-invalid")
            return
        if kind == "canteen_human_settlement":
            if (type(req) is not dict
                    or set(req) != {"architecture_id", "oper_list", "claim_sequence"}):
                _fail("intent-invalid")
            expected = make_human_transaction(
                58120, {k: v for k, v in req.items() if k != "claim_sequence"},
                transaction["timestamp"], claim_sequence=req.get("claim_sequence", 0))
            if (expected is None or req != expected["request"]
                    or req["architecture_id"] != transaction["target_id"]):
                _fail("intent-invalid")
            return
        command = {"canteen_human_job": 58104, "canteen_human_menu": 58114,
                   "canteen_human_mode": 58108}[kind]
        expected = make_human_transaction(command, req, transaction["timestamp"])
        if expected is None or expected["target_id"] != transaction["target_id"]:
            _fail("intent-invalid")
        return
    command = {"canteen_business_job": 58104, "canteen_business_menu": 58114,
               "canteen_business_start": 58106, "canteen_business_claim": 58106,
               _CANTEEN_FURNITURE_KIND: 58116}[kind]
    expected = make_transaction(command, req, transaction["timestamp"])
    if expected is None or expected["target_id"] != transaction["target_id"]:
        _fail("intent-invalid")


validate_transaction = validate_intent


def _row(provider, field, key, value):
    rows = provider.get(field) if type(provider) is dict else None
    found = [r for r in rows if type(r) is dict and r.get(key) == value] if type(rows) is list else []
    if len(found) != 1:
        _fail("state-unavailable")
    return found[0]


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = True

    def __init__(self, values):
        self._provider = deepcopy(values.get(58001))
        self._rich = deepcopy(values.get(58003))
        home = _row(self._provider, "canteens", "id", 4)
        rich = _row(self._rich, "canteens", "id", 4)
        self._careers = deepcopy(home.get("careers", []))
        self._menu = deepcopy(home.get("signature_dish", []))
        self._accruing = home.get("accruing_earnings", 0)
        self._foods = deepcopy(self._rich.get("food", []))
        self._business = deepcopy(rich.get("business", {}))
        self._active = False
        self._changed = False
        self._operation_changed = False
        self._clock = 0
        self._anchor = 0
        self._phases = {}
        self._bank_phase = 0
        self._response = {"result": 0}
        self._response_wallet = None

    def _supported_jobs(self):
        return (len(self._careers) == 3 and
                {r.get("type"): r.get("hero_id") for r in self._careers if type(r) is dict}
                == RULES_DOCUMENT["npc_jobs"])

    def _validate_configuration(self):
        if not self._supported_jobs():
            _fail("jobs-unsupported")
        furniture = self._provider.get("canteen_furnitures") if type(self._provider) is dict else None
        if (type(furniture) is not list or len(furniture) != 12 or
                {r.get("uid") for r in furniture if type(r) is dict} != set(RULES_DOCUMENT["furniture_uids"]) or
                any(type(r) is not dict or r.get("level") != 3 for r in furniture)):
            _fail("furniture-unsupported")
        if not _uint(self._accruing):
            _fail("accruing-invalid")
        self._validate_menu()

    def _validate_menu(self):
        if type(self._menu) is not list:
            _fail("menu-invalid")
        seen = set()
        for row in self._menu:
            if (type(row) is not dict or not _uint(row.get("food_id"), True) or row["food_id"] in seen
                    or any(not _uint(row.get(k)) for k in ("sell_num", "sold_num", "sell_earnings"))
                    or row["sold_num"] > row["sell_num"]):
                _fail("menu-invalid")
            if row["food_id"] not in _RECIPES:
                _fail("food-unsupported")
            seen.add(row["food_id"])
            food = _row({"food": self._foods}, "food", "id", row["food_id"])
            if not _uint(food.get("num")) or not _uint(food.get("proficiency")):
                _fail("food-invalid")
        if len(self._menu) > 2:
            _fail("menu-capacity")

    def _check_reserve(self, balances, sources):
        needed = {}
        for row in self._menu:
            remaining = row["sell_num"] - row["sold_num"]
            for item, quantity in _RECIPES[row["food_id"]]["ingredients"].items():
                phase = self._phases.get(row["food_id"])
                sold_phase = phase["sold"] if phase is not None else 0
                ingredient_phase = phase["ingredients"][item] if phase is not None else 0
                future_work = _PHYSICAL_DEN * remaining - sold_phase
                pending = (ingredient_phase + future_work * quantity) // _PHYSICAL_DEN
                needed[item] = needed.get(item, 0) + pending
        for item, amount in needed.items():
            if not amount:
                continue
            if item not in balances and item not in sources:
                _fail("insufficient-reserve")
            if not _uint(balances.get(item)):
                _fail("wallet-invalid")
            if sources.get(item) != 58001:
                _fail("inventory-namespace-conflict")
            if balances[item] < amount:
                _fail("insufficient-reserve")

    def _ready_to_start(self, balances, sources):
        try:
            self._validate_configuration()
            self._check_reserve(balances, sources)
        except ValueError as error:
            if str(error) in {"canteen-business-jobs-unsupported",
                              "canteen-business-furniture-unsupported",
                              "canteen-business-food-unsupported",
                              "canteen-business-menu-capacity",
                              "canteen-business-insufficient-reserve"}:
                return False
            raise
        return True

    def _start(self, timestamp, balances, sources):
        self._validate_configuration()
        self._check_reserve(balances, sources)
        self._active = True
        self._clock = timestamp
        self._anchor = timestamp
        self._business = {"earnings": 0, "last_earnings_update_time": timestamp,
                          "last_receive_earnings_time": timestamp}
        self._phases = {row["food_id"]: {"sold": 0, "cooked": 0, "income": 0,
                         "ingredients": {item: 0 for item in _RECIPES[row["food_id"]]["ingredients"]}}
                        for row in self._menu}
        self._bank_phase = 0

    def _adopt_human(self, now, balances=None):
        """Convert only confirmed v1 work and fractions to the v2 quantum."""
        from v5_server.business import h09_canteen_human as quantum, h09_backhome_skills as skills
        if getattr(self, "_human_state", None) is not None:
            _fail("human-already-adopted")
        if not _uint(now, True):
            _fail("clock-backwards")
        if self._active and (now < self._clock or now - self._clock >= RULES_DOCUMENT["tick_seconds"]):
            _fail("human-boundary-invalid")
        if not _uint(self._accruing):
            _fail("accruing-invalid")
        self._validate_menu()
        self._careers = self._default_careers()
        phase = {}
        bank_phase = 0
        for food_id, row in self._phases.items():
            phase[food_id], bank_phase = quantum.from_v1_phase(row, self._bank_phase)
        if not self._phases:
            _, bank_phase = quantum.from_v1_phase(
                {"sold": 0, "cooked": 0, "income": 0, "ingredients": {}}, self._bank_phase)
        jobs = {r["type"]: r["hero_id"] for r in self._careers}
        furniture = self._provider.get("canteen_furnitures") if type(self._provider) is dict else None
        sample_coeff = skills.canteen_coefficients(jobs, furniture, next(iter(_RECIPES.values())))
        if self._active and sample_coeff["tick_seconds"] != RULES_DOCUMENT["tick_seconds"]:
            _fail("human-v1-rate-invalid")
        elapsed = now - self._clock if self._active else 0
        pending = {}
        for row in self._menu:
            food_id = row["food_id"]
            coeff = skills.canteen_coefficients(jobs, furniture, _RECIPES[food_id])
            if self._active and coeff["tick_seconds"] != RULES_DOCUMENT["tick_seconds"]:
                _fail("human-v1-rate-invalid")
            can_accrue = (
                self._active and elapsed > 0 and row["sold_num"] < row["sell_num"]
                and self._business.get("earnings", 0) < coeff["storage"]
                and (balances is None or all(
                    type(balances) is dict and balances.get(item, 0) > 0
                    for item in _RECIPES[food_id]["ingredients"]))
            )
            work = elapsed * quantum.rate_units_per_second(coeff) if can_accrue else 0
            pending[food_id] = {"work": work, "complete": False}
            phase.setdefault(food_id, {"sold": 0, "cooked": 0, "income": 0,
                "ingredients": {item: 0 for item in _RECIPES[food_id]["ingredients"]}})
        self._human_state = {
            "version": 2,
            "clock": now,
            "service_phase": quantum.service_units_for_seconds(elapsed, RULES_DOCUMENT["tick_seconds"]),
            "pending": pending,
            "phases": phase,
            "bank_phase": bank_phase,
            "fatigue_carry": {},
            "claim_sequence": 0,
        }
        if not self._active:
            self._active = True
            self._anchor = now
            self._business = {"earnings": 0, "last_earnings_update_time": now,
                              "last_receive_earnings_time": now}
        self._clock = now
        self._changed = True

    def _default_careers(self):
        """Fill missing configured NPC jobs only at successful v2 adoption."""
        return _fill_default_careers(self._careers)

    def advance_human(self, now, balances, sources, home, own):
        """Settle a detached v2 candidate and return archive-keyed fatigue changes."""
        from v5_server.business import h09_canteen_human as quantum, h09_backhome_skills as skills, h09_canteen_staff as staff
        state = getattr(self, "_human_state", None)
        if (type(state) is not dict or state.get("version") != 2 or not _uint(now, True)
                or not _uint(state.get("clock"), True)
                or now < state["clock"] or type(home) is not dict
                or type(home.get("backhome_hero")) is not list):
            _fail("human-state-invalid")
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("wallet-invalid")
        manual = state.get("manual")
        if type(manual) is dict and manual.get("mode") in {"manual", "pending"}:
            state["clock"] = now
            self._clock = now
            self._business["last_earnings_update_time"] = now
            self._changed = True
            return {}
        jobs = {r["type"]: r["hero_id"] for r in self._careers}
        if set(jobs) != {1, 2, 3}:
            _fail("human-jobs-invalid")
        levels = _human_job_levels(own, jobs)
        furniture = home.get("canteen_furnitures")
        selected = []
        for row in self._menu:
            food_id = row["food_id"]
            if food_id not in _RECIPES:
                _fail("food-unsupported")
            selected.append((row, skills.canteen_coefficients(
                jobs, furniture, _RECIPES[food_id], levels=levels)))
        # Even an empty menu uses a fixed recipe only to derive the common
        # furniture/job service clock and storage, never to generate work.
        common = (selected[0][1] if selected else
                  skills.canteen_coefficients(
                      jobs, furniture, next(iter(_RECIPES.values())), levels=levels))
        if any(c["tick_seconds"] != common["tick_seconds"] or c["storage"] != common["storage"]
                for _, c in selected):
            _fail("human-coefficients-invalid")
        workers = {}
        for form, cost in common["fatigue_per_tick"].items():
            archive = staff._FORM_ARCHIVE.get(form)
            matches = [r for r in home["backhome_hero"] if type(r) is dict and r.get("archives_id") == archive]
            if archive is None or len(matches) != 1 or not _uint(matches[0].get("fatigue")):
                _fail("human-worker-invalid")
            workers[archive] = {
                "fatigue": matches[0]["fatigue"],
                "carry": state["fatigue_carry"].get(archive, 0),
                "cost_units": quantum.fatigue_cost_units(cost),
            }
        slots, pending, stock, food_rows = [], [], {}, []
        for row, coeff in selected:
            food_id = row["food_id"]
            recipe = _RECIPES[food_id]
            phase_row = state["phases"].get(food_id)
            if type(phase_row) is not dict:
                _fail("human-state-invalid")
            food_rows.append(_row({"food": self._foods}, "food", "id", food_id))
            for item in recipe["ingredients"]:
                if ((item in balances or item in sources) and
                        (sources.get(item) != 58001 or not _uint(balances.get(item)))):
                    _fail("human-inventory-invalid")
                stock[item] = balances.get(item, 0)
            slots.append({
                "recipe": recipe,
                "remaining": row["sell_num"] - row["sold_num"],
                "phase": phase_row,
                "sold": 0, "cooked": 0, "income": 0,
                "tick_work": quantum.tick_work(coeff),
                "price_percent": coeff["price_percent"],
                "first_work": None,
            })
            pending.append(state["pending"].get(food_id, {"work": 0, "complete": False}))
        elapsed = now - state["clock"]
        if elapsed == 0:
            return {}
        result = quantum.advance_interval(
            seconds=elapsed,
            tick_seconds=common["tick_seconds"],
            service_phase=state["service_phase"],
            pending=pending,
            slots=slots,
            stock=stock,
            bank=self._business["earnings"],
            bank_phase=state["bank_phase"],
            capacity=common["storage"],
            workers=workers,
        )
        for (row, _), slot, food in zip(selected, result["slots"], food_rows):
            if (row["sold_num"] + slot["sold"] > _MAX
                    or row["sell_earnings"] + slot["income"] > _MAX
                    or food["num"] + slot["cooked"] > _MAX):
                _fail("human-counter-invalid")
        changes = {}
        for archive, before in workers.items():
            after = result["workers"][archive]
            state["fatigue_carry"][archive] = after["carry"]
            if before["fatigue"] != after["fatigue"]:
                changes[archive] = {"before": before["fatigue"], "after": after["fatigue"]}
        active_ids = set()
        for (row, _), slot, carry, food in zip(selected, result["slots"], result["pending"], food_rows):
            food_id = row["food_id"]
            active_ids.add(food_id)
            row["sold_num"] += slot["sold"]
            row["sell_earnings"] += slot["income"]
            food["num"] += slot["cooked"]
            state["phases"][food_id] = slot["phase"]
            state["pending"][food_id] = carry
        ticks_crossed = (
            result["service_phase"] == 0
            or state["service_phase"] + quantum.service_units_for_seconds(elapsed, common["tick_seconds"])
            >= quantum.PHYSICAL_Q
        )
        if ticks_crossed:
            for food_id, carry in state["pending"].items():
                if food_id not in active_ids and carry.get("work", 0) > 0 and not carry.get("complete"):
                    carry["complete"] = True
        for item, amount in result["stock"].items():
            if item in balances:
                balances[item] = amount
        state.update(clock=now, service_phase=result["service_phase"], bank_phase=result["bank_phase"])
        if changes:
            provider = deepcopy(home)
            heroes = provider.get("backhome_hero")
            if type(heroes) is not list:
                _fail("human-worker-invalid")
            by_archive = {
                hero.get("archives_id"): hero for hero in heroes if type(hero) is dict
            }
            for archive, change in changes.items():
                hero = by_archive.get(archive)
                if type(hero) is not dict:
                    _fail("human-worker-invalid")
                hero["fatigue"] = change["after"]
        self._clock = now
        self._business["earnings"] = result["bank"]
        self._business["last_earnings_update_time"] = now
        self._changed = True
        return changes

    def _apply_human(self, transaction, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("wallet-invalid")
        trial = deepcopy(self)
        trial_balances, trial_sources = dict(balances), dict(sources)
        rewards = trial._apply_human_in_place(transaction, own, values, trial_balances, trial_sources)
        self.__dict__.clear()
        self.__dict__.update(trial.__dict__)
        balances.clear()
        balances.update(trial_balances)
        sources.clear()
        sources.update(trial_sources)
        return rewards

    def _apply_manual_settlement(self, request, now, own, home, balances, sources, state):
        from v5_server.business import h09_backhome_skills as skills

        manual = state.get("manual")
        if (type(manual) is not dict or manual.get("mode") != "pending"
                or request.get("claim_sequence") != state.get("claim_sequence")
                or state["claim_sequence"] >= _UINT64_MAX):
            _fail("manual-settlement-unavailable")
        operations = request["oper_list"]
        if not operations:
            manual["mode"] = "auto"
            state["claim_sequence"] += 1
            self._operation_changed = True
            return

        self._validate_menu()
        menu = {row["food_id"]: row for row in self._menu}
        foods = {row["id"]: row for row in self._foods}
        jobs = {row["type"]: row["hero_id"] for row in self._careers}
        levels = _human_job_levels(own, jobs)
        counts, mastery, ingredients, cook_income, unit_earnings = {}, {}, {}, {}, {}
        popularity = 0
        for operation in operations:
            food_id, quality = operation["food_id"], operation["quality"]
            row = menu.get(food_id)
            if row is None:
                _fail("manual-food-unlisted")
            phase = state["phases"].get(food_id)
            if type(phase) is not dict:
                _fail("human-state-invalid")
            recipe = _RECIPES[food_id]
            coeff = skills.canteen_coefficients(
                jobs, home.get("canteen_furnitures"), recipe, levels=levels)
            counts[food_id] = counts.get(food_id, 0) + 1
            mastery[food_id] = mastery.get(food_id, 0) + _MANUAL_MASTERY[quality]
            popularity += _MANUAL_POPULARITY[quality]
            for item, quantity in recipe["ingredients"].items():
                ingredients[item] = ingredients.get(item, 0) + quantity
            cook_type = recipe["cook_type"]
            group = cook_income.setdefault(cook_type, {"weighted_sell": 0, "rise": coeff["price_percent"]})
            if group["rise"] != coeff["price_percent"]:
                _fail("manual-cook-coefficient-invalid")
            group["weighted_sell"] += recipe["sell"] * _MANUAL_QUALITY_PERCENT[quality]
            unit_cost = recipe["sell"] * (100 + coeff["price_percent"]) // 100
            unit_earnings[food_id] = unit_cost

        for food_id, count in counts.items():
            row = menu[food_id]
            phase = state["phases"][food_id]
            reserved = 1 if phase["sold"] else 0
            if count > row["sell_num"] - row["sold_num"] - reserved:
                _fail("manual-menu-quota-exceeded")
            if (row["sold_num"] + count > _MAX
                    or row["sell_earnings"] + unit_earnings[food_id] * count > _MAX):
                _fail("human-counter-invalid")

        amount = sum(group["weighted_sell"] * (100 + group["rise"])
                     for group in cook_income.values()) // 10000
        if not _uint(amount, True):
            _fail("manual-income-invalid")
        if ((39 in balances) != (39 in sources)
                or (39 in sources and sources[39] != 15009)
                or (39 in balances and not _uint(balances[39]))
                or balances.get(39, 0) + amount > 0x7FFFFFFF
                or self._accruing + amount > _MAX):
            _fail("wallet-invalid")
        for item, debit in ingredients.items():
            if ((item in balances) != (item in sources)
                    or sources.get(item) != 58001
                    or not _uint(balances.get(item)) or balances[item] < debit):
                _fail("insufficient-manual-ingredients")
        rich_canteen = _row(self._rich, "canteens", "id", 4)
        attractive = rich_canteen.get("attractive")
        if type(attractive) is not dict or not _uint(attractive.get("dynamic")):
            _fail("manual-popularity-invalid")
        dynamic = max(0, attractive["dynamic"] +
                      popularity * _MANUAL_POPULARITY_HOLD_PERCENT // 100)
        if not _uint(dynamic):
            _fail("manual-popularity-invalid")

        for item, debit in ingredients.items():
            balances[item] -= debit
        for food_id, count in counts.items():
            menu[food_id]["sold_num"] += count
            menu[food_id]["sell_earnings"] += unit_earnings[food_id] * count
            foods[food_id]["proficiency"] = min(
                100, foods[food_id]["proficiency"] + mastery[food_id])
        balances[39] = balances.get(39, 0) + amount
        sources[39] = 15009
        attractive["dynamic"] = dynamic
        attractive["dynamic_update_time"] = now
        self._accruing += amount
        self._business["last_receive_earnings_time"] = now
        manual["mode"] = "auto"
        state["claim_sequence"] += 1
        self._response = {"result": 0}
        self._response_wallet = balances[39]
        self._operation_changed = True

    def _apply_human_in_place(self, transaction, own, values, balances, sources):
        from v5_server.business import h09_canteen_human as quantum, h09_backhome_skills as skills, h09_canteen_staff as staff
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("wallet-invalid")
        req, kind, now = transaction["request"], transaction["kind"], transaction["timestamp"]
        if req.get("architecture_id") != 4:
            _fail("architecture-unsupported")
        if not _uint(now, True):
            _fail("clock-backwards")
        if type(values) is not dict:
            _fail("state-unavailable")
        home = deepcopy(values.get(58001))
        if type(home) is not dict:
            _fail("state-unavailable")
        self._response = {"result": 0}
        self._response_wallet = None
        self._operation_changed = False
        state = getattr(self, "_human_state", None)
        if state is None:
            if kind == "canteen_human_mode" and req["cmd"] == 1:
                if self._active:
                    if now < self._clock:
                        _fail("clock-backwards")
                    self.advance_inventory(now, balances, sources)
                self._adopt_human(now, balances)
                state = self._human_state
                state["manual"] = {"mode": "manual"}
                self._operation_changed = True
            elif kind != "canteen_human_job":
                _fail("human-adoption-required")
            else:
                job, hero = req.get("type"), req.get("hero_id")
                if job not in (1, 2, 3) or not _uint(hero):
                    _fail("job-unsupported")
                if hero == 0:
                    hero = RULES_DOCUMENT["npc_jobs"][job]
                if hero in RULES_DOCUMENT["npc_jobs"].values():
                    _fail("human-adoption-required")
                if self._active:
                    if now < self._clock:
                        _fail("clock-backwards")
                    self.advance_inventory(now, balances, sources)
                self._careers = self._default_careers()
                home = deepcopy(values.get(58001))
                canteen = _row(home, "canteens", "id", 4)
                canteen["careers"] = deepcopy(self._careers)
                result = staff.staff_eligibility(own, home, values.get(58169), job, hero)
                if not result["allowed"]:
                    _fail("human-job-" + result["reason"])
                self._adopt_human(now, balances)
                self._careers = [r for r in self._careers if r["type"] != job]
                self._careers.append({"type": job, "hero_id": hero})
                self._careers.sort(key=lambda row: row["type"])
                self._operation_changed = True
        else:
            if not _uint(state.get("clock"), True) or now < state["clock"]:
                _fail("clock-backwards")
            home = deepcopy(values.get(58001))
            if type(home) is not dict:
                _fail("state-unavailable")
            if now > state["clock"]:
                changes = self.advance_human(now, balances, sources, home, own)
                if changes:
                    by_archive = {
                        r.get("archives_id"): r
                        for r in home.get("backhome_hero", [])
                        if type(r) is dict
                    }
                    for archive, delta in changes.items():
                        if archive in by_archive:
                            by_archive[archive]["fatigue"] = delta["after"]
            if kind == "canteen_human_job":
                job, hero = req.get("type"), req.get("hero_id")
                if job not in (1, 2, 3) or not _uint(hero):
                    _fail("job-unsupported")
                if hero == 0:
                    hero = RULES_DOCUMENT["npc_jobs"][job]
                canteen = _row(home, "canteens", "id", 4)
                canteen["careers"] = deepcopy(self._careers)
                result = staff.staff_eligibility(own, home, values.get(58169), job, hero)
                if not result["allowed"]:
                    _fail("human-job-" + result["reason"])
                previous = next((r for r in self._careers if r.get("type") == job), None)
                if previous != {"type": job, "hero_id": hero}:
                    self._careers = [r for r in self._careers if r["type"] != job]
                    self._careers.append({"type": job, "hero_id": hero})
                    self._careers.sort(key=lambda row: row["type"])
                    self._operation_changed = True
            elif kind == "canteen_human_mode":
                manual = state.get("manual", {"mode": "auto"})
                if type(manual) is not dict or manual.get("mode") not in {"auto", "manual", "pending"}:
                    _fail("manual-state-invalid")
                if req["cmd"] == 1:
                    if manual["mode"] == "pending":
                        _fail("manual-settlement-pending")
                    if manual["mode"] != "manual":
                        state["manual"] = {"mode": "manual"}
                        self._operation_changed = True
                elif manual["mode"] == "manual":
                    state["manual"] = {"mode": "pending"}
                    self._operation_changed = True
            elif kind == "canteen_human_menu":
                food_id, count = req.get("food_id"), req.get("sell_num")
                if food_id not in _RECIPES or not _uint(count):
                    _fail("food-unsupported")
                food = _row({"food": self._foods}, "food", "id", food_id)
                if not _uint(food.get("num")) or not _uint(food.get("proficiency")):
                    _fail("food-invalid")
                old = next((r for r in self._menu if r.get("food_id") == food_id), None)
                if old is not None and count and count != old["sell_num"]:
                    _fail("edit-unsupported")
                if count == 0:
                    self._menu = [r for r in self._menu if r.get("food_id") != food_id]
                    self._operation_changed = old is not None
                elif old is None:
                    self._menu.append({"food_id": food_id, "sell_num": count, "sold_num": 0, "sell_earnings": 0})
                    phase = state["phases"].setdefault(food_id, {"sold": 0, "cooked": 0, "income": 0,
                        "ingredients": {item: 0 for item in _RECIPES[food_id]["ingredients"]}})
                    phase["sold"] = 0
                    phase["income"] = 0
                    prior_pending = state["pending"].get(food_id)
                    if type(prior_pending) is not dict or prior_pending.get("work", 0) == 0:
                        state["pending"][food_id] = {"work": 0, "complete": False}
                    self._operation_changed = True
                if count:
                    jobs = {r["type"]: r["hero_id"] for r in self._careers}
                    levels = _human_job_levels(own, jobs)
                    coeff = skills.canteen_coefficients(
                        jobs, home.get("canteen_furnitures"), _RECIPES[food_id], levels=levels)
                    if len(self._menu) > coeff["menu_slots"]:
                        _fail("menu-capacity")
                    needed = {}
                    for row in self._menu:
                        phase = state["phases"][row["food_id"]]
                        remaining_work = quantum.PHYSICAL_Q * (row["sell_num"] - row["sold_num"]) - phase["sold"]
                        for item, quantity in _RECIPES[row["food_id"]]["ingredients"].items():
                            needed[item] = needed.get(item, 0) + (phase["ingredients"][item] + remaining_work * quantity) // quantum.PHYSICAL_Q
                    for item, amount in needed.items():
                        if not amount:
                            continue
                        if item not in balances and item not in sources:
                            _fail("insufficient-reserve")
                        if not _uint(balances.get(item)):
                            _fail("wallet-invalid")
                        if sources.get(item) != 58001:
                            _fail("inventory-namespace-conflict")
                        if balances[item] < amount:
                            _fail("insufficient-reserve")
            elif kind == "canteen_human_claim":
                if req.get("claim_sequence") != state["claim_sequence"]:
                    _fail("human-claim-sequence-invalid")
                amount = self._business["earnings"]
                if (not amount or (39 in sources and sources[39] != 15009)
                        or (39 in balances) != (39 in sources)
                        or (39 in balances and not _uint(balances[39]))
                        or balances.get(39, 0) + amount > 0x7FFFFFFF
                        or self._accruing + amount > _MAX
                        or state["claim_sequence"] >= _UINT64_MAX):
                    _fail("human-claim-unavailable")
                balances[39] = balances.get(39, 0) + amount
                sources[39] = 15009
                self._response_wallet = balances[39]
                self._business["earnings"] = 0
                self._business["last_receive_earnings_time"] = now
                self._accruing += amount
                state["claim_sequence"] += 1
                self._operation_changed = True
                self._response = {"result": 0, "earnings": amount}
            elif kind == "canteen_human_settlement":
                self._apply_manual_settlement(req, now, own, home, balances, sources, state)
            else:
                _fail("intent-invalid")
        self._provider = home
        self._changed = self._changed or self._operation_changed
        return []

    def inventory_ticks(self, now):
        if getattr(self, "_human_state", None) is not None:
            _fail("human-already-adopted")
        if not self._active:
            return 0
        if not _uint(now, True) or now < self._clock:
            _fail("clock-backwards")
        return (now - self._clock) // RULES_DOCUMENT["tick_seconds"]

    def advance_inventory(self, now, balances, sources):
        """Advance at ledger boundaries with an atomic tick and bounded work."""
        ticks = self.inventory_ticks(now)
        if not ticks:
            return
        # Every productive tick contributes revenue; with bounded storage the
        # loop is bounded even after arbitrarily long offline intervals.
        remaining = ticks
        stagnant = 0
        while remaining:
            if self._business["earnings"] >= RULES_DOCUMENT["storage"]:
                break
            progressed = False
            for row in self._menu:
                if self._business["earnings"] >= RULES_DOCUMENT["storage"]:
                    break
                food_id = row["food_id"]
                if row["sold_num"] >= row["sell_num"]:
                    continue
                recipe, phase = _RECIPES[food_id], self._phases[food_id]
                work = min(recipe["step_units"],
                           _PHYSICAL_DEN * (row["sell_num"] - row["sold_num"]) - phase["sold"])
                debits = {item: (phase["ingredients"][item] + quantity * work) // _PHYSICAL_DEN
                          for item, quantity in recipe["ingredients"].items()}
                if any(sources.get(item) != 58001 or not _uint(balances.get(item))
                       or balances[item] < amount for item, amount in debits.items()):
                    continue
                income_units = recipe["sell"] * (100 + RULES_DOCUMENT["cookware_bonus_percent"]) * work
                income, income_phase = divmod(phase["income"] + income_units, _INCOME_DEN)
                bank, bank_phase = divmod(self._bank_phase + income_units, _INCOME_DEN)
                sold, sold_phase = divmod(phase["sold"] + work, _PHYSICAL_DEN)
                cooked, cooked_phase = divmod(phase["cooked"] + work, _PHYSICAL_DEN)
                food = _row({"food": self._foods}, "food", "id", food_id)
                bank = min(bank, RULES_DOCUMENT["storage"] - self._business["earnings"])
                if (row["sell_earnings"] + income > _MAX or
                        food["num"] + cooked > _MAX):
                    continue
                for item, amount in debits.items():
                    balances[item] -= amount
                    phase["ingredients"][item] = (phase["ingredients"][item] + recipe["ingredients"][item] * work) % _PHYSICAL_DEN
                phase.update(income=income_phase, sold=sold_phase, cooked=cooked_phase)
                self._bank_phase = bank_phase
                row["sell_earnings"] += income
                row["sold_num"] += sold
                food["num"] += cooked
                self._business["earnings"] += bank
                progressed = True
            remaining -= 1
            stagnant = 0 if progressed else stagnant + 1
            if stagnant >= 29:
                break
        self._clock += ticks * RULES_DOCUMENT["tick_seconds"]
        self._business["last_earnings_update_time"] = self._clock

    def preview(self, transaction, own, values, balances, sources):
        """Return `(projected, rewards)` on detached copies without mutating inputs."""
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("wallet-invalid")
        trial = deepcopy(self)
        trial_balances, trial_sources = dict(balances), dict(sources)
        rewards = trial._apply(transaction, own, values, trial_balances, trial_sources)
        return trial, rewards

    def apply(self, transaction, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("wallet-invalid")
        trial = deepcopy(self)
        trial_balances, trial_sources = dict(balances), dict(sources)
        rewards = trial._apply(transaction, own, values, trial_balances, trial_sources)
        self.__dict__.clear()
        self.__dict__.update(trial.__dict__)
        balances.clear()
        balances.update(trial_balances)
        sources.clear()
        sources.update(trial_sources)
        return rewards

    def _apply_furniture_upgrade(self, transaction, own, values, balances, sources):
        uid = transaction["request"]["uid"]
        provider = deepcopy(values.get(58001, self._provider))
        if (not _uint(uid, True) or uid not in _CANTEEN_FURNITURE_COSTS
                or type(provider) is not dict
                or type(provider.get("canteen_furnitures")) is not list):
            _fail("furniture-upgrade-uid-invalid")
        furniture = provider["canteen_furnitures"]
        matches = [row for row in furniture
                   if type(row) is dict and row.get("uid") == uid]
        if len(matches) != 1:
            _fail("furniture-upgrade-unowned")
        row = matches[0]
        level = row.get("level")
        if not _uint(level, True) or level > 3:
            _fail("furniture-upgrade-level-invalid")
        next_level = level + 1
        cost = _CANTEEN_FURNITURE_COSTS[uid].get(next_level)
        if cost is None:
            _fail("furniture-upgrade-max-level")
        if (type(balances) is not dict or type(sources) is not dict or balances is sources
                or sources.get(2) != 15009 or not _uint(balances.get(2))
                or balances[2] > 0x7FFFFFFF or balances[2] < cost):
            _fail("furniture-upgrade-currency-unavailable")

        human_state = getattr(self, "_human_state", None)
        if human_state is not None:
            now = transaction["timestamp"]
            if not _uint(human_state.get("clock"), True) or now < human_state["clock"]:
                _fail("clock-backwards")
            if now > human_state["clock"]:
                changes = self.advance_human(now, balances, sources, provider, own)
                heroes = provider.get("backhome_hero")
                if type(heroes) is not list:
                    _fail("human-worker-invalid")
                for archive, change in changes.items():
                    owned = [hero for hero in heroes if type(hero) is dict
                             and hero.get("archives_id") == archive]
                    if len(owned) != 1:
                        _fail("human-worker-invalid")
                    owned[0]["fatigue"] = change["after"]

        row["level"] = next_level
        balances[2] -= cost
        self._provider = provider
        self._response = {"result": 0}
        self._response_wallet = balances[2]
        self._operation_changed = True
        self._changed = True

    def _apply(self, transaction, own, values, balances, sources):
        validate_intent(transaction)
        req, kind, now = transaction["request"], transaction["kind"], transaction["timestamp"]
        if kind == _CANTEEN_FURNITURE_KIND:
            self._response = {"result": 0}
            self._response_wallet = None
            self._operation_changed = False
            self._apply_furniture_upgrade(transaction, own, values, balances, sources)
            return []
        if kind in HUMAN_TRANSACTION_KINDS:
            return self._apply_human_in_place(transaction, own, values, balances, sources)
        if getattr(self, "_human_state", None) is not None:
            _fail("human-legacy-kind-disabled")
        if req["architecture_id"] != 4:
            _fail("architecture-unsupported")
        self._response = {"result": 0}
        self._response_wallet = None
        self._operation_changed = False
        if kind == "canteen_business_job":
            job, hero = req["type"], req["hero_id"]
            if RULES_DOCUMENT["npc_jobs"].get(job) != hero:
                _fail("job-unsupported")
            previous = [r for r in self._careers if r.get("type") == job]
            if previous != [{"type": job, "hero_id": hero}]:
                self._careers = [r for r in self._careers if r.get("type") != job]
                self._careers.append({"type": job, "hero_id": hero})
                self._operation_changed = True
            if not self._active and self._ready_to_start(balances, sources):
                self._start(now, balances, sources)
                self._operation_changed = True
        elif kind == "canteen_business_menu":
            food_id, count = req["food_id"], req["sell_num"]
            if food_id not in _RECIPES:
                _fail("food-unsupported")
            food = _row({"food": self._foods}, "food", "id", food_id)
            if not _uint(food.get("num")) or not _uint(food.get("proficiency")):
                _fail("food-invalid")
            old = next((r for r in self._menu if r.get("food_id") == food_id), None)
            if old is not None and count and count != old["sell_num"]:
                _fail("edit-unsupported")
            if count == 0:
                self._menu = [r for r in self._menu if r.get("food_id") != food_id]
                self._operation_changed = old is not None
            elif old is None:
                self._menu.append({"food_id": food_id, "sell_num": count,
                                   "sold_num": 0, "sell_earnings": 0})
                phase = self._phases.setdefault(food_id, {"sold": 0, "cooked": 0, "income": 0,
                    "ingredients": {item: 0 for item in _RECIPES[food_id]["ingredients"]}})
                # A fresh listing resets its sales counters, but its physical
                # cooking and ingredient progress belongs to the dish across
                # listings. Unlisted dishes do not advance those fractions.
                phase["sold"] = 0
                phase["income"] = 0
                self._operation_changed = True
            if count > 0:
                self._validate_menu()
                self._check_reserve(balances, sources)
            if not self._active and self._operation_changed and self._ready_to_start(balances, sources):
                self._start(now, balances, sources)
        else:
            if not self._active:
                if kind != "canteen_business_start":
                    _fail("start-required")
                self._start(now, balances, sources)
                amount = 0
                self._operation_changed = True
            else:
                if kind != "canteen_business_claim":
                    _fail("already-started")
                amount = self._business["earnings"]
                if (sources.get(39) != 15009 or not _uint(balances.get(39))
                        or balances[39] + amount > 0x7FFFFFFF or self._accruing + amount > _MAX):
                    _fail("wallet-invalid")
                if amount:
                    balances[39] = balances.get(39, 0) + amount
                    sources[39] = 15009
                    self._response_wallet = balances[39]
                    self._business["earnings"] = 0
                    self._business["last_receive_earnings_time"] = now
                    self._accruing += amount
                    self._operation_changed = True
            self._response = {"result": 0, "earnings": amount}
        self._changed = self._changed or self._operation_changed
        return []

    def render_into(self, values, *, commands=None):
        if not self._changed:
            return values
        from .h07_gear_rpc import clone_provider_value
        for command, baseline in ((58001, self._provider), (58003, self._rich)):
            source = values.get(command, baseline)
            room = _row(source, "canteens", "id", 4)
            if command == 58003 and not self._active and type(room.get("business")) is not dict:
                _fail("business-invalid")
            if commands is not None and command not in commands:
                continue
            provider = clone_provider_value(source)
            room = _row(provider, "canteens", "id", 4)
            if command == 58001 and type(self._provider) is dict:
                provider["canteen_furnitures"] = deepcopy(
                    self._provider.get("canteen_furnitures", []),
                )

            room["careers"] = deepcopy(self._careers)
            room["signature_dish"] = deepcopy(self._menu)
            if self._active:
                room["accruing_earnings"] = self._accruing
            if command == 58003:
                if self._active:
                    room["business"] = deepcopy(self._business)
                    provider["food"] = deepcopy(self._foods)
                    room["attractive"] = deepcopy(
                        _row(self._rich, "canteens", "id", 4).get("attractive"))
                else:
                    room["business"]["earnings"] = 0
            values[command] = provider
        return values

    replay_into = render_into

    def private_response_dto(self):
        state = getattr(self, "_human_state", None)
        if state is None:
            return {"response": deepcopy(self._response), "wallet": self._response_wallet,
                    "private_state_changed": self._operation_changed, "active": self._active,
                    "managed": self._changed, "clock": self._clock, "anchor": self._anchor}
        return {
            "response": deepcopy(self._response),
            "wallet": self._response_wallet,
            "state_changed": self._operation_changed,
            "private_state_changed": self._operation_changed,
            "adopted": True,
            "claim_sequence": state["claim_sequence"],
            "manual_mode": state.get("manual", {}).get("mode", "auto"),
            "active": self._active,
            "managed": self._changed,
            "clock": self._clock,
            "anchor": self._anchor,
            "service_phase": state["service_phase"],
            "bank_phase": state["bank_phase"],
            "accruing_earnings": self._accruing,
            "business": deepcopy(self._business),
            "careers": deepcopy(self._careers),
            "menu": deepcopy(self._menu),
        }


_V1_DTO_KEYS = frozenset({
    "response", "wallet", "private_state_changed", "active", "managed", "clock", "anchor",
})
_V2_DTO_KEYS = frozenset({
    "response", "wallet", "state_changed", "private_state_changed", "adopted", "manual_mode",
    "claim_sequence", "active", "managed", "clock", "anchor",
    "service_phase", "bank_phase", "accruing_earnings", "business", "careers", "menu",
})
_COMMAND_TRANSITION_KINDS = {
    58104: frozenset({"canteen_business_job", "canteen_human_job"}),
    58114: frozenset({"canteen_business_menu", "canteen_human_menu"}),
    58106: frozenset({"canteen_business_start", "canteen_business_claim", "canteen_human_claim"}),
    58108: frozenset({"canteen_human_mode"}),
    58116: frozenset({_CANTEEN_FURNITURE_KIND}),
    58120: frozenset({"canteen_human_settlement"}),
}


def response_for_transition(command, request, transaction, dto):
    if (type(transaction) is not dict or type(dto) is not dict
            or transaction.get("kind") not in _COMMAND_TRANSITION_KINDS.get(command, ())
            or type(dto.get("response")) is not dict
            or type(dto.get("private_state_changed")) is not bool
            or type(dto.get("active")) is not bool or type(dto.get("managed")) is not bool
            or not _uint(dto.get("clock")) or not _uint(dto.get("anchor"))
            or not validate_response(command, request, dto["response"])):
        _fail("transition-invalid")
    kind = transaction["kind"]
    wallet = dto.get("wallet")
    if kind in HUMAN_TRANSACTION_KINDS:
        if (set(dto) != _V2_DTO_KEYS or dto.get("adopted") is not True
                or dto["active"] is not True or dto["managed"] is not True
                or type(dto.get("state_changed")) is not bool
                or dto["private_state_changed"] is not dto["state_changed"]
                or not _uint64(dto.get("claim_sequence"))
                or dto.get("manual_mode") not in {"auto", "manual", "pending"}
                or dto["clock"] <= 0 or dto["anchor"] <= 0
                or type(dto.get("service_phase")) is not int
                or not 0 <= dto["service_phase"] < _human_rules.PHYSICAL_Q
                or type(dto.get("bank_phase")) is not int
                or not 0 <= dto["bank_phase"] < _human_rules.INCOME_Q
                or not _uint(dto.get("accruing_earnings"))
                or type(dto.get("business")) is not dict
                or type(dto.get("careers")) is not list
                or type(dto.get("menu")) is not list):
            _fail("transition-invalid")
        if kind == "canteen_human_claim":
            req = transaction.get("request")
            if (wallet is None or not _uint(wallet) or wallet > 0x7FFFFFFF
                    or dto["response"]["earnings"] <= 0 or dto["state_changed"] is not True
                    or type(req) is not dict or not _uint64(req.get("claim_sequence"))
                    or dto["claim_sequence"] != req["claim_sequence"] + 1):
                _fail("transition-invalid")
        elif kind == "canteen_human_settlement":
            req = transaction["request"]
            nonempty = bool(req["oper_list"])
            if (not _uint64(req.get("claim_sequence"))
                    or dto["state_changed"] is not True
                    or dto["claim_sequence"] != req["claim_sequence"] + 1
                    or dto["manual_mode"] != "auto"
                    or (nonempty != (wallet is not None))
                    or (wallet is not None and (not _uint(wallet) or wallet > 0x7FFFFFFF))):
                _fail("transition-invalid")
        elif kind == "canteen_human_mode":
            req = transaction["request"]
            wanted = "manual" if req["cmd"] == 1 else "pending"
            if req["cmd"] == 0 and dto["manual_mode"] == "auto":
                wanted = "auto"
            if dto["manual_mode"] != wanted or wallet is not None:
                _fail("transition-invalid")
        elif kind == _CANTEEN_FURNITURE_KIND:
            if wallet is None or not _uint(wallet) or wallet > 0x7FFFFFFF:
                _fail("transition-invalid")
        elif wallet is not None:
            _fail("transition-invalid")
    else:
        if (set(dto) != _V1_DTO_KEYS
                or (wallet is not None and not _uint(wallet))
                or (command not in (58106, 58116) and wallet is not None)
                or (kind == _CANTEEN_FURNITURE_KIND
                    and (wallet is None or wallet > 0x7FFFFFFF))):
            _fail("transition-invalid")
    return deepcopy(dto["response"])


def validate_response(command, request, response):
    if type(response) is not dict or response.get("result") != 0 or type(response.get("result")) is not int:
        return False
    if command == 58106:
        return set(response) == {"result", "earnings"} and _uint(response.get("earnings"))
    return command in (58104, 58108, 58114, 58116, 58120) and set(response) == {"result"}


def notifications_for_transition(command, transaction, dto):
    if (type(transaction) is not dict or transaction.get("kind") not in _ALL_TRANSACTION_KINDS
            or type(dto) is not dict or "wallet" not in dto
            or (dto["wallet"] is not None and not _uint(dto["wallet"]))
            or (command not in (58106, 58116, 58120) and dto["wallet"] is not None)
            or (transaction["kind"] == "canteen_human_claim" and dto["wallet"] is None)
            or (transaction["kind"] == _CANTEEN_FURNITURE_KIND
                and (command != 58116 or dto["wallet"] is None or dto["wallet"] > 0x7FFFFFFF))):
        _fail("transition-invalid")
    if dto["wallet"] is None:
        return []
    item_id = 2 if transaction["kind"] == _CANTEEN_FURNITURE_KIND else 39
    return [(17023, "p17_pb.sc_17023", {"normal_items": [{"id": item_id, "num": dto["wallet"]}]})]


def heartbeat_snapshot(plan, now):
    """One replay supplies all absolute values for a coalesced tick push."""
    if not getattr(plan, "_role_transactions_enabled", False) or getattr(plan, "_settings_store", None) is None:
        return None
    settings = plan._settings_store.snapshot()
    history = settings.get("role_transactions", [])
    if type(history) is list:
        active = any(row.get("kind") in _ALL_TRANSACTION_KINDS for row in history if type(row) is dict)
    else:
        from v5_server.business.h09_history import HistoryView
        if not isinstance(history, HistoryView):
            raise ValueError("canteen-history-invalid")
        backend = getattr(history._reader, "__self__", None)
        if backend is None or backend.heads.get("role") != history.head:
            raise ValueError("canteen-history-invalid")
        active = (any(row.get("kind") in _ALL_TRANSACTION_KINDS for row in history.iter_pending() if type(row) is dict)
                  or bool(backend.query_latest_facts("role", kinds=sorted(_ALL_TRANSACTION_KINDS), limit=1)))
    if not active:
        return None
    _day, _days, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    overlays, private = {}, {REPLAY_KEY: None}
    _own, balances, sources, _rewards = plan._role_projection(
        now, settings, balances, sources, provider_overlays=overlays,
        provider_commands={58001, 58003}, private_projectors=private)
    state = private[REPLAY_KEY]
    if not state["active"] or state["clock"] <= state["anchor"]:
        return None
    home = _row(overlays[58001], "canteens", "id", 4)
    rich = overlays[58003]
    info = _row(rich, "canteens", "id", 4)["business"]
    tick = {"architecture_id": 4, "earnings": info["earnings"],
            "last_earnings_update_time": info["last_earnings_update_time"],
            "signature_dish": deepcopy(home["signature_dish"]), "food": deepcopy(rich["food"])}
    # Preserve the original five-ingredient pushes for the captured dishes;
    # add ingredients of other listed recipes when those recipes are used.
    watched = {114, 117} | {row["food_id"] for row in home["signature_dish"]}
    ingredients = {item: balances[item] for food_id in watched for item in _RECIPES[food_id]["ingredients"]
                   if item in balances and sources.get(item) == 58001}
    return state["clock"], tick, ingredients
