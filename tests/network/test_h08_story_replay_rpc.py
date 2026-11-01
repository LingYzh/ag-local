from __future__ import annotations

from copy import deepcopy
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

from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH
from test_h08_seizure_reward_rpc import (
    _NOW,
    _RESET,
    _SeizureRewardRpcHarness,
    _values as _reward_values,
)
from test_h08_seizure_battle import _common_info
from v5_server.business import h07_chips_rules, h07_gear_rpc
from v5_server.business import h08_seizure_battle as battle_rpc
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.business.h08_battle_session import (
    BattleSessionError,
    BattleSessions,
    MAX_STORY_SESSION_SECONDS,
)
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_PLAYER_ID = 223344
_CHANNEL_ID = 6
_SERVER_ID = 4
_UDP_PORT = 43127
_REPLAY_A = 1010607
_REPLAY_B = 1010107
_UNCLEARED = 1010503
_NON_TAG2 = 1010603
_OTHER_STAGE = 1030101
_TEST_MIMIR_ID = min(
    chip_id for chip_id, row in h07_chips_rules.CHIPS.items() if row[0] == 1
)
_TEST_MIMIR_CHIP_ID = min(
    chip_id for chip_id, row in h07_chips_rules.CHIPS.items() if row[0] == 2
)


def _values(rows: list[dict] | None = None) -> dict:
    values = _reward_values(now=_NOW, score=4000, reset=_RESET)
    values[35011]["stage_id"] = 3_070_120
    values[12009] = {"user_level": 1}
    values[13009] = {"equip_list": [
        {"equip_id": 9001, "prefab_id": 77, "hero_id": 1095},
    ]}
    values[46011] = {"servant_list": [
        {"uid": 7001, "id": 4001, "stage": 1, "is_locked": 0},
    ]}
    values[50001] = {
        "unlock_kernel_chip": [_TEST_MIMIR_ID],
        "unlock_secondary_chip": [_TEST_MIMIR_CHIP_ID],
        "unlock_hero_chip": [],
        "unlock_reviser_chip": [],
        "hero_chip_state": [],
    }
    common = _common_info()
    mimir = common["mimir_info"][0]
    values[63005] = {
        "teams_info_list": [{
            "team_type": 11,
            "cont_teams": [{
                "cont_id": 0,
                "teams": [{
                    "team_index": 0,
                    "hero_list": [{
                        "hero_id": common["hero_list"][0]["hero_id"],
                        "hero_type": 1,
                        "owner_id": 0,
                    }],
                    "cooperate_unique_skill_id": common["cooperate_unique_skill_id"],
                    "mimir_info": {
                        "mimir_id": mimir["mimir_id"],
                        "chip_list": list(mimir["chip_list"]),
                        "hero_id": 0,
                    },
                }],
            }],
        }],
        "chess_teams_info_list": [{"team_type": 101, "cont_teams": [], "data": {}}],
        "solo_challenge_teams_info_list": [
            {"team_type": 210, "cont_teams": [], "data": []},
        ],
        "formation_teams_info_list": [{
            "team_type": 9999,
            "cont_teams": [{"cont_id": 1, "teams": []}],
            "data": [{"cont_id": 1, "name": "Sibling", "tags": [2]}],
        }],
        "provider_extension": {"preserve": True},
    }
    rows = rows if rows is not None else [
        {"id": _REPLAY_A, "clear_times": 2, "star_list": [101, 103]},
        {"id": _UNCLEARED, "clear_times": 0, "star_list": []},
        {"id": _REPLAY_B, "clear_times": 1, "star_list": [101]},
        {"id": _OTHER_STAGE, "clear_times": 1, "star_list": [101]},
        {"id": _NON_TAG2, "clear_times": 1, "star_list": [101]},
    ]
    values[24009] = {"user_chapter_list": deepcopy(rows)}
    return values


