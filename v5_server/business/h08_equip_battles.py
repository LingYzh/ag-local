"""Atomic type-9 engraving battles backed by frozen local configuration."""
from __future__ import annotations

from collections import Counter
from copy import copy
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
import random
import re
import secrets

from v5_server.business import h08_equip_battle_rules as rules


PROVIDER_COMMAND = 25009
EXTRA_PROVIDER_COMMANDS = (15009, 13009, 43001)
DEPENDENCY_PROVIDER_COMMANDS = (13057,)
TRANSACTION_KINDS = frozenset({"equip_battle", "equip_sweep"})
TASK_TRANSACTION_KINDS = TRANSACTION_KINDS
RPC_SPECS = {}
RULES_SHA256 = rules.RULES_SHA256
_MAX = 0xFFFFFFFF
_MAX_U64 = 0xFFFFFFFFFFFFFFFF
_SPEND_TASKS = (6007, 6009, 71003, 81005, 81007, 81008, 100012)
_CLEAR_TASKS = (6002, 6004)


def _fail(code: str) -> None:
    raise ValueError("equip-battle-" + code)


def _uint(value: object, *, minimum: int = 0, maximum: int = _MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _progress(provider: object) -> dict[int, dict]:
    if type(provider) is not dict or type(provider.get("daily_battle_list")) is not list:
        _fail("progress-provider-invalid")
    result: dict[int, dict] = {}
    for row in provider["daily_battle_list"]:
        if (type(row) is not dict or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("clear_times")) or row["id"] in result):
            _fail("progress-row-invalid")
        result[row["id"]] = row
    return result


def _equipment_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    from v5_server.business import h07_equipment

    try:
        return h07_equipment._provider_rows(provider)
    except ValueError as exc:
        raise ValueError("equip-battle-equipment-provider-invalid") from exc


def _target_state(provider: object) -> tuple[dict, dict[int, dict]]:
    if (type(provider) is not dict
            or not _uint(provider.get("stage_base_id"))
            or provider.get("equip_suit_id") not in rules.TARGET_SUIT_IDS
            or not _uint(provider.get("next_refresh_time"), minimum=1)
            or type(provider.get("insure_list")) is not list):
        _fail("target-provider-invalid")
    by_difficulty: dict[int, dict] = {}
    for row in provider["insure_list"]:
        if (type(row) is not dict
                or not _uint(row.get("difficulty"), minimum=1, maximum=5)
                or not _uint(row.get("insure_times"))
                or row["difficulty"] in by_difficulty):
            _fail("target-insure-row-invalid")
        by_difficulty[row["difficulty"]] = row
    return provider, by_difficulty


def _auto_melt(values: object) -> bool:
    from v5_server.business import h08_battle_preferences

    provider = values.get(13057) if type(values) is dict else None
    try:
        validated = h08_battle_preferences._validated_provider(provider)
    except ValueError as exc:
        raise ValueError("equip-battle-preference-provider-invalid") from exc
    return 2 in validated["type_list"]


def _stage_allowed(values: object, stage_id: object, *, sweep: bool) -> bool:
    if type(values) is not dict or type(stage_id) is not int or stage_id not in rules.STAGES:
        return False
    try:
        from v5_server.business import h07_task_rewards

        provider = values.get(PROVIDER_COMMAND)
        progress = _progress(provider)
        total_exp = values.get(23009, {}).get("total_exp")
        if not _uint(total_exp):
            return False
        _target_state(values.get(43001))
        _equipment_rows(values.get(13009))
        _auto_melt(values)
        stage = rules.STAGES[stage_id]
        if h07_task_rewards.level_for_total_exp(total_exp) < stage["level"]:
            return False
        current = progress.get(stage_id, {"clear_times": 0})["clear_times"]
        return current < _MAX and (not sweep or current >= 1)
    except (ValueError, TypeError, AttributeError, KeyError):
        return False


def entry_allowed(values: object, stage_id: object, *, sweep: bool = False) -> bool:
    """Validate a supported manual clear or sweep against its current state."""
    return type(sweep) is bool and _stage_allowed(values, stage_id, sweep=sweep)


def allowed_targets(values: object) -> dict[str, set[int]]:
    """Return the frozen ledger capability, not the current UI unlock list."""
    try:
        if type(values) is not dict:
            raise ValueError("provider-invalid")
        _progress(values.get(PROVIDER_COMMAND))
        _equipment_rows(values.get(13009))
        _target_state(values.get(43001))
        _auto_melt(values)
    except (ValueError, TypeError, AttributeError):
        return {kind: set() for kind in TRANSACTION_KINDS}
    return {kind: set(rules.SUPPORTED_STAGE_IDS) for kind in TRANSACTION_KINDS}


