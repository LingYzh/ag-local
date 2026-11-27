"""Intent-backed servant wear, lock and material-refinement transactions."""
from __future__ import annotations

from copy import copy, deepcopy

from v5_server.business import h07_servants_rules as rules


PROVIDER_COMMAND = 46011
TRANSACTION_KINDS = frozenset({"servant_wear", "servant_lock", "servant_refine"})
RULES_SHA256 = rules.RULES_SHA256
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF

RPC_SPECS = {
    46012: ("servant_refine", "p46_pb.cs_46012", "p46_pb.sc_46013",
            {"refined_type", "uid", "cost_uid"}, set()),
    46014: ("servant_lock", "p46_pb.cs_46014", "p46_pb.sc_46015",
            {"uid", "is_lock"}, set()),
    46020: ("servant_wear", "p46_pb.cs_46020", "p46_pb.sc_46021",
            {"hero_id", "servant_id"}, set()),
}


def _fail(code: str) -> None:
    raise ValueError(f"servant-{code}")


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _provider_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    if type(provider) is not dict or type(provider.get("servant_list")) is not list:
        _fail("provider-invalid")
    rows = provider["servant_list"]
    by_uid = {}
    for row in rows:
        if type(row) is not dict:
            _fail("row-invalid")
        uid = row.get("uid")
        if not _uint(uid, minimum=1, maximum=_UINT64_MAX) or uid in by_uid:
            _fail("row-invalid")
        by_uid[uid] = row
    return rows, by_uid


def _hero_rows(own: object) -> dict[int, dict]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("own-invalid")
    result = {}
    for row in own["hero_info_list"]:
        if type(row) is not dict:
            _fail("hero-row-invalid")
        base = row.get("hero_base_info")
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id, minimum=1) or hero_id in result:
            _fail("hero-row-invalid")
        result[hero_id] = row
    return result


def _weapon_for_hero(row: dict) -> dict:
    base = row.get("hero_base_info")
    weapon = base.get("weapon") if type(base) is dict else None
    if type(weapon) is not dict:
        _fail("hero-weapon-invalid")
    return weapon


def _owners(own: object, by_uid: dict[int, dict]) -> dict[int, int]:
    owners = {}
    for hero_id, row in _hero_rows(own).items():
        if row.get("unlock") != 1:
            continue
        weapon = _weapon_for_hero(row)
        servant_uid = weapon.get("servant_uid", 0)
        if not _uint(servant_uid, maximum=_UINT64_MAX):
            _fail("hero-servant-invalid")
        if servant_uid == 0:
            continue
        if servant_uid not in by_uid or servant_uid in owners:
            _fail("hero-servant-invalid")
        owners[servant_uid] = hero_id
    return owners


def _servant_references(own: object, by_uid: dict[int, dict]) -> set[int]:
    """Read every hero relation, including locked heroes, before consuming a row."""
    referenced = set()
    for row in _hero_rows(own).values():
        weapon = _weapon_for_hero(row)
        servant_uid = weapon.get("servant_uid", 0)
        if not _uint(servant_uid, maximum=_UINT64_MAX):
            _fail("hero-servant-invalid")
        if servant_uid == 0:
            continue
        if servant_uid not in by_uid:
            _fail("hero-servant-invalid")
        referenced.add(servant_uid)
    return referenced


def _refinement_cost(row: dict) -> dict[int, int]:
    servant_id, current_stage = row.get("id"), row.get("stage")
    config = rules.SERVANT_CONFIG.get(servant_id) if _uint(servant_id, minimum=1) else None
    if config is None or not _uint(current_stage, minimum=1):
        _fail("refine-state-invalid")
    starlevel, servant_type, _race, exclusive_hero_id = config
    if servant_type == rules.SLEEP_SERVANT_TYPE:
        _fail("refine-type-unsupported")
    max_stage = rules.PROMOTE_MAX_BY_STAR.get(starlevel, -1) + 1
    if current_stage >= max_stage:
        _fail("refine-maxed")
    if exclusive_hero_id is not None:
        material_rows = rules.EXCLUSIVE_MATERIAL_COST
    else:
        index = current_stage - 1
        if not 0 <= index < len(rules.STANDARD_MATERIAL_COST_BY_STAGE):
            _fail("refine-cost-unconfigured")
        material_rows = (rules.STANDARD_MATERIAL_COST_BY_STAGE[index],)
    try:
        gold = rules.GOLD_COST_BY_STAR[starlevel][current_stage - 1]
    except (KeyError, IndexError):
        _fail("refine-cost-unconfigured")
    costs = {rules.GOLD_ITEM_ID: gold}
    for item_id, amount in material_rows:
        costs[item_id] = costs.get(item_id, 0) + amount
    return costs


