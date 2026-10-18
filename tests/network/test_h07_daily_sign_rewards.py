from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from v5_server.business import h07_daily_sign_rewards as daily_sign_rewards


_ASSET_DIRECTORY = REPOSITORY_ROOT / 'qa' / 'h07' / 'current-daily-sign-20261018-root'
_ASSET_PATH = _ASSET_DIRECTORY / 'SignCfg.lua.bytes'
_MANIFEST_PATH = _ASSET_DIRECTORY / 'manifest.json'


class H07DailySignRewardsTests(unittest.TestCase):
    def test_source_hash_constants_are_public_and_pinned(self):
        self.assertEqual(
            daily_sign_rewards.SIGN_CFG_ASSET_SHA256,
            '1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225',
        )
        self.assertEqual(
            daily_sign_rewards.SIGN_CFG_BUNDLE_SHA256,
            'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
        )
        self.assertTrue({
            'SIGN_CFG_ASSET_SHA256',
            'SIGN_CFG_BUNDLE_SHA256',
        }.issubset(daily_sign_rewards.__all__))

    def test_october_sixth_reward(self):
        self.assertEqual(daily_sign_rewards.reward_for(10, 6), (20002, 1))

    def test_supported_reward_ids_are_monthly_rewards_only(self):
        expected = {1, 2, 20002, 20003, 30011, 40102, 40103, 40301, 40803}
        supported = daily_sign_rewards.supported_reward_ids()
        self.assertEqual(supported, expected)
        supported.add(-1)
        self.assertEqual(daily_sign_rewards.supported_reward_ids(), expected)

    def test_invalid_month_and_ordinal_inputs_are_rejected(self):
        for month in (0, 13, True, False, 1.0, '1'):
            with self.subTest(month=month):
                with self.assertRaises(ValueError):
                    daily_sign_rewards.reward_for(month, 1)

        for ordinal in (0, -1, True, False, 1.0, '1'):
            with self.subTest(ordinal=ordinal):
                with self.assertRaises(ValueError):
                    daily_sign_rewards.reward_for(10, ordinal)

    def test_missing_month_day_entries_do_not_fall_back(self):
        for month, ordinal in ((2, 30), (4, 31), (11, 31), (10, 32)):
            with self.subTest(month=month, ordinal=ordinal):
                with self.assertRaises(ValueError):
                    daily_sign_rewards.reward_for(month, ordinal)

    def test_packaged_table_matches_current_extracted_asset_when_available(self):
        if not _ASSET_PATH.is_file() or not _MANIFEST_PATH.is_file():
            self.skipTest('current extracted SignCfg.lua asset is unavailable')

        manifest = json.loads(_MANIFEST_PATH.read_text(encoding='utf-8'))
        self.assertEqual(manifest.get('source_sha256'), daily_sign_rewards.SIGN_CFG_BUNDLE_SHA256)
        self.assertIs(manifest.get('lua_executed'), False)
        self.assertIs(manifest.get('client_started'), False)

        signcfg_record = next(
            asset for asset in manifest.get('assets', [])
            if asset.get('name') == 'SignCfg.lua'
        )
        raw_asset = _ASSET_PATH.read_bytes()
        self.assertTrue(signcfg_record.get('found'))
        self.assertEqual(signcfg_record.get('sha256'), daily_sign_rewards.SIGN_CFG_ASSET_SHA256)
        self.assertEqual(hashlib.sha256(raw_asset).hexdigest(), daily_sign_rewards.SIGN_CFG_ASSET_SHA256)
        self.assertEqual(signcfg_record.get('bytes'), len(raw_asset))

        from tools.research.current_config_tables import plain, read_constant_return

        extracted = plain(read_constant_return('SignCfg.lua', raw_asset))
        expected = {
            (row['month'], row['day']): tuple(row['reward'])
            for key, row in extracted.items()
            if str(key).isdecimal() and row.get('month') in range(1, 13)
        }
        self.assertEqual(len(expected), 366)

        packaged = {}
        for month in range(1, 13):
            for ordinal in range(1, 32):
                try:
                    packaged[(month, ordinal)] = daily_sign_rewards.reward_for(
                        month, ordinal
                    )
                except ValueError:
                    pass

        self.assertEqual(packaged, expected)


if __name__ == '__main__':
    unittest.main()
