"""Verify modern newbie v3 transitions before recording permanent receipts.

This adapter only validates one already-replayed transaction and derives its
finite permanent receipt specification. It does not retain history, inspect
existing receipts, register a runtime route, or own task or asset state.
"""
from copy import deepcopy
import json

from . import h07_hero_fragment_exchange as hero_fragments
from . import h09_newbie_v3_data as data
from . import h09_newbie_v3_facts as facts
from . import h09_newbie_v3_tasks as task_rules


_TASK_IDS = frozenset(task_rules.ALL_IDS)
_TASK_KINDS = frozenset(("activate", "claim_sign", "claim_level",
                         "claim_progress", "graduate"))


def _same(left, right):
    try:
        return json.dumps(left, sort_keys=True, separators=(",", ":"), allow_nan=False) == \
            json.dumps(right, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, OverflowError):
        return False


def _fail(code):
    raise ValueError("newbie-v3-receipts-" + code)


def _clean_task_rows(rows, label):
    if type(rows) is not list:
        _fail(label + "-missing")
    # This validates exact row keys, strict native integer types, allowed IDs,
    # duplicate IDs, and current completion flags without creating a task copy.
    task_rules.current_claimed_ids(rows)
    return {row["id"]: row for row in rows}


def _owner_task_rows(owner, projector_type, label):
    if type(owner) is not projector_type or type(getattr(owner, "tasks", None)) is not dict:
        _fail(label + "-invalid")
    rows = []
    for ident in sorted(_TASK_IDS):
        if ident not in owner.tasks:
            continue
        row = owner.tasks[ident]
        if type(row) is not dict or row.get("id") != ident:
            _fail(label + "-row-invalid")
        rows.append(row)
    task_rules.current_claimed_ids(rows)
    return rows


def _strict_ordinals(receipts, allowed, label):
    if (type(receipts) is not list
            or any(type(ident) is not int or ident not in allowed for ident in receipts)
            or len(set(receipts)) != len(receipts)
            or receipts != sorted(receipts)):
        _fail("receipt-list-invalid-" + label)
    return receipts


def _sign_result_allowed(own, ordinal, actual_items):
    configured = data.get_sign_reward(ordinal)
    candidates = [configured]
    hero_id = configured[0]["id"]
    if hero_id not in data.SIGN_HERO_ITEM_IDS:
        return _same(actual_items, configured)
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("sign-own-proof-invalid")
    matches = [row for row in own["hero_info_list"]
               if type(row) is dict and type(row.get("hero_base_info")) is dict
               and row["hero_base_info"].get("id") == hero_id]
    if len(matches) > 1:
        _fail("sign-hero-ownership-duplicate")
    unlocked = False
    if matches:
        flag = matches[0].get("unlock")
        if type(flag) is not int or flag not in (0, 1):
            _fail("sign-hero-unlock-invalid")
        unlocked = flag == 1
    if unlocked:
        rule = hero_fragments.HERO_FRAGMENT_RULES.get(hero_id)
        if type(rule) is not tuple or len(rule) < 3 or type(rule[2]) is not int:
            _fail("sign-fragment-rule-unavailable")
        candidates.append([{"id": rule[2], "num": 18}])
    return any(_same(actual_items, candidate) for candidate in candidates)


def validate_transition(transaction, proof, event_result):
    """Reapply a transaction from detached before-state evidence and verify it."""
    from . import h09_newbie_v3_projector as mode

    mode.validate_intent(transaction)
    if (type(proof) is not dict or not _same(proof.get("transaction"), transaction)
            or type(proof.get("before_projector")) is not mode.Projector
            or type(proof.get("after_projector")) is not mode.Projector
            or type(proof.get("values")) is not dict):
        _fail("proof-invalid")
    values = proof["values"]
    for name in ("before_own", "before_balances", "before_sources",
                 "after_own", "after_balances", "after_sources"):
        if type(values.get("newbie_" + name)) is not dict:
            _fail("economic-proof-missing")

    expected = deepcopy(proof["before_projector"])
    candidate_own = deepcopy(values["newbie_before_own"])
    candidate_balances = dict(values["newbie_before_balances"])
    candidate_sources = dict(values["newbie_before_sources"])
    actual_items = expected.apply(transaction, candidate_own, values,
                                  candidate_balances, candidate_sources)
    if (not _same(expected.__dict__, proof["after_projector"].__dict__)
            or not _same(candidate_own, values["newbie_after_own"])
            or not _same(candidate_balances, values["newbie_after_balances"])
            or not _same(candidate_sources, values["newbie_after_sources"])
            or type(event_result) is not list or not _same(actual_items, event_result)):
        _fail("transition-proof-mismatch")
    return expected


