from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "network")]
from test_h08_prologue_rpc import _PrologueRpcHarness, _SCHEMA_PATH, _NOW
import test_h08_prologue_rpc as prologue_tests
from test_h08_seizure_battle import _common_info
from v5_server.business import h08_story_replay as chapters
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


def row(stage, clears=1):
    return {"id": stage, "clear_times": clears, "star_list": [1, 1, 1] if clears else [0, 0, 0]}


def providers(harness):
    values = harness.plan._provider_values(harness.plan._now())
    return {item[0]: deepcopy(value) for item, value in zip(harness.plan._items, values, strict=True)}


def balance(values, item_id):
    return next((entry["num"] for command, field in ((15009, "currency_list"), (17009, "material_list"))
                 for entry in values[command][field] if entry["id"] == item_id), 0)


class MainlineClearTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    @contextmanager
    def temporary(self):
        self._stores = []
        with tempfile.TemporaryDirectory() as directory:
            try:
                yield directory
            finally:
                for store in reversed(self._stores):
                    store.close()

    def harness(self, directory, rows, *, max_owned=False, owned_level=None, daily_tasks=False, cutscenes=False):
        rows = deepcopy(rows)
        if not rows or any(1030101 <= entry["id"] <= 1030199 for entry in rows):
            if not any(entry["id"] == 1030007 for entry in rows):
                rows.append(row(1030007))
        original = prologue_tests._prologue_values
        def fixture(*args, **kwargs):
            values = original(*args, **kwargs)
            if max_owned:
                from v5_server.business import h07_character_growth_rules as growth
                for hero in values[14009]["hero_info_list"]:
                    base = hero["hero_base_info"]
                    base["level"] = growth.HERO_LEVEL_MAX
                    base["exp"] = growth.HERO_LEVEL_EXP_SUM[-1]
                    base["break_level"] = max(growth.HERO_BREAK_RULES[growth.HERO_RULES[base["id"]]["race"]])
            if owned_level is not None:
                from v5_server.business import h07_character_growth_rules as growth
                for hero in values[14009]["hero_info_list"]:
                    base = hero["hero_base_info"]
                    base.update(level=owned_level, exp=growth.HERO_LEVEL_EXP_SUM[owned_level - 1], break_level=0)
            if daily_tasks:
                values[28001]["assignment_list"].extend([
                    {"id":task,"progress":0,"complete_flag":0,"expired_timestamp":0} for task in (6002,6004)
                ])
            return values
        original_store_init = prologue_tests.SettingsStore.__init__
        def store_init(store, path, **options):
            if cutscenes:
                options["allowed_stories"] = set(options.get("allowed_stories") or ()) | {
                    103000101,103010101,103010201,103010301,103010401,prologue_tests._NORMAL_STORY_ID}
            original_store_init(store, path, **options)
        with patch.object(prologue_tests, "_prologue_values", side_effect=fixture), patch.object(
                prologue_tests.SettingsStore, "__init__", new=store_init):
            harness = _PrologueRpcHarness(Path(directory) / "settings.json", self.codec, rows=rows,
                                          total_exp=100000, user_level=46)
        self._stores.append(harness.plan._settings_store)
        if cutscenes:
            prologue_tests._enable_cutscene_progression(harness)
        return harness

    def decode(self, command, frames):
        frame = next(frame for frame in frames if frame.command == command)
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def story(self, harness, stage):
        entered = self.decode(54035, harness.request(54034, {"stage_id": stage, "activity_id": 0}))
        self.assertEqual(entered["result"], 0)
        return harness.settle(entered["battle_id"]), entered["battle_id"]

    def test_story_first_clear_and_replay_reward_once_atomic_and_cold(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030102)])
            before = providers(harness)
            settled, battle_id = self.story(harness, 1030103)
            reply = self.decode(54033, settled)["battle_result"]
            self.assertEqual(reply["all_drop_list"][0]["gain_list"],
                [{"id": 1, "num": 50}, {"id": 2, "num": 1500},
                 {"id": 40102, "num": 2}, {"id": 40202, "num": 2}])
            after = providers(harness)
            self.assertEqual(balance(after, 1), balance(before, 1) + 50)
            self.assertEqual(balance(after, 4), balance(before, 4))
            self.assertEqual(after[23009], before[23009])
            state = harness.plan._settings_store.snapshot()
            self.assertEqual(state["role_transactions"][-1]["kind"], "chapter_mainline_clear")
            self.assertTrue(state["role_transactions"][-1]["request"]["first_clear"])
            harness.settle(battle_id)
            self.assertEqual(harness.plan._settings_store.snapshot(), state)
            repeated, _ = self.story(harness, 1030103)
            self.assertEqual(self.decode(54033, repeated)["battle_result"]["all_drop_list"][0].get("gain_list", []), [])
            repeated_values = providers(harness)
            self.assertEqual(repeated_values[15009], after[15009])
            self.assertEqual(repeated_values[17009], after[17009])
            path = harness.plan._settings_store._path
            harness.plan._settings_store.close()
            cold = self.harness(directory, [row(1030102)])
            self.assertEqual(providers(cold), repeated_values)
            self.assertEqual(path.read_bytes(), cold.plan._settings_store._path.read_bytes())

    def test_complete_story_chain_grants_unique_servant_once_and_reopens(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [])
            before = providers(harness)
            old_uids = {servant["uid"] for servant in before[46011]["servant_list"]}
            for stage in range(1030101, 1030105):
                frames, _battle_id = self.story(harness, stage)
                self.assertEqual(self.decode(54033, frames)["result"], 0)
                if stage == 1030101:
                    pushes = [self.codec.decode("p17_pb.sc_17023", frame.body)
                              for frame in frames if frame.command == 17023]
                    pushed = next(push["weapon_list"][0] for push in pushes if "weapon_list" in push)
                    self.assertEqual(pushed["item"], {"id": 2340001, "num": 1})
                    self.assertNotIn(pushed["uid"], old_uids)
                    acquired = next(servant for servant in providers(harness)[46011]["servant_list"]
                                    if servant["uid"] == pushed["uid"])
                    self.assertEqual((acquired["stage"], acquired["is_locked"]), (1, 0))
                    for lock in (1, 0, 1):
                        frames = harness.request(46014, {"uid": pushed["uid"], "is_lock": lock})
                        self.assertEqual(self.decode(46015, frames)["result"], 0)
            after = providers(harness)
            new = [servant for servant in after[46011]["servant_list"] if servant["uid"] not in old_uids]
            self.assertEqual(new, [{"uid": max(old_uids) + 1, "id": 2340001, "stage": 1, "is_locked": 1}])
            self.assertEqual(balance(after, 5), balance(before, 5) + 1)
            self.assertEqual(balance(after, 4), balance(before, 4))
            self.assertEqual(after[23009], before[23009])
            self.story(harness, 1030101)
            repeated = providers(harness)
            self.assertEqual(repeated[46011], after[46011])
            self.assertEqual(repeated[15009], after[15009])
            self.assertEqual(repeated[17009], after[17009])
            harness.plan._settings_store.close()
            cold = self.harness(directory, [])
            self.assertEqual(providers(cold), repeated)

    def test_story_prerequisite_uses_current_progress_and_encode_failure_does_not_commit(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030102)])
            failed = self.decode(54035, harness.request(54034, {"stage_id": 1030104}))
            self.assertEqual(failed["result"], 2)
            self.assertIsNone(harness.plan._battle_sessions.current())
            entered = self.decode(54035, harness.request(54034, {"stage_id": 1030103}))
            state = harness.plan._settings_store.snapshot()
            original = self.codec.encode
            def encode(message, values):
                if message == "p54_pb.sc_54033" and values.get("result") == 0:
                    raise CodecError("injected failure")
                return original(message, values)
            with patch.object(self.codec, "encode", side_effect=encode):
                self.assertEqual(self.decode(54033, harness.settle(entered["battle_id"]))["result"], 2)
            self.assertEqual(harness.plan._settings_store.snapshot(), state)
            self.assertFalse(harness.plan._battle_sessions.current().settled)
            self.assertEqual(self.decode(54033, harness.settle(entered["battle_id"]))["result"], 0)
            self.assertEqual(self.decode(54035, harness.request(54034, {"stage_id": 1030104}))["result"], 0)

    def test_chapter_unlock_requires_current_last_stage_clear(self):
        values = {24009: {"user_chapter_list": [row(1030102)]}}
        self.assertFalse(chapters.can_enter_battle(values, 1030101))
        self.assertFalse(chapters.can_enter_battle(values, 1030103))
        values[24009]["user_chapter_list"].append(row(1030007, 0))
        self.assertFalse(chapters.can_enter_battle(values, 1030101))
        values[24009]["user_chapter_list"][-1] = row(1030007)
        self.assertTrue(chapters.can_enter_battle(values, 1030101))
        self.assertTrue(chapters.can_enter_battle(values, 1030103))

    def test_unknown_hero_reward_branch_fails_before_issue_or_cost_but_cleared_replay_succeeds(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030006)])
            state, before = harness.plan._settings_store.snapshot(), providers(harness)
            self.assertEqual(self.decode(54031, harness.enter(1030007))["result"], 2)
            self.assertEqual(harness.plan._settings_store.snapshot(), state)
            self.assertEqual(providers(harness), before)
            self.assertIsNone(harness.plan._battle_sessions.current())
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030006), row(1030007)])
            self.assertEqual(self.decode(54031, harness.enter(1030007))["result"], 0)
            session = harness.plan._battle_sessions.current()
            harness.attach_report(session)
            before = providers(harness)
            result = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
            after = providers(harness)
            self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(before[15009], after[15009])
            self.assertEqual(before[23009], after[23009])

    def test_legacy_battle_history_golden_repeated_cost_and_exp_remain_unchanged(self):
        values = {24009: {"user_chapter_list": [row(1030002)]},
                  15009: {"last_fatigue_recover_time": 100}, 23009: {"total_exp": 100000}}
        projector = chapters.Projector(values)
        balances, sources = {4: 100}, {4: 15009}
        for battle_id in (10, 11):
            transaction = chapters.make_battle_transaction(1030003, battle_id, 1, 45000, 0, 101)
            projector.apply(transaction, {}, values, balances, sources)
            self.assertEqual(chapters.account_experience_reward(transaction), 20)
            self.assertEqual(chapters.task_progress(transaction, {}), {task: 10 for task in (6007,6009,71003,81005,81007,81008,100012)})
        self.assertEqual(balances, {4: 80})
        self.assertEqual(projector.render_into({})[24009]["user_chapter_list"],
                         [row(1030002), row(1030003, 2)])
        forged = deepcopy(transaction)
        forged["target_id"] = 1030007
        with self.assertRaises(ValueError):
            chapters.validate_intent(forged)

    def test_chapter_combat_owned_entry_first_repeat_and_quit_have_bounded_effects(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030103)], max_owned=True)
            common = _common_info(1030108)
            common.update(type=1, battle_times=1, battle_vs=305)
            before = providers(harness)
            for attempt in range(3):
                entered = harness.request(54030, {"common_info": common, "is_restarted_battle": 0})
                self.assertEqual(self.decode(54031, entered)["result"], 0)
                session = harness.plan._battle_sessions.current()
                harness.attach_report(session, outcome=3 if attempt == 0 else 1, elapsed_ms=125000 if attempt == 1 else 100000)
                result = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
                if attempt == 1:
                    self.assertEqual(result["star_list"][2]["need_progress"], 120)
                    self.assertEqual(result["star_list"][2]["is_achieve"], 0)
                    self.assertEqual(len(result["all_drop_list"][0]["gain_list"]), 4)
                else:
                    self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
            after = providers(harness)
            self.assertEqual(balance(after, 4), balance(before, 4) - 15)
            self.assertEqual(after[23009]["total_exp"], before[23009]["total_exp"] + 40)
            self.assertEqual(after[14009], before[14009])
            self.assertEqual(next(entry for entry in after[24009]["user_chapter_list"] if entry["id"] == 1030108), row(1030108, 2))

    def test_stage7_captured_max_transcended_branch_and_unknown_branches_are_atomic(self):
        values = {24009: {"user_chapter_list": [row(1030006)]},
                  15009: {"currency_list": [], "last_fatigue_recover_time": 100},
                  17009: {"material_list": []}, 23009: {"total_exp": 100000}}
        own = {
            "hero_info_list": [{"unlock": 1, "hero_base_info": {"id": hero_id, "star": 600}}
                               for hero_id in (1039, 1148)],
            "piece_list": [{"id": 1039, "num": 4}],
        }
        transaction = chapters.make_mainline_transaction(values, 1030007, 7, 1, 70000, 0, 101)
        balances, sources = {4: 100}, {4: 15009}
        projector = chapters.Projector(values)
        before_own = deepcopy(own)
        rewards = projector.apply(transaction, own, values, balances, sources)
        self.assertEqual(own["hero_info_list"], before_own["hero_info_list"])
        self.assertEqual(own["piece_list"], [
            {"id": 1039, "num": 22}, {"id": 1148, "num": 12},
        ])
        self.assertEqual(
            {key: value for key, value in own.items() if key != "piece_list"},
            {key: value for key, value in before_own.items() if key != "piece_list"},
        )
        self.assertEqual(rewards, [{"id": 1, "num": 350}, {"id": 2, "num": 7000},
                                  {"id": 1148, "num": 1}, {"id": 1039, "num": 1},
                                  {"id": 40102, "num": 1}, {"id": 40301, "num": 10}])
        self.assertNotIn(1039, balances)
        self.assertNotIn(1148, balances)
        self.assertEqual(balances[4], 90)
        overflowing_own = deepcopy(before_own)
        overflowing_own["piece_list"] = [
            {"id": 1039, "num": 0xFFFF_FFFF - 17},
            {"id": 1148, "num": 9},
        ]
        overflow_snapshot = deepcopy(overflowing_own)
        overflow_wallet, overflow_sources = {4: 100}, {4: 15009}
        overflow_projector = chapters.Projector(values)
        with self.assertRaisesRegex(ValueError, "hero-piece-overflow"):
            overflow_projector.apply(
                transaction, overflowing_own, values, overflow_wallet, overflow_sources,
            )
        self.assertEqual(overflowing_own, overflow_snapshot)
        self.assertEqual(overflow_wallet, {4: 100})
        self.assertEqual(overflow_sources, {4: 15009})
        self.assertEqual(overflow_projector.render_into({})[24009], values[24009])
        for unlock, star in ((0, 600), (1, 500)):
            invalid = deepcopy(own)
            invalid["hero_info_list"][0].update(unlock=unlock)
            invalid["hero_info_list"][0]["hero_base_info"]["star"] = star
            fresh = chapters.Projector(values)
            wallet, routes = {4: 100}, {4: 15009}
            with self.assertRaisesRegex(ValueError, "hero-reward-branch-unsupported"):
                fresh.apply(transaction, invalid, values, wallet, routes)
            self.assertEqual(wallet, {4: 100})
            self.assertEqual(fresh.render_into({})[24009], values[24009])

    def test_owned_battle_exp_keeps_raw_exp_above_break_cap_and_rolls_back_on_charge_failure(self):
        from v5_server.business import h07_character_growth_rules as growth
        hero_id = 1070
        values = {24009: {"user_chapter_list": [row(1030007), row(1030103)]},
                  15009: {"currency_list": [], "last_fatigue_recover_time": 100},
                  17009: {"material_list": []}, 23009: {"total_exp": 100000}}
        own = {"hero_info_list": [{"unlock": 1, "hero_base_info": {
            "id": hero_id, "level": 20, "break_level": 0, "exp": growth.HERO_LEVEL_EXP_SUM[19]}}]}
        transaction = chapters.make_mainline_transaction(values, 1030108, 108, 1, 90000, 0, 101,
                                                         hero_ids=(hero_id,))
        before = deepcopy(own)
        projector = chapters.Projector(values)
        with self.assertRaisesRegex(ValueError, "fatigue-insufficient"):
            projector.apply(transaction, own, values, {4: 14}, {4: 15009})
        self.assertEqual(own, before)
        self.assertEqual(projector.render_into({})[24009], values[24009])
        projector.apply(transaction, own, values, {4: 15}, {4: 15009})
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual(base["level"], 20)
        self.assertEqual(base["exp"], growth.HERO_LEVEL_EXP_SUM[19] + 40)
        self.assertEqual(before["hero_info_list"][0]["hero_base_info"]["exp"], growth.HERO_LEVEL_EXP_SUM[19])

    def test_owned_battle_exp_global_cap_does_not_overflow(self):
        from v5_server.business import h07_character_growth_rules as growth
        hero_id = 1070
        values = {24009: {"user_chapter_list": [row(1030007), row(1030103)]},
                  15009: {"currency_list": [], "last_fatigue_recover_time": 100},
                  17009: {"material_list": []}, 23009: {"total_exp": 100000}}
        race = growth.HERO_RULES[hero_id]["race"]
        max_break = max(growth.HERO_BREAK_RULES[race])
        own = {"hero_info_list": [{"unlock": 1, "hero_base_info": {
            "id": hero_id, "level": 99, "break_level": max_break, "exp": growth.HERO_LEVEL_EXP_SUM[-1] - 10}}]}
        transaction = chapters.make_mainline_transaction(values, 1030108, 108, 1, 90000, 0, 101,
                                                         hero_ids=(hero_id,))
        chapters.Projector(values).apply(transaction, own, values, {4: 15}, {4: 15009})
        base = own["hero_info_list"][0]["hero_base_info"]
        self.assertEqual((base["level"], base["exp"]), (100, growth.HERO_LEVEL_EXP_SUM[-1]))

    def test_owned_battle_exp_emits_real_codec_hero_push_and_survives_cold_reopen(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030103)], owned_level=1)
            common = _common_info(1030108)
            common.update(type=1, battle_times=1, battle_vs=305)
            harness.request(54030, {"common_info": common, "is_restarted_battle": 0})
            session = harness.plan._battle_sessions.current()
            self.assertIsNotNone(session)
            harness.attach_report(session)
            frames = harness.settle(session.battle_id)
            pushed = self.decode(14007, frames)["hero"]["hero_base_info"]
            self.assertEqual((pushed["level"], pushed["exp"]), (3, 40))
            after = providers(harness)
            harness.plan._settings_store.close()
            cold = self.harness(directory, [row(1030103)], owned_level=1)
            self.assertEqual(providers(cold), after)

    def test_combat_daily_tasks_count_replays_clamp_claim_once_and_reopen(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030002)], daily_tasks=True)
            def tasks():
                return {entry["id"]: entry for entry in providers(harness)[28001]["assignment_list"]}
            for attempt in range(5):
                self.assertEqual(self.decode(54031, harness.enter(1030003))["result"], 0)
                session = harness.plan._battle_sessions.current()
                harness.attach_report(session)
                settled = harness.settle(session.battle_id)
                self.assertEqual(self.decode(54033, settled)["result"], 0)
                current = tasks()
                self.assertEqual(current[6002]["progress"], 1)
                self.assertEqual(current[6004]["progress"], attempt + 1)
                if attempt == 0:
                    reply = self.decode(28011, harness.request(28010, {"id": 6002}))
                    self.assertEqual(reply["result"], 0)
                    state = harness.plan._settings_store.snapshot()
                    duplicate = self.decode(28011, harness.request(28010, {"id": 6002}))
                    self.assertEqual(duplicate["result"], 0)
                    self.assertEqual(duplicate.get("reward_list", []), [])
                    self.assertEqual(harness.plan._settings_store.snapshot(), state)
                self.assertEqual(tasks()[6002]["complete_flag"], 1)
            self.assertEqual(self.decode(28011, harness.request(28010, {"id": 6004}))["result"], 0)
            self.assertEqual(tasks()[6004]["complete_flag"], 1)
            expected = providers(harness)
            harness.plan._settings_store.close()
            cold = self.harness(directory, [row(1030002)], daily_tasks=True)
            self.assertEqual(providers(cold), expected)

    def test_daily_combat_events_exclude_story_and_legacy_intents(self):
        values = {24009: {"user_chapter_list": [row(1030007)]},
                  46011: {"servant_list": []}}
        story = chapters.make_mainline_transaction(values, 1030101, 1, 1, 0, 0, 100)
        self.assertEqual(chapters.task_progress(story, {}), {})
        legacy = chapters.make_battle_transaction(1030001, 2, 1, 1000, 0, 100)
        self.assertNotIn(6002, chapters.task_progress(legacy, {}))
        self.assertNotIn(6004, chapters.task_progress(legacy, {}))
        self.assertNotIn(120004, chapters.task_progress(legacy, {}))

    def test_exact_mainline_cutscenes_require_owned_active_story_ticket_and_only_record_history(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [], cutscenes=True)
            initial = harness.plan._settings_store.snapshot()
            self.assertEqual(self.decode(12003, harness.request(12002, {"story_id":103010101}))["result"], 2)
            self.assertEqual(harness.plan._settings_store.snapshot(), initial)
            entered = self.decode(54035, harness.request(54034, {"stage_id":1030101}))
            self.assertEqual(entered["result"], 0)
            self.assertEqual(self.decode(12003, harness.request(12002, {"story_id":103010201}))["result"], 2)
            foreign = OwnAccountConnection(harness.plan, prologue_tests._FakeBaseConnection(), "game")
            foreign._state = "initialized"
            foreign._last_request_index = harness.connection._last_request_index
            foreign._highest_server_index = harness.connection._highest_server_index
            foreign._next_server_index = harness.connection._next_server_index
            request = ClientFrame(12002, foreign._last_request_index + 1, foreign._highest_server_index,
                self.codec.encode("p12_pb.cs_12002", {"story_id":103010101}), 8)
            self.assertEqual(self.decode(12003, foreign._handle_extension_rpc(request))["result"], 2)
            before = providers(harness)
            state = harness.plan._settings_store.snapshot()
            frames = harness.request(12002, {"story_id":103010101})
            self.assertEqual([frame.command for frame in frames], [12003])
            self.assertEqual(self.decode(12003, frames)["result"], 0)
            after = providers(harness)
            for command, value in before.items():
                if command != 12001:
                    self.assertEqual(after[command], value)
            self.assertEqual(after[12001]["story_list"], [103010101])
            committed = harness.plan._settings_store.snapshot()
            self.assertEqual(committed["revision"], state["revision"] + 1)
            self.assertEqual(committed["role_transactions"], state["role_transactions"])
            self.assertEqual(self.decode(12003, harness.request(12002, {"story_id":103010101}))["result"], 0)
            self.assertEqual(harness.plan._settings_store.snapshot(), committed)
            self.assertEqual(self.decode(54033, harness.settle(entered["battle_id"]))["result"], 0)
            self.assertEqual(self.decode(12003, harness.request(12002, {"story_id":103010101}))["result"], 2)
            self.assertEqual(self.decode(54035, harness.request(54034, {"stage_id":1030102}))["result"], 0)
            self.assertEqual(self.decode(12003, harness.request(12002, {"story_id":103010101}))["result"], 2)
            self.assertEqual(self.decode(12003, harness.request(12002, {"story_id":103010201}))["result"], 0)
            expected = providers(harness)
            harness.plan._settings_store.close()
            cold = self.harness(directory, [], cutscenes=True)
            self.assertEqual(providers(cold), expected)
            self.assertEqual(self.decode(12003, cold.request(12002, {"story_id":103010201}))["result"], 2)


if __name__ == "__main__":
    unittest.main()
