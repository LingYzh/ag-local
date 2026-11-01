from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_story_replay as story
from v5_server.business import h08_story_rules as rules
from v5_server.business import h08_prologue_rules as prologue_rules


_CLEAR = 0xFFFF_FFFF
_FIRST_STAGE = 1010607
_SECOND_STAGE = 1010107


def _values(rows=None):
    return {
        24009: {
            "user_chapter_list": deepcopy(rows if rows is not None else [
                {"id": _FIRST_STAGE, "clear_times": 2, "star_list": [101],
                 "extension": {"keep": True}},
                {"id": _SECOND_STAGE, "clear_times": 1, "star_list": [101, 103]},
                {"id": 1030101, "clear_times": 1, "star_list": [101]},
                {"id": 1010503, "clear_times": 0, "star_list": []},
                {"id": 1010603, "clear_times": 1, "star_list": [101]},
                {"id": 2010101, "clear_times": 1, "star_list": [101]},
            ]),
            "provider_extension": {"preserve": ["opaque", 7]},
        },
        12009: {"unrelated": {"preserve": True}},
    }


def _transaction(stage_id=_FIRST_STAGE, battle_id=1, timestamp=100):
    transaction = story.make_transaction(stage_id, battle_id, timestamp)
    if transaction is None:
        raise AssertionError("valid story replay transaction was rejected")
    return transaction


