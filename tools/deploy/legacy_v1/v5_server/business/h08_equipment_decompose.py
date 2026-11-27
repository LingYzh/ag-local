"""Deterministic local projection for current-client equipment decompose 13024."""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_equipment
from v5_server.business import h07_equipment_rules as equipment_rules
from v5_server.business import h08_equipment_decompose_rules as rules


PROVIDER_COMMAND = 13009
TRANSACTION_KINDS = frozenset({"equip_decompose"})
RPC_SPECS = {
    13024: ("equip_decompose", "p13_pb.cs_13024", "p13_pb.sc_13025",
            {"equip_id_list"}, {"equip_id_list"}),
}
DEPENDENCY_PROVIDER_COMMANDS = (14009,)
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = False
RULES_SHA256 = rules.RULES_SHA256
_UINT32_MAX = 0xFFFFFFFF
_EMPTY_ITEMS: list[dict] = []

RULES_DOCUMENT = {
    "source_rules_sha256": rules.RULES_SHA256,
    "transaction_kind": "equip_decompose",
    "provider": "complete 13009 equipment provider; shared projector key 13009",
    "dependencies": [14009],
    "task_effect": "none identified in frozen current-client caller/callback",
    "wire_effect": "17023 absolute inventory + equip deletion before 13025 result/return_mat_list",
    "provider_push": "none; no extra 13009 or 14007 notification",
    "own_state": "preserved byte-for-byte by projection",
    "official_capture": "not claimed; deterministic local compatibility from frozen client code and data",
}
TRANSACTION_RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("equip-decompose-" + code)


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _normalize_equip_ids(value: object) -> list[int]:
    if (type(value) is not list or not 1 <= len(value) <= rules.MAX_SELECTED_EQUIPMENT):
        _fail("equip-list-invalid")
    seen: set[int] = set()
    normalized = []
    for equip_id in value:
        if not _uint(equip_id, minimum=1) or equip_id in seen:
            _fail("equip-id-invalid")
        seen.add(equip_id)
        normalized.append(equip_id)
    return sorted(normalized)


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"equip_id_list"}):
        return None
    try:
        equip_ids = _normalize_equip_ids(request["equip_id_list"])
    except ValueError:
        return None
    return {"equip_id_list": equip_ids}


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "equip_decompose"
            or not _uint(transaction.get("target_id"), minimum=1)
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    normalized = _normalized_request(13024, transaction.get("request"))
    if normalized is None or normalized != transaction["request"]:
        _fail("request-invalid")
    if transaction["target_id"] != normalized["equip_id_list"][0]:
        _fail("target-mismatch")


def validate_transaction(transaction: object) -> None:
    validate_intent(transaction)


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    return {
        "kind": "equip_decompose",
        "target_id": normalized["equip_id_list"][0],
        "items": [],
        "timestamp": now,
        "request": normalized,
    }


def _provider(value: object) -> tuple[dict, list[dict], dict[int, dict]]:
    try:
        rows, by_id = h07_equipment._provider_rows(value)
        return value, rows, by_id
    except ValueError:
        _fail("provider-invalid")


def _equipment_references(own: object) -> tuple[dict[int, tuple[int, int]], set[int]]:
    try:
        heroes = h07_equipment._hero_rows(own)
        hero_references = h07_equipment._equip_references(heroes)
        proposal_references = h07_equipment._proposal_equip_references(own)
    except ValueError:
        _fail("own-equipment-invalid")
    return hero_references, proposal_references


def _is_unlocked(row: dict) -> bool:
    value = row.get("is_lock", False)
    if not (type(value) is bool or _uint(value, maximum=1)):
        _fail("lock-state-invalid")
    return not bool(value)


def _add_refund(totals: dict[int, int], item_id: int, amount: int) -> None:
    if (not _uint(item_id, minimum=1) or item_id not in equipment_rules.ITEM_SOURCES
            or not _uint(amount, minimum=1)):
        _fail("refund-item-invalid")
    updated = totals.get(item_id, 0) + amount
    if updated > _UINT32_MAX:
        _fail("refund-overflow")
    totals[item_id] = updated


