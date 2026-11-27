from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import test_h08_story_replay_rpc as story_rpc_test
from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH
from test_h08_seizure_reward_rpc import _NOW
from test_h08_story_replay_rpc import _StoryRpcHarness
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    CURRENT_BUNDLE_SHA256,
    InitializationError,
    OwnAccountConnection,
    OwnAccountPlan,
)
from v5_server.business.h07_progression import ProgressionCatalog
from v5_server.business.h07_settings_store import SettingsStore, SettingsStoreError
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.business import h08_prologue_rules
from v5_server.network.battle_report import (
    BattleReport, PrologueReport, PrologueReportWithResurrection,
)
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_PLAYER_ID = 223344
_CHANNEL_ID = 6
_SERVER_ID = 4
_PEER = ("udp-test", 1)
_STAGE_1 = 1_030_001
_STAGE_2 = 1_030_002
_STAGES_3_TO_6 = (1_030_003, 1_030_004, 1_030_005, 1_030_006)
_CUTSCENE_ID = 103_000_101
_NORMAL_STORY_ID = 4_000_000_001
_STAGE_1_ROW = {"id": _STAGE_1, "clear_times": 0, "star_list": [0, 0, 0]}
_STORY_VALUES = story_rpc_test._values


def _prologue_values(rows=None, *, total_exp: int = 0, user_level: int = 1,
                     combo_skill_rows=None) -> dict:
    chapter_rows = [deepcopy(_STAGE_1_ROW)] if rows is None else deepcopy(rows)
    values = _STORY_VALUES(rows=chapter_rows)
    values[23009] = {"total_exp": total_exp}
    values[12009] = {"user_level": user_level}
    for archive in values[14009].get("archives", []):
        archive.setdefault("selected_picture", {"type": 0, "id": 0})
    values[10503].setdefault("verify_timestamp", values[10503]["timestamp"])
    values[10503].setdefault("next_refresh_time", _NOW + 86_400)
    values[10503].setdefault("next_monthly_refresh_time", _NOW + 2_592_000)
    values[13009].setdefault("is_init", 1)
    values[23009].update({"nick": "", "hero_num": 0, "plot_progress": 0})
    values[63005].pop("provider_extension", None)
    values[15009]["currency_list"].append({"id": 4, "num": 100})
    values[15009]["last_fatigue_recover_time"] = _NOW
    if combo_skill_rows is not None:
        values[73001] = {"info": {"skill_list": deepcopy(combo_skill_rows)}}
    return values


def _prologue_common(stage_id: int, *, owner_id: int = 0,
                     provider_values: dict | None = None) -> dict:
    stage = h08_prologue_rules.STAGES[stage_id]
    entry = h08_prologue_rules.ENTRY_RULES[stage_id]
    combo_level = entry["cooperate_unique_skill_level"]
    if combo_level is None:
        combo_level = 1
        provider = (provider_values or {}).get(
            entry["cooperate_unique_skill_level_provider"],
        )
        if type(provider) is dict:
            info = provider.get("info")
            skill_rows = info.get("skill_list", []) if type(info) is dict else []
            if type(skill_rows) is list:
                combo_level = next((row["level"] for row in skill_rows
                                    if type(row) is dict
                                    and row.get("id") == entry[
                                        "cooperate_unique_skill_id"]), 1)
    mimir_info = deepcopy(list(entry["mimir_info"]))
    for row in mimir_info:
        if row.get("hero_chip_list") == []:
            row.pop("hero_chip_list")
    return {
        "dest": stage_id,
        "type": 1,
        "activity_id": 0,
        "battle_times": 1,
        "battle_vs": 305,
        "hero_list": [
            {"hero_id": standard_id, "hero_type": 2, "owner_id": owner_id}
            for standard_id in stage["standard_ids"]
        ],
        "cooperate_unique_skill_id": entry["cooperate_unique_skill_id"],
        "cooperate_unique_skill_level": combo_level,
        "mimir_info": mimir_info,
    }


def _enable_cutscene_progression(harness) -> ProgressionCatalog:
    """Attach the production progression RPC and its chapter allowlist to this fixture."""
    plan = harness.plan
    seed_records = plan._seed["records"]
    own = next(row["values"] for row in seed_records if row["command"] == 14009)
    archive_id = own["archives"][0]["archive_id"]
    value = {
        "format_version": 1,
        "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
        "schema_sha256": SCHEMA_SHA256,
        "session_config_sha256": plan._settings_binding["session_config_sha256"],
        "seed_sha256": plan._settings_binding["seed_sha256"],
        "bundle_sha256": CURRENT_BUNDLE_SHA256,
        "source_sha256": {"StoryCfg.lua": "a" * 64},
        "normal_stories": [{
            "story_id": _NORMAL_STORY_ID,
            "archive_id": archive_id,
            "minimum_exp": 0,
            "picture_ids": [],
        }],
        "trust_heroes": [],
        "moods": [1, 2, 3],
        "relations": [],
    }
    raw = json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")
    catalog = ProgressionCatalog(
        raw,
        hashlib.sha256(raw).hexdigest(),
        harness.codec,
        seed_records,
        plan._settings_binding["seed_sha256"],
        plan._settings_binding["session_config_sha256"],
        SCHEMA_SHA256,
    )
    catalog.enable_role_story_rules(own)
    plan._progression_catalog = catalog
    plan._settings_store._allowed_stories.update(catalog.allowed_stories)

    # This compact fixture predates story initialization providers. Add their
    # production projections so the cutscene's 12001-only overlay is observable.
    if not any(row["command"] == 12001 for row in seed_records):
        seed_records.append({"command": 12001, "values": {"story_list": []}})
        plan._items.append((12001, "snapshot", "p12_pb.sc_12001"))
    story_provider = next(row["values"] for row in seed_records if row["command"] == 12001)
    story_provider.setdefault("story_list", [])
    plot_values = next(row["values"] for row in seed_records if row["command"] == 52001)
    plot_values.setdefault("plot_info", [{"id": _CUTSCENE_ID, "is_view": 0}])
    return catalog


