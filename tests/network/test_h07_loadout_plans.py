from __future__ import annotations

from copy import deepcopy
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import unittest
from types import MethodType

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for path in (ROOT, NETWORK_TESTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from test_h07_equipment import _WEAR_A, _fixture as _equipment_fixture
from test_h07_role_collection_rpc import (
    _FakeBaseConnection,
    _RoleCollectionPlan,
    _SCHEMA_PATH,
    _values as _role_values,
)
from test_h07_task_reward_rpc import _values as _task_values
from v5_server.business import (
    h07_chips,
    h07_chips_rules,
    h07_equipment,
    h07_equipment_plans,
    h07_equipment_rules,
    h07_gear_rpc,
    h07_mimir_plans,
    h07_role_transactions,
    h07_settings_store,
)
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import InitializationError, OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_NOW = 1_800_000_000


def _secondary_pair():
    return sorted(chip_id for chip_id, config in h07_chips_rules.CHIPS.items()
                  if config[0] == 2)[:2]


def _hero_chip_pair():
    grouped = {}
    for chip_id, config in h07_chips_rules.CHIPS.items():
        if config[0] == 3:
            grouped.setdefault((config[1], config[2]), []).append(chip_id)
    return next((hero_id, slot_id, sorted(ids)[:2])
                for (hero_id, slot_id), ids in grouped.items() if len(ids) >= 2)


def _mimir_values():
    hero_id, _slot, hero_chips = _hero_chip_pair()
    secondary = _secondary_pair()
    return {
        50001: {
            "unlock_kernel_chip": [1],
            "unlock_secondary_chip": secondary,
            "unlock_hero_chip": hero_chips,
            "proposals": [],
            "hero_chip_state": [{"hero_id": hero_id, "secondary": [hero_chips[0]]}],
            "unlock_reviser_chip": [],
        },
        12009: {"user_level": 100},
        14009: {"hero_info_list": [{
            "hero_base_info": {"id": hero_id, "level": 90, "star": 600,
                                "skill_intensify_attribute_list": []},
            "unlock": 1,
            "equip": [],
        }]},
    }


def _gear_row(equip_id, prefab_id, hero_id=0):
    return {
        "equip_id": equip_id,
        "prefab_id": prefab_id,
        "exp": 0,
        "hero_id": hero_id,
        "is_lock": False,
        "now_break_level": 0,
        "enchant_slot_list": [],
    }


def _prefab_for_pos(pos):
    return next(prefab_id for prefab_id, config in h07_equipment_rules.PREFABS.items()
                if config["pos"] == pos)


def _replay_values():
    values = _role_values()
    own = values[14009]
    hero = own["hero_info_list"][0]
    hero_id = hero["hero_base_info"]["id"]
    hero["equip"] = [{"pos": 1, "equip_id": 9001}]
    own["proposal_list"] = []
    values[50001] = {
        "unlock_kernel_chip": [1],
        "unlock_secondary_chip": _secondary_pair(),
        "unlock_hero_chip": [],
        "proposals": [],
        "hero_chip_state": [],
        "unlock_reviser_chip": [],
    }
    values[13009] = {
        "is_init": 0,
        "equip_list": [
            _gear_row(9001, _prefab_for_pos(1), hero_id),
            _gear_row(9002, _prefab_for_pos(1)),
        ],
    }
    return values


def _allowed_targets(values):
    targets = h07_role_transactions.allowed_role_targets(values[14009])
    for kind, ids in h07_gear_rpc.allowed_targets(values).items():
        targets.setdefault(kind, set()).update(ids)
    return targets


def _open_store(path, values):
    return h07_settings_store.SettingsStore(
        path,
        binding={
            "session_config_sha256": "1" * 64,
            "seed_sha256": "2" * 64,
            "content_config_sha256": "3" * 64,
        },
        allowed_skins={},
        allowed_scenes=set(),
        allowed_bgm=set(),
        enable_daily_sign=True,
        allowed_daily_sign_reward_ids=set(),
        enable_continuous_rewards=True,
        allowed_seven_day_reward_ids=set(),
        allowed_month_card_reward_ids=set(),
        enable_role_transactions=True,
        allowed_role_targets=_allowed_targets(values),
        allowed_role_item_ids={1, 2, 40202},
    )


class LoadoutPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _apply(self, module, command, request, own, values, now=100):
        transaction = module.make_transaction(command, request, now)
        self.assertIsNotNone(transaction)
        projector = module.Projector(values)
        projector.apply(transaction, own, values, {}, {})
        return projector, transaction

    def test_all_success_and_failure_ack_shapes_encode_against_current_schema(self):
        mimir_requests = {
            50008: {"id": 5, "name": "方案猫", "secondary": []},
            50010: {"id": 5},
            50012: {"id": 5, "name": "新方案"},
        }
        for command, request in mimir_requests.items():
            success = {"result": 0}
            self.assertTrue(h07_mimir_plans.validate_response(command, request, success))
            response_message = h07_mimir_plans.RPC_SPECS[command][2]
            self.assertEqual(self.codec.decode(response_message, self.codec.encode(response_message, success)), success)
            failure = h07_mimir_plans.failure_response(command, request, 2)
            self.assertEqual(self.codec.decode(response_message, self.codec.encode(response_message, failure)), failure)

        equip_requests = {
            13026: {"hero_id": 111, "use_equip_list": [{"pos": 1, "equip_id": 0}]},
            13036: {"hero_id": 111, "proposal_name": "套装猫"},
            13038: {"hero_id": 111, "proposal_id": 4, "proposal_name": "新套装"},
            13040: {"proposal_id": 4},
        }
        equip_successes = {
            13026: {"result": [{"equip_id": 0, "result": 0}]},
            13036: {"result": 0, "proposal_id": 5},
            13038: {"result": 0},
            13040: {"result": 0},
        }
        for command, request in equip_requests.items():
            success = equip_successes[command]
            self.assertTrue(h07_equipment_plans.validate_response(command, request, success))
            response_message = h07_equipment_plans.RPC_SPECS[command][2]
            self.assertEqual(self.codec.decode(response_message, self.codec.encode(response_message, success)), success)
            failure = h07_equipment_plans.failure_response(command, request, 2)
            self.assertEqual(self.codec.decode(response_message, self.codec.encode(response_message, failure)), failure)

        self.assertEqual(h07_mimir_plans.failure_response(50008, {}, 2), {"result": 2})
        self.assertEqual(h07_equipment_plans.failure_response(13026, {}, 2), {"result": []})

    def test_mimir_plan_crud_is_atomic_owned_and_preserves_other_50001_fields(self):
        values = _mimir_values()
        provider_before = deepcopy(values[50001])
        own = deepcopy(values[14009])
        request = {"id": 77, "name": "临时猫咪", "secondary": _secondary_pair()}
        projector, transaction = self._apply(h07_mimir_plans, 50008, request, own, values)
        self.assertEqual(projector._response, {"result": 0})
        self.assertTrue(h07_mimir_plans.validate_response(50008, request, projector._response))
        after_save = projector.render_into({})[50001]
        self.assertEqual(after_save["proposals"], [{"id": 77, "name": request["name"],
                                                    "secondary": request["secondary"]}])
        for field in ("unlock_kernel_chip", "unlock_secondary_chip", "unlock_hero_chip",
                      "hero_chip_state", "unlock_reviser_chip"):
            self.assertEqual(after_save[field], provider_before[field])
        self.assertEqual(self.codec.decode("p50_pb.sc_50009",
                          self.codec.encode("p50_pb.sc_50009", projector._response)), {"result": 0})
        self.assertEqual(transaction["items"], [])

        rename = {"id": 77, "name": "新的猫咪"}
        tx = h07_mimir_plans.make_transaction(50012, rename, 101)
        projector.apply(tx, own, values, {}, {})
        self.assertEqual(projector.render_into({})[50001]["proposals"][0]["name"], rename["name"])
        delete = h07_mimir_plans.make_transaction(50010, {"id": 77}, 102)
        projector.apply(delete, own, values, {}, {})
        self.assertEqual(projector.render_into({})[50001]["proposals"], [])

    def test_mimir_capacity_chip_ownership_and_names_follow_configuration(self):
        values = _mimir_values()
        provider = values[50001]
        request = {"id": 99, "name": "合法新名", "secondary": []}
        for bad_name in ("", "   ", "x" * 17, "bad\nname", "\ud800"):
            self.assertIsNone(h07_mimir_plans.make_transaction(
                50008, {**request, "name": bad_name}, 100))
        self.assertIsNotNone(h07_mimir_plans.make_transaction(
            50008, {**request, "name": "界" * 16}, 100))
        self.assertIsNone(h07_mimir_plans.make_transaction(
            50008, {**request, "id": True}, 100))
        wrong_type_chip = next(chip for chip, config in h07_chips_rules.CHIPS.items()
                               if config[0] != 2)
        self.assertIsNone(h07_mimir_plans.make_transaction(
            50008, {**request, "secondary": [wrong_type_chip]}, 100))
        self.assertIsNone(h07_mimir_plans.make_transaction(
            50008, {**request, "secondary": [101, 101]}, 100))

        provider["proposals"] = [
            {"id": index + 1, "name": f"方案{index}", "secondary": []}
            for index in range(10)
        ]
        before = deepcopy(provider)
        projector = h07_mimir_plans.Projector(values)
        save_new = h07_mimir_plans.make_transaction(50008, request, 100)
        with self.assertRaisesRegex(ValueError, "capacity-exceeded"):
            projector.preview(save_new, values[14009], values)
        self.assertEqual(projector._provider, before)
        update_existing = h07_mimir_plans.make_transaction(
            50008, {"id": 1, "name": "重命名", "secondary": []}, 100)
        trial, _own, costs, refunds = projector.preview(update_existing, values[14009], values)
        self.assertEqual((costs, refunds), ({}, {}))
        self.assertEqual(trial.render_into({})[50001]["proposals"][0]["name"], "重命名")

        provider["proposals"] = []
        unowned = next(chip for chip, config in h07_chips_rules.CHIPS.items()
                       if config[0] == 2 and chip not in provider["unlock_secondary_chip"])
        bad = h07_mimir_plans.make_transaction(
            50008, {"id": 100, "name": "未拥有", "secondary": [unowned]}, 100)
        with self.assertRaisesRegex(ValueError, "secondary-chip-not-owned"):
            h07_mimir_plans.Projector(values).preview(bad, values[14009], values)
        for command, request in ((50010, {"id": 999}),
                                 (50012, {"id": 999, "name": "不存在"})):
            with self.assertRaisesRegex(ValueError, "proposal-not-owned"):
                h07_mimir_plans.Projector(values).preview(
                    h07_mimir_plans.make_transaction(command, request, 101),
                    values[14009], values,
                )

    def test_mimir_and_chip_projectors_can_switch_on_shared_provider_without_losing_fields(self):
        values = _mimir_values()
        own = deepcopy(values[14009])
        hero_id, slot_id, hero_chips = _hero_chip_pair()
        chip_tx = h07_chips.make_transaction(50018, {
            "hero_id": hero_id, "slot_id": slot_id, "secondary": hero_chips[1],
        }, 100)
        chips = h07_chips.Projector(values)
        chips.apply(chip_tx, own, values, {}, {})
        values[50001] = chips.render_into({})[50001]

        request = {"id": 41, "name": "交替重放", "secondary": _secondary_pair()}
        plans = h07_mimir_plans.Projector(values)
        plans.apply(h07_mimir_plans.make_transaction(50008, request, 101), own, values, {}, {})
        values[50001] = plans.render_into({})[50001]
        second_chip_tx = h07_chips.make_transaction(50018, {
            "hero_id": hero_id, "slot_id": slot_id, "secondary": hero_chips[0],
        }, 102)
        chips_again = h07_chips.Projector(values)
        chips_again.apply(second_chip_tx, own, values, {}, {})
        provider = chips_again.render_into({})[50001]
        self.assertEqual(provider["proposals"], [{"id": 41, "name": request["name"],
                                                  "secondary": request["secondary"]}])
        self.assertEqual(provider["unlock_kernel_chip"], [1])
        self.assertEqual(provider["unlock_secondary_chip"], _secondary_pair())
        self.assertEqual(provider["hero_chip_state"][0]["secondary"], [hero_chips[0]])

    def test_common_equipment_proposal_saves_owned_slots_without_equipping_them(self):
        values, own = _equipment_fixture()
        row = values[13009]["equip_list"][0]
        position = h07_equipment_rules.PREFABS[row["prefab_id"]]["pos"]
        slot = {"pos": position, "equip_id": row["equip_id"]}
        heroes = deepcopy(own["hero_info_list"])
        inventory = deepcopy(values[13009])
        other_position = position % 6 + 1
        package = [dict(pos=other_position, equip_id=0), slot]
        request = {"equip": package, "proposal_name": "通用"}
        projector, _ = self._apply(h07_equipment_plans, 13042, request, own, values)
        self.assertEqual(projector._response, {"result": 0, "proposal_id": own["proposal_list"][-1]["id"]})
        self.assertEqual(own["proposal_list"][-1]["equip"], [slot])
        with self.assertRaisesRegex(ValueError, "duplicate-proposal"):
            self._apply(h07_equipment_plans, 13042, dict(request, equip=[slot]), own, values)
        for invalid in (dict(slot, pos=other_position), dict(slot, equip_id=0xffffffff)):
            with self.assertRaises(ValueError):
                self._apply(h07_equipment_plans, 13042, dict(request, equip=[invalid]), own, values)
        self.assertIsNone(h07_equipment_plans.make_transaction(13042, dict(request, equip=[]), _NOW))
        self.assertEqual(own["hero_info_list"], heroes)
        self.assertEqual(values[13009], inventory)

    def test_equipment_plan_crud_uses_owned_hero_and_deterministic_max_plus_one_id(self):
        values, own = _equipment_fixture()
        own["proposal_list"] = [
            {"id": 2, "name": "已有一", "equip": [{"pos": 1, "equip_id": 10}]},
            {"id": 8, "name": "已有二", "equip": [{"pos": 1, "equip_id": 11}]},
        ]
        request = {"hero_id": 111, "proposal_name": "角色套装"}
        projector, tx = self._apply(h07_equipment_plans, 13036, request, own, values)
        self.assertEqual(projector._response, {"result": 0, "proposal_id": 9})
        self.assertTrue(h07_equipment_plans.validate_response(13036, request, projector._response))
        self.assertEqual(projector._provider["equip_list"], values[13009]["equip_list"])
        self.assertEqual(own["proposal_list"][-1], {
            "id": 9, "name": request["proposal_name"], "equip": [{"pos": 1, "equip_id": 10}],
        })
        self.assertEqual(self.codec.decode("p13_pb.sc_13037",
                          self.codec.encode("p13_pb.sc_13037", projector._response)),
                         {"result": 0, "proposal_id": 9})

        rename = {"hero_id": 111, "proposal_id": 9, "proposal_name": "新套装"}
        projector.apply(h07_equipment_plans.make_transaction(13038, rename, 101), own, values, {}, {})
        self.assertEqual(own["proposal_list"][-1]["name"], rename["proposal_name"])
        with self.assertRaisesRegex(ValueError, "proposal-not-owned"):
            projector.preview(h07_equipment_plans.make_transaction(
                13038, {**rename, "proposal_id": 999}, 102), own, values)
        projector.apply(h07_equipment_plans.make_transaction(
            13040, {"proposal_id": 9}, 103), own, values, {}, {})
        self.assertEqual([row["id"] for row in own["proposal_list"]], [2, 8])

        for bad in (
            {"hero_id": 999, "proposal_name": "无角色"},
            {"hero_id": 111, "proposal_name": "x" * 17},
            {"hero_id": 111, "proposal_name": "   "},
        ):
            bad_tx = h07_equipment_plans.make_transaction(13036, bad, 104)
            if bad_tx is not None:
                with self.assertRaises(ValueError):
                    h07_equipment_plans.Projector(values).preview(bad_tx, own, values)
            else:
                self.assertIsNone(bad_tx)

        own["proposal_list"] = [
            {"id": index + 1, "name": f"套装{index}", "equip": [{"pos": 1, "equip_id": 0}]}
            for index in range(20)
        ]
        before = deepcopy(own["proposal_list"])
        with self.assertRaisesRegex(ValueError, "capacity-exceeded"):
            h07_equipment_plans.Projector(values).preview(
                h07_equipment_plans.make_transaction(13036, request, 105), own, values,
            )
        self.assertEqual(own["proposal_list"], before)

    def test_account_level_rename_accepts_wire_zero_hero_and_preserves_equipment(self):
        values, own = _equipment_fixture()
        own["proposal_list"] = [{"id": 9, "name": "old", "equip": [{"pos": 1, "equip_id": 10}]}]
        projector = h07_equipment_plans.Projector(values)
        request = {"hero_id": 0, "proposal_id": 9, "proposal_name": "new"}
        decoded = self.codec.decode("p13_pb.cs_13038", self.codec.encode("p13_pb.cs_13038", request))
        tx = h07_equipment_plans.make_transaction(13038, decoded, 101)
        self.assertIsNotNone(tx)
        before = deepcopy(own)
        projector.apply(tx, own, values, {}, {})
        before["proposal_list"][0]["name"] = "new"
        self.assertEqual(own, before)
        self.assertEqual(projector._response, {"result": 0})
        for invalid in ({**request, "proposal_id": 99}, {**request, "hero_id": 999}):
            with self.assertRaises(ValueError):
                projector.preview(h07_equipment_plans.make_transaction(13038, invalid, 102), own, values)
            self.assertEqual(own, before)
        for hero_id in (True, -1):
            self.assertIsNone(h07_equipment_plans.make_transaction(13038, {**request, "hero_id": hero_id}, 102))

    def test_quick_equip_six_slots_supports_cross_hero_swap_and_preserves_request_order(self):
        values, own = _equipment_fixture()
        provider = values[13009]
        provider["future_metadata"] = {"keep": [1, 2]}
        for pos, equip_id in zip(range(2, 7), range(20, 25), strict=True):
            provider["equip_list"].append(_gear_row(equip_id, _prefab_for_pos(pos)))
        request = {"hero_id": 111, "use_equip_list": [
            {"pos": 1, "equip_id": 11},
            *[{"pos": pos, "equip_id": equip_id}
              for pos, equip_id in zip(range(2, 7), range(20, 25), strict=True)],
        ]}
        projector, tx = self._apply(h07_equipment_plans, 13026, request, own, values)
        self.assertEqual(projector._response, {"result": [
            {"equip_id": row["equip_id"], "result": 0} for row in request["use_equip_list"]
        ]})
        self.assertTrue(h07_equipment_plans.validate_response(13026, request, projector._response))
        encoded = self.codec.encode("p13_pb.sc_13027", projector._response)
        self.assertEqual(self.codec.decode("p13_pb.sc_13027", encoded), projector._response)
        self.assertEqual(tx["target_id"], 111)
        rendered = projector.render_into({})[13009]
        self.assertEqual(rendered["future_metadata"], {"keep": [1, 2]})
        by_id = {row["equip_id"]: row for row in rendered["equip_list"]}
        self.assertEqual(by_id[11]["hero_id"], 111)
        self.assertEqual(by_id[10]["hero_id"], 222)
        by_hero = {row["hero_base_info"]["id"]: row for row in own["hero_info_list"]}
        self.assertEqual({row["pos"]: row["equip_id"] for row in by_hero[111]["equip"]},
                         {1: 11, 2: 20, 3: 21, 4: 22, 5: 23, 6: 24})
        self.assertEqual({row["pos"]: row["equip_id"] for row in by_hero[222]["equip"]},
                         {1: 10})

    def test_quick_equip_late_failure_rolls_back_all_slots_and_returns_item_failures(self):
        values, own = _equipment_fixture()
        for pos, equip_id in zip(range(2, 7), range(20, 25), strict=True):
            values[13009]["equip_list"].append(_gear_row(equip_id, _prefab_for_pos(pos)))
        request = {"hero_id": 111, "use_equip_list": [
            {"pos": 1, "equip_id": 11},
            *[{"pos": pos, "equip_id": equip_id}
              for pos, equip_id in zip(range(2, 6), range(20, 24), strict=True)],
            {"pos": 6, "equip_id": 999999},
        ]}
        projector = h07_equipment_plans.Projector(values)
        before = deepcopy((own, values[13009], projector._provider))
        tx = h07_equipment_plans.make_transaction(13026, request, 100)
        with self.assertRaises(ValueError):
            projector.apply(tx, own, values, {}, {})
        self.assertEqual((own, values[13009], projector._provider), before)
        failure = h07_equipment_plans.failure_response(13026, request, 2)
        self.assertEqual(failure["result"], [
            {"equip_id": row["equip_id"], "result": 2} for row in request["use_equip_list"]
        ])
        self.assertEqual(self.codec.decode("p13_pb.sc_13027",
                          self.codec.encode("p13_pb.sc_13027", failure)), failure)
        duplicate_position = {"hero_id": 111, "use_equip_list": [
            {"pos": 1, "equip_id": 12}, {"pos": 1, "equip_id": 13},
        ]}
        self.assertIsNone(h07_equipment_plans.make_transaction(13026, duplicate_position, 100))
        self.assertEqual(h07_equipment_plans.failure_response(13026, duplicate_position, 2),
                         {"result": []})

    def test_persisted_mimir_and_equipment_plans_reopen_and_replay_after_13012_switch(self):
        values = _replay_values()
        hero_id = values[14009]["hero_info_list"][0]["hero_base_info"]["id"]
        mimir_tx = h07_mimir_plans.make_transaction(50008, {
            "id": 71, "name": "重放方案", "secondary": [],
        }, _NOW - 3)
        wear_tx = h07_equipment.make_transaction(13012, {
            "equip_id": 9002, "hero_id": hero_id, "pos": 1,
        }, _NOW - 2)
        save_tx = h07_equipment_plans.make_transaction(13036, {
            "hero_id": hero_id, "proposal_name": "切换后保存",
        }, _NOW - 1)
        self.assertIsNotNone(mimir_tx)
        self.assertIsNotNone(wear_tx)
        self.assertIsNotNone(save_tx)

        equip_preview, _candidate, _costs, _refunds = h07_equipment_plans.Projector(values).preview(
            save_tx, values[14009], values)
        self.assertEqual(equip_preview._response, {"result": 0, "proposal_id": 1})
        self.assertTrue(h07_equipment_plans.validate_response(13036, save_tx["request"],
                                                               equip_preview._response))

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "role-settings.json"
            store = _open_store(path, values)
            try:
                store.commit_role_transaction(mimir_tx, expected_revision=0)
                store.commit_role_transaction(wear_tx, expected_revision=1)
                store.commit_role_transaction(save_tx, expected_revision=2)
                raw = path.read_bytes()
            finally:
                store.close()

            reopened = _open_store(path, values)
            try:
                state = reopened.snapshot()
                self.assertEqual(state["revision"], 3)
                self.assertEqual(state["role_transactions"], [mimir_tx, wear_tx, save_tx])
                overlays = {}
                own, balances, sources, _rewards = h07_role_transactions.project_role_transactions(
                    values, state, _NOW, {}, {}, provider_overlays=overlays,
                    provider_commands={50001, 13009},
                )
                self.assertEqual(own["proposal_list"], [{
                    "id": 1, "name": "切换后保存", "equip": [{"pos": 1, "equip_id": 9002}],
                }])
                self.assertEqual(overlays[50001]["proposals"], [{
                    "id": 71, "name": "重放方案", "secondary": [],
                }])
                gear_by_id = {row["equip_id"]: row for row in overlays[13009]["equip_list"]}
                self.assertEqual((gear_by_id[9001]["hero_id"], gear_by_id[9002]["hero_id"]), (0, hero_id))
                self.assertEqual((balances, sources), ({}, {}))
                self.assertEqual(path.read_bytes(), raw)
            finally:
                reopened.close()

    def test_rpc_response_and_repeated_request_index_conflict(self):
        values = _task_values()
        hero = values[14009]["hero_info_list"][0]
        hero_id = hero["hero_base_info"]["id"]
        hero["equip"] = [{"pos": 1, "equip_id": 9001}]
        values[50001] = {
            "unlock_kernel_chip": [1], "unlock_secondary_chip": _secondary_pair(),
            "unlock_hero_chip": [], "proposals": [], "hero_chip_state": [],
            "unlock_reviser_chip": [],
        }
        values[13009] = {"is_init": 0, "equip_list": [
            _gear_row(9001, _WEAR_A, hero_id), _gear_row(9002, _WEAR_A),
        ]}

        with ExitStack() as stack:
            temporary = stack.enter_context(tempfile.TemporaryDirectory())
            path = Path(temporary) / "rpc-settings.json"
            plan = _RoleCollectionPlan(path, self.codec, values)
            plan._settings_store.close()
            plan._settings_store = _open_store(path, values)
            # The store owns a Windows lock file. ExitStack calls this before
            # TemporaryDirectory removes its contents, even when an assertion fails.
            stack.callback(lambda: plan._settings_store.close())
            plan._seed = {"records": [
                {"command": command, "values": deepcopy(value)}
                for command, value in values.items()
            ]}
            plan._base_balances = {2: 10, 40202: 3}
            plan._base_sources = {2: 15009, 40202: 17009}

            def save_setting(this, kind, *args):
                if kind == "role_transaction":
                    transaction, revision = args
                    this._settings_store.commit_role_transaction(
                        transaction, expected_revision=revision,
                    )
                else:
                    raise AssertionError(f"unexpected setting kind: {kind}")

            plan._save_setting = MethodType(save_setting, plan)

            def projection(this, now, settings, balances, sources, *, values=None,
                           provider_overlays=None, provider_commands=None):
                current = deepcopy(this._values) if values is None else values
                return h07_role_transactions.project_role_transactions(
                    current, settings, now, balances, sources,
                    provider_overlays=provider_overlays, provider_commands=provider_commands,
                )

            plan._role_projection = MethodType(projection, plan)
            connection = OwnAccountConnection(plan, _FakeBaseConnection(), "game")
            connection._state = "initialized"

            def send(command, index, request):
                body = self.codec.encode(f"p{command // 1000}_pb.cs_{command}", request)
                frame = ClientFrame(command, index, connection._highest_server_index, body, 8)
                replies = connection._handle_extension_rpc(frame)
                response = self.codec.decode(
                    f"p{command // 1000}_pb.sc_{command + 1}", replies[-1].body,
                )
                return response, replies

            response, replies = send(50008, 1, {"id": 7, "name": "RPC方案", "secondary": []})
            self.assertEqual(response, {"result": 0})
            self.assertEqual([frame.command for frame in replies], [50009])
            self.assertEqual(plan._settings_store.snapshot()["revision"], 1)
            with self.assertRaisesRegex(InitializationError, "invalid-owned-rpc-request-index"):
                send(50008, 1, {"id": 8, "name": "序号冲突", "secondary": []})
            self.assertEqual(plan._settings_store.snapshot()["revision"], 1)

            response, replies = send(13026, 2, {"hero_id": hero_id, "use_equip_list": [
                {"pos": 1, "equip_id": 9002},
            ]})
            self.assertEqual(response, {"result": [{"equip_id": 9002, "result": 0}]})
            self.assertEqual([frame.command for frame in replies], [14007, 13027])
            pushed = self.codec.decode("p14_pb.sc_14007", replies[0].body)
            self.assertEqual(pushed["hero"]["equip"], [{"pos": 1, "equip_id": 9002}])
            self.assertEqual(plan._settings_store.snapshot()["revision"], 2)


if __name__ == "__main__":
    unittest.main()
