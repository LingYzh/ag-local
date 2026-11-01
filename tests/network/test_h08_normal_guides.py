from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
for _path in (ROOT, Path(__file__).parent):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_role_collection_rpc import _SCHEMA_PATH
from v5_server.business import h08_normal_guides as normal_guides
from v5_server.business import h08_normal_guides_rules as rules
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.network.codec import Codec


_BUNDLE = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
_STATIC_ROOT = ROOT / "qa" / "h07" / "current-passport-followup-20261021-a"
_EVIDENCE = (
    ROOT / "qa" / "h08-raw-consumption-20261101" / "normal-guide"
    / "normal-guide-static-evidence.json"
)


class NormalGuideRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def test_pinned_ids_match_full_current_guidebasecfg(self):
        manifest = json.loads((_STATIC_ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["source_sha256"], _BUNDLE)
        assets = {row["name"]: row for row in manifest["assets"]}
        for name, expected in rules.SOURCE_SHA256.items():
            if name == "bundle":
                continue
            raw = (_STATIC_ROOT / f"{name}.bytes").read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), expected)
            self.assertEqual(assets[name]["sha256"], expected)

        evidence = json.loads(_EVIDENCE.read_text(encoding="utf-8"))
        configured = evidence["configuration"]
        self.assertEqual(configured["numeric_row_count"], 272)
        self.assertEqual(configured["all_count"], 272)
        self.assertTrue(configured["all_matches_numeric_rows"])
        self.assertEqual(configured["guide_ids"], sorted(rules.NORMAL_GUIDE_IDS))
        self.assertTrue(configured["known_sample_ids_present"]["70"])
        self.assertTrue(configured["known_sample_ids_present"]["101"])
        self.assertEqual(evidence["server_rules"]["rules_sha256"], normal_guides.RULES_SHA256)
        self.assertTrue(evidence["server_rules"]["guide_ids_match_full_config"])
        self.assertEqual(evidence["server_rules"]["provider_history_limit"], 4096)
        bypasses = evidence["guide_manager_client_bypasses"]["classification"]
        self.assertIn("client-originated analytics events", bypasses["sdk_telemetry"])
        self.assertIn("local guide scheduling state", bypasses["group_cooldown"])
        self.assertIn("does not replay SDK events", bypasses["server_behavior"])

    def test_actual_codec_confirms_12012_and_12013_result_only_contract(self):
        request = {"mod_guide_id": 101}
        request_body = self.codec.encode("p12_pb.cs_12012", request)
        self.assertEqual(self.codec.decode("p12_pb.cs_12012", request_body), request)
        response = {"result": 0}
        response_body = self.codec.encode("p12_pb.sc_12013", response)
        self.assertEqual(self.codec.decode("p12_pb.sc_12013", response_body), response)
        self.assertEqual([
            (field.name, field.number, field.type, field.label, field.ref)
            for field in self.codec.messages["p12_pb.cs_12012"]
        ], [("mod_guide_id", 1, "uint32", "required", None)])
        self.assertEqual([
            (field.name, field.number, field.type, field.label, field.ref)
            for field in self.codec.messages["p12_pb.sc_12013"]
        ], [("result", 1, "uint32", "required", None)])

        self.assertEqual(normal_guides.RPC_SPECS[12012], (
            "normal_guide_finish", "p12_pb.cs_12012", "p12_pb.sc_12013",
            {"mod_guide_id"}, set(),
        ))
        self.assertTrue(normal_guides.validate_response(12012, request, response))
        self.assertFalse(normal_guides.validate_response(
            12012, request, {"result": 0, "mod_guide_list": []},
        ))
        self.assertTrue(normal_guides.NO_TASK_EFFECT)
        self.assertTrue(normal_guides.RESULT_ONLY_RESPONSE)
        self.assertFalse(normal_guides.NOTIFY_PROVIDER)
        self.assertEqual(normal_guides.PROVIDER_COMMAND, 12011)

    def test_transaction_is_limited_to_configured_ids_and_empty_items(self):
        values = {12011: {"mod_guide_list": [900, 13]}}
        self.assertEqual(normal_guides.allowed_targets(values), {
            "normal_guide_finish": set(rules.NORMAL_GUIDE_IDS),
        })
        self.assertEqual(normal_guides.allowed_targets({}), {"normal_guide_finish": set()})
        self.assertEqual(normal_guides.allowed_targets({
            12011: {"mod_guide_list": [13, 13]},
        }), {"normal_guide_finish": set()})

        transaction = normal_guides.make_transaction(
            12012, {"mod_guide_id": 70}, 1_800_000_000,
        )
        self.assertEqual(transaction, {
            "kind": "normal_guide_finish",
            "target_id": 70,
            "items": [],
            "timestamp": 1_800_000_000,
            "request": {"mod_guide_id": 70},
        })
        normal_guides.validate_intent(transaction)
        for invalid_id in (0, True, 12012, 0xFFFFFFFF):
            with self.subTest(invalid_id=invalid_id):
                self.assertIsNone(normal_guides.make_transaction(
                    12012, {"mod_guide_id": invalid_id}, 1_800_000_000,
                ))
        self.assertIsNone(normal_guides.make_transaction(
            12012, {"mod_guide_id": 70, "extra": 1}, 1_800_000_000,
        ))
        malformed = dict(transaction, items=[{"id": 1, "num": 1}])
        with self.assertRaisesRegex(ValueError, "normal-guide-intent-invalid"):
            normal_guides.validate_intent(malformed)
        self.assertEqual(normal_guides.failure_response(12012, {}, 0), {"result": 2})


