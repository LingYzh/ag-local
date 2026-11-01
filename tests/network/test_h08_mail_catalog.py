"""Frozen catalogue completeness and the complete native claim path."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from tools.research.build_gm_mail_catalog import build, exclusion
from tools.research.current_config_tables import plain, read_constant_return
from v5_server.business import h08_gm
from v5_server.business.h08_mail_catalog import CATALOG_DOCUMENT, CATALOG_SHA256, DISPLAY_ITEMS, ITEM_ROWS
from v5_server.business.h07_mail_attachments import MailProjector, _PROVIDER_BY_ITEM, validate_mail_rewards
import test_h08_gm as gm_fixture


class FrozenMailCatalogTests(unittest.TestCase):
    def test_generated_artifact_is_reproducible_and_every_cfg_row_is_classified(self):
        module, audit = build()
        self.assertEqual((ROOT/'v5_server/business/h08_mail_catalog.py').read_text(encoding='utf8'), module)
        raw = (ROOT/'qa/h07/current-assets-20261016-d/ItemCfg.lua.bytes').read_bytes()
        cfg = plain(read_constant_return('ItemCfg.lua', raw))
        expected = {item['id'] for key, item in cfg.items()
                    if key.isdigit() and type(item) is dict and 'type' in item and exclusion(item) is None}
        self.assertEqual(set(_PROVIDER_BY_ITEM), expected)
        self.assertEqual(len(expected), 623)
        self.assertEqual(audit['total_items'], len(expected) + len(audit['excluded']))
        canonical = json.dumps(CATALOG_DOCUMENT, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
        self.assertEqual(CATALOG_SHA256, sha256(canonical.encode('ascii')).hexdigest())
        self.assertEqual({row['id'] for row in DISPLAY_ITEMS}, expected)
        self.assertEqual(len({row['category'] for row in DISPLAY_ITEMS}), 10)
        self.assertTrue(all(set(row) == {'id', 'name', 'category', 'category_name'} for row in DISPLAY_ITEMS))

    def test_every_catalog_item_claims_from_empty_providers_once_and_replays(self):
        class Catalog:
            allowed_mail_ids = set()
            rows = {}
            def attachment_claim_rule(self, item_id):
                return self.rows.get(item_id)
        catalog = Catalog()
        ledger = []
        for offset in range(0, len(ITEM_ROWS), 32):
            mail_id = 1000 + offset
            catalog.allowed_mail_ids.add(mail_id)
            catalog.rows[mail_id] = {'attach_flag': 1, 'date': 100, 'timeout_timestamp': 200,
                                    'attachment_list': [{'id': r['id'], 'number': 7} for r in ITEM_ROWS[offset:offset+32]]}
            ledger.append({'kind': 'mail_attachment_claim', 'target_id': mail_id, 'items': [], 'timestamp': 150})
        values = {15009: {'currency_list': []}, 17009: {'material_list': []}}
        original = deepcopy(values)
        balances, sources = {}, {}
        projector = MailProjector(values, catalog)
        for transaction in ledger:
            projector.apply(transaction, balances, sources)
        self.assertEqual(balances, {row['id']: 7 for row in ITEM_ROWS})
        self.assertEqual(sources, _PROVIDER_BY_ITEM)
        before = deepcopy((balances, sources))
        with self.assertRaisesRegex(ValueError, 'already-claimed'):
            projector.apply(ledger[0], balances, sources)
        self.assertEqual((balances, sources), before)
        replay_balances, replay_sources = {}, {}
        replay = MailProjector(values, catalog)
        for transaction in ledger:
            replay.apply(transaction, replay_balances, replay_sources)
        self.assertEqual((replay_balances, replay_sources), before)
        self.assertEqual(values, original)

    def test_special_and_unknown_rewards_reject_the_entire_mixed_mail(self):
        for item_id in (99999999, 12, 4, 48, 49, 20004, 20006, 30041, 30047, 40310,
                        13001, 210001, 2001, 90001, 5000):
            with self.subTest(item_id=item_id), self.assertRaises(ValueError):
                validate_mail_rewards([{'id': 5, 'number': 1}, {'id': item_id, 'number': 1}])


class ExpandedMailRuntimeTests(unittest.TestCase):
    def test_multitype_mail_batch_duplicates_and_reopen_use_normal_inventory(self):
        harness = gm_fixture.H08GmTests('runTest')
        harness.setUpClass()
        harness.setUp()
        self.addCleanup(harness.doCleanups)
        ids = (5, 33, 20001, 30091, 30012, 40901, 41001, 81084, 10001, 53164)
        seed_before = deepcopy(harness.plan._seed)
        seed_ids = {r['id'] for record in seed_before['records']
                    for field in ('currency_list', 'material_list')
                    for r in record['values'].get(field, [])}
        self.assertFalse(set(ids) & seed_ids)
        receipts = []
        for offset in (0, 5):
            payload = {'kind': 'mail', 'title': 'Expanded catalogue', 'sender': 'GM',
                       'body': 'Unopened inventory stacks', 'expiryDays': 3,
                       'attachments': [{'id': item_id, 'num': 11} for item_id in ids[offset:offset+5]]}
            request = harness._operation(payload, operation_id=str(uuid.uuid4()))
            prepared = h08_gm.prepare_send(harness.plan, request)
            receipt = h08_gm.commit_send(harness.plan, prepared)
            receipts.append(receipt['id'])
            self.assertTrue(h08_gm.prepare_send(harness.plan, request)['receipt']['duplicate'])
        frames = harness._rpc(30004, 'p30_pb.cs_30004', {'id': 0})
        result = harness._decode('p30_pb.sc_30005', frames[-1])
        self.assertEqual(result['result'], 0)
        self.assertTrue(set(receipts) <= set(result['success_mail_ids']))
        push = harness._decode('p17_pb.sc_17023', frames[0])
        pushed = {r['id']: r['num'] for r in push['normal_items']}
        self.assertEqual({item_id: pushed[item_id] for item_id in ids}, dict.fromkeys(ids, 11))
        state = harness.plan._settings_store.snapshot()
        balances, sources = {}, {}
        projected = harness.plan._role_projection(harness.plan._now(), state, balances, sources)
        self.assertEqual({item_id: projected[1][item_id] for item_id in ids}, dict.fromkeys(ids, 11))
        self.assertEqual({item_id: projected[2][item_id] for item_id in ids}, {i: _PROVIDER_BY_ITEM[i] for i in ids})
        # The selectable box itself exists; no contents were automatically expanded.
        self.assertNotIn(40302, projected[1])
        repeated = harness._rpc(30004, 'p30_pb.cs_30004', {'id': 0})
        self.assertEqual(harness._decode('p30_pb.sc_30005', repeated[-1]).get('attachment_list', []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), state)
        path = harness.plan._settings_store._path
        harness.plan._settings_store.close()
        harness.plan._settings_store = harness._open_role_store(harness.plan, path)
        reopened = harness.plan._settings_store.snapshot()
        self.assertEqual(reopened, state)
        replay = harness.plan._role_projection(harness.plan._now(), reopened, {}, {})
        self.assertEqual(replay[1:3], projected[1:3])
        self.assertEqual(harness.plan._seed, seed_before)


if __name__ == '__main__':
    unittest.main()
