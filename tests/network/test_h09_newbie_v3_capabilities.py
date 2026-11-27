"""Pure acquisition-index checks; synthetic qualification, no native progress."""
from copy import deepcopy
from unittest import TestCase

from tests.network.test_h09_newbie_v3_state_codec import _values, _own, _wallet, _NOW
from v5_server.business import h09_newbie_v3_projector as mode
from v5_server.business import h09_newbie_v3_data as data
from v5_server.business.h08_hero_choice import hero_targets
from v5_server.business.h09_receipts import extract_role_capability_delta
from v5_server.business.h07_settings_store import SettingsStoreError


class NewbieCapabilityTests(TestCase):
    def setUp(self):
        self.values, self.own = _values(), _own()
        self.balances, self.sources = _wallet()
        self.mode = mode.Projector(self.values)
        tx = self.intent(mode.ACTION_ACTIVATE, {'stage_id': data.UNLOCK_STAGE_ID})
        self.mode.apply(tx, self.own, self.values, self.balances, self.sources)

    def intent(self, action, body):
        return mode.make_intent(self.mode, action, body, _NOW + 1,
            self.own, self.values, self.balances, self.sources)

    def test_actual_sign_hero_gets_exact_original_followup_targets(self):
        tx = self.intent(mode.ACTION_CLAIM_SIGN, {})
        self.assertEqual(tx['items'], [{'id': 1037, 'num': 1}])
        result = extract_role_capability_delta(tx, highwater={'servant': 7001, 'equipment': 0})
        self.assertEqual(result['granted'],
            {name: sorted(ids) for name, ids in hero_targets(1037, allow_choice_templates=True).items()})
        self.assertEqual(result['highwater'], {'servant': 7001, 'equipment': 0})
        self.assertTrue(all(row['namespace'].startswith('role-target:') for row in result['indexes']))

    def test_level60_uid_is_permanent_highwater_even_after_instance_consumption(self):
        tx = self.intent(mode.ACTION_CLAIM_LEVEL, {'level': 60, 'servant_uids': [7002]})
        self.assertEqual(tx['items'], [{'id': 2540999, 'num': 1}])
        highwater = {'servant': 7001, 'equipment': 0}
        before = deepcopy((tx, highwater))
        result = extract_role_capability_delta(tx, highwater=highwater)
        self.assertEqual((tx, highwater), before)
        self.assertEqual(result['granted'], {'servant_lock': [7002], 'servant_refine': [7002]})
        self.assertEqual(result['highwater'], {'servant': 7002, 'equipment': 0})
        self.assertIn({'namespace': 'role-instance-highwater', 'kind': 'map',
                       'entries': [('servant', 7002)]}, result['indexes'])
        # Removal of a physical instance cannot lower the permanent allocator.
        with self.assertRaises(SettingsStoreError):
            extract_role_capability_delta(tx, highwater=result['highwater'])
        later = self.intent(mode.ACTION_CLAIM_LEVEL, {'level': 60, 'servant_uids': [7003]})
        self.assertEqual(extract_role_capability_delta(later,
            highwater=result['highwater'])['highwater']['servant'], 7003)

    def test_only_instance_claim_requires_indexed_highwater_and_skips_are_denied(self):
        sign = self.intent(mode.ACTION_CLAIM_SIGN, {})
        self.assertTrue(extract_role_capability_delta(sign, highwater={})['granted'])
        cash = self.intent(mode.ACTION_CLAIM_LEVEL, {'level': 20, 'servant_uids': []})
        self.assertEqual(extract_role_capability_delta(cash, highwater={})['granted'], {})
        servant = self.intent(mode.ACTION_CLAIM_LEVEL, {'level': 60, 'servant_uids': [7002]})
        with self.assertRaisesRegex(ValueError, 'instance-highwater-required'):
            extract_role_capability_delta(servant, highwater={})
        with self.assertRaises(SettingsStoreError):
            extract_role_capability_delta(servant, highwater={'servant': 7000, 'equipment': 0})
        bad = deepcopy(servant)
        bad['request']['body']['servant_uids'] = [True]
        with self.assertRaises(SettingsStoreError):
            extract_role_capability_delta(bad, highwater={'servant': 7001, 'equipment': 0})
