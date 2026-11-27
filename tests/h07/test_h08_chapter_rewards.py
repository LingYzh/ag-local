from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(NETWORK_TESTS) not in sys.path:
    sys.path.insert(0, str(NETWORK_TESTS))

from v5_server.business import h08_chapter_rewards as chapter
from v5_server.business import h07_gear_rpc, h07_role_transactions, h07_settings_store
from v5_server.business import h08_story_replay
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.business import h07_task_rewards
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame
from test_h07_role_collection_rpc import _FakeBaseConnection, _RoleCollectionPlan, _NOW, _values as _role_values


_UINT32_MAX = 0xFFFF_FFFF
_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


def _values(*, stars: list[list[int]] | None = None,
            claims: list[dict] | None = None) -> dict:
    if stars is None:
        stars = [[1, 1, 1] for _ in range(7)]
    if claims is None:
        claims = [{"id": 10100, "reward_list": [
            {"reward_order": 1, "is_received": 1},
            {"reward_order": 2, "is_received": 0},
            {"reward_order": 3, "is_received": 0},
        ], "provider_extension": "preserve"}]
    return {
        24009: {"user_chapter_list": [
            {"id": 1030001 + index, "clear_times": 1, "star_list": list(row)}
            for index, row in enumerate(stars)
        ]},
        24017: {"gain_list": deepcopy(claims), "provider_extension": {"preserve": True}},
        15009: {"currency_list": [{"id": 1, "num": 500}]},
        17009: {"material_list": [
            {"id": 40301, "num": 100}, {"id": 40802, "num": 10},
        ]},
    }


def _inventory(values: dict) -> tuple[dict[int, int], dict[int, int]]:
    balances = {
        row["id"]: row["num"]
        for command, field in ((15009, "currency_list"), (17009, "material_list"))
        for row in values[command][field]
    }
    sources = {
        row["id"]: command
        for command, field in ((15009, "currency_list"), (17009, "material_list"))
        for row in values[command][field]
    }
    return balances, sources


def _transaction(treasure_id: int = 1, timestamp: int = 1) -> dict:
    transaction = chapter.make_transaction(
        24014, {"id": 10300, "treasure_id": treasure_id}, timestamp,
    )
    if transaction is None:
        raise AssertionError("valid chapter-star reward claim was rejected")
    return transaction


