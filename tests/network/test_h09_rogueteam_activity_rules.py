from copy import deepcopy
from pathlib import Path
import unittest

from v5_server.business import h09_rogueteam_activity_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class RogueActivityViewTests(unittest.TestCase):
    def test_native_fifteen_row_tree_real_codec_and_local_window(self):
        unrelated = {'activity_id': 123456, 'start_time': 100, 'stop_time': 200,
                     'state': 2, 'theme': 3, 'template': 4}
        source = {'activity_list': [unrelated]}
        before = deepcopy(source)
        rendered = rules.activity_overlay(source)
        owned = deepcopy(source)
        self.assertIs(rules.activity_overlay(owned, owned=True), owned)
        self.assertEqual(owned, rendered)
        rows = {row['activity_id']: row for row in rendered['activity_list']}
        self.assertEqual(len(rows), 16)
        self.assertEqual(rows[123456], unrelated)
        self.assertEqual(rows[1100]['sub_activity_id_list'], [1101, 1102, 1103])
        self.assertEqual(rows[1103]['sub_activity_id_list'], [1104, 1105, 1106, 1113])
        self.assertEqual(rows[1106]['sub_activity_id_list'], list(range(1107, 1113)))
        self.assertEqual((rows[1101]['template'], rows[1000]['template']), (82, 402))
        for ident in rules.ACTIVITIES:
            self.assertEqual((rows[ident]['start_time'], rows[ident]['stop_time'], rows[ident]['state']),
                             (0, 0xffffffff, 1))
        codec = Codec(Path('v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)
        decoded = codec.decode('p11_pb.sc_11001', codec.encode('p11_pb.sc_11001', rendered))
        self.assertEqual(len(decoded['activity_list']), 16)
        self.assertEqual(source, before)
        self.assertEqual(rules.activity_overlay(rendered), rendered)

    def test_existing_native_rows_replaced_only_as_explicit_read_overlay(self):
        old = {'activity_list': [{'activity_id': 1101, 'start_time': 11, 'stop_time': 12,
                                 'state': 0, 'theme': 0, 'template': 82}]}
        snapshot = deepcopy(old)
        result = rules.activity_overlay(old)
        self.assertEqual(old, snapshot)
        self.assertEqual(result['activity_list'][0]['stop_time'], 0xffffffff)
        result['activity_list'][0]['sub_activity_id_list'].append(123)
        self.assertEqual(rules.activity_overlay(old)['activity_list'][0]['sub_activity_id_list'], [])

    def test_malformed_duplicate_or_boolean_sources_fail_without_repair(self):
        valid = {'activity_id': 1101, 'start_time': 0, 'stop_time': 0,
                 'state': 1, 'theme': 0, 'template': 82}
        bad = deepcopy(valid)
        bad['state'] = True
        for rows in ([valid, valid], [bad], [{'activity_id': True}], [dict(valid, unknown=1)]):
            provider = {'activity_list': deepcopy(rows)}
            before = deepcopy(provider)
            with self.assertRaises(ValueError):
                rules.activity_overlay(provider)
            self.assertEqual(provider, before)


if __name__ == '__main__':
    unittest.main()
