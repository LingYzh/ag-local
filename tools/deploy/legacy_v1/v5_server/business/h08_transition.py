"""Replay the frozen 14112/14114 exclusive-transition actions."""
from __future__ import annotations

from copy import copy
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_equipment as equipment
from v5_server.business import h07_equipment_enchant as equipment_enchant
from v5_server.business import h07_equipment_rules as equipment_rules
from v5_server.business import h08_transition_rules as rules


PROVIDER_COMMAND = 14009
DEPENDENCY_PROVIDER_COMMANDS = (13009,)
REPLAY_KEY = "h08_transition"
TRANSACTION_KINDS = frozenset({"transition_gift_pt_upgrade", "transition_skill_save"})
NO_TASK_EFFECT = True
TASK_TRANSACTION_KINDS = frozenset({"transition_gift_pt_upgrade"})
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = True
_UINT32_MAX = 0xFFFFFFFF

RPC_SPECS = {
    14112: ("transition_gift_pt_upgrade", "p14_pb.cs_14112", "p14_pb.sc_14113",
            {"hero_id", "slot_id", "lv_up_num"}, set()),
    14114: ("transition_skill_save", "p14_pb.cs_14114", "p14_pb.sc_14115",
            {"hero_id", "slot_id", "skill_list"}, {"skill_list"}),
}

RULES_DOCUMENT = {
    "transition_rules_sha256": rules.RULES_SHA256,
    "equipment_rules_sha256": equipment_rules.RULES_SHA256,
    "equipment_level_helper": "h07_equipment_enchant._gear_level",
    "equipment_qualification": {
        "provider": 13009,
        "own_slot_field": "hero_info_list[].equip[].{pos,equip_id}",
        "slot_index": "transition slot id equals equipment pos 1..6",
        "owner": "equipment hero_id and unique 14009 slot reference must match request hero_id",
        "level": "derived from prefab star, now_break_level and exp; cached level ignored",
        "minimum_level": rules.EQUIPMENT_UNLOCK_LEVEL,
    },
    "storage": "14009.hero_info_list[].hero_base_info.exclusive_skill_list[].{slot_id,skill_list,talent_points}",
    "point_upgrade": "cumulative per-point cost rows for current talent_points+1..new talent_points",
    "skill_save": "result-only; exact hero-and-slot HeroCfg allow-list; max two skills; sum levels <= slot points",
    "result_only": True,
    "notifications": "no 14007 or 17023 from the domain; shared RPC boundary emits absolute 17023 wallet values",
    "sources": rules.RULES_DOCUMENT["source_sha256"],
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("transition-" + code)


def _uint(value: object, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _normalized_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if set(request) - fields or not (set(fields) - repeated).issubset(request):
        return None
    normalized = dict(request)
    for field in repeated:
        normalized.setdefault(field, [])
    hero_id = normalized.get("hero_id")
    slot_id = normalized.get("slot_id")
    if (not _uint(hero_id, 1) or hero_id not in rules.HERO_SLOT_SKILLS
            or not _uint(slot_id, 1, rules.SLOT_COUNT)
            or slot_id not in rules.HERO_SLOT_SKILLS[hero_id]):
        return None
    if kind == "transition_gift_pt_upgrade":
        amount = normalized.get("lv_up_num")
        if not _uint(amount, 1, rules.MAX_TALENT_POINTS):
            return None
    else:
        skills = normalized["skill_list"]
        if type(skills) is not list or len(skills) > rules.MAX_DISTINCT_SKILLS:
            return None
        allowlist = rules.HERO_SLOT_SKILLS[hero_id][slot_id]
        seen = set()
        normalized_skills = []
        total = 0
        for row in skills:
            if type(row) is not dict or set(row) != {"skill_id", "skill_level"}:
                return None
            skill_id, level = row.get("skill_id"), row.get("skill_level")
            if (not _uint(skill_id, 1) or skill_id not in allowlist or skill_id in seen
                    or not _uint(level, 1, rules.MAX_TALENT_POINTS)):
                return None
            seen.add(skill_id)
            total += level
            normalized_skills.append({"skill_id": skill_id, "skill_level": level})
        if total > rules.MAX_TALENT_POINTS:
            return None
        normalized["skill_list"] = normalized_skills
    return normalized


def _cost_for_points(current: int, amount: int) -> dict[int, int]:
    if (not _uint(current, maximum=rules.MAX_TALENT_POINTS)
            or not _uint(amount, 1, rules.MAX_TALENT_POINTS)
            or current + amount > rules.MAX_TALENT_POINTS):
        _fail("point-range-invalid")
    costs: dict[int, int] = {}
    for point in range(current + 1, current + amount + 1):
        row = rules.POINT_COSTS.get(point)
        if type(row) is not dict:
            _fail("point-cost-unconfigured")
        for item_id, quantity in row.items():
            if not _uint(item_id, 1) or not _uint(quantity, 1):
                _fail("point-cost-invalid")
            costs[item_id] = costs.get(item_id, 0) + quantity
            if costs[item_id] > _UINT32_MAX:
                _fail("point-cost-overflow")
    return costs


def _items(costs: dict[int, int]) -> list[dict[str, int]]:
    return [{"id": item_id, "num": amount}
            for item_id, amount in sorted(costs.items()) if amount]


def _possible_cost_items(amount: int) -> set[tuple[tuple[int, int], ...]]:
    result = set()
    for current in range(rules.MAX_TALENT_POINTS - amount + 1):
        costs = _cost_for_points(current, amount)
        result.add(tuple(sorted(costs.items())))
    return result


def allowed_targets(values: object) -> dict[str, set[int]]:
    heroes = set(rules.HERO_SLOT_SKILLS)
    return {kind: set(heroes) for kind in TRANSACTION_KINDS}


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}):
        _fail("intent-invalid")
    kind, target_id, items, timestamp, request = (
        transaction["kind"], transaction["target_id"], transaction["items"],
        transaction["timestamp"], transaction["request"],
    )
    if (type(kind) is not str or kind not in TRANSACTION_KINDS
            or not _uint(target_id, 1) or type(items) is not list
            or not _uint(timestamp, 1) or type(request) is not dict):
        _fail("intent-invalid")
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    if command is None:
        _fail("intent-kind-invalid")
    normalized = _normalized_request(command, request)
    if normalized is None or normalized != request or target_id != request["hero_id"]:
        _fail("request-invalid")
    if command == 14114:
        if items:
            _fail("intent-items-invalid")
        return
    amount = request["lv_up_num"]
    seen = set()
    normalized_items = []
    for row in items:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), 1) or row["id"] not in rules.COST_SOURCES
                or not _uint(row.get("num"), 1) or row["id"] in seen):
            _fail("intent-items-invalid")
        seen.add(row["id"])
        normalized_items.append((row["id"], row["num"]))
    if tuple(normalized_items) not in _possible_cost_items(amount):
        _fail("intent-items-invalid")