def _provider_snapshot(plan) -> list[tuple[int, dict]]:
    values = plan._provider_values(plan._now())
    return [
        (item[0], deepcopy(value))
        for item, value in zip(plan._items, values, strict=True)
    ]


class _PrologueRpcHarness:
    """Reuse the exercised story/reward RPC harness with trial-only providers."""

    def __init__(self, path: Path, codec: Codec, *, total_exp: int = 0,
                 user_level: int = 1, rows=None, combo_skill_rows=None):
        fixture = lambda rows=None: _prologue_values(
            rows if rows is not None else chapter_rows,
            total_exp=total_exp, user_level=user_level,
            combo_skill_rows=combo_skill_rows,
        )
        chapter_rows = deepcopy(rows) if rows is not None else None
        with patch.object(story_rpc_test, "_values", side_effect=fixture):
            self.story = _StoryRpcHarness(path, codec)
        self.plan = self.story.plan
        self.connection = self.story.connection
        self.codec = codec
        self.plan._base_balances[4] = 100
        self.plan._base_sources[4] = 15009
        # Exercise the production initialization projector against the same
        # synthetic chapter records used by the RPC transaction harness.
        self.plan._items = [
            (record["command"], "snapshot",
             f"p{record['command'] // 1000}_pb.sc_{record['command']}")
            for record in self.plan._seed["records"]
        ]
        self.plan._provider_values = OwnAccountPlan._provider_values.__get__(
            self.plan, type(self.plan),
        )
        # The reused seizure fixture predates OwnAccountPlan's provider-record
        # projection. Keep the production projector's source records aligned
        # with the fixture seed, including later story-provider additions.
        self.plan._provider_records = self.plan._seed["records"]
        self.plan._daily_sign_enabled = True
        self.plan._continuous_rewards_enabled = False
        self.plan._initial_favorites = set()
        self.plan._navigation_catalog = None
        self.clock = [_NOW]
        self.plan._now = lambda: self.clock[0]

    def request(self, command: int, values: dict):
        return self.story.request(command, values)

    def enter(self, stage_id: int, *, owner_id: int = 0):
        providers = self.plan._provider_values(self.plan._now())
        provider_values = {
            item[0]: deepcopy(value)
            for item, value in zip(self.plan._items, providers, strict=True)
        }
        return self.request(54030, {
            "common_info": _prologue_common(
                stage_id, owner_id=owner_id, provider_values=provider_values,
            ),
            "is_restarted_battle": 0,
        })

    def settle(self, battle_id: int):
        return self.request(54032, {"battle_id": battle_id})

    def attach_report(self, session, *, outcome: int = 1,
                      elapsed_ms: int = 45_144, dead_count: int = 0,
                      resurrect_times: int | None = None):
        self.plan._battle_sessions.ready(_PEER, _PLAYER_ID, session.battle_id)
        report_type = (PrologueReport if resurrect_times is None
                       else PrologueReportWithResurrection)
        arguments = (session.battle_id, _PLAYER_ID, outcome, elapsed_ms,
                     (24, 34), (9_997, 1), dead_count)
        report = (report_type(*arguments) if resurrect_times is None
                  else report_type(*arguments, resurrect_times))
        self.plan._battle_sessions.accept_report(_PEER, report)
        return report


class PrologueRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, directory: tempfile.TemporaryDirectory, *,
                 total_exp: int = 0, user_level: int = 1, rows=None,
                 combo_skill_rows=None) -> _PrologueRpcHarness:
        harness = _PrologueRpcHarness(Path(directory.name) / "prologue-settings.json",
                                      self.codec, total_exp=total_exp,
                                      user_level=user_level, rows=rows,
                                      combo_skill_rows=combo_skill_rows)
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, message: str, frame: ClientFrame) -> dict:
        return self.codec.decode(message, frame.body)

    def _state(self, harness: _PrologueRpcHarness) -> dict:
        return harness.plan._settings_store.snapshot()

    def _assert_failure(self, frames: tuple[ClientFrame, ...], command: int) -> None:
        response_command = 54031 if command == 54030 else 54033
        self.assertEqual([frame.command for frame in frames], [response_command])
        self.assertEqual(self._decode(f"p54_pb.sc_{response_command}", frames[0]),
                         {"result": 2})

    def _session_from_entry(self, harness: _PrologueRpcHarness,
                            entry: tuple[ClientFrame, ...]):
        self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
        self.assertEqual(self._decode("p54_pb.sc_54031", entry[0]), {"result": 0})
        start = self._decode("p54_pb.sc_54007", entry[2])["battle_start"]
        session = harness.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(start["battle_id"], session.battle_id)
        self.assertEqual(session.mode, "prologue")
        return session

    def _provider_chunks(self, harness: _PrologueRpcHarness) -> list[dict]:
        projected = harness.plan._provider_values(harness.plan._now())
        return [deepcopy(value) for item, value in zip(
            harness.plan._items, projected, strict=True,
        ) if item[0] == 24009]

    def _merged_provider_values(self, harness: _PrologueRpcHarness) -> dict:
        projected = harness.plan._provider_values(harness.plan._now())
        values = {}
        chapter_rows = []
        for item, value in zip(harness.plan._items, projected, strict=True):
            if item[0] == 24009:
                chapter_rows.extend(deepcopy(value.get("user_chapter_list", [])))
            else:
                values[item[0]] = deepcopy(value)
        values[24009] = {"user_chapter_list": chapter_rows}
        return values

    @staticmethod
    def _merged_progress(chunks: list[dict], stage_id: int) -> list[dict]:
        return [deepcopy(row) for chunk in chunks
                for row in chunk.get("user_chapter_list", [])
                if row["id"] == stage_id]

    def _cutscene_harness(self, directory: tempfile.TemporaryDirectory):
        harness = self._harness(directory)
        catalog = _enable_cutscene_progression(harness)
        return harness, catalog

    def test_stages_3_through_6_settle_once_and_survive_cold_reopen(self):
        chapter_rows = [
            {"id": _STAGE_1, "clear_times": 1, "star_list": [1, 1, 1]},
            {"id": _STAGE_2, "clear_times": 1, "star_list": [1, 1, 1]},
        ]
        combo_skill_rows = [{"id": 5, "level": 2}]

        locked_temp = tempfile.TemporaryDirectory()
        self.addCleanup(locked_temp.cleanup)
        locked = self._harness(locked_temp, rows=[
            deepcopy(chapter_rows[0]),
            {"id": _STAGE_2, "clear_times": 0, "star_list": [0, 0, 0]},
        ])
        locked_state = self._state(locked)
        locked_bytes = locked.plan._settings_store._path.read_bytes()
        locked_providers = _provider_snapshot(locked.plan)
        self._assert_failure(locked.enter(_STAGES_3_TO_6[0]), 54030)
        self.assertEqual(self._state(locked), locked_state)
        self.assertEqual(locked.plan._settings_store._path.read_bytes(), locked_bytes)
        self.assertEqual(_provider_snapshot(locked.plan), locked_providers)

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(
            temporary, total_exp=1_000, user_level=25,
            rows=chapter_rows, combo_skill_rows=combo_skill_rows,
        )
        initial_state = self._state(harness)
        initial_values = self._merged_provider_values(harness)
        initial_chunks = self._provider_chunks(harness)
        initial_bytes = harness.plan._settings_store._path.read_bytes()
        self.assertEqual(initial_state["revision"], 0)
        self.assertEqual(self._merged_progress(initial_chunks, _STAGE_1)[0]["clear_times"], 1)
        self.assertEqual(self._merged_progress(initial_chunks, _STAGE_2)[0]["clear_times"], 1)
        self.assertEqual(next(row["num"] for row in initial_values[15009]["currency_list"]
                              if row["id"] == 4), 100)
        self.assertEqual(initial_values[23009]["total_exp"], 1_000)
        self.assertEqual(initial_bytes, harness.plan._settings_store._path.read_bytes())

        committed_providers = None
        for ordinal, stage_id in enumerate(_STAGES_3_TO_6, start=1):
            with self.subTest(stage_id=stage_id):
                harness.clock[0] = _NOW + ordinal * 100
                before_state = self._state(harness)
                before_bytes = harness.plan._settings_store._path.read_bytes()
                before_providers = _provider_snapshot(harness.plan)
                before_values = self._merged_provider_values(harness)
                before_chunks = self._provider_chunks(harness)
                before_progress = self._merged_progress(before_chunks, stage_id)
                before_stamina = next(
                    row["num"] for row in before_values[15009]["currency_list"]
                    if row["id"] == 4
                )
                before_exp = before_values[23009]["total_exp"]

                entry = harness.enter(stage_id)
                session = self._session_from_entry(harness, entry)
                player = self._decode("p54_pb.sc_54003", entry[1])["player_info"]
                trial_heroes = player["player_battle_info"]["hero_list"]
                self.assertEqual(
                    [row["hero_type"] for row in trial_heroes],
                    [2] * len(h08_prologue_rules.STAGES[stage_id]["standard_ids"]),
                )
                self.assertEqual(
                    [row["hero_base_info"]["id"] for row in trial_heroes],
                    list(h08_prologue_rules.STAGES[stage_id]["standard_ids"]),
                )
                self.assertEqual(self._state(harness), before_state)
                self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
                self.assertEqual(_provider_snapshot(harness.plan), before_providers)

                harness.attach_report(session, elapsed_ms=45_144)
                settlement = harness.settle(session.battle_id)
                self.assertIn(54033, [frame.command for frame in settlement])
                battle_reply = self._decode("p54_pb.sc_54033", next(
                    frame for frame in settlement if frame.command == 54033
                ))
                self.assertEqual(battle_reply["result"], 0)
                battle_result = battle_reply["battle_result"]
                self.assertEqual(battle_result["dest"], stage_id)
                drop_rows = battle_result["all_drop_list"]
                self.assertEqual(len(drop_rows), 1)
                self.assertEqual(drop_rows[0].get("battle_times"), 1)
                self.assertEqual(drop_rows[0].get("gain_list", []), [])
                self.assertEqual(drop_rows[0].get("extra_list", []), [])
                self.assertFalse(any(frame.command // 1000 == 52 for frame in settlement))
                after_state = self._state(harness)
                after_bytes = harness.plan._settings_store._path.read_bytes()
                after_providers = _provider_snapshot(harness.plan)
                after_values = self._merged_provider_values(harness)
                after_chunks = self._provider_chunks(harness)
                self.assertEqual(after_state["revision"], before_state["revision"] + 1)
                self.assertEqual(len(after_state["role_transactions"]),
                                 len(before_state["role_transactions"]) + 1)
                transaction = after_state["role_transactions"][-1]
                self.assertEqual(transaction["kind"], "chapter_mainline_clear")
                self.assertEqual(transaction["target_id"], stage_id)
                self.assertEqual(transaction["items"], [])
                self.assertNotEqual(after_bytes, before_bytes)
                self.assertEqual(len(before_progress), 0)
                self.assertEqual(self._merged_progress(after_chunks, stage_id), [{
                    "id": stage_id, "clear_times": 1, "star_list": [1, 1, 1],
                }])
                self.assertEqual(after_values[23009]["total_exp"], before_exp + 20)
                self.assertEqual(next(row["num"] for row in after_values[15009]["currency_list"]
                                      if row["id"] == 4), before_stamina - 10)
                self.assertEqual(after_values[14009], before_values[14009])
                self.assertEqual(after_values[17009], before_values[17009])
                for (old_command, old_value), (new_command, new_value) in zip(
                        before_providers, after_providers, strict=True):
                    self.assertEqual(old_command, new_command)
                    if old_command == 24009:
                        old_other = [row for row in old_value["user_chapter_list"]
                                     if row.get("id") != stage_id]
                        new_other = [row for row in new_value["user_chapter_list"]
                                     if row.get("id") != stage_id]
                        self.assertEqual(new_other, old_other)
                    elif old_command == 15009:
                        old_currency = [row for row in old_value["currency_list"]
                                        if row.get("id") != 4]
                        new_currency = [row for row in new_value["currency_list"]
                                        if row.get("id") != 4]
                        self.assertEqual(new_currency, old_currency)
                        self.assertEqual(
                            {key: value for key, value in old_value.items()
                             if key not in ("currency_list", "last_fatigue_recover_time")},
                            {key: value for key, value in new_value.items()
                             if key not in ("currency_list", "last_fatigue_recover_time")},
                        )
                    elif old_command == 23009:
                        self.assertEqual(
                            {key: value for key, value in old_value.items()
                             if key != "total_exp"},
                            {key: value for key, value in new_value.items()
                             if key != "total_exp"},
                        )
                    elif old_command != 28001:
                        self.assertEqual(new_value, old_value)

                repeated = harness.settle(session.battle_id)
                self.assertEqual([(frame.command, frame.body) for frame in repeated],
                                 [(frame.command, frame.body) for frame in settlement])
                self.assertEqual(self._state(harness), after_state)
                self.assertEqual(harness.plan._settings_store._path.read_bytes(), after_bytes)
                self.assertEqual(_provider_snapshot(harness.plan), after_providers)
                committed_providers = after_providers

        stage_seven_common = _prologue_common(
            _STAGES_3_TO_6[-1], provider_values=self._merged_provider_values(harness),
        )
        stage_seven_common["dest"] = 1_030_007
        before_stage_seven = self._state(harness)
        before_stage_seven_bytes = harness.plan._settings_store._path.read_bytes()
        before_stage_seven_providers = _provider_snapshot(harness.plan)
        self._assert_failure(harness.request(54030, {
            "common_info": stage_seven_common, "is_restarted_battle": 0,
        }), 54030)
        self.assertEqual(self._state(harness), before_stage_seven)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(),
                         before_stage_seven_bytes)
        self.assertEqual(_provider_snapshot(harness.plan), before_stage_seven_providers)

        committed_state = self._state(harness)
        committed_bytes = harness.plan._settings_store._path.read_bytes()
        committed_values = self._merged_provider_values(harness)
        self.assertEqual(committed_state["revision"], initial_state["revision"] + 4)
        self.assertEqual(committed_values[23009]["total_exp"], 1_080)
        self.assertEqual(next(row["num"] for row in committed_values[15009]["currency_list"]
                              if row["id"] == 4), 60)
        store_path = harness.plan._settings_store._path
        harness.plan._settings_store.close()

        cold = self._harness(
            temporary, total_exp=1_000, user_level=25,
            rows=chapter_rows, combo_skill_rows=combo_skill_rows,
        )
        cold.clock[0] = _NOW + 400
        self.assertIsNone(cold.plan._battle_sessions.current())
        self.assertEqual(self._state(cold), committed_state)
        self.assertEqual(cold.plan._settings_store._path.read_bytes(), committed_bytes)
        cold_providers = _provider_snapshot(cold.plan)
        self.assertEqual(cold_providers, committed_providers)
        cold_values = self._merged_provider_values(cold)
        for stage_id in _STAGES_3_TO_6:
            self.assertEqual(self._merged_progress(self._provider_chunks(cold), stage_id), [{
                "id": stage_id, "clear_times": 1, "star_list": [1, 1, 1],
            }])
        self.assertEqual(cold_values[23009]["total_exp"], 1_080)
        self.assertEqual(next(row["num"] for row in cold_values[15009]["currency_list"]
                              if row["id"] == 4), 60)
        encoded_count = 0
        for item, (command, value) in zip(cold.plan._items, cold_providers, strict=True):
            self.assertEqual(item[0], command)
            cold.codec.encode(item[2], value)
            encoded_count += 1
        self.assertEqual(encoded_count, len(cold.plan._items))
        self.assertEqual(cold.plan._settings_store._path, store_path)
        self.assertEqual(cold.plan._settings_store._path.read_bytes(), committed_bytes)

    def _complete_cutscene(self, harness: _PrologueRpcHarness):
        return harness.request(12002, {"story_id": _CUTSCENE_ID})

    def _foreign_cutscene_request(self, harness: _PrologueRpcHarness):
        foreign = OwnAccountConnection(harness.plan, _FakeBaseConnection(), "game")
        foreign._state = "initialized"
        foreign._base._broker = SimpleNamespace(_config=SimpleNamespace(
            user_id=_PLAYER_ID, channel_id=_CHANNEL_ID, server_id=_SERVER_ID,
        ))
        foreign._last_request_index = harness.connection._last_request_index
        foreign._highest_server_index = harness.connection._highest_server_index
        foreign._next_server_index = harness.connection._next_server_index
        frame = ClientFrame(
            12002,
            foreign._last_request_index + 1,
            foreign._highest_server_index,
            self.codec.encode("p12_pb.cs_12002", {"story_id": _CUTSCENE_ID}),
            8,
        )
        return foreign._handle_extension_rpc(frame)

    def test_cutscene_ticket_completion_is_one_persisted_12001_only_overlay(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness, catalog = self._cutscene_harness(temporary)
        from v5_server.business.h08_story_rules import MAINLINE_STORY_IDS
        self.assertEqual(catalog._chapter_story_stages, {_CUTSCENE_ID: _STAGE_1, **MAINLINE_STORY_IDS})
        self.assertIn(_CUTSCENE_ID, catalog.allowed_stories)
        self.assertIn(_NORMAL_STORY_ID, catalog.allowed_stories)
        before_state = self._state(harness)
        before_providers = _provider_snapshot(harness.plan)
        original_seed = deepcopy(harness.plan._seed)

        session = self._session_from_entry(harness, harness.enter(_STAGE_1))
        self.assertIs(session.owner, harness.connection)
        self.assertEqual(session.stage_id, _STAGE_1)
        self.assertEqual(session.mode, "prologue")
        self.assertFalse(session.settled)
        self.assertIsNone(session.report)
        self.assertIsNone(session.ready_at)
        self.assertIsNone(session.peer)

        frames = self._complete_cutscene(harness)

        self.assertEqual([frame.command for frame in frames], [12003])
        self.assertEqual(self._decode("p12_pb.sc_12003", frames[0]), {"result": 0})
        self.assertEqual(harness.connection._events[-1].code,
                         "chapter_cutscene_completed")
        self.assertFalse(any(frame.command // 1000 == 52 for frame in frames))
        self.assertFalse(any(frame.command in (17023, 17025) for frame in frames))
        committed = self._state(harness)
        self.assertEqual(committed["revision"], before_state["revision"] + 1)
        self.assertEqual(committed["story_completions"], [_CUTSCENE_ID])
        self.assertEqual(committed["role_transactions"], before_state["role_transactions"])
        self.assertEqual(harness.plan._seed, original_seed)

        after_providers = _provider_snapshot(harness.plan)
        before_story = next(value for command, value in before_providers if command == 12001)
        after_story = next(value for command, value in after_providers if command == 12001)
        self.assertEqual(before_story["story_list"], [])
        self.assertEqual(after_story["story_list"], [_CUTSCENE_ID])
        before_plot = next(value for command, value in before_providers if command == 52001)
        after_plot = next(value for command, value in after_providers if command == 52001)
        self.assertEqual(before_plot["plot_info"], [{"id": _CUTSCENE_ID, "is_view": 0}])
        self.assertEqual(after_plot["plot_info"], before_plot["plot_info"])
        for command in (24009, 15009, 17009, 23009):
            self.assertEqual(
                [value for current, value in before_providers if current == command],
                [value for current, value in after_providers if current == command],
            )

        committed_bytes = harness.plan._settings_store._path.read_bytes()
        with patch.object(
            harness.plan._settings_store,
            "commit_story_completions",
            wraps=harness.plan._settings_store.commit_story_completions,
        ) as commit:
            repeated = self._complete_cutscene(harness)
            commit.assert_not_called()
        self.assertEqual([frame.command for frame in repeated], [12003])
        self.assertEqual(self._decode("p12_pb.sc_12003", repeated[0]), {"result": 0})
        self.assertEqual(self._state(harness), committed)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), committed_bytes)

        store_path = harness.plan._settings_store._path
        harness.plan._settings_store.close()
        original_init = SettingsStore.__init__

        def cold_store_init(store, path, **options):
            options["allowed_stories"] = (
                set(options.get("allowed_stories") or ())
                | {_CUTSCENE_ID, _NORMAL_STORY_ID}
            )
            original_init(store, path, **options)

        with patch.object(SettingsStore, "__init__", new=cold_store_init):
            cold = self._harness(temporary)
        cold_catalog = _enable_cutscene_progression(cold)
        self.assertEqual(cold_catalog._chapter_story_stages, {_CUTSCENE_ID: _STAGE_1, **MAINLINE_STORY_IDS})
        self.assertEqual(cold.plan._settings_store.snapshot(), committed)
        self.assertFalse(cold.plan._battle_sessions.current())
        cold_providers = _provider_snapshot(cold.plan)
        cold_story = next(value for command, value in cold_providers if command == 12001)
        cold_plot = next(value for command, value in cold_providers if command == 52001)
        body = cold.plan._codec.encode("p12_pb.sc_12001", cold_story)
        self.assertEqual(self.codec.decode("p12_pb.sc_12001", body)["story_list"],
                         [_CUTSCENE_ID])
        self.assertEqual(cold_plot["plot_info"], [{"id": _CUTSCENE_ID, "is_view": 0}])
        self.assertEqual(cold.plan._settings_store.snapshot()["revision"], committed["revision"])

        # A completed scene is repeatable after cold store reopen without a ticket.
        cold_repeat = self._complete_cutscene(cold)
        self.assertEqual([frame.command for frame in cold_repeat], [12003])
        self.assertEqual(self._decode("p12_pb.sc_12003", cold_repeat[0]), {"result": 0})
        self.assertEqual(cold.plan._settings_store.snapshot(), committed)
        self.assertEqual(cold.plan._settings_store._path, store_path)
        self.assertEqual(cold.plan._settings_store._path.read_bytes(), committed_bytes)

    def test_early_chapter_cutscenes_use_the_issued_story_or_battle_ticket(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        harness, _catalog = self._cutscene_harness(directory)
        def mark(scene_id):
            frames = harness.request(12002, {"story_id": scene_id})
            self.assertEqual([frame.command for frame in frames], [12003])
            return self._decode("p12_pb.sc_12003", frames[0])["result"]

        sessions = harness.plan._battle_sessions
        for stage, scene, mode in ((1030201, 103020101, "story"), (1030206, 103020601, "prologue")):
            with self.subTest(stage=stage):
                sessions.issue(harness.connection, _PLAYER_ID, stage_id=1030206,
                               mode="story" if mode == "prologue" else "prologue")
                self.assertEqual(mark(scene), 2)
                sessions.issue(harness.connection, _PLAYER_ID, stage_id=stage, mode=mode)
                self.assertEqual(mark(scene), 0)
                committed = self._state(harness)
                self.assertEqual(mark(scene), 0)
                self.assertEqual(self._state(harness), committed)
        self.assertEqual(mark(103020602), 2)

    def test_cutscene_without_matching_current_prologue_ticket_is_rejected(self):
        cases = ("no-ticket", "wrong-owner", "wrong-stage", "wrong-mode",
                 "expired", "reported", "settled")
        for case in cases:
            with self.subTest(case=case):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness, _catalog = self._cutscene_harness(temporary)
                if case == "wrong-stage":
                    harness.plan._battle_sessions.issue(
                        harness.connection, _PLAYER_ID,
                        stage_id=_STAGE_2, mode="prologue",
                    )
                elif case == "wrong-mode":
                    harness.plan._battle_sessions.issue(
                        harness.connection, _PLAYER_ID,
                        stage_id=_STAGE_1, mode="story",
                    )
                elif case not in ("no-ticket",):
                    session = self._session_from_entry(
                        harness, harness.enter(_STAGE_1),
                    )
                    if case == "expired":
                        harness.story.clock[0] = session.started_at + 601
                    elif case == "reported":
                        harness.attach_report(session)
                    elif case == "settled":
                        session.settled = True

                before = self._state(harness)
                before_bytes = harness.plan._settings_store._path.read_bytes()
                before_providers = _provider_snapshot(harness.plan)
                if case == "wrong-owner":
                    frames = self._foreign_cutscene_request(harness)
                else:
                    frames = self._complete_cutscene(harness)

                self.assertEqual([frame.command for frame in frames], [12003])
                self.assertEqual(self._decode("p12_pb.sc_12003", frames[0]), {"result": 2})
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
                self.assertEqual(_provider_snapshot(harness.plan), before_providers)

    def test_cutscene_response_codec_failure_precedes_settings_write(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness, _catalog = self._cutscene_harness(temporary)
        session = self._session_from_entry(harness, harness.enter(_STAGE_1))
        store = harness.plan._settings_store
        before = store.snapshot()
        before_bytes = store._path.read_bytes()
        counters = (
            harness.connection._last_request_index,
            harness.connection._last_ack,
            harness.connection._highest_server_index,
            harness.connection._next_server_index,
        )
        original_encode = harness.plan._codec.encode

        def fail_cutscene_response(message, values):
            if message == "p12_pb.sc_12003":
                raise CodecError("test-cutscene-response-encode-failure")
            return original_encode(message, values)

        with patch.object(harness.plan._codec, "encode",
                          side_effect=fail_cutscene_response):
            with self.assertRaises(InitializationError):
                self._complete_cutscene(harness)

        self.assertEqual(store.snapshot(), before)
        self.assertEqual(store._path.read_bytes(), before_bytes)
        self.assertEqual((
            harness.connection._last_request_index,
            harness.connection._last_ack,
            harness.connection._highest_server_index,
            harness.connection._next_server_index,
        ), counters)
        self.assertFalse(session.settled)
        self.assertIsNone(session.report)

    def test_cost_and_clear_retry_then_cold_stage_two_create_one_chunked_row(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        initial = self._state(harness)
        initial_bytes = harness.plan._settings_store._path.read_bytes()
        initial_chunks = self._provider_chunks(harness)
        self.assertEqual(self._merged_progress(initial_chunks, _STAGE_1), [{
            "id": _STAGE_1, "clear_times": 0, "star_list": [0, 0, 0],
        }])
        self.assertEqual(self._merged_progress(initial_chunks, _STAGE_2), [])

        locked = harness.enter(_STAGE_2)
        self._assert_failure(locked, 54030)
        self.assertIsNone(harness.plan._battle_sessions.current())
        self.assertEqual(self._state(harness), initial)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), initial_bytes)

        entry = harness.enter(_STAGE_1)
        session = self._session_from_entry(harness, entry)
        harness.attach_report(session)
        before_settle = self._state(harness)
        settlement = harness.settle(session.battle_id)
        self.assertIn(54033, [frame.command for frame in settlement])
        result = self._decode("p54_pb.sc_54033", settlement[-1])["battle_result"]
        self.assertEqual(result["result"], 1)
        self.assertEqual(result["clear_times"], 1)
        self.assertEqual(result["star_list"], [
            {"star_id": 101, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            {"star_id": 102, "now_progress": 0, "need_progress": 1, "is_achieve": 1},
            {"star_id": 103, "now_progress": 45, "need_progress": 300, "is_achieve": 1},
        ])
        committed = self._state(harness)
        committed_bytes = harness.plan._settings_store._path.read_bytes()
        self.assertEqual(committed["revision"], before_settle["revision"] + 1)
        self.assertEqual(len(committed["role_transactions"]), 1)
        chunks = self._provider_chunks(harness)
        self.assertEqual(len(self._merged_progress(chunks, _STAGE_1)), 1)
        self.assertEqual(self._merged_progress(chunks, _STAGE_1)[0], {
            "id": _STAGE_1, "clear_times": 1, "star_list": [1, 1, 1],
        })
        inventory_updates = [
            self._decode("p17_pb.sc_17023", frame)
            for frame in settlement if frame.command == 17023
        ]
        self.assertIn({"normal_items": [{"id": 12, "num": 20}]}, inventory_updates)
        self.assertIn({"normal_items": [{"id": 4, "num": 120}]}, inventory_updates)
        self.assertEqual(self._decode("p17_pb.sc_17025", next(
            frame for frame in settlement if frame.command == 17025
        )), {"last_fatigue_recover_time": _NOW})
        stage_one_values = self._merged_provider_values(harness)
        self.assertEqual(stage_one_values[23009]["total_exp"], 20)
        stage_one_stamina = next(
            row["num"] for row in stage_one_values[15009]["currency_list"]
            if row["id"] == 4
        )
        # The level 1 -> 4 account-EXP grant also projects 30 stamina back.
        self.assertEqual(stage_one_stamina, 120)

        retry = harness.settle(session.battle_id)
        self.assertEqual([(frame.command, frame.body) for frame in retry],
                         [(frame.command, frame.body) for frame in settlement])
        self.assertEqual(self._state(harness), committed)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), committed_bytes)

        store_path = harness.plan._settings_store._path
        harness.plan._settings_store.close()
        cold = self._harness(temporary)
        cold.clock[0] = _NOW + 100
        cold.story._next_battle_id = session.battle_id
        self.assertEqual(self._state(cold), committed)
        cold_values = self._merged_provider_values(cold)
        cold_rows = cold_values[24009]["user_chapter_list"]
        self.assertEqual([row for row in cold_rows if row["id"] == _STAGE_1], [{
            "id": _STAGE_1, "clear_times": 1, "star_list": [1, 1, 1],
        }])
        self.assertEqual(cold_values[23009]["total_exp"], 20)

        second_entry = cold.enter(_STAGE_2)
        second_session = self._session_from_entry(cold, second_entry)
        cold.attach_report(second_session, elapsed_ms=80_421)
        second_settlement = cold.settle(second_session.battle_id)
        self.assertEqual(second_settlement[-1].command, 54033)
        self.assertEqual(self._decode("p54_pb.sc_54033", second_settlement[-1]).get("result"), 0,
                         f"second-clear-rejected commands={[frame.command for frame in second_settlement]}")
        final_state = self._state(cold)
        self.assertEqual(final_state["revision"], committed["revision"] + 1)
        self.assertEqual([row["timestamp"] for row in final_state["role_transactions"]],
                         [_NOW, _NOW + 100])
        final_values = self._merged_provider_values(cold)
        final_chunks = self._provider_chunks(cold)
        self.assertEqual(len(self._merged_progress(final_chunks, _STAGE_1)), 1)
        self.assertEqual(len(self._merged_progress(final_chunks, _STAGE_2)), 1)
        self.assertEqual(self._merged_progress(final_chunks, _STAGE_2)[0], {
            "id": _STAGE_2, "clear_times": 1, "star_list": [1, 1, 1],
        })
        self.assertEqual(final_values[23009]["total_exp"], 40)
        stamina = next(row["num"] for row in final_values[15009]["currency_list"]
                       if row["id"] == 4)
        self.assertEqual(stamina, 130)
        final_bytes = store_path.read_bytes()
        cold.plan._settings_store.close()
        reopened = self._harness(temporary)
        reopened.clock[0] = _NOW + 100
        self.assertEqual(self._state(reopened), final_state)
        self.assertEqual(reopened.plan._settings_store._path.read_bytes(), final_bytes)
        reopened_chunks = self._provider_chunks(reopened)
        self.assertEqual(len(self._merged_progress(reopened_chunks, _STAGE_1)), 1)
        self.assertEqual(len(self._merged_progress(reopened_chunks, _STAGE_2)), 1)
        reopened_values = self._merged_provider_values(reopened)
        self.assertEqual(reopened_values[23009]["total_exp"], 40)
        self.assertEqual(next(row["num"] for row in reopened_values[15009]["currency_list"]
                              if row["id"] == 4), 130)

    def test_quit_sends_only_result_without_mutating_account_state(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        session = self._session_from_entry(harness, harness.enter(_STAGE_1))
        harness.attach_report(session, outcome=3, elapsed_ms=120_000)
        before = self._state(harness)
        before_bytes = harness.plan._settings_store._path.read_bytes()

        frames = harness.settle(session.battle_id)

        self.assertEqual([frame.command for frame in frames], [54033])
        reply = self._decode("p54_pb.sc_54033", frames[0])
        self.assertEqual(reply["result"], 0)
        self.assertEqual(reply["battle_result"]["result"], 3)
        self.assertEqual(reply["battle_result"]["clear_times"], 0)
        self.assertEqual(self._state(harness), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
        self.assertTrue(session.settled)

    def test_success_can_clear_without_all_three_star_flags(self):
        cases = (
            ("dead-count", 45_144, 2, [1, 0, 1]),
            ("elapsed-limit", 301_000, 0, [1, 1, 0]),
        )
        for label, elapsed_ms, dead_count, expected_flags in cases:
            with self.subTest(case=label):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                session = self._session_from_entry(harness, harness.enter(_STAGE_1))
                harness.attach_report(session, elapsed_ms=elapsed_ms,
                                      dead_count=dead_count)

                frames = harness.settle(session.battle_id)

                self.assertEqual(frames[-1].command, 54033)
                result = self._decode("p54_pb.sc_54033", frames[-1])["battle_result"]
                flags = [row["is_achieve"] for row in result["star_list"]]
                self.assertEqual(flags, expected_flags)
                self.assertLess(sum(flags), 3)
                self.assertEqual(result["clear_times"], 1)
                chunks = self._provider_chunks(harness)
                self.assertEqual(self._merged_progress(chunks, _STAGE_1)[0]["clear_times"], 1)

    def test_cost_is_ten_without_level_up_refund_at_stable_high_exp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary, total_exp=1_000, user_level=25)
        stage_one = self._session_from_entry(harness, harness.enter(_STAGE_1))
        harness.attach_report(stage_one)
        first = harness.settle(stage_one.battle_id)
        self.assertEqual(first[-1].command, 54033)
        stage_one_values = self._merged_provider_values(harness)
        self.assertEqual(stage_one_values[23009]["total_exp"], 1_020)
        self.assertEqual(next(row["num"] for row in stage_one_values[15009]["currency_list"]
                              if row["id"] == 4), 90)

        harness.clock[0] = _NOW + 100
        harness.story._next_battle_id = stage_one.battle_id
        stage_two = self._session_from_entry(harness, harness.enter(_STAGE_2))
        harness.attach_report(stage_two)
        second = harness.settle(stage_two.battle_id)
        self.assertEqual(second[-1].command, 54033)
        final_values = self._merged_provider_values(harness)
        self.assertEqual(final_values[23009]["total_exp"], 1_040)
        self.assertEqual(next(row["num"] for row in final_values[15009]["currency_list"]
                              if row["id"] == 4), 80)

    def test_wrong_team_owner_peer_and_report_leave_prologue_uncommitted(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        wrong_team = self._harness(temporary)
        before = self._state(wrong_team)
        before_bytes = wrong_team.plan._settings_store._path.read_bytes()
        rejected = wrong_team.enter(_STAGE_1, owner_id=_PLAYER_ID + 1)
        self._assert_failure(rejected, 54030)
        self.assertIsNone(wrong_team.plan._battle_sessions.current())
        self.assertEqual(self._state(wrong_team), before)
        self.assertEqual(wrong_team.plan._settings_store._path.read_bytes(), before_bytes)

        # Use a separate store so the wrong-owner and report checks are isolated.
        temporary_owner = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_owner.cleanup)
        harness = self._harness(temporary_owner)
        session = self._session_from_entry(harness, harness.enter(_STAGE_1))
        harness.attach_report(session)
        before = self._state(harness)
        before_bytes = harness.plan._settings_store._path.read_bytes()
        foreign = OwnAccountConnection(harness.plan, _FakeBaseConnection(), "game")
        foreign._state = "initialized"
        foreign._base._broker = SimpleNamespace(_config=SimpleNamespace(
            user_id=_PLAYER_ID, channel_id=_CHANNEL_ID, server_id=_SERVER_ID,
        ))
        foreign_frame = ClientFrame(
            54032, 1, 0,
            self.codec.encode("p54_pb.cs_54032", {"battle_id": session.battle_id}),
            8,
        )
        foreign_reply = foreign._handle_extension_rpc(foreign_frame)
        self._assert_failure(foreign_reply, 54032)
        self.assertEqual(self._state(harness), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)

        # A valid ticket cannot be completed from a different UDP peer.
        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            harness.plan._battle_sessions.accept_report(
                ("udp-test", 2), session.report,
            )
        self.assertIs(harness.plan._battle_sessions.current(), session)
        self.assertFalse(session.settled)
        self.assertEqual(self._state(harness), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)

        # A seizure report is the wrong result type for a prologue ticket.
        temporary_report = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_report.cleanup)
        report_harness = self._harness(temporary_report)
        report_session = self._session_from_entry(
            report_harness, report_harness.enter(_STAGE_1),
        )
        report_harness.plan._battle_sessions.ready(
            _PEER, _PLAYER_ID, report_session.battle_id,
        )
        before = self._state(report_harness)
        before_bytes = report_harness.plan._settings_store._path.read_bytes()
        with self.assertRaisesRegex(BattleSessionError, "battle-result-mismatch"):
            report_harness.plan._battle_sessions.accept_report(_PEER, BattleReport(
                report_session.battle_id, _PLAYER_ID, 1, 45_144, 1,
            ))
        self._assert_failure(report_harness.settle(report_session.battle_id), 54032)
        self.assertIsNone(report_session.report)
        self.assertEqual(self._state(report_harness), before)
        self.assertEqual(report_harness.plan._settings_store._path.read_bytes(), before_bytes)

    def test_codec_and_revision_cas_failures_do_not_commit_progress(self):
        for failure in ("codec", "cas"):
            with self.subTest(failure=failure):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                session = self._session_from_entry(harness, harness.enter(_STAGE_1))
                harness.attach_report(session)
                before = self._state(harness)
                path = harness.plan._settings_store._path
                before_bytes = path.read_bytes()

                if failure == "codec":
                    original_encode = harness.plan._codec.encode

                    def fail_progress_push(message, values):
                        if message == "p24_pb.sc_24009":
                            raise CodecError("test-prologue-progress-encode-failure")
                        return original_encode(message, values)

                    with patch.object(harness.plan._codec, "encode",
                                      side_effect=fail_progress_push):
                        frames = harness.settle(session.battle_id)
                else:
                    with patch.object(
                        harness.plan._settings_store, "commit_role_transaction",
                        side_effect=SettingsStoreError(
                            "settings-store-role-revision-conflict",
                        ),
                    ):
                        frames = harness.settle(session.battle_id)

                self._assert_failure(frames, 54032)
                self.assertEqual(self._state(harness), before)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertFalse(session.settled)
                self.assertIs(harness.plan._battle_sessions.current(), session)


if __name__ == "__main__":
    unittest.main()
