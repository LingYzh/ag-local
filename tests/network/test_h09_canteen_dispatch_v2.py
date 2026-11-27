import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from v5_server.business import h08_canteen_claim as canteen
from v5_server.business import h09_dorm_skill_effects as native
from v5_server.business import h09_receipts

spec = importlib.util.spec_from_file_location(
    "canteen_claim_fixtures", ROOT / "tests/network/test_h08_canteen_claim.py",
)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def setup(levels=None):
    levels = levels or {}
    values = fixture.values_from_fixture()
    provider = values[58001]
    provider["canteens"][0]["careers"] = []
    provider["dorm"] = []
    provider["canteens"][0]["entrust"] = copy.deepcopy(provider["canteens"][0]["entrust"])
    for task in provider["canteens"][0]["entrust"]:
        task.update(hero_list=[], start_time=0, duration=0)
    values[58169] = {"hero_pos_list": []}
    for row in provider["backhome_hero"]:
        row["fatigue"] = 140
        if row["hero_id"] == 1037:
            row["hero_id"] = 1137
    if not any(row["hero_id"] == 1166 for row in provider["backhome_hero"]):
        provider["backhome_hero"].append(
            {"hero_id": 1166, "archives_id": 1066, "fatigue": 140},
        )
    own = {"hero_info_list": [
        {"hero_base_info": {"id": row["hero_id"],
                             "level": levels.get(row["hero_id"], 80)},
         "unlock": 1}
        for row in provider["backhome_hero"]
    ]}
    values[14009] = copy.deepcopy(own)
    return values, own


def dispatch_tx(values, hero_ids, *, pos=1, duration=480, now=None):
    now = fixture.FIXTURE["claim_timestamp"] if now is None else now
    return canteen.make_transaction_from_seed(
        58102,
        {"architecture_id": 4, "pos": pos, "hero_list": hero_ids,
         "duration": duration},
        now,
        values,
    )


