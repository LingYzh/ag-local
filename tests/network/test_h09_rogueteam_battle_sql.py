"""RogueTeam type78 entry/report/claim through disposable SQLite and real RPCs.

The winner and loss reports below are synthetic protocol fixtures submitted
through BattleEndpoint._application; this is not native-game combat evidence.
"""
from copy import deepcopy
import inspect
from itertools import count
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business import h07_account_snapshot as account
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h08_achievement
from v5_server.business.h07_initialization import InitializationError
from v5_server.business import h09_rogueteam_projector as mode
from v5_server.business import h09_rogueteam_run_state as run_state
from v5_server.business import h09_rogueteam_task_data as task_data
from v5_server.business import h09_rogueteam_trial_rules as trials
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h07_gear_rpc import ReplayCheckpoint
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import StoreError, canonical
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, FramingError


class RogueTeamBattleSqlTests(TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)
        self._battle_ids = count(2**40)
        self._attach_battle_runtime()

    def _attach_battle_runtime(self):
        self.fx.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.fx.game,
            id_factory=lambda: next(self._battle_ids),
        )
        self.fx.plan._battle_udp_port = 32100
        self.endpoint = BattleEndpoint(self.fx.plan._battle_sessions)

    def _reconnect(self):
        self.fx.reconnect()
        self._attach_battle_runtime()

    def _cold(self):
        self.fx.cold()
        self._attach_battle_runtime()

    def _call(self, command, request, *, server_index=None):
        package = 54 if command in (54030, 54032) else command // 1000
        self.fx.index += 1
        body = self.fx.plan._codec.encode(
            f'p{package}_pb.cs_{command}', request,
        )
        acknowledged = (self.fx.game._highest_server_index
                        if server_index is None else server_index)
        frame = ClientFrame(
            command, self.fx.index, acknowledged, body, 8,
        )
        frames = self.fx.handle(frame)
        self.fx.game.responses_sent(frames)
        response_frame = next(
            row for row in frames if row.command == command + 1
        )
        response = self.fx.plan._codec.decode(
            f'p{package}_pb.sc_{command + 1}', response_frame.body,
        )
        return response, frames, frame

    def _projector(self):
        return self.fx.plan._sqlite_runtime.role_state[
            'gear_projectors'
        ][mode.REPLAY_KEY]

    @staticmethod
    def _task_rows(owner):
        if owner is None:
            return None
        return {
            ident: deepcopy(owner.tasks[ident])
            for ident in task_data.TASK_IDS if ident in owner.tasks
        }

    def _snapshot(self):
        runtime = self.fx.plan._sqlite_runtime
        projector = runtime.role_state.get('gear_projectors', {}).get(
            mode.REPLAY_KEY,
        )
        achievement = runtime.role_state.get('gear_projectors', {}).get(
            h08_achievement.PROVIDER_COMMAND,
        )
        return {
            'summary': self.fx.auth.summary(self.fx.plan),
            'mode': None if projector is None else deepcopy(projector.private_state_dto()),
            'wallet': deepcopy(self.fx._wallet_balances()),
            'role_tasks': self._task_rows(runtime.role_state.get('task_projector')),
            'published_tasks': self._task_rows(
                runtime.task_state.get('projector'),
            ),
            'achievements': None if achievement is None else deepcopy(
                role_transactions._rogue_achievement_rows(
                    achievement._provider,
                ),
            ),
            'run_receipts': runtime.store._conn.execute(
                "SELECT receipt_key,family,input_sha256,source_seq,origin,result_payload "
                "FROM claim_receipts WHERE family='rogueteam_run' ORDER BY receipt_key",
            ).fetchall(),
        }

    def _role_values(self):
        settings = self.fx.plan._settings_store.snapshot()
        now = self.fx.plan._now()
        values = self.fx.plan._role_replay_values(settings, now)
        _day, _days, balances, sources = self.fx.plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        own, _balances, _sources, _rewards = self.fx.plan._role_projection(
            now, settings, balances, sources, values=values,
        )
        values[14009] = own
        return values

    def _owned_hero_id(self):
        rows = self._role_values()[14009]['hero_info_list']
        owned = sorted(
            row['hero_base_info']['id'] for row in rows
            if row.get('unlock') == 1
        )
        owned = [ident for ident in owned
                 if ident not in trials.TRIAL_STANDARD_TO_HERO.values()]
        self.assertTrue(owned, 'the generated policy10 account must supply an owned hero')
        return owned[0]

    def _player_id(self):
        return self.fx.game._base._broker._config.user_id

    def _start(self, standard_id=3061049, hero_id=1049, *, owned_hero=None):
        roster = [
            {'hero_id': hero_id, 'temp_id': standard_id, 'hp_ratio': 10000},
        ]
        if owned_hero is not None:
            roster.append({
                'hero_id': owned_hero, 'temp_id': 0, 'hp_ratio': 10000,
            })
        response, frames, _request = self._call(88100, {
            'template_id': 100001,
            'difficult': 1,
            'hero_list': roster,
            'affix_pool_id_list': [],
        })
        self.assertEqual(response['result'], 0)
        self.assertIn(88001, [row.command for row in frames])
        return self._projector()._state['metadata']['active']

    def _select_first_battle(self):
        response, frames, _request = self._call(88004, {'node_id': 102})
        self.assertEqual(response['result'], 0)
        self.assertTrue({88003, 88001} & {row.command for row in frames})
        active = self._projector()._state['metadata']['active']
        self.assertEqual(active['node_id'], 102)
        return active

    def _common_info(self, active, *, foreign_trial=None):
        player_id = self._player_id()
        references = []
        for row in active['heroes']:
            if row['temp_id']:
                standard_id = row['temp_id']
                if foreign_trial is not None:
                    standard_id = foreign_trial
                references.append({
                    'hero_id': standard_id, 'hero_type': 2, 'owner_id': 0,
                })
            else:
                references.append({
                    'hero_id': row['hero_id'], 'hero_type': 1,
                    'owner_id': player_id,
                })
        return {
            'type': 78,
            'dest': active['node_id'],
            'activity_id': 0,
            'battle_times': 1,
            'index': 0,
            'battle_vs': 305,
            'cooperate_unique_skill_id': 0,
            'cooperate_unique_skill_level': 1,
            'hero_list': references,
            'mimir_info': [{'mimir_id': 0, 'hero_id': 0}],
        }

    def _enter(self, *, active=None, common=None):
        if active is None:
            active = self._projector()._state['metadata']['active']
        response, frames, request = self._call(54030, {
            'common_info': (self._common_info(active) if common is None else common),
            'is_restarted_battle': 0,
        })
        self.assertEqual(response['result'], 0)
        commands = [row.command for row in frames]
        self.assertTrue({54031, 54003, 54007} <= set(commands))
        battle_start = next(
            self.fx.plan._codec.decode('p54_pb.sc_54007', row.body)['battle_start']
            for row in frames if row.command == 54007
        )
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.battle_id, int(battle_start['battle_id']))
        self.assertEqual(int(battle_start['battle_server_port']), 32100)
        return session, frames, request

    @staticmethod
    def _varint(value):
        output = bytearray()
        while value >= 0x80:
            output.append((value & 0x7f) | 0x80)
            value >>= 7
        output.append(value)
        return bytes(output)

    @classmethod
    def _varint_field(cls, number, value):
        return cls._varint(number << 3) + cls._varint(value)

    @classmethod
    def _bytes_field(cls, number, value):
        return cls._varint((number << 3) | 2) + cls._varint(len(value)) + value

    @classmethod
    def _mode_report_body(cls, session, *, outcome=1, stats=((80, 1), (88, 1)),
                          characters=None, resurrect_times=0, battle_id=None,
                          player_id=None):
        if characters is None:
            characters = [(session.hero_ids[0], 100, 100)]
        ids = b''.join(cls._varint(ident) for ident, _value in stats)
        values = b''.join(cls._varint(value) for _ident, value in stats)
        nested = cls._varint_field(2, 120000)
        nested += cls._bytes_field(14, ids)
        nested += cls._bytes_field(15, values)
        nested += cls._varint_field(9, resurrect_times)
        for hero_id, hp, maximum in characters:
            character = (cls._varint_field(1, hero_id)
                         + cls._varint_field(2, hp)
                         + cls._varint_field(3, maximum))
            nested += cls._bytes_field(10, character)
        nested += cls._varint_field(11, 0)
        report_battle_id = session.battle_id if battle_id is None else battle_id
        report_player_id = session.player_id if player_id is None else player_id
        return (
            cls._varint_field(1, report_battle_id)
            + cls._varint_field(2, report_player_id)
            + cls._varint_field(3, outcome)
            + cls._bytes_field(4, nested)
        )

    def _udp_ready(self, session, *, key=None, peer=None):
        key = ('rogue-synthetic-peer', session.battle_id) if key is None else key
        peer = SimpleNamespace(ready=False) if peer is None else peer
        ready = (self._varint_field(1, session.player_id)
                 + self._varint_field(2, session.battle_id))
        responses = self.endpoint._application(
            key, peer, AppFrame(1, 130, ready, rpc_id=1),
        )
        self.assertTrue(any(row.opcode == 125 for row in responses))
        return key, peer

    def _udp_report(self, session, *, key, peer, outcome=1,
                    stats=((80, 1), (88, 1)), characters=None,
                    resurrect_times=0, body=None):
        raw = (self._mode_report_body(
            session, outcome=outcome, stats=stats, characters=characters,
            resurrect_times=resurrect_times,
        ) if body is None else body)
        return self.endpoint._application(
            key, peer, AppFrame(1, 132, raw, rpc_id=2),
        )

    def _receipt(self, run_id):
        save_id = self.fx.plan._sqlite_runtime.store.save_id
        key = canonical(run_state.receipt_key(save_id, run_id)).decode('ascii')
        return key, self.fx.plan._settings_store.backend.receipt(key)

    def _trial_only_start_and_selection(self):
        self.assertEqual(trials.TRIAL_STANDARD_TO_HERO, {
            3061049: 1049, 3061055: 1055,
            3061138: 1138, 3061061: 1061,
        })
        self._start()
        return self._select_first_battle()

    def test_mixed_trial_battle_report_reward_claim_partial_receipt_and_cold_dedupe(self):
        owned_hero = self._owned_hero_id()
        self.assertEqual(self.fx.plan._role_replay_values(
            self.fx.plan._settings_store.snapshot(), self.fx.plan._now(),
        )[13009]['equip_list'], [])
        revision_before_run = self.fx.auth.summary(self.fx.plan)['revision']
        started = self._start(owned_hero=owned_hero)
        run_id = started['run_id']
        self.assertEqual(
            [(row['hero_id'], row['temp_id']) for row in started['heroes']],
            [(1049, 3061049), (owned_hero, 0)],
        )
        active = self._select_first_battle()
        self.assertGreaterEqual(
            self.fx.auth.summary(self.fx.plan)['revision'] - revision_before_run,
            2,
            'start and node selection must persist before the growth RPC',
        )
        before_training = deepcopy(self._role_values()[14009])
        before_hero = deepcopy(next(
            row['hero_base_info'] for row in before_training['hero_info_list']
            if row['hero_base_info']['id'] == owned_hero
        ))
        exp_item_before = self.fx._wallet_balances().get(40102, 0)
        self.assertGreater(exp_item_before, 0)
        history_backend = self.fx.plan._settings_store.backend
        history_store_type = type(history_backend)
        original_read_history = history_store_type.read_history
        original_fingerprint = ReplayCheckpoint._fingerprint
        history_reads = []

        def guarded_read_history(store, head, offset, limit):
            history_reads.append((head.count, offset, limit))
            if limit != 1 or offset != head.count - 1:
                raise AssertionError(
                    'growth projected historical role transactions in a batch: '
                    f'head={head.count} offset={offset} limit={limit}',
                )
            return original_read_history(store, head, offset, limit)

        def guarded_fingerprint(value):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == 'restore' and isinstance(value, (list, HistoryView)):
                raise AssertionError(
                    'ReplayCheckpoint.restore fingerprinted a materialized history prefix',
                )
            return original_fingerprint(value)

        with (
            patch.object(history_store_type, 'read_history', new=guarded_read_history),
            patch.object(HistoryView, '__iter__', side_effect=AssertionError(
                'growth replay iterated committed HistoryView',
            )),
            patch.object(ReplayCheckpoint, '_fingerprint',
                         staticmethod(guarded_fingerprint)),
        ):
            trained, training_frames, _training_request = self._call(14014, {
                'id': owned_hero,
                'item_list': [{'id': 40102, 'num': 1}],
            })
            self.assertIn(14015, [row.command for row in training_frames])
            self.assertEqual(trained['result'], 0)
            trained_owned = deepcopy(self._role_values()[14009])
            self.assertEqual(
                self.fx._wallet_balances().get(40102, 0), exp_item_before - 1,
            )
        trained_hero = deepcopy(next(
            row['hero_base_info'] for row in trained_owned['hero_info_list']
            if row['hero_base_info']['id'] == owned_hero
        ))
        self.assertNotEqual(trained_hero, before_hero)
        self._cold()
        self.assertEqual(self._role_values()[14009], trained_owned)
        self.assertEqual(
            self.fx.plan._settings_store.backend.metrics['records_written'], 0,
        )
        active = self._projector()._state['metadata']['active']
        self.assertEqual(active['run_id'], run_id)
        before_owned = deepcopy(self._role_values()[14009])
        common = self._common_info(active)
        self.assertEqual(common['type'], 78)
        self.assertEqual(common['dest'], 102)
        self.assertEqual(common['activity_id'], 0)
        self.assertEqual(common['index'], 0)
        self.assertEqual(common['battle_vs'], 305)
        self.assertEqual(common['hero_list'], [
            {'hero_id': 3061049, 'hero_type': 2, 'owner_id': 0},
            {'hero_id': owned_hero, 'hero_type': 1,
             'owner_id': self._player_id()},
        ])
        self.assertEqual(common['mimir_info'], [{'mimir_id': 0, 'hero_id': 0}])

        session, _entry_frames, _entry_request = self._enter(active=active, common=common)
        player_response = self.fx.plan._codec.decode(
            'p54_pb.sc_54003', next(
                row.body for row in _entry_frames if row.command == 54003
            ),
        )
        player_heroes = player_response['player_info']['player_battle_info']['hero_list']
        owned_player_hero = next(
            row for row in player_heroes
            if row['hero_base_info']['id'] == owned_hero
        )
        self.assertEqual(
            owned_player_hero['hero_base_info']['level'], trained_hero['level'],
        )
        self.assertEqual(
            owned_player_hero['hero_base_info']['exp'], trained_hero['exp'],
        )
        self.assertEqual(owned_player_hero.get('equip_list', []), [])
        stored = self._projector()._state['metadata']['active']
        self.assertEqual(stored['battle_attempt']['bid'], session.battle_id)
        self.assertEqual(stored['battle_attempt']['attempt'], 1)
        self.assertEqual(stored['next_attempt'], 2)
        self.assertEqual(self._role_values()[14009], before_owned)

        key, peer = self._udp_ready(session)
        report_characters = [
            (3061049, 100, 100), (owned_hero, 100, 100),
        ]
        udp_responses = self._udp_report(
            session, key=key, peer=peer, outcome=1,
            stats=((80, 1), (88, 1)), characters=report_characters,
        )
        self.assertTrue(any(row.opcode == 134 for row in udp_responses))
        self.assertEqual(session.report.characters, tuple(report_characters))

        before_settle = self._snapshot()
        report_reply, report_frames, _report_request = self._call(
            54032, {'battle_id': session.battle_id},
        )
        self.assertEqual(report_reply['result'], 0)
        self.assertIn(54033, [row.command for row in report_frames])
        self.assertEqual(self.fx.auth.summary(self.fx.plan)['revision'],
                         before_settle['summary']['revision'] + 1)
        current = self._projector()._state
        active = current['metadata']['active']
        self.assertIsNone(active['battle_attempt'])
        self.assertIsNone(active['battle_victory'])
        self.assertEqual(active['pending']['kind'], 'reward')
        settled_battle_snapshot = self._snapshot()
        duplicate_battle_reply, duplicate_battle_frames, _duplicate_battle_request = self._call(
            54032, {'battle_id': session.battle_id},
        )
        self.assertEqual(duplicate_battle_reply, report_reply)
        self.assertEqual([row.command for row in duplicate_battle_frames], [54033])
        self.assertEqual(self._snapshot(), settled_battle_snapshot)
        candidates = list(active['pending']['payload']['candidates'])
        self.assertTrue(candidates)
        self.assertTrue({88015, 88001} & {row.command for row in report_frames})
        self.assertEqual(active['attrs'][6], 140)
        self.assertEqual(current['stats']['gold_acquired'], 40)
        self.assertEqual(
            current['outside']['collections'].get('1', []), [],
            'offered but unclaimed battle candidates are not collection facts',
        )
        run_receipts_before_claim = self._snapshot()['run_receipts']
        self.assertEqual(run_receipts_before_claim, [])

        pending_snapshot = self._snapshot()
        self._cold()
        cold_state = self._projector()._state
        self.assertEqual(self._snapshot(), pending_snapshot)
        self.assertEqual(
            self.fx.plan._settings_store.backend.metrics['records_written'], 0,
        )
        cold_mode_frames = [row for row in self.fx.init_frames
                            if row.command in (88001, 88015)]
        self.assertTrue(cold_mode_frames)
        self.assertTrue(any(row.command == 88015 for row in cold_mode_frames))
        cold_reward = self.fx.plan._codec.decode(
            'p88_pb.sc_88015',
            next(row.body for row in cold_mode_frames if row.command == 88015),
        )
        self.assertEqual(cold_reward['other_info']['event_type'], 1)
        self.assertEqual(cold_state['metadata']['active']['pending'],
                         active['pending'])

        claimed_id = candidates[0]
        claimed, claim_frames, _claim_request = self._call(88200, {
            'event_id': 1, 'param_arg': claimed_id,
        })
        self.assertEqual(claimed['result'], 0)
        self.assertIn(88201, [row.command for row in claim_frames])
        acquisition_rows = [
            row for frame in claim_frames if frame.command == 88021
            for row in self.fx.plan._codec.decode('p88_pb.sc_88021', frame.body)
            .get('item_list', [])
        ]
        self.assertTrue(acquisition_rows, [row.command for row in claim_frames])
        after_claim = self._projector()._state
        collection = set(after_claim['outside']['collections'].get('1', []))
        self.assertIn(claimed_id, collection)
        self.assertTrue((set(candidates) - {claimed_id}).isdisjoint(collection))
        self.assertEqual(after_claim['stats']['gold_acquired'], 40)
        self.assertGreater(after_claim['stats']['programs_acquired'], 0)
        runtime = self.fx.plan._sqlite_runtime
        role_tasks = self._task_rows(runtime.role_state.get('task_projector'))
        published_tasks = self._task_rows(runtime.task_state.get('projector'))
        self.assertEqual(len(task_data.TASK_IDS), 77)
        self.assertEqual(len(role_tasks), 77)
        self.assertEqual(published_tasks, role_tasks)
        self.assertTrue({28007, 88305} & {row.command for row in claim_frames})
        self.assertEqual(self._role_values()[14009], before_owned)

        settled, settle_frames, _settle_request = self._call(88306, {})
        self.assertEqual(settled['result'], 0)
        self.assertIn(88307, [row.command for row in settle_frames])
        recent = self._projector()._state['recent_report']
        self.assertEqual(recent['run_id'], run_id)
        self.assertEqual(recent['ending_id'], 4)
        self.assertGreater(recent['point_delta'], 0)
        receipt_key, receipt = self._receipt(run_id)
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt['family'], 'rogueteam_run')
        self.assertEqual(receipt['result'], {
            'items': recent['items'], 'report': recent['report'],
        })
        provenance = self.fx.plan._settings_store.backend.receipt_provenance(
            receipt_key,
        )
        self.assertEqual(provenance['origin'], 'mutation')
        self.assertEqual(provenance['source'][0], 'role')

        receipt_before_cold = deepcopy(receipt)
        receipt_rows_before_cold = self._snapshot()['run_receipts']
        settled_snapshot = self._snapshot()
        self._cold()
        self.assertEqual(self._snapshot(), settled_snapshot)
        self.assertEqual(self._receipt(run_id)[1], receipt_before_cold)
        self.assertEqual(self._snapshot()['run_receipts'], receipt_rows_before_cold)
        duplicate, duplicate_frames, _duplicate_request = self._call(88306, {})
        self.assertEqual(duplicate, settled)
        self.assertEqual([row.command for row in duplicate_frames], [88307])
        self.assertEqual(self._snapshot(), settled_snapshot)

    def test_cold_orphan_attempt_is_render_only_and_new_entry_replaces_it(self):
        self._trial_only_start_and_selection()
        first, _frames, _request = self._enter()
        before = self._snapshot()
        first_attempt = deepcopy(
            self._projector()._state['metadata']['active']['battle_attempt'],
        )
        self.assertEqual(first_attempt['bid'], first.battle_id)
        self._cold()
        self.assertEqual(self._snapshot(), before)
        self.assertEqual(
            self.fx.plan._settings_store.backend.metrics['records_written'], 0,
        )
        self.assertEqual(
            self._projector()._state['metadata']['active']['battle_attempt'],
            first_attempt,
        )
        cold_scene = next(
            row for row in self.fx.init_frames if row.command == 88001
        )
        cold_body = self.fx.plan._codec.decode('p88_pb.sc_88001', cold_scene.body)
        self.assertNotIn('battle_attempt', cold_body)
        self.assertNotIn('battle_victory', cold_body)

        second, _frames, _request = self._enter()
        active = self._projector()._state['metadata']['active']
        self.assertNotEqual(second.battle_id, first.battle_id)
        self.assertEqual(active['battle_attempt']['bid'], second.battle_id)
        self.assertEqual(active['battle_attempt']['attempt'], first_attempt['attempt'] + 1)
        self.assertEqual(active['next_attempt'], first_attempt['attempt'] + 2)

        current_key, current_peer = self._udp_ready(second)
        before_wrong_run_report = self._snapshot()
        with self.assertRaises(ValueError):
            self._udp_report(
                second, key=current_key, peer=current_peer,
                body=self._mode_report_body(
                    second, battle_id=first.battle_id,
                ),
            )
        self.assertEqual(self._snapshot(), before_wrong_run_report)

        old_key = ('rogue-synthetic-peer', first.battle_id)
        old_peer = SimpleNamespace(ready=True)
        before_old_report = self._snapshot()
        with self.assertRaises(ValueError):
            self.endpoint._application(
                old_key, old_peer,
                AppFrame(1, 132, self._mode_report_body(first), rpc_id=3),
            )
        self.assertEqual(self._snapshot(), before_old_report)
        stale_reply, _stale_frames, _request = self._call(
            54032, {'battle_id': first.battle_id},
        )
        self.assertEqual(stale_reply['result'], 2)
        self.assertEqual(self._snapshot(), before_old_report)

    def test_no_resurrection_point_rejects_field9_then_loss_persists_exact_report(self):
        self._trial_only_start_and_selection()
        first, _frames, _request = self._enter()
        key, peer = self._udp_ready(first)
        active = self._projector()._state['metadata']['active']
        trial_hero = active['heroes'][0]['hero_id']
        rejected_body = self._mode_report_body(
            first, outcome=3, stats=((80, 0), (88, 8)),
            characters=[(3061049, 0, 100)], resurrect_times=1,
        )
        self._udp_report(first, key=key, peer=peer, body=rejected_body)
        before_rejected = self._snapshot()
        failed, _frames, _request = self._call(
            54032, {'battle_id': first.battle_id},
        )
        self.assertEqual(failed['result'], 2)
        self.assertEqual(self._snapshot(), before_rejected)
        self.assertEqual(self._projector()._state['metadata']['active']['attrs'][4], 0)

        self._cold()
        second, _frames, _request = self._enter()
        self.assertNotEqual(second.battle_id, first.battle_id)
        key, peer = self._udp_ready(second)
        loss_responses = self._udp_report(
            second, key=key, peer=peer, outcome=3,
            stats=((80, 0), (88, 8)),
            characters=[(3061049, 0, 100)], resurrect_times=0,
        )
        self.assertTrue(any(row.opcode == 134 for row in loss_responses))
        lost, frames, _request = self._call(
            54032, {'battle_id': second.battle_id},
        )
        self.assertEqual(lost['result'], 0)
        after = self._projector()._state
        current = after['metadata']['active']
        self.assertEqual(current['heroes'][0]['hero_id'], trial_hero)
        self.assertEqual(current['heroes'][0]['hp_ratio'], 0)
        self.assertEqual(current['tactic_energy'], 0)
        self.assertEqual(second.report.stat_ids, (80, 88))
        self.assertEqual(second.report.stat_values, (0, 8))
        # The SQL route has no naturally selected tactic camp yet. The actual
        # 88 sample remains in the report; the reducer's camp-scoped maximum
        # effect is covered by its explicitly labeled pure battle-action test.
        self.assertEqual(current['single_cast_max'], 0)
        self.assertEqual(after['metadata']['single_cast_max'], 0)
        self.assertEqual(after['stats']['single_cast_max'], 0)
        self.assertEqual(after['stats']['gold_acquired'], 0)
        self.assertEqual(current['room_passed_count'], 0)
        self.assertIsNone(current['battle_attempt'])
        self.assertIsNone(current['pending'])
        self.assertFalse(any(row.command == 88021 for row in frames))

    def test_type_destination_hero_old_ack_bid_owner_and_peer_rejections_are_readonly(self):
        self._trial_only_start_and_selection()
        active = self._projector()._state['metadata']['active']
        valid = self._common_info(active)
        invalid = []
        invalid_type = deepcopy(valid)
        invalid_type['type'] = 53
        invalid.append(('type', invalid_type))
        invalid_dest = deepcopy(valid)
        invalid_dest['dest'] += 1
        invalid.append(('destination', invalid_dest))
        invalid_hero = self._common_info(active, foreign_trial=3061055)
        invalid.append(('foreign trial hero', invalid_hero))
        for label, common in invalid:
            with self.subTest(rejection=label):
                before = self._snapshot()
                response, _frames, _request = self._call(54030, {
                    'common_info': common, 'is_restarted_battle': 0,
                })
                self.assertEqual(response['result'], 2)
                self.assertEqual(self._snapshot(), before)
                self.assertIsNone(self.fx.plan._battle_sessions.current())

        old_ack = self.fx.game._highest_server_index
        observed, query_frames, _request = self._call(88030, {'type': 0})
        self.assertEqual(observed['result'], 0)
        self.assertEqual(query_frames[0].command, 88211)
        binding = self.fx.game._rogueteam_presented
        self.assertGreater(binding[1], old_ack)
        before_old_window = self._snapshot()
        self.fx.index += 1
        stale_request = ClientFrame(
            54030, self.fx.index, old_ack,
            self.fx.plan._codec.encode('p54_pb.cs_54030', {
                'common_info': valid, 'is_restarted_battle': 0,
            }), 8,
        )
        stale_frames = self.fx.handle(stale_request)
        self.fx.game.responses_sent(stale_frames)
        stale_reply_frame = next(row for row in stale_frames if row.command == 54031)
        stale_reply = self.fx.plan._codec.decode(
            'p54_pb.sc_54031', stale_reply_frame.body,
        )
        self.assertEqual(stale_reply['result'], 2)
        self.assertEqual(self._snapshot(), before_old_window)
        self.assertIsNone(self.fx.plan._battle_sessions.current())

        session, _frames, _request = self._enter()
        before_wrong_bid = self._snapshot()
        wrong_bid, _frames, _request = self._call(
            54032, {'battle_id': session.battle_id + 1},
        )
        self.assertEqual(wrong_bid['result'], 2)
        self.assertEqual(self._snapshot(), before_wrong_bid)

        key, peer = self._udp_ready(session)
        before_foreign_peer = self._snapshot()
        with self.assertRaises(ValueError):
            self._udp_report(
                session, key=('foreign-peer', session.battle_id),
                peer=SimpleNamespace(ready=True),
            )
        self.assertEqual(self._snapshot(), before_foreign_peer)

        other_game, _other_broker = self.fx.auth.authenticate(
            self.fx.plan, self.fx.session,
        )
        self.assertIsNot(other_game, self.fx.game)
        other_init = other_game.handle(ClientFrame(10200, 0, 0, b'', 8))
        other_game.responses_sent(other_init)
        other_request = ClientFrame(
            54032, 1, other_game._highest_server_index,
            self.fx.plan._codec.encode('p54_pb.cs_54032', {
                'battle_id': session.battle_id,
            }), 8,
        )
        other_frames = other_game.handle(other_request)
        other_reply_frame = next(
            row for row in other_frames if row.command == 54033
        )
        other_reply = self.fx.plan._codec.decode(
            'p54_pb.sc_54033', other_reply_frame.body,
        )
        self.assertEqual(other_reply['result'], 2)
        self.assertEqual(self._snapshot(), before_foreign_peer)
        self.assertIsNone(session.report)

        bad_report = self._mode_report_body(
            session, battle_id=session.battle_id + 1,
        )
        with self.assertRaises(ValueError):
            self._udp_report(session, key=key, peer=peer, body=bad_report)
        self.assertEqual(self._snapshot(), before_foreign_peer)
        self.assertIsNone(session.report)

    def test_entry_and_settlement_body_frame_sql_faults_preserve_sql_candidates(self):
        self._trial_only_start_and_selection()
        original_encode = self.fx.plan._codec.encode
        original_frame = account.encode_server_frame

        def fail_entry_body(message, payload):
            if message == 'p54_pb.sc_54003':
                raise CodecError('injected-rogueteam-battle-entry-body')
            return original_encode(message, payload)

        def fail_entry_frame(frame):
            if frame.command == 54007:
                raise FramingError('injected-rogueteam-battle-entry-frame')
            return original_frame(frame)

        entry_failures = (
            patch.object(self.fx.plan._codec, 'encode', side_effect=fail_entry_body),
            patch.object(account, 'encode_server_frame', side_effect=fail_entry_frame),
            patch.object(
                self.fx.plan._settings_store.backend, 'commit',
                side_effect=StoreError('injected-rogueteam-battle-entry-sql'),
            ),
        )
        for index, failure in enumerate(entry_failures):
            with self.subTest(phase='entry', failure=index):
                before = self._snapshot()
                try:
                    if index < 2:
                        with failure:
                            try:
                                response, _frames, _request = self._call(
                                    54030, {
                                        'common_info': self._common_info(
                                            self._projector()._state['metadata']['active'],
                                        ),
                                        'is_restarted_battle': 0,
                                    },
                                )
                            except (InitializationError, CodecError,
                                    FramingError):
                                response = None
                        if response is not None:
                            self.assertEqual(response['result'], 2)
                    else:
                        active = self._projector()._state['metadata']['active']
                        with failure:
                            response, _frames, _request = self._call(54030, {
                                'common_info': self._common_info(active),
                                'is_restarted_battle': 0,
                            })
                        self.assertEqual(response['result'], 2)
                finally:
                    self.assertEqual(self._snapshot(), before)
                    self.assertIsNone(self.fx.plan._battle_sessions.current())
                    self._reconnect()

        settlement_faults = (
            patch.object(
                self.fx.plan._codec, 'encode',
                side_effect=lambda message, payload: (
                    (_ for _ in ()).throw(CodecError(
                        'injected-rogueteam-battle-settle-body',
                    )) if message == 'p54_pb.sc_54033'
                    else original_encode(message, payload)
                ),
            ),
            patch.object(
                account, 'encode_server_frame',
                side_effect=lambda frame: (
                    (_ for _ in ()).throw(FramingError(
                        'injected-rogueteam-battle-settle-frame',
                    )) if frame.command == 54033 else original_frame(frame)
                ),
            ),
            patch.object(
                self.fx.plan._settings_store.backend, 'commit',
                side_effect=StoreError('injected-rogueteam-battle-settle-sql'),
            ),
        )
        for index, failure in enumerate(settlement_faults):
            with self.subTest(phase='settle', failure=index):
                session, _frames, _request = self._enter()
                key, peer = self._udp_ready(session)
                self._udp_report(session, key=key, peer=peer)
                before = self._snapshot()
                try:
                    response = None
                    raised = None
                    with failure:
                        try:
                            response, _frames, _request = self._call(
                                54032, {'battle_id': session.battle_id},
                            )
                        except (InitializationError, CodecError,
                                FramingError, StoreError) as error:
                            raised = error
                    if response is not None:
                        self.assertEqual(response['result'], 2)
                    else:
                        self.assertIsNotNone(raised)
                finally:
                    self.assertEqual(self._snapshot(), before)
                    self._reconnect()


if __name__ == '__main__':
    import unittest

    unittest.main()