def _package_star(package_id: int, rng: random.Random) -> int:
    package = rules.STAR_PACKAGES.get(package_id)
    if type(package) is not dict:
        _fail("star-package-unconfigured")
    options = package.get("options")
    if type(options) is not tuple or not options:
        _fail("star-package-invalid")
    if package.get("sub_type") == 510:
        if len(options) != 1 or options[0][1] != 1:
            _fail("fixed-star-package-invalid")
        return options[0][0]
    if package.get("sub_type") != 511:
        _fail("star-package-subtype-invalid")
    total = sum(weight for _star, weight in options)
    if total <= 0:
        _fail("star-package-weight-invalid")
    roll = rng.randrange(total)
    for star, weight in options:
        roll -= weight
        if roll < 0:
            return star
    _fail("star-package-weight-invalid")


def _roll_drop_events(stage_id: int, rng: random.Random, suit_id: int,
                      auto_melt: bool, counter: int) -> tuple[list[dict], int]:
    """Roll one chronological clear, preserving every direct wire entry."""
    events: list[dict] = []
    candidates: list[dict] = []
    pool = rules.DROP_POOLS[rules.STAGES[stage_id]["drop_id"]]
    for field in ("base_drop", "random_drop"):
        entries = pool[field]
        if type(entries) is not list:
            continue
        for entry in entries:
            if type(entry) not in (list, tuple) or len(entry) < 2:
                _fail("drop-entry-invalid")
            ident, amount = entry[:2]
            chance = entry[2] if len(entry) > 2 else 100
            if (not _uint(ident, minimum=1) or not _uint(amount, minimum=1)
                    or not _uint(chance, maximum=100)):
                _fail("drop-entry-invalid")
            if chance == 0 or (chance < 100 and rng.randrange(100) >= chance):
                continue
            if ident not in rules.STAR_PACKAGES:
                events.append({"kind": "item", "gain": {"id": ident, "num": amount}})
                continue
            for _ in range(amount):
                star = _package_star(ident, rng)
                position = rng.randrange(1, 7)
                race = rng.choice(rules.RACE_IDS) if star == 5 else 0
                candidate = {"star": star, "position": position, "race": race,
                             "suit_id": suit_id}
                candidates.append(candidate)
                events.append({"kind": "gear", "candidate": candidate})

    natural_five = any(candidate["star"] == 5 for candidate in candidates)
    difficulty = rules.STAGES[stage_id]["difficulty"]
    threshold = rules.PITY_THRESHOLDS[difficulty]
    forced_five = False
    if not natural_five and threshold > 0 and counter >= threshold - 1:
        if not candidates:
            _fail("pity-package-missing")
        first = candidates[0]
        first["star"] = 5
        first["race"] = rng.choice(rules.RACE_IDS)
        forced_five = True

    if natural_five or forced_five:
        next_counter = 0
    else:
        if counter >= _MAX:
            _fail("pity-counter-overflow")
        next_counter = counter + 1

    gains: list[dict] = []
    unwrapped: list[dict] = []
    for event in events:
        if event["kind"] == "item":
            gains.append(event["gain"])
            continue
        candidate = event["candidate"]
        star = candidate["star"]
        if auto_melt and star in rules.AUTO_MELT_REWARDS:
            gains.extend({"id": item_id, "num": amount}
                         for item_id, amount in rules.AUTO_MELT_REWARDS[star])
            continue
        key = (suit_id, star, candidate["position"], candidate["race"])
        prefab_id = rules.EQUIP_PREFABS.get(key)
        if not _uint(prefab_id, minimum=1):
            _fail("prefab-lookup-missing")
        candidate["prefab_id"] = prefab_id
        gains.append({"id": prefab_id, "num": 1})
        unwrapped.append(candidate)
    return [{"gain_list": gains}, {"new_gear": unwrapped}], next_counter


