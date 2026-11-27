"""Local policy for new-account home; synthetic values only."""
import unittest
from copy import deepcopy
from pathlib import Path

from v5_server.business import h08_backhome_details as home, h08_dorm_preferences as dorm
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class DormBusinessTests(unittest.TestCase):
    def setUp(self):
        self.codec = Codec((Path(__file__).resolve().parents[2] /
            'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)
        self.own = {'hero_info_list': [{'hero_base_info': {'id': 1049}, 'unlock': 1,
                                        'trust': {'level': 1, 'exp': 0}}], 'archives': []}
        self.home, self.detail = home.fresh_backhome(self.own, 1800000000)
        self.values = {14009: self.own, 58001: self.home, 58003: self.detail, 58169: {'hero_pos_list': []},
                       15009: {'currency_list': []}, 17009: {'material_list': [{'id': 41701, 'num': 800}]}}
        self.projector = dorm.Projector(self.values)
        self.balances, self.sources = {41701: 800, 951001: 2}, {41701: 17009, 951001: 58001}
        self.home['furnitures'] = [{'furniture_id': 951001, 'num': 2, 'give_num': 0}]

    def act(self, command, request):
        tx = dorm.make_transaction(command, request, 1800000001)
        self.assertIsNotNone(tx)
        dorm.validate_intent(tx)
        self.projector.apply(tx, self.own, self.values, self.balances, self.sources)
        self.values = self.projector.render_into(self.values)
        if self.projector._provider_updates:
            self.values[58003] = deepcopy(self.projector._provider_updates[58003])
        return tx

    def test_fresh_both_providers_are_codec_valid_and_have_no_progress(self):
        self.assertEqual(self.home['dorm'], [])
        self.assertEqual(self.detail['dorms'], [])
        self.assertTrue(all(not item['num'] and not item['proficiency'] for item in self.detail['food']))
        for command, value in ((58001, self.home), (58003, self.detail)):
            self.codec.encode(f'p58_pb.sc_{command}', value)

    def test_legacy_door_remap_and_native_last_floor(self):
        self.act(58130, {'architecture_id': 6, 'pos_id': 1})
        self.act(58130, {'architecture_id': 7, 'pos_id': 103})
        swap = {'dorm_pos_list': [{'architecture_id': 6, 'pos_id': 103},
                                  {'architecture_id': 7, 'pos_id': 102}]}
        self.act(58146, swap)
        self.act(58130, {'architecture_id': 8, 'pos_id': 163})
        self.act(58146, {'dorm_pos_list': [{'architecture_id': 8, 'pos_id': 153}]})
        with self.assertRaisesRegex(ValueError, 'floor-mismatch'):
            self.act(58146, {'dorm_pos_list': [{'architecture_id': 8, 'pos_id': 152}]})
        self.assertEqual({r['id']: r['pos_id'] for r in self.values[58001]['dorm']}, {6: 103, 7: 102, 8: 153})
        self.assertIsNone(dorm.make_transaction(58130, {'architecture_id': 9, 'pos_id': 164}, 1800000001))

    def test_open_deploy_gift_recall_and_cost_are_atomic(self):
        self.act(58130, {'architecture_id': 6, 'pos_id': 1})
        self.assertEqual(self.balances[41701], 800)
        self.assertEqual(self.balances[951013], 1)
        self.assertEqual(self.values[58003]['dorms'][0]['layout']['temp_id'], 0)
        self.act(58132, {'architecture_id': 6, 'hero_id': [1049]})
        self.assertEqual(self.values[58001]['dorm'][0]['archives_id'], [1049])
        self.act(58136, {'hero_id': 1049, 'furniture': [{'id': 951001, 'num': 2}]})
        self.assertEqual(self.values[58001]['furnitures'][0]['give_num'], 2)
        self.assertEqual(self.values[58003]['dorms'][0]['exp'], 2000)
        self.assertEqual(self.own['hero_info_list'][0]['trust']['exp'], 1000)
        saved = deepcopy((self.values, self.balances, self.sources))
        with self.assertRaises(ValueError):
            self.act(58136, {'hero_id': 1049, 'furniture': [{'id': 951001, 'num': 1}]})
        self.assertEqual((self.values, self.balances, self.sources), saved)
        self.act(58134, {'architecture_id': 6, 'hero_id': 1049})
        self.assertEqual(self.values[58001]['dorm'][0]['archives_id'], [])
        self.act(58130, {'architecture_id': 8, 'pos_id': 2})
        self.assertEqual(self.balances[41701], 0)

    def test_public_room_grants_exact_client_defaults_once(self):
        self.act(58130, {'architecture_id': 5, 'pos_id': 1})
        for ident, count in dorm.PUBLIC_ROOM_DEFAULTS:
            baseline = {951001: 2, 41701: 800}.get(ident, 0)
            self.assertEqual(self.balances.get(ident, 0), baseline + count)
        before = deepcopy((self.values, self.balances, self.sources))
        with self.assertRaises(ValueError):
            self.act(58130, {'architecture_id': 5, 'pos_id': 2})
        self.assertEqual((self.values, self.balances, self.sources), before)
        self.assertIsNone(dorm.make_transaction(58130, {'architecture_id': 8, 'pos_id': 63}, 1800000001))

    def test_gift_trust_cap_locked_and_reject_unowned_or_ambiguous(self):
        self.act(58130, {'architecture_id': 6, 'pos_id': 1})
        self.act(58132, {'architecture_id': 6, 'hero_id': [1049]})
        target = self.own['hero_info_list'][0]
        target['trust'] = {'level': 1, 'exp': 1400}
        self.act(58136, {'hero_id': 1049, 'furniture': [{'id': 951001, 'num': 1}]})
        self.assertEqual(self.own['hero_info_list'][0]['trust'], {'level': 1, 'exp': 1500})
        self.own['hero_info_list'][0]['trust'] = {'level': 0, 'exp': 0}
        self.act(58136, {'hero_id': 1049, 'furniture': [{'id': 951001, 'num': 1}]})
        self.assertEqual(self.own['hero_info_list'][0]['trust'], {'level': 0, 'exp': 0})
        with self.assertRaises(ValueError):
            self.act(58136, {'hero_id': 999999, 'furniture': [{'id': 951001, 'num': 1}]})

    def test_gift_only_updates_exact_owned_form_and_rejects_ambiguous_archive(self):
        def row(ident):
            return {'hero_base_info': {'id': ident}, 'unlock': 1, 'trust': {'level': 1, 'exp': 0}}
        self.own['hero_info_list'] = [row(1084), row(1184), row(1284)]
        self.act(58130, {'architecture_id': 6, 'pos_id': 1})
        self.act(58132, {'architecture_id': 6, 'hero_id': [1084]})
        self.act(58136, {'hero_id': 1084, 'furniture': [{'id': 951001, 'num': 1}]})
        self.assertEqual([x['trust']['exp'] for x in self.own['hero_info_list']], [500, 0, 0])
        self.own['hero_info_list'].pop(0)
        before = deepcopy((self.values, self.balances, self.sources, self.own))
        with self.assertRaises(ValueError):
            self.act(58136, {'hero_id': 1084, 'furniture': [{'id': 951001, 'num': 1}]})
        self.assertEqual((self.values, self.balances, self.sources, self.own), before)

    def test_canteen_join_accepts_only_omitted_empty_repeated_occupants(self):
        self.act(58130, {'architecture_id': 5, 'pos_id': 1})
        self.act(58130, {'architecture_id': 6, 'pos_id': 2})
        for rooms in (self.values[58001]['dorm'], self.values[58003]['dorms']):
            for room in rooms:
                room.pop('archives_id')
        original = deepcopy(self.values)
        before = deepcopy(self.projector.__dict__)
        self.assertFalse(self.projector.apply_canteen_occupancy(
            self.values[58001], self.values[58003], 9601, 1049))
        self.assertEqual(self.projector.__dict__, before)
        self.assertEqual(self.values, original)
        self.assertTrue(self.projector.apply_canteen_occupancy(
            self.values[58001], self.values[58003], 1049, 9601))
        rendered = self.projector.render_into(deepcopy(self.values))
        rich = self.projector._provider_updates[58003]
        self.assertEqual(next(row for row in rendered[58001]['dorm'] if row['id'] == 5)['archives_id'], [1049])
        self.assertEqual(next(row for row in rich['dorms'] if row['id'] == 5)['archives_id'], [1049])
        self.assertEqual(self.values, original)
        for command, value in ((58001, rendered[58001]), (58003, rich)):
            self.codec.encode(f'p58_pb.sc_{command}', value)

        for bad_occupants in (None, 'unknown', [True], [1049]):
            bad = deepcopy(original)
            bad[58003]['dorms'][0]['archives_id'] = bad_occupants
            state = deepcopy(self.projector.__dict__)
            with self.assertRaisesRegex(ValueError, 'dorm-room-join-invalid'):
                self.projector.apply_canteen_occupancy(bad[58001], bad[58003], 9601, 1049)
            self.assertEqual(self.projector.__dict__, state)


if __name__ == '__main__':
    unittest.main()
