"""Replay equipment-plan CRUD and atomic quick-wear operations."""
from __future__ import annotations

from copy import copy
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_equipment as equipment
from v5_server.business import h07_equipment_rules as equipment_rules


PROVIDER_COMMAND = 13009
TRANSACTION_KINDS = frozenset({
    "equip_plan_apply", "equip_plan_save", "equip_plan_save_common",
    "equip_plan_rename", "equip_plan_delete",
})
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
NOTIFY_HERO = True
NOTIFY_PROVIDER = False
_UINT32_MAX = 0xFFFFFFFF
_SLOT_COUNT = 6
_PLAN_CAPACITY = 20
_NAME_LIMIT = 16
_COLLECTION_TARGET = 1

# These limits come from GameSetting.lua in the admitted 5.3.1/307/321 bundle.
_CONFIG = {
    "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "plan_capacity": _PLAN_CAPACITY,
    "slot_count": _SLOT_COUNT,
    "name_limit": _NAME_LIMIT,
    "common_save_request": "p13_pb.cs_13042.equip + proposal_name",
    "common_save_response": "p13_pb.sc_13043.result + proposal_id",
    "equipment_rules": equipment_rules.RULES_SHA256,
}
RULES_SHA256 = sha256(json.dumps(
    _CONFIG, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

RPC_SPECS = {
    13026: ("equip_plan_apply", "p13_pb.cs_13026", "p13_pb.sc_13027",
            {"hero_id", "use_equip_list"}, {"use_equip_list"}),
    13036: ("equip_plan_save", "p13_pb.cs_13036", "p13_pb.sc_13037",
            {"hero_id", "proposal_name"}, set()),
    13042: ("equip_plan_save_common", "p13_pb.cs_13042", "p13_pb.sc_13043",
            {"equip", "proposal_name"}, {"equip"}),
    13038: ("equip_plan_rename", "p13_pb.cs_13038", "p13_pb.sc_13039",
            {"hero_id", "proposal_id", "proposal_name"}, set()),
    13040: ("equip_plan_delete", "p13_pb.cs_13040", "p13_pb.sc_13041",
            {"proposal_id"}, set()),
}


def _fail(code: str) -> None:
    raise ValueError(f"equipment-plan-{code}")


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _valid_name(value: object) -> bool:
    if type(value) is not str or not value or len(value) > _NAME_LIMIT:
        return False
    try:
        value.encode("utf-8", "strict")
    except UnicodeEncodeError:
        return False
    return any(not character.isspace() for character in value) and not any(
        ord(character) < 32 or ord(character) == 127 for character in value
    )


def _normalized_equip_list(value: object) -> list[dict[str, int]] | None:
    if type(value) is not list or len(value) > _SLOT_COUNT:
        return None
    seen_positions = set()
    seen_equips = set()
    normalized = []
    for row in value:
        if (type(row) is not dict or set(row) != {"pos", "equip_id"}
                or not _uint(row.get("pos"), minimum=1)
                or row["pos"] > _SLOT_COUNT
                or not _uint(row.get("equip_id"))
                or row["pos"] in seen_positions
                or (row["equip_id"] != 0 and row["equip_id"] in seen_equips)):
            return None
        seen_positions.add(row["pos"])
        if row["equip_id"]:
            seen_equips.add(row["equip_id"])
        normalized.append({"pos": row["pos"], "equip_id": row["equip_id"]})
    return normalized


def _normalized_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    _kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if set(request) - fields or not (fields - repeated).issubset(request):
        return None
    normalized = dict(request)
    for field in repeated:
        normalized.setdefault(field, [])
    if command == 13026:
        equip_list = _normalized_equip_list(normalized["use_equip_list"])
        if not _uint(normalized["hero_id"], minimum=1) or equip_list is None:
            return None
        normalized["use_equip_list"] = equip_list
    elif command == 13036:
        if (not _uint(normalized["hero_id"], minimum=1)
                or not _valid_name(normalized["proposal_name"])):
            return None
    elif command == 13042:
        equip_list = _normalized_equip_list(normalized["equip"])
        if equip_list is None or not any(row["equip_id"] for row in equip_list):
            return None
        if not _valid_name(normalized["proposal_name"]):
            return None
        normalized["equip"] = equip_list
    elif command == 13038:
        # The current client sends hero_id=0 when renaming an account-level
        # proposal. A positive hero context remains checked for ownership.
        if (not _uint(normalized["hero_id"])
                or not _uint(normalized["proposal_id"], minimum=1)
                or not _valid_name(normalized["proposal_name"])):
            return None
    elif not _uint(normalized["proposal_id"], minimum=1):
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
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    normalized = _normalized_request(command, request)
    expected_target = (request.get("hero_id") if type(request) is dict and command == 13026
                       else _COLLECTION_TARGET)
    if (command is None or normalized is None or normalized != request
            or type(target_id) is not int or target_id != expected_target or items != []
            or not _uint(timestamp, minimum=1)):
        _fail("intent-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    kind = RPC_SPECS[command][0]
    target_id = normalized["hero_id"] if command == 13026 else _COLLECTION_TARGET
    return {
        "kind": kind,
        # Plan records are addressed in request; target_id identifies the
        # collection so newly generated IDs pass the seed ownership boundary.
        "target_id": target_id,
        "items": [],
        "timestamp": now,
        "request": deepcopy(normalized),
    }


def _proposal_rows(own: object) -> list[dict]:
    if type(own) is not dict:
        _fail("own-provider-invalid")
    rows = own.get("proposal_list", [])
    if type(rows) is not list:
        _fail("proposal-list-invalid")
    seen = set()
    for row in rows:
        if (type(row) is not dict or not {"id", "name", "equip"}.issubset(row)
                or set(row) - {"id", "name", "equip"}
                or not _uint(row.get("id"), minimum=1)
                or type(row.get("name")) is not str or row["id"] in seen):
            _fail("proposal-invalid")
        equip_list = _normalized_equip_list(row.get("equip"))
        if equip_list is None:
            _fail("proposal-invalid")
        seen.add(row["id"])
    return rows


def allowed_targets(values: object) -> dict[str, set[int]]:
    result = {kind: set() for kind in TRANSACTION_KINDS}
    result["equip_plan_save"].add(_COLLECTION_TARGET)
    result["equip_plan_save_common"].add(_COLLECTION_TARGET)
    result["equip_plan_rename"].add(_COLLECTION_TARGET)
    result["equip_plan_delete"].add(_COLLECTION_TARGET)
    if type(values) is dict:
        result["equip_plan_apply"].update(
            equipment.allowed_targets(values).get("equip_wear", set())
        )
    return result


def validate_response(command: int, request: object, response_values: object) -> bool:
    if type(response_values) is not dict:
        return False
    if command == 13026:
        normalized = _normalized_request(command, request)
        if normalized is None or set(response_values) != {"result"}:
            return False
        actual = response_values.get("result")
        expected = normalized["use_equip_list"]
        return (type(actual) is list and len(actual) == len(expected)
                and all(type(row) is dict and set(row) == {"equip_id", "result"}
                        and type(row.get("equip_id")) is int
                        and row.get("equip_id") == request_row["equip_id"]
                        and type(row.get("result")) is int and row.get("result") == 0
                        for row, request_row in zip(actual, expected)))
    if type(response_values.get("result")) is not int or response_values.get("result") != 0:
        return False
    if command in (13036, 13042):
        return (set(response_values) == {"result", "proposal_id"}
                and _uint(response_values.get("proposal_id"), minimum=1))
    if command in (13038, 13040):
        return set(response_values) == {"result"}
    return False


def failure_response(command: int, request: object, result: int) -> dict:
    code = result if _uint(result) else 2
    if command == 13026:
        normalized = _normalized_request(command, request)
        if normalized is None:
            return {"result": []}
        return {"result": [
            {"equip_id": row["equip_id"], "result": code}
            for row in normalized["use_equip_list"]
        ]}
    return {"result": code}


def _provider_candidate(projector: "Projector", values: dict, *, shared: bool = False) -> dict:
    provider = projector._provider
    if provider is None:
        provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict:
        _fail("equipment-provider-missing")
    # Plan CRUD never mutates equipment; quick-wear delegates to equipment's
    # isolated candidate rows. A private replay can borrow this source.
    return provider if shared else deepcopy(provider)


def _validated_hero_equip(hero_id: int, own: dict, values: dict,
                          provider: dict, timestamp: int) -> list[dict[str, int]]:
    try:
        heroes = equipment._hero_rows(own)
    except ValueError:
        _fail("hero-provider-invalid")
    hero = heroes.get(hero_id)
    if hero is None or hero.get("unlock") != 1:
        _fail("hero-not-owned")
    equip_list = _normalized_equip_list(hero.get("equip", []))
    if equip_list is None:
        _fail("hero-equip-invalid")
    gear_values = dict(values)
    gear_values[PROVIDER_COMMAND] = provider
    gear_projector = equipment.Projector(gear_values, shared=True)
    candidate_own = own
    for row in equip_list:
        if row["equip_id"] == 0:
            continue
        wear = equipment.make_transaction(13012, {
            "equip_id": row["equip_id"], "hero_id": hero_id, "pos": row["pos"],
        }, timestamp)
        if wear is None:
            _fail("hero-equip-invalid")
        try:
            gear_projector, candidate_own, costs, refunds = gear_projector.preview(
                wear, candidate_own, gear_values, shared=True,
            )
        except ValueError:
            _fail("hero-equip-invalid")
        if costs or refunds:
            _fail("unexpected-equipment-cost")
    return equip_list


def _canonical_slots(equip_list: list[dict[str, int]]) -> list[int]:
    slots = [0] * _SLOT_COUNT
    for row in equip_list:
        slots[row["pos"] - 1] = row["equip_id"]
    return slots


def _validate_common_equip(equip_list: list[dict[str, int]], provider: dict) -> None:
    """Require each nonzero slot to name owned gear of the matching position."""
    try:
        _rows, by_id = equipment._provider_rows(provider)
    except ValueError:
        _fail("equipment-provider-invalid")
    for slot in equip_list:
        equip_id = slot["equip_id"]
        if equip_id == 0:
            continue
        equip_row = by_id.get(equip_id)
        if equip_row is None:
            _fail("equipment-not-owned")
        config = equipment_rules.PREFABS.get(equip_row.get("prefab_id"))
        if config is None or config.get("pos") != slot["pos"]:
            _fail("equipment-slot-mismatch")


class Projector:
    """Project proposal_list in p14 state and equipment_list in 13009 state."""

    def __init__(self, values: object):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        self._response: dict = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        provider = _provider_candidate(self, values, shared=shared)
        trial = copy(self)
        own_candidate = dict(own) if shared else deepcopy(own)
        request = transaction["request"]
        kind = transaction["kind"]
        trial._provider = provider

        if kind == "equip_plan_apply":
            gear_values = dict(values)
            gear_values[PROVIDER_COMMAND] = provider
            gear_projector = equipment.Projector(gear_values, shared=True)
            candidate_own = own_candidate
            for row in request["use_equip_list"]:
                wear = equipment.make_transaction(13012, {
                    "equip_id": row["equip_id"], "hero_id": request["hero_id"],
                    "pos": row["pos"],
                }, transaction["timestamp"])
                if wear is None:
                    _fail("wear-request-invalid")
                gear_projector, candidate_own, costs, refunds = gear_projector.preview(
                    wear, candidate_own, gear_values, shared=True,
                )
                if costs or refunds:
                    _fail("unexpected-equipment-cost")
            trial._provider = gear_projector._provider
            own_candidate = candidate_own
            trial._response = {"result": [
                {"equip_id": row["equip_id"], "result": 0}
                for row in request["use_equip_list"]
            ]}
            return trial, own_candidate, {}, {}

        proposals = _proposal_rows(own_candidate)
        if shared:
            # Rename/delete/save own their list and rows; proposal equipment
            # is validated read-only and never changed by these operations.
            proposals = [dict(row) for row in proposals]
        if kind == "equip_plan_save" or (kind == "equip_plan_rename" and request["hero_id"] != 0):
            try:
                heroes = equipment._hero_rows(own_candidate)
            except ValueError:
                _fail("hero-provider-invalid")
            hero_id = request["hero_id"]
            hero = heroes.get(hero_id)
            if hero is None or hero.get("unlock") != 1:
                _fail("hero-not-owned")

        if kind in ("equip_plan_save", "equip_plan_save_common"):
            if len(proposals) >= _PLAN_CAPACITY:
                _fail("capacity-exceeded")
            if kind == "equip_plan_save":
                equip_list = _validated_hero_equip(
                    request["hero_id"], own_candidate, values, provider, transaction["timestamp"],
                )
            else:
                equip_list = request["equip"]
                _validate_common_equip(equip_list, provider)
                slots = _canonical_slots(equip_list)
                if any(_canonical_slots(row["equip"]) == slots for row in proposals):
                    _fail("duplicate-proposal")
                equip_list = [{"pos": pos, "equip_id": ident}
                              for pos, ident in enumerate(slots, 1) if ident]
            proposal_id = max((row["id"] for row in proposals), default=0) + 1
            if proposal_id > _UINT32_MAX:
                _fail("proposal-id-exhausted")
            proposals.append({"id": proposal_id, "name": request["proposal_name"],
                              "equip": deepcopy(equip_list)})
            own_candidate["proposal_list"] = proposals
            trial._response = {"result": 0, "proposal_id": proposal_id}
        elif kind == "equip_plan_rename":
            index = next((i for i, row in enumerate(proposals)
                          if row["id"] == request["proposal_id"]), None)
            if index is None:
                _fail("proposal-not-owned")
            proposals[index]["name"] = request["proposal_name"]
            own_candidate["proposal_list"] = proposals
            trial._response = {"result": 0}
        else:
            index = next((i for i, row in enumerate(proposals)
                          if row["id"] == request["proposal_id"]), None)
            if index is None:
                _fail("proposal-not-owned")
            del proposals[index]
            own_candidate["proposal_list"] = proposals
            trial._response = {"result": 0}

        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict[str, int]]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        self._provider = trial._provider
        self._response = trial._response
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        return []

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
