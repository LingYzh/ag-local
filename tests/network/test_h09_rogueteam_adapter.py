"""Synthetic providers through the real coordinator and current wire Codec.

This finite test plan has no real account, socket, service, SQL or native client.
"""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.network.test_h09_rogueteam_receipts import fixture, NOW, SAVE
from tests.network.test_h09_rogueteam_natural_run import _load_codec
from v5_server.business import h07_role_transactions as role
from v5_server.business import h09_rogueteam_adapter as adapter
from v5_server.business import h09_rogueteam as engine
from v5_server.business.h07_account_snapshot import FRESH_POLICY_V10, fresh_digest
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame, encode_server_frame


class FinitePlan:
    def __init__(self):
        _, own, self.values, self.balances, self.sources = fixture()
        self.values[14009] = own
        self.values[24009] = {'user_chapter_list': []}
        self._seed = {'records': [{'command': key, 'values': value}
            for key, value in self.values.items() if key > 0],
            'initialization_policy_sha256': fresh_digest(FRESH_POLICY_V10)}
        self._sqlite_runtime = SimpleNamespace(role_state={'gear_projectors': {}},
            store=SimpleNamespace(save_id=SAVE, receipts_by_key=lambda _keys: {}))

    def _role_replay_values(self, settings, now):
        return deepcopy(self.values)

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions):
        return None, None, dict(self.balances), dict(self.sources)

    def _role_projection(self, now, settings, balances, sources, **kwargs):
        return role.project_role_transactions(self._role_replay_values(settings, now),
            settings, now, balances, sources, **kwargs)


class RogueAdapterTests(unittest.TestCase):
    def test_ack_position_contiguous_indices_and_encoding_before_save(self):
        plan = FinitePlan()
        _tx, _dto, notes = adapter.preview(plan, {'revision': 0, 'role_transactions': []},
            NOW, 'technology', {'template_id': 100001, 'tree_id': 10101})
        codec = _load_codec()
        saved = []

        def connection():
            conn = OwnAccountConnection.__new__(OwnAccountConnection)
            conn._plan = SimpleNamespace(_codec=codec, _save_setting=lambda *args: saved.append(args))
            conn._next_server_index = 100
            conn._highest_server_index = 99
            conn._events = []
            conn._reject = lambda command, code: (_ for _ in ()).throw(ValueError(code))
            return conn

        frame = ClientFrame(88300, 7, 99, b'', 8)
        for position, commands in ((0, [88301, 88305, 17023]),
                                   (1, [88305, 88301, 17023]),
                                   (None, [88305, 17023, 88301])):
            conn = connection()
            frames = conn._encode_owned_rpc_reply(frame, 88301, 'p88_pb.sc_88301',
                'test', notifications=notes, response_position=position)
            self.assertEqual([row.command for row in frames], commands)
            self.assertEqual([row.server_index for row in frames], [100, 101, 102])
            self.assertEqual([row.index for row in frames], [7 if row.command == 88301 else 0 for row in frames])
            self.assertTrue(all(encode_server_frame(row) for row in frames))
            self.assertEqual(conn._highest_server_index, 102)
            self.assertEqual(conn._next_server_index, 103)
        for invalid in (-1, 3, True):
            with self.assertRaises(ValueError):
                connection()._encode_owned_rpc_reply(frame, 88301, 'p88_pb.sc_88301',
                    'test', notifications=notes, response_position=invalid)
        encode = codec.encode

        def bad_ack(message, payload):
            if message == 'p88_pb.sc_88301':
                raise CodecError('injected-ack-body')
            return encode(message, payload)

        conn = connection()
        with patch.object(codec, 'encode', side_effect=bad_ack), self.assertRaises(ValueError):
            conn._encode_owned_rpc_reply(frame, 88301, 'p88_pb.sc_88301', 'test',
                setting=('role_transaction', ({}, 0)), notifications=notes, response_position=0)
        self.assertEqual(saved, [])
        self.assertEqual(conn._highest_server_index, 99)
        self.assertEqual(conn._next_server_index, 100)

    def test_sixty_real_rewards_use_codec_compatible_native_notifications(self):
        plan = FinitePlan()
        settings = {'revision': 0, 'role_transactions': []}
        before_values = deepcopy(plan.values)
        tx, dto, notes = adapter.preview(plan, settings, NOW, 'point_claim',
            {'point_reward_id_list': list(range(110101, 110161))})
        self.assertTrue(dto['changed'])
        self.assertEqual(dto['state']['outside']['point_claims'], list(range(110101, 110161)))
        self.assertEqual(tx['items'], [])
        self.assertEqual(settings, {'revision': 0, 'role_transactions': []})
        self.assertEqual(plan.values, before_values)
        acquisitions = [row for command, _schema, body in notes if command == 17023
                        for row in body.get('normal_items', [])]
        self.assertTrue({2916, 8015, 9011, 2200011} <= {row['id'] for row in acquisitions})
        self.assertEqual(notes[-1][0], 88309)
        frames = [(command, body) for command, _schema, body in notes]
        frames.append((60055, dto['effects']['response']))
        self.assertEqual(len(engine.preflight_frames(_load_codec(), frames, 1)), len(frames))

    def test_actual_technology_currency_change_and_duplicate_noop(self):
        plan = FinitePlan()
        settings = {'revision': 0, 'role_transactions': []}
        tx, dto, notes = adapter.preview(plan, settings, NOW, 'technology',
            {'template_id': 100001, 'tree_id': 10101})
        self.assertTrue(dto['changed'])
        coin = next(body for command, _schema, body in notes if command == 17023)
        self.assertEqual(coin['normal_items'], [{'id': 71, 'num': 201}])
        settings['role_transactions'].append(tx)
        _duplicate, dto, notes = adapter.preview(plan, settings, NOW, 'technology',
            {'template_id': 100001, 'tree_id': 10101})
        self.assertFalse(dto['changed'])
        self.assertFalse(any(command == 17023 for command, _, _ in notes))
        self.assertEqual(len(settings['role_transactions']), 1)


if __name__ == '__main__':
    unittest.main()
