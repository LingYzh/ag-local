from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h08_draw_details_rules as draw_details
from v5_server.business import h08_draw_queries
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_NATIVE_UPS = {
    5030601: 1053,
    5030301: 1054,
    3000801: 1028,
    4080101: 1015,
    10002: 2590000,
    3200901: 1061,
}
_EXPECTED_S_UP_ITEMS = {
    5030601: 2055,
    5030301: 2056,
    3000801: 6007,
    4080101: 1033,
    3200901: 7030,
}


class H08DrawDetailsRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
        cls.codec = Codec(schema.read_bytes(), SCHEMA_SHA256)

    def test_builds_s_up_and_s_other_from_each_pool_order(self):
        for pool_id, selected_up in _NATIVE_UPS.items():
            candidates = h08_draw_queries._POOL_CANDIDATES[pool_id]
            values = draw_details.build_response_values(pool_id, selected_up, candidates)
            self.assertIsNotNone(values)
            details = values["pool_details"]
            if pool_id == 10002:
                self.assertNotIn("s_up_item", details)
                self.assertEqual(details["s_other_item"], [5006])
                self.assertEqual(details["a_other_item"], [5017, 5018])
                self.assertEqual(details["b_item"], [5019, 5020, 5021, 5022, 5023, 5024])
                self.assertEqual((details["s_up_probability"], details["a_up_probability"]), (0, 0))
                continue

            selected_item = _EXPECTED_S_UP_ITEMS[pool_id]
            self.assertEqual(details["s_up_item"], [selected_item])
            self.assertNotIn(selected_item, details["s_other_item"])
            self.assertEqual(
                len(details["s_up_item"]) + len(details["s_other_item"]),
                len(candidates),
            )
            self.assertEqual(details["a_other_item"], list(range(3001, 3021)))
            self.assertEqual(details["b_item"], [*range(5019, 5025), 4001, 4002])

    def test_10002_a_pair_and_s_other_follow_the_live_candidate(self):
        candidates = h08_draw_queries._POOL_CANDIDATES[10002]
        for index, selected_up in enumerate(candidates):
            values = draw_details.build_response_values(10002, selected_up, candidates)
            details = values["pool_details"]
            self.assertEqual(details["s_other_item"], [5001 + index])
            self.assertEqual(details["a_other_item"], [5007 + index * 2, 5008 + index * 2])
            self.assertNotIn("s_up_item", details)

    def test_zero_unknown_and_invalid_up_values_are_unavailable(self):
        candidates = h08_draw_queries._POOL_CANDIDATES[5030601]
        for pool_id, current_up, choices in (
            (5030601, 0, candidates),
            (5030601, 999999, candidates),
            (999999, 1053, candidates),
            (5030601, 1053, list(candidates)),
        ):
            self.assertIsNone(draw_details.build_response_values(pool_id, current_up, choices))

    def test_generated_item_lists_are_fresh_and_do_not_alias_inputs(self):
        candidates = h08_draw_queries._POOL_CANDIDATES[5030601]
        first = draw_details.build_response_values(5030601, 1053, candidates)
        second = draw_details.build_response_values(5030601, 1053, candidates)
        self.assertIsNot(first["pool_details"], second["pool_details"])
        self.assertIsNot(first["pool_details"]["s_other_item"], second["pool_details"]["s_other_item"])
        first["pool_details"]["s_other_item"].clear()
        self.assertEqual(len(second["pool_details"]["s_other_item"]), len(candidates) - 1)

    def test_native_body_verifier_requires_all_six_exact_codec_bodies(self):
        cases = []
        for pool_id in draw_details.POOL_IDS:
            candidates = h08_draw_queries._POOL_CANDIDATES[pool_id]
            values = draw_details.build_response_values(pool_id, _NATIVE_UPS[pool_id], candidates)
            body = self.codec.encode("p16_pb.sc_16019", values)
            cases.append((pool_id, _NATIVE_UPS[pool_id], candidates, body))

        report = draw_details.verify_native_exact_codec_bodies(self.codec, cases)
        self.assertEqual(tuple(row["pool_id"] for row in report), draw_details.POOL_IDS)
        self.assertTrue(all(row["exact_codec_body_match"] for row in report))
        self.assertEqual(report[4]["item_lists"]["s_up_item"], {"present": False})
        self.assertEqual(report[0]["probabilities"], {
            "s_up_probability": 55,
            "a_up_probability": 90,
        })

        with self.assertRaisesRegex(ValueError, "draw-details-native-cases-incomplete"):
            draw_details.verify_native_exact_codec_bodies(self.codec, cases[:-1])
        bad_cases = list(cases)
        pool_id, current_up, candidates, body = bad_cases[0]
        bad_cases[0] = (pool_id, current_up, candidates, body + b"\x00")
        with self.assertRaises(ValueError):
            draw_details.verify_native_exact_codec_bodies(self.codec, bad_cases)


if __name__ == "__main__":
    unittest.main()
