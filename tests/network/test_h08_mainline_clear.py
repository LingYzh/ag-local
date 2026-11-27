from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "network")]
from test_h08_prologue_rpc import _PEER, _PLAYER_ID, _PrologueRpcHarness, _SCHEMA_PATH, _NOW
import test_h08_prologue_rpc as prologue_tests
from test_h08_seizure_battle import _common_info
from v5_server.business import h08_story_replay as chapters
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.network.codec import Codec, CodecError
from v5_server.network.battle_wire import AppFrame
from v5_server.network.battle_endpoint import BattleEndpoint
from v5_server.network.battle_report import PrologueReportWithResurrection
from v5_server.network.framing import ClientFrame


_OMITTED = object()


def _pb_varint(value):
    encoded = bytearray()
    while value >= 0x80:
        encoded.append((value & 0x7f) | 0x80)
        value >>= 7
    encoded.append(value)
    return bytes(encoded)


def _pb_scalar(field, value):
    return _pb_varint(field << 3) + _pb_varint(value)


def _pb_bytes(field, payload):
    return _pb_varint((field << 3) | 2) + _pb_varint(len(payload)) + payload


def _ordinary_mainline_udp_report(session, *, outcome=1, resurrect_times=_OMITTED):
    nested = (_pb_scalar(2, 45_144)
              + _pb_bytes(14, _pb_varint(60_001))
              + _pb_bytes(15, _pb_varint(1)))
    if resurrect_times is not _OMITTED:
        nested += _pb_scalar(9, resurrect_times)
    return (_pb_scalar(1, session.battle_id) + _pb_scalar(2, _PLAYER_ID)
            + _pb_scalar(3, outcome) + _pb_bytes(4, nested))


def row(stage, clears=1):
    return {"id": stage, "clear_times": clears, "star_list": [1, 1, 1] if clears else [0, 0, 0]}


def providers(harness):
    values = harness.plan._provider_values(harness.plan._now())
    return {item[0]: deepcopy(value) for item, value in zip(harness.plan._items, values, strict=True)}


