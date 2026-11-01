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

import test_h08_seizure_battle as seizure
import test_h08_weekly_modes as weekly_modes_tests
from v5_server.business import h08_weekly_mode_rules as rules
from v5_server.business import h08_weekly_modes as modes
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_UINT32_MAX = 0xFFFF_FFFF


class WeeklyRewardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, directory: tempfile.TemporaryDirectory | None = None, *,
                 path: Path | None = None, difficulty: int = 1,
                 clear_list: list[int] | None = None,
                 receive_reward: list[int] | None = None,
                 available_tiers: list[int] | None = None):
        if directory is None:
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
        if path is None:
            path = Path(directory.name) / "weekly-rewards.json"
        providers = {
            44019: {
                "difficulty": 1001,
                "open_difficulty_list": [1001, 1002, 1003],
                "is_new_difficulty": 0,
            },
            44021: {"stage_list": [
                {"difficulty_id": tier, "stage_id": list(rule["stage_groups"][0])}
                for tier, rule in rules.BLACK_ZONE_RULES.items()
            ]},
            44023: {
                "now_difficulty": difficulty,
                "difficulty_id_can_choose": (
                    [1, 2, 29, 30] if available_tiers is None else list(available_tiers)
                ),
                "receive_reward": [] if receive_reward is None else list(receive_reward),
                "clear_list": [] if clear_list is None else list(clear_list),
                "is_new_difficulty": False,
                "challenge_info": [],
            },
            45201: {
                "mode": 0, "next_refresh_time": 0,
                "difficulty_list": list(rules.DIFFICULTY_LIST),
            },
        }

        original_reward_values = seizure._reward_values

        def reward_values_with_weekly_providers(*args, **kwargs):
            values = original_reward_values(*args, **kwargs)
            values.update(deepcopy(providers))
            return values

        with patch.object(seizure, "_reward_values",
                          side_effect=reward_values_with_weekly_providers):
            harness = seizure._BattleHarness(
                path, self.codec, stage_id=rules.FINAL_MYTHIC_STAGE_ID,
            )
        self.addCleanup(harness.plan._settings_store.close)
        return harness

    def _frame(self, harness, command: int, message_or_values, values: dict | None = None) -> ClientFrame:
        message = (message_or_values if type(message_or_values) is str
                   else f"p{command // 1000}_pb.cs_{command}")
        request_values = message_or_values if values is None else values
        return ClientFrame(
            command,
            harness.connection._last_request_index + 1,
            harness.connection._highest_server_index,
            self.codec.encode(message, request_values),
            8,
        )

    def _rpc(self, harness, command: int, values: dict):
        return modes.handle_weekly_mode_rpc(
            harness.connection, self._frame(harness, command, values),
        )

    def _decode(self, frames, command: int) -> dict:
        frame = next(row for row in frames if row.command == command)
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def _state(self, harness):
        return modes._state(
            harness.plan, harness.plan._settings_store.snapshot(), harness.plan._now(),
        )

    def _enter(self, harness, mode: str, boss_id: int = 80012):
        return weekly_modes_tests.WeeklyModeTests._enter(self, harness, mode, boss_id)

    def _udp(self, harness, *, outcome: int, elapsed_ms: int, stat_count: int):
        return weekly_modes_tests.WeeklyModeTests._udp(
            self, harness, outcome=outcome, elapsed_ms=elapsed_ms, stat_count=stat_count,
        )

    def _settle(self, harness, session):
        return weekly_modes_tests.WeeklyModeTests._settle(self, harness, session)

    def _prepare_dream_scores(self, harness, boss_ids=None):
        selected_mode = self._rpc(harness, 45202, {"select": 102})
        self.assertEqual([frame.command for frame in selected_mode], [45201, 45101, 45203])
        chosen_bosses = tuple(rules.BOSS_IDS if boss_ids is None else boss_ids)
        for boss_id in chosen_bosses:
            affixes = list(rules.BOSS_RULES[boss_id]["affix_pool"][:2])
            selected = self._rpc(harness, 45104, {
                "id": boss_id,
                "affix_index_list": affixes,
                "time_index_list": [],
                "diffculty_index": len(rules.DIFFICULTY_POINTS),
            })
            self.assertEqual(self._decode(selected, 45105), {"result": 0})
            entry = self._enter(harness, "dream_reconstruction", boss_id)
            self.assertEqual([frame.command for frame in entry], [54031, 54003, 54007])
            session, _acks = self._udp(
                harness, outcome=1, elapsed_ms=43_065, stat_count=20,
            )
            settlement = self._settle(harness, session)
            self.assertEqual([frame.command for frame in settlement], [45101, 54033])
            self.assertEqual(self._decode(settlement, 54033)["result"], 0)
        values, overlays, balances, sources = self._state(harness)
        provider = rules.validate_mode_provider(overlays[45101])
        self.assertEqual(sum(row["max_point"] for row in provider["boss_list"]),
                         sum(rules.score_for_selection(
                             boss_id, len(rules.DIFFICULTY_POINTS),
                             list(rules.BOSS_RULES[boss_id]["affix_pool"][:2]), [],
                         ) for boss_id in chosen_bosses))
        return values, overlays, balances, sources

    def _assert_inventory_and_response(self, frames, *, response_command: int,
                                       expected_items: list[dict], before_balances: dict,
                                       after_balances: dict, after_sources: dict):
        self.assertEqual([frame.command for frame in frames], [17023, response_command])
        inventory = self._decode(frames, 17023)
        notification_items = inventory["normal_items"]
        expected_inventory_ids = sorted({row["id"] for row in expected_items})
        self.assertEqual([row["id"] for row in notification_items], expected_inventory_ids)
        expected_by_id = {row["id"]: row["num"] for row in expected_items}
        for row in notification_items:
            item_id = row["id"]
            self.assertEqual(row["num"], after_balances[item_id])
            self.assertEqual(
                after_balances[item_id], before_balances.get(item_id, 0) + expected_by_id[item_id],
            )
            self.assertEqual(after_sources[item_id], rules.REWARD_ITEM_SOURCES[item_id])

    def test_black_zone_single_bulk_rewards_are_config_exact_and_paid_once(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "weekly-black-claims.json"
        harness = self._harness(
            directory, path=path, clear_list=[1, 2, 30], available_tiers=list(range(1, 31)),
        )

        before_values, _before_overlays, before_balances, _before_sources = self._state(harness)
        single_expected = rules.claim_rewards(True, [1])
        single = self._rpc(harness, 44028, {"difficulty_id": 1})
        after_values, after_overlays, after_balances, after_sources = self._state(harness)
        self._assert_inventory_and_response(
            single, response_command=44029, expected_items=single_expected,
            before_balances=before_balances, after_balances=after_balances,
            after_sources=after_sources,
        )
        self.assertEqual(self._decode(single, 44029), {
            "result": 0, "item_list": single_expected,
        })
        self.assertEqual(after_overlays[44023]["receive_reward"], [1])
        self.assertEqual(harness.plan._settings_store.snapshot()["role_transactions"][-1], {
            "kind": "weekly_black_zone_claim", "target_id": 1,
            "items": [], "timestamp": harness.plan._now(),
            "request": {"claim_ids": [1]},
        })
        self.assertEqual(before_values[44023]["receive_reward"], [])

        committed = harness.plan._settings_store.snapshot()
        committed_bytes = harness.plan._settings_store._path.read_bytes()
        repeated = self._rpc(harness, 44028, {"difficulty_id": 1})
        self.assertEqual([frame.command for frame in repeated], [44029])
        self.assertEqual(self._decode(repeated, 44029), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), committed)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), committed_bytes)

        bulk_expected = rules.claim_rewards(True, [2, 30])
        bulk = self._rpc(harness, 44030, {})
        _values, bulk_overlays, bulk_balances, bulk_sources = self._state(harness)
        self._assert_inventory_and_response(
            bulk, response_command=44031, expected_items=bulk_expected,
            before_balances=after_balances, after_balances=bulk_balances,
            after_sources=bulk_sources,
        )
        self.assertEqual(self._decode(bulk, 44031), {
            "result": 0, "item_list": bulk_expected,
        })
        self.assertEqual(bulk_overlays[44023]["receive_reward"], [1, 2, 30])
        ledger = harness.plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual([row["kind"] for row in ledger], [
            "weekly_black_zone_claim", "weekly_black_zone_claim",
        ])
        self.assertEqual(ledger[-1]["request"], {"claim_ids": [2, 30]})

        harness.plan._settings_store.close()
        reopened = self._harness(directory, path=path, clear_list=[1, 2, 30],
                                 available_tiers=list(range(1, 31)))
        cold_overlays = self._state(reopened)[1]
        self.assertEqual(cold_overlays[44023]["receive_reward"], [1, 2, 30])
        before_cold_claim = reopened.plan._settings_store.snapshot()
        repeat_bulk = self._rpc(reopened, 44030, {})
        self.assertEqual([frame.command for frame in repeat_bulk], [44031])
        repeated_bulk_result = self._decode(repeat_bulk, 44031)
        self.assertEqual(repeated_bulk_result["result"], 0)
        self.assertEqual(repeated_bulk_result.get("item_list", []), [])
        self.assertEqual(reopened.plan._settings_store.snapshot(), before_cold_claim)

    def test_unqualified_single_and_empty_bulk_claims_are_no_write(self):
        harness = self._harness(clear_list=[])
        before = harness.plan._settings_store.snapshot()
        path_bytes = harness.plan._settings_store._path.read_bytes()
        not_cleared = self._rpc(harness, 44028, {"difficulty_id": 1})
        self.assertEqual(self._decode(not_cleared, 44029), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), path_bytes)

        empty = self._rpc(harness, 44030, {})
        self.assertEqual([frame.command for frame in empty], [44031])
        self.assertEqual(self._decode(empty, 44031).get("item_list", []), [])
        self.assertEqual(self._decode(empty, 44031)["result"], 0)
        self.assertEqual(harness.plan._settings_store.snapshot(), before)
        self.assertEqual(harness.plan._settings_store._path.read_bytes(), path_bytes)

        self._rpc(harness, 45202, {"select": 102})
        before_dream = harness.plan._settings_store.snapshot()
        unqualified_dream = self._rpc(harness, 45102, {"point": 10000})
        self.assertEqual(self._decode(unqualified_dream, 45103), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), before_dream)
        empty_dream = self._rpc(harness, 45112, {})
        self.assertEqual([frame.command for frame in empty_dream], [45113])
        self.assertEqual(self._decode(empty_dream, 45113).get("item_list", []), [])
        self.assertEqual(self._decode(empty_dream, 45113)["result"], 0)
        self.assertEqual(harness.plan._settings_store.snapshot(), before_dream)

    def test_typed_claim_requests_only_persist_sorted_eligible_ids(self):
        harness = self._harness(clear_list=[2, 1], receive_reward=[2])
        values = self._state(harness)[0]
        black = rules.make_claim_transaction(
            44028, {"difficulty_id": 1, "amount": _UINT32_MAX}, values,
            harness.plan._now(),
        )
        self.assertEqual(black["kind"], "weekly_black_zone_claim")
        self.assertEqual(black["target_id"], 1)
        self.assertEqual(black["request"], {"claim_ids": [1]})
        rules.validate_intent(black)

        bulk = rules.make_claim_transaction(44030, {}, values, harness.plan._now())
        self.assertEqual(bulk["request"], {"claim_ids": [1]})
        forged = deepcopy(black)
        forged["request"]["amount"] = _UINT32_MAX
        with self.assertRaisesRegex(rules.WeeklyModeError, "claim-intent-invalid"):
            rules.validate_intent(forged)
        forged = deepcopy(black)
        forged["items"] = [{"id": 1, "num": _UINT32_MAX}]
        with self.assertRaisesRegex(rules.WeeklyModeError, "intent-invalid"):
            rules.validate_intent(forged)

        dream_values = deepcopy(values)
        dream = rules.initial_provider()
        for row in dream["boss_list"]:
            row["max_point"] = 46000
        dream_values[45101] = dream
        dream_claim = rules.make_claim_transaction(
            45112, {}, dream_values, harness.plan._now(),
        )
        self.assertEqual(dream_claim["kind"], "weekly_dream_claim")
        self.assertEqual(dream_claim["target_id"], 102)
        self.assertEqual(dream_claim["request"], {
            "claim_ids": sorted(rules.DREAM_REWARDS),
        })

    def test_static_reward_sources_cover_every_configured_claim_item(self):
        black_items = {
            row["id"] for tier in rules.BLACK_ZONE_RULES.values()
            for row in tier["rewards"]
        }
        dream_items = {
            row["id"] for reward in rules.DREAM_REWARDS.values()
            for row in reward
        }
        self.assertEqual(set(rules.REWARD_ITEM_SOURCES), black_items | dream_items)
        self.assertTrue(set(rules.REWARD_ITEM_SOURCES.values()) <= {15009, 17009})

    def test_dream_single_and_bulk_claims_sum_best_scores_and_keep_paid_points(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "weekly-dream-claims.json"
        harness = self._harness(directory, path=path)
        _values, before_overlays, initial_balances, _sources = self._prepare_dream_scores(harness)
        score = sum(row["max_point"] for row in before_overlays[45101]["boss_list"])
        self.assertGreaterEqual(score, 46000)

        first_expected = rules.claim_rewards(False, [10000])
        first = self._rpc(harness, 45102, {"point": 10000})
        _values, paid_overlays, first_balances, first_sources = self._state(harness)
        self._assert_inventory_and_response(
            first, response_command=45103, expected_items=first_expected,
            before_balances=initial_balances, after_balances=first_balances,
            after_sources=first_sources,
        )
        self.assertEqual(self._decode(first, 45103), {
            "result": 0, "item_list": first_expected,
        })
        self.assertEqual(paid_overlays[45101]["receive_point_list"], [10000])
        self.assertEqual(harness.plan._settings_store.snapshot()["role_transactions"][-1], {
            "kind": "weekly_dream_claim", "target_id": 102,
            "items": [], "timestamp": harness.plan._now(),
            "request": {"claim_ids": [10000]},
        })

        before_repeat = harness.plan._settings_store.snapshot()
        repeated = self._rpc(harness, 45102, {"point": 10000})
        self.assertEqual(self._decode(repeated, 45103), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), before_repeat)

        remaining_points = [point for point in sorted(rules.DREAM_REWARDS) if point != 10000]
        bulk_expected = rules.claim_rewards(False, remaining_points)
        bulk = self._rpc(harness, 45112, {})
        _values, bulk_overlays, bulk_balances, bulk_sources = self._state(harness)
        self._assert_inventory_and_response(
            bulk, response_command=45113, expected_items=bulk_expected,
            before_balances=first_balances, after_balances=bulk_balances,
            after_sources=bulk_sources,
        )
        self.assertEqual(self._decode(bulk, 45113), {
            "result": 0, "item_list": bulk_expected,
        })
        self.assertEqual(bulk_overlays[45101]["receive_point_list"],
                         sorted(rules.DREAM_REWARDS))
        ledger = harness.plan._settings_store.snapshot()["role_transactions"]
        self.assertEqual(ledger[-1]["request"], {"claim_ids": remaining_points})

        # A boss reset changes that boss's score, but it must leave the paid
        # threshold set in the projector state.
        reset_boss = self._rpc(harness, 45106, {"boss_id": 80009})
        self.assertEqual(self._decode(reset_boss, 45107), {"result": 0})
        _values, reset_overlays, _balances, _sources = self._state(harness)
        self.assertEqual(reset_overlays[45101]["receive_point_list"],
                         sorted(rules.DREAM_REWARDS))

        reset_mode = self._rpc(harness, 45204, {})
        self.assertEqual(self._decode(reset_mode, 45205), {"result": 0})
        harness.plan._settings_store.close()
        reopened = self._harness(directory, path=path)
        reopened_mode = self._rpc(reopened, 45202, {"select": 102})
        self.assertEqual(self._decode(reopened_mode, 45203), {"result": 0})
        _values, reopened_overlays, _balances, _sources = self._state(reopened)
        self.assertEqual(reopened_overlays[45101]["receive_point_list"],
                         sorted(rules.DREAM_REWARDS))

        # Re-earn one threshold after the reset so the repeated request is
        # rejected because it is already paid, rather than because it is short.
        self._rpc(reopened, 45104, {
            "id": 80012, "affix_index_list": [9943, 9933],
            "time_index_list": [], "diffculty_index": 7,
        })
        entry = self._enter(reopened, "dream_reconstruction", 80012)
        session, _acks = self._udp(
            reopened, outcome=1, elapsed_ms=43_065, stat_count=20,
        )
        self._settle(reopened, session)
        after_reearn = self._state(reopened)[1][45101]
        self.assertGreaterEqual(
            sum(row["max_point"] for row in after_reearn["boss_list"]), 10000,
        )
        before_paid_repeat = reopened.plan._settings_store.snapshot()
        paid_repeat = self._rpc(reopened, 45102, {"point": 10000})
        self.assertEqual(self._decode(paid_repeat, 45103), {"result": 2})
        self.assertEqual(reopened.plan._settings_store.snapshot(), before_paid_repeat)
        self.assertEqual(self._decode(entry, 54031)["result"], 0)

    def test_claim_inventory_source_overflow_cas_and_encode_fail_closed(self):
        cases = (
            ("overflow", _UINT32_MAX - 59, 15009, "inventory-overflow"),
            ("source-conflict", 10, 17009, "inventory-source-conflict"),
        )
        for label, balance, source, expected_error in cases:
            with self.subTest(case=label):
                harness = self._harness(clear_list=[1])
                item_id = rules.BLACK_ZONE_RULES[1]["rewards"][0]["id"]
                harness.plan._base_balances[item_id] = balance
                harness.plan._base_sources[item_id] = source
                before = harness.plan._settings_store.snapshot()
                path_bytes = harness.plan._settings_store._path.read_bytes()
                failed = self._rpc(harness, 44028, {"difficulty_id": 1})
                self.assertEqual([frame.command for frame in failed], [44029])
                self.assertEqual(self._decode(failed, 44029), {"result": 2})
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(harness.plan._settings_store._path.read_bytes(), path_bytes)

        for label in ("cas", "encode"):
            with self.subTest(case=label):
                harness = self._harness(clear_list=[1])
                before = harness.plan._settings_store.snapshot()
                path_bytes = harness.plan._settings_store._path.read_bytes()
                if label == "cas":
                    with patch.object(
                            harness.plan._settings_store, "commit_role_transactions",
                            side_effect=SettingsStoreError("settings-store-role-revision-conflict")):
                        failed = self._rpc(harness, 44028, {"difficulty_id": 1})
                else:
                    original_encode = harness.plan._codec.encode

                    def fail_inventory(message, values):
                        if message == "p17_pb.sc_17023":
                            raise CodecError("test-weekly-inventory-encode-failure")
                        return original_encode(message, values)

                    with patch.object(harness.plan._codec, "encode", side_effect=fail_inventory):
                        failed = self._rpc(harness, 44028, {"difficulty_id": 1})
                self.assertEqual([frame.command for frame in failed], [44029])
                self.assertEqual(self._decode(failed, 44029), {"result": 2})
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(harness.plan._settings_store._path.read_bytes(), path_bytes)

    def test_reward_sources_for_new_currency_and_material_ids_are_absolute(self):
        harness = self._harness(clear_list=[1])
        before_values, _overlays, before_balances, _sources = self._state(harness)
        expected = rules.claim_rewards(True, [1])
        self.assertTrue(any(row["id"] not in before_balances for row in expected))
        frames = self._rpc(harness, 44028, {"difficulty_id": 1})
        _values, _overlays, after_balances, after_sources = self._state(harness)
        self._assert_inventory_and_response(
            frames, response_command=44029, expected_items=expected,
            before_balances=before_balances, after_balances=after_balances,
            after_sources=after_sources,
        )
        self.assertEqual(deepcopy(before_values[15009]["currency_list"]),
                         self._state(harness)[0][15009]["currency_list"])


if __name__ == "__main__":
    unittest.main()
