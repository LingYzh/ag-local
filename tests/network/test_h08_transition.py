from copy import deepcopy
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business import h07_equipment_enchant as equipment_enchant
from v5_server.business import h07_equipment_rules as equipment_rules
from v5_server.business import h07_role_transactions, h07_settings_store, h07_task_rewards
from v5_server.business import h08_transition as transition
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


def _gear_row(equip_id, hero_id, slot_id, level=40):
    prefab_id = next(
        prefab_id for prefab_id, config in sorted(equipment_rules.PREFABS.items())
        if config["pos"] == slot_id and any(cap >= max(level, 1) for cap in config["max_level"])
    )
    config = equipment_rules.PREFABS[prefab_id]
    stage = next(index for index, cap in enumerate(config["max_level"]) if cap >= level)
    exp_index = level - 1
    exp = equipment_rules.EXP_THRESHOLDS[config["star"]][exp_index]
    row = {"equip_id": equip_id, "prefab_id": prefab_id, "hero_id": hero_id,
           "now_break_level": stage, "exp": exp}
    if equipment_enchant._gear_level(row) != level:
        raise AssertionError(f"bad fixture gear level for {row}")
    return row


def fixture(hero_ids=(1001, 1011), *, levels=None, transition_rows=None, wallet=None):
    levels = levels or {}
    transition_rows = transition_rows or {}
    hero_rows, equip_rows = [], []
    next_equip_id = 100
    for hero_id in hero_ids:
        equipped = []
        for slot_id in range(1, 7):
            equip_id = next_equip_id
            next_equip_id += 1
            equipped.append({"pos": slot_id, "equip_id": equip_id})
            equip_rows.append(_gear_row(equip_id, hero_id, slot_id,
                                        levels.get((hero_id, slot_id), 40)))
        base = {"id": hero_id, "exclusive_skill_list": deepcopy(transition_rows.get(hero_id, []))}
        hero_rows.append({"unlock": 1, "hero_base_info": base, "equip": equipped})
    values = {
        13009: {"is_init": 0, "equip_list": equip_rows},
        15009: {"currency_list": []},
        17009: {"material_list": []},
    }
    balances = {2: 100000, 41301: 1000, 41302: 1000, 41303: 1000}
    if wallet:
        balances.update(wallet)
    sources = {item_id: (15009 if item_id == 2 else 17009) for item_id in balances}
    return {"hero_info_list": hero_rows}, values, balances, sources


def _hero(own, hero_id):
    return next(row for row in own["hero_info_list"]
                if row["hero_base_info"]["id"] == hero_id)


_NOW = 1_800_000_000
_SCHEMA_PATH = (
    ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
)


def _role_values():
    skill_id = min(transition.rules.HERO_SLOT_SKILLS[1001][1])
    own, values, balances, sources = fixture((1001,), transition_rows={1001: [{
        "slot_id": 1,
        "skill_list": [{"skill_id": skill_id, "skill_level": 1}],
        "talent_points": 4,
    }]})
    values[14009] = own
    values[10503] = {"timestamp": _NOW - 1}
    values[15009]["currency_list"] = [{"id": 2, "num": balances[2]}]
    values[17009]["material_list"] = [
        {"id": item_id, "num": amount}
        for item_id, amount in sorted(balances.items()) if sources[item_id] == 17009
    ]
    values[28001] = {"assignment_list": [{
        "id": 100014, "progress": 1000, "complete_flag": 0, "expired_timestamp": 0,
    }]}
    return values, balances, sources, skill_id


class _FakeBaseConnection:
    state = "authenticated"
    events = ()