def _roll_batch(stage_id: int, seed: str, count: int, target_provider: dict,
                auto_melt: bool) -> tuple[list[dict], int]:
    _provider, counters = _target_state(target_provider)
    difficulty = rules.STAGES[stage_id]["difficulty"]
    counter = counters.get(difficulty, {"insure_times": 0})["insure_times"]
    suit_id = target_provider["equip_suit_id"]
    rng = random.Random(int(seed, 16))
    groups: list[dict] = []
    next_uid_index = 0
    for index in range(1, count + 1):
        outcome, counter = _roll_drop_events(stage_id, rng, suit_id, auto_melt, counter)
        gear_rows = outcome[1]["new_gear"]
        for gear in gear_rows:
            gear["battle_times"] = index
            gear["ordinal"] = next_uid_index
            next_uid_index += 1
        groups.append({"battle_times": index, "gain_list": outcome[0]["gain_list"],
                       "new_gear": gear_rows})
    return groups, counter


def _reservation_set(value: object) -> set[int]:
    if type(value) not in (tuple, list, set, frozenset):
        _fail("reservation-list-invalid")
    result = list(value)
    if any(not _uint(ident, minimum=1) for ident in result) or len(result) != len(set(result)):
        _fail("reservation-invalid")
    return set(result)


def _allocate_ids(values: dict, reserved: object, count: int, *, reserved_highwater: int | None = None) -> list[int]:
    if not _uint(count):
        _fail("allocation-count-invalid")
    _rows, by_id = _equipment_rows(values.get(13009))
    used = set(by_id)
    used.update(_reservation_set(reserved))
    if not count:
        return []
    if reserved_highwater is not None and not _uint(reserved_highwater):
        _fail("reservation-invalid")
    first = max(max(used, default=0), reserved_highwater or 0) + 1
    if first > _MAX or count - 1 > _MAX - first:
        _fail("equipment-id-overflow")
    return list(range(first, first + count))


def make_transaction(stage_id: int, battle_id: int, now: int, *, hero_ids=(),
                     battle_times: int = 1, sweep: bool = False,
                     elapsed_ms: int = 0, dead_count: int = 0,
                     values: dict | None = None,
                     reserved_equipment_ids=(), reserved_equipment_highwater=None) -> dict | None:
    if (type(hero_ids) not in (tuple, list) or type(sweep) is not bool
            or not _uint(now, minimum=1) or not _uint(battle_id, minimum=1, maximum=_MAX_U64)
            or not _uint(battle_times, minimum=1, maximum=rules.MAX_BATTLE_TIMES)
            or not _uint(elapsed_ms) or not _uint(dead_count)
            or len(hero_ids) > 3 or any(not _uint(ident, minimum=1) for ident in hero_ids)
            or len(set(hero_ids)) != len(hero_ids)
            or not entry_allowed(values, stage_id, sweep=sweep)):
        return None
    try:
        provider, _counters = _target_state(values[43001])
        can_melt = _auto_melt(values)
        rng_seed = secrets.token_hex(16)
        groups, _next_counter = _roll_batch(stage_id, rng_seed, battle_times, provider, can_melt)
        gear_count = sum(len(group["new_gear"]) for group in groups)
        ids = _allocate_ids(values, reserved_equipment_ids, gear_count,
                            reserved_highwater=reserved_equipment_highwater)
        transaction = {
            "kind": "equip_sweep" if sweep else "equip_battle",
            "target_id": stage_id,
            "items": [],
            "timestamp": now,
            "request": {
                "battle_id": battle_id, "hero_ids": list(hero_ids),
                "battle_times": battle_times, "elapsed_ms": elapsed_ms,
                "dead_count": dead_count, "rng_seed": rng_seed,
                "new_equip_ids": ids,
            },
        }
        validate_intent(transaction)
        return transaction
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] not in rules.SUPPORTED_STAGE_IDS
            or transaction.get("items") != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    request = transaction["request"]
    fields = {"battle_id", "hero_ids", "battle_times", "elapsed_ms", "dead_count",
              "rng_seed", "new_equip_ids"}
    if (type(request) is not dict or set(request) != fields
            or not _uint(request.get("battle_id"), minimum=1, maximum=_MAX_U64)
            or not _uint(request.get("battle_times"), minimum=1, maximum=rules.MAX_BATTLE_TIMES)
            or not _uint(request.get("elapsed_ms")) or not _uint(request.get("dead_count"))
            or type(request.get("hero_ids")) is not list or len(request["hero_ids"]) > 3
            or any(not _uint(ident, minimum=1) for ident in request["hero_ids"])
            or len(set(request["hero_ids"])) != len(request["hero_ids"])
            or type(request.get("rng_seed")) is not str
            or re.fullmatch(r"[0-9a-f]{32}", request["rng_seed"]) is None
            or type(request.get("new_equip_ids")) is not list
            or any(not _uint(ident, minimum=1) for ident in request["new_equip_ids"])
            or request["new_equip_ids"] != sorted(set(request["new_equip_ids"]))):
        _fail("request-invalid")