def _equipment_refund(row: dict) -> dict[int, int]:
    try:
        config, _level, _cap, owner = h07_equipment._equip_config(row)
    except ValueError:
        _fail("equipment-config-or-state-invalid")
    if owner != 0:
        _fail("equipment-equipped")
    if not _is_unlocked(row):
        _fail("equipment-locked")

    star = config["star"]
    base_exp = equipment_rules.BASE_EXP_BY_STAR.get(star)
    cost_ids = equipment_rules.BREAK_COST_RETURN_COST_IDS_BY_STAR.get(star)
    if type(base_exp) is not int or type(cost_ids) is not tuple:
        _fail("star-refund-config-missing")
    break_level = row.get("now_break_level", 0)
    if not _uint(break_level) or break_level > len(cost_ids):
        _fail("break-refund-config-missing")

    exp = row.get("exp", 0)
    total_exp = (exp * rules.EXP_RETENTION_NUMERATOR //
                 rules.EXP_RETENTION_DENOMINATOR)
    total_exp += rules.BREAK_EXP_RETURN + base_exp
    if not _uint(total_exp):
        _fail("experience-refund-overflow")

    refunds: dict[int, int] = {}
    remaining = total_exp
    for item_id in rules.EXP_ITEM_ORDER:
        unit = equipment_rules.EXP_ITEMS.get(item_id)
        if not _uint(unit, minimum=1):
            _fail("experience-item-config-missing")
        count, remaining = divmod(remaining, unit)
        if count:
            _add_refund(refunds, item_id, count)

    # GetBreakCostReturn indexes the first N frozen return-cost entries, where
    # N is the equipment's actual now_break_level, and adds their item_list.
    for cost_id in cost_ids[:break_level]:
        item_list = equipment_rules.BREAK_COSTS.get(cost_id)
        if type(item_list) is not tuple or not item_list:
            _fail("break-material-config-missing")
        for item_id, amount in item_list:
            _add_refund(refunds, item_id, amount)

    for item_id, amount in rules.STAR_RESOLVE_REWARDS.get(star, ()):
        _add_refund(refunds, item_id, amount)
    return refunds


def _merge_refunds(total: dict[int, int], addition: dict[int, int]) -> None:
    for item_id, amount in addition.items():
        current = total.get(item_id, 0)
        if current + amount > _UINT32_MAX:
            _fail("refund-overflow")
        total[item_id] = current + amount


def _refund_list(refunds: dict[int, int]) -> list[dict[str, int]]:
    return [{"id": item_id, "num": refunds[item_id]}
            for item_id in sorted(refunds) if refunds[item_id] > 0]


def _validate_refund_wallet_row(values: dict, item_id: int, provider_id: int) -> None:
    field_by_provider = {15009: "currency_list", 17009: "material_list"}
    field = field_by_provider.get(provider_id)
    provider = values.get(provider_id)
    if (field is None or type(provider) is not dict
            or type(provider.get(field)) is not list):
        _fail("refund-source-invalid")
    matches = [row for row in provider[field]
               if type(row) is dict and row.get("id") == item_id]
    if len(matches) > 1:
        _fail("inventory-item-duplicate")
    if not matches:
        # The shared absolute-wallet projection can materialize a missing,
        # source-backed currency/material row after the balance is updated.
        return
    row = matches[0]
    if (set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
            or not _uint(row.get("id"), minimum=1)
            or not _uint(row.get("num"))
            or ("time_valid" in row
                and (type(row["time_valid"]) is not int or row["time_valid"] != 0))):
        _fail("inventory-item-not-permanent")