class _TransitionRolePlan:
    def __init__(self, path, codec, values, balances, sources):
        self._codec = codec
        self._now_value = _NOW
        self._values = deepcopy(values)
        self._seed = {"records": [
            {"command": command, "values": deepcopy(value)}
            for command, value in values.items()
        ]}
        self._base_balances = dict(balances)
        self._base_sources = dict(sources)
        self._content = {"starter": {"skin_id": 1}}
        self._role_transactions_enabled = True
        seed_values = {
            row["command"]: row["values"] for row in self._seed["records"]
        }
        role_targets = h07_role_transactions.allowed_role_targets(self._values[14009])
        from v5_server.business.h07_gear_rpc import allowed_targets as gear_targets
        role_targets.update(gear_targets(seed_values))
        self._settings_store = h07_settings_store.SettingsStore(
            path,
            binding={
                "session_config_sha256": "1" * 64,
                "seed_sha256": "2" * 64,
                "content_config_sha256": "3" * 64,
            },
            allowed_skins={},
            allowed_scenes=set(),
            allowed_bgm=set(),
            allowed_role_targets=role_targets,
            allowed_role_item_ids=set(self._base_balances),
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids=set(),
            enable_role_transactions=True,
        )

    def _now(self):
        return self._now_value

    def _daily_sign_snapshot(self, now, settings, *, include_role_transactions=True):
        return None, [], dict(self._base_balances), dict(self._base_sources)

    def _role_projection(self, now, settings, balances, sources, **kwargs):
        return h07_role_transactions.project_role_transactions(
            self._values, settings, now, balances, sources, **kwargs
        )

    def _save_setting(self, kind, *values):
        if kind != "role_transaction":
            raise AssertionError(f"unexpected setting kind: {kind}")
        transaction, revision = values
        self._settings_store.commit_role_transaction(
            transaction, expected_revision=revision
        )


class _TransitionRpcHarness:
    def __init__(self, path, codec, values, balances, sources):
        self.plan = _TransitionRolePlan(path, codec, values, balances, sources)
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game"
        )
        self.connection._state = "initialized"

    def request(self, command, index, server_index, values):
        body = self.plan._codec.encode(
            f"p{command // 1000}_pb.cs_{command}", values
        )
        frame = ClientFrame(command, index, server_index, body, 8)
        return frame, self.connection._handle_extension_rpc(frame)


