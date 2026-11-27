from copy import deepcopy
import unittest
import uuid

from v5_server.business import h08_hero_trial as legacy
from v5_server.business import h09_teaching_data as data
from v5_server.business import h09_teaching_owner as owner
from v5_server.business import h09_teaching_progress as progress


def _values(*, level=12, fresh=True, save_id=None):
    result = {
        -77: {"version": 1, "save_id": save_id or str(uuid.uuid4())},
        12009: {"user_level": level},
        15009: {"currency_list": [{"id": 1, "num": 100}, {"id": 2, "num": 100}]},
    }
    if fresh:
        result[0] = {"fresh_policy_version": 10}
    return result


class TeachingOwnerTests(unittest.TestCase):
    def test_fresh_base_first_clear_uses_original_owner_and_wallet(self):
        values = _values()
        projector = legacy.Projector(values)
        owner.bootstrap(projector, values)
        self.assertEqual(len(projector._provider["hero_teaching_list"]), 84)

        own = {"hero_info_list": [], "piece_list": []}
        original_values = deepcopy(values)
        original_own = deepcopy(own)
        tx = owner.make_transaction(projector, 4020001, 77, 1000, own, values)
        self.assertEqual(tx["kind"], "teaching_clear_v1")
        self.assertEqual(tx["items"], [{"id": 1, "num": 25}, {"id": 2, "num": 2000}])
        self.assertEqual(values, original_values)
        preview = owner.preview(projector, tx, own, values)
        self.assertIsNot(preview[0], projector)
        self.assertIsNot(preview[1], own)
        self.assertEqual(preview[2], {})
        self.assertEqual(preview[3], {1: 25, 2: 2000})
        shared_preview = owner.preview(projector, tx, own, values, shared=True)
        self.assertIs(shared_preview[1], own)

        balances, sources = {1: 100, 2: 100}, {1: 15009, 2: 15009}
        rewards = owner.apply(projector, tx, own, values, balances, sources)
        self.assertEqual(rewards, tx["items"])
        self.assertEqual(balances, {1: 125, 2: 2100})
        self.assertEqual(sources, {1: 15009, 2: 15009})
        self.assertEqual(own, original_own)

        rendered = owner.render_into(projector, deepcopy(values))
        self.assertEqual(rendered[47001]["base_stage_list"][0],
                         {"id": 4020001, "clear_times": 1})
        self.assertEqual(len(rendered[47003]["hero_teaching_list"]), 84)
        self.assertEqual(values, original_values)

    def test_all_95_native_members_first_and_repeat_clear(self):
        values = _values()
        projector = legacy.Projector(values)
        owner.bootstrap(projector, values)
        own = {"hero_info_list": [], "piece_list": []}
        balances, sources = {1: 100, 2: 100}, {1: 15009, 2: 15009}

        self.assertEqual(len(progress.BASE_IDS), 11)
        self.assertEqual(len(progress.HERO_IDS), 84)
        self.assertEqual(owner.allowed_targets(values)[owner.KIND], set(progress.MEMBER_IDS))
        for index, stage_id in enumerate(sorted(progress.MEMBER_IDS), 1):
            expected = ([{"id": 1, "num": 25}, {"id": 2, "num": 2000}]
                        if stage_id in progress.BASE_IDS else
                        [{"id": 1, "num": 30}, {"id": 2, "num": 3000}])
            first = owner.make_transaction(projector, stage_id, index, 1000 + index,
                                           own, values)
            self.assertEqual(first["items"], expected)
            self.assertEqual(owner.apply(projector, first, own, values,
                                         balances, sources), expected)

            repeat = owner.make_transaction(projector, stage_id, index + 1000,
                                            2000 + index, own, values)
            self.assertEqual(repeat["items"], [])
            preview = owner.preview(projector, repeat, own, values)
            self.assertEqual(preview[3], {})
            self.assertEqual(owner.apply(projector, repeat, own, values,
                                         balances, sources), [])

        rendered = owner.render_into(projector, deepcopy(values))
        self.assertEqual(len(rendered[47001]["base_stage_list"]), 11)
        hero_rows = rendered[47003]["hero_teaching_list"]
        self.assertEqual(sum(len(row["stage_list"]) for row in hero_rows), 84)
        self.assertTrue(all(stage["clear_times"] == 2
                            for stage in rendered[47001]["base_stage_list"]))
        self.assertTrue(all(stage["clear_times"] == 2
                            for row in hero_rows for stage in row["stage_list"]))
        self.assertEqual(balances[1], 100 + 11 * 25 + 84 * 30)
        self.assertEqual(balances[2], 100 + 11 * 2000 + 84 * 3000)
        self.assertTrue(all(source == 15009 for source in sources.values()))

    def test_inherited_missing_is_unknown_and_render_never_clears_existing_values(self):
        values = _values(fresh=False)
        projector = legacy.Projector(values)
        owner.bootstrap(projector, values)
        self.assertEqual(owner.allowed_targets(values)[owner.KIND], set())
        with self.assertRaisesRegex(ValueError, "inherited-progress-unknown"):
            owner.make_transaction(projector, 4020001, 1, 10,
                                   {"hero_info_list": [], "piece_list": []}, values)

        existing_base = {"base_stage_list": [{"id": 4020001, "clear_times": 4}]}
        existing_hero = {"hero_teaching_list": [{"hero_id": 1170,
                          "stage_list": [{"id": 4031170, "clear_times": 7}]}]}
        render_values = {47001: deepcopy(existing_base), 47003: deepcopy(existing_hero)}
        self.assertIs(owner.render_into(projector, render_values), render_values)
        self.assertEqual(render_values[47001], existing_base)
        self.assertEqual(render_values[47003], existing_hero)

        fresh_values = _values()
        fresh_projector = legacy.Projector(fresh_values)
        owner.bootstrap(fresh_projector, fresh_values)
        rendered = owner.render_into(fresh_projector, deepcopy(fresh_values))
        self.assertEqual(len(rendered[47001]["base_stage_list"]), 11)
        self.assertEqual(len(rendered[47003]["hero_teaching_list"]), 84)
        self.assertNotIn(47001, fresh_values)
        self.assertNotIn(47003, fresh_values)

    def test_unparented_orphan_is_preserved_but_cannot_be_cleared(self):
        values = _values(fresh=False)
        values[47003] = {"hero_teaching_list": [
            {"hero_id": 1170, "stage_list": [{"id": 4031170, "clear_times": 5}]},
            {"hero_id": 99999, "stage_list": [{"id": 6020304, "clear_times": 8}]},
        ]}
        projector = legacy.Projector(values)
        owner.bootstrap(projector, values)
        own = {"hero_info_list": [], "piece_list": []}
        tx = owner.make_transaction(projector, 4031170, 33, 1000, own, values)
        self.assertEqual(tx["items"], [])
        balances, sources = {1: 100, 2: 100}, {1: 15009, 2: 15009}
        owner.apply(projector, tx, own, values, balances, sources)
        rendered = owner.render_into(projector, deepcopy(values))[47003]
        self.assertEqual(rendered["hero_teaching_list"][0]["stage_list"],
                         [{"id": 4031170, "clear_times": 6}])
        self.assertEqual(rendered["hero_teaching_list"][1],
                         {"hero_id": 99999,
                          "stage_list": [{"id": 6020304, "clear_times": 8}]})
        self.assertNotIn(6020304, owner.allowed_targets(values)[owner.KIND])
        with self.assertRaisesRegex(ValueError, "stage-not-member"):
            owner.make_transaction(projector, 6020304, 34, 1001, own, values)

    def test_old_4031170_and_new_progress_interleave_on_one_projector(self):
        for new_first in (True, False):
            with self.subTest(new_first=new_first):
                values = _values()
                projector = legacy.Projector(values)
                owner.bootstrap(projector, values)
                self.assertIs(type(projector), legacy.Projector)
                own = {"hero_info_list": [], "piece_list": []}
                balances, sources = {1: 100, 2: 100}, {1: 15009, 2: 15009}
                new_stage = min(progress.HERO_IDS - {legacy.STAGE})

                def clear_new():
                    tx = owner.make_transaction(projector, new_stage, 61 if new_first else 63,
                                                1000 if new_first else 1002, own, values)
                    owner.apply(projector, tx, own, values, balances, sources)

                def clear_legacy():
                    tx = legacy.make_transaction(62 if new_first else 60,
                                                 1001 if new_first else 999)
                    legacy_result = projector.apply(tx, own, values, balances, sources)
                    self.assertEqual(legacy_result, list(legacy.REWARDS))

                if new_first:
                    clear_new()
                    clear_legacy()
                else:
                    clear_legacy()
                    clear_new()

                rendered = owner.render_into(projector, deepcopy(values))
                self.assertEqual(rendered[47001]["base_stage_list"][0]["clear_times"], 0)
                legacy_row = next(row for row in rendered[47003]["hero_teaching_list"]
                                  if row["hero_id"] == 1170)
                self.assertEqual(next(row for row in legacy_row["stage_list"]
                                      if row["id"] == legacy.STAGE)["clear_times"], 1)
                new_owner = data.get_stage(new_stage)["owner_id"]
                new_row = next(row for row in rendered[47003]["hero_teaching_list"]
                               if row["hero_id"] == new_owner)
                self.assertEqual(next(row for row in new_row["stage_list"]
                                      if row["id"] == new_stage)["clear_times"], 1)

    def test_hash_pins_identity_and_level_are_bound(self):
        values = _values()
        projector = legacy.Projector(values)
        owner.bootstrap(projector, values)
        own = {"hero_info_list": [], "piece_list": []}
        tx = owner.make_transaction(projector, 4031011, 88, 1200, own, values)

        unrelated_values = deepcopy(values)
        unrelated_values[12345] = {"asset": "not part of progress"}
        unrelated_own = {"history": [{"not": "hashed"}]}
        owner.preview(projector, tx, unrelated_own, unrelated_values)

        for mutate in (
            lambda candidate: candidate["request"].__setitem__("before_sha256", "0" * 64),
            lambda candidate: candidate["request"].__setitem__("after_sha256", "0" * 64),
            lambda candidate: candidate["request"].__setitem__("rules_sha256", "0" * 64),
            lambda candidate: candidate["items"][0].__setitem__("num", True),
            lambda candidate: candidate["request"].__setitem__("unexpected", 1),
        ):
            bad = deepcopy(tx)
            mutate(bad)
            with self.assertRaises(ValueError):
                owner.preview(projector, bad, own, values)

        other_save = _values(save_id=str(uuid.uuid4()))
        with self.assertRaisesRegex(ValueError, "save-id-mismatch"):
            owner.preview(projector, tx, own, other_save)
        other_level = _values(level=4, save_id=values[-77]["save_id"])
        with self.assertRaisesRegex(ValueError, "user-level-invalid"):
            owner.preview(projector, tx, own, other_level)
        too_high_level = _values(level=101)
        with self.assertRaisesRegex(ValueError, "user-level-invalid"):
            owner.make_transaction(projector, 4031011, 89, 1201, own, too_high_level)
        bool_level = _values(level=True)
        with self.assertRaisesRegex(ValueError, "user-level-invalid"):
            owner.make_transaction(projector, 4031011, 89, 1201, own, bool_level)
        for invalid_save in (
            {"version": 1, "save_id": str(uuid.uuid1())},
            {"version": True, "save_id": values[-77]["save_id"]},
            {"version": 1, "save_id": values[-77]["save_id"], "extra": 1},
        ):
            invalid_values = deepcopy(values)
            invalid_values[-77] = invalid_save
            with self.assertRaises(ValueError):
                owner.make_transaction(projector, 4031011, 90, 1300, own, invalid_values)
        for bad_stage, bad_battle, bad_time in ((True, 90, 1300),
                                                 (4031011, True, 1300),
                                                 (4031011, 1 << 52, 1300),
                                                 (4031011, 90, True),
                                                 (4031011, 90, 0),
                                                 (4031011, 90, 1 << 32)):
            with self.assertRaises(ValueError):
                owner.make_transaction(projector, bad_stage, bad_battle, bad_time, own, values)
        boundary = owner.make_transaction(projector, 4031011, (1 << 52) - 1,
                                          0xFFFFFFFF, own, values)
        owner.validate_intent(boundary)

        invalid_fresh = {0: {"fresh_policy_version": True}}
        self.assertEqual(owner.allowed_targets(invalid_fresh)[owner.KIND], set())
        float_fresh = {0: {"fresh_policy_version": 10.0}}
        self.assertEqual(owner.allowed_targets(float_fresh)[owner.KIND], set())
        self.assertEqual(data.DATA_SHA256,
                         "fa21fe2629c300ad429979c5a2d69a3f59b38c3d3b2c7228a68a4dc1624d133c")
        self.assertEqual(owner.RULES_DOCUMENT["catalog_sha256"], data.DATA_SHA256)
        self.assertEqual(owner.RULES_DOCUMENT["progress_rules_sha256"], progress.RULES_SHA256)

    def test_wallet_source_and_signed_wire_overflow_are_atomic(self):
        own = {"hero_info_list": [], "piece_list": []}
        for failure in ("source", "missing-source", "int32", "provider"):
            with self.subTest(failure=failure):
                values = _values()
                projector = legacy.Projector(values)
                owner.bootstrap(projector, values)
                tx = owner.make_transaction(projector, 4020001, 99, 1500, own, values)
                before_owner = deepcopy(projector.__dict__)
                before_own = deepcopy(own)
                if failure == "source":
                    balances, sources = {1: 100, 2: 100}, {1: 17009, 2: 15009}
                elif failure == "missing-source":
                    balances, sources = {1: 100, 2: 100}, {2: 15009}
                elif failure == "int32":
                    balances, sources = {1: 0x7FFFFFFF - 10, 2: 100}, {1: 15009, 2: 15009}
                else:
                    values[15009]["currency_list"][0]["num"] = True
                    balances, sources = {1: 100, 2: 100}, {1: 15009, 2: 15009}
                before_balances, before_sources = deepcopy(balances), deepcopy(sources)
                with self.assertRaises(ValueError):
                    owner.apply(projector, tx, own, values, balances, sources)
                self.assertEqual(projector.__dict__, before_owner)
                self.assertEqual(own, before_own)
                self.assertEqual(balances, before_balances)
                self.assertEqual(sources, before_sources)

    def test_legacy_reader_base_fallback_uses_live_values(self):
        values = _values(fresh=False)
        values[47001] = {"base_stage_list": [{"id": 4020001, "clear_times": 2}]}
        projector = legacy.Projector(values)
        owner.bootstrap(projector, values)
        del projector._base_provider
        own = {"hero_info_list": [], "piece_list": []}
        tx = owner.make_transaction(projector, 4020001, 101, 1600,
                                    own, values)
        self.assertEqual(tx["items"], [])
        preview = owner.preview(projector, tx, own, values)
        self.assertEqual(preview[0]._base_provider["base_stage_list"],
                         [{"id": 4020001, "clear_times": 3}])
        self.assertIsNot(preview[0], projector)
        self.assertIsNot(preview[1], own)
        self.assertEqual(preview[2], {})


if __name__ == "__main__":
    unittest.main()
