"""Check the closed Core checkpoint boundary and economic replay binding."""
from copy import deepcopy
import json
from unittest import TestCase

from v5_server.business import h09_core_normal as engine
from v5_server.business import h09_core_normal_projector as mode
from v5_server.business.h09_state_codec import decode_state, encode_state
from v5_server.business.h09_state_schema import V11_FINGERPRINT
from v5_server.network.codec import Codec

SAVE_ID = '39edec12-e731-4d92-888c-e2f71a2debb0'
NOW = 1700082000


class CoreNormalProjectorTests(TestCase):
    def setUp(self):
        self.values = {
            0: {'fresh_policy_version': 10},
            mode.CONTEXT_KEY: {'version': 1, 'save_id': SAVE_ID},
            12009: {'user_level': 80},
            15009: {'currency_list': []},
            17009: {'material_list': []},
        }
        self.own = {'hero_info_list': [{'hero_base_info': {'id': 1084}, 'unlock': 1}]}
        self.balances, self.sources = {}, {}

    def _commit(self, owner, action, body):
        tx = owner.make_intent(action, body, NOW, self.own, self.values,
                               self.balances, self.sources)
        items = owner.apply(tx, self.own, self.values, self.balances, self.sources)
        owner.discard_provider_updates()
        return tx, items

    def test_claim_is_computed_against_current_role_and_cannot_replay(self):
        owner = mode.Projector(self.values)
        self._commit(owner, 'begin', {'battle_id': 41, 'info_id': 1101, 'hero_ids': [1084]})
        self._commit(owner, 'result', {'battle_id': 41, 'outcome': 1, 'elapsed_ms': 910})
        tx = owner.make_intent('claim', {'reward_ids': [11001]}, NOW, self.own,
                               self.values, self.balances, self.sources)
        bad = deepcopy(tx)
        bad['items'][0]['num'] += 1
        before = deepcopy(vars(owner))
        with self.assertRaises(ValueError):
            owner.apply(bad, self.own, self.values, self.balances, self.sources)
        self.assertEqual((vars(owner), self.balances, self.sources), (before, {}, {}))
        items = owner.apply(tx, self.own, self.values, self.balances, self.sources)
        self.assertEqual(items, [{'id': 2, 'num': 1000}, {'id': 40414, 'num': 3}])
        self.assertEqual(self.balances, {2: 1000, 40414: 3})
        with self.assertRaises(ValueError):
            owner.apply(tx, self.own, self.values, self.balances, self.sources)
        self.assertEqual(self.balances, {2: 1000, 40414: 3})

    def test_frozen_schema11_rejects_core_class_and_current_schema_keeps_it(self):
        owner = mode.Projector(self.values)
        self._commit(owner, 'begin', {'battle_id': 41, 'info_id': 1101, 'hero_ids': [1084]})
        codec = Codec.__new__(Codec)
        raw = encode_state(owner, codec=codec, validate_root=False)
        self.assertEqual(vars(decode_state(raw, codec=codec, validate_root=False)), vars(owner))
        old = json.loads(raw)
        old.update(version=11, schema=V11_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, 'node-invalid'):
            decode_state(json.dumps(old).encode('ascii'), codec=codec, validate_root=False)
        owner._provider_updates = {32009: {}}
        with self.assertRaisesRegex(ValueError, 'object-fields-invalid'):
            encode_state(owner, codec=codec, validate_root=False)

    def test_inherited_provider_is_available_for_display_and_unavailable_for_mutation(self):
        captured = engine.render(engine.initial_state(SAVE_ID, NOW))
        values = {mode.CONTEXT_KEY: self.values[mode.CONTEXT_KEY], mode.PROVIDER_COMMAND: captured}
        owner = mode.Projector(values)
        self.assertEqual(owner.render_into({}), {mode.PROVIDER_COMMAND: captured})
        self.assertEqual(mode.allowed_targets(values)[mode.KIND], set())
        with self.assertRaisesRegex(ValueError, 'unmigrated-save'):
            owner.current(values, NOW)
