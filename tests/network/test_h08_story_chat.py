from copy import deepcopy
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT/'tests/network'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from test_h08_profile import _ProfileHarness, _values as profile_values, _NOW
from v5_server.business import h07_gear_rpc, h08_story_chat as chat
from v5_server.business.h07_task_rewards import project_task_state
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame
from tools.research.current_config_tables import plain, read_constant_return


def values():
    result = profile_values()
    result[91001] = {'icon': 1, 'icon_list': [1, 2], 'future_field': [7], 'type_hero': [
        {'type': 1, 'hero_session': [
            {'sender_id': 1084, 'session_list': [
                {'id': 108405, 'send_time': _NOW-100, 'is_view': 0, 'current_content_id': 0},
            ]},
            {'sender_id': 1027, 'session_list': [
                {'id': 102702, 'send_time': _NOW-200, 'is_view': 1, 'current_content_id': 10270202},
            ]},
        ]},
    ]}
    return result


def projected(plan):
    now = plan._now()
    settings = plan._settings_store.snapshot()
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False)
    overlays = {}
    own, balances, sources, _ = plan._role_projection(
        now, settings, balances, sources, provider_overlays=overlays,
        provider_commands={91001})
    initial = next(row['values'] for row in plan._seed['records'] if row['command'] == 91001)
    return deepcopy(overlays.get(91001, initial)), own, balances, sources


class Harness(_ProfileHarness):
    def close(self):
        if not getattr(self, '_closed', False):
            super().close()
            self._closed = True

    def request(self, command, request):
        body = self.codec.encode(chat.RPC_SPECS[command][1], request)
        frame = ClientFrame(command, self.connection._last_request_index+1,
                            self.connection._highest_server_index, body, 8)
        frames = self.connection._handle_extension_rpc(frame)
        self.assertion_reply = self.codec.decode(chat.RPC_SPECS[command][2], frames[-1].body)
        return frame, frames


