from __future__ import annotations

import ast
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_task_reward_rpc import _NOW
from test_h08_newbie_level_rewards import _fixture
from v5_server.business import (
    h08_newbie_level_reward_rules as level_rules,
    h08_newbie_level_rewards as level_rewards,
    h09_newbie_lifecycle as lifecycle,
    h09_newbie_sign,
    h09_newbie_task_data as task_data,
    h09_state_schema,
)


def _full_recharge_state() -> dict:
    return {
        "first_recharge_reward": {
            "first_gear_recharge_reward": 1,
            "second_gear_recharge_flag": True,
            "now_sign_times": 2,
            "last_sign_timestamp": _NOW - 50,
            "is_new_recharge_6": False,
            "is_new_recharge_18": True,
        },
        "first_monthly_card_reward": {
            "flag": True,
            "role_reward_flag": False,
            "sign_reward_flag": True,
            "sign_times": 3,
            "is_new_tag_role_reward": False,
            "is_new_tag_sign_reward": True,
        },
        "first_battlepass_reward": {
            "first_battlepass_reward": 2,
            "is_new_battlepass_reward": True,
        },
    }


class H09NewbieLifecycleTests(unittest.TestCase):
    def test_contract_hashes_and_pure_module_imports(self):
        self.assertEqual(
            lifecycle.RULES_DOCUMENT["native_catalog_data_sha"],
            task_data.DATA_SHA,
        )
        self.assertEqual(
            lifecycle.RULES_DOCUMENT["native_catalog_bundle_sha256"],
            task_data.SOURCE_BUNDLE_SHA256,
        )
        self.assertEqual(
            set(lifecycle.RULES_DOCUMENT["native_catalog_source_pins"]),
            {entry["asset_name"] for entry in task_data.SOURCE_PINS},
        )
        self.assertEqual(
            lifecycle.RULES_DOCUMENT["level_reward_rules_sha256"],
            level_rules.RULES_SHA256,
        )
        self.assertEqual(
            lifecycle.RULES_DOCUMENT["level_reward_schema_sha256"],
            level_rules.SCHEMA_SHA256,
        )
        self.assertEqual(
            lifecycle.RULES_DOCUMENT["newbie_sign_rules_sha256"],
            h09_newbie_sign.RULES_SHA256,
        )
        self.assertEqual(lifecycle.RULES_DOCUMENT["durable_anchor_source"], "TaskProjector.anchor_only")
        self.assertFalse(lifecycle.RULES_DOCUMENT["modern_59011_emitted"])

        source_path = ROOT / "v5_server" / "business" / "h09_newbie_lifecycle.py"
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        forbidden = {"time", "datetime", "sqlite3", "random", "os", "pathlib"}
        self.assertTrue(imported.isdisjoint(forbidden), imported & forbidden)

    def test_fresh_activation_and_recovery_from_persisted_anchor_only(self):
        anchor = _NOW - 500
        for is_completed in (0, 1):
            for base in (
                {"is_completed": is_completed},
                {"is_completed": is_completed, "trigger_time": 0},
            ):
                with self.subTest(is_completed=is_completed, had_zero=("trigger_time" in base)):
                    out = lifecycle.activation_overlay(base, anchor, fresh=True)
                    self.assertEqual(out["trigger_time"], anchor)
                    self.assertEqual(out["is_completed"], is_completed)
                    self.assertNotIn("newbie_sign", out)
                    self.assertNotIn("newbie_level_reward", out)
                    self.assertNotIn("newbie_recharge_reward", out)
                    self.assertNotIn("trigger_time" if "trigger_time" not in base else "__none__",
                                     base if "trigger_time" not in base else {})

        # Missing anchor never guesses from now or seed time.
        for base in ({"is_completed": 0}, {"is_completed": 1, "trigger_time": 0}):
            out = lifecycle.activation_overlay(base, None, fresh=True)
            self.assertEqual(out, base)
            self.assertIsNot(out, base)

    def test_preserves_existing_trigger_expired_window_siblings_and_completed(self):
        expired_trigger = _NOW - level_rules.NEWBIE_WINDOW_SECONDS - 10_000
        full_provider = {
            "is_completed": 1,
            "trigger_time": expired_trigger,
            "newbie_sign": {"now_sign_times": 5, "last_sign_timestamp": _NOW - 1000},
            "newbie_level_reward": {"received_level_list": [20, 30], "extra_marker": 9},
            "newbie_recharge_reward": _full_recharge_state(),
            "unrelated_marker": 404,
        }
        snapshot = deepcopy(full_provider)

        # Existing positive trigger (even expired) is never overwritten or reopened.
        out = lifecycle.activation_overlay(full_provider, _NOW, fresh=True)
        self.assertEqual(out, snapshot)
        self.assertEqual(full_provider, snapshot)
        out["newbie_level_reward"]["received_level_list"].append(40)
        out["newbie_recharge_reward"]["first_recharge_reward"]["now_sign_times"] = 99
        self.assertEqual(full_provider, snapshot)

        # Completed / closed activities (>= 2) do not activate even with missing or 0 trigger.
        for completed in (2, 3, lifecycle.MAX_UINT32):
            for base_trigger in (None, 0):
                provider = {
                    "is_completed": completed,
                    "newbie_sign": {"now_sign_times": 2, "last_sign_timestamp": _NOW - 200},
                    "newbie_level_reward": {"received_level_list": [20]},
                    "newbie_recharge_reward": {
                        "first_recharge_reward": {"first_gear_recharge_reward": 1, "is_new_recharge_6": False},
                    },
                }
                if base_trigger is not None:
                    provider["trigger_time"] = base_trigger
                before = deepcopy(provider)
                out_completed = lifecycle.activation_overlay(provider, _NOW, fresh=True)
                self.assertEqual(out_completed, before)
                self.assertIsNot(out_completed, provider)

    def test_non_fresh_never_backfills_and_preserves_partial_siblings(self):
        provider = {
            "is_completed": 0,
            "newbie_sign": {"now_sign_times": 1, "last_sign_timestamp": _NOW - 300},
            "newbie_level_reward": {},
            "newbie_recharge_reward": {
                "first_monthly_card_reward": {"flag": True, "sign_times": 2},
            },
        }
        before = deepcopy(provider)

        out_default = lifecycle.activation_overlay(provider, _NOW - 10)
        out_non_fresh = lifecycle.activation_overlay(provider, _NOW - 10, fresh=False)
        self.assertEqual(out_default, before)
        self.assertEqual(out_non_fresh, before)
        self.assertNotIn("trigger_time", out_non_fresh)
        self.assertNotIn("received_level_list", out_non_fresh["newbie_level_reward"])

    def test_strict_validation_rejects_invalid_uint_bool_and_nested_fields(self):
        valid_min = {"is_completed": 0}
        # Invalid provider / fresh / anchor.
        for bad_provider in (None, [], "59001", 123):
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(bad_provider, _NOW, fresh=True)  # type: ignore[arg-type]
        for bad_fresh in (0, 1, None, "true"):
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(valid_min, _NOW, fresh=bad_fresh)  # type: ignore[arg-type]
        for bad_anchor in (0, -1, False, True, lifecycle.MAX_UINT32 + 1, 1.5, "100"):
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(valid_min, bad_anchor, fresh=True)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(valid_min, bad_anchor, fresh=False)  # type: ignore[arg-type]

        # Invalid is_completed or trigger_time (even when fresh=False).
        for bad_completed in (None, -1, False, True, lifecycle.MAX_UINT32 + 1, "0", 1.0):
            bad = {"is_completed": bad_completed}
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(bad, _NOW, fresh=True)
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(bad, None, fresh=False)

        for bad_trigger in (None, -1, False, True, lifecycle.MAX_UINT32 + 1, "123", 1.5):
            bad = {"is_completed": 0, "trigger_time": bad_trigger}
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(bad, _NOW, fresh=True)
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(bad, None, fresh=False)

        # Invalid nested newbie_sign, newbie_level_reward, newbie_recharge_reward.
        invalid_providers = (
            {"is_completed": 0, "newbie_sign": []},
            {"is_completed": 0, "newbie_sign": {"now_sign_times": True, "last_sign_timestamp": 0}},
            {"is_completed": 0, "newbie_sign": {"now_sign_times": 1}},
            {"is_completed": 0, "newbie_level_reward": "bad"},
            {"is_completed": 0, "newbie_level_reward": {"received_level_list": None}},
            {"is_completed": 0, "newbie_level_reward": {"received_level_list": [True]}},
            {"is_completed": 0, "newbie_level_reward": {"received_level_list": [0] * 257}},
            {"is_completed": 0, "newbie_recharge_reward": []},
            {"is_completed": 0, "newbie_recharge_reward": {"first_recharge_reward": "bad"}},
            {
                "is_completed": 0,
                "newbie_recharge_reward": {"first_recharge_reward": {"second_gear_recharge_flag": 1}},
            },
            {
                "is_completed": 0,
                "newbie_recharge_reward": {"first_monthly_card_reward": {"sign_times": False}},
            },
            {
                "is_completed": 0,
                "newbie_recharge_reward": {"first_battlepass_reward": {"is_new_battlepass_reward": 0}},
            },
        )
        for bad_provider in invalid_providers:
            with self.assertRaises(ValueError):
                lifecycle.activation_overlay(bad_provider, _NOW, fresh=True)

    def test_level_owner_preview_merges_sibling_updates_and_guards_received_levels(self):
        self.assertEqual(level_rewards.REPLAY_KEY, "h08_newbie_level_rewards")
        self.assertIn("ownership_policy", level_rewards.RULES_DOCUMENT)
        self.assertEqual(
            set(h09_state_schema.CONTRACTS["v5_server.business.h08_newbie_level_rewards.Projector"][0]),
            {
                "_grant_notifications",
                "_notifications",
                "_provider",
                "_provider_updates",
                "_received_levels",
                "_response",
                "_touched",
            },
        )

        # Unclaimed projector initialized without trigger_time sees overlaid trigger_time in incoming values.
        base_values = _fixture(trigger_time=0)
        del base_values[59001]["trigger_time"]
        untouched = level_rewards.Projector(base_values)
        tx20 = level_rewards.make_transaction(59004, {"level": 20}, _NOW)
        with self.assertRaisesRegex(ValueError, "newbie-window-closed"):
            untouched.preview(tx20, base_values[14009], base_values)

        overlaid_values = deepcopy(base_values)
        overlaid_values[59001] = lifecycle.activation_overlay(
            overlaid_values[59001], _NOW - 500, fresh=True,
        )
        before_overlaid = deepcopy(overlaid_values)
        trial20, _, _, _ = untouched.preview(tx20, overlaid_values[14009], overlaid_values)
        self.assertEqual(trial20._received_levels, [20])
        self.assertEqual(overlaid_values, before_overlaid)

        # Real claim for level 20 against seed_values.
        seed_values = _fixture(trigger_time=_NOW - 500)
        seed_snapshot = deepcopy(seed_values)
        balances, sources = {2: 10, 40202: 3}, {2: 15009, 40202: 17009}
        projector = level_rewards.Projector(seed_values)
        rewards20 = projector.apply(tx20, seed_values[14009], seed_values, balances, sources)
        self.assertEqual(rewards20, [{"id": 11084, "num": 12}])
        self.assertEqual(projector._received_levels, [20])

        # Incoming 59001 updated by sign/paid/trigger owners (missing [20] in incoming!).
        incoming_values = deepcopy(seed_snapshot)
        incoming_values[59001]["trigger_time"] = _NOW - 400
        incoming_values[59001]["newbie_sign"] = {
            "now_sign_times": 4,
            "last_sign_timestamp": _NOW - 50,
        }
        incoming_values[59001]["newbie_recharge_reward"] = _full_recharge_state()
        incoming_values[59001]["newbie_level_reward"] = {
            "received_level_list": [],
            "unrelated_nested_marker": 505,
        }
        incoming_snapshot = deepcopy(incoming_values)

        # Repeated claim of level 20 must fail on updated incoming, omitted reward node, and original seed.
        incoming_without_level_node = deepcopy(incoming_snapshot)
        del incoming_without_level_node[59001]["newbie_level_reward"]
        for candidate_values in (incoming_values, incoming_without_level_node, seed_snapshot):
            with self.assertRaisesRegex(ValueError, "level-already-claimed"):
                projector.preview(tx20, candidate_values[14009], candidate_values)
        with self.assertRaisesRegex(ValueError, "level-already-claimed"):
            projector.apply(tx20, incoming_values[14009], incoming_values, balances, sources)
        self.assertEqual(incoming_values, incoming_snapshot)
        self.assertEqual(projector._received_levels, [20])

        # Fallback to self._provider when incoming values omits 59001.
        tx30 = level_rewards.make_transaction(59004, {"level": 30}, _NOW)
        values_without_59001 = deepcopy(incoming_values)
        del values_without_59001[59001]
        fallback_trial, _, _, _ = projector.preview(
            tx30, values_without_59001[14009], values_without_59001,
        )
        self.assertEqual(fallback_trial._received_levels, [20, 30])
        self.assertNotIn(59001, values_without_59001)

        # Preview then apply level 30 against incoming_values preserves updated siblings without mutating incoming 59001.
        preview_trial30, _, _, _ = projector.preview(
            tx30, incoming_values[14009], incoming_values,
        )
        self.assertEqual(preview_trial30._received_levels, [20, 30])
        self.assertEqual(incoming_values, incoming_snapshot)

        own_state = deepcopy(incoming_values[14009])
        rewards30 = projector.apply(
            tx30, own_state, incoming_values, balances, sources,
        )
        self.assertEqual(rewards30, [{"id": 11084, "num": 18}])
        self.assertEqual(incoming_values, incoming_snapshot)
        self.assertEqual(projector._received_levels, [20, 30])

        rendered = projector.render_into({59001: deepcopy(incoming_snapshot[59001])})
        self.assertEqual(rendered[59001]["trigger_time"], _NOW - 400)
        self.assertEqual(rendered[59001]["newbie_sign"], incoming_snapshot[59001]["newbie_sign"])
        self.assertEqual(
            rendered[59001]["newbie_recharge_reward"],
            incoming_snapshot[59001]["newbie_recharge_reward"],
        )
        self.assertEqual(rendered[59001]["unrelated_marker"], 404)
        self.assertEqual(
            rendered[59001]["newbie_level_reward"],
            {"received_level_list": [20, 30], "unrelated_nested_marker": 505},
        )


if __name__ == "__main__":
    unittest.main()
