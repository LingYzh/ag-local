from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from v5_server.business import h08_item_grant_rules as item_rules
from v5_server.business import h08_item_grants as item_grants
from v5_server.business import h09_rogueteam_point_rules as rules


_FIRST = 110101
_NINTH = 110109
_LAST = 110160
_ALL_IDS = list(range(_FIRST, _LAST + 1))
_NOW = 1_800_000_000
_PROFILE_ITEM_IDS = (2916, 8015, 9011, 2200011)


def _own():
    return {
        "hero_info_list": [],
        "piece_list": [],
        "proposal_list": [],
        "archives": [],
        "favorites": [],
    }


def _values():
    return {
        15009: {"currency_list": [
            {"id": 1, "num": 0, "time_valid": 0},
            {"id": 2, "num": 0, "time_valid": 0},
        ]},
        17009: {"material_list": [
            {"id": item_id, "num": 0}
            for item_id in (40104, 40603, 91001, 91002, 91003)
        ]},
        32009: {
            "sign": "",
            "heroes": [],
            "poster_girl": 0,
            "icon": 0,
            "icon_list": [],
            "icon_frame": 0,
            "icon_frame_list": [],
            "sticker_background": 0,
            "all_sticker_list": [],
            "all_background_list": [],
            "poster_background_list": [],
            "poster_background_id": 0,
            "likes": 0,
            "tag_info_list": [],
            "information_background_list": [],
            "information_background_id": 0,
            "chat_bubble": 0,
            "all_foreground_list": [],
            "chat_bubble_list": [],
            "table_setting": {
                "pattern_id": 0,
                "pattern_scope": 0,
                "switch_frequency": 0,
                "entry_time": 0,
            },
        },
    }


