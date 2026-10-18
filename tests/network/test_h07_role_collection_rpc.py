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

from v5_server.business import h07_role_collections as role_collections
from v5_server.business import h07_role_transactions as role_transactions
from v5_server.business import h07_settings_store as settings_store
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    InitializationError,
    OwnAccountConnection,
)
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_HERO_ID = 1095
_NOW = 1_800_000_000
_PICTURES = (2109501, 2109502, 2109503)
_UINT32_MAX = 0xFFFFFFFF
_SCHEMA_PATH = (
    ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
)


def _values(*, picture_ids=_PICTURES):
    own = {
        "hero_info_list": [
            {
                "hero_base_info": {
                    "id": _HERO_ID,
                    "level": 0,
                    "star": 0,
                    "exp": 0,
                    "weapon": {"exp": 0, "breakthrough": 0, "servant_uid": 7001},
                    "using_skin": 0,
                    "break_level": 0,
                    "weapon_module_level": 0,
                    "battle_using_skin": 0,
                },
                "unlock": 1,
                "clear_times": 0,
                "weapon_module_assignment": 0,
                "trust": {"level": 1, "exp": 0, "mood": 3, "relation": {}},
                "unlocked_skin": [
                    {"skin_id": _HERO_ID, "time": 0},
                    {"skin_id": _HERO_ID + 1, "time": 0},
                ],
                "equip": [{"pos": 1, "equip_id": 9001}],
            }
        ],
        "archives": [{"archive_id": _HERO_ID, "exp": 1000}],
    }
    return {
        14009: own,
        52001: {
            "inbetweening_info": [
                {"id": picture_id, "is_receive": 0, "is_view": 0}
                for picture_id in picture_ids
            ]
        },
    }


class _FakeBaseConnection:
    state = "authenticated"
    events = ()


