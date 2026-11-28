"""Owned Core Challenge RPC, UDP and cold SQLite tests on disposable saves."""
from copy import deepcopy
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_core_challenge_scope import provider_for_stage
from tests.network.test_h09_core_normal_sql import (
    _NOW, _QA_DIR, _entry_request, _mode_report_body, _test_qualification_factory, _varint_field, hero_entry,
)
from tests.network.test_h09_fresh_core_sql import _core_factory_namespace
from tests.network.test_h09_newbie_v3_sql import _ModernSqlFixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h09_core_challenge as challenge
from v5_server.business import h09_core_challenge_projector as mode
from v5_server.business import h09_core_challenge_scope as scope
from v5_server.business import h09_core_verification_data as catalog
from v5_server.business import h09_core_verification_conditions as conditions
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_receipts import canonical_key
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import ModeReport
from v5_server.network.battle_wire import AppFrame

STAGES = {1: 3092001, 2: 3092011, 3: 3092041, 4: 3092091}
CLAIMS = {1: 89018, 2: 89030, 3: 89434, 4: 89804}
SEASON_TIPS = {1: 89036, 2: 89038, 3: 89438}


def _task_for_stage(number, child, stage):
    return next(task for task in scope.get_clear_task_ids(number, child)
                if conditions.get_condition(catalog.get_challenge_reward(task)['condition'])['params'] == [stage])