class NormalGuideProjectorTests(unittest.TestCase):
    def test_warm_and_cold_replay_append_only_to_12011(self):
        seed = {
            12011: {"mod_guide_list": [900, 13]},
            12111: {"mod_guide_list": [3001]},
            12009: {"user_level": 42},
        }
        own = {"hero_info_list": [{"hero_base_info": {"id": 1095}}]}
        balances = {1: 20}
        sources = {1: 15009}
        own_before, balances_before, sources_before = (
            deepcopy(own), deepcopy(balances), deepcopy(sources),
        )
        transactions = [
            normal_guides.make_transaction(12012, {"mod_guide_id": guide_id}, stamp)
            for guide_id, stamp in ((70, 1_800_000_000), (101, 1_800_000_001))
        ]

        warm = normal_guides.Projector(seed)
        self.assertEqual(warm.apply(transactions[0], own, seed, balances, sources), [])
        self.assertEqual(warm.apply(transactions[1], own, seed, balances, sources), [])
        render_seed = deepcopy(seed)
        previous_provider = render_seed[12011]
        previous_ids = previous_provider["mod_guide_list"]
        peer_provider = render_seed[12111]
        metadata_provider = render_seed[12009]
        seed_before = deepcopy(seed)
        internal_provider = warm._provider
        internal_ids = internal_provider["mod_guide_list"]
        rendered = warm.render_into(render_seed)
        self.assertIs(rendered, render_seed)
        self.assertEqual(rendered[12011], {"mod_guide_list": [900, 13, 70, 101]})
        self.assertIsNot(rendered[12011], previous_provider)
        self.assertIsNot(rendered[12011]["mod_guide_list"], previous_ids)
        self.assertEqual(previous_provider, {"mod_guide_list": [900, 13]})
        self.assertIs(warm._provider, internal_provider)
        self.assertIs(warm._provider["mod_guide_list"], internal_ids)
        self.assertEqual(warm._provider, {"mod_guide_list": [900, 13]})
        self.assertEqual(rendered[12111], seed[12111])
        self.assertEqual(rendered[12009], seed[12009])
        self.assertIs(rendered[12111], peer_provider)
        self.assertIs(rendered[12009], metadata_provider)
        self.assertEqual(seed, seed_before)
        self.assertEqual((own, balances, sources), (own_before, balances_before, sources_before))

        repeated = warm.render_into(deepcopy(seed))
        self.assertEqual(repeated, rendered)
        warm.apply(transactions[0], own, seed, balances, sources)
        self.assertEqual(warm.render_into(deepcopy(seed)), rendered)

        cold = normal_guides.Projector(seed)
        for transaction in transactions:
            self.assertEqual(cold.apply(transaction, own, seed, balances, sources), [])
        self.assertEqual(cold.render_into(deepcopy(seed)), rendered)

        replay_input = deepcopy(seed)
        replay_provider = replay_input[12011]
        replay_ids = replay_provider["mod_guide_list"]
        replay_peer = replay_input[12111]
        replay_metadata = replay_input[12009]
        replay_identity = id(replay_input)
        replayed = cold.replay_into(replay_input)
        self.assertEqual(id(replayed), replay_identity)
        self.assertIs(replayed, replay_input)
        self.assertEqual(replayed[12011], rendered[12011])
        self.assertIsNot(replayed[12011], replay_provider)
        self.assertIsNot(replayed[12011]["mod_guide_list"], replay_ids)
        self.assertEqual(replay_provider, {"mod_guide_list": [900, 13]})
        self.assertEqual(replayed[12111], seed[12111])
        self.assertEqual(replayed[12009], seed[12009])
        self.assertIs(replayed[12111], replay_peer)
        self.assertIs(replayed[12009], replay_metadata)

    def test_seed_completed_id_is_an_idempotent_noop(self):
        seed = {12011: {"mod_guide_list": [70, 900]}}
        transaction = normal_guides.make_transaction(
            12012, {"mod_guide_id": 70}, 1_800_000_000,
        )
        projector = normal_guides.Projector(seed)
        before = deepcopy(seed)
        self.assertEqual(projector.apply(transaction, {}, seed, {}, {}), [])
        self.assertEqual(projector._finished_ids, [])
        render_input = deepcopy(seed)
        old_provider = render_input[12011]
        rendered = projector.render_into(render_input)
        self.assertIs(rendered, render_input)
        self.assertIs(rendered[12011], old_provider)
        self.assertEqual(rendered, before)

    def test_4096_provider_limit_accepts_repeats_and_rejects_new_ids_atomically(self):
        full_ids = [70, *range(10_000, 13_000), *range(20_000, 21_095)]
        self.assertEqual(len(full_ids), 4096)
        self.assertEqual(len(set(full_ids)), 4096)
        full_seed = {12011: {"mod_guide_list": full_ids}}
        repeated = normal_guides.make_transaction(
            12012, {"mod_guide_id": 70}, 1_800_000_000,
        )
        full_projector = normal_guides.Projector(full_seed)
        self.assertEqual(full_projector.apply(repeated, {}, full_seed, {}, {}), [])
        self.assertEqual(full_projector._finished_ids, [])
        no_op_input = deepcopy(full_seed)
        self.assertIs(full_projector.render_into(no_op_input), no_op_input)
        self.assertEqual(no_op_input, full_seed)

        full_id_set = set(full_ids)
        new_id = next(guide_id for guide_id in rules.NORMAL_GUIDE_IDS
                      if guide_id not in full_id_set)
        new_transaction = normal_guides.make_transaction(
            12012, {"mod_guide_id": new_id}, 1_800_000_001,
        )
        with self.assertRaisesRegex(ValueError, "normal-guide-provider-list-limit"):
            full_projector.apply(new_transaction, {}, full_seed, {}, {})
        self.assertEqual(full_projector._finished_ids, [])
        no_op_input = deepcopy(full_seed)
        self.assertIs(full_projector.render_into(no_op_input), no_op_input)
        self.assertEqual(no_op_input, full_seed)

        near_limit = {
            12011: {"mod_guide_list": [*range(10_000, 13_000), *range(20_000, 21_095)]},
        }
        self.assertEqual(len(near_limit[12011]["mod_guide_list"]), 4095)
        warm = normal_guides.Projector(near_limit)
        accepted = normal_guides.make_transaction(
            12012, {"mod_guide_id": 101}, 1_800_000_000,
        )
        self.assertEqual(warm.apply(accepted, {}, near_limit, {}, {}), [])
        self.assertEqual(len(warm.render_into(deepcopy(near_limit))[12011]["mod_guide_list"]), 4096)
        with self.assertRaisesRegex(ValueError, "normal-guide-provider-list-limit"):
            warm.apply(new_transaction, {}, near_limit, {}, {})
        self.assertEqual(warm._finished_ids, [101])
        self.assertEqual(len(warm.render_into(deepcopy(near_limit))[12011]["mod_guide_list"]), 4096)


if __name__ == "__main__":
    unittest.main()
