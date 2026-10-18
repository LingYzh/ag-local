from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import test_h07_role_collection_rpc as collection_fixture
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business import h07_role_stories as role_stories
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    InitializationError,
    OwnAccountConnection,
)
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_HERO_ID = 1095
_ARCHIVE_ID = 1095
_NOW = 1_800_000_000
_STORY_1 = 210950105
_STORY_2 = 210950106
_REWARD = {"id": 11095, "num": 10}
_SCHEMA_PATH = (
    ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
)


def _values(*, completed_stories=(_STORY_1, _STORY_2), trust_level=5):
    values = collection_fixture._values()
    own = values[14009]
    hero = own["hero_info_list"][0]
    hero["hero_base_info"]["level"] = 80
    hero["trust"]["level"] = trust_level
    archive = own["archives"][0]
    ordinary_stories = sorted(
        story_id for story_id, rule in role_stories.STORY_RULES.items()
        if rule[0] == _ARCHIVE_ID
    )
    archive.update({
        "video_list": ordinary_stories,
        "selected_picture": {"type": 0, "id": 0},
        "hero_story_list": [],
        "super_heart_link_list": [],
    })
    values[52001]["plot_info"] = [
        {"id": story_id, "is_view": 1} for story_id in completed_stories
    ]
    return values


class _RoleArchivePlan(collection_fixture._RoleCollectionPlan):
    def __init__(self, path, codec, values):
        super().__init__(path, codec, values)
        self._base_balances = {1: 100}
        self._base_sources = {1: 15009}

    def _save_setting(self, kind, *values):
        try:
            if kind == "role_transaction":
                transaction, revision = values
                self._settings_store.commit_role_transaction(
                    transaction, expected_revision=revision
                )
            elif kind == "role_transactions":
                transactions, revision = values
                self._settings_store.commit_role_transactions(
                    transactions, expected_revision=revision
                )
            else:
                raise AssertionError(f"unexpected setting kind: {kind}")
        except settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _RoleArchiveRpcHarness:
    def __init__(self, path, codec, values=None):
        self.plan = _RoleArchivePlan(
            path, codec, _values() if values is None else values
        )
        self.connection = OwnAccountConnection(
            self.plan, collection_fixture._FakeBaseConnection(), "game"
        )
        self.connection._state = "initialized"

    def request(self, command, index, server_index, values):
        body = self.plan._codec.encode(f"p{command // 1000}_pb.cs_{command}", values)
        frame = ClientFrame(command, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class H07RoleArchiveRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _harness(self, temporary, values=None):
        harness = _RoleArchiveRpcHarness(
            Path(temporary.name) / "settings.json", self.codec, values
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def test_type_one_wallpaper_persists_for_owned_form_and_rejects_other_targets(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        harness = self._harness(temporary)

        _request, frames = harness.request(
            71106, 1, 0,
            {"archive_id": _ARCHIVE_ID, "type": 1, "id": _HERO_ID},
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in frames],
            [(71107, 1, 1)],
        )
        self.assertEqual(self._decode(71107, frames[-1]), {"result": 0})
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual(state["role_transactions"][0]["kind"], "archive_wallpaper_hero")

        harness.plan._settings_store.close()
        reopened = self._harness(temporary)
        settings = reopened.plan._settings_store.snapshot()
        own, _balances, _sources, _rewards = reopened.plan._role_projection(
            _NOW, settings, reopened.plan._base_balances, reopened.plan._base_sources
        )
        self.assertEqual(
            own["archives"][0]["selected_picture"], {"type": 1, "id": _HERO_ID}
        )

        invalid_targets = (
            {"archive_id": _ARCHIVE_ID, "type": 1, "id": 1096},
            {"archive_id": _ARCHIVE_ID, "type": 1, "id": 999999},
            {"archive_id": 1094, "type": 1, "id": _HERO_ID},
        )
        for target in invalid_targets:
            with self.subTest(target=target):
                failed_temp = tempfile.TemporaryDirectory()
                self.addCleanup(failed_temp.cleanup)
                failed = self._harness(failed_temp)
                before = failed.plan._settings_store.snapshot()
                with self.assertRaises(InitializationError) as caught:
                    failed.request(71106, 1, 0, target)
                self.assertEqual(caught.exception.code, "role-wallpaper-not-supported")
                self.assertEqual(failed.plan._settings_store.snapshot(), before)

    def test_hero_story_grants_exact_reward_once_and_survives_failed_write_and_reopen(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        harness = self._harness(temporary)
        request_body = self.codec.encode("p71_pb.cs_71108", {"hero_id": _HERO_ID})
        request = ClientFrame(71108, 1, 0, request_body, 8)
        before_bytes = path.read_bytes()
        before_state = harness.plan._settings_store.snapshot()
        before_cursors = (
            harness.connection._last_request_index,
            harness.connection._last_ack,
            harness.connection._highest_server_index,
            harness.connection._next_server_index,
        )

        with patch(
            "v5_server.business.h07_settings_store.os.replace",
            side_effect=OSError("synthetic write failure"),
        ):
            with self.assertRaises(InitializationError) as caught:
                harness.connection._handle_extension_rpc(request)
        self.assertEqual(caught.exception.code, "settings-store-io-error")
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual(
            (
                harness.connection._last_request_index,
                harness.connection._last_ack,
                harness.connection._highest_server_index,
                harness.connection._next_server_index,
            ),
            before_cursors,
        )

        frames = harness.connection._handle_extension_rpc(request)
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in frames],
            [(17023, 0, 1), (71109, 1, 2)],
        )
        self.assertEqual(
            self._decode(17023, frames[0])["normal_items"], [_REWARD]
        )
        self.assertEqual(
            self._decode(71109, frames[-1]), {"result": 0, "reward_list": [_REWARD]}
        )
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(len(committed["role_transactions"]), 1)

        _repeat_request, repeat_frames = harness.request(
            71108, 2, frames[-1].server_index, {"hero_id": _HERO_ID}
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in repeat_frames],
            [(71109, 2, 3)],
        )
        repeated = self._decode(71109, repeat_frames[-1])
        self.assertEqual(repeated["result"], 0)
        self.assertEqual(repeated.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        harness.plan._settings_store.close()
        reopened = self._harness(temporary)
        settings = reopened.plan._settings_store.snapshot()
        own, balances, _sources, rewards = reopened.plan._role_projection(
            _NOW, settings, reopened.plan._base_balances, reopened.plan._base_sources
        )
        self.assertEqual(own["archives"][0]["hero_story_list"], [
            {"hero_id": _HERO_ID, "is_viewed": True}
        ])
        self.assertEqual(balances[11095], 10)
        self.assertEqual(rewards, [[_REWARD]])

    def test_high_character_level_with_low_trust_rejects_hero_and_super_stories(self):
        for command, payload, expected_code in (
            (71108, {"hero_id": _HERO_ID}, "role-hero-story-not-supported"),
            (71114, {"archive_id": _ARCHIVE_ID, "index": 1}, "role-super-story-locked"),
        ):
            with self.subTest(command=command):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(
                    temporary, _values(trust_level=1)
                )
                path = Path(temporary.name) / "settings.json"
                before_bytes = path.read_bytes()
                before_state = harness.plan._settings_store.snapshot()
                with self.assertRaises(InitializationError) as caught:
                    harness.request(command, 1, 0, payload)
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
                self.assertEqual(
                    (harness.connection._last_request_index,
                     harness.connection._last_ack,
                     harness.connection._highest_server_index,
                     harness.connection._next_server_index),
                    (0, 0, 0, 1),
                )

    def test_super_heart_reads_require_completion_and_preserve_one_to_two_order(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(
            temporary, _values(completed_stories=())
        )
        with self.assertRaises(InitializationError) as caught:
            harness.request(71114, 1, 0, {"archive_id": _ARCHIVE_ID, "index": 1})
        self.assertEqual(caught.exception.code, "role-super-story-not-completed")
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)

        completed_temp = tempfile.TemporaryDirectory()
        self.addCleanup(completed_temp.cleanup)
        completed = self._harness(completed_temp)
        _first_request, first = completed.request(
            71114, 1, 0, {"archive_id": _ARCHIVE_ID, "index": 1}
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in first],
            [(71115, 1, 1)],
        )
        self.assertEqual(self._decode(71115, first[-1]), {"result": 0})
        after_first = completed.plan._settings_store.snapshot()
        self.assertEqual(after_first["revision"], 1)

        _second_request, second = completed.request(
            71114, 2, first[-1].server_index,
            {"archive_id": _ARCHIVE_ID, "index": 2},
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in second],
            [(71115, 2, 2)],
        )
        self.assertEqual(completed.plan._settings_store.snapshot()["revision"], 2)
        _duplicate_request, duplicate = completed.request(
            71114, 3, second[-1].server_index,
            {"archive_id": _ARCHIVE_ID, "index": 2},
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in duplicate],
            [(71115, 3, 3)],
        )
        self.assertEqual(completed.plan._settings_store.snapshot()["revision"], 2)

        completed.plan._settings_store.close()
        # Reopen the same save and verify both super slots replay in order.
        replay = self._harness(completed_temp)
        replay_settings = replay.plan._settings_store.snapshot()
        own, _balances, _sources, _rewards = replay.plan._role_projection(
            _NOW, replay_settings, replay.plan._base_balances,
            replay.plan._base_sources,
        )
        self.assertEqual(
            own["archives"][0]["super_heart_link_list"],
            [{"index": 1, "is_viewed": True}, {"index": 2, "is_viewed": True}],
        )


if __name__ == "__main__":
    unittest.main()