class CoreChallengeSqlTests(TestCase):
    def setUp(self):
        _QA_DIR.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=_QA_DIR, prefix='core-challenge-sql-')
        self.addCleanup(temp.cleanup)
        namespace = _core_factory_namespace(Path(temp.name), _NOW)
        self.addCleanup(setattr, namespace['auth'], 'NOW', namespace['previous_auth_now'])
        self.enterContext(_test_qualification_factory(80))
        self.rows = []
        for number, stage in STAGES.items():
            dates = {'start': _NOW - 60, 'stop': _NOW + 60}
            self.rows.extend(provider_for_stage(number, stage, parent=dates, child=dates)['activity_list'])
        original = account.OwnAccountPlan._role_replay_values

        def replay_values(plan, settings, now):
            values = original(plan, settings, now)
            values[11001] = {'activity_list': [*values[11001]['activity_list'], *deepcopy(self.rows)]}
            return values

        self.enterContext(patch.object(account.OwnAccountPlan, '_role_replay_values', replay_values))
        self.fx = _ModernSqlFixture(namespace)
        self.addCleanup(self.fx.close)
        self.fx.open()
        self.ids = count(1 << 41)
        self._attach_battles()

    def _attach_battles(self):
        self.sessions = BattleSessions(lambda owner: owner is self.fx.game, id_factory=self.ids.__next__)
        self.fx.plan._battle_sessions = self.sessions
        self.fx.plan._battle_udp_port = 32103
        self.endpoint = BattleEndpoint(self.sessions)

    @property
    def runtime(self):
        return self.fx.plan._sqlite_runtime

    def _enter(self, number, stage=None, *, team=0, hero=None, affixes=()):
        stage = STAGES[number] if stage is None else stage
        _, _, battle_type, child, _ = scope.get_stage_identity(number, stage)
        request = _entry_request(stage)
        request['common_info'].update(type=battle_type, activity_id=child, index=0,
                                      opts=[{'key': 1, 'value': list(affixes)}, {'key': 2, 'value': [team]}])
        if hero is not None:
            request['common_info']['hero_list'] = [hero_entry(hero)]
        return self.fx.call(54030, request)[0]

    def _report(self, session, *, outcome=1):
        peer = SimpleNamespace(ready=False)
        key = ('core-challenge-synthetic-peer', session.battle_id)
        ready = _varint_field(1, session.player_id) + _varint_field(2, session.battle_id)
        self.assertTrue(self.endpoint._application(key, peer, AppFrame(1, 130, ready, rpc_id=1)))
        replies = self.endpoint._application(key, peer, AppFrame(1, 132,
            _mode_report_body(session, outcome=outcome), rpc_id=2))
        self.assertTrue(any(reply.opcode == 134 for reply in replies))
        self.assertIsInstance(session.report, ModeReport)

    def _win(self, number, stage=None, **kwargs):
        self.assertEqual(self._enter(number, stage, **kwargs)['result'], 0)
        session = self.sessions.current()
        self._report(session)
        response, frames, _ = self.fx.call(54032, {'battle_id': session.battle_id})
        self.assertEqual(response['result'], 0)
        role_transactions = list(self.fx.plan._settings_store.snapshot()['role_transactions'])
        self.assertEqual([row['kind'] for row in role_transactions[-2:]],
                         [mode.KIND, 'hero_proficiency'])
        proficiency = role_transactions[-1]
        self.assertEqual(proficiency['request']['battle_id'], session.battle_id)
        self.assertEqual(proficiency['request']['hero_ids'], list(session.hero_ids))
        self.assertIn(14007, [row.command for row in frames])
        hero_push = next(row for row in frames if row.command == 14007)
        pushed_hero = self.fx.plan._codec.decode('p14_pb.sc_14007', hero_push.body)['hero']
        self.assertEqual(pushed_hero['hero_base_info']['id'], session.hero_ids[0])
        self.assertGreaterEqual(pushed_hero['clear_times'], 1)
        return frames

    def _push(self, number, frames):
        command = challenge.PUSH_COMMANDS[number]
        matching = [frame for frame in frames if frame.command == command]
        self.assertEqual(len(matching), 1, [frame.command for frame in frames])
        return self.fx.plan._codec.decode(f'p89_pb.sc_{command}', matching[0].body)

    def _summary(self):
        store = self.runtime.store
        state = self.runtime.role_state['gear_projectors'].get(mode.REPLAY_KEY)
        receipts = store._conn.execute(
            'SELECT receipt_key,family,result_payload FROM claim_receipts '
            "WHERE family GLOB 'core_challenge_*' ORDER BY receipt_key",
        ).fetchall()
        return (store.commit_id, deepcopy(vars(state)) if state is not None else None,
                self.runtime.role_state['balances'].get(1, 0), [tuple(row) for row in receipts])

    def test_four_owned_routes_cold_recovery_and_exact_awards(self):
        requests = []
        expected_increase = 0
        initial_balance = self._summary()[2]
        for number, stage in STAGES.items():
            with self.subTest(mode=number):
                _, _, _, child, parent = scope.get_stage_identity(number, stage)
                task = _task_for_stage(number, child, stage)
                request = {'activity_id': parent if number == 4 else child, 'assignment_id': [task]}
                requests.append((number, task, request))
                baseline = self._summary()
                self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
                self.assertEqual(self._enter(number)['result'], 0)
                self.assertEqual(self._summary(), baseline)
                session = self.sessions.current()
                self._report(session)
                settle = {'battle_id': session.battle_id}
                response, frames, _ = self.fx.call(54032, settle)
                self.assertEqual(response['result'], 0)
                self.assertEqual(self._push(number, frames)['finish_assignment_list'],
                                 [{'assignment_id': task, 'state': 1}])
                result_key = canonical_key(mode.battle_key(self.runtime.store.save_id, session.battle_id))
                self.assertEqual(self.runtime.store.receipt(result_key)['family'], 'core_challenge_battle_result')
                after_settle = self._summary()
                self.assertEqual(self.fx.call(54032, settle)[0], response)
                self.assertEqual(self._summary(), after_settle)

                claim, frames, _ = self.fx.call(CLAIMS[number], request)
                items = [{'id': ident, 'num': amount}
                         for ident, amount in catalog.get_challenge_reward(task)['reward']]
                self.assertEqual(claim, {'result': 0, 'reward_list': items})
                expected_increase += items[0]['num']
                self.assertEqual(self._push(number, frames)['finish_assignment_list'],
                                 [{'assignment_id': task, 'state': 2}])
                self.assertEqual(self._summary()[2], initial_balance + expected_increase)
                after_claim = self._summary()
                self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
                self.assertEqual(self._summary(), after_claim)

        before_cold = self._summary()
        copy = self.fx.path / 'cold-copy'
        copy.mkdir()
        self.runtime.store.backup(copy / 'save.sqlite3')
        self.fx.path = copy
        with patch.object(HistoryView, '__iter__', side_effect=AssertionError('cold history scan')):
            self.fx.cold()
        self._attach_battles()
        self.assertEqual(self._summary(), before_cold)
        families = [row[1] for row in before_cold[3]]
        self.assertEqual(families.count('core_challenge_battle_result'), 4)
        self.assertEqual(families.count('core_challenge_clear_award'), 4)
        self.assertEqual(families.count('core_challenge_badge'), 4)
        for number, task, request in requests:
            self.assertEqual(self._push(number, self.fx.init_frames)['finish_assignment_list'],
                             [{'assignment_id': task, 'state': 2}])
            self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
        self.assertEqual(self._summary(), before_cold)

    def test_closed_window_wrong_stage_and_loss_cannot_award(self):
        _, stage, _, child, parent = scope.get_stage_identity(4, STAGES[4])
        task = _task_for_stage(4, child, stage)
        request = {'activity_id': parent, 'assignment_id': [task]}
        baseline = self._summary()
        self.assertEqual(self._enter(4, 3093121)['result'], 2)  # Different activity window.
        self.assertEqual(self._enter(4, 3093091, team=3)['result'], 2)
        dates = {'start': _NOW - 60, 'stop': _NOW + 60}
        conflicting = provider_for_stage(4, 3092111, parent=dates, child=dates)['activity_list']
        self.rows.extend(conflicting)
        try:
            self.assertEqual(self._enter(4)['result'], 2)
        finally:
            del self.rows[-len(conflicting):]
        self.assertEqual(self._summary(), baseline)
        self.assertEqual(self._enter(4)['result'], 0)
        session = self.sessions.current()
        self._report(session, outcome=3)
        response, frames, _ = self.fx.call(54032, {'battle_id': session.battle_id})
        self.assertEqual(response['result'], 0)
        self.assertNotIn(14007, [row.command for row in frames])
        role_transactions = list(self.fx.plan._settings_store.snapshot()['role_transactions'])
        self.assertFalse(any(row['kind'] == 'hero_proficiency'
                             and row['request']['battle_kind'] == mode.KIND
                             and row['request']['battle_id'] == session.battle_id
                             for row in role_transactions))
        self.assertEqual(self._push(4, frames).get('finish_assignment_list', []), [])
        after_loss = self._summary()
        self.assertEqual(self.fx.call(CLAIMS[4], request)[0]['result'], 2)
        self.assertEqual(self._summary(), after_loss)
        next(row for row in self.rows if row['activity_id'] == parent)['state'] = 0
        self.assertEqual(self._enter(4)['result'], 2)
        self.assertEqual(self.fx.call(CLAIMS[4], request)[0]['result'], 2)
        self.assertEqual(self._summary(), after_loss)

    def test_mode4_award_requires_all_three_owned_team_slots(self):
        stage = 3093091
        _, _, _, child, parent = scope.get_stage_identity(4, stage)
        task = _task_for_stage(4, child, stage)
        request = {'activity_id': parent, 'assignment_id': [task]}
        heroes = [hero['hero_base_info']['id'] for hero in self.runtime.role_state['own']['hero_info_list']
                  if hero.get('unlock') == 1]
        self.assertGreaterEqual(len(heroes), 3)
        for index, hero in enumerate(heroes[:3]):
            self.assertEqual(self.fx.call(CLAIMS[4], request)[0]['result'], 2)
            self.assertEqual(self._enter(4, stage, team=index, hero=hero)['result'], 0)
            session = self.sessions.current()
            self._report(session)
            response, frames, _ = self.fx.call(54032, {'battle_id': session.battle_id})
            self.assertEqual(response['result'], 0)
            push = self._push(4, frames)
            locks = next(row['common_locks'] for row in push['common_stages'] if row['stage_id'] == stage)
            self.assertEqual([row['index'] for row in locks], list(range(index + 1)))
            self.assertEqual([row['hero_id_list'] for row in locks], [[item] for item in heroes[:index + 1]])
            self.assertEqual(push.get('finish_assignment_list', []),
                             [{'assignment_id': task, 'state': 1}] if index == 2 else [])
            if index < 2:
                self.assertEqual(self._enter(4, stage, team=index + 1, hero=hero)['result'], 2)
        self.assertEqual(self.fx.call(CLAIMS[4], request)[0]['result'], 0)
        before_cold = self._summary()
        self.fx.cold()
        self.assertIn({'assignment_id': task, 'state': 2},
                      self._push(4, self.fx.init_frames)['finish_assignment_list'])
        self.assertEqual(self.fx.call(CLAIMS[4], request)[0]['result'], 2)
        self.assertEqual(self._summary(), before_cold)

    def test_claim_receipt_insert_failure_rolls_back_wallet_and_claim(self):
        number, stage = 1, STAGES[1]
        _, _, _, child, _ = scope.get_stage_identity(number, stage)
        task = _task_for_stage(number, child, stage)
        request = {'activity_id': child, 'assignment_id': [task]}
        self.assertEqual(self._enter(number)['result'], 0)
        session = self.sessions.current()
        self._report(session)
        self.assertEqual(self.fx.call(54032, {'battle_id': session.battle_id})[0]['result'], 0)
        before = self._summary()
        conn = self.runtime.store._conn
        conn.execute("CREATE TEMP TRIGGER fail_core_challenge_receipt BEFORE INSERT ON claim_receipts "
                     "WHEN NEW.family = 'core_challenge_clear_award' "
                     "BEGIN SELECT RAISE(ABORT, 'injected challenge claim failure'); END")
        try:
            with self.assertRaisesRegex(InitializationError, 'sqlite-save-receipt-conflict'):
                self.fx.call(CLAIMS[number], request)
        finally:
            conn.execute('DROP TRIGGER fail_core_challenge_receipt')
        self.assertEqual(self._summary(), before)
        self.fx.cold()
        self.assertEqual(self._summary(), before)
        self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 0)
        after = self._summary()
        self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
        self.assertEqual(self._summary(), after)

    def test_reset_routes_keep_claims_and_badges_and_revoke_the_old_battle(self):
        commands = {1: (89022, 89016), 2: (89034, 89028), 3: (89436, 89432), 4: (89802, 89806)}
        for number, stage in STAGES.items():
            with self.subTest(mode=number):
                _, _, _, child, parent = scope.get_stage_identity(number, stage)
                task = _task_for_stage(number, child, stage)
                claim = {'activity_id': child, 'assignment_id': [task]}
                self.assertEqual(self._enter(number)['result'], 0)
                session = self.sessions.current()
                self._report(session)
                self.assertEqual(self.fx.call(54032, {'battle_id': session.battle_id})[0]['result'], 0)
                self.assertEqual(self.fx.call(CLAIMS[number], claim)[0]['result'], 0)
                self.assertEqual(self._enter(number)['result'], 0)
                pending = self.sessions.current()
                single, all_stages = commands[number]
                request = {'activity_id': child, 'stage_id': stage}
                if number == 4:
                    request['team_index'] = 0
                response, frames, _ = self.fx.call(single, request)
                self.assertEqual(response['result'], 0)
                self.assertIn({'assignment_id': task, 'state': 2}, self._push(number, frames)['finish_assignment_list'])
                self.assertEqual(self.fx.call(54032, {'battle_id': pending.battle_id})[0]['result'], 2)
                if number == 4:
                    # Native ResetAll omits stage_id despite the captured schema label.
                    reset = self.fx.call(all_stages, {}, raw_body=_varint_field(1, parent))[0]
                else:
                    reset = self.fx.call(all_stages, {'activity_id': child})[0]
                self.assertEqual(reset['result'], 0)
                self.assertEqual(self.fx.call(CLAIMS[number], claim)[0]['result'], 2)
        after = self._summary()
        self.fx.cold()
        self.assertEqual(self._summary(), after)
        badges = next(frame for frame in self.fx.init_frames if frame.command == 89021)
        illustrated = self.fx.plan._codec.decode('p89_pb.sc_89021', badges.body)['illustrated']
        self.assertEqual(len(illustrated), 4)

    def test_affix_unlocks_cost_and_one_clear_proof_grant_exact_items(self):
        for number, main, select, task in ((1, 3093001, 89014, 40306), (2, 3093011, 89026, 40404)):
            with self.subTest(mode=number):
                _, _, _, child, _ = scope.get_stage_identity(number, main)
                reward = catalog.get_challenge_reward(task)
                ids = conditions.get_condition(reward['condition'])['params'][0]

                def selection(chosen):
                    rows = ([{'buff_id': ident, 'level': 1, 'type': 1 if ident in ids[:2] else 2}
                             for ident in chosen] if number == 1 else chosen)
                    return {'activity_id': child, 'buff_list': rows}

                request = {'activity_id': child, 'assignment_id': [task]}
                self.assertEqual(self.fx.call(select, selection(ids))[0]['result'], 2)
                self.assertEqual(self._enter(number, main, affixes=ids)['result'], 2)
                self._win(number)
                if number == 1:
                    for subset in (ids[:2], ids[2:]):
                        self.assertEqual(self.fx.call(select, selection(subset))[0]['result'], 0)
                        self._win(number, main, affixes=subset)
                    self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
                self.assertEqual(self.fx.call(select, selection(ids))[0]['result'], 0)
                self.assertEqual(self._enter(number, main, affixes=ids[:1])['result'], 2)
                frames = self._win(number, main, affixes=ids)
                self.assertIn({'assignment_id': task, 'state': 1},
                              self._push(number, frames)['finish_assignment_list'])
                before = dict(self.runtime.role_state['balances'])
                result, _, _ = self.fx.call(CLAIMS[number], request)
                items = [{'id': ident, 'num': count} for ident, count in sorted(reward['reward'])]
                self.assertEqual(result, {'result': 0, 'reward_list': items})
                for item in items:
                    ident = item['id']
                    self.assertEqual(self.runtime.role_state['balances'][ident], before.get(ident, 0) + item['num'])
                self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
                harder = [723020, 723040] if number == 1 else [723060, 723080]
                self.assertEqual(self.fx.call(select, selection(harder))[0]['result'], 0)
                frames = self._win(number, main, affixes=harder)
                stage = self._push(number, frames)['challenge_stage']
                self.assertEqual(stage['recently_challenge_value'], 18172)
                self.assertEqual(stage['max_challenge_value'], 18172)
                illustrated = next(frame for frame in frames if frame.command == 89021)
                badges = self.fx.plan._codec.decode('p89_pb.sc_89021', illustrated.body)['illustrated']
                upper_condition = next(row for row in conditions.get_conditions_by_type(11305)
                                       if row['params'] == [main, 18000])
                upper_badge = next(ident for ident in catalog.CHALLENGE_BADGE_IDS
                                   if catalog.get_challenge_badge(ident)['unlock_condition'] == upper_condition['id'])
                self.assertIn({'illustrated_id': upper_badge, 'time': _NOW}, badges)
        before_cold = self._summary()
        wallet_before = dict(self.runtime.role_state['balances'])
        self.fx.cold()
        self.assertEqual(self._summary(), before_cold)
        self.assertEqual(self.runtime.role_state['balances'], wallet_before)

    def test_aggregate_award_requires_current_scores_and_all_mode4_teams(self):
        for number, main, upper in ((3, 3093041, 18000), (4, 3093091, 22000)):
            with self.subTest(mode=number):
                _, _, _, child, parent = scope.get_stage_identity(number, main)
                award_cfg = next(row for row in map(catalog.get_challenge_reward, catalog.CHALLENGE_REWARD_IDS)
                                 if row['activity_id'] == child and row['condition'] and
                                 conditions.get_condition(row['condition'])['params'] == [main, upper])
                request = {'activity_id': parent if number == 4 else child, 'assignment_id': [award_cfg['task_id']]}
                heroes = [row['hero_base_info']['id'] for row in self.runtime.role_state['own']['hero_info_list']
                          if row.get('unlock') == 1]
                for slot in range(challenge.team_count(number, main)):
                    frames = self._win(number, main, team=slot, hero=heroes[slot])
                    if number == 4:
                        score = next(frame for frame in frames if frame.command == 89811)
                        self.assertEqual(self.fx.plan._codec.decode('p89_pb.sc_89811', score.body)['score'], 4326)
                self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
                self._win(number)
                if number == 4:
                    self._win(number, 3092092)
                self.assertEqual(self.fx.call(89436 if number == 3 else 89802, {
                    'activity_id': child, 'stage_id': main, **({'team_index': 1} if number == 4 else {}),
                })[0]['result'], 0)
                self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)
                self._win(number, main, team=1 if number == 4 else 0,
                          hero=heroes[1 if number == 4 else 0])
                response, _, _ = self.fx.call(CLAIMS[number], request)
                self.assertEqual(response, {'result': 0, 'reward_list': [{'id': ident, 'num': count}
                                 for ident, count in sorted(award_cfg['reward'])]})
                self.assertEqual(self.fx.call(CLAIMS[number], request)[0]['result'], 2)

    def test_season_tip_ack_is_persisted_idempotently_and_restored_cold(self):
        requests = {}
        for number in SEASON_TIPS:
            with self.subTest(mode=number):
                _, _, _, child, _ = scope.get_stage_identity(number, STAGES[number])
                request = {'activity_id': child}
                requests[number] = request
                self.assertTrue(self._push(number, self.fx.init_frames)['first_enter'])

                response, frames, _ = self.fx.call(SEASON_TIPS[number], request)
                self.assertEqual(response, {'result': 0})
                self.assertFalse(self._push(number, frames)['first_enter'])
                committed = self._summary()

                response, frames, _ = self.fx.call(SEASON_TIPS[number], request)
                self.assertEqual(response, {'result': 0})
                self.assertEqual([frame.command for frame in frames], [SEASON_TIPS[number] + 1])
                self.assertEqual(self._summary(), committed)

        before_cold = self._summary()
        self.fx.cold()
        self.assertEqual(self._summary(), before_cold)
        for number, request in requests.items():
            with self.subTest(mode=number, phase='cold-restore'):
                self.assertFalse(self._push(number, self.fx.init_frames)['first_enter'])
                committed = self._summary()
                response, frames, _ = self.fx.call(SEASON_TIPS[number], request)
                self.assertEqual(response, {'result': 0})
                self.assertEqual([frame.command for frame in frames], [SEASON_TIPS[number] + 1])
                self.assertEqual(self._summary(), committed)

    def test_season_tip_rejects_parent_wrong_mode_and_inactive_activity_without_writes(self):
        _, _, _, child, parent = scope.get_stage_identity(1, STAGES[1])
        _, _, _, other_mode_child, _ = scope.get_stage_identity(2, STAGES[2])
        cases = (
            ('parent-id', parent),
            ('wrong-mode-child', other_mode_child),
            ('inactive-child', child),
        )
        for label, activity_id in cases:
            with self.subTest(case=label):
                row = next((item for item in self.rows if item['activity_id'] == child), None)
                previous_state = row['state'] if label == 'inactive-child' else None
                if row is not None and label == 'inactive-child':
                    row['state'] = 0
                baseline = self._summary()
                try:
                    response, frames, _ = self.fx.call(
                        SEASON_TIPS[1], {'activity_id': activity_id},
                    )
                finally:
                    if row is not None and label == 'inactive-child':
                        row['state'] = previous_state
                self.assertEqual(response, {'result': 2})
                self.assertEqual([frame.command for frame in frames], [SEASON_TIPS[1] + 1])
                self.assertEqual(self._summary(), baseline)

    def test_season_tip_reset_keeps_ack_and_new_absolute_window_rearms_it(self):
        number = 1
        _, _, _, child, parent = scope.get_stage_identity(number, STAGES[number])
        request = {'activity_id': child}
        self.assertTrue(self._push(number, self.fx.init_frames)['first_enter'])

        # Create progress so the in-window reset is a real state transition.
        self._win(number)
        response, frames, _ = self.fx.call(SEASON_TIPS[number], request)
        self.assertEqual(response, {'result': 0})
        self.assertFalse(self._push(number, frames)['first_enter'])

        response, frames, _ = self.fx.call(89016, request)
        self.assertEqual(response, {'result': 0})
        snapshot = self._push(number, frames)
        self.assertFalse(snapshot['first_enter'])
        self.assertEqual(snapshot.get('common_stage', []), [])
        state = self.runtime.role_state['gear_projectors'][mode.REPLAY_KEY]._state[str(child)]
        self.assertTrue(state['season_tip_seen'])
        self.assertEqual(state['stages'], {})

        # Reusing the child ID at a later absolute start is a new prompt window.
        next_start = _NOW - 30
        for row in self.rows:
            if row['activity_id'] in (child, parent):
                row['start_time'] = next_start
        self.fx.cold()
        self.assertTrue(self._push(number, self.fx.init_frames)['first_enter'])

        response, frames, _ = self.fx.call(SEASON_TIPS[number], request)
        self.assertEqual(response, {'result': 0})
        self.assertFalse(self._push(number, frames)['first_enter'])
        state = self.runtime.role_state['gear_projectors'][mode.REPLAY_KEY]._state[str(child)]
        self.assertEqual(state['start'], next_start)
        self.assertTrue(state['season_tip_seen'])
        after_new_window_ack = self._summary()
        self.fx.cold()
        self.assertEqual(self._summary(), after_new_window_ack)
        self.assertFalse(self._push(number, self.fx.init_frames)['first_enter'])

    def test_season_tip_sqlite_failure_leaves_ack_pending_and_retryable(self):
        number = 1
        _, _, _, child, _ = scope.get_stage_identity(number, STAGES[number])
        request = {'activity_id': child}
        self.assertTrue(self._push(number, self.fx.init_frames)['first_enter'])
        baseline = self._summary()
        conn = self.runtime.store._conn
        conn.execute("CREATE TEMP TRIGGER fail_core_challenge_tip_checkpoint BEFORE UPDATE ON current_fields "
                     "BEGIN SELECT RAISE(ABORT, 'injected season-tip commit failure'); END")
        try:
            with self.assertRaisesRegex(InitializationError, 'sqlite-save-constraint-conflict'):
                self.fx.call(SEASON_TIPS[number], request)
        finally:
            conn.execute('DROP TRIGGER fail_core_challenge_tip_checkpoint')
        self.assertEqual(self._summary(), baseline)

        self.fx.cold()
        self.assertEqual(self._summary(), baseline)
        self.assertTrue(self._push(number, self.fx.init_frames)['first_enter'])
        response, frames, _ = self.fx.call(SEASON_TIPS[number], request)
        self.assertEqual(response, {'result': 0})
        self.assertFalse(self._push(number, frames)['first_enter'])
        committed = self._summary()
        self.fx.cold()
        self.assertEqual(self._summary(), committed)
        self.assertFalse(self._push(number, self.fx.init_frames)['first_enter'])


