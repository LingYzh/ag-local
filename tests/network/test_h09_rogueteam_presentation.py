"""Synthetic current-scene presentation gates for configured RogueTeam V2.

States and protobuf bodies come from the real pure reducers and repository
Codec. Direct calls model the helper contract only; they do not claim that a
transport drain or client ACK occurred. Production owns that precondition in
its successful ``response_sent`` callback.
"""
from copy import deepcopy
import hashlib
from pathlib import Path
import random
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from v5_server.business import h09_rogueteam as engine
from v5_server.business import h09_rogueteam_active as active_rules
from v5_server.business import h09_rogueteam_intents as intents
from v5_server.business import h09_rogueteam_projector as mode
from v5_server.business import h09_rogueteam_run_state as run_state
from v5_server.business import h09_rogueteam_presentation as presentation
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame, ServerFrame


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / 'v5_server' / 'artifacts' / 'app307-resource321-static' / 'schema.json'
SAVE_ID = '11111111-1111-4abc-8def-111111111111'
NOW = 1_800_000_000


def _context(*, indexed_runs=()):
    return {
        'item70': 0,
        'item71': 0,
        'indexed_points': [],
        'owned_hero_ids': [1001],
        'indexed_runs': list(indexed_runs),
        'task_rows': [],
        'achievement_rows': [],
    }


def _start_body():
    return {
        'template_id': 100001,
        'difficult': 1,
        'hero_list': [{'hero_id': 1001, 'temp_id': 0, 'hp_ratio': 4700}],
        'affix_pool_id_list': [],
    }


def _start_state(base=None, *, now=NOW + 1, indexed_runs=(), seed=20261114):
    source = intents.fresh_state(SAVE_ID, NOW) if base is None else deepcopy(base)
    _event, candidate, _effects = intents.prepare_intent(
        source, 'start', _start_body(), now, _context(indexed_runs=indexed_runs),
        rng=random.Random(seed),
    )
    run_state.validate_state(candidate)
    return candidate


def _zero_settled_state():
    started = _start_state()
    _event, settled, _effects = intents.prepare_intent(
        started, 'settle', {}, NOW + 2, _context())
    run_state.validate_state(settled)
    return settled


def _shop_state():
    """Open a real reducer shop from a bounded start with local fixture setup."""
    state = _start_state()
    shop_source = deepcopy(state['metadata']['active'])
    # Synthetic setup uses a native-legal third-column shop and an adjacent
    # completed path. A first-column shop is not a legal modern floor graph.
    for row in shop_source['nodes']:
        row['state'] = 3 if row['node_id'] in (102, 201) else 2
    node = next(row for row in shop_source['nodes'] if row['node_id'] == 302)
    node.update(node_type=5, param=0)
    node['state'] = 0
    shop_source['room_passed_count'] = 2
    shop_source['battle_passed_count'] = 2
    shop_source['attrs'][6] = 100_000
    shop_source['attrs'][24] = 1
    choices = list(engine.SHOP['treasures'][:2]) + list(engine.SHOP['relics'][:2])
    opened = engine.open_basic_shop(shop_source, 302, choices, 10, frozenset())
    state['metadata']['active'] = opened
    run_state.validate_state(state)
    return state


def _payload_for(state, codec, command):
    current = state['metadata']['active']
    if current is not None:
        rendered = engine.initialization_notifications(
            active_rules.cold_render_metadata(state['metadata']))
        values = next(payload for candidate, payload in rendered if candidate == command)
    elif command == 88307 and state['recent_report'] is not None:
        values = state['recent_report']['report']
    elif command == 88307 and not state['outside']['legacy_active']:
        values = {
            'result': 0,
            'end_info_list': [],
            'collection_list': [
                {'type': int(kind), 'item_list': list(items)}
                for kind, items in sorted(state['outside']['collections'].items(),
                                          key=lambda row: int(row[0]))
            ],
            'unlock_collection': [],
            'total_time': 0,
        }
    else:
        raise AssertionError('no fixture payload for command %r' % command)
    return codec.encode('p88_pb.sc_%d' % command, values)


def _server_frame(state, codec, command, server_index):
    return ServerFrame(command=command, index=0, server_index=server_index,
                       body=_payload_for(state, codec, command), compress=0)


def _client_frame(server_index, command=88100):
    return ClientFrame(command=command, index=1, server_index=server_index,
                       body=b'', marker=7)


class RogueTeamPresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = SCHEMA_PATH.read_bytes()
        cls.codec = Codec(raw, hashlib.sha256(raw).hexdigest())

    def _connection(self, state):
        projector = mode.Projector({0: {'fresh_policy_version': 10}})
        projector._state = deepcopy(state)
        runtime = SimpleNamespace(role_state={
            'gear_projectors': {mode.REPLAY_KEY: projector},
        })
        plan = SimpleNamespace(_sqlite_runtime=runtime, _codec=self.codec)
        connection = SimpleNamespace(_plan=plan)
        return connection, projector

    def test_key_is_immutable_bounded_owner_and_validates_v2(self):
        state = _start_state()
        before = deepcopy(state)
        key = presentation.state_key(state)
        self.assertIs(type(key), tuple)
        self.assertEqual(key[:4], ('v2', SAVE_ID, 'active', 1))
        self.assertEqual(state, before)

        changed_hp = deepcopy(state)
        changed_hp['metadata']['active']['heroes'][0]['hp_ratio'] = 9900
        self.assertEqual(presentation.state_key(changed_hp), key)

        selected = engine.select_battle_node(deepcopy(state['metadata']['active']), 102)
        attempt, _identity = engine.prepare_battle(
            selected, battle_type=78, destination=102, battle_times=1,
            bid=101, attempt=selected['next_attempt'],
            team=[{'hero_id': 1001, 'temp_id': 0}],
        )
        selected_state = deepcopy(state)
        selected_state['metadata']['active'] = selected
        attempt_state = deepcopy(state)
        attempt_state['metadata']['active'] = attempt
        self.assertEqual(presentation.state_key(selected_state),
                         presentation.state_key(attempt_state))

        malformed = deepcopy(state)
        malformed['metadata']['active']['unknown'] = 1
        before = deepcopy(malformed)
        with self.assertRaises(ValueError):
            presentation.state_key(malformed)
        self.assertEqual(malformed, before)

        settled = _zero_settled_state()
        self.assertEqual(presentation.state_key(settled),
                         ('v2', SAVE_ID, 'no-active', 1))

    def test_only_exact_current_display_body_binds_and_index_is_monotonic(self):
        state = _start_state()
        connection, _projector = self._connection(state)
        first = _server_frame(state, self.codec, 88001, 10)
        self.assertTrue(presentation.record_presented(connection, first))
        binding = connection._rogueteam_presented
        self.assertEqual(binding, (presentation.state_key(state), 10))

        # 88211 is intentionally ignored even with a valid renderer body.
        tactic = next(payload for command, payload in engine.initialization_notifications(
            active_rules.cold_render_metadata(state['metadata'])) if command == 88211)
        standalone_tactic = ServerFrame(
            command=88211, index=0, server_index=11,
            body=self.codec.encode('p88_pb.sc_88211', tactic), compress=0)
        self.assertFalse(presentation.record_presented(connection, standalone_tactic))
        self.assertEqual(connection._rogueteam_presented, binding)

        # Same command, wrong window body, error ACK, and stale/equal indices
        # all leave the previous larger presentation intact.
        wrong_values = next(payload for command, payload in engine.initialization_notifications(
            active_rules.cold_render_metadata(state['metadata'])) if command == 88001)
        wrong_values = dict(wrong_values, floor_num=wrong_values['floor_num'] + 1)
        wrong = ServerFrame(88001, 0, 12,
                            self.codec.encode('p88_pb.sc_88001', wrong_values), 0)
        self.assertFalse(presentation.record_presented(connection, wrong))
        report_error = deepcopy(_zero_settled_state()['recent_report']['report'])
        report_error['result'] = 2
        error_ack = ServerFrame(88307, 0, 13,
                                self.codec.encode('p88_pb.sc_88307', report_error), 0)
        self.assertFalse(presentation.record_presented(connection, error_ack))
        self.assertFalse(presentation.record_presented(
            connection, _server_frame(state, self.codec, 88001, 9)))
        self.assertFalse(presentation.record_presented(
            connection, _server_frame(state, self.codec, 88001, 10)))
        self.assertEqual(connection._rogueteam_presented, binding)

        invalid = ServerFrame(88001, 0, 0, first.body, 0)
        self.assertFalse(presentation.record_presented(connection, invalid))
        self.assertEqual(connection._rogueteam_presented, binding)

    def test_drained_scene_after_wire_wrap_requires_the_new_logical_ack(self):
        state = _shop_state()
        connection, _projector = self._connection(state)
        connection._highest_server_index = 65536
        self.assertTrue(presentation.record_presented(
            connection, _server_frame(state, self.codec, 88027, 65535)))
        self.assertTrue(presentation.record_presented(
            connection, _server_frame(state, self.codec, 88027, 1)))
        self.assertEqual(connection._rogueteam_presented[1], 65536)
        with self.assertRaisesRegex(ValueError, 'rogueteam-presentation-required'):
            presentation.require_presented(connection, ClientFrame(88200, 1, 65535, b'', 8), state, 'shop_buy')
        presentation.require_presented(connection, ClientFrame(88200, 1, 65536, b'', 8), state, 'shop_buy')

    def test_new_key_with_same_body_requires_a_strictly_later_frame(self):
        original = _shop_state()
        changed = deepcopy(original)
        pending = changed['metadata']['active']['pending']
        pending['revision'] += 1
        changed['metadata']['active']['next_pending_revision'] += 1
        run_state.validate_state(changed)
        self.assertNotEqual(presentation.state_key(original), presentation.state_key(changed))

        connection, projector = self._connection(original)
        first = _server_frame(original, self.codec, 88027, 20)
        second = _server_frame(changed, self.codec, 88027, 21)
        self.assertEqual(first.body, second.body)
        self.assertTrue(presentation.record_presented(connection, first))
        projector._state = deepcopy(changed)
        self.assertFalse(presentation.record_presented(
            connection, _server_frame(changed, self.codec, 88027, 19)))
        self.assertEqual(connection._rogueteam_presented,
                         (presentation.state_key(original), 20))
        self.assertTrue(presentation.record_presented(connection, second))
        self.assertEqual(connection._rogueteam_presented,
                         (presentation.state_key(changed), 21))

    def test_restock_same_slot_changes_pending_head_and_rejects_old_ack(self):
        shop_state = _shop_state()
        connection, projector = self._connection(shop_state)
        old_frame = _server_frame(shop_state, self.codec, 88027, 31)
        self.assertTrue(presentation.record_presented(connection, old_frame))
        old_key = presentation.state_key(shop_state)

        current_shop = deepcopy(shop_state['metadata']['active'])
        old_slot = current_shop['pending']['payload']['offers'][0]
        replacement = next(item for item in engine.SHOP['treasures']
                           if item not in {row['id'] for row in current_shop['pending']['payload']['offers']})
        restocked, _effect, _frames = engine.buy_basic_shop_item(
            current_shop, current_shop['pending']['revision'], 1, frozenset(),
            restock={'id': replacement, 'discount': 70})
        self.assertEqual(restocked['pending']['payload']['offers'][0]['index'], old_slot['index'])
        self.assertNotEqual(restocked['pending']['payload']['offers'][0]['id'], old_slot['id'])

        changed = deepcopy(shop_state)
        changed['metadata']['active'] = restocked
        run_state.validate_state(changed)
        new_key = presentation.state_key(changed)
        self.assertNotEqual(old_key, new_key)
        projector._state = deepcopy(changed)

        delayed_old_body = ServerFrame(88027, 0, 32, old_frame.body, 0)
        self.assertFalse(presentation.record_presented(connection, delayed_old_body))
        self.assertEqual(connection._rogueteam_presented, (old_key, 31))
        with self.assertRaises(ValueError):
            presentation.require_presented(
                connection, _client_frame(31), changed, 'shop_buy')

        new_frame = _server_frame(changed, self.codec, 88027, 33)
        self.assertTrue(presentation.record_presented(connection, new_frame))
        with self.assertRaises(ValueError):
            presentation.require_presented(
                connection, _client_frame(32), changed, 'shop_buy')
        self.assertIsNone(presentation.require_presented(
            connection, _client_frame(33), changed, 'shop_buy'))

    def test_previous_run_settlement_ack_cannot_authorize_the_next_run(self):
        settled = _zero_settled_state()
        connection, projector = self._connection(settled)
        report_frame = _server_frame(settled, self.codec, 88307, 40)
        self.assertTrue(presentation.record_presented(connection, report_frame))

        next_run = _start_state(settled, now=NOW + 3, indexed_runs=[1], seed=19)
        before = deepcopy(next_run)
        projector._state = deepcopy(next_run)
        with self.assertRaises(ValueError):
            presentation.require_presented(
                connection, _client_frame(40, command=88306), next_run, 'settle')
        self.assertEqual(next_run, before)

    def test_read_only_query_can_resync_and_recent_duplicate_settle_needs_no_ack(self):
        active = _start_state()
        connection, _projector = self._connection(active)
        with self.assertRaises(ValueError):
            presentation.require_presented(connection, _client_frame(0), active, 'node')
        self.assertIsNone(presentation.require_presented(
            connection, _client_frame(0, command=88030), active, 'query'))

        # A query-triggered current scene response can bind after it drains,
        # then the matching ACK index permits a run mutation.
        latest = _server_frame(active, self.codec, 88001, 50)
        self.assertTrue(presentation.record_presented(connection, latest))
        self.assertIsNone(presentation.require_presented(
            connection, _client_frame(50), active, 'node'))

        settled = _zero_settled_state()
        retry_connection, _ = self._connection(settled)
        before = deepcopy(settled)
        self.assertIsNone(presentation.require_presented(
            retry_connection, _client_frame(0, command=88306), settled, 'settle'))
        self.assertEqual(settled, before)
        # No-active cold initialization has no mode scene frame to ACK, so
        # start stays with its existing admission until a run becomes active.
        self.assertIsNone(presentation.require_presented(
            retry_connection, _client_frame(0, command=88100), settled, 'start'))

    def test_recent_and_legacy_retirement_reports_are_exact_88307_displays(self):
        recent = _zero_settled_state()
        connection, _ = self._connection(recent)
        self.assertTrue(presentation.record_presented(
            connection, _server_frame(recent, self.codec, 88307, 70)))
        wrong_report = deepcopy(recent['recent_report']['report'])
        wrong_report['total_time'] += 1
        self.assertFalse(presentation.record_presented(
            connection, ServerFrame(88307, 0, 71,
                self.codec.encode('p88_pb.sc_88307', wrong_report), 0)))

        legacy = intents.fresh_state(SAVE_ID, NOW)
        legacy['outside']['legacy_active'] = True
        _event, retired, effects = intents.prepare_intent(
            legacy, 'retire_legacy', {}, NOW + 1, _context())
        run_state.validate_state(retired)
        retired_connection, _ = self._connection(retired)
        response = effects['response']
        self.assertEqual(response['collection_list'], [
            {'type': int(kind), 'item_list': list(items)}
            for kind, items in sorted(retired['outside']['collections'].items(),
                                      key=lambda row: int(row[0]))
        ])
        self.assertTrue(presentation.record_presented(
            retired_connection,
            ServerFrame(88307, 0, 1,
                        self.codec.encode('p88_pb.sc_88307', response), 0)))

    def test_missing_projector_and_malformed_state_keep_prior_binding(self):
        state = _start_state()
        connection, _projector = self._connection(state)
        connection._rogueteam_presented = (('older',), 8)
        missing = SimpleNamespace(_plan=SimpleNamespace(_sqlite_runtime=None))
        valid = _server_frame(state, self.codec, 88001, 9)
        self.assertFalse(presentation.record_presented(missing, valid))

        malformed, projector = self._connection(state)
        malformed._rogueteam_presented = (('older',), 8)
        projector._state['metadata']['active']['unknown'] = 1
        self.assertFalse(presentation.record_presented(malformed, valid))
        self.assertEqual(malformed._rogueteam_presented, (('older',), 8))

        for action in ('technology', 'point_claim', 'last_score'):
            self.assertIsNone(presentation.require_presented(
                missing, object(), {'not': 'a state'}, action))

    def test_unrelated_commands_return_before_state_validation_or_rendering(self):
        state = _start_state()
        connection, _ = self._connection(state)
        unrelated = ServerFrame(10001, 0, 1, b'', 0)
        with patch.object(presentation, 'state_key',
                          side_effect=AssertionError('state validation should not run')):
            with patch.object(engine, 'initialization_notifications',
                              side_effect=AssertionError('renderer should not run')):
                self.assertFalse(presentation.record_presented(connection, unrelated))
        self.assertFalse(hasattr(connection, '_rogueteam_presented'))


if __name__ == '__main__':
    unittest.main()