def make_transaction(command: int, request: object, now: int, *, current_points: int = 0) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, 1):
        return None
    kind = RPC_SPECS[command][0]
    if command == 14112:
        if (not _uint(current_points, maximum=rules.MAX_TALENT_POINTS)
                or current_points + normalized["lv_up_num"] > rules.MAX_TALENT_POINTS):
            return None
        items = _items(_cost_for_points(current_points, normalized["lv_up_num"]))
    else:
        items = []
    candidate = {"kind": kind, "target_id": normalized["hero_id"], "items": items,
                 "timestamp": now, "request": normalized}
    try:
        validate_intent(candidate)
    except ValueError:
        return None
    return candidate


def _transition_rows(base: dict, hero_id: int) -> dict[int, dict]:
    rows = base.get("exclusive_skill_list", [])
    if rows is None:
        rows = []
    if type(rows) is not list:
        _fail("state-slots-invalid")
    result: dict[int, dict] = {}
    for row in rows:
        if type(row) is not dict or set(row) - {"slot_id", "skill_list", "talent_points"}:
            _fail("state-slot-invalid")
        slot_id = row.get("slot_id")
        points = row.get("talent_points", 0)
        skills = row.get("skill_list", [])
        if (not _uint(slot_id, 1, rules.SLOT_COUNT) or slot_id in result
                or slot_id not in rules.HERO_SLOT_SKILLS.get(hero_id, {})
                or not _uint(points, maximum=rules.MAX_TALENT_POINTS)):
            _fail("state-slot-invalid")
        normalized = _normalized_request(14114, {
            "hero_id": hero_id, "slot_id": slot_id, "skill_list": skills,
        })
        if normalized is None or sum(entry["skill_level"] for entry in normalized["skill_list"]) > points:
            _fail("state-skills-invalid")
        result[slot_id] = {"row": row, "talent_points": points,
                           "skill_list": normalized["skill_list"]}
    return result


def _hero_and_transition(own: dict, hero_id: int, slot_id: int):
    heroes = equipment._hero_rows(own)
    hero = heroes.get(hero_id)
    if hero is None or hero.get("unlock") != 1:
        _fail("hero-unowned")
    base = hero.get("hero_base_info")
    if type(base) is not dict:
        _fail("hero-state-invalid")
    rows = _transition_rows(base, hero_id)
    return hero, base, rows, rows.get(slot_id)