class CanteenDispatchV2Tests(unittest.TestCase):
    def test_contextual_factories_emit_v2_and_pure_factory_keeps_legacy_kind(self):
        values, _own = setup()
        now = fixture.FIXTURE["claim_timestamp"]
        request = {"architecture_id": 4, "pos": 1,
                   "hero_list": [1038], "duration": 480}
        contextual = canteen.make_transaction_from_seed(58102, request, now, values)
        self.assertEqual(contextual["kind"], "canteen_task_dispatch_v2")
        self.assertEqual(canteen.transaction(request, now)["kind"],
                         "canteen_task_dispatch")
        self.assertEqual(canteen.make_transaction(58102, request, now)["kind"],
                         "canteen_task_dispatch")
        batch = canteen.make_transaction_from_seed(58100, {
            "architecture_id": 4,
            "entrust_list": [
                {"pos": 1, "hero_list": [1038], "duration": 480},
                {"pos": 2, "hero_list": [1139], "duration": 480},
            ],
        }, now, values)
        self.assertEqual(batch["kind"], "canteen_task_batch_dispatch_v2")
        self.assertEqual(canteen.batch_transaction({
            "architecture_id": 4,
            "entrust_list": [
                {"pos": 1, "hero_list": [1038], "duration": 480},
                {"pos": 2, "hero_list": [1139], "duration": 480},
            ],
        }, now)["kind"], "canteen_task_batch_dispatch")
        self.assertEqual(canteen.RPC_SPECS[58102][0], "canteen_task_dispatch_v2")
        self.assertEqual(canteen.RPC_SPECS[58100][0], "canteen_task_batch_dispatch_v2")
        self.assertEqual(canteen.RPC_SPECS[58102][3:],
                         ({"architecture_id", "pos", "hero_list", "duration"},
                          {"hero_list"}))
        self.assertEqual(canteen.RPC_SPECS[58100][3:],
                         ({"architecture_id", "entrust_list"}, {"entrust_list"}))
        self.assertIn("canteen_task_dispatch_v2", canteen.TRANSACTION_KINDS)
        self.assertIn("canteen_task_batch_dispatch_v2", canteen.TRANSACTION_KINDS)
        self.assertEqual(canteen.allowed_targets(values)["canteen_task_dispatch_v2"], {4})
        forged = copy.deepcopy(contextual)
        forged["request"]["skill_snapshot"] = {}
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            canteen.validate_intent(forged)
        self.assertEqual(h09_receipts._role_kind_classification(
            "canteen_task_dispatch_v2",
        )[0], "no_receipt")
        self.assertEqual(h09_receipts._role_kind_classification(
            "canteen_task_batch_dispatch_v2",
        )[0], "no_receipt")

    def test_exact_form_40_70_gates_and_type10_cost_shares(self):
        self.assertEqual(native.active_skills(1137, 39, job_type=3), ())
        self.assertEqual(native.active_skills(1137, 40, job_type=3), (121,))
        self.assertEqual(native.active_skills(1137, 70, job_type=3), (121, 136))
        other = {"hero_info_list": [
            {"hero_base_info": {"id": 1037, "level": 100}, "unlock": 1},
        ]}
        no_borrow = canteen._v2_active_skill_snapshot(other, [1137])
        self.assertEqual(no_borrow["selected_form_levels"],
                         [{"hero_id": 1137, "level": 0}])
        self.assertNotIn([1137, 136], no_borrow["active_records"])
        self.assertFalse(any(132 in configured
                             for configured in native.DATA["heroes"].values()))
        values, _own = setup({1137: 70})
        incomplete = copy.deepcopy(values)
        next(hero["hero_base_info"] for hero in incomplete[14009]["hero_info_list"]
             if hero["hero_base_info"]["id"] == 1137).pop("level")
        self.assertIsNone(dispatch_tx(incomplete, [1137]))

        for count, share in ((1, 108), (2, 54), (3, 36)):
            values, own = setup({1137: 70})
            hero_ids = [1137, 1038, 1139][:count]
            tx = dispatch_tx(values, hero_ids)
            self.assertEqual(tx["kind"], "canteen_task_dispatch_v2")
            projector = canteen.Projector(values)
            projector.apply(tx, own, values, {}, {})
            reserve = projector._reserves[(4, 1)]
            snapshot = reserve["skill_snapshot"]
            self.assertEqual(snapshot["cost_reduction_percent"], 10)
            self.assertEqual(snapshot["total_fatigue_cost"], 108)
            self.assertEqual(reserve["amounts"], {hero_id: share for hero_id in hero_ids})
            self.assertEqual(reserve["generation"], {
                "architecture_id": 4, "pos": 1,
                "task_id": values[58001]["canteens"][0]["entrust"][0]["id"],
                "tags": values[58001]["canteens"][0]["entrust"][0]["tags"],
                "start_time": tx["timestamp"], "duration": 480,
                "hero_list": hero_ids,
            })

        values, own = setup({1137: 69})
        projector = canteen.Projector(values)
        projector.apply(dispatch_tx(values, [1137]), own, values, {}, {})
        reserve = projector._reserves[(4, 1)]
        self.assertEqual(reserve["skill_snapshot"]["cost_reduction_percent"], 0)
        self.assertEqual(reserve["amounts"], {1137: 120})

    def test_type8_chance_is_frozen_across_later_level_gain_and_cold_replay(self):
        values, own = setup({1166: 69})
        now = fixture.FIXTURE["claim_timestamp"]
        dispatch = dispatch_tx(values, [1166], now=now)
        projector = canteen.Projector(values)
        projector.apply(dispatch, own, values, {}, {})
        reserve = projector._reserves[(4, 1)]
        snapshot = reserve["skill_snapshot"]
        self.assertNotIn([1166, 134], snapshot["active_records"])
        old_chance = snapshot["success_percent"]
        row = values[58001]["canteens"][0]["entrust"][0]
        upgraded_records = [[1166, skill_id]
                            for skill_id in native.active_skills(1166, 95)]
        upgraded_chance = canteen.success_percent(
            row["id"], row["tags"], [1166], active_records=upgraded_records,
        )
        self.assertIn([1166, 134], upgraded_records)
        self.assertGreater(upgraded_chance, old_chance)

        draw_seed = next(seed for seed in range(50000)
                         if old_chance <= canteen.extra_draw(seed, 4, 1, row["id"])
                         < upgraded_chance)
        draw = canteen.extra_draw(draw_seed, 4, 1, row["id"])
        self.assertGreaterEqual(draw, old_chance)
        after_level = copy.deepcopy(own)
        next(hero["hero_base_info"] for hero in after_level["hero_info_list"]
             if hero["hero_base_info"]["id"] == 1166)["level"] = 95
        due = now + 480 * 60
        claim = fixture.transaction_for([1], now=due, seeds={1: draw_seed})

        before = copy.deepcopy(projector)
        for field, changed in (("id", row["id"] + 1), ("tags", [])):
            forged = copy.deepcopy(before)
            forged._reset_by_room_pos[(4, 1)][field] = changed
            snap = copy.deepcopy(forged.__dict__)
            with self.assertRaisesRegex(ValueError, "reserve-generation-mismatch"):
                forged.apply(claim, own, values, {}, {})
            self.assertEqual(forged.__dict__, snap)
        claim_values = copy.deepcopy(values)
        claim_values[58001] = before.render_into(copy.deepcopy(values))[58001]
        after = copy.deepcopy(before)
        balances, sources = fixture.balances_and_sources(values)
        applied = after.apply(claim, after_level, claim_values, balances, sources)
        result = after._response["extra_reward"][0]
        self.assertEqual(result["extra_reward"], 0)
        self.assertEqual(after._reserves, {})
        with self.assertRaisesRegex(ValueError, "task-not-assigned"):
            after.apply(claim, after_level, claim_values, balances, sources)

        cold = canteen.Projector(values)
        cold.apply(json.loads(json.dumps(dispatch)), own, values, {}, {})
        self.assertEqual(cold.__dict__, before.__dict__)
        cold_after = copy.deepcopy(cold)
        cold_balances, cold_sources = fixture.balances_and_sources(values)
        cold_applied = cold_after.apply(json.loads(json.dumps(claim)), after_level,
                                        claim_values, cold_balances, cold_sources)
        self.assertEqual(cold_applied, applied)
        self.assertEqual(cold_after.__dict__, after.__dict__)

        report = h09_receipts.extract_transaction_batch(
            {"role": [dispatch, claim]},
            role_results={("role", 1): [], ("role", 2): applied},
            event_proofs={("role", 2): {
                "before_projector": before,
                "after_projector": after,
                "values": copy.deepcopy(claim_values),
            }},
        )
        self.assertEqual(report["unsupported"], [])
        receipt = next(item for item in report["receipts"]
                       if item["family"] == "canteen_task_claim")
        self.assertEqual(json.loads(receipt["key"]),
                         ["canteen_task_claim", 4, 1,
                          h09_receipts._digest(
                              claim_values[58001]["canteens"][0]["entrust"][0]
                          )])

    def test_v2_cancel_refunds_actual_reserve_and_batch_failure_rolls_back(self):
        values, own = setup({1137: 70})
        now = fixture.FIXTURE["claim_timestamp"]
        projector = canteen.Projector(values)
        tx = dispatch_tx(values, [1137], now=now)
        projector.apply(tx, own, values, {}, {})
        reserve = copy.deepcopy(projector._reserves[(4, 1)])
        self.assertEqual(reserve["amounts"], {1137: 108})
        current = {row["hero_id"]: row["fatigue"]
                   for row in projector.render_into(copy.deepcopy(values))[58001]["backhome_hero"]}
        self.assertEqual(current[1137], 32)
        projector.apply(canteen.transaction({"architecture_id": 4, "pos": 1}, now + 1),
                        own, values, {}, {})
        restored = {row["hero_id"]: row["fatigue"]
                    for row in projector.render_into(copy.deepcopy(values))[58001]["backhome_hero"]}
        self.assertEqual(restored[1137], 140)
        self.assertEqual(projector._reserves, {})

        values, own = setup({1137: 70})
        next(row for row in values[58001]["backhome_hero"]
             if row["hero_id"] == 1038)["fatigue"] = 10
        tx = canteen.make_transaction_from_seed(58100, {
            "architecture_id": 4,
            "entrust_list": [
                {"pos": 1, "hero_list": [1137], "duration": 480},
                {"pos": 2, "hero_list": [1038], "duration": 480},
            ],
        }, now, values)
        self.assertEqual(tx["kind"], "canteen_task_batch_dispatch_v2")
        projector = canteen.Projector(values)
        before = copy.deepcopy(projector.__dict__)
        with self.assertRaisesRegex(ValueError, "fatigue-insufficient"):
            projector.apply(tx, own, values, {}, {})
        self.assertEqual(projector.__dict__, before)

    def test_legacy_dispatch_remains_fixed_120_and_skill_policy_hash_is_unchanged(self):
        values, own = setup()
        now = fixture.FIXTURE["claim_timestamp"]
        request = {"architecture_id": 4, "pos": 1,
                   "hero_list": [1038], "duration": 480}
        tx = canteen.transaction(request, now)
        self.assertEqual(tx["kind"], "canteen_task_dispatch")
        projector = canteen.Projector(values)
        projector.apply(tx, own, values, {}, {})
        self.assertEqual(projector._reserves[(4, 1)]["amounts"], {1038: 120})
        self.assertNotIn("version", projector._reserves[(4, 1)])
        self.assertEqual(canteen.POLICY_SHA256,
                         "4f4ccbebd4a341f16d80c3c09395a1fc34746c5c98d0df2f53fa3f68080c30de")


if __name__ == "__main__":
    unittest.main()
