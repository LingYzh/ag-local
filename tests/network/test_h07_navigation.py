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
NETWORK_TESTS = str(ROOT / "tests" / "network")
if NETWORK_TESTS not in sys.path:
    sys.path.insert(0, NETWORK_TESTS)

import test_h07_account_snapshot as snapshot_fixture
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_initialization import InitializationError
from v5_server.business.h07_navigation import (
    MAX_CATALOG_BYTES,
    NavigationCatalog,
    handle_navigation_rpc,
)
from v5_server.business.h07_settings_store import SettingsStoreError
from v5_server.network.codec import Codec, CodecError
from v5_server.network.framing import ClientFrame


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"
SESSION_SHA256 = "a" * 64
SEED_SHA256 = "b" * 64
CAPTURE_SHA256 = "d" * 64
DECODED_SHA256 = "e" * 64
MAIL_IDS = (700001, 700002, 700003)
HERO_IDS = (2000, 2001)


def _json_bytes(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _minimum_message(codec: Codec, name: str, depth: int = 0) -> dict:
    if depth > 32:
        raise AssertionError("schema message unexpectedly recurses")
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


def _mail_item(codec: Codec, mail_id: int, read_flag: int, ordinal: int) -> dict:
    item = _minimum_message(codec, "p30_pb.mail_sigle")
    item.update(
        {
            "id": mail_id,
            "date": 1_700_000_000 + ordinal,
            "title": "Local mail %d" % ordinal,
            "attach_flag": 2,
            "read_flag": read_flag,
            "attachment_list": [{"id": 900 + ordinal, "number": 1}],
            "timeout_timestamp": 1_900_000_000 + ordinal,
            "star_state": 0,
            "mail_template_id": 0,
            "title_format": [{"type": 1, "content_format": "title-format"}],
            "i18n_info": [
                {"type": 1, "language": "en", "string": "localized-title"}
            ],
        }
    )
    return item


def _mail_detail(mail_id: int, ordinal: int) -> dict:
    return {
        "id": mail_id,
        "content_list": [
            {"content_type": 1, "text": "Evidence-backed body %d" % ordinal}
        ],
        "attachment_list": [{"id": 900 + ordinal, "number": 1}],
        "sender": "System",
        "mail_template_id": 0,
        "sender_format": [],
        "content_format": [],
        "i18n_info": [],
        "link_param": [],
    }


def _seed_records(codec: Codec, *, total: int = 3, unread: int = 1) -> list[dict]:
    summary = _minimum_message(codec, "p30_pb.sc_30001")
    summary.update({"total_number": total, "unread_number": unread})
    return [
        {
            "command": 30001,
            "message": "p30_pb.sc_30001",
            "values": summary,
        }
    ]


def _catalog_value(
    codec: Codec,
    *,
    mail_count: int = 3,
    session_sha256: str = SESSION_SHA256,
    seed_sha256: str = SEED_SHA256,
    omit_empty_collection_list: bool = True,
) -> dict:
    mail_ids = MAIL_IDS[:mail_count]
    inbox = {
        "mail_list": [
            _mail_item(codec, mail_id, 1 if i == 0 else 2, i + 1)
            for i, mail_id in enumerate(mail_ids)
        ],
        "total_num": mail_count,
    }
    details = [_mail_detail(mail_id, i + 1) for i, mail_id in enumerate(mail_ids)]
    collect_details = copy.deepcopy(details)
    # One captured 30023 response omitted this field; the other entries are
    # typed local projections of their captured 30009 detail.
    if len(collect_details) > 1:
        collect_details[1].pop("attachment_list")
    initial_collection = {"collect_total_num": 0}
    if not omit_empty_collection_list:
        initial_collection["collect_mail_list"] = []
    return {
        "format_version": 1,
        "tuple": {"version": "5.3.1", "app": 307, "resource": 321},
        "schema_sha256": SCHEMA_SHA256,
        "session_config_sha256": session_sha256,
        "seed_sha256": seed_sha256,
        "capture_sha256": CAPTURE_SHA256,
        "decoded_sha256": DECODED_SHA256,
        "inbox": inbox,
        "details": details,
        "collect_details": collect_details,
        "initial_collection": initial_collection,
    }


class H07NavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema_raw = SCHEMA_PATH.read_bytes()
        if hashlib.sha256(schema_raw).hexdigest() != SCHEMA_SHA256:
            raise RuntimeError("current schema hash changed")
        cls.codec = Codec(schema_raw, SCHEMA_SHA256)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.catalog_value = _catalog_value(self.codec)
        self.catalog_raw = _json_bytes(self.catalog_value)
        self.seed_records = _seed_records(self.codec)
        self.now = 1_800_000_000
        self.path_counter = 0

    def make_catalog(self, raw=None, **overrides):
        actual_raw = self.catalog_raw if raw is None else raw
        return NavigationCatalog(
            actual_raw,
            expected_sha256=overrides.get(
                "expected_sha256", hashlib.sha256(actual_raw).hexdigest()
            ),
            codec=overrides.get("codec", self.codec),
            seed_records=overrides.get("seed_records", self.seed_records),
            seed_sha256=overrides.get("seed_sha256", SEED_SHA256),
            session_config_sha256=overrides.get(
                "session_config_sha256", SESSION_SHA256
            ),
            schema_sha256=overrides.get("schema_sha256", SCHEMA_SHA256),
        )

    def make_runtime(self, *, configure_store=True, store_path=None):
        """Build a real OwnAccountPlan/OwnAccountConnection with synthetic artifacts."""
        fixture = snapshot_fixture.H07OwnAccountSnapshotTests("runTest")
        fixture.setUpClass()
        fixture.setUp()
        fixture.plan.close()
        fixture.now[0] = self.now

        seed = copy.deepcopy(fixture.seed)
        seed["session_config_sha256"] = SESSION_SHA256
        summary = _minimum_message(self.codec, "p30_pb.sc_30001")
        summary.update({"total_number": 3, "unread_number": 1})
        summary_record = {
            "command": 30001,
            "message": "p30_pb.sc_30001",
            "values": summary,
        }
        seed["records"].insert(-1, summary_record)

        plan_value = copy.deepcopy(fixture.plan_value)
        plan_value["items"].insert(
            -1,
            {
                "command": 30001,
                "message": "p30_pb.sc_30001",
                "provider": "snapshot",
            },
        )
        fixture.seed = seed
        fixture.plan_value = plan_value
        fixture.plan = fixture.make_plan(seed=seed, plan=plan_value, session_hash=SESSION_SHA256)
        self.addCleanup(fixture.plan.close)

        catalog_value = _catalog_value(
            self.codec,
            seed_sha256=fixture.plan._settings_binding["seed_sha256"],
        )
        catalog_raw = _json_bytes(catalog_value)
        fixture.plan.configure_navigation(catalog_raw, hashlib.sha256(catalog_raw).hexdigest())
        if configure_store:
            if store_path is None:
                self.path_counter += 1
                store_path = Path(self.temp.name) / ("settings-%d.json" % self.path_counter)
            policy = {
                "format_version": 1,
                "capture_sha256": CAPTURE_SHA256,
                "decoded_sha256": DECODED_SHA256,
                "seed_sha256": fixture.plan._settings_binding["seed_sha256"],
                "archives": {"880001": [1]},
            }
            settings_config = {
                "format_version": 3,
                "path": str(store_path.resolve()),
                "binding": fixture.plan._settings_binding,
                "archive_text_policy": policy,
                "navigation_catalog_sha256": fixture.plan._navigation_catalog.sha256,
            }
            fixture.plan.configure_settings(_json_bytes(settings_config))

        game = fixture._authenticated_game()
        init_frames = game.handle(ClientFrame(10200, 0, 0, b"", 8))
        self.assertEqual(len(init_frames), len(fixture.plan._items))
        return fixture, game, init_frames

    def send(self, connection, command, message, values, index, ack):
        body = self.codec.encode(message, values)
        return connection.handle(ClientFrame(command, index, ack, body, 8))

    def test_catalog_roundtrip_binding_and_state_projection(self):
        catalog = self.make_catalog()
        self.assertEqual(catalog.sha256, hashlib.sha256(self.catalog_raw).hexdigest())
        self.assertEqual(catalog.allowed_mail_ids, set(MAIL_IDS))
        self.assertEqual(catalog.initial_mail_reads, set(MAIL_IDS[1:]))
        self.assertEqual(
            catalog.render_summary({"mail_reads": []}),
            {"total_number": 3, "unread_number": 1},
        )
        inbox = catalog.render_inbox({"mail_reads": []})
        self.assertEqual([row["read_flag"] for row in inbox["mail_list"]], [1, 2, 2])
        self.assertEqual(
            catalog.render_summary({"mail_reads": [MAIL_IDS[0]]}),
            {"total_number": 3, "unread_number": 0},
        )
        self.assertEqual(
            catalog.render_collection({"mail_collection": {}}),
            {"collect_total_num": 0, "collect_mail_list": []},
        )
        self.assertNotIn("attachment_list", catalog.detail(MAIL_IDS[1], collected=True))
        self.assertIn("attachment_list", catalog.detail(MAIL_IDS[1]))

    def test_format3_requires_and_validates_its_home_namespace(self):
        self.assertIsNone(self.make_catalog().backhome_details)
        legacy = copy.deepcopy(self.catalog_value)
        legacy["backhome_details"] = {}
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(legacy))
        value = copy.deepcopy(self.catalog_value)
        value["format_version"] = 3
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(value))
        value["backhome_details"] = {}
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(value))
        marker = object()
        with patch("v5_server.business.h08_backhome_details.BackhomeDetailsCatalog",
                   return_value=marker) as constructor:
            catalog = self.make_catalog(_json_bytes(value))
        self.assertIs(catalog.backhome_details, marker)
        self.assertEqual(constructor.call_args.args[0], {})
        value["additional_mails"] = []
        with patch("v5_server.business.h08_backhome_details.BackhomeDetailsCatalog",
                   return_value=marker), patch.object(NavigationCatalog, "_add_bound_mails") as add_mails:
            self.assertIs(self.make_catalog(_json_bytes(value)).backhome_details, marker)
            add_mails.assert_called_once_with(self.codec, [])

    def test_only_local_fixture_zero_timeout_is_projected_as_fixed_uint32_max(self):
        value = _catalog_value(self.codec)
        value["format_version"] = 2

        def addition(mail_id, ordinal, *, source, timeout):
            summary = _mail_item(self.codec, mail_id, 1, ordinal)
            summary.update({
                "date": 1_700_000_000 + ordinal,
                "attach_flag": 1,
                "timeout_timestamp": timeout,
                "attachment_list": [{"id": 1, "number": 3}],
            })
            detail = _mail_detail(mail_id, ordinal)
            detail["attachment_list"] = [{"id": 1, "number": 3}]
            result = {"summary": summary, "detail": detail}
            if source == "local-test-fixture":
                fixture = json.dumps(
                    result, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                ).encode("ascii")
                return {
                    "source": source,
                    "fixture_sha256": hashlib.sha256(fixture).hexdigest(),
                    **result,
                }
            return {
                "capture_sha256": CAPTURE_SHA256,
                "decoded_sha256": DECODED_SHA256,
                **result,
            }

        perpetual_id = 710001
        captured_zero_id = 710002
        expired_positive_id = 710003
        value["additional_mails"] = [
            addition(perpetual_id, 10, source="local-test-fixture", timeout=0),
            addition(captured_zero_id, 11, source="capture", timeout=0),
            addition(
                expired_positive_id, 12, source="local-test-fixture",
                timeout=1_700_000_500,
            ),
        ]
        raw = _json_bytes(value)
        catalog = self.make_catalog(raw)
        settings = {
            "mail_reads": [],
            "role_transactions": [],
            "mail_collection": {
                str(perpetual_id): {"collected": True, "collect_date": self.now},
            },
        }

        projected = catalog.render_inbox(settings)
        encoded = self.codec.encode("p30_pb.sc_30003", projected)
        wire_list = self.codec.decode("p30_pb.sc_30003", encoded)
        wire_by_id = {row["id"]: row for row in wire_list["mail_list"]}
        self.assertEqual(wire_by_id[perpetual_id]["timeout_timestamp"], 0xFFFFFFFF)
        self.assertEqual(wire_by_id[captured_zero_id]["timeout_timestamp"], 0)
        self.assertEqual(
            wire_by_id[expired_positive_id]["timeout_timestamp"], 1_700_000_500
        )

        filtered = catalog.render_inbox(settings, now=self.now)
        filtered_ids = {row["id"] for row in filtered["mail_list"]}
        self.assertIn(perpetual_id, filtered_ids)
        self.assertNotIn(captured_zero_id, filtered_ids)
        self.assertNotIn(expired_positive_id, filtered_ids)
        self.assertEqual(
            catalog.effective_timeout_timestamp(perpetual_id), 0xFFFFFFFF
        )
        self.assertIs(catalog.is_mail_expired(perpetual_id, self.now), False)
        self.assertIs(catalog.is_mail_expired(captured_zero_id, self.now), True)
        self.assertEqual(
            catalog.render_summary(settings, now=self.now),
            {"total_number": len(filtered["mail_list"]), "unread_number": 2},
        )

        # The immutable claim rule, normal detail, collected detail, and collection
        # list do not carry the wire-only projection.
        self.assertEqual(
            catalog.attachment_claim_rule(perpetual_id)["timeout_timestamp"], 0
        )
        self.assertNotIn("timeout_timestamp", catalog.detail(perpetual_id))
        self.assertNotIn("timeout_timestamp", catalog.detail(perpetual_id, collected=True))
        collection = catalog.render_collection(settings)
        self.assertEqual(collection["collect_total_num"], 1)
        self.assertNotIn("timeout_timestamp", collection["collect_mail_list"][0])

        # A new catalog instance and a later read return the same fixed value;
        # the catalog bytes and source fixture remain unchanged.
        reopened = self.make_catalog(raw)
        later = reopened.render_inbox({"mail_reads": [perpetual_id]})
        later_row = next(row for row in later["mail_list"] if row["id"] == perpetual_id)
        self.assertEqual(later_row["timeout_timestamp"], 0xFFFFFFFF)
        self.assertEqual(catalog.attachment_claim_rule(perpetual_id)["timeout_timestamp"], 0)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), catalog.sha256)

    def test_expiry_projection_uses_open_closed_boundary_and_legacy_optional_now(self):
        value = _catalog_value(self.codec)
        value["inbox"]["mail_list"][0]["timeout_timestamp"] = self.now - 1
        value["inbox"]["mail_list"][1]["timeout_timestamp"] = self.now
        value["inbox"]["mail_list"][2]["timeout_timestamp"] = self.now + 1
        value["inbox"]["mail_list"][2]["read_flag"] = 1
        seed_records = _seed_records(self.codec, total=3, unread=2)
        catalog = self.make_catalog(
            _json_bytes(value), seed_records=seed_records
        )
        settings = {"mail_reads": [], "role_transactions": []}

        projected = catalog.render_inbox(settings, now=self.now)
        self.assertEqual([row["id"] for row in projected["mail_list"]], [MAIL_IDS[2]])
        self.assertEqual(projected["total_num"], 1)
        self.assertEqual(projected["mail_list"][0]["timeout_timestamp"], self.now + 1)
        self.assertEqual(
            catalog.render_summary(settings, now=self.now),
            {"total_number": 1, "unread_number": 1},
        )
        self.assertIs(catalog.is_mail_expired(MAIL_IDS[0], self.now), True)
        self.assertIs(catalog.is_mail_expired(MAIL_IDS[1], self.now - 1), False)
        self.assertIs(catalog.is_mail_expired(MAIL_IDS[1], self.now), True)
        self.assertIs(catalog.is_mail_expired(MAIL_IDS[1], self.now + 1), True)
        self.assertIsNone(catalog.effective_timeout_timestamp(987654321))
        self.assertIsNone(catalog.is_mail_expired(987654321, self.now))

        self.assertEqual(len(catalog.render_inbox(settings)["mail_list"]), 3)
        self.assertEqual(
            catalog.render_summary(settings),
            {"total_number": 3, "unread_number": 2},
        )

    def test_catalog_accepts_omitted_or_empty_repeated_and_dynamic_count(self):
        for omitted in (True, False):
            with self.subTest(omitted=omitted):
                value = _catalog_value(
                    self.codec, mail_count=2, omit_empty_collection_list=omitted
                )
                raw = _json_bytes(value)
                catalog = self.make_catalog(
                    raw,
                    seed_records=_seed_records(self.codec, total=2, unread=1),
                )
                self.assertEqual(len(catalog.allowed_mail_ids), 2)
                self.assertEqual(
                    catalog.render_summary({"mail_reads": []}),
                    {"total_number": 2, "unread_number": 1},
                )

        bad = copy.deepcopy(self.catalog_value)
        bad["initial_collection"]["unexpected"] = 1
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad = copy.deepcopy(self.catalog_value)
        bad["initial_collection"]["collect_mail_list"] = [{}]
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        empty = _catalog_value(self.codec, mail_count=0)
        with self.assertRaises(InitializationError):
            self.make_catalog(
                _json_bytes(empty), seed_records=_seed_records(self.codec, total=0, unread=0)
            )

    def test_template_details_allow_empty_body_only_when_template_matches(self):
        templated = copy.deepcopy(self.catalog_value)
        templated["inbox"]["mail_list"][0]["mail_template_id"] = 881
        for detail_group in (templated["details"], templated["collect_details"]):
            detail_group[0]["mail_template_id"] = 881
            detail_group[0]["sender"] = ""
            detail_group[0]["content_list"] = [{"content_type": 1, "text": ""}]
        catalog = self.make_catalog(_json_bytes(templated))
        self.assertEqual(len(catalog.allowed_mail_ids), 3)

        mismatched = copy.deepcopy(templated)
        mismatched["details"][0]["mail_template_id"] = 882
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(mismatched))

        empty_default = copy.deepcopy(self.catalog_value)
        empty_default["details"][0]["sender"] = ""
        empty_default["details"][0]["content_list"] = [
            {"content_type": 1, "text": ""}
        ]
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(empty_default))

    def test_actual_private_catalog_empty_repeated_field_is_valid(self):
        source = (
            ROOT
            / "qa"
            / "h05"
            / "local-token-login-20261014-a"
            / "h07-navigation-catalog-v1.json"
        )
        raw = source.read_bytes()
        metadata = json.loads(raw.decode("utf-8"))
        self.assertEqual(set(metadata["initial_collection"]), {"collect_total_num"})
        inbox = self.codec.decode(
            "p30_pb.sc_30003",
            self.codec.encode("p30_pb.sc_30003", metadata["inbox"]),
        )
        unread = sum(1 for item in inbox["mail_list"] if item["read_flag"] == 1)
        catalog = NavigationCatalog(
            raw,
            expected_sha256=hashlib.sha256(raw).hexdigest(),
            codec=self.codec,
            seed_records=_seed_records(
                self.codec, total=inbox["total_num"], unread=unread
            ),
            seed_sha256=metadata["seed_sha256"],
            session_config_sha256=metadata["session_config_sha256"],
            schema_sha256=SCHEMA_SHA256,
        )
        self.assertEqual(len(catalog.allowed_mail_ids), inbox["total_num"])
        self.assertEqual(
            catalog.render_collection({"mail_collection": {}})["collect_total_num"], 0
        )

    def test_catalog_rejects_hash_binding_tuple_duplicate_and_nonfinite(self):
        with self.assertRaises(InitializationError):
            self.make_catalog(expected_sha256="0" * 64)
        with self.assertRaises(InitializationError):
            self.make_catalog(schema_sha256="f" * 64)
        with self.assertRaises(InitializationError):
            self.make_catalog(session_config_sha256="f" * 64)
        with self.assertRaises(InitializationError):
            self.make_catalog(seed_sha256="f" * 64)

        bad_tuple = copy.deepcopy(self.catalog_value)
        bad_tuple["tuple"]["app"] = True
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad_tuple))

        duplicate = self.catalog_raw.replace(
            b'"format_version":1', b'"format_version":1,"format_version":1', 1
        )
        with self.assertRaises(InitializationError):
            self.make_catalog(duplicate)

        nonfinite = self.catalog_raw.replace(b'"total_num":3', b'"total_num":1e999', 1)
        with self.assertRaises(InitializationError):
            self.make_catalog(nonfinite)

        with self.assertRaises(InitializationError):
            self.make_catalog(b"\xff")
        with self.assertRaises(InitializationError):
            self.make_catalog(b" " * (MAX_CATALOG_BYTES + 1))

    def test_catalog_rejects_foreign_duplicate_missing_and_bad_detail_data(self):
        bad = copy.deepcopy(self.catalog_value)
        bad["details"][0]["id"] = 999999
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad = copy.deepcopy(self.catalog_value)
        bad["inbox"]["mail_list"][2]["id"] = MAIL_IDS[1]
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad = copy.deepcopy(self.catalog_value)
        bad["details"].pop()
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad = copy.deepcopy(self.catalog_value)
        bad["details"][0]["sender"] = ""
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad = copy.deepcopy(self.catalog_value)
        bad["details"][0]["content_list"] = []
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad = copy.deepcopy(self.catalog_value)
        bad["details"][0]["unrecognized"] = "value"
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad = copy.deepcopy(self.catalog_value)
        bad["inbox"]["mail_list"][0]["star_state"] = 1
        with self.assertRaises(InitializationError):
            self.make_catalog(_json_bytes(bad))

        bad_seed = _seed_records(self.codec, unread=0)
        with self.assertRaises(InitializationError):
            self.make_catalog(seed_records=bad_seed)

    def test_catalog_fails_closed_when_typed_codec_validation_fails(self):
        with patch.object(self.codec, "encode", side_effect=CodecError("private")):
            with self.assertRaises(InitializationError):
                self.make_catalog()

    def test_mail_rpcs_favorites_and_heartbeat_use_real_connection_and_persist(self):
        fixture, connection, init_frames = self.make_runtime()
        ack = init_frames[-1].server_index
        requests = [
            (30002, "p30_pb.cs_30002", {}, 30003, "p30_pb.sc_30003"),
            (30008, "p30_pb.cs_30008", {"id": MAIL_IDS[0]}, 30009, "p30_pb.sc_30009"),
            (30020, "p30_pb.cs_30020", {}, 30021, "p30_pb.sc_30021"),
            (30014, "p30_pb.cs_30014", {"mail_id": MAIL_IDS[1], "opt": 1}, 30015, "p30_pb.sc_30015"),
            (30022, "p30_pb.cs_30022", {"mail_id": MAIL_IDS[1]}, 30023, "p30_pb.sc_30023"),
            (30014, "p30_pb.cs_30014", {"mail_id": MAIL_IDS[1], "opt": 0}, 30015, "p30_pb.sc_30015"),
            (14106, "p14_pb.cs_14106", {"hero_id": HERO_IDS[0]}, 14107, "p14_pb.sc_14107"),
            (14108, "p14_pb.cs_14108", {"hero_id": HERO_IDS[0]}, 14109, "p14_pb.sc_14109"),
        ]
        responses = []
        for index, (command, request_message, values, response_command, response_message) in enumerate(
            requests, start=1
        ):
            frame_set = self.send(connection, command, request_message, values, index, ack)
            self.assertEqual(len(frame_set), 1)
            response = frame_set[0]
            self.assertEqual((response.command, response.index), (response_command, index))
            response_values = self.codec.decode(response_message, response.body)
            if command == 30008:
                self.assertEqual(response_values["result"], 0)
                self.assertEqual(response_values["detail_info"]["id"], MAIL_IDS[0])
            elif command == 30022:
                self.assertEqual(response_values["detail_info"]["id"], MAIL_IDS[1])
                self.assertNotIn("attachment_list", response_values["detail_info"])
            elif command in (14106, 14108):
                self.assertEqual(response_values, {"result": 0})
            elif command == 30014 and values["opt"] == 1:
                self.assertEqual(response_values["result"], 0)
                self.assertEqual(response_values["collect_mail"]["id"], MAIL_IDS[1])
                self.assertEqual(response_values["collect_mail"]["collect_date"], self.now)
            elif command == 30014:
                self.assertEqual(response_values, {"result": 0})
            elif command == 30020:
                self.assertEqual(response_values["collect_total_num"], 0)
            elif command == 30002:
                self.assertEqual([item["read_flag"] for item in response_values["mail_list"]], [1, 2, 2])
                self.assertTrue(all(item["star_state"] == 0 for item in response_values["mail_list"]))
            ack = response.server_index
            responses.extend(frame_set)

        heartbeat = connection.handle(
            ClientFrame(
                10050,
                0,
                ack,
                self.codec.encode("p10_pb.cs_10050", {"need_request": 1}),
                8,
            )
        )
        self.assertEqual(len(heartbeat), 1)
        self.assertEqual(
            (heartbeat[0].command, heartbeat[0].index, heartbeat[0].server_index),
            (10051, 0, ack + 1),
        )
        self.assertEqual(
            [event.code for event in connection.events[-9:]],
            [
                "local_mail_list_served",
                "local_mail_detail_read",
                "local_collect_mail_list_served",
                "local_mail_collected",
                "local_collect_mail_detail_served",
                "local_mail_uncollected",
                "owned_hero_favorited",
                "owned_hero_unfavorited",
                "heartbeat_replied",
            ],
        )
        self.assertTrue(
            all(str(mail_id) not in repr(event) for event in connection.events[-9:] for mail_id in MAIL_IDS)
        )
        state = fixture.plan._settings_store.snapshot()
        self.assertEqual(state["mail_reads"], [MAIL_IDS[0]])
        self.assertEqual(
            state["mail_collection"][str(MAIL_IDS[1])],
            {"collected": False, "collect_date": 0},
        )
        self.assertEqual(
            fixture.plan._navigation_catalog.render_summary(state),
            {"total_number": 3, "unread_number": 0},
        )

    def test_collection_repeat_is_time_idempotent_and_survives_reopen(self):
        fixture, connection, init_frames = self.make_runtime()
        ack = init_frames[-1].server_index
        first = self.send(
            connection,
            30014,
            "p30_pb.cs_30014",
            {"mail_id": MAIL_IDS[0], "opt": 1},
            1,
            ack,
        )[0]
        first_values = self.codec.decode("p30_pb.sc_30015", first.body)
        first_state = fixture.plan._settings_store.snapshot()
        first_revision = first_state["revision"]

        fixture.now[0] += 600
        second = self.send(
            connection,
            30014,
            "p30_pb.cs_30014",
            {"mail_id": MAIL_IDS[0], "opt": 1},
            2,
            first.server_index,
        )[0]
        second_values = self.codec.decode("p30_pb.sc_30015", second.body)
        second_state = fixture.plan._settings_store.snapshot()
        self.assertEqual(
            first_values["collect_mail"]["collect_date"],
            second_values["collect_mail"]["collect_date"],
        )
        self.assertEqual(second_state["revision"], first_revision)
        saved_date = first_values["collect_mail"]["collect_date"]
        path = fixture.plan._settings_store._path
        fixture.plan.close()

        reopened_fixture, _reopened_connection, _reopened_init = self.make_runtime(store_path=path)
        state = reopened_fixture.plan._settings_store.snapshot()
        rendered = reopened_fixture.plan._navigation_catalog.render_collection(state)
        self.assertEqual(rendered["collect_total_num"], 1)
        self.assertEqual(rendered["collect_mail_list"][0]["id"], MAIL_IDS[0])
        self.assertEqual(rendered["collect_mail_list"][0]["collect_date"], saved_date)
        self.assertEqual(
            rendered["collect_mail_list"][0]["mail_timestamp"],
            self.catalog_value["inbox"]["mail_list"][0]["date"],
        )

    def test_collection_limit_rejects_before_save_or_sequence_advance(self):
        fixture, connection, init_frames = self.make_runtime()
        ack = init_frames[-1].server_index
        for index, mail_id in enumerate(MAIL_IDS[:2], start=1):
            response = self.send(
                connection,
                30014,
                "p30_pb.cs_30014",
                {"mail_id": mail_id, "opt": 1},
                index,
                ack,
            )[0]
            ack = response.server_index
        before_state = fixture.plan._settings_store.snapshot()
        before_sequence = (
            connection._last_request_index,
            connection._last_ack,
            connection._highest_server_index,
            connection._next_server_index,
        )
        with patch("v5_server.business.h07_navigation.MAX_COLLECT_MAIL_COUNT", 2):
            with self.assertRaises(InitializationError):
                self.send(
                    connection,
                    30014,
                    "p30_pb.cs_30014",
                    {"mail_id": MAIL_IDS[2], "opt": 1},
                    3,
                    ack,
                )
        self.assertEqual(fixture.plan._settings_store.snapshot(), before_state)
        self.assertEqual(
            before_sequence,
            (
                connection._last_request_index,
                connection._last_ack,
                connection._highest_server_index,
                connection._next_server_index,
            ),
        )

    def test_real_connection_rejects_bad_header_unowned_and_failed_save_atomically(self):
        unknown_fixture, unknown_connection, unknown_init = self.make_runtime()
        unknown = ClientFrame(99999, 1, unknown_init[-1].server_index, b"", 8)
        before = (
            unknown_connection._last_request_index,
            unknown_connection._last_ack,
            unknown_connection._highest_server_index,
            unknown_connection._next_server_index,
        )
        self.assertIsNone(handle_navigation_rpc(unknown_connection, unknown))
        self.assertEqual(
            before,
            (
                unknown_connection._last_request_index,
                unknown_connection._last_ack,
                unknown_connection._highest_server_index,
                unknown_connection._next_server_index,
            ),
        )

        for marker, index, ack_mode in ((9, 1, "current"), (8, 1, "future"), (8, 0, "current")):
            with self.subTest(marker=marker, index=index, ack_mode=ack_mode):
                _fixture, connection, init_frames = self.make_runtime()
                current_ack = init_frames[-1].server_index
                ack = current_ack + 1 if ack_mode == "future" else current_ack
                frame = ClientFrame(30002, index, ack, b"", marker)
                before = (
                    connection._last_request_index,
                    connection._last_ack,
                    connection._highest_server_index,
                    connection._next_server_index,
                )
                with self.assertRaises(InitializationError):
                    connection.handle(frame)
                self.assertEqual(
                    before,
                    (
                        connection._last_request_index,
                        connection._last_ack,
                        connection._highest_server_index,
                        connection._next_server_index,
                    ),
                )

        fixture, connection, init_frames = self.make_runtime()
        ack = init_frames[-1].server_index
        body = self.codec.encode("p30_pb.cs_30008", {"id": 999999})
        before = (
            connection._last_request_index,
            connection._last_ack,
            connection._highest_server_index,
            connection._next_server_index,
        )
        with self.assertRaises(InitializationError):
            connection.handle(ClientFrame(30008, 1, ack, body, 8))
        self.assertEqual(
            before,
            (
                connection._last_request_index,
                connection._last_ack,
                connection._highest_server_index,
                connection._next_server_index,
            ),
        )

        fixture, connection, init_frames = self.make_runtime()
        ack = init_frames[-1].server_index
        body = self.codec.encode("p30_pb.cs_30008", {"id": MAIL_IDS[0]})
        before_state = fixture.plan._settings_store.snapshot()
        before_sequence = (
            connection._last_request_index,
            connection._last_ack,
            connection._highest_server_index,
            connection._next_server_index,
        )
        with patch.object(
            fixture.plan._settings_store,
            "commit_mail_read",
            side_effect=SettingsStoreError("injected-save-failure"),
        ):
            with self.assertRaises(InitializationError):
                connection.handle(ClientFrame(30008, 1, ack, body, 8))
        self.assertEqual(
            before_sequence,
            (
                connection._last_request_index,
                connection._last_ack,
                connection._highest_server_index,
                connection._next_server_index,
            ),
        )
        self.assertEqual(fixture.plan._settings_store.snapshot(), before_state)

    def test_requires_store_for_recognized_queries_on_real_connection(self):
        _fixture, connection, init_frames = self.make_runtime(configure_store=False)
        ack = init_frames[-1].server_index
        before = (
            connection._last_request_index,
            connection._last_ack,
            connection._highest_server_index,
            connection._next_server_index,
        )
        with self.assertRaises(InitializationError):
            self.send(connection, 30002, "p30_pb.cs_30002", {}, 1, ack)
        self.assertEqual(
            before,
            (
                connection._last_request_index,
                connection._last_ack,
                connection._highest_server_index,
                connection._next_server_index,
            ),
        )


if __name__ == "__main__":
    unittest.main()