def receipt_specs(transaction, proof, event_result):
    """Return zero or one permanent receipt spec for the verified transaction."""
    expected = validate_transition(transaction, proof, event_result)
    from . import h09_newbie_v3_projector as mode
    from .h07_task_rewards import TaskProjector

    values = proof["values"]
    before = _clean_task_rows(values.get("newbie_before_tasks"), "before-tasks")
    after = _clean_task_rows(values.get("newbie_after_tasks"), "after-tasks")
    context = transaction["request"]["context"]
    main_claimed = task_rules.current_claimed_ids(
        values["newbie_before_tasks"], main_only=True,
    )
    curriculum_claimed = task_rules.current_claimed_ids(values["newbie_before_tasks"])
    offer_claimed = sorted(
        ident for ident in data.OFFER_TASK_IDS
        if ident in before and before[ident]["complete_flag"] == 1
    )
    if (not _same(context.get("main_claimed_ids"), main_claimed)
            or not _same(context.get("curriculum_claimed_ids"), curriculum_claimed)
            or not _same(context.get("offer_claimed_ids"), offer_claimed)):
        _fail("task-context-mismatch")

    user_level = values.get("newbie_before_user_level")
    if (type(user_level) is not int or not 1 <= user_level <= 0xFFFFFFFF
            or user_level != context.get("user_level")):
        _fail("user-level-proof-mismatch")

    before_rows = [before[ident] for ident in sorted(before)]
    actual_after_rows = [after[ident] for ident in sorted(after)]
    wanted_after_rows = task_rules.synchronize(
        expected._state,
        before_rows,
        user_level,
        transaction["timestamp"],
        fresh=expected._fresh,
        lower_bounds=facts.stock_lower_bounds(
            {14009: values["newbie_after_own"]}, user_level,
        ),
    )
    if not _same(wanted_after_rows, actual_after_rows):
        _fail("task-projection-proof-mismatch")

    role_owner = values.get("newbie_final_role_task_owner")
    published_owner = values.get("newbie_final_published_task_owner")
    role_rows = _owner_task_rows(role_owner, TaskProjector, "final-role-task-owner")
    published_rows = _owner_task_rows(
        published_owner, TaskProjector, "final-published-task-owner",
    )
    if not _same(role_rows, published_rows):
        _fail("final-task-owners-disagree")

    wanted_profile = expected._provider_updates.get(32009, values.get(32009))
    if not _same(values.get("newbie_after_profile"), wanted_profile):
        _fail("profile-owner-proof-mismatch")

    action = transaction["request"]["action"]
    effects = expected._effects
    if type(effects) is not dict or effects.get("action") != action:
        _fail("effect-action-mismatch")
    sign_receipts = _strict_ordinals(
        effects.get("sign_receipts"), set(data.SIGN_SLOT_NUMBERS), "sign",
    )
    level_receipts = _strict_ordinals(
        effects.get("level_receipts"), data.LEVEL_TIER_SET, "level",
    )
    point_receipts = _strict_ordinals(
        effects.get("point_receipts"), data.PROGRESS_TIER_ID_SET, "point",
    )
    actual_items = effects.get("items")
    if type(actual_items) is not list or not _same(actual_items, event_result):
        _fail("effect-items-mismatch")

    all_receipts = (sign_receipts, level_receipts, point_receipts)
    if action in ("activate", "graduate"):
        if event_result or transaction["items"] or any(all_receipts) or actual_items:
            _fail("unexpected-no-reward-result")
        return []

    if action not in _TASK_KINDS:
        _fail("action-invalid")
    selected = {
        "claim_sign": (sign_receipts, level_receipts, point_receipts),
        "claim_level": (level_receipts, sign_receipts, point_receipts),
        "claim_progress": (point_receipts, sign_receipts, level_receipts),
    }.get(action)
    if selected is None:
        _fail("action-invalid")
    chosen, other_a, other_b = selected
    if len(chosen) != 1 or other_a or other_b or not event_result:
        _fail("claim-receipt-cardinality-invalid")

    ordinal = chosen[0]
    configured_rewards = {
        "claim_sign": data.get_sign_reward,
        "claim_level": data.get_level_reward,
        "claim_progress": data.get_progress_reward,
    }[action](ordinal)
    if not _same(effects.get("rewards"), configured_rewards):
        _fail("configured-reward-mismatch")
    if action == "claim_sign":
        if not _sign_result_allowed(values["newbie_before_own"], ordinal, event_result):
            _fail("sign-result-not-configured")
    elif not _same(event_result, configured_rewards):
        _fail("configured-result-mismatch")

    state = expected._state
    if type(state) is not dict:
        _fail("state-invalid")
    revision = state.get("revision")
    if type(revision) is not int or revision <= 0:
        _fail("state-revision-invalid")
    if action == "claim_sign":
        if state.get("sign_times") != ordinal:
            _fail("sign-receipt-state-mismatch")
        family, key_prefix = "newbie_v3_sign", "newbie-v3-sign-v1"
    elif action == "claim_level":
        if (transaction["request"]["body"].get("level") != ordinal
                or ordinal not in state.get("claimed_levels", [])):
            _fail("level-receipt-state-mismatch")
        family, key_prefix = "newbie_v3_level", "newbie-v3-level-v1"
    else:
        if (transaction["request"]["body"].get("id") != ordinal
                or ordinal not in state.get("claimed_points", [])):
            _fail("point-receipt-state-mismatch")
        family, key_prefix = "newbie_v3_point", "newbie-v3-point-v1"

    save_id = state.get("save_id")
    if type(save_id) is not str or save_id != context.get("save_id"):
        _fail("save-id-mismatch")
    return [{
        "family": family,
        "key": [key_prefix, save_id, ordinal],
        "input": {
            "save_id": save_id,
            "claim_id": ordinal,
            "revision": revision,
        },
        "result": {"items": deepcopy(event_result)},
    }]


__all__ = ["receipt_specs", "validate_transition"]
