"""Replay chip unlocks and hero-chip slot changes against pinned client data."""
from __future__ import annotations

from copy import copy, deepcopy

from v5_server.business import h07_chips_rules as rules
from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS, MINIMUM_EXP

PROVIDER_COMMAND = 50001
TRANSACTION_KINDS = frozenset({"chip_unlock", "chip_install"})
RULES_SHA256 = rules.RULES_SHA256
NOTIFY_PROVIDER = False
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True  # Costs only item 47; no gold, hero growth or task event.
RPC_SPECS = {
    50002: ("chip_unlock", "p50_pb.cs_50002", "p50_pb.sc_50003", {"id"}, set()),
    50018: ("chip_install", "p50_pb.cs_50018", "p50_pb.sc_50019",
            {"hero_id", "slot_id", "secondary"}, set()),
}
_FIELDS = {1: "unlock_kernel_chip", 2: "unlock_secondary_chip",
           3: "unlock_hero_chip", 4: "unlock_reviser_chip"}
_HERO_SLOTS = {}
for _chip_id, _config in rules.CHIPS.items():
    if _config[0] == 3:
        _HERO_SLOTS.setdefault(_config[1], set()).add(_config[2])
_HERO_IDS = frozenset(_HERO_SLOTS)


def _fail(code):
    raise ValueError("chip-" + code)


def _uint(value, minimum=0):
    return type(value) is int and minimum <= value <= 0xFFFFFFFF


def _provider(value):
    if type(value) is not dict:
        _fail("provider-invalid")
    for chip_type, field in _FIELDS.items():
        rows = value.get(field)
        if (type(rows) is not list or any(not _uint(chip, 1) for chip in rows)
                or len(rows) != len(set(rows))):
            _fail("provider-invalid")
        for chip in rows:
            if not _uint(chip, 1) or chip not in rules.CHIPS or rules.CHIPS[chip][0] != chip_type:
                _fail("provider-invalid")
    state = value.get("hero_chip_state", [])
    if type(state) is not list:
        _fail("provider-invalid")
    seen_heroes = set()
    unlocked = set(value["unlock_hero_chip"])
    for row in state:
        if (type(row) is not dict or not {"hero_id"}.issubset(row)
                or set(row) - {"hero_id", "secondary"}
                or not _uint(row.get("hero_id"), 1) or row["hero_id"] not in _HERO_IDS
                or row["hero_id"] in seen_heroes):
            _fail("provider-invalid")
        hero_id = row["hero_id"]
        seen_heroes.add(hero_id)
        secondary = row.get("secondary", [])
        if type(secondary) is not list:
            _fail("provider-invalid")
        seen_slots = set()
        for chip_id in secondary:
            if not _uint(chip_id):
                _fail("provider-invalid")
            # The client keeps zero placeholders in this repeated field and
            # skips them while rebuilding its role-type map.
            if chip_id == 0:
                continue
            config = rules.CHIPS.get(chip_id)
            if (config is None or config[0] != 3 or config[1] != hero_id
                    or config[2] not in _HERO_SLOTS[hero_id] or config[2] in seen_slots
                    or chip_id not in unlocked):
                _fail("provider-invalid")
            seen_slots.add(config[2])
    return value


def _heroes(own):
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("heroes-invalid")
    result = {}
    for hero in own["hero_info_list"]:
        base = hero.get("hero_base_info") if type(hero) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id, 1) or hero_id in result:
            _fail("heroes-invalid")
        result[hero_id] = hero
    return result


def _owned_hero(heroes, hero_id):
    row = heroes.get(hero_id)
    if row is None or row.get("unlock") != 1:
        _fail("hero-unowned")
    return row


