"""Pure projection, DTO, plan factory, and protobuf Codec tests for Human Canteen v2."""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import time
import unittest

from v5_server.business import (
    h08_backhome_details as backhome_details,
    h08_canteen_business as canteen_business,
    h08_canteen_business_rules as v1_rules,
    h08_idol_pve as idol_pve,
    h09_backhome_skills as skills,
    h09_canteen_human as quantum,
    h09_canteen_staff as staff,
    h09_dorm_skill_effects as dorm_skills,
)
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h09_history import HistoryHead, HistoryView
from v5_server.network.codec import Codec

ROOT = Path(__file__).resolve().parents[2]
BASE_TS = int(datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc).timestamp())


class _ForbiddenHistoryBackend:
    heads = {"role": 0}

    def iter_pending(self):
        raise AssertionError("make_transaction_for_plan must not iterate history")

    def query_latest_facts(self, *_args, **_kwargs):
        raise AssertionError("make_transaction_for_plan must not query history")


def _forbidden_history_view():
    backend = _ForbiddenHistoryBackend()
    return HistoryView(HistoryHead("save", "commit", "role", 0, "0" * 64), backend.iter_pending)


class _MockPlan:
    """Minimal projection harness exposing only the current snapshot interface."""

    def __init__(self, base_values, base_balances, base_sources):
        self._base_values = deepcopy(base_values)
        self._base_balances = dict(base_balances)
        self._base_sources = dict(base_sources)
        self.transactions = []

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, now, settings, balances, sources, *,
                         provider_overlays=None, provider_commands=None,
                         private_projectors=None):
        balances = dict(balances)
        sources = dict(sources)
        values = deepcopy(self._base_values)
        own = deepcopy(values[14009])
        home = values[58001]
        projector = canteen_business.Projector(values)
        by_archive = {
            row["archives_id"]: row
            for row in home["backhome_hero"]
            if type(row) is dict and "archives_id" in row
        }
        for tx in self.transactions:
            ts = tx["timestamp"]
            if getattr(projector, "_human_state", None) is None:
                projector.advance_inventory(ts, balances, sources)
            else:
                changes = projector.advance_human(ts, balances, sources, values[58001], own)
                for archive, delta in changes.items():
                    if archive in by_archive:
                        by_archive[archive]["fatigue"] = delta["after"]
                values = projector.replay_into(deepcopy(values))
            projector.apply(tx, own, values, balances, sources)
            values = projector.replay_into(deepcopy(values))
        if getattr(projector, "_human_state", None) is None:
            projector.advance_inventory(now, balances, sources)
        else:
            changes = projector.advance_human(now, balances, sources, values[58001], own)
            for archive, delta in changes.items():
                if archive in by_archive:
                    by_archive[archive]["fatigue"] = delta["after"]
        values = projector.replay_into(deepcopy(values))
        if provider_overlays is not None:
            allowed = set(values) if provider_commands is None else set(provider_commands)
            for cmd in allowed:
                if cmd in values:
                    provider_overlays[cmd] = deepcopy(values[cmd])
        if private_projectors is not None and canteen_business.REPLAY_KEY in private_projectors:
            private_projectors[canteen_business.REPLAY_KEY] = deepcopy(
                projector.private_response_dto()
            )
        return own, balances, sources, []

    def execute_rpc(self, command, request, now, settings):
        tx = canteen_business.make_transaction_for_plan(command, request, now, self, settings)
        if tx is None:
            return None, {"result": 2}, [], None
        _d, _ds, balances, sources = self._daily_sign_snapshot(
            now, settings, include_role_transactions=False
        )
        candidate = _MockPlan(self._base_values, self._base_balances, self._base_sources)
        candidate.transactions = deepcopy(self.transactions) + [deepcopy(tx)]
        private = {canteen_business.REPLAY_KEY: None}
        candidate._role_projection(now, settings, balances, sources, private_projectors=private)
        dto = private[canteen_business.REPLAY_KEY]
        response = canteen_business.response_for_transition(command, request, tx, dto)
        notifications = canteen_business.notifications_for_transition(command, tx, dto)
        self.transactions.append(deepcopy(tx))
        return tx, response, notifications, dto


def _fixture(*, forms=(1011, 1038, 1084, 1197), extra_forms=(), fatigue=120,
             furniture_level=1, stock_each=500, include_coin39=False):
    all_forms = tuple(forms) + tuple(extra_forms)
    archives = sorted({staff._FORM_ARCHIVE.get(fid, fid) for fid in all_forms})
    own = {
        "hero_info_list": [{"hero_base_info": {"id": fid, "level": 70}, "unlock": 1} for fid in forms],
        "archives": [{"archive_id": aid} for aid in archives if aid in staff._FORM_ARCHIVE.values()],
    }
    home, rich = backhome_details.fresh_backhome(own, BASE_TS)
    for furn in home["canteen_furnitures"]:
        furn["level"] = furniture_level
    idol_overview, _ = idol_pve.fresh_idol_providers(own, BASE_TS)
    existing = {row["archives_id"] for row in home["backhome_hero"]}
    for aid in archives:
        if aid not in staff._FORM_ARCHIVE.values():
            continue
        if aid not in existing:
            home["backhome_hero"].append({
                "archives_id": aid,
                "hero_id": aid,
                "fatigue": fatigue,
                "feed_times": 0,
                "total_feed_times": 0,
                "is_lock": 0,
            })
        else:
            row = next(r for r in home["backhome_hero"] if r["archives_id"] == aid)
            row["fatigue"] = fatigue
            row["is_lock"] = 0
    all_ingredients = sorted({
        iid for recipe in v1_rules.RULES_DOCUMENT["recipes"].values()
        for iid in recipe["ingredients"]
    })
    balances = {iid: stock_each for iid in all_ingredients}
    sources = {iid: 58001 for iid in all_ingredients}
    if include_coin39:
        balances[39] = 100
        sources[39] = 15009
    values = {
        0: {"fresh_policy_version": 10},
        10503: {"timestamp": BASE_TS},
        14009: own,
        58001: home,
        58003: rich,
        58169: idol_overview,
    }
    return values, balances, sources


