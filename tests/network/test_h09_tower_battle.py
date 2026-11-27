from copy import deepcopy
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from tests.network.test_h08_battle_player import (
    PLAYER_ID,
    SCHEMA_PATH,
    _common as battle_player_common,
    _entry as hero_entry,
    _values as battle_player_values,
)
from tests.network.test_h08_item_grants import _own as empty_own, _values as economy_values
from v5_server.business import h09_tower as engine
from v5_server.business import h09_tower_battle as battle
from v5_server.business import h09_tower_data as data
from v5_server.business import h09_tower_projector as projector_mode
from v5_server.business import h09_tower_receipts as receipts
from v5_server.business.h09_sqlite_store import canonical
from v5_server.network.battle_report import ModeReport
from v5_server.network.codec import Codec
from v5_server.business.h06_session import SCHEMA_SHA256


SAVE_ID = "123e4567-e89b-42d3-a456-426614174000"
STAGE = 4010001


def tower_common(*refs, stage=STAGE):
    common = battle_player_common(*refs)
    common.update({
        "type": 7,
        "dest": stage,
        "activity_id": 0,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
        "opts": [],
    })
    return common


def fresh_state():
    return engine.init("fresh", save_id=SAVE_ID, last_time=0)


def session_for(identity, *, connection, player_id=PLAYER_ID, settled=False, response=None):
    session = SimpleNamespace(
        battle_id=identity["battle_id"],
        player_id=player_id,
        owner=connection,
        stage_id=identity["stage_id"],
        wire_dest=identity["stage_id"],
        mode="tower",
        battle_times=1,
        hero_ids=tuple(identity["hero_ids"]),
        selection_snapshot={
            "owner": connection,
            "player_id": player_id,
            "save_id": identity["save_id"],
            "identity": deepcopy(identity),
        },
        settled=settled,
        response=response,
    )
    return session


class TowerBattleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def assertBattleError(self, callback, fragment=None):
        with self.assertRaises(ValueError) as context:
            callback()
        if fragment is not None:
            self.assertIn(fragment, str(context.exception))

    def test_metadata_and_reservation_cover_every_real_tower_destination(self):
        self.assertEqual(battle.MODE, "tower")
        self.assertEqual(battle.BATTLE_TYPE, 7)
        self.assertEqual(battle.ACTIVITY_ID, 0)
        self.assertEqual(len(battle.STAGES), 200)
        self.assertTrue(battle.reserved({"type": 7, "dest": 123}))
        self.assertTrue(battle.reserved({"type": 1, "dest": STAGE}))
        self.assertFalse(battle.reserved({"type": 1, "dest": STAGE + 9000000}))
        self.assertFalse(battle.reserved(None))
        common = tower_common(hero_entry(1001))
        self.assertIs(battle._request_common({
            "is_restarted_battle": 0, "common_info": common,
        }), common)
        for restart in (False, True, 1, None):
            with self.subTest(restart=restart):
                self.assertBattleError(lambda value=restart: battle._request_common({
                    "is_restarted_battle": value, "common_info": common,
                }), "restart-invalid")

    def test_player_uses_only_owned_team_and_original_training_payload(self):
        values = battle_player_values(self.codec)
        state = fresh_state()
        common = tower_common(
            hero_entry(1001), hero_entry(1002, owner_id=PLAYER_ID),
        )
        common["user_level"] = 1  # ignored; admission uses projected 12009.
        original = deepcopy(common)
        player = battle.build_player(
            values, state, common, PLAYER_ID, channel=9, server=1,
        )
        self.codec.encode("p54_pb.sc_54003", player)
        self.assertEqual(common, original)
        info = player["player_info"]
        self.assertEqual(info["player_id"], PLAYER_ID)
        battle_info = info["player_battle_info"]
        self.assertEqual((battle_info["channel"], battle_info["server"], battle_info["level"]),
                         (9, 1, 46))
        self.assertEqual([row["hero_base_info"]["id"] for row in battle_info["hero_list"]],
                         [1001, 1002])
        first = battle_info["hero_list"][0]
        self.assertEqual(first["hero_base_info"]["weapon"]["servant_uid"], 7001)
        self.assertEqual(first["hero_base_info"]["servant"], {"id": 8001, "stage": 3})
        self.assertEqual(first["hero_base_info"]["skill"],
                         values[14009]["hero_info_list"][0]["hero_base_info"]["skill"])
        self.assertEqual([row["equip_id"] for row in first["equip_list"]], [9001, 9002])
        self.assertNotIn("mimir_info", battle_info)

    def test_common_info_and_entry_plan_reject_trials_npcs_bad_opts_and_unlocked_gates(self):
        values = battle_player_values(self.codec)
        state = fresh_state()
        good = tower_common(hero_entry(1001))
        invalid = []
        for field, value in (
            ("type", 8), ("activity_id", 1), ("battle_times", 2),
            ("index", 1), ("battle_vs", 0), ("dest", STAGE + 1000000),
            ("opts", [{"key": 1, "value": []}]),
        ):
            candidate = deepcopy(good)
            candidate[field] = value
            invalid.append(candidate)
        trial = deepcopy(good)
        trial["hero_list"][0]["hero_type"] = 2
        invalid.append(trial)
        npc_owner = deepcopy(good)
        npc_owner["hero_list"][0]["owner_id"] = PLAYER_ID + 1
        invalid.append(npc_owner)
        duplicate = tower_common(hero_entry(1001), hero_entry(1001, owner_id=PLAYER_ID))
        invalid.append(duplicate)
        unowned = tower_common(hero_entry(9999))
        invalid.append(unowned)
        for candidate in invalid:
            with self.subTest(common=candidate):
                self.assertBattleError(lambda c=candidate: battle.build_player(
                    values, state, c, PLAYER_ID, channel=9, server=1,
                ))

        under_level = deepcopy(values)
        under_level[12009]["user_level"] = 19
        fake_high_level = tower_common(hero_entry(1001))
        fake_high_level["user_level"] = 100
        self.assertBattleError(lambda: battle.build_player(
            under_level, state, fake_high_level, PLAYER_ID, channel=9, server=1,
        ), "entry-denied")

        gap_stage = tower_common(hero_entry(1001), stage=4010002)
        self.assertBattleError(lambda: battle.build_player(
            values, state, gap_stage, PLAYER_ID, channel=9, server=1,
        ), "entry-denied")

        locked = deepcopy(values)
        locked[14009]["hero_info_list"][0]["unlock"] = 0
        self.assertBattleError(lambda: battle.build_player(
            locked, state, good, PLAYER_ID, channel=9, server=1,
        ), "hero-not-owned")

    def test_engine_pending_identity_is_bound_to_the_single_session(self):
        connection = object()
        state, _effect = engine.apply(fresh_state(), "begin", {
            "stage_id": STAGE,
            "battle_id": 701,
            "hero_ids": [1001, 1002],
            "user_level": 46,
        }, 1793000000)
        identity = deepcopy(state["pending"])
        session = session_for(identity, connection=connection)
        self.assertEqual(battle._validate_lease(session, connection, PLAYER_ID, state), identity)

        wrong_connection = object()
        self.assertBattleError(lambda: battle._validate_lease(
            session, wrong_connection, PLAYER_ID, state,
        ), "lease-invalid")
        stale_state = fresh_state()
        self.assertBattleError(lambda: battle._validate_lease(
            session, connection, PLAYER_ID, stale_state,
        ), "pending-lease-stale")

        settled, _effect = engine.apply(state, "settle", {
            "token": identity["token"], "outcome": engine.OUTCOME_LOSS,
            "elapsed_ms": 5000, "dead_count": 2,
        }, 1793000001)
        response = ((54033, "p54_pb.sc_54033", {"result": 0}),)
        cached = session_for(identity, connection=connection, settled=True, response=response)
        cached.selection_snapshot["settled_state"] = deepcopy(settled)
        self.assertEqual(battle._validate_lease(cached, connection, PLAYER_ID, settled), identity)
        changed, _effect = engine.apply(settled, "begin", {
            "stage_id": STAGE, "battle_id": 704, "hero_ids": [1001], "user_level": 46,
        }, 1793000002)
        self.assertBattleError(lambda: battle._validate_lease(
            cached, connection, PLAYER_ID, changed,
        ), "cached-result-stale")

    def test_mode_report_maps_to_exact_tower_result_and_real_codec_shapes(self):
        identity = {
            "battle_id": 702,
            "save_id": SAVE_ID,
            "stage_id": STAGE,
            "hero_ids": [1001, 1002],
            "token": "a" * 64,
            "revision": 1,
            "area_id": 4010101,
            "user_level": 46,
            "frontier_before": None,
            "begin_time": 1793000000,
        }
        connection = object()
        session = session_for(identity, connection=connection)
        report = ModeReport(
            session.battle_id, PLAYER_ID, engine.OUTCOME_WIN, 12_345,
            (1,), (1,), dead_count=4,
        )
        body = battle._report_body(report, session, identity)
        self.assertEqual(body, {
            "token": identity["token"], "outcome": engine.OUTCOME_WIN,
            "elapsed_ms": 12_345, "dead_count": 4,
        })
        self.assertBattleError(lambda: battle._report_body(
            ModeReport(session.battle_id + 1, PLAYER_ID, 1, 1, (1,), (1,)), session, identity,
        ), "report-invalid")

        delivered = [{"id": 1, "num": 200}, {"id": 11139, "num": 30}]
        result = battle._battle_result(session, report, 1793000001, delivered)
        self.assertEqual(result["all_drop_list"], [{
            "battle_times": 1, "gain_list": delivered, "extra_list": [],
        }])
        self.codec.encode("p54_pb.sc_54033", {"result": 0, "battle_result": result})
        delivered[0]["num"] = 999
        self.assertEqual(result["all_drop_list"][0]["gain_list"][0]["num"], 200)

        loss = ModeReport(session.battle_id, PLAYER_ID, engine.OUTCOME_LOSS, 2100,
                          (1,), (1,), dead_count=3)
        loss_result = battle._battle_result(session, loss, 1793000002, [])
        self.assertEqual(loss_result["clear_times"], 0)
        self.assertEqual(loss_result["all_drop_list"][0]["gain_list"], [])
        self.codec.encode("p54_pb.sc_54033", {"result": 0, "battle_result": loss_result})
        self.assertBattleError(lambda: battle._battle_result(session, loss, 1793000002, delivered),
                               "loss-has-rewards")

    def test_preview_state_requires_the_projectors_five_field_wrapper(self):
        state, _effect = engine.apply(fresh_state(), "begin", {
            "stage_id": STAGE, "battle_id": 703, "hero_ids": [1001], "user_level": 46,
        }, 1793000000)
        wrapper = {
            "_provider": engine.render(state), "_fresh": True, "_state": state,
            "_effects": {}, "_changed": True,
        }
        self.assertEqual(battle._projected_state({"state": wrapper}), state)
        malformed = deepcopy(wrapper)
        malformed["_provider_updates"] = {}
        self.assertBattleError(lambda: battle._projected_state({"state": malformed}),
                               "preview-state-invalid")

    def test_entry_settlement_and_cached_retry_use_one_fake_adapter_writer_path(self):
        try:
            adapter = importlib.import_module("v5_server.business.h09_tower_adapter")
        except ModuleNotFoundError:
            self.skipTest("root-owned Tower adapter is not present yet")

        values = economy_values()
        values.update(battle_player_values(self.codec))
        values[12009] = {"user_level": 46}
        values[0] = {"fresh_policy_version": 10}
        values[-76] = {
            "version": 1, "save_id": SAVE_ID, "initial_time": 0,
            "origin": "fresh", "user_level": 46,
        }
        own, balances, sources = empty_own(), {}, {}
        projector = projector_mode.Projector(values)

        class SettingsStore:
            def __init__(self):
                self.value = {"revision": 1, "role_transactions": []}

            def snapshot(self):
                return self.value

        class Plan:
            def __init__(self):
                self._settings_store = SettingsStore()
                self.receipt_calls = []
                self.receipt_exists = False

                def receipt(key):
                    self.receipt_calls.append(key)
                    return {"used": True} if self.receipt_exists else None

                self._sqlite_runtime = SimpleNamespace(
                    store=SimpleNamespace(receipt=receipt)
                )
                self._battle_udp_port = 38920
                self.values = values
                self.own = own
                self.balances = balances
                self.sources = sources
                self.projector = projector
                self.candidate = None
                self.times = iter((1_793_000_000, 1_793_000_001, 1_793_000_002))

            def _now(self):
                return next(self.times)

        class Sessions:
            def __init__(self):
                self.session = None

            def issue(self, owner, player_id, *, stage_id, mode, selection_snapshot, wire_dest):
                self.session = SimpleNamespace(
                    battle_id=901,
                    player_id=player_id,
                    owner=owner,
                    stage_id=stage_id,
                    wire_dest=wire_dest,
                    mode=mode,
                    battle_times=1,
                    hero_ids=(),
                    selection_snapshot=selection_snapshot,
                    report=None,
                    settled=False,
                    response=None,
                )
                return self.session

            def cancel(self, _session):
                self.session = None

            def mark_settled(self, session, response):
                session.response = response
                session.settled = True

        plan = Plan()

        class Connection:
            def __init__(self):
                self._plan = plan
                self._base = SimpleNamespace(_broker=SimpleNamespace(_config=SimpleNamespace(
                    user_id=PLAYER_ID, channel_id=9, server_id=1,
                )))

        connection = Connection()
        sessions = Sessions()
        prepared = {}

        def observe(_plan, settings, now, *, player=False):
            del player
            state = plan.projector.current(plan.values, plan.balances, plan.sources, now)
            return {
                "settings": settings, "now": now, "projector": plan.projector,
                "state": state, "values": plan.values, "own": plan.own,
                "balances": plan.balances, "sources": plan.sources,
            }

        def preview(_plan, settings, now, action, body, *, observation):
            tx = projector_mode.make_intent(
                observation["projector"], action, body,
                {"equipment_uids": [], "servant_uids": []}, now,
                observation["own"], observation["values"],
                observation["balances"], observation["sources"],
            )
            candidate, next_own, next_balances, next_sources = projector_mode.evaluate_transition(
                observation["projector"], tx, observation["own"], observation["values"],
                observation["balances"], observation["sources"],
            )
            prepared["candidate"] = (candidate, next_own, next_balances, next_sources)
            return tx, candidate.private_response_dto(), []

        def batch(_connection, _frame, rows, *, transaction=None, revision=None):
            if transaction is not None:
                self.assertEqual(revision, plan._settings_store.value["revision"])
                candidate, next_own, next_balances, next_sources = prepared.pop("candidate")
                plan.projector = candidate
                plan.own, plan.balances, plan.sources = next_own, next_balances, next_sources
                plan.projector.render_into(plan.values)
                updated = deepcopy(plan._settings_store.value)
                updated["revision"] += 1
                updated["role_transactions"].append(deepcopy(transaction))
                plan._settings_store.value = updated
            return rows

        with patch.object(adapter, "available", return_value=True), \
                patch.object(adapter, "observe", side_effect=observe), \
                patch.object(adapter, "preview", side_effect=preview), \
                patch("v5_server.business.h08_seizure_battle._batch", side_effect=batch):
            start_rows = battle.enter(connection, object(), {
                "is_restarted_battle": 0,
                "common_info": tower_common(hero_entry(1001)),
            }, sessions)
            self.assertEqual([row[0] for row in start_rows], [54031, 54003, 54007])
            player_row = next(row[2] for row in start_rows if row[0] == 54003)
            self.codec.encode("p54_pb.sc_54003", player_row)
            session = sessions.session
            self.assertEqual(session.mode, "tower")
            self.assertEqual(session.hero_ids, (1001,))
            self.assertEqual(session.selection_snapshot["identity"]["battle_id"], session.battle_id)
            self.assertEqual(len(plan.receipt_calls), 1)
            self.assertEqual(json.loads(plan.receipt_calls[0]),
                             json.loads(canonical(receipts.battle_key(
                                 SAVE_ID, "begin", session.battle_id)).decode("ascii")))
            plan.receipt_exists = True
            self.assertBattleError(lambda: battle._check_begin_receipt(
                plan, SAVE_ID, session.battle_id,
            ), "battle-id-already-used")
            plan.receipt_exists = False

            session.report = ModeReport(
                session.battle_id, PLAYER_ID, engine.OUTCOME_WIN, 12_000,
                (1,), (1,), dead_count=2,
            )
            result_rows = battle.settle(connection, object(), session, sessions)
            self.assertEqual(result_rows[-1][0], 54033)
            body = result_rows[-1][2]
            self.codec.encode("p54_pb.sc_54033", body)
            result = body["battle_result"]
            self.assertEqual(result["dest"], STAGE)
            self.assertEqual(result["result"], engine.OUTCOME_WIN)
            self.assertEqual(result["all_drop_list"][0]["gain_list"],
                             data.get_stage(STAGE)["rewards"])
            self.assertTrue(session.settled)
            commits = len(plan._settings_store.value["role_transactions"])

            cached = battle.settle(connection, object(), session, sessions)
            self.assertEqual([row[0] for row in cached], [54033])
            self.assertEqual(len(plan._settings_store.value["role_transactions"]), commits)


if __name__ == "__main__":
    unittest.main()