class StoryReplayTests(unittest.TestCase):
    def test_frozen_rules_hash_and_complete_qualified_stage_set(self):
        self.assertEqual(len(rules.SUPPORTED_STAGE_IDS), 117)
        self.assertEqual(len(rules.SOURCE_SHA256), 15)
        self.assertTrue(all(len(digest) == 64 for digest in rules.SOURCE_SHA256.values()))
        self.assertEqual(rules.SUPPORTED_STAGE_IDS, frozenset(rules.STORY_STAGE_TO_CHAPTER))
        self.assertEqual(rules.STORY_STAGE_TO_CHAPTER[_FIRST_STAGE], 10106)
        self.assertNotIn(1010603, rules.SUPPORTED_STAGE_IDS)  # stage tag is not 2
        self.assertNotIn(2010101, rules.SUPPORTED_STAGE_IDS)  # non-mainline chapter type
        self.assertEqual(rules.RULES_SHA256, rules.EXPECTED_RULES_SHA256)
        self.assertEqual(len(story.RULES_SHA256), 64)
        self.assertNotEqual(story.RULES_SHA256, rules.RULES_SHA256)
        self.assertEqual(story.PROVIDER_COMMAND, 24009)
        self.assertTrue(story.RESULT_ONLY_RESPONSE)
        self.assertTrue(story.NO_TASK_EFFECT)
        self.assertEqual(story.TASK_TRANSACTION_KINDS, frozenset({"chapter_battle", "chapter_mainline_clear"}))
        self.assertEqual(story.TRANSACTION_KINDS,
                         frozenset({"chapter_story_replay", "chapter_battle", "chapter_mainline_clear"}))
        self.assertEqual(story.RPC_SPECS, {})

    def test_prologue_stage_seven_fragment_rewards_are_frozen_separately_from_hero_rewards(self):
        self.assertEqual(rules.EXPECTED_RULES_SHA256,
                         "e267c53530e47fe95dfb9b051e4f575409e949def44e3961f754ac94f572e378")
        self.assertEqual(rules.RULES_SHA256, rules.EXPECTED_RULES_SHA256)
        self.assertEqual(rules.MAINLINE_HERO_FRAGMENT_REWARDS, {
            1039: (11039, 18),
            1148: (11148, 12),
        })
        self.assertEqual(
            rules.RULES_DOCUMENT["mainline_capture_sha256"],
            "a351703df70e85706759a42ff8b8021d25d4452df1f5b5a9c48a5dbb0719e5ea",
        )
        self.assertEqual(rules.RULES_DOCUMENT["hero_reward_policy"]["capture_proof"], {
            "initial_14009_ordinal": 32,
            "initial_piece_counts": {1039: 0, 1148: 0},
            "17023_ordinals": {1039: 363, 1148: 364},
            "request_index": 10,
        })

    def test_allowed_targets_are_provider_bound_cleared_and_multi_stage(self):
        values = _values()
        self.assertEqual(story.allowed_targets(values), {
            "chapter_story_replay": {_FIRST_STAGE, _SECOND_STAGE, 1030101},
            "chapter_battle": {1030001, 1030002, 1030003, 1030004, 1030005, 1030006},
            "chapter_mainline_clear": set(rules.MAINLINE_STAGES),
        })
        self.assertEqual(story.find_progress(values[24009], _FIRST_STAGE),
                         values[24009]["user_chapter_list"][0])
        self.assertIsNone(story.find_progress(values[24009], 1010603))
        self.assertEqual(story.allowed_targets({}), {
            "chapter_story_replay": set(), "chapter_battle": set(), "chapter_mainline_clear": set(),
        })

    def test_replay_increments_only_clear_times_and_preserves_stars_and_extensions(self):
        values = _values()
        own = {"untouched": [1, 2]}
        balances, sources = {2: 90}, {2: 15009}
        original = (deepcopy(values), deepcopy(own), deepcopy(balances), deepcopy(sources))
        first = _transaction(_FIRST_STAGE, battle_id=55, timestamp=100)
        second = _transaction(_SECOND_STAGE, battle_id=56, timestamp=101)
        tx_snapshot = deepcopy(first)

        projector = story.Projector(values)
        self.assertEqual(projector.apply(first, own, values, balances, sources), [])
        self.assertEqual(projector.apply(second, own, values, balances, sources), [])
        rendered = projector.render_into({})
        progress = {row["id"]: row for row in rendered[24009]["user_chapter_list"]}
        self.assertEqual(progress[_FIRST_STAGE]["clear_times"], 3)
        self.assertEqual(progress[_FIRST_STAGE]["star_list"], [101])
        self.assertEqual(progress[_FIRST_STAGE]["extension"], {"keep": True})
        self.assertEqual(progress[_SECOND_STAGE]["clear_times"], 2)
        self.assertEqual(progress[_SECOND_STAGE]["star_list"], [101, 103])
        self.assertEqual(progress[1030101]["clear_times"], 1)
        self.assertEqual(rendered[24009]["provider_extension"], {"preserve": ["opaque", 7]})
        self.assertEqual(values, original[0])
        self.assertEqual(own, original[1])
        self.assertEqual(balances, original[2])
        self.assertEqual(sources, original[3])
        self.assertEqual(first, tx_snapshot)

        rendered[24009]["user_chapter_list"][0]["star_list"].clear()
        self.assertEqual(projector.render_into({})[24009]["user_chapter_list"][0]["star_list"], [101])

    def test_preview_is_detached_and_returns_no_cost_or_refund(self):
        values = _values()
        own = {"preserve": [3]}
        projector = story.Projector(values)
        transaction = _transaction(_FIRST_STAGE, battle_id=57, timestamp=102)
        trial, own_candidate, costs, refunds = projector.preview(transaction, own, values)

        self.assertEqual(costs, {})
        self.assertEqual(refunds, {})
        self.assertEqual(own_candidate, own)
        self.assertIsNot(own_candidate, own)
        self.assertEqual(
            trial.render_into({})[24009]["user_chapter_list"][0]["clear_times"], 3,
        )
        self.assertEqual(projector.render_into({})[24009]["user_chapter_list"][0]["clear_times"], 2)
        self.assertEqual(values, _values())

    def test_shared_preview_matches_public_and_preserves_projector(self):
        values = _values()
        own = {"preserve": [3]}
        projector = story.Projector(values)
        projector._settled_battles[42] = ("previous", 1, 100)
        before = deepcopy((projector.__dict__, own, values))
        transaction = _transaction(_FIRST_STAGE, battle_id=57, timestamp=102)
        public = projector.preview(transaction, own, values)
        shared = projector.preview(transaction, own, values, shared=True)
        self.assertEqual(public[0].__dict__, shared[0].__dict__)
        self.assertEqual(public[1:], shared[1:])
        self.assertEqual((projector.__dict__, own, values), before)
        public[1]["preserve"].append(4)
        public[0]._provider["provider_extension"]["preserve"].append(9)
        self.assertEqual((projector.__dict__, own, values), before)
        with self.assertRaisesRegex(ValueError, "battle-duplicate"):
            shared[0].preview(transaction, own, values, shared=True)
        self.assertEqual((projector.__dict__, own, values), before)

    def test_uncompleted_activity_and_non_story_targets_are_rejected(self):
        values = _values()
        for stage_id in (1010603, 2010101, 3070120):
            with self.subTest(stage_id=stage_id):
                self.assertNotIn(stage_id, story.allowed_targets(values)["chapter_story_replay"])
                transaction = story.make_transaction(stage_id, 60, 100)
                self.assertIsNone(transaction)

        self.assertNotIn(1010503, story.allowed_targets(values)["chapter_story_replay"])
        tx = _transaction(1010503, battle_id=61, timestamp=100)
        projector = story.Projector(values)
        with self.assertRaisesRegex(ValueError, "stage-not-cleared"):
            projector.apply(tx, {}, values, {}, {})
        self.assertEqual(values, _values())
        self.assertEqual(projector.render_into({}), {24009: values[24009]})

    def test_duplicate_progress_row_and_clear_overflow_fail_closed(self):
        duplicated = _values([
            {"id": _FIRST_STAGE, "clear_times": 1, "star_list": [101]},
            {"id": _FIRST_STAGE, "clear_times": 1, "star_list": [101]},
        ])
        self.assertNotIn(_FIRST_STAGE, story.allowed_targets(duplicated)["chapter_story_replay"])
        with self.assertRaisesRegex(ValueError, "progress-not-unique"):
            story.Projector(duplicated).apply(_transaction(), {}, duplicated, {}, {})

        overflowing = _values([
            {"id": _FIRST_STAGE, "clear_times": _CLEAR, "star_list": [101]},
        ])
        self.assertNotIn(_FIRST_STAGE, story.allowed_targets(overflowing)["chapter_story_replay"])
        projector = story.Projector(overflowing)
        with self.assertRaisesRegex(ValueError, "clear-times-overflow"):
            projector.apply(_transaction(), {}, overflowing, {}, {})
        self.assertEqual(overflowing[24009]["user_chapter_list"][0]["clear_times"], _CLEAR)
        self.assertEqual(projector.render_into({}), {24009: overflowing[24009]})

    def test_battle_id_duplicate_and_conflict_are_rejected_without_mutation(self):
        values = _values()
        projector = story.Projector(values)
        first = _transaction(_FIRST_STAGE, battle_id=70, timestamp=100)
        projector.apply(first, {}, values, {}, {})
        before = projector.render_into({})
        with self.assertRaisesRegex(ValueError, "battle-duplicate"):
            projector.apply(first, {}, values, {}, {})
        self.assertEqual(projector.render_into({}), before)

        conflict = _transaction(_SECOND_STAGE, battle_id=70, timestamp=100)
        with self.assertRaisesRegex(ValueError, "battle-conflict"):
            projector.apply(conflict, {}, values, {}, {})
        self.assertEqual(projector.render_into({}), before)

    def test_invalid_uints_and_intent_fields_are_rejected(self):
        for stage_id, battle_id, timestamp in (
            (True, 1, 100), (_FIRST_STAGE, True, 100),
            (_FIRST_STAGE, 0, 100), (_FIRST_STAGE, 1, 0),
            (_FIRST_STAGE, 0x1_0000_0000_0000_0000, 100),
        ):
            with self.subTest(stage_id=stage_id, battle_id=battle_id, timestamp=timestamp):
                self.assertIsNone(story.make_transaction(stage_id, battle_id, timestamp))
        malformed = _transaction()
        malformed["items"] = [{"id": 2, "num": 1}]
        with self.assertRaisesRegex(ValueError, "intent-invalid"):
            story.validate_intent(malformed)


