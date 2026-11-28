"""Frozen map policies and identity; synthetic chapter progress only."""
from copy import deepcopy
import unittest
from v5_server.business import h08_chapter19_map as c19, h08_chapter_v2_map as v2


def tx(kind, target, request=None):
    return {'kind': kind, 'target_id': target, 'items': [], 'timestamp': 123,
            'request': {} if request is None else request}


class ChapterMapTests(unittest.TestCase):
    def test_imported_detector_statuses_and_clues_survive_map_updates(self):
        detectors = [{'chapter_id': 10119, 'day': 0, 'status': status} for status in (1, 0)]
        provider = {'map_info': [{'map_id': 2, 'clue_list': [3190101, 3190102]}],
                    'detector_info': detectors}
        clears = [1031900, 1031928, 1031901, 1031929, 1031930, 1031902, 1031931]
        values = {24029: provider, 24009: {'user_chapter_list': [
            {'id': stage, 'clear_times': 1} for stage in clears]}}
        pending = c19.Projector({24029: {'detector_info': [detectors[1]]}})
        self.assertEqual(pending._state['days'], [])
        p = c19.Projector(values)
        p.apply(tx('chapter19_scan', 2), {}, values, {}, {})
        p.apply(tx('chapter19_day', 2), {}, values, {}, {})
        saved = p.payload()
        self.assertEqual(saved['detector_info'], detectors + [{'chapter_id': 10119, 'day': 1, 'status': 1}])
        self.assertEqual(next(r['clue_list'] for r in saved['map_info'] if r['map_id'] == 2), [3190101, 3190102])
        self.assertEqual(c19.Projector({24029: saved}).payload(), saved)
        self.assertEqual(provider['detector_info'], detectors)

    def test_detector_gates_and_persisted_selection(self):
        values = {24009: {'user_chapter_list': []}}
        p = c19.Projector(values)
        with self.assertRaises(ValueError):
            p.preview(tx('chapter19_scan', 2), {}, values)
        clears = [1031900, 1031928, 1031901, 1031929, 1031930, 1031902, 1031931]
        values[24009]['user_chapter_list'] = [{'id': x, 'clear_times': 1} for x in clears]
        p.apply(tx('chapter19_scan', 2), {}, values, {}, {})
        self.assertIn(101, p._state['scans'])
        p.apply(tx('chapter19_collect', 101, {'clue_id': 3190201}), {}, values, {}, {})
        self.assertEqual(p._state['clues']['101'], 3190201)
        state = deepcopy(p._state)
        with self.assertRaises(ValueError):
            p.preview(tx('chapter19_collect', 101, {'clue_id': 3190202}), {}, values)
        self.assertEqual(p._state, state)
        self.assertEqual(c19.Projector({24029: p.payload()})._state, state)

    def test_v2_backtrack_only_matching_token_advances(self):
        values = {24009: {'user_chapter_list': [{'id': 1032228, 'clear_times': 1},
                                                 {'id': 1032301, 'clear_times': 1},
                                                 {'id': 1032362, 'clear_times': 1}]}}
        p = v2.Projector(values)
        p.apply(tx('chapter_map_move', 4080110103), {}, values, {}, {})
        p.apply(tx('chapter_map_track', 4080101, {'token': '1' * 32}), {}, values, {}, {})
        self.assertEqual(p.battle_token(1032301), '1' * 32)
        before = deepcopy(p._state)
        self.assertFalse(p.advance_after_battle(1032301, '2' * 32, values))
        self.assertEqual(p._state, before)
        self.assertTrue(p.advance_after_battle(1032301, '1' * 32, values))
        self.assertEqual(p._state['backtrack']['start_event'], 4080102)
        p.apply(tx('chapter_map_quit', 40801), {}, values, {}, {})
        self.assertIsNone(p._state['backtrack'])

    def test_advance_requires_exact_adjacent_battle_and_proficiency_chain(self):
        from v5_server.business.h07_role_transactions import proficiency_transaction
        battle = {'kind': 'chapter_mainline_clear', 'target_id': 1032472, 'items': [], 'timestamp': 123,
                  'request': {'battle_id': 42, 'outcome': 1, 'hero_ids': [1001]}}
        prof = proficiency_transaction(battle)
        advance = tx('chapter_map_advance', 1032472, {'token': '1' * 32, 'battle_id': 42})
        v2.validate_advance_chain(None, battle, advance)
        v2.validate_advance_chain(battle, prof, advance)
        for older, previous, changed in (
            (None, None, advance),
            (None, dict(battle, target_id=1032471), advance),
            (None, battle, tx('chapter_map_advance', 1032472, {'token': '1' * 32, 'battle_id': 43})),
            (battle, {'kind': 'unrelated'}, advance),
            (None, prof, advance),
        ):
            with self.assertRaises(ValueError):
                v2.validate_advance_chain(older, previous, changed)

    def test_synthetic_sql_map_state_cold_and_failures(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from v5_server.business import h07_account_snapshot as fresh
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        from v5_server.network.codec import CodecError
        from v5_server.network.framing import ClientFrame
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'chapter_map_qa_fixture'}
        exec(compile(source, 'chapter_map_qa_fixture', 'exec'), ns)
        original = fresh._build_fresh_save
        def prepared(*args, **kwargs):
            built = original(*args, **kwargs)
            chapters = next(r['values']['user_chapter_list'] for r in built['seed']['records'] if r['command'] == 24009)
            chapters.extend({'id': stage, 'clear_times': 1, 'star_list': [1, 0, 0]} for stage in
                (1031900, 1031928, 1031901, 1031929, 1031930, 1031902, 1031931,
                 1032228, 1032301, 1032362, 1032387, 1032471, 1032472))
            from v5_server.business.h07_task_rewards import USER_LEVEL_EXP
            next(r['values'] for r in built['seed']['records'] if r['command'] == 12009)['user_level'] = 60
            next(r['values'] for r in built['seed']['records'] if r['command'] == 23009)['total_exp'] = sum(USER_LEVEL_EXP[:59])
            digest = fresh.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = digest
            if 'backhome_details' in built['navigation']:
                built['navigation']['backhome_details']['seed_sha256'] = digest
            built['progression']['seed_sha256'] = digest
            return built
        previous = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']
        with TemporaryDirectory() as directory, patch.object(fresh, '_build_fresh_save', side_effect=prepared):
            ns['OUT'] = Path(directory)
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                self.assertIn(24029, [f.command for f in frames])
                self.assertIn(24061, [f.command for f in frames])
                def request(command, index, payload, marker=8):
                    body = plan._codec.encode(f'p24_pb.cs_{command}', payload)
                    result = game.handle(ClientFrame(command, index, 0, body, marker)); game.responses_sent(result)
                    return result
                before = plan._settings_store.backend.revision
                original_encode = plan._codec.encode
                def fail(message, payload):
                    if message == 'p24_pb.sc_24031': raise CodecError('injected-map-ack')
                    return original_encode(message, payload)
                with patch.object(plan._codec, 'encode', side_effect=fail):
                    with self.assertRaises(Exception): request(24030, 1, {'map_id': 2})
                self.assertEqual(plan._settings_store.backend.revision, before)
                # A failed frame terminates the game connection; authenticate again.
                game.close(); game, _broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                from v5_server.business.h09_sqlite_store import StoreError
                with patch.object(plan._settings_store.backend, 'commit', side_effect=StoreError('injected-map-sql')):
                    failed = request(24030, 1, {'map_id': 2})
                self.assertNotEqual(plan._codec.decode('p24_pb.sc_24031', failed[-1].body)['result'], 0)
                self.assertEqual(plan._settings_store.backend.revision, before)
                scanned = request(24030, 2, {'map_id': 2})
                self.assertIn(101, plan._codec.decode('p24_pb.sc_24031', scanned[-1].body)['location_id_list'])
                pushes_before = game._auxiliary_push_count
                collected = request(24032, 0, {'location_id': 101}, marker=7)
                self.assertEqual([(f.command, f.index) for f in collected], [(24033, 0)])
                self.assertEqual(game._last_request_index, 2)
                self.assertEqual(game._auxiliary_push_count, pushes_before + 1)
                clue = plan._codec.decode('p24_pb.sc_24033', collected[-1].body)['clue_location']['clue_id']
                revision = plan._settings_store.backend.revision
                for idx, marker in ((0, 7), (3, 8)):
                    duplicate = request(24032, idx, {'location_id': 101}, marker=marker)
                    self.assertEqual(duplicate[-1].body, collected[-1].body)
                    self.assertEqual(plan._settings_store.backend.revision, revision)
                projector, own, map_values = c19._candidate(plan, plan._settings_store.snapshot(), v2, ns['NOW'])
                projector.preview(tx('chapter_map_move', 4080110103), own, map_values)
                moved = request(24064, 4, {'new_location': 4080110103})
                self.assertEqual([f.command for f in moved], [24061, 24065])
                tracked = request(24066, 5, {'event_id': 4080101})
                self.assertEqual([f.command for f in tracked], [24061, 24067])
                from v5_server.business.h08_battle_session import BattleSessions
                plan._battle_sessions = BattleSessions(lambda owner: owner is game)
                body = plan._codec.encode('p54_pb.cs_54034', {'stage_id': 1032301})
                entered = game.handle(ClientFrame(54034, 6, 0, body, 8)); game.responses_sent(entered)
                entered_result = plan._codec.decode('p54_pb.sc_54035', entered[-1].body)
                self.assertEqual(entered_result['result'], 0)
                body = plan._codec.encode('p12_pb.cs_12002', {'story_id': 103230101})
                viewed = game.handle(ClientFrame(12002, 7, 0, body, 8)); game.responses_sent(viewed)
                self.assertEqual(plan._codec.decode('p12_pb.sc_12003', viewed[-1].body)['result'], 0)
                body = plan._codec.encode('p54_pb.cs_54032', {'battle_id': entered_result['battle_id']})
                settled = game.handle(ClientFrame(54032, 8, 0, body, 8)); game.responses_sent(settled)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033', settled[-1].body)['result'], 0)
                self.assertIn(24061, [f.command for f in settled])
                next_map = next(plan._codec.decode('p24_pb.sc_24061', f.body) for f in settled if f.command == 24061)
                self.assertEqual(next_map['backtrack_list'][0]['start_event'], 4080102)
                plan._battle_udp_port = 38004
                common = {'type': 1, 'dest': 1032302, 'activity_id': 0, 'battle_times': 1, 'battle_vs': 305,
                          'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 0,
                          'hero_list': [{'hero_id': ident, 'hero_type': 2, 'owner_id': 0} for ident in (318, 241)],
                          'mimir_info': []}
                body = plan._codec.encode('p54_pb.cs_54030', {'common_info': common, 'is_restarted_battle': 0})
                entered = game.handle(ClientFrame(54030, 9, 0, body, 8)); game.responses_sent(entered)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54031', entered[0].body)['result'], 0)
                body = plan._codec.encode('p12_pb.cs_12002', {'story_id': 103230201})
                viewed = game.handle(ClientFrame(12002, 10, 0, body, 8)); game.responses_sent(viewed)
                self.assertEqual(plan._codec.decode('p12_pb.sc_12003', viewed[-1].body)['result'], 0)
                from v5_server.network.battle_report import PrologueReport
                running = plan._battle_sessions.current(); peer = ('127.0.0.1', 24000)
                plan._battle_sessions.ready(peer, session.user_id, running.battle_id)
                plan._battle_sessions.accept_report(peer, PrologueReport(
                    running.battle_id, session.user_id, 1, 100000, (24, 34), (9997, 1), 0))
                body = plan._codec.encode('p54_pb.cs_54032', {'battle_id': running.battle_id})
                settled = game.handle(ClientFrame(54032, 11, 0, body, 8)); game.responses_sent(settled)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033', settled[-1].body)['result'], 0)
                next_map = next(plan._codec.decode('p24_pb.sc_24061', f.body) for f in settled if f.command == 24061)
                self.assertNotEqual(next_map['backtrack_list'][0]['start_event'], 4080102)
                next_event = next_map['backtrack_list'][0]['start_event']
                body = plan._codec.encode('p12_pb.cs_12002', {'story_id': 103230202})
                viewed = game.handle(ClientFrame(12002, 12, 0, body, 8)); game.responses_sent(viewed)
                self.assertEqual(plan._codec.decode('p12_pb.sc_12003', viewed[-1].body)['result'], 0)
                tracked = request(24066, 13, {'event_id': 5000272})
                self.assertEqual([f.command for f in tracked], [24061, 24067])
                from v5_server.business.h07_settings_store import SettingsStoreError
                revision = plan._settings_store.backend.revision
                isolated = tx('chapter_map_advance', 1032472, {'token': '1' * 32, 'battle_id': 42})
                isolated['timestamp'] = ns['NOW']
                with self.assertRaises(SettingsStoreError):
                    plan._settings_store.commit_role_transaction(isolated, expected_revision=revision)
                self.assertEqual(plan._settings_store.backend.revision, revision)
                from v5_server.business.h08_seizure_battle import _account_state
                current, _balances, _sources = _account_state(plan, plan._settings_store.snapshot(), ns['NOW'])
                hero = next(row['hero_base_info']['id'] for row in current[14009]['hero_info_list']
                            if row.get('unlock') == 1)
                common = {'type': 1, 'dest': 1032472, 'activity_id': 0, 'battle_times': 1, 'battle_vs': 305,
                          'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 0,
                          'hero_list': [{'hero_id': hero, 'hero_type': 1, 'owner_id': session.user_id}],
                          'mimir_info': [{'mimir_id': 0, 'hero_id': 0}]}
                body = plan._codec.encode('p54_pb.cs_54030', {'common_info': common, 'is_restarted_battle': 0})
                entered = game.handle(ClientFrame(54030, 14, 0, body, 8)); game.responses_sent(entered)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54031', entered[0].body)['result'], 0)
                running = plan._battle_sessions.current()
                plan._battle_sessions.ready(peer, session.user_id, running.battle_id)
                plan._battle_sessions.accept_report(peer, PrologueReport(
                    running.battle_id, session.user_id, 1, 100000, (24, 34), (9997, 1), 0))
                before_count = plan._settings_store.backend.heads['role'].count
                body = plan._codec.encode('p54_pb.cs_54032', {'battle_id': running.battle_id})
                settled = game.handle(ClientFrame(54032, 15, 0, body, 8)); game.responses_sent(settled)
                self.assertEqual(plan._codec.decode('p54_pb.sc_54033', settled[-1].body)['result'], 0)
                self.assertEqual(plan._settings_store.backend.heads['role'].count, before_count + 3)
                next_map = next(plan._codec.decode('p24_pb.sc_24061', f.body) for f in settled if f.command == 24061)
                next_event = next_map['backtrack_list'][0]['start_event']
                self.assertGreaterEqual(verify_reconstruction(plan._settings_store.backend)['commits'], 1)
                game.close()
            finally:
                plan.close()
            cold, cold_session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(cold, cold_session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                map19 = next(cold._codec.decode('p24_pb.sc_24029', f.body) for f in frames if f.command == 24029)
                self.assertEqual(next(x for row in map19['map_info'] for x in row.get('clue_location_list', [])
                                      if x['location_id'] == 101)['clue_id'], clue)
                mapv2 = next(cold._codec.decode('p24_pb.sc_24061', f.body) for f in frames if f.command == 24061)
                self.assertEqual(mapv2['backtrack_list'][0]['start_event'], next_event)
                self.assertGreaterEqual(verify_reconstruction(cold._settings_store.backend)['commits'], 1)
                game.close()
            finally:
                cold.close()

    def test_19_first_day_from_chapter_gate_through_detector(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from v5_server.business import h07_account_snapshot as fresh
        from v5_server.business.h07_task_rewards import USER_LEVEL_EXP
        from v5_server.business.h08_battle_session import BattleSessions
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        from v5_server.network.battle_report import PrologueReport
        from v5_server.network.framing import ClientFrame
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'chapter19_day_qa_fixture'}
        exec(compile(source, 'chapter19_day_qa_fixture', 'exec'), ns)
        original = fresh._build_fresh_save
        def prepared(*args, **kwargs):
            built = original(*args, **kwargs)
            chapters = next(r['values']['user_chapter_list'] for r in built['seed']['records'] if r['command'] == 24009)
            chapters.append({'id': 1031830, 'clear_times': 1, 'star_list': [1, 0, 0]})
            next(r['values'] for r in built['seed']['records'] if r['command'] == 12009)['user_level'] = 60
            next(r['values'] for r in built['seed']['records'] if r['command'] == 23009)['total_exp'] = sum(USER_LEVEL_EXP[:59])
            digest = fresh.fresh_digest(built['seed'])
            built['navigation']['seed_sha256'] = digest
            if 'backhome_details' in built['navigation']:
                built['navigation']['backhome_details']['seed_sha256'] = digest
            built['progression']['seed_sha256'] = digest
            return built
        previous = ns['auth'].NOW
        self.addCleanup(setattr, ns['auth'], 'NOW', previous)
        ns['auth'].NOW = ns['NOW']
        with TemporaryDirectory() as directory, patch.object(fresh, '_build_fresh_save', side_effect=prepared):
            ns['OUT'] = Path(directory)
            path, _, inputs, config = ns['prepare'](True)
            plan, session = ns['auth'].make_plan(inputs, config, path / 'save.sqlite3')
            try:
                game, _broker = ns['auth'].authenticate(plan, session)
                frames = game.handle(ClientFrame(10200, 0, 0, b'', 8)); game.responses_sent(frames)
                plan._battle_sessions = BattleSessions(lambda owner: owner is game)
                def chapter_rows(frames):
                    return {row['id']: row['clear_times'] for frame in frames if frame.command == 24009
                            for row in plan._codec.decode('p24_pb.sc_24009', frame.body)['user_chapter_list']}
                visible = chapter_rows(frames)
                self.assertEqual(visible[1031900], 0)
                self.assertNotIn(1031928, visible)
                plan._battle_udp_port = 38004
                index = 0
                def request(command, payload):
                    nonlocal index
                    index += 1
                    body = plan._codec.encode(f'p{command // 1000}_pb.cs_{command}', payload)
                    result = game.handle(ClientFrame(command, index, 0, body, 8)); game.responses_sent(result)
                    return result
                for stage, story_id, standards in (
                    (1031900, 103190001, None), (1031928, 103192801, None), (1031901, None, [179]),
                    (1031929, 103192901, None), (1031930, 103193001, None),
                    (1031902, None, [179, 180]), (1031931, 103193101, None),
                    (1031903, 103190301, [179, 180]),
                    (1031932, 103193201, None), (1031933, 103193301, None),
                    (1031934, 103193401, None), (1031935, 103193501, None),
                    (1031936, 103193601, None), (1031904, None, [180])):
                    if standards is None:
                        frames = request(54034, {'stage_id': stage})
                        reply = plan._codec.decode('p54_pb.sc_54035', frames[-1].body)
                        self.assertEqual(reply['result'], 0, stage)
                        story = request(12002, {'story_id': story_id})
                        self.assertEqual(plan._codec.decode('p12_pb.sc_12003', story[-1].body)['result'], 0, stage)
                        battle_id = reply['battle_id']
                    else:
                        from v5_server.business.h08_seizure_battle import _account_state
                        prior_values, _wallet, _sources = _account_state(plan, plan._settings_store.snapshot(), ns['NOW'])
                        common = {'type': 1, 'dest': stage, 'activity_id': 0, 'battle_times': 1, 'battle_vs': 305,
                                  'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 0,
                                  'hero_list': [{'hero_id': ident, 'hero_type': 2, 'owner_id': 0} for ident in standards],
                                  'mimir_info': []}
                        frames = request(54030, {'common_info': common, 'is_restarted_battle': 0})
                        self.assertEqual(plan._codec.decode('p54_pb.sc_54031', frames[0].body)['result'], 0, stage)
                        player = next(plan._codec.decode('p54_pb.sc_54003', f.body) for f in frames if f.command == 54003)
                        heroes = player['player_info']['player_battle_info']['hero_list']
                        self.assertEqual([h['hero_base_info']['id'] for h in heroes], standards)
                        self.assertTrue(all(h['hero_type'] == 2 and len(h['equip_list']) == 6 for h in heroes))
                        if story_id is not None:
                            story = request(12002, {'story_id': story_id})
                            self.assertEqual(plan._codec.decode('p12_pb.sc_12003', story[-1].body)['result'], 0, stage)
                        running = plan._battle_sessions.current(); battle_id = running.battle_id
                        peer = ('127.0.0.1', 24000)
                        plan._battle_sessions.ready(peer, session.user_id, battle_id)
                        plan._battle_sessions.accept_report(peer, PrologueReport(
                            battle_id, session.user_id, 1, 100000, (24, 34), (9997, 1), 0))
                    settled = request(54032, {'battle_id': battle_id})
                    if stage in (1031900, 1031901):
                        following = {1031900: 1031928, 1031901: 1031929}[stage]
                        self.assertEqual(chapter_rows(settled)[following], 0)
                    battle_reply = plan._codec.decode('p54_pb.sc_54033', settled[-1].body)
                    self.assertEqual(battle_reply['result'], 0, stage)
                    self.assertEqual(battle_reply['battle_result']['all_drop_list'][0]['gain_list'],
                                     [{'id': 1, 'num': 50}, {'id': 2, 'num': 1000}])
                    if standards is not None:
                        after_values, _wallet, _sources = _account_state(plan, plan._settings_store.snapshot(), ns['NOW'])
                        for provider in (14009, 13009, 46011):
                            self.assertEqual(after_values[provider], prior_values[provider])
                    if stage == 1031904:
                        story = request(12002, {'story_id': 103190402})
                        self.assertEqual(plan._codec.decode('p12_pb.sc_12003', story[-1].body)['result'], 0)
                scanned = request(24030, {'map_id': 2})
                self.assertIn(101, plan._codec.decode('p24_pb.sc_24031', scanned[-1].body)['location_id_list'])
                self.assertGreaterEqual(verify_reconstruction(plan._settings_store.backend)['commits'], 1)
                game.close()
            finally:
                plan.close()


if __name__ == '__main__':
    unittest.main()