def _duplicate_refinement_cost(row: dict) -> dict[int, int]:
    """Type 0 uses the target's configured gold cost and consumes one donor."""
    servant_id, current_stage = row.get("id"), row.get("stage")
    config = rules.SERVANT_CONFIG.get(servant_id) if _uint(servant_id, minimum=1) else None
    if config is None or not _uint(current_stage, minimum=1):
        _fail("refine-state-invalid")
    starlevel, servant_type, _race, _exclusive_hero_id = config
    if servant_type == rules.SLEEP_SERVANT_TYPE:
        _fail("refine-type-unsupported")
    max_stage = rules.PROMOTE_MAX_BY_STAR.get(starlevel, -1) + 1
    if current_stage >= max_stage:
        _fail("refine-maxed")
    try:
        gold = rules.GOLD_COST_BY_STAR[starlevel][current_stage - 1]
    except (KeyError, IndexError):
        _fail("refine-cost-unconfigured")
    return {rules.GOLD_ITEM_ID: gold}


def _duplicate_donor_available(
    target_uid: int, target_row: dict, own: object, by_uid: dict[int, dict],
) -> bool:
    try:
        _duplicate_refinement_cost(target_row)
        referenced = _servant_references(own, by_uid)
    except ValueError:
        return False
    target_servant_id = target_row.get("id")
    return any(
        uid != target_uid and row.get("id") == target_servant_id
        and type(row.get("is_locked")) is int and row.get("is_locked") == 0
        and uid not in referenced
        for uid, row in by_uid.items()
    )


def _wear_eligible(hero_id: int, servant_row: dict) -> bool:
    hero_race = rules.HERO_RACE.get(hero_id)
    servant_id = servant_row.get("id")
    config = rules.SERVANT_CONFIG.get(servant_id) if _uint(servant_id, minimum=1) else None
    if hero_race is None or config is None:
        return False
    _starlevel, servant_type, servant_race, _exclusive_hero_id = config
    return (servant_type != rules.SLEEP_SERVANT_TYPE and servant_race == hero_race)


def allowed_targets(values: object) -> dict[str, set[int]]:
    """Return state-derived owned targets; missing fixtures disable the provider."""
    if (type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict or
            type(values.get(14009)) is not dict):
        return {}
    result = {kind: set() for kind in TRANSACTION_KINDS}
    try:
        _rows, by_uid = _provider_rows(values[PROVIDER_COMMAND])
    except ValueError:
        return result
    result["servant_lock"].update(by_uid)
    own = values[14009]
    for uid, row in by_uid.items():
        try:
            _refinement_cost(row)
        except ValueError:
            pass
        else:
            result["servant_refine"].add(uid)
        if _duplicate_donor_available(uid, row, own, by_uid):
            result["servant_refine"].add(uid)
    try:
        heroes = _hero_rows(values[14009])
    except ValueError:
        return result
    wearable_races = set()
    for row in by_uid.values():
        servant_id = row.get("id")
        config = rules.SERVANT_CONFIG.get(servant_id) if _uint(servant_id, minimum=1) else None
        if config is not None and config[1] != rules.SLEEP_SERVANT_TYPE:
            wearable_races.add(config[2])
    for hero_id, row in heroes.items():
        if row.get("unlock") == 1:
            try:
                _weapon_for_hero(row)
            except ValueError:
                continue
            if rules.HERO_RACE.get(hero_id) in wearable_races:
                result["servant_wear"].add(hero_id)
    return result


