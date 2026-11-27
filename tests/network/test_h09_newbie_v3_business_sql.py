"""Natural business-event facts on generated authenticated V11 saves.

The fixture is disposable and synthetic. It uses the modern fresh-save
factory, real Codec and outer frames, original RPC previews, task owners, and
the SQLite writer. It does not alter the generated seed or runtime state.
"""
from pathlib import Path
from random import Random
import json
import tempfile
from unittest import TestCase
from unittest.mock import patch

from v5_server.business import h09_newbie_v3_data as newbie_data
from v5_server.network.framing import (
    ClientFrame, decode_client_frame, encode_client_frame,
)

from tests.network.test_h09_newbie_v3_sql import (
    _ModernSqlFixture, _modern_factory_namespace, _NOW, _QA_DIR,
)


class NewbieV3BusinessSqlTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(
            dir=_QA_DIR, prefix="newbie-sql-business-",
        )
        self.addCleanup(self.temp.cleanup)
        self.fx, self.namespace = self._make_fixture("primary")

    def _make_fixture(self, name):
        output_dir = Path(self.temp.name) / name
        output_dir.mkdir()
        namespace = _modern_factory_namespace(output_dir, _NOW)
        self.addCleanup(
            setattr, namespace["auth"], "NOW", namespace["previous_auth_now"],
        )
        fixture = _ModernSqlFixture(namespace, skip=True)
        self.addCleanup(fixture.close)
        return fixture, namespace

    def _assert_owners(self):
        summary = self.fx.state_summary()
        self.assertEqual(summary["role_tasks"], summary["published_tasks"])
        return summary

    def _assert_task(self, summary, task_id, progress):
        self.assertEqual(summary["role_tasks"][task_id]["progress"], progress)
        self.assertEqual(summary["published_tasks"][task_id]["progress"], progress)

    @staticmethod
    def _owned_hero_ids(own):
        return {
            row["hero_base_info"]["id"]
            for row in own.get("hero_info_list", [])
            if type(row) is dict and row.get("unlock") == 1
            and type(row.get("hero_base_info")) is dict
            and type(row["hero_base_info"].get("id")) is int
        }

    @staticmethod
    def _new_receipts(before, after):
        old_keys = {row[0] for row in before["receipts"]}
        return [row for row in after["receipts"] if row[0] not in old_keys]

    @staticmethod
    def _tail_role_events(fx, after, count):
        backend = fx.plan._settings_store.backend
        head = backend.heads["role"]
        return list(backend.read_history(head, after, count))

    def test_actual_sign_tickets_draw_execute_ack_retransmit_and_cold_replay(self):
        # Form 1184 shares the starter archive 1084. Form 1068 introduces
        # its own archive, which needs one observation on the next login.
        self._check_draw_cold_replay(4, {1068, 1184}, {1068})

    def test_draw_shared_archive_unlock_cold_replay_without_recovery_write(self):
        self._check_draw_cold_replay(63, {1184}, set())

    def _check_draw_cold_replay(self, seed, expected_unlocks, expected_new_archives):
        from v5_server.business.h08_canteen_claim import REPLAY_KEY

        fx = self.fx
        fx.open()
        initial = self._assert_owners()
        self.assertEqual(fx.plan._sqlite_runtime.role_state["balances"].get(5, 0), 0)
        self._assert_task(initial, 160158, 0)

        # Slot 1 is an actual native sign claim. The next server game-day is
        # reached by advancing only the fixture clock, then claiming slot 2.
        first_sign, first_frames, _ = fx.call(59012, {})
        self.assertEqual(first_sign["result"], 0)
        self.assertEqual(first_sign["reward_list"], newbie_data.get_sign_reward(1))
        self.assertIn(59013, [row.command for row in first_frames])
        after_first_sign = self._assert_owners()
        self._assert_task(after_first_sign, 160158, 0)

        fx.auth.NOW = _NOW + 86400
        fx.reconnect()
        after_maintenance = self._assert_owners()
        maintenance_delta = (
            after_maintenance["frontier"]["role"]
            - after_first_sign["frontier"]["role"]
        )
        maintenance = self._tail_role_events(
            fx, after_first_sign["frontier"]["role"], maintenance_delta,
        )
        maintenance_kinds = [row["kind"] for row in maintenance]
        self.assertIn("canteen_recovery", maintenance_kinds, repr(maintenance_kinds))
        recovery = next(row for row in maintenance if row["kind"] == "canteen_recovery")
        self.assertEqual(recovery["request"], {"mode": "observe"})
        self.assertEqual(after_maintenance["own"], after_first_sign["own"])
        self.assertEqual(after_maintenance["profile"], after_first_sign["profile"])

        ticket_claim, sign_frames, _ = fx.call(59012, {})
        self.assertEqual(ticket_claim["result"], 0)
        self.assertEqual(ticket_claim["reward_list"], newbie_data.get_sign_reward(2))
        self.assertEqual(ticket_claim["reward_list"], [{"id": 5, "num": 10}])
        self.assertIn(59013, [row.command for row in sign_frames])
        after_tickets = self._assert_owners()
        self._assert_task(after_tickets, 160158, 0)
        self.assertEqual(fx.plan._sqlite_runtime.role_state["balances"].get(5), 10)

        before_draw = fx.state_summary()
        draw_frontier = before_draw["frontier"]["role"]
        with patch("secrets.SystemRandom", return_value=Random(seed)):
            draw_reply, draw_frames, draw_frame = fx.call(16010, {
                "type": 10, "pool": 3000801, "cost": {"id": 5, "num": 10},
            })
        self.assertEqual(draw_reply["result"], 0)
        self.assertEqual(len(draw_reply["item"]), 10)
        self.assertIn(16011, [row.command for row in draw_frames])
        after_execute = self._assert_owners()
        self._assert_task(after_execute, 160158, 10)
        self.assertEqual(after_execute["frontier"]["role"], draw_frontier + 1)
        draw_event = self._tail_role_events(fx, draw_frontier, 1)
        self.assertEqual(len(draw_event), 1)
        self.assertEqual(draw_event[0]["kind"], "draw_execute")
        self.assertEqual(len(draw_event[0]["request"]["rows"]), 10)
        self.assertEqual(fx.plan._sqlite_runtime.role_state["balances"].get(5), 0)
        intent_id = draw_event[0]["request"]["intent_id"]
        newly_owned = (
            self._owned_hero_ids(after_execute["own"])
            - self._owned_hero_ids(before_draw["own"])
        )
        self.assertEqual(newly_owned, expected_unlocks)
        execute_receipts = self._new_receipts(before_draw, after_execute)
        execute_families = [row[1] for row in execute_receipts]
        self.assertEqual(execute_families.count("draw_execute"), 1)
        self.assertLessEqual(set(execute_families), {"draw_execute", "hero_unlock"})
        hero_receipts = [row for row in execute_receipts if row[1] == "hero_unlock"]
        self.assertEqual(len(hero_receipts), len(newly_owned))
        hero_payloads = [json.loads(row[5].decode("utf-8")) for row in hero_receipts]
        self.assertEqual({row["hero_id"] for row in hero_payloads}, newly_owned)
        self.assertEqual({row["draw_intent_id"] for row in hero_payloads},
                         {intent_id} if newly_owned else set())
        for receipt in execute_receipts:
            self.assertEqual(receipt[4], "mutation")
            self.assertGreater(receipt[3], 0)
            self.assertIsInstance(json.loads(receipt[5].decode("utf-8")), dict)

        # Exact same packet/index is an unacknowledged retransmission: the
        # persisted result is replayed without a second SQL commit or fact.
        retry_frames = fx.handle(draw_frame)
        for outbound in retry_frames:
            fx.assert_frame_roundtrip(outbound)
        fx.game.responses_sent(retry_frames)
        retry_reply = fx.plan._codec.decode(
            "p16_pb.sc_16011",
            next(row for row in retry_frames if row.command == 16011).body,
        )
        self.assertEqual(retry_reply, draw_reply)
        self.assertEqual(self._assert_owners(), after_execute)

        # The native heartbeat carries the ACK for the last response frame and
        # durably writes the original draw_confirm transaction (no c700 fact).
        heartbeat_body = fx.plan._codec.encode(
            "p10_pb.cs_10050", {"need_request": 1},
        )
        heartbeat = decode_client_frame(encode_client_frame(ClientFrame(
            10050, 0, retry_frames[-1].server_index, heartbeat_body, 8,
        )))
        ack_frames = fx.handle(heartbeat)
        for outbound in ack_frames:
            fx.assert_frame_roundtrip(outbound)
        fx.game.responses_sent(ack_frames)
        after_ack = self._assert_owners()
        self._assert_task(after_ack, 160158, 10)
        self.assertEqual(after_ack["frontier"]["role"], draw_frontier + 2)
        ack_event = self._tail_role_events(
            fx, after_execute["frontier"]["role"], 1,
        )
        self.assertEqual(len(ack_event), 1)
        self.assertEqual(ack_event[0]["kind"], "draw_confirm")
        self.assertEqual(after_ack["receipts"], after_execute["receipts"])

        stable = fx.state_summary()
        recovery = fx.plan._sqlite_runtime.role_state["gear_projectors"][REPLAY_KEY]
        anchors_before = dict(recovery._recovery_state)
        self.assertIn(1084, anchors_before)
        self.assertTrue(expected_new_archives.isdisjoint(anchors_before))
        fx.cold()
        cold_state = fx.state_summary()
        recovery = fx.plan._sqlite_runtime.role_state["gear_projectors"][REPLAY_KEY]
        expected_anchors = dict(anchors_before)
        for archive in expected_new_archives:
            expected_anchors[archive] = {"version": 2, "anchor": fx.auth.NOW, "carry": 0}
        self.assertEqual(recovery._recovery_state, expected_anchors)
        cold_delta = cold_state["frontier"]["role"] - stable["frontier"]["role"]
        if expected_new_archives:
            self.assertEqual(cold_delta, 1)
            cold_maintenance = self._tail_role_events(
                fx, stable["frontier"]["role"], 1,
            )
            self.assertEqual(len(cold_maintenance), 1)
            self.assertEqual(cold_maintenance[0]["kind"], "canteen_recovery")
            self.assertEqual(cold_maintenance[0]["request"], {"mode": "observe"})
        else:
            self.assertEqual(cold_state, stable)
        for field in ("role_tasks", "published_tasks", "own", "profile",
                      "item_inventory", "material_inventory", "servants",
                      "receipts", "newbie"):
            self.assertEqual(cold_state[field], stable[field], field)
        self._assert_task(cold_state, 160158, 10)
        projector = fx.plan._sqlite_runtime.role_state["gear_projectors"][16015]
        self.assertIsNone(getattr(projector, "_draw_pending", None))
        fx.cold()
        self.assertEqual(fx.state_summary(), cold_state)

    def test_actual_distinct_configured_shop_purchases_saturate_c600_once(self):
        fx = self.fx
        fx.open()
        initial = self._assert_owners()
        self._assert_task(initial, 160146, 0)

        # Both goods are in the actual generated shop stock at buy_times=0.
        # These pinned catalog rows explicitly mark zero price as free_price;
        # each purchase still runs the original authenticated 20012 preview.
        purchases = (
            (4, 4034501, {"id": 1, "num": 0}),
            (5, 5000007, {"id": 1, "num": 0}),
        )
        previous = initial
        for shop_id, goods_id, cost in purchases:
            with self.subTest(shop=shop_id, goods=goods_id):
                response, frames, _ = fx.call(20012, {
                    "shop_id": shop_id, "buy_source": 0,
                    "buy_goods_list": [{
                        "buy_id": goods_id, "buy_num": 1,
                        "cost_items": [cost], "buy_type": 0,
                    }],
                })
                self.assertEqual(response["result"], 0,
                                 repr(getattr(fx.game, "_events", [])[-5:]))
                self.assertIn(20013, [row.command for row in frames])
                accepted = self._assert_owners()
                self._assert_task(accepted, 160146, 1)
                self.assertEqual(
                    accepted["frontier"]["role"],
                    previous["frontier"]["role"] + 1,
                )
                purchase_event = self._tail_role_events(
                    fx, previous["frontier"]["role"], 1,
                )
                self.assertEqual([row["kind"] for row in purchase_event],
                                 ["configured_shop_purchase"])
                # These ordinary consumable purchases have a typed role
                # transaction; the receipt catalog intentionally defines no
                # permanent receipt family for them.
                self.assertEqual(accepted["receipts"], previous["receipts"])
            previous = accepted

        stable = fx.state_summary()
        self.assertEqual(stable["role_tasks"][160146]["progress"], 1)
        fx.cold()
        self.assertEqual(fx.state_summary(), stable)

    def test_daily_shop_query_and_refresh_never_advance_c600(self):
        fx = self.fx
        fx.open()
        initial = self._assert_owners()
        self._assert_task(initial, 160146, 0)

        query, _, _ = fx.call(20016, {})
        self.assertIn(query["result"], (0, 2))
        after_query = self._assert_owners()
        self.assertEqual(after_query, initial)
        self._assert_task(after_query, 160146, 0)

        refresh, _, _ = fx.call(20014, {"shop_id": 2})
        self.assertIn(refresh["result"], (0, 2))
        after_refresh = self._assert_owners()
        self._assert_task(after_refresh, 160146, 0)
        if refresh["result"] == 0:
            self.assertEqual(
                after_refresh["frontier"]["role"],
                after_query["frontier"]["role"] + 1,
            )
            events = self._tail_role_events(
                fx, after_query["frontier"]["role"], 1,
            )
            self.assertEqual([row["kind"] for row in events], ["daily_shop_refresh"])
            self.assertEqual(after_refresh["receipts"], after_query["receipts"])
        else:
            self.assertEqual(after_refresh, after_query)

    def test_ordinary_gift_is_not_attempted_without_real_fresh_inventory(self):
        fx = self.fx
        fx.open()
        initial = self._assert_owners()
        balances = fx.plan._sqlite_runtime.role_state["balances"]
        self.assertEqual({ident: balances.get(ident, 0)
                          for ident in (50002, 50007, 50017)},
                         {50002: 0, 50007: 0, 50017: 0})
        from v5_server.business.h07_progression import _story_allowed
        catalog = fx.plan._progression_catalog
        settings = fx.plan._settings_store.snapshot()
        allowed_archive_stories = [
            (ident, row.get("archive_id"), row.get("super_index"))
            for ident, row in catalog._story_index.items()
            if row.get("archive_id")
            and _story_allowed(fx.game, catalog, row, settings)
        ]
        self.assertEqual(allowed_archive_stories, [])
        self._assert_task(initial, 160159, 0)
        self._assert_task(initial, 160205, 0)

        # A fresh V11 account has no natural gift stack and the pinned fresh
        # catalog has no allowed archive story. Do not construct a favor_gift
        # transaction or forge archive EXP to force either event.
        from v5_server.business.h07_mail_attachments import allowed_mail_targets
        self.assertEqual(allowed_mail_targets(fx.plan._navigation_catalog), set())

    def test_fresh_v11_baseline_has_no_station_or_resource_battle_entry_owner(self):
        fx = self.fx
        fx.open()
        from v5_server.business.h07_gear_rpc import _seed_values
        from v5_server.business import h08_equip_battles, h08_resource_battles
        from v5_server.business import h07_task_rewards

        seed = _seed_values(fx.plan)
        self.assertNotIn(67001, seed)
        self.assertNotIn(25009, seed)
        values = fx.plan._role_replay_values(
            fx.plan._settings_store.snapshot(), fx.plan._now(),
        )
        equipment = values.get(13009, {})
        self.assertEqual(equipment.get("equip_list", []), [])
        self.assertEqual(
            values.get(17009, {}).get("material_list", []),
            [{"id": 40102, "num": 1}, {"id": 40301, "num": 10}],
        )

        total_exp = values[23009]["total_exp"]
        actual_level = h07_task_rewards.level_for_total_exp(total_exp)
        self.assertEqual(actual_level, 11)
        self.assertFalse(h08_resource_battles.entry_allowed(values, 2010101))
        self.assertTrue(all(
            not h08_equip_battles.entry_allowed(values, stage_id, sweep=False)
            for stage_id in h08_equip_battles.rules.SUPPORTED_STAGE_IDS
        ))
        self.assertNotIn(67001, fx.plan._sqlite_runtime.role_state["gear_projectors"])
        summary = self._assert_owners()
        self.assertEqual(summary["role_tasks"], summary["published_tasks"])

