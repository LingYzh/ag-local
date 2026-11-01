from __future__ import annotations

from copy import deepcopy
import unittest

from v5_server.business import h07_passport
from v5_server.business import h07_task_rewards


_START = 1_789_592_401
_END = 1_794_430_800
_NOW = 1_792_203_896


def _status(*, pay_level=201, weekly_gain_exp=0, receive_info=None, list_id=20033):
    value = {
        "battlepass_list_id": list_id,
        "end_timestamp": _END,
        "is_start": 1,
        "next_refresh_timestamp": _END,
        "pay_level": pay_level,
        "start_timestamp": _START,
        "weekly_gain_exp": weekly_gain_exp,
    }
    if receive_info is not None:
        value["receive_info"] = deepcopy(receive_info)
    return value


def _values(*, xp=0, tasks=(), pay_level=201):
    currencies = [{"id": 1, "num": 1980}]
    if xp is not None:
        currencies.append({"id": 14, "num": xp})
    return {
        10503: {"timestamp": _NOW},
        15009: {"currency_list": currencies},
        17009: {"material_list": []},
        28001: {"assignment_list": deepcopy(list(tasks))},
        34031: _status(pay_level=pay_level),
    }


def _row(task_id, progress, complete_flag=0):
    return {
        "id": task_id,
        "progress": progress,
        "complete_flag": complete_flag,
        "expired_timestamp": 0,
    }


