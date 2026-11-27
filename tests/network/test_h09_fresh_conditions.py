"""Regression anchors for immutable pre-policy-10 fresh accounts."""
from datetime import datetime, timezone
from pathlib import Path
import unittest
import tempfile
import sys

from v5_server.business import h07_account_snapshot as fresh


class FreshLegacyPolicyTests(unittest.TestCase):
    def test_frozen_policy_outputs_for_both_branches(self):
        expected = [
            ('66ded14ff66b40ab9c6a174ae50de6f4911befd514c2d7cf791d8dd01a1f9be8', '8d11203f4c0efe7d3ddd21332fc0af53bf5553e9daac0ded58811a5ea7c02818'),
            ('d469be9eebb7d9d3821b71dd0d7563470c8a3d73459d2b5ee7186ef9d20882f1', '36d5d2e44368cbdd2ae16788b53dd1ec2ea835af9a3ef2b7f803e2e1f5e253ba'),
            ('d93b3e6a801455cea0837bb369210cd56e770ca41556982b4d6f978d0a1e95c5', '70abbb739dafac34ef642df8846f10332b1358517139d64cfbafaf270dfb7a12'),
            ('afd38c905b834dfeda496ff560534e0df0e027d74705d6908ae7ffcc81f6094b', 'c7904d68a33a65e1398910ffa6eae61e07e7b01a2fdf327e6d377a5eca8fd5e2'),
            ('baa780c86b83f09a3f86505266385c93f0e46189bf6e059a31e86d6489fd5cb7', '9e9b6836f2187f47d629af05e1a94b36d501d8a4f44c339caa7c9d85229656ea'),
            ('8fa74bf8a06d1f40bc1bb47229dc262b16bccf4f34f69a718d124ddb9f42a5f7', 'c179fa8268b09141eac5c1236c1461fbe5bee9b8ff356b93594984487f6fd50d'),
            ('db9fc5db3937baf6a78385a2b418725078fb216a65ba6eb39e1dc9ed09cb2143', '9d24b8934e00c667309271f8976b5e5995544e959861c7f45011344f6c4c225e'),
            ('9bd7bdb21a45c00ed4a19ad21f2c77d73543d590f43bc92104efdf25d7312cdf', '7aa1991066ad17e4dd1ac4877fec60429168209c75b31febc51991f30f3916b8'),
            ('43dd765e3e1502b845e6efb79a8bcf48c793162ff9a8f6d6eb18c763be6a8376', '97161534bb3763eadd6f304b6cba08ef2cc6d99978ad6826c3b07034a7aef8ab'),
        ]
        schema = (Path(__file__).resolve().parents[2] /
                  'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        presets = [fresh.FRESH_PRESET_V1] * 3 + [getattr(fresh, 'FRESH_PRESET_V' + str(i)) for i in range(2, 8)]
        for index, (preset, hashes) in enumerate(zip(presets, expected), 1):
            policy = getattr(fresh, 'FRESH_POLICY_V' + str(index))
            for skip, expected_hash in zip((False, True), hashes):
                with self.subTest(policy=index, skip=skip):
                    value = fresh._build_fresh_save(preset, '3' * 64, 'Fixture', skip, schema,
                        policy=policy, now=datetime(2026, 11, 10, tzinfo=timezone.utc))
                    self.assertEqual(fresh.fresh_digest(value), expected_hash)

    def test_new_policy_codec_admission_and_branch_baseline(self):
        from v5_server.business.h07_initialization import _load_current_codec
        from v5_server.business.h07_task_rewards import FRESH_PLOT_PHASES
        from v5_server.business import h08_configured_shop, h08_configured_shop_rules, h08_draw_queries
        schema = (Path(__file__).resolve().parents[2] /
                  'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()
        codec = _load_current_codec(schema)
        for skip in (False, True):
            with self.subTest(skip=skip):
                artifacts = fresh.build_fresh_save(fresh.FRESH_PRESET, '3' * 64, 'Fixture', skip, schema,
                                                   now=datetime(2026, 11, 10, tzinfo=timezone.utc))
                records = {row['command']: row['values'] for row in artifacts['seed']['records']}
                for row in artifacts['seed']['records']:
                    codec.encode(row['message'], row['values'])
                plan = fresh.OwnAccountPlan(schema, fresh.fresh_encode(artifacts['content']),
                    fresh.fresh_encode(artifacts['seed']), fresh.fresh_encode(artifacts['plan']),
                    session_config_sha256='3' * 64)
                plan.configure_navigation(fresh.fresh_encode(artifacts['navigation']), fresh.fresh_digest(artifacts['navigation']))
                plan.configure_progression(fresh.fresh_encode(artifacts['progression']), fresh.fresh_digest(artifacts['progression']))
                from v5_server.business.h07_daily_sign_rewards import SIGN_CFG_ASSET_SHA256
                from v5_server.business.h07_continuous_rewards import SEVEN_DAY_ACTIVITY_ASSET_SHA256, OFFICIAL_REWARD_CAPTURE_SHA256
                from v5_server.business.h07_role_transactions import RULES_SHA256
                with tempfile.TemporaryDirectory() as directory:
                    config = {'format_version': 7, 'path': str(Path(directory)/'save.json'),
                              'binding': plan._settings_binding,
                              'archive_text_policy': {'format_version': 2,
                                  'initialization_policy_sha256': fresh.fresh_digest(fresh.FRESH_POLICY),
                                  'preset_sha256': fresh.fresh_digest(fresh.FRESH_PRESET),
                                  'seed_sha256': fresh.fresh_digest(artifacts['seed']), 'archives': {}},
                              'navigation_catalog_sha256': fresh.fresh_digest(artifacts['navigation']),
                              'progression_catalog_sha256': fresh.fresh_digest(artifacts['progression']),
                              'daily_sign_asset_sha256': SIGN_CFG_ASSET_SHA256,
                              'seven_day_activity_asset_sha256': SEVEN_DAY_ACTIVITY_ASSET_SHA256,
                              'reward_capture_sha256': OFFICIAL_REWARD_CAPTURE_SHA256,
                              'role_gift_rules_sha256': RULES_SHA256}
                    try:
                        plan.configure_settings(fresh.fresh_encode(config))
                        plan._encode_provider_bodies(plan._now())
                    finally:
                        plan.close()
                rows = {row['id']: row for row in records[28001]['assignment_list']}
                self.assertTrue(set(FRESH_PLOT_PHASES[1]) <= rows.keys())
                self.assertFalse(set(FRESH_PLOT_PHASES[2]) & rows.keys())
                self.assertEqual(rows[32900]['progress'], 7 if skip else 0)
                self.assertTrue(all(rows[i]['progress'] == int(skip) for i in range(32901, 32908)))
                self.assertTrue(all(not row['complete_flag'] for row in rows.values()))
                self.assertEqual(records[17027], {'version': 2, 'open_sign': True, 'login_days': 0, 'award_ids': []})
                self.assertEqual(len(records[16015]['draw_info_list']), 6)
                self.assertEqual(set(h08_draw_queries._draw_state_by_pool(records[16015])),
                                 set(h08_draw_queries._DETAIL_POOL_IDS))
                self.assertTrue(all(not row['ssr_draw_times'] and not row['up_times']
                                    for row in records[16015]['draw_info_list']))
                self.assertEqual(h08_configured_shop.allowed_targets(records)['configured_shop_purchase'],
                                 set(h08_configured_shop_rules.SHOP_IDS))
                self.assertTrue(all(not good['buy_times'] for shop in records[20009]['shop_item_list']
                                    for good in shop['goods_list']))
                self.assertEqual(records[34031]['battlepass_list_id'], 20033)
                self.assertEqual(records[34031]['pay_level'], 0)
                self.assertEqual(records[34031]['receive_info'], [])

    def test_phase_requires_all_claims_and_uses_earlier_validated_clears(self):
        from v5_server.business.h07_task_rewards import TaskProjector, FRESH_PLOT_PHASES
        completed = [{'id': i, 'clear_times': 1, 'star_list': [1, 1, 1]}
                     for i in range(1030001, 1030008)]
        values = {0: {'fresh_policy_version': 10}, 24009: {'user_chapter_list': completed},
                  28001: {'assignment_list': []}}
        projector = TaskProjector(values)
        self.assertEqual(projector.tasks[32900]['progress'], 7)
        self.assertFalse(set(FRESH_PLOT_PHASES[2]) & projector.tasks.keys())
        for ident in FRESH_PLOT_PHASES[1][:-1]:
            projector.tasks[ident]['complete_flag'] = 1
        projector._ensure_fresh_plot()
        self.assertFalse(set(FRESH_PLOT_PHASES[2]) & projector.tasks.keys())
        projector.tasks[FRESH_PLOT_PHASES[1][-1]]['complete_flag'] = 1
        projector._ensure_fresh_plot()
        self.assertTrue(set(FRESH_PLOT_PHASES[2]) <= projector.tasks.keys())
        self.assertTrue(all(projector.tasks[i]['complete_flag'] == 0 for i in FRESH_PLOT_PHASES[2]))
        self.assertEqual(projector._ensure_fresh_plot(), [])

    def test_complete_public_plot_metadata_and_instance_reward_classification(self):
        from v5_server.business.h07_task_rewards import FRESH_PLOT_PHASES, FRESH_PLOT_STAGES, FRESH_PLOT_EXTRA_RULES
        from v5_server.business.h08_item_grants import task_instance_rewards
        all_ids = [ident for ids in FRESH_PLOT_PHASES.values() for ident in ids]
        self.assertEqual((len(FRESH_PLOT_PHASES), len(all_ids), len(set(all_ids))), (37, 614, 614))
        self.assertEqual((len(FRESH_PLOT_STAGES), len(FRESH_PLOT_EXTRA_RULES)), (577, 40))
        self.assertTrue(all(task_instance_rewards(ident) for ident in FRESH_PLOT_EXTRA_RULES))

    def test_real_rpc_single_and_batch_instance_frames(self):
        from copy import deepcopy
        from v5_server.business import h07_role_transactions as role
        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec
        network_tests = Path(__file__).resolve().parent
        sys.path.insert(0, str(network_tests))
        from test_h07_task_reward_rpc import _TaskRewardRpcHarness, _values, _NOW, _SCHEMA_PATH
        codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)
        for batch in (False, True):
            with self.subTest(batch=batch), tempfile.TemporaryDirectory() as directory:
                values = _values()
                values[13009] = {'equip_list': []}
                values[46011] = {'servant_list': []}
                values[24009] = {'user_chapter_list': [
                    {'id': i, 'clear_times': 1, 'star_list': [1, 1, 1]} for i in range(1030001, 1030008)]}
                values[28001]['assignment_list'] = [
                    {'id': ident, 'progress': 7 if ident == 32900 else 1,
                     'complete_flag': 0, 'expired_timestamp': 0} for ident in range(32900, 32908)]
                harness = _TaskRewardRpcHarness(Path(directory)/'save.json', codec, values)
                plan = harness.plan
                plan._seed['initialization_policy_sha256'] = fresh.fresh_digest(fresh.FRESH_POLICY)
                plan._values[0] = {'fresh_policy_version': 10}
                def project(now, settings, balances, sources, *, values=None, provider_overlays=None):
                    return role.project_role_transactions(deepcopy(plan._values) if values is None else values,
                        settings, now, balances, sources, provider_overlays=provider_overlays)
                plan._role_projection = project
                request = {'id_list': [32901, 32902], 'type': 0} if batch else {'id': 32901}
                _frame, frames = harness.request_command(28014 if batch else 28010, 1, 0, request)
                decoded = [(frame.command, codec.decode('p%d_pb.sc_%d' % (frame.command//1000, frame.command), frame.body))
                           for frame in frames]
                result = next(value for command, value in decoded if command == (28015 if batch else 28011))
                self.assertEqual(result['result'], 0)
                notification = next(value for command, value in decoded if command == 17023)
                self.assertEqual(len(notification['equip_list']), 2 if batch else 1)
                self.assertEqual(plan._settings_store.snapshot()['revision'], 1)
                self.assertEqual(len(plan._settings_store.snapshot()['role_transactions']), 2 if batch else 1)
                _frame, retry = harness.request_command(28010, 2, 0, {'id': 32901})
                self.assertEqual(plan._settings_store.snapshot()['revision'], 1)
                self.assertFalse(any(frame.command == 17023 for frame in retry))
                plan._settings_store.close()


if __name__ == '__main__':
    unittest.main()
