"""Authenticated SQL coverage for native high-tier newbie task claims.

The disposable generated account receives a valid modern-newbie owner, a
consistent account level, and already-qualified assignment rows in its fixture
seed. Requests still pass through account authentication, framing, the original
28010/28014 handlers, task/grant projectors, and the SQLite mutation writer.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h07_account_snapshot as account
from v5_server.business import h07_task_rewards as task_rules
from v5_server.business import h08_item_grants
from v5_server.business import h09_newbie_task_data as catalog
from v5_server.business import h09_newbie_v3_tasks as newbie_tasks
from tests.network.test_h09_newbie_v3_sql import (
    _ModernSqlFixture, _modern_factory_namespace, _NOW, _QA_DIR,
)


_TYPE604_PHASE1_C454 = (172128, 172129, 172130, 172131)
_TYPE605_PHASE1_C454 = 172183


class NewbieHighClaimSqlTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(
            dir=_QA_DIR, prefix="newbie-high-claim-",
        )
        self.addCleanup(self.temp.cleanup)

    def _make_fixture(self, name, *, level, ready_ids=(), claimed_ids=()):
        output_dir = Path(self.temp.name) / name
        output_dir.mkdir()
        namespace = _modern_factory_namespace(output_dir, _NOW)
        original_builder = account._build_fresh_save

        def qualified_builder(preset, session_sha256, nickname, skip_prologue,
                              schema_raw, *, policy, now=None):
            built = original_builder(
                preset, session_sha256, nickname, skip_prologue, schema_raw,
                policy=policy, now=now,
            )
            if policy is account.FRESH_POLICY_V11:
                self._qualify_seed(built, namespace["fresh"], level,
                                   ready_ids, claimed_ids)
            return built

        # The same generated-seed boundary is used for validation and cold
        # reconstruction, so simulated prerequisites survive both.
        builder_patch = patch.object(
            account, "_build_fresh_save", new=qualified_builder,
        )
        builder_patch.start()
        self.addCleanup(builder_patch.stop)

        fixture = _ModernSqlFixture(namespace, skip=True)
        self.addCleanup(fixture.close)
        return fixture

    @staticmethod
    def _qualify_seed(built, fresh_module, level, ready_ids, claimed_ids):
        values = {
            row["command"]: row["values"]
            for row in built["seed"]["records"]
        }
        total_exp = sum(task_rules.USER_LEVEL_EXP[:level - 1])
        if task_rules.level_for_total_exp(total_exp) != level:
            raise AssertionError("fixture experience did not produce requested level")
        values[23009]["total_exp"] = total_exp
        values[12009]["user_level"] = level

        assignments = {
            row["id"]: dict(row)
            for row in values[28001]["assignment_list"]
        }
        for task_id in claimed_ids:
            need = newbie_tasks.TASK_RULES[task_id][1]
            assignments[task_id] = {
                "id": task_id,
                "progress": need,
                "complete_flag": 1,
                "expired_timestamp": 0,
            }
        for task_id in ready_ids:
            need = newbie_tasks.TASK_RULES[task_id][1]
            assignments[task_id] = {
                "id": task_id,
                "progress": need,
                "complete_flag": 0,
                "expired_timestamp": 0,
            }
        values[28001]["assignment_list"] = [
            assignments[task_id] for task_id in sorted(assignments)
        ]

        seed_sha256 = fresh_module.fresh_digest(built["seed"])
        built["navigation"]["seed_sha256"] = seed_sha256
        built["progression"]["seed_sha256"] = seed_sha256
        backhome = built["navigation"].get("backhome_details")
        if type(backhome) is dict:
            backhome["seed_sha256"] = seed_sha256

    @staticmethod
    def _summary_state(fx):
        return {
            "summary": fx.state_summary(),
            "settings": fx.plan._settings_store.snapshot(),
            "balances": deepcopy(fx.plan._sqlite_runtime.role_state["balances"]),
        }

    @staticmethod
    def _projected_balances(fx, settings):
        now = fx.plan._now()
        _day, _days, initial, sources = fx.plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, balances, _sources, _rewards = fx.plan._role_projection(
            now, settings, initial, sources,
        )
        return balances

    @staticmethod
    def _assert_no_state_change(test, fx, before):
        test.assertEqual(NewbieHighClaimSqlTests._summary_state(fx), before)

    def test_native_phase_all_receive_type_zero_claim_is_atomic_and_cold_safe(self):
        for task_id in _TYPE604_PHASE1_C454:
            row = catalog.get_task(task_id, strict=True)
            self.assertEqual((row["type"], row["phase"], row["condition"]),
                             (604, 1, 454))

        fx = self._make_fixture(
            "qualified-604", level=41, ready_ids=_TYPE604_PHASE1_C454,
        )
        fx.open()
        runtime = fx.plan._sqlite_runtime
        self.assertEqual(runtime.role_state["task_projector"].user_level, 41)
        self.assertEqual(runtime.role_state["task_projector"].tasks,
                         runtime.task_state["projector"].tasks)
        self.assertTrue(all(
            runtime.role_state["task_projector"].tasks[task_id]["progress"]
            >= newbie_tasks.TASK_RULES[task_id][1]
            and runtime.role_state["task_projector"].tasks[task_id]["complete_flag"] == 0
            for task_id in _TYPE604_PHASE1_C454
        ))

        # Native NOOB_ADVANCE is sent as type zero with an explicit current-
        # phase list. An empty list must not become a server-side type scan.
        before_empty = self._summary_state(fx)
        empty_reply, empty_frames, _ = fx.call(
            28014, {"id_list": [], "type": 0},
        )
        self.assertEqual(empty_reply["result"], 0)
        self.assertEqual(empty_reply.get("reward_list", []), [])
        self.assertNotIn(17023, [frame.command for frame in empty_frames])
        self._assert_no_state_change(self, fx, before_empty)

        # AssignmentCfg.type is not the RPC batch mode.
        before_wrong_type = self._summary_state(fx)
        wrong_type_reply, _, _ = fx.call(
            28014, {"id_list": list(_TYPE604_PHASE1_C454), "type": 604},
        )
        self.assertEqual(wrong_type_reply["result"], 2)
        self._assert_no_state_change(self, fx, before_wrong_type)

        before_claim = self._summary_state(fx)
        before_wallet = self._projected_balances(fx, before_claim["settings"])
        expected = Counter()
        for task_id in _TYPE604_PHASE1_C454:
            self.assertEqual(h08_item_grants.task_instance_rewards(task_id), [])
            self.assertEqual(h08_item_grants.task_provider_rewards(task_id), [])
            for item_id, amount in newbie_tasks.TASK_RULES[task_id][2]:
                expected[item_id] += amount

        reply, frames, _ = fx.call(
            28014, {"id_list": list(_TYPE604_PHASE1_C454), "type": 0},
        )
        self.assertEqual(reply["result"], 0)
        self.assertIn(28015, [frame.command for frame in frames])
        actual_rewards = Counter()
        for row in reply["reward_list"]:
            actual_rewards[row["id"]] += row["num"]
        self.assertEqual(actual_rewards, expected)

        after_claim = self._summary_state(fx)
        after_wallet = self._projected_balances(fx, after_claim["settings"])
        self.assertEqual(after_claim["settings"]["revision"],
                         before_claim["settings"]["revision"] + 1)
        added_transactions = after_claim["settings"]["role_transactions"][
            len(before_claim["settings"]["role_transactions"]):
        ]
        self.assertEqual(
            [(row["kind"], row["target_id"]) for row in added_transactions],
            [("task_reward", task_id) for task_id in _TYPE604_PHASE1_C454],
        )
        self.assertEqual(
            {item: after_wallet.get(item, 0) - before_wallet.get(item, 0)
             for item in set(before_wallet) | set(after_wallet)
             if after_wallet.get(item, 0) != before_wallet.get(item, 0)},
            dict(expected),
        )
        for task_id in _TYPE604_PHASE1_C454:
            self.assertEqual(after_claim["summary"]["role_tasks"][task_id]["complete_flag"], 1)
            self.assertEqual(after_claim["summary"]["published_tasks"][task_id]["complete_flag"], 1)

        before_receipt_keys = {row[0] for row in before_claim["summary"]["receipts"]}
        task_receipts = [
            row for row in after_claim["summary"]["receipts"]
            if row[0] not in before_receipt_keys and row[1] == "task_reward_permanent"
        ]
        self.assertEqual(len(task_receipts), len(_TYPE604_PHASE1_C454))

        # The scalar path stays harmless after the batch has claimed the row.
        before_scalar_retry = self._summary_state(fx)
        scalar_reply, scalar_frames, _ = fx.call(
            28010, {"id": _TYPE604_PHASE1_C454[0]},
        )
        self.assertEqual(scalar_reply["result"], 0)
        self.assertEqual(scalar_reply.get("reward_list", []), [])
        self.assertNotIn(17023, [frame.command for frame in scalar_frames])
        self._assert_no_state_change(self, fx, before_scalar_retry)

        fx.cold()
        after_cold = self._summary_state(fx)
        for field in ("role_tasks", "published_tasks", "receipts", "item_inventory",
                      "material_inventory", "newbie"):
            self.assertEqual(after_cold["summary"][field],
                             after_claim["summary"][field], field)
        self.assertEqual(after_cold["balances"], after_claim["balances"])
        self.assertEqual(after_cold["settings"]["role_transactions"],
                         after_claim["settings"]["role_transactions"])

        # A cold retry cannot grant or receipt the same explicit batch twice.
        before_batch_retry = self._summary_state(fx)
        retry, retry_frames, _ = fx.call(
            28014, {"id_list": list(_TYPE604_PHASE1_C454), "type": 0},
        )
        self.assertEqual(retry["result"], 2)
        self.assertNotIn(17023, [frame.command for frame in retry_frames])
        self._assert_no_state_change(self, fx, before_batch_retry)

    def test_high_tier_batch_rejects_below_level_via_rpc(self):
        fx = self._make_fixture(
            "level-40-604", level=40, ready_ids=_TYPE604_PHASE1_C454,
        )
        fx.open()
        before = self._summary_state(fx)
        reply, frames, _ = fx.call(
            28014, {"id_list": list(_TYPE604_PHASE1_C454), "type": 0},
        )
        self.assertEqual(reply["result"], 2)
        self.assertNotIn(17023, [frame.command for frame in frames])
        self._assert_no_state_change(self, fx, before)

    def test_next_advanced_batch_rejects_until_every_previous_type_is_claimed(self):
        type604_ids = tuple(
            task_id for task_id, rule in newbie_tasks.TASK_RULES.items()
            if rule[0] == 604
        )
        incomplete = type604_ids[-1]
        prior_claims = tuple(task_id for task_id in type604_ids if task_id != incomplete)
        fx = self._make_fixture(
            "incomplete-604-before-605", level=60,
            ready_ids=(_TYPE605_PHASE1_C454,), claimed_ids=prior_claims,
        )
        fx.open()
        self.assertTrue(all(
            fx.plan._sqlite_runtime.role_state["task_projector"].tasks[task_id]["complete_flag"] == 1
            for task_id in prior_claims
        ))
        self.assertEqual(
            fx.plan._sqlite_runtime.role_state["task_projector"].tasks[incomplete]["complete_flag"],
            0,
        )
        before = self._summary_state(fx)
        reply, frames, _ = fx.call(
            28014, {"id_list": [_TYPE605_PHASE1_C454], "type": 0},
        )
        self.assertEqual(reply["result"], 2)
        self.assertNotIn(17023, [frame.command for frame in frames])
        self._assert_no_state_change(self, fx, before)


if __name__ == "__main__":
    import unittest

    unittest.main()
