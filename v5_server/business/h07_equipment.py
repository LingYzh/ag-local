"""Intent-backed wear, lock and ordinary-material equipment cultivation."""
from __future__ import annotations

from bisect import bisect_right
from copy import copy
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_equipment_rules as rules


PROVIDER_COMMAND = 13009
TRANSACTION_KINDS = frozenset({
    "equip_wear", "equip_unload_all", "equip_lock", "equip_exp", "equip_break",
    "equip_one_key", "equip_inherit",
})
RULES_SHA256 = rules.RULES_SHA256
EQUIP_UNLOAD_ALL_POLICY = {
    "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "command": 13018,
    "request_fields": ["hero_id"],
    "response_fields": ["result"],
    "seed_target": "owned hero with unlock == 1",
    "preview_preconditions": [
        "target hero is owned and unlocked",
        "target has at least one equipped slot",
        "target 14009 slot ids exactly match its 13009 hero_id rows",
        "each referenced 13009 row points back to the target hero",
    ],
    "commit_effects": [
        "clear each target 14009 equipment slot equip_id",
        "clear each corresponding 13009 equipment row hero_id",
    ],
    "costs": [],
    "refunds": [],
    "preserved_equipment_fields": "all fields other than hero_id",
    "source_sha256": {
        "HeroAction.lua": "39b1f8e4659478213aa6cbc6efcf4ab4b75d6892d139c41168a4e2d18cbcef8f",
        "HeroData.lua": "d18ac9a3f7856a31fb1cf9dfb3f0ace3ee5de7c3a030b4b2941b0e1dcee4a507",
        "HeroEquipPage.lua": "a147c6123c11a53635043e81181dfe55705d51d5cc48c8d0ba0234444ebe0bd6",
    },
}
EQUIP_UNLOAD_ALL_RULES_SHA256 = sha256(json.dumps(
    EQUIP_UNLOAD_ALL_POLICY, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
).encode("ascii")).hexdigest()
_UINT32_MAX = 0xFFFFFFFF

RPC_SPECS = {
    13012: ("equip_wear", "p13_pb.cs_13012", "p13_pb.sc_13013",
            {"equip_id", "hero_id", "pos"}, set()),
    13018: ("equip_unload_all", "p13_pb.cs_13018", "p13_pb.sc_13019",
            {"hero_id"}, set()),
    13016: ("equip_lock", "p13_pb.cs_13016", "p13_pb.sc_13017",
            {"equip_id", "is_lock"}, set()),
    13052: ("equip_inherit", "p13_pb.cs_13052", "p13_pb.sc_13053",
            {"new_equip_id", "inherit_equip_prefab_id"}, set()),
    13014: ("equip_exp", "p13_pb.cs_13014", "p13_pb.sc_13015",
            {"equip_id", "equip_list", "mat_list"}, {"equip_list", "mat_list"}),
    13022: ("equip_break", "p13_pb.cs_13022", "p13_pb.sc_13023",
            {"equip_id"}, set()),
    13058: ("equip_one_key", "p13_pb.cs_13058", "p13_pb.sc_13059",
            {"equip_id", "equip_list", "mat_list", "target_level", "break_times"},
            {"equip_list", "mat_list"}),
}


def _fail(code: str) -> None:
    raise ValueError(f"equipment-{code}")


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _normalize_materials(value: object) -> list[dict[str, int]]:
    if type(value) is not list or len(value) > len(rules.EXP_ITEMS):
        _fail("material-list-invalid")
    normalized: dict[int, int] = {}
    for row in value:
        if (type(row) is not dict or set(row) != {"id", "num"} or
                not _uint(row.get("id"), minimum=1) or
                row["id"] not in rules.EXP_ITEMS or
                not _uint(row.get("num")) or row["id"] in normalized):
            _fail("material-invalid")
        normalized[row["id"]] = row["num"]
    return [{"id": item_id, "num": normalized[item_id]} for item_id in sorted(normalized)]


def _normalize_equip_ids(value: object) -> list[int]:
    if type(value) is not list:
        _fail("equip-list-invalid")
    seen: set[int] = set()
    result: list[int] = []
    for equip_id in value:
        if not _uint(equip_id, minimum=1) or equip_id in seen:
            _fail("equip-id-invalid")
        seen.add(equip_id)
        result.append(equip_id)
    return sorted(result)