def _condition(condition_id, own, values, heroes):
    if condition_id == 0:
        return True
    rule = rules.CONDITIONS.get(condition_id)
    if rule is None:
        _fail("condition-unconfigured")
    kind, params = rule
    if kind == 1014 and len(params) == 1:
        player = values.get(12009)
        level = player.get("user_level") if type(player) is dict else None
        return _uint(level, 1) and level >= params[0]
    if kind not in (1015, 1025, 1026, 1027) or len(params) != 2:
        _fail("condition-unsupported")
    hero_id, required = params
    hero = _owned_hero(heroes, hero_id)
    base = hero["hero_base_info"]
    if kind == 1015:
        actual = base.get("level")
    elif kind == 1026:
        # HeroData.star is the internal HeroStarCfg id (SS=400, SSS=500).
        actual = base.get("star")
    elif kind == 1025:
        rows = base.get("skill_intensify_attribute_list", [])
        if type(rows) is not list:
            _fail("attribute-state-invalid")
        seen, actual = set(), 0
        for row in rows:
            if (type(row) is not dict or not _uint(row.get("index"), 1)
                    or row["index"] in seen or not _uint(row.get("level"))):
                _fail("attribute-state-invalid")
            seen.add(row["index"])
            actual += row["level"]
    else:
        # P08Support.IsConditionAchieved/1027 uses ontology archive.lv;
        # 1028, a separate condition, uses trust.level. Do not conflate them.
        archive_id = next((key for key, forms in ARCHIVE_HERO_IDS.items() if hero_id in forms), None)
        archives = own.get("archives", [])
        if type(archives) is not list:
            _fail("archive-state-invalid")
        rows = [row for row in archives if type(row) is dict and row.get("archive_id") == archive_id]
        if (archive_id is None or len(rows) != 1 or not _uint(rows[0].get("exp"))
                or rows[0]["exp"] > MINIMUM_EXP[-1]):
            _fail("archive-state-invalid")
        actual = sum(rows[0]["exp"] >= minimum for minimum in MINIMUM_EXP)
    return _uint(actual) and actual >= required


def allowed_targets(values):
    if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
        return {}
    # Eligibility is re-evaluated at execution, using the current replayed hero.
    return {"chip_unlock": set(rules.CHIPS), "chip_install": set(_HERO_IDS)}


def validate_intent(transaction):
    if (type(transaction) is not dict or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS or transaction.get("items") != []
            or not _uint(transaction.get("timestamp"), 1)
            or not _uint(transaction.get("target_id"), 1)
            or type(transaction.get("request")) is not dict):
        _fail("intent-invalid")
    request = transaction["request"]
    if transaction["kind"] == "chip_unlock":
        if (set(request) != {"id"} or not _uint(request.get("id"), 1)
                or request["id"] != transaction["target_id"]
                or transaction["target_id"] not in rules.CHIPS):
            _fail("intent-invalid")
        return
    if (set(request) != {"hero_id", "slot_id", "secondary"}
            or not _uint(request.get("hero_id"), 1)
            or request["hero_id"] != transaction["target_id"]
            or transaction["target_id"] not in _HERO_IDS
            or not _uint(request.get("slot_id"), 1)
            or request["slot_id"] not in _HERO_SLOTS[transaction["target_id"]]
            or not _uint(request.get("secondary"))):
        _fail("intent-invalid")
    chip_id = request["secondary"]
    if chip_id == 0:
        # The current NewHeroChipView unload callback sends
        # EnabledHeroChip(hero_id, 0, ChipCfg[curChipID].role_type_id).
        # No chip configuration is needed for the zero sentinel.
        return
    config = rules.CHIPS.get(chip_id)
    if (config is None or config[0] != 3 or config[1] != request["hero_id"]
            or config[2] != request["slot_id"]):
        _fail("intent-invalid")


def make_transaction(command, request, now):
    if command == 50002:
        kind = "chip_unlock"
        target_id = request.get("id") if type(request) is dict else None
    elif command == 50018:
        kind = "chip_install"
        target_id = request.get("hero_id") if type(request) is dict else None
    else:
        return None
    candidate = {"kind": kind, "target_id": target_id, "items": [],
                 "timestamp": now, "request": deepcopy(request)}
    try:
        validate_intent(candidate)
    except ValueError:
        return None
    return candidate


