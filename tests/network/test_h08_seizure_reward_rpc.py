from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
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

from test_h07_role_collection_rpc import _FakeBaseConnection, _SCHEMA_PATH
from test_h07_task_reward_rpc import _TaskRewardPlan, _values as _task_values
from v5_server.business import h07_gear_rpc
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import (
    InitializationError,
    OwnAccountConnection,
    OwnAccountPlan,
)
from v5_server.business.h07_settings_store import SettingsStore, SettingsStoreError
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_UTC8 = timezone(timedelta(hours=8))
_RESET = int(datetime(2026, 10, 29, 5, tzinfo=_UTC8).timestamp())
_WEEK = 7 * 24 * 60 * 60
_NOW = _RESET - 60
_REWARD_IDS = (10001, 10002)


def _values(*, now: int = _NOW, score: int = 4000,
            claimed: tuple[int, ...] = (), reset: int = _RESET) -> dict:
    values = _task_values()
    values[10503] = {
        "timestamp": now - 1000,
        "next_weekly_refresh_time": now + _WEEK,
    }
    values[35011] = {
        "stage_id": 3070101,
        "challenge_rate": 1.0,
        "affix_info": {"affix_id_list": [9201, 9215], "refresh_timestamp": reset},
        "today_max_score": score,
        "sum_score": score,
        "refresh_timestamp": reset,
        "got_reward_id_list": list(claimed),
    }
    values[15009] = {"currency_list": [
        {"id": 2, "num": 10000}, {"id": 47, "num": 100},
    ]}
    values[17009] = {"material_list": [{"id": 40504, "num": 40}]}
    return values


class _SeizureRewardPlan(_TaskRewardPlan):
    def __init__(self, path: Path, codec: Codec, values: dict):
        task_path = path.with_name(path.stem + "-task-bootstrap" + path.suffix)
        super().__init__(task_path, codec, values)
        self._settings_store.close()
        task_path.unlink(missing_ok=True)
        allowed = deepcopy(self._settings_store._allowed_role_targets)
        allowed.update(h07_gear_rpc.allowed_targets(values))
        self._settings_store = SettingsStore(
            path,
            binding=self._settings_binding,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed,
            allowed_stories=set(),
            allowed_role_item_ids={1, 2, 47, 40504, 41201},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )
        self._now_value = _NOW
        self._base_balances = {2: 10000, 47: 100, 40504: 40}
        self._base_sources = {2: 15009, 47: 15009, 40504: 17009}
        self._role_projection = OwnAccountPlan._role_projection.__get__(self)


class _SeizureRewardRpcHarness:
    def __init__(self, path: Path, codec: Codec, values: dict):
        self.plan = _SeizureRewardPlan(path, codec, values)
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"

    def frame(self, reward_ids: list[int]) -> ClientFrame:
        body = self.plan._codec.encode("p35_pb.cs_35014", {"id_list": reward_ids})
        return ClientFrame(
            35014,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )

    def request(self, reward_ids: list[int]):
        return self.connection._handle_extension_rpc(self.frame(reward_ids))


