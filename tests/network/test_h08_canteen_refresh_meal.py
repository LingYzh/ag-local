import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business import h08_canteen_claim as canteen

spec = importlib.util.spec_from_file_location("dispatch_fixture", ROOT / "tests/network/test_h08_canteen_dispatch.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
CAPTURE = json.loads((ROOT / "docs/refactor/validation/h08/canteen-refresh-meal-fixture-20261105.json").read_text(encoding="utf-8"))
NOW = fixture.fixture.FIXTURE["claim_timestamp"]


def setup():
    values, own, balances, sources = fixture.setup()
    values[10503] = {"timestamp": NOW}
    for row in values[58001]["backhome_hero"]:
        row.update(feed_times=0, total_feed_times=5)
    own["archives"] = [{"archive_id": row["archives_id"]} for row in values[58001]["backhome_hero"]]
    return values, own, balances, sources


def apply(projector, tx, own, values, balances, sources):
    return projector.apply(tx, own, values, balances, sources)


class RefreshMealTests(unittest.TestCase):
    def test_single_owned_only_and_fresh_group_skips_locked_directory(self):
        from v5_server.business.h08_backhome_details import fresh_backhome
        own = {'hero_info_list': [{'hero_base_info': {'id': 1084}, 'unlock': 1}],
               'archives': [{'archive_id': 1084}]}
        provider, _detail = fresh_backhome(own, NOW)
        hero = next(row for row in provider['backhome_hero'] if row['archives_id'] == 1084)
        hero['fatigue'] = 100
        values = {0: {'fresh_policy_version': 10}, 10503: {'timestamp': 0}, 58001: provider}
        projector = canteen.Projector(values)
        tx = canteen.make_transaction(58138, {'type': 2, 'hero_id': 1084}, NOW)
        apply(projector, tx, own, values, {}, {})
        self.assertEqual(projector.private_response_dto()['response']['fatigue_list'],
                         [{'archives_id': 1084, 'fatigue': 120}])
        displayed = hero['hero_id']
        self.assertNotEqual(displayed, 1084)
        alternate = canteen.make_transaction(58138, {'type': 2, 'hero_id': displayed}, NOW)
        other_projector = canteen.Projector(values)
        before_own = copy.deepcopy(own)
        apply(other_projector, alternate, own, values, {}, {})
        self.assertEqual(other_projector.private_response_dto()['response']['fatigue_list'],
                         [{'archives_id': 1084, 'fatigue': 120}])
        self.assertEqual(own, before_own)
        with self.assertRaises(ValueError):
            apply(projector, tx, own, values, {}, {})
        other = canteen.make_transaction(58138, {'type': 2, 'hero_id': 1095}, NOW)
        with self.assertRaises(ValueError):
            apply(canteen.Projector(values), other, own, values, {}, {})
        group = canteen.make_transaction(58138, {'type': 1, 'hero_id': 0}, NOW)
        projector = canteen.Projector(values)
        apply(projector, group, own, values, {}, {})
        self.assertEqual(projector.private_response_dto()['response']['fatigue_list'],
                         [{'archives_id': 1084, 'fatigue': 120}])

    def test_single_full_120_meal_reaches_140_and_cannot_repeat(self):
        from v5_server.business.h08_backhome_details import fresh_backhome
        own = {'hero_info_list':[{'hero_base_info':{'id':1084},'unlock':1}],
               'archives':[{'archive_id':1084}]}
        provider,_ = fresh_backhome(own,NOW)
        hero = next(row for row in provider['backhome_hero'] if row['archives_id']==1084)
        hero['fatigue']=120
        values={0:{'fresh_policy_version':10},10503:{'timestamp':0},58001:provider}
        p=canteen.Projector(values)
        tx=canteen.make_transaction(58138,{'type':2,'hero_id':1084},NOW)
        apply(p,tx,own,values,{}, {})
        self.assertEqual(p.private_response_dto()['response']['fatigue_list'],[{'archives_id':1084,'fatigue':140}])
        with self.assertRaises(ValueError): apply(p,tx,own,values,{}, {})
        later=canteen.make_transaction(58138,{'type':2,'hero_id':1084},NOW+86400)
        with self.assertRaises(ValueError): apply(p,later,own,values,{}, {})
        p.advance(NOW+86400)
        rows=p.render_into(copy.deepcopy(values))[58001]['backhome_hero']
        actual=next(row for row in rows if row['archives_id']==1084)
        self.assertEqual((actual['fatigue'],actual['feed_times'],actual['total_feed_times']),(140,0,1))

    def test_capture_group_meal_and_cold_values(self):
        values, own, balances, sources = setup()
        evidence = CAPTURE["fatigue_changes"]
        values[58001]["backhome_hero"] = [copy.deepcopy(row["before"]) for row in evidence]
        own["archives"] = [{"archive_id": row["archives_id"]} for row in evidence]
        projector = canteen.Projector(values)
        tx = canteen.make_transaction_from_seed(58138, {"type": 1, "hero_id": 0}, NOW, values)
        before = copy.deepcopy((balances, sources, own))
        apply(projector, tx, own, values, balances, sources)
        response = projector.private_response_dto()
        self.assertEqual(response["notifications"], [])
        self.assertEqual(response["response"]["fatigue_list"], [row["response"] for row in evidence])
        rows = projector.render_into(copy.deepcopy(values))[58001]["backhome_hero"]
        for actual, evidence_row in zip(rows, evidence, strict=True):
            cold = evidence_row["cold"]
            self.assertEqual(actual["fatigue"] + evidence_row["cold_additional_recovery"], cold["fatigue"])
            self.assertEqual(actual["feed_times"], cold["feed_times"])
            self.assertEqual(actual["total_feed_times"], cold["total_feed_times"])
        self.assertEqual((balances, sources, own), before)
        replay = canteen.Projector(values)
        apply(replay, tx, own, values, balances, sources)
        self.assertEqual(replay.render_into(copy.deepcopy(values)), projector.render_into(copy.deepcopy(values)))

    def test_refresh_pool_replay_dispatch_claim(self):
        values, own, balances, sources = setup()
        row = values[58001]["canteens"][0]["entrust"][0]
        row.update(start_time=0, duration=0, hero_list=[])
        outputs = set()
        for seed in range(20):
            tx = canteen._new_transaction(58012, {"architecture_id": 4, "pos": 1}, NOW, seed)
            p = canteen.Projector(values)
            b, s = copy.deepcopy(balances), copy.deepcopy(sources)
            apply(p, tx, own, values, b, s)
            refreshed = p.private_response_dto()["response"]["entrust"]
            outputs.add(refreshed["id"])
            self.assertNotEqual(refreshed["id"], row["id"])
            config = canteen._task_config(refreshed["id"])
            canteen._validate_tags(config, refreshed["tags"])
            self.assertEqual(refreshed["num_max"], config["need"][1])
            p2 = canteen.Projector(values)
            apply(p2, tx, own, values, copy.deepcopy(balances), copy.deepcopy(sources))
            self.assertEqual(p.private_response_dto(), p2.private_response_dto())
            hero = values[58001]["backhome_hero"][0]["hero_id"]
            dispatch = canteen.transaction(fixture.wire([hero]), NOW + 1)
            apply(p, dispatch, own, values, b, s)
            claim = fixture.fixture.transaction_for([1], now=NOW + 1 + 480 * 60)
            apply(p, claim, own, values, b, s)
        self.assertGreater(len(outputs), 1)

    def test_claimed_stale_duration_is_idle(self):
        values, own, b, s = setup()
        p = canteen.Projector(values)
        apply(p, fixture.fixture.transaction_for([1]), own, values, b, s)
        task = p.render_into(copy.deepcopy(values))[58001]["canteens"][0]["entrust"][0]
        self.assertEqual((task["start_time"], task["duration"], task["hero_list"]), (0, 1200, []))
        refresh = canteen._new_transaction(58012, {"architecture_id": 4, "pos": 1}, NOW + 1, 25)
        apply(p, refresh, own, values, b, s)
        hero = values[58001]["backhome_hero"][0]["hero_id"]
        apply(p, canteen.transaction(fixture.wire([hero]), NOW + 2), own, values, b, s)
        apply(p, fixture.fixture.transaction_for([1], now=NOW + 2 + 480 * 60), own, values, b, s)

    def test_partial_provider_day_advance_stays_readable(self):
        for provider in (None, {}, {"canteens": None, "backhome_hero": []},
                         {"canteens": [{"id": 4, "entrust": None}], "backhome_hero": []}):
            values = {10503: {"timestamp": NOW}, 58001: copy.deepcopy(provider)}
            p = canteen.Projector(values)
            p.advance(NOW + 86400)
            self.assertEqual(p.render_into(copy.deepcopy(values)), values)
            self.assertEqual(canteen.allowed_targets(values)["canteen_task_refresh"], set())
            self.assertEqual(canteen.allowed_targets(values)["canteen_group_meal"], set())
            with self.assertRaises(ValueError):
                apply(p, canteen._new_transaction(58138, {"type": 1, "hero_id": 0}, NOW + 86400), {}, values, {}, {})

    def test_daily_and_atomic_rejections(self):
        values, own, balances, sources = setup()
        row = values[58001]["canteens"][0]["entrust"][0]
        row.update(start_time=0, duration=0, hero_list=[], refresh_times=1)
        for hero in values[58001]["backhome_hero"]:
            hero.update(fatigue=120, feed_times=1)
        day = 86400 - ((NOW + canteen._DAY_OFFSET) % 86400)
        p = canteen.Projector(values)
        meal = canteen._new_transaction(58138, {"type": 1, "hero_id": 0}, NOW)
        snapshot = copy.deepcopy((p.__dict__, balances, sources))
        with self.assertRaises(ValueError):
            apply(p, meal, own, values, balances, sources)
        self.assertEqual((p.__dict__, balances, sources), snapshot)
        p.advance(NOW + day)
        reset = p.render_into(copy.deepcopy(values))[58001]
        self.assertEqual(reset["canteens"][0]["entrust"][0]["refresh_times"], 0)
        self.assertTrue(all(h["feed_times"] == 0 for h in reset["backhome_hero"]))
        self.assertEqual(canteen.Projector(values).render_into(copy.deepcopy(values))[58001]["canteens"][0]["entrust"][0]["refresh_times"], 1)
        meal["timestamp"] = NOW + day
        apply(p, meal, own, values, balances, sources)
        with self.assertRaises(ValueError):
            apply(p, meal, own, values, balances, sources)
        self.assertIsNone(canteen.make_transaction_from_seed(58138, {"type": 2, "hero_id": 0}, NOW, values))
        bad = copy.deepcopy(values)
        bad[58001]["backhome_hero"][0]["total_feed_times"] = 0xffffffff
        q = canteen.Projector(bad)
        before = copy.deepcopy(q.__dict__)
        with self.assertRaises(ValueError):
            apply(q, canteen._new_transaction(58138, {"type": 1, "hero_id": 0}, NOW), own, bad, balances, sources)
        self.assertEqual(q.__dict__, before)

    def test_invalid_states_reject_atomically(self):
        values, own, balances, sources = setup()
        refresh = canteen._new_transaction(58012, {"architecture_id": 4, "pos": 1}, NOW, 42)
        for variant in ("active", "limit", "missing"):
            bad = copy.deepcopy(values)
            row = bad[58001]["canteens"][0]["entrust"][0]
            if variant == "limit":
                row.update(start_time=0, duration=0, hero_list=[], refresh_times=1)
            elif variant == "missing":
                bad[58001]["canteens"][0]["entrust"].pop(0)
            projector = canteen.Projector(bad)
            snapshot = copy.deepcopy((projector.__dict__, balances, sources))
            with self.assertRaises(ValueError):
                apply(projector, refresh, own, bad, balances, sources)
            self.assertEqual((projector.__dict__, balances, sources), snapshot)
        for variant in ("duplicate", "unknown", "invalid_count", "invalid_fatigue"):
            bad = copy.deepcopy(values)
            rows = bad[58001]["backhome_hero"]
            if variant == "duplicate":
                rows[1]["archives_id"] = rows[0]["archives_id"]
            elif variant == "unknown":
                rows[0]["archives_id"] = 0xfffffffe
            elif variant == "invalid_count":
                rows[0]["feed_times"] = 0x100000000
            else:
                rows[0]["fatigue"] = 0x100000000
            projector = canteen.Projector(bad)
            snapshot = copy.deepcopy((projector.__dict__, balances, sources))
            with self.assertRaises(ValueError):
                apply(projector, canteen._new_transaction(58138, {"type": 1, "hero_id": 0}, NOW), own, bad, balances, sources)
            self.assertEqual((projector.__dict__, balances, sources), snapshot)
        no_clock = copy.deepcopy(values)
        del no_clock[10503]
        self.assertIsNone(canteen.make_transaction_from_seed(58012, {"architecture_id": 4, "pos": 1}, NOW, no_clock))
        self.assertEqual(canteen.allowed_targets(no_clock)["canteen_group_meal"], set())

    def test_dispatch_meal_cancel_preserves_counts_and_refund(self):
        values, own, b, s = setup()
        p = canteen.Projector(values)
        apply(p, fixture.fixture.transaction_for([1]), own, values, b, s)
        hero = values[58001]["backhome_hero"][0]["hero_id"]
        apply(p, canteen.transaction(fixture.wire([hero]), NOW + 1), own, values, b, s)
        apply(p, canteen._new_transaction(58138, {"type": 1, "hero_id": 0}, NOW + 2), own, values, b, s)
        apply(p, canteen.transaction({"architecture_id": 4, "pos": 1}, NOW + 3), own, values, b, s)
        result = p.render_into(copy.deepcopy(values))[58001]["backhome_hero"][0]
        self.assertEqual((result["fatigue"], result["feed_times"], result["total_feed_times"]), (160, 1, 6))

    def test_gateway_schema_and_checkpoint_observation(self):
        sys.path.insert(0, str(ROOT / "tests/network"))
        import test_h08_canteen_full_plan as full
        import test_h07_gear_rpc as gear
        import test_h08_backhome_details as home_support
        from test_h07_task_reward_rpc import _values as base_values
        from v5_server.network.codec import Codec
        from v5_server.business.h06_session import SCHEMA_SHA256
        self.codec = Codec((ROOT / "v5_server/artifacts/app307-resource321-static/schema.json").read_bytes(), SCHEMA_SHA256)
        home = full.CanteenFullPlanTests.fixture_home(self)
        home["backhome_hero"] = [home["backhome_hero"][0]]
        home["backhome_hero"][0].update(hero_id=1095, archives_id=1095, fatigue=120, feed_times=0, total_feed_times=5)
        home["canteens"][0]["entrust"][0].update(start_time=0, duration=0, hero_list=[], refresh_times=0)
        values = base_values()
        values[10503]["timestamp"] = NOW
        values[58001] = home
        values[17009] = {"material_list": [{"id": 41701, "num": 4189}, {"id": 41201, "num": 40}]}
        catalog = home_support._catalog(self.codec, current_home=home)
        with tempfile.TemporaryDirectory() as temp:
            plan = full.CanteenFullPlanTests.real_plan(self, Path(temp) / "settings.json", values, catalog)
            connection = gear.GearAtomicRpcTests._connection(self, plan)
            response, frames = gear.GearAtomicRpcTests._send(self, connection, 58012, {"architecture_id": 4, "pos": 1})
            self.assertEqual(response["result"], 0)
            self.assertEqual([frame.command for frame in frames], [58013])
            response, _ = gear.GearAtomicRpcTests._send(self, connection, 58012, {"architecture_id": 4, "pos": 1})
            self.assertEqual(response, {"result": 2})
            response, frames = gear.GearAtomicRpcTests._send(self, connection, 58138, {"type": 1, "hero_id": 0})
            self.assertEqual(response, {"result": 0, "fatigue_list": [{"archives_id": 1095, "fatigue": 140}]})
            self.assertEqual([frame.command for frame in frames], [58139])
            settings = plan._settings_store.snapshot()
            initial, sources = plan._base_balances, plan._base_sources
            late, early = {}, {}
            plan._role_projection(NOW + 86400, settings, initial, sources, provider_overlays=late, provider_commands={58001})
            plan._role_projection(NOW, settings, initial, sources, provider_overlays=early, provider_commands={58001})
            self.assertEqual(late[58001]["backhome_hero"][0]["feed_times"], 0)
            self.assertEqual(late[58001]["backhome_hero"][0]["total_feed_times"], 6)
            self.assertEqual(early[58001]["backhome_hero"][0]["feed_times"], 1)
            self.assertEqual(early[58001]["canteens"][0]["entrust"][0]["refresh_times"], 1)
            plan.close()
            cold = full.CanteenFullPlanTests.real_plan(self, Path(temp) / "settings.json", values, catalog)
            cold_overlays = {}
            cold._role_projection(NOW, cold._settings_store.snapshot(), cold._base_balances, cold._base_sources,
                                  provider_overlays=cold_overlays, provider_commands={58001})
            self.assertEqual(cold_overlays[58001], early[58001])
            cold.close()
            for index, provider in enumerate((None, {"canteens": None, "backhome_hero": []})):
                partial = copy.deepcopy(values)
                partial[58001] = provider
                legacy = full.CanteenFullPlanTests.real_plan(self, Path(temp) / f"partial-{index}.json", partial, catalog)
                overlays = {}
                legacy._role_projection(NOW + 86400, legacy._settings_store.snapshot(), legacy._base_balances,
                                        legacy._base_sources, provider_overlays=overlays, provider_commands={58001})
                self.assertNotIn(58001, overlays)
                legacy.close()


if __name__ == "__main__":
    unittest.main()
