from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
import tempfile
import unittest

from tools.deploy.fresh_save import digest, encode
from v5_server.business.h07_account_snapshot import (
    OwnAccountPlan, InitializationError, FRESH_POLICY_V1, FRESH_POLICY_V2, FRESH_POLICY_V3, FRESH_POLICY_V4, FRESH_POLICY_V5, FRESH_POLICY_V6, FRESH_POLICY_V7, FRESH_POLICY_V8, FRESH_POLICY_V9 as POLICY, FRESH_PRESET_V1, FRESH_PRESET_V2, FRESH_PRESET_V3, FRESH_PRESET_V4, FRESH_PRESET_V5, FRESH_PRESET_V6, FRESH_PRESET_V7 as PRESET, _build_fresh_save,
)
from v5_server.business.h08_normal_guides_rules import NORMAL_GUIDE_IDS, RULES_SHA256 as NORMAL_GUIDE_RULES_SHA256
from v5_server.business.h06_session import SessionBroker, SessionConfig
from v5_server.network.framing import ClientFrame
from v5_server.business.h07_daily_sign_rewards import SIGN_CFG_ASSET_SHA256
from v5_server.business.h07_continuous_rewards import SEVEN_DAY_ACTIVITY_ASSET_SHA256, OFFICIAL_REWARD_CAPTURE_SHA256
from v5_server.business.h07_role_transactions import RULES_SHA256

