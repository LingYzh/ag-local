from __future__ import annotations

import copy
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business.h07_archive_texts import (
    ARCHIVE_HERO_IDS, CURRENT_BUNDLE_SHA256, MINIMUM_EXP, SOURCE_SHA256,
    eligible_archive_texts,
)


def own(exp=0, *, hero_id=1084, archive_id=1084, unlock=1):
    return {"hero_info_list": [{"hero_base_info": {"id": hero_id}, "unlock": unlock}],
            "archives": [{"archive_id": archive_id, "exp": exp, "text_list": []}]}


class H07ArchiveTextRulesTests(unittest.TestCase):
    def test_each_favor_threshold_includes_equality(self):
        for slot, threshold in enumerate(MINIMUM_EXP, 1):
            with self.subTest(slot=slot):
                self.assertEqual(eligible_archive_texts(own(threshold))[1084], set(range(1, slot + 1)))
                if threshold:
                    self.assertEqual(eligible_archive_texts(own(threshold - 1))[1084], set(range(1, slot)))
        self.assertEqual(eligible_archive_texts(own(0xFFFFFFFF))[1084], {1, 2, 3, 4, 5})

    def test_two_archives_are_independent_and_input_is_immutable(self):
        value = own(1000)
        value["hero_info_list"] += own(hero_id=1076)["hero_info_list"]
        value["archives"] += own(99, hero_id=1076, archive_id=1076)["archives"]
        before = copy.deepcopy(value)
        self.assertEqual(eligible_archive_texts(value), {1084: {1, 2, 3, 4, 5}, 1076: {1}})
        self.assertEqual(value, before)

    def test_owned_alternate_form_shares_archive(self):
        self.assertEqual(eligible_archive_texts(own(300, hero_id=1184)), {1084: {1, 2, 3}})
        self.assertEqual(eligible_archive_texts(own(300, hero_id=1211, archive_id=1011)), {1011: {1, 2, 3}})

    def test_shared_archive_eligibility_uses_owned_unlocked_form_and_its_favor_exp(self):
        value = own(599, hero_id=1211, archive_id=1011)
        self.assertEqual(eligible_archive_texts(value), {1011: {1, 2, 3}})

        value["hero_info_list"][0]["unlock"] = 0
        self.assertEqual(eligible_archive_texts(value), {})

        value["hero_info_list"][0]["unlock"] = 1
        value["archives"][0]["exp"] = 299
        self.assertEqual(eligible_archive_texts(value), {1011: {1, 2}})

    def test_unknown_archive_unowned_or_locked_hero_grants_nothing(self):
        for value in [own(1000, archive_id=900001), own(1000, hero_id=1076),
                      own(1000, unlock=0), own(1000, unlock=True)]:
            with self.subTest(value=value):
                self.assertEqual(eligible_archive_texts(value), {})
        self.assertEqual(eligible_archive_texts({"hero_info_list": []}), {})

    def test_read_flags_do_not_grant_locked_slots(self):
        value = own(0)
        value["archives"][0]["text_list"] = [5]
        self.assertEqual(eligible_archive_texts(value), {1084: {1}})

    def test_malformed_and_duplicate_archive_state_is_rejected(self):
        values = [None, {}, {"hero_info_list": [], "archives": None}]
        for exp in (-1, True, "100", 1 << 32):
            values.append(own(exp))
        bad = own()
        bad["archives"] *= 2
        values.append(bad)
        bad = own()
        bad["hero_info_list"][0]["hero_base_info"]["id"] = True
        values.append(bad)
        for value in values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                eligible_archive_texts(value)

    def test_numeric_metadata_matches_pinned_client_assets_when_available(self):
        base = ROOT / "qa/h07"
        paths = {name: next(base.glob("*/" + name + ".bytes"), None) for name in SOURCE_SHA256}
        if any(path is None for path in paths.values()):
            self.skipTest("private current client assets are unavailable")
        from tools.research.current_config_tables import plain, read_constant_return
        tables = {}
        for name, path in paths.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), SOURCE_SHA256[name])
            if name in {"HeroRecordCfg.lua", "GameSetting.lua", "ConditionCfg.lua", "GameLevelSetting.lua"}:
                tables[name] = plain(read_constant_return(name, path.read_bytes()))
        rows = [row for row in tables["HeroRecordCfg.lua"].values()
                if type(row) is dict and type(row.get("id")) is int]
        self.assertEqual(dict(ARCHIVE_HERO_IDS), {row["id"]: tuple(row["hero_id"]) for row in rows})
        self.assertEqual(len(rows), 63)
        for row in rows:
            self.assertTrue(all(type(row.get("heart_chain" + str(slot))) is str
                                and row["heart_chain" + str(slot)] for slot in range(1, 6)))
        condition_ids = tables["GameSetting.lua"]["heart_chain_unlock_condition"]["value"]
        self.assertEqual(condition_ids, [3001, 3002, 3003, 3004, 3005])
        for level, condition_id in enumerate(condition_ids, 1):
            condition = tables["ConditionCfg.lua"][str(condition_id)]
            self.assertEqual((condition["type"], condition["params"]), (1012, [level]))
        levels = tables["GameLevelSetting.lua"]
        self.assertEqual(tuple(sum(levels[str(i)]["hero_love_exp"] for i in range(1, level))
                               for level in range(1, 6)), MINIMUM_EXP)
        self.assertEqual(len(CURRENT_BUNDLE_SHA256), 64)


if __name__ == "__main__":
    unittest.main()
