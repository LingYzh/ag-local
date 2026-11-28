"""PT condition-401 mainline task facts, windows, and legacy SQLite recovery."""
from copy import deepcopy
from unittest import TestCase

from v5_server.business import h08_story_replay as chapters
from v5_server.business import h08_story_rules as chapter_rules
from v5_server.business import h09_pt_scroll as pt
from v5_server.business import h09_pt_scroll_rules as rules


_NOW = 1_800_000_000
_AID = 242431
_STAGE = 1031900
_TASK = 202916
_END = _NOW + 86_400


def _activity_provider(activity_id=_AID, *, start=_NOW - 600, end=_END, state=1):
    children = rules.ACTIVITY_WINDOWS[activity_id]["sub_activity_list"]
    rows = [{"activity_id": activity_id, "start_time": start, "stop_time": end,
             "state": state, "sub_activity_id_list": list(children)}]
    rows.extend({"activity_id": child, "start_time": start, "stop_time": end,
                 "state": state} for child in children)
    return {"activity_list": rows}


def _mainline_clear(stage_id=_STAGE, battle_id=51, now=_NOW):
    prerequisites = (set(chapter_rules.MAINLINE_STAGES[stage_id]["prerequisites"])
                     | set(chapter_rules.MAINLINE_CHAPTER_PREREQUISITES.get(stage_id, ())))
    values = {
        12009: {"user_level": 80},
        24009: {"user_chapter_list": [
            {"id": stage, "clear_times": 1, "star_list": [1, 1, 1]}
            for stage in sorted(prerequisites)
        ]},
    }
    clear = chapters.make_mainline_transaction(values, stage_id, battle_id, 1, 1000, 0, now)
    if clear is None:
        raise AssertionError(f"could not build accepted mainline clear for {stage_id}")
    return clear


