from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO))

from v5_server.business import h08_dorm_layout as dorm
from v5_server.business import h07_settings_store as settings_store
from tests.network.test_h07_role_transaction_store import _store_options


_ROOM_POS = {5: 101, 8: 108, 7: 103, 6: 102, 9: 107, 10: 106}
_ROOM_GROUP_COUNTS = {
    5: {1: 8, 2: 8, 3: 2, 4: 2, 5: 58},
    8: {5: 6},
    7: {5: 8},
    6: {},
    9: {5: 4},
    10: {},
}
_FURNITURE_IDS = [951114, *range(951200, 951231)]
_ROTATIONS = (0, 90000, 180000, 270000)


def _values():
    rooms = []
    placements_by_room = {}
    inventory = Counter()
    serial = 0
    for room_id, pos_id in _ROOM_POS.items():
        groups = []
        for group_type, count in _ROOM_GROUP_COUNTS[room_id].items():
            placements = []
            for offset in range(count):
                if room_id == 8 and group_type == 5 and offset == 0:
                    furniture_id, x, y, rotation = 951114, 2000, -3250, 0
                else:
                    furniture_id = _FURNITURE_IDS[serial % len(_FURNITURE_IDS)]
                    x = ((serial % 108) - 54) * 125
                    y = ((serial % 100) - 50) * 125
                    rotation = _ROTATIONS[serial % len(_ROTATIONS)]
                placements.append({
                    "furniture_id": furniture_id,
                    "x": x,
                    "y": y,
                    "rotation": rotation,
                })
                inventory[furniture_id] += 1
                serial += 1
            groups.append({
                "type": group_type,
                "default_suit_id": 0,
                "furniture_pos": placements,
            })
        layout = {"temp_id": 0, "furniture_pos_list": groups}
        placements_by_room[room_id] = layout
        rooms.append({
            "id": room_id,
            "pos_id": pos_id,
            "archives_id": [],
            "liked_num": room_id,
            "layout": layout,
            "other_detail": {"keep": [room_id, "rich"]},
        })

    inventory_rows = [
        {"furniture_id": furniture_id, "num": count, "give_num": 0}
        for furniture_id, count in sorted(inventory.items())
    ]
    inventory_rows.append({"furniture_id": 950037, "num": 1, "give_num": 0})
    return {
        58001: {
            "dorm": [{"id": room_id, "pos_id": pos_id} for room_id, pos_id in _ROOM_POS.items()],
            "furnitures": inventory_rows,
            "other_home_metadata": {"keep": True},
        },
        58003: {
            "result": 0,
            "canteens": [{"id": 1, "keep": "canteen"}],
            "dorms": rooms,
            "furnitures": deepcopy(inventory_rows),
            "exhibition_id": 0,
            "other_detail_metadata": {"keep": ["detail", 7]},
        },
    }


def _layout(values, room_id):
    room = next(row for row in values[58003]["dorms"] if row["id"] == room_id)
    return room["layout"]


def _transaction(room_id, layout, timestamp=100, picture_link=None):
    request = {"architecture_id": room_id, "furniture_layout": deepcopy(layout)}
    if picture_link is not None:
        request["picture_link"] = picture_link
    return dorm.make_transaction(58010, request, timestamp)


def _map_by_type(layout):
    return {group["type"]: group for group in layout["furniture_pos_list"]}


