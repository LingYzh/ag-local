from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v5_server.business.h06_session import (
    SCHEMA_SHA256,
    SERVER_TIME_VERIFY_ANCHOR,
    SessionBroker,
    SessionConfig,
    SessionError,
)
from v5_server.business.h07_initialization import (
    CURRENT_BUNDLE_SHA256,
    CURRENT_TUPLE,
    RECENT_SESSION_EVENTS,
    HERO_ID,
    HERO_SKILL_IDS,
    ORIGIN,
    PLAN_ID,
    PLAN_ID_V4,
    InitializationError,
    InitializationPlan,
    _ITEMS,
    _ITEMS_V2,
    _ITEMS_V3,
    _ITEMS_V4,
    _RESIDENT_TASK_IDS,
)
from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
SESSION_SHA256 = "e" * 64
REGISTER_TIMESTAMP = 1_699_000_000
UID_SIGN = "0123456789abcdef" * 2


def _json_bytes(value) -> bytes:
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _content():
    return {
        "format_version": 1,
        "tuple": dict(CURRENT_TUPLE),
        "source": {
            "bundle_sha256": CURRENT_BUNDLE_SHA256,
            "assets": {
                "HeroCfg.lua": "a" * 64,
                "GameSetting.lua": "b" * 64,
                "SkinCfg.lua": "c" * 64,
                "GuideBaseCfg.lua": "d" * 64,
            },
        },
        "starter": {
            "hero_id": 1084,
            "skin_id": 1084,
            "star": 100,
            "scene_id": 6000,
            "skill_ids": list(HERO_SKILL_IDS),
            "trust": {"level": 0, "exp": 0, "mood": 1},
        },
        "guide_policy": {"completed": [501], "weak_completed": []},
        "clock": {"timezone_offset_minutes": 480, "daily_refresh_hour": 5},
        "hypotheses": ["Local current-client initialization candidate; native validation pending."],
    }


def _seed(session_hash: str = SESSION_SHA256):
    return {
        "format_version": 1,
        "tuple": dict(CURRENT_TUPLE),
        "origin": ORIGIN,
        "session_config_sha256": session_hash,
        "player": {
            "nick": "Local Starter",
            "total_exp": 0,
            "plot_progress": 0,
            "original_level": 1,
        },
        "hero_id": HERO_ID,
        "completed_guides": [501],
        "weak_completed_guides": [],
        "story_list": [],
        "currency_list": [],
    }


def _plan():
    items = []
    prior = None
    for command, provider, message in _ITEMS:
        item_id = "provider-%d" % command
        items.append(
            {
                "id": item_id,
                "command": command,
                "message": message,
                "trigger": "after_cs_10200",
                "preconditions": ["authenticated", "local_seed_bound"],
                "after": [] if prior is None else [prior],
                "provider": provider,
                "necessity": "Bounded synthetic test provider.",
                "evidence": ["Synthetic fixture only."],
                "failure": "abort_connection",
                "fixture": "synthetic-current-schema",
                "verified_scope": "static_candidate",
            }
        )
        prior = item_id
    return {
        "format_version": 1,
        "tuple": dict(CURRENT_TUPLE),
        "plan_id": PLAN_ID,
        "trigger": {
            "phase": "initialization",
            "command": 10200,
            "message": "p10_pb.cs_10200",
        },
        "items": items,
    }


def _content_v2():
    content = _content()
    content["format_version"] = 2
    content["resident_tasks"] = {
        "activity_ids": [4243101],
        "task_ids": list(_RESIDENT_TASK_IDS),
    }
    return content


def _seed_v2(session_hash: str = SESSION_SHA256):
    seed = _seed(session_hash)
    seed["format_version"] = 2
    seed["task_list"] = [
        {"id": task_id, "progress": 0, "complete_flag": 0, "expired_timestamp": 0}
        for task_id in _RESIDENT_TASK_IDS
    ]
    return seed


def _plan_v2():
    items = []
    prior = None
    for command, provider, message in _ITEMS_V2:
        item_id = "provider-%d" % command
        items.append(
            {
                "id": item_id,
                "command": command,
                "message": message,
                "trigger": "after_cs_10200",
                "preconditions": ["authenticated", "local_seed_bound"],
                "after": [] if prior is None else [prior],
                "provider": provider,
                "necessity": "Bounded synthetic test provider.",
                "evidence": ["Synthetic fixture only."],
                "failure": "abort_connection",
                "fixture": "synthetic-current-schema",
                "verified_scope": "static_candidate",
            }
        )
        prior = item_id
    return {
        "format_version": 2,
        "tuple": dict(CURRENT_TUPLE),
        "plan_id": "531-minimal-hall-probe-v2",
        "trigger": {
            "phase": "initialization",
            "command": 10200,
            "message": "p10_pb.cs_10200",
        },
        "items": items,
    }


def _content_v3():
    content = _content_v2()
    content["format_version"] = 3
    content["qworld_functions"] = {"unlocked_ids": []}
    return content


def _seed_v3(session_hash: str = SESSION_SHA256):
    seed = _seed_v2(session_hash)
    seed["format_version"] = 3
    seed["qworld_unlocked_functions"] = []
    return seed


def _plan_v3():
    items = []
    prior = None
    for command, provider, message in _ITEMS_V3:
        item_id = "provider-%d" % command
        items.append(
            {
                "id": item_id,
                "command": command,
                "message": message,
                "trigger": "after_cs_10200",
                "preconditions": ["authenticated", "local_seed_bound"],
                "after": [] if prior is None else [prior],
                "provider": provider,
                "necessity": "Bounded synthetic test provider.",
                "evidence": ["Synthetic fixture only."],
                "failure": "abort_connection",
                "fixture": "synthetic-current-schema",
                "verified_scope": "static_candidate",
            }
        )
        prior = item_id
    return {
        "format_version": 3,
        "tuple": dict(CURRENT_TUPLE),
        "plan_id": "531-minimal-hall-probe-v3",
        "trigger": {
            "phase": "initialization",
            "command": 10200,
            "message": "p10_pb.cs_10200",
        },
        "items": items,
    }


_PROFILE_DEFAULTS_V4 = {
    "avatar_id": 2110841,
    "avatar_frame_id": 2001,
    "sticker_background_id": 4002,
    "card_background_id": 8001,
    "chat_bubble_id": 9001,
    "table_setting": {
        "pattern_id": 0,
        "pattern_scope": 1,
        "switch_frequency": 1,
        "entry_time": 1,
    },
}
_PROFILE_LIST_FIELDS_V4 = (
    "icon_list",
    "icon_frame_list",
    "sticker_show_info",
    "all_background_list",
    "all_sticker_list",
    "poster_background_list",
    "info_list",
    "today_send_like",
    "information_background_list",
    "tag_info_list",
    "used_tag_list",
    "chat_bubble_list",
    "random_info",
    "all_foreground_list",
    "admitted_suit_reaward_list",
    "game_icon",
    "table_setting_module",
)


def _profile_v4():
    return {
        "sign": "",
        "heroes": [HERO_ID],
        "poster_girl": HERO_ID,
        "icon": _PROFILE_DEFAULTS_V4["avatar_id"],
        "icon_frame": _PROFILE_DEFAULTS_V4["avatar_frame_id"],
        "sticker_background": _PROFILE_DEFAULTS_V4["sticker_background_id"],
        "poster_background_id": 6000,
        "likes": 0,
        "information_background_id": _PROFILE_DEFAULTS_V4["card_background_id"],
        "chat_bubble": _PROFILE_DEFAULTS_V4["chat_bubble_id"],
        "table_setting": dict(_PROFILE_DEFAULTS_V4["table_setting"]),
        **{key: [] for key in _PROFILE_LIST_FIELDS_V4},
    }


def _content_v4():
    content = _content_v3()
    content["format_version"] = 4
    content["profile_defaults"] = json.loads(_json_bytes(_PROFILE_DEFAULTS_V4))
    return content


def _seed_v4(session_hash: str = SESSION_SHA256):
    seed = _seed_v3(session_hash)
    seed["format_version"] = 4
    seed["profile"] = _profile_v4()
    return seed


def _plan_v4():
    items = []
    prior = None
    for command, provider, message in _ITEMS_V4:
        item_id = "provider-%d" % command
        items.append(
            {
                "id": item_id,
                "command": command,
                "message": message,
                "trigger": "after_cs_10200",
                "preconditions": ["authenticated", "local_seed_bound"],
                "after": [] if prior is None else [prior],
                "provider": provider,
                "necessity": "Bounded synthetic test provider.",
                "evidence": ["Synthetic fixture only."],
                "failure": "abort_connection",
                "fixture": "synthetic-current-schema",
                "verified_scope": "static_candidate",
            }
        )
        prior = item_id
    return {
        "format_version": 4,
        "tuple": dict(CURRENT_TUPLE),
        "plan_id": PLAN_ID_V4,
        "trigger": {
            "phase": "initialization",
            "command": 10200,
            "message": "p10_pb.cs_10200",
        },
        "items": items,
    }


def _make_plan(schema_raw, *, now=1_800_000_000, clock=None, content=None, seed=None,
               plan=None, session_hash=SESSION_SHA256):
    content_value = _content() if content is None else content
    seed_value = _seed() if seed is None else seed
    plan_value = _plan() if plan is None else plan
    return InitializationPlan(
        schema_raw=schema_raw,
        content_raw=content_value if type(content_value) is bytes else _json_bytes(content_value),
        seed_raw=seed_value if type(seed_value) is bytes else _json_bytes(seed_value),
        plan_raw=plan_value if type(plan_value) is bytes else _json_bytes(plan_value),
        session_config_sha256=session_hash,
        clock=(lambda: now) if clock is None else clock,
    )


