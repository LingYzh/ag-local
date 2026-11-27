"""Intent-backed projection for equipment enchant and race operations."""
from __future__ import annotations

from bisect import bisect_right
from copy import copy, deepcopy
import hashlib
import secrets

from v5_server.business import h07_equipment_enchant_rules as rules
from v5_server.business import h07_equipment_rules as equipment_rules


PROVIDER_COMMAND = 13009
TRANSACTION_KINDS = frozenset({
    "equip_enchant_roll",
    "equip_enchant_confirm",
    "equip_enchant_discard",
    "race_roll",
    "race_confirm",
    "hero_race_roll",
    "equip_directional",
})
RULES_SHA256 = rules.RULES_SHA256
_UINT32_MAX = 0xFFFFFFFF
_MAX_PREVIEWS = 5

RPC_SPECS = {
    13028: (
        "equip_enchant_roll", "p13_pb.cs_13028", "p13_pb.sc_13029",
        {"equip_id", "enchant_slot_id", "pool_id", "lock_type"}, set(),
    ),
    13030: (
        "equip_enchant_confirm", "p13_pb.cs_13030", "p13_pb.sc_13031",
        {"equip_id", "enchant_slot_id", "confirm", "preview_index"}, set(),
    ),
    13032: (
        "race_roll", "p13_pb.cs_13032", "p13_pb.sc_13033",
        {"equip_id"}, set(),
    ),
    13034: (
        "race_confirm", "p13_pb.cs_13034", "p13_pb.sc_13035",
        {"equip_id", "confirm"}, set(),
    ),
    13044: (
        "equip_enchant_discard", "p13_pb.cs_13044", "p13_pb.sc_13045",
        {"equip_id", "enchant_slot_id"}, set(),
    ),
    13046: (
        "hero_race_roll", "p13_pb.cs_13046", "p13_pb.sc_13047",
        {"equip_id", "hero_id"}, set(),
    ),
    13060: (
        "equip_directional", "p13_pb.cs_13060", "p13_pb.sc_13061",
        {"equip_id", "enchant_slot_id", "seq", "id"}, set(),
    ),
}