class H08StoryChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec((ROOT/'v5_server/artifacts/app307-resource321-static/schema.json').read_bytes(), SCHEMA_SHA256)

    def harness(self, directory, seed=None):
        h = Harness(Path(directory.name)/'chat.json', self.codec, values() if seed is None else seed)
        self.addCleanup(h.close)
        return h

    @contextmanager
    def temp_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            try:
                yield directory
            finally:
                self.doCleanups()

    def test_frozen_numeric_rules_match_inert_client_configuration(self):
        assets = ROOT/'qa/h08-story-chat-20261025/research/static-assets'
        for name, expected in chat.SOURCE_SHA256.items():
            raw = (assets/(name+'.bytes')).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), expected)
            rows = plain(read_constant_return(name, raw))
            if name == 'ChatMessageCfg.lua':
                expected_rows = {row['id']: (row['type'], row['sender'], row['content'])
                                 for row in rows.values() if type(row) is dict and row.get('id', 0) > 0}
                self.assertEqual(chat.SESSION_RULES, expected_rows)
            else:
                expected_rows = {row['id']: (row['belong'], tuple(row['next_content_list'] or ()),
                                  tuple(row['options'] or ()), row['is_turn'], row['type'])
                                 for row in rows.values() if type(row) is dict and row.get('id', 0) > 0}
                self.assertEqual(chat.CONTENT_RULES, expected_rows)
        self.assertEqual(len(chat.SESSION_RULES), 266)
        self.assertEqual(len(chat.CONTENT_RULES), 4105)
        self.assertEqual(chat.CONTENT_RULES[10840510][2], (129, 130))
        self.assertIn(129, chat.session_content_ids(108405))
        self.assertNotIn(10270202, chat.session_content_ids(108405))

    def test_rpc_specs_roundtrip_and_own_only_delivered_sessions(self):
        self.assertIn(chat, h07_gear_rpc.modules())
        examples = {91014: {'session_id': 108405, 'content_id': 10840501},
                    91002: {'session_id': 108405, 'content_id': 10840510, 'state': 129},
                    91006: {'session_id': 108405}, 91016: {'icon': 2}}
        for command, spec in chat.RPC_SPECS.items():
            body = self.codec.encode(spec[1], examples[command])
            self.assertEqual(self.codec.decode(spec[1], body), examples[command])
            self.assertEqual(self.codec.decode(spec[2], self.codec.encode(spec[2], {'result': 0})), {'result': 0})
        targets = chat.allowed_targets(values())
        self.assertEqual(targets['story_chat_break'], {108405, 102702})
        self.assertNotIn(1006603, targets['story_chat_break'])

    def test_breakpoint_progress_and_repeat_do_not_rewind_or_write(self):
        with self.temp_directory() as directory:
            seed = values()
            h = self.harness(type('Directory', (), {'name': directory})(), seed)
            baseline = projected(h.plan)
            before = h.plan._settings_store.snapshot()['revision']
            for content in (10840501, 10840502):
                _, frames = h.request(91014, {'session_id': 108405, 'content_id': content})
                self.assertEqual([frame.command for frame in frames], [91015])
                self.assertEqual(h.assertion_reply, {'result': 0})
            after = projected(h.plan)
            session = chat._available_sessions({91001: after[0]})[108405]
            self.assertEqual(session['current_content_id'], 10840502)
            self.assertEqual(session['save_list'], [{'content_id': 10840501, 'state': 0}, {'content_id': 10840502, 'state': 0}])
            self.assertEqual(session['send_time'], _NOW-100)
            revision = h.plan._settings_store.snapshot()['revision']
            self.assertEqual(revision, before+2)
            h.request(91014, {'session_id': 108405, 'content_id': 10840501})
            self.assertEqual(h.assertion_reply, {'result': 0})
            self.assertEqual(h.plan._settings_store.snapshot()['revision'], revision)
            self.assertEqual(projected(h.plan), after)
            self.assertEqual(after[1:], baseline[1:])
            self.assertEqual(after[0]['future_field'], [7])
            self.assertEqual(chat._available_sessions({91001: after[0]})[102702],
                             chat._available_sessions({91001: baseline[0]})[102702])

    def test_story_checkpoint_skips_task_replay_when_no_task_effect_is_declared(self):
        with self.temp_directory() as directory:
            h = self.harness(type('Directory', (), {'name': directory})())
            body = {'session_id': 108405, 'content_id': 10840501}
            before = h.plan._settings_store.snapshot()
            task_values = {row['command']: row['values']
                           for row in h.plan._seed['records']}
            before_tasks = project_task_state(task_values, before, _NOW).tasks

            with patch(
                'v5_server.business.h07_task_rewards.task_progress_notifications',
                side_effect=AssertionError('story chat must not replay task notifications'),
            ):
                h.request(91014, body)

            self.assertEqual(h.assertion_reply, {'result': 0})
            after = h.plan._settings_store.snapshot()
            self.assertEqual(after['revision'], before['revision'] + 1)
            self.assertEqual(after['role_transactions'][-1]['kind'], 'story_chat_break')
            after_tasks = project_task_state(task_values, after, _NOW).tasks
            self.assertEqual(after_tasks, before_tasks)

    def test_task_replay_flags_override_no_task_effect_for_story_module(self):
        for overrides in (
            {'REPLAY_TASK_STATE': True},
            {'TASK_TRANSACTION_KINDS': frozenset({'story_chat_break'})},
        ):
            with self.subTest(overrides=sorted(overrides)):
                with self.temp_directory() as directory:
                    h = self.harness(type('Directory', (), {'name': directory})())
                    with patch.multiple(chat, NO_TASK_EFFECT=True, REPLAY_TASK_STATE=False,
                                        TASK_TRANSACTION_KINDS=frozenset(), create=True), \
                         patch.multiple(chat, **overrides), \
                         patch(
                             'v5_server.business.h07_task_rewards.task_progress_notifications',
                             wraps=__import__(
                                 'v5_server.business.h07_task_rewards',
                                 fromlist=['task_progress_notifications'],
                             ).task_progress_notifications,
                         ) as notifications:
                        h.request(91014, {'session_id': 108405, 'content_id': 10840501})

                    self.assertEqual(h.assertion_reply, {'result': 0})
                    notifications.assert_called_once()

    def test_branch_choice_read_icon_and_cold_reopen(self):
        with self.temp_directory() as directory:
            wrapper = type('Directory', (), {'name': directory})()
            h = self.harness(wrapper)
            for command, request in (
                (91014, {'session_id': 108405, 'content_id': 10840510}),
                (91002, {'session_id': 108405, 'content_id': 10840510, 'state': 129}),
                (91014, {'session_id': 108405, 'content_id': 10840511}),
                (91006, {'session_id': 108405}),
                (91016, {'icon': 2}),
            ):
                h.request(command, request)
                self.assertEqual(h.assertion_reply, {'result': 0})
            after = projected(h.plan)
            state = h.plan._settings_store.snapshot()
            session = chat._available_sessions({91001: after[0]})[108405]
            self.assertEqual(session['is_view'], 1)
            self.assertEqual(session['current_content_id'], 10840511)
            self.assertEqual(session['save_list'][0], {'content_id': 10840510, 'state': 129})
            h.request(91014, {'session_id': 108405, 'content_id': 10840510})
            h.request(91002, {'session_id': 108405, 'content_id': 10840510, 'state': 129})
            h.request(91006, {'session_id': 108405})
            h.request(91016, {'icon': 2})
            self.assertEqual(h.plan._settings_store.snapshot(), state)
            h.close()
            cold = self.harness(wrapper)
            self.assertEqual(projected(cold.plan), after)
            self.assertEqual(cold.plan._settings_store.snapshot(), state)

    def test_invalid_branch_and_undelivered_session_are_business_rejections(self):
        with self.temp_directory() as directory:
            h = self.harness(type('Directory', (), {'name': directory})())
            before = h.plan._settings_store.snapshot()
            for command, request in (
                (91014, {'session_id': 108405, 'content_id': 10270202}),
                (91014, {'session_id': 1006603, 'content_id': 100660301}),
                (91002, {'session_id': 108405, 'content_id': 10840501, 'state': 0}),
                (91002, {'session_id': 108405, 'content_id': 10840510, 'state': 1}),
                (91002, {'session_id': 108405, 'content_id': 10840510, 'state': 129}),
                (91016, {'icon': 999}),
            ):
                h.request(command, request)
                self.assertEqual(h.assertion_reply, {'result': 2})
                self.assertEqual(h.plan._settings_store.snapshot(), before)
            h.request(91006, {'session_id': 108405})
            self.assertEqual(h.assertion_reply, {'result': 0})

    def test_legacy_current_checkpoint_can_accept_its_option(self):
        with self.temp_directory() as directory:
            seed = values()
            chat._available_sessions(seed)[108405]['current_content_id'] = 10840510
            h = self.harness(type('Directory', (), {'name': directory})(), seed)
            h.request(91002, {'session_id': 108405, 'content_id': 10840510, 'state': 130})
            self.assertEqual(h.assertion_reply, {'result': 0})
            session = chat._available_sessions({91001: projected(h.plan)[0]})[108405]
            self.assertEqual(session['save_list'], [{'content_id': 10840510, 'state': 130}])
            self.assertEqual(session['current_content_id'], 10840510)

    def test_current_icon_retained_when_owned_icon_list_absent(self):
        with self.temp_directory() as directory:
            seed = values()
            seed[91001].pop('icon_list')
            h = self.harness(type('Directory', (), {'name': directory})(), seed)
            before = h.plan._settings_store.snapshot()
            h.request(91016, {'icon': 1})
            self.assertEqual(h.assertion_reply, {'result': 0})
            h.request(91016, {'icon': 2})
            self.assertEqual(h.assertion_reply, {'result': 2})
            self.assertEqual(h.plan._settings_store.snapshot(), before)

    def test_invalid_ledger_shapes_rejected(self):
        transaction = chat.make_transaction(91014, {'session_id': 108405, 'content_id': 10840501}, _NOW)
        for key, value in (('kind', []), ('timestamp', True), ('items', [{'id': 1, 'num': 99}]),
                           ('target_id', 1006603), ('request', {'content_id': True})):
            candidate = deepcopy(transaction)
            candidate[key] = value
            with self.assertRaises(ValueError):
                chat.validate_intent(candidate)


if __name__ == '__main__':
    unittest.main()
