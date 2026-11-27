"""Configured RogueTeam start/settle through disposable SQL and real RPCs.

The fixture is a generated policy10 account. It exercises the actual
authentication, protobuf Codec, outer-frame preflight, role transaction CAS,
typed receipt extraction, and cold SQLite reconstruction. It is not a native
client or formal-save acceptance test.
"""
from copy import deepcopy
from hashlib import sha256
import importlib
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h07_account_snapshot as account
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h08_achievement
from v5_server.business import h09_rogueteam_adapter as adapter
from v5_server.business import h09_rogueteam_projector as mode
from v5_server.business import h09_rogueteam_random as rogue_random
from v5_server.business import h09_rogueteam_run_state as run_state
from v5_server.business import h09_rogueteam_task_data as task_data
from v5_server.business import h09_rogueteam_trial_rules as trials
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import (
    SQLiteStateStore,
    StoreError,
    canonical,
)
from v5_server.network.codec import CodecError
from v5_server.network.framing import (
    ClientFrame,
    FramingError,
    decode_server_frame,
    encode_server_frame,
)


def _borrow_policy10_fixture(test_case):
    """Reuse the established real-SQL fixture without inheriting its tests."""
    fixture_module = importlib.import_module(
        'tests.network.test_h09_rogueteam_outside_sql',
    )
    fixture = fixture_module.RogueTeamOutsideSqlTests(
        'test_init_projects_native_activity_tree_and_same_day_login_is_idempotent',
    )
    fixture.setUp()
    test_case.addCleanup(fixture.doCleanups)
    return fixture


class RogueTeamRunSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)

    @staticmethod
    def _projector(fixture):
        return fixture.plan._sqlite_runtime.role_state.get(
            'gear_projectors', {},
        ).get(mode.REPLAY_KEY)

    @classmethod
    def _task_rows(cls, owner):
        if owner is None:
            return None
        return {
            ident: deepcopy(owner.tasks[ident])
            for ident in task_data.TASK_IDS
            if ident in owner.tasks
        }

    @classmethod
    def _achievement_rows(cls, fixture):
        projector = fixture.plan._sqlite_runtime.role_state.get(
            'gear_projectors', {},
        ).get(h08_achievement.PROVIDER_COMMAND)
        if projector is None:
            return None
        return deepcopy(role_transactions._rogue_achievement_rows(projector._provider))

    @classmethod
    def _run_receipt_rows(cls, fixture):
        return fixture.plan._settings_store.backend._conn.execute(
            "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
            "FROM claim_receipts WHERE family='rogueteam_run' ORDER BY receipt_key",
        ).fetchall()

    def _snapshot(self):
        fixture = self.fx
        runtime = fixture.plan._sqlite_runtime
        projector = self._projector(fixture)
        role_owner = runtime.role_state.get('task_projector')
        published_owner = runtime.task_state.get('projector')
        return {
            'summary': fixture.auth.summary(fixture.plan),
            'mode': None if projector is None else deepcopy(projector.private_state_dto()),
            'wallet': deepcopy(fixture._wallet_balances()),
            'role_tasks': self._task_rows(role_owner),
            'published_tasks': self._task_rows(published_owner),
            'achievements': self._achievement_rows(fixture),
            'run_receipts': self._run_receipt_rows(fixture),
        }

    def _task_owner_rows(self):
        runtime = self.fx.plan._sqlite_runtime
        return (
            self._task_rows(runtime.role_state.get('task_projector')),
            self._task_rows(runtime.task_state.get('projector')),
        )

    def _start_body(self, standard_id, hero_id, *, difficult=1, affixes=()):
        return {
            'template_id': 100001,
            'difficult': difficult,
            'hero_list': [{'hero_id': hero_id, 'temp_id': standard_id, 'hp_ratio': 10000}],
            'affix_pool_id_list': list(affixes),
        }

    def _call(self, command, body):
        return self.fx.call(command, body)

    def _receipt_for_run(self, run_id):
        save_id = self.fx.plan._sqlite_runtime.store.save_id
        key = canonical(run_state.receipt_key(save_id, run_id)).decode('ascii')
        return key, self.fx.plan._settings_store.backend.receipt(key)

    def _assert_active_snapshot_frames_encode(self):
        frames = self.fx.init_frames
        commands = [frame.command for frame in frames]
        for command in (88001, 88013, 88019, 88211):
            self.assertEqual(commands.count(command), 1)
            frame = next(row for row in frames if row.command == command)
            decoded = self.fx.plan._codec.decode(f'p88_pb.sc_{command}', frame.body)
            self.assertIsInstance(decoded, dict)
            encoded = encode_server_frame(frame)
            self.assertEqual(decode_server_frame(encoded), frame)

    def test_sql_actual_drain_gate_readonly_resync_and_score_selection(self):
        standard, hero = next(iter(sorted(trials.TRIAL_STANDARD_TO_HERO.items())))
        response, _frames, _ = self._call(88100, self._start_body(standard, hero))
        self.assertEqual(response['result'], 0)
        game = self.fx.game
        self.assertIsNotNone(getattr(game, '_rogueteam_presented', None))
        before = self._snapshot()
        del game._rogueteam_presented
        refused, frames, _ = self._call(88306, {})
        self.assertEqual(refused['result'], 2)
        self.assertEqual([row.command for row in frames], [88307])
        self.assertFalse(hasattr(game, '_rogueteam_presented'))
        self.assertEqual(self._snapshot(), before)

        old_ack = game._highest_server_index
        observed, frames, _ = self._call(88030, {'type': 0})
        self.assertEqual(observed['result'], 0)
        self.assertEqual(frames[0].command, 88211)
        self.assertEqual(frames[-1].command, 88031)
        self.assertEqual(self._snapshot(), before)
        self.assertGreater(game._rogueteam_presented[1], old_ack)

        # This ACK is transport-valid (the query used it), but predates the
        # actual current scene drain. A failed action cannot replace that lease.
        binding = game._rogueteam_presented
        self.fx.index += 1
        request = ClientFrame(88306, self.fx.index, old_ack,
            self.fx.plan._codec.encode('p88_pb.cs_88306', {}), 8)
        frames = self.fx.handle(request)
        game.responses_sent(frames)
        rejected = next(row for row in frames if row.command == 88307)
        self.assertEqual(self.fx.plan._codec.decode('p88_pb.sc_88307', rejected.body)['result'], 2)
        self.assertEqual(game._rogueteam_presented, binding)
        self.assertEqual(self._snapshot(), before)

        selected, frames, _ = self._call(88316, {'main_id': 100001, 'id': 37})
        self.assertEqual(selected['result'], 0)
        self.assertEqual([row.command for row in frames], [88317])
        state = self._projector(self.fx)._state
        self.assertEqual(state['outside']['last_id'], 37)
        self.assertEqual(state['metadata'], before['mode']['metadata'])
        selected_snapshot = self._snapshot()
        repeated, _frames, _ = self._call(88316, {'main_id': 100001, 'id': 37})
        self.assertEqual(repeated['result'], 0)
        self.assertEqual(self._snapshot(), selected_snapshot)
        self.fx.cold()
        self.assertEqual(self._projector(self.fx)._state, state)
        self.assertIsNotNone(getattr(self.fx.game, '_rogueteam_presented', None))
        cold_before = self._snapshot()
        queried, _frames, _ = self._call(88030, {'type': 0xffffffff})
        self.assertEqual(queried['result'], 0)
        self.assertEqual(self._snapshot(), cold_before)

    def test_sql_zero_room_receipts_duplicate_settle_and_monotonic_trial_runs(self):
        trial_pairs = tuple(sorted(trials.TRIAL_STANDARD_TO_HERO.items()))
        self.assertEqual(len(trial_pairs), 4)
        before_own = deepcopy(self.fx.plan._role_replay_values(
            self.fx.plan._settings_store.snapshot(), self.fx.auth.NOW,
        )[14009])
        owned_ids = {
            row['hero_base_info']['id']
            for row in before_own['hero_info_list']
        }
        self.assertTrue(set(trials.TRIAL_STANDARD_TO_HERO.values()).isdisjoint(owned_ids))

        seen_run_ids = []
        first_report = None
        for round_index, (standard_id, hero_id) in enumerate(trial_pairs):
            with self.subTest(standard_id=standard_id):
                started, start_frames, _request = self._call(
                    88100, self._start_body(standard_id, hero_id),
                )
                self.assertEqual(started['result'], 0)
                self.assertIn(88001, [frame.command for frame in start_frames])
                self.assertIn(88013, [frame.command for frame in start_frames])
                self.assertIn(88019, [frame.command for frame in start_frames])
                projector = self._projector(self.fx)
                active = projector._state['metadata']['active']
                run_id = active['run_id']
                started_at = active['started_at']
                seen_run_ids.append(run_id)
                self.assertEqual(active['heroes'][0]['hero_id'], hero_id)
                self.assertEqual(active['heroes'][0]['temp_id'], standard_id)
                self.assertEqual(projector._state['metadata']['_next_run'], run_id + 1)
                self.assertEqual(self.fx.plan._role_replay_values(
                    self.fx.plan._settings_store.snapshot(), self.fx.auth.NOW,
                )[14009], before_own)
                self.assertEqual(self.fx._wallet_balances().get(70, 0), 0)
                self.assertEqual(self.fx._wallet_balances().get(71, 0), 0)

                settled, settle_frames, _request = self._call(88306, {})
                self.assertEqual(settled['result'], 0)
                self.assertEqual(settled['end_info_list'][-2:], [
                    {'key': 100, 'value': 0}, {'key': 101, 'value': 0},
                ])
                state = self._projector(self.fx)._state
                recent = state['recent_report']
                self.assertEqual(recent['run_id'], run_id)
                self.assertEqual(recent['items'], [])
                # sc_88307 exposes only its declared wire fields. The
                # permanent recent report and receipt retain collection facts
                # that the response schema does not carry.
                self.assertEqual(set(settled), {
                    'result', 'end_info_list', 'total_time',
                })
                wire_report = dict(settled)
                wire_report.setdefault('collection_list', [])
                wire_report.setdefault('unlock_collection', [])
                self.assertEqual(
                    wire_report,
                    recent['report'],
                    msg=(
                        f"recent_total_time={recent['report'].get('total_time')}; "
                        f"rpc_total_time={settled.get('total_time')}; "
                        f"last_time={state['last_time']}; now={self.fx.plan._now()}; "
                        f"started_at={started_at}"
                    ),
                )
                self.assertIsNone(state['metadata']['active'])
                self.assertEqual(state['metadata']['_next_run'], run_id + 1)
                self.assertEqual(self.fx.plan._role_replay_values(
                    self.fx.plan._settings_store.snapshot(), self.fx.auth.NOW,
                )[14009], before_own)
                self.assertEqual(self.fx._wallet_balances().get(70, 0), 0)
                self.assertEqual(self.fx._wallet_balances().get(71, 0), 0)

                key, receipt = self._receipt_for_run(run_id)
                self.assertIsNotNone(receipt)
                self.assertEqual(receipt['family'], 'rogueteam_run')
                self.assertEqual(receipt['result'], {
                    'items': [], 'report': recent['report'],
                })
                provenance = self.fx.plan._settings_store.backend.receipt_provenance(key)
                self.assertEqual(provenance['origin'], 'mutation')
                self.assertEqual(provenance['source'][0], 'role')
                self.assertEqual(len(self._run_receipt_rows(self.fx)), round_index + 1)

                if round_index == 0:
                    first_report = deepcopy(settled)
                    self.fx.cold()
                    self.assertEqual(self._projector(self.fx)._state['recent_report']['run_id'], 1)
                    self.assertEqual(self._projector(self.fx)._state['metadata']['_next_run'], 2)
                    cold_state = self._projector(self.fx)._state
                    receipt_key, cold_receipt = self._receipt_for_run(1)
                    cold_spec = run_state.receipt_spec(cold_state)
                    expected_input_sha = sha256(canonical({
                        'family': cold_spec['family'],
                        'key': cold_spec['key'],
                        'input': cold_spec['input'],
                        'result': cold_spec['result'],
                    })).hexdigest()
                    try:
                        adapter.preview(
                            self.fx.plan,
                            self.fx.plan._settings_store.snapshot(),
                            self.fx.plan._now(),
                            'settle',
                            {},
                        )
                    except ValueError as error:
                        self.fail(
                            f"adapter.preview duplicate settle: {error}; "
                            f"family_match={cold_receipt['family'] == cold_spec['family']}; "
                            f"input_sha_match={cold_receipt['input_sha256'] == expected_input_sha}; "
                            f"result_match={cold_receipt['result'] == cold_spec['result']}; "
                            f"receipt_key={receipt_key}"
                        )
                    indexed_context = adapter.context(self.fx.plan)
                    self.assertEqual(indexed_context['indexed_runs'], [1])
                    before_duplicate = self._snapshot()
                    duplicate, duplicate_frames, _request = self._call(88306, {})
                    self.assertEqual(duplicate, settled)
                    self.assertEqual([frame.command for frame in duplicate_frames], [88307])
                    self.assertEqual(self._snapshot(), before_duplicate)

        self.assertEqual(seen_run_ids, [1, 2, 3, 4])
        self.assertEqual(first_report['result'], 0)
        self.assertEqual(len(self._run_receipt_rows(self.fx)), 4)
        all_own = self.fx.plan._role_replay_values(
            self.fx.plan._settings_store.snapshot(), self.fx.auth.NOW,
        )[14009]
        all_owned_ids = {
            row['hero_base_info']['id'] for row in all_own['hero_info_list']
        }
        self.assertTrue(set(trials.TRIAL_STANDARD_TO_HERO.values()).isdisjoint(all_owned_ids))

    def test_cold_active_replay_uses_bounded_head_reads_and_no_write(self):
        standard_id, hero_id = sorted(trials.TRIAL_STANDARD_TO_HERO.items())[0]
        started, _frames, _request = self._call(
            88100, self._start_body(standard_id, hero_id),
        )
        self.assertEqual(started['result'], 0)
        hot = self._snapshot()
        role_rows, published_rows = self._task_owner_rows()
        self.assertEqual(len(task_data.TASK_IDS), 77)
        self.assertEqual(len(role_rows), 77)
        self.assertEqual(len(published_rows), 77)
        self.assertEqual(role_rows, published_rows)
        self.assertIsNotNone(hot['achievements'])

        history_reads = []
        original_read_history = SQLiteStateStore.read_history

        def record_history_read(store, head, offset, limit):
            history_reads.append((head.stream, offset, limit))
            return original_read_history(store, head, offset, limit)

        with patch.object(SQLiteStateStore, 'read_history', new=record_history_read):
            self.fx.cold()
        cold = self._snapshot()
        self.assertEqual(cold, hot)
        self.assertEqual(self._task_owner_rows(), (role_rows, published_rows))
        metrics = self.fx.plan._settings_store.backend.metrics
        self.assertLessEqual(metrics['history_rows_read'], 3, msg=repr(history_reads))
        self.assertLessEqual(len(history_reads), 3)
        self.assertLessEqual(sum(row[0] == 'login' for row in history_reads), 1)
        self.assertLessEqual(sum(row[0] == 'role' for row in history_reads), 2)
        for stream, offset, limit in history_reads:
            with self.subTest(stream=stream, offset=offset, limit=limit):
                self.assertIn(stream, ('login', 'role'))
                self.assertEqual(limit, 1)
                self.assertEqual(offset, self.fx.plan._settings_store.backend.heads[stream].count - 1)
        self.assertEqual(metrics['records_written'], 0)
        self._assert_active_snapshot_frames_encode()

    def test_rejections_and_body_frame_sql_failures_leave_zero_mutation(self):
        valid_standard, valid_hero = sorted(trials.TRIAL_STANDARD_TO_HERO.items())[0]
        valid = self._start_body(valid_standard, valid_hero)
        invalid_requests = (
            (self._start_body(3061999, 1999), 'unknown trial pair'),
            (self._start_body(0, valid_hero), 'unknown or unowned ordinary hero'),
            (self._start_body(valid_standard, valid_hero + 1), 'mismatched trial pair'),
            (self._start_body(valid_standard, valid_hero, difficult=4), 'locked difficulty'),
            (self._start_body(valid_standard, valid_hero, affixes=(999999,)), 'unknown affix'),
        )
        before = self._snapshot()
        for request, label in invalid_requests:
            with self.subTest(rejection=label):
                response, frames, _request = self._call(88100, request)
                self.assertEqual(response['result'], 2)
                self.assertEqual([frame.command for frame in frames], [88101])
                self.assertEqual(self._snapshot(), before)

        codec = self.fx.plan._codec
        original_encode = codec.encode

        def fail_mode_body(message, payload):
            if message == 'p88_pb.sc_88001':
                raise CodecError('injected-rogueteam-start-body')
            return original_encode(message, payload)

        original_frame = account.encode_server_frame

        def fail_mode_frame(frame):
            if frame.command == 88019:
                raise FramingError('injected-rogueteam-start-frame')
            return original_frame(frame)

        failures = (
            patch.object(codec, 'encode', side_effect=fail_mode_body),
            patch.object(account, 'encode_server_frame', side_effect=fail_mode_frame),
            patch.object(
                self.fx.plan._settings_store.backend,
                'commit',
                side_effect=StoreError('injected-rogueteam-start-sql'),
            ),
        )
        for failure in failures:
            before = self._snapshot()
            sequence = (
                self.fx.game._last_request_index,
                self.fx.game._last_ack,
                self.fx.game._highest_server_index,
                self.fx.game._next_server_index,
            )
            with failure, self.assertRaises((
                InitializationError, CodecError, FramingError, StoreError,
            )):
                self._call(88100, valid)
            self.assertEqual(self._snapshot(), before)
            self.assertEqual((
                self.fx.game._last_request_index,
                self.fx.game._last_ack,
                self.fx.game._highest_server_index,
                self.fx.game._next_server_index,
            ), sequence)
            self.fx.reconnect()

        intents = mode.intents
        original_prepare = intents.prepare_intent
        original_apply = intents.apply_intent
        prepared = []
        replayed = []

        class FixedRng:
            def __init__(self):
                self.draws = 0

            def randrange(self, limit):
                self.draws += 1
                return 0

        rngs = []

        def make_rng():
            rng = FixedRng()
            rngs.append(rng)
            return rng

        def capture_prepare(*args, **kwargs):
            result = original_prepare(*args, **kwargs)
            if args[1] == 'start':
                prepared.append(tuple(deepcopy(value) for value in result))
            return result

        def capture_apply(state, event, context):
            if event.get('action') == 'start':
                replayed.append(deepcopy(event))
            return original_apply(state, event, context)

        before = self._snapshot()
        with patch.object(rogue_random, 'SystemRandom', side_effect=make_rng), \
                patch.object(intents, 'prepare_intent', side_effect=capture_prepare), \
                patch.object(intents, 'apply_intent', side_effect=capture_apply):
            started, _frames, _request = self._call(88100, valid)

        self.assertEqual(started['result'], 0)
        self.assertEqual(len(prepared), 1)
        self.assertEqual(len(rngs), 1)
        event, candidate, effects = prepared[0]
        self.assertEqual(rngs[0].draws, len(event['random_tape']))
        self.assertGreater(len(replayed), 0)
        self.assertTrue(all(replay == event for replay in replayed))
        self.assertEqual(event['after_sha256'], intents._canonical_sha256(candidate))
        self.assertEqual(event['effects_sha256'], intents._canonical_sha256(effects))
        committed = self._projector(self.fx)._state
        self.assertEqual(committed, candidate)
        self.assertEqual(committed['metadata']['active']['run_id'], 1)
        self.assertEqual(committed['metadata']['_next_run'], 2)
        self.assertEqual(len(self._run_receipt_rows(self.fx)), 0)
        self.assertEqual(before['summary']['revision'] + 1,
                         self.fx.auth.summary(self.fx.plan)['revision'])

        active_before_duplicate = self._snapshot()
        duplicate, frames, _request = self._call(88100, valid)
        self.assertEqual(duplicate['result'], 2)
        self.assertEqual([frame.command for frame in frames], [88101])
        self.assertEqual(self._snapshot(), active_before_duplicate)


if __name__ == '__main__':
    import unittest

    unittest.main()
