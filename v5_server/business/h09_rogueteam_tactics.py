"""Pure RogueTeam tactic activation planning from native program snapshots."""
from hashlib import sha256
import json

from .h09_rogueteam_task_data import (
    DATA_SHA256 as TASK_DATA_SHA256,
    PROGRAM_IDS,
    TACTIC_IDS,
    get_program,
    get_tactic,
)


UINT32_MAX = 0xFFFFFFFF
THRESHOLD = 6
APC_SOURCE = "qa/upstream-20261109/v5_server/rogueteam_tactics.py"
APC_SOURCE_SHA256 = "37e7de2f779f1e357d1d96f971ad6beb8dd578f9f76fe8f40b9e9e720e0cd16e"

RULES_DOCUMENT = {
    "version": 1,
    "kind": "rogueteam-tactic-activation-plan",
    "native_catalog": {
        "module": "v5_server/business/h09_rogueteam_task_data.py",
        "data_sha256": TASK_DATA_SHA256,
        "program_count": len(PROGRAM_IDS),
        "tactic_count": len(TACTIC_IDS),
    },
    "frozen_apc": {
        "source": APC_SOURCE,
        "source_sha256": APC_SOURCE_SHA256,
    },
    "policy": {
        "threshold": THRESHOLD,
        "program_camps": "count each unique held program once in every camp from its native camp list",
        "acquisition_gate": "activate only when current camp is zero and after IDs contain an ID absent from before IDs",
        "selection": "select the first qualifying camp in ascending native camp order 1 through 6",
        "run_lock": "a nonzero current camp remains selected for the run and preserves current energy",
        "initial_energy": 0,
        "input": "complete unique {id, rare} snapshot rows with exact native program IDs and rare 1 through 4",
        "output": "detached native tactic item row, selected camp, item ID, energy, and whether this call newly activated it",
    },
    "purity": "deterministic plan only; no inventory, index, task progress, rewards, report, SQL, clock, or RNG changes",
}
RULES_SHA256 = sha256(
    json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    .encode("ascii")
).hexdigest()

_PROGRAM_ID_SET = frozenset(PROGRAM_IDS)


def _invalid():
    raise ValueError("rogueteam-tactic-plan-invalid")


def _validated_program_ids(treasures):
    if type(treasures) is not list:
        _invalid()
    found = set()
    for row in treasures:
        if type(row) is not dict or set(row) != {"id", "rare"}:
            _invalid()
        program_id = row["id"]
        rare = row["rare"]
        if (type(program_id) is not int or program_id not in _PROGRAM_ID_SET
                or type(rare) is not int or not 1 <= rare <= 4
                or program_id in found):
            _invalid()
        found.add(program_id)
    return found


def _tactic_for_camp(camp):
    for tactic_id in TACTIC_IDS:
        item = get_tactic(tactic_id)
        if item["camp"] == [camp]:
            return item
    raise RuntimeError("native RogueTeam tactic camp catalog is incomplete")


def _plan(camp, item, energy, activated):
    return {
        "camp": camp,
        "item": item,
        "item_id": item["id"] if item is not None else 0,
        "energy": energy,
        "activated": activated,
    }


def activation_plan(before_treasures, after_treasures, current_camp, current_energy):
    """Plan native first-tactic activation without mutating snapshots or run state."""
    before_ids = _validated_program_ids(before_treasures)
    after_ids = _validated_program_ids(after_treasures)
    if type(current_camp) is not int or not 0 <= current_camp <= 6:
        _invalid()
    if type(current_energy) is not int or not 0 <= current_energy <= UINT32_MAX:
        _invalid()
    if current_camp == 0 and current_energy != 0:
        _invalid()

    if current_camp:
        return _plan(current_camp, _tactic_for_camp(current_camp), current_energy, False)
    if not (after_ids - before_ids):
        return _plan(0, None, 0, False)

    counts = {camp: 0 for camp in range(1, 7)}
    for program_id in after_ids:
        for camp in get_program(program_id)["camp"]:
            counts[camp] += 1

    for camp in range(1, 7):
        if counts[camp] >= THRESHOLD:
            item = _tactic_for_camp(camp)
            return _plan(camp, item, 0, True)
    return _plan(0, None, 0, False)


__all__ = [
    "APC_SOURCE",
    "APC_SOURCE_SHA256",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "THRESHOLD",
    "UINT32_MAX",
    "activation_plan",
]