SCHEMA = (Path(__file__).resolve().parents[2] / 'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes()


def build(preset, session, name, skip, schema, **kwargs):
    return _build_fresh_save(preset, session, name, skip, schema, policy=POLICY, **kwargs)


def _preset_for(policy):
    return PRESET if policy is POLICY else FRESH_PRESET_V6 if policy is FRESH_POLICY_V8 else FRESH_PRESET_V5 if policy is FRESH_POLICY_V7 else FRESH_PRESET_V4 if policy is FRESH_POLICY_V6 else FRESH_PRESET_V3 if policy is FRESH_POLICY_V5 else FRESH_PRESET_V2 if policy is FRESH_POLICY_V4 else FRESH_PRESET_V1


class FreshSaveTests(unittest.TestCase):
    def make_plan(self, artifacts, session):
        return OwnAccountPlan(SCHEMA, encode(artifacts['content']), encode(artifacts['seed']),
                              encode(artifacts['plan']), session_config_sha256=session)

    def test_two_independent_sessions_configure_and_encode(self):
        self.assertEqual(POLICY['format_version'], 9)
        self.assertEqual(digest(FRESH_POLICY_V8), '816a789e9b57b173258e64833f1334998469059d160ba0924900539021dff611')
        self.assertEqual(digest(FRESH_PRESET_V6), 'ac77222c423b336c4db2f608de85056bf470c278aa49ad7b1d567396438f5d99')
        self.assertEqual(digest(FRESH_POLICY_V7), 'b9a6a09123312267c2e451e49960b0a69626a52d6406706cfac3bdbb43b6b088')
        self.assertEqual(digest(FRESH_PRESET_V5), 'ade88119cd57c5f8f2449587cbb6d747a8b9805d669ef4b38609601f532ed0df')
        self.assertEqual(digest(FRESH_POLICY_V6), 'b31639e0a5b4b8803fda82fb5a1536ec4c3b82ab59d78c7f5fd721d9d930bf26')
        self.assertEqual(digest(FRESH_PRESET_V4), 'e82b24d65334e6f8a1d79c447e0b382143a0f341c3162e9ce9d80d5ee8a174e1')
        self.assertEqual(digest(FRESH_POLICY_V5), '9f62bc8373bd3d67e70d4e37e921c8d5b73a7e35c7e61872b11dadd155f03896')
        self.assertEqual(digest(FRESH_PRESET_V3), '0228db202c0383625212f57e4e5b1903bc65d2b73353f983487d1865a8ea65b2')
        self.assertEqual(digest(FRESH_POLICY_V4), '4c1b9331a57e9a125228b9d2745bd866fb82b4e35ec6c163bd7c15fe7e957809')
        self.assertEqual(digest(FRESH_PRESET_V2), 'cfa34815ef328b19e570a4285333f14ecaa4514b778dde21561e62b39f9c87e3')
        self.assertEqual(digest(FRESH_POLICY_V3), '732597fc0f7292d9b96c8af599b969474f03c78c60efe000e238fadfbf2680e4')
        self.assertEqual(digest(FRESH_PRESET_V1), '52f77eaae43e4d0f284b18673a5691b01c700d80449333f84554425a691831c4')
        self.assertEqual(digest(FRESH_POLICY_V2), '2033cd7aa89635c9fab5a2806d5232a4546ac7c3e6b305fdc9ae61c5d1109454')
        self.assertEqual(POLICY['normal_guide_rules_sha256'], NORMAL_GUIDE_RULES_SHA256)
        self.assertEqual(digest(FRESH_POLICY_V1), '470178221d7c3f87ebfaed7437a2f9a6c6ff477bae9d00a3aca20c0a6475dd5b')
        for policy, session, skip in ((POLICY, 'a' * 64, False), (POLICY, 'b' * 64, True),
                                      (FRESH_POLICY_V1, 'c' * 64, False), (FRESH_POLICY_V1, 'd' * 64, True),
                                      (FRESH_POLICY_V2, '8' * 64, False), (FRESH_POLICY_V2, '6' * 64, True),
                                      (FRESH_POLICY_V3, '5' * 64, False), (FRESH_POLICY_V3, '4' * 64, True),
                                      (FRESH_POLICY_V4, '2' * 64, False), (FRESH_POLICY_V4, '1' * 64, True),
                                      (FRESH_POLICY_V5, '9' * 64, False), (FRESH_POLICY_V5, '7' * 64, True),
                                      (FRESH_POLICY_V6, '3' * 64, False), (FRESH_POLICY_V6, '0' * 64, True),
                                      (FRESH_POLICY_V7, 'c' * 64, False), (FRESH_POLICY_V7, 'd' * 64, True),
                                      (FRESH_POLICY_V8, 'c' * 64, False), (FRESH_POLICY_V8, 'd' * 64, True)):
            preset = _preset_for(policy)
            artifacts = _build_fresh_save(preset, session, 'New Player', skip, SCHEMA, policy=policy)
            self.assertEqual(artifacts['seed']['session_config_sha256'], session)
            records = {row['command']: row['values'] for row in artifacts['seed']['records']}
            expected_guides = (sorted(NORMAL_GUIDE_IDS) if policy['format_version'] >= 2 else [501]) if skip else []
            self.assertEqual(records[12011]['mod_guide_list'], expected_guides)
            self.assertEqual(records[12111]['mod_guide_list'], [])
            expected_scenes = [{'id': 6000, 'lasted_time': 0}, {'id': 6100, 'lasted_time': 0}]
            self.assertEqual(records[32009]['poster_background_list'],
                             expected_scenes if policy['format_version'] >= 5 else [])
            if policy['format_version'] >= 5:
                self.assertEqual({row['id'] for row in expected_scenes}, set(artifacts['content']['allowed_scenes']))
                self.assertIn(records[32009]['poster_background_id'], {row['id'] for row in expected_scenes})
                self.assertIn(6100, {row['id'] for row in expected_scenes})  # last home_sence_default
            self.assertEqual(records.get(12029), {'id': 4} if policy['format_version'] >= 3 else None)
            if policy['format_version'] >= 8:
                from v5_server.business import (h08_battle_preferences, h08_expired_materials,
                    h08_chapter_rewards, h08_letter_read_marks, h08_loading_preferences,
                    h07_role_collections, h07_formations, h07_task_rewards)
                h08_battle_preferences._validated_provider(records[13057])
                self.assertEqual(h08_expired_materials._validated_provider(records[17007])[1], {})
                h08_chapter_rewards._validated_claim_provider(records[24017])
                self.assertEqual(h08_letter_read_marks._letters(records[30017])[2], {})
                self.assertEqual(h07_role_collections.initial_picture_state(records), {})
                self.assertEqual(h08_loading_preferences._owned(records), set())
                h08_loading_preferences._provider(records[52021])
                h07_formations._provider(records[63005])
                self.assertEqual(h07_task_rewards._activity_point_rows(records), {
                    1: {'activity_pt_id': 1, 'active_point': 0, 'get_id_list': []},
                    3: {'activity_pt_id': 3, 'active_point': 0, 'get_id_list': []}})

            self.assertEqual(records.get(10600), {'open_system': PRESET['open_system']} if policy['format_version'] >= 6 else None)
            self.assertEqual(records.get(34101), {'buy_timestamp': 0, 'is_sign': 0, 'total_sign_times': 0, 'total_sign_receive_list': [], 'daily_record': [], 'is_expire_tip': 0, 'template_id': 1} if policy['format_version'] >= 7 else None)
            if skip and policy['format_version'] >= 2:
                self.assertTrue({501, 526}.issubset(records[12011]['mod_guide_list']))
            self.assertFalse(any(row['id'] >= 1030101 for row in records[24009]['user_chapter_list']))
            self.assertEqual(records[24009]['user_chapter_list'],
                             [{'id': i, 'clear_times': 1, 'star_list': [1, 1, 1]} for i in range(1030001, 1030008)] if skip else [])
            self.assertEqual({r['id']: r['num'] for r in records[17009]['material_list']},
                             {40102: 1, 40301: 10} if skip else {})
            heroes = records[14009]['hero_info_list']
            self.assertEqual({h['hero_base_info']['id'] for h in heroes}, {1084, 1039, 1148} if skip else {1084})
            self.assertTrue(all(h['unlock'] == 1 and h['hero_base_info']['level'] == 1
                                and h['hero_base_info']['exp'] == 0 for h in heroes))
            from v5_server.business.h08_story_replay import can_enter_battle
            self.assertEqual(can_enter_battle(records, 1030101), skip)
            self.assertEqual(can_enter_battle(records, 1030001), True)
            balances = {r['id']: r['num'] for r in records[15009]['currency_list']}
            self.assertEqual(balances, {1: 350, 2: 7000, 4: 170} if skip else {4: 100})
            self.assertEqual(records[23009]['total_exp'], 140 if skip else 0)
            self.assertEqual(records[14009]['hero_info_list'][0]['hero_base_info']['level'], 1)
            plan = self.make_plan(artifacts, session)
            plan.configure_progression(encode(artifacts['progression']), digest(artifacts['progression']))
            plan.configure_navigation(encode(artifacts['navigation']), digest(artifacts['navigation']))
            with tempfile.TemporaryDirectory() as d:
                config = {'format_version': 7, 'path': str(Path(d) / 'save.json'),
                          'binding': plan._settings_binding,
                          'archive_text_policy': {'format_version': 2, 'initialization_policy_sha256': digest(policy),
                              'preset_sha256': digest(preset), 'seed_sha256': digest(artifacts['seed']), 'archives': {}},
                          'navigation_catalog_sha256': digest(artifacts['navigation']),
                          'progression_catalog_sha256': digest(artifacts['progression']),
                          'daily_sign_asset_sha256': SIGN_CFG_ASSET_SHA256,
                          'seven_day_activity_asset_sha256': SEVEN_DAY_ACTIVITY_ASSET_SHA256,
                          'reward_capture_sha256': OFFICIAL_REWARD_CAPTURE_SHA256,
                          'role_gift_rules_sha256': RULES_SHA256}
                try:
                    plan.configure_settings(encode(config))
                    bodies = plan._encode_provider_bodies(plan._now())
                    guide_index = next(i for i, item in enumerate(plan._items) if item[0] == 12011)
                    decoded = plan._codec.decode("p12_pb.sc_12011", bodies[guide_index])
                    self.assertEqual(decoded.get("mod_guide_list", []), expected_guides)
                    profile_index = next(i for i, item in enumerate(plan._items) if item[0] == 32009)
                    profile = plan._codec.decode("p32_pb.sc_32009", bodies[profile_index])
                    self.assertEqual(profile.get('poster_background_list', []),
                                     expected_scenes if policy['format_version'] >= 5 else [])
                    if policy['format_version'] >= 6:
                        system_index = next(i for i, item in enumerate(plan._items) if item[0] == 10600)
                        decoded_system = plan._codec.decode('p10_pb.sc_10600', bodies[system_index])
                        self.assertEqual(decoded_system['open_system'], PRESET['open_system'])
                    if policy['format_version'] >= 8:
                        for command in (13057, 17007, 24017, 24043, 24045, 28019, 30017, 52001, 52021, 63005):
                            index = next(i for i, item in enumerate(plan._items) if item[0] == command)
                            name = f'p{command // 1000}_pb.sc_{command}'
                            decoded = plan._codec.decode(name, bodies[index])
                            self.assertEqual(plan._codec.encode(name, decoded), bodies[index])
                    if policy['format_version'] >= 7:
                        month_index = next(i for i, item in enumerate(plan._items) if item[0] == 34101)
                        month = plan._codec.decode('p34_pb.sc_34101', bodies[month_index])
                        for key in ('total_sign_receive_list', 'daily_record'):
                            month.setdefault(key, [])
                        self.assertEqual(month, records[34101])
                    self.assertEqual(plan._settings_store.snapshot()["revision"], 0)
                    self.assertEqual(plan._settings_store.snapshot()["role_transactions"], [])
                finally:
                    if plan._settings_store:
                        plan._settings_store.close()

    def test_public_builder_always_emits_current_policy(self):
        for skip in (False, True):
            a = build(PRESET, 'e' * 64, 'Player', skip, SCHEMA)
            self.assertEqual(a['seed']['initialization_policy_sha256'], digest(POLICY))
            self.assertEqual(a['content']['initialization_policy_sha256'], digest(POLICY))

    def test_v9_rejects_forged_activity_directory(self):
        for skip in (False, True):
            base = build(PRESET, 'e' * 64, 'Player', skip, SCHEMA)
            rows = next(r['values']['activity_list'] for r in base['seed']['records'] if r['command'] == 11001)
            self.assertEqual(rows, PRESET['resident_sign_activities'])
            commands = [r['command'] for r in base['seed']['records']]
            self.assertLess(commands.index(11001), commands.index(11013))
            self.assertLess(commands.index(11001), commands.index(11015))
            for change in ('extra', 'start_time', 'stop_time', 'state', 'theme', 'template', 'missing'):
                a = copy.deepcopy(base)
                records = a['seed']['records']
                items = next(r['values']['activity_list'] for r in records if r['command'] == 11001)
                if change == 'extra': items.append(copy.deepcopy(items[0]))
                elif change == 'missing': records[:] = [r for r in records if r['command'] != 11001]
                else: items[0][change] += 1
                with self.subTest(skip=skip, change=change), self.assertRaises(InitializationError):
                    self.make_plan(a, 'e' * 64)

    def test_v1_v2_policy_and_baseline_tampering_rejected(self):
        for policy in (FRESH_POLICY_V1, FRESH_POLICY_V2, FRESH_POLICY_V3, FRESH_POLICY_V4, FRESH_POLICY_V5, FRESH_POLICY_V6, FRESH_POLICY_V7, FRESH_POLICY_V8, POLICY):
            base = _build_fresh_save(_preset_for(policy), 'f' * 64, 'Player', True, SCHEMA, policy=policy)
            for change in ('cross-policy', 'missing-guide', 'wrong-guide-type', 'extra-reward', 'chapter-clear'):
                a = copy.deepcopy(base)
                values = {row['command']: row['values'] for row in a['seed']['records']}
                if change == 'cross-policy':
                    other = FRESH_POLICY_V2 if policy is POLICY else POLICY
                    a['seed']['initialization_policy_sha256'] = digest(other)
                    a['content']['initialization_policy_sha256'] = digest(other)
                elif change == 'missing-guide':
                    values[12011]['mod_guide_list'].pop()
                elif change == 'wrong-guide-type':
                    values[12011]['mod_guide_list'][0] = True
                elif change == 'extra-reward':
                    values[17009]['material_list'].append({'id': 40102, 'num': 1})
                else:
                    values[24009]['user_chapter_list'].append({'id': 1030101, 'clear_times': 1, 'star_list': [1, 0, 0]})
                with self.subTest(version=policy['format_version'], change=change), self.assertRaises(InitializationError):
                    self.make_plan(a, 'f' * 64)

    def test_v5_rejects_noncanonical_scene_entitlements(self):
        for skip in (False, True):
            base = build(PRESET, 'e' * 64, 'Player', skip, SCHEMA)
            for change in ('duplicate', 'missing', 'expired', 'extra'):
                a = copy.deepcopy(base)
                rows = next(row for row in a['seed']['records'] if row['command'] == 32009)['values']['poster_background_list']
                if change == 'duplicate': rows.append(copy.deepcopy(rows[0]))
                elif change == 'missing': rows.pop()
                elif change == 'expired': rows[1]['lasted_time'] = 1
                else: rows.append({'id': 6200, 'lasted_time': 0})
                with self.subTest(skip=skip, change=change), self.assertRaises(InitializationError):
                    self.make_plan(a, 'e' * 64)

    def test_rejects_cross_policy_preset_pairs(self):
        for policy, wrong_preset in ((FRESH_POLICY_V1, PRESET), (FRESH_POLICY_V2, PRESET),
                                     (FRESH_POLICY_V3, PRESET), (FRESH_POLICY_V4, PRESET), (FRESH_POLICY_V5, PRESET), (FRESH_POLICY_V6, PRESET), (FRESH_POLICY_V7, PRESET), (FRESH_POLICY_V8, PRESET),
                                     (POLICY, FRESH_PRESET_V1), (POLICY, FRESH_PRESET_V2), (POLICY, FRESH_PRESET_V3), (POLICY, FRESH_PRESET_V4), (POLICY, FRESH_PRESET_V5), (POLICY, FRESH_PRESET_V6)):
            with self.subTest(version=policy['format_version']), self.assertRaises(ValueError):
                _build_fresh_save(wrong_preset, '3' * 64, 'Player', False, SCHEMA, policy=policy)
            actual_preset = _preset_for(policy)
            a = _build_fresh_save(actual_preset, '3' * 64, 'Player', False, SCHEMA, policy=policy)
            a['seed']['preset_sha256'] = digest(wrong_preset)
            with self.subTest(version=policy['format_version'], stage='load'), self.assertRaises(InitializationError):
                self.make_plan(a, '3' * 64)

    def test_v6_rejects_noncanonical_open_systems(self):
        for skip in (False, True):
            base = build(PRESET, 'e' * 64, 'Player', skip, SCHEMA)
            for change in ('duplicate', 'missing', 'foreign', 'bool', 'missing-provider'):
                a = copy.deepcopy(base)
                records = a['seed']['records']
                rows = next(row for row in records if row['command'] == 10600)['values']['open_system']
                if change == 'duplicate': rows.append(rows[0])
                elif change == 'missing': rows.pop()
                elif change == 'foreign': rows.append(999999)
                elif change == 'bool': rows[0] = True
                else: records[:] = [row for row in records if row['command'] != 10600]
                with self.subTest(skip=skip, change=change), self.assertRaises(InitializationError):
                    self.make_plan(a, 'e' * 64)

    def test_v7_rejects_nonempty_or_invalid_month_card(self):
        for skip in (False, True):
            base = build(PRESET, 'e' * 64, 'Player', skip, SCHEMA)
            for change in ('zero-template', 'foreign-template', 'missing-provider', 'buy', 'sign', 'count', 'rewards', 'daily'):
                a = copy.deepcopy(base)
                records = a['seed']['records']
                month = next(row for row in records if row['command'] == 34101)['values']
                if change == 'zero-template': month['template_id'] = 0
                elif change == 'foreign-template': month['template_id'] = 999
                elif change == 'missing-provider': records[:] = [row for row in records if row['command'] != 34101]
                elif change == 'buy': month['buy_timestamp'] = 1
                elif change == 'sign': month['is_sign'] = 1
                elif change == 'count': month['total_sign_times'] = 1
                elif change == 'daily': month['daily_record'].append({})
                else: month['total_sign_receive_list'].append(1)
                with self.subTest(skip=skip, change=change), self.assertRaises(InitializationError):
                    self.make_plan(a, 'e' * 64)

    def test_v8_rejects_forged_basic_state(self):
        fields = {13057: ('type_list', 1), 17007: ('invalid_item_list', {'id': 20013, 'num': 1}),
                  24017: ('gain_list', {'id': 1, 'reward_list': [1]}), 24043: ('plot_list', 1),
                  24045: ('plot_list', 1), 30017: ('letter_list', {'id': 1, 'is_viewed': False}),
                  52001: ('inbetweening_info', {'id': 1, 'is_receive': 0}), 52021: ('id_list', 1),
                  63005: ('teams_info_list', {'team_type': 103, 'cont_teams': []})}
        for skip in (False, True):
            base = build(PRESET, 'e' * 64, 'Player', skip, SCHEMA)
            for command, (field, value) in fields.items():
                a = copy.deepcopy(base)
                next(row for row in a['seed']['records'] if row['command'] == command)['values'][field].append(value)
                with self.subTest(skip=skip, command=command), self.assertRaises(InitializationError):
                    self.make_plan(a, 'e' * 64)
            for field, value in (('active_point', 1), ('get_id_list', [1])):
                a = copy.deepcopy(base)
                next(row for row in a['seed']['records'] if row['command'] == 28019)['values']['pt_list'][0][field] = value
                with self.subTest(skip=skip, field=field), self.assertRaises(InitializationError):
                    self.make_plan(a, 'e' * 64)

    def test_v4_rejects_missing_or_changed_default_bgm_provider(self):
        base = build(PRESET, 'b' * 64, 'Player', False, SCHEMA)
        for change in ('missing', 'wrong-id'):
            a = copy.deepcopy(base)
            records = a['seed']['records']
            if change == 'missing':
                records[:] = [row for row in records if row['command'] != 12029]
            else:
                next(row for row in records if row['command'] == 12029)['values']['id'] = 7
            with self.subTest(change=change), self.assertRaises(InitializationError):
                self.make_plan(a, 'b' * 64)

    def test_v4_first_login_scene_then_default_bgm_persists_across_cold_plan(self):
        now = 1_800_000_360
        for skip, scene_id, music_id in ((False, 6000, 4), (False, 6100, 201),
                                         (True, 6000, 4), (True, 6100, 201)):
            with self.subTest(skip=skip, scene=scene_id), tempfile.TemporaryDirectory() as directory:
                session_sha = ('a' if skip else 'b') * 64
                artifacts = build(PRESET, session_sha, 'Player', skip, SCHEMA,
                                  now=datetime.fromtimestamp(now, timezone.utc))
                def create():
                    plan = OwnAccountPlan(SCHEMA, encode(artifacts['content']), encode(artifacts['seed']),
                                          encode(artifacts['plan']), session_config_sha256=session_sha, clock=lambda: now)
                    plan.configure_progression(encode(artifacts['progression']), digest(artifacts['progression']))
                    plan.configure_navigation(encode(artifacts['navigation']), digest(artifacts['navigation']))
                    config = {'format_version': 7, 'path': str(Path(directory).resolve() / 'settings.json'),
                              'binding': plan._settings_binding,
                              'archive_text_policy': {'format_version': 2, 'initialization_policy_sha256': digest(POLICY),
                                  'preset_sha256': digest(PRESET), 'seed_sha256': digest(artifacts['seed']), 'archives': {}},
                              'navigation_catalog_sha256': digest(artifacts['navigation']),
                              'progression_catalog_sha256': digest(artifacts['progression']),
                              'daily_sign_asset_sha256': SIGN_CFG_ASSET_SHA256,
                              'seven_day_activity_asset_sha256': SEVEN_DAY_ACTIVITY_ASSET_SHA256,
                              'reward_capture_sha256': OFFICIAL_REWARD_CAPTURE_SHA256,
                              'role_gift_rules_sha256': RULES_SHA256}
                    plan.configure_settings(encode(config))
                    return plan
                def login(plan):
                    codec = plan._codec
                    config = SessionConfig(account='synthetic-account', gateway_password='synthetic-password',
                        channel_id=17, app_id='synthetic-app', platform_type=4, server_id=9,
                        game_ip='127.0.0.1', game_port=18105, user_id=(1 << 63) + 17,
                        register_timestamp=1_699_000_000, uid_sign='0123456789abcdef' * 2)
                    broker = SessionBroker(codec, config, clock=lambda: now, token_factory=lambda: 'synthetic-ticket')
                    gateway = plan.new_connection(broker, 'gateway')
                    ticket = gateway.handle(ClientFrame(10038, 0, 0, codec.encode('p10_pb.cs_10038', {
                        'channel_id': config.channel_id, 'account': config.account, 'timestamp': now,
                        'token': config.gateway_password, 'app_id': config.app_id, 'platform_type': config.platform_type}), 8))[0]
                    token = codec.decode('p10_pb.sc_10039', ticket.body)['gstoken']
                    game = plan.new_connection(broker, 'game')
                    game.handle(ClientFrame(10042, 0, 0, codec.encode('p10_pb.cs_10042', {
                        'channel_id': config.channel_id, 'server_id': config.server_id, 'account': config.account,
                        'user_id': config.user_id, 'timestamp': now, 'gstoken': token, 'type': 0,
                        'platform_type': config.platform_type, 'client_vs': '307', 'resource_vs': '321'}), 8))
                    frames = game.handle(ClientFrame(10200, 0, 0, b'', 8))
                    seed_values = {r['command']: r['values'] for r in artifacts['seed']['records']}
                    for command in (13057, 17007, 24017, 24043, 24045, 28019, 30017, 52001, 52021):
                        name = f'p{command // 1000}_pb.sc_{command}'
                        body = next(f.body for f in frames if f.command == command)
                        self.assertEqual(codec.encode(name, codec.decode(name, body)), codec.encode(name, seed_values[command]))
                    if plan._settings_store.snapshot()['revision'] < 3:
                        body = next(f.body for f in frames if f.command == 63005)
                        self.assertEqual(codec.encode('p63_pb.sc_63005', codec.decode('p63_pb.sc_63005', body)),
                                         codec.encode('p63_pb.sc_63005', seed_values[63005]))
                    return game, frames
                plan = create()
                try:
                    game, frames = login(plan)
                    self.assertEqual(plan._codec.decode('p10_pb.sc_10600', next(f for f in frames if f.command == 10600).body)['open_system'], PRESET['open_system'])
                    month = plan._codec.decode('p34_pb.sc_34101', next(f for f in frames if f.command == 34101).body)
                    self.assertEqual(month, {'buy_timestamp': 0, 'is_sign': 0, 'total_sign_times': 0, 'is_expire_tip': 0, 'template_id': 1})
                    self.assertEqual(plan._codec.decode('p12_pb.sc_12029', next(f for f in frames if f.command == 12029).body), {'id': 4})
                    ack = len(frames)
                    scene_frames = game.handle(ClientFrame(32108, 1, ack, plan._codec.encode('p32_pb.cs_32108',
                        {'poster_background_id': scene_id}), 8))
                    self.assertEqual(len(scene_frames), 1)
                    scene = scene_frames[0]
                    self.assertEqual(scene.command, 32109)
                    music_frames = game.handle(ClientFrame(12026, 2, ack + 1,
                        plan._codec.encode('p12_pb.cs_12026', {'id': music_id}), 8))
                    self.assertEqual(len(music_frames), 1)
                    reply = music_frames[0]
                    self.assertEqual(reply.command, 12027)
                    self.assertEqual(plan._codec.decode('p12_pb.sc_12027', reply.body)['result'], 0)
                    self.assertEqual(plan._settings_store.snapshot()['bgm'], music_id)
                    self.assertEqual(plan._settings_store.snapshot()['scene'], scene_id)
                    self.assertEqual(plan._settings_store.snapshot()['revision'], 2)
                    unsupported = game.handle(ClientFrame(12026, 3, ack + 2,
                        plan._codec.encode('p12_pb.cs_12026', {'id': 999999}), 8))[0]
                    self.assertEqual(plan._codec.decode('p12_pb.sc_12027', unsupported.body)['result'], 2)
                    self.assertEqual(plan._settings_store.snapshot()['revision'], 2)
                    if skip and scene_id == 6100:
                        from v5_server.business import h07_formations_rules as formation_rules
                        def team(index, heroes):
                            return {'team_index': index,
                                    'hero_list': [{'hero_id': hero, 'hero_type': 1} for hero in heroes],
                                    'cooperate_unique_skill_id': 0,
                                    'mimir_info': {'mimir_id': 0, 'chip_list': [], 'hero_id': 0, 'hero_chip_list': []}}
                        current = {'team_type': formation_rules.CURRENT_TEAM_TYPE,
                                   'cont_team': {'cont_id': formation_rules.CURRENT_CONT_ID,
                                                 'teams': [team(1, [1084]), team(2, [1039, 1148])]}}
                        rejected = game.handle(ClientFrame(63000, 4, ack + 3,
                            plan._codec.encode('p63_pb.cs_63000', current), 8))
                        self.assertEqual(plan._codec.decode('p63_pb.sc_63001', rejected[0].body)['result'], 2)
                        self.assertEqual(game._state, 'initialized')
                        self.assertEqual(plan._settings_store.snapshot()['revision'], 2)
                        proposal = {'team_type': formation_rules.PROPOSAL_TEAM_TYPE,
                                    'cont_team': {'cont_id': 1, 'teams': [team(0, [1084, 1039, 1148])]},
                                    'data': {'cont_id': 1, 'name': 'Team', 'tags': []}}
                        saved = game.handle(ClientFrame(63010, 5, ack + 4,
                            plan._codec.encode('p63_pb.cs_63010', proposal), 8))
                        self.assertEqual([f.command for f in saved], [63011])
                        self.assertEqual(plan._codec.decode('p63_pb.sc_63011', saved[0].body)['result'], 0)
                        self.assertEqual(plan._settings_store.snapshot()['revision'], 3)
                        from v5_server.business.h07_task_rewards import ACTIVITY_BOX_TARGETS
                        target = min(t for t in ACTIVITY_BOX_TARGETS if t // 10000 == 1)
                        before = plan._settings_store.snapshot()
                        claim = game.handle(ClientFrame(28016, 6, ack + 5,
                            plan._codec.encode('p28_pb.cs_28016', {'activity_pt_id': 1, 'need_active_point': target % 10000}), 8))
                        self.assertEqual(plan._codec.decode('p28_pb.sc_28017', claim[0].body)['result'], 2)
                        self.assertEqual(plan._settings_store.snapshot(), before)
                        preference = game.handle(ClientFrame(13054, 7, ack + 6,
                            plan._codec.encode('p13_pb.cs_13054', {'type': 2, 'sign': 0}), 8))
                        pref_reply = next(f for f in preference if f.command == 13055)
                        self.assertEqual(plan._codec.decode('p13_pb.sc_13055', pref_reply.body)['result'], 0)
                        self.assertEqual(plan._settings_store.snapshot(), before)
                finally:
                    plan.close()
                cold = create()
                try:
                    _game, frames = login(cold)
                    self.assertEqual(cold._codec.decode('p10_pb.sc_10600', next(f for f in frames if f.command == 10600).body)['open_system'], PRESET['open_system'])
                    month = cold._codec.decode('p34_pb.sc_34101', next(f for f in frames if f.command == 34101).body)
                    self.assertEqual(month, {'buy_timestamp': 0, 'is_sign': 0, 'total_sign_times': 0, 'is_expire_tip': 0, 'template_id': 1})
                    self.assertEqual(cold._codec.decode('p12_pb.sc_12029', next(f for f in frames if f.command == 12029).body), {'id': music_id})
                    self.assertEqual(cold._settings_store.snapshot()['bgm'], music_id)
                    self.assertEqual(cold._settings_store.snapshot()['scene'], scene_id)
                    self.assertEqual(cold._settings_store.snapshot()['revision'], 3 if skip and scene_id == 6100 else 2)
                    if skip and scene_id == 6100:
                        formation = cold._codec.decode('p63_pb.sc_63005', next(f for f in frames if f.command == 63005).body)
                        groups = formation['formation_teams_info_list']
                        self.assertEqual(groups[0]['team_type'], formation_rules.PROPOSAL_TEAM_TYPE)
                        heroes = groups[0]['cont_teams'][0]['teams'][0]['hero_list']
                        self.assertEqual([h['hero_id'] for h in heroes], [1084, 1039, 1148])
                        self.assertEqual(groups[0]['cont_teams'][0]['teams'][0]['mimir_info']['mimir_id'], 0)
                finally:
                    cold.close()

    def test_catalogs_reject_cross_provenance(self):
        artifacts = build(PRESET, 'a' * 64, 'Player', False, SCHEMA)
        for kind, key in (('navigation', 'preset_sha256'), ('progression', 'source_sha256')):
            plan = self.make_plan(artifacts, 'a' * 64)
            bad = copy.deepcopy(artifacts[kind])
            bad[key] = 'b' * 64 if kind == 'navigation' else {'local-policy': 'b' * 64}
            with self.subTest(kind=kind), self.assertRaises(InitializationError):
                getattr(plan, 'configure_' + kind)(encode(bad), digest(bad))

    def test_noncanonical_json_seed_bytes_preserve_bound_catalog_compatibility(self):
        for policy in (FRESH_POLICY_V1, FRESH_POLICY_V2, FRESH_POLICY_V3, FRESH_POLICY_V4, FRESH_POLICY_V5, FRESH_POLICY_V6, FRESH_POLICY_V7, FRESH_POLICY_V8, POLICY):
            a = _build_fresh_save(_preset_for(policy), '7' * 64, 'Player', True, SCHEMA, policy=policy)
            seed_raw = json.dumps(a['seed'], ensure_ascii=True, indent=2).encode('ascii')
            plan = OwnAccountPlan(SCHEMA, encode(a['content']), seed_raw, encode(a['plan']),
                                  session_config_sha256='7' * 64)
            for kind in ('navigation', 'progression'):
                catalog = copy.deepcopy(a[kind])
                catalog['seed_sha256'] = hashlib.sha256(seed_raw).hexdigest()
                getattr(plan, 'configure_' + kind)(encode(catalog), digest(catalog))
            self.assertTrue(plan._encode_provider_bodies(plan._now()))

    def test_generated_catalogs_reject_noncanonical_content(self):
        for policy in (FRESH_POLICY_V1, FRESH_POLICY_V2, FRESH_POLICY_V3, FRESH_POLICY_V4, FRESH_POLICY_V5, FRESH_POLICY_V6, FRESH_POLICY_V7, FRESH_POLICY_V8, POLICY):
            a = _build_fresh_save(_preset_for(policy), '9' * 64, 'Player', False, SCHEMA, policy=policy)
            for kind in ('navigation', 'progression'):
                plan = self.make_plan(a, '9' * 64)
                catalog = copy.deepcopy(a[kind])
                if kind == 'navigation':
                    del catalog['initial_collection']['collect_mail_list']
                else:
                    catalog['trust_heroes'] = []
                with self.subTest(version=policy['format_version'], catalog=kind), self.assertRaises(InitializationError):
                    getattr(plan, 'configure_' + kind)(encode(catalog), digest(catalog))

    def test_reject_mixed_provenance_and_old_hero(self):
        base = build(PRESET, 'a' * 64, 'Player', False, SCHEMA)
        for change in ('capture', 'policy', 'level', 'credential'):
            a = copy.deepcopy(base)
            if change == 'capture': a['seed']['capture_sha256'] = 'b' * 64
            if change == 'policy': a['seed']['initialization_policy_sha256'] = 'b' * 64
            if change == 'level':
                next(r for r in a['seed']['records'] if r['command'] == 14009)['values']['hero_info_list'][0]['hero_base_info']['level'] = 98
            if change == 'credential': a['seed']['token'] = 'secret'
            with self.subTest(change=change), self.assertRaises(InitializationError):
                self.make_plan(a, 'a' * 64)



if __name__ == '__main__':
    unittest.main()
