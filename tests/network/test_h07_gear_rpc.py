from __future__ import annotations

from copy import deepcopy
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, Path(__file__).parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from test_h07_role_collection_rpc import _RoleCollectionRpcHarness, _SCHEMA_PATH, _PICTURES
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


class PendingBusinessRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_known_pending_operations_do_not_mutate_or_disconnect(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = _RoleCollectionRpcHarness(Path(temporary.name) / 'settings.json', self.codec)
        self.addCleanup(harness.plan._settings_store.close)
        before = deepcopy(harness.plan._settings_store.snapshot())
        before_raw = harness.plan._settings_store._path.read_bytes()
        operations = ((67002, {'mimir_id': 1, 'skill_id': 1}), (67010, {'mimir_id': 1}))
        for index, (command, request) in enumerate(operations, 1):
            _request, replies = harness.request(
                command, index, harness.connection._highest_server_index, request,
            )
            self.assertEqual([f.command for f in replies], [command + 1])
            response = self.codec.decode(f'p{command // 1000}_pb.sc_{command + 1}', replies[0].body)
            self.assertEqual(response, {'result': 2})
            self.assertEqual(harness.connection._state, 'initialized')
            self.assertEqual(harness.plan._settings_store.snapshot(), before)
            self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_raw)
        _request, replies = harness.request(
            52014, len(operations) + 1, harness.connection._highest_server_index,
            {'id': _PICTURES[0], 'type': 6},
        )
        self.assertEqual(self.codec.decode('p52_pb.sc_52015', replies[-1].body)['result'], 0)
        self.assertEqual(harness.plan._settings_store.snapshot()['revision'], before['revision'] + 1)

    def test_pending_business_rejection_still_enforces_request_order(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = _RoleCollectionRpcHarness(Path(temporary.name) / 'settings.json', self.codec)
        self.addCleanup(harness.plan._settings_store.close)
        request = {"mimir_id": 1, "skill_id": 1}
        harness.request(67002, 1, 0, request)
        with self.assertRaises(InitializationError):
            harness.request(67002, 1, harness.connection._highest_server_index, request)


class GearAtomicRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _plan(self, path, extra_values=None):
        from test_h07_task_reward_rpc import _TaskRewardPlan, _values, _row
        from v5_server.business.h07_account_snapshot import OwnAccountPlan
        from v5_server.business.h07_settings_store import SettingsStore
        from v5_server.business.h07_gear_rpc import allowed_targets
        values = _values()
        hero = values[14009]['hero_info_list'][0]
        hero_id = hero['hero_base_info']['id']
        self.assertEqual(hero_id, 1095)
        hero['hero_base_info']['weapon'] = {'exp': 0, 'breakthrough': 0, 'servant_uid': 101}
        values[46011] = {'servant_list': [
            {'uid': 101, 'id': 2420001, 'stage': 1, 'is_locked': 0},
            {'uid': 201, 'id': 2520009, 'stage': 1, 'is_locked': 0},
            {'uid': 301, 'id': 2350001, 'stage': 1, 'is_locked': 0},
        ]}
        values[15009] = {'currency_list': [{'id': 2, 'num': 10000}]}
        values[17009] = {'material_list': [{'id': 41201, 'num': 40}]}
        values[28001]['assignment_list'] += [_row(81006, 0), _row(6013, 0)]
        if extra_values is not None:
            for command, provider in extra_values.items():
                values[command] = deepcopy(provider)
        plan = _TaskRewardPlan(path.with_name(path.stem + '-fixture-only.json'), self.codec, values)
        plan._settings_store.close()
        allowed = deepcopy(plan._settings_store._allowed_role_targets)
        allowed.update(allowed_targets(values))
        plan._settings_store = SettingsStore(
            path, binding=plan._settings_binding, allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
            allowed_role_targets=allowed, allowed_role_item_ids={1, 41201},
            enable_daily_sign=True, allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True, allowed_seven_day_reward_ids=set(), allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )
        plan._base_balances = {row['id']: row['num']
                               for command, field in ((15009, 'currency_list'), (17009, 'material_list'))
                               for row in values[command][field]}
        plan._base_sources = {row['id']: command
                              for command, field in ((15009, 'currency_list'), (17009, 'material_list'))
                              for row in values[command][field]}
        plan._role_projection = OwnAccountPlan._role_projection.__get__(plan)
        self.addCleanup(plan._settings_store.close)
        return plan

    def _connection(self, plan):
        from test_h07_role_collection_rpc import _FakeBaseConnection
        from v5_server.business.h07_account_snapshot import OwnAccountConnection
        connection = OwnAccountConnection(plan, _FakeBaseConnection(), 'game')
        connection._state = 'initialized'
        return connection

    def _send(self, connection, command, values):
        frame = ClientFrame(command, connection._last_request_index + 1,
            connection._highest_server_index,
            self.codec.encode(f'p{command // 1000}_pb.cs_{command}', values), 8)
        replies = connection._handle_extension_rpc(frame)
        result = self.codec.decode(f'p{command // 1000}_pb.sc_{command + 1}', replies[-1].body)
        return result, replies

    def test_multi_chess_push_is_diagnostic_only_and_ordered_rpc_cold_restores(self):
        from v5_server.business.h09_warchess_rules import MULTI_BATTLES

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / 'formation-push.json'
        from test_h07_formations import _fixture as formation_fixture
        initial_provider = formation_fixture()[0][63005]
        plan = self._plan(path, {63005: initial_provider})
        connection = self._connection(plan)
        point, stages = next(iter(MULTI_BATTLES.items()))
        _chapter, x, z = point
        request = {
            'team_type': 105,
            'cont_team': {'cont_id': 0, 'teams': [{
                'team_index': index,
                'hero_list': [{'hero_id': 1095, 'hero_type': 1}],
                'cooperate_unique_skill_id': 0,
                'mimir_info': {'mimir_id': 0, 'chip_list': [], 'hero_id': 0,
                               'hero_chip_list': []},
            } for index, _stage in enumerate(stages, 1)]},
            'data': {'chess_data_info_1': [{'cont_id': 0, 'x': x, 'z': z}],
                     'chess_data_info_2': []},
        }
        standard_body = self.codec.encode('p63_pb.cs_63006', request)
        initial_settings = plan._settings_store.snapshot()
        initial_bytes = plan._settings_store._path.read_bytes()
        initial_provider = deepcopy(plan._values[63005])
        initial_sequence = (connection._last_request_index, connection._last_ack,
                            connection._highest_server_index, connection._next_server_index)

        malformed = ClientFrame(63006, 0, connection._highest_server_index, b'\xff', 8)
        self.assertEqual(connection._handle_extension_rpc(malformed), ())
        self.assertEqual(connection.events[-1].code, 'formation_push_payload_unrecognized')
        for _ in range(2):
            pushed = ClientFrame(63006, 0, connection._highest_server_index, standard_body, 8)
            self.assertEqual(connection._handle_extension_rpc(pushed), ())
            self.assertEqual(connection.events[-1].code,
                             'formation_push_standard_shape_unsupported')
        self.assertEqual(connection._state, 'initialized')
        self.assertEqual((connection._last_request_index, connection._highest_server_index,
                          connection._next_server_index),
                         (initial_sequence[0], initial_sequence[2], initial_sequence[3]))
        self.assertEqual(connection._auxiliary_push_count, 3)
        self.assertEqual(plan._settings_store.snapshot(), initial_settings)
        self.assertEqual(plan._settings_store._path.read_bytes(), initial_bytes)
        self.assertEqual(plan._values[63005], initial_provider)

        result, replies = self._send(connection, 63006, request)
        self.assertEqual(result, {'result': 0})
        self.assertEqual([frame.command for frame in replies], [63007])
        self.assertEqual(replies[0].index, 1)
        committed = plan._settings_store._path.read_bytes()
        transaction = plan._settings_store.snapshot()['role_transactions'][-1]
        self.assertEqual(transaction['kind'], 'formation_multi_chess')
        self.assertEqual(transaction['request'], request)
        self.assertEqual(self._send(connection, 63006, request)[0], {'result': 0})
        self.assertEqual(plan._settings_store._path.read_bytes(), committed)

        plan._settings_store.close()
        reopened = self._plan(path, {63005: initial_provider})
        settings = reopened._settings_store.snapshot()
        self.assertEqual(settings['role_transactions'][-1], transaction)
        overlays = {}
        reopened._role_projection(
            reopened._now(), settings, reopened._base_balances, reopened._base_sources,
            provider_overlays=overlays, provider_commands={63005},
        )
        chess = next(row for row in overlays[63005]['chess_teams_info_list']
                     if row['team_type'] == 105)
        self.assertEqual(chess['cont_teams'], [request['cont_team']])
        self.assertEqual(chess['data']['chess_data_info_1'],
                         request['data']['chess_data_info_1'])

    def test_normal_guide_finish_is_result_only_cas_with_warm_cold_idempotence(self):
        from v5_server.business import h08_normal_guides as normal_guides

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        provider_ids = [900, 13, *range(10_000, 14_093)]
        self.assertEqual(len(provider_ids), 4095)
        self.assertEqual(len(set(provider_ids)), 4095)
        extra = {
            12011: {"mod_guide_list": provider_ids},
            12111: {"mod_guide_list": [3001]},
        }
        path = Path(temporary.name) / "normal-guides.json"
        plan = self._plan(path, extra)
        connection = self._connection(plan)
        values_before = deepcopy(plan._values)
        balances_before = dict(plan._base_balances)
        sources_before = dict(plan._base_sources)
        store_before = plan._settings_store.snapshot()
        bytes_before = plan._settings_store._path.read_bytes()

        self.assertIsNone(normal_guides.make_transaction(
            12012, {"mod_guide_id": True}, plan._now(),
        ))
        # Protobuf uint32 encodes bool true as the same wire value as integer 1.
        for guide_id in (0, 999_999, 1):
            result, replies = self._send(
                connection, 12012, {"mod_guide_id": guide_id},
            )
            self.assertEqual(result, {"result": 2})
            self.assertEqual([frame.command for frame in replies], [12013])
            self.assertEqual(connection.events[-1].code, "local_gear_rejected")
            self.assertEqual(connection._state, "initialized")
            self.assertEqual(plan._settings_store.snapshot(), store_before)
            self.assertEqual(plan._settings_store._path.read_bytes(), bytes_before)

        accepted, replies = self._send(
            connection, 12012, {"mod_guide_id": 70},
        )
        self.assertEqual(accepted, {"result": 0})
        self.assertEqual([frame.command for frame in replies], [12013])
        self.assertEqual(connection.events[-1].code, "normal_guide_finished")
        state = plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(len(state["role_transactions"]), 1)
        self.assertEqual(state["role_transactions"][0]["kind"], "normal_guide_finish")
        self.assertEqual(state["role_transactions"][0]["items"], [])

        overlays = {}
        own, balances, sources, rewards = plan._role_projection(
            plan._now(), state, plan._base_balances, plan._base_sources,
            provider_overlays=overlays, provider_commands={12011, 12111},
        )
        self.assertEqual(own, values_before[14009])
        self.assertEqual(balances, balances_before)
        self.assertEqual(sources, sources_before)
        self.assertEqual(rewards, [[]])
        self.assertEqual(overlays[12011]["mod_guide_list"], [*provider_ids, 70])
        self.assertEqual(overlays.get(12111, values_before[12111]), values_before[12111])
        for command in (12011, 12111, 28001, 12009, 23009, 14009):
            if command in values_before:
                self.assertEqual(plan._values[command], values_before[command])

        persisted = plan._settings_store._path.read_bytes()
        repeated, replies = self._send(
            connection, 12012, {"mod_guide_id": 70},
        )
        self.assertEqual(repeated, {"result": 0})
        self.assertEqual([frame.command for frame in replies], [12013])
        self.assertEqual(connection.events[-1].code, "normal_guide_finished")
        self.assertEqual(plan._settings_store.snapshot(), state)
        self.assertEqual(plan._settings_store._path.read_bytes(), persisted)
        self.assertEqual(connection._state, "initialized")

        plan._settings_store.close()
        cold = self._plan(path, extra)
        self.addCleanup(cold._settings_store.close)
        cold_connection = self._connection(cold)
        cold_overlays = {}
        cold._role_projection(
            cold._now(), cold._settings_store.snapshot(), cold._base_balances,
            cold._base_sources, provider_overlays=cold_overlays,
            provider_commands={12011, 12111},
        )
        self.assertEqual(cold_overlays[12011]["mod_guide_list"], [*provider_ids, 70])
        repeated_cold, replies = self._send(
            cold_connection, 12012, {"mod_guide_id": 70},
        )
        self.assertEqual(repeated_cold, {"result": 0})
        self.assertEqual([frame.command for frame in replies], [12013])
        self.assertEqual(cold_connection.events[-1].code, "normal_guide_finished")
        self.assertEqual(cold._settings_store.snapshot(), state)
        self.assertEqual(cold_connection._state, "initialized")

    def test_normal_guide_provider_limit_error_keeps_connection_open(self):
        full_provider_ids = [70, *range(10_000, 14_095)]
        self.assertEqual(len(full_provider_ids), 4096)
        self.assertEqual(len(set(full_provider_ids)), 4096)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        extra = {
            12011: {"mod_guide_list": full_provider_ids},
            12111: {"mod_guide_list": [3001]},
        }
        plan = self._plan(Path(temporary.name) / "normal-guides-limit.json", extra)
        self.addCleanup(plan._settings_store.close)
        connection = self._connection(plan)
        before = plan._settings_store.snapshot()
        before_bytes = plan._settings_store._path.read_bytes()

        rejected, replies = self._send(
            connection, 12012, {"mod_guide_id": 101},
        )
        self.assertEqual(rejected, {"result": 2})
        self.assertEqual([frame.command for frame in replies], [12013])
        self.assertEqual(connection.events[-1].code, "local_gear_rejected")
        self.assertEqual(connection._state, "initialized")
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(plan._settings_store._path.read_bytes(), before_bytes)

        repeated, replies = self._send(
            connection, 12012, {"mod_guide_id": 70},
        )
        self.assertEqual(repeated, {"result": 0})
        self.assertEqual([frame.command for frame in replies], [12013])
        self.assertEqual(connection.events[-1].code, "normal_guide_finished")
        self.assertEqual(plan._settings_store.snapshot(), before)
        self.assertEqual(plan._settings_store._path.read_bytes(), before_bytes)
        self.assertEqual(connection._state, "initialized")

    def test_shared_replay_matches_detached_replay_across_domains(self):
        from test_h07_equipment_enchant import _fixture
        from test_h07_station import _values as station_values, _queue
        from test_h07_role_collection_rpc import _NOW
        from v5_server.business import h07_gear_rpc as gear
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        extra, _own, _balance, _sources = _fixture()
        extra.pop(14009)
        station = station_values(anchor=_NOW-100,
            queue=[_queue(10001,10001,4,start=_NOW-15000)])
        extra[67001], extra[10503] = station[67001], station[10503]
        extra[15009] = {'currency_list':[
            {'id':2,'num':1000000}, *station[15009]['currency_list']]}
        extra[17009] = {'material_list':[
            {'id':item,'num':100} for item in (40601,40602,40603,40604,40701,41201)]}
        operations = (
            (13044, {'equip_id':7001,'enchant_slot_id':1}),
            (13028, {'equip_id':7001,'enchant_slot_id':1,'pool_id':1,'lock_type':0}),
            (13016, {'equip_id':7001,'is_lock':0}),
            (13030, {'equip_id':7001,'enchant_slot_id':1,'confirm':True,'preview_index':1}),
            (46020, {'hero_id':1095,'servant_id':201}),
            (46012, {'refined_type':1,'uid':201}),
            (67006, {'area_id':10001}),
            (67004, {'area_id':10001,'mimir_id':10001,'hour_time':4}),
        )
        def detached(values, projectors):
            result = dict(values)
            for projector in projectors.values():
                projector.render_into(result)
            return result
        def detached_preview(method):
            def call(projector, *args, **kwargs):
                return method(projector, *args, **dict(kwargs, shared=False))
            return call
        results=[]
        for mode in ('reference','shared'):
            with ExitStack() as stack:
                if mode=='reference':
                    stack.enter_context(patch.object(gear,'replay_provider_values',detached))
                    for module in gear.modules():
                        for name in ('preview','_preview'):
                            method = getattr(module.Projector,name,None)
                            if method is not None:
                                stack.enter_context(patch.object(module.Projector,name,detached_preview(method)))
                stack.enter_context(patch('secrets.token_hex',return_value='01'*16))
                path=Path(temporary.name)/(mode+'.json')
                plan=self._plan(path,extra)
                connection=self._connection(plan)
                seed_before=deepcopy(plan._seed)
                replies=[]
                for command,request in operations:
                    response,frames=self._send(connection,command,request)
                    self.assertEqual(response['result'],0,(mode,command))
                    replies.append([(f.command,f.index,f.server_index,f.body) for f in frames])
                overlays={}
                projected=plan._role_projection(plan._now(),plan._settings_store.snapshot(),
                    plan._base_balances,plan._base_sources,provider_overlays=overlays)
                self.assertEqual(plan._seed,seed_before)
                results.append((replies,path.read_bytes(),projected,overlays))
        self.assertEqual(results[0],results[1])

    def test_servant_wear_lock_refine_reopen_and_task_gold_are_consistent(self):
        from v5_server.business.h07_task_rewards import project_task_state
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / 'settings.json'
        plan = self._plan(path)
        connection = self._connection(plan)
        for command, request in ((46020, {'hero_id': 1095, 'servant_id': 201}),
                                 (46014, {'uid': 201, 'is_lock': 1}),
                                 (46012, {'refined_type': 1, 'uid': 201})):
            response, replies = self._send(connection, command, request)
            self.assertEqual(response, {'result': 0})
            self.assertNotIn(14007, [frame.command for frame in replies])
        state = plan._settings_store.snapshot()
        self.assertEqual(state['revision'], 3)
        overlays = {}
        own, balances, _sources, _rewards = plan._role_projection(
            plan._now(), state, plan._base_balances, plan._base_sources, provider_overlays=overlays)
        self.assertEqual(own['hero_info_list'][0]['hero_base_info']['weapon']['servant_uid'], 201)
        row = next(r for r in overlays[46011]['servant_list'] if r['uid'] == 201)
        self.assertEqual((row['stage'], row['is_locked']), (2, 1))
        self.assertEqual(balances, {2: 8000, 41201: 10})
        values = {r['command']: r['values'] for r in plan._seed['records']}
        tasks = project_task_state(values, state, plan._now())
        self.assertEqual(tasks.tasks[81006]['progress'], 2000)
        self.assertEqual(tasks.tasks[6013]['progress'], 0)
        committed = path.read_bytes()
        self.assertEqual(self._send(connection, 46014, {'uid': 201, 'is_lock': 1})[0], {'result': 0})
        self.assertEqual(self._send(connection, 46020, {'hero_id': 1095, 'servant_id': 201})[0], {'result': 0})
        self.assertEqual(path.read_bytes(), committed)
        self.assertEqual(self._send(connection, 46020, {'hero_id': 1095, 'servant_id': 301})[0], {'result': 2})
        self.assertEqual(path.read_bytes(), committed)
        plan._settings_store.close()
        reopened = self._plan(path)
        after_overlays = {}
        after = reopened._role_projection(reopened._now(), reopened._settings_store.snapshot(),
            reopened._base_balances, reopened._base_sources, provider_overlays=after_overlays)
        self.assertEqual(after[0], own)
        self.assertEqual(after[1], balances)
        self.assertEqual(after_overlays, overlays)

    def test_duplicate_servant_consumes_one_donor_and_reopens_without_recharging(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / 'duplicate.json'
        extra = {46011: {'servant_list': [
            {'uid': 101, 'id': 2420001, 'stage': 1, 'is_locked': 0},
            {'uid': 301, 'id': 2350001, 'stage': 1, 'is_locked': 0},
            {'uid': 302, 'id': 2350001, 'stage': 1, 'is_locked': 0}]}}
        plan = self._plan(path, extra)
        connection = self._connection(plan)
        response, frames = self._send(connection, 46012, {'refined_type': 0, 'uid': 301, 'cost_uid': 302})
        self.assertEqual(response, {'result': 0})
        deleted = self.codec.decode('p17_pb.sc_17023', next(f.body for f in frames if f.command == 17023))
        self.assertEqual(deleted['weapon_list'], [{'uid': 302, 'item': {'id': 2350001, 'num': 0}}])
        self.assertEqual(plan._settings_store.snapshot()['revision'], 1)
        committed = path.read_bytes()
        self.assertEqual(self._send(connection, 46012, {'refined_type': 0, 'uid': 301, 'cost_uid': 302})[0], {'result': 2})
        self.assertEqual(path.read_bytes(), committed)
        before_overlays = {}
        before = plan._role_projection(plan._now(), plan._settings_store.snapshot(), plan._base_balances,
                                       plan._base_sources, provider_overlays=before_overlays)
        plan._settings_store.close()
        reopened = self._plan(path, extra)
        after_overlays = {}
        after = reopened._role_projection(reopened._now(), reopened._settings_store.snapshot(), reopened._base_balances,
                                          reopened._base_sources, provider_overlays=after_overlays)
        self.assertEqual((before, before_overlays), (after, after_overlays))

    def test_chip_ack_cost_duplicate_business_reject_and_reopen(self):
        from v5_server.business import h07_chips as chips
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / 'chips.json'
        extra = {50001: {field: [] for field in chips._FIELDS.values()},
                 15009: {'currency_list': [{'id': 2, 'num': 10000}, {'id': 47, 'num': 10000}]}}
        from test_h07_task_reward_rpc import _values
        chip = next(key for key, row in chips.rules.CHIPS.items() if row[0] == 3 and row[4])
        hero_id = chips.rules.CHIPS[chip][1]
        extra[14009] = _values()[14009]
        # Keep the harness's original weapon relation and add another owned hero.
        extra[14009]['hero_info_list'][0]['hero_base_info']['weapon'] = {
            'exp': 0, 'breakthrough': 0, 'servant_uid': 101}
        extra[14009]['hero_info_list'].append({'unlock': 1, 'hero_base_info': {
            'id': hero_id, 'level': 90, 'star': 600,
            'weapon': {'exp': 0, 'breakthrough': 0, 'servant_uid': 0}}})
        price = chips.rules.CHIPS[chip][4][0][1]
        plan = self._plan(path, extra)
        connection = self._connection(plan)
        seed = deepcopy(plan._seed)
        result, frames = self._send(connection, 50002, {'id': chip})
        self.assertEqual(result, {'result': 0})
        self.assertNotIn(50001, [f.command for f in frames])
        self.assertEqual(frames[-1].command, 50003)
        inventory = self.codec.decode('p17_pb.sc_17023', next(f.body for f in frames if f.command == 17023))
        self.assertIn({'id': 47, 'num': 10000-price}, inventory['normal_items'])
        self.assertEqual(plan._settings_store.snapshot()['revision'], 1)
        committed = path.read_bytes()
        result, frames = self._send(connection, 50002, {'id': chip})
        self.assertEqual(result, {'result': 0})
        self.assertEqual([f.command for f in frames], [50003])
        self.assertEqual(path.read_bytes(), committed)
        unsupported = next(key for key, row in chips.rules.CHIPS.items() if row[3]
                           and chips.rules.CONDITIONS[row[3]][0] not in chips.rules.POLICY['supported_conditions'])
        self.assertEqual(self._send(connection, 50002, {'id': unsupported})[0], {'result': 2})
        self.assertEqual(connection._state, 'initialized')
        self.assertEqual(path.read_bytes(), committed)
        self.assertEqual(plan._seed, seed)
        plan._settings_store.close()
        reopened = self._plan(path, extra)
        overlays = {}
        own, balances, _, _ = reopened._role_projection(reopened._now(), reopened._settings_store.snapshot(),
            reopened._base_balances, reopened._base_sources, provider_overlays=overlays)
        self.assertIn(chip, overlays[50001]['unlock_hero_chip'])
        self.assertEqual(balances[47], 10000-price)

    def test_equipment_one_key_donor_break_refund_delete_and_reopen(self):
        from test_h07_equipment import _HIGH_LEVEL, _prefab
        from v5_server.business import h07_equipment_rules as rules
        thresholds = rules.EXP_THRESHOLDS[5]
        donor_prefab = _prefab(lambda row: row['star'] == 4)
        donor_exp = 50 + rules.BASE_EXP_BY_STAR[4]
        need = thresholds[40]-thresholds[39]
        materials = (need+50-donor_exp)//50
        self.assertEqual(materials*50+donor_exp,need+50)
        extra = {13009: {'equip_list': [
            {'equip_id':7001,'prefab_id':_HIGH_LEVEL,'exp':thresholds[39],
             'hero_id':0,'is_lock':False,'now_break_level':3,'race':3,'enchant_slot_list':[]},
            {'equip_id':7002,'prefab_id':donor_prefab,'exp':50,
             'hero_id':0,'is_lock':False,'now_break_level':0,'enchant_slot_list':[]}], 'is_init':0},
            15009: {'currency_list':[{'id':2,'num':1000000}]},
            17009: {'material_list':[{'id':item,'num':1000} for item in (40501,40502,40503,40504,40801,40802,40803)]},
            12009: {'user_level':100}}
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name)/'donor-break.json'
        plan = self._plan(path,extra)
        connection = self._connection(plan)
        request = {'equip_id':7001,'equip_list':[7002],'mat_list':[{'id':40801,'num':materials}],
                   'target_level':41,'break_times':1}
        result,frames = self._send(connection,13058,request)
        self.assertEqual(result,{'result':0,'mat_list':[{'id':40801,'num':1}]})
        deleted = self.codec.decode('p17_pb.sc_17023',next(f.body for f in frames if f.command==17023))
        self.assertEqual(deleted['equip_list'],[{'equip_id':7002,'prefab_id':donor_prefab,'num':0}])
        overlays={}
        before = plan._role_projection(plan._now(),plan._settings_store.snapshot(),plan._base_balances,
                                       plan._base_sources,provider_overlays=overlays)
        self.assertEqual(before[1][2],1000000-need-2000)
        self.assertEqual(before[1][40504],994)
        self.assertEqual(before[1][40801],1000-materials+1)
        self.assertEqual(overlays[13009]['equip_list'][0]['now_break_level'],4)
        self.assertEqual(overlays[13009]['equip_list'][0]['exp'],thresholds[40])
        committed=path.read_bytes()
        self.assertEqual(self._send(connection,13058,request)[0],{'result':2})
        self.assertEqual(path.read_bytes(),committed)
        plan._settings_store.close()
        reopened=self._plan(path,extra)
        reopened_overlays={}
        after=reopened._role_projection(reopened._now(),reopened._settings_store.snapshot(),reopened._base_balances,
                                        reopened._base_sources,provider_overlays=reopened_overlays)
        self.assertEqual((before,overlays),(after,reopened_overlays))

    def test_chip_slot_install_replace_remove_and_reopen_are_atomic(self):
        from v5_server.business import h07_chips as chips
        from test_h07_task_reward_rpc import _values
        extra = {50001: {field: [] for field in chips._FIELDS.values()}}
        extra[50001]['unlock_hero_chip'] = [128401,128402]
        extra[14009] = _values()[14009]
        extra[14009]['hero_info_list'][0]['hero_base_info']['weapon'] = {
            'exp':0,'breakthrough':0,'servant_uid':101}
        extra[14009]['hero_info_list'].append({'unlock':1,'hero_base_info': {
            'id':1284,'level':90,'star':600,'weapon':{'exp':0,'breakthrough':0,'servant_uid':0}}})
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name)/'chip-install.json'
        plan = self._plan(path,extra)
        connection = self._connection(plan)
        seed = deepcopy(plan._seed)
        def project():
            overlays={}
            state=plan._role_projection(plan._now(),plan._settings_store.snapshot(),plan._base_balances,
                                       plan._base_sources,provider_overlays=overlays)
            return state,overlays
        before,_ = project()
        for chip in (128401,128402):
            request={'hero_id':1284,'slot_id':1,'secondary':chip}
            result,frames=self._send(connection,50018,request)
            self.assertEqual(result,{'result':0})
            self.assertEqual([f.command for f in frames],[50019])
            state,overlays=project()
            self.assertEqual(overlays[50001]['hero_chip_state'],[{'hero_id':1284,'secondary':[chip]}])
            self.assertEqual(state[:3],before[:3])
            committed=path.read_bytes()
            self.assertEqual(self._send(connection,50018,request)[0],{'result':0})
            self.assertEqual(path.read_bytes(),committed)
        for request in ({'hero_id':1284,'slot_id':2,'secondary':128401},
                        {'hero_id':1284,'slot_id':1,'secondary':128403},
                        {'hero_id':1285,'slot_id':1,'secondary':128401}):
            self.assertEqual(self._send(connection,50018,request)[0],{'result':2})
            self.assertEqual(connection._state,'initialized')
            self.assertEqual(path.read_bytes(),committed)
        before_reopen=project()
        plan._settings_store.close()
        plan=self._plan(path,extra)
        connection=self._connection(plan)
        self.assertEqual(project(),before_reopen)
        request={'hero_id':1284,'slot_id':1,'secondary':0}
        self.assertEqual(self._send(connection,50018,request)[0],{'result':0})
        self.assertFalse([chip for row in project()[1][50001].get('hero_chip_state',[])
                          if row['hero_id']==1284 for chip in row.get('secondary',[]) if chip])
        committed=path.read_bytes()
        self.assertEqual(self._send(connection,50018,request)[0],{'result':0})
        self.assertEqual(path.read_bytes(),committed)
        self.assertEqual(plan._seed,seed)

    def test_equipment_refund_ack_matches_inventory_and_empty_refund_stays_empty(self):
        from test_h07_equipment import _HIGH_LEVEL
        from v5_server.business import h07_equipment_rules as rules
        cap_exp = rules.EXP_THRESHOLDS[5][9]
        extra = {13009: {'equip_list': [
            {'equip_id':7001,'prefab_id':_HIGH_LEVEL,'exp':cap_exp-50,
             'hero_id':0,'is_lock':False,'now_break_level':0,'race':3,'enchant_slot_list':[]},
            {'equip_id':7002,'prefab_id':_HIGH_LEVEL,'exp':0,
             'hero_id':0,'is_lock':False,'now_break_level':0,'race':3,'enchant_slot_list':[]}], 'is_init':0},
            15009: {'currency_list':[{'id':2,'num':1000000}]},
            17009: {'material_list':[{'id':item,'num':1000} for item in (40801,40802,40803)]}}
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name)/'refund.json'
        plan = self._plan(path,extra)
        connection = self._connection(plan)
        request = {'equip_id':7001,'equip_list':[], 'mat_list':[{'id':40803,'num':1}]}
        result,frames = self._send(connection,13014,request)
        self.assertEqual(result,{'result':0,'mat_list':[{'id':40801,'num':1},{'id':40802,'num':4}]})
        inventory = self.codec.decode('p17_pb.sc_17023',next(f.body for f in frames if f.command==17023))
        amounts = {row['id']:row['num'] for row in inventory['normal_items']}
        self.assertEqual((amounts[40801],amounts[40802],amounts[40803]), (1001,1004,999))
        self.assertEqual(plan._settings_store.snapshot()['revision'],1)
        committed=path.read_bytes()
        self.assertEqual(self._send(connection,13014,request)[0],{'result':2})
        self.assertEqual(path.read_bytes(),committed)
        result,_frames = self._send(connection,13014,{
            'equip_id':7002,'equip_list':[], 'mat_list':[{'id':40801,'num':1}]})
        # Empty repeated fields are omitted by protobuf; no stale reward leaks.
        self.assertEqual(result,{'result':0})
        before = plan._role_projection(plan._now(),plan._settings_store.snapshot(),plan._base_balances,plan._base_sources)
        plan._settings_store.close()
        reopened=self._plan(path,extra)
        after=reopened._role_projection(reopened._now(),reopened._settings_store.snapshot(),reopened._base_balances,reopened._base_sources)
        self.assertEqual(before,after)

    def test_encoding_or_store_io_failure_never_commits_or_masks_success(self):
        from v5_server.business.h07_settings_store import SettingsStoreError
        from v5_server.network.codec import CodecError
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / 'settings.json'
        plan = self._plan(path)
        connection = self._connection(plan)
        original = path.read_bytes()
        encode = self.codec.encode
        def fail_ack(message, values):
            if message == 'p46_pb.sc_46015':
                raise CodecError('synthetic response error')
            return encode(message, values)
        with patch.object(self.codec, 'encode', side_effect=fail_ack):
            with self.assertRaises(InitializationError):
                self._send(connection, 46014, {'uid': 201, 'is_lock': 1})
        self.assertEqual(path.read_bytes(), original)
        connection = self._connection(plan)
        with patch.object(plan._settings_store, 'commit_role_transaction',
                          side_effect=SettingsStoreError('settings-store-write-failed')):
            with self.assertRaises(InitializationError):
                self._send(connection, 46014, {'uid': 201, 'is_lock': 1})
        self.assertEqual(path.read_bytes(), original)
        connection = self._connection(plan)
        with patch.object(plan._settings_store, 'commit_role_transaction',
                          side_effect=SettingsStoreError('settings-store-role-revision-conflict')):
            self.assertEqual(self._send(connection, 46014, {'uid': 201, 'is_lock': 1})[0], {'result': 2})
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(connection._state, 'initialized')

    def test_station_finish_pushes_absolute_inventory_state_and_reopens_without_double_reward(self):
        from test_h07_role_collection_rpc import _NOW
        from test_h07_station import _values as station_values, _queue
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / 'station-settings.json'
        extra = station_values(anchor=_NOW - 100,
            queue=[_queue(10001, 10001, 4, start=_NOW - 15000),
                   _queue(10002, 10002, 4, start=_NOW - 15000)])
        extra.pop(14009)
        plan = self._plan(path, extra)
        connection = self._connection(plan)
        for area_id in (10001, 10002):
            response, frames = self._send(connection, 67006, {'area_id': area_id})
            self.assertEqual(response['result'], 0)
            commands = [frame.command for frame in frames]
            self.assertLess(commands.index(17023), commands.index(67001))
            self.assertEqual(commands[-1], 67007)
        settings = plan._settings_store.snapshot()
        overlays = {}
        before = plan._role_projection(plan._now(), settings, plan._base_balances,
                                       plan._base_sources, provider_overlays=overlays)
        self.assertEqual(overlays[67001]['daily_time'], 2)
        self.assertEqual(overlays[67001]['weekly_time'], 1)
        self.assertEqual(overlays[67001]['explore_queue'], [])
        saved = path.read_bytes()
        self.assertEqual(self._send(connection, 67006, {'area_id': 10001})[0], {'result': 2})
        self.assertEqual(path.read_bytes(), saved)
        self.assertEqual(connection._state, 'initialized')
        self.assertEqual(self._send(connection, 67004, {'area_id':10001, 'mimir_id':10001, 'hour_time':4})[0], {'result':0})
        dispatched = path.read_bytes()
        self.assertEqual(self._send(connection, 67006, {'area_id':10001})[0], {'result':2})
        self.assertEqual(path.read_bytes(), dispatched)
        plan._settings_store.close()
        reopened = self._plan(path, extra)
        after_overlays = {}
        after = reopened._role_projection(reopened._now(), reopened._settings_store.snapshot(),
            reopened._base_balances, reopened._base_sources, provider_overlays=after_overlays)
        self.assertEqual(after[1], before[1])
        self.assertEqual(after_overlays[67001]['daily_time'], 2)
        self.assertEqual(after_overlays[67001]['weekly_time'], 1)
        self.assertEqual(len(after_overlays[67001]['explore_queue']), 1)

    def test_enchant_growth_interleave_keeps_both_updates_and_survives_reopen(self):
        from test_h07_equipment_enchant import _fixture
        from v5_server.business import h07_equipment_rules as equip_rules
        values, _own, _balances, _sources = _fixture()
        material_ids = (40501, 40502, 40503, 40504, 40601, 40602, 40603, 40604, 40701, 40801, 40802, 40803, 41201)
        values.pop(14009)
        values[15009] = {'currency_list':[{'id':2,'num':1000000}]}
        values[17009] = {'material_list':[{'id':item,'num':1000} for item in material_ids]}
        values[12009] = {'user_level':100}
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / 'enchant-settings.json'
        plan = self._plan(path, values)
        connection = self._connection(plan)
        self.assertEqual(self._send(connection, 13044, {'equip_id':7001,'enchant_slot_id':1})[0], {'result':0})
        response, frames = self._send(connection, 13028, {'equip_id':7001,'enchant_slot_id':1,'pool_id':3,'lock_type':1})
        self.assertEqual(response['result'], 0)
        effect = response['enchant_preview']['effect_list']
        self.assertEqual(effect[0], {'id':1,'level':1})
        self.assertEqual(self._send(connection, 13016, {'equip_id':7001,'is_lock':0})[0], {'result':0})
        self.assertEqual(self._send(connection, 13030, {'equip_id':7001,'enchant_slot_id':1,'confirm':True,'preview_index':1})[0], {'result':0})
        self.assertEqual(self._send(connection, 13060, {'equip_id':7001,'enchant_slot_id':1,'seq':1,'id':1})[0], {'result':0})
        row = values[13009]['equip_list'][0]
        config = equip_rules.PREFABS[row['prefab_id']]
        target = 41
        needed = equip_rules.EXP_THRESHOLDS[config['star']][target-1] - row['exp']
        self.assertEqual(needed % 50, 0)
        self.assertEqual(self._send(connection, 13058, {'equip_id':7001,'equip_list':[],
            'mat_list':[{'id':40801,'num':needed//50}], 'target_level':target,'break_times':1})[0], {'result':0})
        state = plan._settings_store.snapshot()
        overlays = {}
        before = plan._role_projection(plan._now(), state, plan._base_balances,
                                       plan._base_sources, provider_overlays=overlays)
        final = overlays[13009]['equip_list'][0]
        self.assertEqual(before[1][40603], 995)  # Locked pool fee replaces the ordinary pool fee.
        self.assertEqual(final['exp'], equip_rules.EXP_THRESHOLDS[config['star']][40])
        self.assertEqual(final['enchant_slot_list'][0]['effect_list'][0], {'id':1,'level':2})
        self.assertFalse(final['is_lock'])
        saved = path.read_bytes()
        plan._settings_store.close()
        reopened = self._plan(path, values)
        after_overlays = {}
        after = reopened._role_projection(reopened._now(), reopened._settings_store.snapshot(),
            reopened._base_balances, reopened._base_sources, provider_overlays=after_overlays)
        self.assertEqual(after, before)
        self.assertEqual(after_overlays, overlays)
        self.assertEqual(path.read_bytes(), saved)


if __name__ == '__main__':
    unittest.main()