def _validated_selection(
    equip_ids: list[int], by_id: dict[int, dict],
    hero_references: dict[int, tuple[int, int]], proposal_references: set[int],
) -> dict[int, int]:
    total: dict[int, int] = {}
    for equip_id in equip_ids:
        row = by_id.get(equip_id)
        if row is None:
            _fail("equipment-not-owned")
        if equip_id in hero_references:
            _fail("equipment-equipped")
        if equip_id in proposal_references:
            _fail("equipment-in-proposal")
        _merge_refunds(total, _equipment_refund(row))
    return total


def allowed_targets(values: object) -> dict[str, set[int]]:
    # Durable capabilities track ownership, including currently locked/worn
    # items. Eligibility is rechecked against the live projection on every
    # operation; a later unlock/unload must not require rebinding the save.
    result = {"equip_decompose": set()}
    if type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict:
        return result
    try:
        _provider_value, _rows, by_id = _provider(values[PROVIDER_COMMAND])
        result["equip_decompose"].update(by_id)
    except ValueError:
        return {"equip_decompose": set()}
    return result


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _normalized_request(command, request)
    if (normalized is None or type(response) is not dict
            or set(response) != {"result", "return_mat_list"}
            or type(response.get("result")) is not int or response["result"] != 0
            or type(response.get("return_mat_list")) is not list):
        return False
    seen = set()
    prior_id = 0
    for row in response["return_mat_list"]:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), minimum=1)
                or row["id"] not in equipment_rules.ITEM_SOURCES
                or not _uint(row.get("num"), minimum=1)
                or row["id"] in seen or row["id"] <= prior_id):
            return False
        seen.add(row["id"])
        prior_id = row["id"]
    return True


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if _uint(result, minimum=1) else 2
    return {"result": code, "return_mat_list": []}


class Projector:
    """Replay 13024 over the shared full 13009 provider and absolute wallet."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object, *, shared: bool = False):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = provider if shared else deepcopy(provider)
        self._response = {"result": 0, "return_mat_list": []}

    def preview(
        self, transaction: object, own: object, values: object,
        *, shared: bool = False,
    ):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        provider_value = self._provider
        if provider_value is None:
            provider_value = values.get(PROVIDER_COMMAND)
        provider, rows, by_id = _provider(provider_value)
        hero_references, proposal_references = _equipment_references(own)
        equip_ids = transaction["request"]["equip_id_list"]
        refunds = _validated_selection(equip_ids, by_id,
                                       hero_references, proposal_references)
        consumed = set(equip_ids)

        trial = copy(self)
        candidate_provider = dict(provider)
        candidate_provider["equip_list"] = [row for row in rows
                                            if row["equip_id"] not in consumed]
        trial._provider = candidate_provider
        trial._response = {"result": 0, "return_mat_list": _refund_list(refunds)}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, refunds

    @staticmethod
    def _apply_refunds(
        refunds: dict[int, int], values: dict, balances: dict, sources: dict,
    ) -> tuple[dict[int, int], dict[int, int]]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in sorted(refunds.items()):
            provider = equipment_rules.ITEM_SOURCES.get(item_id)
            if (provider is None or not _uint(amount, minimum=1)
                    or type(values.get(provider)) is not dict):
                _fail("refund-source-invalid")
            _validate_refund_wallet_row(values, item_id, provider)
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("inventory-source-missing")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("inventory-value-invalid")
            source = next_sources.get(item_id)
            if item_id in next_balances and source != provider:
                _fail("inventory-source-conflict")
            if item_id not in next_balances and source is not None and source != provider:
                _fail("inventory-source-conflict")
            if current > _UINT32_MAX - amount:
                _fail("inventory-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = provider
        return next_balances, next_sources

    def apply(
        self, transaction: object, own: dict, values: dict,
        balances: dict, sources: dict,
    ) -> list[dict[str, int]]:
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs:
            _fail("unexpected-cost")
        next_balances, next_sources = self._apply_refunds(
            refunds, values, balances, sources,
        )
        self._provider = trial._provider
        self._response = trial._response
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return _refund_list(refunds)

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is None:
            _fail("provider-missing")
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
