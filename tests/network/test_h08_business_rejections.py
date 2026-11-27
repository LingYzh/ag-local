"""Business refusals keep an authenticated connection usable; protocol faults do not."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tests/network'))
sys.path.insert(0, str(ROOT))
import test_h07_account_snapshot as snapshot_support
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


class BusinessRejectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        snapshot_support.H07OwnAccountSnapshotTests.setUpClass()

    def setUp(self):
        self.fixture = snapshot_support.H07OwnAccountSnapshotTests(methodName='runTest')
        self.fixture.setUp()
        self.plan = self.fixture.plan
        self.codec = self.plan._codec
        self.connection = self.fixture._authenticated_game()
        self.connection.handle(ClientFrame(10200, 0, 0, b'', 8))
        self.plan._role_transactions_enabled = True
        self.seed = deepcopy(self.plan._seed)

    def frame(self, command, values=None, *, index=None, ack=None, body=None):
        connection = self.connection
        if values is None and body is None:
            values = snapshot_support._minimum_message(self.codec, f'p{command//1000}_pb.cs_{command}')
        return ClientFrame(command,
            connection._last_request_index+1 if index is None else index,
            connection._highest_server_index if ack is None else ack,
            self.codec.encode(f'p{command//1000}_pb.cs_{command}', values) if body is None else body, 8)

    def error(self, command, values):
        frame = self.frame(command, values)
        response, = self.connection.handle(frame)
        self.assertEqual((response.command, response.index), (command+1, frame.index))
        self.assertEqual(self.codec.decode(f'p{command//1000}_pb.sc_{command+1}', response.body), {'result': 2})
        self.assertEqual(self.connection.state, 'initialized')
        self.assertEqual(self.plan._seed, self.seed)
        return response

    def test_missing_businesses_reply_then_heartbeat_and_supported_rpc_still_work(self):
        # These unimplemented namespaces previously ended the game connection.
        for command in (18010, 53004, 16010, 20014, 45104):
            values = snapshot_support._minimum_message(self.codec, f'p{command//1000}_pb.cs_{command}')
            self.error(command, values)
        beat = ClientFrame(10050, 0, self.connection._highest_server_index,
                           self.codec.encode('p10_pb.cs_10050', {'need_request': 1}), 8)
        heartbeat, = self.connection.handle(beat)
        self.assertEqual(heartbeat.command, 10051)
        frame = self.frame(14034, {'hero_id': 2000, 'skin_id': 2001})
        response, = self.connection.handle(frame)
        self.assertEqual(self.codec.decode('p14_pb.sc_14035', response.body), {'result': 0})
        self.assertEqual(self.connection.state, 'initialized')

    def test_known_unsupported_skin_is_business_error_and_preserves_selection(self):
        before = self.connection._using_skin
        self.error(14034, {'hero_id': 999999, 'skin_id': 999999})
        self.assertEqual(self.connection._using_skin, before)
        self.assertEqual(self.connection.events[-1].code, 'business_operation_rejected')

    def test_error_catalog_only_accepts_complete_frozen_result_responses(self):
        from v5_server.business import h07_account_snapshot as snapshot

        admitted = 0
        for name in self.codec.messages:
            if '.cs_' not in name:
                continue
            command = int(name.rsplit('_', 1)[1])
            spec = self.connection._business_error_spec(command)
            if spec is None:
                continue
            admitted += 1
            values = self.connection._business_error_values(command)
            raw = self.codec.encode(spec[1], values)
            self.assertEqual(self.codec.decode(spec[1], raw), values)

        expected_required_fields = {
            58058: {"is_have_gift": "bool"},
            58160: {"prepare_info": "message", "attacker_skin_id": "uint32", "defender_skin_id": "uint32"},
            58164: {"battle_result": "uint32"},
            58166: {"fatigue": "uint32", "attribute_value": "uint32"},
            58184: {"prepare_info": "message", "attacker_skin_id": "uint32", "defender_skin_id": "uint32",
                    "stage_id": "uint32", "battle_result": "uint32", "attacker_data": "message",
                    "defender_data": "message"},
            58186: {"prepare_info": "message", "attacker_skin_id": "uint32", "defender_skin_id": "uint32"},
        }
        self.assertEqual(set(snapshot._BUSINESS_ERROR_REQUIRED_DEFAULTS), set(expected_required_fields))
        for command, expected_fields in expected_required_fields.items():
            reply_fields = self.codec.messages[f"p{command // 1000}_pb.sc_{command + 1}"]
            required_fields = {
                field.name: field.type
                for field in reply_fields
                if field.label == "required" and field.name != "result"
            }
            self.assertEqual(required_fields, expected_fields)

        legacy_defaults = {
            command: snapshot._BUSINESS_ERROR_REQUIRED_DEFAULTS[command]
            for command in (58058, 58186)
        }
        with patch.dict(
            snapshot._BUSINESS_ERROR_REQUIRED_DEFAULTS, legacy_defaults, clear=True
        ):
            legacy_admitted = sum(
                self.connection._business_error_spec(int(name.rsplit('_', 1)[1])) is not None
                for name in self.codec.messages
                if '.cs_' in name
            )
        self.assertEqual(legacy_admitted, 843)
        newly_defaulted_responses = (58160, 58164, 58166, 58184)
        self.assertEqual(
            set(newly_defaulted_responses),
            set(snapshot._BUSINESS_ERROR_REQUIRED_DEFAULTS) - set(legacy_defaults),
        )
        self.assertEqual(admitted, legacy_admitted + len(newly_defaulted_responses))
        self.assertEqual(admitted, 847)
        self.assertIsNone(self.connection._business_error_spec(10042))
        self.assertIsNone(self.connection._business_error_spec(999999))

    def test_backhome_visit_error_is_complete_and_keeps_connection_usable(self):
        response, = self.connection.handle(self.frame(58058, {}))
        self.assertEqual(response.command, 58059)
        self.assertEqual(self.codec.decode('p58_pb.sc_58059', response.body),
                         {'result': 2, 'is_have_gift': False})
        self.assertEqual(self.connection.state, 'initialized')
        self.assertEqual(self.plan._seed, self.seed)
        self.assertEqual(self.connection.events[-1].code, 'backhome_visit_catalog_unavailable')
        self.error(58002, {'nothing': 1})
        beat = ClientFrame(10050, 0, self.connection._highest_server_index,
                           self.codec.encode('p10_pb.cs_10050', {'need_request': 1}), 8)
        self.assertEqual(self.connection.handle(beat)[0].command, 10051)
        reply, = self.connection.handle(self.frame(14034, {'hero_id': 2000, 'skin_id': 2001}))
        self.assertEqual(self.codec.decode('p14_pb.sc_14035', reply.body), {'result': 0})

    def test_cricket_and_training_errors_have_complete_schema_and_connection_survives(self):
        expected = {
            58106: {"result": 2},
            58160: {"result": 2, "prepare_info": {}, "attacker_skin_id": 0, "defender_skin_id": 0},
            58164: {"result": 2, "battle_result": 0},
            58166: {"result": 2, "fatigue": 0, "attribute_value": 0},
            58186: {"result": 2, "prepare_info": {}, "attacker_skin_id": 0, "defender_skin_id": 0},
        }
        settle = {"sum_score": 0, "peculiarity_score": 0,
                  "skill_add_score": 0, "skill_decrease_score": 0}
        expected[58184] = {"result": 2, "prepare_info": {}, "attacker_skin_id": 0,
                           "defender_skin_id": 0, "stage_id": 0, "battle_result": 0,
                           "attacker_data": settle, "defender_data": settle}
        for command, result in expected.items():
            with self.subTest(command=command):
                response, = self.connection.handle(self.frame(command))
                self.assertEqual(response.command, command + 1)
                self.assertEqual(self.codec.decode(f"p58_pb.sc_{command+1}", response.body), result)
                self.assertEqual(self.connection.state, "initialized")
        response, = self.connection.handle(self.frame(58216, {}))
        self.assertEqual(self.codec.decode("p58_pb.sc_58217", response.body), {"result": 0})
        self.assertEqual(self.plan._seed, self.seed)

    def test_cricket_error_defaults_reject_wrong_types_and_unknown_nested_fields(self):
        from v5_server.business import h07_account_snapshot as snapshot
        invalid = ((58164, {"battle_result": True}),
                   (58186, {"prepare_info": {"unknown": 0},
                            "attacker_skin_id": 0, "defender_skin_id": 0}))
        for command, values in invalid:
            with self.subTest(command=command), patch.dict(snapshot._BUSINESS_ERROR_REQUIRED_DEFAULTS,
                                                           {command: values}):
                self.assertIsNone(self.connection._business_error_spec(command))

    def test_cricket_error_path_keeps_bad_wire_strict(self):
        with self.assertRaises(InitializationError):
            self.connection.handle(self.frame(58186, body=b"\x80"))
        self.assertEqual(self.connection.state, "failed")

    def test_backhome_extra_error_fields_must_match_frozen_types(self):
        from types import SimpleNamespace
        original = self.codec.messages['p58_pb.sc_58059']
        broken = [SimpleNamespace(name=f.name, label=f.label,
                   type='uint32' if f.name == 'is_have_gift' else f.type) for f in original]
        codec_view = SimpleNamespace(messages={**self.codec.messages, 'p58_pb.sc_58059': broken})
        with patch.object(self.plan, '_codec', codec_view):
            self.assertIsNone(self.connection._business_error_spec(58058))

    def test_backhome_visit_corrupt_payload_still_disconnects(self):
        with self.assertRaisesRegex(InitializationError, 'backhome-visit-query-payload-invalid'):
            self.connection.handle(self.frame(58058, body=b'\x80'))
        self.assertEqual(self.connection.state, 'failed')

    def test_bad_protobuf_still_disconnects_without_advancing_request(self):
        previous = self.connection._last_request_index
        with self.assertRaises(InitializationError):
            self.connection.handle(self.frame(18010, body=b'\x80'))
        self.assertEqual(self.connection.state, 'failed')
        self.assertEqual(self.connection._last_request_index, previous)

    def test_bad_ack_and_replayed_request_still_disconnect(self):
        self.error(18010, snapshot_support._minimum_message(self.codec, 'p18_pb.cs_18010'))
        with self.assertRaisesRegex(InitializationError, 'invalid-owned-rpc-request-index'):
            self.connection.handle(self.frame(18010, index=self.connection._last_request_index))
        self.assertEqual(self.connection.state, 'failed')

    def test_future_ack_is_not_softened(self):
        with self.assertRaisesRegex(InitializationError, 'invalid-server-acknowledgement'):
            self.connection.handle(self.frame(18010, ack=self.connection._highest_server_index+1))
        self.assertEqual(self.connection.state, 'failed')

    def test_stale_connection_lease_is_not_softened(self):
        self.connection._resume_generation += 1
        with self.assertRaises(InitializationError):
            self.connection.handle(self.frame(18010))
        self.assertEqual(self.connection.state, 'failed')

    def test_unrecognized_command_still_has_no_fabricated_response(self):
        with self.assertRaisesRegex(InitializationError, 'unsupported-client-command'):
            self.connection.handle(self.frame(999999, body=b''))
        self.assertEqual(self.connection.state, 'failed')

    def test_encoding_failure_is_fatal_and_does_not_advance_request(self):
        original = self.codec.encode
        def encode(message, values):
            if message == 'p18_pb.sc_18011':
                raise CodecError('synthetic encoding failure')
            return original(message, values)
        previous = self.connection._last_request_index
        frame = self.frame(18010, snapshot_support._minimum_message(self.codec, 'p18_pb.cs_18010'))
        with patch.object(self.codec, 'encode', side_effect=encode):
            with self.assertRaisesRegex(InitializationError, 'owned-rpc-response-invalid'):
                self.connection.handle(frame)
        self.assertEqual(self.connection.state, 'failed')
        self.assertEqual(self.connection._last_request_index, previous)

    def test_legacy_non_role_account_retains_its_original_contract(self):
        self.plan._role_transactions_enabled = False
        with self.assertRaisesRegex(InitializationError, 'unsupported-client-command'):
            self.connection.handle(self.frame(18010))
        self.assertEqual(self.connection.state, 'failed')
