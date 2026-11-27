"""Authenticated SP Hero battle, schedules and reward recovery on disposable SQLite."""
from copy import deepcopy
from hashlib import sha256
from itertools import count
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture
from v5_server.business.h08_battle_session import BattleSessions
from v5_server.business.h09_sphero_data import ACTIVITY_ID, STAGE_ID, STAGE_IDS, STORY_IDS, TRAIN_IDS, BOSS_IDS, TRIAL_ID
from v5_server.business.h09_sphero_projector import REPLAY_KEY
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_wire import AppFrame


def _v(value):
    out = bytearray()
    while value >= 0x80:
        out.append((value & 0x7f) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _vf(field, value):
    return _v(field << 3) + _v(value)


def _bf(field, value):
    return _v((field << 3) | 2) + _v(len(value)) + value


def _mode_report(session, outcome=1):
    nested = _vf(2, 120000) + _vf(3, 0)
    nested += _bf(14, _v(80) + _v(88)) + _bf(15, _v(1) + _v(1))
    nested += _vf(11, 1)
    return (_vf(1, session.battle_id) + _vf(2, session.player_id)
            + _vf(3, outcome) + _bf(4, nested))


class SpheroSliceSql(unittest.TestCase):
    def setUp(self):
        self.fx = _borrow_policy10_fixture(self)
        self._ids = count(2**40)
        self._attach()

    def _attach(self):
        self.fx.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.fx.game,
            id_factory=lambda: next(self._ids),
        )
        self.fx.plan._battle_udp_port = 32100
        self.endpoint = BattleEndpoint(self.fx.plan._battle_sessions)

    def _call(self, command, body):
        return self.fx.call(command, body)

    def _wallet(self):
        return deepcopy(self.fx._wallet_balances())

    def test_type66_udp_first_clear_duplicate_and_cold_ticket(self):
        session = self.fx.plan._battle_sessions
        selected, _, _ = self._call(83003, {"activity_id": ACTIVITY_ID,
            "schedule_info_list": [{"index": 1, "schedule_id": 2428401, "is_finish": False}]})
        self.assertEqual(selected, {"result": 0})
        common = {
            "type": 66, "activity_id": ACTIVITY_ID, "dest": STAGE_ID,
            "battle_times": 1, "battle_vs": 305, "index": 0,
            "cooperate_unique_skill_id": 0, "cooperate_unique_skill_level": 1,
            "hero_list": [{"hero_id": TRIAL_ID, "hero_type": 2}],
        }
        entry, entry_frames, _ = self._call(54030, {
            "common_info": common, "is_restarted_battle": 0,
        })
        self.assertEqual(entry, {"result": 0})
        self.assertEqual([row.command for row in entry_frames if row.command in (54031, 54003, 54007)],
                         [54031, 54003, 54007])
        lease = session.current()
        self.assertEqual((lease.mode, lease.stage_id, lease.hero_ids),
                         ("sphero", STAGE_ID, (TRIAL_ID,)))

        key = ("127.0.0.1", 44001)
        peer = SimpleNamespace(ready=False)
        self.endpoint._application(key, peer, AppFrame(1, 130,
            _vf(1, lease.player_id) + _vf(2, lease.battle_id), 0))
        raw_report = _mode_report(lease)
        first_report_frames = self.endpoint._application(key, peer,
            AppFrame(1, 132, raw_report, 1))
        replay_report_frames = self.endpoint._application(key, peer,
            AppFrame(1, 132, raw_report, 2))
        self.assertEqual([row.opcode for row in first_report_frames], [134, 135])
        self.assertEqual([row.opcode for row in replay_report_frames], [134, 135])
        self.assertEqual(lease.report.outcome, 1)

        before_wallet = self._wallet()
        settled, frames, _ = self._call(54032, {"battle_id": lease.battle_id})
        self.assertEqual(settled["result"], 0)
        self.assertEqual(settled["battle_result"]["dest"], STAGE_ID)
        self.assertEqual(settled["battle_result"]["all_drop_list"][0]["gain_list"],
                         [{"id": 53100, "num": 200}])
        self.assertEqual([row.command for row in frames if row.command == 17023], [17023])
        projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"][REPLAY_KEY]
        self.assertEqual(projector._story, [STAGE_ID])
        after_wallet = self._wallet()
        self.assertEqual(after_wallet[53100], before_wallet.get(53100, 0) + 200)
        settings = self.fx.plan._settings_store.snapshot()
        self.assertEqual(settings["role_transactions"][-1]["kind"], "sphero_battle_v1")
        role_count = len(settings["role_transactions"])

        frozen_wallet = self._wallet()
        duplicate, _, _ = self._call(54032, {"battle_id": lease.battle_id})
        self.assertEqual(duplicate["result"], 0)
        self.assertEqual(duplicate["battle_result"].get("all_drop_list", []), [])
        self.assertEqual(len(self.fx.plan._settings_store.snapshot()["role_transactions"]), role_count)
        self.assertEqual(self._wallet(), frozen_wallet)

        old_ticket = lease.battle_id
        self.fx.cold()
        self._attach()
        cold_projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"][REPLAY_KEY]
        self.assertEqual(cold_projector._story, [STAGE_ID])
        cold_wallet = self._wallet()
        cold_count = len(self.fx.plan._settings_store.snapshot()["role_transactions"])
        stale, _, _ = self._call(54032, {"battle_id": old_ticket})
        self.assertEqual(stale["result"], 2)
        self.assertEqual(self._wallet(), cold_wallet)
        self.assertEqual(len(self.fx.plan._settings_store.snapshot()["role_transactions"]), cold_count)

    def test_schedule_entrust_leisure_and_story_rpc_projection(self):
        from v5_server.business import h09_sphero_data as data
        from v5_server.business import h09_sphero_leisure_data as leisure
        from v5_server.business.h09_sphero_projector import REPLAY_KEY

        selected, _, _ = self._call(83003, {'activity_id': ACTIVITY_ID,
            'schedule_info_list': [
                {'index': 1, 'schedule_id': 2428406, 'is_finish': False},
                {'index': 2, 'schedule_id': 2428407, 'is_finish': False},
            ]})
        self.assertEqual(selected['result'], 0)
        bbq, _, _ = self._call(83022, {'stage_id': 2428601, 'grade_id': 5,
            'hero_id': 1284, 'result': 1})
        self.assertEqual(bbq['result'], 0)
        self.assertEqual(bbq['reward_list'], [{'id': 53100, 'num': 100},
                                               {'id': 54057, 'num': 4}])
        self.assertEqual(bbq['reward_recode'], 100)

        puzzle, _, _ = self._call(83024, {'stage_id': 2428701, 'result': 1,
            'auto_completed': 0, 'useseconds': 10})
        self.assertEqual(puzzle['result'], 0)
        self.assertEqual(puzzle['finished_list'], [2428701])
        self.assertEqual(puzzle['reward_list'], [{'id': 53100, 'num': 60},
                                                  {'id': 54057, 'num': 2}])
        puzzle_wallet = self._wallet()
        duplicate_puzzle, _, _ = self._call(83024, {'stage_id': 2428701, 'result': 1,
            'auto_completed': 0, 'useseconds': 12})
        self.assertEqual(duplicate_puzzle['result'], 0)
        self.assertEqual(self._wallet(), puzzle_wallet)

        story, _, _ = self._call(83126, {'activity_id': ACTIVITY_ID, 'story_id': 91001})
        self.assertEqual(story, {'result': 0})
        repeated_story, _, _ = self._call(83126, {'activity_id': ACTIVITY_ID, 'story_id': 91001})
        self.assertEqual(repeated_story, {'result': 0})

        pool, _, _ = self._call(83007, {'activity_id': ACTIVITY_ID})
        self.assertEqual(pool['result'], 0)
        self.assertEqual(len(pool['entrust_id_list']), 5)
        self.assertTrue(all(item in data.ENTRUSTS for item in pool['entrust_id_list']))
        balances = self._wallet()
        selected_id = next((item for item in pool['entrust_id_list']
            if all(balances.get(resource, 0) >= amount
                   for resource, amount in data.ENTRUSTS[item]['cost'])), None)
        self.assertIsNotNone(selected_id, 'fresh account cannot afford any offered entrust')
        dispatched, _, _ = self._call(83009, {'activity_id': ACTIVITY_ID,
            'index': 1, 'entrust_id': selected_id})
        self.assertEqual(dispatched['result'], 0)
        projector = self.fx.plan._sqlite_runtime.role_state['gear_projectors'][REPLAY_KEY]
        self.assertEqual(projector._entrusts[0]['entrust_id'], selected_id)
        accelerated, _, _ = self._call(83018, {'activity_id': ACTIVITY_ID,
            'index': 1, 'use_cnt': 1})
        self.assertEqual(accelerated['result'], 0)
        status, _, _ = self._call(83040, {'activity_id': ACTIVITY_ID})
        self.assertEqual(status['result'], 0)
        self.assertEqual(len(status['begin_entrust_list']), 1)
        self.fx.auth.NOW += 9 * 60 * 60
        claimed, _, _ = self._call(83013, {'activity_id': ACTIVITY_ID, 'index_list': [1]})
        self.assertEqual(claimed['result'], 0)
        self.assertEqual(claimed['reward_list'], [
            {'id': item, 'num': amount}
            for item, amount in data.ENTRUSTS[selected_id]['reward_list']])
        final = self.fx.plan._sqlite_runtime.role_state['gear_projectors'][REPLAY_KEY]
        self.assertEqual(final._entrusts, [])
        self.assertEqual(final._entrust_completed, 1)
        duplicate_claim, _, _ = self._call(83013, {'activity_id': ACTIVITY_ID,
            'index_list': [1]})
        self.assertEqual(duplicate_claim['result'], 2)
        wallet = self._wallet()
        self.fx.cold()
        self._attach()
        cold = self.fx.plan._sqlite_runtime.role_state['gear_projectors'][REPLAY_KEY]
        self.assertEqual(cold._puzzle_cleared, [2428701])
        self.assertEqual(cold._story_reads, [91001])
        self.assertEqual(cold._entrust_completed, 1)
        self.assertEqual(self._wallet(), wallet)

    def test_all_seventeen_static_stages_progress_and_cold_reopen(self):
        from v5_server.business import h09_sphero_data as data
        from v5_server.business.h09_sphero_projector import REPLAY_KEY

        def play(stage_id, *, outcome=1):
            common = {
                "type": 66, "activity_id": ACTIVITY_ID, "dest": stage_id,
                "battle_times": 1, "battle_vs": 305, "index": 0,
                "cooperate_unique_skill_id": 0, "cooperate_unique_skill_level": 1,
                "hero_list": [{"hero_id": TRIAL_ID, "hero_type": 2}],
            }
            entry, _, _ = self._call(54030, {
                "common_info": common, "is_restarted_battle": 0,
            })
            self.assertEqual(entry, {"result": 0}, stage_id)
            lease = self.fx.plan._battle_sessions.current()
            self.assertEqual(lease.stage_id, stage_id)
            peer_key = ("127.0.0.1", 45000 + stage_id % 1000)
            peer = SimpleNamespace(ready=False)
            self.endpoint._application(peer_key, peer, AppFrame(1, 130,
                _vf(1, lease.player_id) + _vf(2, lease.battle_id), 0))
            body = _mode_report(lease)
            if outcome != 1:
                body = _mode_report(lease, outcome=outcome)
            report_frames = self.endpoint._application(peer_key, peer,
                AppFrame(1, 132, body, 1))
            self.assertEqual([row.opcode for row in report_frames], [134, 135])
            settled, settle_frames, _ = self._call(54032, {"battle_id": lease.battle_id})
            self.assertEqual(settled["result"], 0, stage_id)
            return lease.battle_id, settled, [row.command for row in settle_frames]

        def select_story_schedule(index):
            result, _, _ = self._call(83003, {"activity_id": ACTIVITY_ID,
                "schedule_info_list": [{"index": index, "schedule_id": 2428401,
                                         "is_finish": False}]})
            self.assertEqual(result, {"result": 0})

        blocked, _, _ = self._call(54030, {
            "common_info": {"type": 66, "activity_id": ACTIVITY_ID,
                "dest": TRAIN_IDS[0], "battle_times": 1, "battle_vs": 305,
                "index": 0, "cooperate_unique_skill_id": 0,
                "cooperate_unique_skill_level": 1,
                "hero_list": [{"hero_id": TRIAL_ID, "hero_type": 2}]},
            "is_restarted_battle": 0,
        })
        self.assertEqual(blocked["result"], 2)
        last_ticket = None
        for offset, stage_id in enumerate(STORY_IDS):
            if offset in (0, 1, 2, 3):
                select_story_schedule(offset + 1)
            elif offset == 4:
                self.fx.auth.NOW += 86400
                select_story_schedule(1)
            else:
                select_story_schedule(2)
            before_wallet = self._wallet()
            if offset == 0:
                failed_ticket, failed, _ = play(stage_id, outcome=3)
                self.assertEqual(failed['battle_result']['dest'], stage_id)
                self.assertEqual(self._wallet(), before_wallet)
                self.assertEqual(self.fx.plan._sqlite_runtime.role_state['gear_projectors'][REPLAY_KEY]._story, [])
            last_ticket, result, _ = play(stage_id)
            self.assertEqual(result["battle_result"]["dest"], stage_id)
            if offset == 3:
                before_claim = self._wallet()
                claim, _, _ = self._call(83005, {'activity_id': ACTIVITY_ID})
                self.assertEqual(claim['result'], 0)
                self.assertEqual(claim['reward_list'], [{'id': 53100, 'num': 80}])
                claimed_wallet = self._wallet()
                self.assertEqual(claimed_wallet[53100], before_claim.get(53100, 0) + 80)
                duplicate, _, _ = self._call(83005, {'activity_id': ACTIVITY_ID})
                self.assertEqual(duplicate['result'], 2)
                self.assertEqual(self._wallet(), claimed_wallet)
        projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"][REPLAY_KEY]
        self.assertEqual(projector._story, list(STORY_IDS))
        self.assertEqual(self._wallet()[53100], 1280)
        self.fx.cold()
        self._attach()
        for group in (2, 3, 4):
            group_ids = [stage for stage in TRAIN_IDS if data.STAGES[stage]['sub_type'] == group]
            for offset, stage_id in enumerate(group_ids):
                if offset and offset % 4 == 0:
                    self.fx.auth.NOW += 86400
                last_ticket, result, frames = play(stage_id)
                if group == 2 and offset == 0:
                    self.assertIn(28007, frames)
                    claimed, claim_frames, _ = self._call(28010, {'id': 202811})
                    self.assertEqual(claimed['result'], 0)
                    self.assertIn(17023, [row.command for row in claim_frames])
        for offset, stage_id in enumerate(BOSS_IDS):
            if offset == 0:
                self.fx.auth.NOW += 86400
            last_ticket, _, _ = play(stage_id)
        from collections import Counter
        from v5_server.business.h08_item_grants import ITEM_RULES
        for offset in range(2, 18):
            if offset % 4 == 2:
                self.fx.auth.NOW += 86400
            stage_id = BOSS_IDS[offset % len(BOSS_IDS)]
            last_ticket, settled, _ = play(stage_id)
            duplicate, _, _ = self._call(54032, {'battle_id': last_ticket})
            self.assertEqual(duplicate['result'], 0)
            self.assertEqual(duplicate['battle_result'].get('all_drop_list', []), [])
            projector = self.fx.plan._sqlite_runtime.role_state['gear_projectors'][REPLAY_KEY]
            self.assertEqual(len(projector._pool_draws), offset + 1,
                             (offset, projector._day, projector._rewarded,
                              self.fx.auth.NOW))
        projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"][REPLAY_KEY]
        self.assertEqual(Counter(projector._pool_draws), Counter({pool_id: 3 for pool_id in data.BOSS_POOL}))
        equipment_owner = self.fx.plan._sqlite_runtime.role_state['gear_projectors'][13009]
        pool_item_ids = {row['reward'][0] for row in data.BOSS_POOL.values()}
        expected_prefabs = {ITEM_RULES[item]['prefab_id'] for item in pool_item_ids}
        equipment_rows = equipment_owner._provider['equip_list']
        self.assertEqual(sum(row['prefab_id'] in expected_prefabs for row in equipment_rows), 18)
        self.assertEqual(sorted(projector._story), list(STORY_IDS))
        self.assertEqual(sorted(projector._training_passed), sorted(TRAIN_IDS))
        self.assertEqual(projector._last_stage, BOSS_IDS[-1])
        self.fx.cold()
        self._attach()
        projector = self.fx.plan._sqlite_runtime.role_state["gear_projectors"][REPLAY_KEY]
        self.assertEqual(sorted(projector._story), list(STORY_IDS))
        self.assertEqual(sorted(projector._training_passed), sorted(TRAIN_IDS))
        before_wallet = self._wallet()
        before_count = len(self.fx.plan._settings_store.snapshot()["role_transactions"])
        stale, _, _ = self._call(54032, {"battle_id": last_ticket})
        self.assertEqual(stale["result"], 2)
        self.assertEqual(self._wallet(), before_wallet)
        self.assertEqual(len(self.fx.plan._settings_store.snapshot()["role_transactions"]), before_count)

    def _install_fixed_pc_source(self):
        """Persist a schema-conforming source specimen before generating the SQL copy."""
        now = self.fx.auth.NOW
        source = {
            83016: {
                'activity_id': ACTIVITY_ID,
                'begin_entrust_list': [{'index': 1, 'entrust_id': 2428401,
                                        'start_time': now - 3600}],
                'entrust_id_list': [2428401, 2428402, 2428401],
                'entrust_refresh_times': 2,
                'passed_chapter_level_list': list(STORY_IDS),
                'train_list': [], 'challenge_times': 1,
            },
            83017: {
                'activity_id': ACTIVITY_ID,
                'schedule_list': [{'index': 1, 'schedule_id': 2428401,
                                   'is_finish': False}],
            },
        }
        from v5_server.business import h07_account_snapshot as account
        original = account._build_fresh_save

        def builder(*args, **kwargs):
            built = original(*args, **kwargs)
            records = built['seed']['records']
            index = next(i for i, row in enumerate(records) if row['command'] == 17009)
            for command, values in reversed(source.items()):
                message = f'p83_pb.sc_{command}'
                records.insert(index, {'command': command, 'message': message, 'values': deepcopy(values)})
                built['plan']['items'].insert(index, {'command': command, 'provider': 'snapshot',
                                                     'message': message})
            clock = next(row for row in records if row['command'] == 10201)
            clock['values']['timestamp'] = now
            digest = sha256(account.fresh_encode(built['seed'])).hexdigest()
            built['navigation']['seed_sha256'] = built['navigation']['backhome_details']['seed_sha256'] = digest
            built['progression']['seed_sha256'] = digest
            return built

        stub = patch.object(account, '_build_fresh_save', builder)
        stub.start()
        self.addCleanup(stub.stop)
        self.fx = _borrow_policy10_fixture(self)
        self._attach()
        return source

    def test_fixed_pc_source_battle_retains_progress_entrust_and_cold_reopen(self):
        source = self._install_fixed_pc_source()
        original_order = [row['command'] for row in self.fx.plan._provider_records
                          if row['command'] not in (83016, 83017)]
        before_wallet = self._wallet()
        common = {'type': 66, 'activity_id': ACTIVITY_ID, 'dest': STAGE_ID,
            'battle_times': 1, 'battle_vs': 305, 'index': 0,
            'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 1,
            'hero_list': [{'hero_id': TRIAL_ID, 'hero_type': 2}]}
        entry, frames, _ = self._call(54030, {'common_info': common,
                                               'is_restarted_battle': 0})
        self.assertEqual(entry, {'result': 0})
        lease = self.fx.plan._battle_sessions.current()
        key = ('127.0.0.1', 44101)
        peer = SimpleNamespace(ready=False)
        self.endpoint._application(key, peer, AppFrame(1, 130,
            _vf(1, lease.player_id) + _vf(2, lease.battle_id), 0))
        self.endpoint._application(key, peer, AppFrame(1, 132, _mode_report(lease), 1))
        settled, settle_frames, _ = self._call(54032, {'battle_id': lease.battle_id})
        self.assertEqual(settled['result'], 0)
        state_frame = next(row for row in settle_frames if row.command == 83016)
        state = self.fx.plan._codec.decode('p83_pb.sc_83016', state_frame.body)
        self.assertEqual(state['begin_entrust_list'], source[83016]['begin_entrust_list'])
        self.assertEqual(state.get('entrust_id_list', []), source[83016]['entrust_id_list'], repr(state))
        self.assertEqual(state['entrust_refresh_times'], 2)
        self.assertEqual(state['passed_chapter_level_list'], list(STORY_IDS))
        self.assertEqual(self._wallet(), before_wallet, 'existing story progress must not pay a second clear reward')
        rows = [row['command'] for row in self.fx.plan._provider_records]
        self.assertEqual([row for row in rows if row not in (83016, 83017)], original_order)

        status, _, _ = self._call(83040, {'activity_id': ACTIVITY_ID})
        self.assertEqual(status['result'], 0)
        self.assertEqual(status['begin_entrust_list'], source[83016]['begin_entrust_list'])

        ticket = lease.battle_id
        self.fx.cold()
        self._attach()
        cold = self.fx.plan._sqlite_runtime.role_state['gear_projectors'][REPLAY_KEY]
        self.assertEqual(cold._story, list(STORY_IDS))
        self.assertEqual(cold._entrusts, source[83016]['begin_entrust_list'])
        self.assertEqual(cold._entrust_pool, source[83016]['entrust_id_list'])
        self.assertEqual(self._wallet(), before_wallet)
        count_before = len(self.fx.plan._settings_store.snapshot()['role_transactions'])
        stale, _, _ = self._call(54032, {'battle_id': ticket})
        self.assertEqual(stale['result'], 2)
        self.assertEqual(self._wallet(), before_wallet)
        self.assertEqual(len(self.fx.plan._settings_store.snapshot()['role_transactions']), count_before)

    def test_83011_cancel_is_independently_idempotence_checked(self):
        self._install_fixed_pc_source()
        before = self._wallet()
        response, frames, _ = self._call(83011, {'index': 1, 'activity_id': ACTIVITY_ID})
        self.assertEqual(response, {'result': 0})
        notification = self.fx.plan._codec.decode('p83_pb.sc_83012',
            next(row.body for row in frames if row.command == 83012))
        self.assertEqual(notification.get('begin_entrust_list', []), [])
        self.assertEqual(self._wallet(), before)
        repeated, _, _ = self._call(83011,
            {'index': 1, 'activity_id': ACTIVITY_ID})
        self.assertEqual(repeated['result'], 2)
        self.assertEqual(self._wallet(), before)

    def test_schedule_can_return_to_an_earlier_selection_without_claiming_a_reward(self):
        from v5_server.business import h09_sphero_data as data
        from v5_server.business.h09_sphero_projector import schedule_allowed
        available = [key for key in sorted(data.SCHEDULES) if schedule_allowed({}, key)]
        store = self.fx.plan._sqlite_runtime.store
        receipts = store._conn.execute("select count(*) from claim_receipts").fetchone()[0]
        before = store.revision
        wallet = self._wallet()
        for schedule_id in [available[0], available[1], available[0], available[0]]:
            response, _, _ = self._call(83003, {"activity_id": ACTIVITY_ID, "schedule_info_list":
                [{"index": 1, "schedule_id": schedule_id, "is_finish": False}]})
            self.assertEqual(response["result"], 0)
        self.fx.cold()
        store = self.fx.plan._sqlite_runtime.store
        self.assertEqual(store.revision, before + 3)
        self.assertEqual(store._conn.execute("select count(*) from claim_receipts").fetchone()[0], receipts)
        self.assertEqual(self._wallet(), wallet)
        record = next(frame for frame in self.fx.init_frames if frame.command == 83017)
        slots = self.fx.plan._codec.decode("p83_pb.sc_83017", record.body)["schedule_list"]
        self.assertEqual(slots, [{"index": 1, "schedule_id": available[0], "is_finish": False}])

    def test_unmodified_v13_login_advertises_exactly_one_activity_and_its_tasks(self):
        from v5_server.business import h07_account_snapshot as account
        from v5_server.business.h09_sphero_data import TASKS

        def build_modern(_preset, *args, **kwargs):
            return account.build_sqlite_fresh_save(*args, **kwargs)

        with patch.multiple(account, build_fresh_save=build_modern,
                            FRESH_POLICY=account.FRESH_POLICY_V13, FRESH_PRESET=account.FRESH_PRESET_V10):
            fx = _borrow_policy10_fixture(self)
        source = next(row['values']['activity_list'] for row in fx.plan._seed['records'] if row['command'] == 11001)
        original = [row['activity_id'] for row in source]
        for _ in range(2):
            frames = {row.command: row for row in fx.init_frames}
            activities = fx.plan._codec.decode('p11_pb.sc_11001', frames[11001].body)['activity_list']
            ids = [row['activity_id'] for row in activities]
            from v5_server.business.h09_sphero_data import ACTIVITY_ROWS
            for key, template, children in ACTIVITY_ROWS:
                self.assertEqual(ids.count(key), 1)
                record = activities[ids.index(key)]
                self.assertEqual((record['template'], record['theme']), (template, 24))
                self.assertEqual(record.get('sub_activity_id_list', []), list(children))
            self.assertEqual([key for key in ids if key in original], original)
            self.assertTrue({83016, 83017} <= frames.keys())
            tasks = fx.plan._codec.decode('p28_pb.sc_28001', frames[28001].body)['assignment_list']
            self.assertTrue(TASKS.keys() <= {row['id'] for row in tasks})
            fx.cold()


if __name__ == "__main__":
    unittest.main(verbosity=2)
