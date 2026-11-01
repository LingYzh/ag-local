from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, ROOT / "tests" / "network"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
from v5_server.business import h08_letter_read_marks as marks
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


class LetterReadMarksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reuse the repository's frozen protocol schema fixture without
        # importing or starting a client.
        from test_h07_role_collection_rpc import _SCHEMA_PATH
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def setUp(self):
        self.values = {
            30017: {"letter_list": [
                {"id": 100, "is_viewed": True, "title": "a", "send_time": 123},
                {"id": 101, "is_viewed": False, "title": "b", "send_time": 456},
            ], "opaque_metadata": {"kept": True}},
        }
        self.transaction = marks.make_transaction(30018, {"id": 100}, 777)

    def test_rpc_request_and_result_only_reply_round_trip_frozen_schema(self):
        request_bytes = self.codec.encode("p30_pb.cs_30018", {"id": 100})
        self.assertEqual(self.codec.decode("p30_pb.cs_30018", request_bytes), {"id": 100})
        response_bytes = self.codec.encode("p30_pb.sc_30019", {"result": 0})
        self.assertEqual(self.codec.decode("p30_pb.sc_30019", response_bytes), {"result": 0})
        self.assertTrue(marks.validate_response(30018, {"id": 100}, {"result": 0}))
        self.assertFalse(marks.validate_response(30018, {"id": 100},
                                                 {"result": 0, "item_list": []}))
        self.assertEqual(marks.failure_response(30018, {"id": 100}, 0), {"result": 2})

    def test_frozen_letter_data_cache_and_initialization_use_true_viewed_state(self):
        trace_path = (ROOT / "qa" / "h08-offline-completion-20261028" / "progression"
                      / "contract-assets" / "LetterData.lua.traces.json")
        trace_bytes = trace_path.read_bytes()
        self.assertEqual(sha256(trace_bytes).hexdigest(),
                         marks.RULES_DOCUMENT["source"]["LetterData_trace_sha256"])
        traces = json.loads(trace_bytes.decode("utf-8"))
        by_prototype = {trace["prototype"]: trace for trace in traces}

        def instruction(prototype, pc):
            return next(row for row in by_prototype[prototype]["instructions"]
                        if row["pc"] == pc)

        cache_value = instruction(5, 6)
        cache_store = instruction(5, 7)
        self.assertEqual((cache_value["opcode"], cache_value["d"]), ("KPRI", 2))
        self.assertEqual((cache_store["opcode"], cache_store["literal"]),
                         ("TSETS", "isViewed"))

        init_read = instruction(1, 20)
        init_store = instruction(1, 21)
        self.assertEqual((init_read["opcode"], init_read["literal"]),
                         ("TGETS", "is_viewed"))
        self.assertEqual((init_store["opcode"], init_store["literal"]),
                         ("TSETS", "isViewed"))
        self.assertEqual(init_read["a"], init_store["a"])

    def test_mark_one_initialized_letter_without_costs_or_unrelated_mutation(self):
        original = deepcopy(self.values)
        own = {"hero_info_list": [{"unlock": 1}]}
        balances, sources = {2: 55}, {2: 15009}
        projector = marks.Projector(self.values)
        self.assertEqual(projector.apply(self.transaction, own, self.values, balances, sources), [])

        rendered = projector.render_into(deepcopy(self.values))
        expected = deepcopy(original)
        expected[30017]["letter_list"][0]["is_viewed"] = True
        self.assertEqual(rendered, expected)
        self.assertEqual(self.values, original)
        self.assertEqual((own, balances, sources),
                         ({"hero_info_list": [{"unlock": 1}]}, {2: 55}, {2: 15009}))
        self.assertEqual(marks.Projector.PROVIDER_COMMAND, 30017)

    def test_repeat_true_is_successful_idempotent_noop(self):
        values = deepcopy(self.values)
        values[30017]["letter_list"][0]["is_viewed"] = True
        projector = marks.Projector(values)
        before = deepcopy(values)
        self.assertEqual(projector.apply(self.transaction, {}, values, {}, {}), [])
        self.assertEqual(projector.render_into(deepcopy(before)), before)
        self.assertEqual(values, before)

    def test_cold_replay_and_later_provider_fields_are_preserved(self):
        seed = deepcopy(self.values)
        projector = marks.Projector(seed)
        projector.apply(self.transaction, {}, seed, {}, {})
        committed_intent = deepcopy(self.transaction)
        marks.validate_transaction(committed_intent)

        cold = marks.Projector(seed)
        cold.apply(committed_intent, {}, seed, {}, {})
        current = deepcopy(seed)
        current[30017]["letter_list"][0]["title"] = "updated by a later provider"
        current[30017]["opaque_metadata"]["kept"] = "new"
        current[30017]["letter_list"].append(
            {"id": 102, "is_viewed": True, "title": "later letter"})
        rendered = cold.render_into(current)
        self.assertTrue(rendered[30017]["letter_list"][0]["is_viewed"])
        self.assertEqual(rendered[30017]["letter_list"][0]["title"],
                         "updated by a later provider")
        self.assertEqual(rendered[30017]["letter_list"][1], seed[30017]["letter_list"][1])
        self.assertEqual(rendered[30017]["letter_list"][2]["id"], 102)
        self.assertEqual(rendered[30017]["opaque_metadata"]["kept"], "new")

    def test_partial_cold_render_uses_cached_initialized_provider(self):
        projector = marks.Projector(self.values)
        projector.apply(self.transaction, {}, self.values, {}, {})
        self.assertEqual(projector.render_into({}), {
            30017: {
                "letter_list": [
                    {"id": 100, "is_viewed": True, "title": "a", "send_time": 123},
                    {"id": 101, "is_viewed": False, "title": "b", "send_time": 456},
                ],
                "opaque_metadata": {"kept": True},
            },
        })

    def test_unknown_id_and_invalid_source_rows_reject_without_write(self):
        projector = marks.Projector(self.values)
        before_projector = deepcopy(projector.__dict__)
        before_values = deepcopy(self.values)
        unknown = marks.make_transaction(30018, {"id": 999}, 777)
        with self.assertRaisesRegex(ValueError, "letter-not-initialized"):
            projector.apply(unknown, {}, self.values, {}, {})
        self.assertEqual(projector.__dict__, before_projector)
        self.assertEqual(self.values, before_values)

        for mutation in (
            lambda rows: rows.append(deepcopy(rows[0])),
            lambda rows: rows[0].update(is_viewed=1),
        ):
            bad_values = deepcopy(self.values)
            mutation(bad_values[30017]["letter_list"])
            self.assertEqual(marks.allowed_targets(bad_values), {"letter_read_mark": set()})
            with self.assertRaises(ValueError):
                projector.apply(self.transaction, {}, bad_values, {}, {})
            self.assertEqual(projector.__dict__, before_projector)

    def test_request_and_intent_shapes_are_strict(self):
        for command, request, now in (
            (True, {"id": 100}, 777),
            (30018, {"id": True}, 777),
            (30018, {"id": 0}, 777),
            (30018, {"id": 100, "extra": 1}, 777),
            (30018, {"id": 100}, True),
            (30018, {"id": 100}, 2**32),
        ):
            self.assertIsNone(marks.make_transaction(command, request, now))
        for key, value in (
            ("items", [{"id": 2, "num": 1}]),
            ("request", {"id": 101}),
            ("request", {"id": True}),
            ("request", {"id": 100.0}),
            ("target_id", True),
            ("timestamp", 0),
        ):
            with self.assertRaises(ValueError):
                marks.validate_intent(dict(self.transaction, **{key: value}))

    def test_wallet_alias_rejected_without_projector_mutation(self):
        projector = marks.Projector(self.values)
        before = deepcopy(projector.__dict__)
        wallet = {2: 55}
        with self.assertRaisesRegex(ValueError, "letter-read-wallet-invalid"):
            projector.apply(self.transaction, {}, self.values, wallet, wallet)
        self.assertEqual(projector.__dict__, before)
        self.assertEqual(wallet, {2: 55})


if __name__ == "__main__":
    unittest.main()
