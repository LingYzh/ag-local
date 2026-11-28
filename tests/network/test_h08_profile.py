from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for _path in (ROOT, NETWORK_TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_h07_role_collection_rpc import _FakeBaseConnection
from test_h08_seizure_reward_rpc import _NOW, _SeizureRewardPlan, _values as _reward_values
from v5_server.business import h07_gear_rpc, h08_profile as profile
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_account_snapshot import OwnAccountConnection
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


_SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
_HERO_ID = 1095
_SECOND_HERO_ID = 1096
_ICON_ID = 50102
_FRAME_ID = 50202
_BACKGROUND_ID = 50302
_BUBBLE_ID = 50402
_TAG_ID = 50502
_STICKER_BACKGROUND_ID = 50601
_SECOND_STICKER_BACKGROUND_ID = 50602
_THIRD_STICKER_BACKGROUND_ID = 50603
_STICKER_ID = 50701
_SECOND_STICKER_ID = 50702
_THIRD_STICKER_ID = 50703
_FOURTH_STICKER_ID = 50704
_FIFTH_STICKER_ID = 50705
_FOREGROUND_ID = 50801
_SECOND_FOREGROUND_ID = 50802


def _profile_provider(now: int = _NOW) -> dict:
    return {
        "icon": 50101,
        "icon_frame": _FRAME_ID,
        "information_background_id": _BACKGROUND_ID,
        "chat_bubble": _BUBBLE_ID,
        "sign": "before",
        "heroes": [_HERO_ID],
        "used_tag_list": [],
        "icon_list": [
            {"id": 50101, "obtain_time": now - 100, "lasted_time": 0},
            {"id": _ICON_ID, "obtain_time": now - 100, "lasted_time": 0},
        ],
        "icon_frame_list": [
            {"id": _FRAME_ID, "obtain_time": now - 100, "lasted_time": 0},
        ],
        "information_background_list": [
            {"id": _BACKGROUND_ID, "obtain_time": now - 100, "lasted_time": 0},
        ],
        "chat_bubble_list": [
            {"id": _BUBBLE_ID, "obtain_time": now - 100, "lasted_time": 0},
        ],
        "tag_info_list": [
            {"id": _TAG_ID, "obtain_time": now - 100, "lasted_time": 0},
        ],
        "sticker_background": _STICKER_BACKGROUND_ID,
        "sticker_show_info": [],
        "all_background_list": [
            _STICKER_BACKGROUND_ID,
            _SECOND_STICKER_BACKGROUND_ID,
            _THIRD_STICKER_BACKGROUND_ID,
        ],
        "all_sticker_list": [
            _STICKER_ID, _SECOND_STICKER_ID, _THIRD_STICKER_ID,
            _FOURTH_STICKER_ID, _FIFTH_STICKER_ID,
        ],
        "all_foreground_list": [_FOREGROUND_ID, _SECOND_FOREGROUND_ID],
        "future_provider_field": {"nested": ["preserve", 17]},
    }


def _values(now: int = _NOW) -> dict:
    values = _reward_values()
    second_hero = deepcopy(values[14009]["hero_info_list"][0])
    second_hero["hero_base_info"]["id"] = _SECOND_HERO_ID
    values[14009]["hero_info_list"].append(second_hero)
    values[32009] = _profile_provider(now)
    return values


def _projected_profile(plan) -> dict:
    now = plan._now()
    settings = plan._settings_store.snapshot()
    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    own, projected_balances, projected_sources, _rewards = plan._role_projection(
        now, settings, balances, sources,
        provider_overlays=overlays,
        provider_commands={profile.PROVIDER_COMMAND},
    )
    seed_profile = next(
        row["values"] for row in plan._seed["records"]
        if row["command"] == profile.PROVIDER_COMMAND
    )
    return (deepcopy(overlays.get(profile.PROVIDER_COMMAND, seed_profile)),
            own, projected_balances, projected_sources)


class _ProfileHarness:
    def __init__(self, path: Path, codec: Codec, values: dict | None = None):
        self._original_modules = h07_gear_rpc.modules
        registered = self._original_modules()
        self._module_patch = None
        if profile not in registered:
            self._module_patch = patch.object(
                h07_gear_rpc,
                "modules",
                side_effect=lambda: (*self._original_modules(), profile),
            )
            self._module_patch.start()
        self.plan = _SeizureRewardPlan(
            path, codec, _values() if values is None else values,
        )
        self.connection = OwnAccountConnection(
            self.plan, _FakeBaseConnection(), "game",
        )
        self.connection._state = "initialized"
        self.codec = codec

    def request(self, command: int, values: dict, *, raw_suffix: bytes = b""):
        message = profile.RPC_SPECS[command][1]
        body = self.codec.encode(message, values) + raw_suffix
        frame = ClientFrame(
            command,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )
        return frame, self.connection._handle_extension_rpc(frame)

    def layout_request(self, values: dict, *, raw_suffix: bytes = b""):
        body = self.codec.encode("p32_pb.cs_32038", values) + raw_suffix
        frame = ClientFrame(
            32038,
            self.connection._last_request_index + 1,
            self.connection._highest_server_index,
            body,
            8,
        )
        return frame, profile.handle_layout_rpc(self.connection, frame)

    def close(self):
        self.plan._settings_store.close()
        if self._module_patch is not None:
            self._module_patch.stop()


class H08ProfileTests(unittest.TestCase):
    def test_scene_directions_convert_legacy_storage_and_validate_wire_requests(self):
        profile_data = {"poster_background_list": [{"id": 6057}]}
        oath = {"hero_oath": [{"hero_id": 1095, "oath": True}]}
        for old, expected in ((605701, 0), (605702, 2), (0, 0), (2, 2), (604902, 0)):
            saved = {"sub_poster_background_list": [{"poster_background_id": 6057,
                                                     "current_sub_background": old}]}
            row, = profile.special_views(profile_data, oath, saved, 123)["sub_poster_background_list"]
            self.assertEqual(row["current_sub_background"], expected)
            self.assertEqual(row["sub_background_list"], [0, 2])
        for view, row_id in ((0, 605701), (2, 605702)):
            transaction = profile.make_transaction(32134, {"poster_background_id": 6057,
                                                   "sub_poster_background": view}, 123)
            self.assertEqual(transaction["request"]["sub_poster_background"], row_id)
            profile.validate_intent(transaction)
        for value in (1, 605701, 605702, True):
            self.assertIsNone(profile.make_transaction(32134, {"poster_background_id": 6057,
                                                        "sub_poster_background": value}, 123))

    @classmethod
    def setUpClass(cls):
        cls.codec = Codec(_SCHEMA_PATH.read_bytes(), SCHEMA_SHA256)

    def _harness(self, directory: tempfile.TemporaryDirectory,
                 values: dict | None = None) -> _ProfileHarness:
        harness = _ProfileHarness(
            Path(directory.name) / "profile-settings.json", self.codec, values,
        )
        self.addCleanup(harness.close)
        return harness

    def test_rpc_specs_roundtrip_through_frozen_schema(self):
        self.assertIn(profile, h07_gear_rpc.modules())
        examples = {
            23012: {"nick": " Local nickname "},
            12030: {"month": 2, "day": 29},
            32012: {"sign": " Local signature "},
            32014: {"heroes": [_HERO_ID]},
            32032: {"icon_id": _ICON_ID},
            32034: {"iconframe_id": _FRAME_ID},
            32114: {"id": _BACKGROUND_ID},
            32116: {"tags": [_TAG_ID]},
            32120: {"chat_bubble": _BUBBLE_ID},
            32056: {"page_id": _STICKER_BACKGROUND_ID},
            32058: {"reward_id_list": [40001]},
            32068: {"info": {"pattern_id": 1, "pattern_scope": 2, "switch_frequency": 3, "entry_time": 0}},
            32122: {"random_info_list": [{"random_type": 1, "random_model": 21,
                     "show_hero_dressing_scene": 1, "routine_hero_dressing_scene": 0}]},
            32124: {"type": 2, "model": 10},
            32126: {"type": 1, "show_hero_dressing_scene": 1},
            32128: {"type": 1, "routine_hero_dressing_scene": 0},
            32130: {"type": 1, "random_list": [1084]},
            32134: {"poster_background_id": 6022, "sub_poster_background": 2},
            32070: {"module": [{"module_id": i, "module_location_x": i, "module_location_y": 100, "module_size": 6666} for i in (1, 2, 3)]},
        }
        for command, (kind, request_message, response_message, fields, repeated) in profile.RPC_SPECS.items():
            request = examples[command]
            with self.subTest(command=command):
                self.assertEqual(set(request), fields)
                repeated_fields = {32014: {"heroes"}, 32116: {"tags"}, 32058: {"reward_id_list"}, 32070: {"module"}}
                repeated_fields.update({32122: {"random_info_list"}, 32130: {"random_list"}})
                self.assertEqual(repeated, repeated_fields.get(command, set()))
                encoded = self.codec.encode(request_message, request)
                self.assertEqual(self.codec.decode(request_message, encoded), request)
                response_values = {"result": 0}
                if command == 32058:
                    response_values["reward_list"] = [{"id": 1, "num": 25}]
                if command == 23012:
                    response_values.update({
                        "cost_item_list": [],
                        "is_changed_nick": 0,
                        "system_change_nick_times": 0,
                    })
                response = self.codec.encode(response_message, response_values)
                decoded_response = self.codec.decode(response_message, response)
                expected_response_values = dict(response_values)
                if command == 23012 and not expected_response_values["cost_item_list"]:
                    expected_response_values.pop("cost_item_list")
                self.assertEqual(decoded_response, expected_response_values)
                self.assertIn(kind, profile.TRANSACTION_KINDS)

        layout = [{
            "page_id": _STICKER_BACKGROUND_ID,
            "foreground": _FOREGROUND_ID,
            "sticker_display_info": [{
                "sticker_id": _STICKER_ID,
                "location_x": 0xFFFFFFFF,
                "location_y": 0,
                "scale": 0xFFFFFFFF,
                "layer": 0xFFFFFFFF,
                "rotate": 0xFFFFFFFF,
            }],
        }]
        encoded_layout = self.codec.encode("p32_pb.cs_32038", {"sticker_show_info": layout})
        self.assertEqual(
            self.codec.decode("p32_pb.cs_32038", encoded_layout),
            {"sticker_show_info": layout},
        )
        self.assertNotIn(32038, profile.RPC_SPECS)
        self.assertEqual(profile.make_transaction(
            32038, {"sticker_show_info": layout}, _NOW,
        )["kind"], "profile_sticker_layout")

    def test_normalization_is_bounded_and_preserves_order(self):
        birthday = profile.make_transaction(12030, {"month": 2, "day": 29}, _NOW)
        self.assertEqual(birthday["kind"], "profile_birthday")
        self.assertEqual(birthday["request"], {"month": 2, "day": 29})
        heroes = profile.make_transaction(32014, {"heroes": [0, 8201, 0, 8202]}, _NOW)
        tags = profile.make_transaction(32116, {"tags": [8302, 0, 8301]}, _NOW)
        sign = profile.make_transaction(32012, {"sign": "  Local ✨  "}, _NOW)
        nickname = profile.make_transaction(23012, {"nick": "  Local name  "}, _NOW)
        self.assertEqual(heroes["request"], {"heroes": [8201, 8202]})
        self.assertEqual(tags["request"], {"tags": [8302, 8301]})
        self.assertEqual(sign["request"], {"sign": "Local ✨"})
        self.assertEqual(nickname["request"], {"nick": "Local name"})
        max_sign = "😀" * 200
        max_sign_transaction = profile.make_transaction(32012, {"sign": max_sign}, _NOW)
        self.assertEqual(len(max_sign_transaction["request"]["sign"]), 200)
        self.assertEqual(len(max_sign_transaction["request"]["sign"].encode("utf-8")), 800)
        self.assertEqual(profile.make_transaction(32014, {"heroes": [0, 0]}, _NOW)["request"],
                         {"heroes": []})
        for command, request in (
            (12030, {"month": 0, "day": 0}),
            (12030, {"month": 2, "day": 30}),
            (12030, {"month": 4, "day": 31}),
            (12030, {"month": True, "day": 1}),
            (12030, {"month": 2, "day": True}),
            (32014, {"heroes": [8201, 8201]}),
            (32014, {"heroes": [8201, 8202, 8203, 8204]}),
            (32116, {"tags": [8301, 8301]}),
            (32116, {"tags": [8301, 8302, 8303, 8304]}),
            (32014, {"heroes": [True]}),
            (32116, {"tags": [-1]}),
            (32032, {"icon_id": 0}),
            (32032, {"icon_id": True}),
            (32012, {"sign": "x" * 201}),
            (32012, {"sign": "é" * 401}),
            (32012, {"sign": "a\nb"}),
            (32012, {"sign": "x", "unexpected": 1}),
            (23012, {"nick": ""}),
            (23012, {"nick": "x" * 17}),
            (23012, {"nick": True}),
            (23012, {"nick": "x", "unexpected": 1}),
        ):
            with self.subTest(command=command, request=request):
                self.assertIsNone(profile.make_transaction(command, request, _NOW))

        frame_clear = profile.make_transaction(32034, {"iconframe_id": 0}, _NOW)
        bg_clear = profile.make_transaction(32114, {"id": 0}, _NOW)
        bubble_clear = profile.make_transaction(32120, {"chat_bubble": 0}, _NOW)
        self.assertEqual([frame_clear["target_id"], bg_clear["target_id"],
                          bubble_clear["target_id"]], [1, 1, 1])
        self.assertIsNone(profile.make_transaction(32034, {"iconframe_id": -1}, _NOW))

    def test_sticker_layout_request_limits_are_schema_uint32_without_coordinate_guesses(self):
        page = {
            "page_id": _STICKER_BACKGROUND_ID,
            "foreground": 0,
            "sticker_display_info": [],
        }
        max_pages = [dict(page, page_id=60000 + index) for index in range(128)]
        self.assertIsNotNone(profile.make_transaction(
            32038, {"sticker_show_info": max_pages}, _NOW,
        ))
        self.assertIsNone(profile.make_transaction(
            32038, {"sticker_show_info": [*max_pages, dict(page, page_id=70000)]}, _NOW,
        ))
        max_stickers = [{
            "sticker_id": 71000 + index,
            "location_x": 0xFFFFFFFF,
            "location_y": 0,
            "scale": 0xFFFFFFFF,
            "layer": 0xFFFFFFFF,
            "rotate": 0xFFFFFFFF,
        } for index in range(64)]
        self.assertIsNotNone(profile.make_transaction(
            32038,
            {"sticker_show_info": [dict(page, sticker_display_info=max_stickers)]},
            _NOW,
        ))
        self.assertIsNone(profile.make_transaction(
            32038,
            {"sticker_show_info": [dict(page, sticker_display_info=[*max_stickers, {
                "sticker_id": 72000, "location_x": 0, "location_y": 0,
                "scale": 0, "layer": 0, "rotate": 0,
            }])]},
            _NOW,
        ))
        for field, bad_value in (
            ("page_id", 0),
            ("page_id", True),
            ("page_id", 0x1_0000_0000),
            ("foreground", -1),
        ):
            bad = dict(page, **{field: bad_value})
            self.assertIsNone(profile.make_transaction(
                32038, {"sticker_show_info": [bad]}, _NOW,
            ))
        for field, bad_value in (
            ("sticker_id", 0),
            ("sticker_id", True),
            ("location_x", -1),
            ("scale", 0x1_0000_0000),
            ("rotate", False),
        ):
            row = {
                "sticker_id": _STICKER_ID,
                "location_x": 0,
                "location_y": 0,
                "scale": 0,
                "layer": 0,
                "rotate": 0,
            }
            row[field] = bad_value
            self.assertIsNone(profile.make_transaction(
                32038,
                {"sticker_show_info": [dict(page, sticker_display_info=[row])]},
                _NOW,
            ))
        duplicate_stickers = [
            {"sticker_id": _STICKER_ID, "location_x": 0, "location_y": 0,
             "scale": 0, "layer": 1, "rotate": 0},
            {"sticker_id": _STICKER_ID, "location_x": 1, "location_y": 1,
             "scale": 1, "layer": 1, "rotate": 1},
        ]
        self.assertIsNone(profile.make_transaction(
            32038,
            {"sticker_show_info": [dict(page, sticker_display_info=duplicate_stickers)]},
            _NOW,
        ))
        repeated_layer = [
            dict(max_stickers[0], sticker_id=_STICKER_ID, layer=5),
            dict(max_stickers[1], sticker_id=_SECOND_STICKER_ID, layer=5),
        ]
        self.assertIsNotNone(profile.make_transaction(
            32038,
            {"sticker_show_info": [dict(page, sticker_display_info=repeated_layer)]},
            _NOW,
        ))
        malformed_intent = profile.make_transaction(32012, {"sign": "ok"}, _NOW)
        malformed_intent["kind"] = []
        with self.assertRaisesRegex(ValueError, "profile-intent-invalid"):
            profile.validate_intent(malformed_intent)

    def test_allowed_target_is_local_aggregate_only(self):
        without_account = {kind: {1} for kind in profile.TRANSACTION_KINDS}
        without_account["profile_nickname"] = set()
        self.assertEqual(profile.allowed_targets({32009: {"anything": 1}}), without_account)
        self.assertEqual(profile.allowed_targets({
            32009: {"anything": 1}, 23009: {"nick": "Player"},
        }), {kind: {1} for kind in profile.TRANSACTION_KINDS})
        self.assertEqual(profile.allowed_targets({32009: None}),
                         {kind: set() for kind in profile.TRANSACTION_KINDS})
        self.assertEqual(profile.allowed_targets(None),
                         {kind: set() for kind in profile.TRANSACTION_KINDS})

    def test_projector_updates_only_requested_field_and_keeps_unknown_provider_data(self):
        values = _values()
        before = deepcopy(values)
        requests = (
            (32012, {"sign": " New sign "}, "sign", "New sign"),
            (32014, {"heroes": [0, _HERO_ID, 0]}, "heroes", [_HERO_ID]),
            (32032, {"icon_id": _ICON_ID}, "icon", _ICON_ID),
            (32034, {"iconframe_id": 0}, "icon_frame", 0),
            (32114, {"id": 0}, "information_background_id", 0),
            (32116, {"tags": [_TAG_ID]}, "used_tag_list", [_TAG_ID]),
            (32120, {"chat_bubble": 0}, "chat_bubble", 0),
        )
        projector = profile.Projector(values)
        for command, request, field, expected in requests:
            tx = profile.make_transaction(command, request, _NOW)
            trial, _own, costs, refunds = projector.preview(tx, values[14009], values)
            self.assertEqual(costs, {})
            self.assertEqual(refunds, {})
            projector.apply(tx, values[14009], values, {2: 100}, {2: 15009})
            self.assertEqual(projector._provider[field], expected)
            self.assertEqual(trial._provider[field], expected)

        self.assertEqual(values, before)
        expected_provider = deepcopy(before[32009])
        for _command, _request, field, expected in requests:
            expected_provider[field] = expected
        self.assertEqual(projector._provider, expected_provider)
        existing_provider = deepcopy(before[32009])
        existing_provider["poster_girl"] = 8201
        existing_provider["poster_background_id"] = 60017
        existing_provider["icon"] = 99999
        rendered = {32009: existing_provider, 999: {"other": True}}
        projector.render_into(rendered)
        self.assertEqual(rendered[999], {"other": True})
        self.assertEqual(rendered[32009]["future_provider_field"],
                         before[32009]["future_provider_field"])
        self.assertEqual(rendered[32009]["poster_girl"], 8201)
        self.assertEqual(rendered[32009]["poster_background_id"], 60017)
        self.assertEqual(rendered[32009]["icon"], _ICON_ID)

    def test_sticker_layout_projector_merges_pages_moves_assets_and_preserves_layer_values(self):
        values = _values()
        values[32009]["sticker_show_info"] = [
            {
                "page_id": _STICKER_BACKGROUND_ID,
                "foreground": _FOREGROUND_ID,
                "sticker_display_info": [
                    {"sticker_id": _STICKER_ID, "location_x": 10, "location_y": 11,
                     "scale": 12, "layer": 7, "rotate": 13},
                    {"sticker_id": _SECOND_STICKER_ID, "location_x": 20, "location_y": 21,
                     "scale": 22, "layer": 7, "rotate": 23},
                ],
            },
            {
                "page_id": _SECOND_STICKER_BACKGROUND_ID,
                "foreground": _SECOND_FOREGROUND_ID,
                "sticker_display_info": [
                    {"sticker_id": _THIRD_STICKER_ID, "location_x": 30, "location_y": 31,
                     "scale": 32, "layer": 9, "rotate": 33},
                ],
            },
            {
                "page_id": _THIRD_STICKER_BACKGROUND_ID,
                "foreground": 0,
                "sticker_display_info": [
                    {"sticker_id": _FOURTH_STICKER_ID, "location_x": 40, "location_y": 41,
                     "scale": 42, "layer": 4, "rotate": 43},
                ],
            },
        ]
        before = deepcopy(values)
        incoming = [{
            "page_id": _SECOND_STICKER_BACKGROUND_ID,
            "foreground": _FOREGROUND_ID,
            "sticker_display_info": [
                {"sticker_id": _STICKER_ID, "location_x": 50, "location_y": 51,
                 "scale": 52, "layer": 2, "rotate": 53},
                {"sticker_id": _FIFTH_STICKER_ID, "location_x": 60, "location_y": 61,
                 "scale": 62, "layer": 2, "rotate": 63},
            ],
        }]
        transaction = profile.make_transaction(
            32038, {"sticker_show_info": incoming}, _NOW,
        )
        projected, own, costs, refunds = profile.Projector(values).preview(
            transaction, values[14009], values,
        )
        self.assertEqual(projected._provider["sticker_show_info"], [
            {
                "page_id": _STICKER_BACKGROUND_ID,
                "foreground": 0,
                "sticker_display_info": [
                    {"sticker_id": _SECOND_STICKER_ID, "location_x": 20, "location_y": 21,
                     "scale": 22, "layer": 1, "rotate": 23},
                ],
            },
            incoming[0],
            before[32009]["sticker_show_info"][2],
        ])
        self.assertEqual(projected._provider["all_background_list"],
                         before[32009]["all_background_list"])
        self.assertEqual(projected._provider["all_sticker_list"],
                         before[32009]["all_sticker_list"])
        self.assertEqual(projected._provider["all_foreground_list"],
                         before[32009]["all_foreground_list"])
        self.assertEqual(own, values[14009])
        self.assertEqual((costs, refunds), ({}, {}))
        self.assertEqual(values, before)

        # A repeated layer is accepted for distinct stickers; only duplicate
        # sticker ids within one page are rejected.
        for page in projected._provider["sticker_show_info"]:
            layer_by_sticker = {row["sticker_id"]: row["layer"]
                                for row in page["sticker_display_info"]}
            if _STICKER_ID in layer_by_sticker and _FIFTH_STICKER_ID in layer_by_sticker:
                self.assertEqual(layer_by_sticker[_STICKER_ID], layer_by_sticker[_FIFTH_STICKER_ID])

    def test_sticker_layout_and_show_fail_closed_on_unowned_data(self):
        values = _values()
        page = {
            "page_id": _STICKER_BACKGROUND_ID,
            "foreground": 0,
            "sticker_display_info": [{
                "sticker_id": _STICKER_ID, "location_x": 0, "location_y": 0,
                "scale": 0, "layer": 1, "rotate": 0,
            }],
        }
        bad_requests = (
            {"sticker_show_info": [dict(page, page_id=999999)]},
            {"sticker_show_info": [dict(page, foreground=999999)]},
            {"sticker_show_info": [dict(page, sticker_display_info=[dict(
                page["sticker_display_info"][0], sticker_id=999999,
            )])]},
        )
        for request in bad_requests:
            before = deepcopy(values)
            transaction = profile.make_transaction(32038, request, _NOW)
            projector = profile.Projector(values)
            with self.subTest(request=request):
                with self.assertRaises(ValueError):
                    projector.preview(transaction, values[14009], values)
                self.assertEqual(values, before)
                self.assertEqual(projector._provider, before[32009])

        page_transaction = profile.make_transaction(32056, {"page_id": 999999}, _NOW)
        with self.assertRaisesRegex(ValueError, "sticker-background-not-owned"):
            profile.Projector(values).preview(page_transaction, values[14009], values)
        valid_show = profile.make_transaction(
            32056, {"page_id": _SECOND_STICKER_BACKGROUND_ID}, _NOW,
        )
        shown, _own, costs, refunds = profile.Projector(values).preview(
            valid_show, values[14009], values,
        )
        self.assertEqual(shown._provider["sticker_background"], _SECOND_STICKER_BACKGROUND_ID)
        self.assertEqual((costs, refunds), ({}, {}))

    def test_ownership_uses_current_ids_and_exact_expiry_boundary(self):
        timestamp = 1_900_000_000
        values = _values(timestamp)
        provider = values[32009]
        provider["icon_list"].append({
            "id": 59901, "obtain_time": timestamp - 100, "lasted_time": timestamp,
        })
        tx = profile.make_transaction(32032, {"icon_id": 59901}, timestamp - 1)
        profile.Projector(values).preview(tx, values[14009], values)
        expired = profile.make_transaction(32032, {"icon_id": 59901}, timestamp)
        with self.assertRaisesRegex(ValueError, "not-owned-or-expired"):
            profile.Projector(values).preview(expired, values[14009], values)

        # lasted_time is an absolute Unix deadline. A large obtain_time must
        # never be added to an already-expired deadline to revive the asset.
        provider["icon_list"].append({
            "id": 59902,
            "obtain_time": timestamp - 1,
            "lasted_time": timestamp - 2,
        })
        revived_by_duration = profile.make_transaction(
            32032, {"icon_id": 59902}, timestamp,
        )
        with self.assertRaisesRegex(ValueError, "not-owned-or-expired"):
            profile.Projector(values).preview(revived_by_duration, values[14009], values)

        values[14009]["hero_info_list"].append(deepcopy(values[14009]["hero_info_list"][0]))
        values[14009]["hero_info_list"][-1]["hero_base_info"]["id"] = 8202
        hero_tx = profile.make_transaction(32014, {"heroes": [8202, _HERO_ID]}, timestamp)
        projected, _own, _costs, _refunds = profile.Projector(values).preview(
            hero_tx, values[14009], values,
        )
        self.assertEqual(projected._provider["heroes"], [8202, _HERO_ID])
        for hero_ids in ([1084], [999999]):
            tx = profile.make_transaction(32014, {"heroes": hero_ids}, timestamp)
            with self.subTest(hero_ids=hero_ids):
                with self.assertRaisesRegex(ValueError, "hero-not-owned"):
                    profile.Projector(values).preview(tx, values[14009], values)

        tags = profile.make_transaction(32116, {"tags": [_TAG_ID]}, timestamp)
        profile.Projector(values).preview(tags, values[14009], values)
        with self.assertRaisesRegex(ValueError, "tag-not-owned-or-expired"):
            profile.Projector(values).preview(
                profile.make_transaction(32116, {"tags": [999999]}, timestamp),
                values[14009], values,
            )

    def test_damaged_or_missing_ownership_source_fails_closed_without_mutating_input(self):
        cases = (
            ("icon_list", None),
            ("icon_list", [{"id": _ICON_ID, "obtain_time": "bad", "lasted_time": 0}]),
            ("icon_list", [
                {"id": _ICON_ID, "obtain_time": 0, "lasted_time": 0},
                {"id": _ICON_ID, "obtain_time": 0, "lasted_time": 0},
            ]),
            ("tag_info_list", [{"id": _TAG_ID, "obtain_time": 0}]),
        )
        for field, bad_value in cases:
            with self.subTest(field=field, bad_value_type=type(bad_value).__name__):
                values = _values()
                values[32009][field] = bad_value
                before = deepcopy(values)
                transaction = (profile.make_transaction(32116, {"tags": [_TAG_ID]}, _NOW)
                               if field == "tag_info_list" else
                               profile.make_transaction(32032, {"icon_id": _ICON_ID}, _NOW))
                with self.assertRaises(ValueError):
                    profile.Projector(values).preview(transaction, values[14009], values)
                self.assertEqual(values, before)

        missing_provider = profile.Projector({})
        with self.assertRaisesRegex(ValueError, "provider-unavailable"):
            missing_provider.preview(
                profile.make_transaction(32012, {"sign": "ok"}, _NOW), {}, {},
            )

    def test_actual_rpc_batch_persists_and_cold_replays_without_inventory_or_seed_writes(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        original_seed = deepcopy(harness.plan._seed)
        before_profile, before_own, before_balances, before_sources = _projected_profile(harness.plan)
        requests = (
            (32012, {"sign": "  Ready  "}, "sign", "Ready"),
            (32014, {"heroes": [0, _SECOND_HERO_ID]}, "heroes", [_SECOND_HERO_ID]),
            (32032, {"icon_id": _ICON_ID}, "icon", _ICON_ID),
            (32034, {"iconframe_id": 0}, "icon_frame", 0),
            (32114, {"id": 0}, "information_background_id", 0),
            (32116, {"tags": [0, _TAG_ID]}, "used_tag_list", [_TAG_ID]),
            (32120, {"chat_bubble": 0}, "chat_bubble", 0),
        )
        for offset, (command, request, _field, _expected) in enumerate(requests, start=1):
            frame, responses = harness.request(command, request)
            self.assertEqual(len(responses), 1)
            response = responses[0]
            self.assertEqual((response.command, response.index), (command + 1, offset))
            self.assertEqual(
                self.codec.decode(profile.RPC_SPECS[command][2], response.body),
                {"result": 0},
            )
            self.assertEqual(harness.connection._state, "initialized")
            self.assertEqual(harness.connection._last_request_index, offset)

        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 7)
        self.assertEqual([row["kind"] for row in state["role_transactions"]], [
            "profile_sign", "profile_heroes", "profile_icon", "profile_frame",
            "profile_background", "profile_tags", "profile_bubble",
        ])
        self.assertEqual([row["target_id"] for row in state["role_transactions"]], [1] * 7)
        self.assertEqual([row["items"] for row in state["role_transactions"]], [[]] * 7)
        self.assertEqual([row["request"] for row in state["role_transactions"]], [
            {"sign": "Ready"}, {"heroes": [_SECOND_HERO_ID]}, {"icon_id": _ICON_ID},
            {"iconframe_id": 0}, {"id": 0},
            {"tags": [_TAG_ID]}, {"chat_bubble": 0},
        ])

        after_profile, after_own, after_balances, after_sources = _projected_profile(harness.plan)
        self.assertEqual(after_profile["sign"], "Ready")
        self.assertEqual(after_profile["heroes"], [_SECOND_HERO_ID])
        self.assertEqual(after_profile["icon"], _ICON_ID)
        self.assertEqual(after_profile["icon_frame"], 0)
        self.assertEqual(after_profile["information_background_id"], 0)
        self.assertEqual(after_profile["used_tag_list"], [_TAG_ID])
        self.assertEqual(after_profile["chat_bubble"], 0)
        self.assertEqual(after_profile["future_provider_field"],
                         before_profile["future_provider_field"])
        self.assertEqual(after_own, before_own)
        self.assertEqual(after_balances, before_balances)
        self.assertEqual(after_sources, before_sources)
        self.assertEqual(harness.plan._seed, original_seed)

        path = harness.plan._settings_store._path
        committed = deepcopy(state)
        harness.close()
        cold = self._harness(temporary)
        cold_state = cold.plan._settings_store.snapshot()
        self.assertEqual(cold_state, committed)
        cold_profile, cold_own, cold_balances, cold_sources = _projected_profile(cold.plan)
        self.assertEqual(cold_profile, after_profile)
        self.assertEqual(cold_own, before_own)
        self.assertEqual(cold_balances, before_balances)
        self.assertEqual(cold_sources, before_sources)
        self.assertTrue(path.exists())

    def test_account_nickname_uses_two_free_changes_then_card_and_cold_replays(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values[23009] = {
            "total_exp": 0,
            "nick": "Before",
            "hero_num": 1,
            "plot_progress": 0,
            "is_changed_nick": 0,
            "system_change_nick_times": 0,
        }
        values[15009]["currency_list"].append({"id": 6, "num": 1})
        harness = self._harness(temporary, values)
        harness.plan._base_balances[6] = 1
        harness.plan._base_sources[6] = 15009

        def rename(nick):
            _request, outbound = harness.request(23012, {"nick": nick})
            reply = next((frame for frame in outbound if frame.command == 23013), None)
            self.assertIsNotNone(reply)
            response = self.codec.decode("p23_pb.sc_23013", reply.body)
            response.setdefault("cost_item_list", [])
            return response, outbound

        first, _ = rename("First")
        self.assertEqual(first, {
            "result": 0, "cost_item_list": [],
            "is_changed_nick": 1, "system_change_nick_times": 0,
        })
        second, _ = rename("Second")
        self.assertEqual(second, {
            "result": 0, "cost_item_list": [],
            "is_changed_nick": 2, "system_change_nick_times": 0,
        })
        third, third_frames = rename("Third")
        self.assertEqual(third, {
            "result": 0, "cost_item_list": [{"id": 6, "num": 1}],
            "is_changed_nick": 2, "system_change_nick_times": 0,
        })
        self.assertIn(17023, [frame.command for frame in third_frames])
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 3)

        repeated, _ = rename("Third")
        self.assertEqual(repeated, {
            "result": 0, "cost_item_list": [],
            "is_changed_nick": 2, "system_change_nick_times": 0,
        })
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 3)

        committed = deepcopy(harness.plan._settings_store.snapshot())
        harness.close()
        cold = self._harness(temporary, values)
        cold.plan._base_balances[6] = 1
        cold.plan._base_sources[6] = 15009
        self.assertEqual(cold.plan._settings_store.snapshot(), committed)
        settings = cold.plan._settings_store.snapshot()
        now = cold.plan._now()
        _day, _days, balances, sources = cold.plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays = {}
        cold.plan._role_projection(
            now, settings, balances, sources,
            provider_overlays=overlays,
            provider_commands={23009},
        )
        self.assertEqual(overlays[23009]["nick"], "Third")
        self.assertEqual(overlays[23009]["is_changed_nick"], 2)
        self.assertEqual(overlays[23009]["system_change_nick_times"], 0)

        _request, rejected = cold.request(23012, {"nick": "Fourth"})
        rejection = next(frame for frame in rejected if frame.command == 23013)
        self.assertEqual(
            self.codec.decode("p23_pb.sc_23013", rejection.body)["result"], 2,
        )
        self.assertEqual(cold.plan._settings_store.snapshot(), committed)

    def test_one_way_layout_and_show_rpc_persist_idempotently_and_cold_replay(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        original_seed = deepcopy(harness.plan._seed)
        before_profile, before_own, before_balances, before_sources = _projected_profile(harness.plan)
        layout = [
            {
                "page_id": _STICKER_BACKGROUND_ID,
                "foreground": _FOREGROUND_ID,
                "sticker_display_info": [{
                    "sticker_id": _STICKER_ID, "location_x": 11, "location_y": 12,
                    "scale": 13, "layer": 14, "rotate": 15,
                }],
            },
            {
                "page_id": _SECOND_STICKER_BACKGROUND_ID,
                "foreground": 0,
                "sticker_display_info": [{
                    "sticker_id": _SECOND_STICKER_ID, "location_x": 21, "location_y": 22,
                    "scale": 23, "layer": 24, "rotate": 25,
                }],
            },
        ]
        first_frame, first_response = harness.layout_request({"sticker_show_info": layout})
        self.assertEqual(first_response, ())
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual(harness.connection._last_request_index, first_frame.index)
        self.assertEqual(harness.connection._last_ack, first_frame.server_index)
        self.assertEqual(harness.connection._highest_server_index, 0)
        self.assertEqual(harness.connection._events[-1].code, "profile_sticker_layout_updated")
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)

        # Repeating the same full page set is a one-way idempotent update.
        repeated_frame, repeated_response = harness.layout_request({"sticker_show_info": layout})
        self.assertEqual(repeated_response, ())
        self.assertEqual(harness.connection._last_request_index, repeated_frame.index)
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 1)

        _show_frame, show_response = harness.request(
            32056, {"page_id": _SECOND_STICKER_BACKGROUND_ID},
        )
        self.assertEqual(len(show_response), 1)
        self.assertEqual(show_response[0].command, 32057)
        self.assertEqual(self.codec.decode("p32_pb.sc_32057", show_response[0].body), {"result": 0})
        state = harness.plan._settings_store.snapshot()
        self.assertEqual(state["revision"], 2)
        self.assertEqual([row["kind"] for row in state["role_transactions"]], [
            "profile_sticker_layout", "profile_sticker_show",
        ])
        self.assertEqual(state["role_transactions"][0]["request"], {
            "sticker_show_info": layout,
        })
        self.assertEqual(state["role_transactions"][1]["request"], {
            "page_id": _SECOND_STICKER_BACKGROUND_ID,
        })

        after_profile, after_own, after_balances, after_sources = _projected_profile(harness.plan)
        self.assertEqual(after_profile["sticker_show_info"], layout)
        self.assertEqual(after_profile["sticker_background"], _SECOND_STICKER_BACKGROUND_ID)
        for field in ("all_background_list", "all_sticker_list", "all_foreground_list"):
            self.assertEqual(after_profile[field], before_profile[field])
        self.assertEqual(after_own, before_own)
        self.assertEqual(after_balances, before_balances)
        self.assertEqual(after_sources, before_sources)
        self.assertEqual(harness.plan._seed, original_seed)

        committed = deepcopy(state)
        harness.close()
        cold = self._harness(temporary)
        cold_state = cold.plan._settings_store.snapshot()
        self.assertEqual(cold_state, committed)
        cold_profile, cold_own, cold_balances, cold_sources = _projected_profile(cold.plan)
        self.assertEqual(cold_profile["sticker_show_info"], layout)
        self.assertEqual(cold_profile["sticker_background"], _SECOND_STICKER_BACKGROUND_ID)
        for field in ("all_background_list", "all_sticker_list", "all_foreground_list"):
            self.assertEqual(cold_profile[field], before_profile[field])
        self.assertEqual(cold_own, before_own)
        self.assertEqual(cold_balances, before_balances)
        self.assertEqual(cold_sources, before_sources)

    def test_bad_one_way_layout_is_not_written_and_session_continues(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        valid_page = {
            "page_id": _STICKER_BACKGROUND_ID,
            "foreground": 0,
            "sticker_display_info": [{
                "sticker_id": _STICKER_ID, "location_x": 0, "location_y": 0,
                "scale": 0, "layer": 1, "rotate": 0,
            }],
        }
        duplicate_page = dict(valid_page, sticker_display_info=[
            valid_page["sticker_display_info"][0],
            dict(valid_page["sticker_display_info"][0], location_x=1),
        ])
        over_limit_page = dict(valid_page, sticker_display_info=[{
            "sticker_id": 52000 + index, "location_x": 0, "location_y": 0,
            "scale": 0, "layer": index, "rotate": 0,
        } for index in range(65)])
        invalid_requests = (
            {"sticker_show_info": [dict(valid_page, page_id=0)]},
            {"sticker_show_info": [dict(valid_page, page_id=999999)]},
            {"sticker_show_info": [dict(valid_page, foreground=999999)]},
            {"sticker_show_info": [dict(valid_page, sticker_display_info=[
                dict(valid_page["sticker_display_info"][0], sticker_id=999999),
            ])]},
            {"sticker_show_info": [duplicate_page]},
            {"sticker_show_info": [over_limit_page]},
        )
        for request in invalid_requests:
            with self.subTest(request=request):
                before = deepcopy(harness.plan._settings_store.snapshot())
                frame, response = harness.layout_request(request)
                self.assertEqual(response, ())
                self.assertEqual(harness.connection._state, "initialized")
                self.assertEqual(harness.connection._last_request_index, frame.index)
                self.assertEqual(harness.connection._events[-1].code,
                                 "profile_sticker_layout_rejected")
                self.assertEqual(harness.plan._settings_store.snapshot(), before)

        # Unknown protobuf fields are ignored as invalid one-way data rather
        # than taking down an otherwise healthy initialized session.
        body = self.codec.encode("p32_pb.cs_32038", {"sticker_show_info": [valid_page]})
        frame = ClientFrame(
            32038, harness.connection._last_request_index + 1,
            harness.connection._highest_server_index, body + b"\xA0\x06\x01", 8,
        )
        self.assertEqual(profile.handle_layout_rpc(harness.connection, frame), ())
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual(harness.connection._events[-1].code, "profile_sticker_layout_rejected")
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)

        valid_frame, response = harness.layout_request({"sticker_show_info": [valid_page]})
        self.assertEqual(response, ())
        self.assertEqual(harness.connection._last_request_index, valid_frame.index)
        self.assertEqual(harness.connection._events[-1].code, "profile_sticker_layout_updated")
        before_show = deepcopy(harness.plan._settings_store.snapshot())
        _frame, show_response = harness.request(32056, {"page_id": 999999})
        self.assertEqual(len(show_response), 1)
        self.assertEqual(self.codec.decode("p32_pb.sc_32057", show_response[0].body), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), before_show)
        self.assertEqual(harness.connection._state, "initialized")

    def test_one_way_layout_revision_conflict_does_not_commit_stale_candidate(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        store = harness.plan._settings_store
        original_commit = store.commit_role_transaction
        other = profile.make_transaction(32012, {"sign": "concurrent"}, _NOW)

        def compete(transaction, *, expected_revision):
            original_commit(other, expected_revision=expected_revision)
            return original_commit(transaction, expected_revision=expected_revision)

        page = {
            "page_id": _STICKER_BACKGROUND_ID,
            "foreground": 0,
            "sticker_display_info": [],
        }
        with patch.object(store, "commit_role_transaction", side_effect=compete):
            frame, response = harness.layout_request({"sticker_show_info": [page]})
        self.assertEqual(response, ())
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual(harness.connection._last_request_index, frame.index)
        self.assertEqual(harness.connection._events[-1].code, "profile_sticker_layout_rejected")
        state = store.snapshot()
        self.assertEqual(state["revision"], 1)
        self.assertEqual([row["kind"] for row in state["role_transactions"]], ["profile_sign"])

    def test_one_way_layout_store_size_rejection_is_atomic_and_keeps_session(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        sticker_ids = list(range(100000, 108192))
        background_ids = list(range(200000, 200128))
        values[32009]["all_sticker_list"] = sticker_ids
        values[32009]["all_background_list"] = background_ids
        layout = []
        for page_index, background_id in enumerate(background_ids):
            stickers = []
            start = page_index * 64
            for offset, sticker_id in enumerate(sticker_ids[start:start + 64]):
                stickers.append({
                    "sticker_id": sticker_id,
                    "location_x": 0,
                    "location_y": 0,
                    "scale": 0,
                    "layer": offset,
                    "rotate": 0,
                })
            layout.append({
                "page_id": background_id,
                "foreground": 0,
                "sticker_display_info": stickers,
            })
        harness = self._harness(temporary, values)
        before = deepcopy(harness.plan._settings_store.snapshot())
        frame, response = harness.layout_request({"sticker_show_info": layout})
        self.assertEqual(response, ())
        self.assertEqual(harness.connection._state, "initialized")
        self.assertEqual(harness.connection._last_request_index, frame.index)
        self.assertEqual(harness.connection._events[-1].code, "profile_sticker_layout_rejected")
        self.assertEqual(harness.plan._settings_store.snapshot(), before)

    def test_unowned_or_expired_asset_request_returns_result_two_atomically(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values[32009]["icon_list"] = [{
            "id": _ICON_ID, "obtain_time": _NOW - 10, "lasted_time": 10,
        }]
        harness = self._harness(temporary, values)
        before_state = deepcopy(harness.plan._settings_store.snapshot())
        before_seed = deepcopy(harness.plan._seed)
        _frame, responses = harness.request(32032, {"icon_id": _ICON_ID})
        self.assertEqual([frame.command for frame in responses], [32033])
        self.assertEqual(self.codec.decode("p32_pb.sc_32033", responses[0].body), {"result": 2})
        self.assertEqual(harness.plan._settings_store.snapshot(), before_state)
        self.assertEqual(harness.plan._seed, before_seed)
        self.assertEqual(harness.connection._state, "initialized")

    def test_omitted_repeated_wire_fields_clear_heroes_and_tags(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        values = _values()
        values[32009]["heroes"] = [_SECOND_HERO_ID]
        values[32009]["used_tag_list"] = [_TAG_ID]
        harness = self._harness(temporary, values)

        _frame, hero_response = harness.request(32014, {"heroes": []})
        _frame, tag_response = harness.request(32116, {"tags": []})
        self.assertEqual(self.codec.decode("p32_pb.sc_32015", hero_response[0].body),
                         {"result": 0})
        self.assertEqual(self.codec.decode("p32_pb.sc_32117", tag_response[0].body),
                         {"result": 0})
        state = harness.plan._settings_store.snapshot()
        self.assertEqual([row["request"] for row in state["role_transactions"]],
                         [{"heroes": []}, {"tags": []}])
        projected, _own, _balances, _sources = _projected_profile(harness.plan)
        self.assertEqual(projected["heroes"], [])
        self.assertEqual(projected["used_tag_list"], [])
        self.assertEqual(harness.connection._state, "initialized")

    def test_unknown_wire_ack_and_request_index_guards_use_owned_rpc_boundary(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        harness = self._harness(temporary)
        valid = self.codec.encode("p32_pb.cs_32032", {"icon_id": _ICON_ID})
        unknown_field = b"\xA0\x06\x01"  # field 100, varint value 1
        bad_wire = ClientFrame(
            32032, 1, harness.connection._highest_server_index,
            valid + unknown_field, 8,
        )
        with self.assertRaisesRegex(Exception, "gear-rpc-payload-invalid"):
            harness.connection._handle_extension_rpc(bad_wire)
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)

        bad_ack = ClientFrame(
            32032, 1, harness.connection._highest_server_index + 1,
            valid, 8,
        )
        with self.assertRaises(Exception):
            harness.connection._handle_extension_rpc(bad_ack)
        bad_index = ClientFrame(32032, 0, 0, valid, 8)
        with self.assertRaises(Exception):
            harness.connection._handle_extension_rpc(bad_index)
        self.assertEqual(harness.plan._settings_store.snapshot()["revision"], 0)


if __name__ == "__main__":
    unittest.main()