class CoreChallengeFiveTeamTests(TestCase):
    def test_all_five_slots_required_and_prior_window_awards_do_not_carry(self):
        _, stage, _, child, parent = scope.get_stage_identity(4, 3093121)
        task = _task_for_stage(4, child, stage)
        provider = provider_for_stage(4, stage)
        save_id = 'd5bb7620-2270-4e8f-b153-c7d0dd715801'
        award = {'mode': 4, 'activity_id': parent, 'assignment_id': [task]}
        state = {}
        for team in range(5):
            with self.assertRaisesRegex(ValueError, 'stage-not-settled'):
                challenge.apply(state, 'claim', award, save_id=save_id, activity_provider=provider, now=200)
            body = {'mode': 4, 'activity_id': child, 'stage_id': stage, 'battle_id': team + 1,
                    'team_index': team, 'outcome': 'clear', 'elapsed_ms': 2000, 'hero_ids': [1001 + team]}
            state, effect = challenge.apply(state, 'result', body, save_id=save_id,
                                            activity_provider=provider, now=200)
            self.assertEqual(effect['items'], [])
        state, effect = challenge.apply(state, 'claim', award, save_id=save_id, activity_provider=provider, now=200)
        self.assertEqual(effect['awards'][0]['receipt_identity'][-2:], [100, task])
        with self.assertRaisesRegex(ValueError, 'already-claimed'):
            challenge.apply(state, 'claim', award, save_id=save_id, activity_provider=provider, now=200)
        for row in provider['activity_list']:
            row.update(start_time=500, stop_time=900)
        with self.assertRaisesRegex(ValueError, 'stage-not-settled'):
            challenge.apply(state, 'claim', award, save_id=save_id, activity_provider=provider, now=600)

    def test_all_native_nonranking_conditions_and_badge_ids_are_reachable(self):
        save_id = 'd5bb7620-2270-4e8f-b153-c7d0dd715801'
        task_ids, badge_ids = set(), set()
        groups = {(number, child, parent) for number, _, _, child, parent in scope.get_stage_identities()}
        for number, child, parent in sorted(groups):
            stages = [stage for _, stage, _, activity, _ in scope.get_stage_identities(number) if activity == child]
            configs = [catalog.get_challenge_stage(number, stage)['native_mode'] for stage in stages]
            main, = [row for row in configs if row['stage_type'] == 2]
            provider = provider_for_stage(number, main['stage_id'])
            window = challenge.active_window(number, child, provider, 200)
            battle_ids = count(1)

            def mutate(state, action, body):
                state, _ = challenge.apply(state, action, {'mode': number, 'activity_id': child, **body},
                                           save_id=save_id, activity_provider=provider, now=200)
                return state

            def win(state, stage, slot=0, affixes=()):
                return mutate(state, 'settle', {'stage_id': stage, 'team_index': slot, 'battle_id': next(battle_ids),
                              'outcome': 'clear', 'elapsed_ms': 1000, 'hero_ids': [1001 + slot],
                              'active_affixes': list(affixes)})

            state = {}
            for row in configs:
                if row['stage_type'] == 1:
                    state = win(state, row['stage_id'])
            if number in (1, 2):
                negatives = ([ident for ident, _ in main['stage_debuff']] if number == 1
                             else main['stage_affix_debuff'])
                rows = [conditions.get_condition(catalog.get_challenge_reward(task)['condition'])
                        for task in catalog.CHALLENGE_REWARD_IDS if catalog.get_challenge_reward(task)['activity_id'] == child]
                selections = [negatives] + [row['params'][0] for row in rows if row and row['type'] == 11306]
                for selected in selections:
                    buffs = ([{'buff_id': ident, 'level': 1, 'type': 2 if ident in negatives else 1}
                              for ident in selected] if number == 1 else selected)
                    state = mutate(state, 'select_affixes', {'buff_list': buffs})
                    state = win(state, main['stage_id'], affixes=selected)
            else:
                for slot in range(challenge.team_count(number, main['stage_id'])):
                    state = win(state, main['stage_id'], slot=slot)
            tasks = {row['task_id']: row for row in map(catalog.get_challenge_reward, catalog.CHALLENGE_REWARD_IDS)
                     if row['activity_id'] == child}
            ready = {row['assignment_id'] for row in challenge.render(state, window)['finish_assignment_list']}
            self.assertEqual(ready, {task for task, definition in tasks.items() if definition['condition']})
            for task, definition in tasks.items():
                if not definition['condition']:
                    with self.assertRaisesRegex(ValueError, 'task-condition-undefined'):
                        mutate(state, 'award', {'assignment_id': [task]})
            badges = challenge.render_badges(state, None)['illustrated']
            earned = {row['illustrated_id'] for row in badges}
            self.assertEqual(earned, {ident for ident in catalog.CHALLENGE_BADGE_IDS
                                     if catalog.get_challenge_badge(ident)['activity_id'] in (child, parent)})
            task_ids.update(ready)
            badge_ids.update(earned)
        self.assertEqual(len(task_ids), 88)
        self.assertEqual(len(badge_ids), 80)
