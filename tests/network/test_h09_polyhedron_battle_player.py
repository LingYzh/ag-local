"""Current system-template team contracts with the actual p54 encoder."""
from copy import deepcopy
from pathlib import Path
import random
import unittest
import uuid

from v5_server.business import h09_polyhedron as engine
from v5_server.business import h09_polyhedron_battle as battle
from v5_server.business import h09_polyhedron_rules as rules
from v5_server.business import h07_chips_rules
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec

NOW = 1800000000


class PolyhedronBattlePlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(Path('v5_server/artifacts/app307-resource321-static/schema.json')
                          .read_bytes(), SCHEMA_SHA256)

    def state(self, hero=1084):
        state = engine.fresh_state(str(uuid.uuid4()), 4307301, [hero], NOW)
        _, state, _ = engine.prepare_intent(state, 'start', {
            'hero_id_list': [hero], 'beacon_id_list': [], 'difficulty': 1}, NOW,
            rng=random.Random(427))
        return state

    def common(self, state):
        run = state['run']
        return {'type': 52, 'dest': run['stage']['stage_id'], 'activity_id': state['activity_id'],
            'battle_times': 1, 'battle_vs': 305, 'cooperate_unique_skill_id': run['combo'],
            'cooperate_unique_skill_level': 1, 'mimir_info': [{'mimir_id': 0, 'hero_id': 0}],
            'hero_list': [{'hero_id': rules.HEROES[hero]['standard_id'], 'hero_type': 2,
                           'owner_id': 0} for hero in engine.battle_heroes(run)]}

    def test_all_system_heroes_need_no_permanent_owned_hero(self):
        for hero in rules.HEROES:
            with self.subTest(hero=hero):
                state = self.state(hero)
                values = {12009: {'user_level': 46}}
                before = deepcopy((values, state))
                result = battle.build_player(values, state, self.common(state), 101, channel=1, server=1)
                decoded = self.codec.decode('p54_pb.sc_54003', self.codec.encode('p54_pb.sc_54003', result))
                row = decoded['player_info']['player_battle_info']['hero_list'][0]
                self.assertEqual((row['hero_base_info']['id'], row['hero_type']),
                                 (rules.HEROES[hero]['standard_id'], 2))
                cfg = rules.TRIALS['std_cfgs'][str(rules.HEROES[hero]['standard_id'])]
                self.assertEqual([equip['prefab_id'] for equip in row['equip_list']],
                                 [prefab for prefab in cfg['equip_list'] if prefab])
                self.assertEqual(row['hero_base_info']['weapon']['breakthrough'], cfg['weapon_break'])
                self.assertEqual((values, state), before)

    def test_native_leader_first_and_dead_ally_filter_is_persisted_identity(self):
        state = self.state()
        # A bounded synthetic team fixture isolates the native system-team
        # ordering contract; the separate engine test covers natural recruit.
        run = state['run']
        run['heroes'].extend([rules.run_hero(1094), rules.run_hero(1048)])
        run['heroes'][1]['health'] = 0
        run['fight'] = [1048, 1094, 1084]
        self.assertEqual(engine.battle_heroes(run), [1084, 1048])
        common = self.common(state)
        result = battle.build_player({12009: {'user_level': 46}}, state, common, 101, channel=1, server=1)
        self.assertEqual([hero['hero_base_info']['id'] for hero in result['player_info']['player_battle_info']['hero_list']],
                         [rules.HEROES[1084]['standard_id'], rules.HEROES[1048]['standard_id']])
        args = {'run_id': run['run_id'], 'node': run['node'], 'stage': run['stage']['stage_id'],
                'attempt': 1, 'bid': 100}
        event, entered, effects = engine.prepare_intent(state, 'battle_enter', args, NOW)
        self.assertEqual(effects['battle']['heroes'], [1084, 1048])
        self.assertEqual(engine.apply_intent(state, event)[0], entered)
        with self.assertRaisesRegex(ValueError, 'battle-hp-team'):
            engine.prepare_intent(entered, 'battle_result', {**args, 'outcome': 1, 'kills': 0,
                'characters': [{'hero_id': hero, 'health': 1, 'max_health': 100}
                               for hero in (1084, 1094, 1048)]}, NOW)

    def test_wrong_activity_type_template_owner_and_team_are_rejected(self):
        state = self.state()
        original = self.common(state)
        for field in ('type', 'dest', 'activity_id', 'battle_times', 'battle_vs'):
            common = deepcopy(original)
            common[field] += 1
            with self.subTest(field=field), self.assertRaises(BattleSessionError):
                battle.build_player({12009: {'user_level': 46}}, state, common, 101, channel=1, server=1)
        for key, value in (('hero_type', 1), ('hero_id', 1084), ('owner_id', 102)):
            common = deepcopy(original)
            common['hero_list'][0][key] = value
            with self.subTest(key=key), self.assertRaises(BattleSessionError):
                battle.build_player({12009: {'user_level': 46}}, state, common, 101, channel=1, server=1)

    def test_owned_mimir_and_current_combo_level_are_checked_without_owned_team(self):
        state = self.state()
        state['run']['heroes'].append(rules.run_hero(1011))
        state['run']['fight'].append(1011)
        state['run']['combo'] = 2
        kernel = next(chip for chip, row in h07_chips_rules.CHIPS.items() if row[0] == 1)
        secondary = next(chip for chip, row in h07_chips_rules.CHIPS.items() if row[0] == 2)
        values = {12009: {'user_level': 46},
            73001: {'info': {'skill_list': [{'id': 2, 'level': 2}]}},
            50001: {'unlock_kernel_chip': [kernel], 'unlock_secondary_chip': [secondary],
                    'unlock_hero_chip': [], 'unlock_reviser_chip': [], 'hero_chip_state': []}}
        common = self.common(state)
        common['cooperate_unique_skill_level'] = 2
        common['mimir_info'] = [{'mimir_id': kernel, 'hero_id': 0, 'chip_list': [secondary]}]
        self.codec.encode('p54_pb.sc_54003', battle.build_player(values, state, common, 101, channel=1, server=1))
        common['cooperate_unique_skill_level'] = 1
        with self.assertRaises(BattleSessionError):
            battle.build_player(values, state, common, 101, channel=1, server=1)
        common['cooperate_unique_skill_level'] = 2
        values[50001]['unlock_kernel_chip'] = []
        with self.assertRaisesRegex(BattleSessionError, 'mimir-unowned'):
            battle.build_player(values, state, common, 101, channel=1, server=1)


if __name__ == '__main__':
    unittest.main()