def _qualified_equipment(own: dict, values: dict, hero_id: int, slot_id: int) -> None:
    provider = values.get(13009)
    try:
        _gear_rows, by_id = equipment._provider_rows(provider)
        heroes = equipment._hero_rows(own)
        references = equipment._equip_references(heroes)
    except ValueError as error:
        _fail("equipment-state-invalid")
    hero = heroes.get(hero_id)
    if hero is None or hero.get("unlock") != 1:
        _fail("hero-unowned")
    slots = [row for row in hero["equip"] if row["pos"] == slot_id]
    if len(slots) != 1 or not slots[0]["equip_id"]:
        _fail("equipment-slot-empty")
    equip_id = slots[0]["equip_id"]
    if references.get(equip_id) != (hero_id, slot_id):
        _fail("equipment-slot-owner-mismatch")
    equip_row = by_id.get(equip_id)
    if equip_row is None or equip_row.get("hero_id") != hero_id:
        _fail("equipment-not-owned-by-hero")
    prefab_id = equip_row.get("prefab_id")
    prefab = equipment_rules.PREFABS.get(prefab_id) if _uint(prefab_id, 1) else None
    if prefab is None or prefab.get("pos") != slot_id:
        _fail("equipment-slot-mismatch")
    try:
        level = equipment_enchant._gear_level(equip_row)
    except ValueError:
        _fail("equipment-level-state-invalid")
    if level < rules.EQUIPMENT_UNLOCK_LEVEL:
        _fail("equipment-level-required")


def _apply_preview(
    transaction: dict,
    own: object,
    values: object,
    *,
    skip_equipment_qualification: bool = False,
):
    validate_intent(transaction)
    if type(own) is not dict or type(values) is not dict:
        _fail("projection-invalid")
    request = transaction["request"]
    hero_id, slot_id = request["hero_id"], request["slot_id"]
    own_candidate = deepcopy(own)
    if not skip_equipment_qualification:
        _qualified_equipment(own_candidate, values, hero_id, slot_id)
    _hero, base, slots, current = _hero_and_transition(own_candidate, hero_id, slot_id)
    current_points = current["talent_points"] if current is not None else rules.INITIAL_TALENT_POINTS
    costs = {}
    kind = transaction["kind"]
    if kind == "transition_gift_pt_upgrade":
        amount = request["lv_up_num"]
        if current_points + amount > rules.MAX_TALENT_POINTS:
            _fail("point-cap")
        costs = _cost_for_points(current_points, amount)
        if transaction["items"] != _items(costs):
            _fail("intent-cost-mismatch")
        next_points = current_points + amount
        if current is None:
            if base.get("exclusive_skill_list") is None:
                base["exclusive_skill_list"] = []
            base["exclusive_skill_list"].append({
                "slot_id": slot_id, "skill_list": [], "talent_points": next_points,
            })
        else:
            current["row"]["talent_points"] = next_points
    elif kind == "transition_skill_save":
        skill_list = request["skill_list"]
        if sum(row["skill_level"] for row in skill_list) > current_points:
            _fail("skill-point-budget-exceeded")
        new_list = deepcopy(skill_list)
        if current is None:
            if new_list:
                _fail("skill-point-budget-exceeded")
        else:
            current["row"]["skill_list"] = new_list
    else:
        _fail("intent-kind-invalid")
    return None, own_candidate, costs, {}


def _current_points(own: dict, hero_id: int, slot_id: int) -> int:
    _hero, _base, _slots, current = _hero_and_transition(own, hero_id, slot_id)
    return rules.INITIAL_TALENT_POINTS if current is None else current["talent_points"]


def make_transaction_for_plan(command: int, request: object, now: int, plan, settings: dict):
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, 1):
        return None
    if command != 14112:
        return make_transaction(command, normalized, now)
    try:
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        own, _balances, _sources, _rewards = plan._role_projection(
            now, settings, dict(balances), dict(sources),
            provider_commands={14009, 13009},
        )
        current_points = _current_points(own, normalized["hero_id"], normalized["slot_id"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return make_transaction(command, normalized, now, current_points=current_points)


class Projector:
    def __init__(self, values):
        self._provider = None

    def preview(self, transaction, own, values, *, shared=False):
        _trial, own_candidate, costs, refunds = _apply_preview(transaction, own, values)
        return copy(self), own_candidate, costs, refunds

    def preview_for_tasks(self, transaction, own, values, *, shared=True):
        _trial, own_candidate, costs, refunds = _apply_preview(
            transaction, own, values, skip_equipment_qualification=True,
        )
        return copy(self), own_candidate, costs, refunds

    def apply(self, transaction, own, values, balances, sources):
        if (type(own) is not dict or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        _trial, own_candidate, costs, _refunds = _apply_preview(transaction, own, values)
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in sorted(costs.items()):
            provider = rules.COST_SOURCES.get(item_id)
            if provider not in (15009, 17009) or type(values.get(provider)) is not dict:
                _fail("cost-source-invalid")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("inventory-value-invalid")
            source = next_sources.get(item_id)
            if ((item_id in next_balances and source != provider)
                    or (item_id not in next_balances and source not in (None, provider))):
                _fail("inventory-source-conflict")
            if current < amount:
                _fail("inventory-insufficient")
            next_balances[item_id] = current - amount
            next_sources[item_id] = provider
        own.clear()
        own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return []

    def render_into(self, values):
        if type(values) is not dict:
            _fail("render-invalid")
        return values
