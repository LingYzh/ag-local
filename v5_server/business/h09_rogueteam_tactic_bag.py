"""Pure run-local RogueTeam tactic-bag validation and first activation."""
from copy import deepcopy

from .h09_rogueteam_tactics import UINT32_MAX, activation_plan
from .h09_rogueteam_task_data import TACTIC_IDS, get_tactic


def _load_tactic_ids_by_camp():
    result = {}
    for tactic_id in TACTIC_IDS:
        item = get_tactic(tactic_id)
        camps = item.get("camp") if type(item) is dict else None
        if (type(item) is not dict or item.get("id") != tactic_id or
                type(item.get("id")) is not int or item.get("type") != 5 or
                type(item.get("type")) is not int or type(camps) is not list or
                len(camps) != 1 or type(camps[0]) is not int or not 1 <= camps[0] <= 6 or
                camps[0] in result):
            raise RuntimeError("native RogueTeam tactic catalog is incomplete")
        result[camps[0]] = tactic_id
    if set(result) != set(range(1, 7)):
        raise RuntimeError("native RogueTeam tactic catalog is incomplete")
    return result


_TACTIC_IDS_BY_CAMP = _load_tactic_ids_by_camp()
_TACTIC_ID_SET = frozenset(_TACTIC_IDS_BY_CAMP.values())


def _engine():
    # Keep this import lazy so the pure boundary does not create an import cycle.
    from . import h09_rogueteam as engine
    return engine


def _bag_invalid():
    raise ValueError("rogue-tactic-bag-invalid")


def _activation_invalid():
    raise ValueError("rogue-tactic-activation-invalid")


def validate_bag(state):
    """Validate native type-5 bag membership against the selected run camp."""
    if type(state) is not dict:
        _bag_invalid()
    other_items = state.get("other_items")
    if type(other_items) is not list or not _engine()._basic_relics_valid(other_items):
        _bag_invalid()
    camp = state.get("tactic_camp")
    energy = state.get("tactic_energy")
    if (type(camp) is not int or not 0 <= camp <= 6 or type(energy) is not int or
            not 0 <= energy <= UINT32_MAX):
        _bag_invalid()

    tactic_items = [item for item in other_items if item in _TACTIC_ID_SET]
    if camp == 0:
        if energy != 0 or tactic_items:
            _bag_invalid()
    elif tactic_items != [_TACTIC_IDS_BY_CAMP[camp]]:
        _bag_invalid()
    return True


def _validate_active_state(state):
    engine = _engine()
    if (type(state) is not dict or not engine._basic_state_valid(state) or
            state.get("phase") != "active" or type(state.get("template_id")) is not int or
            state.get("template_id") != 100001 or not engine._save_id(state.get("save_id")) or
            type(state.get("run_id")) is not int or not 0 < state.get("run_id") <= 2**64 - 1):
        _activation_invalid()
    try:
        validate_bag(state)
    except ValueError as exc:
        raise ValueError("rogue-tactic-activation-invalid") from exc


def activate(before, after):
    """Return a detached after-state, newly activated camp facts, and native frames.

    The caller supplies complete, same-run snapshots surrounding one action.
    Program acquisition is recognized from the full before/after treasure lists;
    this function performs no permanent collection, reward, task, wallet, RNG,
    clock, or storage operation.
    """
    _validate_active_state(before)
    _validate_active_state(after)
    if (before["save_id"] != after["save_id"] or before["run_id"] != after["run_id"] or
            before["tactic_camp"] != after["tactic_camp"]):
        _activation_invalid()

    plan = activation_plan(
        before["treasures"], after["treasures"],
        after["tactic_camp"], after["tactic_energy"])
    candidate = deepcopy(after)
    facts = []
    frames = []
    if plan["activated"]:
        camp = plan["camp"]
        item_id = plan["item_id"]
        if (camp not in _TACTIC_IDS_BY_CAMP or item_id != _TACTIC_IDS_BY_CAMP[camp] or
                plan["item"] != get_tactic(item_id) or item_id in candidate["other_items"]):
            raise RuntimeError("native RogueTeam tactic activation plan is inconsistent")
        candidate["other_items"].append(item_id)
        candidate["tactic_camp"] = camp
        candidate["tactic_energy"] = 0
        validate_bag(candidate)
        if not _engine()._basic_state_valid(candidate):
            _activation_invalid()
        facts = [{"camp": camp, "item_id": item_id}]
        frames = [
            (88021, {"item_list": [{"opt": 1, "treasure_list": [], "other_list": [item_id]}]}),
            (88205, {"update_list": [{
                "operate": 1, "id": item_id, "is_new": 1, "rare": 1,
                "source_rare": 0, "source_type": 3, "source_item_id": 0,
            }]}),
            (88211, {"id": camp, "value": 0}),
        ]
    return candidate, facts, frames


__all__ = ["activate", "validate_bag"]
