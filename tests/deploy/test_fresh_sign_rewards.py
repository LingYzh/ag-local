from datetime import datetime, timezone
from pathlib import Path
import copy
import tempfile
import unittest
from unittest.mock import patch

from test_fresh_save import (SCHEMA, PRESET, POLICY, build, digest, encode,
    OwnAccountPlan, SessionConfig, SessionBroker, ClientFrame, SIGN_CFG_ASSET_SHA256,
    SEVEN_DAY_ACTIVITY_ASSET_SHA256, OFFICIAL_REWARD_CAPTURE_SHA256, RULES_SHA256)
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.business.h07_daily_sign_rewards import reward_for
from v5_server.business.h07_continuous_rewards import reward_for_cumulative_sign


class FreshSignRewardsTests(unittest.TestCase):
    def test_claims_and_cold_login_across_refresh_and_month(self):
        for skip in (False, True):
            with self.subTest(skip=skip), tempfile.TemporaryDirectory() as directory:
                # January 31, 05:00 UTC+8 is the beginning of the logical day.
                now = [int(datetime(2026, 1, 30, 21, tzinfo=timezone.utc).timestamp())]
                session_sha = 'a' * 64
                artifacts = build(PRESET, session_sha, 'Player', skip, SCHEMA,
                                  now=datetime.fromtimestamp(now[0], timezone.utc))
                def create():
                    plan = OwnAccountPlan(SCHEMA, encode(artifacts['content']), encode(artifacts['seed']),
                        encode(artifacts['plan']), session_config_sha256=session_sha, clock=lambda: now[0])
                    plan.configure_progression(encode(artifacts['progression']), digest(artifacts['progression']))
                    plan.configure_navigation(encode(artifacts['navigation']), digest(artifacts['navigation']))
                    plan.configure_settings(encode({'format_version': 7, 'path': str(Path(directory).resolve() / 'settings.json'),
                        'binding': plan._settings_binding,
                        'archive_text_policy': {'format_version': 2, 'initialization_policy_sha256': digest(POLICY),
                            'preset_sha256': digest(PRESET), 'seed_sha256': digest(artifacts['seed']), 'archives': {}},
                        'navigation_catalog_sha256': digest(artifacts['navigation']),
                        'progression_catalog_sha256': digest(artifacts['progression']),
                        'daily_sign_asset_sha256': SIGN_CFG_ASSET_SHA256,
                        'seven_day_activity_asset_sha256': SEVEN_DAY_ACTIVITY_ASSET_SHA256,
                        'reward_capture_sha256': OFFICIAL_REWARD_CAPTURE_SHA256, 'role_gift_rules_sha256': RULES_SHA256}))
                    return plan
                def login(plan):
                    codec = plan._codec
                    config = SessionConfig(account='synthetic-account', gateway_password='synthetic-password',
                        channel_id=17, app_id='synthetic-app', platform_type=4, server_id=9,
                        game_ip='127.0.0.1', game_port=18105, user_id=(1 << 63) + 17,
                        register_timestamp=1_699_000_000, uid_sign='0123456789abcdef' * 2)
                    broker = SessionBroker(codec, config, clock=lambda: now[0], token_factory=lambda: 'synthetic-ticket')
                    gateway = plan.new_connection(broker, 'gateway')
                    ticket = gateway.handle(ClientFrame(10038, 0, 0, codec.encode('p10_pb.cs_10038', {
                        'channel_id': config.channel_id, 'account': config.account, 'timestamp': now[0],
                        'token': config.gateway_password, 'app_id': config.app_id, 'platform_type': config.platform_type}), 8))[0]
                    game = plan.new_connection(broker, 'game')
                    game.handle(ClientFrame(10042, 0, 0, codec.encode('p10_pb.cs_10042', {
                        'channel_id': config.channel_id, 'server_id': config.server_id, 'account': config.account,
                        'user_id': config.user_id, 'timestamp': now[0], 'gstoken': codec.decode('p10_pb.sc_10039', ticket.body)['gstoken'],
                        'type': 0, 'platform_type': config.platform_type, 'client_vs': '307', 'resource_vs': '321'}), 8))
                    frames = game.handle(ClientFrame(10200, 0, 0, b'', 8))
                    return game, frames
                plan = create()
                try:
                    game, frames = login(plan)
                    seed_digest = digest(plan._seed)
                    original = plan._daily_sign_snapshot
                    for fault in ('overflow', 'namespace'):
                        def invalid_snapshot(*args, **kwargs):
                            day, days, balances, sources = original(*args, **kwargs)
                            balances[2] = (1 << 31) - 1 if fault == 'overflow' else 0
                            sources[2] = 15009 if fault == 'overflow' else 17009
                            return day, days, balances, sources
                        before = plan._settings_store.snapshot()
                        with patch.object(plan, '_daily_sign_snapshot', side_effect=invalid_snapshot):
                            with self.assertRaises(InitializationError):
                                game.handle(ClientFrame(11010, 1, len(frames),
                                    plan._codec.encode('p11_pb.cs_11010', {'activity_id': 3}), 8))
                        self.assertEqual(plan._settings_store.snapshot(), before)
                        game, frames = login(plan)
                    index, ack = 1, len(frames)
                    for activity in (3, 4400101, 3, 4400101):
                        response = game.handle(ClientFrame(11010, index, ack,
                            plan._codec.encode('p11_pb.cs_11010', {'activity_id': activity}), 8))
                        result = plan._codec.decode('p11_pb.sc_11011', response[-1].body)
                        self.assertEqual(result['result'], 0 if index <= 2 else 1)
                        index += 1
                        ack += len(response)
                    self.assertEqual(plan._settings_store.snapshot()['revision'], 2)
                    day, days, balances, sources = plan._daily_sign_snapshot(now[0], plan._settings_store.snapshot())
                    self.assertEqual(days, [31])
                    self.assertEqual((balances[2], sources[2]), ((7000 if skip else 0) + 5000, 15009))
                    self.assertEqual((balances[38], sources[38]), (20, 15009))
                    self.assertEqual(digest(plan._seed), seed_digest)
                    for guide in (3601, 1402, 10301, 1401):
                        response = game.handle(ClientFrame(12112, index, ack,
                            plan._codec.encode('p12_pb.cs_12112', {'mod_guide_id': guide}), 8))
                        self.assertEqual([frame.command for frame in response], [12113])
                        self.assertEqual(plan._codec.decode('p12_pb.sc_12113', response[-1].body)['result'], 0)
                        index += 1
                        ack += len(response)
                        self.assertEqual(digest(plan._seed), seed_digest)
                        current = plan._daily_sign_snapshot(now[0], plan._settings_store.snapshot())
                        self.assertEqual(current[2][2], (7000 if skip else 0) + 5000)
                        values = plan._provider_values(now[0])
                        wallet = next(value for item, value in zip(plan._items, values) if item[0] == 15009)
                        self.assertEqual(next(r['num'] for r in wallet['currency_list'] if r['id'] == 2),
                                         (7000 if skip else 0) + 5000)
                        self.assertEqual(digest(plan._seed), seed_digest)
                    response = game.handle(ClientFrame(30002, index, ack, b'', 8))
                    self.assertEqual([frame.command for frame in response], [30003])
                    self.assertEqual(digest(plan._seed), seed_digest)
                    self.assertEqual(plan._daily_sign_snapshot(now[0], plan._settings_store.snapshot())[2][2],
                                     (7000 if skip else 0) + 5000)
                    forged = copy.deepcopy(plan._settings_store.snapshot())
                    forged['daily_sign_claims'][0]['day'] = '2026-01-30'
                    with self.assertRaises(InitializationError):
                        plan._daily_sign_snapshot(now[0], forged)
                    forged = copy.deepcopy(plan._settings_store.snapshot())
                    forged['seven_day_sign_claims'][0]['day'] = '2026-01-30'
                    with self.assertRaises(InitializationError):
                        plan._daily_sign_snapshot(now[0], forged)
                    plan._settings_store.close()
                    plan = create()
                    game, frames = login(plan)
                    self.assertEqual(plan._settings_store.snapshot()['revision'], 6)
                    self.assertEqual(plan._daily_sign_snapshot(now[0], plan._settings_store.snapshot())[1:], (days, balances, sources))
                    def decoded(command):
                        return plan._codec.decode(f'p{command // 1000}_pb.sc_{command}', next(f.body for f in frames if f.command == command))
                    self.assertEqual(decoded(11013)['sign_list'], [31])
                    self.assertEqual(decoded(11015)['sign_count'], 1)
                    currencies = {r['id']: r['num'] for r in decoded(15009)['currency_list']}
                    materials = {r['id']: r['num'] for r in decoded(17009).get('material_list', [])}
                    self.assertEqual(materials, {40102: 1, 40301: 10} if skip else {})
                    self.assertEqual(currencies[2], (7000 if skip else 0) + 5000)
                    self.assertEqual(currencies[38], 20)
                    now[0] += 86399
                    self.assertEqual(plan._logical_daily_sign_day(now[0]).day, 31)
                    now[0] += 1
                    self.assertEqual(plan._logical_daily_sign_day(now[0]).day, 1)
                    ack, index = len(frames), 1
                    for activity in (3, 4400101):
                        response = game.handle(ClientFrame(11010, index, ack,
                            plan._codec.encode('p11_pb.cs_11010', {'activity_id': activity}), 8))
                        self.assertEqual(plan._codec.decode('p11_pb.sc_11011', response[-1].body)['result'], 0)
                        index += 1
                        ack += len(response)
                    snapshot = plan._settings_store.snapshot()
                    self.assertEqual(snapshot['revision'], 8)
                    self.assertEqual(len(snapshot['daily_sign_claims']), 2)
                    self.assertEqual(len(snapshot['seven_day_sign_claims']), 2)
                    self.assertEqual(plan._daily_sign_snapshot(now[0], snapshot)[1], [1])
                    plan._settings_store.close()
                    plan = create()
                    _game, frames = login(plan)
                    self.assertEqual(plan._settings_store.snapshot(), snapshot)
                    currencies = {r['id']: r['num'] for r in plan._codec.decode('p15_pb.sc_15009', next(f.body for f in frames if f.command == 15009))['currency_list']}
                    materials = {r['id']: r['num'] for r in plan._codec.decode('p17_pb.sc_17009', next(f.body for f in frames if f.command == 17009))['material_list']}
                    self.assertEqual(currencies[2], (7000 if skip else 0) + 10000)
                    self.assertEqual(currencies[38], 20)
                    self.assertEqual(materials[20003], 20)
                finally:
                    plan._settings_store.close()

    def test_namespace_and_limits(self):
        plan = object.__new__(OwnAccountPlan)
        plan._seed = {'format_version': 6}
        for provider, item, limit in ((15009, 1, (1 << 31) - 1), (17009, 40102, (1 << 32) - 1)):
            self.assertEqual(plan._sign_reward_balance({}, {}, item, 1, 'invalid'), (provider, 1))
            with self.assertRaises(InitializationError):
                plan._sign_reward_balance({item: limit}, {item: provider}, item, 1, 'invalid')
            with self.assertRaises(InitializationError):
                plan._sign_reward_balance({item: 0}, {item: 58001}, item, 1, 'invalid')
        with self.assertRaises(InitializationError):
            plan._sign_reward_balance({}, {}, 999999999, 1, 'invalid')
        plan._seed = {'format_version': 5}
        with self.assertRaises(InitializationError):
            plan._sign_reward_balance({}, {}, 1, 1, 'invalid')