def account_experience_reward(transaction: object) -> int:
    validate_intent(transaction)
    stage = rules.STAGES[transaction["target_id"]]
    return stage["user_exp"] * transaction["request"]["battle_times"]


def task_progress(transaction: object, refunds: object) -> dict[int, int]:
    validate_intent(transaction)
    if type(refunds) is not dict:
        _fail("refunds-invalid")
    count = transaction["request"]["battle_times"]
    result = {task_id: rules.STAGES[transaction["target_id"]]["cost"] * count
              for task_id in _SPEND_TASKS}
    result.update({task_id: count for task_id in _CLEAR_TASKS})
    return result


def _hero_exp(own: dict, hero_ids: list[int], amount: int, *, shared: bool = False) -> dict:
    from v5_server.business.h08_resource_battles import _hero_exp as apply_hero_exp

    return apply_hero_exp(own, hero_ids, amount, shared=shared)


def _fresh_equipment(ident: int, candidate: dict) -> dict:
    from v5_server.business import h07_equipment_rules as gear_rules

    prefab_id = candidate["prefab_id"]
    config = gear_rules.PREFABS.get(prefab_id)
    if (type(config) is not dict or config.get("star") != candidate["star"]
            or config.get("pos") != candidate["position"]
            or config.get("race") != candidate["race"]):
        _fail("prefab-config-mismatch")
    row = {"equip_id": ident, "prefab_id": prefab_id, "exp": 0,
           "hero_id": 0, "is_lock": False, "now_break_level": 0,
           "race": config["race"], "race_preview": 0,
           "enchant_slot_list": ([{"id": 1}, {"id": 2}]
                                  if candidate["star"] == 5 else [])}
    try:
        from v5_server.business import h07_equipment
        h07_equipment._equip_config(row)
    except ValueError as exc:
        raise ValueError("equip-battle-new-equipment-invalid") from exc
    return row