def _progress_chunks(records: list[dict]) -> tuple[list[int], list[int]]:
    chapter_records = [row for row in records if row["command"] == 24009]
    if len(chapter_records) != 2:
        raise AssertionError("fixture-must-have-two-chapter-chunks")
    return tuple(
        [row["id"] for row in record["values"]["user_chapter_list"]]
        for record in chapter_records
    )


class _StoryRpcHarness:
    def __init__(self, path: Path, codec: Codec, rows: list[dict] | None = None,
                 duplicate_rows: tuple[dict, dict] | None = None):
        self.rpc = _SeizureRewardRpcHarness(path, codec, _values(rows))
        self.plan = self.rpc.plan
        self.connection = self.rpc.connection
        self.codec = codec
        self.connection._base._broker = SimpleNamespace(_config=SimpleNamespace(
            user_id=_PLAYER_ID, channel_id=_CHANNEL_ID, server_id=_SERVER_ID,
        ))

        # Model the actual initialization seed: 24009 is sent in two chapter
        # chunks, while rule evaluation must see their combined progress.
        records = self.plan._seed["records"]
        chapter_index = next(
            index for index, row in enumerate(records) if row["command"] == 24009
        )
        chapter_rows = records.pop(chapter_index)["values"]["user_chapter_list"]
        first_chunk = deepcopy(chapter_rows[:2])
        second_chunk = deepcopy(chapter_rows[2:])
        if duplicate_rows is not None:
            first_chunk.append(deepcopy(duplicate_rows[0]))
            second_chunk.append(deepcopy(duplicate_rows[1]))
        records.extend((
            {"command": 24009, "values": {"user_chapter_list": first_chunk}},
            {"command": 24009, "values": {"user_chapter_list": second_chunk}},
        ))
        self.chapter_chunk_ids = _progress_chunks(records)
        self.plan._settings_store._allowed_role_targets.update(
            h07_gear_rpc.allowed_targets(_values())
        )

        self.plan._battle_udp_port = _UDP_PORT
        self.clock = [100.0]
        self._next_battle_id = 9_000_000
        self.plan._battle_sessions = BattleSessions(
            lambda owner: owner is self.connection and self.connection._state == "initialized",
            clock=lambda: self.clock[0],
            id_factory=self._issue_id,
        )

    def _issue_id(self) -> int:
        self._next_battle_id += 1
        return self._next_battle_id

    def frame(self, command: int, values: dict) -> ClientFrame:
        return ClientFrame(
            command,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            self.codec.encode(f"p{command // 1000}_pb.cs_{command}", values),
            8,
        )

    def request(self, command: int, values: dict):
        return self.connection._handle_extension_rpc(self.frame(command, values))

    def enter(self, stage_id: int = _REPLAY_A, activity_id: int = 0):
        return self.request(54034, {"stage_id": stage_id, "activity_id": activity_id})

    def settle(self, battle_id: int):
        return self.request(54032, {"battle_id": battle_id})


class StoryReplayRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, directory: tempfile.TemporaryDirectory,
                 rows: list[dict] | None = None,
                 duplicate_rows: tuple[dict, dict] | None = None) -> _StoryRpcHarness:
        harness = _StoryRpcHarness(
            Path(directory.name) / "story-settings.json", self.codec, rows, duplicate_rows,
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, message: str, frame: ClientFrame) -> dict:
        return self.codec.decode(message, frame.body)

    def _assert_rejected(self, harness: _StoryRpcHarness, frames: tuple,
                         command: int) -> None:
        response_command = 54035 if command == 54034 else 54033
        self.assertEqual([frame.command for frame in frames], [response_command])
        self.assertEqual(
            self._decode(f"p54_pb.sc_{response_command}", frames[0]), {"result": 2},
        )
        self.assertEqual(harness.connection._state, "initialized")

    def test_story_entry_and_result_commit_provider_chunk_and_replay_exactly(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        initial_state = harness.plan._settings_store.snapshot()
        initial_bytes = harness.plan._settings_store._path.read_bytes()
        initial_seed = deepcopy(harness.plan._seed)

        entry = harness.enter(_REPLAY_A)

        self.assertEqual([frame.command for frame in entry], [54035])
        self.assertEqual([(frame.index, frame.server_index) for frame in entry], [(1, 1)])
        entry_values = self._decode("p54_pb.sc_54035", entry[0])
        session = harness.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        self.assertEqual(entry_values, {"result": 0, "battle_id": session.battle_id})
        self.assertTrue(session.battle_id > 0)
        self.assertEqual(session.mode, "story")
        self.assertEqual(session.stage_id, _REPLAY_A)
        self.assertEqual(session.player_id, _PLAYER_ID)
        self.assertIsNone(session.peer)
        self.assertIsNone(session.report)
        self.assertEqual(harness.plan._settings_store.snapshot(), initial_state)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), initial_bytes)
        self.assertEqual(harness.plan._seed, initial_seed)
        self.assertEqual(harness.chapter_chunk_ids,
                         ([_REPLAY_A, _UNCLEARED], [_REPLAY_B, _OTHER_STAGE, _NON_TAG2]))

        # Story completion is local TCP state only; the battle-only UDP ready
        # path explicitly refuses this session type.
        with self.assertRaisesRegex(BattleSessionError, "battle-ready-mismatch"):
            harness.plan._battle_sessions.ready(("udp-test", 1), _PLAYER_ID, session.battle_id)
        before_result = harness.plan._settings_store.snapshot()
        before_result_bytes = harness.plan._settings_store._path.read_bytes()
        settlement = harness.settle(session.battle_id)

        self.assertEqual([frame.command for frame in settlement], [24009, 54033])
        self.assertEqual([(frame.index, frame.server_index) for frame in settlement], [(2, 2), (2, 3)])
        progress = self._decode("p24_pb.sc_24009", settlement[0])
        self.assertEqual(progress["user_chapter_list"], [{
            "id": _REPLAY_A, "clear_times": 3, "star_list": [101, 103],
        }])
        result = self._decode("p54_pb.sc_54033", settlement[1])
        self.assertEqual(result["result"], 0)
        battle_result = result["battle_result"]
        self.assertEqual(battle_result["battle_id"], session.battle_id)
        self.assertEqual(battle_result["result"], 1)
        self.assertEqual(battle_result["dest"], _REPLAY_A)
        self.assertEqual(battle_result["clear_times"], 1)
        self.assertEqual(battle_result["target_times"], 1)
        self.assertEqual(battle_result["use_seconds"], 0)
        self.assertEqual(battle_result["star_list"], [{
            "star_id": 101, "now_progress": 1,
            "need_progress": 1, "is_achieve": 1,
        }])
        self.assertEqual(battle_result.get("hero_id_list", []), [])
        self.assertEqual(battle_result["all_drop_list"][0]["battle_times"], 1)
        self.assertEqual(battle_result["all_drop_list"][0].get("gain_list", []), [])
        self.assertEqual(battle_result["all_drop_list"][0].get("extra_list", []), [])
        self.assertTrue(session.settled)

        committed = harness.plan._settings_store.snapshot()
        committed_bytes = harness.plan._settings_store._path.read_bytes()
        self.assertEqual(committed["revision"], before_result["revision"] + 1)
        self.assertEqual(len(committed["role_transactions"]), 1)
        self.assertEqual(committed["role_transactions"][0], {
            "kind": "chapter_story_replay",
            "target_id": _REPLAY_A,
            "items": [],
            "timestamp": _NOW,
            "request": {"battle_id": session.battle_id},
        })
        self.assertNotEqual(committed_bytes, before_result_bytes)

        retry = harness.settle(session.battle_id)
        self.assertEqual([frame.command for frame in retry], [24009, 54033])
        first_semantics = (
            self._decode("p24_pb.sc_24009", settlement[0]),
            self._decode("p54_pb.sc_54033", settlement[1]),
        )
        retry_semantics = (
            self._decode("p24_pb.sc_24009", retry[0]),
            self._decode("p54_pb.sc_54033", retry[1]),
        )
        self.assertEqual(retry_semantics, first_semantics)
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), committed_bytes)
        self.assertEqual(harness.connection._state, "initialized")

    def test_rejects_uncleared_non_tag2_and_activity_without_writes(self):
        cases = (
            (_UNCLEARED, 0),
            (_NON_TAG2, 0),
            (_REPLAY_A, 9),
        )
        for stage_id, activity_id in cases:
            with self.subTest(stage_id=stage_id, activity_id=activity_id):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                before = harness.plan._settings_store.snapshot()
                before_bytes = harness.plan._settings_store._path.read_bytes()
                frames = harness.enter(stage_id, activity_id)
                self._assert_rejected(harness, frames, 54034)
                self.assertIsNone(harness.plan._battle_sessions.current())
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)

    def test_identical_duplicate_progress_rows_across_chunks_are_safe(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        duplicate = {"id": 5010101, "clear_times": 1, "star_list": [101]}
        harness = self._harness(temporary, duplicate_rows=(duplicate, duplicate))
        before = harness.plan._settings_store.snapshot()
        before_bytes = harness.plan._settings_store._path.read_bytes()

        entry = harness.enter(_REPLAY_A)
        session = harness.plan._battle_sessions.current()
        self.assertEqual([frame.command for frame in entry], [54035])
        self.assertEqual(harness.chapter_chunk_ids[0][-1], duplicate["id"])
        self.assertEqual(harness.chapter_chunk_ids[1][-1], duplicate["id"])
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)

        settlement = harness.settle(session.battle_id)
        self.assertEqual([frame.command for frame in settlement], [24009, 54033])
        progress = self._decode("p24_pb.sc_24009", settlement[0])["user_chapter_list"]
        self.assertEqual(progress[0]["id"], _REPLAY_A)
        self.assertEqual(progress[0]["clear_times"], 3)
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)

    def test_conflicting_duplicate_progress_rows_fail_closed_without_writes(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        first = {"id": 5010101, "clear_times": 1, "star_list": [101]}
        conflicting = {"id": 5010101, "clear_times": 2, "star_list": [101, 103]}
        harness = self._harness(temporary, duplicate_rows=(first, conflicting))
        before = harness.plan._settings_store.snapshot()
        before_bytes = harness.plan._settings_store._path.read_bytes()
        seed_before = deepcopy(harness.plan._seed)

        frames = harness.enter(_REPLAY_A)

        self._assert_rejected(harness, frames, 54034)
        self.assertIsNone(harness.plan._battle_sessions.current())
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
        self.assertEqual(harness.plan._seed, seed_before)

    def test_foreign_wrong_ticket_expired_and_replaced_entries_cannot_settle(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        before = harness.plan._settings_store.snapshot()
        before_bytes = harness.plan._settings_store._path.read_bytes()
        entry = harness.enter(_REPLAY_A)
        first = harness.plan._battle_sessions.current()
        self.assertEqual(self._decode("p54_pb.sc_54035", entry[0])["battle_id"], first.battle_id)

        foreign = OwnAccountConnection(harness.plan, _FakeBaseConnection(), "game")
        foreign._state = "initialized"
        foreign_frame = ClientFrame(
            54032, 1, 0,
            self.codec.encode("p54_pb.cs_54032", {"battle_id": first.battle_id}), 8,
        )
        foreign_frames = foreign._handle_extension_rpc(foreign_frame)
        self._assert_rejected(harness, foreign_frames, 54032)
        wrong_ticket = harness.settle(first.battle_id + 1)
        self._assert_rejected(harness, wrong_ticket, 54032)
        self.assertIs(harness.plan._battle_sessions.current(), first)

        replacement = harness.enter(_REPLAY_B)
        second = harness.plan._battle_sessions.current()
        self.assertEqual([frame.command for frame in replacement], [54035])
        self.assertNotEqual(second.battle_id, first.battle_id)
        self.assertEqual(second.stage_id, _REPLAY_B)
        self._assert_rejected(harness, harness.settle(first.battle_id), 54032)
        self.assertIs(harness.plan._battle_sessions.current(), second)
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)

        harness.clock[0] = second.started_at + MAX_STORY_SESSION_SECONDS + 0.001
        self._assert_rejected(harness, harness.settle(second.battle_id), 54032)
        self.assertIsNone(harness.plan._battle_sessions.current())
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)

    def test_codec_and_revision_cas_failures_leave_story_uncommitted(self):
        for failure in ("codec", "cas"):
            with self.subTest(failure=failure):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                entry = harness.enter(_REPLAY_A)
                session = harness.plan._battle_sessions.current()
                self.assertEqual([frame.command for frame in entry], [54035])
                before = harness.plan._settings_store.snapshot()
                path = harness.plan._settings_store._path
                before_bytes = path.read_bytes()

                if failure == "codec":
                    original_encode = harness.plan._codec.encode

                    def fail_progress_push(message, values):
                        if message == "p24_pb.sc_24009":
                            raise CodecError("test-story-progress-encode-failure")
                        return original_encode(message, values)

                    with patch.object(harness.plan._codec, "encode",
                                      side_effect=fail_progress_push):
                        frames = harness.settle(session.battle_id)
                else:
                    with patch.object(
                        harness.plan._settings_store, "commit_role_transactions",
                        side_effect=SettingsStoreError("settings-store-role-revision-conflict"),
                    ):
                        frames = harness.settle(session.battle_id)

                self._assert_rejected(harness, frames, 54032)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertFalse(session.settled)
                self.assertIs(harness.plan._battle_sessions.current(), session)

    def test_disconnect_invalidates_owner_bound_story_ticket(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        before = harness.plan._settings_store.snapshot()
        before_bytes = harness.plan._settings_store._path.read_bytes()
        harness.enter(_REPLAY_A)
        session = harness.plan._battle_sessions.current()
        harness.connection._state = "closed"
        self.assertIsNone(harness.plan._battle_sessions.current())
        with self.assertRaisesRegex(BattleSessionError, "battle-session-mismatch"):
            harness.plan._battle_sessions.owned(harness.connection, session.battle_id)
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)

    def test_story_and_seizure_entries_share_one_owner_bound_session_slot(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        story_entry = harness.enter(_REPLAY_A)
        story_session = harness.plan._battle_sessions.current()
        self.assertEqual([frame.command for frame in story_entry], [54035])
        self.assertEqual(story_session.mode, "story")

        seizure_entry = harness.request(54030, {
            "common_info": _common_info(), "is_restarted_battle": 0,
        })
        seizure_session = harness.plan._battle_sessions.current()
        self.assertEqual([frame.command for frame in seizure_entry], [54031, 54003, 54007])
        self.assertEqual(seizure_session.mode, "seizure")
        self.assertIsNot(seizure_session, story_session)
        self.assertEqual(seizure_session.battle_id, self._decode(
            "p54_pb.sc_54007", seizure_entry[-1],
        )["battle_start"]["battle_id"])
        self._assert_rejected(harness, harness.settle(story_session.battle_id), 54032)
        self.assertIs(harness.plan._battle_sessions.current(), seizure_session)

        # A subsequent story ticket occupies the same single slot and revokes
        # the pending UDP battle identity; the old ticket cannot complete.
        next_story = harness.enter(_REPLAY_B)
        next_session = harness.plan._battle_sessions.current()
        self.assertEqual([frame.command for frame in next_story], [54035])
        self.assertEqual(next_session.mode, "story")
        self.assertIsNot(next_session, seizure_session)
        self._assert_rejected(harness, harness.settle(seizure_session.battle_id), 54032)
        self.assertIs(harness.plan._battle_sessions.current(), next_session)


if __name__ == "__main__":
    unittest.main()
