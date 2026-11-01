"""Synthetic GM mail fixtures keep provenance distinct from captured mail."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import test_h07_navigation as fixture
from v5_server.business.h07_navigation import NavigationCatalog, InitializationError
from v5_server.business.h07_mail_attachments import MailProjector
from v5_server.network.codec import Codec


class MailTestCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(fixture.SCHEMA_PATH.read_bytes(), fixture.SCHEMA_SHA256)

    def build(self):
        value = fixture._catalog_value(self.codec)
        value['format_version'] = 2
        value['additional_mails'] = []
        rewards_by_mail = (
            [
                (2, 2_000_000), (47, 25_000), (20002, 1),
                (40101, 1_000), (40102, 1_000), (40103, 500), (40104, 200),
                (40201, 1_000), (40202, 1_000), (40203, 1_000), (40301, 10_000),
                *((item, 2_000) for item in range(40302, 40310)),
                *((item, 100) for item in range(40411, 40416)),
            ],
            [
                (2, 3_000_000), *((item, 100) for item in range(40501, 40505)),
                *((item, 1_000) for item in range(40801, 40804)),
            ],
            [(2, 2_000_000), (40601, 500), (40602, 500), (40603, 500),
             (40604, 100), (40701, 100)],
            [
                (2, 3_000_000), (47, 75_000), (41201, 500), (40301, 5_000),
                *((item, 2_000) for item in range(40302, 40310)),
            ],
        )
        for ordinal, reward_pairs in enumerate(rewards_by_mail, 1):
            rewards = [{"id": item, "number": number} for item, number in reward_pairs]
            mail_id = (1 << 48) + ordinal
            summary = fixture._mail_item(self.codec, mail_id, 1, ordinal)
            summary.update(attach_flag=1, date=100, timeout_timestamp=200,
                           attachment_list=deepcopy(rewards))
            detail = fixture._mail_detail(mail_id, ordinal)
            detail['attachment_list'] = deepcopy(summary['attachment_list'])
            payload = json.dumps({'summary': summary, 'detail': detail},
                                 sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')
            value['additional_mails'].append({'source': 'local-test-fixture',
                'fixture_sha256': hashlib.sha256(payload).hexdigest(), 'summary': summary, 'detail': detail})
        return value

    def load(self, value):
        raw = fixture._json_bytes(value)
        return NavigationCatalog(raw, expected_sha256=hashlib.sha256(raw).hexdigest(), codec=self.codec,
            seed_records=fixture._seed_records(self.codec), seed_sha256=fixture.SEED_SHA256,
            session_config_sha256=fixture.SESSION_SHA256, schema_sha256=fixture.SCHEMA_SHA256)

    def test_growth_supply_claims_aggregate_without_altering_catalog(self):
        value = self.build()
        catalog = self.load(value)
        values = {15009: {'currency_list': []}, 17009: {'material_list': []}}
        projector = MailProjector(values, catalog)
        balances, sources, ledger = {}, {}, []
        initial = catalog.render_inbox({'role_transactions': [], 'mail_reads': []})
        expected = {}
        for addition in value['additional_mails']:
            for reward in addition['summary']['attachment_list']:
                expected[reward['id']] = expected.get(reward['id'], 0) + reward['number']
        for ordinal in range(1, 5):
            transaction = {'kind': 'mail_attachment_claim', 'target_id': (1 << 48) + ordinal,
                           'items': [], 'timestamp': 150}
            projector.apply(transaction, balances, sources)
            ledger.append(transaction)
        self.assertEqual(balances, expected)
        self.assertEqual(expected[2], 10_000_000)
        self.assertEqual(expected[47], 100_000)
        self.assertEqual(expected[41201], 500)
        self.assertEqual(expected[40803], 1_000)
        self.assertEqual(expected[40701], 100)
        self.assertEqual(expected[20002], 1)
        self.assertEqual(len(catalog.allowed_mail_ids), 7)
        self.assertEqual(catalog.render_inbox({'role_transactions': [], 'mail_reads': []}), initial)
        rendered = catalog.render_inbox({'role_transactions': ledger, 'mail_reads': []})
        self.assertTrue(all(row['attach_flag'] == 2 and row['read_flag'] == 2
                            for row in rendered['mail_list'] if row['id'] > (1 << 48)))
        replay_balances, replay_sources = {}, {}
        replay = MailProjector(values, catalog)
        for transaction in ledger:
            replay.apply(transaction, replay_balances, replay_sources)
        self.assertEqual((replay_balances, replay_sources), (balances, sources))
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            replay.apply(ledger[0], replay_balances, replay_sources)
        self.assertEqual((replay_balances, replay_sources), (balances, sources))

    def test_changed_fixture_hash_source_duplicate_and_detail_are_rejected(self):
        for mutation in ('hash', 'source', 'duplicate', 'detail'):
            value = self.build()
            addition = value['additional_mails'][0]
            if mutation == 'hash':
                addition['fixture_sha256'] = '0' * 64
            elif mutation == 'source':
                addition['source'] = 'official-capture'
            elif mutation == 'duplicate':
                value['additional_mails'].append(deepcopy(addition))
            else:
                addition['detail']['attachment_list'][0]['number'] += 1
            with self.subTest(mutation=mutation), self.assertRaises(InitializationError):
                self.load(value)

    def test_all_eight_attribute_materials_claim_once_and_replay(self):
        value = self.build()
        addition = value['additional_mails'][0]
        rewards = [{'id': item, 'number': 2000} for item in range(40302, 40310)]
        addition['summary']['attachment_list'] = deepcopy(rewards)
        addition['detail']['attachment_list'] = deepcopy(rewards)
        payload = json.dumps({'summary': addition['summary'], 'detail': addition['detail']},
                             sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')
        addition['fixture_sha256'] = hashlib.sha256(payload).hexdigest()
        catalog = self.load(value)
        original = deepcopy(value)
        transaction = {'kind': 'mail_attachment_claim', 'target_id': (1 << 48) + 1,
                       'items': [], 'timestamp': 150}
        seed = {17009: {'material_list': []}}
        balances, sources = {}, {}
        projector = MailProjector(seed, catalog)
        projector.apply(transaction, balances, sources)
        self.assertEqual(balances, {item: 2000 for item in range(40302, 40310)})
        self.assertEqual(set(sources.values()), {17009})
        with self.assertRaises(ValueError):
            projector.apply(transaction, balances, sources)
        restarted_balances, restarted_sources = {}, {}
        MailProjector(seed, self.load(value)).apply(transaction, restarted_balances, restarted_sources)
        self.assertEqual((balances, sources), (restarted_balances, restarted_sources))
        self.assertEqual(value, original)

    def test_display_only_and_instance_boxes_cannot_be_mail_rewards(self):
        from v5_server.business.h07_mail_attachments import validate_mail_rewards
        for item in (40310, 30041, 30043, 30047, 30048, 30060):
            with self.subTest(item=item), self.assertRaises(ValueError):
                validate_mail_rewards([{'id': item, 'number': 1}])

    def test_selectable_boxes_are_stored_unopened(self):
        from v5_server.business.h07_mail_attachments import validate_mail_rewards
        self.assertEqual(validate_mail_rewards([
            {'id': item, 'number': 1} for item in (30091, 30092, 30093)
        ]), [{'id': item, 'num': 1} for item in (30091, 30092, 30093)])


if __name__ == '__main__':
    unittest.main()