def _fail(code: str) -> None:
    raise ValueError(f"equipment-enchant-{code}")


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _normalized_request(command: int, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    _kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if set(request) != fields or repeated:
        return None
    normalized = dict(request)
    if command == 13028:
        if (
            not _uint(normalized["equip_id"], minimum=1)
            or not _uint(normalized["enchant_slot_id"], minimum=1, maximum=6)
            or not _uint(normalized["pool_id"], minimum=1)
            or normalized["pool_id"] not in rules.POOL_ROWS
            or not _uint(normalized["lock_type"], maximum=2)
        ):
            return None
    elif command == 13030:
        if (
            not _uint(normalized["equip_id"], minimum=1)
            or not _uint(normalized["enchant_slot_id"], minimum=1, maximum=6)
            or type(normalized["confirm"]) is not bool
            or not _uint(normalized["preview_index"], minimum=1, maximum=_MAX_PREVIEWS)
        ):
            return None
    elif command in (13032,):
        if not _uint(normalized["equip_id"], minimum=1):
            return None
    elif command == 13034:
        if (
            not _uint(normalized["equip_id"], minimum=1)
            or type(normalized["confirm"]) is not bool
        ):
            return None
    elif command == 13044:
        if (
            not _uint(normalized["equip_id"], minimum=1)
            or not _uint(normalized["enchant_slot_id"], minimum=1, maximum=6)
        ):
            return None
    elif command == 13046:
        if (
            not _uint(normalized["equip_id"], minimum=1)
            or not _uint(normalized["hero_id"], minimum=1)
        ):
            return None
    elif command == 13060:
        if (
            not _uint(normalized["equip_id"], minimum=1)
            or not _uint(normalized["enchant_slot_id"], minimum=1, maximum=6)
            or not _uint(normalized["seq"], minimum=1, maximum=2)
            or not _uint(normalized["id"], minimum=1)
            or type(normalized["id"]) is not int
            or normalized["id"] not in rules.SKILL_LVMAX
        ):
            return None
    return normalized


def validate_intent(transaction: object) -> None:
    if type(transaction) is not dict or set(transaction) != {
        "kind", "target_id", "items", "timestamp", "request", "rng_seed",
    }:
        _fail("intent-invalid")
    kind = transaction["kind"]
    target_id = transaction["target_id"]
    items = transaction["items"]
    timestamp = transaction["timestamp"]
    request = transaction["request"]
    seed = transaction["rng_seed"]
    if (
        type(kind) is not str
        or kind not in TRANSACTION_KINDS
        or not _uint(target_id, minimum=1)
        or items != []
        or type(items) is not list
        or not _uint(timestamp, minimum=1)
        or type(request) is not dict
        or type(seed) is not str
        or len(seed) != 32
        or seed != seed.lower()
        or any(char not in "0123456789abcdef" for char in seed)
    ):
        _fail("intent-invalid")
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    normalized = _normalized_request(command, request)
    if normalized is None or normalized != request:
        _fail("request-invalid")
    if target_id != request["equip_id"]:
        _fail("target-mismatch")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    return {
        "kind": RPC_SPECS[command][0],
        "target_id": normalized["equip_id"],
        "items": [],
        "timestamp": now,
        "request": normalized,
        "rng_seed": secrets.token_hex(16),
    }


def _provider_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    if (
        type(provider) is not dict
        or provider.get("is_init") != 0
        or type(provider.get("is_init")) is not int
        or type(provider.get("equip_list")) is not list
    ):
        _fail("provider-invalid")
    rows = provider["equip_list"]
    by_id = {}
    for row in rows:
        if type(row) is not dict:
            _fail("equipment-row-invalid")
        equip_id = row.get("equip_id")
        if not _uint(equip_id, minimum=1) or equip_id in by_id:
            _fail("equipment-row-invalid")
        by_id[equip_id] = row
    return rows, by_id


def _owned_hero(own: object, hero_id: int) -> dict:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("hero-list-invalid")
    for hero in own["hero_info_list"]:
        if type(hero) is not dict:
            continue
        base = hero.get("hero_base_info")
        current_id = base.get("id") if type(base) is dict else None
        if (
            current_id == hero_id
            and type(hero.get("unlock")) is int
            and hero["unlock"] == 1
        ):
            return hero
    _fail("hero-not-owned")


def _gear_level(row: dict) -> int:
    prefab_id = row.get("prefab_id")
    config = equipment_rules.PREFABS.get(prefab_id) if _uint(prefab_id, minimum=1) else None
    exp = row.get("exp", 0)
    break_level = row.get("now_break_level", 0)
    if (
        config is None
        or not _uint(exp)
        or not _uint(break_level)
        or break_level >= len(config["max_level"])
    ):
        _fail("equipment-config-or-state-invalid")
    thresholds = equipment_rules.EXP_THRESHOLDS.get(config["star"])
    level_cap = config["max_level"][break_level]
    if thresholds is None or not _uint(level_cap, minimum=1, maximum=len(thresholds)):
        _fail("equipment-level-config-invalid")
    if exp > thresholds[level_cap - 1]:
        _fail("equipment-exp-over-cap")
    return min(bisect_right(thresholds, exp), level_cap)


def _race_state(row: dict) -> tuple[dict, int]:
    prefab_id = row.get("prefab_id")
    config = equipment_rules.PREFABS.get(prefab_id) if _uint(prefab_id, minimum=1) else None
    if config is None or not _uint(config.get("star"), minimum=1):
        _fail("race-equipment-config-invalid")
    race = row.get("race", config.get("race", 0))
    if not _uint(race):
        _fail("race-state-invalid")
    return config, race


def _race_reset_gate(row: dict) -> int:
    config, race = _race_state(row)
    # Static culture-page trace gates reset availability by prefab starlevel and race.
    # Hero rebuild stores a hero id in race, so that is also a valid current state.
    if (
        config["star"] < 5
        and race not in rules.RACE_IDS
        and race not in rules.HERO_RACES
    ):
        _fail("race-reset-unavailable")
    return race


def _slot_entry(row: dict, slot_id: int, *, require_open: bool = True) -> dict:
    prefab_id = row.get("prefab_id")
    config = (
        rules.SLOT_CONFIG_BY_PREFAB.get(prefab_id)
        if _uint(prefab_id, minimum=1)
        else None
    )
    if config is None or slot_id > config["slot_num"]:
        _fail("slot-unavailable")
    if require_open and _gear_level(row) < config["slot_open_level"][slot_id]:
        _fail("slot-level-locked")
    slot_rows = row.get("enchant_slot_list")
    if slot_rows is None:
        slot_rows = []
        row["enchant_slot_list"] = slot_rows
    if type(slot_rows) is not list:
        _fail("slot-list-invalid")
    slot = None
    seen = set()
    for candidate in slot_rows:
        if type(candidate) is not dict:
            _fail("slot-row-invalid")
        candidate_id = candidate.get("id")
        if not _uint(candidate_id, minimum=1) or candidate_id in seen:
            _fail("slot-row-invalid")
        seen.add(candidate_id)
        if candidate_id == slot_id:
            slot = candidate
    if slot is None:
        slot = {"id": slot_id}
        slot_rows.append(slot)
    effect_list = slot.setdefault("effect_list", [])
    preview_list = slot.setdefault("preview_list", [])
    if type(effect_list) is not list or type(preview_list) is not list:
        _fail("slot-effects-invalid")
    return slot


def _add_cost(costs: dict[int, int], item_id: int, amount: int) -> None:
    if not _uint(item_id, minimum=1) or not _uint(amount, minimum=1):
        _fail("cost-invalid")
    total = costs.get(item_id, 0) + amount
    if total > _UINT32_MAX:
        _fail("cost-overflow")
    costs[item_id] = total


def _append_cost(costs: dict[int, int], extra: dict[int, int]) -> None:
    if type(extra) is not dict:
        _fail("cost-config-invalid")
    for item_id, amount in extra.items():
        _add_cost(costs, item_id, amount)


def _seed_bytes(transaction: dict) -> bytes:
    try:
        value = bytes.fromhex(transaction["rng_seed"])
    except (TypeError, ValueError):
        _fail("seed-invalid")
    if len(value) != 16:
        _fail("seed-invalid")
    return value


def _random_below(seed: bytes, upper_bound: int, domain: bytes) -> int:
    if type(upper_bound) is not int or upper_bound <= 0:
        _fail("rng-range-invalid")
    modulus = 1 << 256
    limit = modulus - (modulus % upper_bound)
    counter = 0
    while True:
        digest = hashlib.sha256(
            seed + b"\x00equipment-enchant\x00" + domain + counter.to_bytes(8, "big")
        ).digest()
        value = int.from_bytes(digest, "big")
        if value < limit:
            return value % upper_bound
        counter += 1


def _weighted_pool_row(pool_id: int, lock_type: int, active_effects: list, seed: bytes) -> list[dict]:
    rows = rules.POOL_ROWS[pool_id]
    position = lock_type - 1
    locked_effect = None
    if lock_type:
        if position >= len(active_effects):
            _fail("locked-effect-missing")
        active = active_effects[position]
        if (
            type(active) is not dict
            or not _uint(active.get("id"), minimum=1)
            or not _uint(active.get("level"), minimum=1)
        ):
            _fail("locked-effect-invalid")
        locked_effect = {"id": active["id"], "level": active["level"]}

    candidates = []
    total = 0
    for configured in rows:
        effects = configured["effects"]
        if lock_type and (
            len(effects) <= position or effects[position][0] != locked_effect["id"]
        ):
            continue
        weight = configured["weight"]
        candidates.append((total, total + weight, effects))
        total += weight
    if not candidates or total <= 0:
        _fail("locked-effect-not-in-pool")
    target = _random_below(seed, total, f"pool:{pool_id}:lock:{lock_type}".encode("ascii"))
    chosen = next(effects for start, end, effects in candidates if start <= target < end)
    result = [{"id": skill_id, "level": level} for skill_id, level in chosen]
    if lock_type:
        result[position] = locked_effect
    return result


def _race_candidate(seed: bytes) -> int:
    index = _random_below(seed, len(rules.RACE_IDS), b"race")
    return rules.RACE_IDS[index]


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
        return {}
    result = {kind: set() for kind in TRANSACTION_KINDS}
    try:
        _rows, by_id = _provider_rows(values[PROVIDER_COMMAND])
    except ValueError:
        return result
    for equip_id in by_id:
        for kind in TRANSACTION_KINDS:
            result[kind].add(equip_id)
    return result


class Projector:
    """Replay stored enchant intents over cloned equipment and account state."""

    def __init__(self, values: object):
        self._provider = (
            deepcopy(values.get(PROVIDER_COMMAND))
            if type(values) is dict
            else None
        )
        self._response = {"result": 0}

    def _candidate_provider(
        self, values: object, *, target_id: int, shared: bool,
    ) -> dict:
        provider = self._provider
        if provider is None:
            provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        if type(provider) is not dict:
            _fail("provider-missing")
        rows, by_id = _provider_rows(provider)
        if not shared:
            return deepcopy(provider)
        target = by_id.get(target_id)
        if target is None:
            _fail("equipment-not-owned")
        candidate = dict(provider)
        candidate_rows = list(rows)
        target_index = next(
            index for index, row in enumerate(rows) if row is target
        )
        candidate_rows[target_index] = deepcopy(target)
        candidate["equip_list"] = candidate_rows
        return candidate

    def preview(
        self, transaction: object, own: object, values: object, *,
        shared: bool = False,
    ) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict or type(shared) is not bool:
            _fail("projection-invalid")
        trial = copy(self)
        # Never mutate the base projector or carry an ACK candidate from a prior replay.
        trial._response = {"result": 0}
        provider = trial._candidate_provider(
            values, target_id=transaction["target_id"], shared=shared,
        )
        _rows, by_id = _provider_rows(provider)
        row = by_id.get(transaction["target_id"])
        if row is None:
            _fail("equipment-not-owned")
        own_candidate = own if shared else deepcopy(own)
        request = transaction["request"]
        command = next(
            cmd for cmd, spec in RPC_SPECS.items() if spec[0] == transaction["kind"]
        )
        costs: dict[int, int] = {}
        refunds: dict[int, int] = {}

        if command == 13028:
            slot_id = request["enchant_slot_id"]
            slot = _slot_entry(row, slot_id)
            if len(slot["preview_list"]) >= _MAX_PREVIEWS:
                _fail("preview-limit")
            if request["lock_type"] and request["pool_id"] != 3:
                _fail("locked-pool-invalid")
            seed = _seed_bytes(transaction)
            effects = _weighted_pool_row(
                request["pool_id"],
                request["lock_type"],
                slot["effect_list"],
                seed,
            )
            slot["preview_list"].append({"effect_list": deepcopy(effects)})
            if request["lock_type"]:
                _append_cost(costs, rules.COSTS["lock"])
            else:
                _append_cost(costs, rules.COSTS["pool"][request["pool_id"]])
            trial._response = {
                "result": 0,
                "enchant_preview": {"effect_list": deepcopy(effects)},
            }

        elif command == 13030:
            slot = _slot_entry(row, request["enchant_slot_id"])
            index = request["preview_index"] - 1
            if index >= len(slot["preview_list"]):
                _fail("preview-index-invalid")
            candidate = slot["preview_list"].pop(index)
            if type(candidate) is not dict or type(candidate.get("effect_list")) is not list:
                _fail("preview-row-invalid")
            if request["confirm"]:
                slot["effect_list"] = deepcopy(candidate["effect_list"])

        elif command == 13032:
            _race_reset_gate(row)
            seed = _seed_bytes(transaction)
            race = _race_candidate(seed)
            row["race_preview"] = race
            _append_cost(costs, rules.COSTS["race"])
            trial._response = {"result": 0, "race_preview": race}

        elif command == 13034:
            race_preview = row.get("race_preview", 0)
            if request["confirm"]:
                _race_reset_gate(row)
                if not _uint(race_preview, minimum=1) or race_preview not in rules.RACE_IDS:
                    _fail("race-preview-missing")
                row["race"] = race_preview
            row["race_preview"] = 0

        elif command == 13044:
            slot = _slot_entry(row, request["enchant_slot_id"])
            slot["preview_list"].clear()

        elif command == 13046:
            hero_id = request["hero_id"]
            _config, current_race = _race_state(row)
            _owned_hero(own_candidate, hero_id)
            race = rules.HERO_RACES.get(hero_id)
            if race is None or race not in rules.RACE_IDS:
                _fail("hero-race-config-missing")
            if hero_id == current_race:
                _fail("hero-race-unchanged")
            # Native 13009 state records the selected hero id, while HeroCfg.race
            # only supplies the faction filter used by the selection page.
            row["race"] = hero_id
            row["race_preview"] = 0
            _append_cost(costs, rules.COSTS["hero_race"])

        elif command == 13060:
            slot_id = request["enchant_slot_id"]
            slot = _slot_entry(row, slot_id)
            seq = request["seq"]
            effect_list = slot["effect_list"]
            index = seq - 1
            if index > len(effect_list):
                _fail("directional-sequence-gap")
            skill_id = request["id"]
            max_level = rules.SKILL_LVMAX.get(skill_id)
            if max_level is None:
                _fail("directional-skill-invalid")
            if index < len(effect_list):
                current = effect_list[index]
                if (
                    type(current) is not dict
                    or not _uint(current.get("id"))
                    or not _uint(current.get("level"))
                ):
                    _fail("directional-current-effect-invalid")
                if current["id"] == skill_id:
                    if current["level"] >= max_level:
                        _fail("directional-skill-maxed")
                    level = current["level"] + 1
                else:
                    level = 1
                effect_list[index] = {"id": skill_id, "level": level}
            else:
                effect_list.append({"id": skill_id, "level": 1})
            _append_cost(costs, rules.COSTS["directional"])

        else:
            _fail("command-unimplemented")

        trial._provider = provider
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
            if (
                provider is None
                or not _uint(amount, minimum=1)
                or type(values.get(provider)) is not dict
            ):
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
            if (
                provider is None
                or not _uint(amount, minimum=1)
                or type(values.get(provider)) is not dict
            ):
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
        """Commit provider, own-account, and wallet candidates atomically."""
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        next_balances, next_sources = self._apply_deltas(
            costs, refunds, values, balances, sources,
        )
        self._provider = trial._provider
        self._response = deepcopy(trial._response)
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(refunds.items())
        ]

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
