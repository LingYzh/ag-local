from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_gear_rpc, h07_task_rewards, h08_hall_interaction as hall


_NOW = 1_800_000_000
_PROFILE = {
    "sign": "kept",
    "icon": 50101,
    "sticker_show_info": [{"page_id": 50601, "foreground": 50801,
                            "sticker_display_info": []}],
    "unknown_future_field": {"nested": [1, "preserved"]},
}
_OWN = {"hero_info_list": [{"hero_base_info": {"id": 1095}}]}
_VALUES = {
    32009: _PROFILE,
    14009: _OWN,
}


def _transaction(now=_NOW):
    return hall.make_transaction(32054, {}, now)


def _task_values(row=...):
    assignments = [] if row is ... else [row]
    return {
        28001: {"assignment_list": assignments},
        10503: {"timestamp": _NOW, "next_weekly_refresh_time": _NOW + 100000},
        32009: deepcopy(_PROFILE),
        14009: deepcopy(_OWN),
    }


class H08HallInteractionTests(unittest.TestCase):
    def test_rules_pin_local_task_contract_and_empty_rpc(self):
        self.assertEqual(hall.RPC_SPECS, {
            32054: ("hall_interaction", "p32_pb.cs_32054", "p32_pb.sc_32055", set(), set()),
        })
        self.assertEqual(hall.RULES_DOCUMENT["assignment_cfg"], {
            "source": "qa/h07/current-assets-20261017-b/AssignmentCfg.lua.bytes",
            "sha256": "732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612",
            "task_id": 6013,
            "type": 6,
            "condition": 8,
            "additional_parameter": [0],
            "need": 1,
            "activity_id": 0,
            "reward": [[22, 10], [12, 10]],
        })
        self.assertFalse(hall.RULES_DOCUMENT["local_compatibility"]["official_event_reconstruction"])
        self.assertTrue(hall.RULES_DOCUMENT["local_compatibility"]["oath_total_touch_count_supported"])
        self.assertIn("request.hero_id", hall.RULES_DOCUMENT["local_compatibility"]["actor_capture"])
        self.assertFalse(getattr(hall, "NO_TASK_EFFECT", False))
        self.assertEqual(h07_task_rewards.TASK_RULES[6013], (6, 1, ((22, 10), (12, 10)), 0))

    def test_allowed_target_requires_profile_provider(self):
        self.assertEqual(hall.allowed_targets({}), {"hall_interaction": set()})
        self.assertEqual(hall.allowed_targets({32009: []}), {"hall_interaction": set()})
        self.assertEqual(hall.allowed_targets({32009: {"sign": "x"}}),
                         {"hall_interaction": {1}})

    def test_transaction_is_empty_and_strictly_typed(self):
        transaction = {
            "kind": "hall_interaction",
            "target_id": 1,
            "items": [],
            "timestamp": _NOW,
            "request": {},
        }
        self.assertEqual(_transaction(), transaction)
        for command, request, now in (
            (True, {}, _NOW), (32054, {"extra": 1}, _NOW),
            (32054, [], _NOW), (32054, {}, True), (32054, {}, 0),
        ):
            self.assertIsNone(hall.make_transaction(command, request, now))
        malformed = (
            ("kind", "other"), ("kind", []), ("target_id", True),
            ("timestamp", True), ("items", [{"id": 1}]),
            ("request", {"x": 1}), ("extra", 1),
        )
        for field, value in malformed:
            candidate = deepcopy(transaction)
            candidate[field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    hall.validate_intent(candidate)

    def test_projector_preserves_complete_profile_and_changes_no_other_state(self):
        values = deepcopy(_VALUES)
        own = deepcopy(_OWN)
        balances = {2: 17, 22: 30}
        sources = {2: 15009, 22: 17009}
        before = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources))
        projector = hall.Projector(values)
        transaction = _transaction()

        trial, own_candidate, costs, refunds = projector.preview(
            transaction, own, values,
        )
        rendered = deepcopy(values)
        trial.render_into(rendered)
        self.assertEqual(rendered[32009], _PROFILE)
        self.assertEqual(rendered, values)
        self.assertEqual(own_candidate, own)
        self.assertIsNot(own_candidate, own)
        self.assertEqual((costs, refunds), ({}, {}))

        self.assertEqual(projector.apply(transaction, own, values, balances, sources), [])
        self.assertEqual((values, own, balances, sources), before)
        self.assertEqual(projector.render_into(deepcopy(values))[32009], _PROFILE)
        shared, shared_own, _costs, _refunds = projector.preview(
            transaction, own, values, shared=True,
        )
        self.assertIs(shared_own, own)
        self.assertEqual(shared._provider, _PROFILE)

    def test_task_projector_advances_only_an_existing_eligible_row(self):
        cases = (
            (None, []),
            ((0, 0), [{"id": 6013, "progress": 1, "complete_flag": 0,
                       "expired_timestamp": 0}]),
            ((0, 1), []),
            ((0, 0, _NOW - 1), []),
        )
        for task_state, expected in cases:
            with self.subTest(task_state=task_state):
                if task_state is None:
                    row = ...
                else:
                    progress, flag, *expiry = task_state
                    row = {"id": 6013, "progress": progress, "complete_flag": flag,
                           "expired_timestamp": expiry[0] if expiry else 0}
                values = _task_values(row)
                projector = h07_task_rewards.TaskProjector(values)
                with patch.object(h07_gear_rpc, "module_for_kind", return_value=hall):
                    changed = projector.observe_transaction(_transaction())
                self.assertEqual(changed, expected)
                self.assertEqual(projector.tasks.get(6013),
                                 None if row is ... else {
                                     "id": 6013,
                                     "progress": 1 if expected else row["progress"],
                                     "complete_flag": row["complete_flag"],
                                     "expired_timestamp": row["expired_timestamp"],
                                 })


if __name__ == "__main__":
    unittest.main()