class H08SeizureRewardRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, directory: tempfile.TemporaryDirectory, *,
                 score: int = 4000, claimed: tuple[int, ...] = (),
                 now: int = _NOW, reset: int = _RESET) -> _SeizureRewardRpcHarness:
        values = _values(score=score, claimed=claimed, reset=reset)
        harness = _SeizureRewardRpcHarness(
            Path(directory.name) / "seizure-settings.json", self.codec, values,
        )
        harness.plan._now_value = now
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _decode(self, message: str, frame: ClientFrame) -> dict:
        return self.codec.decode(message, frame.body)

    def _assert_success(self, frames, reward_ids: list[int], reward_list: list[dict],
                        balances: dict[int, int]) -> None:
        self.assertEqual([frame.command for frame in frames], [17023, 35011, 35015])
        self.assertEqual(
            [(frame.index, frame.server_index) for frame in frames],
            [(0, 1), (0, 2), (1, 3)],
        )
        self.assertEqual(
            self._decode("p17_pb.sc_17023", frames[0]),
            {"normal_items": [
                {"id": 2, "num": balances[2]},
                {"id": 40504, "num": balances[40504]},
            ]},
        )
        provider = self._decode("p35_pb.sc_35011", frames[1])
        self.assertEqual(provider["sum_score"], 4000)
        self.assertEqual(provider["got_reward_id_list"], reward_ids)
        self.assertEqual(provider["refresh_timestamp"], _RESET)
        self.assertEqual(self._decode("p35_pb.sc_35015", frames[2]), {
            "result": 0, "reward_list": reward_list,
        })

    def test_single_and_multi_id_claims_use_real_codec_and_send_absolute_pushes(self):
        cases = (
            ([10001], [{"id": 2, "num": 2000}, {"id": 40504, "num": 4}],
             {2: 12000, 40504: 44}),
            ([10001, 10002], [{"id": 2, "num": 4000}, {"id": 40504, "num": 8}],
             {2: 14000, 40504: 48}),
        )
        for reward_ids, reward_list, balances in cases:
            with self.subTest(reward_ids=reward_ids):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary)
                original_seed = deepcopy(harness.plan._seed)
                frames = harness.request(reward_ids)
                self._assert_success(frames, reward_ids, reward_list, balances)
                self.assertEqual(harness.plan._seed, original_seed)
                state = harness.plan._settings_store.snapshot()
                self.assertEqual(state["revision"], 1)
                self.assertEqual(state["role_transactions"], [{
                    "kind": "seizure_reward",
                    "target_id": 1,
                    "items": [],
                    "timestamp": _NOW,
                    "request": {"id_list": reward_ids},
                }])
                self.assertEqual(harness.connection._state, "initialized")

    def test_multi_id_claim_cold_replay_and_duplicate_do_not_award_twice(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        frames = harness.request([10001, 10002])
        self._assert_success(
            frames,
            [10001, 10002],
            [{"id": 2, "num": 4000}, {"id": 40504, "num": 8}],
            {2: 14000, 40504: 48},
        )
        path = harness.plan._settings_store._path
        committed_bytes = path.read_bytes()
        committed = harness.plan._settings_store.snapshot()
        harness.plan._settings_store.close()

        reopened = self._harness(temporary)
        settings = reopened.plan._settings_store.snapshot()
        overlays = {}
        _own, balances, sources, rewards = reopened.plan._role_projection(
            _NOW, settings, reopened.plan._base_balances, reopened.plan._base_sources,
            provider_overlays=overlays, provider_commands={35011},
        )
        self.assertEqual(settings, committed)
        self.assertEqual(path.read_bytes(), committed_bytes)
        self.assertEqual(overlays[35011]["got_reward_id_list"], [10001, 10002])
        self.assertEqual(balances, {2: 14000, 47: 100, 40504: 48})
        self.assertEqual(sources, reopened.plan._base_sources)
        self.assertEqual(rewards, [[{"id": 2, "num": 4000}, {"id": 40504, "num": 8}]])

        duplicate = reopened.request([10001, 10002])
        self.assertEqual([frame.command for frame in duplicate], [35015])
        duplicate_response = self._decode("p35_pb.sc_35015", duplicate[-1])
        self.assertEqual(duplicate_response["result"], 2)
        self.assertEqual(duplicate_response.get("reward_list", []), [])
        self.assertEqual(reopened.plan._settings_store.snapshot(), committed)
        self.assertEqual(path.read_bytes(), committed_bytes)
        self.assertEqual(reopened.connection._state, "initialized")

    def test_partly_invalid_or_unqualified_multi_id_request_is_rejected_atomically(self):
        cases = (
            ([10001, 99999], 24000),
            ([10001, 10003], 4000),
        )
        for reward_ids, score in cases:
            with self.subTest(reward_ids=reward_ids):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                harness = self._harness(temporary, score=score)
                path = harness.plan._settings_store._path
                before_state = harness.plan._settings_store.snapshot()
                before_bytes = path.read_bytes()
                frames = harness.request(reward_ids)
                self.assertEqual([frame.command for frame in frames], [35015])
                response = self._decode("p35_pb.sc_35015", frames[-1])
                self.assertEqual(response["result"], 2)
                self.assertEqual(response.get("reward_list", []), [])
                self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
                self.assertEqual(path.read_bytes(), before_bytes)
                self.assertEqual(harness.connection._state, "initialized")

    def test_response_encoding_and_revision_cas_failures_do_not_persist(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        encode_harness = self._harness(temporary)
        path = encode_harness.plan._settings_store._path
        before_state = encode_harness.plan._settings_store.snapshot()
        before_bytes = path.read_bytes()
        frame = encode_harness.frame([10001])
        original_encode = self.codec.encode

        def fail_response(message, values):
            if message == "p35_pb.sc_35015":
                raise CodecError("fixture-response-encode-failure")
            return original_encode(message, values)

        with patch.object(self.codec, "encode", side_effect=fail_response):
            with self.assertRaises(InitializationError):
                encode_harness.connection._handle_extension_rpc(frame)
        self.assertEqual(encode_harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual(path.read_bytes(), before_bytes)

        cas_temporary = tempfile.TemporaryDirectory()
        self.addCleanup(cas_temporary.cleanup)
        cas_harness = self._harness(cas_temporary)
        cas_path = cas_harness.plan._settings_store._path
        cas_before_state = cas_harness.plan._settings_store.snapshot()
        cas_before_bytes = cas_path.read_bytes()
        cas_frame = cas_harness.frame([10001])
        with patch.object(
            cas_harness.plan._settings_store,
            "commit_role_transactions",
            side_effect=SettingsStoreError("settings-store-role-revision-conflict"),
        ):
            frames = cas_harness.connection._handle_extension_rpc(cas_frame)
        self.assertEqual([frame.command for frame in frames], [35015])
        response = self._decode("p35_pb.sc_35015", frames[-1])
        self.assertEqual(response["result"], 2)
        self.assertEqual(response.get("reward_list", []), [])
        self.assertEqual(cas_harness.plan._settings_store.snapshot(), cas_before_state)
        self.assertEqual(cas_path.read_bytes(), cas_before_bytes)
        self.assertEqual(cas_harness.connection._state, "initialized")

    def test_week_boundary_projection_resets_seed_without_a_transaction(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values(now=_RESET, score=24000, claimed=(10001,), reset=_RESET)
        harness = _SeizureRewardRpcHarness(
            Path(temporary.name) / "boundary-settings.json", self.codec, values,
        )
        harness.plan._now_value = _RESET
        self.addCleanup(harness.plan._settings_store.close)
        original_seed = deepcopy(harness.plan._seed)
        path = harness.plan._settings_store._path
        before_bytes = path.read_bytes()
        overlays = {}
        _own, balances, _sources, rewards = harness.plan._role_projection(
            _RESET,
            harness.plan._settings_store.snapshot(),
            harness.plan._base_balances,
            harness.plan._base_sources,
            provider_overlays=overlays,
            provider_commands={35011},
        )
        self.assertEqual(overlays[35011]["refresh_timestamp"], _RESET + _WEEK)
        self.assertEqual(overlays[35011]["sum_score"], 0)
        self.assertEqual(overlays[35011]["today_max_score"], 0)
        self.assertEqual(overlays[35011]["got_reward_id_list"], [])
        self.assertEqual(balances, harness.plan._base_balances)
        self.assertEqual(rewards, [])
        self.assertEqual(harness.plan._seed, original_seed)
        self.assertEqual(harness.plan._settings_store.snapshot()["role_transactions"], [])
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)
        self.assertEqual(path.read_bytes(), before_bytes)


if __name__ == "__main__":
    unittest.main()