def _battle_values(rows=None, *, total_exp=1000, fatigue_time=100):
    return {
        24009: {
            "user_chapter_list": deepcopy(rows if rows is not None else []),
            "provider_extension": {"keep": True},
        },
        15009: {
            "last_fatigue_recover_time": fatigue_time,
            "currency_list": [{"id": 4, "num": 100}],
            "provider_extension": ["retain"],
        },
        23009: {"total_exp": total_exp, "extension": "retain"},
        14009: {"untouched": True},
    }


def _battle_transaction(stage_id=1030001, battle_id=1, timestamp=101,
                        *, outcome=1, elapsed_ms=45_000, dead_count=0):
    transaction = story.make_battle_transaction(
        stage_id, battle_id, outcome, elapsed_ms, dead_count, timestamp,
    )
    if transaction is None:
        raise AssertionError("valid prologue battle transaction was rejected")
    return transaction


class PrologueBattleProjectionTests(unittest.TestCase):
    def test_shared_battle_preview_matches_public_and_rejects_without_mutation(self):
        values = _battle_values()
        own = {"keep": [1]}
        projector = story.Projector(values)
        tx = _battle_transaction()
        before = deepcopy((projector.__dict__, own, values))
        public = projector.preview(tx, own, values)
        shared = projector.preview(tx, own, values, shared=True)
        self.assertEqual(public[0].__dict__, shared[0].__dict__)
        self.assertEqual(public[1:], shared[1:])
        self.assertEqual((projector.__dict__, own, values), before)
        public[0]._fatigue_provider["provider_extension"].append("changed")
        public[1]["keep"].append(2)
        self.assertEqual((projector.__dict__, own, values), before)
        with self.assertRaisesRegex(ValueError, "fatigue-insufficient"):
            projector.apply(tx, own, values, {4: 0}, {4: 15009})
        self.assertEqual((projector.__dict__, own, values), before)

    def test_acl_is_static_but_dynamic_entry_checks_prerequisites_and_missing_rows(self):
        values = _battle_values()
        self.assertEqual(set(prologue_rules.STAGES), {
            1030001, 1030002, 1030003, 1030004, 1030005, 1030006, 1030007, 1030108,
        })
        self.assertEqual(story.allowed_targets(values)["chapter_battle"], {
            1030001, 1030002, 1030003, 1030004, 1030005, 1030006,
        })
        self.assertTrue(story.can_enter_battle(values, 1030001))
        self.assertFalse(story.can_enter_battle(values, 1030002))
        self.assertEqual(story.battle_progress(values[24009], 1030001), {
            "id": 1030001, "clear_times": 0, "star_list": [0, 0, 0],
        })
        self.assertEqual(story.battle_progress(values[24009], 1030002), {
            "id": 1030002, "clear_times": 0, "star_list": [0, 0, 0],
        })

        projector = story.Projector(values)
        own = {"keep": [1]}
        balances, sources = {4: 100}, {4: 15009}
        self.assertEqual(projector.apply(_battle_transaction(), own, values,
                                         balances, sources), [])
        self.assertEqual(balances, {4: 90})
        self.assertEqual(sources, {4: 15009})
        self.assertEqual(own, {"keep": [1]})

        projected = projector.render_into({})
        progress = projected[24009]["user_chapter_list"]
        self.assertEqual(progress, [{
            "id": 1030001, "clear_times": 1, "star_list": [1, 1, 1],
        }])
        self.assertEqual(projected[24009]["provider_extension"], {"keep": True})
        self.assertEqual(projected[15009]["last_fatigue_recover_time"], 101)
        self.assertEqual(projected[15009]["provider_extension"], ["retain"])
        self.assertTrue(story.can_enter_battle(projected, 1030002))

        second = _battle_transaction(1030002, battle_id=2, timestamp=102)
        self.assertEqual(projector.apply(second, own, values, balances, sources), [])
        after = projector.render_into({})
        rows = {row["id"]: row for row in after[24009]["user_chapter_list"]}
        self.assertEqual(rows[1030001]["clear_times"], 1)
        self.assertEqual(rows[1030002]["clear_times"], 1)
        self.assertEqual(rows[1030002]["star_list"], [1, 1, 1])
        self.assertEqual(balances, {4: 80})
        self.assertEqual(values[24009]["user_chapter_list"], [])

    def test_existing_flags_are_monotonic_and_repeated_success_is_allowed(self):
        values = _battle_values([{
            "id": 1030001, "clear_times": 1, "star_list": [0, 1, 0],
            "stage_extension": {"keep": 7},
        }])
        self.assertTrue(story.can_enter_battle(values, 1030001))
        self.assertTrue(story.can_enter_battle(values, 1030002))

        projector = story.Projector(values)
        balances, sources = {4: 100}, {4: 15009}
        projector.apply(_battle_transaction(battle_id=3), {}, values, balances, sources)
        row = projector.render_into({})[24009]["user_chapter_list"][0]
        self.assertEqual(row["clear_times"], 2)
        self.assertEqual(row["star_list"], [1, 1, 1])
        self.assertEqual(row["stage_extension"], {"keep": 7})

    def test_invalid_or_locked_targets_and_duplicate_rows_fail_closed(self):
        values = _battle_values()
        self.assertFalse(story.can_enter_battle({}, 1030001))
        self.assertFalse(story.can_enter_battle(values, 9999999))
        duplicate = _battle_values([
            {"id": 1030001, "clear_times": 0, "star_list": [0, 0, 0]},
            {"id": 1030001, "clear_times": 0, "star_list": [0, 0, 0]},
        ])
        self.assertEqual(story.allowed_targets(duplicate)["chapter_battle"], {
            1030001, 1030002, 1030003, 1030004, 1030005, 1030006,
        })
        self.assertFalse(story.can_enter_battle(duplicate, 1030001))
        with self.assertRaisesRegex(ValueError, "stage-locked-or-invalid"):
            story.Projector(duplicate).apply(
                _battle_transaction(), {}, duplicate, {4: 100}, {4: 15009},
            )
        self.assertIsNone(story.make_battle_transaction(
            1030001, 1, 3, 1000, 0, 101,
        ))

    def test_battle_stars_match_observed_success_quit_and_thresholds(self):
        success = story.battle_stars(1, 45_999, 1)
        self.assertEqual(success, [
            {"star_id": 101, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            {"star_id": 102, "now_progress": 1, "need_progress": 1, "is_achieve": 1},
            {"star_id": 103, "now_progress": 45, "need_progress": 300, "is_achieve": 1},
        ])
        quit_result = story.battle_stars(3, 301_000, 2)
        self.assertEqual([row["is_achieve"] for row in quit_result], [0, 0, 0])
        failed_but_fast = story.battle_stars(3, 1_000, 0)
        self.assertEqual(failed_but_fast[0]["is_achieve"], 0)
        self.assertEqual(failed_but_fast[1]["is_achieve"], 1)
        self.assertEqual(failed_but_fast[2]["is_achieve"], 1)
        with self.assertRaisesRegex(ValueError, "battle-report-invalid"):
            story.battle_stars(True, 1000, 0)

    def test_cost_refund_and_provider_changes_are_atomic(self):
        values = _battle_values(total_exp=0)
        transaction = _battle_transaction()
        self.assertEqual(story.account_experience_reward(transaction), 20)
        self.assertEqual(story.task_progress(transaction, {}), {
            task_id: 10 for task_id in (6007, 6009, 71003, 81005, 81007, 81008, 100012)
        })
        self.assertEqual(story.account_experience_reward(_transaction()), 0)
        projector = story.Projector(values)
        trial, _own, costs, refunds = projector.preview(transaction, {}, values)
        self.assertEqual(costs, {4: 10})
        self.assertEqual(refunds, {4: 30})
        self.assertNotEqual(trial.render_into({})[24009], values[24009])
        self.assertEqual(projector.render_into({})[24009], values[24009])

        balances, sources = {4: 50}, {4: 15009}
        reward_rows = projector.apply(transaction, {}, values, balances, sources)
        self.assertEqual(reward_rows, [{"id": 4, "num": 30}])
        self.assertEqual(balances, {4: 70})
        self.assertEqual(projector.render_into({})[15009]["last_fatigue_recover_time"], 101)

        for initial_balance, message in ((9, "fatigue-insufficient"),
                                         (_CLEAR, "fatigue-overflow")):
            with self.subTest(initial_balance=initial_balance):
                failing = story.Projector(values)
                wallet, source_map = {4: initial_balance}, {4: 15009}
                snapshot = (deepcopy(wallet), deepcopy(source_map), failing.render_into({}))
                with self.assertRaisesRegex(ValueError, message):
                    failing.apply(transaction, {}, values, wallet, source_map)
                self.assertEqual((wallet, source_map, failing.render_into({})), snapshot)

    def test_duplicate_battle_id_and_invalid_inventory_source_are_rejected(self):
        values = _battle_values()
        projector = story.Projector(values)
        transaction = _battle_transaction()
        projector.apply(transaction, {}, values, {4: 100}, {4: 15009})
        before = projector.render_into({})
        with self.assertRaisesRegex(ValueError, "battle-duplicate"):
            projector.apply(transaction, {}, values, {4: 100}, {4: 15009})
        self.assertEqual(projector.render_into({}), before)

        invalid = story.Projector(values)
        wallet, sources = {4: 100}, {4: 17009}
        with self.assertRaisesRegex(ValueError, "fatigue-source-invalid"):
            invalid.apply(transaction, {}, values, wallet, sources)
        self.assertEqual(wallet, {4: 100})
        self.assertEqual(sources, {4: 17009})
        self.assertEqual(invalid.render_into({})[24009], values[24009])


if __name__ == "__main__":
    unittest.main()
