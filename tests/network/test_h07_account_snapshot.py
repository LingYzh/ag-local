from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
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
)
from v5_server.business.h07_account_snapshot import (
    CURRENT_BUNDLE_SHA256,
    CURRENT_TUPLE,
    MAX_ARTIFACT_BYTES,
    MAX_SERVER_INDEX,
    ORIGIN,
    PLAN_ID,
    InitializationError,
    OwnAccountPlan,
)
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
SESSION_SHA256 = "e" * 64
CAPTURE_SHA256 = "a" * 64
SNAPSHOT_SHA256 = "b" * 64
REGISTER_TIMESTAMP = 1_699_000_000
UID_SIGN = "0123456789abcdef" * 2


def _json_bytes(value) -> bytes:
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _minimum_message(codec: Codec, name: str, depth: int = 0) -> dict:
    if depth > 32:
        raise AssertionError("test schema message unexpectedly recurses")
    result = {}
    for field in codec.messages[name]:
        if field.label != "required":
            continue
        if field.ref is not None:
            result[field.name] = _minimum_message(codec, field.ref, depth + 1)
        elif field.type == "string":
            result[field.name] = ""
        elif field.type == "bytes":
            result[field.name] = b""
        elif field.type == "bool":
            result[field.name] = False
        elif field.type in {"float", "double"}:
            result[field.name] = 0.0
        else:
            result[field.name] = 0
    return result