class RogueTeamPointRulesTests(unittest.TestCase):
    def test_content_hashes_cover_all_rows_routes_semantics_and_file_pin(self):
        contract_path = (Path(__file__).resolve().parents[2]
                         / "qa/resume-20261113/rogue-rewards-point-contract.json")
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        file_sha = sha256(Path(rules.__file__).read_bytes()).hexdigest()

        self.assertEqual(
            rules.DATA_SHA256,
            rules._canonical_sha256(rules._data_document()),
        )
        self.assertEqual(
            rules.RULES_SHA256,
            rules._canonical_sha256(rules.RULES_DOCUMENT),
        )
        self.assertEqual(contract["data_sha256"], rules.DATA_SHA256)
        self.assertEqual(contract["rules_sha256"], rules.RULES_SHA256)
        self.assertEqual(contract["rules_module_file_sha256"], file_sha)
        self.assertEqual(rules.PERMANENT_RECEIPT_IDENTITY,
                         ("save_uuid", "activity_id", "reward_id"))
        self.assertEqual(
            rules.RULES_DOCUMENT["permanent_identity"]["upstream_reference_key_fields"],
            ["uid", "activity_id", "reward_id"],
        )
        self.assertEqual(rules.RULES_DOCUMENT["source_pins"], rules.SOURCE_SHA256)
        self.assertEqual(
            rules.RULES_DOCUMENT["claimed_flag_union"]["known_legacy_full_reward_ids"],
            list(range(_FIRST, _NINTH + 1)),
        )
        self.assertEqual(len(rules.POINT_REWARDS), 60)
        self.assertEqual(len(rules.REWARD_ROUTES), 11)

    def test_first_tier_boundary_uses_held_item_70_without_consuming_it(self):
        request = [_FIRST]
        before = deepcopy(request)
        result = rules.preview_claim([], request, 35)
        self.assertEqual(request, before)
        self.assertEqual(result, {
            "claimed_ids": [_FIRST],
            "permanent_ids": [_FIRST],
            "reward_list": [{"id": 2, "num": 60000}],
        })
        with self.assertRaisesRegex(ValueError, "insufficient-point-item"):
            rules.preview_claim([], [_FIRST], 34)

    def test_full_sixty_tier_batch_at_2100_aggregates_exact_real_rewards(self):
        result = rules.preview_claim([], _ALL_IDS, 2100)
        self.assertEqual(result["claimed_ids"], _ALL_IDS)
        self.assertEqual(result["permanent_ids"], _ALL_IDS)
        self.assertEqual(result["reward_list"], [
            {"id": 1, "num": 3000},
            {"id": 2, "num": 900000},
            {"id": 2916, "num": 1},
            {"id": 8015, "num": 1},
            {"id": 9011, "num": 1},
            {"id": 40104, "num": 105},
            {"id": 40603, "num": 320},
            {"id": 91001, "num": 1},
            {"id": 91002, "num": 1},
            {"id": 91003, "num": 1},
            {"id": 2200011, "num": 1},
        ])
        # One balance qualifies every tier; the preview does not subtract it per row.
        self.assertEqual(rules.POINT_REWARDS[_LAST][0], 2100)

    def test_legacy_first_nine_full_ids_reject_without_receipt_index(self):
        legacy_claims = list(range(_FIRST, _NINTH + 1))
        before = deepcopy(legacy_claims)
        with self.assertRaisesRegex(ValueError, "already-claimed"):
            rules.preview_claim(legacy_claims, [_NINTH], 2100, indexed_ids=())
        self.assertEqual(legacy_claims, before)

    def test_claimed_or_indexed_duplicate_rejects_the_whole_mixed_batch(self):
        for kwargs in (
            {"claimed_ids": [_FIRST], "indexed_ids": []},
            {"claimed_ids": [], "indexed_ids": [_FIRST]},
        ):
            before = deepcopy(kwargs)
            with self.subTest(source=kwargs):
                with self.assertRaisesRegex(ValueError, "already-claimed"):
                    rules.preview_claim(
                        kwargs["claimed_ids"], [_FIRST, _FIRST + 1], 2100,
                        indexed_ids=kwargs["indexed_ids"],
                    )
                self.assertEqual(kwargs, before)

    def test_invalid_ash_unknown_short_and_duplicate_request_ids_reject(self):
        for request in (
            [_FIRST, 32120101],  # Ash activity point reward.
            [_FIRST, 999999],
            [9], [1], [60],
            [_FIRST, _FIRST],
            [True],
        ):
            with self.subTest(request=request):
                before = deepcopy(request)
                with self.assertRaises(ValueError):
                    rules.preview_claim([], request, 2100)
                self.assertEqual(request, before)

    def test_id_directories_reject_bad_values_duplicates_and_overflow_length(self):
        invalid_directories = (
            [9], [1], [60], [True], [_FIRST, _FIRST],
            _ALL_IDS + [_FIRST], "not-a-directory",
        )
        for invalid in invalid_directories:
            with self.subTest(invalid=invalid if len(str(invalid)) < 80 else "large"):
                with self.assertRaises(ValueError):
                    rules.preview_claim(invalid, [_FIRST + 1], 2100)
                with self.assertRaises(ValueError):
                    rules.preview_claim([], [_FIRST + 1], 2100, indexed_ids=invalid)

    def test_point_balance_is_strict_int_in_int32_range(self):
        for balance in (True, False, -1, 0x80000000, 35.0, "35"):
            with self.subTest(balance=balance):
                with self.assertRaisesRegex(ValueError, "point-balance-invalid"):
                    rules.preview_claim([], [_FIRST], balance)
        self.assertEqual(
            rules.preview_claim([], [_FIRST], 0x7fffffff)["permanent_ids"],
            [_FIRST],
        )

    def test_result_is_deepcopied_and_never_mutates_inputs(self):
        claimed = [_FIRST]
        indexed = [_FIRST + 1]
        request = [_FIRST + 2]
        before = deepcopy((claimed, indexed, request))
        first = rules.preview_claim(claimed, request, 2100, indexed_ids=indexed)
        first["claimed_ids"].clear()
        first["permanent_ids"].append(_LAST)
        first["reward_list"][0]["num"] = 0
        second = rules.preview_claim(claimed, request, 2100, indexed_ids=indexed)
        self.assertEqual((claimed, indexed, request), before)
        self.assertEqual(second["claimed_ids"], [_FIRST, _FIRST + 1, _FIRST + 2])
        self.assertEqual(second["permanent_ids"], [_FIRST + 2])
        self.assertGreater(second["reward_list"][0]["num"], 0)

    def test_all_eleven_rewards_match_existing_wallet_or_32009_grant_routes(self):
        reward_item_ids = (1, 2, 2916, 8015, 9011, 40104, 40603,
                           91001, 91002, 91003, 2200011)
        for item_id in reward_item_ids:
            with self.subTest(item_id=item_id):
                self.assertIn(item_id, item_rules.ITEM_RULES)
                self.assertIn(item_id, rules.REWARD_ROUTES)
        self.assertEqual(item_rules.ITEM_RULES[2200011]["source_table"], "ItemCfg2")
        self.assertEqual(item_rules.ITEM_RULES[2200011]["type"], 11)
        self.assertEqual(rules.REWARD_ROUTES[2200011][3:5], (32009, "icon_list"))
        self.assertEqual(rules.REWARD_ROUTES[2916][3:5], (32009, "icon_frame_list"))
        self.assertEqual(rules.REWARD_ROUTES[8015][3:5], (32009, "information_background_list"))
        self.assertEqual(rules.REWARD_ROUTES[9011][3:5], (32009, "chat_bubble_list"))

        rewards = [{"id": item_id, "num": 1} for item_id in reward_item_ids]
        own, values = _own(), _values()
        before_own, before_values, before_rewards = deepcopy((own, values, rewards))
        granted = item_grants.grant_rewards(own, values, rewards, _NOW)
        self.assertEqual((own, values, rewards), (before_own, before_values, before_rewards))
        self.assertEqual(granted.wallet_sources, {
            1: 15009, 2: 15009, 40104: 17009, 40603: 17009,
            91001: 17009, 91002: 17009, 91003: 17009,
        })
        self.assertFalse(set(_PROFILE_ITEM_IDS).intersection(granted.wallet_rewards))
        profile = granted.provider_updates[32009]
        self.assertEqual([row["id"] for row in profile["icon_list"]], [2200011])
        self.assertEqual([row["id"] for row in profile["icon_frame_list"]], [2916])
        self.assertEqual([row["id"] for row in profile["information_background_list"]], [8015])
        self.assertEqual([row["id"] for row in profile["chat_bubble_list"]], [9011])

        from v5_server.business.h06_session import SCHEMA_SHA256
        from v5_server.network.codec import Codec

        schema_path = (Path(__file__).resolve().parents[2]
                       / "v5_server/artifacts/app307-resource321-static/schema.json")
        codec = Codec(schema_path.read_bytes(), SCHEMA_SHA256)
        decoded = codec.decode("p32_pb.sc_32009", codec.encode("p32_pb.sc_32009", profile))
        for field in ("icon_list", "icon_frame_list", "information_background_list", "chat_bubble_list"):
            self.assertEqual(decoded[field], profile[field])


if __name__ == "__main__":
    unittest.main()
