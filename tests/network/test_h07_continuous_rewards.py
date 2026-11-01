from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import h07_continuous_rewards as continuous_rewards


_ASSET_DIRECTORY = REPOSITORY_ROOT / 'qa' / 'h07' / 'current-daily-sign-20261018-root'
_MANIFEST_PATH = _ASSET_DIRECTORY / 'manifest.json'
_ASSET_PATHS = {
    'SignCfg.lua': _ASSET_DIRECTORY / 'SignCfg.lua.bytes',
    'ActivityCumulativeSignCfg.lua': _ASSET_DIRECTORY / 'ActivityCumulativeSignCfg.lua.bytes',
}
_ASSET_HASHES = {
    'SignCfg.lua': continuous_rewards.SIGN_CFG_ASSET_SHA256,
    'ActivityCumulativeSignCfg.lua': continuous_rewards.SEVEN_DAY_ACTIVITY_ASSET_SHA256,
}
_OFFICIAL_REWARD_RESEARCH_PATH = Path(
    r'C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\f258619e-b9ea-4e55-932a-3961f2353028\decoded-business-research-v1.json'
)


class H07ContinuousRewardsTests(unittest.TestCase):
    def test_source_hash_constants_are_public_and_pinned(self):
        self.assertEqual(continuous_rewards.SEVEN_DAY_ACTIVITY_ID, 4400101)
        self.assertEqual(
            continuous_rewards.SIGN_CFG_ASSET_SHA256,
            '1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225',
        )
        self.assertEqual(
            continuous_rewards.SEVEN_DAY_ACTIVITY_ASSET_SHA256,
            '1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313',
        )
        self.assertEqual(
            continuous_rewards.CURRENT_BUNDLE_SHA256,
            'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
        )
        self.assertEqual(
            continuous_rewards.OFFICIAL_REWARD_CAPTURE_SHA256,
            'b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da',
        )
        self.assertEqual(continuous_rewards.MONTHLY_CARD_REWARD, (1, 90))
        self.assertTrue({
            'SEVEN_DAY_ACTIVITY_ID',
            'SIGN_CFG_ASSET_SHA256',
            'SEVEN_DAY_ACTIVITY_ASSET_SHA256',
            'CURRENT_BUNDLE_SHA256',
            'OFFICIAL_REWARD_CAPTURE_SHA256',
            'MONTHLY_CARD_REWARD',
        }.issubset(continuous_rewards.__all__))

    def test_seven_day_rewards(self):
        expected = (
            (38, 20),
            (20003, 20),
            (24, 80),
            (38, 20),
            (20003, 30),
            (24, 100),
            (32, 2000),
        )
        self.assertEqual(
            tuple(
                continuous_rewards.reward_for_seven_day(
                    continuous_rewards.SEVEN_DAY_ACTIVITY_ID, ordinal
                )
                for ordinal in range(1, 8)
            ),
            expected,
        )

    def test_october_eighteenth_after_five_claims_is_day_six_reward(self):
        # The 17th's fifth claim matches SignCfg 30005; the next ordinal is 6.
        self.assertEqual(
            continuous_rewards.reward_for_seven_day(
                continuous_rewards.SEVEN_DAY_ACTIVITY_ID, 5
            ),
            (20003, 30),
        )
        self.assertEqual(
            continuous_rewards.reward_for_seven_day(
                continuous_rewards.SEVEN_DAY_ACTIVITY_ID, 6
            ),
            (24, 100),
        )

    def test_repeated_sign_preserves_cumulative_count_and_cycles_only_rewards(self):
        for count, ordinal in ((7, 7), (8, 1), (14, 7), (15, 1), (21, 7), (22, 1)):
            with self.subTest(count=count):
                self.assertEqual(
                    continuous_rewards.reward_for_cumulative_sign(4400101, count),
                    continuous_rewards.reward_for_seven_day(4400101, ordinal),
                )
        for count in (0, -1, True, 1.0, '8', None, 0x100000000):
            with self.subTest(count=count), self.assertRaises(ValueError):
                continuous_rewards.reward_for_cumulative_sign(4400101, count)
        with self.assertRaises(ValueError):
            continuous_rewards.reward_for_cumulative_sign(4400102, 8)

    def test_supported_reward_ids_include_packaged_and_observed_rewards(self):
        expected = {24, 32, 38, 20003}
        expected.add(continuous_rewards.MONTHLY_CARD_REWARD[0])
        supported = continuous_rewards.supported_reward_ids()
        self.assertEqual(supported, expected)
        supported.add(-1)
        self.assertEqual(continuous_rewards.supported_reward_ids(), expected)

    def test_invalid_activity_and_ordinal_inputs_are_rejected(self):
        for activity_id in (0, 4400102, True, False, 4400101.0, '4400101', None):
            with self.subTest(activity_id=activity_id):
                with self.assertRaises(ValueError):
                    continuous_rewards.reward_for_seven_day(activity_id, 1)

        for ordinal in (0, -1, 8, True, False, 1.0, '1', None):
            with self.subTest(ordinal=ordinal):
                with self.assertRaises(ValueError):
                    continuous_rewards.reward_for_seven_day(
                        continuous_rewards.SEVEN_DAY_ACTIVITY_ID, ordinal
                    )

    def test_packaged_table_matches_both_pinned_config_assets(self):
        self.assertTrue(_MANIFEST_PATH.is_file(), 'pinned config manifest is missing')
        for path in _ASSET_PATHS.values():
            self.assertTrue(path.is_file(), 'pinned config asset is missing: %s' % path.name)

        manifest = json.loads(_MANIFEST_PATH.read_text(encoding='utf-8'))
        self.assertEqual(
            manifest.get('source_sha256'), continuous_rewards.CURRENT_BUNDLE_SHA256
        )
        self.assertIs(manifest.get('lua_executed'), False)
        self.assertIs(manifest.get('client_started'), False)

        asset_records = {
            asset.get('name'): asset for asset in manifest.get('assets', [])
            if asset.get('name') in _ASSET_PATHS
        }
        self.assertEqual(set(asset_records), set(_ASSET_PATHS))
        for name, path in _ASSET_PATHS.items():
            raw_asset = path.read_bytes()
            digest = hashlib.sha256(raw_asset).hexdigest()
            record = asset_records[name]
            self.assertTrue(record.get('found'))
            self.assertEqual(_ASSET_HASHES[name], digest)
            self.assertEqual(record.get('sha256'), digest)
            self.assertEqual(record.get('bytes'), len(raw_asset))

        from tools.research.current_config_tables import plain, read_constant_return

        sign_cfg = plain(
            read_constant_return('SignCfg.lua', _ASSET_PATHS['SignCfg.lua'].read_bytes())
        )
        activity_cfg = plain(read_constant_return(
            'ActivityCumulativeSignCfg.lua',
            _ASSET_PATHS['ActivityCumulativeSignCfg.lua'].read_bytes(),
        ))
        activity_row = activity_cfg[str(continuous_rewards.SEVEN_DAY_ACTIVITY_ID)]
        config_ids = activity_row['config_list']
        self.assertEqual(activity_row['repeated'], int(continuous_rewards.SEVEN_DAY_REPEATED))
        self.assertEqual(len(config_ids), continuous_rewards.SEVEN_DAY_PERIOD)
        self.assertEqual(config_ids, list(range(30001, 30008)))

        expected = {}
        for ordinal, config_id in enumerate(config_ids, start=1):
            row = sign_cfg[str(config_id)]
            self.assertEqual(row['id'], config_id)
            self.assertEqual(row['day'], ordinal)
            expected[ordinal] = tuple(row['reward'])
        self.assertEqual(len(expected), 7)

        packaged = {
            ordinal: continuous_rewards.reward_for_seven_day(
                continuous_rewards.SEVEN_DAY_ACTIVITY_ID, ordinal
            )
            for ordinal in range(1, 8)
        }
        self.assertEqual(packaged, expected)

    def test_monthly_card_reward_is_scoped_to_pinned_own_account_capture(self):
        self.assertTrue(
            _OFFICIAL_REWARD_RESEARCH_PATH.is_file(),
            'pinned official reward research JSON is missing',
        )
        capture = json.loads(_OFFICIAL_REWARD_RESEARCH_PATH.read_text(encoding='utf-8'))
        self.assertEqual(
            capture.get('capture_sha256'),
            continuous_rewards.OFFICIAL_REWARD_CAPTURE_SHA256,
        )
        rows = capture.get('rows', [])
        card_request = next(
            row for row in rows
            if row.get('command') == 34024
            and row.get('direction') == 'client_to_server'
        )
        card_balance = next(
            row for row in rows
            if row.get('command') == 17023
            and row.get('direction') == 'server_to_client'
            and {'id': 1, 'num': 1365} in row.get('values', {}).get('normal_items', [])
        )
        card_response = next(
            row for row in rows
            if row.get('command') == 34025
            and row.get('direction') == 'server_to_client'
        )
        self.assertLess(card_request['timestamp_ns'], card_balance['timestamp_ns'])
        self.assertLess(card_balance['ordinal'], card_response['ordinal'])
        self.assertLessEqual(card_balance['timestamp_ns'], card_response['timestamp_ns'])
        self.assertEqual(card_response.get('values', {}).get('result'), 0)
        self.assertEqual(card_response.get('values', {}).get('is_sign'), 1)
        self.assertEqual(
            card_response.get('values', {}).get('reward_list'),
            [{'id': 1, 'num': 90}],
        )
        self.assertEqual(continuous_rewards.MONTHLY_CARD_REWARD, (1, 90))

        activity_request = next(
            row for row in rows
            if row.get('command') == 11010
            and row.get('direction') == 'client_to_server'
            and row.get('values', {}).get('activity_id') == continuous_rewards.SEVEN_DAY_ACTIVITY_ID
        )
        fifth_claim = next(
            row for row in rows
            if row.get('command') == 11011
            and row.get('direction') == 'server_to_client'
            and row.get('values', {}).get('item_list') == [{'id': 20003, 'num': 30}]
        )
        self.assertLess(activity_request['timestamp_ns'], fifth_claim['timestamp_ns'])
        fifth_reward = fifth_claim['values']['item_list'][0]
        self.assertEqual(
            continuous_rewards.reward_for_seven_day(
                continuous_rewards.SEVEN_DAY_ACTIVITY_ID, 5
            ),
            (fifth_reward['id'], fifth_reward['num']),
        )


if __name__ == '__main__':
    unittest.main()