class _RoleCollectionPlan:
    def __init__(self, path, codec, values):
        self._codec = codec
        self._now_value = _NOW
        self._values = deepcopy(values)
        self._items = [
            (14009, "p14_pb", "sc_14009"),
            (52001, "p52_pb", "sc_52001"),
        ]
        self._content = {"starter": {"skin_id": 1}}
        self._base_balances = {1: 100}
        self._base_sources = {1: 15009}
        self._role_transactions_enabled = True
        self._settings_store = settings_store.SettingsStore(
            path,
            binding={
                "session_config_sha256": "1" * 64,
                "seed_sha256": "2" * 64,
                "content_config_sha256": "3" * 64,
            },
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=role_transactions.allowed_role_targets(
                self._values[14009]
            ),
            allowed_role_item_ids={1},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _now(self):
        return self._now_value

    def _provider_values(self, now):
        values = deepcopy(self._values)
        role_collections.render_picture_overlay(
            values, self._settings_store.snapshot()
        )
        return tuple(values[command] for command, _provider, _message in self._items)

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, now, settings, balances, sources, *, values=None):
        provider_values = (
            deepcopy(self._values)
            if values is None else values
        )
        return role_transactions.project_role_transactions(
            provider_values, settings, now, balances, sources
        )

    def _save_setting(self, kind, *values):
        if kind != "role_transactions":
            raise AssertionError(f"unexpected setting kind: {kind}")
        transactions, revision = values
        try:
            self._settings_store.commit_role_transactions(
                transactions, expected_revision=revision
            )
        except settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _RoleCollectionRpcHarness:
    def __init__(self, path, codec, values=None):
        self.plan = _RoleCollectionPlan(path, codec, _values() if values is None else values)
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game"
        )
        self.connection._state = "initialized"

    def request(self, command, index, server_index, values):
        body = self.plan._codec.encode(f"p{command // 1000}_pb.cs_{command}", values)
        frame = ClientFrame(command, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class H07RoleCollectionRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _harness(self, temporary, values=None):
        harness = _RoleCollectionRpcHarness(
            Path(temporary.name) / "settings.json", self.codec, values
        )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def test_picture_view_then_batch_reward_commit_once_and_replay_after_reopen(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "settings.json"
        harness = self._harness(temporary)

        _view_request, view_frames = harness.request(
            52014, 1, 0, {"id": _PICTURES[0], "type": 6}
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in view_frames],
            [(52015, 1, 1)],
        )
        self.assertEqual(self._decode(52015, view_frames[-1]), {"result": 0})
        view_state = harness.plan._settings_store.snapshot()
        self.assertEqual(view_state["revision"], 1)
        self.assertEqual(len(view_state["role_transactions"]), 1)
        self.assertEqual(harness.plan._base_balances, {1: 100})

        _claim_request, claim_frames = harness.request(
            52004,
            2,
            view_frames[-1].server_index,
            {"id_list": list(_PICTURES)},
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in claim_frames],
            [(17023, 0, 2), (52005, 2, 3)],
        )
        self.assertEqual(
            self._decode(17023, claim_frames[0])["normal_items"],
            [{"id": 1, "num": 160}],
        )
        self.assertEqual(
            self._decode(52005, claim_frames[-1]),
            {"result": 0, "item_list": [{"id": 1, "num": 20}] * 3},
        )
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 2)
        self.assertEqual(len(committed["role_transactions"]), 4)
        self.assertEqual(
            [row["kind"] for row in committed["role_transactions"]],
            ["picture_view", "picture_reward", "picture_reward", "picture_reward"],
        )
        self.assertEqual(
            [row["target_id"] for row in committed["role_transactions"][1:]],
            list(_PICTURES),
        )

        _repeat_request, repeat_frames = harness.request(
            52004, 3, claim_frames[-1].server_index, {"id_list": list(_PICTURES)}
        )
        self.assertEqual(
            [(frame.command, frame.index, frame.server_index) for frame in repeat_frames],
            [(52005, 3, 4)],
        )
        repeated = self._decode(52005, repeat_frames[-1])
        self.assertEqual(repeated["result"], 0)
        self.assertEqual(repeated.get("item_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)

        harness.plan._settings_store.close()
        reopened = self._harness(temporary)
        reopened_settings = reopened.plan._settings_store.snapshot()
        self.assertEqual(reopened_settings["revision"], 2)
        provider = {
            command: value
            for (command, _provider, _message), value in zip(
                reopened.plan._items, reopened.plan._provider_values(_NOW), strict=True
            )
        }
        flags = provider[52001]["inbetweening_info"]
        self.assertEqual([row["is_receive"] for row in flags], [1, 1, 1])
        self.assertEqual([row["is_view"] for row in flags], [1, 0, 0])
        own, balances, _sources, _rewards = reopened.plan._role_projection(
            _NOW, reopened_settings, reopened.plan._base_balances,
            reopened.plan._base_sources,
        )
        self.assertEqual(own["hero_info_list"][0]["trust"]["exp"], 0)
        self.assertEqual(balances, {1: 160})

        old_request = ClientFrame(
            52004, 2, repeat_frames[-1].server_index,
            self.codec.encode("p52_pb.cs_52004", {"id_list": list(_PICTURES)}), 8,
        )
        fresh_connection = OwnAccountConnection(
            reopened.plan, _FakeBaseConnection(), "game"
        )
        fresh_connection._state = "initialized"
        fresh_connection._last_request_index = 3
        fresh_connection._last_ack = repeat_frames[-1].server_index
        fresh_connection._highest_server_index = repeat_frames[-1].server_index
        fresh_connection._next_server_index = repeat_frames[-1].server_index + 1
        with self.assertRaises(InitializationError) as caught:
            fresh_connection._handle_extension_rpc(old_request)
        self.assertEqual(caught.exception.code, "invalid-owned-rpc-request-index")

    def test_invalid_batches_are_rejected_without_partial_commit(self):
        cases = (
            ([2109501, 2109502, 2109504], "role-picture-not-unlocked"),
            ([2109501, 2101101], "role-picture-not-unlocked"),
            ([2109501, 2109501], "role-picture-targets-invalid"),
        )
        for targets, expected_code in cases:
            with self.subTest(targets=targets):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                before_bytes = (Path(temporary.name) / "settings.json").read_bytes()
                before = harness.plan._settings_store.snapshot()
                with self.assertRaises(InitializationError) as caught:
                    harness.request(52004, 1, 0, {"id_list": targets})
                self.assertEqual(caught.exception.code, expected_code)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(
                    (Path(temporary.name) / "settings.json").read_bytes(), before_bytes
                )
                self.assertEqual(
                    (harness.connection._last_request_index,
                     harness.connection._last_ack,
                     harness.connection._highest_server_index,
                     harness.connection._next_server_index),
                    (0, 0, 0, 1),
                )

    def test_currency_overflow_rejects_without_persisting_or_advancing_cursors(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        harness.plan._base_balances[1] = _UINT32_MAX - 19
        path = Path(temporary.name) / "settings.json"
        before_bytes = path.read_bytes()
        before = harness.plan._settings_store.snapshot()

        with self.assertRaises(InitializationError) as caught:
            harness.request(52004, 1, 0, {"id_list": [_PICTURES[0]]})
        self.assertEqual(caught.exception.code, "role-picture-inventory-overflow")
        self.assertEqual(path.read_bytes(), before_bytes)
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(
            (harness.connection._last_request_index,
             harness.connection._last_ack,
             harness.connection._highest_server_index,
             harness.connection._next_server_index),
            (0, 0, 0, 1),
        )

    def test_failed_atomic_store_write_preserves_file_revision_and_cursors_then_retries(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        path = Path(temporary.name) / "settings.json"
        body = self.codec.encode("p52_pb.cs_52004", {"id_list": list(_PICTURES)})
        request = ClientFrame(52004, 1, 0, body, 8)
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
            [(17023, 0, 1), (52005, 1, 2)],
        )
        committed = harness.plan._settings_store.snapshot()
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(len(committed["role_transactions"]), 3)
        self.assertEqual(sum(row["kind"] == "picture_reward" for row in committed["role_transactions"]), 3)


if __name__ == "__main__":
    unittest.main()