class H07InitializationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_raw = SCHEMA_PATH.read_bytes()
        if hashlib.sha256(cls.schema_raw).hexdigest() != SCHEMA_SHA256:
            raise RuntimeError("current H06 schema hash changed")
        cls.plan = _make_plan(cls.schema_raw)
        cls.codec = cls.plan._codec

    def setUp(self):
        self.now = [1_800_000_000]
        self.config = SessionConfig(
            account="local-lab-account",
            gateway_password="local-gateway-secret",
            channel_id=17,
            app_id="local-app-531",
            platform_type=4,
            server_id=9,
            game_ip="127.0.0.1",
            game_port=18105,
            user_id=(1 << 63) + 17,
            register_timestamp=REGISTER_TIMESTAMP,
            uid_sign=UID_SIGN,
        )
        self.token_counter = [0]
        self.broker = SessionBroker(
            self.codec,
            self.config,
            clock=lambda: self.now[0],
            token_factory=self._next_token,
        )
        self.plan = self.make_plan(clock=lambda: self.now[0])

    def make_plan(self, *, clock=None, **overrides):
        return _make_plan(
            self.schema_raw,
            clock=(lambda: self.now[0]) if clock is None else clock,
            content=overrides.get("content"),
            seed=overrides.get("seed"),
            plan=overrides.get("plan"),
            session_hash=overrides.get("session_hash", SESSION_SHA256),
        )

    def make_v2_plan(self, *, clock=None, content=None, seed=None, plan=None):
        return self.make_plan(
            clock=clock,
            content=_content_v2() if content is None else content,
            seed=_seed_v2() if seed is None else seed,
            plan=_plan_v2() if plan is None else plan,
        )

    def make_v3_plan(self, *, clock=None, content=None, seed=None, plan=None):
        return self.make_plan(
            clock=clock,
            content=_content_v3() if content is None else content,
            seed=_seed_v3() if seed is None else seed,
            plan=_plan_v3() if plan is None else plan,
        )

    def make_v4_plan(self, *, clock=None, content=None, seed=None, plan=None):
        return self.make_plan(
            clock=clock,
            content=_content_v4() if content is None else content,
            seed=_seed_v4() if seed is None else seed,
            plan=_plan_v4() if plan is None else plan,
        )

    def _next_token(self):
        self.token_counter[0] += 1
        return "local-ticket-%d" % self.token_counter[0]

    def gateway_frame(self, *, token=None, ack=0, marker=8, index=0):
        values = {
            "channel_id": self.config.channel_id,
            "account": self.config.account,
            "timestamp": self.now[0],
            "token": self.config.gateway_password if token is None else token,
            "app_id": self.config.app_id,
            "platform_type": self.config.platform_type,
        }
        return ClientFrame(10038, index, ack, self.codec.encode("p10_pb.cs_10038", values), marker)

    def game_frame(self, token):
        values = {
            "channel_id": self.config.channel_id,
            "server_id": self.config.server_id,
            "account": self.config.account,
            "user_id": self.config.user_id,
            "timestamp": self.now[0],
            "gstoken": token,
            "type": 0,
            "platform_type": self.config.platform_type,
            "client_vs": "307",
            "resource_vs": "321",
        }
        return ClientFrame(10042, 0, 0, self.codec.encode("p10_pb.cs_10042", values), 8)

    def heartbeat_frame(self, *, need_request=1, ack=0, marker=8, index=0):
        body = self.codec.encode("p10_pb.cs_10050", {"need_request": need_request})
        return ClientFrame(10050, index, ack, body, marker)

    def home_scene_frame(self, *, scene_id=6000, request_index=1, ack=11, marker=8, body=None):
        if body is None:
            body = self.codec.encode("p32_pb.cs_32108", {"poster_background_id": scene_id})
        return ClientFrame(32108, request_index, ack, body, marker)

    def home_bgm_frame(self, *, music_id=4, request_index=2, ack=12, marker=8, body=None):
        if body is None:
            body = self.codec.encode("p12_pb.cs_12026", {"id": music_id})
        return ClientFrame(12026, request_index, ack, body, marker)

    def skin_selection_frame(self, *, hero_id=1084, skin_id=0, request_index=1,
                             ack=11, marker=8, body=None):
        if body is None:
            body = self.codec.encode(
                "p14_pb.cs_14034", {"hero_id": hero_id, "skin_id": skin_id}
            )
        return ClientFrame(14034, request_index, ack, body, marker)

    def hero_info_frame(self, *, hero_id=1084, request_index=1, ack=11, marker=8, body=None):
        if body is None:
            body = self.codec.encode("p14_pb.cs_14042", {"hero_id": hero_id})
        return ClientFrame(14042, request_index, ack, body, marker)

    def poster_touch_frame(self, *, request_index=1, ack=11, marker=8, body=b""):
        return ClientFrame(32054, request_index, ack, body, marker)

    def poster_selection_frame(self, *, background_id=6000, hero_id=1084,
                               ack=11, marker=8, index=0, body=None):
        if body is None:
            body = self.codec.encode(
                "p32_pb.cs_32132", {"background_id": background_id, "hero_id": hero_id}
            )
        return ClientFrame(32132, index, ack, body, marker)

    def chat_ui_notification_frame(self, *, operation=2, ack=11, marker=8, index=0, body=None):
        if body is None:
            body = self.codec.encode("p27_pb.cs_27012", {"operation": operation})
        return ClientFrame(27012, index, ack, body, marker)

    def empty_chat_receipt_frame(self, *, msg_id_list=None, channel=2,
                                 ack=11, marker=8, index=0, body=None):
        if body is None:
            values = {"channel": channel}
            if msg_id_list is not None:
                values["msg_id_list"] = msg_id_list
            body = self.codec.encode("p19_pb.cs_19036", values)
        return ClientFrame(19036, index, ack, body, marker)

    def telemetry_frame(self, *, event_name="test-event", attribute_json="null",
                        records=None, ack=11, marker=8, index=0, body=None):
        if body is None:
            if records is None:
                records = [{"event_name": event_name, "attribute_json": attribute_json}]
            body = self.codec.encode("p38_pb.cs_38014", {"log_list": records})
        return ClientFrame(38014, index, ack, body, marker)

    def stay_time_frame(self, *, records=None, ack=11, marker=8, index=0, body=None):
        if body is None:
            if records is None:
                records = [{"id": "hallvisible", "time": 1}]
            body = self.codec.encode("p38_pb.cs_38016", {"log_list": records})
        return ClientFrame(38016, index, ack, body, marker)

    def initialized_v3_game(self):
        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        frames = game.handle(self.boundary_frame())
        self.assertEqual(game.state, "initialized")
        self.assertEqual(frames[-1].command, 10201)
        return game

    def initialized_v4_game(self):
        self.plan = self.make_v4_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        frames = game.handle(self.boundary_frame())
        self.assertEqual(game.state, "initialized")
        self.assertEqual(frames[-1].command, 10201)
        return game

    @staticmethod
    def boundary_frame():
        return ClientFrame(10200, 0, 0, b"", 8)

    def issue_ticket(self):
        gateway = self.plan.new_connection(self.broker, "gateway")
        responses = gateway.handle(self.gateway_frame())
        self.assertEqual(len(responses), 1)
        values = self.codec.decode("p10_pb.sc_10039", responses[0].body)
        return values["gstoken"]

    def authenticate(self):
        token = self.issue_ticket()
        game = self.plan.new_connection(self.broker, "game")
        response = game.handle(self.game_frame(token))
        game.responses_sent(response)
        self.assertEqual([item.command for item in response], [10043])
        return game, token

    def test_valid_artifacts_are_strictly_bound_and_skill_ids_are_pinned(self):
        plan = self.make_plan()
        self.assertEqual(plan._content["starter"]["skill_ids"], list(HERO_SKILL_IDS))
        self.assertEqual(plan._seed["session_config_sha256"], SESSION_SHA256)
        self.assertEqual(plan._plan["plan_id"], PLAN_ID)

    def test_v2_artifacts_are_bound_to_four_exact_resident_task_rows(self):
        plan = self.make_v2_plan()
        self.assertEqual(plan._content["format_version"], 2)
        self.assertEqual(plan._seed["format_version"], 2)
        self.assertEqual(plan._plan["plan_id"], "531-minimal-hall-probe-v2")
        self.assertEqual(plan._content["resident_tasks"]["activity_ids"], [4243101])
        self.assertEqual(plan._seed["task_list"], _seed_v2()["task_list"])
        self.assertEqual(len(plan._items), 10)

    def test_v2_rejects_foreign_duplicate_or_nonzero_resident_task_state(self):
        content = _content_v2()
        content["resident_tasks"]["task_ids"][0] = 50101005
        cases = [(content, _seed_v2(), "initialization-content-resident-tasks-invalid")]

        content = _content_v2()
        content["resident_tasks"]["task_ids"][1] = content["resident_tasks"]["task_ids"][0]
        cases.append((content, _seed_v2(), "initialization-content-resident-tasks-invalid"))

        for field in ("progress", "complete_flag", "expired_timestamp"):
            seed = _seed_v2()
            seed["task_list"][0][field] = 1
            cases.append((_content_v2(), seed, "initialization-seed-resident-tasks-invalid"))

        seed = _seed_v2()
        seed["task_list"][0]["id"] = 50101999
        cases.append((_content_v2(), seed, "initialization-seed-resident-tasks-invalid"))

        seed = _seed_v2()
        seed["task_list"][1]["id"] = seed["task_list"][0]["id"]
        cases.append((_content_v2(), seed, "initialization-seed-resident-tasks-invalid"))

        seed = _seed_v2()
        seed["task_list"][0]["reward"] = 1
        cases.append((_content_v2(), seed, "initialization-seed-resident-tasks-invalid"))

        for content, seed, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(InitializationError) as caught:
                self.make_v2_plan(content=content, seed=seed)
            self.assertEqual(caught.exception.code, expected)

    def test_v2_rejects_mixed_artifact_versions_and_wrong_plan_order(self):
        seed = _seed_v2()
        seed["format_version"] = 1
        with self.assertRaises(InitializationError) as caught:
            self.make_v2_plan(seed=seed)
        self.assertEqual(caught.exception.code, "initialization-seed-tuple-invalid")

        plan = _plan_v2()
        plan["items"][8], plan["items"][9] = plan["items"][9], plan["items"][8]
        with self.assertRaises(InitializationError) as caught:
            self.make_v2_plan(plan=plan)
        self.assertEqual(caught.exception.code, "initialization-plan-item-invalid")

        with self.assertRaises(InitializationError) as caught:
            self.make_v2_plan(plan=_plan())
        self.assertEqual(caught.exception.code, "initialization-plan-tuple-invalid")

    def test_v2_game_handshake_roundtrips_four_zero_tasks_before_10201(self):
        plan = self.make_v2_plan()
        token = self.issue_ticket()
        game = plan.new_connection(self.broker, "game")
        self.assertEqual([item.command for item in game.handle(self.game_frame(token))], [10043])
        frames = game.handle(self.boundary_frame())
        self.assertEqual(
            [frame.command for frame in frames],
            [10503, 23009, 12009, 12001, 12011, 12111, 15009, 14009, 28001, 10201],
        )
        self.assertEqual([frame.index for frame in frames], [0] * 10)
        self.assertEqual([frame.server_index for frame in frames], list(range(1, 11)))
        self.assertEqual({frame.compress for frame in frames}, {0})
        task_frame = frames[8]
        tasks = self.codec.decode("p28_pb.sc_28001", task_frame.body)
        self.assertEqual(tasks["send_type"], 0)
        self.assertEqual(tasks["newbie_phase"], 1)
        self.assertEqual(tasks["assignment_phase"], 1)
        self.assertEqual(
            tasks["assignment_list"],
            [
                {"id": task_id, "progress": 0, "complete_flag": 0, "expired_timestamp": 0}
                for task_id in _RESIDENT_TASK_IDS
            ],
        )
        self.assertEqual(frames[-1].command, 10201)

    def test_v3_artifacts_bind_empty_qworld_state_and_fixed_v2_task_candidate(self):
        plan = self.make_v3_plan()
        self.assertEqual(plan._content["format_version"], 3)
        self.assertEqual(plan._seed["format_version"], 3)
        self.assertEqual(plan._plan["plan_id"], "531-minimal-hall-probe-v3")
        self.assertEqual(plan._content["qworld_functions"], {"unlocked_ids": []})
        self.assertEqual(plan._seed["qworld_unlocked_functions"], [])
        self.assertEqual(plan._content["resident_tasks"], _content_v2()["resident_tasks"])
        self.assertEqual(plan._seed["task_list"], _seed_v2()["task_list"])
        self.assertEqual(len(plan._items), 11)
        self.assertEqual(plan._items[8:11], _ITEMS_V3[8:11])

    def test_v3_rejects_nonempty_wrong_type_or_missing_qworld_state(self):
        cases = []
        content = _content_v3()
        content["qworld_functions"]["unlocked_ids"] = [111010101]
        cases.append((content, _seed_v3(), "initialization-content-qworld-functions-invalid"))

        content = _content_v3()
        content["qworld_functions"]["unlocked_ids"] = 1
        cases.append((content, _seed_v3(), "initialization-content-qworld-functions-invalid"))

        content = _content_v3()
        del content["qworld_functions"]
        cases.append((content, _seed_v3(), "initialization-content-shape-invalid"))

        seed = _seed_v3()
        seed["qworld_unlocked_functions"] = [111010101]
        cases.append((_content_v3(), seed, "initialization-seed-qworld-functions-invalid"))

        seed = _seed_v3()
        seed["qworld_unlocked_functions"] = None
        cases.append((_content_v3(), seed, "initialization-seed-qworld-functions-invalid"))

        seed = _seed_v3()
        del seed["qworld_unlocked_functions"]
        cases.append((_content_v3(), seed, "initialization-seed-shape-invalid"))

        for content, seed, expected in cases:
            with self.subTest(expected=expected, content=content), self.assertRaises(InitializationError) as caught:
                self.make_v3_plan(content=content, seed=seed)
            self.assertEqual(caught.exception.code, expected)

    def test_v3_rejects_mixed_artifact_versions_and_wrong_plan_version(self):
        seed = _seed_v2()
        with self.assertRaises(InitializationError) as caught:
            self.make_v3_plan(seed=seed)
        self.assertEqual(caught.exception.code, "initialization-seed-shape-invalid")

        plan = _plan_v2()
        with self.assertRaises(InitializationError) as caught:
            self.make_v3_plan(plan=plan)
        self.assertEqual(caught.exception.code, "initialization-plan-tuple-invalid")

        content = _content_v3()
        content["qworld_functions"] = {"unlocked_ids": [], "other": 0}
        with self.assertRaises(InitializationError) as caught:
            self.make_v3_plan(content=content)
        self.assertEqual(caught.exception.code, "initialization-content-qworld-functions-invalid")

    def test_v3_game_handshake_sends_empty_qworld_before_10201_and_acks_next_index(self):
        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        token = self.issue_ticket()
        game = self.plan.new_connection(self.broker, "game")
        self.assertEqual([item.command for item in game.handle(self.game_frame(token))], [10043])

        frames = game.handle(self.boundary_frame())
        expected = [10503, 23009, 12009, 12001, 12011, 12111, 15009, 14009, 28001, 28837, 10201]
        self.assertEqual([frame.command for frame in frames], expected)
        self.assertEqual([frame.index for frame in frames], [0] * len(expected))
        self.assertEqual([frame.server_index for frame in frames], list(range(1, 12)))
        self.assertEqual({frame.compress for frame in frames}, {0})

        qworld_frame = frames[9]
        self.assertEqual(qworld_frame.body, b"")
        self.assertEqual(self.codec.decode("p28_pb.sc_28837", qworld_frame.body), {})
        self.assertEqual(frames[-1].command, 10201)

        beat = game.handle(self.heartbeat_frame(ack=11))[0]
        self.assertEqual((beat.command, beat.server_index), (10051, 12))
        self.assertEqual(
            self.codec.decode("p10_pb.sc_10051", beat.body),
            {"state": 0, "timestamp": self.now[0], "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR},
        )

    def test_v3_default_home_scene_rpc_echoes_request_index_and_sequences_ack(self):
        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        init_frames = game.handle(self.boundary_frame())
        self.assertEqual(init_frames[-1].command, 10201)

        response = game.handle(self.home_scene_frame())[0]
        self.assertEqual((response.command, response.index, response.server_index, response.compress),
                         (32109, 1, 12, 0))
        self.assertEqual(self.codec.decode("p32_pb.sc_32109", response.body), {"result": 0})
        self.assertEqual(game.events[-1].code, "home_scene_default_confirmed")

        bgm = game.handle(self.home_bgm_frame())[0]
        self.assertEqual((bgm.command, bgm.index, bgm.server_index, bgm.compress), (12027, 2, 13, 0))
        self.assertEqual(self.codec.decode("p12_pb.sc_12027", bgm.body), {"result": 0})
        self.assertEqual(game._selected_bgm_id, 4)
        self.assertEqual(game.events[-1].code, "home_default_bgm_selected")

        heartbeat = game.handle(self.heartbeat_frame(ack=13))[0]
        self.assertEqual((heartbeat.command, heartbeat.index, heartbeat.server_index), (10051, 0, 14))
        self.assertEqual(self.codec.decode("p10_pb.sc_10051", heartbeat.body)["state"], 0)

    def test_v3_default_bgm_requires_confirmed_scene_and_returns_only_current_track(self):
        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        init_frames = game.handle(self.boundary_frame())
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.home_bgm_frame(request_index=1, ack=init_frames[-1].server_index))
        self.assertEqual(caught.exception.code, "home-bgm-before-home-scene")
        self.assertEqual(game._selected_bgm_id, 0)

        cases = (
            (self.home_bgm_frame(music_id=5), "home-bgm-not-supported"),
            (self.home_bgm_frame(body=b""), "home-bgm-payload-invalid"),
            (self.home_bgm_frame(body=b"\x10\x01"), "home-bgm-payload-invalid"),
            (self.home_bgm_frame(request_index=1), "invalid-home-bgm-request-index"),
            (self.home_bgm_frame(ack=13), "invalid-server-acknowledgement"),
            (self.home_bgm_frame(request_index=0), "invalid-home-bgm-request-index"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected, body=frame.body):
                self.plan = self.make_v3_plan(clock=lambda: self.now[0])
                game, _token = self.authenticate()
                game.handle(self.boundary_frame())
                game.handle(self.home_scene_frame())
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(game.state, "failed")
                self.assertEqual(game._selected_bgm_id, 0)
                self.assertEqual(game._last_request_index, 1)
                self.assertEqual(game._highest_server_index, 12)

    def test_v3_home_scene_rpc_rejects_nondefault_malformed_and_unknown_payloads(self):
        cases = (
            (self.home_scene_frame(scene_id=6100), "home-scene-other-client-default-unsupported"),
            (self.home_scene_frame(scene_id=6200), "home-scene-not-supported"),
            (self.home_scene_frame(body=b"\x00"), "home-scene-payload-invalid"),
            (self.home_scene_frame(body=b"\x10\x01"), "home-scene-payload-invalid"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected, body=frame.body):
                self.plan = self.make_v3_plan(clock=lambda: self.now[0])
                game, _token = self.authenticate()
                game.handle(self.boundary_frame())
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(game.state, "failed")
                self.assertEqual(game._last_request_index, 0)
                self.assertEqual(game._highest_server_index, 11)

    def test_v3_home_scene_rpc_rejects_preinit_zero_replay_and_future_ack(self):
        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.home_scene_frame(ack=0))
        self.assertEqual(caught.exception.code, "unsupported-client-command")

        cases = (
            (self.home_scene_frame(request_index=0), "invalid-home-scene-request-index"),
            (self.home_scene_frame(ack=12), "invalid-server-acknowledgement"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected):
                self.plan = self.make_v3_plan(clock=lambda: self.now[0])
                game, _token = self.authenticate()
                game.handle(self.boundary_frame())
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)

        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        game.handle(self.boundary_frame())
        game.handle(self.home_scene_frame())
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.home_scene_frame(ack=12))
        self.assertEqual(caught.exception.code, "invalid-home-scene-request-index")

    def test_v3_skin_rpc_and_oneway_pushes_share_ack_without_consuming_rpc_or_server_indexes(self):
        game = self.initialized_v3_game()
        self.assertEqual((game._last_ack, game._last_request_index,
                          game._highest_server_index, game._next_server_index), (0, 0, 11, 12))
        self.assertEqual(game._using_skin, 1084)

        pushes = (
            (self.poster_selection_frame(ack=3), "poster_selection_confirmed", 3),
            (self.chat_ui_notification_frame(ack=4), "chat_ui_notification_local_accepted", 4),
            (self.empty_chat_receipt_frame(ack=5), "empty_chat_receipt_accepted", 5),
            (self.telemetry_frame(event_name="PRIVATE_EVENT_SENTINEL", ack=6),
             "local_telemetry_discarded", 6),
        )
        for frame, event_code, expected_ack in pushes:
            with self.subTest(command=frame.command):
                self.assertEqual(game.handle(frame), ())
                self.assertEqual(game.events[-1].code, event_code)
                self.assertEqual(game._last_ack, expected_ack)
                self.assertEqual(game._last_request_index, 0)
                self.assertEqual(game._highest_server_index, 11)
                self.assertEqual(game._next_server_index, 12)

        self.assertNotIn("PRIVATE_EVENT_SENTINEL", repr(game.events))
        first_skin = game.handle(self.skin_selection_frame(skin_id=0, request_index=1, ack=6))[0]
        self.assertEqual((first_skin.command, first_skin.index, first_skin.server_index), (14035, 1, 12))
        self.assertEqual(self.codec.decode("p14_pb.sc_14035", first_skin.body), {"result": 0})
        self.assertEqual(game._using_skin, 0)
        self.assertEqual((game._last_request_index, game._last_ack), (1, 6))

        # A Push acknowledges the new reply but consumes neither the RPC index nor server sequence.
        self.assertEqual(game.handle(self.poster_selection_frame(ack=12)), ())
        self.assertEqual((game._last_request_index, game._last_ack,
                          game._highest_server_index, game._next_server_index), (1, 12, 12, 13))
        scene = game.handle(self.home_scene_frame(request_index=2, ack=12))[0]
        bgm = game.handle(self.home_bgm_frame(request_index=3, ack=13))[0]
        second_skin = game.handle(
            self.skin_selection_frame(skin_id=1084, request_index=4, ack=14)
        )[0]
        self.assertEqual((scene.command, scene.index, scene.server_index), (32109, 2, 13))
        self.assertEqual((bgm.command, bgm.index, bgm.server_index), (12027, 3, 14))
        self.assertEqual((second_skin.command, second_skin.index, second_skin.server_index),
                         (14035, 4, 15))
        self.assertEqual(game._using_skin, 0)
        self.assertEqual((game._last_request_index, game._last_ack,
                          game._highest_server_index, game._next_server_index), (4, 14, 15, 16))
        self.assertEqual(game._auxiliary_push_count, 5)
        self.assertEqual(
            [event.code for event in game.events if event.command in {14034, 32132, 27012, 19036, 38014}],
            ["poster_selection_confirmed", "chat_ui_notification_local_accepted",
             "empty_chat_receipt_accepted", "local_telemetry_discarded",
             "base_skin_selected", "poster_selection_confirmed", "base_skin_selected"],
        )

    def test_v3_skin_reply_then_same_ack_poster_and_three_pushes_survive_heartbeat_barrier(self):
        game = self.initialized_v3_game()
        scene = game.handle(self.home_scene_frame(request_index=1, ack=11))[0]
        bgm = game.handle(self.home_bgm_frame(request_index=2, ack=12))[0]
        skin = game.handle(self.skin_selection_frame(request_index=3, ack=13))[0]
        self.assertEqual((scene.server_index, bgm.server_index, skin.server_index), (12, 13, 14))
        self.assertEqual((game._last_request_index, game._last_ack), (3, 13))

        frames = (
            self.poster_selection_frame(ack=13),
            self.chat_ui_notification_frame(ack=13),
            self.empty_chat_receipt_frame(ack=13),
            self.telemetry_frame(ack=13),
        )
        for frame in frames:
            self.assertEqual(game.handle(frame), ())
        self.assertEqual((game._last_request_index, game._last_ack,
                          game._highest_server_index, game._next_server_index), (3, 13, 14, 15))

        barrier = game.handle(self.heartbeat_frame(ack=13))[0]
        self.assertEqual((barrier.command, barrier.index, barrier.server_index), (10051, 0, 15))
        next_skin = game.handle(self.skin_selection_frame(request_index=4, ack=15))[0]
        self.assertEqual((next_skin.command, next_skin.index, next_skin.server_index), (14035, 4, 16))
        self.assertEqual(game._last_request_index, 4)
        self.assertEqual(game._auxiliary_push_count, 4)

    def test_poster_touch_rpc_reply_then_heartbeat_preserves_sequence(self):
        for version, initialize in ((3, self.initialized_v3_game), (4, self.initialized_v4_game)):
            with self.subTest(format_version=version):
                game = initialize()
                initial_server_index = game._next_server_index
                initial_ack = game._highest_server_index
                touch = game.handle(
                    self.poster_touch_frame(request_index=1, ack=initial_ack)
                )[0]
                self.assertEqual((touch.command, touch.index, touch.server_index),
                                 (32055, 1, initial_server_index))
                self.assertEqual(self.codec.decode("p32_pb.sc_32055", touch.body), {"result": 0})
                self.assertEqual(game._poster_touch_count, 1)
                self.assertEqual(game.events[-1].code, "local_poster_touch_acknowledged")
                self.assertEqual((game._last_request_index, game._last_ack,
                                  game._highest_server_index, game._next_server_index),
                                 (1, initial_ack, initial_server_index, initial_server_index + 1))

                barrier = game.handle(self.heartbeat_frame(ack=touch.server_index))[0]
                self.assertEqual((barrier.command, barrier.server_index),
                                 (10051, initial_server_index + 1))
                next_touch = game.handle(
                    self.poster_touch_frame(request_index=2, ack=barrier.server_index)
                )[0]
                self.assertEqual((next_touch.command, next_touch.index, next_touch.server_index),
                                 (32055, 2, initial_server_index + 2))
                self.assertEqual(game._poster_touch_count, 2)
                self.assertEqual(game._next_server_index, initial_server_index + 3)

    def test_poster_touch_rpc_rejects_bad_index_ack_and_nonempty_payload(self):
        cases = (
            (self.poster_touch_frame(request_index=0), "invalid-poster-touch-request-index"),
            (self.poster_touch_frame(ack=12), "invalid-server-acknowledgement"),
            (self.poster_touch_frame(body=b"\x00"), "poster-touch-payload-not-empty"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected):
                game = self.initialized_v3_game()
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(game._poster_touch_count, 0)
                self.assertEqual((game._last_ack, game._last_request_index,
                                  game._highest_server_index, game._next_server_index), (0, 0, 11, 12))

        game = self.initialized_v3_game()
        game.handle(self.poster_touch_frame(request_index=1, ack=11))
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.poster_touch_frame(request_index=1, ack=12))
        self.assertEqual(caught.exception.code, "invalid-poster-touch-request-index")
        self.assertEqual(game._poster_touch_count, 1)
        self.assertEqual((game._last_ack, game._last_request_index,
                          game._highest_server_index, game._next_server_index), (11, 1, 12, 13))

    def test_poster_touch_encode_failure_does_not_commit_local_or_sequence_state(self):
        game = self.initialized_v3_game()
        original_encode = game._plan._codec.encode

        def fail_touch_response(proto_name, values):
            if proto_name == "p32_pb.sc_32055":
                raise CodecError("injected poster-touch response encoding failure")
            return original_encode(proto_name, values)

        with patch.object(game._plan._codec, "encode", side_effect=fail_touch_response):
            with self.assertRaises(InitializationError) as caught:
                game.handle(self.poster_touch_frame(request_index=1, ack=11))
        self.assertEqual(caught.exception.code, "poster-touch-response-invalid")
        self.assertEqual(game._poster_touch_count, 0)
        self.assertEqual((game._last_ack, game._last_request_index,
                          game._highest_server_index, game._next_server_index), (0, 0, 11, 12))

    def test_owned_hero_info_rpc_replies_then_heartbeat_uses_next_server_index(self):
        for version, initialize in ((3, self.initialized_v3_game), (4, self.initialized_v4_game)):
            with self.subTest(format_version=version):
                game = initialize()
                initial_server_index = game._next_server_index
                initial_ack = game._highest_server_index
                response = game.handle(
                    self.hero_info_frame(request_index=1, ack=initial_ack)
                )[0]
                self.assertEqual((response.command, response.index, response.server_index),
                                 (14043, 1, initial_server_index))
                self.assertEqual(self.codec.decode("p14_pb.sc_14043", response.body), {"result": 0})
                self.assertEqual(game.events[-1].code, "local_hero_info_acknowledged")
                self.assertEqual((game._last_request_index, game._last_ack,
                                  game._highest_server_index, game._next_server_index),
                                 (1, initial_ack, initial_server_index, initial_server_index + 1))

                heartbeat = game.handle(self.heartbeat_frame(ack=response.server_index))[0]
                self.assertEqual((heartbeat.command, heartbeat.server_index),
                                 (10051, initial_server_index + 1))

    def test_format5_hero_info_rpc_accepts_only_owned_hero_keys(self):
        game = self.initialized_v4_game()
        # Exercise the format-5 branch without introducing this test into its own-account fixture.
        game._plan._content["format_version"] = 5
        game._plan._content["allowed_hero_skins"] = {"1084": [1084], "2222": [1]}
        response = game.handle(
            self.hero_info_frame(hero_id=2222, request_index=1, ack=game._highest_server_index)
        )[0]
        self.assertEqual(response.command, 14043)
        self.assertEqual(self.codec.decode("p14_pb.sc_14043", response.body), {"result": 0})
        self.assertEqual(game.events[-1].code, "local_hero_info_acknowledged")

        game = self.initialized_v4_game()
        game._plan._content["format_version"] = 5
        game._plan._content["allowed_hero_skins"] = {"1084": [1084]}
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.hero_info_frame(hero_id=2222, ack=game._highest_server_index))
        self.assertEqual(caught.exception.code, "hero-info-not-owned")
        self.assertEqual(game._last_request_index, 0)

    def test_hero_info_rpc_rejects_unowned_malformed_replayed_and_bad_ack_requests(self):
        cases = (
            (self.hero_info_frame(hero_id=2222), "hero-info-not-owned"),
            (self.hero_info_frame(body=b""), "hero-info-payload-invalid"),
            (self.hero_info_frame(body=b"\x80"), "hero-info-payload-invalid"),
            (self.hero_info_frame(request_index=0), "invalid-hero-info-request-index"),
            (self.hero_info_frame(ack=12), "invalid-server-acknowledgement"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected):
                game = self.initialized_v3_game()
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(game.state, "failed")
                self.assertEqual((game._last_ack, game._last_request_index,
                                  game._highest_server_index, game._next_server_index),
                                 (0, 0, 11, 12))
                self.assertNotIn("2222", repr(game.events))

        game = self.initialized_v3_game()
        response = game.handle(self.hero_info_frame(request_index=1, ack=11))[0]
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.hero_info_frame(request_index=1, ack=response.server_index))
        self.assertEqual(caught.exception.code, "invalid-hero-info-request-index")
        self.assertEqual(game._last_request_index, 1)
        self.assertEqual(game._next_server_index, response.server_index + 1)

    def test_v3_telemetry_accepts_any_json_value_and_exact_depth_and_node_limits(self):
        game = self.initialized_v3_game()
        values = (None, True, 42, -1.25, "arbitrary string", [], {})
        for value in values:
            with self.subTest(value_type=type(value).__name__):
                self.assertEqual(
                    game.handle(self.telemetry_frame(attribute_json=_json_bytes(value).decode("utf-8"), ack=0)),
                    (),
                )
        self.assertEqual(game._auxiliary_push_count, len(values))

        game = self.initialized_v3_game()
        nested_16 = "[" * 16 + "0" + "]" * 16
        self.assertEqual(game.handle(self.telemetry_frame(attribute_json=nested_16, ack=0)), ())
        nodes_1024 = _json_bytes([0] * 1023).decode("utf-8")
        self.assertEqual(game.handle(self.telemetry_frame(attribute_json=nodes_1024, ack=0)), ())
        self.assertEqual(game._auxiliary_push_count, 2)

        max_event_name = "😀" * 128
        self.assertEqual(
            game.handle(self.telemetry_frame(event_name=max_event_name, attribute_json="null", ack=0)),
            (),
        )
        self.assertEqual(game._auxiliary_push_count, 3)

    def test_v3_stay_time_push_accepts_bounded_records_without_reply_or_sequence_consumption(self):
        game = self.initialized_v3_game()
        self.assertEqual(game.handle(self.stay_time_frame(records=[], ack=11)), ())
        self.assertEqual(game.events[-1].code, "local_stay_time_discarded")
        self.assertEqual(game.handle(self.stay_time_frame(ack=11, marker=7)), ())
        self.assertEqual(game.events[-1].code, "local_stay_time_discarded")
        self.assertEqual(game.handle(self.stay_time_frame(
            records=[{"id": "PRIVATE_STAY_TIME_SENTINEL_A", "time": 987654321},
                     {"id": "PRIVATE_STAY_TIME_SENTINEL_B", "time": 987654322},
                     {"id": "😀" * 32, "time": 0xFFFFFFFF}],
            ack=11,
        )), ())
        self.assertEqual(game.events[-1].code, "local_stay_time_discarded")
        self.assertEqual((game._auxiliary_push_count, game._last_ack,
                          game._last_request_index, game._highest_server_index,
                          game._next_server_index), (3, 11, 0, 11, 12))
        self.assertNotIn("PRIVATE_STAY_TIME_SENTINEL_A", repr(game.events))
        self.assertNotIn("PRIVATE_STAY_TIME_SENTINEL_B", repr(game.events))
        self.assertNotIn("987654321", repr(game.events))
        self.assertNotIn("987654322", repr(game.events))
        self.assertNotIn("😀", repr(game.events))

        barrier = game.handle(self.heartbeat_frame(ack=11))
        self.assertEqual(len(barrier), 1)
        self.assertEqual((barrier[0].command, barrier[0].index,
                          barrier[0].server_index), (10051, 0, 12))
        self.assertEqual(game._auxiliary_push_count, 3)

        v4_game = self.initialized_v4_game()
        self.assertEqual(v4_game.handle(self.stay_time_frame()), ())
        self.assertEqual(v4_game.events[-1].code, "local_stay_time_discarded")

    def test_v3_stay_time_push_rejects_bad_headers_payloads_and_record_bounds(self):
        too_many_records = [{"id": "x", "time": 1} for _ in range(65)]
        cases = (
            (self.stay_time_frame(index=1), "invalid-auxiliary-push-index"),
            (self.stay_time_frame(body=b"x" * (16 * 1024 + 1)),
             "local-stay-time-payload-too-large"),
            (self.stay_time_frame(records=too_many_records),
             "local-stay-time-shape-unsupported"),
            (self.stay_time_frame(records=[{"id": "", "time": 1}]),
             "local-stay-time-record-invalid"),
            (self.stay_time_frame(records=[{"id": "x" * 129, "time": 1}]),
             "local-stay-time-record-invalid"),
            (self.stay_time_frame(records=[{"id": "😀" * 33, "time": 1}]),
             "local-stay-time-record-invalid"),
            (self.stay_time_frame(body=b"\x00"), "local-stay-time-payload-invalid"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected):
                game = self.initialized_v3_game()
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(game._auxiliary_push_count, 0)
                self.assertEqual(game._last_ack, 0)
                self.assertNotIn("hallvisible", repr(game.events))

        for decoded_record in (
            {"id": "sentinel-private-id", "time": -1},
            {"id": "sentinel-private-id", "time": 0x100000000},
            {"id": "sentinel-private-id", "time": True},
            {"id": "sentinel-private-id", "time": 1, "unknown": "private"},
            {"id": "\ud800", "time": 1},
        ):
            game = self.initialized_v3_game()
            with patch.object(game._plan._codec, "decode", return_value={"log_list": [decoded_record]}):
                with self.assertRaises(InitializationError) as caught:
                    game.handle(self.stay_time_frame())
            self.assertEqual(caught.exception.code, "local-stay-time-record-invalid")
            self.assertEqual(game._auxiliary_push_count, 0)
            self.assertNotIn("sentinel-private-id", repr(game.events))

    def test_v3_stay_time_push_is_rejected_before_initialization(self):
        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.stay_time_frame(ack=0))
        self.assertEqual(caught.exception.code, "unsupported-client-command")

    def test_v3_mixed_pushes_continue_past_the_old_limit(self):
        game = self.initialized_v3_game()
        telemetry = self.telemetry_frame(ack=0)
        stay = self.stay_time_frame(ack=0)
        for _ in range(1200):
            self.assertEqual(game.handle(telemetry), ())
            self.assertEqual(game.handle(stay), ())
        self.assertEqual(game._auxiliary_push_count, 2400)
        self.assertEqual(game.events[-1].code, "local_stay_time_discarded")
        self.assertNotIn("hallvisible", repr(game.events))
        self.assertEqual(game.handle(self.skin_selection_frame(ack=11))[0].command, 14035)

    def test_v3_skin_rpc_rejects_out_of_scope_requests_and_does_not_commit_on_failure(self):
        cases = (
            (self.skin_selection_frame(hero_id=1085), "skin-selection-not-supported"),
            (self.skin_selection_frame(skin_id=2000), "skin-selection-not-supported"),
            (self.skin_selection_frame(body=b""), "skin-selection-payload-invalid"),
            (self.skin_selection_frame(request_index=0), "invalid-skin-selection-request-index"),
            (self.skin_selection_frame(ack=12), "invalid-server-acknowledgement"),
            (self.skin_selection_frame(marker=6), "invalid-postauthentication-header"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected):
                game = self.initialized_v3_game()
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(game.events[-1].code, expected)
                self.assertEqual(game.state, "failed")
                self.assertEqual(game._using_skin, 1084)
                self.assertEqual((game._last_request_index, game._last_ack,
                                  game._highest_server_index, game._next_server_index),
                                 (0, 0, 11, 12))

        game = self.initialized_v3_game()
        original_encode = game._plan._codec.encode

        def fail_skin_response(message, values):
            if message == "p14_pb.sc_14035":
                raise CodecError("synthetic encoding failure")
            return original_encode(message, values)

        with patch.object(game._plan._codec, "encode", side_effect=fail_skin_response):
            with self.assertRaises(InitializationError) as caught:
                game.handle(self.skin_selection_frame(skin_id=1084, ack=11))
        self.assertEqual(caught.exception.code, "skin-selection-response-invalid")
        self.assertEqual(game.events[-1].code, "skin-selection-response-invalid")
        self.assertEqual(game._using_skin, 1084)
        self.assertEqual((game._last_request_index, game._last_ack,
                          game._highest_server_index, game._next_server_index), (0, 0, 11, 12))

    def test_v3_auxiliary_pushes_reject_bad_payloads_headers_and_telemetry_without_leaking_values(self):
        invalid_json = (
            ('{"duplicate":1,"duplicate":2}', "duplicate-key"),
            ("NaN", "named-nonfinite"),
            ("1e999", "overflow-nonfinite"),
            ("[" * 17 + "0" + "]" * 17, "deep-json"),
            (_json_bytes([0] * 1024).decode("utf-8"), "too-many-json-nodes"),
            ('"' + ("x" * 8191) + '"', "large-attribute"),
        )
        cases = (
            (self.poster_selection_frame(background_id=6100), "poster-selection-not-supported"),
            (self.chat_ui_notification_frame(operation=1), "chat-presence-not-supported"),
            (self.empty_chat_receipt_frame(msg_id_list=[123]), "empty-chat-receipt-not-supported"),
            (self.empty_chat_receipt_frame(channel=1), "empty-chat-receipt-not-supported"),
            (self.telemetry_frame(records=[]), "local-telemetry-shape-unsupported"),
            (self.telemetry_frame(records=[{"event_name": "a", "attribute_json": "null"},
                                           {"event_name": "b", "attribute_json": "null"}]),
             "local-telemetry-shape-unsupported"),
            (self.telemetry_frame(event_name=""), "local-telemetry-record-invalid"),
            (self.telemetry_frame(event_name="x" * 129), "local-telemetry-record-invalid"),
            (self.telemetry_frame(event_name="PRIVATE_EVENT_SENTINEL",
                                  attribute_json='{"PRIVATE_VALUE_SENTINEL":1,"PRIVATE_VALUE_SENTINEL":2}'),
             "local-telemetry-record-invalid"),
            (self.poster_selection_frame(index=1), "invalid-auxiliary-push-index"),
            (self.chat_ui_notification_frame(marker=6), "invalid-postauthentication-header"),
            (self.empty_chat_receipt_frame(ack=12), "invalid-server-acknowledgement"),
            (self.telemetry_frame(body=b"\x00"), "local-telemetry-payload-invalid"),
        )
        cases += tuple(
            (self.telemetry_frame(attribute_json=raw), "local-telemetry-record-invalid")
            for raw, _label in invalid_json
        )
        oversized_rows = [
            {"event_name": "a", "attribute_json": _json_bytes("x" * 8000).decode("utf-8")}
            for _ in range(3)
        ]
        cases += ((self.telemetry_frame(records=oversized_rows),
                   "local-telemetry-payload-too-large"),)

        for frame, expected in cases:
            with self.subTest(command=frame.command, expected=expected):
                game = self.initialized_v3_game()
                with self.assertRaises(InitializationError) as caught:
                    game.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(game.events[-1].code, expected)
                self.assertEqual(game.state, "failed")
                self.assertEqual(game._auxiliary_push_count, 0)
                self.assertEqual((game._last_ack, game._last_request_index,
                                  game._highest_server_index, game._next_server_index), (0, 0, 11, 12))
                self.assertNotIn("PRIVATE_EVENT_SENTINEL", repr(game.events))
                self.assertNotIn("PRIVATE_VALUE_SENTINEL", repr(game.events))

    def test_event_cursor_delivers_each_request_across_history_trimming(self):
        game = self.initialized_v3_game()
        frame = self.telemetry_frame(ack=0)
        cursor = game.event_cursor
        for _ in range(1024):
            self.assertEqual(game.handle(frame), ())
            self.assertEqual([e.code for e in game.events_since(cursor)], ["local_telemetry_discarded"])
            cursor += 1
        self.assertEqual(game.event_cursor, cursor)
        self.assertLessEqual(len(game.events), 2 * RECENT_SESSION_EVENTS)
        self.assertEqual((game._last_ack, game._last_request_index,
                          game._highest_server_index, game._next_server_index), (0, 0, 11, 12))

    def test_skin_and_auxiliary_commands_remain_unsupported_before_initialization_and_in_v1_v2(self):
        def frames():
            return (
                self.hero_info_frame(ack=0),
                self.skin_selection_frame(ack=0),
                self.poster_touch_frame(ack=0),
                self.poster_selection_frame(ack=0),
                self.chat_ui_notification_frame(ack=0),
                self.empty_chat_receipt_frame(ack=0),
                self.telemetry_frame(ack=0),
                self.stay_time_frame(ack=0),
            )

        for version, plan_factory, initialize in (
            ("preinit-v3", lambda: self.make_v3_plan(clock=lambda: self.now[0]), False),
            ("preinit-v4", lambda: self.make_v4_plan(clock=lambda: self.now[0]), False),
            ("v1", lambda: self.make_plan(clock=lambda: self.now[0]), True),
            ("v2", lambda: self.make_v2_plan(clock=lambda: self.now[0]), True),
        ):
            for frame in frames():
                with self.subTest(version=version, command=frame.command):
                    self.plan = plan_factory()
                    game, _token = self.authenticate()
                    if initialize:
                        game.handle(self.boundary_frame())
                    with self.assertRaises(InitializationError) as caught:
                        game.handle(frame)
                    self.assertEqual(caught.exception.code, "unsupported-client-command")
                    self.assertEqual(game.state, "failed")

        for version, plan_factory in (
            ("v3", lambda: self.make_v3_plan(clock=lambda: self.now[0])),
            ("v4", lambda: self.make_v4_plan(clock=lambda: self.now[0])),
        ):
            for command in (11010, 34024, 10700):
                with self.subTest(version=version, command=command):
                    self.plan = plan_factory()
                    game, _token = self.authenticate()
                    game.handle(self.boundary_frame())
                    with self.assertRaises(InitializationError) as caught:
                        game.handle(ClientFrame(command, 0, 0, b"", 8))
                    self.assertEqual(caught.exception.code, "unsupported-client-command")

    def test_32108_remains_unsupported_for_v1_and_v2_and_unknown_v3_commands_stay_rejected(self):
        for plan in (self.make_plan(clock=lambda: self.now[0]),
                     self.make_v2_plan(clock=lambda: self.now[0])):
            with self.subTest(version=plan._content["format_version"]):
                self.plan = plan
                game, _token = self.authenticate()
                frames = game.handle(self.boundary_frame())
                with self.assertRaises(InitializationError) as caught:
                    game.handle(self.home_scene_frame(ack=frames[-1].server_index))
                self.assertEqual(caught.exception.code, "unsupported-client-command")

                game, _token = self.authenticate()
                frames = game.handle(self.boundary_frame())
                with self.assertRaises(InitializationError) as caught:
                    game.handle(self.home_bgm_frame(ack=frames[-1].server_index))
                self.assertEqual(caught.exception.code, "unsupported-client-command")

        self.plan = self.make_v3_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        game.handle(self.boundary_frame())
        with self.assertRaises(InitializationError) as caught:
            game.handle(ClientFrame(12001, 1, 11, b"", 8))
        self.assertEqual(caught.exception.code, "unsupported-client-command")

    def test_rejects_duplicate_nonfinite_oversized_and_wrong_tuple_json(self):
        cases = [
            (b'{"format_version":1,"format_version":1}', _json_bytes(_seed()), _json_bytes(_plan()), "initialization-content-json-invalid"),
            (_json_bytes(_content()).replace(b'"hypotheses":[', b'"hypotheses":[NaN,'), _json_bytes(_seed()), _json_bytes(_plan()), "initialization-content-json-invalid"),
            (b"x" * (1024 * 1024 + 1), _json_bytes(_seed()), _json_bytes(_plan()), "initialization-content-bytes-invalid"),
        ]
        wrong_tuple = _content()
        wrong_tuple["tuple"]["resource"] = 229
        cases.append((_json_bytes(wrong_tuple), _json_bytes(_seed()), _json_bytes(_plan()), "initialization-content-tuple-invalid"))
        for content, seed, plan, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(InitializationError) as caught:
                self.make_plan(content=content, seed=seed, plan=plan)
            self.assertEqual(caught.exception.code, expected)

    def test_rejects_unbounded_or_foreign_seed_state_and_session_binding(self):
        cases = []
        seed = _seed()
        seed["currency_list"] = [{"id": 1, "num": 999999999}]
        cases.append((seed, SESSION_SHA256, "initialization-seed-scope-invalid"))
        seed = _seed()
        seed["story_list"] = [1]
        cases.append((seed, SESSION_SHA256, "initialization-seed-scope-invalid"))
        seed = _seed("f" * 64)
        cases.append((seed, SESSION_SHA256, "initialization-seed-session-binding-invalid"))
        for candidate, session_hash, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(InitializationError) as caught:
                self.make_plan(seed=candidate, session_hash=session_hash)
            self.assertEqual(caught.exception.code, expected)

    def test_rejects_wrong_current_content_ids_and_unpinned_skill_set(self):
        mutations = (
            ("hero_id", 1085, "initialization-content-starter-invalid"),
            ("skin_id", 2001, "initialization-content-starter-invalid"),
            ("star", 1, "initialization-content-starter-invalid"),
            ("scene_id", 6100, "initialization-content-starter-invalid"),
            ("skill_ids", [1084101], "initialization-content-skills-invalid"),
        )
        for key, value, expected in mutations:
            content = _content()
            content["starter"][key] = value
            with self.subTest(field=key), self.assertRaises(InitializationError) as caught:
                self.make_plan(content=content)
            self.assertEqual(caught.exception.code, expected)

    def test_rejects_empty_wrong_order_and_forward_reference_plan(self):
        bad = _plan()
        bad["items"] = []
        cases = [(bad, "initialization-plan-items-invalid")]
        bad = _plan()
        bad["items"][0]["command"] = 10201
        cases.append((bad, "initialization-plan-item-invalid"))
        bad = _plan()
        bad["items"][1]["after"] = [bad["items"][2]["id"]]
        cases.append((bad, "initialization-plan-dependency-invalid"))
        bad = _plan()
        bad["items"][0]["after"] = ["provider-10503"]
        cases.append((bad, "initialization-plan-dependency-invalid"))
        for plan, expected in cases:
            with self.subTest(expected=expected), self.assertRaises(InitializationError) as caught:
                self.make_plan(plan=plan)
            self.assertEqual(caught.exception.code, expected)

    def test_constructor_rejects_clock_out_of_range_before_serving(self):
        for value in (0, True, 1 << 32):
            with self.subTest(value=value), self.assertRaises(InitializationError) as caught:
                self.make_plan(clock=lambda: value)
            self.assertEqual(caught.exception.code, "initialization-clock-out-of-range")

    def test_v4_artifacts_bind_exact_profile_defaults_and_insert_32009_after_14009(self):
        plan = self.make_v4_plan()
        self.assertEqual(plan._content["format_version"], 4)
        self.assertEqual(plan._seed["format_version"], 4)
        self.assertEqual(plan._plan["plan_id"], PLAN_ID_V4)
        self.assertEqual(plan._content["profile_defaults"], _PROFILE_DEFAULTS_V4)
        self.assertEqual(plan._seed["profile"], _profile_v4())
        self.assertEqual(len(plan._items), 12)
        self.assertEqual(
            [(command, provider) for command, provider, _message in plan._items],
            [(command, provider) for command, provider, _message in _ITEMS_V4],
        )
        self.assertEqual(
            [command for command, _provider, _message in plan._items],
            [10503, 23009, 12009, 12001, 12011, 12111, 15009, 14009,
             32009, 28001, 28837, 10201],
        )
        self.assertEqual(plan._items[8], (32009, "seed.profile", "p32_pb.sc_32009"))

    def test_v4_batch_decodes_minimal_profile_defaults_without_extra_unlock_state(self):
        self.plan = self.make_v4_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        responses = game.handle(self.boundary_frame())
        self.assertEqual([frame.command for frame in responses],
                         [command for command, _provider, _message in _ITEMS_V4])
        self.assertEqual(len(responses), 12)
        self.assertEqual([frame.index for frame in responses], [0] * 12)
        self.assertEqual([frame.server_index for frame in responses], list(range(1, 13)))
        self.assertEqual(game.state, "initialized")

        frame = responses[8]
        self.assertEqual(frame.command, 32009)
        profile = self.codec.decode("p32_pb.sc_32009", frame.body)
        expected_wire_profile = {
            key: value for key, value in _profile_v4().items()
            if key not in _PROFILE_LIST_FIELDS_V4
        }
        self.assertEqual(profile, expected_wire_profile)
        self.assertEqual(profile["heroes"], [HERO_ID])
        self.assertEqual(profile["poster_girl"], HERO_ID)
        self.assertEqual(profile["icon"], 2110841)
        self.assertEqual(profile["icon_frame"], 2001)
        self.assertEqual(profile["sticker_background"], 4002)
        self.assertEqual(profile["poster_background_id"], 6000)
        self.assertEqual(profile["information_background_id"], 8001)
        self.assertEqual(profile["chat_bubble"], 9001)
        self.assertEqual(profile["table_setting"], _PROFILE_DEFAULTS_V4["table_setting"])
        self.assertEqual(game._plan._seed["profile"]["heroes"], [HERO_ID])
        for field in _PROFILE_LIST_FIELDS_V4:
            self.assertEqual(game._plan._seed["profile"][field], [], field)

    def test_v4_profile_rejects_missing_fields_foreign_portrait_and_extra_unlocks(self):
        cases = []
        seed = _seed_v4()
        del seed["profile"]["poster_background_list"]
        cases.append((seed, "initialization-seed-profile-invalid"))
        seed = _seed_v4()
        seed["profile"]["table_setting"].pop("entry_time")
        cases.append((seed, "initialization-seed-profile-invalid"))
        seed = _seed_v4()
        seed["profile"]["icon"] = 2110842
        cases.append((seed, "initialization-seed-profile-invalid"))
        seed = _seed_v4()
        seed["profile"]["heroes"] = [HERO_ID, HERO_ID + 1]
        cases.append((seed, "initialization-seed-profile-invalid"))
        seed = _seed_v4()
        seed["profile"]["poster_background_list"] = [{"id": 6100}]
        cases.append((seed, "initialization-seed-profile-invalid"))
        seed = _seed_v4()
        seed["profile"]["table_setting"]["entry_time"] = True
        cases.append((seed, "initialization-seed-profile-invalid"))
        for seed, expected in cases:
            with self.subTest(profile=seed["profile"]), self.assertRaises(InitializationError) as caught:
                self.make_v4_plan(seed=seed)
            self.assertEqual(caught.exception.code, expected)

        content = _content_v4()
        content["profile_defaults"]["avatar_id"] = True
        with self.assertRaises(InitializationError) as caught:
            self.make_v4_plan(content=content)
        self.assertEqual(caught.exception.code, "initialization-content-profile-defaults-invalid")

    def test_v4_rejects_mixed_artifact_versions_wrong_plan_id_and_profile_provider(self):
        with self.assertRaises(InitializationError) as caught:
            self.make_v4_plan(seed=_seed_v3())
        self.assertEqual(caught.exception.code, "initialization-seed-shape-invalid")

        with self.assertRaises(InitializationError) as caught:
            self.make_v4_plan(plan=_plan_v3())
        self.assertEqual(caught.exception.code, "initialization-plan-tuple-invalid")

        plan = _plan_v4()
        plan["plan_id"] = "531-minimal-hall-probe-v3"
        with self.assertRaises(InitializationError) as caught:
            self.make_v4_plan(plan=plan)
        self.assertEqual(caught.exception.code, "initialization-plan-id-invalid")

        plan = _plan_v4()
        plan["items"][8]["provider"] = "seed.qworld_functions"
        with self.assertRaises(InitializationError) as caught:
            self.make_v4_plan(plan=plan)
        self.assertEqual(caught.exception.code, "initialization-plan-item-invalid")

    def test_v4_encoding_failure_at_profile_does_not_commit_a_partial_batch(self):
        self.plan = self.make_v4_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()
        original_encode = game._plan._codec.encode
        encoded_messages = []

        def fail_profile_encoding(message, values):
            encoded_messages.append(message)
            if message == "p32_pb.sc_32009":
                raise CodecError("injected-profile-encoding-failure")
            return original_encode(message, values)

        with patch.object(game._plan._codec, "encode", side_effect=fail_profile_encoding):
            with self.assertRaises(InitializationError) as caught:
                game.handle(self.boundary_frame())
        self.assertEqual(caught.exception.code, "initialization-provider-encoding-failed")
        self.assertEqual(encoded_messages, [message for _command, _provider, message in _ITEMS_V4[:9]])
        self.assertEqual(game.state, "failed")
        self.assertEqual((game._last_ack, game._last_request_index,
                          game._highest_server_index, game._next_server_index), (0, 0, 0, 1))
        self.assertNotIn("initialization_batch_ready", [event.code for event in game.events])

    def test_v4_existing_rpc_and_oneway_push_handlers_keep_shared_sequence_rules(self):
        game = self.initialized_v4_game()
        self.assertEqual((game._highest_server_index, game._next_server_index), (12, 13))
        self.assertEqual(game._using_skin, 1084)

        skin = game.handle(self.skin_selection_frame(request_index=1, ack=12))[0]
        self.assertEqual((skin.command, skin.index, skin.server_index), (14035, 1, 13))
        self.assertEqual(game._using_skin, 0)

        self.assertEqual(game.handle(self.poster_selection_frame(ack=12)), ())
        self.assertEqual((game._last_ack, game._last_request_index,
                          game._highest_server_index, game._next_server_index), (12, 1, 13, 14))

        scene = game.handle(self.home_scene_frame(request_index=2, ack=13))[0]
        bgm = game.handle(self.home_bgm_frame(request_index=3, ack=14))[0]
        self.assertEqual((scene.server_index, bgm.server_index), (14, 15))
        pushes = (
            self.chat_ui_notification_frame(ack=14),
            self.empty_chat_receipt_frame(ack=14),
            self.telemetry_frame(ack=14),
        )
        for frame in pushes:
            self.assertEqual(game.handle(frame), ())
        self.assertEqual((game._last_ack, game._last_request_index,
                          game._highest_server_index, game._next_server_index), (14, 3, 15, 16))

        beat = game.handle(self.heartbeat_frame(ack=15))[0]
        self.assertEqual((beat.command, beat.server_index), (10051, 16))
        self.assertEqual(game.events[-7].code, "poster_selection_confirmed")
        self.assertEqual(game.events[-6].code, "home_scene_default_confirmed")
        self.assertEqual(game.events[-5].code, "home_default_bgm_selected")
        self.assertEqual(game.events[-4].code, "chat_ui_notification_local_accepted")
        self.assertEqual(game.events[-3].code, "empty_chat_receipt_accepted")
        self.assertEqual(game.events[-2].code, "local_telemetry_discarded")
        self.assertEqual(game.events[-1].code, "heartbeat_replied")

    def test_game_handshake_waits_for_10200_then_returns_complete_ordered_batch(self):
        game, _token = self.authenticate()
        self.assertEqual(game.state, "authenticated")
        self.assertEqual(game.events[-1].code, "local_auth_accepted")
        with self.assertRaises(InitializationError) as caught:
            game.handle(ClientFrame(10201, 0, 0, b"", 8))
        self.assertEqual(caught.exception.code, "unsupported-client-command")

        game, _token = self.authenticate()
        responses = game.handle(self.boundary_frame())
        self.assertEqual(
            [item.command for item in responses],
            [10503, 23009, 12009, 12001, 12011, 12111, 15009, 14009, 10201],
        )
        self.assertEqual(game.state, "initialized")
        self.assertEqual([item.index for item in responses], [0] * 9)
        self.assertEqual([item.server_index for item in responses], list(range(1, 10)))
        self.assertEqual({item.compress for item in responses}, {0})
        self.assertEqual(game.events[-1].code, "initialization_batch_ready")

        decoded = {
            command: self.codec.decode(message, response.body)
            for command, response, (_cmd, _provider, message) in zip(
                [item.command for item in responses], responses, _ITEMS, strict=True
            )
        }
        self.assertEqual(decoded[23009]["total_exp"], 0)
        self.assertEqual(decoded[23009]["hero_num"], 1)
        self.assertEqual(decoded[12009], {"user_level": 1})
        self.assertEqual(decoded[12011], {"mod_guide_list": [501]})
        self.assertEqual(decoded[12111], {})
        self.assertNotIn("currency_list", decoded[15009])
        hero = decoded[14009]["hero_info_list"][0]
        self.assertEqual(hero["hero_base_info"]["id"], HERO_ID)
        self.assertEqual(hero["hero_base_info"]["star"], 100)
        self.assertEqual(hero["hero_base_info"]["using_skin"], 1084)
        self.assertEqual(
            [skill["skill_id"] for skill in hero["hero_base_info"]["skill"]],
            list(HERO_SKILL_IDS),
        )
        self.assertEqual(hero["trust"]["mood"], 1)

    def test_events_preserve_authentication_heartbeat_boundary_and_batch_chronology(self):
        game, _token = self.authenticate()
        self.assertEqual(
            [(event.phase, event.command, event.code) for event in game.events],
            [("authentication", 10042, "local_auth_accepted")],
        )

        prior_count = len(game.events)
        game.handle(self.heartbeat_frame())
        heartbeat_delta = game.events[prior_count:]
        self.assertEqual(
            [(event.phase, event.command, event.code) for event in heartbeat_delta],
            [("initialization", 10050, "heartbeat_replied")],
        )

        prior_count = len(game.events)
        batch = game.handle(self.boundary_frame())
        boundary_delta = game.events[prior_count:]
        self.assertEqual(len(batch), 9)
        self.assertEqual(
            [(event.phase, event.command, event.code) for event in boundary_delta],
            [
                ("initialization_boundary", 10200, "boundary_10200"),
                ("initialization", 10200, "initialization_batch_ready"),
            ],
        )
        self.assertEqual(
            [event.command for event in game.events], [10042, 10050, 10200, 10200]
        )
        self.assertEqual(len(set(game.events)), len(game.events))

    def test_runtime_clock_or_provider_failure_closes_without_partial_batch(self):
        clock_values = [self.now[0], 0]
        self.plan = self.make_plan(clock=lambda: clock_values.pop(0))
        game, _token = self.authenticate()
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.boundary_frame())
        self.assertEqual(caught.exception.code, "initialization-clock-out-of-range")
        self.assertEqual(game.state, "failed")
        self.assertEqual(
            [event.code for event in game.events],
            ["local_auth_accepted", "boundary_10200", "initialization-clock-out-of-range"],
        )

        self.plan = self.make_plan(clock=lambda: self.now[0])
        game, _token = self.authenticate()

        def fail_encoding(_now):
            raise InitializationError("initialization-provider-encoding-failed")

        game._plan._encode_provider_bodies = fail_encoding
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.boundary_frame())
        self.assertEqual(caught.exception.code, "initialization-provider-encoding-failed")
        self.assertEqual(game.state, "failed")
        self.assertEqual(
            [event.code for event in game.events],
            ["local_auth_accepted", "boundary_10200", "initialization-provider-encoding-failed"],
        )

    def test_gateway_and_game_heartbeat_are_local_timestamped_and_sequenced(self):
        gateway = self.plan.new_connection(self.broker, "gateway")
        response = gateway.handle(self.gateway_frame())[0]
        self.assertEqual(response.command, 10039)
        beat = gateway.handle(self.heartbeat_frame(need_request=0))[0]
        self.assertEqual((beat.command, beat.index, beat.server_index, beat.compress), (10051, 0, 1, 0))
        values = self.codec.decode("p10_pb.sc_10051", beat.body)
        self.assertEqual(values, {"state": 0, "timestamp": self.now[0], "verify_timestamp": SERVER_TIME_VERIFY_ANCHOR})

        game, _token = self.authenticate()
        first_beat = game.handle(self.heartbeat_frame())[0]
        self.assertEqual(first_beat.server_index, 1)
        batch = game.handle(self.boundary_frame())
        self.assertEqual([frame.server_index for frame in batch], list(range(2, 11)))
        later = game.handle(self.heartbeat_frame(ack=10))[0]
        self.assertEqual(later.server_index, 11)
        self.assertEqual(self.codec.decode("p10_pb.sc_10051", later.body)["state"], 0)

    def test_gateway_same_socket_relogin_revalidates_and_continues_server_sequence(self):
        gateway = self.plan.new_connection(self.broker, "gateway")
        initial = gateway.handle(self.gateway_frame())[0]
        first_token = self.codec.decode("p10_pb.sc_10039", initial.body)["gstoken"]

        first_game = self.plan.new_connection(self.broker, "game")
        first_game_responses = first_game.handle(self.game_frame(first_token))
        first_game.responses_sent(first_game_responses)
        self.assertEqual(first_game_responses[0].command, 10043)
        self.assertEqual(self.broker._tickets, {})

        ack = 0
        for expected_server_index in range(1, 18):
            heartbeat = gateway.handle(self.heartbeat_frame(ack=ack))[0]
            self.assertEqual(heartbeat.server_index, expected_server_index)
            ack = heartbeat.server_index

        retry_responses = gateway.handle(self.gateway_frame(ack=17))
        retry = retry_responses[0]
        gateway.responses_sent(retry_responses)
        self.assertEqual((retry.command, retry.index, retry.server_index), (10039, 0, 18))
        second_token = self.codec.decode("p10_pb.sc_10039", retry.body)["gstoken"]
        self.assertNotEqual(first_token, second_token)
        self.assertEqual(gateway._next_server_index, 19)
        self.assertEqual(gateway._highest_server_index, 18)
        self.assertEqual(gateway._gateway_relogin_count, 1)

        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(self.game_frame(first_token))
        self.assertEqual(caught.exception.code, "ticket-unavailable")
        second_game = self.plan.new_connection(self.broker, "game")
        second_auth = second_game.handle(self.game_frame(second_token))
        second_game.responses_sent(second_auth)
        self.assertEqual(second_auth[0].command, 10043)
        with self.assertRaises(SessionError) as caught:
            self.plan.new_connection(self.broker, "game").handle(self.game_frame(second_token))
        self.assertEqual(caught.exception.code, "ticket-unavailable")

        beat = gateway.handle(self.heartbeat_frame(ack=18))[0]
        self.assertEqual((beat.command, beat.server_index), (10051, 19))
        third_responses = gateway.handle(self.gateway_frame(ack=19))
        third = third_responses[0]
        gateway.responses_sent(third_responses)
        self.assertEqual((third.command, third.server_index), (10039, 20))
        self.assertEqual(gateway._next_server_index, 21)
        self.assertEqual(gateway._highest_server_index, 20)
        self.assertEqual(gateway._last_ack, 19)
        self.assertEqual(gateway.events[-1].code, "gateway_relogin_ticket_issued")
        self.assertNotIn(self.config.account, repr(gateway.events))
        self.assertNotIn("local-ticket", repr(gateway.events))

    def test_gateway_relogin_rejects_bad_header_ack_and_credentials_without_issuing_ticket(self):
        cases = (
            (self.gateway_frame(ack=1), "invalid-server-acknowledgement"),
            (self.gateway_frame(marker=7), "invalid-gateway-relogin-header"),
            (self.gateway_frame(index=1), "invalid-gateway-relogin-header"),
        )
        for frame, expected in cases:
            with self.subTest(expected=expected):
                gateway = self.plan.new_connection(self.broker, "gateway")
                gateway.handle(self.gateway_frame())
                with self.assertRaises(InitializationError) as caught:
                    gateway.handle(frame)
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual(gateway._gateway_relogin_count, 0)
                self.assertEqual(gateway._next_server_index, 1)

        gateway = self.plan.new_connection(self.broker, "gateway")
        gateway.handle(self.gateway_frame())
        ticket_count = len(self.broker._tickets)
        token_count = self.token_counter[0]
        with self.assertRaises(SessionError) as caught:
            gateway.handle(self.gateway_frame(token="incorrect-gateway-credential", ack=0))
        self.assertEqual(caught.exception.code, "gateway-credential-mismatch")
        self.assertEqual(len(self.broker._tickets), ticket_count)
        self.assertEqual(self.token_counter[0], token_count)
        self.assertEqual(gateway._gateway_relogin_count, 0)

    def test_gateway_relogin_can_renew_tickets_over_a_long_lived_socket(self):
        gateway = self.plan.new_connection(self.broker, "gateway")
        gateway.responses_sent(gateway.handle(self.gateway_frame()))
        for expected in range(1, 151):
            responses = gateway.handle(self.gateway_frame(ack=expected - 1))
            gateway.responses_sent(responses)
            self.assertEqual(responses[0].server_index, expected)
        self.assertEqual(gateway._gateway_relogin_count, 150)
        self.assertEqual(gateway._next_server_index, 151)

    def test_first_ack_after_a_full_send_window_frees_space_for_its_reply(self):
        game = self.initialized_v3_game()
        game.responses_sent(game._pending_response_batch)
        game._last_ack = 0
        game._highest_server_index = 65535
        game._next_server_index = 65536
        response, = game.handle(self.heartbeat_frame(ack=65535))
        self.assertEqual(response.server_index, 1)
        self.assertEqual(game._last_ack, 65535)

    def test_heartbeat_wrap_keeps_ack_order_and_allows_new_rpc(self):
        game = self.initialized_v3_game()
        game._last_ack = game._highest_server_index = 65534
        game._next_server_index = 65535
        for ack, expected in [(65534, 65535), (65535, 1), (1, 2)]:
            batch = game.handle(self.heartbeat_frame(ack=ack))
            self.assertEqual(batch[0].server_index, expected)
            game.responses_sent(batch)
        batch = game.handle(self.skin_selection_frame(ack=2))
        self.assertEqual((batch[0].command, batch[0].index, batch[0].server_index), (14035, 1, 3))
        game.responses_sent(batch)
        with self.assertRaisesRegex(InitializationError, 'invalid-server-acknowledgement'):
            game.handle(self.heartbeat_frame(ack=65535))

    def test_sqlite_heartbeats_reuse_projection_only_for_the_same_second_and_commit(self):
        game = self.initialized_v3_game()
        runtime = SimpleNamespace(store=SimpleNamespace(commit_id='first'))
        with patch.object(game._plan, '_sqlite_runtime', runtime, create=True), patch(
                'v5_server.business.h08_canteen_business.heartbeat_snapshot', return_value=None) as snapshot:
            def heartbeat():
                game.responses_sent(game.handle(self.heartbeat_frame(ack=game._highest_server_index)))
            heartbeat()
            heartbeat()
            self.assertEqual(snapshot.call_count, 1)
            runtime.store.commit_id = 'next'
            heartbeat()
            self.now[0] += 1
            heartbeat()
            self.assertEqual(snapshot.call_count, 3)

    def test_unsolicited_batch_wraps_and_only_drained_frames_publish_the_resume_cursor(self):
        game = self.initialized_v3_game()
        # The fixture leaves the login batch pending until its write is acknowledged.
        game.responses_sent(game._pending_response_batch)
        game._last_ack = game._highest_server_index = 65534
        game._next_server_index = 65535
        state = game._plan._resume_state(game._base._broker)
        state.latest_server_index = 65534
        notification = (10051, 'p10_pb.sc_10051', {'state': 0, 'timestamp': self.now[0],
                                                    'verify_timestamp': SERVER_TIME_VERIFY_ANCHOR})
        batch = game.prepare_notifications([notification, notification])
        game.publish_notifications(batch)
        self.assertEqual([f.server_index for f in batch], [65535, 1])
        self.assertEqual(state.latest_server_index, 65534)
        game.response_sent(batch[0], batch)
        self.assertEqual(state.latest_server_index, 65535)
        game.response_sent(batch[1], batch)
        self.assertEqual(state.latest_server_index, 65536)
        self.assertEqual(game.handle(self.heartbeat_frame(ack=1))[0].server_index, 2)

    def test_rejects_bad_heartbeat_fields_markers_and_acknowledgements(self):
        game, _token = self.authenticate()
        bad = ClientFrame(10050, 0, 1, self.codec.encode("p10_pb.cs_10050", {"need_request": 1}), 8)
        with self.assertRaises(InitializationError) as caught:
            game.handle(bad)
        self.assertEqual(caught.exception.code, "invalid-server-acknowledgement")

        game, _token = self.authenticate()
        bad = self.heartbeat_frame(need_request=2)
        with self.assertRaises(InitializationError) as caught:
            game.handle(bad)
        self.assertEqual(caught.exception.code, "heartbeat-request-invalid")

        game, _token = self.authenticate()
        bad = self.heartbeat_frame(marker=6)
        with self.assertRaises(InitializationError) as caught:
            game.handle(bad)
        self.assertEqual(caught.exception.code, "invalid-postauthentication-header")

        game, _token = self.authenticate()
        self.assertEqual(game.handle(self.boundary_frame())[0].command, 10503)
        self.assertEqual(game.handle(self.heartbeat_frame(ack=9))[0].command, 10051)
        with self.assertRaises(InitializationError) as caught:
            game.handle(self.heartbeat_frame(ack=8))
        self.assertEqual(caught.exception.code, "invalid-server-acknowledgement")

    def test_gateway_game_and_initialized_state_reject_foreign_commands_safely(self):
        gateway = self.plan.new_connection(self.broker, "gateway")
        with self.assertRaises(InitializationError) as caught:
            gateway.handle(ClientFrame(23009, 0, 0, b"", 8))
        self.assertEqual(caught.exception.code, "unsupported-client-command")
        self.assertEqual(gateway.state, "failed")
        self.assertEqual(gateway.events[-1].command, 23009)
        self.assertNotIn(self.config.account, repr(gateway.events))
        self.assertNotIn("local-ticket", repr(gateway.events))

        game, _token = self.authenticate()
        game.handle(self.boundary_frame())
        with self.assertRaises(InitializationError) as caught:
            game.handle(ClientFrame(12001, 0, 0, b"", 8))
        self.assertEqual(caught.exception.code, "unsupported-client-command")

    def test_timestamp_refreshes_use_fixed_utc_plus_eight_and_dynamic_clock(self):
        game, _token = self.authenticate()
        self.now[0] = 1_800_000_360
        responses = game.handle(self.boundary_frame())
        refresh = self.codec.decode("p10_pb.sc_10503", responses[0].body)
        self.assertEqual(refresh["timestamp"], self.now[0])
        self.assertEqual(refresh["verify_timestamp"], SERVER_TIME_VERIFY_ANCHOR)
        self.assertGreater(refresh["next_refresh_time"], self.now[0])
        self.assertGreaterEqual(refresh["next_weekly_refresh_time"], refresh["next_refresh_time"])
        self.assertGreaterEqual(refresh["next_monthly_refresh_time"], refresh["next_weekly_refresh_time"])
        init = self.codec.decode("p10_pb.sc_10201", responses[-1].body)
        self.assertEqual(init["timestamp"], self.now[0])
        self.assertEqual(init["verify_timestamp"], SERVER_TIME_VERIFY_ANCHOR)
        self.assertLessEqual(init["monday_0oclock_timestamp"], self.now[0])

    def test_client_time_anchor_preserves_utc_plus_eight_date_while_server_timestamp_moves(self):
        instants = (
            int(datetime(2026, 10, 16, 23, 59, 50, tzinfo=timezone.utc).timestamp()),
            int(datetime(2026, 10, 17, 0, 0, 10, tzinfo=timezone.utc).timestamp()),
        )
        client_dates = []
        observed_timestamps = []
        utc_plus_eight = timezone(timedelta(hours=8))

        for instant in instants:
            self.now[0] = instant
            self.plan = self.make_plan(clock=lambda: self.now[0])
            game, _token = self.authenticate()
            frames = game.handle(self.boundary_frame())
            refresh = self.codec.decode("p10_pb.sc_10503", frames[0].body)
            initialize = self.codec.decode("p10_pb.sc_10201", frames[-1].body)
            for message in (refresh, initialize):
                self.assertEqual(message["timestamp"], instant)
                self.assertEqual(message["verify_timestamp"], SERVER_TIME_VERIFY_ANCHOR)
                consumed = message["timestamp"] - (message["verify_timestamp"] - 345600)
                client_dates.append(datetime.fromtimestamp(consumed, timezone.utc).date())
                observed_timestamps.append(message["timestamp"])
            self.assertEqual(datetime.fromtimestamp(instant, timezone.utc).astimezone(utc_plus_eight).date(),
                             datetime.fromtimestamp(instant + 28800, timezone.utc).date())

        self.assertEqual(client_dates, [datetime(2026, 10, 17).date()] * 4)
        self.assertEqual(observed_timestamps, [instants[0], instants[0], instants[1], instants[1]])


if __name__ == "__main__":
    unittest.main()