class PassportProjectorTests(unittest.TestCase):
    def test_current_targets_and_static_rewards_are_bounded(self):
        values = _values()
        targets = h07_passport.allowed_passport_targets(values)
        self.assertEqual(targets["passport_level_buy"], {1})
        self.assertEqual(targets["passport_reward"], set(range(33001, 33071)))
        self.assertEqual(len(h07_passport.LEVEL_REWARDS), 70)
        self.assertTrue(all(item_id in h07_passport.ITEM_SOURCES
                            for tracks in h07_passport.LEVEL_REWARDS.values()
                            for track in tracks for item_id, _amount in track))
        self.assertEqual(h07_passport.allowed_passport_targets({}), {})
        values[34031]["battlepass_list_id"] = 20034
        self.assertEqual(h07_passport.allowed_passport_targets(values), {})

    def test_buy_level_clamps_to_remaining_and_uses_accepted_cost(self):
        values = _values(xp=69_000)
        projector = h07_passport.PassportProjector(values)
        balances = {1: 1000, 14: 69_000}
        sources = {1: 15009, 14: 15009}
        rewards = projector.apply({
            "kind": "passport_level_buy", "target_id": 1,
            "items": [{"id": 14, "num": 70}], "timestamp": _NOW,
        }, balances, sources)
        self.assertEqual(rewards, [{"id": 14, "num": 1000}])
        self.assertEqual(balances, {1: 850, 14: 70_000})
        self.assertEqual(projector.weekly_gain_exp, 1000)

    def test_missing_xp_starts_at_zero_and_grants_wallet_item14(self):
        values = _values(xp=None)
        projector = h07_passport.PassportProjector(values)
        balances = {1: 150}
        rewards = projector.apply({
            "kind": "passport_level_buy", "target_id": 1,
            "items": [{"id": 14, "num": 1}], "timestamp": _NOW,
        }, balances, {1: 15009, 14: 15009})
        self.assertEqual(rewards, [{"id": 14, "num": 1000}])
        self.assertEqual(balances, {1: 0, 14: 1000})
        self.assertEqual(projector.weekly_gain_exp, 1000)

    def test_insufficient_currency_does_not_mutate_buy_projection(self):
        values = _values(xp=None)
        projector = h07_passport.PassportProjector(values)
        balances = {1: 149, 14: 0}
        before = deepcopy(balances)
        with self.assertRaisesRegex(ValueError, "insufficient-currency"):
            projector.apply({
                "kind": "passport_level_buy", "target_id": 1,
                "items": [{"id": 14, "num": 1}], "timestamp": _NOW,
            }, balances, {1: 15009, 14: 15009})
        self.assertEqual(balances, before)

    def test_missing_material_provider_rolls_back_claim_metadata_and_sources(self):
        values = _values(xp=1000)
        values.pop(17009)
        projector = h07_passport.PassportProjector(values)
        balances = {1: 0, 14: 1000, 20003: 0}
        sources = {1: 15009, 14: 15009}
        before_balances = deepcopy(balances)
        before_sources = deepcopy(sources)
        with self.assertRaisesRegex(ValueError, "item-provider"):
            projector.apply({
                "kind": "passport_reward", "target_id": 33001,
                "items": [], "timestamp": _NOW,
            }, balances, sources)
        self.assertEqual(balances, before_balances)
        self.assertEqual(sources, before_sources)
        self.assertEqual(projector.receive_info, [])

    def test_only_xp_task_reward_requires_an_active_passport_window(self):
        projector = h07_passport.PassportProjector(_values())
        expired = _END + 1
        projector.observe_rewards({
            "kind": "task_reward", "target_id": 6005,
            "items": [], "timestamp": expired,
        }, [{"id": 22, "num": 10}])
        with self.assertRaisesRegex(ValueError, "season-expired"):
            projector.observe_rewards({
                "kind": "task_reward", "target_id": 71001,
                "items": [], "timestamp": expired,
            }, [{"id": 14, "num": 200}])

    def test_paid_claim_returns_unclaimed_free_and_paid_tracks(self):
        values = _values(xp=1200)
        projector = h07_passport.PassportProjector(values)
        balances = {1: 0, 14: 1200, 20003: 4}
        sources = {1: 15009, 14: 15009, 20003: 17009}
        rewards = projector.apply({
            "kind": "passport_reward", "target_id": 33001,
            "items": [{"id": 1, "num": 1}], "timestamp": _NOW,
        }, balances, sources)
        self.assertEqual(rewards, [{"id": 20003, "num": 2}, {"id": 1, "num": 1000}])
        self.assertEqual(balances[20003], 6)
        self.assertEqual(balances[1], 1000)
        self.assertEqual(projector.receive_info, [
            {"id": 33001, "is_pay": 0}, {"id": 33001, "is_pay": 1},
        ])

    def test_paid_claim_can_follow_free_claim_without_double_free_reward(self):
        values = _values(xp=1000)
        projector = h07_passport.PassportProjector(values)
        balances = {1: 0, 14: 1000, 20003: 0}
        sources = {1: 15009, 14: 15009, 20003: 17009}
        free = projector.apply({
            "kind": "passport_reward", "target_id": 33001,
            "items": [], "timestamp": _NOW,
        }, balances, sources)
        paid = projector.apply({
            "kind": "passport_reward", "target_id": 33001,
            "items": [{"id": 1, "num": 1}], "timestamp": _NOW + 1,
        }, balances, sources)
        self.assertEqual(free, [{"id": 20003, "num": 2}])
        self.assertEqual(paid, [{"id": 1, "num": 1000}])

    def test_paid_claim_requires_current_entitlement_and_replay_is_read_only_for_wallets(self):
        values = _values(xp=1000, pay_level=0)
        projector = h07_passport.PassportProjector(values)
        balances = {1: 0, 14: 1000, 20003: 0}
        before = deepcopy(balances)
        with self.assertRaisesRegex(ValueError, "paid-track-locked"):
            projector.apply({
                "kind": "passport_reward", "target_id": 33001,
                "items": [{"id": 1, "num": 1}], "timestamp": _NOW,
            }, balances, {1: 15009, 14: 15009, 20003: 17009})
        self.assertEqual(balances, before)

    def test_overlay_replays_task_xp_buy_and_dual_claim_without_replacing_wallet(self):
        values = _values(xp=None, tasks=[_row(71001, 1)])
        settings = {"role_transactions": [
            {"kind": "task_reward", "target_id": 71001, "items": [], "timestamp": _NOW},
            {"kind": "passport_level_buy", "target_id": 1,
             "items": [{"id": 14, "num": 1}], "timestamp": _NOW + 1},
            {"kind": "passport_reward", "target_id": 33001,
             "items": [{"id": 1, "num": 1}], "timestamp": _NOW + 2},
        ]}
        wallet_before = deepcopy(values[15009])
        h07_passport.render_passport_overlay(values, settings, _NOW + 2)
        self.assertEqual(values[34031]["weekly_gain_exp"], 1200)
        self.assertEqual(values[34031]["receive_info"], [
            {"id": 33001, "is_pay": 0}, {"id": 33001, "is_pay": 1},
        ])
        self.assertEqual(values[15009], wallet_before)

    def test_item22_daily_reward_advances_passport_task_71002(self):
        values = _values(tasks=[_row(6005, 1), _row(71002, 20)])
        values[23009] = {"total_exp": 0}
        values[28019] = {"pt_list": [{
            "activity_pt_id": 1, "active_point": 20, "get_id_list": [],
        }]}
        balances = {item_id: 0 for item_id in h07_task_rewards.ITEM_SOURCES}
        sources = dict(h07_task_rewards.ITEM_SOURCES)
        projector = h07_task_rewards.TaskProjector(values)
        rewards, _progress = projector.claim_task(
            {"id": 6005, "timestamp": _NOW}, balances, sources,
        )
        self.assertIn({"id": 22, "num": 10}, rewards)
        self.assertEqual(projector.tasks[71002]["progress"], 30)

    def test_daily_reset_rearms_passport_login_and_clears_existing_type7_rows(self):
        values = _values(tasks=[
            _row(6001, 1, 1), _row(71001, 1, 1), _row(71002, 45), _row(71003, 7),
        ])
        projector = h07_task_rewards.TaskProjector(values)
        projector.advance(_NOW + 86400)
        self.assertEqual(projector.tasks[6001], _row(6001, 1))
        self.assertEqual(projector.tasks[71001], _row(71001, 1))
        self.assertEqual(projector.tasks[71002], _row(71002, 0))
        self.assertEqual(projector.tasks[71003], _row(71003, 0))


if __name__ == "__main__":
    unittest.main()
