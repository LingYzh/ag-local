from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from v5_server.business import h07_chips as chips
from v5_server.business import h07_chips_rules as chip_rules
from v5_server.business import h07_formations as formations
from v5_server.business import h07_gear_rpc as gear
from v5_server.business import h07_initialization as initialization
from v5_server.business import h07_mimir_plans as plans
from v5_server.business import h08_achievement as achievement
from v5_server.business import h08_achievement_rules as achievement_rules
from v5_server.business import h08_battle_player as battle_player
from v5_server.business import h09_receipts
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business.h09_sqlite_store import (
    SQLiteStateStore, canonical, import_validated_legacy,
)
from v5_server.business.h09_state_codec import StateCodec, schema_fingerprint
from v5_server.business.h09_state_parts import ROLE_FIELDS, StateParts
from v5_server.business.h07_task_rewards import TaskProjector
from v5_server.network.codec import Codec, CodecError


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
NOW = 1_800_000_000
BINDING = {
    "session_config_sha256": "1" * 64,
    "seed_sha256": "2" * 64,
    "content_config_sha256": "3" * 64,
}


def provider(*, kernels=(1,), secondary=(101, 102, 103), proposals=None):
    return {
        "unlock_kernel_chip": list(kernels),
        "unlock_secondary_chip": list(secondary),
        "unlock_hero_chip": [],
        "unlock_reviser_chip": [],
        "hero_chip_state": [],
        "proposals": [] if proposals is None else deepcopy(proposals),
    }


def values(*, kernels=(1,), secondary=(101, 102, 103), proposals=None,
           loadouts=None, fresh=False, heroes=None):
    result = {
        50001: provider(kernels=kernels, secondary=secondary, proposals=proposals),
        12009: {"user_level": 100},
        14009: {"hero_info_list": [] if heroes is None else deepcopy(heroes)},
        15009: {"currency_list": [{"id": 47, "num": 10000}]},
    }
    if loadouts is not None:
        result[chips.MIMIR_PRIVATE_KEY] = deepcopy(loadouts)
    if fresh:
        result[0] = {"fresh_policy_version": 10}
    return result


def transaction(command, request):
    result = chips.make_transaction(command, request, NOW)
    if result is None:
        raise AssertionError(f"invalid test request for {command}: {request!r}")
    return result


class MimirCodecExtensionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_raw = SCHEMA_PATH.read_bytes()
        if sha256(cls.schema_raw).hexdigest() != SCHEMA_SHA256:
            raise AssertionError("pinned schema digest mismatch")

    def test_only_controlled_codec_clone_accepts_the_four_fixed_messages(self):
        standard = Codec(self.schema_raw, SCHEMA_SHA256)
        self.assertNotIn("p50_pb.cs_50006", standard.messages)
        with self.assertRaises(CodecError):
            standard.encode("p50_pb.cs_50006", {"kernel_id": 1, "secondary_id": 101, "oper": 1})

        with patch.object(initialization, "_CURRENT_CODEC", None):
            extended = initialization._load_current_codec(self.schema_raw)
        self.assertIs(type(extended), Codec)
        self.assertEqual(extended.schema_sha256, SCHEMA_SHA256)
        self.assertIsNot(extended, standard)
        self.assertNotIn("p50_pb.cs_50006", standard.messages)

        request = {"kernel_id": 2, "secondary_id": 113, "oper": 1}
        payload = extended.encode("p50_pb.cs_50006", request)
        self.assertEqual(extended.decode("p50_pb.cs_50006", payload), request)
        with self.assertRaisesRegex(CodecError, "required field absent"):
            extended.decode("p50_pb.cs_50006", b"")
        with self.assertRaisesRegex(CodecError, "unknown field"):
            extended.decode("p50_pb.cs_50006", payload + b"\x20\x01")
        self.assertEqual(extended.decode("p50_pb.sc_50007", extended.encode(
            "p50_pb.sc_50007", {"result": 0}),), {"result": 0})
        self.assertEqual(extended.decode("p50_pb.cs_50016", extended.encode(
            "p50_pb.cs_50016", {"kernel_id": 1}),), {"kernel_id": 1})
        self.assertEqual(extended.decode("p50_pb.sc_50017", extended.encode(
            "p50_pb.sc_50017", {"result": 0}),), {"result": 0})

    def test_existing_extension_collision_fails_closed(self):
        raw = json.dumps({"messages": [{"name": "p50_pb.cs_50006", "fields": [{
            "name": "other", "number": 1, "type": "uint32", "label": "required", "ref": None,
        }]}]}, sort_keys=True, separators=(",", ":")).encode("ascii")
        codec = Codec(raw, sha256(raw).hexdigest())
        with self.assertRaisesRegex(CodecError, "collision"):
            chips.apply_codec_extensions(codec)

    def test_fixed_extension_descriptors_are_bound_into_rules_hash(self):
        expected = sha256(json.dumps(
            chip_rules.RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")).hexdigest()
        self.assertEqual(chips.RULES_SHA256, expected)
        self.assertEqual(set(chips.CODEC_EXTENSIONS), {
            "p50_pb.cs_50006", "p50_pb.sc_50007", "p50_pb.cs_50016", "p50_pb.sc_50017",
        })
        self.assertIn("APC-5.03-compatibility-implementation",
                      chip_rules.POLICY["mimir_manage_evidence"])


class MimirProjectorTests(unittest.TestCase):
    def test_attach_detach_clear_and_repeat_requests_are_idempotent_and_cost_free(self):
        state = values(loadouts={1: []})
        projector = chips.Projector(state)
        balances, sources = {47: 88}, {47: 15009}

        attach = transaction(50006, {"kernel_id": 1, "secondary_id": 101, "oper": 1})
        projector.apply(attach, state[14009], state, balances, sources)
        self.assertEqual(projector._mimir_loadouts, {1: [101]})
        once = (deepcopy(projector._provider), deepcopy(projector._mimir_loadouts))
        projector.apply(attach, state[14009], state, balances, sources)
        self.assertEqual((projector._provider, projector._mimir_loadouts), once)

        absent_detach = transaction(50006, {"kernel_id": 1, "secondary_id": 102, "oper": 2})
        projector.apply(absent_detach, state[14009], state, balances, sources)
        self.assertEqual(projector._mimir_loadouts, {1: [101]})
        detach = transaction(50006, {"kernel_id": 1, "secondary_id": 101, "oper": 2})
        projector.apply(detach, state[14009], state, balances, sources)
        self.assertEqual(projector._mimir_loadouts, {1: []})
        projector.apply(detach, state[14009], state, balances, sources)

        clear = transaction(50016, {"kernel_id": 1})
        projector.apply(clear, state[14009], state, balances, sources)
        projector.apply(clear, state[14009], state, balances, sources)
        self.assertEqual(projector._mimir_loadouts, {1: []})
        self.assertEqual((balances, sources), ({47: 88}, {47: 15009}))

    def test_unknown_legacy_state_requires_explicit_clear_or_full_plan_apply(self):
        state = values()
        projector = chips.Projector(state)
        attach = transaction(50006, {"kernel_id": 1, "secondary_id": 101, "oper": 1})
        before = (deepcopy(projector._provider), deepcopy(projector._mimir_loadouts))
        with self.assertRaisesRegex(ValueError, "unknown-clear-first"):
            projector.apply(attach, state[14009], state, {}, {})
        self.assertEqual((projector._provider, projector._mimir_loadouts), before)

        clear = transaction(50016, {"kernel_id": 1})
        projector.apply(clear, state[14009], state, {}, {})
        self.assertEqual(projector._mimir_loadouts, {1: []})
        projector.apply(attach, state[14009], state, {}, {})
        self.assertEqual(projector._mimir_loadouts, {1: [101]})

        plan_state = values(proposals=[{"id": 7, "name": "saved", "secondary": [101, 102]}])
        plan_projector = chips.Projector(plan_state)
        apply = transaction(50014, {"kernel_chip_id": 1, "proposal_id": 7})
        plan_projector.apply(apply, plan_state[14009], plan_state, {}, {})
        self.assertEqual(plan_projector._mimir_loadouts, {1: [101, 102]})

    def test_owned_kernel_secondary_capacity_exclusion_and_whole_request_validation(self):
        state = values(loadouts={1: [101, 102]})
        projector = chips.Projector(state)
        before = (deepcopy(projector._provider), deepcopy(projector._mimir_loadouts))
        attach = transaction(50006, {"kernel_id": 1, "secondary_id": 103, "oper": 1})
        with self.assertRaisesRegex(ValueError, "mimir-secondary-invalid"):
            projector.apply(attach, state[14009], state, {}, {})
        self.assertEqual((projector._provider, projector._mimir_loadouts), before)

        unowned_state = values(loadouts={1: []}, secondary=(101,))
        with self.assertRaisesRegex(ValueError, "secondary-unowned"):
            chips.Projector(unowned_state).apply(
                transaction(50006, {"kernel_id": 1, "secondary_id": 102, "oper": 1}),
                unowned_state[14009], unowned_state, {}, {},
            )
        self.assertIsNone(chips.make_transaction(
            50006, {"kernel_id": 1, "secondary_id": 101, "oper": 3}, NOW,
        ))

        # Current type-2 rows have spec_char=0. Simulate a future reviewed
        # nonzero row to prove the shared exclusion check is fail-closed.
        altered = deepcopy(chip_rules.CHIPS[101])
        other = deepcopy(chip_rules.CHIPS[102])
        altered = (altered[0], 9001, *altered[2:])
        other = (other[0], 9001, *other[2:])
        with patch.dict(chip_rules.CHIPS, {101: altered, 102: other}):
            with self.assertRaisesRegex(ValueError, "mutually-exclusive"):
                chips._validate_mimir_secondary([101, 102], state[50001], require_owned=True)

    def test_newly_acquired_kernel_is_known_empty_but_repeat_unlock_does_not_guess(self):
        state = values(kernels=(), loadouts={})
        projector = chips.Projector(state)
        tx = transaction(50002, {"id": 1})
        projector.apply(tx, state[14009], state, {}, {})
        self.assertEqual(projector._provider["unlock_kernel_chip"], [1])
        self.assertEqual(projector._mimir_loadouts, {1: []})

        legacy = chips.Projector(values(loadouts={}))
        duplicate = transaction(50002, {"id": 1})
        legacy.apply(duplicate, state[14009], state, {}, {})
        self.assertEqual(legacy._mimir_loadouts, {})

    def test_shared_50001_projectors_merge_only_owned_fields(self):
        state = values(loadouts={1: []})
        chip_projector = chips.Projector(state)
        plan_projector = plans.Projector(state)
        save = plans.make_transaction(50008, {
            "id": 4, "name": "two", "secondary": [101, 102],
        }, NOW)
        plan_projector.apply(save, state[14009], state, {}, {})
        chip_projector.apply(
            transaction(50006, {"kernel_id": 1, "secondary_id": 101, "oper": 1}),
            state[14009], state, {}, {},
        )
        rendered = plan_projector.render_into(chip_projector.render_into({50001: state[50001]}))
        self.assertEqual(rendered[50001]["unlock_kernel_chip"], [1])
        self.assertEqual(rendered[50001]["proposals"], [{
            "id": 4, "name": "two", "secondary": [101, 102],
        }])
        replay = {}
        chip_projector.replay_into(replay)
        plan_projector.replay_into(replay)
        self.assertEqual(replay[50001]["unlock_secondary_chip"], [101, 102, 103])
        self.assertEqual(replay[50001]["proposals"][0]["id"], 4)
        self.assertEqual(replay[chips.MIMIR_PRIVATE_KEY], {1: [101]})
        self.assertEqual((chips.REPLAY_KEY, plans.REPLAY_KEY), (
            (50001, "chips"), (50001, "mimir_plans"),
        ))

    def test_formation_and_battle_projection_match_known_selected_kernel(self):
        hero_id = next(config[1] for config in chip_rules.CHIPS.values() if config[0] == 3)
        state = values(loadouts={1: [101]}, heroes=[{
            "unlock": 1, "hero_base_info": {"id": hero_id},
        }])
        team = {
            "team_index": 0,
            "hero_list": [{"hero_id": hero_id, "hero_type": 1}],
            "cooperate_unique_skill_id": 0,
            "mimir_info": {"mimir_id": 1, "chip_list": [101], "hero_id": 0,
                           "hero_chip_list": []},
        }
        normalized = formations._normalize_team(team)
        self.assertIsNotNone(normalized)
        formations._validate_ownership({"cont_team": {"teams": [normalized]}}, state[14009], state)
        common = {
            "cooperate_unique_skill_id": 0,
            "cooperate_unique_skill_level": 0,
            "mimir_info": [{"mimir_id": 1, "chip_list": [101], "hero_id": 0,
                            "hero_chip_list": []}],
        }
        battle_player._validate_loadout(common, [hero_id], state, state[14009])

        state[chips.MIMIR_PRIVATE_KEY] = {1: [102]}
        with self.assertRaisesRegex(ValueError, "loadout-mismatch"):
            formations._validate_ownership({"cont_team": {"teams": [normalized]}}, state[14009], state)
        with self.assertRaisesRegex(battle_player.BattlePlayerError, "loadout-mismatch"):
            battle_player._validate_loadout(common, [hero_id], state, state[14009])

    def test_fresh_only_initializes_owned_kernels_and_legacy_projector_remains_unknown(self):
        fresh = chips.Projector(values(kernels=(1, 2), fresh=True))
        self.assertEqual(fresh._mimir_loadouts, {1: [], 2: []})
        seed = values(kernels=(1, 2))
        self.assertEqual(chips.Projector(seed)._mimir_loadouts, {})

        legacy = chips.Projector.__new__(chips.Projector)
        legacy._provider = deepcopy(seed[50001])
        old_projector = SimpleNamespace(_provider=deepcopy(seed[50001]))
        plan = SimpleNamespace(
            _seed={"records": [{"command": 50001, "values": seed[50001]}],
                   "initialization_policy_sha256": None},
            _now=lambda: NOW,
            _sqlite_runtime=SimpleNamespace(
                role_state={"gear_projectors": {50001: old_projector}},
                actual_login_provider=lambda: {},
            ),
        )
        with patch("v5_server.business.h08_backhome_details.enrich_replay_values",
                   side_effect=lambda _plan, current: current):
            seeded = gear._seed_values(plan)
        self.assertNotIn(chips.MIMIR_PRIVATE_KEY, seeded)


class MimirAchievementTests(unittest.TestCase):
    @staticmethod
    def _achievement_provider():
        return {"achievement_list": [
            {"id": ident, "progress": 0, "complete_flag": 1 if ident == 12601 else 0,
             "achieve_time": 77 if ident == 12601 else 0}
            for ident in (12601, 12602, 12701, 12702, 12703, 12704, 12705)
        ], "story_line": [1, 2, 3, 4, 5, 6]}

    def test_conditions_260_261_count_unique_owned_ids_and_ignore_loadout_changes(self):
        current = values(kernels=(1,), secondary=(101, 102), heroes=[])
        current[53001] = self._achievement_provider()
        own = {"hero_info_list": []}
        result = achievement.advance_provider(current, own, NOW)
        rows = {row["id"]: row for row in result["achievement_list"]}
        self.assertEqual(rows[12601]["progress"], 1)
        self.assertEqual(rows[12601]["complete_flag"], 1)
        self.assertEqual(rows[12601]["achieve_time"], 77)
        self.assertEqual(rows[12602]["progress"], 1)
        self.assertEqual(rows[12701]["progress"], 2)
        self.assertEqual(rows[12702]["progress"], 2)

        # Attach/detach changes only the private equipment map. Ownership stays
        # at one type-1 and two type-2 IDs, so derived progress is unchanged.
        current[chips.MIMIR_PRIVATE_KEY] = {1: []}
        managed = chips.Projector(current)
        attach = transaction(50006, {"kernel_id": 1, "secondary_id": 101, "oper": 1})
        managed.apply(attach, own, current, {}, {})
        projected = deepcopy(current)
        projected.update(managed.render_into({50001: current[50001]}))
        projected[53001] = self._achievement_provider()
        after = achievement.advance_provider(projected, own, NOW)
        self.assertEqual({row["id"]: row["progress"] for row in after["achievement_list"]},
                         {row["id"]: row["progress"] for row in result["achievement_list"]})

        exact_ids = {12601, 12602, 12701, 12702, 12703, 12704, 12705}
        self.assertEqual({ident for ident, rule in achievement_rules.ACHIEVEMENT_RULES.items()
                          if rule["condition"] in (260, 261)}, exact_ids)

    def test_unlock_advances_notifies_claims_and_cold_replays_mimir_achievement(self):
        # Use the existing end-to-end role RPC fixture with a real configured
        # kernel whose frozen condition is user level 1 (chip 6). The initial
        # ownership list is empty; only the accepted unlock adds it.
        from tests.network.test_h07_gear_rpc import GearAtomicRpcTests

        achievement_seed = self._achievement_provider()
        for row in achievement_seed["achievement_list"]:
            row.update({"progress": 0, "complete_flag": 0, "achieve_time": 0})
        extra = {
            12009: {"user_level": 1},
            15009: {"currency_list": [
                {"id": 1, "num": 100}, {"id": 2, "num": 10000},
                {"id": 33, "num": 100}, {"id": 47, "num": 10000},
            ]},
            50001: provider(kernels=(), secondary=()),
            53001: achievement_seed,
        }
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "mimir-achievement-settings.json"
        rpc = GearAtomicRpcTests("test_chip_ack_cost_duplicate_business_reject_and_reopen")
        rpc.setUpClass()
        self.addCleanup(rpc.doCleanups)
        plan = rpc._plan(path, extra)
        connection = rpc._connection(plan)

        response, frames = rpc._send(connection, 50002, {"id": 6})
        self.assertEqual(response, {"result": 0})
        progress_frames = [frame for frame in frames if frame.command == 53003]
        self.assertEqual(len(progress_frames), 1)
        note = rpc.codec.decode("p53_pb.sc_53003", progress_frames[0].body)
        self.assertEqual(note["achievement_progress"], [
            {"id": 12601, "progress": 1, "achieve_time": plan._now(),
             "complete_flag": 0},
            {"id": 12602, "progress": 1, "achieve_time": 0,
             "complete_flag": 0},
        ])

        claim, _claim_frames = rpc._send(connection, 53004, {"id": [12601]})
        self.assertEqual(claim["result"], 0)
        replay = {}
        plan._role_projection(
            plan._now(), plan._settings_store.snapshot(), plan._base_balances,
            plan._base_sources, provider_overlays=replay,
            provider_commands={50001, 53001},
        )
        claimed = {row["id"]: row for row in replay[53001]["achievement_list"]}[12601]
        self.assertEqual((claimed["progress"], claimed["complete_flag"]), (1, 1))

        cold_rpc = GearAtomicRpcTests(
            "test_chip_ack_cost_duplicate_business_reject_and_reopen",
        )
        cold_rpc.setUpClass()
        self.addCleanup(cold_rpc.doCleanups)
        plan._settings_store.close()
        cold = cold_rpc._plan(path, extra)
        cold_values = {}
        cold._role_projection(
            cold._now(), cold._settings_store.snapshot(), cold._base_balances,
            cold._base_sources, provider_overlays=cold_values,
            provider_commands={50001, 53001},
        )
        cold_rows = {row["id"]: row for row in cold_values[53001]["achievement_list"]}
        self.assertEqual((cold_rows[12601]["progress"],
                          cold_rows[12601]["complete_flag"]), (1, 1))
        self.assertIn(6, cold_values[50001]["unlock_kernel_chip"])


class MimirSQLiteColdStateTests(unittest.TestCase):
    def test_current_projectors_survive_sqlite_state_part_cold_reopen(self):
        state_values = values(proposals=[{"id": 8, "name": "saved", "secondary": [101]}],
                              loadouts={1: [101]})
        chips_projector = chips.Projector(state_values)
        plans_projector = plans.Projector(state_values)
        protocol_codec = Codec.__new__(Codec)
        codec = StateCodec(externals={"protocol_codec": protocol_codec})
        parts = StateParts(codec)

        role = {field: {} for field in ROLE_FIELDS}
        role.update({
            "prior_time": 1, "row_rewards": [], "guide_seen": None,
            "task_projector": None, "resource_projector": None, "shop_projector": None,
            "mail_projector": None, "passport_projector": None,
            "gear_projectors": {
                chips.REPLAY_KEY: chips_projector,
                plans.REPLAY_KEY: plans_projector,
            },
        })
        task = {"projector": TaskProjector(state_values), "balances": {}, "sources": {}}
        manifest, state_parts = parts.encode(role, task)
        frontier = {name: 0 for name in ("role", "daily", "seven", "monthly", "settings", "login")}
        metadata = {
            "version": 1, "ruleset_id": "mimir-test-v1",
            "context_sha256": schema_fingerprint(), "frontier": frontier,
        }
        domains = {
            name: {**metadata, "payload": payload}
            for name, payload in (
                ("runtime-state", manifest), ("claims", canonical({})),
                ("fields", canonical({"skins": {}})), ("metadata", canonical({})),
            )
        }
        domains.update({
            "state:" + name: {**metadata, "payload": payload}
            for name, payload in state_parts.items()
        })
        legacy = {
            "format_version": 7, "binding": BINDING, "revision": 1,
            "skins": {}, "role_transactions": [], "daily_sign_claims": [],
            "seven_day_sign_claims": [], "monthly_card_claims": [],
        }

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "mimir-currentstate.sqlite3"
            import_validated_legacy(
                path, schema_sql=SCHEMA_SQL, state=legacy,
                original_json=canonical(legacy), save_id="mimir-currentstate",
                binding=BINDING, domains=domains,
            )
            with SQLiteStateStore(path, binding=BINDING,
                                  save_id="mimir-currentstate") as store:
                current = store.load_domain("runtime-state", require_current=True)
                cold_role, cold_task = parts.decode(
                    current["payload"],
                    lambda name: store.load_domain("state:" + name)["payload"],
                )
                recovered = cold_role["gear_projectors"]
                self.assertEqual(set(recovered), {chips.REPLAY_KEY, plans.REPLAY_KEY})
                self.assertEqual(chips.export_mimir_loadouts(recovered[chips.REPLAY_KEY]),
                                 {1: [101]})
                merged = recovered[plans.REPLAY_KEY].render_into(
                    recovered[chips.REPLAY_KEY].render_into({50001: state_values[50001]}),
                )
                self.assertEqual(merged[50001]["proposals"], state_values[50001]["proposals"])
                self.assertEqual(merged[50001]["unlock_kernel_chip"], [1])
                self.assertIsInstance(cold_task["projector"], TaskProjector)

                runtime = SimpleNamespace(
                    role_state=cold_role,
                    actual_login_provider=lambda: {},
                )
                plan = SimpleNamespace(
                    _seed={"records": [{"command": 50001, "values": state_values[50001]}],
                           "initialization_policy_sha256": None},
                    _now=lambda: NOW,
                    _sqlite_runtime=runtime,
                )
                with patch("v5_server.business.h08_backhome_details.enrich_replay_values",
                           side_effect=lambda _plan, current_values: current_values):
                    seeded = gear._seed_values(plan)
                self.assertEqual(seeded[chips.MIMIR_PRIVATE_KEY], {1: [101]})


class MimirReceiptRegistryTests(unittest.TestCase):
    def test_management_kinds_are_explicit_no_receipt_and_unlock_remains_fact_only(self):
        snapshot = h09_receipts.registry_snapshot()
        for kind in ("mimir_chip_manage", "mimir_chip_reset", "mimir_plan_apply"):
            self.assertEqual(snapshot["role_kinds"][kind]["status"], "no_receipt")
        self.assertEqual(snapshot["role_kinds"]["chip_unlock"]["status"], "no_receipt")
        self.assertEqual(snapshot["role_kinds"]["achievement_claim"]["status"], "receipt")


if __name__ == "__main__":
    unittest.main()
