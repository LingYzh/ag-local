"""Resident music task 40601008 grants tag 7025 once in isolated SQLite."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from v5_server.network.framing import ClientFrame
from v5_server.network.codec import CodecError
from v5_server.business.h07_initialization import InitializationError


class MusicTaskSqlTests(TestCase):
    def test_already_owned_permanent_tag_is_not_reissued(self):
        from v5_server.business.h08_item_grants import grant_rewards
        existing = {'id': 7025, 'lasted_time': 0, 'obtain_time': 1}
        own = {'hero_info_list': [], 'archives': []}
        values = {32009: {'tag_info_list': [existing]}}
        granted = grant_rewards(own, values, [{'id': 7025, 'num': 1}], 100)
        self.assertNotIn(32009, granted.provider_updates)
        self.assertFalse(granted.notifications)
        self.assertEqual(values[32009]['tag_info_list'], [existing])

    def test_only_configured_music_tasks_get_provider_route(self):
        from v5_server.business.h08_item_grants import task_provider_rewards, validate_task_provider_transaction
        from v5_server.business.h07_task_rewards import MUSIC_TASK_IDS
        self.assertEqual(len(MUSIC_TASK_IDS), 13)
        self.assertEqual(task_provider_rewards(40601008), [{'id': 7025, 'num': 1}])
        self.assertTrue(all(not task_provider_rewards(ident) for ident in MUSIC_TASK_IDS if ident != 40601008))
        valid = {'kind': 'task_provider_reward', 'target_id': 40601008, 'items': [], 'timestamp': 1, 'request': {}}
        validate_task_provider_transaction(valid)
        for bad in (dict(valid, target_id=40601001), dict(valid, request={'tag_id': 7025}),
                    dict(valid, items=[{'id': 7025, 'num': 1}])):
            with self.assertRaises(ValueError):
                validate_task_provider_transaction(bad)

    def test_music_record_task_profile_reward_and_cold_retry(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'music_task_fixture'}; exec(compile(source, 'music_task_fixture', 'exec'), ns)
        with TemporaryDirectory() as directory:
            ns['OUT'] = Path(directory)
            previous = ns['auth'].NOW
            self.addCleanup(setattr, ns['auth'], 'NOW', previous)
            ns['auth'].NOW = ns['NOW']
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                record = plan._codec.encode('p61_pb.cs_61048', {'id': 134, 'score': 1, 'state': 1, 'other_data': []})
                reply = game.handle(ClientFrame(61048, 1, 0, record, 8)); game.responses_sent(reply)
                self.assertEqual(plan._codec.decode('p61_pb.sc_61049', reply[-1].body)['result'], 0)
                claim = plan._codec.encode('p28_pb.cs_28010', {'id': 40601008})
                before = plan._settings_store.backend.revision
                mixed = plan._codec.encode('p28_pb.cs_28014', {'id_list': [40601008, 40601002], 'type': 3002})
                rejected = game.handle(ClientFrame(28014, 2, 0, mixed, 8)); game.responses_sent(rejected)
                self.assertNotEqual(plan._codec.decode('p28_pb.sc_28015', rejected[-1].body)['result'], 0)
                self.assertEqual(plan._settings_store.backend.revision, before)
                original = plan._codec.encode
                def fail(name, value):
                    if name == 'p28_pb.sc_28011': raise CodecError('injected-task-reply')
                    return original(name, value)
                with patch.object(plan._codec, 'encode', side_effect=fail), self.assertRaises(InitializationError):
                    game.handle(ClientFrame(28010, 3, 0, claim, 8))
                self.assertEqual(plan._settings_store.backend.revision, before)
                game.close(); game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                from v5_server.business.h07_gear_rpc import _seed_values
                from v5_server.business.h07_task_rewards import project_task_state
                state = plan._settings_store.snapshot()
                tasks = project_task_state(_seed_values(plan), state, ns['NOW'], checkpoint=plan._task_replay_checkpoint)
                self.assertEqual(tasks.tasks[40601008]['progress'], 1)
                from v5_server.business.h08_item_grants import build_task_grant_transactions
                tx = build_task_grant_transactions(plan, state, [40601008], ns['NOW'])[0]
                from copy import deepcopy
                candidate = deepcopy(state); candidate['role_transactions'].append(tx)
                _day, _days, balances, sources = plan._daily_sign_snapshot(ns['NOW'], state, include_role_transactions=False)
                plan._role_projection(ns['NOW'], candidate, balances, sources, provider_overlays={})
                reply = game.handle(ClientFrame(28010, 1, 0, claim, 8)); game.responses_sent(reply)
                self.assertEqual(plan._codec.decode('p28_pb.sc_28011', reply[-1].body)['result'], 0)
                push = [plan._codec.decode('p17_pb.sc_17023', frame.body) for frame in reply if frame.command == 17023]
                self.assertTrue(any(any(row['id'] == 7025 for row in data.get('normal_items', [])) for data in push))
                receipt = plan._settings_store.backend._conn.execute(
                    "SELECT count(*) FROM claim_receipts WHERE family='task_reward_permanent' AND receipt_key LIKE '%40601008%'").fetchone()[0]
                self.assertEqual(receipt, 1)
                record = plan._codec.encode('p61_pb.cs_61048', {'id': 92, 'score': 1, 'state': 1, 'other_data': []})
                reply = game.handle(ClientFrame(61048, 2, 0, record, 8)); game.responses_sent(reply)
                self.assertEqual(plan._codec.decode('p61_pb.sc_61049', reply[-1].body)['result'], 0)
                batch = plan._codec.encode('p28_pb.cs_28014', {'id_list': [40601001], 'type': 3002})
                reply = game.handle(ClientFrame(28014, 3, 0, batch, 8)); game.responses_sent(reply)
                self.assertEqual(plan._codec.decode('p28_pb.sc_28015', reply[-1].body)['result'], 0)
                batch_receipt = plan._settings_store.backend._conn.execute(
                    "SELECT count(*) FROM claim_receipts WHERE family='task_reward_permanent' AND receipt_key LIKE '%40601001%'").fetchone()[0]
                self.assertEqual(batch_receipt, 1)
                revision = plan._settings_store.backend.revision
                game.close(); plan.close()
                plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
                game, _ = ns['auth'].authenticate(plan, session)
                init = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(init)
                profile = next(plan._codec.decode('p32_pb.sc_32009', frame.body) for frame in init if frame.command == 32009)
                self.assertEqual(sum(row['id'] == 7025 and row['lasted_time'] == 0 for row in profile['tag_info_list']), 1)
                repeated = game.handle(ClientFrame(28010, 1, 0, claim, 8)); game.responses_sent(repeated)
                self.assertEqual(plan._settings_store.backend.revision, revision)
                from v5_server.business.h09_confirmed_effects import verify_reconstruction
                self.assertGreater(verify_reconstruction(plan._settings_store.backend)['commits'], 0)
                game.close()
            finally:
                plan.close()
