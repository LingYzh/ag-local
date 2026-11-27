"""Typed, replay-verified receipts for manual canteen settlement RPC 58120."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from v5_server.business import (
    h08_canteen_business as canteen,
    h08_canteen_business_rules as rules,
    h09_backhome_skills as skills,
    h09_canteen_human_receipts as human_receipts,
)

RECEIPT_FAMILY = "canteen_manual_settlement"
_QUALITY_PERCENT = {1: 50, 2: 70, 3: 100, 4: 120, 5: 130, 6: 140}
_MASTERY = {1: 0, 2: 1, 3: 2, 4: 0, 5: 0, 6: 0}
_POPULARITY = {1: -10, 2: 0, 3: 10, 4: 30, 5: 35, 6: 40}
_U32 = 0xFFFFFFFF
_U64 = 0xFFFFFFFFFFFFFFFF


def _fail(code: str) -> None:
    raise ValueError("canteen-manual-proof-" + code)


def _uint(value: Any, maximum: int = _U32) -> bool:
    return type(value) is int and 0 <= value <= maximum


def receipt_specs(transaction: dict, proof: dict, event_result: list) -> list[dict[str, Any]]:
    """Verify accepted settlement against exact projector and wallet replay."""
    try:
        canteen.validate_intent(transaction)
    except (TypeError, ValueError):
        _fail("intent-invalid")
    if (transaction.get("kind") != "canteen_human_settlement"
            or transaction.get("target_id") != 4
            or type(proof) is not dict
            or not {"transaction", "before_projector", "after_projector", "values"}.issubset(proof)
            or type(event_result) is not list or event_result != []):
        _fail("transition-invalid")
    if not human_receipts._exact_same(proof["transaction"], transaction):
        _fail("transaction-mismatch")
    before, after, values = proof["before_projector"], proof["after_projector"], proof["values"]
    if (type(before) is not canteen.Projector or type(after) is not canteen.Projector
            or before is after or type(values) is not dict):
        _fail("projector-invalid")
    human_receipts._validate_providers(values)
    needed = (
        "canteen_human_before_own", "canteen_human_before_balances",
        "canteen_human_before_sources", "canteen_human_after_balances",
        "canteen_human_after_sources",
    )
    if any(type(values.get(key)) is not dict for key in needed):
        _fail("context-missing")
    own = values["canteen_human_before_own"]
    before_bal = values["canteen_human_before_balances"]
    before_src = values["canteen_human_before_sources"]
    after_bal = values["canteen_human_after_balances"]
    after_src = values["canteen_human_after_sources"]
    human_receipts._check_value(own)
    human_receipts._validate_wallet_pair(before_bal, before_src, "wallet-before-invalid")
    human_receipts._validate_wallet_pair(after_bal, after_src, "wallet-after-invalid")
    before_state = human_receipts._validate_projector_state(before, "state-before-invalid")
    after_state = human_receipts._validate_projector_state(after, "state-after-invalid")

    request = transaction["request"]
    sequence = request["claim_sequence"]
    before_manual = before_state.get("manual")
    after_manual = after_state.get("manual")
    if (not _uint(sequence, _U64) or sequence >= _U64
            or before_state["claim_sequence"] != sequence
            or after_state["claim_sequence"] != sequence + 1
            or type(before_manual) is not dict or before_manual.get("mode") != "pending"
            or type(after_manual) is not dict or after_manual.get("mode") != "auto"
            or after._changed is not True or after._operation_changed is not True):
        _fail("sequence-or-mode-invalid")

    try:
        expected, reward = before.preview(
            deepcopy(transaction), deepcopy(own), deepcopy(values),
            deepcopy(before_bal), deepcopy(before_src))
        replay_bal, replay_src = deepcopy(before_bal), deepcopy(before_src)
        replay = deepcopy(before)
        replay_reward = replay.apply(deepcopy(transaction), deepcopy(own), deepcopy(values),
                                     replay_bal, replay_src)
    except (KeyError, TypeError, ValueError):
        _fail("preview-rejected")
    if (reward != [] or replay_reward != []
            or not human_receipts._exact_same(expected.__dict__, after.__dict__)
            or not human_receipts._exact_same(replay.__dict__, expected.__dict__)
            or not human_receipts._exact_same(replay_bal, after_bal)
            or not human_receipts._exact_same(replay_src, after_src)):
        _fail("replay-mismatch")

    operations = request["oper_list"]
    if not operations:
        if expected._response != {"result": 0} or expected._response_wallet is not None:
            _fail("empty-result-invalid")
        return []

    recipes = rules.RULES_DOCUMENT["recipes"]
    counts: dict[int, int] = {}
    debits: dict[int, int] = {}
    mastery: dict[int, int] = {}
    weighted: dict[int, dict[str, int]] = {}
    unit_income: dict[int, int] = {}
    popularity = 0
    jobs = {row["type"]: row["hero_id"] for row in before._careers}
    levels = canteen._human_job_levels(own, jobs)
    furniture = values[58001]["canteen_furnitures"]
    menu = {row["food_id"]: row for row in before._menu}
    for operation in operations:
        food_id, quality = operation["food_id"], operation["quality"]
        recipe = recipes[food_id]
        counts[food_id] = counts.get(food_id, 0) + 1
        mastery[food_id] = mastery.get(food_id, 0) + _MASTERY[quality]
        popularity += _POPULARITY[quality]
        coeff = skills.canteen_coefficients(jobs, furniture, recipe, levels=levels)
        group = weighted.setdefault(recipe["cook_type"], {
            "sell": 0, "rise": coeff["price_percent"]})
        if group["rise"] != coeff["price_percent"]:
            _fail("coefficient-mismatch")
        group["sell"] += recipe["sell"] * _QUALITY_PERCENT[quality]
        unit_income[food_id] = recipe["sell"] * (100 + coeff["price_percent"]) // 100
        for item, quantity in recipe["ingredients"].items():
            debits[item] = debits.get(item, 0) + quantity

    amount = sum(group["sell"] * (100 + group["rise"])
                 for group in weighted.values()) // 10000
    if not _uint(amount) or amount <= 0:
        _fail("income-invalid")
    for item in set(before_bal) | set(after_bal):
        delta = before_bal.get(item, 0) - after_bal.get(item, 0)
        if item == 39:
            continue
        if delta != debits.get(item, 0):
            _fail("ingredient-delta-invalid")
    if (after_src.get(39) != 15009
            or after_bal.get(39, 0) - before_bal.get(39, 0) != amount
            or expected._response != {"result": 0}
            or expected._response_wallet != after_bal[39]
            or expected._accruing != before._accruing + amount):
        _fail("currency-delta-invalid")

    after_menu = {row["food_id"]: row for row in after._menu}
    before_foods = {row["id"]: row for row in before._foods}
    after_foods = {row["id"]: row for row in after._foods}
    applied_mastery = {}
    for food_id, row in menu.items():
        updated = after_menu.get(food_id)
        count = counts.get(food_id, 0)
        if (updated is None or updated["sold_num"] != row["sold_num"] + count
                or updated["sell_earnings"] != row["sell_earnings"] + unit_income.get(food_id, 0) * count):
            _fail("menu-delta-invalid")
    for food_id, food in before_foods.items():
        delta = after_foods[food_id]["proficiency"] - food["proficiency"]
        if delta != min(100, food["proficiency"] + mastery.get(food_id, 0)) - food["proficiency"]:
            _fail("proficiency-delta-invalid")
        if delta:
            applied_mastery[food_id] = delta
    before_attractive = human_receipts._single_row(
        before._rich, "canteens", "id", 4, "rich-provider-invalid")["attractive"]
    after_attractive = human_receipts._single_row(
        after._rich, "canteens", "id", 4, "rich-provider-invalid")["attractive"]
    expected_hotness = max(0, before_attractive["dynamic"] + popularity * 50 // 100)
    if (after_attractive.get("dynamic") != expected_hotness
            or after_attractive.get("dynamic_update_time") != transaction["timestamp"]):
        _fail("popularity-delta-invalid")

    family = RECEIPT_FAMILY
    result = {
        "coin": amount,
        "food_counts": [[food_id, count] for food_id, count in sorted(counts.items())],
        "ingredient_debits": [[item, count] for item, count in sorted(debits.items())],
        "proficiency": [[food_id, applied_mastery[food_id]] for food_id in sorted(applied_mastery)],
        "dynamic_popularity": expected_hotness,
    }
    return [{
        "family": family,
        "key": [family, transaction["target_id"], sequence],
        "input": {"architecture_id": transaction["target_id"],
                  "claim_sequence": sequence, "oper_list": deepcopy(operations)},
        "result": result,
    }]
