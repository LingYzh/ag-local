"""Independent weekly-period request maintenance through disposable SQLite."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h08_weekly_mode_rules as weekly
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class WeeklyPeriodMaintenanceSqlTests(TestCase):
    def test_materialized_task_checkpoint_needs_no_seed_read_for_selection(self):
        from v5_server.business.h07_task_rewards import project_task_state

        plan = self.fx.plan
        runtime = plan._sqlite_runtime
        settings = plan._settings_store.snapshot()
        now = self.fx.auth.NOW
        settings['role_transactions'].append(weekly.make_black_zone_select_transaction(2, now))
        project_task_state(None, settings, now, checkpoint=runtime.task_checkpoint,
                           checkpoint_only=True, load_values=lambda: self.fail('reloaded seed providers'))
        self.assertEqual(runtime.task_checkpoint._entry[3]['projector'].tasks,
                         runtime.task_state['projector'].tasks)

    def test_due_only_response_body_and_commit_failures_leave_no_state_or_receipt(self):
        self._open_dream_period()
        before = self._snapshot()
        runtime = self.fx.plan._sqlite_runtime
        original = deepcopy(self._weekly_projector().__dict__)
        store = self.fx.plan._settings_store
        codec = self.fx.plan._codec
        encode = codec.encode

        def reject_body(message, values):
            if message == 'p58_pb.sc_58003':
                raise CodecError('fixture response body failure')
            return encode(message, values)

        for phase in ('body', 'commit'):
            with self.subTest(phase=phase):
                self.fx.index += 1
                frame = ClientFrame(58002, self.fx.index, self.fx.game._highest_server_index,
                                    encode('p58_pb.cs_58002', {'nothing': 1}), 8)
                injection = (patch.object(codec, 'encode', side_effect=reject_body) if phase == 'body'
                             else patch.object(store.backend, 'commit', side_effect=StoreError('fixture-commit-failure')))
                with injection:
                    with self.assertRaises(InitializationError):
                        self.fx.handle(frame)
                self.assertEqual(self._snapshot(), before)
                self.assertEqual(self._weekly_projector().__dict__, original)
                self.assertIs(self.fx.plan._sqlite_runtime, runtime)

    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)

    def _weekly_projector(self):
        return self.fx.plan._sqlite_runtime.role_state['gear_projectors'][
            weekly.PROVIDER_COMMAND
        ]

    def _open_dream_period(self):
        now = self.fx.auth.NOW
        current = datetime.fromtimestamp(now, timezone(timedelta(hours=8)))
        days_until_monday = (0 - current.weekday()) % 7
        monday = (current + timedelta(days=days_until_monday)).replace(
            hour=6, minute=0, second=0, microsecond=0,
        )
        if int(monday.timestamp()) <= now:
            monday += timedelta(days=7)
        self.fx.auth.NOW = int(monday.timestamp())
        response, _frames, _request = self.fx.call(45202, {'select': 3})
        self.assertEqual(response['result'], 0)
        projector = self._weekly_projector()
        self.assertIn('dream', projector._period_state)
        previous = deepcopy(projector._period_state)
        next_period = weekly.period_bounds('dream', previous['dream'])[1]
        due_now = next_period + 30
        self.assertEqual(weekly.period_bounds('dream', due_now)[0], next_period)
        self.fx.auth.NOW = due_now
        return previous, next_period, due_now

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        backend = runtime.store
        settings = backend.snapshot()
        fields = {key: value for key, value in settings.items() if key not in {
            'format_version', 'binding', 'revision', 'role_transactions',
            'daily_sign_claims', 'seven_day_sign_claims', 'monthly_card_claims',
        }}
        _manifest, parts = runtime.parts.encode(runtime.role_state, runtime.task_state)
        receipts = tuple(backend._conn.execute(
            "SELECT receipt_key,input_sha256,source_seq,result_payload "
            "FROM claim_receipts WHERE family='weekly_period' ORDER BY receipt_key",
        ))
        return {
            'revision': backend.revision,
            'commit_id': backend.commit_id,
            'heads': {name: head.count for name, head in backend.heads.items()},
            'fields': canonical(fields),
            'parts': {name: sha256(payload).hexdigest() for name, payload in parts.items()},
            'weekly_receipts': receipts,
        }

    def _query(self):
        return self.fx.call(58002, {'nothing': 1})

    def test_due_period_commits_without_role_intent_and_is_idempotent_cold(self):
        previous, next_period, now = self._open_dream_period()
        backend = self.fx.plan._settings_store.backend
        runtime = self.fx.plan._sqlite_runtime
        before = self._snapshot()
        before_wallet = deepcopy(runtime.role_state['balances'])
        before_sources = deepcopy(runtime.role_state['sources'])
        before_task_parts = {
            name: payload for name, payload in before['parts'].items() if name.startswith('task.')
        }
        before_reward_rows = len(runtime.role_state['row_rewards'])
        settings_start = backend.heads['settings'].count
        observed = []
        store = self.fx.plan._settings_store
        commit = store.commit_request_maintenance

        def capture(token):
            observed.append((deepcopy(token['maintenance']), token.get('weekly_period_due')))
            return commit(token)

        with patch.object(store, 'commit_request_maintenance', side_effect=capture):
            response, frames, _request = self._query()
        self.assertEqual(response['result'], 0)
        self.assertEqual(observed, [([], True)])
        self.assertNotIn(45001, [frame.command for frame in frames])

        after = self._snapshot()
        self.assertEqual(after['revision'], before['revision'] + 1)
        self.assertNotEqual(after['commit_id'], before['commit_id'])
        self.assertEqual(after['heads']['role'], before['heads']['role'])
        self.assertEqual(after['heads']['login'], before['heads']['login'])
        self.assertEqual(runtime.role_state['balances'], before_wallet)
        self.assertEqual(runtime.role_state['sources'], before_sources)
        self.assertEqual(len(runtime.role_state['row_rewards']), before_reward_rows)
        after_task_parts = {
            name: payload for name, payload in after['parts'].items() if name.startswith('task.')
        }
        self.assertEqual(after_task_parts, before_task_parts)
        transitions = list(backend.read_history(
            backend.heads['settings'], settings_start, backend.heads['settings'].count - settings_start,
        ))
        self.assertGreaterEqual(len(transitions), 1)
        self.assertEqual(after['heads']['settings'] - settings_start, len(transitions))
        self.assertTrue(all(row['kind'].startswith('weekly_period') for row in transitions))
        self.assertNotIn('settings_update', [row['kind'] for row in transitions])
        by_family = {row['family']: row for row in transitions}
        self.assertIn('dream', by_family)
        self.assertEqual(by_family['dream']['period_id'], next_period)
        self.assertEqual(by_family['dream']['previous_period'], previous['dream'])
        for row in transitions:
            key = canonical(['weekly_period', row['family'], row['period_id']]).decode('ascii')
            receipt = backend.receipt(key)
            self.assertIsNotNone(receipt)
            self.assertEqual(receipt['result'], row)
        self.assertEqual(self._weekly_projector()._period_state['dream'], next_period)

        duplicate_before = self._snapshot()
        duplicate, _frames, _request = self._query()
        self.assertEqual(duplicate['result'], 0)
        self.assertEqual(self._snapshot(), duplicate_before)

        store.attach_runtime()
        cold_before = self._snapshot()
        self.assertEqual(cold_before, duplicate_before)
        cold_duplicate, _frames, _request = self._query()
        self.assertEqual(cold_duplicate['result'], 0)
        self.assertEqual(self._snapshot(), cold_before)

        rollback = next_period - 30
        self.assertEqual(weekly.period_bounds('dream', rollback)[0], previous['dream'])
        rollback_before = self._snapshot()
        with self.fx.plan._settings_store.request_transaction(rollback) as token:
            self.assertFalse(token['maintenance'])
            self.assertFalse(token['weekly_period_due'])
            token['preflight'] = True
            self.fx.plan._settings_store.commit_request_maintenance(token)
        self.assertEqual(self._snapshot(), rollback_before)

    def test_response_frame_preflight_failure_leaves_due_period_unwritten(self):
        previous, _next_period, _now = self._open_dream_period()
        before = self._snapshot()
        before_projector = deepcopy(self._weekly_projector().__dict__)
        base_projector = self._weekly_projector()
        base_provider = base_projector._provider
        base_provider_snapshot = deepcopy(base_provider)
        base_updates = base_projector._provider_updates
        base_updates_snapshot = deepcopy(base_updates)
        store = self.fx.plan._settings_store
        codec = self.fx.plan._codec
        self.fx.index += 1
        frame = ClientFrame(
            58002,
            self.fx.index,
            self.fx.game._highest_server_index,
            codec.encode('p58_pb.cs_58002', {'nothing': 1}),
            8,
        )
        encode = account.encode_server_frame

        def reject_response(outbound):
            if outbound.command == 58003:
                raise FramingError('fixture response-frame preflight failure')
            return encode(outbound)

        with patch.object(store, 'commit_request_maintenance', wraps=store.commit_request_maintenance) as commit:
            with patch.object(account, 'encode_server_frame', side_effect=reject_response):
                with self.assertRaises(InitializationError):
                    self.fx.handle(frame)
            commit.assert_not_called()
        self.assertEqual(self._weekly_projector()._period_state, previous)
        self.assertIs(base_projector._provider, base_provider)
        self.assertEqual(base_provider, base_provider_snapshot)
        self.assertIs(base_projector._provider_updates, base_updates)
        self.assertEqual(base_updates, base_updates_snapshot)
        after_projector = deepcopy(self._weekly_projector().__dict__)
        self.assertEqual(
            {key for key in before_projector if before_projector[key] != after_projector[key]},
            set(),
        )
        after = self._snapshot()
        self.assertEqual(
            {name for name in before['parts'] if before['parts'][name] != after['parts'][name]},
            set(),
        )
        self.assertEqual(after, before)


if __name__ == '__main__':
    import unittest
    unittest.main()