class Projector:
    """Replay bounded manual/sweep clears with atomic wallet and provider updates."""

    def __init__(self, values: object):
        source = values if type(values) is dict else {}
        self._provider = deepcopy(source.get(PROVIDER_COMMAND))
        self._provider_updates: dict[int, dict] = {}
        self._settled_battles: dict[int, dict] = {}
        self._reserved_ids: set[int] = set()
        try:
            _rows, by_id = _equipment_rows(source.get(13009))
            self._reserved_ids = set(by_id)
        except ValueError:
            pass
        self._response = {"drop_groups": [], "new_equips": [], "star_list": []}

    @property
    def response(self) -> dict:
        return deepcopy(self._response)

    def advance(self, now: int) -> None:
        if not _uint(now, minimum=1):
            _fail("clock-invalid")

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(values) is not dict or type(own) is not dict:
            _fail("projection-invalid")
        if type(self._provider) is not dict:
            _fail("progress-provider-missing")
        current = dict(values)
        current[PROVIDER_COMMAND] = self._provider
        request = transaction["request"]
        sweep = transaction["kind"] == "equip_sweep"
        stage_id = transaction["target_id"]
        if not entry_allowed(current, stage_id, sweep=sweep):
            _fail("stage-locked-or-invalid")
        battle_id = request["battle_id"]
        if battle_id in self._settled_battles:
            _fail("battle-duplicate")

        stage = rules.STAGES[stage_id]
        count = request["battle_times"]
        progress_provider = deepcopy(self._provider)
        progress_rows = _progress(progress_provider)
        progress = progress_rows.get(stage_id, {"id": stage_id, "clear_times": 0})
        if progress["clear_times"] > _MAX - count:
            _fail("clear-times-overflow")
        if stage_id not in progress_rows:
            progress_provider["daily_battle_list"].append(progress)
        progress["clear_times"] += count

        target_provider = deepcopy(values.get(43001))
        _target_provider, target_counters = _target_state(target_provider)
        difficulty = stage["difficulty"]
        auto_melt = _auto_melt(values)
        groups, ending_counter = _roll_batch(
            stage_id, request["rng_seed"], count, target_provider, auto_melt,
        )
        expected_gear_count = sum(len(group["new_gear"]) for group in groups)
        new_ids = request["new_equip_ids"]
        if len(new_ids) != expected_gear_count:
            _fail("equipment-id-count-mismatch")
        equipment_rows, existing = _equipment_rows(values.get(13009))
        if (len(set(new_ids)) != len(new_ids)
                or any(ident in existing or ident in self._reserved_ids for ident in new_ids)):
            _fail("equipment-id-collision")
        if new_ids != sorted(new_ids):
            _fail("equipment-id-order-invalid")

        target_row = target_counters.get(difficulty)
        if target_row is None:
            target_provider["insure_list"].append(
                {"difficulty": difficulty, "insure_times": ending_counter},
            )
        else:
            target_row["insure_times"] = ending_counter
        fatigue = deepcopy(values.get(15009))
        if (type(fatigue) is not dict or not _uint(fatigue.get("last_fatigue_recover_time"))
                or transaction["timestamp"] < fatigue["last_fatigue_recover_time"]):
            _fail("fatigue-clock-invalid")
        fatigue["last_fatigue_recover_time"] = transaction["timestamp"]

        from v5_server.business.h08_story_replay import _level_up_fatigue_refund
        refund = _level_up_fatigue_refund(values, account_experience_reward(transaction))
        own_candidate = _hero_exp(own, request["hero_ids"], stage["hero_exp"] * count, shared=shared)
        gear_provider = deepcopy(values[13009])
        gear_provider.setdefault("equip_list", [])
        new_equips: list[dict] = []
        uid_iter = iter(new_ids)
        for group in groups:
            for candidate in group["new_gear"]:
                uid = next(uid_iter)
                row = _fresh_equipment(uid, candidate)
                gear_provider["equip_list"].append(row)
                pushed = {"equip_id": uid, "prefab_id": row["prefab_id"], "num": 1,
                          "race": row["race"]}
                if row["enchant_slot_list"]:
                    pushed["enchant_slot_list"] = deepcopy(row["enchant_slot_list"])
                new_equips.append(pushed)
        try:
            next(uid_iter)
        except StopIteration:
            pass
        else:
            _fail("equipment-id-count-mismatch")

        trial = copy(self) if shared else deepcopy(self)
        if shared:
            if type(self._settled_battles) is dict:
                trial._settled_battles = dict(self._settled_battles)
            else:
                from v5_server.business.h09_runtime_state import copy_index
                trial._settled_battles = copy_index(self._settled_battles)
        if type(self._reserved_ids) is set:
            trial._reserved_ids = set(self._reserved_ids)
        else:
            from v5_server.business.h09_runtime_state import copy_index
            trial._reserved_ids = copy_index(self._reserved_ids)
        trial._provider = progress_provider
        trial._provider_updates = {15009: fatigue, 13009: gear_provider,
                                   43001: target_provider}
        trial._settled_battles[battle_id] = deepcopy(transaction)
        trial._reserved_ids.update(new_ids)
        trial._response = {
            "drop_groups": [
                {"battle_times": group["battle_times"],
                 "gain_list": deepcopy(group["gain_list"])}
                for group in reversed(groups)
            ],
            "new_equips": new_equips,
            "star_list": [],
        }
        costs = {4: stage["cost"] * count}
        refunds = {4: refund} if refund else {}
        return trial, own_candidate, costs, refunds

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict[int, int], sources: dict[int, int]) -> list[dict[str, int]]:
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in costs.items():
            if (next_sources.get(item_id) != 15009 or not _uint(next_balances.get(item_id))
                    or next_balances[item_id] < amount):
                _fail("fatigue-insufficient")
            next_balances[item_id] -= amount

        inventory_gains: Counter[int] = Counter(refunds)
        reward_rows: list[dict[str, int]] = []
        for group in reversed(trial._response["drop_groups"]):
            for reward in group["gain_list"]:
                item_id, amount = reward["id"], reward["num"]
                if item_id in rules.EQUIP_PREFABS.values():
                    continue
                inventory_gains[item_id] += amount
                reward_rows.append({"id": item_id, "num": amount})
        for item_id, amount in inventory_gains.items():
            if not amount:
                continue
            source = 15009 if item_id in (2, 4) else 17009
            if item_id in next_sources and next_sources[item_id] != source:
                _fail("inventory-source-invalid")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or current > _MAX - amount:
                _fail("inventory-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = source

        self.__dict__.update(trial.__dict__)
        own.clear()
        own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return reward_rows + [{"id": item_id, "num": amount}
                              for item_id, amount in refunds.items()]

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
