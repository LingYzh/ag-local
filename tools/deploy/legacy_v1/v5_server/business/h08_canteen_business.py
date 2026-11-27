"""Typed, evidence-bounded local NPC canteen business replay.

The frozen captured bank is never an opening balance. New activity starts at
zero phases and zero bank only after an explicit local business intent.
"""
from __future__ import annotations

from copy import deepcopy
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
RPC_SPECS = {
    58104: ("canteen_business_job", "p58_pb.cs_58104", "p58_pb.sc_58105",
            {"architecture_id", "type", "hero_id"}, set()),
    58114: ("canteen_business_menu", "p58_pb.cs_58114", "p58_pb.sc_58115",
            {"architecture_id", "food_id", "sell_num"}, set()),
    58106: ("canteen_business_claim", "p58_pb.cs_58106", "p58_pb.sc_58107",
            {"architecture_id"}, set()),
}
_MAX = 0xFFFFFFFF
_RECIPES = RULES_DOCUMENT["recipes"]
_PHYSICAL_DEN = RULES_DOCUMENT["physical_denominator"]
_INCOME_DEN = RULES_DOCUMENT["income_denominator"]


def allowed_targets(values):
    try:
        _row(values.get(58001), "canteens", "id", 4)
    except (AttributeError, ValueError):
        targets = set()
    else:
        targets = {4}
    return {kind: set(targets) for kind in TRANSACTION_KINDS}


def _uint(value, positive=False):
    return type(value) is int and 0 <= value <= _MAX and (not positive or value > 0)


def _fail(code):
    raise ValueError("canteen-business-" + code)


def make_transaction(command, request, now):
    specs = {58104: ("canteen_business_job", {"architecture_id", "type", "hero_id"}),
             58114: ("canteen_business_menu", {"architecture_id", "food_id", "sell_num"}),
             58106: ("canteen_business_claim", {"architecture_id"})}
    if (command not in specs or type(request) is not dict or set(request) != specs[command][1]
            or not _uint(now, True) or any(not _uint(v) for v in request.values())):
        return None
    return {"kind": specs[command][0], "target_id": request["architecture_id"],
            "items": [], "timestamp": now, "request": deepcopy(request)}


def make_transaction_for_plan(command, request, now, plan, settings):
    transaction = make_transaction(command, request, now)
    if transaction is None or command != 58106:
        return transaction
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    private = {REPLAY_KEY: None}
    plan._role_projection(now, settings, balances, sources, private_projectors=private)
    if not private[REPLAY_KEY]["active"]:
        transaction["kind"] = "canteen_business_start"
    return transaction


def validate_intent(transaction):
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str or transaction.get("kind") not in TRANSACTION_KINDS
            or type(transaction.get("items")) is not list or transaction.get("items") != []
            or not _uint(transaction.get("target_id"), True)
            or not _uint(transaction.get("timestamp"), True)):
        _fail("intent-invalid")
    kind = transaction["kind"]
    command = {"canteen_business_job": 58104, "canteen_business_menu": 58114,
               "canteen_business_start": 58106, "canteen_business_claim": 58106}[kind]
    expected = make_transaction(command, transaction["request"], transaction["timestamp"])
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

    def advance_inventory(self, now, balances, sources):
        """Advance at ledger boundaries with an atomic tick and bounded work."""
        if not self._active:
            return
        if not _uint(now, True) or now < self._clock:
            _fail("clock-backwards")
        ticks = (now - self._clock) // RULES_DOCUMENT["tick_seconds"]
        if ticks <= 0:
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

    def _apply(self, transaction, own, values, balances, sources):
        validate_intent(transaction)
        req, kind, now = transaction["request"], transaction["kind"], transaction["timestamp"]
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

    def _merge(self, values):
        if not self._changed:
            return values
        result = values
        provider = deepcopy(result.get(58001, self._provider))
        home = _row(provider, "canteens", "id", 4)
        home["careers"] = deepcopy(self._careers)
        home["signature_dish"] = deepcopy(self._menu)
        if self._active:
            home["accruing_earnings"] = self._accruing
        result[58001] = provider
        rich = deepcopy(result.get(58003, self._rich))
        room = _row(rich, "canteens", "id", 4)
        room["careers"] = deepcopy(self._careers)
        room["signature_dish"] = deepcopy(self._menu)
        if self._active:
            room["accruing_earnings"] = self._accruing
            room["business"] = deepcopy(self._business)
            rich["food"] = deepcopy(self._foods)
        else:
            # Once explicit local controls exist, do not show the frozen
            # historical bank as locally claimable while activation is pending.
            if type(room.get("business")) is not dict:
                _fail("business-invalid")
            room["business"]["earnings"] = 0
        result[58003] = rich
        return result

    render_into = _merge
    replay_into = _merge

    def private_response_dto(self):
        return {"response": deepcopy(self._response), "wallet": self._response_wallet,
                "private_state_changed": self._operation_changed, "active": self._active,
                "managed": self._changed, "clock": self._clock, "anchor": self._anchor}


def response_for_transition(command, request, transaction, dto):
    if (type(dto) is not dict or set(dto) != {"response", "wallet", "private_state_changed", "active", "managed", "clock", "anchor"}
            or type(dto.get("response")) is not dict
            or type(dto.get("private_state_changed")) is not bool or type(dto.get("active")) is not bool
            or type(dto.get("managed")) is not bool
            or not _uint(dto.get("clock")) or not _uint(dto.get("anchor"))
            or not validate_response(command, request, dto["response"])):
        _fail("transition-invalid")
    wallet = dto.get("wallet")
    if wallet is not None and not _uint(wallet):
        _fail("transition-invalid")
    return deepcopy(dto["response"])


def validate_response(command, request, response):
    if type(response) is not dict or response.get("result") != 0 or type(response.get("result")) is not int:
        return False
    if command == 58106:
        return set(response) == {"result", "earnings"} and _uint(response.get("earnings"))
    return command in (58104, 58114) and set(response) == {"result"}


def notifications_for_transition(command, transaction, dto):
    if (type(dto) is not dict or "wallet" not in dto or
            (dto["wallet"] is not None and not _uint(dto["wallet"])) or
            (command != 58106 and dto["wallet"] is not None)):
        _fail("transition-invalid")
    return ([] if dto["wallet"] is None else
            [(17023, "p17_pb.sc_17023", {"normal_items": [{"id": 39, "num": dto["wallet"]}]})])


def heartbeat_snapshot(plan, now):
    """One replay supplies all absolute values for a coalesced tick push."""
    if not getattr(plan, "_role_transactions_enabled", False) or getattr(plan, "_settings_store", None) is None:
        return None
    settings = plan._settings_store.snapshot()
    history = settings.get("role_transactions", [])
    if type(history) is list:
        active = any(row.get("kind") in TRANSACTION_KINDS for row in history if type(row) is dict)
    else:
        from v5_server.business.h09_history import HistoryView
        if not isinstance(history, HistoryView):
            raise ValueError("canteen-history-invalid")
        backend = getattr(history._reader, "__self__", None)
        if backend is None or backend.heads.get("role") != history.head:
            raise ValueError("canteen-history-invalid")
        active = (any(row.get("kind") in TRANSACTION_KINDS for row in history.iter_pending() if type(row) is dict)
                  or bool(backend.query_latest_facts("role", kinds=sorted(TRANSACTION_KINDS), limit=1)))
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
