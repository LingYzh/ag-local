"""Typed Human Canteen claim proof verification for SQLite receipt extraction.

No database writes occur here.  Every spec is derived by recomputing the
accepted ``canteen_human_claim`` transition through ``before.preview`` and an
isolated replay clone against the captured/current home context and wallets,
verifying strict exact-type equality and full economic conservation.
"""
from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from v5_server.business import (
    h08_canteen_business as canteen_business,
    h08_canteen_business_rules as v1_rules,
    h09_canteen_human as quantum,
)

RECEIPT_FAMILY = "canteen_human_claim"
TARGET_ARCHITECTURE_ID = 4
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_COIN_39_MAX = 0x7FFFFFFF
_REQUIRED_PROOF_KEYS = frozenset({
    "transaction",
    "before_projector",
    "after_projector",
    "values",
})
_REQUIRED_PROVIDER_KEYS = (58001, 58003, 58169, 10503)
_REQUIRED_CONTEXT_KEYS = (
    "canteen_human_before_own",
    "canteen_human_before_balances",
    "canteen_human_before_sources",
    "canteen_human_after_balances",
    "canteen_human_after_sources",
)


def _fail(code: str) -> None:
    raise ValueError("canteen-human-proof-" + code)


def _uint(value: Any, *, positive: bool = False, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and (value >= 1 if positive else value >= 0) and value <= maximum


def _uint64(value: Any, *, positive: bool = False) -> bool:
    return _uint(value, positive=positive, maximum=_UINT64_MAX)


def _check_value(value: Any, *, allow_int_keys: bool = False) -> None:
    """Reject unsupported Python types and bool-vs-int dict key aliasing."""
    kind = type(value)
    if value is None or kind is bool or kind is int or kind is str:
        return
    if kind is list:
        for item in value:
            _check_value(item, allow_int_keys=allow_int_keys)
        return
    if kind is dict:
        for key, item in value.items():
            key_type = type(key)
            if key_type is not str and not (allow_int_keys and key_type is int):
                _fail("value-type-invalid")
            _check_value(item, allow_int_keys=allow_int_keys)
        return
    _fail("value-type-invalid")


def _canonical_json(value: Any) -> bytes:
    _check_value(value, allow_int_keys=False)
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        _fail("shape-invalid")


def _exact_same(left: Any, right: Any) -> bool:
    """Type-strict deep equality where bool/int and int/str keys never conflate."""
    if type(left) is not type(right):
        return False
    kind = type(left)
    if left is None or kind is bool or kind is int or kind is str:
        return left == right
    if kind is list:
        return len(left) == len(right) and all(_exact_same(a, b) for a, b in zip(left, right))
    if kind is dict:
        if len(left) != len(right):
            return False
        right_typed = {(type(k), k): v for k, v in right.items()}
        for key, value in left.items():
            if type(key) not in (str, int):
                return False
            token = (type(key), key)
            if token not in right_typed or not _exact_same(value, right_typed[token]):
                return False
        return True
    return False


def _single_row(provider: dict, field: str, key: str, value: int, label: str) -> dict:
    rows = provider.get(field)
    if type(rows) is not list:
        _fail(label)
    matches = [row for row in rows if type(row) is dict and row.get(key) == value]
    if len(matches) != 1:
        _fail(label)
    return matches[0]


def _validate_providers(values: dict) -> None:
    for cmd in _REQUIRED_PROVIDER_KEYS:
        if type(values.get(cmd)) is not dict:
            _fail("provider-missing")
    home = values[58001]
    rich = values[58003]
    clock = values[10503]
    _single_row(home, "canteens", "id", TARGET_ARCHITECTURE_ID, "home-provider-invalid")
    if type(home.get("backhome_hero")) is not list or type(home.get("canteen_furnitures")) is not list:
        _fail("home-provider-invalid")
    _single_row(rich, "canteens", "id", TARGET_ARCHITECTURE_ID, "rich-provider-invalid")
    if type(rich.get("food")) is not list:
        _fail("rich-provider-invalid")
    timestamp = clock.get('timestamp')
    if (not _uint(timestamp) or (timestamp == 0 and not (
            values.get(0) == {'fresh_policy_version': 10}
            and _uint(home.get('last_fatigue_update_time'), positive=True)))):
        _fail("clock-provider-invalid")


def _validate_wallet_pair(balances: Any, sources: Any, label: str) -> None:
    if type(balances) is not dict or type(sources) is not dict or balances is sources:
        _fail(label)
    if set((type(k), k) for k in balances) != set((type(k), k) for k in sources):
        _fail(label)
    for item_id, amount in balances.items():
        if not _uint(item_id, positive=True):
            _fail(label)
        source = sources.get(item_id)
        if not _uint(source, positive=True):
            _fail(label)
        limit = _COIN_39_MAX if source == 15009 else _UINT32_MAX
        if not _uint(amount, maximum=limit):
            _fail(label)
    if 39 in sources and sources[39] != 15009:
        _fail(label)


def _food_counts(foods: Any) -> dict[int, int]:
    if type(foods) is not list:
        _fail("foods-invalid")
    counts: dict[int, int] = {}
    for row in foods:
        if (type(row) is not dict or not _uint(row.get("id"), positive=True)
                or row["id"] in counts or not _uint(row.get("num"))
                or not _uint(row.get("proficiency"))):
            _fail("foods-invalid")
        counts[row["id"]] = row["num"]
    return counts


_HUMAN_STATE_KEYS = frozenset({
    "version", "clock", "service_phase", "pending",
    "phases", "bank_phase", "fatigue_carry", "claim_sequence",
})
_HUMAN_STATE_KEYS_WITH_MANUAL = _HUMAN_STATE_KEYS | {"manual"}


def _validate_projector_state(projector: canteen_business.Projector, label: str) -> dict:
    _check_value(projector.__dict__, allow_int_keys=True)
    if getattr(projector, "_active", None) is not True:
        _fail(label)
    if not _uint(getattr(projector, "_accruing", None)):
        _fail(label)
    if not _uint(getattr(projector, "_clock", None), positive=True):
        _fail(label)
    if not _uint(getattr(projector, "_anchor", None), positive=True):
        _fail(label)
    try:
        projector._validate_menu()
    except (AttributeError, TypeError, ValueError):
        _fail(label)
    _food_counts(getattr(projector, "_foods", None))
    careers = getattr(projector, "_careers", None)
    if (type(careers) is not list or len(careers) != 3
            or {r.get("type") for r in careers if type(r) is dict} != {1, 2, 3}
            or any(type(r) is not dict or set(r) != {"type", "hero_id"}
                   or not _uint(r.get("type"), positive=True)
                   or not _uint(r.get("hero_id"), positive=True)
                   for r in careers)):
        _fail(label)
    business = getattr(projector, "_business", None)
    if (type(business) is not dict
            or set(business) != {"earnings", "last_earnings_update_time", "last_receive_earnings_time"}
            or any(not _uint(business.get(k)) for k in business)):
        _fail(label)
    state = getattr(projector, "_human_state", None)
    if (type(state) is not dict
            or (set(state) != _HUMAN_STATE_KEYS and set(state) != _HUMAN_STATE_KEYS_WITH_MANUAL)
            or state.get("version") != 2
            or not _uint(state.get("clock"), positive=True)
            or state["clock"] != projector._clock
            or not _uint(state.get("service_phase"), maximum=quantum.PHYSICAL_Q - 1)
            or not _uint(state.get("bank_phase"), maximum=quantum.INCOME_Q - 1)
            or not _uint64(state.get("claim_sequence"))
            or type(state.get("phases")) is not dict
            or type(state.get("pending")) is not dict
            or type(state.get("fatigue_carry")) is not dict):
        _fail(label)
    if "manual" in state and (type(state["manual"]) is not dict
            or set(state["manual"]) != {"mode"}
            or state["manual"].get("mode") not in {"auto", "manual", "pending"}):
        _fail(label)
    return state


def _expected_ingredient_debits(before: canteen_business.Projector,
                                after: canteen_business.Projector) -> dict[int, int]:
    """Derive exact settled ingredient debits independently from food & phase deltas."""
    before_foods = _food_counts(before._foods)
    after_foods = _food_counts(after._foods)
    if set(before_foods) != set(after_foods):
        _fail("foods-mismatch")
    before_phases = before._human_state["phases"]
    after_phases = after._human_state["phases"]
    menu_ids = {row["food_id"] for row in before._menu}
    recipes = v1_rules.RULES_DOCUMENT["recipes"]
    debits: dict[int, int] = {}
    all_phase_ids = set(before_phases) | set(after_phases)
    for food_id in all_phase_ids:
        if type(food_id) is not int or food_id not in recipes:
            _fail("phase-recipe-invalid")
        b_phase = before_phases.get(food_id)
        a_phase = after_phases.get(food_id)
        if b_phase is None or type(a_phase) is not dict:
            _fail("phase-state-invalid")
        if food_id not in menu_ids:
            if before_foods.get(food_id, 0) != after_foods.get(food_id, 0) or not _exact_same(b_phase, a_phase):
                _fail("unlisted-phase-mutation")
            continue
        b_units = before_foods[food_id] * quantum.PHYSICAL_Q + b_phase["cooked"]
        a_units = after_foods[food_id] * quantum.PHYSICAL_Q + a_phase["cooked"]
        if a_units < b_units:
            _fail("cooked-regression")
        delta_work = a_units - b_units
        for iid, qty in recipes[food_id]["ingredients"].items():
            before_ing = b_phase["ingredients"][iid]
            after_ing = a_phase["ingredients"][iid]
            used, rem = divmod(before_ing + qty * delta_work, quantum.PHYSICAL_Q)
            if rem != after_ing:
                _fail("ingredient-phase-mismatch")
            if used:
                debits[iid] = debits.get(iid, 0) + used
    for food_id, count in before_foods.items():
        if food_id not in all_phase_ids and after_foods[food_id] != count:
            _fail("unexpected-food-mutation")
    return debits


def receipt_specs(transaction: dict, proof: dict, event_result: list) -> list[dict[str, Any]]:
    """Return strict `{family, key, input, result}` specs for one ``canteen_human_claim``."""
    _check_value(transaction, allow_int_keys=False)
    try:
        canteen_business.validate_intent(transaction)
    except ValueError:
        _fail("intent-invalid")
    if (transaction.get("kind") != RECEIPT_FAMILY
            or transaction.get("target_id") != TARGET_ARCHITECTURE_ID):
        _fail("kind-or-target-invalid")
    request = transaction["request"]
    if (set(request) != {"architecture_id", "claim_sequence"}
            or request.get("architecture_id") != TARGET_ARCHITECTURE_ID
            or not _uint64(request.get("claim_sequence"))):
        _fail("request-invalid")

    if type(proof) is not dict or not _REQUIRED_PROOF_KEYS.issubset(proof):
        _fail("typed-transition-invalid")
    _check_value(proof.get("transaction"), allow_int_keys=False)
    if (not _exact_same(proof.get("transaction"), transaction)
            or _canonical_json(proof["transaction"]) != _canonical_json(transaction)):
        _fail("transaction-mismatch")

    before = proof.get("before_projector")
    after = proof.get("after_projector")
    values = proof.get("values")
    if (type(before) is not canteen_business.Projector
            or type(after) is not canteen_business.Projector
            or before is after
            or type(values) is not dict):
        _fail("typed-transition-invalid")

    if type(event_result) is not list or event_result != []:
        _fail("event-result-invalid")

    _validate_providers(values)
    for key in _REQUIRED_CONTEXT_KEYS:
        if type(values.get(key)) is not dict:
            _fail("economic-context-missing")

    before_own = values["canteen_human_before_own"]
    before_balances = values["canteen_human_before_balances"]
    before_sources = values["canteen_human_before_sources"]
    after_balances = values["canteen_human_after_balances"]
    after_sources = values["canteen_human_after_sources"]
    _check_value(before_own, allow_int_keys=False)
    _validate_wallet_pair(before_balances, before_sources, "before-wallet-invalid")
    _validate_wallet_pair(after_balances, after_sources, "after-wallet-invalid")

    before_state = _validate_projector_state(before, "before-state-invalid")
    after_state = _validate_projector_state(after, "after-state-invalid")
    if after._changed is not True or after._operation_changed is not True:
        _fail("after-state-invalid")

    req_seq = request["claim_sequence"]
    if (req_seq >= _UINT64_MAX
            or type(before_state["claim_sequence"]) is not int
            or before_state["claim_sequence"] != req_seq
            or type(after_state["claim_sequence"]) is not int
            or after_state["claim_sequence"] != req_seq + 1):
        _fail("claim-sequence-mismatch")

    try:
        expected, preview_rewards = before.preview(
            deepcopy(transaction),
            deepcopy(before_own),
            deepcopy(values),
            deepcopy(before_balances),
            deepcopy(before_sources),
        )
        replay_bal = deepcopy(before_balances)
        replay_src = deepcopy(before_sources)
        replay_trial = deepcopy(before)
        apply_rewards = replay_trial.apply(
            deepcopy(transaction),
            deepcopy(before_own),
            deepcopy(values),
            replay_bal,
            replay_src,
        )
    except (KeyError, TypeError, ValueError):
        _fail("preview-rejected")

    if preview_rewards != [] or apply_rewards != []:
        _fail("economic-result-mismatch")
    if (not _exact_same(replay_trial.__dict__, expected.__dict__)
            or not _exact_same(expected.__dict__, after.__dict__)):
        _fail("transition-mismatch")

    response = expected._response
    if type(response) is not dict or set(response) != {"result", "earnings"}:
        _fail("response-invalid")
    amount = response.get("earnings")
    if (type(response.get("result")) is not int or response.get("result") != 0
            or not _uint(amount, positive=True, maximum=_COIN_39_MAX)):
        _fail("amount-invalid")

    expected_state = expected._human_state
    if (expected._business["earnings"] != 0
            or expected._business["last_receive_earnings_time"] != transaction["timestamp"]
            or expected._accruing != before._accruing + amount
            or expected_state["claim_sequence"] != req_seq + 1):
        _fail("business-poststate-mismatch")

    if not _exact_same(replay_bal, after_balances) or not _exact_same(replay_src, after_sources):
        _fail("wallet-transition-mismatch")

    wallet_before = before_balances.get(39, 0)
    wallet_after = after_balances.get(39)
    if (after_sources.get(39) != 15009 or not _uint(wallet_after, maximum=_COIN_39_MAX)
            or wallet_after != wallet_before + amount
            or expected._response_wallet != wallet_after):
        _fail("coin39-mismatch")

    debits = _expected_ingredient_debits(before, expected)
    for item_id in set(before_balances) | set(after_balances) | set(debits):
        if item_id == 39:
            continue
        if after_sources.get(item_id) != before_sources.get(item_id):
            _fail("wallet-source-mismatch")
        delta = before_balances.get(item_id, 0) - after_balances.get(item_id, 0)
        if delta != debits.get(item_id, 0):
            _fail("ingredient-debit-mismatch")

    spec = {
        "family": RECEIPT_FAMILY,
        "key": [RECEIPT_FAMILY, TARGET_ARCHITECTURE_ID, req_seq],
        "input": {
            "architecture_id": TARGET_ARCHITECTURE_ID,
            "claim_sequence": req_seq,
            "before_clock": before_state["clock"],
            "after_clock": expected_state["clock"],
            "timestamp": transaction["timestamp"],
        },
        "result": {
            "response": deepcopy(response),
            "earnings": amount,
            "currency_id": 39,
            "wallet_before": wallet_before,
            "wallet_after": wallet_after,
            "items": [],
        },
    }
    _canonical_json(spec)
    return [spec]