class TransitionTests(unittest.TestCase):
    def test_frozen_rules_and_rpc_contract(self):
        self.assertEqual(set(transition.RPC_SPECS), {14112, 14114})
        self.assertEqual(transition.PROVIDER_COMMAND, 14009)
        self.assertEqual(transition.DEPENDENCY_PROVIDER_COMMANDS, (13009,))
        self.assertTrue(transition.NO_TASK_EFFECT)
        self.assertEqual(
            transition.TASK_TRANSACTION_KINDS,
            frozenset({"transition_gift_pt_upgrade"}),
        )
        self.assertTrue(transition.RESULT_ONLY_RESPONSE)
        self.assertFalse(transition.NOTIFY_HERO)
        self.assertFalse(transition.NOTIFY_PROVIDER)
        self.assertEqual(transition.rules.SLOT_COUNT, 6)
        self.assertEqual(transition.rules.EQUIPMENT_UNLOCK_LEVEL, 40)
        self.assertEqual(transition.rules.MAX_DISTINCT_SKILLS, 2)
        self.assertEqual(transition.rules.MAX_TALENT_POINTS, 6)
        self.assertEqual(len(transition.rules.HERO_SLOT_SKILLS), 87)
        canonical = json.dumps(
            transition.RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        self.assertEqual(transition.RULES_SHA256, sha256(canonical).hexdigest())
        canonical_rules = json.dumps(
            transition.rules.RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")
        self.assertEqual(transition.rules.RULES_SHA256, sha256(canonical_rules).hexdigest())

    def test_point_upgrade_accumulates_cost_and_commits_atomically(self):
        own, values, balances, sources = fixture((1001,), transition_rows={1001: [{
            "slot_id": 1, "skill_list": [], "talent_points": 4,
        }]})
        request = {"hero_id": 1001, "slot_id": 1, "lv_up_num": 2}
        tx = transition.make_transaction(14112, request, 100, current_points=4)
        self.assertEqual(tx["items"], [
            {"id": 2, "num": 6800}, {"id": 41302, "num": 20}, {"id": 41303, "num": 12},
        ])
        before_own, before_balances, before_sources = deepcopy(own), dict(balances), dict(sources)
        projected, candidate, costs, refunds = transition.Projector(values).preview(tx, own, values)
        self.assertEqual(own, before_own)
        self.assertIsNot(candidate, own)
        self.assertEqual(costs, {2: 6800, 41302: 20, 41303: 12})
        self.assertEqual(refunds, {})
        transition.Projector(values).apply(tx, own, values, balances, sources)
        self.assertEqual(_hero(own, 1001)["hero_base_info"]["exclusive_skill_list"][0]["talent_points"], 6)
        self.assertEqual(balances, {2: 93200, 41301: 1000, 41302: 980, 41303: 988})
        self.assertEqual(sources, before_sources)
        self.assertNotEqual(own, before_own)
        self.assertEqual(transition.make_transaction(14112, request, 101, current_points=5), None)
        self.assertEqual(transition.make_transaction(14112, request, 101, current_points=6), None)

    def test_point_cost_is_bound_to_replayed_slot_state(self):
        own, values, _balances, _sources = fixture((1001,), transition_rows={1001: [{
            "slot_id": 1, "skill_list": [], "talent_points": 3,
        }]})

        class Plan:
            def _daily_sign_snapshot(self, now, settings, *, include_role_transactions):
                return 0, [], {}, {}

            def _role_projection(self, now, settings, balances, sources, *, provider_commands=None):
                return own, balances, sources, []

        tx = transition.make_transaction_for_plan(
            14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 1}, 100, Plan(), {},
        )
        self.assertEqual(tx["items"], [{"id": 2, "num": 2400}, {"id": 41302, "num": 8},
                                        {"id": 41303, "num": 4}])
        self.assertEqual(tx["request"]["lv_up_num"], 1)

    def test_historical_ledger_cold_replay_recreates_points_skills_and_wallet(self):
        seed_own, values, seed_balances, seed_sources = fixture((1001,))
        first = transition.make_transaction(
            14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 2}, 100,
        )
        second = transition.make_transaction(
            14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 2}, 101,
            current_points=2,
        )
        skill_ids = sorted(transition.rules.HERO_SLOT_SKILLS[1001][1])
        third = transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1,
            "skill_list": [{"skill_id": skill_ids[0], "skill_level": 3},
                            {"skill_id": skill_ids[1], "skill_level": 1}],
        }, 102)
        ledger = [first, second, third]

        def replay():
            own, balances, sources = deepcopy(seed_own), dict(seed_balances), dict(seed_sources)
            for transaction in ledger:
                transition.Projector(values).apply(transaction, own, values, balances, sources)
            return own, balances, sources

        live = replay()
        cold = replay()
        self.assertEqual(live, cold)
        slot = _hero(cold[0], 1001)["hero_base_info"]["exclusive_skill_list"][0]
        self.assertEqual(slot["talent_points"], 4)
        self.assertEqual(slot["skill_list"], third["request"]["skill_list"])
        self.assertEqual(cold[1][2], 100000 - 7200)
        self.assertEqual(cold[1][41301], 1000 - 48)
        self.assertEqual(cold[1][41302], 1000 - 20)
        self.assertEqual(cold[1][41303], 1000 - 4)

    def test_tampered_point_cost_is_rejected_against_replayed_state(self):
        own, values, _balances, _sources = fixture((1001,), transition_rows={1001: [{
            "slot_id": 1, "skill_list": [], "talent_points": 2,
        }]})
        tx = transition.make_transaction(
            14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 1}, 100,
            current_points=2,
        )
        tx["items"] = [{"id": 2, "num": 1200}, {"id": 41301, "num": 16}]
        with self.assertRaisesRegex(ValueError, "intent-cost-mismatch"):
            transition.Projector(values).preview(tx, own, values)

    def test_each_of_six_slots_uses_its_equipped_position(self):
        own, values, _balances, _sources = fixture((1001,))
        projector = transition.Projector(values)
        for slot_id in range(1, 7):
            with self.subTest(slot_id=slot_id):
                tx = transition.make_transaction(
                    14112, {"hero_id": 1001, "slot_id": slot_id, "lv_up_num": 1},
                    100 + slot_id,
                )
                self.assertIsNotNone(tx)
                candidate, _own, costs, _refunds = projector.preview(tx, own, values)
                self.assertEqual(costs, transition.rules.POINT_COSTS[1])
                own = _own

    def test_equipment_level_uses_exp_and_39_is_rejected_40_passes(self):
        own, values, _balances, _sources = fixture((1001,), levels={(1001, 1): 39})
        tx = transition.make_transaction(14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 1}, 100)
        with self.assertRaisesRegex(ValueError, "equipment-level-required"):
            transition.Projector(values).preview(tx, own, values)
        values[13009]["equip_list"][0]["exp"] = equipment_rules.EXP_THRESHOLDS[5][39]
        _trial, candidate, _costs, _refunds = transition.Projector(values).preview(tx, own, values)
        self.assertEqual(candidate["hero_info_list"][0]["hero_base_info"]["exclusive_skill_list"][0]["talent_points"], 1)

    def test_missing_duplicate_or_cross_owned_equipment_state_is_rejected(self):
        tx = transition.make_transaction(14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 1}, 100)
        own, values, _balances, _sources = fixture((1001,))
        _hero(own, 1001)["equip"].append({"pos": 1, "equip_id": 101})
        with self.assertRaisesRegex(ValueError, "equipment-state-invalid"):
            transition.Projector(values).preview(tx, own, values)

        own, values, _balances, _sources = fixture((1001, 1011))
        gear = next(row for row in values[13009]["equip_list"] if row["equip_id"] == 100)
        gear["hero_id"] = 1011
        with self.assertRaisesRegex(ValueError, "equipment-not-owned-by-hero"):
            transition.Projector(values).preview(tx, own, values)

        own, values, _balances, _sources = fixture((1001,))
        second = next(row for row in values[13009]["equip_list"] if row["equip_id"] == 101)
        _hero(own, 1001)["equip"][0]["equip_id"] = second["equip_id"]
        _hero(own, 1001)["equip"][1]["equip_id"] = 0
        with self.assertRaisesRegex(ValueError, "equipment-slot-mismatch"):
            transition.Projector(values).preview(tx, own, values)

    def test_unowned_hero_and_duplicate_transition_slot_rows_are_rejected(self):
        own, values, _balances, _sources = fixture((1001,))
        _hero(own, 1001)["unlock"] = 0
        tx = transition.make_transaction(14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 1}, 100)
        with self.assertRaisesRegex(ValueError, "hero-unowned"):
            transition.Projector(values).preview(tx, own, values)

        own, values, _balances, _sources = fixture((1001,), transition_rows={1001: [
            {"slot_id": 1, "skill_list": [], "talent_points": 2},
            {"slot_id": 1, "skill_list": [], "talent_points": 3},
        ]})
        with self.assertRaisesRegex(ValueError, "state-slot-invalid"):
            transition.Projector(values).preview(tx, own, values)

    def test_failed_inventory_charge_leaves_own_and_wallet_unchanged(self):
        own, values, balances, sources = fixture(
            (1001,), transition_rows={1001: [{"slot_id": 1, "skill_list": [], "talent_points": 4}]},
            wallet={2: 10000, 41302: 20, 41303: 11},
        )
        tx = transition.make_transaction(14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 2}, 100,
                                         current_points=4)
        before = (deepcopy(own), dict(balances), dict(sources))
        with self.assertRaisesRegex(ValueError, "inventory-insufficient"):
            transition.Projector(values).apply(tx, own, values, balances, sources)
        self.assertEqual((own, balances, sources), before)

    def test_skill_allowlist_budget_duplicate_cap_and_empty_clear(self):
        skills = sorted(transition.rules.HERO_SLOT_SKILLS[1001][1])
        own, values, balances, sources = fixture((1001,), transition_rows={1001: [{
            "slot_id": 1, "skill_list": [{"skill_id": skills[0], "skill_level": 2}],
            "talent_points": 6,
        }]})
        request = {"hero_id": 1001, "slot_id": 1, "skill_list":[
            {"skill_id": skills[0], "skill_level": 4},
            {"skill_id": skills[1], "skill_level": 2},
        ]}
        tx = transition.make_transaction(14114, request, 100)
        self.assertEqual(tx["items"], [])
        transition.Projector(values).apply(tx, own, values, balances, sources)
        self.assertEqual(_hero(own, 1001)["hero_base_info"]["exclusive_skill_list"][0]["skill_list"],
                         request["skill_list"])

        clear = transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1, "skill_list": [],
        }, 101)
        transition.Projector(values).apply(clear, own, values, balances, sources)
        self.assertEqual(_hero(own, 1001)["hero_base_info"]["exclusive_skill_list"][0]["skill_list"], [])

        one_skill_at_cap = transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1,
            "skill_list": [{"skill_id": skills[0], "skill_level": 6}],
        }, 102)
        self.assertIsNotNone(one_skill_at_cap)
        self.assertIsNone(transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1,
            "skill_list": [{"skill_id": skills[0], "skill_level": 4},
                            {"skill_id": skills[0], "skill_level": 1}],
        }, 103))
        self.assertIsNone(transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1,
            "skill_list": [{"skill_id": skill_id, "skill_level": 1} for skill_id in skills[:3]],
        }, 104))

    def test_cross_hero_and_cross_slot_skills_are_rejected(self):
        own, values, _balances, _sources = fixture((1001, 1011))
        slot_skill = next(skill for skill in transition.rules.HERO_SLOT_SKILLS[1001][3]
                          if skill not in transition.rules.HERO_SLOT_SKILLS[1001][1])
        self.assertIsNone(transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1,
            "skill_list": [{"skill_id": slot_skill, "skill_level": 1}],
        }, 100))
        other_hero_skill = next(skill for skill in transition.rules.HERO_SLOT_SKILLS[1011][1]
                                if skill not in transition.rules.HERO_SLOT_SKILLS[1001][1])
        self.assertIsNone(transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1,
            "skill_list": [{"skill_id": other_hero_skill, "skill_level": 1}],
        }, 101))

    def test_skill_request_cannot_exceed_current_slot_budget(self):
        skill_id = min(transition.rules.HERO_SLOT_SKILLS[1001][1])
        own, values, _balances, _sources = fixture((1001,), transition_rows={1001: [{
            "slot_id": 1, "skill_list": [], "talent_points": 5,
        }]})
        tx = transition.make_transaction(14114, {
            "hero_id": 1001, "slot_id": 1,
            "skill_list": [{"skill_id": skill_id, "skill_level": 4},
                            {"skill_id": max(transition.rules.HERO_SLOT_SKILLS[1001][1]), "skill_level": 2}],
        }, 100)
        with self.assertRaisesRegex(ValueError, "skill-point-budget-exceeded"):
            transition.Projector(values).preview(tx, own, values)

    def test_result_only_requests_have_no_hero_or_provider_notifications(self):
        self.assertFalse(transition.NOTIFY_HERO)
        self.assertFalse(transition.NOTIFY_PROVIDER)
        self.assertTrue(transition.RESULT_ONLY_RESPONSE)
        tx = transition.make_transaction(14114, {"hero_id": 1001, "slot_id": 1, "skill_list": []}, 100)
        transition.validate_intent(tx)
        self.assertEqual(tx["items"], [])

    def test_task_preview_skips_seed_equipment_qualification_only(self):
        own, values, balances, sources = fixture((1001,))
        hero = _hero(own, 1001)
        hero["equip"] = []
        values.pop(13009)
        tx = transition.make_transaction(
            14112, {"hero_id": 1001, "slot_id": 1, "lv_up_num": 1}, 100,
        )

        task_trial, task_own, task_costs, task_refunds = transition.Projector(values).preview_for_tasks(
            tx, own, values,
        )
        self.assertIsNotNone(task_trial)
        self.assertEqual(task_costs, {2: 1200, 41301: 16})
        self.assertEqual(task_refunds, {})
        self.assertEqual(
            _hero(task_own, 1001)["hero_base_info"]["exclusive_skill_list"][0]["talent_points"],
            1,
        )
        self.assertEqual(balances[2], 100000)
        self.assertEqual(sources[2], 15009)

        with self.assertRaisesRegex(ValueError, "equipment-state-invalid"):
            transition.Projector(values).preview(tx, own, values)
        before = (deepcopy(own), dict(balances), dict(sources))
        with self.assertRaisesRegex(ValueError, "equipment-state-invalid"):
            transition.Projector(values).apply(tx, own, values, balances, sources)
        self.assertEqual((own, balances, sources), before)


class TransitionRoleRpcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _decode(self, command, frame):
        return self.codec.decode(f"p{command // 1000}_pb.sc_{command}", frame.body)

    def test_skill_saves_skip_task_replay_but_point_buys_keep_gold_progress_after_cold_restore(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as cleanup:
            path = Path(directory) / "settings.json"
            values, balances, sources, skill_id = _role_values()
            seed_before = deepcopy(values)
            harness = _TransitionRpcHarness(path, self.codec, values, balances, sources)
            cleanup.callback(harness.plan._settings_store.close)

            with patch.object(
                h07_task_rewards,
                "task_progress_notifications",
                wraps=h07_task_rewards.task_progress_notifications,
            ) as task_notifications:
                _first_request, first = harness.request(14114, 1, 0, {
                    "hero_id": 1001,
                    "slot_id": 1,
                    "skill_list": [{"skill_id": skill_id, "skill_level": 2}],
                })
            task_notifications.assert_not_called()
            self.assertEqual(
                [(frame.command, frame.index, frame.server_index) for frame in first],
                [(14115, 1, 1)],
            )
            self.assertEqual(self._decode(14115, first[-1]), {"result": 0})

            with patch.object(
                h07_task_rewards,
                "task_progress_notifications",
                wraps=h07_task_rewards.task_progress_notifications,
            ) as task_notifications:
                _point_request, point_frames = harness.request(14112, 2, first[-1].server_index, {
                    "hero_id": 1001,
                    "slot_id": 1,
                    "lv_up_num": 1,
                })
            task_notifications.assert_called_once()
            self.assertEqual(
                [frame.command for frame in point_frames], [28007, 17023, 14113]
            )
            point_progress = self._decode(28007, point_frames[0])["progress_list"]
            expected_cost = transition.rules.POINT_COSTS[5]
            expected_progress = 1000 + expected_cost[2]
            self.assertEqual(point_progress, [{
                "id": 100014,
                "progress": expected_progress,
                "complete_flag": 0,
                "expired_timestamp": 0,
            }])
            point_transaction = harness.plan._settings_store.snapshot()["role_transactions"][-1]
            self.assertEqual(
                {row["id"]: row["num"] for row in point_transaction["items"]},
                expected_cost,
            )

            with patch.object(
                h07_task_rewards,
                "task_progress_notifications",
                wraps=h07_task_rewards.task_progress_notifications,
            ) as task_notifications:
                _last_request, last = harness.request(14114, 3, point_frames[-1].server_index, {
                    "hero_id": 1001,
                    "slot_id": 1,
                    "skill_list": [{"skill_id": skill_id, "skill_level": 5}],
                })
            task_notifications.assert_not_called()
            self.assertEqual(
                [(frame.command, frame.index, frame.server_index) for frame in last],
                [(14115, 3, point_frames[-1].server_index + 1)],
            )

            harness.plan._settings_store.close()
            reopened = _TransitionRpcHarness(path, self.codec, values, balances, sources)
            cleanup.callback(reopened.plan._settings_store.close)
            saved = reopened.plan._settings_store.snapshot()
            self.assertEqual(saved["revision"], 3)
            self.assertEqual(
                [row["kind"] for row in saved["role_transactions"]],
                ["transition_skill_save", "transition_gift_pt_upgrade", "transition_skill_save"],
            )

            own, cold_balances, _cold_sources, _rewards = reopened.plan._role_projection(
                _NOW, saved, reopened.plan._base_balances, reopened.plan._base_sources,
            )
            slot = _hero(own, 1001)["hero_base_info"]["exclusive_skill_list"][0]
            self.assertEqual(slot["talent_points"], 5)
            self.assertEqual(slot["skill_list"], [{"skill_id": skill_id, "skill_level": 5}])
            self.assertEqual(cold_balances[2], balances[2] - expected_cost[2])
            for item_id, amount in expected_cost.items():
                if item_id != 2:
                    self.assertEqual(cold_balances[item_id], balances[item_id] - amount)
            cold_tasks = h07_task_rewards.project_task_state(values, saved, _NOW)
            self.assertEqual(cold_tasks.tasks[100014]["progress"], expected_progress)
            self.assertEqual(values, seed_before)


if __name__ == "__main__":
    unittest.main()