def validate_intent(transaction: object) -> None:
    if type(transaction) is not dict:
        _fail("intent-invalid")
    if set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}:
        _fail("intent-invalid")
    kind = transaction["kind"]
    target_id = transaction["target_id"]
    items = transaction["items"]
    timestamp = transaction["timestamp"]
    request = transaction["request"]
    if (type(kind) is not str or kind not in TRANSACTION_KINDS or
            not _uint(target_id, minimum=1, maximum=_UINT64_MAX) or
            type(items) is not list or items or
            not _uint(timestamp, minimum=1) or type(request) is not dict):
        _fail("intent-invalid")
    if kind == "servant_wear":
        if (set(request) != {"hero_id", "servant_id"} or
                not _uint(request.get("hero_id"), minimum=1) or
                not _uint(request.get("servant_id"), minimum=1, maximum=_UINT64_MAX) or
                target_id != request["hero_id"]):
            _fail("wear-intent-invalid")
        return
    if kind == "servant_lock":
        if (set(request) != {"uid", "is_lock"} or
                not _uint(request.get("uid"), minimum=1, maximum=_UINT64_MAX) or
                not _uint(request.get("is_lock"), maximum=1) or
                target_id != request["uid"]):
            _fail("lock-intent-invalid")
        return
    refined_type = request.get("refined_type")
    if not _uint(refined_type, maximum=1):
        _fail("refine-intent-invalid")
    if refined_type == 1:
        if (set(request) != {"refined_type", "uid"} or
                not _uint(request.get("uid"), minimum=1, maximum=_UINT64_MAX) or
                target_id != request["uid"]):
            _fail("refine-intent-invalid")
        return
    if (set(request) != {"refined_type", "uid", "cost_uid"} or
            not _uint(request.get("uid"), minimum=1, maximum=_UINT64_MAX) or
            not _uint(request.get("cost_uid"), minimum=1, maximum=_UINT64_MAX) or
            request["uid"] == request["cost_uid"] or target_id != request["uid"]):
        _fail("refine-intent-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS or
            type(request) is not dict or not _uint(now, minimum=1)):
        return None
    if command == 46020:
        if (set(request) != {"hero_id", "servant_id"} or
                not _uint(request.get("hero_id"), minimum=1) or
                not _uint(request.get("servant_id"), minimum=1, maximum=_UINT64_MAX)):
            return None
        return {
            "kind": "servant_wear", "target_id": request["hero_id"], "items": [],
            "timestamp": now,
            "request": {"hero_id": request["hero_id"], "servant_id": request["servant_id"]},
        }
    if command == 46014:
        if (set(request) != {"uid", "is_lock"} or
                not _uint(request.get("uid"), minimum=1, maximum=_UINT64_MAX) or
                not _uint(request.get("is_lock"), maximum=1)):
            return None
        return {
            "kind": "servant_lock", "target_id": request["uid"], "items": [],
            "timestamp": now,
            "request": {"uid": request["uid"], "is_lock": request["is_lock"]},
        }
    if (not _uint(request.get("refined_type"), maximum=1) or
            not _uint(request.get("uid"), minimum=1, maximum=_UINT64_MAX)):
        return None
    refined_type, uid = request["refined_type"], request["uid"]
    if refined_type == 0:
        cost_uid = request.get("cost_uid")
        if (set(request) != {"refined_type", "uid", "cost_uid"} or
                not _uint(cost_uid, minimum=1, maximum=_UINT64_MAX) or cost_uid == uid):
            return None
        intent_request = {"refined_type": 0, "uid": uid, "cost_uid": cost_uid}
    else:
        if set(request) not in (
                {"refined_type", "uid"}, {"refined_type", "uid", "cost_uid"}):
            return None
        if "cost_uid" in request and not _uint(request["cost_uid"], maximum=0):
            return None
        # Older type-1 RPCs omitted cost_uid; normalize an explicit protocol zero
        # to the same stored intent so their replay representation stays stable.
        intent_request = {"refined_type": 1, "uid": uid}
    return {
        "kind": "servant_refine", "target_id": uid, "items": [],
        "timestamp": now, "request": intent_request,
    }