def chapter_rows(harness):
    values = harness.plan._provider_values(harness.plan._now())
    return [deepcopy(row) for item, value in zip(harness.plan._items, values, strict=True)
            if item[0] == 24009 for row in value["user_chapter_list"]]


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

    def harness(self, directory, rows, *, max_owned=False, owned_level=None,
                daily_tasks=False, cutscenes=False, user_level=46,
                extra_owned_hero_id=None):
        rows = deepcopy(rows)
        if not rows or any(1030101 <= entry["id"] <= 1030199 for entry in rows):
            if not any(entry["id"] == 1030007 for entry in rows):
                rows.append(row(1030007))
        original = prologue_tests._prologue_values
        def fixture(*args, **kwargs):
            values = original(*args, **kwargs)
            if extra_owned_hero_id is not None:
                extra = deepcopy(values[14009]["hero_info_list"][0])
                base = extra["hero_base_info"]
                base["id"] = extra_owned_hero_id
                base["using_skin"] = extra_owned_hero_id
                base["battle_using_skin"] = extra_owned_hero_id
                base["weapon"]["servant_uid"] = 0
                extra["equip"] = []
                extra["unlocked_skin"] = [{"skin_id": extra_owned_hero_id, "time": 0}]
                values[14009]["hero_info_list"].append(extra)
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
                from v5_server.business.h08_story_rules import MAINLINE_STORY_IDS
                options["allowed_stories"] = set(options.get("allowed_stories") or ()) | {
                    103000101,103010101,103010201,103010301,103010401,
                    prologue_tests._NORMAL_STORY_ID} | set(MAINLINE_STORY_IDS)
            original_store_init(store, path, **options)
        with patch.object(prologue_tests, "_prologue_values", side_effect=fixture), patch.object(
                prologue_tests.SettingsStore, "__init__", new=store_init):
            harness = _PrologueRpcHarness(Path(directory) / "settings.json", self.codec, rows=rows,
                                          total_exp=100000, user_level=user_level)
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

    def test_first_chapter_story_instance_reward_once(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030105)])
            before = providers(harness)
            settled, _ = self.story(harness, 1030106)
            self.assertIn(17023, [frame.command for frame in settled])
            after = providers(harness)
            gained = [r for r in after[13009]['equip_list']
                      if r['equip_id'] not in {v['equip_id'] for v in before[13009]['equip_list']}]
            self.assertEqual([r['prefab_id'] for r in gained], [410029])
            txs = harness.plan._settings_store.snapshot()['role_transactions']
            self.assertEqual([t['kind'] for t in txs[-2:]],
                             ['chapter_mainline_clear', 'mainline_instance_reward'])
            self.story(harness, 1030106)
            self.assertEqual(len(providers(harness)[13009]['equip_list']), len(after[13009]['equip_list']))

    def test_instance_grant_requires_matching_adjacent_first_clear(self):
        from v5_server.business.h08_item_grants import validate_mainline_instance_pair
        transaction = {'kind': 'mainline_instance_reward', 'target_id': 1030106,
                       'items': [{'id': 410029, 'num': 1}], 'timestamp': 100,
                       'request': {'equipment_uids': [5]}}
        battle = {'kind': 'chapter_mainline_clear', 'target_id': 1030106, 'timestamp': 100,
                  'request': {'first_clear': True, 'outcome': 1}}
        validate_mainline_instance_pair(battle, transaction)
        for bad in (None, dict(battle, target_id=1030105),
                    dict(battle, request={'first_clear': False, 'outcome': 1})):
            with self.assertRaises(ValueError):
                validate_mainline_instance_pair(bad, transaction)
        invalid = deepcopy(transaction); invalid['request']['equipment_uids'] = [0]
        with self.assertRaises(ValueError):
            validate_mainline_instance_pair(battle, invalid)

    def test_chapter19_trial_is_battle_only_and_never_grants_hero_or_equipment(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1031830), row(1031928)], user_level=60)
            before = providers(harness)
            common = _common_info(1031901)
            common.update(type=1, battle_times=1, battle_vs=305,
                          hero_list=[{'hero_id': 179, 'hero_type': 2, 'owner_id': 0}], mimir_info=[])
            entered = harness.request(54030, {'common_info': common, 'is_restarted_battle': 0})
            self.assertEqual(self.decode(54031, entered)['result'], 0)
            player = self.decode(54003, entered)['player_info']['player_battle_info']['hero_list'][0]
            self.assertEqual((player['hero_base_info']['id'], player['hero_type']), (179, 2))
            self.assertEqual(len(player['equip_list']), 6)
            session = harness.plan._battle_sessions.current()
            harness.attach_report(session, outcome=1, elapsed_ms=100000)
            settled = harness.settle(session.battle_id)
            self.assertEqual(self.decode(54033, settled)['result'], 0)
            after = providers(harness)
            self.assertEqual(after[14009], before[14009])
            self.assertEqual(after[13009], before[13009])
            self.assertEqual(after[46011], before[46011])

    def test_chapter19_second_trial_rejects_unconfigured_template(self):
        from v5_server.business.h08_chapter19_map import validate_trial_team
        common = {'dest': 1031902, 'type': 1, 'activity_id': 0, 'battle_times': 1, 'battle_vs': 305,
                  'hero_list': [{'hero_id': 181, 'hero_type': 2}, {'hero_id': 180, 'hero_type': 2}]}
        self.assertEqual(validate_trial_team(1031902, common, 1), [181, 180])
        common['hero_list'][1]['hero_id'] = 182
        with self.assertRaises(ValueError):
            validate_trial_team(1031902, common, 1)

    def test_first_chapter_second_battle_requires_first_branch_clear(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030108)], max_owned=True)
            common = _common_info(1030109)
            common.update(type=1, battle_times=1, battle_vs=305)
            entered = harness.request(54030, {'common_info': common, 'is_restarted_battle': 0})
            self.assertEqual(self.decode(54031, entered)['result'], 0)
            session = harness.plan._battle_sessions.current()
            harness.attach_report(session, outcome=1, elapsed_ms=100000)
            result = self.decode(54033, harness.settle(session.battle_id))['battle_result']
            self.assertEqual(result['dest'], 1030109)
            self.assertEqual(len(result['all_drop_list'][0]['gain_list']), 4)
            self.assertEqual(next(r for r in providers(harness)[24009]['user_chapter_list']
                                  if r['id'] == 1030109), row(1030109))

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

    def test_chapter_three_last_story_first_clear_prerequisite_retry_replay_and_cold(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030305)])
            before = providers(harness)
            entered = self.decode(54035, harness.request(
                54034, {"stage_id": 1030306, "activity_id": 0},
            ))
            self.assertEqual(entered["result"], 0)
            state = harness.plan._settings_store.snapshot()
            original = self.codec.encode

            def encode(message, values):
                if message == "p54_pb.sc_54033" and values.get("result") == 0:
                    raise CodecError("injected 1030306 settlement encode failure")
                return original(message, values)

            with patch.object(self.codec, "encode", side_effect=encode):
                failed = self.decode(54033, harness.settle(entered["battle_id"]))
            self.assertEqual(failed["result"], 2)
            self.assertEqual(harness.plan._settings_store.snapshot(), state)
            self.assertFalse(harness.plan._battle_sessions.current().settled)

            settled = harness.settle(entered["battle_id"])
            reply = self.decode(54033, settled)["battle_result"]
            self.assertEqual(reply["all_drop_list"][0]["gain_list"], [{"id": 1, "num": 50}])
            first = providers(harness)
            progress = next(item for item in first[24009]["user_chapter_list"]
                            if item["id"] == 1030306)
            self.assertEqual(progress, {"id": 1030306, "clear_times": 1,
                                       "star_list": [1, 0, 0]})
            self.assertEqual(balance(first, 1), balance(before, 1) + 50)
            self.assertEqual(balance(first, 4), balance(before, 4))
            self.assertEqual(first[23009], before[23009])
            first_state = harness.plan._settings_store.snapshot()
            first_tx = first_state["role_transactions"][-1]
            self.assertEqual(first_tx["kind"], "chapter_mainline_clear")
            self.assertTrue(first_tx["request"]["first_clear"])
            harness.settle(entered["battle_id"])
            self.assertEqual(harness.plan._settings_store.snapshot(), first_state)

            replayed, _ = self.story(harness, 1030306)
            self.assertEqual(self.decode(54033, replayed)["battle_result"]["all_drop_list"][0].get("gain_list", []), [])
            repeated = providers(harness)
            self.assertEqual(balance(repeated, 1), balance(first, 1))
            self.assertEqual(balance(repeated, 4), balance(first, 4))
            self.assertEqual(repeated[23009], first[23009])
            progress = next(item for item in repeated[24009]["user_chapter_list"]
                            if item["id"] == 1030306)
            self.assertEqual(progress, {"id": 1030306, "clear_times": 2,
                                       "star_list": [1, 0, 0]})
            self.assertFalse(harness.plan._settings_store.snapshot()["role_transactions"][-1]["request"]["first_clear"])

            path = harness.plan._settings_store._path
            persisted = path.read_bytes()
            harness.plan._settings_store.close()
            cold = self.harness(directory, [row(1030305)])
            self.assertEqual(providers(cold), repeated)
            self.assertEqual(path.read_bytes(), persisted)

    def test_chapter_three_fixed_trial_battles_require_predecessors_and_settle_once(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030206)])
            self.assertEqual(self.decode(54031, harness.enter(1030304))["result"], 2)
            self.assertEqual(self.decode(54031, harness.enter(1030305))["result"], 2)
            self.assertIsNone(harness.plan._battle_sessions.current())

        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030206), row(1030303)])
            before = providers(harness)
            entered = harness.enter(1030304)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            player = self.decode(54003, entered)["player_info"]["player_battle_info"]["hero_list"]
            self.assertEqual([hero["hero_base_info"]["id"] for hero in player], [109])
            self.assertEqual(player[0]["hero_base_info"]["level"], 30)
            self.assertEqual([equip["prefab_id"] for equip in player[0]["equip_list"]],
                             [514001, 524001, 534001, 544001, 554001, 564001])
            self.assertEqual([equip["equip_id"] for equip in player[0]["equip_list"]],
                             [10901, 10902, 10903, 10904, 10905, 10906])
            first_session = harness.plan._battle_sessions.current()
            harness.attach_report(first_session, elapsed_ms=150_000, dead_count=1,
                                  resurrect_times=1)
            first_frames = harness.settle(first_session.battle_id)
            first_reply = self.decode(54033, first_frames)["battle_result"]
            self.assertEqual([star["is_achieve"] for star in first_reply["star_list"]], [1, 1, 1])
            expected_rewards = [
                {"id": 1, "num": 50}, {"id": 2, "num": 3000},
                {"id": 40103, "num": 1}, {"id": 40202, "num": 5},
                {"id": 35003, "num": 1},
            ]
            self.assertEqual(first_reply["all_drop_list"][0]["gain_list"], expected_rewards)
            after_34 = providers(harness)
            self.assertEqual(balance(after_34, 4), balance(before, 4) - 30)
            self.assertEqual(balance(after_34, 2), balance(before, 2) + 2900)
            self.assertEqual(after_34[23009]["total_exp"], before[23009]["total_exp"] + 80)
            self.assertEqual(next(item for item in chapter_rows(harness) if item["id"] == 1030304),
                             {"id": 1030304, "clear_times": 1, "star_list": [1, 1, 1]})
            self.assertTrue(harness.plan._settings_store.snapshot()["role_transactions"][-1]["request"]["first_clear"])

            second_entry = harness.enter(1030305)
            self.assertEqual(self.decode(54031, second_entry)["result"], 0)
            second_player = self.decode(54003, second_entry)["player_info"]["player_battle_info"]["hero_list"]
            self.assertEqual([hero["hero_base_info"]["id"] for hero in second_player], [109])
            second_session = harness.plan._battle_sessions.current()
            harness.attach_report(second_session, elapsed_ms=190_000, dead_count=1,
                                  resurrect_times=1)
            second_reply = self.decode(54033, harness.settle(second_session.battle_id))["battle_result"]
            self.assertEqual([star["is_achieve"] for star in second_reply["star_list"]], [1, 1, 0])
            self.assertEqual(second_reply["all_drop_list"][0]["gain_list"], expected_rewards)
            after_first_35 = providers(harness)
            self.assertEqual(balance(after_first_35, 4), balance(after_34, 4) - 30)
            self.assertEqual(balance(after_first_35, 2), balance(after_34, 2) + 2900)
            self.assertEqual(after_first_35[23009]["total_exp"], after_34[23009]["total_exp"] + 80)
            self.assertEqual(next(item for item in chapter_rows(harness) if item["id"] == 1030305),
                             {"id": 1030305, "clear_times": 1, "star_list": [1, 1, 0]})

            replay_entry = harness.enter(1030305)
            self.assertEqual(self.decode(54031, replay_entry)["result"], 0)
            replay_session = harness.plan._battle_sessions.current()
            harness.attach_report(replay_session, elapsed_ms=250_000, dead_count=0,
                                  resurrect_times=1)
            replay_frames = harness.settle(replay_session.battle_id)
            replay_reply = self.decode(54033, replay_frames)["battle_result"]
            self.assertEqual([star["is_achieve"] for star in replay_reply["star_list"]], [1, 1, 1])
            self.assertEqual(replay_reply["all_drop_list"][0].get("gain_list", []), [])
            after_replay = providers(harness)
            self.assertEqual(balance(after_replay, 4), balance(after_first_35, 4))
            self.assertEqual(balance(after_replay, 2), balance(after_first_35, 2) - 100)
            self.assertEqual(after_replay[23009], after_first_35[23009])
            self.assertEqual(next(item for item in chapter_rows(harness) if item["id"] == 1030305),
                             {"id": 1030305, "clear_times": 2, "star_list": [1, 1, 1]})
            replay_state = harness.plan._settings_store.snapshot()
            duplicate_reply = self.decode(54033, harness.settle(replay_session.battle_id))["battle_result"]
            self.assertEqual(duplicate_reply, replay_reply)
            self.assertEqual(harness.plan._settings_store.snapshot(), replay_state)

            store_path = harness.plan._settings_store._path
            persisted = store_path.read_bytes()
            harness.plan._settings_store.close()
            cold = self.harness(directory, [row(1030206), row(1030303)])
            self.assertEqual(providers(cold), after_replay)
            self.assertEqual(store_path.read_bytes(), persisted)

    def test_chapter_two_three_natural_chain_templates_stars_rewards_and_legacy_replay(self):
        from v5_server.business import h08_prologue_rules as trial_rules
        from v5_server.business import h08_story_rules as stage_rules

        stage_ids = tuple(range(1030201, 1030207)) + tuple(range(1030301, 1030304))
        self.assertEqual(stage_rules.EARLY_MAINLINE_STAGE_IDS, frozenset(stage_ids))
        self.assertEqual(set(stage_ids) & set(stage_rules.MAINLINE_STAGES), set(stage_ids))
        self.assertEqual(trial_rules.STAGES[1030203]["standard_ids"], (100101,))
        self.assertEqual(trial_rules.STAGES[1030206]["standard_ids"], (109, 116603))
        self.assertEqual(trial_rules.STAGES[1030303]["standard_ids"], (116603,))
        self.assertEqual(stage_rules.MAINLINE_STAGES[1030206]["star_conditions"],
                         ((8,), (13,), (4, 120)))
        self.assertEqual(stage_rules.MAINLINE_STAGES[1030303]["star_conditions"],
                         ((8,), (1, 1), (4, 120)))
        self.assertEqual(stage_rules.MAINLINE_STAGES[1030206]["resurrection_cost"], 100)
        self.assertEqual(stage_rules.MAINLINE_STAGES[1030303]["resurrection_cost"], 100)
        self.assertEqual(stage_rules.MAINLINE_CHAPTER_PREREQUISITES[1030201], (1030107,))
        self.assertEqual(stage_rules.MAINLINE_CHAPTER_PREREQUISITES[1030301], (1030206,))
        self.assertEqual(stage_rules.STORY_STAGE_TO_CHAPTER[1030204], 10302)
        self.assertEqual(stage_rules.STORY_STAGE_TO_CHAPTER[1030205], 10302)

        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030107)], user_level=10)
            chain_before = providers(harness)
            story_ids = (1030201, 1030202, 1030204, 1030205, 1030301, 1030302)
            battle_ids = (1030203, 1030206, 1030303)
            for stage_id in stage_ids:
                if stage_id in story_ids:
                    frames, _ = self.story(harness, stage_id)
                    result = self.decode(54033, frames)["battle_result"]
                    self.assertEqual(result["all_drop_list"][0]["gain_list"],
                                     [{"id": 1, "num": 50}])
                    continue

                entered = harness.enter(stage_id)
                self.assertEqual(self.decode(54031, entered)["result"], 0)
                player = self.decode(54003, entered)["player_info"]["player_battle_info"]["hero_list"]
                expected_ids = list(trial_rules.STAGES[stage_id]["standard_ids"])
                self.assertEqual([hero["hero_base_info"]["id"] for hero in player], expected_ids)
                session = harness.plan._battle_sessions.current()
                resurrection = 1 if stage_id in (1030206, 1030303) else None
                harness.attach_report(session, elapsed_ms=120_000, dead_count=1,
                                      resurrect_times=resurrection)
                result = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
                expected_stars = ({1030203: [1, 1, 1], 1030206: [1, 0, 1],
                                   1030303: [1, 1, 1]}[stage_id])
                self.assertEqual([star["is_achieve"] for star in result["star_list"]],
                                 expected_stars)
                self.assertEqual(result["all_drop_list"][0]["gain_list"], [
                    {"id": item_id, "num": count}
                    for item_id, count in stage_rules.MAINLINE_STAGES[stage_id]["rewards"]
                ])

            self.assertEqual(set(battle_ids), set(trial_rules.STAGES) & set(battle_ids))
            progress = {r["id"]: r for r in chapter_rows(harness)}
            self.assertTrue(all(progress[stage_id]["clear_times"] == 1 for stage_id in stage_ids))
            final_values = providers(harness)
            self.assertEqual(balance(final_values, 4), balance(chain_before, 4) - 70)
            self.assertEqual(balance(final_values, 2), balance(chain_before, 2) + 6800)
            self.assertEqual(final_values[23009]["total_exp"],
                             chain_before[23009]["total_exp"] + 200)
            self.assertEqual(set(stage_rules.MAINLINE_CHAPTER_PREREQUISITES[1030304]),
                             {1030206})
            self.assertTrue(chapters.can_enter_battle(
                {24009: {"user_chapter_list": [row(1030201)]}}, 1030201,
            ))

    def test_hard_second_chapter_requires_both_normal_and_hard_progress(self):
        def can_enter(*completed):
            provider = {"user_chapter_list": [row(stage) for stage in completed]}
            return chapters.can_enter_battle({24009: provider}, 1020201)

        self.assertFalse(can_enter(1010613))
        self.assertFalse(can_enter(1020106))
        self.assertTrue(can_enter(1010613, 1020106))

    def test_early_mainline_existing_clear_replay_needs_no_missing_predecessors(self):
        from v5_server.business import h08_story_rules as rules
        for stage_id in sorted(rules.EARLY_MAINLINE_STAGE_IDS):
            with self.subTest(stage_id=stage_id), self.temporary() as directory:
                harness = self.harness(directory, [row(stage_id)])
                before = providers(harness)
                if stage_id in rules.STORY_STAGE_TO_CHAPTER:
                    frames, _ = self.story(harness, stage_id)
                else:
                    entered = harness.enter(stage_id)
                    self.assertEqual(self.decode(54031, entered)["result"], 0)
                    session = harness.plan._battle_sessions.current()
                    resurrection = 1 if stage_id in (1030206, 1030303) else None
                    harness.attach_report(session, elapsed_ms=120_000, dead_count=0,
                                          resurrect_times=resurrection)
                    frames = harness.settle(session.battle_id)
                result = self.decode(54033, frames)["battle_result"]
                self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
                after = providers(harness)
                self.assertEqual(balance(after, 4), balance(before, 4))
                self.assertEqual(after[23009], before[23009])
                self.assertEqual(next(r["clear_times"] for r in chapter_rows(harness)
                                      if r["id"] == stage_id), 2)
                self.assertFalse(harness.plan._settings_store.snapshot()["role_transactions"][-1]
                                 ["request"].get("first_clear", False))

    def test_chapter_four_fixed_trial_entry_chain_and_templates(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030305)])
            self.assertEqual(self.decode(54031, harness.enter(1030401))["result"], 2)
            self.assertEqual(self.decode(54031, harness.enter(1030402))["result"], 2)
            self.assertIsNone(harness.plan._battle_sessions.current())

        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030306)])
            self.assertEqual(self.decode(54031, harness.enter(1030402))["result"], 2)
            entered = harness.enter(1030401)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            player = self.decode(54003, entered)["player_info"]["player_battle_info"]["hero_list"]
            self.assertEqual([hero["hero_base_info"]["id"] for hero in player], [319, 320])
            self.assertEqual([[equip["prefab_id"] for equip in hero["equip_list"]]
                              for hero in player], [
                [310059, 320037, 330059, 340037, 350059, 360037],
                [310010, 320038, 330010, 340038, 350010, 360038],
            ])
            self.assertEqual([hero["hero_base_info"]["level"] for hero in player], [25, 25])

    def test_chapter_four_settlement_fees_stars_replay_retry_owner_and_cold(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030306)])
            before = providers(harness)
            harness.enter(1030401)
            session = harness.plan._battle_sessions.current()
            harness.attach_report(session, elapsed_ms=120_000, dead_count=1,
                                  resurrect_times=1)

            # The session owner check is before the candidate transaction and wallet debit.
            from v5_server.business import h08_seizure_battle as battle_rpc
            wrong_owner = OwnAccountConnection(
                harness.plan, prologue_tests._FakeBaseConnection(), "game",
            )
            wrong_owner._state = "initialized"
            foreign_frame = ClientFrame(
                54032, 1, 0,
                self.codec.encode("p54_pb.cs_54032", {"battle_id": session.battle_id}),
                8,
            )
            rejected = battle_rpc.handle_battle_rpc(wrong_owner, foreign_frame)
            self.assertEqual(self.decode(54033, rejected)["result"], 2)
            self.assertEqual(providers(harness), before)

            before_state = harness.plan._settings_store.snapshot()
            original_encode = self.codec.encode

            def fail_result(message, values):
                if message == "p54_pb.sc_54033" and values.get("result") == 0:
                    raise CodecError("injected chapter-four settlement encode failure")
                return original_encode(message, values)

            with patch.object(self.codec, "encode", side_effect=fail_result):
                failed = self.decode(54033, harness.settle(session.battle_id))
            self.assertEqual(failed["result"], 2)
            self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
            self.assertEqual(providers(harness), before)
            self.assertFalse(session.settled)

            settled = harness.settle(session.battle_id)
            first_reply = self.decode(54033, settled)["battle_result"]
            expected_rewards = [
                {"id": 1, "num": 50}, {"id": 2, "num": 3000},
                {"id": 40103, "num": 1}, {"id": 40202, "num": 5},
                {"id": 35003, "num": 1},
            ]
            self.assertEqual(first_reply["all_drop_list"][0]["gain_list"], expected_rewards)
            self.assertEqual([star["is_achieve"] for star in first_reply["star_list"]], [1, 1, 1])
            first = providers(harness)
            self.assertEqual(balance(first, 4), balance(before, 4) - 30)
            self.assertEqual(balance(first, 2), balance(before, 2) + 2900)
            self.assertEqual(first[23009]["total_exp"], before[23009]["total_exp"] + 30)
            self.assertEqual(balance(first, 40103), balance(before, 40103) + 1)
            self.assertEqual(balance(first, 35003), balance(before, 35003) + 1)
            tx = harness.plan._settings_store.snapshot()["role_transactions"][-1]
            self.assertEqual(tx["kind"], "chapter_mainline_clear")
            self.assertEqual(tx["request"]["resurrect_times"], 1)

            entered = harness.enter(1030402)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            player = self.decode(54003, entered)["player_info"]["player_battle_info"]["hero_list"]
            self.assertEqual([hero["hero_base_info"]["id"] for hero in player], [101])
            self.assertEqual([equip["prefab_id"] for equip in player[0]["equip_list"]],
                             [514001, 524001, 534001, 544001, 554001, 564001])
            second_session = harness.plan._battle_sessions.current()
            before_second = providers(harness)
            harness.attach_report(second_session, elapsed_ms=120_000, resurrect_times=1)
            before_second_state = harness.plan._settings_store.snapshot()
            with patch.object(self.codec, "encode", side_effect=fail_result):
                failed = self.decode(54033, harness.settle(second_session.battle_id))
            self.assertEqual(failed["result"], 2)
            self.assertEqual(harness.plan._settings_store.snapshot(), before_second_state)
            self.assertEqual(providers(harness), before_second)
            second_reply = self.decode(54033, harness.settle(second_session.battle_id))["battle_result"]
            self.assertEqual([star["is_achieve"] for star in second_reply["star_list"]], [1, 0, 1])
            self.assertEqual(second_reply["all_drop_list"][0]["gain_list"], expected_rewards)
            second = providers(harness)
            self.assertEqual(balance(second, 4), balance(before_second, 4) - 30)
            self.assertEqual(balance(second, 2), balance(before_second, 2) + 2900)
            self.assertEqual(second[23009]["total_exp"], before_second[23009]["total_exp"] + 30)
            self.assertEqual(next(item for item in chapter_rows(harness) if item["id"] == 1030402),
                             {"id": 1030402, "clear_times": 1, "star_list": [1, 0, 1]})

            repeated = harness.enter(1030402)
            self.assertEqual(self.decode(54031, repeated)["result"], 0)
            replay_session = harness.plan._battle_sessions.current()
            harness.attach_report(replay_session, elapsed_ms=120_000, resurrect_times=1)
            replay_reply = self.decode(54033, harness.settle(replay_session.battle_id))["battle_result"]
            self.assertEqual(replay_reply["all_drop_list"][0].get("gain_list", []), [])
            after_replay = providers(harness)
            self.assertEqual(balance(after_replay, 4), balance(second, 4))
            self.assertEqual(balance(after_replay, 2), balance(second, 2) - 100)
            self.assertEqual(after_replay[23009], second[23009])
            self.assertEqual(next(item for item in chapter_rows(harness) if item["id"] == 1030402),
                             {"id": 1030402, "clear_times": 2, "star_list": [1, 0, 1]})

            final_entry = harness.enter(1030402)
            self.assertEqual(self.decode(54031, final_entry)["result"], 0)
            final_session = harness.plan._battle_sessions.current()
            harness.attach_report(final_session, elapsed_ms=120_000, resurrect_times=0)
            final_reply = self.decode(54033, harness.settle(final_session.battle_id))["battle_result"]
            self.assertEqual(final_reply["all_drop_list"][0].get("gain_list", []), [])
            after_final = providers(harness)
            self.assertEqual(balance(after_final, 4), balance(after_replay, 4))
            self.assertEqual(balance(after_final, 2), balance(after_replay, 2))
            self.assertEqual(after_final[23009], after_replay[23009])
            self.assertEqual(next(item for item in chapter_rows(harness) if item["id"] == 1030402),
                             {"id": 1030402, "clear_times": 3, "star_list": [1, 1, 1]})
            final_state = harness.plan._settings_store.snapshot()
            final_bytes = harness.plan._settings_store._path.read_bytes()
            retry = self.decode(54033, harness.settle(final_session.battle_id))["battle_result"]
            self.assertEqual(retry, final_reply)
            self.assertEqual(harness.plan._settings_store.snapshot(), final_state)

            store_path = harness.plan._settings_store._path
            harness.plan._settings_store.close()
            cold = self.harness(directory, [row(1030306)])
            self.assertEqual(providers(cold), after_final)
            self.assertEqual(store_path.read_bytes(), final_bytes)

    def test_chapter_four_tail_requires_terminal_and_direct_predecessors(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030305), row(1030402)], cutscenes=True)
            before = providers(harness)
            state = harness.plan._settings_store.snapshot()
            story_entry = self.decode(54035, harness.request(
                54034, {"stage_id": 1030403, "activity_id": 0},
            ))
            self.assertEqual(story_entry["result"], 2)
            battle_entry = harness.enter(1030404)
            self.assertEqual(self.decode(54031, battle_entry)["result"], 2)
            self.assertEqual(providers(harness), before)
            self.assertEqual(harness.plan._settings_store.snapshot(), state)

        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030306)], cutscenes=True)
            before = providers(harness)
            state = harness.plan._settings_store.snapshot()
            story_entry = self.decode(54035, harness.request(
                54034, {"stage_id": 1030403, "activity_id": 0},
            ))
            self.assertEqual(story_entry["result"], 2)
            self.assertEqual(providers(harness), before)
            self.assertEqual(harness.plan._settings_store.snapshot(), state)

    def test_chapter_four_tail_chain_trial_teams_stars_rewards_and_watched_stories(self):
        scenes = {
            1030403: (103040301,),
            1030404: (103040401, 103040402),
            1030405: (103040501, 103040502),
            1030406: (103040601,),
            1030407: (103040701,),
            1030408: (103040801, 103040802),
            1030409: (103040901, 103040902),
            1030410: (103041001,),
            1030411: (103041101,),
            1030412: (103041201, 103041202),
        }
        battles = {
            1030404: ((103, 104, 301), 120_000, 1, 1, [1, 1, 0]),
            1030405: ((319, 320), 180_000, 0, 0, [1, 1, 1]),
            1030408: ((103, 104, 301), 120_000, 0, 0, [1, 1, 1]),
            1030409: ((103, 104, 301), 120_000, 0, 0, [1, 1, 1]),
            1030410: ((319, 320), 120_000, 0, 0, [1, 1, 1]),
            1030411: ((103, 104, 301), 120_000, 1, 0, [1, 1, 0]),
            1030412: ((103, 104, 301), 180_000, 0, 0, [1, 1, 1]),
        }
        hero_config_ids = {103: 1084, 104: 1011, 301: 1019, 319: 1148, 320: 1059}
        battle_rewards = [
            {"id": 1, "num": 50}, {"id": 2, "num": 3000},
            {"id": 40103, "num": 1}, {"id": 40202, "num": 5}, {"id": 35003, "num": 1},
        ]
        initial_rows = [row(1030306), row(1030401), row(1030402)]
        with self.temporary() as directory:
            harness = self.harness(directory, initial_rows, cutscenes=True)
            harness.plan._base_balances[4] = 1_000
            before = providers(harness)
            seen_story_ids = set()

            def read_scene(scene_id):
                frames = harness.request(12002, {"story_id": scene_id})
                return self.decode(12003, frames)["result"]

            for stage_id in range(1030403, 1030413):
                stage_scenes = scenes[stage_id]
                with self.subTest(stage_id=stage_id):
                    if stage_id in battles:
                        entered = harness.enter(stage_id)
                        self.assertEqual(self.decode(54031, entered)["result"], 0)
                        player = self.decode(54003, entered)["player_info"][
                            "player_battle_info"]["hero_list"]
                        standard_ids, elapsed_ms, dead_count, resurrect_times, expected_stars = battles[stage_id]
                        self.assertEqual([hero["hero_type"] for hero in player], [2] * len(standard_ids))
                        self.assertEqual([hero["hero_base_info"]["id"] for hero in player], list(standard_ids))
                        self.assertEqual([hero["hero_base_info"]["level"] for hero in player],
                                         [15 if ident in (103, 104, 301) else 25
                                          for ident in standard_ids])
                        self.assertEqual(harness.plan._battle_sessions.current().hero_ids,
                                         tuple(hero_config_ids[ident] for ident in standard_ids))
                        session = harness.plan._battle_sessions.current()
                    else:
                        entered = self.decode(54035, harness.request(
                            54034, {"stage_id": stage_id, "activity_id": 0},
                        ))
                        self.assertEqual(entered["result"], 0)
                        session = harness.plan._battle_sessions.current()

                    self.assertEqual(session.stage_id, stage_id)
                    self.assertEqual(read_scene(stage_scenes[0]), 0)
                    seen_story_ids.add(stage_scenes[0])
                    before_repeat_read = harness.plan._settings_store.snapshot()
                    self.assertEqual(read_scene(stage_scenes[0]), 0)
                    self.assertEqual(harness.plan._settings_store.snapshot(), before_repeat_read)

                    if stage_id in battles:
                        harness.attach_report(session, elapsed_ms=elapsed_ms,
                                              dead_count=dead_count,
                                              resurrect_times=resurrect_times)
                    settled = harness.settle(session.battle_id)
                    result = self.decode(54033, settled)["battle_result"]
                    self.assertEqual(result["dest"], stage_id)
                    if stage_id in battles:
                        self.assertEqual([star["is_achieve"] for star in result["star_list"]],
                                         expected_stars)
                        self.assertEqual(result["all_drop_list"][0]["gain_list"], battle_rewards)
                        self.assertEqual(result["hero_id_list"],
                                         [hero_config_ids[ident] for ident in battles[stage_id][0]])
                    else:
                        self.assertEqual([star["is_achieve"] for star in result["star_list"]], [1])
                        self.assertEqual(result["all_drop_list"][0]["gain_list"], [{"id": 1, "num": 50}])

                    for post_story in stage_scenes[1:]:
                        self.assertEqual(read_scene(post_story), 0)
                        seen_story_ids.add(post_story)
                        committed = harness.plan._settings_store.snapshot()
                        self.assertEqual(read_scene(post_story), 0)
                        self.assertEqual(harness.plan._settings_store.snapshot(), committed)
                    current = next(progress for progress in chapter_rows(harness)
                                   if progress["id"] == stage_id)
                    self.assertEqual(current["clear_times"], 1)

            after = providers(harness)
            progress = {item["id"]: item for item in after[24009]["user_chapter_list"]}
            initial_progress_ids = {item["id"] for item in before[24009]["user_chapter_list"]}
            self.assertEqual(set(progress), initial_progress_ids | set(scenes))
            self.assertEqual(after[14009], before[14009])
            self.assertEqual(after[13009], before[13009])
            self.assertEqual(balance(after, 1) - balance(before, 1), 500)
            self.assertEqual(balance(after, 2) - balance(before, 2), 20_900)
            self.assertEqual(balance(after, 40103) - balance(before, 40103), 7)
            self.assertEqual(balance(after, 40202) - balance(before, 40202), 35)
            self.assertEqual(balance(after, 35003) - balance(before, 35003), 7)
            self.assertEqual(after[23009]["total_exp"], before[23009]["total_exp"] + 210)
            self.assertEqual(seen_story_ids, {scene for stage_scenes in scenes.values()
                                              for scene in stage_scenes})
            self.assertTrue(seen_story_ids <= set(harness.plan._settings_store.snapshot()["story_completions"]))
            self.assertEqual(progress[1030404]["star_list"], [1, 1, 0])
            self.assertEqual(progress[1030411]["star_list"], [1, 1, 0])

            # A viewed pre-scene can be replayed only inside its stage ticket;
            # the replay still grants neither first-clear rewards nor stamina.
            before_replay = providers(harness)
            repeated_entry = harness.enter(1030404)
            self.assertEqual(self.decode(54031, repeated_entry)["result"], 0)
            repeated_session = harness.plan._battle_sessions.current()
            self.assertEqual(read_scene(103040401), 0)
            harness.attach_report(repeated_session, elapsed_ms=120_000, dead_count=0,
                                  resurrect_times=0)
            repeated = self.decode(54033, harness.settle(repeated_session.battle_id))["battle_result"]
            self.assertEqual(repeated["all_drop_list"][0].get("gain_list", []), [])
            repeated_values = providers(harness)
            self.assertEqual(balance(repeated_values, 4), balance(before_replay, 4))
            self.assertEqual(balance(repeated_values, 2), balance(before_replay, 2))
            self.assertEqual(repeated_values[23009], before_replay[23009])
            self.assertEqual(next(item for item in chapter_rows(harness) if item["id"] == 1030404),
                             {"id": 1030404, "clear_times": 2, "star_list": [1, 1, 1]})

            store = harness.plan._settings_store
            committed_state = store.snapshot()
            store.close()
            cold = self.harness(directory, initial_rows, cutscenes=True)
            cold.plan._base_balances[4] = 1_000
            self.assertEqual(providers(cold), repeated_values)
            self.assertEqual(cold.plan._settings_store.snapshot(), committed_state)

    def test_chapter_three_old_story_progress_without_prerequisite_remains_replayable(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030306)])
            before = providers(harness)

            replayed, _ = self.story(harness, 1030306)
            response = self.decode(54033, replayed)["battle_result"]
            self.assertEqual(response["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(balance(providers(harness), 1), balance(before, 1))
            self.assertEqual(balance(providers(harness), 4), balance(before, 4))
            self.assertEqual(providers(harness)[23009], before[23009])
            state = harness.plan._settings_store.snapshot()
            self.assertEqual(state["role_transactions"][-1]["kind"], "chapter_story_replay")
            self.assertNotIn("first_clear", state["role_transactions"][-1]["request"])
            self.assertEqual(next(item for item in chapter_rows(harness)
                                  if item["id"] == 1030306),
                             {"id": 1030306, "clear_times": 2, "star_list": [1, 1, 1]})
            self.assertFalse(any(item["id"] == 1030305 for item in chapter_rows(harness)))

            path = harness.plan._settings_store._path
            persisted = path.read_bytes()
            replayed_values = providers(harness)
            replayed_chapters = chapter_rows(harness)
            harness.plan._settings_store.close()
            cold = self.harness(directory, [row(1030306)])
            self.assertEqual(providers(cold), replayed_values)
            self.assertEqual(chapter_rows(cold), replayed_chapters)
            self.assertEqual(path.read_bytes(), persisted)
            cold.story._next_battle_id = state["role_transactions"][-1]["request"]["battle_id"]
            replayed_again, _ = self.story(cold, 1030306)
            self.assertEqual(self.decode(54033, replayed_again)["result"], 0)
            self.assertEqual(next(item for item in chapter_rows(cold)
                                  if item["id"] == 1030306),
                             {"id": 1030306, "clear_times": 3, "star_list": [1, 1, 1]})
            self.assertEqual([item["kind"] for item in cold.plan._settings_store.snapshot()["role_transactions"][-2:]],
                             ["chapter_story_replay", "chapter_story_replay"])

    def test_legacy_mainline_story_replay_fallback_is_limited_to_chapter_three(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030106)])
            result = self.decode(54035, harness.request(
                54034, {"stage_id": 1030106, "activity_id": 0},
            ))
            self.assertEqual(result, {"result": 2})
            self.assertIsNone(harness.plan._battle_sessions.current())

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
                harness.attach_report(session, outcome=3 if attempt == 0 else 1,
                                      elapsed_ms=125000 if attempt == 1 else 100000,
                                      resurrect_times=1 if attempt == 1 else None)
                result = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
                if attempt == 1:
                    self.assertEqual(result["star_list"][2]["need_progress"], 120)
                    self.assertEqual(result["star_list"][2]["is_achieve"], 0)
                    self.assertEqual(len(result["all_drop_list"][0]["gain_list"]), 4)
                else:
                    self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
            after = providers(harness)
            self.assertEqual(balance(after, 4), balance(before, 4) - 15)
            self.assertEqual(balance(after, 2), balance(before, 2) + 1500)
            self.assertEqual(after[23009]["total_exp"], before[23009]["total_exp"] + 40)
            legacy_tx = next(tx for tx in harness.plan._settings_store.snapshot()["role_transactions"]
                             if tx.get("kind") == "chapter_mainline_clear"
                             and tx.get("target_id") == 1030108)
            self.assertNotIn("resurrect_times", legacy_tx["request"])
            expected_own = deepcopy(before[14009])
            for hero in expected_own['hero_info_list']:
                if hero['hero_base_info']['id'] in {row['hero_id'] for row in common['hero_list']}:
                    hero['clear_times'] = min(100, hero.get('clear_times', 0) + 2)
            self.assertEqual(after[14009], expected_own)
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
        for key in before_own.keys() - {'piece_list'}:
            self.assertEqual(own[key], before_own[key])
        self.assertTrue(own.get('archives'))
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


    def test_chapter_five_entry_chain_cutscenes_trial_settlement_and_resurrection(self):
        from v5_server.business import h08_prologue_rules, h08_story_rules

        stage_ids = tuple(range(1030501, 1030509))
        battle_rewards = [
            {"id": 1, "num": 50}, {"id": 2, "num": 4_000},
            {"id": 40103, "num": 1}, {"id": 40202, "num": 6},
            {"id": 35004, "num": 1},
        ]
        story_rewards = [
            {"id": 1, "num": 50}, {"id": 2, "num": 2_000},
            {"id": 40102, "num": 3},
        ]
        self.assertEqual(h08_story_rules.MAINLINE_CHAPTER_PREREQUISITES[1030501], (1030412,))
        self.assertEqual(h08_story_rules.MAINLINE_CHAPTER_PREREQUISITES[1030508], (1030412,))
        self.assertEqual([h08_story_rules.MAINLINE_STAGES[stage_id]["prerequisites"]
                          for stage_id in stage_ids],
                         [(), (1030501,), (1030502,), (1030503,), (1030504,),
                          (1030505,), (1030506,), (1030507,)])
        self.assertEqual(h08_story_rules.STORY_STAGE_TO_CHAPTER[1030502], 10305)
        self.assertEqual(h08_story_rules.STORY_STAGE_TO_CHAPTER[1030508], 10305)

        scenes = {
            1030501: (103050101, 103050102),
            1030502: (103050202,),
            1030503: (103050301,),
            1030504: (103050401, 103050402),
            1030505: (103050501, 103050502),
            1030506: (103050601, 103050602),
            1030507: (103050701, 103050702),
            1030508: (103050801,),
        }
        battles = {
            1030501: ((107,), 45_000, 0, 0, [1, 1, 1]),
            1030503: ((305, 109, 104), 45_000, 1, 1, [1, 1, 0]),
            1030504: ((116603,), 45_000, 0, 2, [1, 1, 0]),
            1030505: ((305, 109, 104), 150_000, 0, 0, [1, 1, 1]),
            1030506: ((305,), 120_000, 0, 1, [1, 1, 1]),
            1030507: ((305, 109, 116603), 45_000, 0, 1, [1, 0, 1]),
        }
        hero_ids = {107: 1037, 305: 1019, 109: 1084, 104: 1011, 116603: 1166}

        with self.temporary() as directory:
            blocked_directory = Path(directory) / "blocked"
            blocked_directory.mkdir()
            blocked = self.harness(str(blocked_directory), [row(1030411)])
            self.assertFalse(chapters.can_enter_battle(providers(blocked), 1030501))

            harness = self.harness(directory, [row(1030412)], cutscenes=True)
            harness.plan._base_balances[4] = 2_000
            harness.plan._base_balances[2] = 2_000
            before = providers(harness)

            def read_scene(story_id):
                return self.decode(12003, harness.request(12002, {"story_id": story_id}))["result"]

            for stage_id in stage_ids:
                stage_scenes = scenes[stage_id]
                is_battle = stage_id in battles
                if is_battle:
                    entered = harness.enter(stage_id)
                    self.assertEqual(self.decode(54031, entered)["result"], 0)
                    player = self.decode(54003, entered)["player_info"][
                        "player_battle_info"]["hero_list"]
                    standard_ids, elapsed_ms, dead_count, resurrect_times, expected_stars = battles[stage_id]
                    self.assertEqual([hero["hero_base_info"]["id"] for hero in player],
                                     list(standard_ids))
                    self.assertEqual([hero["hero_type"] for hero in player],
                                     [2] * len(standard_ids))
                    session = harness.plan._battle_sessions.current()
                    self.assertEqual(session.hero_ids,
                                     tuple(hero_ids[standard_id] for standard_id in standard_ids))
                else:
                    entered = self.decode(54035, harness.request(
                        54034, {"stage_id": stage_id, "activity_id": 0},
                    ))
                    self.assertEqual(entered["result"], 0)
                    session = harness.plan._battle_sessions.current()

                self.assertEqual(read_scene(stage_scenes[0]), 0)
                committed_pre_story = harness.plan._settings_store.snapshot()
                self.assertEqual(read_scene(stage_scenes[0]), 0)
                self.assertEqual(harness.plan._settings_store.snapshot(), committed_pre_story)

                for post_story in stage_scenes[1:]:
                    before_locked_read = harness.plan._settings_store.snapshot()
                    self.assertEqual(read_scene(post_story), 2)
                    self.assertEqual(harness.plan._settings_store.snapshot(), before_locked_read)

                if is_battle:
                    harness.attach_report(session, elapsed_ms=elapsed_ms,
                                          dead_count=dead_count,
                                          resurrect_times=resurrect_times)
                settled = harness.settle(session.battle_id)
                result = self.decode(54033, settled)["battle_result"]
                self.assertEqual(result["dest"], stage_id)
                expected_rewards = battle_rewards if is_battle else story_rewards
                self.assertEqual(result["all_drop_list"][0]["gain_list"],
                                 expected_rewards)
                if is_battle:
                    self.assertEqual([star["is_achieve"] for star in result["star_list"]],
                                     expected_stars)

                for post_story in stage_scenes[1:]:
                    self.assertEqual(read_scene(post_story), 0)
                    committed = harness.plan._settings_store.snapshot()
                    self.assertEqual(read_scene(post_story), 0)
                    self.assertEqual(harness.plan._settings_store.snapshot(), committed)
                self.assertEqual(next(item for item in chapter_rows(harness)
                                      if item["id"] == stage_id)["clear_times"], 1)

            after = providers(harness)
            progress = {item["id"]: item for item in chapter_rows(harness)}
            self.assertEqual(set(progress), {1030412, *stage_ids})
            self.assertEqual(balance(after, 1) - balance(before, 1), 400)
            self.assertEqual(balance(after, 4) - balance(before, 4), -240)
            self.assertEqual(balance(after, 2) - balance(before, 2), 27_500)
            self.assertEqual(balance(after, 40103) - balance(before, 40103), 6)
            self.assertEqual(balance(after, 40202) - balance(before, 40202), 36)
            self.assertEqual(balance(after, 35004) - balance(before, 35004), 6)
            self.assertEqual(balance(after, 40102) - balance(before, 40102), 6)
            self.assertEqual(after[23009]["total_exp"], before[23009]["total_exp"] + 240)
            self.assertEqual(progress[1030504]["star_list"], [1, 1, 0])
            self.assertEqual(progress[1030507]["star_list"], [1, 0, 1])
            completed_story_ids = set(harness.plan._settings_store.snapshot()["story_completions"])
            self.assertTrue({story for stage_scenes in scenes.values()
                             for story in stage_scenes} <= completed_story_ids)

            replay = harness.enter(1030504)
            self.assertEqual(self.decode(54031, replay)["result"], 0)
            replay_session = harness.plan._battle_sessions.current()
            replay_before = providers(harness)
            harness.attach_report(replay_session, elapsed_ms=45_000,
                                 resurrect_times=1)
            replay_result = self.decode(54033, harness.settle(
                replay_session.battle_id))["battle_result"]
            replay_after = providers(harness)
            self.assertEqual(replay_result["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(next(item for item in chapter_rows(harness)
                                  if item["id"] == 1030504),
                             {"id": 1030504, "clear_times": 2, "star_list": [1, 1, 1]})
            self.assertEqual(balance(replay_after, 4), balance(replay_before, 4))
            self.assertEqual(balance(replay_after, 2), balance(replay_before, 2) - 100)

    def test_chapter_five_omitted_resurrection_udp_field_settles_as_explicit_zero(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030412), row(1030506)])
            harness.plan._base_balances[4] = 2_000
            harness.plan._base_balances[2] = 2_000
            before = providers(harness)
            entered = harness.enter(1030507)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            session = harness.plan._battle_sessions.current()
            harness.plan._battle_sessions.ready(_PEER, _PLAYER_ID, session.battle_id)
            endpoint = BattleEndpoint(harness.plan._battle_sessions)
            endpoint._application(
                _PEER, SimpleNamespace(ready=True),
                AppFrame(1, 132, _ordinary_mainline_udp_report(session), 1),
            )
            self.assertIs(type(session.report), PrologueReportWithResurrection)
            self.assertEqual(session.report.resurrect_times, 0)

            result = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
            self.assertEqual([star["is_achieve"] for star in result["star_list"]], [1, 1, 1])
            after = providers(harness)
            self.assertEqual(balance(after, 2), balance(before, 2) + 4_000)
            transaction = next(
                tx for tx in reversed(harness.plan._settings_store.snapshot()["role_transactions"])
                if tx["kind"] == "chapter_mainline_clear" and tx["target_id"] == 1030507
            )
            self.assertEqual(transaction["request"]["resurrect_times"], 0)

    def test_chapter_five_missing_udp_report_and_insufficient_resurrection_fee_are_rejected(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030412)])
            harness.plan._base_balances[4] = 2_000
            harness.plan._base_balances[2] = 2_000
            entered = harness.enter(1030501)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            session = harness.plan._battle_sessions.current()
            values_before = providers(harness)
            settings_before = harness.plan._settings_store.snapshot()
            result = self.decode(54033, harness.settle(session.battle_id))
            self.assertEqual(result["result"], 2)
            self.assertEqual(providers(harness), values_before)
            self.assertEqual(harness.plan._settings_store.snapshot(), settings_before)

            self.assertIsNone(chapters.make_mainline_transaction(
                values_before, 1030501, 99, 1, 45_000, 0, _NOW + 1,
            ))
            with self.assertRaisesRegex(ValueError, "battle-resurrection-unreported"):
                chapters.battle_stars(1, 45_000, 0, stage_id=1030507)

            insufficient_directory = Path(directory) / "insufficient-fee"
            insufficient_directory.mkdir()
            insufficient = self.harness(str(insufficient_directory), [row(1030412)])
            insufficient.plan._base_balances[4] = 2_000
            insufficient.plan._base_balances[2] = 99
            entered = insufficient.enter(1030501)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            fee_session = insufficient.plan._battle_sessions.current()
            fee_values_before = providers(insufficient)
            fee_settings_before = insufficient.plan._settings_store.snapshot()
            insufficient.attach_report(fee_session, resurrect_times=1)
            fee_result = self.decode(54033, insufficient.settle(fee_session.battle_id))
            self.assertEqual(fee_result["result"], 2)
            self.assertEqual(providers(insufficient), fee_values_before)
            self.assertEqual(insufficient.plan._settings_store.snapshot(), fee_settings_before)

    def test_chapter_six_entry_chain_first_clear_replay_failure_and_mixed_owned_exp(self):
        from v5_server.business import h07_character_growth_rules as growth
        from v5_server.business import h08_prologue_rules

        fallback = [{"id": 1, "num": 50}, {"id": 2, "num": 1000}]
        drop_rewards = {
            1010603: [
                {"id": 1, "num": 150}, {"id": 2, "num": 10_000},
                {"id": 40103, "num": 2}, {"id": 40202, "num": 12},
                {"id": 35004, "num": 2}, {"id": 40102, "num": 3},
            ],
            1010607: [
                {"id": 1, "num": 200}, {"id": 2, "num": 14_000},
                {"id": 40103, "num": 3}, {"id": 40202, "num": 18},
                {"id": 35004, "num": 3}, {"id": 40102, "num": 3},
            ],
            1010613: [
                {"id": 1, "num": 300}, {"id": 2, "num": 24_000},
                {"id": 40103, "num": 6}, {"id": 40202, "num": 36},
                {"id": 35004, "num": 6},
            ],
        }
        resurrection_counts = {1010602: 1, 1010603: 1, 1010610: 1, 1010611: 1}
        scenes = {
            1010601: {"pre": (101060101,), "post": ()},
            1010602: {"pre": (101060201,), "post": ()},
            1010603: {"pre": (101060301,), "post": ()},
            1010604: {"pre": (101060401,), "post": ()},
            1010605: {"pre": (101060501,), "post": ()},
            1010606: {"pre": (101060601,), "post": ()},
            1010607: {"pre": (101060701,), "post": ()},
            1010608: {"pre": (101060801,), "post": ()},
            1010609: {"pre": (101060901,), "post": ()},
            1010610: {"pre": (101061001,), "post": ()},
            1010611: {"pre": (101061101,), "post": ()},
            1010612: {"pre": (101061201,), "post": (101061202,)},
            1010613: {"pre": (101061301,), "post": (101061302,)},
        }
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030508)], cutscenes=True,
                                   owned_level=1)
            harness.plan._base_balances[4] = 2_000
            harness.plan._base_balances[2] = 2_000
            before = providers(harness)
            owned_hero_id = before[14009]["hero_info_list"][0]["hero_base_info"]["id"]
            seen_story_ids = set()

            def read_scene(story_id):
                return self.decode(12003, harness.request(
                    12002, {"story_id": story_id},
                ))["result"]

            for stage_id in range(1010601, 1010614):
                with self.subTest(stage_id=stage_id):
                    if stage_id in (1010601, 1010607):
                        entered = self.decode(54035, harness.request(54034, {
                            "stage_id": stage_id, "activity_id": 0,
                        }))
                        self.assertEqual(entered["result"], 0)
                        session = harness.plan._battle_sessions.current()
                    else:
                        if stage_id == 1010602:
                            # A trial hero's real hero ID cannot also appear in
                            # an owned open slot: the client would send duplicate
                            # battle-stat IDs. Reject it before issuing a ticket.
                            invalid = prologue_tests._prologue_common(stage_id)
                            invalid["hero_list"].append({
                                "hero_id": 1050, "hero_type": 1, "owner_id": _PLAYER_ID,
                            })
                            invalid_before = providers(harness)
                            invalid_settings = harness.plan._settings_store.snapshot()
                            previous_session = harness.plan._battle_sessions.current()
                            rejected = self.decode(54031, harness.request(54030, {
                                "common_info": invalid, "is_restarted_battle": 0,
                            }))
                            self.assertEqual(rejected["result"], 2)
                            self.assertEqual(harness.plan._battle_sessions.current(), previous_session)
                            self.assertEqual(providers(harness), invalid_before)
                            self.assertEqual(harness.plan._settings_store.snapshot(), invalid_settings)

                            common = prologue_tests._prologue_common(stage_id)
                            common["hero_list"].append({
                                "hero_id": owned_hero_id, "hero_type": 1,
                                "owner_id": _PLAYER_ID,
                            })
                            entered = harness.request(54030, {
                                "common_info": common, "is_restarted_battle": 0,
                            })
                        elif stage_id in h08_prologue_rules.CHAPTER_SIX_OWNED_STAGES:
                            common = prologue_tests._prologue_common(stage_id)
                            common["hero_list"].append({
                                "hero_id": owned_hero_id, "hero_type": 1,
                                "owner_id": _PLAYER_ID,
                            })
                            entered = harness.request(54030, {
                                "common_info": common, "is_restarted_battle": 0,
                            })
                        else:
                            entered = harness.enter(stage_id)
                        self.assertEqual(self.decode(54031, entered)["result"], 0)
                        session = harness.plan._battle_sessions.current()
                        self.assertEqual(session.stage_id, stage_id)
                        if stage_id == 1010602:
                            self.assertEqual(session.hero_ids,
                                             (1050, 1093, owned_hero_id))
                            self.assertEqual(session.owned_hero_ids, (owned_hero_id,))
                            actual_heroes = self.decode(54003, entered)["player_info"]\
                                ["player_battle_info"]["hero_list"]
                            self.assertEqual(
                                [hero["hero_base_info"]["id"] for hero in actual_heroes],
                                [111, 113, owned_hero_id],
                            )

                    self.assertEqual(session.stage_id, stage_id)
                    pre_story = scenes[stage_id]["pre"][0]
                    self.assertEqual(read_scene(pre_story), 0)
                    seen_story_ids.add(pre_story)
                    committed_pre_story = harness.plan._settings_store.snapshot()
                    self.assertEqual(read_scene(pre_story), 0)
                    self.assertEqual(harness.plan._settings_store.snapshot(), committed_pre_story)
                    for post_story in scenes[stage_id]["post"]:
                        locked_before = harness.plan._settings_store.snapshot()
                        self.assertEqual(read_scene(post_story), 2)
                        self.assertEqual(harness.plan._settings_store.snapshot(), locked_before)

                    if stage_id not in (1010601, 1010607):
                        elapsed_ms = 150_000 if stage_id in (1010606, 1010612, 1010613) else 120_000
                        resurrect_times = resurrection_counts.get(stage_id, 0)
                        harness.attach_report(session, elapsed_ms=elapsed_ms,
                                              dead_count=1 if stage_id == 1010602 else 0,
                                              resurrect_times=resurrect_times)
                    settled = harness.settle(session.battle_id)
                    result = self.decode(54033, settled)["battle_result"]

                    self.assertEqual(result["dest"], stage_id)
                    self.assertEqual(result["all_drop_list"][0]["gain_list"],
                                     drop_rewards.get(stage_id, fallback))
                    expected_stars = {
                        1010602: [1, 1, 1], 1010603: [1, 0, 1],
                        1010610: [1, 0, 1], 1010611: [1, 0, 1],
                    }.get(stage_id, [1] if stage_id in (1010601, 1010607)
                          else [1, 1, 1])
                    self.assertEqual([star["is_achieve"] for star in result["star_list"]],
                                     expected_stars)
                    self.assertEqual(next(item for item in chapter_rows(harness)
                                          if item["id"] == stage_id)["clear_times"], 1)

                    for post_story in scenes[stage_id]["post"]:
                        self.assertEqual(read_scene(post_story), 0)
                        seen_story_ids.add(post_story)
                        committed_post_story = harness.plan._settings_store.snapshot()
                        self.assertEqual(read_scene(post_story), 0)
                        self.assertEqual(harness.plan._settings_store.snapshot(),
                                         committed_post_story)

                    if stage_id == 1010602:
                        after_mixed = providers(harness)
                        before_heroes = {
                            item["hero_base_info"]["id"]: item
                            for item in before[14009]["hero_info_list"]
                        }
                        after_heroes = {
                            item["hero_base_info"]["id"]: item
                            for item in after_mixed[14009]["hero_info_list"]
                        }
                        expected_exp = min(
                            80,
                            growth.HERO_LEVEL_EXP_SUM[-1]
                            - before_heroes[owned_hero_id]["hero_base_info"]["exp"],
                        )
                        self.assertEqual(
                            after_heroes[owned_hero_id]["hero_base_info"]["exp"]
                            - before_heroes[owned_hero_id]["hero_base_info"]["exp"],
                            expected_exp,
                        )
                        for hero_id in before_heroes.keys() - {owned_hero_id}:
                            self.assertEqual(after_heroes[hero_id], before_heroes[hero_id])

            self.assertEqual(seen_story_ids, {
                story_id for row in scenes.values()
                for story_id in row["pre"] + row["post"]
            })

            after = providers(harness)
            self.assertEqual(balance(after, 1) - balance(before, 1), 1_150)
            self.assertEqual(balance(after, 2) - balance(before, 2), 57_600)
            self.assertEqual(balance(after, 4) - balance(before, 4), -440)
            self.assertEqual(balance(after, 40103) - balance(before, 40103), 11)
            self.assertEqual(balance(after, 40202) - balance(before, 40202), 66)
            self.assertEqual(balance(after, 35004) - balance(before, 35004), 11)
            self.assertEqual(balance(after, 40102) - balance(before, 40102), 6)
            self.assertEqual(after[23009]["total_exp"] - before[23009]["total_exp"], 440)

            replay = harness.enter(1010603)
            self.assertEqual(self.decode(54031, replay)["result"], 0)
            replay_session = harness.plan._battle_sessions.current()
            replay_before = providers(harness)
            harness.attach_report(replay_session, elapsed_ms=120_000,
                                  resurrect_times=2)
            replay_result = self.decode(54033, harness.settle(
                replay_session.battle_id))["battle_result"]
            replay_after = providers(harness)
            self.assertEqual(replay_result["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual([star["is_achieve"] for star in replay_result["star_list"]],
                             [1, 0, 1])
            self.assertEqual(balance(replay_after, 4), balance(replay_before, 4))
            self.assertEqual(balance(replay_after, 2), balance(replay_before, 2) - 200)
            self.assertEqual(replay_after[23009], replay_before[23009])

            replay = harness.enter(1010603)
            replay_session = harness.plan._battle_sessions.current()
            harness.attach_report(replay_session, elapsed_ms=120_000, resurrect_times=0)
            replay_result = self.decode(54033, harness.settle(
                replay_session.battle_id))["battle_result"]
            self.assertEqual(replay_result["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual([star["is_achieve"] for star in replay_result["star_list"]],
                             [1, 1, 1])
            self.assertEqual(next(item for item in chapter_rows(harness)
                                  if item["id"] == 1010603),
                             {"id": 1010603, "clear_times": 3, "star_list": [1, 1, 1]})

            story_replay, _battle_id = self.story(harness, 1010607)
            story_result = self.decode(54033, story_replay)["battle_result"]
            self.assertEqual(story_result["all_drop_list"][0].get("gain_list", []), [])

            failure_entered = harness.enter(1010602)
            self.assertEqual(self.decode(54031, failure_entered)["result"], 0)
            failure_session = harness.plan._battle_sessions.current()
            failure_before = providers(harness)
            failure_settings = harness.plan._settings_store.snapshot()
            harness.attach_report(failure_session, outcome=3, elapsed_ms=120_000,
                                  resurrect_times=1)
            failed = self.decode(54033, harness.settle(failure_session.battle_id))
            self.assertEqual(failed["result"], 0)
            self.assertEqual(failed["battle_result"]["result"], 3)
            self.assertEqual([star["is_achieve"]
                              for star in failed["battle_result"]["star_list"]], [0, 0, 0])
            self.assertEqual(providers(harness), failure_before)
            self.assertEqual(harness.plan._settings_store.snapshot(), failure_settings)

    def test_chapter_six_omitted_resurrection_field_defaults_to_zero_for_all_six_stages(self):
        from v5_server.business import h08_story_rules

        stages = (1010602, 1010603, 1010610, 1010611, 1010612, 1010613)
        for stage_id in stages:
            with self.subTest(stage_id=stage_id), self.temporary() as directory:
                stage_directory = Path(directory) / str(stage_id)
                stage_directory.mkdir()
                harness = self.harness(
                    str(stage_directory), [row(1030508), row(stage_id - 1)],
                )
                harness.plan._base_balances[4] = 1_000
                harness.plan._base_balances[2] = 50_000
                before = providers(harness)
                entered = harness.enter(stage_id)
                self.assertEqual(self.decode(54031, entered)["result"], 0)
                session = harness.plan._battle_sessions.current()
                harness.plan._battle_sessions.ready(_PEER, _PLAYER_ID, session.battle_id)
                endpoint = BattleEndpoint(harness.plan._battle_sessions)
                endpoint._application(
                    _PEER, SimpleNamespace(ready=True),
                    AppFrame(1, 132, _ordinary_mainline_udp_report(session), 1),
                )
                self.assertIs(type(session.report), PrologueReportWithResurrection)
                self.assertEqual(session.report.resurrect_times, 0)

                result = self.decode(54033, harness.settle(session.battle_id))
                self.assertEqual(result["result"], 0)
                after = providers(harness)
                expected_reward = dict(
                    h08_story_rules.MAINLINE_STAGES[stage_id]["rewards"],
                )[2]
                self.assertEqual(balance(after, 2) - balance(before, 2), expected_reward)
                transaction = next(
                    tx for tx in reversed(harness.plan._settings_store.snapshot()["role_transactions"])
                    if tx["kind"] == "chapter_mainline_clear" and tx["target_id"] == stage_id
                )
                self.assertEqual(transaction["request"]["resurrect_times"], 0)

    def test_chapter_six_no_udp_report_and_insufficient_resurrection_fee_are_rejected(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1030508), row(1010601)],
                                   owned_level=1)
            harness.plan._base_balances[4] = 1_000
            harness.plan._base_balances[2] = 1_000
            entered = harness.enter(1010602)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            session = harness.plan._battle_sessions.current()
            values_before = providers(harness)
            settings_before = harness.plan._settings_store.snapshot()
            result = self.decode(54033, harness.settle(session.battle_id))
            self.assertEqual(result["result"], 2)
            self.assertEqual(providers(harness), values_before)
            self.assertEqual(harness.plan._settings_store.snapshot(), settings_before)
            self.assertIsNone(chapters.make_mainline_transaction(
                values_before, 1010602, 99, 1, 45_000, 0, _NOW + 1,
            ))
            with self.assertRaisesRegex(ValueError, "battle-resurrection-unreported"):
                chapters.battle_stars(1, 45_000, 0, stage_id=1010602)

            insufficient_directory = Path(directory) / "insufficient-fee"
            insufficient_directory.mkdir()
            insufficient = self.harness(
                str(insufficient_directory), [row(1030508), row(1010601)],
                owned_level=1,
            )
            insufficient.plan._base_balances[4] = 1_000
            insufficient.plan._base_balances[2] = 99
            entered = insufficient.enter(1010602)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            fee_session = insufficient.plan._battle_sessions.current()
            fee_values_before = providers(insufficient)
            fee_settings_before = insufficient.plan._settings_store.snapshot()
            insufficient.attach_report(fee_session, resurrect_times=1)
            fee_result = self.decode(54033, insufficient.settle(fee_session.battle_id))
            self.assertEqual(fee_result["result"], 2)
            self.assertEqual(providers(insufficient), fee_values_before)
            self.assertEqual(insufficient.plan._settings_store.snapshot(), fee_settings_before)

    def test_new_chapter_six_story_7_first_clear_cannot_skip_chapter_or_stage_prerequisites(self):
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1010606)], cutscenes=True)
            before = harness.plan._settings_store.snapshot()
            entered = self.decode(54035, harness.request(54034, {
                "stage_id": 1010607, "activity_id": 0,
            }))
            self.assertEqual(entered["result"], 2)
            self.assertIsNone(harness.plan._battle_sessions.current())
            self.assertEqual(harness.plan._settings_store.snapshot(), before)

    def test_chapter_seven_eight_complete_chain_first_clear_repeats_stars_and_scenes(self):
        from collections import Counter
        from v5_server.business import h08_prologue_rules
        from v5_server.business import h08_story_rules

        scenes = {
            1010701: {"pre": (101070101,), "post": ()},
            1010702: {"pre": (), "post": ()},
            1010703: {"pre": (101070301,), "post": ()},
            1010704: {"pre": (), "post": ()},
            1010705: {"pre": (), "post": (101070502,)},
            1010706: {"pre": (), "post": ()},
            1010707: {"pre": (101070701,), "post": ()},
            1010708: {"pre": (101070801,), "post": ()},
            1010709: {"pre": (101070901,), "post": ()},
            1010710: {"pre": (101071001,), "post": (101071002,)},
            1010801: {"pre": (101080101,), "post": ()},
            1010802: {"pre": (101080201,), "post": ()},
            1010803: {"pre": (), "post": ()},
            1010804: {"pre": (101080401,), "post": ()},
            1010805: {"pre": (), "post": ()},
            1010806: {"pre": (101080601,), "post": ()},
            1010807: {"pre": (101080701,), "post": (101080702,)},
            1010808: {"pre": (101080803,), "post": ()},
            1010809: {"pre": (101080901,), "post": ()},
            1010810: {"pre": (101081001,), "post": ()},
            1010811: {"pre": (101081101,), "post": ()},
        }
        battle_stages = list(range(1010701, 1010711)) + list(range(1010801, 1010811))
        with self.temporary() as directory:
            harness = self.harness(directory, [row(1010613)], cutscenes=True,
                                   owned_level=1)
            harness.plan._base_balances[4] = 5_000
            harness.plan._base_balances[2] = 50_000
            before = providers(harness)
            trial_standard = h08_prologue_rules.CHAPTER_SEVEN_EIGHT_TRIAL_DATA["standard"]
            fixed_real_heroes = {trial_standard[str(standard)]["hero_id"]
                                 for standard in (112, 114, 115)}
            owned_hero_id = next(
                hero["hero_base_info"]["id"]
                for hero in before[14009]["hero_info_list"]
                if hero["hero_base_info"]["id"] not in fixed_real_heroes
            )
            own_before = next(
                hero for hero in before[14009]["hero_info_list"]
                if hero["hero_base_info"]["id"] == owned_hero_id
            )
            seen_scenes = set()
            expected_rewards = Counter()

            def read_scene(story_id):
                return self.decode(12003, harness.request(
                    12002, {"story_id": story_id},
                ))["result"]

            for stage_id in battle_stages:
                with self.subTest(stage_id=stage_id):
                    common = prologue_tests._prologue_common(stage_id)
                    if stage_id == 1010703:
                        invalid_common = deepcopy(common)
                        invalid_common["hero_list"].append({
                            "hero_id": 1050, "hero_type": 1, "owner_id": _PLAYER_ID,
                        })
                        invalid_values = providers(harness)
                        invalid_settings = harness.plan._settings_store.snapshot()
                        previous_session = harness.plan._battle_sessions.current()
                        rejected = self.decode(54031, harness.request(54030, {
                            "common_info": invalid_common, "is_restarted_battle": 0,
                        }))
                        self.assertEqual(rejected["result"], 2)
                        self.assertEqual(harness.plan._battle_sessions.current(), previous_session)
                        self.assertEqual(providers(harness), invalid_values)
                        self.assertEqual(harness.plan._settings_store.snapshot(), invalid_settings)

                    use_owned = (stage_id in h08_prologue_rules.CHAPTER_SEVEN_EIGHT_OWNED_STAGES
                                 or stage_id in h08_prologue_rules.CHAPTER_SEVEN_EIGHT_HYBRID_STAGES
                                 and stage_id != 1010702)
                    if use_owned:
                        common["hero_list"].append({
                            "hero_id": owned_hero_id, "hero_type": 1,
                            "owner_id": _PLAYER_ID,
                        })
                    entry = harness.request(54030, {
                        "common_info": common, "is_restarted_battle": 0,
                    })
                    self.assertEqual(self.decode(54031, entry)["result"], 0)
                    session = harness.plan._battle_sessions.current()
                    self.assertEqual(session.stage_id, stage_id)
                    if stage_id == 1010703:
                        self.assertEqual(session.hero_ids, (1050, owned_hero_id))
                        cards = self.decode(54003, entry)["player_info"]\
                            ["player_battle_info"]["hero_list"]
                        self.assertEqual([card["hero_base_info"]["id"] for card in cards],
                                         [114, owned_hero_id])

                    for story_id in scenes[stage_id]["pre"]:
                        self.assertEqual(read_scene(story_id), 0)
                        seen_scenes.add(story_id)
                    settings_after_pre = harness.plan._settings_store.snapshot()
                    for story_id in scenes[stage_id]["pre"]:
                        self.assertEqual(read_scene(story_id), 0)
                    self.assertEqual(harness.plan._settings_store.snapshot(), settings_after_pre)
                    for story_id in scenes[stage_id]["post"]:
                        settings_before_post = harness.plan._settings_store.snapshot()
                        self.assertEqual(read_scene(story_id), 2)
                        self.assertEqual(harness.plan._settings_store.snapshot(), settings_before_post)

                    resurrect_times = 1 if stage_id == 1010709 else 1 if stage_id == 1010809 else 0
                    elapsed_ms = (150_000 if h08_story_rules.MAINLINE_STAGES[stage_id]["seconds"] == 150
                                  else 120_000)
                    before_stage = providers(harness)
                    harness.attach_report(
                        session, elapsed_ms=elapsed_ms, dead_count=0,
                        resurrect_times=resurrect_times,
                    )
                    settled = harness.settle(session.battle_id)
                    result = self.decode(54033, settled)["battle_result"]
                    expected = [
                        {"id": item_id, "num": amount}
                        for item_id, amount in h08_story_rules.MAINLINE_STAGES[stage_id]["rewards"]
                    ]
                    self.assertEqual(result["all_drop_list"][0]["gain_list"], expected)
                    expected_stars = [1] * h08_story_rules.MAINLINE_STAGES[stage_id]["stars"]
                    if stage_id in (1010709, 1010809):
                        expected_stars[1] = 0
                    self.assertEqual([star["is_achieve"] for star in result["star_list"]],
                                     expected_stars)
                    for item in expected:
                        expected_rewards[item["id"]] += item["num"]
                    progress = next(item for item in chapter_rows(harness)
                                    if item["id"] == stage_id)
                    self.assertEqual(progress["clear_times"], 1)
                    after_stage = providers(harness)
                    replayed = self.decode(54033, harness.settle(session.battle_id))
                    self.assertEqual(replayed["battle_result"], result)
                    self.assertEqual(providers(harness), after_stage)

                    for story_id in scenes[stage_id]["post"]:
                        self.assertEqual(read_scene(story_id), 0)
                        seen_scenes.add(story_id)
                        settings_after_post = harness.plan._settings_store.snapshot()
                        self.assertEqual(read_scene(story_id), 0)
                        self.assertEqual(harness.plan._settings_store.snapshot(), settings_after_post)

                    if stage_id == 1010705:
                        own_after = next(
                            hero for hero in after_stage[14009]["hero_info_list"]
                            if hero["hero_base_info"]["id"] == owned_hero_id
                        )
                        self.assertEqual(
                            own_after["hero_base_info"]["exp"] - own_before["hero_base_info"]["exp"],
                            sum(
                                h08_story_rules.MAINLINE_STAGES[earlier]["hero_exp"]
                                for earlier in battle_stages[:battle_stages.index(stage_id)]
                                if (earlier in h08_prologue_rules.CHAPTER_SEVEN_EIGHT_OWNED_STAGES
                                    or earlier in h08_prologue_rules.CHAPTER_SEVEN_EIGHT_HYBRID_STAGES
                                    and earlier != 1010702)
                            ) + h08_story_rules.MAINLINE_STAGES[stage_id]["hero_exp"],
                        )

            story_enter = self.decode(54035, harness.request(54034, {
                "stage_id": 1010811, "activity_id": 0,
            }))
            self.assertEqual(story_enter["result"], 0)
            story_session = harness.plan._battle_sessions.current()
            self.assertEqual(read_scene(101081101), 0)
            seen_scenes.add(101081101)
            story_frames = harness.settle(story_session.battle_id)
            story_result = self.decode(54033, story_frames)["battle_result"]
            self.assertEqual(story_result["all_drop_list"][0]["gain_list"], [
                {"id": item_id, "num": amount}
                for item_id, amount in h08_story_rules.MAINLINE_STAGES[1010811]["rewards"]
            ])
            for item_id, amount in h08_story_rules.MAINLINE_STAGES[1010811]["rewards"]:
                expected_rewards[item_id] += amount
            self.assertEqual(read_scene(101081101), 0)
            settings_after_story = harness.plan._settings_store.snapshot()
            self.assertEqual(read_scene(101081101), 0)
            self.assertEqual(harness.plan._settings_store.snapshot(), settings_after_story)
            self.assertEqual(seen_scenes, {
                story_id for row_data in scenes.values()
                for story_id in row_data["pre"] + row_data["post"]
            })

            after = providers(harness)
            for item_id, amount in expected_rewards.items():
                self.assertEqual(balance(after, item_id) - balance(before, item_id),
                                 amount - (100 if item_id == 2 else 0))
            self.assertEqual(balance(after, 4) - balance(before, 4), -40 * len(battle_stages))
            self.assertEqual(after[23009]["total_exp"] - before[23009]["total_exp"],
                             40 * len(battle_stages))

            for stage_id in (1010709, 1010809):
                common = prologue_tests._prologue_common(stage_id)
                common["hero_list"].append({
                    "hero_id": owned_hero_id, "hero_type": 1, "owner_id": _PLAYER_ID,
                })
                before_replay = providers(harness)
                entered = harness.request(54030, {
                    "common_info": common, "is_restarted_battle": 0,
                })
                self.assertEqual(self.decode(54031, entered)["result"], 0)
                replay_session = harness.plan._battle_sessions.current()
                replay_elapsed_ms = 120_000 if stage_id == 1010709 else 150_000
                harness.attach_report(replay_session, elapsed_ms=replay_elapsed_ms,
                                      resurrect_times=0)
                replay_result = self.decode(54033, harness.settle(
                    replay_session.battle_id))["battle_result"]
                self.assertEqual(replay_result["all_drop_list"][0].get("gain_list", []), [])
                self.assertEqual([star["is_achieve"] for star in replay_result["star_list"]],
                                 [1, 1, 1])
                after_replay = providers(harness)
                self.assertEqual(balance(after_replay, 1), balance(before_replay, 1))
                self.assertEqual(balance(after_replay, 2), balance(before_replay, 2))
                self.assertEqual(balance(after_replay, 4), balance(before_replay, 4))
                self.assertEqual(after_replay[23009], before_replay[23009])
                self.assertEqual(next(item for item in chapter_rows(harness)
                                      if item["id"] == stage_id)["star_list"], [1, 1, 1])

            story_replay = self.decode(54035, harness.request(54034, {
                "stage_id": 1010811, "activity_id": 0,
            }))
            self.assertEqual(story_replay["result"], 0)
            replay_session = harness.plan._battle_sessions.current()
            replay_result = self.decode(54033, harness.settle(
                replay_session.battle_id))["battle_result"]
            self.assertEqual(replay_result["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(next(item for item in chapter_rows(harness)
                                  if item["id"] == 1010811)["clear_times"], 2)

    def test_chapter_seven_eight_failure_lock_and_legacy_clear_replay(self):
        from v5_server.business import h08_prologue_rules

        def create_harness(directory, name, rows, **kwargs):
            target = Path(directory) / name
            target.mkdir()
            return self.harness(target, rows, **kwargs)

        with self.temporary() as directory:
            blocked = create_harness(directory, "blocked", [row(1010606)], cutscenes=True)
            own = providers(blocked)[14009]["hero_info_list"][0]["hero_base_info"]["id"]
            common = prologue_tests._prologue_common(1010701)
            common["hero_list"].append({"hero_id": own, "hero_type": 1, "owner_id": _PLAYER_ID})
            before = blocked.plan._settings_store.snapshot()
            rejected = self.decode(54031, blocked.request(54030, {
                "common_info": common, "is_restarted_battle": 0,
            }))
            self.assertEqual(rejected["result"], 2)
            self.assertIsNone(blocked.plan._battle_sessions.current())
            self.assertEqual(blocked.plan._settings_store.snapshot(), before)

            chapter_eight_locked = create_harness(
                directory, "chapter-eight-locked", [row(1010701)],
            )
            before = chapter_eight_locked.plan._settings_store.snapshot()
            rejected = self.decode(54031, chapter_eight_locked.enter(1010801))
            self.assertEqual(rejected["result"], 2)
            self.assertEqual(chapter_eight_locked.plan._settings_store.snapshot(), before)

            failed = create_harness(
                directory, "failed", [row(1010613), row(1010701)], owned_level=1,
            )
            failed.plan._base_balances[4] = 1_000
            failed.plan._base_balances[2] = 1_000
            entered = failed.enter(1010702)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            session = failed.plan._battle_sessions.current()
            before_values = providers(failed)
            before_settings = failed.plan._settings_store.snapshot()
            failed.attach_report(session, outcome=3, elapsed_ms=120_000,
                                 resurrect_times=1)
            result = self.decode(54033, failed.settle(session.battle_id))
            self.assertEqual(result["result"], 0)
            self.assertEqual(result["battle_result"]["result"], 3)
            self.assertEqual([star["is_achieve"] for star in result["battle_result"]["star_list"]],
                             [0, 0, 0])
            self.assertEqual(providers(failed), before_values)
            self.assertEqual(failed.plan._settings_store.snapshot(), before_settings)

            legacy = create_harness(directory, "legacy-battle", [row(1010707)])
            legacy.plan._base_balances[4] = 5_000
            entered = legacy.enter(1010707)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            session = legacy.plan._battle_sessions.current()
            legacy.attach_report(session, elapsed_ms=120_000, resurrect_times=0)
            replay = self.decode(54033, legacy.settle(session.battle_id))["battle_result"]
            self.assertEqual(replay["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(next(item for item in chapter_rows(legacy)
                                  if item["id"] == 1010707)["clear_times"], 2)

            legacy_story = create_harness(
                directory, "legacy-story", [row(1010811)], cutscenes=True,
            )
            entered = self.decode(54035, legacy_story.request(54034, {
                "stage_id": 1010811, "activity_id": 0,
            }))
            self.assertEqual(entered["result"], 0)
            session = legacy_story.plan._battle_sessions.current()
            result = self.decode(54033, legacy_story.settle(session.battle_id))["battle_result"]
            self.assertEqual(result["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(next(item for item in chapter_rows(legacy_story)
                                  if item["id"] == 1010811)["clear_times"], 2)

    def test_chapter_seven_eight_missing_resurrection_count_and_insufficient_fee(self):
        from v5_server.business import h08_story_rules

        test_cases = (
            (1010702, [row(1010613), row(1010701)], False),
            (1010709, [row(1010613), row(1010708)], True),
            (1010809, [row(1010710), row(1010808)], True),
        )
        for stage_id, rows, is_owned in test_cases:
            with self.subTest(stage_id=stage_id), self.temporary() as directory:
                target = Path(directory) / str(stage_id)
                target.mkdir()
                harness = self.harness(target, rows, owned_level=1)
                harness.plan._base_balances[4] = 1_000
                harness.plan._base_balances[2] = 10_000
                before = providers(harness)
                common = prologue_tests._prologue_common(stage_id)
                if is_owned:
                    own = next(hero["hero_base_info"]["id"]
                               for hero in before[14009]["hero_info_list"]
                               if hero["hero_base_info"]["id"] not in {1050, 1058, 1099})
                    common["hero_list"].append({
                        "hero_id": own, "hero_type": 1, "owner_id": _PLAYER_ID,
                    })
                entered = harness.request(54030, {
                    "common_info": common, "is_restarted_battle": 0,
                })
                self.assertEqual(self.decode(54031, entered)["result"], 0)
                session = harness.plan._battle_sessions.current()
                harness.plan._battle_sessions.ready(_PEER, _PLAYER_ID, session.battle_id)
                endpoint = BattleEndpoint(harness.plan._battle_sessions)
                endpoint._application(
                    _PEER, SimpleNamespace(ready=True),
                    AppFrame(1, 132, _ordinary_mainline_udp_report(session), 1),
                )
                self.assertIs(type(session.report), PrologueReportWithResurrection)
                self.assertEqual(session.report.resurrect_times, 0)
                result = self.decode(54033, harness.settle(session.battle_id))
                self.assertEqual(result["result"], 0)
                transaction = next(
                    tx for tx in reversed(harness.plan._settings_store.snapshot()["role_transactions"])
                    if tx["kind"] == "chapter_mainline_clear" and tx["target_id"] == stage_id
                )
                self.assertEqual(transaction["request"]["resurrect_times"], 0)
                after = providers(harness)
                self.assertEqual(balance(after, 2) - balance(before, 2),
                                 h08_story_rules.MAINLINE_STAGES[stage_id]["rewards"][1][1])

        with self.temporary() as directory:
            insufficient = self.harness(
                directory, [row(1010710), row(1010808)], owned_level=1,
            )
            insufficient.plan._base_balances[4] = 1_000
            insufficient.plan._base_balances[2] = 99
            current = providers(insufficient)
            own = next(hero["hero_base_info"]["id"]
                       for hero in current[14009]["hero_info_list"]
                       if hero["hero_base_info"]["id"] not in {1050, 1058, 1099})
            common = prologue_tests._prologue_common(1010809)
            common["hero_list"].append({
                "hero_id": own, "hero_type": 1, "owner_id": _PLAYER_ID,
            })
            entered = insufficient.request(54030, {
                "common_info": common, "is_restarted_battle": 0,
            })
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            session = insufficient.plan._battle_sessions.current()
            insufficient.attach_report(session, elapsed_ms=150_000, resurrect_times=1)
            before_values = providers(insufficient)
            before_settings = insufficient.plan._settings_store.snapshot()
            result = self.decode(54033, insufficient.settle(session.battle_id))
            self.assertEqual(result["result"], 2)
            self.assertEqual(providers(insufficient), before_values)
            self.assertEqual(insufficient.plan._settings_store.snapshot(), before_settings)


    def test_chapter_nine_ten_owned_first_clear_repeat_and_failure(self):
        with self.temporary() as directory:
            first_path = Path(directory) / "first-clear"
            first_path.mkdir()
            harness = self.harness(first_path, [row(1010811)], cutscenes=True,
                                   owned_level=1)
            harness.plan._base_balances[4] = 5_000
            before = providers(harness)
            own_id = before[14009]["hero_info_list"][0]["hero_base_info"]["id"]
            common = prologue_tests._prologue_common(1010901, owner_id=_PLAYER_ID)
            common["hero_list"].append({
                "hero_id": own_id, "hero_type": 1, "owner_id": _PLAYER_ID,
            })
            entered = harness.request(54030, {
                "common_info": common, "is_restarted_battle": 0,
            })
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            session = harness.plan._battle_sessions.current()
            self.assertEqual(session.hero_ids, (own_id,))
            self.assertEqual(self.decode(12003, harness.request(
                12002, {"story_id": 101090101},
            ))["result"], 0)
            harness.attach_report(session, elapsed_ms=180_000, dead_count=2)
            first = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
            self.assertEqual([star["is_achieve"] for star in first["star_list"]], [1, 0, 0])
            self.assertEqual(first["all_drop_list"][0]["gain_list"], [
                {"id": 1, "num": 50}, {"id": 2, "num": 1000},
            ])
            progress = next(item for item in chapter_rows(harness) if item["id"] == 1010901)
            self.assertEqual(progress["clear_times"], 1)
            self.assertEqual(progress["star_list"], [1, 0, 0])
            after_first = providers(harness)
            first_hero = next(hero for hero in after_first[14009]["hero_info_list"]
                              if hero["hero_base_info"]["id"] == own_id)
            before_hero = next(hero for hero in before[14009]["hero_info_list"]
                               if hero["hero_base_info"]["id"] == own_id)
            self.assertEqual(first_hero["hero_base_info"]["exp"] - before_hero["hero_base_info"]["exp"], 80)

            repeat = harness.request(54030, {
                "common_info": common, "is_restarted_battle": 0,
            })
            self.assertEqual(self.decode(54031, repeat)["result"], 0)
            repeated_session = harness.plan._battle_sessions.current()
            before_repeat = providers(harness)
            harness.attach_report(repeated_session, elapsed_ms=80_000)
            replayed = self.decode(54033, harness.settle(repeated_session.battle_id))["battle_result"]
            self.assertEqual([star["is_achieve"] for star in replayed["star_list"]], [1, 1, 1])
            self.assertEqual(replayed["all_drop_list"][0].get("gain_list", []), [])
            progress = next(item for item in chapter_rows(harness) if item["id"] == 1010901)
            self.assertEqual(progress["clear_times"], 2)
            self.assertEqual(progress["star_list"], [1, 1, 1])
            after_repeat = providers(harness)
            self.assertEqual(balance(after_repeat, 4), balance(before_repeat, 4))
            self.assertEqual(balance(after_repeat, 1), balance(before_repeat, 1))
            self.assertEqual(balance(after_repeat, 2), balance(before_repeat, 2))

            failed_path = Path(directory) / "failed"
            failed_path.mkdir()
            failed = self.harness(failed_path, [row(1010811)], cutscenes=True,
                                  owned_level=1)
            failed.plan._base_balances[4] = 5_000
            failed_common = prologue_tests._prologue_common(1010901, owner_id=_PLAYER_ID)
            failed_common["hero_list"].append({
                "hero_id": own_id, "hero_type": 1, "owner_id": _PLAYER_ID,
            })
            self.assertEqual(self.decode(54031, failed.request(54030, {
                "common_info": failed_common, "is_restarted_battle": 0,
            }))["result"], 0)
            failed_session = failed.plan._battle_sessions.current()
            failed_values = providers(failed)
            failed_settings = failed.plan._settings_store.snapshot()
            failed.attach_report(failed_session, outcome=3, elapsed_ms=120_000,
                                 resurrect_times=0)
            result = self.decode(54033, failed.settle(failed_session.battle_id))
            self.assertEqual(result["battle_result"]["result"], 3)
            self.assertEqual(providers(failed), failed_values)
            self.assertEqual(failed.plan._settings_store.snapshot(), failed_settings)

    def test_chapter_nine_eight_fixed_trial_team_settles_without_owned_hero_credit(self):
        with self.temporary() as directory:
            rows = [row(1010811)] + [row(stage) for stage in range(1010901, 1010908)]
            harness = self.harness(directory, rows, cutscenes=True, owned_level=1)
            entered = harness.enter(1010908)
            self.assertEqual(self.decode(54031, entered)["result"], 0)
            cards = self.decode(54003, entered)["player_info"]["player_battle_info"]["hero_list"]
            self.assertEqual([card["hero_base_info"]["id"] for card in cards], [119, 120, 113])
            session = harness.plan._battle_sessions.current()
            self.assertEqual(session.hero_ids, (1099, 1050, 1093))
            self.assertEqual(session.owned_hero_ids, ())
            harness.attach_report(session, resurrect_times=0)
            result = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
            self.assertEqual(result["hero_id_list"], [1099, 1050, 1093])
            transaction = harness.plan._settings_store.snapshot()["role_transactions"][-1]
            self.assertFalse(transaction["request"].get("hero_ids"))

    def test_chapter_nine_ten_mixed_team_post_story_and_free_revive_npc(self):
        from v5_server.business import h08_prologue_rules, h08_story_rules

        with self.temporary() as directory:
            mixed_path = Path(directory) / "mixed"
            mixed_path.mkdir()
            mixed_rows = [row(1010811)] + [row(stage_id) for stage_id in range(1010901, 1010910)]
            mixed = self.harness(mixed_path, mixed_rows, cutscenes=True, owned_level=1)
            mixed.plan._base_balances[2] = 20_000
            values = providers(mixed)
            fixed_heroes = {
                h08_prologue_rules.CHAPTER_NINE_TEN_TRIAL_DATA["standard"][str(standard_id)]["hero_id"]
                for standard_id in h08_prologue_rules.STAGES[1010910]["standard_ids"]
            }
            own_id = next(hero["hero_base_info"]["id"] for hero in values[14009]["hero_info_list"]
                          if hero["hero_base_info"]["id"] not in fixed_heroes)
            common = prologue_tests._prologue_common(1010910, owner_id=_PLAYER_ID)
            common["hero_list"].append({"hero_id": own_id, "hero_type": 1,
                                         "owner_id": _PLAYER_ID})
            self.assertEqual(self.decode(54031, mixed.request(54030, {
                "common_info": common, "is_restarted_battle": 0,
            }))["result"], 0)
            session = mixed.plan._battle_sessions.current()
            self.assertEqual(len(session.hero_ids), 3)
            self.assertEqual(len(set(session.hero_ids)), 3)
            self.assertEqual(self.decode(12003, mixed.request(
                12002, {"story_id": 101091002},
            ))["result"], 2)
            mixed.attach_report(session, elapsed_ms=150_000, resurrect_times=1)
            result = self.decode(54033, mixed.settle(session.battle_id))["battle_result"]
            self.assertEqual([star["is_achieve"] for star in result["star_list"]], [1, 1, 1])
            transaction = mixed.plan._settings_store.snapshot()["role_transactions"][-1]
            self.assertEqual(transaction["request"]["hero_ids"], [own_id])
            self.assertEqual(self.decode(12003, mixed.request(
                12002, {"story_id": 101091002},
            ))["result"], 0)

            npc_path = Path(directory) / "npc"
            npc_path.mkdir()
            npc_rows = ([row(1010811)] + [row(stage_id) for stage_id in range(1010901, 1010913)]
                        + [row(stage_id) for stage_id in range(1011001, 1011011)])
            npc = self.harness(npc_path, npc_rows, cutscenes=True, owned_level=1,
                               extra_owned_hero_id=1099)
            npc.plan._base_balances[2] = 50_000
            own_ids = [hero["hero_base_info"]["id"]
                       for hero in providers(npc)[14009]["hero_info_list"][:2]]
            self.assertEqual(len(own_ids), 2)
            common_npc = prologue_tests._prologue_common(1011011, owner_id=_PLAYER_ID)
            common_npc["hero_list"].extend({"hero_id": hero_id, "hero_type": 1,
                                             "owner_id": _PLAYER_ID} for hero_id in own_ids)
            duplicate_npc = deepcopy(common_npc)
            duplicate_npc["hero_list"][1]["hero_id"] = 10006
            rejected = npc.request(54030, {
                "common_info": duplicate_npc, "is_restarted_battle": 0,
            })
            self.assertEqual(self.decode(54031, rejected)["result"], 2)
            self.assertIsNone(npc.plan._battle_sessions.current())
            cards_frame = npc.request(54030, {
                "common_info": common_npc, "is_restarted_battle": 0,
            })
            self.assertEqual(self.decode(54031, cards_frame)["result"], 0)
            cards = self.decode(54003, cards_frame)["player_info"]["player_battle_info"]["hero_list"]
            self.assertEqual([hero["hero_base_info"]["id"] for hero in cards], [1000601] + own_ids)
            npc_session = npc.plan._battle_sessions.current()
            self.assertEqual(npc_session.owned_hero_ids, tuple(own_ids))
            gem_before = balance(providers(npc), 2)
            npc.attach_report(npc_session, elapsed_ms=80_000, resurrect_times=1)
            npc_result = self.decode(54033, npc.settle(npc_session.battle_id))["battle_result"]
            self.assertEqual([star["is_achieve"] for star in npc_result["star_list"]], [1, 1, 1])
            reward_gold = h08_story_rules.MAINLINE_STAGES[1011011]["rewards"][1][1]
            self.assertEqual(balance(providers(npc), 2) - gem_before, reward_gold)

            repeat = npc.request(54030, {
                "common_info": common_npc, "is_restarted_battle": 0,
            })
            self.assertEqual(self.decode(54031, repeat)["result"], 0)
            repeat_session = npc.plan._battle_sessions.current()
            npc.plan._battle_sessions.ready(_PEER, _PLAYER_ID, repeat_session.battle_id)
            endpoint = BattleEndpoint(npc.plan._battle_sessions)
            endpoint._application(
                _PEER, SimpleNamespace(ready=True),
                AppFrame(1, 132, _ordinary_mainline_udp_report(
                    repeat_session, outcome=1,
                ), 1),
            )
            self.assertIs(type(repeat_session.report), PrologueReportWithResurrection)
            self.assertEqual(repeat_session.report.resurrect_times, 0)
            repeated = self.decode(54033, npc.settle(repeat_session.battle_id))["battle_result"]
            self.assertEqual(repeated["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual([star["is_achieve"] for star in repeated["star_list"]], [1, 1, 1])

    def test_chapter_nine_ten_story_first_clear_replay_lock_and_legacy_clear(self):
        with self.temporary() as directory:
            story_path = Path(directory) / "story"
            story_path.mkdir()
            story_rows = [row(1010811)] + [row(stage_id) for stage_id in range(1010901, 1010912)]
            harness = self.harness(story_path, story_rows, cutscenes=True)
            entered = self.decode(54035, harness.request(54034, {
                "stage_id": 1010912, "activity_id": 0,
            }))
            self.assertEqual(entered["result"], 0)
            session = harness.plan._battle_sessions.current()
            self.assertEqual(self.decode(12003, harness.request(
                12002, {"story_id": 101091201},
            ))["result"], 0)
            first = self.decode(54033, harness.settle(session.battle_id))["battle_result"]
            self.assertEqual(first["all_drop_list"][0]["gain_list"], [
                {"id": 1, "num": 300}, {"id": 2, "num": 20000},
                {"id": 40103, "num": 4}, {"id": 40202, "num": 24},
                {"id": 35004, "num": 4}, {"id": 40102, "num": 6},
            ])
            replay_entered = self.decode(54035, harness.request(54034, {
                "stage_id": 1010912, "activity_id": 0,
            }))
            self.assertEqual(replay_entered["result"], 0)
            replay_session = harness.plan._battle_sessions.current()
            repeated = self.decode(54033, harness.settle(replay_session.battle_id))["battle_result"]
            self.assertEqual(repeated["all_drop_list"][0].get("gain_list", []), [])

            locked_path = Path(directory) / "locked"
            locked_path.mkdir()
            locked = self.harness(locked_path, [row(1010811)], cutscenes=True)
            before_locked = locked.plan._settings_store.snapshot()
            locked_result = self.decode(54035, locked.request(54034, {
                "stage_id": 1011001, "activity_id": 0,
            }))
            self.assertEqual(locked_result["result"], 2)
            self.assertIsNone(locked.plan._battle_sessions.current())
            self.assertEqual(locked.plan._settings_store.snapshot(), before_locked)

            legacy_path = Path(directory) / "legacy"
            legacy_path.mkdir()
            legacy = self.harness(legacy_path, [row(1010907)])
            own = providers(legacy)[14009]["hero_info_list"][0]["hero_base_info"]["id"]
            common = prologue_tests._prologue_common(1010907, owner_id=_PLAYER_ID)
            common["hero_list"].append({"hero_id": own, "hero_type": 1,
                                         "owner_id": _PLAYER_ID})
            self.assertEqual(self.decode(54031, legacy.request(54030, {
                "common_info": common, "is_restarted_battle": 0,
            }))["result"], 0)
            session = legacy.plan._battle_sessions.current()
            before_legacy = providers(legacy)
            legacy.attach_report(session, elapsed_ms=150_000)
            replay = self.decode(54033, legacy.settle(session.battle_id))["battle_result"]
            self.assertEqual(replay["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(balance(providers(legacy), 4), balance(before_legacy, 4))


if __name__ == "__main__":
    unittest.main()
