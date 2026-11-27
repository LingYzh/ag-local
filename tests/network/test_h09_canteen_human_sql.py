"""Generated SQLite account; pantry earned through actual dispatch/claim RPCs."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h08_canteen_business as business
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h09_sqlite_store import StoreError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class CanteenHumanSqlTests(TestCase):
    def setUp(self):
        source = Path('qa/resume-20261110/policy10_sql_qa.py').read_text(encoding='utf-8').split('cases = []')[0]
        source = source.replace('OUT.mkdir()', 'pass').replace(
            'h09_state_parts.StateParts._check_aliases = debug_check', 'pass').replace('auth.NOW = NOW', 'pass')
        ns = {'__name__': 'canteen_human_sql_fixture'}
        exec(compile(source, 'canteen_human_sql_fixture', 'exec'), ns)
        # UTC 00:00 is local 08:00. The eight-hour dispatch and one-hour work
        # segment stay in one logical day, independent of the test runner time.
        ns['NOW'] = ns['NOW'] // 86400 * 86400
        temp = TemporaryDirectory(); self.addCleanup(temp.cleanup); ns['OUT'] = Path(temp.name)
        self.auth = ns['auth']; self.addCleanup(setattr, self.auth, 'NOW', self.auth.NOW)
        self.auth.NOW = ns['NOW']
        self.path, _, self.inputs, self.config = ns['prepare'](True)
        self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
        self.addCleanup(lambda: self.plan.close())
        self.open()

    def open(self):
        self.plan._clock = lambda: self.auth.NOW
        self.game, _ = self.auth.authenticate(self.plan, self.session)
        self.index = 0
        frames = self.handle(ClientFrame(10200, 0, 0, b'', 8))
        self.game.responses_sent(frames)

    def handle(self, frame):
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            return self.game.handle(frame)

    def call(self, command, request):
        self.index += 1
        body = self.plan._codec.encode(f'p58_pb.cs_{command}', request)
        frames = self.handle(ClientFrame(command, self.index, self.game._highest_server_index, body, 8))
        self.game.responses_sent(frames)
        response = next(frame for frame in frames if frame.command == command + 1)
        return self.plan._codec.decode(f'p58_pb.sc_{command+1}', response.body), frames

    def snapshot(self):
        settings = self.plan._settings_store.snapshot()
        _, _, balances, sources = self.plan._daily_sign_snapshot(
            self.auth.NOW, settings, include_role_transactions=False)
        overlays = {command: deepcopy(value) for command, value in
            self.plan._role_replay_values(settings, self.auth.NOW).items()
            if command in (58001, 58003, 58169)}
        own, balances, sources, _ = self.plan._role_projection(self.auth.NOW,
            settings, balances, sources, provider_overlays=overlays, provider_commands={58001, 58003, 58169})
        return own, balances, sources, overlays

    def projector(self):
        return self.plan._sqlite_runtime.role_state['gear_projectors'][business.REPLAY_KEY]

    def wire_snapshot(self):
        own, balances, sources, providers = self.snapshot()
        return own, balances, sources, {
            command: self.plan._codec.encode(f'p58_pb.sc_{command}', value)
            for command, value in providers.items()}

    def cold(self):
        self.game.close(); self.plan.close()
        with self.auth.forbid_scan()[0], self.auth.forbid_scan()[1]:
            self.plan, self.session = self.auth.make_plan(self.inputs, self.config, self.path / 'save.sqlite3')
            self.open()

    def test_claim_receipt_cold_dedupe_and_atomic_failures(self):
        self.prepare_canteen()
        self.auth.NOW += 3600
        self.assertEqual(self.call(58002, {'nothing': 1})[0]['result'], 0)
        from v5_server.business import h07_account_snapshot as account
        original_body, original_frame = self.plan._codec.encode, account.encode_server_frame
        def fail_body(message, payload):
            if message == 'p17_pb.sc_17023':
                raise CodecError('injected-human-inventory-body')
            return original_body(message, payload)
        def fail_frame(frame):
            if frame.command == 58107:
                raise FramingError('injected-human-claim-frame')
            return original_frame(frame)
        for failure in (patch.object(self.plan._codec, 'encode', side_effect=fail_body),
                        patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                        patch.object(self.plan._settings_store.backend, 'commit', side_effect=StoreError('injected-human-sql'))):
            before, state = self.auth.summary(self.plan), deepcopy(self.projector().__dict__)
            with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                self.call(58106, {'architecture_id': 4})
            self.assertEqual(self.auth.summary(self.plan), before)
            self.assertEqual(self.projector().__dict__, state)
            self.game.close(); self.open()
        before = self.snapshot()
        response, frames = self.call(58106, {'architecture_id': 4})
        self.assertEqual(response['result'], 0)
        self.assertGreater(response['earnings'], 0)
        self.assertTrue({58027, 17023, 58107} <= {frame.command for frame in frames})
        after = self.snapshot()
        self.assertEqual(after[1][39], before[1].get(39, 0) + response['earnings'])
        self.assertEqual(after[2][39], 15009)
        self.assertEqual(self.projector()._human_state['claim_sequence'], 1)
        self.assertEqual(self.projector()._business['earnings'], 0)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='canteen_human_claim'").fetchone()[0], 1)
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(58106, {'architecture_id': 4})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        state, wire = deepcopy(self.projector().__dict__), self.wire_snapshot()
        self.cold()
        self.assertEqual(self.projector().__dict__, state)
        self.assertEqual(self.wire_snapshot(), wire)
        before = self.auth.summary(self.plan)
        self.assertEqual(self.call(58106, {'architecture_id': 4})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), before)
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)

    def test_cross_day_work_then_display_form_meal_is_not_double_charged(self):
        self.prepare_canteen()
        self.auth.NOW += 86400
        # The query settles the same due day boundary as login, before eating.
        self.assertEqual(self.call(58002, {'nothing': 1})[0]['result'], 0)
        before = self.snapshot()
        old_fatigue = next(row['fatigue'] for row in before[3][58001]['backhome_hero']
                           if row['archives_id'] == 1084)
        self.assertLessEqual(old_fatigue, 120)
        reply, _ = self.call(58138, {'type': 2, 'hero_id': 1284})
        self.assertEqual(reply['result'], 0)
        after = self.snapshot()
        row = next(row for row in after[3][58001]['backhome_hero'] if row['archives_id'] == 1084)
        self.assertEqual(row['fatigue'], old_fatigue + 20)
        self.assertEqual(row['feed_times'], 1)
        self.assertEqual(after[0], before[0])
        self.assertEqual(after[1:3], before[1:3])
        summary = self.auth.summary(self.plan)
        self.assertEqual(self.call(58138, {'type': 2, 'hero_id': 1284})[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), summary)
        state = deepcopy(self.projector().__dict__)
        home = {command: self.plan._codec.encode(f'p58_pb.sc_{command}', after[3][command])
                for command in (58001, 58003)}
        self.cold()
        self.assertEqual(self.projector().__dict__, state)
        cold = self.snapshot()
        self.assertEqual(cold[0:3], after[0:3])
        self.assertEqual({command: self.plan._codec.encode(f'p58_pb.sc_{command}', cold[3][command])
                          for command in (58001, 58003)}, home)

    def prepare_canteen(self):
        # No seeded pantry, invented victory, GM funding or direct DTO injection.
        self.assertFalse(self.snapshot()[3][58001]['ingredients'])
        self.assertEqual(self.call(58130, {'architecture_id': 5, 'pos_id': 1})[0]['result'], 0)
        self.assertEqual(self.call(58102, {'architecture_id': 4, 'pos': 1,
            'hero_list': [1039], 'duration': 480})[0]['result'], 0)
        self.auth.NOW += 480 * 60
        self.assertEqual(self.call(58018, {'architecture_id': 4, 'pos': [1]})[0]['result'], 0)
        self.assertGreater(self.snapshot()[1][51013], 0)
        self.assertEqual(self.call(58132, {'architecture_id': 5, 'hero_id': [1084]})[0]['result'], 0)
        self.assertEqual(self.snapshot()[3][58001]['dorm'][0]['archives_id'], [1084])
        own = deepcopy(self.snapshot()[0])
        reply, frames = self.call(58104, {'architecture_id': 4, 'type': 1, 'hero_id': 1284})
        self.assertEqual(reply['result'], 0)
        self.assertIn(58027, [frame.command for frame in frames])
        current = self.snapshot()
        self.assertEqual(current[0], own)
        self.assertEqual(current[3][58001]['dorm'][0]['archives_id'], [])
        self.assertEqual(current[3][58003]['dorms'][0]['archives_id'], [])
        self.assertIsNotNone(self.projector()._human_state)
        self.assertEqual(self.call(58114, {'architecture_id': 4, 'food_id': 101, 'sell_num': 20})[0]['result'], 0)

    def test_natural_adoption_stock_consumption_cold_and_withdrawal(self):
        self.prepare_canteen()
        self.auth.NOW += 3600
        self.assertEqual(self.call(58002, {'nothing': 1})[0]['result'], 0)
        before = self.snapshot()
        state = deepcopy(self.projector().__dict__)
        wire = self.wire_snapshot()
        self.assertLess(next(row['fatigue'] for row in before[3][58001]['backhome_hero']
                             if row['archives_id'] == 1084), 140)
        self.assertEqual(self.projector().__dict__, state)
        self.cold()
        self.assertEqual(self.wire_snapshot(), wire)
        self.assertEqual(self.projector().__dict__, state)

        reply, frames = self.call(58104, {'architecture_id': 4, 'type': 1, 'hero_id': 0})
        self.assertEqual(reply['result'], 0)
        self.assertTrue({58027, 17023} <= {frame.command for frame in frames})
        after = self.snapshot()
        self.assertEqual(after[3][58001]['dorm'][0]['archives_id'], [1084])
        self.assertEqual(after[3][58003]['dorms'][0]['archives_id'], [1084])
        wire, state = self.wire_snapshot(), deepcopy(self.projector().__dict__)
        self.cold()
        self.assertEqual(self.wire_snapshot(), wire)
        self.assertEqual(self.projector().__dict__, state)

    def _manual_row(self, food_id=101, quality=3):
        return {'food_id': food_id, 'quality': quality, 'guest_uid': 0,
                'guest_id': 0, 'special_event': 0, 'evaluate': 0}

    def _enter_manual_pending(self):
        self.prepare_canteen()
        reply, frames = self.call(58108, {'architecture_id': 4, 'cmd': 1})
        self.assertEqual(reply, {'result': 0})
        self.assertIn(58109, [frame.command for frame in frames])
        self.assertEqual(self.projector()._human_state['manual'], {'mode': 'manual'})
        entry = self.snapshot()
        self.assertEqual(self.call(58108, {'architecture_id': 4, 'cmd': 1})[0], {'result': 0})
        self.assertEqual(self.projector()._human_state['manual'], {'mode': 'manual'})
        self.auth.NOW += 3600
        self.assertEqual(self.call(58002, {'nothing': 1})[0]['result'], 0)
        frozen = self.snapshot()
        self.assertEqual(frozen[1:3], entry[1:3])
        self.assertEqual(frozen[3][58001]['canteens'][0]['signature_dish'],
                         entry[3][58001]['canteens'][0]['signature_dish'])
        self.assertEqual(frozen[3][58003]['food'], entry[3][58003]['food'])
        self.assertEqual(frozen[3][58003]['canteens'][0]['business']['earnings'],
                         entry[3][58003]['canteens'][0]['business']['earnings'])
        frozen_state, frozen_wire = deepcopy(self.projector().__dict__), self.wire_snapshot()
        self.cold()
        self.assertEqual(self.projector().__dict__, frozen_state)
        self.assertEqual(self.wire_snapshot(), frozen_wire)
        self.assertEqual(self.projector()._human_state['manual'], {'mode': 'manual'})
        reply, frames = self.call(58108, {'architecture_id': 4, 'cmd': 0})
        self.assertEqual(reply, {'result': 0})
        self.assertIn(58109, [frame.command for frame in frames])
        self.assertEqual(self.projector()._human_state['manual'], {'mode': 'pending'})
        self.assertEqual(self.call(58108, {'architecture_id': 4, 'cmd': 0})[0], {'result': 0})
        self.assertEqual(self.projector()._human_state['manual'], {'mode': 'pending'})
        self.auth.NOW += 3600
        self.assertEqual(self.call(58002, {'nothing': 1})[0]['result'], 0)
        pending = self.snapshot()
        self.assertEqual(pending[1:3], frozen[1:3])
        self.assertEqual(pending[3][58001]['canteens'][0]['signature_dish'],
                         frozen[3][58001]['canteens'][0]['signature_dish'])
        pending_state, pending_wire = deepcopy(self.projector().__dict__), self.wire_snapshot()
        self.cold()
        self.assertEqual(self.projector().__dict__, pending_state)
        self.assertEqual(self.wire_snapshot(), pending_wire)
        return self.snapshot()

    def test_manual_enter_exit_pending_cold_settle_and_duplicate(self):
        self._enter_manual_pending()
        before = self.snapshot()
        before_state = deepcopy(self.projector().__dict__)
        recipe = business.RULES_DOCUMENT['recipes'][101]
        jobs = {row['type']: row['hero_id'] for row in self.projector()._careers}
        from v5_server.business import h09_backhome_skills as skills
        coeff = skills.canteen_coefficients(jobs, before[3][58001]['canteen_furnitures'], recipe,
            levels=business._human_job_levels(before[0], jobs))
        qualities = [1, 2, 4]
        income = recipe['sell'] * sum({1: 50, 2: 70, 4: 120}[q] for q in qualities) * (
            100 + coeff['price_percent']) // 10000
        unit_income = recipe['sell'] * (100 + coeff['price_percent']) // 100
        request = {'architecture_id': 4, 'oper_list': [
            self._manual_row(quality=quality) for quality in qualities]}
        response, frames = self.call(58120, request)
        self.assertEqual(response, {'result': 0})
        self.assertTrue({17023, 58027, 58121} <= {frame.command for frame in frames})
        after = self.snapshot()
        after_state = self.projector().__dict__
        self.assertEqual(after[1][51013], before[1][51013] - 12)
        self.assertEqual(after[1][51022], before[1][51022] - 3)
        self.assertEqual(after[1][39], before[1].get(39, 0) + income)
        self.assertEqual(after[2][39], 15009)
        self.assertEqual(after[3][58001]['canteens'][0]['signature_dish'][0]['sold_num'],
                         before[3][58001]['canteens'][0]['signature_dish'][0]['sold_num'] + 3)
        self.assertEqual(after[3][58001]['canteens'][0]['signature_dish'][0]['sell_earnings'],
                         before[3][58001]['canteens'][0]['signature_dish'][0]['sell_earnings'] + unit_income * 3)
        food_before = next(row for row in before[3][58003]['food'] if row['id'] == 101)
        food_after = next(row for row in after[3][58003]['food'] if row['id'] == 101)
        self.assertEqual(food_after['proficiency'], min(100, food_before['proficiency'] + 1))
        hot_before = before[3][58003]['canteens'][0]['attractive']['dynamic']
        hot_after = after[3][58003]['canteens'][0]['attractive']['dynamic']
        self.assertEqual(hot_after, hot_before + 10)
        self.assertEqual(after_state['_human_state']['manual'], {'mode': 'auto'})
        self.assertEqual(after_state['_human_state']['claim_sequence'],
                         before_state['_human_state']['claim_sequence'] + 1)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='canteen_manual_settlement'").fetchone()[0], 1)
        committed = self.auth.summary(self.plan)
        self.assertEqual(self.call(58120, request)[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), committed)
        state, wire = deepcopy(self.projector().__dict__), self.wire_snapshot()
        self.cold()
        self.assertEqual(self.projector().__dict__, state)
        self.assertEqual(self.wire_snapshot(), wire)
        self.assertEqual(self.call(58120, request)[0]['result'], 2)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='canteen_manual_settlement'").fetchone()[0], 1)

    def test_manual_empty_exit_returns_auto_without_award(self):
        self._enter_manual_pending()
        before = self.snapshot()
        sequence = self.projector()._human_state['claim_sequence']
        request = {'architecture_id': 4, 'oper_list': []}
        self.assertEqual(self.call(58120, request)[0], {'result': 0})
        after = self.snapshot()
        self.assertEqual(after[1:3], before[1:3])
        self.assertEqual(after[3][58001]['canteens'][0]['signature_dish'],
                         before[3][58001]['canteens'][0]['signature_dish'])
        self.assertEqual(self.projector()._human_state['manual'], {'mode': 'auto'})
        self.assertEqual(self.projector()._human_state['claim_sequence'], sequence + 1)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='canteen_manual_settlement'").fetchone()[0], 0)
        summary = self.auth.summary(self.plan)
        self.assertEqual(self.call(58120, request)[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), summary)
        saved = deepcopy(self.projector().__dict__)
        self.cold()
        self.assertEqual(self.projector().__dict__, saved)

    def test_manual_settlement_atomic_failures_and_retry(self):
        from v5_server.business import h07_account_snapshot as account
        self._enter_manual_pending()
        request = {'architecture_id': 4, 'oper_list': [self._manual_row()]}
        original_body, original_frame = self.plan._codec.encode, account.encode_server_frame

        def fail_body(message, payload):
            if message == 'p17_pb.sc_17023':
                raise CodecError('injected-manual-inventory-body')
            return original_body(message, payload)

        def fail_frame(frame):
            if frame.command == 58121:
                raise FramingError('injected-manual-settlement-frame')
            return original_frame(frame)

        for failure in (
                patch.object(self.plan._codec, 'encode', side_effect=fail_body),
                patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                patch.object(self.plan._settings_store.backend, 'commit',
                             side_effect=StoreError('injected-manual-sql'))):
            summary = self.auth.summary(self.plan)
            state = deepcopy(self.projector().__dict__)
            wire = self.wire_snapshot()
            with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                self.call(58120, request)
            self.assertEqual(self.auth.summary(self.plan), summary)
            self.assertEqual(self.projector().__dict__, state)
            self.assertEqual(self.wire_snapshot(), wire)
            self.game.close()
            self.open()
        self.assertEqual(self.call(58120, request)[0], {'result': 0})
        self.assertEqual(self.projector()._human_state['manual'], {'mode': 'auto'})
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='canteen_manual_settlement'").fetchone()[0], 1)

    def test_v2_dispatch_cancel_claim_atomicity_and_cold_receipt(self):
        from v5_server.business import h07_account_snapshot as account
        from v5_server.business import h08_canteen_claim as dispatch
        from v5_server.business.h09_confirmed_effects import verify_reconstruction

        def current():
            return self.plan._sqlite_runtime.role_state['gear_projectors'][dispatch.REPLAY_KEY]

        def assert_failures(command, request, inventory_command=None):
            encode_body = self.plan._codec.encode
            encode_frame = account.encode_server_frame

            def fail_body(message, payload):
                command_id = 58027 if inventory_command is None else inventory_command
                if message == f'p{command_id // 1000}_pb.sc_{command_id}':
                    raise CodecError('injected-dispatch-body')
                return encode_body(message, payload)

            def fail_frame(frame):
                if frame.command == command + 1:
                    raise FramingError('injected-dispatch-ack-frame')
                return encode_frame(frame)

            for failure in (
                    patch.object(self.plan._codec, 'encode', side_effect=fail_body),
                    patch.object(account, 'encode_server_frame', side_effect=fail_frame),
                    patch.object(self.plan._settings_store.backend, 'commit',
                                 side_effect=StoreError('injected-dispatch-sql'))):
                summary = self.auth.summary(self.plan)
                state = deepcopy(current().__dict__)
                wire = self.wire_snapshot()
                with failure, self.assertRaises((InitializationError, CodecError, FramingError, StoreError)):
                    self.call(command, request)
                self.assertEqual(self.auth.summary(self.plan), summary)
                self.assertEqual(current().__dict__, state)
                self.assertEqual(self.wire_snapshot(), wire)
                self.game.close()
                self.open()

        request = {'architecture_id': 4, 'pos': 1,
                   'hero_list': [1039], 'duration': 480}
        assert_failures(58102, request)
        before = self.snapshot()
        self.assertEqual(self.call(58102, request)[0]['result'], 0)
        reserve = deepcopy(current()._reserves[(4, 1)])
        self.assertEqual(reserve['version'], 2)
        self.assertEqual(reserve['skill_snapshot']['total_fatigue_cost'], 120)
        # Wire archive1039 resolves to the actual selected form1139.
        self.assertEqual(reserve['amounts'], {1139: 120})
        dispatched = deepcopy(current().__dict__)
        self.cold()
        self.assertEqual(current().__dict__, dispatched)
        cancel = {'architecture_id': 4, 'pos': 1}
        assert_failures(58102, cancel)
        self.assertEqual(self.call(58102, cancel)[0]['result'], 0)
        self.assertEqual(current()._reserves, {})
        cancelled = self.snapshot()
        self.assertEqual(cancelled[:3], before[:3])
        self.assertEqual(cancelled[3][58001]['backhome_hero'],
                         before[3][58001]['backhome_hero'])
        # Unassigned generated rows may carry a display duration; cancellation
        # canonically clears that assignment duration rather than restoring it.
        task = cancelled[3][58001]['canteens'][0]['entrust'][0]
        self.assertEqual((task['hero_list'], task['start_time'], task['duration']), ([], 0, 0))

        self.assertEqual(self.call(58102, request)[0]['result'], 0)
        self.auth.NOW += 480 * 60
        # Adopt all due clock boundaries before isolating claim fault effects.
        self.assertEqual(self.call(58002, {'nothing': 1})[0]['result'], 0)
        claim = {'architecture_id': 4, 'pos': [1]}
        assert_failures(58018, claim, inventory_command=17023)
        before_count = self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='canteen_task_claim'"
        ).fetchone()[0]
        self.assertEqual(self.call(58018, claim)[0]['result'], 0)
        self.assertEqual(self.plan._settings_store.backend._conn.execute(
            "SELECT count(*) FROM claim_receipts WHERE family='canteen_task_claim'"
        ).fetchone()[0], before_count + 1)
        state, wire = deepcopy(current().__dict__), self.wire_snapshot()
        summary = self.auth.summary(self.plan)
        self.assertEqual(self.call(58018, claim)[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), summary)
        self.cold()
        self.assertEqual(current().__dict__, state)
        self.assertEqual(self.wire_snapshot(), wire)
        summary = self.auth.summary(self.plan)
        self.assertEqual(self.call(58018, claim)[0]['result'], 2)
        self.assertEqual(self.auth.summary(self.plan), summary)
        self.assertGreater(verify_reconstruction(self.plan._settings_store.backend)['commits'], 0)