class CanteenBusinessV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(
            (ROOT / "v5_server/artifacts/app307-resource321-static/schema.json").read_bytes(),
            SCHEMA_SHA256,
        )

    def test_scoped_canteen_render_matches_full_and_keeps_sources_private(self):
        values, _, _ = _fixture()
        original = deepcopy(values)
        projector = canteen_business.Projector(values)
        projector._changed = True
        for active in (False, True):
            projector._active = active
            expected = projector.render_into(dict(values))
            for command, other in ((58001, 58003), (58003, 58001)):
                rendered = projector.render_into(dict(values), commands={command})
                self.assertEqual(rendered[command], expected[command])
                self.assertIs(rendered[other], values[other])
                rendered[command]["canteens"].clear()
                self.assertEqual(values, original)
                self.assertEqual(projector.render_into({})[command], expected[command])
        with self.assertRaises(ValueError):
            projector.render_into({58003: {"canteens": []}}, commands={58001})

    def test_constants_v2_rules_sha_and_closed_intents(self):
        self.assertEqual(
            canteen_business.TRANSACTION_KINDS,
            frozenset({"canteen_business_job", "canteen_business_menu",
                       "canteen_business_start", "canteen_business_claim",
                       "canteen_furniture_upgraded", "canteen_human_job",
                       "canteen_human_menu", "canteen_human_claim",
                       "canteen_human_mode", "canteen_human_settlement"}),
        )
        self.assertEqual(
            canteen_business.MUST_COMMIT_KINDS,
            canteen_business.TRANSACTION_KINDS,
        )
        self.assertEqual(
            canteen_business.V2_RULES_DOCUMENT["dorm_skill_effects_rules_sha256"],
            dorm_skills.RULES_SHA256,
        )
        self.assertEqual(
            canteen_business.HUMAN_TRANSACTION_KINDS,
            frozenset({"canteen_human_job", "canteen_human_menu", "canteen_human_claim",
                       "canteen_human_mode", "canteen_human_settlement"}),
        )
        self.assertTrue(canteen_business.HUMAN_TRANSACTION_KINDS <= canteen_business.TRANSACTION_KINDS)
        self.assertEqual(set(canteen_business.RPC_SPECS), {
            58104, 58106, 58108, 58114, 58116, 58120,
        })
        self.assertEqual(canteen_business.RPC_SPECS[58108], (
            "canteen_human_mode", "p58_pb.cs_58108", "p58_pb.sc_58109",
            {"architecture_id", "cmd"}, set(),
        ))
        self.assertEqual(canteen_business.RPC_SPECS[58116], (
            "canteen_furniture_upgraded", "p58_pb.cs_58116", "p58_pb.sc_58117",
            {"uid"}, set(),
        ))
        self.assertEqual(canteen_business.RPC_SPECS[58120], (
            "canteen_human_settlement", "p58_pb.cs_58120", "p58_pb.sc_58121",
            {"architecture_id", "oper_list"}, {"oper_list"},
        ))
        self.assertEqual(canteen_business.V1_RULES_SHA256, v1_rules.RULES_SHA256)
        self.assertEqual(canteen_business.RULES_SHA256, canteen_business.V2_RULES_SHA256)
        self.assertEqual(canteen_business.RULES_DOCUMENT, v1_rules.RULES_DOCUMENT)
        v2_doc = canteen_business.V2_RULES_DOCUMENT
        self.assertEqual(v2_doc["v1_rules_sha256"], v1_rules.RULES_SHA256)
        self.assertEqual(v2_doc["skills_rules_sha256"], skills.RULES_SHA256)
        self.assertEqual(v2_doc["staff_rules_sha256"], staff.RULES_SHA256)
        self.assertEqual(v2_doc["human_rules_sha256"], quantum.RULES_SHA256)
        self.assertEqual(v2_doc["physical_denominator"], quantum.PHYSICAL_Q)
        self.assertEqual(v2_doc["income_denominator"], quantum.INCOME_Q)
        self.assertEqual(len(canteen_business.V2_RULES_SHA256), 64)
        self.assertEqual(
            canteen_business.V2_RULES_SHA256,
            "b28506ca6a77d96f4bb822f86b471008759951ecaea35cdd20c5a0ccb32a3f0b",
        )

        valid_job = {"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "type": 1, "hero_id": 1084}}
        valid_menu = {"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                      "request": {"architecture_id": 4, "food_id": 101, "sell_num": 5}}
        valid_claim = {"kind": "canteen_human_claim", "target_id": 4, "items": [], "timestamp": BASE_TS,
                       "request": {"architecture_id": 4, "claim_sequence": 0}}
        canteen_business.validate_intent(valid_job)
        canteen_business.validate_intent(valid_menu)
        canteen_business.validate_intent(valid_claim)

        bad_cases = [
            {"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 4, "food_id": 101, "sell_num": 5, "type": 1}},
            {"kind": "canteen_human_claim", "target_id": 4, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 4}},
            {"kind": "canteen_human_claim", "target_id": 4, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 4, "claim_sequence": -1}},
            {"kind": "canteen_human_claim", "target_id": 4, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 4, "claim_sequence": 1 << 64}},
            {"kind": "canteen_human_claim", "target_id": 4, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 4, "claim_sequence": True}},
            {"kind": "canteen_human_job", "target_id": 0, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 0, "type": 1, "hero_id": 1084}},
        ]
        for bad in bad_cases:
            with self.assertRaises(ValueError):
                canteen_business.validate_intent(bad)

    def test_make_transaction_for_plan_cold_v1_unchanged_and_no_history_read(self):
        values, balances, sources = _fixture(forms=(1084, 1011), furniture_level=3)
        values[58003]["canteens"][0]["business"] = {
            "earnings": 9999,
            "last_earnings_update_time": BASE_TS - 500,
            "last_receive_earnings_time": BASE_TS - 900,
        }
        plan = _MockPlan(values, balances, sources)
        settings = {"role_transactions": _forbidden_history_view()}

        # Zero history read across all commands and candidates.
        start_tx = canteen_business.make_transaction_for_plan(58106, {"architecture_id": 4}, BASE_TS, plan, settings)
        self.assertEqual(start_tx["kind"], "canteen_business_start")
        menu_tx = canteen_business.make_transaction_for_plan(
            58114, {"architecture_id": 4, "food_id": 101, "sell_num": 5}, BASE_TS, plan, settings
        )
        self.assertEqual(menu_tx["kind"], "canteen_business_menu")
        npc_tx = canteen_business.make_transaction_for_plan(
            58104, {"architecture_id": 4, "type": 1, "hero_id": 9601}, BASE_TS, plan, settings
        )
        self.assertEqual(npc_tx["kind"], "canteen_business_job")

        # Illegal human candidates must stay on v1 and must NEVER adopt v2 or fill defaults.
        for bad_req in (
            {"architecture_id": 4, "type": 1, "hero_id": 0},
            {"architecture_id": 4, "type": 1, "hero_id": 1095},  # unowned
            {"architecture_id": 4, "type": 2, "hero_id": 9601},  # wrong NPC job
        ):
            tx = canteen_business.make_transaction_for_plan(58104, bad_req, BASE_TS, plan, settings)
            self.assertEqual(tx["kind"], "canteen_business_job")
            with self.assertRaises(ValueError):
                canteen_business.Projector(values).apply(tx, values[14009], values, dict(balances), dict(sources))

        # Before adoption, DTO preserves exact 7-key v1 shape and careers stays unbackfilled [].
        private = {canteen_business.REPLAY_KEY: None}
        overlays = {}
        plan._role_projection(BASE_TS, settings, balances, sources, provider_overlays=overlays, private_projectors=private)
        self.assertEqual(overlays[58001]["canteens"][0]["careers"], [])
        self.assertEqual(set(private[canteen_business.REPLAY_KEY]), {
            "response", "wallet", "private_state_changed", "active", "managed", "clock", "anchor",
        })

    def test_first_adoption_fills_defaults_discards_captured_bank_and_disables_legacy_kinds(self):
        values, balances, sources = _fixture(forms=(1084,))
        values[58003]["canteens"][0]["business"] = {
            "earnings": 12345,
            "last_earnings_update_time": BASE_TS - 1000,
            "last_receive_earnings_time": BASE_TS - 2000,
        }
        plan = _MockPlan(values, balances, sources)
        settings = {"role_transactions": _forbidden_history_view()}

        tx, resp, notes, dto = plan.execute_rpc(
            58104, {"architecture_id": 4, "type": 1, "hero_id": 1084}, BASE_TS, settings
        )
        self.assertEqual(tx["kind"], "canteen_human_job")
        self.assertEqual(resp, {"result": 0})
        self.assertEqual(notes, [])
        self.assertIs(dto["adopted"], True)
        self.assertEqual(dto["claim_sequence"], 0)
        self.assertEqual(dto["business"]["earnings"], 0)
        self.assertEqual(dto["careers"], [
            {"type": 1, "hero_id": 1084},
            {"type": 2, "hero_id": 9602},
            {"type": 3, "hero_id": 9603},
        ])
        self.assertNotIn("dorm", dto)
        self.assertNotIn("backhome_hero", dto)
        self.assertNotIn("balances", dto)

        # Once adopted, hero_id=0 withdraws back to fixed NPC using canteen_human_job; menu & claim emit v2 kinds.
        withdraw_tx, _, _, withdraw_dto = plan.execute_rpc(
            58104, {"architecture_id": 4, "type": 1, "hero_id": 0}, BASE_TS + 1, settings
        )
        self.assertEqual(withdraw_tx["kind"], "canteen_human_job")
        self.assertEqual(withdraw_dto["careers"][0], {"type": 1, "hero_id": 9601})
        menu_tx = canteen_business.make_transaction_for_plan(
            58114, {"architecture_id": 4, "food_id": 101, "sell_num": 5}, BASE_TS + 2, plan, settings
        )
        self.assertEqual(menu_tx["kind"], "canteen_human_menu")
        claim_tx = canteen_business.make_transaction_for_plan(
            58106, {"architecture_id": 4}, BASE_TS + 2, plan, settings
        )
        self.assertEqual(claim_tx["kind"], "canteen_human_claim")
        self.assertEqual(claim_tx["request"]["claim_sequence"], 0)

        # Legacy v1 kinds and advance_inventory are disabled once v2 is adopted.
        proj = canteen_business.Projector(values)
        proj.apply(tx, values[14009], values, dict(balances), dict(sources))
        for legacy_kind, req in (
            ("canteen_business_job", {"architecture_id": 4, "type": 1, "hero_id": 9601}),
            ("canteen_business_menu", {"architecture_id": 4, "food_id": 101, "sell_num": 1}),
            ("canteen_business_start", {"architecture_id": 4}),
            ("canteen_business_claim", {"architecture_id": 4}),
        ):
            with self.assertRaises(ValueError):
                proj.apply({"kind": legacy_kind, "target_id": 4, "items": [], "timestamp": BASE_TS + 10, "request": req},
                           values[14009], values, dict(balances), dict(sources))
        with self.assertRaises(ValueError):
            proj.advance_inventory(BASE_TS + 100, dict(balances), dict(sources))

    def test_active_v1_adoption_settles_whole_ticks_and_preserves_subtick_fraction(self):
        values, balances, sources = _fixture(forms=(1011,), furniture_level=3)
        proj = canteen_business.Projector(values)
        t0 = BASE_TS
        for job, hero in v1_rules.RULES_DOCUMENT["npc_jobs"].items():
            proj.apply({"kind": "canteen_business_job", "target_id": 4, "items": [], "timestamp": t0,
                        "request": {"architecture_id": 4, "type": job, "hero_id": hero}},
                       values[14009], values, balances, sources)
        proj.apply({"kind": "canteen_business_menu", "target_id": 4, "items": [], "timestamp": t0,
                    "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                   values[14009], values, balances, sources)
        self.assertTrue(proj._active)

        # Standalone apply at t0 + 47 + 20 = t0 + 67 must settle 1 full 47s v1 tick first, then capture 20s partial tick.
        t_adopt = t0 + 47 + 20
        v1_expected = deepcopy(proj)
        bal_expected = dict(balances)
        src_expected = dict(sources)
        v1_expected.advance_inventory(t0 + 47, bal_expected, src_expected)

        rendered = proj.replay_into(deepcopy(values))
        proj.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": t_adopt,
                    "request": {"architecture_id": 4, "type": 1, "hero_id": 1011}},
                   values[14009], rendered, balances, sources)
        self.assertEqual(proj._human_state["clock"], t_adopt)
        self.assertEqual(proj._human_state["service_phase"], quantum.service_units_for_seconds(20, 47))
        self.assertEqual(proj._business["earnings"], v1_expected._business["earnings"])
        v1_coeff = skills.canteen_coefficients({1: 9601, 2: 9602, 3: 9603}, rendered[58001]["canteen_furnitures"], v1_rules.RULES_DOCUMENT["recipes"][101])
        self.assertEqual(proj._human_state["pending"][101]["work"], 20 * quantum.rate_units_per_second(v1_coeff))

        # Finish remaining 27s of the tick under hero 1011 (-30% cook speed, tick=47) without losing the 20s v1 work.
        t_end = t_adopt + 27
        human_coeff = skills.canteen_coefficients({1: 1011, 2: 9602, 3: 9603}, rendered[58001]["canteen_furnitures"], v1_rules.RULES_DOCUMENT["recipes"][101])
        self.assertEqual(human_coeff["tick_seconds"], 47)
        expected_tick_work = proj._human_state["pending"][101]["work"] + 27 * quantum.rate_units_per_second(human_coeff)
        proj.advance_human(t_end, balances, sources, rendered[58001], values[14009])
        self.assertEqual(proj._human_state["service_phase"], 0)
        self.assertEqual(proj._human_state["pending"][101], {"work": 0, "complete": False})
        total_cooked_units = proj._foods[0]["num"] * quantum.PHYSICAL_Q + proj._human_state["phases"][101]["cooked"]
        self.assertEqual(
            total_cooked_units,
            v1_expected._foods[0]["num"] * quantum.PHYSICAL_Q
            + v1_expected._phases[101]["cooked"] * (quantum.PHYSICAL_Q // quantum.V1_PHYSICAL_Q)
            + expected_tick_work,
        )

    def test_legal_display_form_no_grant_and_archive_uniqueness_and_codec(self):
        # Own has ONLY form 1084 (not display form 1284) and also unlock 1001 (private=1 non-private0).
        values, balances, sources = _fixture(forms=(1084, 1001), extra_forms=(1095, 1039))
        own_before = deepcopy(values[14009])
        plan = _MockPlan(values, balances, sources)
        settings = {}

        # Assigning display form 1284 of owned archive 1084 succeeds cleanly WITHOUT granting 1284 in 14009.
        tx, resp, _, _ = plan.execute_rpc(
            58104, {"architecture_id": 4, "type": 1, "hero_id": 1284}, BASE_TS, settings
        )
        self.assertEqual(tx["kind"], "canteen_human_job")
        self.assertEqual(resp, {"result": 0})
        overlays = {}
        own_after, _, _, _ = plan._role_projection(BASE_TS, settings, balances, sources, provider_overlays=overlays)
        self.assertEqual(own_after, own_before)
        self.assertEqual(overlays[58001]["canteens"][0]["careers"][0], {"type": 1, "hero_id": 1284})

        # Wire protobuf round-trip for sc_58001 and sc_58003 after display-form assignment.
        raw_58001 = self.codec.encode("p58_pb.sc_58001", overlays[58001])
        self.assertEqual(self.codec.decode("p58_pb.sc_58001", raw_58001)["canteens"][0]["careers"][0]["hero_id"], 1284)
        raw_58003 = self.codec.encode("p58_pb.sc_58003", overlays[58003])
        self.assertEqual(self.codec.decode("p58_pb.sc_58003", raw_58003)["canteens"][0]["careers"][0]["hero_id"], 1284)

        # Reject private!=0 hero (1001) and archive uniqueness conflict (1084 in job 2 while 1284 holds job 1).
        for req in (
            {"architecture_id": 4, "type": 2, "hero_id": 1001},
            {"architecture_id": 4, "type": 2, "hero_id": 1084},
            {"architecture_id": 4, "type": 1, "hero_id": 1084},
        ):
            bad_tx = canteen_business.make_transaction_for_plan(58104, req, BASE_TS + 1, plan, settings)
            proj = canteen_business.Projector(overlays)
            # Rebuild latest projector cleanly through replay
            proj = canteen_business.Projector(values)
            proj.apply(tx, values[14009], values, dict(balances), dict(sources))
            with self.assertRaises(ValueError):
                proj.apply(bad_tx, values[14009], proj.replay_into(deepcopy(values)), dict(balances), dict(sources))

        # Also test entrust / training / locked / fatigue=0 rejections.
        proj = canteen_business.Projector(values)
        proj.apply(tx, values[14009], values, dict(balances), dict(sources))
        values_entrust = deepcopy(proj.replay_into(deepcopy(values)))
        values_entrust[14009]["hero_info_list"].append({"hero_base_info": {"id": 1095}, "unlock": 1})
        values_entrust[58001]["canteens"][0]["entrust"][0]["hero_list"] = [1095]
        with self.assertRaisesRegex(ValueError, "entrust"):
            proj.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS + 1,
                        "request": {"architecture_id": 4, "type": 2, "hero_id": 1095}},
                       values_entrust[14009], values_entrust, dict(balances), dict(sources))
        values_train = deepcopy(proj.replay_into(deepcopy(values)))
        values_train[14009]["hero_info_list"].append({"hero_base_info": {"id": 1095}, "unlock": 1})
        values_train[58169]["hero_pos_list"] = [{"pos": 1, "hero_id": 1095, "start_time": BASE_TS - 10, "duration": 60}]
        with self.assertRaisesRegex(ValueError, "training"):
            proj.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS + 1,
                        "request": {"architecture_id": 4, "type": 2, "hero_id": 1095}},
                       values_train[14009], values_train, dict(balances), dict(sources))

    def test_partial_tick_job_switch_furniture_change_and_menu_unlist_relist(self):
        # Part A: half-tick job switch preserves old rate work over [0, 20] and finishes [20, 52] at new rate.
        # Switch 1011 (-30%, tick=52) -> hero_id=0 (fixed NPC 9601, 0%, tick=52) keeps exact tick_seconds=52.
        values, balances, sources = _fixture(forms=(1011, 1038))
        proj = canteen_business.Projector(values)
        proj.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                    "request": {"architecture_id": 4, "type": 1, "hero_id": 1011}},
                   values[14009], values, balances, sources)
        proj.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                    "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                   values[14009], proj.replay_into(deepcopy(values)), balances, sources)

        coeff_1011 = skills.canteen_coefficients({1: 1011, 2: 9602, 3: 9603}, values[58001]["canteen_furnitures"], v1_rules.RULES_DOCUMENT["recipes"][101])
        coeff_npc = skills.canteen_coefficients({1: 9601, 2: 9602, 3: 9603}, values[58001]["canteen_furnitures"], v1_rules.RULES_DOCUMENT["recipes"][101])
        self.assertEqual((coeff_1011["tick_seconds"], coeff_npc["tick_seconds"]), (52, 52))
        self.assertNotEqual(coeff_1011["cook_speed_percent"], coeff_npc["cook_speed_percent"])

        t_mid = BASE_TS + 20
        proj.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": t_mid,
                    "request": {"architecture_id": 4, "type": 1, "hero_id": 0}},
                   values[14009], proj.replay_into(deepcopy(values)), balances, sources)
        expected_part1 = 20 * quantum.rate_units_per_second(coeff_1011)
        self.assertEqual(proj._human_state["pending"][101], {"work": expected_part1, "complete": False})

        proj.advance_human(BASE_TS + 52, balances, sources, proj.replay_into(deepcopy(values))[58001], values[14009])
        expected_total = expected_part1 + 32 * quantum.rate_units_per_second(coeff_npc)
        cooked_units = proj._foods[0]["num"] * quantum.PHYSICAL_Q + proj._human_state["phases"][101]["cooked"]
        self.assertEqual(cooked_units, expected_total)
        self.assertEqual(proj._human_state["pending"][101], {"work": 0, "complete": False})

        # Also check mid-tick switch across differing tick_seconds (1011 tick=52 -> 1038 tick=51) finishes first tick via finish_partial_tick.
        values_ts, bal_ts, src_ts = _fixture(forms=(1011, 1038))
        proj_ts = canteen_business.Projector(values_ts)
        proj_ts.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                       "request": {"architecture_id": 4, "type": 1, "hero_id": 1011}},
                      values_ts[14009], values_ts, bal_ts, src_ts)
        proj_ts.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                       "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                      values_ts[14009], proj_ts.replay_into(deepcopy(values_ts)), bal_ts, src_ts)
        proj_ts.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": t_mid,
                       "request": {"architecture_id": 4, "type": 1, "hero_id": 1038}},
                      values_ts[14009], proj_ts.replay_into(deepcopy(values_ts)), bal_ts, src_ts)
        coeff_1038 = skills.canteen_coefficients({1: 1038, 2: 9602, 3: 9603}, values_ts[58001]["canteen_furnitures"], v1_rules.RULES_DOCUMENT["recipes"][101])
        proj_ts.advance_human(BASE_TS + 52, bal_ts, src_ts, proj_ts.replay_into(deepcopy(values_ts))[58001], values_ts[14009])
        expected_cross = quantum.finish_partial_tick(
            service_phase=quantum.service_units_for_seconds(20, 52),
            prior_work=expected_part1,
            new_tick_work=quantum.tick_work(coeff_1038),
        )
        self.assertEqual(proj_ts._human_state["phases"][101]["cooked"], expected_cross)

        # Part B1: menu unlist + re-list within the SAME 52s tick (while sibling dish 102 keeps service running)
        # preserves [0, 20], skips [20, 30], and settles [30, 52] -> exact 42s at t+52.
        values2, balances2, sources2 = _fixture(forms=(1011,))
        proj2 = canteen_business.Projector(values2)
        proj2.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "type": 1, "hero_id": 1011}},
                    values2[14009], values2, balances2, sources2)
        proj2.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "food_id": 102, "sell_num": 10}},
                    values2[14009], proj2.replay_into(deepcopy(values2)), balances2, sources2)
        proj2.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                    values2[14009], proj2.replay_into(deepcopy(values2)), balances2, sources2)
        proj2.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS + 20,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 0}},
                    values2[14009], proj2.replay_into(deepcopy(values2)), balances2, sources2)
        proj2.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS + 30,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                    values2[14009], proj2.replay_into(deepcopy(values2)), balances2, sources2)
        proj2.advance_human(BASE_TS + 52, balances2, sources2, proj2.replay_into(deepcopy(values2))[58001], values2[14009])
        self.assertEqual(
            proj2._foods[0]["num"] * quantum.PHYSICAL_Q + proj2._human_state["phases"][101]["cooked"],
            42 * quantum.rate_units_per_second(coeff_1011),
        )

        # Part B1-empty: unlisting the ONLY dish pauses canteen (service_phase->0), marking partial work held complete=True.
        values2e, balances2e, sources2e = _fixture(forms=(1011,))
        proj2e = canteen_business.Projector(values2e)
        proj2e.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                      "request": {"architecture_id": 4, "type": 1, "hero_id": 1011}},
                     values2e[14009], values2e, balances2e, sources2e)
        proj2e.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                      "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                     values2e[14009], proj2e.replay_into(deepcopy(values2e)), balances2e, sources2e)
        proj2e.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS + 20,
                      "request": {"architecture_id": 4, "food_id": 101, "sell_num": 0}},
                     values2e[14009], proj2e.replay_into(deepcopy(values2e)), balances2e, sources2e)
        proj2e.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS + 30,
                      "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                     values2e[14009], proj2e.replay_into(deepcopy(values2e)), balances2e, sources2e)
        self.assertEqual(proj2e._human_state["service_phase"], 0)
        self.assertEqual(proj2e._human_state["pending"][101], {"work": expected_part1, "complete": True})
        proj2e.advance_human(BASE_TS + 82, balances2e, sources2e, proj2e.replay_into(deepcopy(values2e))[58001], values2e[14009])
        self.assertEqual(proj2e._human_state["phases"][101]["cooked"], expected_part1)

        # Part B2: unlist at +20 while sibling dish 102 keeps ticking across +52, re-list at +60, finish tick 2 at +104:
        # [0, 20] held & settled once at +104 without stacking with tick 2 or being lost.
        values3, balances3, sources3 = _fixture(forms=(1011,))
        proj3 = canteen_business.Projector(values3)
        proj3.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "type": 1, "hero_id": 1011}},
                    values3[14009], values3, balances3, sources3)
        proj3.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "food_id": 102, "sell_num": 10}},
                    values3[14009], proj3.replay_into(deepcopy(values3)), balances3, sources3)
        proj3.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                    values3[14009], proj3.replay_into(deepcopy(values3)), balances3, sources3)
        proj3.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS + 20,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 0}},
                    values3[14009], proj3.replay_into(deepcopy(values3)), balances3, sources3)
        proj3.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS + 60,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                    values3[14009], proj3.replay_into(deepcopy(values3)), balances3, sources3)
        self.assertEqual(proj3._human_state["pending"][101], {"work": expected_part1, "complete": True})
        proj3.advance_human(BASE_TS + 104, balances3, sources3, proj3.replay_into(deepcopy(values3))[58001], values3[14009])
        self.assertEqual(proj3._human_state["phases"][101]["cooked"], expected_part1)
        self.assertEqual(proj3._human_state["pending"][101], {"work": 0, "complete": False})

        # Part C: mid-tick furniture upgrade (52s -> 51s) cleanly preserves work without divisibility fault.
        values4, balances4, sources4 = _fixture(forms=(1011,))
        proj4 = canteen_business.Projector(values4)
        proj4.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "type": 1, "hero_id": 1011}},
                    values4[14009], values4, balances4, sources4)
        proj4.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                    values4[14009], proj4.replay_into(deepcopy(values4)), balances4, sources4)
        proj4.advance_human(BASE_TS + 26, balances4, sources4, values4[58001], values4[14009])
        for f in values4[58001]["canteen_furnitures"]:
            f["level"] = 2
        proj4.advance_human(BASE_TS + 52, balances4, sources4, values4[58001], values4[14009])
        self.assertGreater(proj4._human_state["phases"][101]["cooked"], 0)

    def test_level_upgrade_at_settled_boundary_preserves_old_partial_and_only_produces_once(self):
        # Form 1053's first-slot skill changes cooking speed for type 6 at level 40.
        values, balances, sources = _fixture(forms=(1053,), furniture_level=3, stock_each=500)
        own = values[14009]
        own["hero_info_list"][0]["hero_base_info"]["level"] = 39
        projector = canteen_business.Projector(values)
        food_id, recipe = next(
            (ident, row) for ident, row in v1_rules.RULES_DOCUMENT["recipes"].items()
            if row["cook_type"] == 6
        )
        job = {1: 1053, 2: 9602, 3: 9603}
        furniture = values[58001]["canteen_furnitures"]
        old_coeff = skills.canteen_coefficients(job, furniture, recipe, levels={1053: 39})
        new_coeff = skills.canteen_coefficients(job, furniture, recipe, levels={1053: 40})
        self.assertEqual(old_coeff["tick_seconds"], new_coeff["tick_seconds"])
        self.assertNotEqual(old_coeff["physical_per_tick"], new_coeff["physical_per_tick"])

        projector.apply(
            {"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 4, "type": 1, "hero_id": 1053}},
            own, values, balances, sources,
        )
        projector.apply(
            {"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
             "request": {"architecture_id": 4, "food_id": food_id, "sell_num": 100}},
            own, projector.replay_into(deepcopy(values)), balances, sources,
        )

        mid = BASE_TS + 20
        projector.advance_human(mid, balances, sources, values[58001], own)
        old_partial = 20 * quantum.rate_units_per_second(old_coeff)
        self.assertEqual(projector._human_state["pending"][food_id],
                         {"work": old_partial, "complete": False})
        old_projector = deepcopy(projector.__dict__)
        old_balances, old_sources = deepcopy(balances), deepcopy(sources)

        # The progression fact settles old-level work at the same timestamp, then raises level.
        own["hero_info_list"][0]["hero_base_info"]["level"] = 40
        self.assertEqual(projector.advance_human(mid, balances, sources, values[58001], own), {})
        self.assertEqual(projector.__dict__, old_projector)
        self.assertEqual((balances, sources), (old_balances, old_sources))

        tick_seconds = old_coeff["tick_seconds"]
        end = BASE_TS + tick_seconds
        projector.advance_human(end, balances, sources, values[58001], own)
        later = end + tick_seconds * 30
        projector.advance_human(later, balances, sources, values[58001], own)
        expected_work = (
            20 * quantum.rate_units_per_second(old_coeff)
            + (tick_seconds - 20 + 30 * tick_seconds) * quantum.rate_units_per_second(new_coeff)
        )
        phase = projector._human_state["phases"][food_id]
        food_row = next(row for row in projector._foods if row["id"] == food_id)
        cooked_units = food_row["num"] * quantum.PHYSICAL_Q + phase["cooked"]
        self.assertEqual(cooked_units, expected_work)

        # One recipe means bank and row income must agree with the exact work and phase.
        income, income_phase = divmod(
            recipe["sell"] * (100 + new_coeff["price_percent"]) * expected_work,
            quantum.INCOME_Q,
        )
        self.assertEqual(projector._menu[0]["sell_earnings"], income)
        self.assertEqual(projector._business["earnings"], income)
        self.assertEqual(phase["income"], income_phase)
        for item, quantity in recipe["ingredients"].items():
            used, ingredient_phase = divmod(quantity * expected_work, quantum.PHYSICAL_Q)
            self.assertEqual(balances[item], old_balances[item] - used)
            self.assertEqual(phase["ingredients"][item], ingredient_phase)

    def test_shared_stock_capacity_fatigue_boundaries_and_refill_continuation(self):
        # Shared ingredient 51022 prioritized by menu order [101, 102], stops cleanly at 0 stock and resumes on refill.
        values, balances, sources = _fixture(forms=(1084,), fatigue=120, stock_each=100)
        balances[51022] = 5  # Tight shared stock, enough for reserves on sell_num=2 & 3 = 5.
        proj = canteen_business.Projector(values)
        proj.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                    "request": {"architecture_id": 4, "type": 1, "hero_id": 1084}},
                   values[14009], values, balances, sources)
        proj.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                    "request": {"architecture_id": 4, "food_id": 101, "sell_num": 2}},
                   values[14009], proj.replay_into(deepcopy(values)), balances, sources)
        proj.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                    "request": {"architecture_id": 4, "food_id": 102, "sell_num": 3}},
                   values[14009], proj.replay_into(deepcopy(values)), balances, sources)
        proj.advance_human(BASE_TS + 52 * 400, balances, sources, values[58001], values[14009])
        self.assertEqual(balances[51022], 0)
        sold_101 = proj._menu[0]["sold_num"]
        sold_102 = proj._menu[1]["sold_num"]
        self.assertEqual(sold_101, 2)
        self.assertLessEqual(sold_102, 3)

        # Refilling 51022 resumes remaining dish 102 sales cleanly.
        balances[51022] = 10
        proj.advance_human(BASE_TS + 52 * 800, balances, sources, values[58001], values[14009])
        self.assertEqual(proj._menu[1]["sold_num"], 3)

        # Fatigue exhaustion: fatigue=1 -> works exactly 25 ticks (cost 1/25 per tick), stops without going negative.
        values_fat, bal_fat, src_fat = _fixture(forms=(1084,), fatigue=1, furniture_level=1, stock_each=5000)
        proj_fat = canteen_business.Projector(values_fat)
        proj_fat.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                        "request": {"architecture_id": 4, "type": 1, "hero_id": 1084}},
                       values_fat[14009], values_fat, bal_fat, src_fat)
        proj_fat.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                        "request": {"architecture_id": 4, "food_id": 101, "sell_num": 100}},
                       values_fat[14009], proj_fat.replay_into(deepcopy(values_fat)), bal_fat, src_fat)
        changes = proj_fat.advance_human(BASE_TS + 52 * 60, bal_fat, src_fat, values_fat[58001], values_fat[14009])
        self.assertEqual(changes, {1084: {"before": 1, "after": 0}})
        sold_at_zero = proj_fat._menu[0]["sold_num"]
        earn_at_zero = proj_fat._business["earnings"]
        # Additional interval at 0 fatigue produces zero further sales/earnings and never goes negative.
        values_fat[58001]["backhome_hero"][-1]["fatigue"] = 0
        for row in values_fat[58001]["backhome_hero"]:
            if row["archives_id"] == 1084:
                row["fatigue"] = 0
        changes2 = proj_fat.advance_human(BASE_TS + 52 * 120, bal_fat, src_fat, values_fat[58001], values_fat[14009])
        self.assertEqual(changes2, {})
        self.assertEqual(proj_fat._menu[0]["sold_num"], sold_at_zero)
        self.assertEqual(proj_fat._business["earnings"], earn_at_zero)

        # Storage capacity boundary (lvl 1 = 8000): pauses at cap, resumes cleanly after claim.
        values_cap, bal_cap, src_cap = _fixture(forms=(1084,), fatigue=500, furniture_level=1, stock_each=10000)
        proj_cap = canteen_business.Projector(values_cap)
        proj_cap.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                        "request": {"architecture_id": 4, "type": 1, "hero_id": 1084}},
                       values_cap[14009], values_cap, bal_cap, src_cap)
        proj_cap.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                        "request": {"architecture_id": 4, "food_id": 101, "sell_num": 500}},
                       values_cap[14009], proj_cap.replay_into(deepcopy(values_cap)), bal_cap, src_cap)
        proj_cap.advance_human(BASE_TS + 52 * 6000, bal_cap, src_cap, values_cap[58001], values_cap[14009])
        self.assertEqual(proj_cap._business["earnings"], 8000)
        proj_cap.apply({"kind": "canteen_human_claim", "target_id": 4, "items": [], "timestamp": BASE_TS + 52 * 6000,
                        "request": {"architecture_id": 4, "claim_sequence": 0}},
                       values_cap[14009], proj_cap.replay_into(deepcopy(values_cap)), bal_cap, src_cap)
        self.assertEqual(bal_cap[39], 8000)
        proj_cap.advance_human(BASE_TS + 52 * 7000, bal_cap, src_cap, values_cap[58001], values_cap[14009])
        self.assertGreater(proj_cap._business["earnings"], 0)

    def test_claim_sequence_fresh_missing_coin39_replay_and_codec_roundtrip(self):
        # Fresh account where coin 39 is initially absent from balances/sources.
        values, balances, sources = _fixture(forms=(1084,), include_coin39=False)
        self.assertNotIn(39, balances)
        plan = _MockPlan(values, balances, sources)
        settings = {}

        plan.execute_rpc(58104, {"architecture_id": 4, "type": 1, "hero_id": 1084}, BASE_TS, settings)
        plan.execute_rpc(58114, {"architecture_id": 4, "food_id": 101, "sell_num": 20}, BASE_TS, settings)

        # Claiming with zero earnings must fail cleanly without advancing claim_sequence or creating coin 39.
        with self.assertRaises(ValueError):
            plan.execute_rpc(58106, {"architecture_id": 4}, BASE_TS + 10, settings)

        # After productive interval, first claim mints coin 39 cleanly from absent balance and encodes notifications/response.
        t_claim1 = BASE_TS + 52 * 40
        claim_tx1, resp1, notes1, dto1 = plan.execute_rpc(
            58106, {"architecture_id": 4}, t_claim1, settings
        )
        self.assertEqual(claim_tx1["kind"], "canteen_human_claim")
        self.assertEqual(claim_tx1["request"]["claim_sequence"], 0)
        self.assertGreater(resp1["earnings"], 0)
        self.assertEqual(dto1["wallet"], resp1["earnings"])
        self.assertEqual(dto1["claim_sequence"], 1)
        self.assertEqual(len(notes1), 1)
        self.assertEqual(notes1[0][0], 17023)
        self.assertEqual(notes1[0][2], {"normal_items": [{"id": 39, "num": resp1["earnings"]}]})

        # Wire protobuf round-trip for cs_58104/sc_58105, cs_58114/sc_58115, cs_58106/sc_58107, sc_17023.
        self.assertEqual(
            self.codec.decode("p58_pb.sc_58107", self.codec.encode("p58_pb.sc_58107", resp1)),
            resp1,
        )
        decoded_17023 = self.codec.decode("p17_pb.sc_17023", self.codec.encode("p17_pb.sc_17023", notes1[0][2]))
        self.assertEqual(decoded_17023["normal_items"], [{"id": 39, "num": resp1["earnings"]}])

        # Duplicate / stale claim_sequence=0 replay must fail with zero rewards.
        proj = canteen_business.Projector(values)
        b_copy, s_copy = dict(balances), dict(sources)
        for tx in plan.transactions:
            if getattr(proj, "_human_state", None) is not None:
                proj.advance_human(tx["timestamp"], b_copy, s_copy, values[58001], values[14009])
            proj.apply(tx, values[14009], values, b_copy, s_copy)
        with self.assertRaisesRegex(ValueError, "sequence"):
            proj.apply(claim_tx1, values[14009], proj.replay_into(deepcopy(values)), dict(b_copy), dict(s_copy))

        # Subsequent earnings use claim_sequence=1 -> 2 and accumulate coin 39.
        claim_tx2, resp2, _, dto2 = plan.execute_rpc(
            58106, {"architecture_id": 4}, t_claim1 + 52 * 40, settings
        )
        self.assertEqual(claim_tx2["request"]["claim_sequence"], 1)
        self.assertEqual(dto2["claim_sequence"], 2)
        self.assertEqual(dto2["wallet"], resp1["earnings"] + resp2["earnings"])

    def test_error_atomicity_and_96h_segmented_vs_contiguous_consistency(self):
        # Atomicity of preview / apply / _apply_human / advance_human on failures.
        values, balances, sources = _fixture(forms=(1084,))
        proj = canteen_business.Projector(values)
        proj.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                    "request": {"architecture_id": 4, "type": 1, "hero_id": 1084}},
                   values[14009], values, balances, sources)
        proj.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                    "request": {"architecture_id": 4, "food_id": 101, "sell_num": 10}},
                   values[14009], proj.replay_into(deepcopy(values)), balances, sources)

        snap_proj = deepcopy(proj.__dict__)
        snap_bal = dict(balances)
        snap_src = dict(sources)
        bad_menu = {"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS + 17,
                    "request": {"architecture_id": 4, "food_id": 101, "sell_num": 99}}
        with self.assertRaises(ValueError):
            proj.preview(bad_menu, values[14009], deepcopy(values), dict(balances), dict(sources))
        with self.assertRaises(ValueError):
            proj.apply(bad_menu, values[14009], deepcopy(values), balances, sources)
        with self.assertRaises(ValueError):
            proj._apply_human(bad_menu, values[14009], deepcopy(values), balances, sources)
        self.assertEqual(proj.__dict__, snap_proj)
        self.assertEqual(balances, snap_bal)
        self.assertEqual(sources, snap_src)

        # 96-hour contiguous vs irregularly segmented equality + finite execution time.
        values_a, bal_a, src_a = _fixture(forms=(1084, 1038), fatigue=200, stock_each=50000)
        values_b, bal_b, src_b = deepcopy(values_a), dict(bal_a), dict(src_a)
        proj_a = canteen_business.Projector(values_a)
        proj_b = canteen_business.Projector(values_b)
        for p, v, b, s in ((proj_a, values_a, bal_a, src_a), (proj_b, values_b, bal_b, src_b)):
            p.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "type": 1, "hero_id": 1084}},
                    v[14009], v, b, s)
            p.apply({"kind": "canteen_human_job", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "type": 2, "hero_id": 1038}},
                    v[14009], p.replay_into(deepcopy(v)), b, s)
            p.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "food_id": 101, "sell_num": 500}},
                    v[14009], p.replay_into(deepcopy(v)), b, s)
            p.apply({"kind": "canteen_human_menu", "target_id": 4, "items": [], "timestamp": BASE_TS,
                     "request": {"architecture_id": 4, "food_id": 102, "sell_num": 500}},
                    v[14009], p.replay_into(deepcopy(v)), b, s)

        horizon = 96 * 3600
        start_wall = time.monotonic()
        proj_a.advance_human(BASE_TS + horizon, bal_a, src_a, values_a[58001], values_a[14009])

        cursor = BASE_TS
        steps = (1, 13, 38, 52, 105, 999, 7201, 18011, 43217)
        idx = 0
        while cursor < BASE_TS + horizon:
            delta = min(steps[idx % len(steps)], BASE_TS + horizon - cursor)
            cursor += delta
            changes = proj_b.advance_human(cursor, bal_b, src_b, values_b[58001], values_b[14009])
            for aid, c in changes.items():
                for row in values_b[58001]["backhome_hero"]:
                    if row["archives_id"] == aid:
                        row["fatigue"] = c["after"]
            idx += 1
        elapsed_wall = time.monotonic() - start_wall
        self.assertLess(elapsed_wall, 5.0)
        self.assertEqual(proj_a._human_state, proj_b._human_state)
        self.assertEqual(proj_a._business, proj_b._business)
        self.assertEqual(proj_a._menu, proj_b._menu)
        self.assertEqual(proj_a._foods, proj_b._foods)
        self.assertEqual(bal_a, bal_b)


if __name__ == "__main__":
    unittest.main()