class Projector:
    """Replay servant intents against cloned 46011 and 14009 state."""

    def __init__(self, values: object):
        # Keep construction lazy: unrelated provider projections may not carry
        # both servant and own-account fixtures.
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None

    def _candidate_provider(self, values: object, *, shared: bool = False) -> dict:
        provider = self._provider
        if provider is None:
            provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        if type(provider) is not dict:
            _fail("provider-missing")
        rows, _by_uid = _provider_rows(provider)
        if shared:
            # Shared previews may change a row scalar or remove a donor row.
            candidate = dict(provider)
            candidate["servant_list"] = [dict(row) for row in rows]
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
        provider = trial._candidate_provider(values, shared=shared)
        rows, by_uid = _provider_rows(provider)
        kind = transaction["kind"]
        request = transaction["request"]
        own_candidate = (
            deepcopy(own) if not shared or kind == "servant_wear" else own
        )
        costs: dict[int, int] = {}
        refunds: dict[int, int] = {}

        if kind == "servant_wear":
            hero_rows = _hero_rows(own_candidate)
            hero_id, servant_uid = request["hero_id"], request["servant_id"]
            target = hero_rows.get(hero_id)
            if target is None or target.get("unlock") != 1:
                _fail("wear-hero-unowned")
            if servant_uid not in by_uid:
                _fail("wear-servant-unowned")
            if not _wear_eligible(hero_id, by_uid[servant_uid]):
                _fail("wear-ineligible")
            owners = _owners(own_candidate, by_uid)
            weapon = _weapon_for_hero(target)
            if weapon.get("servant_uid", 0) != servant_uid:
                previous_owner = owners.get(servant_uid)
                if previous_owner is not None and previous_owner != hero_id:
                    _weapon_for_hero(hero_rows[previous_owner])["servant_uid"] = 0
                weapon["servant_uid"] = servant_uid

        elif kind == "servant_lock":
            row = by_uid.get(request["uid"])
            if row is None:
                _fail("lock-servant-unowned")
            row["is_locked"] = request["is_lock"]

        else:
            row = by_uid.get(request["uid"])
            if row is None:
                _fail("refine-servant-unowned")
            if request["refined_type"] == 1:
                costs = _refinement_cost(row)
                row["stage"] += 1
            else:
                costs = _duplicate_refinement_cost(row)
                donor_uid = request["cost_uid"]
                if donor_uid == request["uid"]:
                    _fail("refine-donor-self")
                donor = by_uid.get(donor_uid)
                if donor is None:
                    _fail("refine-donor-unowned")
                if donor.get("id") != row.get("id"):
                    _fail("refine-donor-mismatch")
                if type(donor.get("is_locked")) is not int or donor["is_locked"] != 0:
                    _fail("refine-donor-locked")
                if donor_uid in _servant_references(own, by_uid):
                    _fail("refine-donor-equipped")
                row["stage"] += 1
                for index, candidate in enumerate(rows):
                    if candidate is donor:
                        del rows[index]
                        break
                else:
                    _fail("refine-donor-unowned")

        trial._provider = provider
        return trial, own_candidate, costs, refunds

    @staticmethod
    def _apply_deltas(
        costs: dict[int, int], values: dict, balances: dict, sources: dict,
    ) -> tuple[dict[int, int], dict[int, int]]:
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            _fail("inventory-invalid")
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in sorted(costs.items()):
            provider = rules.MATERIAL_ITEM_SOURCES.get(item_id)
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
        return next_balances, next_sources

    def apply(
        self, transaction: object, own: dict, values: dict,
        balances: dict, sources: dict,
    ) -> list[dict]:
        """Commit provider, own-account and wallet candidates atomically."""
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        next_balances, next_sources = self._apply_deltas(costs, values, balances, sources)
        if refunds:
            _fail("refund-unconfigured")
        self._provider = trial._provider
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return []

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