class DormLayoutContractTests(unittest.TestCase):
    def test_wire_contract_and_all_owned_rooms_are_data_driven(self):
        values = _values()
        self.assertEqual(dorm.RPC_SPECS[58010], (
            "dorm_layout_save", "p58_pb.cs_58010", "p58_pb.sc_58011",
            {"architecture_id", "furniture_layout", "picture_link"}, set(),
        ))
        self.assertEqual(dorm.PROVIDER_COMMAND, 58003)
        self.assertEqual(dorm.DEPENDENCY_PROVIDER_COMMANDS, (58001,))
        self.assertEqual(dorm.REPLAY_KEY, (58003, "dorm_layout"))
        self.assertTrue(dorm.NO_TASK_EFFECT)
        self.assertFalse(dorm.NOTIFY_PROVIDER)
        self.assertTrue(dorm.RESULT_ONLY_RESPONSE)
        self.assertTrue(set(_ROOM_POS) <= dorm.allowed_targets(values)["dorm_layout_save"])
        self.assertEqual(sum(
            len(group["furniture_pos"])
            for room in values[58003]["dorms"]
            for group in room["layout"]["furniture_pos_list"]
        ), 96)
        self.assertEqual(len(dorm.RULES_SHA256), 64)

    def test_room8_official_rotation_move_restore_preserves_inventory(self):
        values = _values()
        before = deepcopy(values)
        original = _layout(values, 8)
        moved = deepcopy(original)
        group = _map_by_type(moved)[5]
        placement = next(row for row in group["furniture_pos"] if row["furniture_id"] == 951114)
        placement.update(x=2250, rotation=90000)

        tx1 = _transaction(8, moved, timestamp=100)
        self.assertIsNotNone(tx1)
        self.assertNotIn("picture_link", tx1["request"])
        projector = dorm.Projector(values)
        self.assertEqual(projector.apply(tx1, {}, values, {}, {}), [])
        after_first = projector.render_into(deepcopy(values))
        saved_first = _layout(after_first, 8)
        saved_item = next(
            row for row in _map_by_type(saved_first)[5]["furniture_pos"]
            if row["furniture_id"] == 951114
        )
        self.assertEqual((saved_item["x"], saved_item["rotation"]), (2250, 90000))
        self.assertEqual(after_first[58001]["furnitures"], before[58001]["furnitures"])
        self.assertEqual(after_first[58003]["canteens"], before[58003]["canteens"])
        self.assertEqual(after_first[58003]["dorms"][2]["layout"],
                         before[58003]["dorms"][2]["layout"])
        self.assertEqual(after_first[58001]["other_home_metadata"],
                         before[58001]["other_home_metadata"])

        restored = deepcopy(saved_first)
        restore_item = next(
            row for row in _map_by_type(restored)[5]["furniture_pos"]
            if row["furniture_id"] == 951114
        )
        restore_item.update(x=2000, rotation=0)
        tx2 = _transaction(8, restored, timestamp=101)
        replay_values = deepcopy(values)
        projector.replay_into(replay_values)
        self.assertEqual(projector.apply(tx2, {}, replay_values, {}, {}), [])
        after_restore = projector.render_into(deepcopy(values))
        self.assertEqual(_layout(after_restore, 8), dorm._canonical_layout(original))
        self.assertEqual(after_restore[58001]["furnitures"], before[58001]["furnitures"])
        self.assertEqual(after_restore[58003]["other_detail_metadata"],
                         before[58003]["other_detail_metadata"])

    def test_multi_type_order_and_empty_group_normalization(self):
        values = _values()
        original = _layout(values, 5)
        reordered = deepcopy(original)
        reordered["furniture_pos_list"].reverse()
        for group in reordered["furniture_pos_list"]:
            group["furniture_pos"].reverse()
        reordered["furniture_pos_list"].extend([
            {"type": group_type, "default_suit_id": 0, "furniture_pos": []}
            for group_type in (1, 2, 3, 4, 5)
            if group_type not in {row["type"] for row in original["furniture_pos_list"]}
        ])
        tx = _transaction(5, reordered)
        self.assertIsNotNone(tx)
        projector = dorm.Projector(values)
        projector.apply(tx, {}, values, {}, {})
        output = projector.render_into(deepcopy(values))
        self.assertEqual(_layout(output, 5), dorm._canonical_layout(original))
        self.assertEqual(
            [row["type"] for row in _layout(output, 5)["furniture_pos_list"]],
            [1, 2, 3, 4, 5],
        )

    def test_all_six_rooms_accept_complete_layouts_and_empty_rooms(self):
        values = _values()
        projector = dorm.Projector(values)
        for timestamp, room in enumerate(_ROOM_POS, start=100):
            layout = deepcopy(_layout(values, room))
            for group in layout["furniture_pos_list"]:
                if group["furniture_pos"]:
                    group["furniture_pos"][0]["x"] += 25
                    group["furniture_pos"][0]["rotation"] = 90000
            if not layout["furniture_pos_list"]:
                layout["furniture_pos_list"] = [
                    {"type": group_type, "default_suit_id": 0, "furniture_pos": []}
                    for group_type in (1, 2, 3, 4, 5)
                ]
            tx = _transaction(room, layout, timestamp)
            self.assertIsNotNone(tx, f"room {room}")
            self.assertEqual(projector.apply(tx, {}, values, {}, {}), [])
            replay_values = deepcopy(values)
            projector.replay_into(replay_values)
            self.assertEqual(_layout(replay_values, room), tx["request"]["furniture_layout"])
        output = projector.render_into(deepcopy(values))
        self.assertEqual(set(row["id"] for row in output[58003]["dorms"]), set(_ROOM_POS))
        self.assertEqual(output[58001]["furnitures"], values[58001]["furnitures"])

    def test_nonempty_picture_link_is_soft_rejected_and_never_persisted(self):
        values = _values()
        layout = _layout(values, 8)
        empty_link = _transaction(8, layout, picture_link="")
        self.assertIsNotNone(empty_link)
        self.assertNotIn("picture_link", empty_link["request"])
        self.assertIsNone(_transaction(8, layout, picture_link="https://example.invalid/x"))
        self.assertIsNone(dorm.make_transaction(58011, {}, 100))
        self.assertIsNone(dorm.make_transaction(58010.0, {}, 100))
        self.assertIsNone(dorm.make_transaction(True, {}, 100))
        tx = _transaction(8, layout)
        tx["request"]["picture_link"] = ""
        with self.assertRaises(ValueError):
            dorm.validate_intent(tx)

    def test_unknown_room_and_provider_room_mismatch_are_rejected(self):
        values = _values()
        self.assertIsNone(dorm.make_transaction_from_seed(
            58010, {"architecture_id": 999, "furniture_layout": _layout(values, 8)}, 100, values,
        ))
        mismatched = deepcopy(values)
        mismatched[58001]["dorm"].pop()
        self.assertEqual(dorm.allowed_targets(mismatched)["dorm_layout_save"], set())
        self.assertIsNone(dorm.make_transaction_from_seed(
            58010, {"architecture_id": 8, "furniture_layout": _layout(values, 8)}, 100, mismatched,
        ))

    def test_furniture_multisets_suit_temp_cross_room_and_url_changes_are_rejected(self):
        values = _values()
        original = _layout(values, 8)
        projector = dorm.Projector(values)

        extra_item = deepcopy(original)
        group = _map_by_type(extra_item)[5]
        group["furniture_pos"].append(deepcopy(group["furniture_pos"][0]))
        for bad in (extra_item,):
            self.assertIsNone(dorm.make_transaction_from_seed(
                58010, {"architecture_id": 8, "furniture_layout": bad}, 100, values,
            ))

        removed_item = deepcopy(original)
        _map_by_type(removed_item)[5]["furniture_pos"].pop()
        self.assertIsNone(dorm.make_transaction_from_seed(
            58010, {"architecture_id": 8, "furniture_layout": removed_item}, 100, values,
        ))

        bad_suit = deepcopy(original)
        _map_by_type(bad_suit)[5]["default_suit_id"] = 1
        self.assertIsNone(dorm.make_transaction_from_seed(
            58010, {"architecture_id": 8, "furniture_layout": bad_suit}, 100, values,
        ))

        bad_temp = deepcopy(original)
        bad_temp["temp_id"] = 1
        self.assertIsNone(dorm.make_transaction_from_seed(
            58010, {"architecture_id": 8, "furniture_layout": bad_temp}, 100, values,
        ))

        cross_room = deepcopy(_layout(values, 7))
        cross_room["furniture_pos_list"][0]["furniture_pos"][0]["furniture_id"] = 951114
        tx = _transaction(7, cross_room)
        with self.assertRaises(ValueError):
            projector.preview(tx, {}, values)

    def test_invalid_int32_rotation_bool_and_structure_are_rejected(self):
        values = _values()
        layout = deepcopy(_layout(values, 8))
        placement = _map_by_type(layout)[5]["furniture_pos"][0]
        invalid_layouts = []
        for field, value in (
            ("x", True), ("x", 1 << 31), ("y", -(1 << 31) - 1),
            ("rotation", 45000), ("rotation", True),
            ("furniture_id", True), ("furniture_id", 0),
        ):
            bad = deepcopy(layout)
            _map_by_type(bad)[5]["furniture_pos"][0][field] = value
            invalid_layouts.append(bad)
        bad = deepcopy(layout)
        bad["unexpected"] = 1
        invalid_layouts.append(bad)
        bad = deepcopy(layout)
        _map_by_type(bad)[5]["furniture_pos"][0]["extra"] = "x"
        invalid_layouts.append(bad)
        for bad_layout in invalid_layouts:
            self.assertIsNone(dorm.make_transaction_from_seed(
                58010, {"architecture_id": 8, "furniture_layout": bad_layout}, 100, values,
            ))

    def test_cold_replay_and_interleaved_rich_provider_updates_are_field_scoped(self):
        values = _values()
        moved = deepcopy(_layout(values, 8))
        _map_by_type(moved)[5]["furniture_pos"][0]["x"] += 125
        first = _transaction(8, moved, timestamp=100)
        room5 = deepcopy(_layout(values, 5))
        room5["furniture_pos_list"][0]["furniture_pos"][0]["y"] += 125
        second = _transaction(5, room5, timestamp=101)

        warm = dorm.Projector(values)
        warm.apply(first, {}, values, {}, {})
        warm_values = deepcopy(values)
        warm.replay_into(warm_values)
        warm.apply(second, {}, warm_values, {}, {})
        warm_render = warm.render_into(deepcopy(values))

        cold = dorm.Projector(values)
        cold.apply(first, {}, values, {}, {})
        cold_values = deepcopy(values)
        cold.replay_into(cold_values)
        cold.apply(second, {}, cold_values, {}, {})
        cold_render = cold.render_into(deepcopy(values))
        self.assertEqual(cold_render[58003], warm_render[58003])

        interleaved = deepcopy(values[58003])
        interleaved["other_detail_metadata"] = {"updated": True}
        interleaved["dorms"][2]["liked_num"] = 99
        untouched_layout = deepcopy(interleaved["dorms"][2]["layout"])
        wrapper = {58003: interleaved}
        warm.render_into(wrapper)
        self.assertEqual(wrapper[58003]["other_detail_metadata"], {"updated": True})
        self.assertEqual(wrapper[58003]["dorms"][2]["liked_num"], 99)
        self.assertEqual(wrapper[58003]["dorms"][2]["layout"], untouched_layout)
        self.assertNotEqual(_layout(wrapper, 8), _layout(values, 8))
        self.assertEqual(_layout(wrapper, 5), _layout(warm_render, 5))


    def test_temporary_settings_store_cold_reopens_layout_ledger(self):
        values = _values()
        original = deepcopy(_layout(values, 8))
        moved = deepcopy(original)
        moved_item = next(
            row for row in _map_by_type(moved)[5]["furniture_pos"]
            if row["furniture_id"] == 951114
        )
        moved_item.update(x=2250, rotation=90000)
        tx1 = _transaction(8, moved, timestamp=100)

        restored = deepcopy(moved)
        restored_item = next(
            row for row in _map_by_type(restored)[5]["furniture_pos"]
            if row["furniture_id"] == 951114
        )
        restored_item.update(x=2000, rotation=0)
        tx2 = _transaction(8, restored, timestamp=101)
        options = _store_options(allowed_role_targets=dorm.allowed_targets(values))

        with tempfile.TemporaryDirectory(prefix="h08-dorm-layout-") as temp_dir:
            path = Path(temp_dir) / "settings.json"
            store = settings_store.SettingsStore(path, **options)
            try:
                first = store.commit_role_transaction(tx1, expected_revision=0)
                second = store.commit_role_transaction(tx2, expected_revision=1)
                self.assertEqual(first["role_transactions"], [tx1])
                self.assertEqual(second["revision"], 2)
            finally:
                store.close()

            reopened = settings_store.SettingsStore(path, **options)
            try:
                snapshot = reopened.snapshot()
                self.assertEqual(snapshot["role_transactions"], [tx1, tx2])
                projector = dorm.Projector(values)
                replay_values = deepcopy(values)
                for transaction in snapshot["role_transactions"]:
                    projector.apply(transaction, {}, replay_values, {}, {})
                    projector.replay_into(replay_values)
                cold = projector.render_into(deepcopy(values))
                self.assertEqual(_layout(cold, 8), dorm._canonical_layout(original))
                self.assertEqual(cold[58001]["furnitures"], values[58001]["furnitures"])
            finally:
                reopened.close()


if __name__ == "__main__":
    unittest.main()
