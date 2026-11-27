"""Tests for the local-PC newbie-v3 graduation policy wrapper."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import pathlib
import unittest

from v5_server.business import h09_newbie_task_data as task_catalog
from v5_server.business import h09_newbie_v3 as claims
from v5_server.business import h09_newbie_v3_completion as completion
from v5_server.business import h09_newbie_v3_data as data

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
HELPER_PATH = REPO_ROOT / "v5_server" / "business" / "h09_newbie_v3_completion.py"

SAVE_ID = "12345678-1234-4abc-8def-1234567890ab"
TRIGGER_TIME = 1794603600  # UTC+8 05:00, 2026-11-14
CLAIM_TIME = TRIGGER_TIME + 14 * 86400
GRADUATE_TIME = CLAIM_TIME + 1
EXPECTED_EXCLUDED = (160198, 172175, 172176, 172250, 172251, 172252)
EXPECTED_NATIVE_CONDITIONS = {
    160198: 903,
    172175: 902,
    172176: 902,
    172250: 902,
    172251: 902,
    172252: 902,
}


def _json_sha(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _ready_state() -> dict[str, object]:
    state = claims.init(SAVE_ID, TRIGGER_TIME, fresh=True)
    state, _ = claims.activate(state, data.UNLOCK_STAGE_ID, TRIGGER_TIME)

    for day_offset in range(data.SIGN_COUNT):
        state, _ = claims.claim_sign(state, TRIGGER_TIME + day_offset * 86400)

    for level in data.LEVEL_TIERS:
        state, _ = claims.claim_level(state, level, 60, CLAIM_TIME)

    main_ids = list(data.MAIN_TASK_IDS)
    for tier_id in data.PROGRESS_TIER_IDS:
        state, _ = claims.claim_progress(state, tier_id, main_ids, CLAIM_TIME)
    return state


def _captured_with_unknown(state: dict[str, object], field: str) -> dict[str, object]:
    candidate = copy.deepcopy(state)
    candidate["origin"] = "captured"
    if field == "sign_times":
        candidate["sign_times"] = None
        candidate["last_sign_time"] = None
    else:
        candidate[field] = None
    return claims.validate(candidate)


def _raised(call, *args):
    try:
        call(*args)
    except Exception as exc:  # Return exact type and message for parity checks.
        return type(exc), str(exc)
    return None


class NewbieV3CompletionTests(unittest.TestCase):
    def test_exact_exclusions_required_union_and_native_conditions(self) -> None:
        self.assertEqual(type(completion.EXCLUDED_TASK_IDS), tuple)
        self.assertEqual(type(completion.REQUIRED_TASK_IDS), tuple)
        self.assertEqual(completion.EXCLUDED_TASK_IDS, EXPECTED_EXCLUDED)
        self.assertEqual(len(data.CURRICULUM_TASK_IDS), 315)
        self.assertEqual(len(completion.REQUIRED_TASK_IDS), 309)
        self.assertTrue(
            set(completion.EXCLUDED_TASK_IDS).isdisjoint(completion.REQUIRED_TASK_IDS)
        )
        self.assertEqual(
            set(completion.EXCLUDED_TASK_IDS) | set(completion.REQUIRED_TASK_IDS),
            set(data.CURRICULUM_TASK_IDS),
        )
        for task_id, condition in EXPECTED_NATIVE_CONDITIONS.items():
            self.assertEqual(
                task_catalog.get_task(task_id, strict=True)["condition"], condition
            )

        self.assertEqual(
            completion.RULES_DOCUMENT["claims_rules_sha256"],
            "72a43fe4d983ec665b42784db8a90655a98fba48f52d54a98f379249db6dcc8f",
        )
        self.assertEqual(
            completion.RULES_DOCUMENT["data_sha256"], data.DATA_SHA256
        )
        self.assertEqual(
            completion.RULES_DOCUMENT["task_catalog_sha256"],
            task_catalog.DATA_SHA256,
        )
        self.assertEqual(_json_sha(completion.RULES_DOCUMENT), completion.RULES_SHA256)

    def test_309_real_claims_graduate_without_mutating_inputs_or_awarding(self) -> None:
        state = _ready_state()
        task_ids = list(completion.REQUIRED_TASK_IDS)
        state_before = copy.deepcopy(state)
        ids_before = list(task_ids)

        new_state, effect = completion.graduate(state, task_ids, GRADUATE_TIME)

        self.assertEqual(state, state_before)
        self.assertEqual(task_ids, ids_before)
        self.assertEqual(new_state["completed_time"], GRADUATE_TIME - 1)
        self.assertEqual(new_state["last_time"], GRADUATE_TIME)
        self.assertEqual(new_state["revision"], state["revision"] + 1)
        self.assertEqual(set(new_state), claims.STATE_KEYS)
        self.assertEqual(
            effect,
            {
                "action": "graduate",
                "changed": True,
                "rewards": [],
                "sign_receipts": [],
                "level_receipts": [],
                "point_receipts": [],
                "response": None,
            },
        )
        self.assertFalse(claims.is_active(new_state, GRADUATE_TIME))

    def test_missing_any_required_task_is_an_exact_original_noop(self) -> None:
        state = _ready_state()
        task_ids = list(completion.REQUIRED_TASK_IDS[:-1])

        expected = claims.graduate(state, task_ids, GRADUATE_TIME)
        actual = completion.graduate(state, task_ids, GRADUATE_TIME)

        self.assertEqual(actual, expected)
        self.assertFalse(actual[1]["changed"])
        self.assertEqual(actual[0], state)

    def test_readiness_rows_are_not_accepted_as_claimed_ids(self) -> None:
        state = _ready_state()
        ready_rows = [{"id": task_id, "progress": 1} for task_id in completion.REQUIRED_TASK_IDS]

        self.assertEqual(
            _raised(completion.graduate, state, ready_rows, GRADUATE_TIME),
            _raised(claims.graduate, state, ready_rows, GRADUATE_TIME),
        )
        self.assertIsNotNone(
            _raised(completion.graduate, state, ready_rows, GRADUATE_TIME)
        )

    def test_unknown_or_missing_claim_blocks_do_not_graduate(self) -> None:
        ready = _ready_state()
        task_ids = list(completion.REQUIRED_TASK_IDS)

        unknown_sign = _captured_with_unknown(ready, "sign_times")
        unknown_level = _captured_with_unknown(ready, "claimed_levels")
        missing_points = copy.deepcopy(ready)
        missing_points["origin"] = "captured"
        missing_points["claimed_points"] = []
        missing_points = claims.validate(missing_points)

        for candidate in (unknown_sign, unknown_level, missing_points):
            with self.subTest(candidate=candidate["origin"]):
                new_state, effect = completion.graduate(
                    candidate, task_ids, GRADUATE_TIME
                )
                self.assertEqual(new_state, candidate)
                self.assertFalse(effect["changed"])

        invalid_unknown_points = copy.deepcopy(ready)
        invalid_unknown_points["origin"] = "captured"
        invalid_unknown_points["claimed_points"] = None
        self.assertIsNotNone(_raised(claims.validate, invalid_unknown_points))

    def test_original_all_315_behavior_is_exact_and_unchanged(self) -> None:
        ready = _ready_state()
        all_315 = list(data.CURRICULUM_TASK_IDS)
        state_before = copy.deepcopy(ready)
        ids_before = list(all_315)

        self.assertEqual(
            completion.graduate(ready, all_315, GRADUATE_TIME),
            claims.graduate(ready, all_315, GRADUATE_TIME),
        )
        self.assertEqual(ready, state_before)
        self.assertEqual(all_315, ids_before)

        unclaimed = claims.init(SAVE_ID, TRIGGER_TIME, fresh=True)
        unclaimed, _ = claims.activate(unclaimed, data.UNLOCK_STAGE_ID, TRIGGER_TIME)
        self.assertEqual(
            completion.graduate(unclaimed, all_315, TRIGGER_TIME + 1),
            claims.graduate(unclaimed, all_315, TRIGGER_TIME + 1),
        )

        at_trigger = copy.deepcopy(ready)
        at_trigger["last_time"] = TRIGGER_TIME
        at_trigger["last_sign_time"] = TRIGGER_TIME
        at_trigger = claims.validate(at_trigger)
        self.assertEqual(
            _raised(completion.graduate, at_trigger, all_315, TRIGGER_TIME),
            _raised(claims.graduate, at_trigger, all_315, TRIGGER_TIME),
        )

    def test_invalid_inputs_keep_original_validation_semantics(self) -> None:
        state = _ready_state()
        valid_ids = list(completion.REQUIRED_TASK_IDS)
        bad_bool = [*valid_ids[:-1], True]
        bad_duplicate = [*valid_ids[:-1], valid_ids[-2], valid_ids[-1]]
        bad_order = list(reversed(valid_ids))
        cases = (
            (bad_bool, GRADUATE_TIME),
            (bad_duplicate, GRADUATE_TIME),
            (bad_order, GRADUATE_TIME),
            (valid_ids, True),
            (valid_ids, CLAIM_TIME - 1),
        )
        for task_ids, now in cases:
            with self.subTest(task_ids=type(task_ids).__name__, now=repr(now)):
                self.assertEqual(
                    _raised(completion.graduate, state, task_ids, now),
                    _raised(claims.graduate, state, task_ids, now),
                )

    def test_expiry_and_revision_max_preserve_original_noop_rules(self) -> None:
        ready = _ready_state()
        expired_at = data.NOOB_END_TS
        expected = claims.graduate(
            ready, list(completion.REQUIRED_TASK_IDS), expired_at
        )
        actual = completion.graduate(
            ready, list(completion.REQUIRED_TASK_IDS), expired_at
        )
        self.assertEqual(actual, expected)
        self.assertFalse(actual[1]["changed"])

        revision_max = copy.deepcopy(ready)
        revision_max["revision"] = claims.UINT64_MAX
        revision_max = claims.validate(revision_max)
        task_ids = list(completion.REQUIRED_TASK_IDS)
        expected_max = claims.graduate(revision_max, task_ids, GRADUATE_TIME)
        actual_max = completion.graduate(revision_max, task_ids, GRADUATE_TIME)
        self.assertEqual(actual_max, expected_max)
        self.assertFalse(actual_max[1]["changed"])

        all_315 = list(data.CURRICULUM_TASK_IDS)
        self.assertEqual(
            _raised(completion.graduate, revision_max, all_315, GRADUATE_TIME),
            _raised(claims.graduate, revision_max, all_315, GRADUATE_TIME),
        )

    def test_helper_is_pure_and_pins_source_contracts(self) -> None:
        source = HELPER_PATH.read_text("utf-8")
        tree = ast.parse(source, filename=str(HELPER_PATH))
        imports: set[str] = set()
        called_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "v5_server.business":
                    imports.update(f"v5_server.business.{alias.name}" for alias in node.names)
                else:
                    imports.add(node.module)
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    called_names.add(node.func.id)
                elif isinstance(node.func, ast.Attribute):
                    called_names.add(node.func.attr)

        allowed = {
            "__future__",
            "copy",
            "hashlib",
            "json",
            "v5_server.business.h09_newbie_task_data",
            "v5_server.business.h09_newbie_v3",
            "v5_server.business.h09_newbie_v3_data",
        }
        self.assertTrue(imports <= allowed, sorted(imports - allowed))
        self.assertTrue(
            called_names.isdisjoint(
                {"open", "read_bytes", "read_text", "time", "sleep", "random", "randint"}
            )
        )
        self.assertEqual(
            completion.RULES_DOCUMENT["claims_rules_sha256"], claims.RULES_SHA256
        )
        self.assertEqual(completion.RULES_DOCUMENT["data_sha256"], data.DATA_SHA256)
        self.assertEqual(
            completion.RULES_DOCUMENT["task_catalog_sha256"], task_catalog.DATA_SHA256
        )


if __name__ == "__main__":
    unittest.main()
