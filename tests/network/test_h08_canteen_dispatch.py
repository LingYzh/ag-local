import copy
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from v5_server.business import h08_canteen_claim as draft
from v5_server.business import h08_canteen_dispatch_rules as dispatch_rules

spec = importlib.util.spec_from_file_location("claim_fixtures", ROOT / "tests/network/test_h08_canteen_claim.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def setup():
    values = fixture.values_from_fixture()
    provider = values[58001]
    provider["canteens"][0]["careers"] = []
    provider["dorm"] = []
    values[58169] = {"hero_pos_list": []}
    for hero in provider["backhome_hero"]:
        hero["fatigue"] = 140
    own = {"hero_info_list": [{"hero_base_info": {"id": h["hero_id"], "level": 80}, "unlock": 1}
                              for h in provider["backhome_hero"]]}
    values[14009] = copy.deepcopy(own)
    balances, sources = fixture.balances_and_sources(values)
    return values, own, balances, sources


def wire(ids, duration=480):
    return {"architecture_id": 4, "pos": 1, "hero_list": ids, "duration": duration}


class Tests(unittest.TestCase):
    def test_public_owned_archive_authorizes_display_form_without_acquisition(self):
        from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
        from v5_server.business import h09_canteen_staff as staff
        values, own, balances, sources = setup()
        values[58001]['canteens'][0]['entrust'][0].update(hero_list=[], start_time=0)
        row = values[58001]['backhome_hero'][0]
        form, archive = row['hero_id'], row['archives_id']
        alternate = next(hero for hero in ARCHIVE_HERO_IDS[archive]
            if hero != form and hero in staff.HERO_FRAGMENT_RULES
            and staff.HERO_FRAGMENT_RULES[hero][1] == 0)
        own = {'hero_info_list': [{'hero_base_info': {'id': alternate}, 'unlock': 1}]}
        original = copy.deepcopy(own)
        now = fixture.FIXTURE['claim_timestamp']
        tx = draft.make_transaction_from_seed(58102, wire([archive]), now, values)
        current = draft.Projector(values)
        current.apply(tx, own, values, balances, sources)
        self.assertEqual(own, original)
        self.assertEqual(current._reserves[(4, 1)]['hero_list'], [form])
        for invalid in ({'hero_info_list': []},
                        {'hero_info_list': [{'hero_base_info': {'id': alternate}, 'unlock': 0}]},
                        {'hero_info_list': [{'hero_base_info': {'id': 0xffffffff}, 'unlock': 1}]}):
            other = draft.Projector(values)
            before = copy.deepcopy((other.__dict__, balances, sources))
            with self.assertRaisesRegex(ValueError, 'hero-unavailable'):
                other.apply(tx, invalid, values, balances, sources)
            self.assertEqual((other.__dict__, balances, sources), before)

    def test_wire_identity_normalization_and_atomic_alias_rejection(self):
        values, own, balances, sources = setup()
        now = fixture.FIXTURE["claim_timestamp"]
        row = values[58001]["backhome_hero"][0]
        hid, archive = row["hero_id"], row["archives_id"]
        self.assertNotEqual(hid, archive)
        request = wire([archive])
        original = copy.deepcopy(request)
        tx = draft.make_transaction_from_seed(58102, request, now, values)
        self.assertEqual(tx["request"]["hero_list"], [hid])
        self.assertEqual(request, original)
        self.assertEqual(tx, draft.make_transaction_from_seed(58102, wire([hid]), now, values))
        batch = {"architecture_id": 4, "entrust_list": [
            {"pos": 1, "hero_list": [archive], "duration": 480}]}
        before = copy.deepcopy(batch)
        self.assertEqual(draft.make_transaction_from_seed(58100, batch, now, values)
                         ["request"]["entrust_list"][0]["hero_list"], [hid])
        self.assertEqual(batch, before)
        for entries in ([{"pos": 1, "hero_list": [archive, hid], "duration": 480}],
                        [{"pos": 1, "hero_list": [archive], "duration": 480},
                         {"pos": 2, "hero_list": [hid], "duration": 480}]):
            self.assertIsNone(draft.make_transaction_from_seed(
                58100, {"architecture_id": 4, "entrust_list": entries}, now, values))
        self.assertIsNone(draft.make_transaction_from_seed(58102, wire([0xffffffff]), now, values))
        collision = copy.deepcopy(values)
        collision[58001]["backhome_hero"][1]["archives_id"] = hid
        self.assertIsNone(draft.make_transaction_from_seed(58102, wire([hid]), now, collision))

    def test_plan_uses_current_provider_overlay_and_cancel_needs_no_provider(self):
        values, _, _, _ = setup()
        now = fixture.FIXTURE["claim_timestamp"]
        row = values[58001]["backhome_hero"][0]
        overlay = copy.deepcopy(values[58001])
        overlay["backhome_hero"][0]["archives_id"] = 0xfffffffe
        class Plan:
            _seed = {"records": [{"command": 58001, "values": values[58001]},
                                  {"command": 14009, "values": values[14009]}]}
            def _daily_sign_snapshot(self, *args, **kwargs):
                return None, None, {}, {}
            def _role_projection(self, *args, **kwargs):
                self.asserted_commands = kwargs["provider_commands"]
                kwargs["provider_overlays"][58001] = overlay
                return values[14009], {}, {}, []
        plan = Plan()
        tx = draft.make_transaction_for_plan(58102, wire([0xfffffffe]), now, plan, {})
        self.assertEqual(tx["kind"], "canteen_task_dispatch_v2")
        self.assertEqual(tx["request"]["hero_list"], [row["hero_id"]])
        self.assertEqual(plan.asserted_commands, {58001})
        self.assertIsNone(draft.make_transaction_for_plan(58102, wire([row["archives_id"]]), now, plan, {}))
        cancel = {"architecture_id": 4, "pos": 1}
        self.assertEqual(draft.make_transaction_for_plan(58102, cancel, now, None, None),
                         draft.transaction(cancel, now))

    def test_claim_dispatch_cancel_redispatch_mature_claim_cold(self):
        values, own, balances, sources = setup()
        original = copy.deepcopy(values)
        now = fixture.FIXTURE["claim_timestamp"]
        first = fixture.transaction_for([1])
        ids = values[58001]["canteens"][0]["entrust"][0]["hero_list"][:2]
        dispatch = draft.transaction(wire(ids), now + 1)
        cancel = draft.transaction({"architecture_id": 4, "pos": 1}, now + 2)
        redispatch = draft.transaction(wire(ids, 720), now + 3)
        mature = fixture.transaction_for([1], now=now + 3 + 720 * 60)
        txns = [first, dispatch, cancel, redispatch, mature]
        def replay():
            b, s = copy.deepcopy(balances), copy.deepcopy(sources)
            p = draft.Projector(values)
            states = []
            for tx in txns:
                p.apply(tx, own, values, b, s)
                states.append(p.render_into(copy.deepcopy(values)))
            return p, b, s, states
        p, b, s, states = replay()
        lookup = lambda v: {h["hero_id"]: h["fatigue"] for h in v[58001]["backhome_hero"]}
        self.assertEqual([lookup(states[1])[h] for h in ids], [80, 80])
        self.assertEqual([lookup(states[2])[h] for h in ids], [140, 140])
        reset = states[2][58001]["canteens"][0]["entrust"][0]
        self.assertEqual((reset["duration"], reset["start_time"], reset["hero_list"]), (0, 0, []))
        self.assertEqual(p._reserves, {})
        p2, b2, s2, states2 = replay()
        self.assertEqual((b, s, states, p._response), (b2, s2, states2, p2._response))
        self.assertEqual(values, original)
        overlay = copy.deepcopy(values)
        overlay[58001]["canteens"][0]["unrelated_marker"] = {"new": True}
        overlay[58001]["backhome_hero"][0]["is_lock"] = 1
        rendered = p.render_into(overlay)
        self.assertEqual(rendered[58001]["canteens"][0]["unrelated_marker"], {"new": True})
        self.assertEqual(rendered[58001]["backhome_hero"][0]["is_lock"], 1)

    def test_atomic_rejections_and_exact_refund(self):
        values, own, balances, sources = setup()
        now = fixture.FIXTURE["claim_timestamp"]
        p = draft.Projector(values)
        cancel = draft.transaction({"architecture_id": 4, "pos": 1}, now)
        with self.assertRaisesRegex(ValueError, "reserve-unavailable"):
            p.apply(cancel, own, values, balances, sources)
        p.apply(fixture.transaction_for([1]), own, values, balances, sources)
        ids = values[58001]["canteens"][0]["entrust"][0]["hero_list"][:2]
        d = draft.transaction(wire(ids), now + 1)
        p.apply(d, own, values, balances, sources)
        note = p._notifications
        self.assertEqual((note[0][0], note[0][1]), (58027, "p58_pb.sc_58027"))
        self.assertEqual(len(note[0][2]["fatigue_list"]), len(values[58001]["backhome_hero"]))
        snapshot = copy.deepcopy((p.__dict__, balances, sources))
        with self.assertRaisesRegex(ValueError, "not-idle"):
            p.apply(d, own, values, balances, sources)
        self.assertEqual((p.__dict__, balances, sources), snapshot)
        late = draft.transaction({"architecture_id": 4, "pos": 1}, now + 1 + 480 * 60)
        with self.assertRaisesRegex(ValueError, "time-invalid"):
            p.apply(late, own, values, balances, sources)
        self.assertEqual((p.__dict__, balances, sources), snapshot)
        p.apply(draft.transaction({"architecture_id": 4, "pos": 1}, now + 2), own, values, balances, sources)
        snapshot = copy.deepcopy((p.__dict__, balances, sources))
        with self.assertRaisesRegex(ValueError, "reserve-unavailable"):
            p.apply(cancel, own, values, balances, sources)
        self.assertEqual((p.__dict__, balances, sources), snapshot)

    def test_unknown_skill_and_work_conflicts_fail_closed(self):
        values, own, b, s = setup()
        now = fixture.FIXTURE["claim_timestamp"]
        p = draft.Projector(values)
        p.apply(fixture.transaction_for([1]), own, values, b, s)
        hid = values[58001]["canteens"][0]["entrust"][0]["hero_list"][0]
        skill = draft.RULES_DOCUMENT["heroes"][str(hid)]["dorm_skill_ids"][0]
        request = draft.transaction(wire([hid]), now + 1)
        with patch.dict(dispatch_rules.SKILL_TYPES, {str(skill): 7}):
            with self.assertRaisesRegex(ValueError, "skill-unsupported"):
                p.apply(request, own, values, b, s)
        with patch.dict(dispatch_rules.SKILL_TYPES, {str(skill): None}):
            with self.assertRaisesRegex(ValueError, "skill-unknown"):
                p.apply(request, own, values, b, s)
        values[58001]["canteens"][0]["careers"] = [{"hero_id": hid}]
        with self.assertRaisesRegex(ValueError, "hero-occupied"):
            p.apply(request, own, values, b, s)

    def test_member_count_share_and_duplicate_claim(self):
        for n, share, duration in [(1, 120, 480), (2, 60, 720), (3, 40, 1200)]:
            values, own, b, s = setup()
            now = fixture.FIXTURE["claim_timestamp"]
            ids = values[58001]["canteens"][0]["entrust"][0]["hero_list"][:n]
            p = draft.Projector(values)
            p.apply(fixture.transaction_for([1]), own, values, b, s)
            p.apply(draft.transaction(wire(ids, duration), now + 1), own, values, b, s)
            actual = {h["hero_id"]: h["fatigue"] for h in p.render_into(copy.deepcopy(values))[58001]["backhome_hero"]}
            self.assertEqual([actual[h] for h in ids], [140 - share] * n)
            due = fixture.transaction_for([1], now=now + 1 + duration * 60)
            p.apply(due, own, values, b, s)
            before = copy.deepcopy((p.__dict__, b, s))
            with self.assertRaisesRegex(ValueError, "not-assigned"):
                p.apply(due, own, values, b, s)
            self.assertEqual((p.__dict__, b, s), before)

    def test_each_member_must_pay_and_request_shape_is_strict(self):
        values, own, b, s = setup()
        now = fixture.FIXTURE["claim_timestamp"]
        ids = values[58001]["canteens"][0]["entrust"][0]["hero_list"][:2]
        next(h for h in values[58001]["backhome_hero"] if h["hero_id"] == ids[0])["fatigue"] = 59
        p = draft.Projector(values)
        p.apply(fixture.transaction_for([1]), own, values, b, s)
        before = copy.deepcopy((p.__dict__, b, s))
        with self.assertRaisesRegex(ValueError, "fatigue-insufficient"):
            p.apply(draft.transaction(wire(ids), now + 1), own, values, b, s)
        self.assertEqual((p.__dict__, b, s), before)
        self.assertIsNone(draft.transaction(wire([ids[0], ids[0]]), now + 1))
        self.assertIsNone(draft.transaction({**wire(ids), "fatigue": 0}, now + 1))
        self.assertEqual(draft.transaction({"architecture_id": 4, "pos": 1, "hero_list": []}, now),
                         draft.transaction({"architecture_id": 4, "pos": 1}, now))


if __name__ == "__main__":
    unittest.main()
