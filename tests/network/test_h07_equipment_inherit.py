from copy import deepcopy
from pathlib import Path
import sys
import unittest
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business import h07_equipment as equipment
from v5_server.business import h07_equipment_rules as rules


def fixture():
    row = {'equip_id': 71, 'prefab_id': 560056, 'exp': 55, 'now_break_level': 1,
           'hero_id': 1284, 'race': 1284, 'race_preview': 3, 'is_lock': True,
           'enchant_slot_list': [{'id': 1, 'effect_list': [{'id': 1, 'level': 2}],
                                  'preview_list': [{'effect_list': [{'id': 2, 'level': 1}]}]}]}
    own = {'hero_info_list': [{'hero_base_info': {'id': 1284}, 'unlock': 1,
                             'equip': [{'pos': 6, 'equip_id': 71}]}], 'proposal_list': []}
    values = {13009: {'is_init': 0, 'equip_list': [row]}, 14009: own,
              15009: {}, 17009: {}}
    balances = {2: 100000, 25: 2000, 41401: 100, 41002: 100}
    sources = {key: rules.ITEM_SOURCES[key] for key in balances}
    return values, own, balances, sources


def transaction(target=569065):
    return equipment.make_transaction(13052, {'new_equip_id': 71,
        'inherit_equip_prefab_id': target}, 1792800000)


class EquipmentInheritTests(unittest.TestCase):
    def test_official_target_preserves_locked_worn_and_every_nested_field(self):
        values, own, balances, sources = fixture()
        old = deepcopy(values)
        projector = equipment.Projector(values)
        tx = transaction()
        equipment.validate_intent(tx)
        projector.apply(tx, own, values, balances, sources)
        actual = projector.render_into({})[13009]['equip_list'][0]
        expected = deepcopy(old[13009]['equip_list'][0]); expected['prefab_id'] = 569065
        self.assertEqual(actual, expected)
        self.assertEqual(values, old)
        self.assertEqual(balances, {2: 80000, 25: 2000, 41401: 90, 41002: 85})

    def test_reverse_and_cold_replay_identical(self):
        values, own, balances, sources = fixture()
        projector = equipment.Projector(values)
        ledger = [transaction(), transaction(569056)]
        for tx in ledger: projector.apply(tx, own, values, balances, sources)
        fresh_values, fresh_own, fresh_balances, fresh_sources = fixture()
        cold = equipment.Projector(fresh_values)
        for tx in ledger: cold.apply(tx, fresh_own, fresh_values, fresh_balances, fresh_sources)
        self.assertEqual(cold.render_into({}), projector.render_into({}))
        self.assertEqual((fresh_own, fresh_balances, fresh_sources), (own, balances, sources))
        self.assertEqual(balances[2], 60000)
        self.assertEqual(projector.render_into({})[13009]['equip_list'][0]['prefab_id'], 569056)

    def test_type_two_cost_comes_from_target_suit(self):
        values, own, balances, sources = fixture()
        target = next(pid for pid, c in rules.INHERIT_TARGETS.items()
                      if c['pos'] == 6 and c['cost_type'] == 2)
        projector = equipment.Projector(values)
        projector.apply(transaction(target), own, values, balances, sources)
        self.assertEqual(balances, {2: 80000, 25: 1350, 41401: 90, 41002: 100})

    def test_each_insufficient_cost_rejects_atomically(self):
        for target in (569065, next(pid for pid,c in rules.INHERIT_TARGETS.items()
                                   if c['pos']==6 and c['cost_type']==2)):
            kind = rules.INHERIT_TARGETS[target]['cost_type']
            for item, cost in rules.INHERIT_COSTS[kind]:
                with self.subTest(target=target, item=item):
                    values, own, balances, sources = fixture()
                    balances[item] = cost-1
                    projector = equipment.Projector(values)
                    original = deepcopy((values, own, balances, sources, projector.render_into({})))
                    with self.assertRaisesRegex(ValueError, 'inventory-insufficient'):
                        projector.apply(transaction(target), own, values, balances, sources)
                    self.assertEqual((values, own, balances, sources, projector.render_into({})), original)

    def test_illegal_source_and_targets_reject_without_any_mutation(self):
        cases = [('race', 0, 569065), ('race', 1, 569065), ('race', 9, 569065),
                 ('prefab_id', 460056, 569065), ('race', True, 569065),
                 ('prefab_id', 560056, 569056), ('prefab_id', 560056, 519065),
                 ('prefab_id', 560056, 560065), ('prefab_id', 560056, 999999)]
        for field, value, target in cases:
            with self.subTest(field=field, value=value, target=target):
                values, own, balances, sources = fixture()
                values[13009]['equip_list'][0][field] = value
                projector = equipment.Projector(values)
                original = deepcopy((values, own, balances, sources, projector.render_into({})))
                with self.assertRaises(ValueError):
                    projector.apply(transaction(target), own, values, balances, sources)
                self.assertEqual((values, own, balances, sources, projector.render_into({})), original)

    def test_request_fields_and_intent_cannot_inject_rewards(self):
        for request in ({'new_equip_id': 71}, {'new_equip_id': True, 'inherit_equip_prefab_id': 569065},
                        {'new_equip_id': 71, 'inherit_equip_prefab_id': 569065, 'cost': 0}):
            self.assertIsNone(equipment.make_transaction(13052, request, 1))
        for field, value in [('target_id', 72), ('items', [{'id': 2, 'num': 1}])]:
            tx = transaction(); tx[field] = value
            with self.assertRaises(ValueError): equipment.validate_intent(tx)


class EquipmentInheritRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).parent))
        from test_h07_gear_rpc import GearAtomicRpcTests
        GearAtomicRpcTests.setUpClass()
        cls.codec = GearAtomicRpcTests.codec
        cls._plan = GearAtomicRpcTests._plan
        cls._connection = GearAtomicRpcTests._connection
        cls._send = GearAtomicRpcTests._send

    def plan(self, path, *, gold=100000):
        values, _own, balances, _sources = fixture()
        values.pop(14009)
        values[13009]['equip_list'][0]['hero_id'] = 0
        balances[2] = gold
        values[15009] = {'currency_list': [{'id':i, 'num':n} for i,n in balances.items() if i in (2,25)]}
        values[17009] = {'material_list': [{'id':i, 'num':n} for i,n in balances.items() if i not in (2,25)]}
        return self._plan(path, values)

    def test_success_notifies_gear_inventory_and_gold_tasks_then_reopens(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = temporary.name
        path = Path(folder)/'settings.json'
        plan = self.plan(path)
        connection = self._connection(plan)
        old = plan._settings_store.snapshot()
        result, frames = self._send(connection, 13052, transaction()['request'])
        self.assertEqual(result, {'result': 0})
        self.assertEqual(plan._settings_store.snapshot()['revision'], old['revision']+1)
        self.assertEqual([f.command for f in frames], [28007,17023,13009,13053])
        equipment_notice = self.codec.decode('p13_pb.sc_13009', next(f.body for f in frames if f.command==13009))
        self.assertEqual(equipment_notice['equip_list'][0]['prefab_id'], 569065)
        progress = self.codec.decode('p28_pb.sc_28007', next(f.body for f in frames if f.command==28007))
        self.assertEqual(next(r['progress'] for r in progress['progress_list'] if r['id']==81006),20000)
        providers = {}
        before = plan._role_projection(plan._now(),plan._settings_store.snapshot(),plan._base_balances,
                                       plan._base_sources,provider_overlays=providers)
        plan._settings_store.close()
        cold = self.plan(path)
        cold_providers = {}
        after = cold._role_projection(cold._now(),cold._settings_store.snapshot(),cold._base_balances,
                                     cold._base_sources,provider_overlays=cold_providers)
        self.assertEqual((before,providers),(after,cold_providers))

    def test_insufficient_and_repeated_same_suit_do_not_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = temporary.name
        path = Path(folder)/'settings.json'
        plan = self.plan(path, gold=19999)
        connection = self._connection(plan)
        raw = path.read_bytes()
        result, frames = self._send(connection,13052,transaction()['request'])
        self.assertEqual(result, {'result':2})
        self.assertEqual([f.command for f in frames],[13053])
        self.assertEqual(path.read_bytes(),raw)
        self.assertEqual(connection._state,'initialized')
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = temporary.name
        path = Path(folder)/'settings.json'
        plan = self.plan(path)
        connection = self._connection(plan)
        self.assertEqual(self._send(connection,13052,transaction()['request'])[0],{'result':0})
        raw = path.read_bytes()
        self.assertEqual(self._send(connection,13052,transaction()['request'])[0],{'result':2})
        self.assertEqual(path.read_bytes(),raw)


if __name__ == '__main__': unittest.main()
