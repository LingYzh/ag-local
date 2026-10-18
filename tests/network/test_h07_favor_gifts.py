from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business import h07_favor_gifts as rules


class FavorGiftRulesTests(unittest.TestCase):
    def test_batch_uses_exact_preference_values_caps_exp_and_accumulates_history(self):
        archive = {
            "archive_id": 1011,
            "exp": 980,
            "gift_list": [{"id": 50003, "num": 2}],
            "text_list": [1],
            "nested": {"preserved": True},
        }
        before = deepcopy(archive)

        result = rules.favor_gift(1011, archive, [
            {"id": 50003, "num": 3},  # preferred: 10 each
            {"id": 50002, "num": 2},  # other: 5 each
        ])

        self.assertEqual(result["exp"], 1000)
        self.assertEqual(result["gift_list"], [
            {"id": 50003, "num": 5},
            {"id": 50002, "num": 2},
        ])
        self.assertEqual(result["text_list"], [1])
        self.assertEqual(result["nested"], {"preserved": True})
        self.assertIsNot(result, archive)
        self.assertIsNot(result["nested"], archive["nested"])
        self.assertEqual(archive, before)

    def test_nonpreferred_value_and_string_key_map_are_supported(self):
        result = rules.favor_gift(1011, {"exp": 12, "gift_list": {"50002": 4}}, [
            {"id": 50002, "num": 3},
        ])
        self.assertEqual(result["exp"], 27)
        self.assertEqual(result["gift_list"], {"50002": 7})

    def test_wire_list_history_accepts_zero_counts_and_preserves_order(self):
        archive = {
            "archive_id": 1080,
            "exp": 0,
            "gift_list": [
                {"id": 50002, "num": 0},
                {"id": 50003, "num": 4},
            ],
        }

        result = rules.favor_gift(1080, archive, [{"id": 50002, "num": 1}])

        self.assertEqual(result["exp"], 5)
        self.assertEqual(result["gift_list"], [
            {"id": 50002, "num": 1},
            {"id": 50003, "num": 4},
        ])
        self.assertEqual(archive["gift_list"][0]["num"], 0)

    def test_owned_archive_defaults_are_canonical_wire_zeros_and_idempotent(self):
        existing = {
            "archive_id": 1011,
            "exp": 25,
            "gift_list": [{"id": 50003, "num": 2}],
            "selected_picture": {"type": 1, "id": 1011},
        }
        own = {
            "hero_info_list": [
                {"hero_base_info": {"id": 1184}, "unlock": 1},
                {"hero_base_info": {"id": 1053}, "unlock": 1},
                {"hero_base_info": {"id": 1080}, "unlock": 1},
                {"hero_base_info": {"id": 1068}, "unlock": 0},
                {"hero_base_info": {"id": 9999}, "unlock": 1},
            ],
            "archives": [existing],
        }
        existing_before = deepcopy(existing)

        rules.ensure_owned_archives(own)

        self.assertEqual(
            [row["archive_id"] for row in own["archives"]],
            [1011, 1053, 1080, 1084],
        )
        self.assertEqual(own["archives"][0], existing_before)
        self.assertEqual(own["archives"][1:], [
            {
                "archive_id": archive_id,
                "exp": 0,
                "gift_list": [],
                "text_list": [],
                "video_list": [],
                "selected_picture": {"type": 0, "id": 0},
                "hero_story_list": [],
                "super_heart_link_list": [],
            }
            for archive_id in (1053, 1080, 1084)
        ])
        self.assertNotIn("lv", own["archives"][1])
        first_projection = deepcopy(own)
        rules.ensure_owned_archives(own)
        self.assertEqual(own, first_projection)

    def test_hard_cap_rejects_full_archive_and_clamps_multi_item_batch(self):
        result = rules.favor_gift(1011, {"exp": 995}, [{"id": 50003, "num": 2}])
        self.assertEqual(result["exp"], 1000)
        with self.assertRaisesRegex(ValueError, "favor-gift-exp-at-cap"):
            rules.favor_gift(1011, {"exp": 1000}, [{"id": 50003, "num": 1}])

    def test_supported_numeric_metadata_and_digest_are_stable(self):
        self.assertEqual(len(rules.supported_archive_ids()), 63)
        self.assertEqual(len(rules.supported_item_ids()), 64)
        self.assertEqual(len(rules.SOURCE_SHA256), 10)
        self.assertTrue(all(len(value) == 64 for value in rules.SOURCE_SHA256.values()))
        canonical = json.dumps(
            rules._RULES_METADATA, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ).encode("ascii")
        self.assertEqual(rules.RULES_SHA256, hashlib.sha256(canonical).hexdigest())
        evidence = ROOT / "qa/h07/current-affection-gift-callsite-20261018-a/favor-gift-rules-metadata.json"
        metadata = json.loads(evidence.read_text(encoding="ascii"))
        self.assertEqual(metadata["rules_sha256"], rules.RULES_SHA256)
        self.assertEqual(metadata["source_sha256"], dict(rules.SOURCE_SHA256))
        self.assertEqual(metadata["numeric_rules"]["supported_item_ids"], list(rules.supported_item_ids()))
        self.assertEqual(metadata["numeric_rules"]["supported_archive_ids"], list(rules.supported_archive_ids()))

    def test_compiled_rules_match_the_pinned_numeric_assets(self):
        from tools.research.current_config_tables import plain, read_constant_return

        source_dir = ROOT / "qa/h07/current-affection-gift-callsite-20261018-a"
        cap_dir = ROOT / "qa/h07/current-affection-level-cap-20261018-a"
        paths = {name: source_dir / (name + ".lua.bytes") for name in (
            "ArchiveData", "GameLevelSetting", "GameSetting", "HeroAction",
            "HeroFileGiftPage", "HeroRecordCfg", "ItemCfg", "ItemConst", "HeroConst",
        )}
        paths["GameDisplayCfg"] = cap_dir / "GameDisplayCfg.lua.bytes"
        for name, path in paths.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), rules.SOURCE_SHA256[name + ".lua"])

        def read(name, path=None):
            raw = (path or paths[name]).read_bytes()
            return plain(read_constant_return(name + ".lua", raw))

        item_cfg = read("ItemCfg")
        actual_items = tuple(sorted(
            int(key) for key, row in item_cfg.items()
            if str(key).isdigit() and type(row) is dict
            and row.get("type") == 10 and row.get("sub_type") == 1
        ))
        self.assertEqual(actual_items, rules.supported_item_ids())

        records = read("HeroRecordCfg")
        actual_likes = {
            int(key): row["gift_like_id1"][0]
            for key, row in records.items()
            if str(key).isdigit() and type(row) is dict
            and type(row.get("gift_like_id1")) is list and len(row["gift_like_id1"]) == 1
        }
        self.assertEqual(actual_likes, dict(rules._LIKED_GIFT_BY_ARCHIVE))
        settings = read("GameSetting")
        self.assertEqual(settings["gift_value"]["value"], [10, 5])
        display = read("GameDisplayCfg", cap_dir / "GameDisplayCfg.lua.bytes")
        max_level = display["hero_love_level_max"]["value"][0]
        levels = read("GameLevelSetting")
        thresholds = [levels[str(level)]["hero_love_exp"] for level in range(1, max_level + 1)]
        self.assertEqual(max_level, 5)
        self.assertEqual(thresholds, [100, 200, 300, 400, 0])
        self.assertEqual(sum(thresholds), rules.MAX_FAVOR_EXP)

    def test_rejects_unsupported_archive_item_and_preference_mismatch(self):
        with self.assertRaisesRegex(ValueError, "favor-gift-unsupported-archive"):
            rules.favor_gift(9999, {"exp": 0}, [{"id": 50003, "num": 1}])
        with self.assertRaisesRegex(ValueError, "favor-gift-unsupported-item"):
            rules.favor_gift(1011, {"exp": 0}, [{"id": 50099, "num": 1}])
        with self.assertRaisesRegex(ValueError, "favor-gift-archive-invalid"):
            rules.favor_gift(1011, {"archive_id": 1012, "exp": 0}, [{"id": 50003, "num": 1}])

    def test_rejects_duplicate_empty_oversized_and_nonpositive_items(self):
        invalid_batches = [
            [],
            [{"id": 50003, "num": 1}, {"id": 50003, "num": 2}],
            [{"id": 50003, "num": 0}],
            [{"id": 50003, "num": True}],
            [{"id": 50003, "num": 1, "extra": 0}],
            [{"id": 50003, "num": 1}] * 33,
        ]
        for batch in invalid_batches:
            with self.subTest(batch_size=len(batch), batch=batch[:2]):
                with self.assertRaises(ValueError):
                    rules.favor_gift(1011, {"exp": 0}, batch)

    def test_rejects_invalid_exp_history_and_uint32_count_overflow(self):
        with self.assertRaisesRegex(ValueError, "favor-gift-archive-invalid"):
            rules.favor_gift(1011, {"exp": True}, [{"id": 50003, "num": 1}])
        with self.assertRaisesRegex(ValueError, "favor-gift-archive-invalid"):
            rules.favor_gift(1011, {"exp": 1001}, [{"id": 50003, "num": 1}])
        with self.assertRaisesRegex(ValueError, "favor-gift-archive-invalid"):
            rules.favor_gift(1011, {"exp": 0, "gift_list": [{"id": 50003, "num": 1},
                                                                 {"id": 50003, "num": 2}]},
                             [{"id": 50004, "num": 1}])
        with self.assertRaisesRegex(ValueError, "favor-gift-count-overflow"):
            rules.favor_gift(1011, {"exp": 0, "gift_list": [{"id": 50003, "num": 0xFFFFFFFF}]},
                             [{"id": 50003, "num": 1}])


if __name__ == "__main__":
    unittest.main()
