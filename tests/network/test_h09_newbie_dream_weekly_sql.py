"""Accepted c472 Dream clears through disposable modern-newbie SQL fixtures.

Battle reports are synthetic opcode-132 payloads submitted through the
existing in-process BattleEndpoint. The fixture is temporary and does not
launch a client or touch a formal save.
"""
from copy import deepcopy
from importlib import import_module
from itertools import count
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from tests.network.test_h09_newbie_v3_sql import (
    _ModernSqlFixture,
    _modern_factory_namespace,
    _NOW,
    _QA_DIR,
)
from v5_server.business import h08_weekly_mode_rules as weekly
from v5_server.business import h09_newbie_v3_events as newbie_events


class NewbieDreamWeeklySqlTests(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(
            dir=_QA_DIR, prefix="newbie-dream-weekly-",
        )
        self.addCleanup(temporary.cleanup)
        output_dir = Path(temporary.name) / "fixture"
        output_dir.mkdir()
        namespace = _modern_factory_namespace(output_dir, _NOW)
        self.addCleanup(
            setattr, namespace["auth"], "NOW", namespace["previous_auth_now"],
        )
        self.fx = _ModernSqlFixture(namespace)
        self.addCleanup(self.fx.close)
        self.fx.open()

        dream_sql = import_module("tests.network.test_h09_dream_normal_sql")
        self.dream = dream_sql.DreamNormalSqlTests(methodName="runTest")
        self.dream.fx = self.fx
        self.dream._battle_ids = count(2 ** 40)
        self.dream._attach_battle_runtime()

    def _capture_weekly_facts(self):
        facts = {"dream": {}, "boss": {}}
        original = newbie_events.weekly_clear_increments

        def capture(transaction, before, after, before_values):
            increments = original(transaction, before, after, before_values)
            kind = transaction.get("kind")
            if kind == "weekly_dream_normal_complete":
                facts["dream"][transaction["request"]["battle_id"]] = deepcopy(increments)
            elif kind == "weekly_boss_complete":
                key = (transaction["target_id"], transaction["timestamp"])
                facts["boss"][key] = deepcopy(increments)
            return increments

        return facts, patch.object(
            newbie_events, "weekly_clear_increments", side_effect=capture,
        )

    def _task_rows(self):
        return self.fx.state_summary()["role_tasks"]

    def _save_normal_team(self, area, heroes):
        self.dream._select(area)
        state = self.dream._normal_state()
        group = state["rosters"][str(area)][0]
        response, frames, _request = self.dream._call(45110, {
            "group_id": group,
            "heroes_cfg": heroes,
        })
        self.assertEqual(response["result"], 0)
        self.assertIn(45111, [row.command for row in frames])
        return group

    def _complete_normal(self, group, ordinal, heroes, outcome):
        stage_id = self.dream._stage(group, ordinal)
        session, _entry_frames = self.dream._enter(stage_id, heroes)
        peer_key, peer = self.dream._udp_ready(session)
        self.dream._udp_report(
            session,
            key=peer_key,
            peer=peer,
            outcome=outcome,
            elapsed_ms=120_000,
            dead_count=0,
        )
        response, frames = self.dream._settle(session)
        return session, response, frames

    def _complete_twisted_boss(self, advance, heroes, excluded_bosses=()):
        response, frames, _request = self.dream._call(45202, {"select": advance})
        self.assertEqual(response["result"], 0)
        provider = self.dream._notification(
            frames, 45101, self.fx.plan._codec, "p45_pb.sc_45101",
        )
        self.assertEqual(provider["advance_id"], advance)
        boss_id = next(
            row["id"] for row in provider["boss_list"]
            if row["id"] not in excluded_bosses
        )
        affixes = list(weekly.ALL_BOSS_RULES[boss_id]["affix_pool"][:1])
        selected, selected_frames, _request = self.dream._call(45104, {
            "id": boss_id,
            "affix_index_list": affixes,
            "time_index_list": [],
            "diffculty_index": 4,
        })
        self.assertEqual(selected["result"], 0)
        self.assertIn(45105, [row.command for row in selected_frames])

        stage_id = weekly.ALL_BOSS_RULES[boss_id]["stage_id"]
        common = self.dream._common(stage_id, heroes, mode_type=100)
        common["index"] = boss_id
        entered, entry_frames, _request = self.dream._call(54030, {
            "common_info": common,
            "is_restarted_battle": 0,
        })
        self.assertEqual(entered["result"], 0)
        self.assertTrue({54031, 54003, 54007} <= {row.command for row in entry_frames})
        session = self.fx.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(session.mode, "dream_reconstruction")
        self.assertEqual(session.selection_snapshot.advance_id, advance)
        self.assertEqual(session.selection_snapshot.difficulty_index, 4)

        peer_key, peer = self.dream._udp_ready(session)
        self.dream._udp_report(
            session, key=peer_key, peer=peer, outcome=1,
            elapsed_ms=43_000, dead_count=0,
        )
        settled, settlement_frames = self.dream._settle(session)
        self.assertEqual(settled["result"], 0)
        transaction = self.fx.plan._settings_store.snapshot()["role_transactions"][-1]
        self.assertEqual(transaction["kind"], "weekly_boss_complete")
        self.assertEqual(transaction["request"]["diffculty_index"], 4)
        return boss_id, transaction, settlement_frames

    def test_normal_clear_c472_progress_failure_retry_and_cold_restore(self):
        heroes = self.dream._owned_heroes()
        initial = self._task_rows()
        self.assertIn(160210, initial)
        self.assertEqual(initial[160210]["progress"], 0)
        self.assertEqual(initial[160210]["complete_flag"], 0)

        facts, capture = self._capture_weekly_facts()
        with capture:
            group3 = self._save_normal_team(3, heroes)

            failed, failed_response, failed_frames = self._complete_normal(
                group3, 1, heroes, outcome=3,
            )
            self.assertEqual(failed_response["result"], 0)
            self.assertNotIn(28007, [row.command for row in failed_frames])
            self.assertEqual(facts["dream"][failed.battle_id], {})
            self.assertEqual(self._task_rows()[160210]["progress"], 0)

            entry, win_response, win_frames = self._complete_normal(
                group3, 1, heroes, outcome=1,
            )
            self.assertEqual(win_response["result"], 0)
            self.assertIn(28007, [row.command for row in win_frames])
            self.assertEqual(facts["dream"][entry.battle_id], {160210: 1})
            progress = self.dream._notification(
                win_frames, 28007, self.fx.plan._codec, "p28_pb.sc_28007",
            )["progress_list"]
            progress_by_id = {row["id"]: row for row in progress}
            self.assertEqual(progress_by_id[160210]["progress"], 1)
            self.assertEqual(self._task_rows()[160210]["progress"], 1)
            self.assertEqual(self._task_rows()[160210]["complete_flag"], 0)

            retry_response, retry_frames = self.dream._settle(entry)
            self.assertEqual(retry_response["result"], 0)
            self.assertNotIn(28007, [row.command for row in retry_frames])
            after_retry = self.fx.state_summary()
            self.assertEqual(after_retry["role_tasks"][160210]["progress"], 1)

            # These two accepted settlements exercise the exact difficulty bands
            # and the native "layer and above" area thresholds. This generated
            # account is below the advanced task unlock level, so their fact maps
            # are asserted directly while the main type-603 row above verifies
            # task notification and persistence end to end.
            group3 = self._save_normal_team(3, heroes)
            stage3, response3, _frames3 = self._complete_normal(
                group3, 2, heroes, outcome=1,
            )
            self.assertEqual(response3["result"], 0)
            self.assertEqual(facts["dream"][stage3.battle_id], {
                172134: 1, 172135: 1, 172136: 1,
            })

            group4 = self._save_normal_team(4, heroes)
            stage5, response5, _frames5 = self._complete_normal(
                group4, 4, heroes, outcome=1,
            )
            self.assertEqual(response5["result"], 0)
            self.assertEqual(facts["dream"][stage5.battle_id], {
                172194: 1, 172195: 1, 172274: 1, 172275: 1,
            })

        stable = self.fx.state_summary()
        self.dream._cold()
        restored = self.fx.state_summary()
        self.assertEqual(restored, stable)
        self.assertEqual(restored["role_tasks"][160210]["progress"], 1)
        self.assertEqual(restored["role_tasks"], restored["published_tasks"])

    def test_twisted_boss_clear_uses_accepted_advance_and_exact_difficulty(self):
        heroes = self.dream._owned_heroes()
        facts, capture = self._capture_weekly_facts()
        boss_ids = []
        with capture:
            boss101, tx101, _frames101 = self._complete_twisted_boss(
                101, heroes,
            )
            boss_ids.append(boss101)
            key101 = (tx101["target_id"], tx101["timestamp"])
            self.assertEqual(facts["boss"][key101], {
                172276: 1, 172277: 1,
            })

            boss102, tx102, _frames102 = self._complete_twisted_boss(
                102, heroes, excluded_bosses=boss_ids,
            )
            self.assertNotEqual(boss102, boss101)
            key102 = (tx102["target_id"], tx102["timestamp"])
            self.assertEqual(facts["boss"][key102], {
                172276: 1, 172277: 1,
                172278: 1, 172279: 1, 172280: 1,
            })

