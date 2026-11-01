"""Exercise configuration-bound upgrades without altering the real maxed account."""
from copy import deepcopy
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, Path(__file__).parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import test_h07_station as support
from v5_server.business import h07_station as station, h07_station_rules as rules


class StationUpgradeTests(unittest.TestCase):
    def test_all_nested_costs_and_conditions_match_frozen_tables(self):
        from tools.research.current_config_tables import plain, read_constant_return
        def table(name):
            return plain(read_constant_return(name, (support._CONFIG_DIR / (name + '.bytes')).read_bytes()))
        cats, skills = table('ExploreMeowCfg.lua'), table('ExploreMeowSkillCfg.lua')
        for mimir_id, config in rules.MEOW_CONFIG.items():
            row = cats[str(mimir_id)]
            self.assertEqual([list(x) for x in rules.MEOW_UNLOCK_CONDITIONS[mimir_id]],
                             row['unlock_condition'] or [])
            self.assertEqual([list(x) for x in config['unlock_consume']], row['consume'] or [])
            self.assertEqual([[list(x) for x in cost] for cost in rules.SKILL_UP_COSTS[config['skill_id']]],
                             skills[str(config['skill_id'])]['skill_up_consume'])

    def apply(self, values, command, request):
        projector = station.Projector(values)
        own, (balances, sources) = {}, support._balances(values)
        transaction = station.make_transaction(command, request, support._epoch() + 1)
        result = projector.apply(transaction, own, values, balances, sources)
        return projector, balances, result

    def test_unlock_every_cat_and_upgrade_all_nine_levels_with_exact_cost(self):
        for mimir_id in rules.MEOW_CONFIG:
            values = support._values(total_explore=16000)
            values[67001]['mimir'] = []
            own, (balances, sources) = {}, support._balances(values)
            projector = station.Projector(values)
            spent = dict(rules.MEOW_CONFIG[mimir_id]['unlock_consume']).get(56, 0)
            for i, command in enumerate([67010] + [67002] * 9, 1):
                request = {'mimir_id': mimir_id}
                if command == 67002:
                    request['skill_id'] = mimir_id
                transaction = station.make_transaction(command, request, support._epoch() + i)
                self.assertNotIn('rng_seed', transaction)
                self.assertEqual(projector.apply(transaction, own, values, balances, sources), [])
            self.assertEqual(projector._provider['mimir'], [
                {'mimir_id': mimir_id, 'skill': [{'skill_id': mimir_id, 'skill_level': 10}]}])
            self.assertEqual(balances[56], 10000 - spent - 4300)
            self.assertEqual(projector._provider['total_explore_c'], 16000)

    def test_unlock_requires_lifetime_total_even_with_large_wallet(self):
        values = support._values(total_explore=399)
        values[67001]['mimir'] = values[67001]['mimir'][:1]
        with self.assertRaisesRegex(ValueError, 'condition-locked'):
            self.apply(values, 67010, {'mimir_id': 10002})

    def test_unlock_requires_exploration_level(self):
        values = support._values(experience=0, total_explore=16000)
        values[67001]['mimir'] = []
        with self.assertRaisesRegex(ValueError, 'level-locked'):
            self.apply(values, 67010, {'mimir_id': 10005})

    def test_duplicate_unlock_and_max_upgrade_do_not_mutate(self):
        values = support._values(total_explore=16000)
        for command, request in [(67010, {'mimir_id': 10002}),
                                 (67002, {'mimir_id': 10001, 'skill_id': 10001})]:
            before = deepcopy(values)
            with self.assertRaises(ValueError):
                self.apply(values, command, request)
            self.assertEqual(values, before)

    def test_insufficient_funds_roll_back_skill_and_unlock(self):
        for command in (67002, 67010):
            values = support._values(total_explore=16000)
            values[67001]['mimir'] = support._mimir_rows(skill_level=1) if command == 67002 else []
            for row in values[15009]['currency_list']:
                if row['id'] == 56:
                    row['num'] = 0
            projector = station.Projector(values)
            own, (balances, sources) = {}, support._balances(values)
            before = deepcopy((projector.__dict__, own, balances, sources))
            request = {'mimir_id': 10002}
            if command == 67002:
                request['skill_id'] = 10002
            transaction = station.make_transaction(command, request, support._epoch() + 1)
            with self.assertRaisesRegex(ValueError, 'inventory-insufficient'):
                projector.apply(transaction, own, values, balances, sources)
            self.assertEqual((projector.__dict__, own, balances, sources), before)

    def test_busy_cat_and_wrong_skill_rejected(self):
        values = support._values(queue=[support._queue()])
        values[67001]['mimir'] = support._mimir_rows(skill_level=1)
        with self.assertRaisesRegex(ValueError, 'already-exploring'):
            self.apply(values, 67002, {'mimir_id': 10001, 'skill_id': 10001})
        for request in ({'mimir_id': 10001, 'skill_id': 10002},
                        {'mimir_id': True, 'skill_id': 10001},
                        {'mimir_id': 10001, 'skill_id': 10001, 'cost': 0}):
            self.assertIsNone(station.make_transaction(67002, request, support._epoch()))

    def test_rpc_callbacks_receive_no_duplicate_full_provider_and_reopen_exactly(self):
        import test_h07_gear_rpc as rpc_support
        from test_h07_role_collection_rpc import _NOW
        fixture = rpc_support.GearAtomicRpcTests(methodName='runTest')
        fixture.setUpClass()
        self.addCleanup(fixture.doCleanups)
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            values = support._values(anchor=_NOW, total_explore=16000)
            values[67001]['mimir'] = []
            values[15009]['currency_list'].append({'id': 2, 'num': 100000})
            path = Path(directory)/'settings.json'
            plan = fixture._plan(path, values)
            stack.callback(plan._settings_store.close)
            connection = fixture._connection(plan)
            for command, request in ((67010, {'mimir_id': 10002}),
                                     (67002, {'mimir_id': 10002, 'skill_id': 10002})):
                result, frames = fixture._send(connection, command, request)
                self.assertEqual(result, {'result': 0})
                self.assertNotIn(67001, [frame.command for frame in frames])
                self.assertIn(17023, [frame.command for frame in frames])
            overlays = {}
            projected = plan._role_projection(_NOW, plan._settings_store.snapshot(),
                plan._base_balances, plan._base_sources, provider_overlays=overlays)
            self.assertEqual(overlays[67001]['mimir'], [{'mimir_id': 10002,
                'skill': [{'skill_id': 10002, 'skill_level': 2}]}])
            final = path.read_bytes()
            plan._settings_store.close()
            reopened = fixture._plan(path, values)
            stack.callback(reopened._settings_store.close)
            cold = {}
            cold_projected = reopened._role_projection(_NOW, reopened._settings_store.snapshot(),
                reopened._base_balances, reopened._base_sources, provider_overlays=cold)
            self.assertEqual((cold_projected, cold), (projected, overlays))
            self.assertEqual(path.read_bytes(), final)
            reopened._settings_store.close()


if __name__ == '__main__':
    unittest.main()