def _record(codec: Codec, command: int, values: dict | None = None) -> dict:
    message = "p%d_pb.sc_%d" % (command // 1000, command)
    actual = _minimum_message(codec, message)
    if values is not None:
        actual.update(copy.deepcopy(values))
    return {"command": command, "message": message, "values": actual}


def _hero(codec: Codec, hero_id: int, skins: list[int], *, using_skin: int = 0,
          equip_id: int | None = None, servant_uid: int | None = None) -> dict:
    row = _minimum_message(codec, "p14_pb.hero_net_rec")
    base = row["hero_base_info"]
    base["id"] = hero_id
    base["using_skin"] = using_skin
    base["battle_using_skin"] = using_skin
    if servant_uid is not None:
        base["weapon"]["servant_uid"] = servant_uid
    row["unlock"] = 1
    row["unlocked_skin"] = [{"skin_id": skin_id, "time": 0} for skin_id in skins]
    if equip_id is not None:
        row["equip"] = [{"pos": 1, "equip_id": equip_id}]
    return row


def _artifacts(codec: Codec):
    hero_rows = [
        _hero(codec, 1084, [1084, 1085], equip_id=9001, servant_uid=7001),
        _hero(codec, 2000, [2000, 2001], using_skin=2001),
        _hero(codec, 3000, [3000]),
    ]
    profile = _minimum_message(codec, "p32_pb.sc_32009")
    profile["heroes"] = [1084, 2000]
    profile["poster_girl"] = 1084
    profile["poster_background_id"] = 6000
    values = {
        10503: _minimum_message(codec, "p10_pb.sc_10503"),
        23009: _minimum_message(codec, "p23_pb.sc_23009"),
        12009: _minimum_message(codec, "p12_pb.sc_12009"),
        14009: _minimum_message(codec, "p14_pb.sc_14009"),
        13009: _minimum_message(codec, "p13_pb.sc_13009"),
        15009: _minimum_message(codec, "p15_pb.sc_15009"),
        17009: _minimum_message(codec, "p17_pb.sc_17009"),
        32009: profile,
        46011: _minimum_message(codec, "p46_pb.sc_46011"),
        59001: _minimum_message(codec, "p59_pb.sc_59001"),
        11013: _minimum_message(codec, "p11_pb.sc_11013"),
        11015: _minimum_message(codec, "p11_pb.sc_11015"),
        34023: _minimum_message(codec, "p34_pb.sc_34023"),
        12029: {"id": 4},
        10201: _minimum_message(codec, "p10_pb.sc_10201"),
    }
    values[23009]["hero_num"] = 3
    values[15009]["last_fatigue_recover_time"] = 123
    values[14009]["hero_info_list"] = hero_rows
    archive = _minimum_message(codec, "p14_pb.archive")
    archive["archive_id"] = 880001
    archive["exp"] = 10
    archive["text_list"] = [1]
    values[14009]["archives"] = [archive]
    values[13009]["equip_list"] = [{"equip_id": 9001, "prefab_id": 77, "hero_id": 1084}]
    values[46011]["servant_list"] = [
        {"uid": 7001, "id": 4001, "stage": 1, "is_locked": 0}
    ]
    order = [10503, 23009, 12009, 14009, 13009, 15009, 17009, 32009,
             46011, 59001, 11013, 11015, 34023, 12029, 10201]
    records = [_record(codec, command, values[command]) for command in order]
    content = {
        "format_version": 5,
        "tuple": dict(CURRENT_TUPLE),
        "bundle_sha256": CURRENT_BUNDLE_SHA256,
        "clock": {"timezone_offset_minutes": 480, "daily_refresh_hour": 5},
        "starter": {"hero_id": 1084, "skin_id": 1084, "scene_id": 6000},
        "allowed_hero_skins": {
            "1084": [1084, 1085], "2000": [2000, 2001], "3000": [3000]
        },
        "allowed_scenes": [6000, 6100],
        "allowed_bgm": [4, 7],
        "source_capture_sha256": CAPTURE_SHA256,
    }
    seed = {
        "format_version": 5,
        "tuple": dict(CURRENT_TUPLE),
        "origin": ORIGIN,
        "session_config_sha256": SESSION_SHA256,
        "capture_sha256": CAPTURE_SHA256,
        "snapshot_sha256": SNAPSHOT_SHA256,
        "records": records,
    }
    items = [
        {
            "command": record["command"],
            "message": record["message"],
            "provider": "clock" if record["command"] in (10503, 10201) else "snapshot",
        }
        for record in records
    ]
    plan = {
        "format_version": 5,
        "tuple": dict(CURRENT_TUPLE),
        "plan_id": PLAN_ID,
        "trigger": {"phase": "initialization", "command": 10200,
                    "message": "p10_pb.cs_10200"},
        "items": items,
    }
    return content, seed, plan


class _ArchiveValidationSettingsStore:
    def __init__(self, state: dict):
        self.state = copy.deepcopy(state)
        self.snapshot_calls = 0

    def snapshot(self) -> dict:
        self.snapshot_calls += 1
        return copy.deepcopy(self.state)

    def close(self) -> None:
        return None


class H07OwnAccountSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema_raw = SCHEMA_PATH.read_bytes()
        if hashlib.sha256(cls.schema_raw).hexdigest() != SCHEMA_SHA256:
            raise RuntimeError("current H06 schema hash changed")
        cls.codec = Codec(cls.schema_raw, SCHEMA_SHA256)

    def setUp(self):
        self.now = [1_800_000_000]
        self.content, self.seed, self.plan_value = _artifacts(self.codec)
        self.plan = self.make_plan()

    def make_plan(self, *, content=None, seed=None, plan=None, content_raw=None,
                  seed_raw=None, plan_raw=None, session_hash=SESSION_SHA256, clock=None):
        return OwnAccountPlan(
            schema_raw=self.schema_raw,
            content_raw=_json_bytes(self.content if content is None else content)
            if content_raw is None else content_raw,
            seed_raw=_json_bytes(self.seed if seed is None else seed)
            if seed_raw is None else seed_raw,
            plan_raw=_json_bytes(self.plan_value if plan is None else plan)
            if plan_raw is None else plan_raw,
            session_config_sha256=session_hash,
            clock=(lambda: self.now[0]) if clock is None else clock,
        )

    def test_format_five_artifacts_bind_capture_session_and_plan_order(self):
        self.assertEqual(self.plan._content["format_version"], 5)
        self.assertEqual(self.plan._seed["format_version"], 5)
        self.assertEqual(self.plan._plan["plan_id"], PLAN_ID)
        self.assertEqual(len(self.plan._items), len(self.seed["records"]))
        self.assertEqual(self.plan._items[0], (10503, "clock", "p10_pb.sc_10503"))
        self.assertEqual(self.plan._items[-1], (10201, "clock", "p10_pb.sc_10201"))
        self.assertEqual(self.plan._seed["capture_sha256"], self.content["source_capture_sha256"])

    def test_rejects_wrong_capture_session_origin_and_hashes(self):
        seed = copy.deepcopy(self.seed)
        seed["capture_sha256"] = "c" * 64
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-capture-binding-invalid")

        seed = copy.deepcopy(self.seed)
        seed["session_config_sha256"] = "d" * 64
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-session-binding-invalid")

        seed = copy.deepcopy(self.seed)
        seed["origin"] = "official-account-token"
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-origin-invalid")

        seed = copy.deepcopy(self.seed)
        seed["snapshot_sha256"] = "not-a-hash"
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-source-hash-invalid")

    def test_rejects_recursive_credentials_duplicate_keys_nonfinite_and_bool_integer(self):
        seed = copy.deepcopy(self.seed)
        seed["records"][1]["values"]["password"] = "synthetic"
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-credential-field-forbidden")

        content_raw = _json_bytes(self.content).replace(
            b'"format_version":5', b'"format_version":5,"format_version":5', 1
        )
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content_raw=content_raw)
        self.assertEqual(caught.exception.code, "own-account-content-json-invalid")

        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content_raw=b'{"format_version":1e999}')
        self.assertEqual(caught.exception.code, "own-account-content-json-invalid")

        content = copy.deepcopy(self.content)
        content["format_version"] = True
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content=content)
        self.assertEqual(caught.exception.code, "own-account-content-format-invalid")

        content = copy.deepcopy(self.content)
        content["clock"]["timezone_offset_minutes"] = True
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content=content)
        self.assertEqual(caught.exception.code, "own-account-content-clock-invalid")

    def test_rejects_bad_namespace_forbidden_commands_and_mismatched_plan_items(self):
        seed = copy.deepcopy(self.seed)
        seed["records"][1]["message"] = "p22_pb.sc_23009"
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-record-namespace-invalid")

        seed = copy.deepcopy(self.seed)
        seed["records"][1] = {"command": 10042, "message": "p10_pb.sc_10042", "values": {}}
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-record-invalid")

        plan = copy.deepcopy(self.plan_value)
        plan["items"][1]["provider"] = "clock"
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(plan=plan)
        self.assertEqual(caught.exception.code, "own-account-plan-item-invalid")

        plan = copy.deepcopy(self.plan_value)
        plan["items"].reverse()
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(plan=plan)
        self.assertEqual(caught.exception.code, "own-account-plan-item-invalid")

    def test_rejects_duplicate_and_unclosed_hero_equipment_servant_references(self):
        seed = copy.deepcopy(self.seed)
        heroes = seed["records"][3]["values"]["hero_info_list"]
        heroes.append(copy.deepcopy(heroes[0]))
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-heroes-invalid")

        seed = copy.deepcopy(self.seed)
        seed["records"][4]["values"]["equip_list"].append(
            copy.deepcopy(seed["records"][4]["values"]["equip_list"][0])
        )
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-equipment-invalid")

        seed = copy.deepcopy(self.seed)
        seed["records"][3]["values"]["hero_info_list"][0]["equip"][0]["equip_id"] = 9999
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-equipment-reference-invalid")

        seed = copy.deepcopy(self.seed)
        seed["records"][3]["values"]["hero_info_list"][0]["hero_base_info"]["weapon"]["servant_uid"] = 9999
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-servant-reference-invalid")

    def test_rejects_missing_owned_skins_and_starter_poster_mismatch(self):
        content = copy.deepcopy(self.content)
        content["allowed_hero_skins"]["2000"] = [2000]
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content=content)
        self.assertEqual(caught.exception.code, "own-account-content-hero-skins-incomplete")

        content = copy.deepcopy(self.content)
        content["starter"]["skin_id"] = 1085
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content=content)
        self.assertEqual(caught.exception.code, "own-account-content-starter-poster-mismatch")

        content = copy.deepcopy(self.content)
        content["allowed_scenes"] = [6100]
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content=content)
        self.assertEqual(caught.exception.code, "own-account-content-starter-scene-invalid")

        content = copy.deepcopy(self.content)
        content["allowed_bgm"] = [7]
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content=content)
        self.assertEqual(caught.exception.code, "own-account-content-bgm-default-missing")

    def test_profile_hero_display_is_a_unique_owned_subset(self):
        self.assertEqual(self.plan._seed["records"][7]["values"]["heroes"], [1084, 2000])
        seed = copy.deepcopy(self.seed)
        seed["records"][7]["values"]["heroes"] = [1084, 1084]
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-poster-hero-invalid")

    def test_favorites_reject_foreign_or_duplicate_owned_roles(self):
        for favorites in ([9999], [1084, 1084]):
            with self.subTest(favorites=favorites):
                seed = copy.deepcopy(self.seed)
                next(r["values"] for r in seed["records"] if r["command"] == 14009)["favorites"] = favorites
                with self.assertRaises(InitializationError) as caught:
                    self.make_plan(seed=seed)
                self.assertEqual(caught.exception.code, "own-account-favorites-invalid")

    def test_existing_favorites_and_local_overrides_restore_without_changing_seed(self):
        seed = copy.deepcopy(self.seed)
        next(r["values"] for r in seed["records"] if r["command"] == 14009)["favorites"] = [1084]
        before_seed = copy.deepcopy(seed)
        with tempfile.TemporaryDirectory() as directory:
            plan = self.make_plan(seed=seed)
            config = _json_bytes({"format_version": 1,
                "path": str(Path(directory).resolve() / "settings.json"),
                "binding": plan._settings_binding})
            plan.configure_settings(config)
            try:
                plan._save_setting("favorite", 2000, True)
                plan._save_setting("favorite", 1084, False)
                values = {item[0]: v for item, v in zip(plan._items, plan._provider_values(self.now[0]), strict=True)}
                self.assertEqual(values[14009]["favorites"], [2000])
                self.assertEqual(plan._seed, before_seed)
            finally:
                plan.close()
            restarted = self.make_plan(seed=seed)
            try:
                restarted.configure_settings(config)
                values = {item[0]: v for item, v in zip(restarted._items, restarted._provider_values(self.now[0]), strict=True)}
                self.assertEqual(values[14009]["favorites"], [2000])
                self.assertEqual(restarted._seed, before_seed)
            finally:
                restarted.close()

    def test_omitted_empty_repeated_fields_are_accepted(self):
        seed = copy.deepcopy(self.seed)
        # Protobuf omits empty repeated fields. These are legal on owned heroes
        # with no extra skins/equipment and on accounts without servants.
        del seed["records"][3]["values"]["hero_info_list"][2]["unlocked_skin"]
        seed["records"][3]["values"]["hero_info_list"][2]["equip"] = []
        del seed["records"][3]["values"]["hero_info_list"][2]["equip"]
        del seed["records"][3]["values"]["hero_info_list"][0]["equip"]
        seed["records"][4]["values"].pop("equip_list")
        del seed["records"][3]["values"]["hero_info_list"][0]["hero_base_info"]["weapon"]["servant_uid"]
        seed["records"][8]["values"].pop("servant_list")

        plan = self.make_plan(seed=seed)
        self.assertEqual(plan._content["allowed_hero_skins"]["3000"], [3000])
        self.assertEqual(plan._seed["records"][4]["values"].get("equip_list"), None)

        seed = copy.deepcopy(self.seed)
        seed["records"][7]["values"]["heroes"] = [9999]
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(seed=seed)
        self.assertEqual(caught.exception.code, "own-account-seed-poster-hero-invalid")

    def test_artifact_limit_is_four_mebibytes(self):
        with self.assertRaises(InitializationError) as caught:
            self.make_plan(content_raw=b" " * (MAX_ARTIFACT_BYTES + 1))
        self.assertEqual(caught.exception.code, "own-account-content-bytes-invalid")

    def _broker(self):
        config = SessionConfig(
            account="synthetic-local-account",
            gateway_password="synthetic-local-gateway-secret",
            channel_id=17,
            app_id="synthetic-local-app",
            platform_type=4,
            server_id=9,
            game_ip="127.0.0.1",
            game_port=18105,
            user_id=(1 << 63) + 17,
            register_timestamp=REGISTER_TIMESTAMP,
            uid_sign=UID_SIGN,
        )
        return config, SessionBroker(
            self.codec, config, clock=lambda: self.now[0], token_factory=lambda: "synthetic-ticket"
        )

    def _authenticated_game(self):
        config, broker = self._broker()
        gateway = self.plan.new_connection(broker, "gateway")
        gateway_values = {
            "channel_id": config.channel_id,
            "account": config.account,
            "timestamp": self.now[0],
            "token": config.gateway_password,
            "app_id": config.app_id,
            "platform_type": config.platform_type,
        }
        ticket_response = gateway.handle(ClientFrame(
            10038, 0, 0, self.codec.encode("p10_pb.cs_10038", gateway_values), 8
        ))[0]
        token = self.codec.decode("p10_pb.sc_10039", ticket_response.body)["gstoken"]
        game = self.plan.new_connection(broker, "game")
        auth_values = {
            "channel_id": config.channel_id,
            "server_id": config.server_id,
            "account": config.account,
            "user_id": config.user_id,
            "timestamp": self.now[0],
            "gstoken": token,
            "type": 0,
            "platform_type": config.platform_type,
            "client_vs": "307",
            "resource_vs": "321",
        }
        game.handle(ClientFrame(
            10042, 0, 0, self.codec.encode("p10_pb.cs_10042", auth_values), 8
        ))
        return game

    def _v2_settings_config(self, path: Path) -> bytes:
        return _json_bytes({
            "format_version": 2,
            "path": str(path.resolve()),
            "binding": self.plan._settings_binding,
            "archive_text_policy": {
                "format_version": 1,
                "capture_sha256": "f" * 64,
                "decoded_sha256": "c" * 64,
                "seed_sha256": self.plan._settings_binding["seed_sha256"],
                "archives": {"880001": [2]},
            },
        })

    def _configure_archive_validation_fixture(self, archives, reads, *, baseline=None):
        self.plan.close()
        own = next(row["values"] for row in self.seed["records"] if row["command"] == 14009)
        template = copy.deepcopy(own["archives"][0])
        own["archives"] = []
        for archive in archives:
            row = copy.deepcopy(template)
            row.update(copy.deepcopy(archive))
            own["archives"].append(row)
        self.plan = self.make_plan()
        self.plan._settings_store = _ArchiveValidationSettingsStore({
            "archive_text_reads": copy.deepcopy(reads),
        })
        if baseline is None:
            baseline = {
                row["archive_id"]: set(row.get("text_list", []))
                for row in archives if row.get("text_list")
            }
        self.plan._baseline_archive_texts = {
            archive_id: set(slots) for archive_id, slots in baseline.items()
        }

    def test_clock_records_are_dynamic_but_business_snapshot_is_immutable(self):
        game = self._authenticated_game()
        self.now[0] = 1_800_000_360
        frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.assertEqual([frame.command for frame in frames],
                         [item[0] for item in self.plan._items])
        by_command = {
            item.command: self.codec.decode(message, item.body)
            for item, (_command, _provider, message) in zip(frames, self.plan._items, strict=True)
        }
        self.assertEqual(by_command[10503]["timestamp"], self.now[0])
        self.assertEqual(by_command[10503]["verify_timestamp"], SERVER_TIME_VERIFY_ANCHOR)
        self.assertEqual(by_command[10201]["timestamp"], self.now[0])
        self.assertEqual(by_command[10201]["verify_timestamp"], SERVER_TIME_VERIFY_ANCHOR)
        self.assertEqual(by_command[15009]["last_fatigue_recover_time"], 123)

        provider_values = self.plan._provider_values(self.now[0])
        saved_heroes = copy.deepcopy(self.plan._seed["records"][3]["values"]["hero_info_list"])
        provider_values[3]["hero_info_list"][0]["hero_base_info"]["id"] = 1
        self.assertEqual(self.plan._seed["records"][3]["values"]["hero_info_list"], saved_heroes)

    def test_non_1084_owned_skin_sync_and_allowed_home_selections(self):
        game = self._authenticated_game()
        frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        ack = len(frames)
        skin_body = self.codec.encode("p14_pb.cs_14034", {"hero_id": 2000, "skin_id": 2001})
        skin_reply = game.handle(ClientFrame(14034, 1, ack, skin_body, 8))[0]
        self.assertEqual((skin_reply.command, skin_reply.index, skin_reply.server_index), (14035, 1, ack + 1))

        scene_body = self.codec.encode("p32_pb.cs_32108", {"poster_background_id": 6100})
        scene_reply = game.handle(ClientFrame(32108, 2, ack + 1, scene_body, 8))[0]
        bgm_body = self.codec.encode("p12_pb.cs_12026", {"id": 7})
        bgm_reply = game.handle(ClientFrame(12026, 3, ack + 2, bgm_body, 8))[0]
        self.assertEqual((scene_reply.command, scene_reply.server_index), (32109, ack + 2))
        self.assertEqual((bgm_reply.command, bgm_reply.server_index), (12027, ack + 3))

        poster_body = self.codec.encode(
            "p32_pb.cs_32132", {"background_id": 6100, "hero_id": 2001}
        )
        self.assertEqual(game.handle(ClientFrame(32132, 0, ack + 3, poster_body, 8)), ())

    def test_settings_survive_new_login_and_new_plan_with_linked_battle_skin(self):
        with tempfile.TemporaryDirectory() as directory:
            config = _json_bytes({"format_version": 1, "path": str(Path(directory).resolve() / "settings.json"),
                                  "binding": self.plan._settings_binding})
            seed_before = copy.deepcopy(self.plan._seed)
            self.plan.configure_settings(config)
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            game.handle(ClientFrame(14034, 1, ack, self.codec.encode(
                "p14_pb.cs_14034", {"hero_id": 2000, "skin_id": 2000}), 8))
            game.handle(ClientFrame(32108, 2, ack + 1, self.codec.encode(
                "p32_pb.cs_32108", {"poster_background_id": 6100}), 8))
            game.handle(ClientFrame(12026, 3, ack + 2, self.codec.encode(
                "p12_pb.cs_12026", {"id": 7}), 8))
            for restarted in (False, True):
                if restarted:
                    self.plan.close()
                    self.plan = self.make_plan()
                    self.addCleanup(self.plan.close)
                    self.plan.configure_settings(config)
                frames = self._authenticated_game().handle(ClientFrame(10200, 0, 0, b"", 8))
                values = {f.command: self.codec.decode("p%d_pb.sc_%d" % (f.command // 1000, f.command), f.body) for f in frames}
                hero = next(h["hero_base_info"] for h in values[14009]["hero_info_list"] if h["hero_base_info"]["id"] == 2000)
                original = next(h["hero_base_info"] for r in seed_before["records"] if r["command"] == 14009 for h in r["values"]["hero_info_list"] if h["hero_base_info"]["id"] == 2000)
                self.assertEqual(hero["using_skin"], 2000)
                self.assertEqual(hero["battle_using_skin"], 2000)
                self.assertNotEqual(hero["battle_using_skin"], original["battle_using_skin"])
                self.assertEqual(values[32009]["poster_background_id"], 6100)
                self.assertEqual(values[12029]["id"], 7)
                self.assertEqual(self.plan._seed, seed_before)
            self.plan.close()

    def test_settings_save_failure_does_not_send_success_or_advance_sequence(self):
        from v5_server.business.h07_settings_store import SettingsStoreError
        with tempfile.TemporaryDirectory() as directory:
            self.plan.configure_settings(_json_bytes({"format_version": 1,
                "path": str(Path(directory).resolve() / "settings.json"), "binding": self.plan._settings_binding}))
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            before = self.plan._settings_store.snapshot()
            with patch.object(self.plan._settings_store, "commit_scene", side_effect=SettingsStoreError("settings-test-failure")):
                with self.assertRaises(InitializationError):
                    game.handle(ClientFrame(32108, 1, ack, self.codec.encode(
                        "p32_pb.cs_32108", {"poster_background_id": 6100}), 8))
            self.assertEqual(game.state, "failed")
            self.assertEqual(game._next_server_index, ack + 1)
            self.assertEqual(game._last_request_index, 0)
            self.assertEqual(self.plan._settings_store.snapshot(), before)
            self.plan.close()

    def test_four_postinit_rpcs_persist_only_their_owned_settings_and_keep_sequence(self):
        with tempfile.TemporaryDirectory() as directory:
            config = self._v2_settings_config(Path(directory) / "settings.json")
            seed_before = copy.deepcopy(self.plan._seed)
            self.plan.configure_settings(config)
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            init_frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
            ack = len(init_frames)
            requests = [
                (14102, "p14_pb.cs_14102", {"archive_id": 880001, "text_list": [2]}, 14103),
                (32044, "p32_pb.cs_32044", {"role_id": 2000}, 32045),
                (14046, "p14_pb.cs_14046", {"hero_id": 2000, "skin_id": 2000}, 14047),
                (32016, "p32_pb.cs_32016", {"poster_girl": 2000}, 32017),
            ]
            responses = []
            for index, (command, message, values, response_command) in enumerate(requests, 1):
                response = game.handle(ClientFrame(
                    command, index, ack,
                    self.codec.encode(message, values), 8,
                ))[0]
                self.assertEqual((response.command, response.index, response.server_index),
                                 (response_command, index, ack + 1))
                self.assertEqual(self.codec.decode(
                    "p%d_pb.sc_%d" % (response_command // 1000, response_command), response.body
                ), {"result": 0})
                ack += 1
                responses.append(response)
            heartbeat = game.handle(ClientFrame(
                10050, 0, ack, self.codec.encode("p10_pb.cs_10050", {"need_request": 1}), 8
            ))[0]
            self.assertEqual((heartbeat.command, heartbeat.index, heartbeat.server_index),
                             (10051, 0, ack + 1))
            self.assertEqual(self.codec.decode("p10_pb.sc_10051", heartbeat.body)["state"], 0)
            self.assertEqual([event.code for event in game.events[-5:]], [
                "archive_texts_read", "owned_voice_check_acknowledged",
                "owned_battle_skin_selected", "owned_poster_selected", "heartbeat_replied",
            ])

            state = self.plan._settings_store.snapshot()
            self.assertEqual(state["battle_skins"], {"2000": 2000})
            self.assertEqual(state["skins"], {})
            self.assertEqual(state["poster"], 2000)
            self.assertEqual(state["archive_text_reads"], {"880001": [2]})
            values = self.plan._provider_values(self.now[0])
            by_command = {item[0]: value for item, value in zip(self.plan._items, values, strict=True)}
            hero = next(row["hero_base_info"] for row in by_command[14009]["hero_info_list"]
                        if row["hero_base_info"]["id"] == 2000)
            self.assertEqual(hero["using_skin"], 2001)
            self.assertEqual(hero["battle_using_skin"], 2000)
            archive = by_command[14009]["archives"][0]
            self.assertEqual(archive["text_list"], [1, 2])
            self.assertEqual(archive["exp"], 10)
            self.assertEqual(archive.get("gift_list", []), [])
            self.assertEqual(by_command[32009]["poster_girl"], 2000)
            self.assertEqual(self.plan._seed, seed_before)
            self.plan.close()

            self.plan = self.make_plan()
            self.plan.configure_settings(config)
            self.addCleanup(self.plan.close)
            restarted_values = self._authenticated_game().handle(ClientFrame(10200, 0, 0, b"", 8))
            restarted = {
                item.command: self.codec.decode("p%d_pb.sc_%d" % (item.command // 1000, item.command), item.body)
                for item in restarted_values
            }
            restarted_hero = next(
                row["hero_base_info"] for row in restarted[14009]["hero_info_list"]
                if row["hero_base_info"]["id"] == 2000
            )
            self.assertEqual((restarted_hero["using_skin"], restarted_hero["battle_using_skin"]),
                             (2001, 2000))
            self.assertEqual(restarted[32009]["poster_girl"], 2000)
            self.assertEqual(restarted[14009]["archives"][0]["text_list"], [1, 2])
            self.plan.close()

    def test_archive_read_repeat_with_new_rpc_index_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            self.plan.configure_settings(self._v2_settings_config(Path(directory) / "settings.json"))
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            body = self.codec.encode("p14_pb.cs_14102", {"archive_id": 880001, "text_list": [2]})
            for index in (1, 2):
                reply = game.handle(ClientFrame(14102, index, ack, body, 8))[0]
                self.assertEqual((reply.command, reply.index, reply.server_index), (14103, index, ack + 1))
                ack += 1
            self.assertEqual(self.plan._settings_store.snapshot()["archive_text_reads"], {"880001": [2]})
            self.plan.close()

    def test_14102_shared_archive_form_read_uses_current_favor_and_survives_reopen(self):
        self.plan.close()
        own_values = next(row["values"] for row in self.seed["records"] if row["command"] == 14009)
        alternate = own_values["hero_info_list"][2]
        alternate["hero_base_info"]["id"] = 1211
        alternate["unlock"] = 1
        alternate["unlocked_skin"] = [{"skin_id": 1211, "time": 0}]
        own_values["archives"] = [dict(own_values["archives"][0], archive_id=1011,
                                       exp=599, text_list=[])]
        self.content["allowed_hero_skins"].pop("3000")
        self.content["allowed_hero_skins"]["1211"] = [1211]
        self.plan = self.make_plan()

        with tempfile.TemporaryDirectory() as directory:
            config = _json_bytes({"format_version": 1,
                                  "path": str(Path(directory) / "settings.json"),
                                  "binding": self.plan._settings_binding})
            self.plan.configure_settings(config)
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            init_frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
            ack = len(init_frames)
            request = self.codec.encode("p14_pb.cs_14102", {
                "archive_id": 1011, "text_list": [3],
            })

            for index in (1, 2):
                reply = game.handle(ClientFrame(14102, index, ack, request, 8))[0]
                self.assertEqual((reply.command, reply.index, reply.server_index),
                                 (14103, index, ack + 1))
                self.assertEqual(self.codec.decode("p14_pb.sc_14103", reply.body), {"result": 0})
                ack = reply.server_index

            saved = self.plan._settings_store.snapshot()
            self.assertEqual(saved["archive_text_reads"], {"1011": [3]})
            self.assertEqual(saved["revision"], 1)

            self.plan.close()
            self.plan = self.make_plan()
            self.plan.configure_settings(config)
            reopened = self._authenticated_game().handle(ClientFrame(10200, 0, 0, b"", 8))
            own_frame = next(frame for frame in reopened if frame.command == 14009)
            projected = self.codec.decode("p14_pb.sc_14009", own_frame.body)
            self.assertEqual(projected["archives"][0]["text_list"], [3])

            with self.assertRaises(InitializationError):
                self._authenticated_game().handle(ClientFrame(
                    14102, 1, len(reopened), self.codec.encode("p14_pb.cs_14102", {
                        "archive_id": 1011, "text_list": [4],
                    }), 8,
                ))
            self.assertEqual(self.plan._settings_store.snapshot(), saved)
            self.plan.close()

    def test_current_multi_hero_archive_reads_persist_without_capture_allowlist(self):
        self.plan.close()
        own_values = next(row["values"] for row in self.seed["records"] if row["command"] == 14009)
        second = own_values["hero_info_list"][1]
        second["hero_base_info"].update(id=1076, using_skin=0, battle_using_skin=0)
        second["unlocked_skin"] = [{"skin_id": 1076, "time": 0}]
        self.content["allowed_hero_skins"].pop("2000")
        self.content["allowed_hero_skins"]["1076"] = [1076]
        next(row["values"] for row in self.seed["records"] if row["command"] == 32009)["heroes"] = [1084, 1076]
        template = own_values["archives"][0]
        own_values["archives"] = [dict(template, archive_id=1084, exp=300, text_list=[]),
                                  dict(template, archive_id=1076, exp=0, text_list=[])]
        self.plan = self.make_plan()
        with tempfile.TemporaryDirectory() as directory:
            config = _json_bytes({"format_version": 1, "path": str(Path(directory) / "settings.json"),
                                  "binding": self.plan._settings_binding})
            self.plan.configure_settings(config)
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            for index, (archive_id, slots) in enumerate([(1084, [2, 3]), (1076, [1]), (1084, [2, 3])], 1):
                frame = game.handle(ClientFrame(14102, index, ack, self.codec.encode(
                    "p14_pb.cs_14102", {"archive_id": archive_id, "text_list": slots}), 8))[0]
                self.assertEqual(frame.command, 14103)
                self.assertEqual(self.codec.decode("p14_pb.sc_14103", frame.body), {"result": 0})
                ack = frame.server_index
            saved = self.plan._settings_store.snapshot()
            self.assertEqual(saved["archive_text_reads"], {"1084": [2, 3], "1076": [1]})
            self.assertEqual(saved["revision"], 2)
            self.plan.close()
            self.plan = self.make_plan()
            self.plan.configure_settings(config)
            self.assertEqual(self.plan._settings_store.snapshot(), saved)
            game = self._authenticated_game()
            initialized = game.handle(ClientFrame(10200, 0, 0, b"", 8))
            hero_frame = next(frame for frame in initialized if frame.command == 14009)
            archives = self.codec.decode("p14_pb.sc_14009", hero_frame.body)["archives"]
            self.assertEqual({row["archive_id"]: row["text_list"] for row in archives},
                             {1084: [2, 3], 1076: [1]})
            with self.assertRaises(InitializationError):
                game.handle(ClientFrame(14102, 1, initialized[-1].server_index, self.codec.encode(
                    "p14_pb.cs_14102", {"archive_id": 1076, "text_list": [2]}), 8))
            self.assertEqual(self.plan._settings_store.snapshot(), saved)
            self.plan.close()

    def test_persisted_archive_text_reads_batch_projection_matches_single_archive_resolution(self):
        from v5_server.business.h07_archive_texts import MINIMUM_EXP

        archive_rows = [
            {"archive_id": 880001, "exp": 0, "text_list": [1]},
            {"archive_id": 880002, "exp": 0, "text_list": []},
            {"archive_id": 880003, "exp": 0, "text_list": []},
            {"archive_id": 880004, "exp": 0, "text_list": []},
            {"archive_id": 880005, "exp": 0, "text_list": []},
        ]
        projected_own = {"archives": [
            {"archive_id": 880001, "exp": MINIMUM_EXP[1] - 1, "text_list": [1]},
            {"archive_id": 880002, "exp": MINIMUM_EXP[1], "text_list": []},
            {"archive_id": 880003, "exp": MINIMUM_EXP[2] - 1, "text_list": []},
            {"archive_id": 880004, "exp": MINIMUM_EXP[2], "text_list": []},
            {"archive_id": 880005, "exp": MINIMUM_EXP[3], "text_list": []},
        ]}
        reads = {
            "880001": [1],
            "880002": [2],
            "880003": [2],
            "880004": [3],
            "880005": [4],
            "990001": [5],
        }
        self._configure_archive_validation_fixture(
            archive_rows, reads, baseline={880001: {1}, 990001: {5}},
        )
        plan = self.plan
        plan._role_transactions_enabled = True
        store = plan._settings_store
        source_before = copy.deepcopy(plan._seed)
        reads_before = copy.deepcopy(store.state)
        projected_before = copy.deepcopy(projected_own)

        with patch.object(plan, "_daily_sign_snapshot", return_value=(0, [], {}, {})) as daily_snapshot:
            with patch.object(plan, "_role_projection", return_value=(
                    projected_own, {}, {}, [])) as projection:
                # The unchanged single-archive API is the oracle for the old per-key behavior.
                old_archives = {
                    int(key): plan._effective_archive(int(key), store.state)
                    for key in reads
                }
                self.assertEqual(
                    {archive_id: archive["exp"] for archive_id, archive in old_archives.items()
                     if archive is not None},
                    {
                        880001: MINIMUM_EXP[1] - 1,
                        880002: MINIMUM_EXP[1],
                        880003: MINIMUM_EXP[2] - 1,
                        880004: MINIMUM_EXP[2],
                        880005: MINIMUM_EXP[3],
                    },
                )
                self.assertIsNone(old_archives[990001])
                for key, slots in reads.items():
                    archive_id = int(key)
                    archive = old_archives[archive_id]
                    readable = set(plan._baseline_archive_texts.get(archive_id, set()))
                    if archive is not None:
                        readable.update(
                            slot for slot, minimum in enumerate(MINIMUM_EXP, 1)
                            if archive["exp"] >= minimum
                        )
                    self.assertTrue(set(slots).issubset(readable))

                projection.reset_mock()
                daily_snapshot.reset_mock()
                store.snapshot_calls = 0
                plan._validate_persisted_archive_text_reads()

                self.assertEqual(projection.call_count, 1)
                self.assertEqual(daily_snapshot.call_count, 1)
                self.assertEqual(store.snapshot_calls, 1)
                self.assertEqual(plan._seed, source_before)
                self.assertEqual(store.state, reads_before)
                self.assertEqual(projected_own, projected_before)

    def test_empty_persisted_archive_reads_do_not_build_effective_projection(self):
        class CountingProgressionCatalog:
            def __init__(self):
                self.calls = 0

            def apply_overlays(self, _values, _settings):
                self.calls += 1

        self._configure_archive_validation_fixture(
            [{"archive_id": 880001, "exp": 0, "text_list": []}], {},
        )
        plan = self.plan
        plan._role_transactions_enabled = True
        store = plan._settings_store
        with patch.object(plan, "_daily_sign_snapshot", return_value=(0, [], {}, {})) as daily_snapshot:
            with patch.object(plan, "_role_projection") as projection:
                plan._validate_persisted_archive_text_reads()
        self.assertEqual(projection.call_count, 0)
        self.assertEqual(daily_snapshot.call_count, 0)
        self.assertEqual(store.snapshot_calls, 1)

        catalog = CountingProgressionCatalog()
        plan._progression_catalog = catalog
        plan._role_transactions_enabled = False
        store.snapshot_calls = 0
        plan._validate_persisted_archive_text_reads()
        self.assertEqual(catalog.calls, 0)
        self.assertEqual(store.snapshot_calls, 1)

    def test_legacy_persisted_archive_reads_apply_progression_once_and_match_single_archive_results(self):
        class ArchiveProgressionCatalog:
            def __init__(self):
                self.calls = 0

            def apply_overlays(self, values, settings):
                self.calls += 1
                effective_exp = settings["effective_exp"]
                for archive in values[14009].get("archives", []):
                    archive_id = str(archive["archive_id"])
                    if archive_id in effective_exp:
                        archive["exp"] = effective_exp[archive_id]

        archives = [
            {"archive_id": 880001, "exp": 0, "text_list": []},
            {"archive_id": 880002, "exp": 0, "text_list": []},
        ]
        reads = {"880001": [2], "880002": [3]}
        self._configure_archive_validation_fixture(archives, reads, baseline={})
        plan = self.plan
        plan._role_transactions_enabled = False
        store = plan._settings_store
        store.state["effective_exp"] = {"880001": 100, "880002": 300}
        catalog = ArchiveProgressionCatalog()
        plan._progression_catalog = catalog
        seed_before = copy.deepcopy(plan._seed)
        settings_before = copy.deepcopy(store.state)

        old_archives = {
            int(key): plan._effective_archive(int(key), store.state)
            for key in reads
        }
        self.assertEqual({key: value["exp"] for key, value in old_archives.items()},
                         {880001: 100, 880002: 300})
        self.assertEqual(catalog.calls, len(reads))
        catalog.calls = 0
        store.snapshot_calls = 0

        with patch.object(plan, "_role_projection", side_effect=AssertionError("legacy replay used role projection")):
            plan._validate_persisted_archive_text_reads()

        self.assertEqual(catalog.calls, 1)
        self.assertEqual(store.snapshot_calls, 1)
        self.assertEqual(plan._seed, seed_before)
        self.assertEqual(store.state, settings_before)

    def test_persisted_archive_reads_reject_out_of_range_slots_and_illegal_exp(self):
        invalid_exps = (True, -1, 0.5, 0x1_0000_0000)
        for invalid_exp in invalid_exps:
            with self.subTest(exp=invalid_exp):
                self._configure_archive_validation_fixture(
                    [{"archive_id": 880001, "exp": 0, "text_list": [1]}],
                    {"880001": [1]}, baseline={880001: {1}},
                )
                plan = self.plan
                plan._role_transactions_enabled = True
                projected_own = {"archives": [{
                    "archive_id": 880001, "exp": invalid_exp, "text_list": [1],
                }]}
                with patch.object(plan, "_daily_sign_snapshot", return_value=(0, [], {}, {})):
                    with patch.object(plan, "_role_projection", return_value=(
                            projected_own, {}, {}, [])):
                        with self.assertRaises(InitializationError) as caught:
                            plan._validate_persisted_archive_text_reads()
                self.assertEqual(caught.exception.code, "archive-text-seed-invalid")

        self._configure_archive_validation_fixture(
            [{"archive_id": 880001, "exp": 0xFFFFFFFF, "text_list": []}],
            {"880001": [6]}, baseline={},
        )
        plan = self.plan
        plan._role_transactions_enabled = True
        projected_own = {"archives": [{
            "archive_id": 880001, "exp": 0xFFFFFFFF, "text_list": [],
        }]}
        with patch.object(plan, "_daily_sign_snapshot", return_value=(0, [], {}, {})):
            with patch.object(plan, "_role_projection", return_value=(
                    projected_own, {}, {}, [])):
                with self.assertRaises(InitializationError) as caught:
                    plan._validate_persisted_archive_text_reads()
        self.assertEqual(caught.exception.code, "settings-store-state-invalid")

    def test_archive_text_policy_requires_exact_binding_and_canonical_authorized_slots(self):
        invalid_policies = [
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "C" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"880001": [2]}},
            {"format_version": 1, "capture_sha256": "F" * 64,
             "decoded_sha256": "c" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"880001": [2]}},
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "c" * 64, "seed_sha256": "d" * 64,
             "archives": {"880001": [2]}},
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "c" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"880002": [2]}},
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "c" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"0880001": [2]}},
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "c" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"880001": []}},
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "c" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"880001": [3, 2]}},
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "c" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"880001": [2, 2]}},
            {"format_version": 1, "capture_sha256": CAPTURE_SHA256,
             "decoded_sha256": "c" * 64, "seed_sha256": self.plan._settings_binding["seed_sha256"],
             "archives": {"880001": [6]}},
        ]
        for policy in invalid_policies:
            with self.subTest(policy_shape=tuple(sorted(policy["archives"].items()))):
                with tempfile.TemporaryDirectory() as directory:
                    config = {
                        "format_version": 2,
                        "path": str((Path(directory) / "settings.json").resolve()),
                        "binding": self.plan._settings_binding,
                        "archive_text_policy": policy,
                    }
                    with self.assertRaises(InitializationError):
                        self.plan.configure_settings(_json_bytes(config))
                    self.assertIsNone(self.plan._settings_store)

    def test_archive_policy_accepts_new_capture_when_seed_binding_matches(self):
        self.assertNotEqual("f" * 64, self.plan._content["source_capture_sha256"])
        with tempfile.TemporaryDirectory() as directory:
            self.plan.configure_settings(self._v2_settings_config(Path(directory) / "settings.json"))
            self.assertEqual(
                self.plan._settings_store.snapshot()["archive_text_reads"], {}
            )
            self.plan.close()

    def test_legacy_settings_config_does_not_authorize_new_archive_text_slots(self):
        with tempfile.TemporaryDirectory() as directory:
            self.plan.configure_settings(_json_bytes({
                "format_version": 1,
                "path": str((Path(directory) / "settings.json").resolve()),
                "binding": self.plan._settings_binding,
            }))
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            body = self.codec.encode(
                "p14_pb.cs_14102", {"archive_id": 880001, "text_list": [2]}
            )
            with self.assertRaises(InitializationError):
                game.handle(ClientFrame(14102, 1, ack, body, 8))
            self.assertEqual(self.plan._settings_store.snapshot()["archive_text_reads"], {})
            self.plan.close()

    def test_postinit_extension_rpcs_reject_unowned_and_unverified_requests(self):
        cases = [
            (14102, "p14_pb.cs_14102", {"archive_id": 880002, "text_list": [2]}),
            (14102, "p14_pb.cs_14102", {"archive_id": 880001, "text_list": [3]}),
            (14102, "p14_pb.cs_14102", {"archive_id": 880001, "text_list": [2, 2]}),
            (32044, "p32_pb.cs_32044", {"role_id": 9999}),
            (14046, "p14_pb.cs_14046", {"hero_id": 9999, "skin_id": 0}),
            (14046, "p14_pb.cs_14046", {"hero_id": 2000, "skin_id": 9999}),
            (32016, "p32_pb.cs_32016", {"poster_girl": 9999}),
        ]
        for command, message, request in cases:
            with self.subTest(command=command, fields=tuple(sorted(request))):
                with tempfile.TemporaryDirectory() as directory:
                    self.plan.configure_settings(self._v2_settings_config(Path(directory) / "settings.json"))
                    self.addCleanup(self.plan.close)
                    game = self._authenticated_game()
                    ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
                    with self.assertRaises(InitializationError):
                        game.handle(ClientFrame(command, 1, ack, self.codec.encode(message, request), 8))
                    self.assertEqual(game.state, "failed")
                    self.plan.close()

    def test_postinit_extension_replay_or_bad_ack_fails_without_second_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            self.plan.configure_settings(self._v2_settings_config(Path(directory) / "settings.json"))
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            body = self.codec.encode("p32_pb.cs_32016", {"poster_girl": 2000})
            first = game.handle(ClientFrame(32016, 1, ack, body, 8))[0]
            before = self.plan._settings_store.snapshot()
            with self.assertRaises(InitializationError):
                game.handle(ClientFrame(32016, 1, first.server_index, body, 8))
            self.assertEqual(self.plan._settings_store.snapshot(), before)
            self.plan.close()

        with tempfile.TemporaryDirectory() as directory:
            self.plan = self.make_plan()
            self.plan.configure_settings(self._v2_settings_config(Path(directory) / "settings.json"))
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            body = self.codec.encode("p32_pb.cs_32016", {"poster_girl": 2000})
            with self.assertRaises(InitializationError):
                game.handle(ClientFrame(32016, 1, ack + 1, body, 8))
            self.assertEqual(self.plan._settings_store.snapshot()["poster"], None)
            self.plan.close()

    def test_postinit_extension_encode_or_store_failure_does_not_send_or_advance(self):
        from v5_server.business.h07_settings_store import SettingsStoreError
        with tempfile.TemporaryDirectory() as directory:
            self.plan.configure_settings(self._v2_settings_config(Path(directory) / "settings.json"))
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            frame = ClientFrame(32016, 1, ack,
                                self.codec.encode("p32_pb.cs_32016", {"poster_girl": 2000}), 8)
            before = self.plan._settings_store.snapshot()
            codec = self.plan._codec
            original_encode = codec.encode

            def fail_reply(message, values):
                if message == "p32_pb.sc_32017":
                    raise CodecError("injected-poster-reply-failure")
                return original_encode(message, values)

            with patch.object(codec, "encode", side_effect=fail_reply):
                with self.assertRaises(InitializationError):
                    game.handle(frame)
            self.assertEqual(self.plan._settings_store.snapshot(), before)
            self.assertEqual((game._last_ack, game._last_request_index,
                              game._highest_server_index, game._next_server_index),
                             (0, 0, ack, ack + 1))
            self.plan.close()

        with tempfile.TemporaryDirectory() as directory:
            self.plan = self.make_plan()
            self.plan.configure_settings(self._v2_settings_config(Path(directory) / "settings.json"))
            self.addCleanup(self.plan.close)
            game = self._authenticated_game()
            ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
            frame = ClientFrame(32016, 1, ack,
                                self.codec.encode("p32_pb.cs_32016", {"poster_girl": 2000}), 8)
            before = self.plan._settings_store.snapshot()
            with patch.object(self.plan._settings_store, "commit_poster",
                              side_effect=SettingsStoreError("settings-test-failure")):
                with self.assertRaises(InitializationError):
                    game.handle(frame)
            self.assertEqual(self.plan._settings_store.snapshot(), before)
            self.assertEqual((game._last_ack, game._last_request_index,
                              game._highest_server_index, game._next_server_index),
                             (0, 0, ack, ack + 1))
            self.plan.close()

    def test_postinit_extension_requires_initialized_state_and_rejects_server_index_exhaustion(self):
        game = self._authenticated_game()
        ack = len(game.handle(ClientFrame(10200, 0, 0, b"", 8)))
        frame = ClientFrame(14102, 1, ack,
                            self.codec.encode("p14_pb.cs_14102", {"archive_id": 880001, "text_list": [1]}), 8)
        authenticated = self._authenticated_game()
        with self.assertRaises(InitializationError):
            authenticated.handle(ClientFrame(14102, 1, 0, frame.body, 8))
        self.assertEqual(authenticated.state, "failed")

        game._next_server_index = MAX_SERVER_INDEX + 1
        with self.assertRaises(InitializationError) as caught:
            game.handle(frame)
        self.assertEqual(caught.exception.code, "server-index-exhausted")
        self.assertEqual((game._last_request_index, game._last_ack, game._highest_server_index,
                          game._next_server_index), (0, 0, ack, MAX_SERVER_INDEX + 1))

    def test_local_chat_room_op1_encodes_two_ordered_replies_then_op2_is_oneway(self):
        game = self._authenticated_game()
        init_frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        ack = len(init_frames)
        op1 = ClientFrame(27012, 0, ack, self.codec.encode("p27_pb.cs_27012", {"operation": 1}), 8)
        replies = game.handle(op1)
        self.assertEqual([(frame.command, frame.index, frame.server_index) for frame in replies],
                         [(27013, 0, ack + 1), (27005, 0, ack + 2)])
        self.assertEqual(self.codec.decode("p27_pb.sc_27013", replies[0].body), {"result": 0})
        self.assertEqual(self.codec.decode("p27_pb.sc_27005", replies[1].body), {"room_id": 1})
        self.assertEqual((game._last_ack, game._highest_server_index, game._next_server_index),
                         (ack, ack + 2, ack + 3))

        op2 = ClientFrame(27012, 0, ack + 2, self.codec.encode("p27_pb.cs_27012", {"operation": 2}), 8)
        self.assertEqual(game.handle(op2), ())
        self.assertEqual((game._last_ack, game._highest_server_index, game._next_server_index),
                         (ack + 2, ack + 2, ack + 3))

    def test_local_chat_room_encoding_failure_does_not_commit_sequence_or_ack(self):
        game = self._authenticated_game()
        init_frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        ack = len(init_frames)
        frame = ClientFrame(27012, 0, ack, self.codec.encode("p27_pb.cs_27012", {"operation": 1}), 8)
        plan_codec = game._plan._codec
        original_encode = plan_codec.encode

        def fail_second(message, values):
            if message == "p27_pb.sc_27005":
                raise CodecError("injected-room-response-failure")
            return original_encode(message, values)

        with patch.object(plan_codec, "encode", side_effect=fail_second):
            with self.assertRaises(InitializationError) as caught:
                game.handle(frame)
        self.assertEqual(caught.exception.code, "chat-room-response-invalid")
        self.assertEqual((game._last_ack, game._highest_server_index, game._next_server_index,
                          game._auxiliary_push_count), (0, len(init_frames), len(init_frames) + 1, 0))


if __name__ == "__main__":
    unittest.main()