class _ChapterRewardRpcPlan(_RoleCollectionPlan):
    def __init__(self, path: Path, codec: Codec, values: dict):
        bootstrap_path = path.with_name(path.stem + "-bootstrap.json")
        super().__init__(bootstrap_path, codec, {
            14009: values[14009], 52001: values[52001],
        })
        self._settings_store.close()
        bootstrap_path.unlink(missing_ok=True)
        self._values = deepcopy(values)
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in values.items()
        ]}
        self._items = [
            (command, f"p{command // 1000}_pb", f"sc_{command}")
            for command in sorted(values)
        ]
        self._base_balances = {
            row["id"]: row["num"]
            for command, field in ((15009, "currency_list"), (17009, "material_list"))
            for row in values[command][field]
        }
        self._base_sources = {
            row["id"]: command
            for command, field in ((15009, "currency_list"), (17009, "material_list"))
            for row in values[command][field]
        }
        allowed_targets = h07_role_transactions.allowed_role_targets(values[14009])
        allowed_targets.update(h07_gear_rpc.allowed_targets(values))
        binding = {
            "session_config_sha256": "1" * 64,
            "seed_sha256": "2" * 64,
            "content_config_sha256": "3" * 64,
        }
        self._settings_store = h07_settings_store.SettingsStore(
            path,
            binding=binding,
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=allowed_targets,
            allowed_role_item_ids={1, 2, 4, 40301, 40802},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _role_projection(self, now, settings, balances, sources, *, values=None,
                         provider_overlays=None, provider_commands=None):
        projection_values = deepcopy(self._values) if values is None else values
        projection_values = h07_gear_rpc.with_chapter_progress(
            projection_values, self._seed["records"],
        )
        return h07_role_transactions.project_role_transactions(
            projection_values, settings, now, balances, sources,
            provider_overlays=provider_overlays,
            provider_commands=provider_commands,
        )

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(f"unexpected setting kind: {kind}")
        transaction, revision = values
        try:
            self._settings_store.commit_role_transaction(
                transaction, expected_revision=revision,
            )
        except h07_settings_store.SettingsStoreError as error:
            raise InitializationError(error.code) from None


class _ChapterRewardRpcHarness:
    def __init__(self, path: Path, codec: Codec, values: dict):
        self.plan = _ChapterRewardRpcPlan(path, codec, values)
        self.plan._role_transactions_enabled = True
        self.connection = OwnAccountConnection(self.plan, _FakeBaseConnection(), "game")
        self.connection._state = "initialized"

    def request(self, index: int, server_index: int, values: dict):
        body = self.plan._codec.encode("p24_pb.cs_24014", values)
        frame = ClientFrame(24014, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class ChapterStarRewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _decode_rpc(self, command: int, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def test_rpc_claim_uses_projected_mainline_stars_and_duplicate_does_not_commit(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        role_values = _role_values()
        values = _values(stars=[[1, 1, 1]] + [[0, 0, 0] for _ in range(6)], claims=[])
        values[14009] = role_values[14009]
        values[52001] = role_values[52001]
        values[24009] = {"user_chapter_list": [
            {"id": 1030001, "clear_times": 1, "star_list": [1, 1, 1]},
            {"id": 1030002, "clear_times": 1, "star_list": [0, 0, 0]},
            {"id": 1030003, "clear_times": 0, "star_list": [0, 0, 0]},
        ]}
        values[15009] = {
            "currency_list": [{"id": 1, "num": 500}, {"id": 4, "num": 40}],
            "last_fatigue_recover_time": _NOW - 100,
        }
        values[17009] = {"material_list": [
            {"id": 40301, "num": 100}, {"id": 40802, "num": 10},
        ]}
        values[23009] = {"total_exp": 10000}
        plan_path = Path(temporary.name) / "settings.json"
        harness = _ChapterRewardRpcHarness(plan_path, self.codec, values)
        self.addCleanup(harness.plan._settings_store.close)

        first_clear = h08_story_replay.make_mainline_transaction(
            values, 1030003, 81, 1, 180_000, 0, _NOW - 10,
        )
        self.assertIsNotNone(first_clear)
        harness.plan._settings_store.commit_role_transaction(
            first_clear, expected_revision=0,
        )
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)

        _request, frames = harness.request(1, 0, {"id": 10300, "treasure_id": 1})
        self.assertIn(24015, [frame.command for frame in frames])
        self.assertEqual(self._decode_rpc(24015, frames[-1]), {
            "result": 0,
            "reward_list": [
                {"id": 1, "num": 20},
                {"id": 40301, "num": 15},
                {"id": 40802, "num": 1},
            ],
        })
        self.assertIn(17023, [frame.command for frame in frames])
        saved = harness.plan._settings_store.snapshot()
        self.assertEqual(saved["revision"], 2)
        self.assertEqual([row["kind"] for row in saved["role_transactions"]], [
            "chapter_mainline_clear", "chapter_star_reward",
        ])

        _duplicate_request, duplicate_frames = harness.request(
            2, frames[-1].server_index, {"id": 10300, "treasure_id": 1},
        )
        duplicate = self._decode_rpc(24015, duplicate_frames[-1])
        self.assertEqual(duplicate["result"], 2)
        self.assertEqual(duplicate.get("reward_list", []), [])
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 2)
        self.assertEqual(len(harness.plan._settings_store.snapshot()["role_transactions"]), 2)

    def test_nine_ten_chest_thresholds_and_rpc_rewards_use_configured_items(self):
        self.assertEqual(chapter._CHAPTER_RULES[10109][1], (9, 18, 32))
        self.assertEqual(chapter._CHAPTER_RULES[10110][1], (13, 26, 51))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        role_values = _role_values()
        values = _values(claims=[])
        values[14009] = role_values[14009]
        values[52001] = role_values[52001]
        values[24009] = {"user_chapter_list": [
            {"id": stage_id, "clear_times": 1, "star_list": [1, 1, 1]}
            for stage_id in (list(range(1010901, 1010913))
                             + list(range(1011001, 1011020)))
        ]}
        values[15009] = {
            "currency_list": [{"id": 1, "num": 500}, {"id": 4, "num": 40}],
            "last_fatigue_recover_time": _NOW - 100,
        }
        values[17009] = {"material_list": [
            {"id": 40301, "num": 100}, {"id": 40802, "num": 10},
        ]}
        values[23009] = {"total_exp": 10_000}
        harness = _ChapterRewardRpcHarness(
            Path(temporary.name) / "chapter-nine-ten.json", self.codec, values,
        )
        self.addCleanup(harness.plan._settings_store.close)

        _request, frames = harness.request(1, 0, {"id": 10109, "treasure_id": 3})
        first = self._decode_rpc(24015, frames[-1])
        self.assertEqual(first, {"result": 0, "reward_list": [
            {"id": 1, "num": 40}, {"id": 40301, "num": 30}, {"id": 40802, "num": 3},
        ]})
        _request, frames = harness.request(
            2, frames[-1].server_index, {"id": 10110, "treasure_id": 3},
        )
        second = self._decode_rpc(24015, frames[-1])
        self.assertEqual(second, {"result": 0, "reward_list": [
            {"id": 1, "num": 40}, {"id": 40301, "num": 30}, {"id": 40802, "num": 3},
        ]})
        before_duplicate = harness.plan._settings_store.snapshot()
        _request, frames = harness.request(
            3, frames[-1].server_index, {"id": 10110, "treasure_id": 3},
        )
        self.assertEqual(self._decode_rpc(24015, frames[-1])["result"], 2)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_duplicate)

    def test_fixed_contract_and_protocol_shapes(self):
        self.assertEqual(chapter.PROVIDER_COMMAND, 24017)
        self.assertFalse(chapter.RESULT_ONLY_RESPONSE)
        self.assertEqual(chapter.DEPENDENCY_PROVIDER_COMMANDS, (24009,))
        self.assertEqual(chapter.RPC_SPECS[24014], (
            "chapter_star_reward", "p24_pb.cs_24014", "p24_pb.sc_24015",
            {"id", "treasure_id"}, set(),
        ))
        self.assertTrue(chapter.NO_TASK_EFFECT)
        self.assertFalse(chapter.NOTIFY_PROVIDER)
        self.assertEqual(chapter._STAR_THRESHOLDS, (6, 15, 21))
        self.assertEqual(h07_task_rewards.ITEM_SOURCES[1], 15009)
        self.assertEqual(h07_task_rewards.ITEM_SOURCES[40301], 17009)
        self.assertEqual(h07_task_rewards.ITEM_SOURCES[40802], 17009)
        self.assertEqual(len(chapter.RULES_SHA256), 64)

        request = {"id": 10300, "treasure_id": 2}
        encoded_request = self.codec.encode("p24_pb.cs_24014", request)
        self.assertEqual(self.codec.decode("p24_pb.cs_24014", encoded_request), request)
        response = {"result": 0, "reward_list": [
            {"id": 1, "num": 30}, {"id": 40301, "num": 25}, {"id": 40802, "num": 2},
        ]}
        self.assertTrue(chapter.validate_response(24014, request, response))
        encoded_response = self.codec.encode("p24_pb.sc_24015", response)
        self.assertEqual(self.codec.decode("p24_pb.sc_24015", encoded_response), response)
        self.assertFalse(chapter.validate_response(24014, request, {
            "result": 0, "reward_list": [{"id": 1, "num": 31}],
        }))

    def test_claim_is_exact_once_and_preserves_other_chapter_state(self):
        values = _values()
        original_values = deepcopy(values)
        balances, sources = _inventory(values)
        original_balances, original_sources = deepcopy(balances), deepcopy(sources)
        transaction = _transaction(1)

        projector = chapter.Projector(values)
        rewards = projector.apply(transaction, {}, values, balances, sources)
        expected = [{"id": 1, "num": 20}, {"id": 40301, "num": 15}, {"id": 40802, "num": 1}]
        self.assertEqual(rewards, expected)
        self.assertEqual(projector._response, {"result": 0, "reward_list": expected})
        provider = projector.render_into({})[24017]
        self.assertEqual(provider["provider_extension"], {"preserve": True})
        self.assertEqual(provider["gain_list"][0], original_values[24017]["gain_list"][0])
        self.assertEqual(provider["gain_list"][1], {
            "id": 10300,
            "reward_list": [
                {"reward_order": 1, "is_received": 1},
                {"reward_order": 2, "is_received": 0},
                {"reward_order": 3, "is_received": 0},
            ],
        })
        self.assertEqual(balances, {
            1: original_balances[1] + 20,
            40301: original_balances[40301] + 15,
            40802: original_balances[40802] + 1,
        })
        self.assertEqual(sources, original_sources)
        self.assertEqual(values, original_values)

        with self.assertRaisesRegex(ValueError, "already-claimed"):
            projector.apply(transaction, {}, values, balances, sources)
        self.assertEqual(projector._response, {"result": 0, "reward_list": expected})
        self.assertEqual(balances[1], original_balances[1] + 20)

    def test_thresholds_and_missing_stage_rows(self):
        five_stars = _values(stars=[[1, 1, 1], [1, 1, 0]] + [[0, 0, 0] for _ in range(5)])
        balances, sources = _inventory(five_stars)
        with self.assertRaisesRegex(ValueError, "stars-insufficient"):
            chapter.Projector(five_stars).apply(
                _transaction(1), {}, five_stars, balances, sources,
            )
        self.assertEqual(balances, _inventory(five_stars)[0])

        missing_stage = _values(stars=[[1, 1, 1]] + [[0, 0, 0] for _ in range(5)])
        missing_stage[24009]["user_chapter_list"] = [
            row for row in missing_stage[24009]["user_chapter_list"]
            if row["id"] != 1030007
        ]
        balances, sources = _inventory(missing_stage)
        with self.assertRaisesRegex(ValueError, "stars-insufficient"):
            chapter.Projector(missing_stage).apply(
                _transaction(3), {}, missing_stage, balances, sources,
            )

    def test_invalid_requests_claim_provider_and_progress_are_rejected(self):
        for request in (
            {"id": 10200, "treasure_id": 1},  # no configured stages or rewards
            {"id": 10300, "treasure_id": 0},
            {"id": 10300, "treasure_id": 4},
            {"id": True, "treasure_id": 1},
            {"id": 10300, "treasure_id": True},
            {"id": 10300, "treasure_id": 1, "extra": 1},
        ):
            with self.subTest(request=request):
                self.assertIsNone(chapter.make_transaction(24014, request, 1))
        self.assertIsNone(chapter.make_transaction(24014, {"id": 10300, "treasure_id": 1}, 0))

        cases = (
            (_values(stars=[[1, 1]] + [[0, 0, 0] for _ in range(6)]), "progress-star-list-invalid"),
            (_values(stars=[[1, 0, 2]] + [[0, 0, 0] for _ in range(6)]), "progress-star-list-invalid"),
        )
        duplicate_stage = _values()
        duplicate_stage[24009]["user_chapter_list"].append(
            deepcopy(duplicate_stage[24009]["user_chapter_list"][0])
        )
        duplicate_claim_provider = _values()
        duplicate_claim_provider[24017]["gain_list"].append(
            deepcopy(duplicate_claim_provider[24017]["gain_list"][0])
        )
        bad_stage_id = _values()
        bad_stage_id[24009]["user_chapter_list"][0]["id"] = "1030001"
        bad_clear_times = _values()
        bad_clear_times[24009]["user_chapter_list"][0]["clear_times"] = True
        bad_claim_id = _values(claims=[{"id": True, "reward_list": []}])
        bad_claim_list = _values()
        bad_claim_list[24017]["gain_list"] = "invalid"
        invalid_cases = cases + (
            (duplicate_stage, "progress-duplicate-stage"),
            (duplicate_claim_provider, "claim-provider-duplicate-chapter"),
            (bad_stage_id, "progress-row-invalid"),
            (bad_clear_times, "progress-clear-times-invalid"),
            (bad_claim_id, "claim-provider-row-invalid"),
            (bad_claim_list, "claim-provider-list-invalid"),
        )
        for values, error in invalid_cases:
            with self.subTest(error=error):
                balances, sources = _inventory(values)
                before = (deepcopy(values), deepcopy(balances), deepcopy(sources))
                with self.assertRaisesRegex(ValueError, error):
                    chapter.Projector(values).apply(
                        _transaction(1), {}, values, balances, sources,
                    )
                self.assertEqual(values, before[0])
                self.assertEqual(balances, before[1])
                self.assertEqual(sources, before[2])

    def test_short_claim_state_and_duplicate_reward_order_fail_closed(self):
        short_claims = _values(claims=[{"id": 10300, "reward_list": [
            {"reward_order": 1, "is_received": 0},
        ]}])
        duplicate_order = _values(claims=[{"id": 10300, "reward_list": [
            {"reward_order": 1, "is_received": 0},
            {"reward_order": 1, "is_received": 0},
            {"reward_order": 2, "is_received": 0},
            {"reward_order": 3, "is_received": 0},
        ]}])
        for values, error in ((short_claims, "claim-provider-short-reward-state"),
                              (duplicate_order, "claim-provider-duplicate-order")):
            balances, sources = _inventory(values)
            before = (deepcopy(values), deepcopy(balances), deepcopy(sources))
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                chapter.Projector(values).apply(_transaction(1), {}, values, balances, sources)
            self.assertEqual(values, before[0])
            self.assertEqual(balances, before[1])
            self.assertEqual(sources, before[2])

    def test_inventory_overflow_and_route_conflict_are_atomic(self):
        overflow_values = _values()
        overflow_balances, overflow_sources = _inventory(overflow_values)
        overflow_balances[40301] = _UINT32_MAX - 14
        before = (deepcopy(overflow_values), deepcopy(overflow_balances), deepcopy(overflow_sources))
        projector = chapter.Projector(overflow_values)
        with self.assertRaisesRegex(ValueError, "inventory-overflow"):
            projector.apply(_transaction(1), {}, overflow_values, overflow_balances, overflow_sources)
        self.assertEqual(overflow_values, before[0])
        self.assertEqual(overflow_balances, before[1])
        self.assertEqual(overflow_sources, before[2])
        self.assertEqual(projector.render_into({}), {24017: overflow_values[24017]})

        conflict_values = _values()
        conflict_balances, conflict_sources = _inventory(conflict_values)
        conflict_sources[40802] = 15009
        before = (deepcopy(conflict_values), deepcopy(conflict_balances), deepcopy(conflict_sources))
        with self.assertRaisesRegex(ValueError, "inventory-source-conflict"):
            chapter.Projector(conflict_values).apply(
                _transaction(1), {}, conflict_values, conflict_balances, conflict_sources,
            )
        self.assertEqual(conflict_values, before[0])
        self.assertEqual(conflict_balances, before[1])
        self.assertEqual(conflict_sources, before[2])

    def test_failure_response_and_allowed_targets_are_bounded(self):
        values = _values()
        chapters = {*range(10100, 10126), *range(10201, 10212), *range(10300, 10306),
                    11112, 11113, 11115, 11116, 11117, 11118, 11120, 11121, 11123,
                    12112, 12113, 12115, 12121}
        self.assertEqual(chapter.allowed_targets(values), {"chapter_star_reward": chapters})
        self.assertEqual(chapter.allowed_targets({24017: values[24017]}), {"chapter_star_reward": set()})
        self.assertEqual(chapter.failure_response(24014, {}, 0), {"result": 2, "reward_list": []})
        self.assertEqual(chapter.failure_response(24014, {}, 9), {"result": 9, "reward_list": []})

    def test_hard_chest_uses_only_its_stage_stars_and_pays_its_configured_items_once(self):
        values = _values()
        progress = values[24009]["user_chapter_list"]
        progress.extend({"id": stage, "clear_times": 1, "star_list": [1, 1, 1]}
                        for stage in range(1020101, 1020107))
        progress[-1]["star_list"][-1] = 0
        wallet, sources = _inventory(values)
        projector = chapter.Projector(values)
        request = {"id": 10201, "treasure_id": 3}
        transaction = chapter.make_transaction(24014, request, 1)
        with self.assertRaisesRegex(ValueError, "stars-insufficient"):
            projector.apply(transaction, {}, values, wallet, sources)
        progress[-1]["star_list"][-1] = 1
        expected = [{"id": 1, "num": 50}, {"id": 40301, "num": 100}, {"id": 40803, "num": 1}]
        self.assertEqual(projector.apply(transaction, {}, values, wallet, sources), expected)
        self.assertTrue(chapter.validate_response(24014, request, {"result": 0, "reward_list": expected}))
        self.assertEqual((wallet[40803], sources[40803]), (1, 17009))
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            projector.apply(transaction, {}, values, wallet, sources)
        self.assertEqual(wallet[40803], 1)


if __name__ == "__main__":
    unittest.main()