class Projector:
    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None

    def preview(self, transaction, own, values, *, shared=False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        trial = copy(self)
        provider = deepcopy(self._provider if self._provider is not None else values.get(PROVIDER_COMMAND))
        _provider(provider)
        own_candidate = own if shared else deepcopy(own)
        if transaction["kind"] == "chip_install":
            hero_id = transaction["target_id"]
            request = transaction["request"]
            heroes = _heroes(own)
            _owned_hero(heroes, hero_id)
            chip_id, slot_id = request["secondary"], request["slot_id"]
            if chip_id and chip_id not in provider["unlock_hero_chip"]:
                _fail("chip-unowned")
            state = provider.get("hero_chip_state", [])
            row = next((item for item in state if item["hero_id"] == hero_id), None)
            current = [] if row is None else row.get("secondary", [])
            current_index = next((index for index, item in enumerate(current)
                                  if item and rules.CHIPS[item][2] == slot_id), None)
            if chip_id == 0:
                desired = list(current)
                if current_index is not None:
                    desired[current_index] = 0
            elif current_index is not None:
                desired = list(current)
                if desired[current_index] != chip_id:
                    desired[current_index] = chip_id
            elif 0 in current:
                desired = list(current)
                desired[desired.index(0)] = chip_id
            else:
                desired = [*current, chip_id]
            if desired != current:
                if desired:
                    if row is None:
                        state = [*state, {"hero_id": hero_id, "secondary": desired}]
                    else:
                        row["secondary"] = desired
                    provider["hero_chip_state"] = state
            trial._provider = provider
            return trial, own_candidate, {}, {}

        chip = transaction["target_id"]
        chip_type, subject, role_type, condition, fees, modules = rules.CHIPS[chip]
        field = _FIELDS[chip_type]
        if chip in provider[field]:
            trial._provider = provider
            return trial, own_candidate, {}, {}
        heroes = _heroes(own)
        if chip_type == 3:
            _owned_hero(heroes, subject)
        elif chip_type == 4:
            if role_type == 5:
                _owned_hero(heroes, subject)
            elif role_type == 6:
                base = rules.CHIPS.get(subject)
                if base is None or base[0] != 4 or base[2] != 5 or subject not in provider[field]:
                    _fail("base-module-locked")
                _owned_hero(heroes, base[1])
                # ChipTools.GetNextCharChipIDToUnlock exposes the first locked
                # extra in the configuration's order, never a later module.
                extras = [key for key, cfg in rules.CHIPS.items()
                          if cfg[0] == 4 and cfg[1] == subject and cfg[2] == 6]
                next_extra = next((key for key in extras if key not in provider[field]), None)
                if chip != next_extra:
                    _fail("module-order-invalid")
            else:
                _fail("module-type-unsupported")
        if not all(_condition(condition_id, own, values, heroes) for condition_id in (condition, *modules)):
            _fail("condition-unmet")
        costs = {}
        for item_id, amount in fees:
            if item_id != 47 or not _uint(amount, 1):
                _fail("cost-unconfigured")
            costs[item_id] = costs.get(item_id, 0) + amount
        provider[field].append(chip)
        trial._provider = provider
        return trial, own_candidate, costs, {}

    def apply(self, transaction, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        trial, _own, costs, _refunds = self.preview(transaction, own, values, shared=True)
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in costs.items():
            current, source = balances.get(item_id, 0), sources.get(item_id)
            if (not _uint(current) or current < amount or source not in (None, 15009)
                    or (item_id in balances and source != 15009)
                    or type(values.get(15009)) is not dict):
                _fail("inventory-insufficient-or-invalid")
            next_balances[item_id], next_sources[item_id] = current - amount, 15009
        self._provider = trial._provider
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return []

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