class PtScrollMainlineTests(TestCase):
    def test_all_30_condition_401_rows_bind_to_mainline_targets(self):
        configured = {
            task_id: row for task_id, row in rules.TASK_ROWS.items()
            if row.get("condition") == 401
        }
        self.assertEqual(len(configured), 30)
        self.assertEqual(set(pt.MAINLINE_TASK_STAGE_IDS), {
            row["additional_parameter"][0] for row in configured.values()
        })
        self.assertIn("exact configured mainline stage", rules.RULES_DOCUMENT["task_events"]["401"])
        self.assertEqual(pt.RULES_SHA256, "e970b789a01ec9ead5c5b006649e7f1d34cca2208ce826ee90b9eea4d4727ab2")
        for task_id, row in configured.items():
            stage_id = row["additional_parameter"][0]
            with self.subTest(task_id=task_id):
                self.assertIn(stage_id, chapter_rules.MAINLINE_STAGES)
                catalog_id = next(
                    aid for aid, catalog in rules.CATALOG.items()
                    if catalog["task_activity_id"] == row["activity_id"]
                )
                self.assertIn(task_id, pt._MAINLINE_TASKS_BY_STAGE[stage_id][catalog_id])

    def test_accepted_clear_advances_open_window_claims_once_and_survives_restore(self):
        provider = _activity_provider()
        values = {11001: provider}
        clear = _mainline_clear()
        events = pt.make_mainline_transactions(clear, values)
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["kind"], pt.MAINLINE_CLEAR_KIND)
        self.assertEqual((event["target_id"], event["request"]["activity_id"]), (_STAGE, _AID))
        pt.validate_mainline_predecessors(clear, None, event)

        owner = pt.Projector(values)
        progressed, _own, _cost, _refund = owner.preview(event, {}, values)
        row = progressed._provider["activities"][str(_AID)]
        self.assertEqual(row["task_progress"][_TASK], 1)
        self.assertEqual(row["window_end"], _END)

        request = {"activity_id": _AID, "times": 0, "assignment_id_list": [_TASK]}
        claim = pt.make_transaction(76154, request, _NOW + 1, row)
        claimed, _own, _cost, _refund = progressed.preview(claim, {}, values)
        claimed_row = claimed._provider["activities"][str(_AID)]
        self.assertIn(_TASK, claimed_row["claimed_task_ids"])
        with self.assertRaisesRegex(ValueError, "task-not-claimable"):
            claimed.preview(claim, {}, values)

        cold = pt.Projector({pt.PROVIDER_COMMAND: deepcopy(claimed._provider)})
        cold_row = cold._provider["activities"][str(_AID)]
        self.assertEqual(cold_row["task_progress"][_TASK], 1)
        self.assertIn(_TASK, cold_row["claimed_task_ids"])
        self.assertEqual(cold_row["window_end"], _END)

    def test_event_requires_the_real_stage_battle_and_open_activity_window(self):
        clear = _mainline_clear()
        values = {11001: _activity_provider()}
        event = pt.make_mainline_transactions(clear, values)[0]

        invalid_battle = deepcopy(clear)
        invalid_battle["request"]["battle_id"] += 1
        with self.assertRaisesRegex(ValueError, "mainline-clear-pair-invalid"):
            pt.validate_mainline_pair(invalid_battle, event)

        closed = {11001: _activity_provider(state=0)}
        expired = {11001: _activity_provider(start=_NOW - 10, end=_NOW)}
        self.assertEqual(pt.make_mainline_transactions(clear, closed), [])
        self.assertEqual(pt.make_mainline_transactions(clear, expired), [])

        owner = pt.Projector(values)
        progressed, _own, _cost, _refund = owner.preview(event, {}, values)
        row = progressed._provider["activities"][str(_AID)]
        claim = pt.make_transaction(
            76154, {"activity_id": _AID, "times": 0, "assignment_id_list": [_TASK]},
            _NOW + 1, row,
        )
        expired_claim = dict(claim, timestamp=_END)
        with self.assertRaisesRegex(ValueError, "activity-closed"):
            progressed.preview(expired_claim, {}, values)

    def test_legacy_native_frames_restore_task_window_and_claim_marker(self):
        provider = _activity_provider()
        native = [
            {"command": pt.PROVIDER_COMMAND, "values": {
                "activity_id": _AID, "index": 1, "up_select": 0,
                "clear_times": 2, "clear_stage_list": [],
            }},
            {"command": 28001, "values": {"assignment_list": [
                {"id": _TASK, "progress": 1, "complete_flag": 1,
                 "expired_timestamp": _END},
            ]}},
        ]
        context = pt.seed_context(native, provider)
        restored = pt.Projector({pt.SEED_KEY: context, 11001: provider})
        row = restored._provider["activities"][str(_AID)]
        self.assertEqual(row["window_end"], _END)
        self.assertEqual(row["clear_times"], 2)
        self.assertEqual(row["task_progress"][_TASK], 1)
        self.assertIn(_TASK, row["claimed_task_ids"])

    def test_expired_window_clear_is_not_reissued_in_a_later_activity_window(self):
        current_end = _END + 86_400
        current_provider = _activity_provider(end=current_end)
        context = pt.seed_context([], current_provider, [{
            "activity_id": _AID, "window_start": _NOW - 600,
            "window_end": _END, "stage_ids": [_STAGE],
        }])
        owner = pt.Projector({pt.SEED_KEY: context, 11001: current_provider})
        login = pt.make_login_transaction(
            _AID, (_NOW + 3 * 3600) // 86400, _NOW, current_end)
        recovered, _own, _cost, _refund = owner.preview(login, {}, {
            pt.SEED_KEY: context, 11001: current_provider,
        })
        row = recovered._provider["activities"][str(_AID)]
        self.assertEqual(row["task_progress"].get(_TASK, 0), 0)
        self.assertEqual(row["window_end"], current_end)

    def test_active_window_backfill_uses_shared_owner_and_ignores_prior_task_rows(self):
        provider = _activity_provider()
        native = [
            {"command": pt.PROVIDER_COMMAND, "values": {
                "activity_id": _AID, "index": 1, "up_select": 0,
                "clear_times": 0, "clear_stage_list": [],
            }},
            {"command": 28001, "values": {"assignment_list": [
                {"id": _TASK, "progress": 0, "complete_flag": 0,
                 "expired_timestamp": _END},
            ]}},
        ]
        context = pt.seed_context(native, provider, [{
            "activity_id": _AID, "window_start": _NOW - 600,
            "window_end": _END, "stage_ids": [_STAGE],
        }])
        owner = pt.Projector({pt.SEED_KEY: context, 11001: provider})
        login = pt.make_login_transaction(_AID, (_NOW + 3 * 3600) // 86400, _NOW, _END)
        recovered, _own, _cost, _refund = owner.preview(login, {}, {
            pt.SEED_KEY: context, 11001: provider,
        })
        row = recovered._provider["activities"][str(_AID)]
        self.assertEqual(row["task_progress"][_TASK], 1)

        notifications = pt.state_notifications(owner._provider, recovered._provider, _AID,
                                               provider["activity_list"], _NOW)
        task_notice = next(fields for command, _message, fields in notifications if command == 28007)
        self.assertEqual(next(task for task in task_notice["progress_list"]
                              if task["id"] == _TASK)["progress"], 1)

        claim = pt.make_transaction(76154, {
            "activity_id": _AID, "times": 0, "assignment_id_list": [_TASK],
        }, _NOW + 1, row)
        claimed, _own, _cost, _refund = recovered.preview(claim, {}, {
            pt.SEED_KEY: context, 11001: provider,
        })
        self.assertIn(_TASK, claimed._provider["activities"][str(_AID)]["claimed_task_ids"])

    def test_legacy_sqlite_same_day_cold_login_recovers_and_claims_once(self):
        from tests.network.test_h09_rogueteam_run_sql import _borrow_policy10_fixture

        fx = _borrow_policy10_fixture(self)
        activity_id = rules.LOCAL_ACTIVITY_ID
        task_activity = rules.CATALOG[activity_id]['task_activity_id']
        stage_id = 1030007
        prior_stage = deepcopy(pt._MAINLINE_TASKS_BY_STAGE.get(stage_id, {}))
        tasks = rules.TASKS_BY_ACTIVITY[task_activity]
        had_task = _TASK in tasks
        original_task = rules.TASK_ROWS[_TASK]
        synthetic_task = deepcopy(original_task)
        synthetic_task['activity_id'] = task_activity
        synthetic_task['reward'] = [[1, 1]]
        rules.TASK_ROWS[_TASK] = synthetic_task
        tasks[_TASK] = synthetic_task
        pt._MAINLINE_TASKS_BY_STAGE.setdefault(stage_id, {})[activity_id] = (_TASK,)

        def restore_catalog_patch():
            if not had_task:
                tasks.pop(_TASK, None)
            rules.TASK_ROWS[_TASK] = original_task
            if prior_stage:
                pt._MAINLINE_TASKS_BY_STAGE[stage_id] = prior_stage
            else:
                pt._MAINLINE_TASKS_BY_STAGE.pop(stage_id, None)

        self.addCleanup(restore_catalog_patch)

        now = fx.auth.NOW
        settings = fx.plan._settings_store.snapshot()
        values = fx.plan._role_replay_values(settings, now)
        clear = chapters.make_mainline_transaction(values, stage_id, 2**40 + 9,
                                                   1, 1000, 0, now)
        self.assertIsNotNone(clear)
        self.assertFalse(any(row.get('kind') == pt.MAINLINE_CLEAR_KIND
                             for row in settings['role_transactions']))

        def append_old_clear(candidate):
            candidate['role_transactions'].append(clear)
            return True

        fx.plan._settings_store._commit(append_old_clear)
        old_owner = fx.plan._sqlite_runtime.role_state['gear_projectors'][pt.REPLAY_KEY]
        old_row = old_owner._provider['activities'][str(activity_id)]
        self.assertEqual(old_row['task_progress'].get(_TASK, 0), 0)
        self.assertEqual(old_row['day'], (now + 3 * 3600) // 86400)
        store = fx.plan._sqlite_runtime.store
        start, end = rules.local_window(now)
        history = store.snapshot()['role_transactions']
        clear_seq = next(index for index, row in enumerate(history, 1) if row == clear)
        self.assertEqual(store.query_mainline_clear_stages(
            [stage_id], start, end, observed_at=now - 1, before_seq=clear_seq + 1), [])
        self.assertEqual(store.query_mainline_clear_stages(
            [stage_id], start, end, observed_at=now, before_seq=clear_seq), [])
        self.assertEqual(store.query_mainline_clear_stages(
            [stage_id], start, end, observed_at=now, before_seq=clear_seq + 1), [stage_id])

        from v5_server.business.h09_sqlite_store import SQLiteStateStore
        readonly = SQLiteStateStore(store.path, binding=store.binding,
                                    save_id=store.save_id, readonly=True)
        try:
            self.assertEqual(readonly.query_mainline_clear_stages(
                [stage_id], start, end, observed_at=now,
                before_seq=clear_seq + 1), [stage_id])
        finally:
            readonly.close()

        fx.cold()
        login_tasks = [task for frame in fx.init_frames if frame.command == 28001
                       for task in fx.plan._codec.decode('p28_pb.sc_28001', frame.body)['assignment_list']
                       if task['id'] == _TASK]
        self.assertEqual(len(login_tasks), 1)
        self.assertEqual(login_tasks[0]['progress'], 1)
        self.assertEqual(login_tasks[0]['complete_flag'], 0)
        recovered_store = fx.plan._sqlite_runtime.store
        recovered_history = recovered_store.snapshot()['role_transactions']
        recovery_login_seq = max(index for index, row in enumerate(recovered_history, 1)
                                 if row.get('kind') == 'pt_scroll_login'
                                 and row['request']['activity_id'] == activity_id
                                 and row['request']['day'] == (now + 3 * 3600) // 86400)
        reads = recovered_store.metrics['history_rows_read']
        self.assertEqual(recovered_store.query_mainline_clear_stages(
            [stage_id], start, end, observed_at=now,
            before_seq=recovery_login_seq), [stage_id])
        self.assertEqual(recovered_store.metrics['history_rows_read'], reads)

        request = {'activity_id': activity_id, 'times': 0,
                   'assignment_id_list': [_TASK]}
        current_owner = fx.plan._sqlite_runtime.role_state['gear_projectors'][pt.REPLAY_KEY]
        current_row = current_owner._provider['activities'][str(activity_id)]
        direct = pt.make_transaction(76154, request, now, current_row)
        self.assertIsNotNone(direct)
        direct_values = fx.plan._role_replay_values(
            fx.plan._settings_store.snapshot(), now)
        current_owner.preview(direct, direct_values[14009], direct_values)
        first, frames, _ = fx.call(76154, request)
        self.assertEqual(first['result'], 0)
        self.assertIn(28007, [frame.command for frame in frames])
        after_claim_revision = fx.plan._sqlite_runtime.store.revision
        repeat, _frames, _ = fx.call(76154, request)
        self.assertNotEqual(repeat['result'], 0)
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, after_claim_revision)

        fx.cold()
        cold_tasks = [task for frame in fx.init_frames if frame.command == 28001
                      for task in fx.plan._codec.decode('p28_pb.sc_28001', frame.body)['assignment_list']
                      if task['id'] == _TASK]
        self.assertEqual(len(cold_tasks), 1)
        self.assertEqual((cold_tasks[0]['progress'], cold_tasks[0]['complete_flag']), (1, 1))
        before_repeat = fx.plan._sqlite_runtime.store.revision
        cold_repeat, _frames, _ = fx.call(76154, request)
        self.assertNotEqual(cold_repeat['result'], 0)
        self.assertEqual(fx.plan._sqlite_runtime.store.revision, before_repeat)


if __name__ == "__main__":
    import unittest

    unittest.main()