def _items_from_request(request: dict) -> list[dict[str, int]]:
    return [row.copy() for row in request.get("mat_list", []) if row["num"] > 0]


def _normalized_request(command: int, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    _kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if set(request) - fields:
        return None
    if not (set(fields) - repeated).issubset(request):
        return None
    normalized = dict(request)
    for field in repeated:
        normalized.setdefault(field, [])
    if command == 13012:
        if (not _uint(normalized["equip_id"]) or
                not _uint(normalized["hero_id"], minimum=1) or
                not _uint(normalized["pos"], minimum=1, maximum=6)):
            return None
    elif command == 13018:
        if not _uint(normalized["hero_id"], minimum=1):
            return None
    elif command == 13016:
        is_lock = normalized["is_lock"]
        if (not _uint(normalized["equip_id"], minimum=1) or
                not (type(is_lock) is bool or _uint(is_lock, maximum=1))):
            return None
        normalized["is_lock"] = bool(is_lock)
    elif command == 13052:
        if (not _uint(normalized["new_equip_id"], minimum=1) or
                not _uint(normalized["inherit_equip_prefab_id"], minimum=1)):
            return None
    elif command in (13014, 13058):
        if not _uint(normalized["equip_id"], minimum=1):
            return None
        try:
            normalized["equip_list"] = _normalize_equip_ids(normalized["equip_list"])
            normalized["mat_list"] = _normalize_materials(normalized["mat_list"])
        except ValueError:
            return None
        if (not any(row["num"] for row in normalized["mat_list"]) and
                not normalized["equip_list"]):
            return None
        if command == 13058 and (
                not _uint(normalized["target_level"], minimum=2, maximum=60) or
                not _uint(normalized["break_times"], maximum=5)):
            return None
    elif not _uint(normalized["equip_id"], minimum=1):
        return None
    return normalized


def validate_intent(transaction: object) -> None:
    if type(transaction) is not dict or set(transaction) != {
            "kind", "target_id", "items", "timestamp", "request"}:
        _fail("intent-invalid")
    kind, target_id, items, timestamp, request = (
        transaction["kind"], transaction["target_id"], transaction["items"],
        transaction["timestamp"], transaction["request"],
    )
    if (type(kind) is not str or kind not in TRANSACTION_KINDS or
            not _uint(target_id, minimum=1) or
            type(items) is not list or not _uint(timestamp, minimum=1) or
            type(request) is not dict):
        _fail("intent-invalid")
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    normalized = _normalized_request(command, request)
    if normalized is None or normalized != request:
        _fail("request-invalid")
    for item in items:
        if (type(item) is not dict or set(item) != {"id", "num"} or
                not _uint(item.get("id"), minimum=1) or
                not _uint(item.get("num"), minimum=1)):
            _fail("intent-items-invalid")
    if kind in ("equip_wear", "equip_unload_all"):
        expected_target, expected_items = request["hero_id"], []
    elif kind == "equip_inherit":
        expected_target, expected_items = request["new_equip_id"], []
    else:
        expected_target = request["equip_id"]
        expected_items = _items_from_request(request) if kind in ("equip_exp", "equip_one_key") else []
    if target_id != expected_target or items != expected_items:
        _fail("intent-request-mismatch")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    kind = RPC_SPECS[command][0]
    return {
        "kind": kind,
        "target_id": (normalized["hero_id"] if kind in ("equip_wear", "equip_unload_all") else
                      normalized["new_equip_id"] if kind == "equip_inherit" else normalized["equip_id"]),
        "items": _items_from_request(normalized) if kind in ("equip_exp", "equip_one_key") else [],
        "timestamp": now,
        "request": normalized,
    }


def _provider_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    if (type(provider) is not dict or type(provider.get("is_init")) is not int or
            provider.get("is_init") != 0 or
            type(provider.get("equip_list")) is not list):
        _fail("provider-invalid")
    rows = provider["equip_list"]
    by_id: dict[int, dict] = {}
    for row in rows:
        if type(row) is not dict:
            _fail("row-invalid")
        equip_id = row.get("equip_id")
        if not _uint(equip_id, minimum=1) or equip_id in by_id:
            _fail("row-invalid")
        # Unknown legacy prefabs remain intact; config lookup is operation-local.
        by_id[equip_id] = row
    return rows, by_id


def _hero_rows(own: object) -> dict[int, dict]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("own-invalid")
    result: dict[int, dict] = {}
    for row in own["hero_info_list"]:
        if type(row) is not dict:
            _fail("hero-row-invalid")
        base = row.get("hero_base_info")
        hero_id = base.get("id") if type(base) is dict else None
        if (not _uint(hero_id, minimum=1) or hero_id in result or
                not _uint(row.get("unlock"), maximum=1) or
                type(row.get("equip")) is not list):
            _fail("hero-row-invalid")
        result[hero_id] = row
    return result


def _equip_references(heroes: dict[int, dict]) -> dict[int, tuple[int, int]]:
    references: dict[int, tuple[int, int]] = {}
    for hero_id, hero in heroes.items():
        seen_positions = set()
        for slot in hero["equip"]:
            if (type(slot) is not dict or set(slot) != {"pos", "equip_id"} or
                    not _uint(slot.get("pos"), minimum=1, maximum=6) or
                    not _uint(slot.get("equip_id")) or slot["pos"] in seen_positions):
                _fail("hero-equip-invalid")
            seen_positions.add(slot["pos"])
            equip_id = slot["equip_id"]
            if equip_id:
                if equip_id in references:
                    _fail("hero-equip-duplicate")
                references[equip_id] = (hero_id, slot["pos"])
    return references


def _proposal_equip_references(own_14009: dict) -> set[int]:
    """Read saved gear plans from the repeated p14_pb.sc_14009.proposal_list."""
    proposals = own_14009.get("proposal_list", [])
    if type(proposals) is not list:
        _fail("proposal-list-invalid")
    references: set[int] = set()
    for proposal in proposals:
        if type(proposal) is not dict:
            _fail("proposal-row-invalid")
        equip_slots = proposal.get("equip", [])
        if type(equip_slots) is not list:
            _fail("proposal-row-invalid")
        for slot in equip_slots:
            if (type(slot) is not dict or set(slot) != {"pos", "equip_id"} or
                    not _uint(slot.get("pos"), minimum=1, maximum=6) or
                    not _uint(slot.get("equip_id"))):
                _fail("proposal-equip-invalid")
            if slot["equip_id"]:
                references.add(slot["equip_id"])
    return references


def _equip_config(row: dict) -> tuple[dict, int, int, int]:
    prefab_id = row.get("prefab_id")
    config = rules.PREFABS.get(prefab_id) if _uint(prefab_id, minimum=1) else None
    exp = row.get("exp", 0)
    break_level = row.get("now_break_level", 0)
    owner = row.get("hero_id", 0)
    if (config is None or not _uint(exp) or not _uint(break_level) or
            break_level >= len(config["max_level"]) or not _uint(owner)):
        _fail("config-or-state-invalid")
    thresholds = rules.EXP_THRESHOLDS.get(config["star"])
    cap = config["max_level"][break_level]
    if thresholds is None or not _uint(cap, minimum=1, maximum=len(thresholds)):
        _fail("level-config-invalid")
    level = min(bisect_right(thresholds, exp), cap)
    if exp > thresholds[cap - 1]:
        _fail("exp-over-cap")
    return config, level, cap, owner


def _break_cost(prefab: dict, break_level: int) -> dict[int, int]:
    if not 0 <= break_level < len(prefab["break_cost"]):
        _fail("break-maxed")
    cost_id = prefab["break_cost"][break_level]
    rows = rules.BREAK_COSTS.get(cost_id)
    if rows is None:
        _fail("break-cost-unconfigured")
    result: dict[int, int] = {}
    for item_id, amount in rows:
        if not _uint(item_id, minimum=1) or not _uint(amount, minimum=1):
            _fail("break-cost-invalid")
        result[item_id] = result.get(item_id, 0) + amount
    return result


def _request_materials(request: dict) -> dict[int, int]:
    return {row["id"]: row["num"] for row in request["mat_list"] if row["num"] > 0}


def _experience_from_materials(materials: dict[int, int]) -> int:
    total = 0
    for item_id, count in materials.items():
        total += rules.EXP_ITEMS[item_id] * count
        if total > _UINT32_MAX:
            _fail("exp-overflow-invalid")
    return total


def _validate_experience_donors(
    by_id: dict[int, dict], equip_ids: list[int],
    target_id: int, own_14009: dict,
) -> int:
    if not equip_ids:
        return 0
    heroes = _hero_rows(own_14009)
    hero_references = _equip_references(heroes)
    proposal_references = _proposal_equip_references(own_14009)
    total = 0
    for equip_id in equip_ids:
        if equip_id == target_id:
            _fail("exp-donor-is-target")
        donor = by_id.get(equip_id)
        if donor is None:
            _fail("exp-donor-unowned")
        locked = donor.get("is_lock", False)
        if not (type(locked) is bool or _uint(locked, maximum=1)):
            _fail("exp-donor-lock-invalid")
        if locked:
            _fail("exp-donor-locked")
        config, _level, _cap, owner = _equip_config(donor)
        if (owner != 0 or equip_id in hero_references or
                equip_id in proposal_references):
            _fail("exp-donor-referenced")
        if config["star"] >= rules.DONOR_STAR_MAX_EXCLUSIVE:
            _fail("exp-donor-star-restricted")
        base_exp = rules.BASE_EXP_BY_STAR.get(config["star"])
        if base_exp is None:
            _fail("exp-donor-star-unconfigured")
        total += donor.get("exp", 0) + base_exp + rules.DONOR_BREAK_EXP
        if total > _UINT32_MAX:
            _fail("exp-overflow-invalid")
    return total


def _experience_refund_remainder(overflow: int, refunds: dict[int, int]) -> int:
    refunded = sum(rules.EXP_ITEMS[item_id] * count
                   for item_id, count in refunds.items())
    remainder = overflow - refunded
    if not _uint(remainder):
        _fail("exp-refund-invalid")
    return remainder


def _experience_refund(overflow: int) -> dict[int, int]:
    if not _uint(overflow):
        _fail("exp-refund-invalid")
    remaining = overflow
    refunds: dict[int, int] = {}
    for item_id in sorted(rules.EXP_ITEMS,
                          key=lambda configured_id: rules.EXP_ITEMS[configured_id],
                          reverse=True):
        count, remaining = divmod(remaining, rules.EXP_ITEMS[item_id])
        if count:
            refunds[item_id] = count
    return refunds


def _add_refund(refunds: dict[int, int], item_id: int, amount: int) -> None:
    if not _uint(item_id, minimum=1) or not _uint(amount, minimum=1):
        _fail("refund-invalid")
    total = refunds.get(item_id, 0) + amount
    if total > _UINT32_MAX:
        _fail("refund-overflow")
    refunds[item_id] = total


def _donor_break_cost_refunds(
    by_id: dict[int, dict], equip_ids: list[int], command: int,
) -> dict[int, int]:
    """Return static GetBreakCostReturn rows for ordinary 13014 donors only."""
    if not rules.DONOR_BREAK_COST_RETURN_BY_COMMAND.get(command, False):
        return {}
    refunds: dict[int, int] = {}
    for equip_id in equip_ids:
        donor = by_id.get(equip_id)
        if donor is None:
            _fail("exp-donor-unowned")
        config, _level, _cap, _owner = _equip_config(donor)
        break_level = donor.get("now_break_level", 0)
        cost_ids = rules.BREAK_COST_RETURN_COST_IDS_BY_STAR.get(config["star"])
        if type(cost_ids) is not tuple:
            _fail("exp-donor-break-return-unconfigured")
        if break_level > len(cost_ids) or break_level > len(config["break_cost"]):
            _fail("exp-donor-break-return-unconfigured")
        for stage in range(break_level):
            cost_id = cost_ids[stage]
            if config["break_cost"][stage] != cost_id:
                _fail("exp-donor-break-return-mismatch")
            item_rows = rules.BREAK_COSTS.get(cost_id)
            if item_rows is None:
                _fail("exp-donor-break-return-unconfigured")
            for item_id, amount in item_rows:
                _add_refund(refunds, item_id, amount)
    return refunds


def _add_cost(costs: dict[int, int], item_id: int, amount: int) -> None:
    if not _uint(item_id, minimum=1) or not _uint(amount, minimum=1):
        _fail("cost-invalid")
    total = costs.get(item_id, 0) + amount
    if total > _UINT32_MAX:
        _fail("cost-overflow")
    costs[item_id] = total


def _one_key_break_costs(
    prefab: dict, current_break: int, break_times: int, values: dict,
) -> dict[int, int]:
    costs: dict[int, int] = {}
    user = values.get(12009)
    user_level = user.get("user_level") if type(user) is dict else None
    for break_level in range(current_break, current_break + break_times):
        required_level = (rules.BREAK_USER_LEVELS[break_level]
                          if break_level < len(rules.BREAK_USER_LEVELS) else None)
        if (not _uint(user_level, minimum=1) or required_level is None or
                user_level < required_level):
            _fail("one-key-break-user-level-gate")
        for item_id, amount in _break_cost(prefab, break_level).items():
            _add_cost(costs, item_id, amount)
    return costs


def allowed_targets(values: object) -> dict[str, set[int]]:
    """Return state-derived targets; absent/partial old fixtures disable the provider."""
    if (type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict or
            type(values.get(14009)) is not dict):
        return {}
    result = {kind: set() for kind in TRANSACTION_KINDS}
    try:
        _rows, by_id = _provider_rows(values[PROVIDER_COMMAND])
        heroes = _hero_rows(values[14009])
    except ValueError:
        return result
    for equip_id, row in by_id.items():
        result["equip_lock"].add(equip_id)
        result["equip_exp"].add(equip_id)
        result["equip_break"].add(equip_id)
        result["equip_one_key"].add(equip_id)
        result["equip_inherit"].add(equip_id)
    result["equip_wear"].update(hero_id for hero_id, hero in heroes.items()
                                if hero.get("unlock") == 1)
    result["equip_unload_all"].update(
        hero_id for hero_id, hero in heroes.items() if hero.get("unlock") == 1
    )
    return result


class Projector:
    """Replay bounded intents against cloned 13009 and 14009 state."""

    def __init__(self, values: object, *, shared: bool = False):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        # Private replay callers may borrow this read-only source. preview()
        # always owns the provider rows before changing any scalar fields.
        self._provider = provider if shared else deepcopy(provider)
        self._consumed_equip_ids: tuple[int, ...] = ()
        self._discarded_exp: int = 0
        self._response: dict = {"result": 0}

    @property
    def consumed_equip_ids(self) -> tuple[int, ...]:
        """Donor IDs removed by the last successful preview or apply."""
        return self._consumed_equip_ids

    @property
    def discarded_exp(self) -> int:
        """Overflow remainder below the smallest refundable XP item."""
        return self._discarded_exp

    def _candidate_provider(self, values: object, *, shared: bool = False) -> dict:
        provider = self._provider
        if provider is None:
            provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        if type(provider) is not dict:
            _fail("provider-missing")
        rows, _by_id = _provider_rows(provider)
        if shared:
            # Replay mutates only scalar fields on each equipment row. Keep
            # nested fields read-only and owned by the source snapshot.
            candidate = dict(provider)
            candidate["equip_list"] = [dict(row) for row in rows]
        else:
            candidate = deepcopy(provider)
            _provider_rows(candidate)
        return candidate

    def preview(
        self, transaction: object, own: object, values: object,
        *, shared: bool = False,
    ) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        trial = copy(self)
        trial._consumed_equip_ids = ()
        trial._discarded_exp = 0
        # preview() is reused by the RPC response builder; never let a prior
        # non-empty refund list leak into this operation's acknowledgement.
        trial._response = {"result": 0}
        provider = trial._candidate_provider(values, shared=shared)
        rows, by_id = _provider_rows(provider)
        kind, request = transaction["kind"], transaction["request"]
        own_candidate = deepcopy(own) if not shared else own
        if shared and kind in ("equip_wear", "equip_unload_all"):
            # Wear and unload-all change only hero equipment slots. Archives,
            # trust, skills, and other nested role data stay read-only in this replay.
            # Validate before copying so malformed candidates retain the same
            # domain error and cannot partially mutate the source.
            heroes = _hero_rows(own)
            _equip_references(heroes)
            own_candidate = dict(own)
            own_candidate["hero_info_list"] = [
                dict(hero, equip=[dict(slot) for slot in hero["equip"]])
                for hero in own["hero_info_list"]
            ]
        costs: dict[int, int] = {}
        refunds: dict[int, int] = {}

        if kind == "equip_wear":
            heroes = _hero_rows(own_candidate)
            references = _equip_references(heroes)
            hero_id, equip_id, pos = request["hero_id"], request["equip_id"], request["pos"]
            target_hero = heroes.get(hero_id)
            if target_hero is None or target_hero.get("unlock") != 1:
                _fail("wear-target-unowned")
            target_slot = next((slot for slot in target_hero["equip"] if slot["pos"] == pos), None)
            if target_slot is None and equip_id != 0:
                target_slot = {"pos": pos, "equip_id": 0}
                target_hero["equip"].append(target_slot)
                target_hero["equip"].sort(key=lambda slot: slot["pos"])

            if equip_id == 0:
                displaced_id = target_slot["equip_id"] if target_slot is not None else 0
                if target_slot is not None and displaced_id:
                    displaced = by_id.get(displaced_id)
                    if displaced is None:
                        _fail("wear-unload-missing")
                    displaced_config, _lv, _cap, displaced_owner = _equip_config(displaced)
                    if (displaced_owner != hero_id or displaced_config["pos"] != pos or
                            references.get(displaced_id) != (hero_id, pos)):
                        _fail("wear-unload-inconsistent")
                    displaced["hero_id"] = 0
                    target_slot["equip_id"] = 0
            else:
                equip = by_id.get(equip_id)
                if equip is None:
                    _fail("wear-equip-unowned")
                config, _level, _cap, old_owner = _equip_config(equip)
                if config["pos"] != pos:
                    _fail("wear-position-invalid")
                old_reference = references.get(equip_id)
                if (old_owner == 0 and old_reference is not None) or (
                        old_owner != 0 and old_reference != (old_owner, config["pos"])):
                    _fail("wear-owner-inconsistent")
                if old_owner and (old_owner not in heroes or heroes[old_owner].get("unlock") != 1):
                    _fail("wear-owner-invalid")

                if old_owner == hero_id and target_slot["equip_id"] == equip_id:
                    # The currently equipped item is a valid idempotent request.
                    pass
                else:
                    displaced_id = target_slot["equip_id"]
                    displaced = None
                    if displaced_id and displaced_id != equip_id:
                        displaced = by_id.get(displaced_id)
                        if displaced is None:
                            _fail("wear-displaced-missing")
                        displaced_config, _lv, _cap, displaced_owner = _equip_config(displaced)
                        if (displaced_owner != hero_id or displaced_config["pos"] != pos or
                                references.get(displaced_id) != (hero_id, pos)):
                            _fail("wear-displaced-inconsistent")

                    if old_reference is not None:
                        old_hero = heroes[old_reference[0]]
                        old_slot = next(slot for slot in old_hero["equip"]
                                        if slot["pos"] == old_reference[1])
                        if old_owner == hero_id:
                            _fail("wear-same-hero-slot-inconsistent")
                        if displaced is not None:
                            # HeroData.EquipSwap puts the displaced target-slot
                            # item into the moved item's former slot.
                            displaced["hero_id"] = old_owner
                            old_slot["equip_id"] = displaced_id
                        else:
                            old_slot["equip_id"] = 0
                    elif displaced is not None:
                        # A bag item replaces the target and returns the old
                        # slot occupant to the bag.
                        displaced["hero_id"] = 0

                    target_slot["equip_id"] = equip_id
                    equip["hero_id"] = hero_id

        elif kind == "equip_unload_all":
            heroes = _hero_rows(own_candidate)
            references = _equip_references(heroes)
            hero_id = request["hero_id"]
            target_hero = heroes.get(hero_id)
            if target_hero is None or target_hero.get("unlock") != 1:
                _fail("unload-all-target-unowned")
            equipped_ids = {
                slot["equip_id"] for slot in target_hero["equip"] if slot["equip_id"]
            }
            owned_ids = set()
            for equip_id, row in by_id.items():
                owner = row.get("hero_id", 0)
                if not _uint(owner):
                    _fail("unload-all-owner-invalid")
                if owner == hero_id:
                    owned_ids.add(equip_id)
            if not equipped_ids or owned_ids != equipped_ids:
                _fail("unload-all-owner-inconsistent")
            for slot in target_hero["equip"]:
                equip_id = slot["equip_id"]
                if not equip_id:
                    continue
                equip = by_id.get(equip_id)
                if (equip is None or equip.get("hero_id", 0) != hero_id or
                        references.get(equip_id, (None, None))[0] != hero_id):
                    _fail("unload-all-equip-inconsistent")
                equip["hero_id"] = 0
                slot["equip_id"] = 0

        elif kind == "equip_lock":
            row = by_id.get(request["equip_id"])
            if row is None:
                _fail("lock-equip-unowned")
            row["is_lock"] = request["is_lock"]

        elif kind == "equip_exp":
            row = by_id.get(request["equip_id"])
            if row is None:
                _fail("exp-equip-unowned")
            config, level, cap, _owner = _equip_config(row)
            materials = _request_materials(request)
            material_exp = _experience_from_materials(materials)
            donor_exp = _validate_experience_donors(
                by_id, request["equip_list"], request["equip_id"], own_candidate,
            )
            exp_gain = material_exp + donor_exp
            if exp_gain > _UINT32_MAX:
                _fail("exp-overflow-invalid")
            if exp_gain <= 0:
                _fail("exp-material-empty")
            if level >= cap:
                _fail("exp-level-maxed")
            current_exp = row.get("exp", 0)
            cap_exp = rules.EXP_THRESHOLDS[config["star"]][cap - 1]
            accepted_exp = min(exp_gain, cap_exp - current_exp)
            if accepted_exp <= 0:
                _fail("exp-level-maxed")
            row["exp"] = current_exp + accepted_exp
            overflow = exp_gain - accepted_exp
            experience_refunds = _experience_refund(overflow)
            trial._discarded_exp = _experience_refund_remainder(
                overflow, experience_refunds,
            )
            for item_id, amount in experience_refunds.items():
                _add_refund(refunds, item_id, amount)
            for item_id, amount in _donor_break_cost_refunds(
                    by_id, request["equip_list"], 13014).items():
                _add_refund(refunds, item_id, amount)
            costs.update(materials)
            _add_cost(costs, 2, accepted_exp * rules.STRENGTH_GOLD_UNIT)
            if request["equip_list"]:
                consumed = set(request["equip_list"])
                provider["equip_list"] = [candidate for candidate in rows
                                           if candidate["equip_id"] not in consumed]
                trial._consumed_equip_ids = tuple(request["equip_list"])

        elif kind == "equip_inherit":
            row = by_id.get(request["new_equip_id"])
            if row is None:
                _fail("inherit-equip-unowned")
            config, _level, _cap, _owner = _equip_config(row)
            race = row.get("race", 0)
            # EquipCultureView enables inheritance only for a specific hero
            # binding. Locked and worn equipment is explicitly supported.
            if (config["star"] < 5 or not _uint(race, minimum=1) or
                    race in rules.RACE_EFFECT_ALL):
                _fail("inherit-source-unsupported")
            target_id = request["inherit_equip_prefab_id"]
            target = rules.INHERIT_TARGETS.get(target_id)
            if (target is None or target["pos"] != config["pos"] or
                    target["star"] != config["star"] or
                    target["suit"] == rules.PREFAB_SUITS[row["prefab_id"]] or
                    target_id == row["prefab_id"]):
                _fail("inherit-target-unsupported")
            costs = dict(rules.INHERIT_COSTS[target["cost_type"]])
            # The client previews a clone changing just prefab_id, and both
            # official successes retain every other nested and scalar field.
            row["prefab_id"] = target_id

        elif kind == "equip_break":
            row = by_id.get(request["equip_id"])
            if row is None:
                _fail("break-equip-unowned")
            config, level, cap, _owner = _equip_config(row)
            break_level = row.get("now_break_level", 0)
            if level != cap:
                _fail("break-level-not-max")
            user = values.get(12009)
            user_level = user.get("user_level") if type(user) is dict else None
            required_level = (rules.BREAK_USER_LEVELS[break_level]
                              if break_level < len(rules.BREAK_USER_LEVELS) else None)
            if (not _uint(user_level, minimum=1) or required_level is None or
                    user_level < required_level):
                _fail("break-user-level-gate")
            costs = _break_cost(config, break_level)
            row["now_break_level"] = break_level + 1

        else:
            row = by_id.get(request["equip_id"])
            if row is None:
                _fail("one-key-equip-unowned")
            config, level, cap, _owner = _equip_config(row)
            target_level = request["target_level"]
            if target_level <= level:
                _fail("one-key-target-unsupported")
            target_exp = rules.EXP_THRESHOLDS[config["star"]][target_level - 1]
            current_exp = row.get("exp", 0)
            exp_gain = target_exp - current_exp
            materials = _request_materials(request)
            material_exp = _experience_from_materials(materials)
            donor_exp = _validate_experience_donors(
                by_id, request["equip_list"], request["equip_id"], own_candidate,
            )
            selected_exp = material_exp + donor_exp
            if selected_exp > _UINT32_MAX:
                _fail("exp-overflow-invalid")
            if selected_exp < exp_gain:
                _fail("one-key-material-underfilled")

            target_break = next(
                (index for index, max_level in enumerate(config["max_level"])
                 if max_level >= target_level), None,
            )
            if target_break is None:
                _fail("one-key-target-unsupported")
            if target_level > 40:
                race = row.get("race")
                if (not _uint(race) or
                        (race != 0 and race not in rules.RACE_EFFECT_ALL)):
                    _fail("one-key-race-unsupported")
            current_break = row.get("now_break_level", 0)
            required_breaks = max(0, target_break - current_break)
            if request["break_times"] != required_breaks:
                _fail("one-key-break-times-mismatch")
            if target_level > config["max_level"][current_break] and not required_breaks:
                _fail("one-key-target-unsupported")
            if exp_gain <= 0 or selected_exp <= 0:
                _fail("one-key-material-empty")
            costs = _one_key_break_costs(config, current_break, required_breaks, values)
            accepted_exp = exp_gain
            overflow = selected_exp - accepted_exp
            row["exp"] = current_exp + accepted_exp
            row["now_break_level"] = current_break + required_breaks
            experience_refunds = _experience_refund(overflow)
            trial._discarded_exp = _experience_refund_remainder(
                overflow, experience_refunds,
            )
            for item_id, amount in experience_refunds.items():
                _add_refund(refunds, item_id, amount)
            for item_id, amount in _donor_break_cost_refunds(
                    by_id, request["equip_list"], 13058).items():
                _add_refund(refunds, item_id, amount)
            costs.update(materials)
            _add_cost(costs, 2, accepted_exp * rules.STRENGTH_GOLD_UNIT)
            if request["equip_list"]:
                consumed = set(request["equip_list"])
                provider["equip_list"] = [candidate for candidate in rows
                                           if candidate["equip_id"] not in consumed]
                trial._consumed_equip_ids = tuple(request["equip_list"])

        trial._provider = provider
        if kind in ("equip_exp", "equip_one_key"):
            # The role transaction projection applies these deltas exactly
            # once. This list mirrors that committed refund for the native ACK
            # (13015 / 13059); it is not an additional inventory mutation.
            trial._response["mat_list"] = [
                {"id": item_id, "num": amount}
                for item_id, amount in sorted(refunds.items())
            ]
        return trial, own_candidate, costs, refunds

    @staticmethod
    def _apply_deltas(
        costs: dict[int, int], refunds: dict[int, int], values: dict,
        balances: dict, sources: dict,
    ) -> tuple[dict[int, int], dict[int, int]]:
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in sorted(costs.items()):
            provider = rules.ITEM_SOURCES.get(item_id)
            if (provider is None or not _uint(amount, minimum=1) or
                    type(values.get(provider)) is not dict):
                _fail("cost-source-invalid")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("inventory-value-invalid")
            source = next_sources.get(item_id)
            if item_id in next_balances and source != provider:
                _fail("inventory-source-conflict")
            if item_id not in next_balances and source is not None and source != provider:
                _fail("inventory-source-conflict")
            if current < amount:
                _fail("inventory-insufficient")
            next_balances[item_id] = current - amount
            next_sources[item_id] = provider
        for item_id, amount in sorted(refunds.items()):
            provider = rules.ITEM_SOURCES.get(item_id)
            if (provider is None or not _uint(amount, minimum=1) or
                    type(values.get(provider)) is not dict):
                _fail("refund-source-invalid")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("inventory-value-invalid")
            source = next_sources.get(item_id)
            if item_id in next_balances and source != provider:
                _fail("inventory-source-conflict")
            if item_id not in next_balances and source is not None and source != provider:
                _fail("inventory-source-conflict")
            if current + amount > _UINT32_MAX:
                _fail("refund-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = provider
        return next_balances, next_sources

    def apply(
        self, transaction: object, own: dict, values: dict,
        balances: dict, sources: dict,
    ) -> list[dict]:
        """Commit provider, own-account and wallet candidates atomically."""
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        next_balances, next_sources = self._apply_deltas(
            costs, refunds, values, balances, sources,
        )
        self._provider = trial._provider
        self._consumed_equip_ids = trial._consumed_equip_ids
        self._discarded_exp = trial._discarded_exp
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return [{"id": item_id, "num": amount}
                for item_id, amount in sorted(refunds.items())]

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
