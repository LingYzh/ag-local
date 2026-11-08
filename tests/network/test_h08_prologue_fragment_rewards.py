from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "network")]

import test_h08_prologue_rpc as prologue_tests
from test_h08_prologue_rpc import _NOW, _PrologueRpcHarness, _SCHEMA_PATH
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h08_story_rules import MAINLINE_HERO_FRAGMENT_REWARDS
from v5_server.network.codec import Codec


_UINT32_MAX = 0xFFFF_FFFF
_PREVIOUS_STAGE = 1030006
_FRAGMENT_IDS = (11039, 11148)
_HERO_IDS = (1039, 1148)


def _row(stage_id, clear_times=1):
    return {
        "id": stage_id,
        "clear_times": clear_times,
        "star_list": [1, 1, 1] if clear_times else [0, 0, 0],
    }


def _provider_values(harness):
    values = harness.plan._provider_values(harness.plan._now())
    return {
        item[0]: deepcopy(value)
        for item, value in zip(harness.plan._items, values, strict=True)
    }


def _piece_counts(own):
    return {row["id"]: row["num"] for row in own["piece_list"]}


class PrologueFragmentRewardRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def configured_fixture(self, pieces, hero_overrides):
        original_fixture = prologue_tests._prologue_values

        def fixture(*args, **kwargs):
            values = original_fixture(*args, **kwargs)
            template = deepcopy(values[14009]["hero_info_list"][0])
            owned = []
            for hero_id in _HERO_IDS:
                hero = deepcopy(template)
                hero["hero_base_info"]["id"] = hero_id
                hero["hero_base_info"]["star"] = 600
                hero["unlock"] = 1
                override = (hero_overrides or {}).get(hero_id, {})
                if override.get("missing"):
                    continue
                if override.get("locked"):
                    from v5_server.business.h08_item_grants import _locked_hero_row
                    hero = _locked_hero_row(hero_id)
                if "star" in override:
                    hero["hero_base_info"]["star"] = override["star"]
                if "unlock" in override:
                    hero["unlock"] = override["unlock"]
                owned.append(hero)
            values[14009]["hero_info_list"].extend(owned)
            values[14009]["piece_list"] = deepcopy(list(pieces))
            return values

        return fixture

    @contextmanager
    def sandbox(self, *, pieces=(), hero_overrides=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fragment-role-settings.json"
            fixture = self.configured_fixture(pieces, hero_overrides)
            with patch.object(prologue_tests, "_prologue_values", side_effect=fixture):
                harness = _PrologueRpcHarness(
                    path, self.codec, rows=[_row(_PREVIOUS_STAGE)],
                )
            harnesses = [harness]
            try:
                yield path, harness, harnesses
            finally:
                for current in reversed(harnesses):
                    current.plan._settings_store.close()

    def new_harness(self, path, harnesses, *, pieces=(), hero_overrides=None):
        fixture = self.configured_fixture(pieces, hero_overrides)
        with patch.object(prologue_tests, "_prologue_values", side_effect=fixture):
            harness = _PrologueRpcHarness(
                path, self.codec, rows=[_row(_PREVIOUS_STAGE)],
            )
        harnesses.append(harness)
        return harness

    def decode(self, harness, frame):
        command = frame.command
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def start_stage_seven(self, harness):
        frames = harness.enter(1030007)
        self.assertEqual([frame.command for frame in frames], [54031, 54003, 54007])
        self.assertEqual(self.decode(harness, frames[0]), {"result": 0})
        session = harness.plan._battle_sessions.current()
        self.assertIsNotNone(session)
        harness.attach_report(session)
        return session

    def settle_stage_seven(self, harness):
        session = self.start_stage_seven(harness)
        return session, harness.settle(session.battle_id)

    def test_first_clear_updates_only_hero_piece_rows_and_sends_absolute_fragment_notifications(self):
        self.assertEqual(MAINLINE_HERO_FRAGMENT_REWARDS, {
            1039: (11039, 18), 1148: (11148, 12),
        })
        with self.sandbox(pieces=[{"id": 1039, "num": 4}]) as (path, harness, harnesses):
            before = _provider_values(harness)
            before_state = harness.plan._settings_store.snapshot()
            session, frames = self.settle_stage_seven(harness)
            self.assertEqual(frames[-1].command, 54033)
            self.assertEqual(self.decode(harness, frames[-1])["result"], 0)

            after = _provider_values(harness)
            before_own, after_own = before[14009], after[14009]
            self.assertEqual(_piece_counts(before_own), {1039: 4})
            self.assertEqual(_piece_counts(after_own), {1039: 22, 1148: 12})
            self.assertEqual(
                {key: value for key, value in before_own.items() if key != "piece_list"},
                {key: value for key, value in after_own.items() if key != "piece_list"},
            )

            decoded = [self.decode(harness, frame) for frame in frames]
            fragment_updates = [
                (index, row["id"], row["num"])
                for index, frame in enumerate(frames)
                if frame.command == 17023
                for row in decoded[index].get("normal_items", [])
                if row.get("id") in _FRAGMENT_IDS
            ]
            self.assertEqual(
                [(item_id, count) for _, item_id, count in fragment_updates],
                [(11039, 22), (11148, 12)],
            )
            self.assertEqual(
                [frame.command for frame in frames if frame.command in (14007, 14009, 14019)],
                [],
            )
            self.assertNotIn(28007, [frame.command for frame in frames])
            self.assertNotIn(53003, [frame.command for frame in frames])
            self.assertLess(max(index for index, _, _ in fragment_updates), len(frames) - 1)

            result = decoded[-1]["battle_result"]
            self.assertEqual(result["all_drop_list"][0]["gain_list"], [
                {"id": 1, "num": 350}, {"id": 2, "num": 7000},
                {"id": 1148, "num": 1}, {"id": 1039, "num": 1},
                {"id": 40102, "num": 1}, {"id": 40301, "num": 10},
            ])
            state = harness.plan._settings_store.snapshot()
            self.assertEqual(state["revision"], before_state["revision"] + 1)
            self.assertEqual(len(state["role_transactions"]), 1)
            transaction = state["role_transactions"][0]
            self.assertEqual(transaction["kind"], "chapter_mainline_clear")
            self.assertEqual(transaction["target_id"], 1030007)
            self.assertEqual(transaction["items"], [])
            self.assertTrue(transaction["request"]["first_clear"])
            self.assertEqual(set(transaction), {"kind", "target_id", "items", "timestamp", "request"})

            committed_state = deepcopy(state)
            committed_bytes = path.read_bytes()
            committed_providers = deepcopy(after)
            cached = harness.settle(session.battle_id)
            self.assertEqual([(frame.command, frame.body) for frame in cached],
                             [(frame.command, frame.body) for frame in frames])
            self.assertEqual(harness.plan._settings_store.snapshot(), committed_state)
            self.assertEqual(path.read_bytes(), committed_bytes)
            self.assertEqual(_provider_values(harness), committed_providers)

            harness.clock[0] = _NOW + 100
            _repeated_session, repeated_frames = self.settle_stage_seven(harness)
            repeated_updates = [
                row["id"]
                for frame in repeated_frames if frame.command == 17023
                for row in self.decode(harness, frame).get("normal_items", [])
                if row.get("id") in _FRAGMENT_IDS
            ]
            self.assertEqual(repeated_updates, [])
            repeated_result = self.decode(
                harness, next(frame for frame in repeated_frames if frame.command == 54033),
            )["battle_result"]
            self.assertEqual(repeated_result["all_drop_list"][0].get("gain_list", []), [])
            self.assertEqual(_piece_counts(_provider_values(harness)[14009]), {1039: 22, 1148: 12})
            state_after_repeat = harness.plan._settings_store.snapshot()
            self.assertEqual(len(state_after_repeat["role_transactions"]), 2)
            self.assertFalse(state_after_repeat["role_transactions"][-1]["request"]["first_clear"])
            repeat_bytes = path.read_bytes()

            harness.plan._settings_store.close()
            cold = self.new_harness(path, harnesses, pieces=[{"id": 1039, "num": 4}])
            cold.clock[0] = _NOW + 200
            cold_values = _provider_values(cold)
            self.assertEqual(_piece_counts(cold_values[14009]), {1039: 22, 1148: 12})
            self.assertEqual(cold.plan._settings_store.snapshot(), state_after_repeat)
            self.assertEqual(path.read_bytes(), repeat_bytes)

    def test_first_clear_new_heroes_persist_and_gain_capabilities(self):
        for overrides, expected_fragments in (
                ({1039: {"missing": True}, 1148: {"locked": True}}, {}),
                ({1039: {"missing": True}}, {1148: 12})):
            with self.subTest(overrides=overrides), self.sandbox(hero_overrides=overrides) as (path, harness, harnesses):
                before = harness.plan._settings_store.snapshot()
                before_bytes = path.read_bytes()
                session = self.start_stage_seven(harness)
                self.assertEqual(harness.plan._settings_store.snapshot(), before)
                self.assertEqual(path.read_bytes(), before_bytes)
                frames = harness.settle(session.battle_id)
                self.assertEqual(self.decode(harness, frames[-1])["result"], 0)
                decoded = [self.decode(harness, frame) for frame in frames]
                updates = [item for frame, body in zip(frames, decoded) if frame.command == 17023
                           for item in body.get("normal_items", []) if item["id"] in _FRAGMENT_IDS]
                self.assertEqual({item["id"]: item["num"] for item in updates},
                                 {MAINLINE_HERO_FRAGMENT_REWARDS[k][0]: v for k, v in expected_fragments.items()})
                pushes = [body["hero"] for frame, body in zip(frames, decoded) if frame.command == 14007]
                expected_new = {hero for hero, spec in overrides.items() if spec.get("missing") or spec.get("locked")}
                self.assertEqual({hero["hero_base_info"]["id"] for hero in pushes}, expected_new)
                for hero in pushes:
                    self.assertEqual((hero["unlock"], hero["hero_base_info"]["level"],
                                      hero["hero_base_info"]["exp"]), (1, 1, 0))
                    self.assertLess(hero["hero_base_info"]["star"], 600)
                own = _provider_values(harness)[14009]
                self.assertTrue({1039, 1048}.issubset({a["archive_id"] for a in own["archives"]}))
                self.assertEqual(_piece_counts(own), expected_fragments)
                self.assertEqual([(frame.command, frame.body) for frame in harness.settle(session.battle_id)],
                                 [(frame.command, frame.body) for frame in frames])
                saved = harness.plan._settings_store.snapshot()
                self.assertEqual(len(saved["role_transactions"]), 1)
                harness.plan._settings_store.close()
                cold = self.new_harness(path, harnesses, hero_overrides=overrides)
                cold.clock[0] = _NOW + 100
                cold.story._next_battle_id = session.battle_id
                self.assertEqual(_provider_values(cold)[14009], own)
                capabilities, _ = cold.plan._settings_store.selection_capabilities()
                for hero_id in expected_new:
                    self.assertIn(hero_id, capabilities[hero_id])
                    cold.plan._settings_store.commit_poster(hero_id)
                cold.plan._settings_store.commit_skin(1039, 1039)
                targets = {}
                from v5_server.business.h07_settings_store import _extend_granted_role_targets
                _extend_granted_role_targets(targets, saved["role_transactions"][0])
                self.assertIn(1039, targets["hero_exp"])
                self.assertIn(1148, targets["hero_exp"])
                from v5_server.business import h07_formations, h07_character_growth, h07_settings_store
                for hero_id in expected_new:
                    request = {"cont_team": {"teams": [{"hero_list": [{"hero_id": hero_id}],
                                                        "mimir_info": {"mimir_id": 0, "chip_list": []}}]}}
                    h07_formations._validate_ownership(request, own, {})
                    growth = h07_character_growth._request_transaction(
                        14014, {"id": hero_id, "item_list": [{"id": 40102, "num": 1}]},
                        "hero_exp", _NOW + 101)
                    h07_settings_store._validate_role_transactions(
                        [saved["role_transactions"][0], growth],
                        allowed_role_targets=cold.plan._settings_store._allowed_role_targets,
                        allowed_role_item_ids=(cold.plan._settings_store._allowed_role_item_ids |
                                               set(h07_character_growth.allowed_growth_item_ids())))
                _session, again = self.settle_stage_seven(cold)
                self.assertEqual(self.decode(cold, again[-1])["result"], 0)
                self.assertEqual(_piece_counts(_provider_values(cold)[14009]), expected_fragments)

    def test_duplicate_hero_rows_are_rejected_by_preflight(self):
        from v5_server.business.h08_story_replay import _hero_reward_routes
        from v5_server.business.h08_item_grants import _locked_hero_row
        row = _locked_hero_row(1039)
        with self.assertRaises(ValueError):
            _hero_reward_routes({"hero_info_list": [row, deepcopy(row)]})

    def test_archive_push_contracts_encode(self):
        from v5_server.business.h07_role_transactions import archive_unlock_notifications
        before = {"archives": [{"archive_id": 1039, "hero_story_list": [], "super_heart_link_list": []}]}
        after = {"archives": [{"archive_id": 1039, "hero_story_list": [{"hero_id": 1039}],
                               "super_heart_link_list": [{"index": 1}]}]}
        rows = archive_unlock_notifications(before, after)
        self.assertEqual([r[0] for r in rows], [71113, 71111])
        for _command, message, body in rows:
            self.assertEqual(self.codec.decode(message, self.codec.encode(message, body)), body)

    def test_piece_overflow_rejects_without_store_wallet_or_owned_changes(self):
        initial = [
            {"id": 1039, "num": _UINT32_MAX - 17},
            {"id": 1148, "num": 9},
        ]
        with self.sandbox(pieces=initial) as (_path, harness, _harnesses):
            before_values = _provider_values(harness)
            before_state = harness.plan._settings_store.snapshot()
            before_bytes = harness.plan._settings_store._path.read_bytes()
            frames = harness.enter(1030007)
            self.assertEqual([frame.command for frame in frames], [54031])
            self.assertEqual(self.decode(harness, frames[0]), {"result": 2})
            self.assertIsNone(harness.plan._battle_sessions.current())
            self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
            self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
            self.assertEqual(_provider_values(harness), before_values)

    def test_unowned_or_non_max_heroes_cannot_enter_stage_seven(self):
        for hero_id, override in (
            (1039, {"unlock": 0}),
            (1148, {"star": 599}),
        ):
            with self.subTest(hero_id=hero_id), self.sandbox(
                    pieces=[{"id": 1039, "num": 1}],
                    hero_overrides={hero_id: override}) as (_path, harness, _harnesses):
                before_state = harness.plan._settings_store.snapshot()
                before_bytes = harness.plan._settings_store._path.read_bytes()
                before_values = _provider_values(harness)
                frames = harness.enter(1030007)
                self.assertEqual([frame.command for frame in frames], [54031])
                self.assertEqual(self.decode(harness, frames[0]), {"result": 2})
                self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
                self.assertEqual(harness.plan._settings_store._path.read_bytes(), before_bytes)
                self.assertEqual(_provider_values(harness), before_values)


if __name__ == "__main__":
    unittest.main()
