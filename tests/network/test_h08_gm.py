from __future__ import annotations

from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
NETWORK_TESTS = str(ROOT / "tests" / "network")
if NETWORK_TESTS not in sys.path:
    sys.path.insert(0, NETWORK_TESTS)

import test_h07_navigation as navigation_fixture
from v5_server.business import h08_gm
from v5_server.business import h08_profile
from v5_server.business import h07_settings_store
from v5_server.business.h06_session import SCHEMA_SHA256
from v5_server.business.h07_initialization import InitializationError
from v5_server.network.codec import Codec
from v5_server.network.framing import ClientFrame


SCHEMA_PATH = ROOT / "v5_server" / "artifacts" / "app307-resource321-static" / "schema.json"


class H08GmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = SCHEMA_PATH.read_bytes()
        if hashlib.sha256(raw).hexdigest() != SCHEMA_SHA256:
            raise RuntimeError("current H06 schema hash changed")
        cls.codec = Codec(raw, SCHEMA_SHA256)

    def setUp(self):
        self.harness = navigation_fixture.H07NavigationTests("runTest")
        self.harness.setUpClass()
        self.harness.setUp()
        self.addCleanup(self.harness.doCleanups)
        self.fixture, self.connection, self.init_frames = self.harness.make_runtime()
        self.plan = self.fixture.plan
        for record in self.plan._seed["records"]:
            if record["command"] == 15009:
                record["values"]["currency_list"] = [
                    {"id": 1, "num": 100, "time_valid": 0},
                    {"id": 2, "num": 500, "time_valid": 0},
                    {"id": 47, "num": 0, "time_valid": 0},
                ]
            elif record["command"] == 17009:
                record["values"]["material_list"] = [
                    {"id": item_id, "num": 0} for item_id in (20002, 40104)
                ]
        path = self.plan._settings_store._path
        self.plan._settings_store.close()
        self.plan._settings_store = self._open_role_store(self.plan, path)
        self.plan._role_transactions_enabled = True
        self.plan._daily_sign_enabled = True
        self.plan._continuous_rewards_enabled = False
        self.plan._daily_sign_seed_day = date(2026, 1, 1)
        self.plan._daily_sign_seed_days = frozenset()
        self._bind_test_identity(self.fixture)
        self.client_index = self.connection._last_request_index

    @staticmethod
    def _open_role_store(plan, path):
        from v5_server.business.h07_mail_attachments import _PROVIDER_BY_ITEM

        catalog = plan._navigation_catalog
        targets = h08_gm.allowed_targets({})
        targets.update(h08_profile.allowed_targets({32009: {}}))
        targets["mail_attachment_claim"] = set(catalog.allowed_mail_ids)
        return h07_settings_store.SettingsStore(
            path,
            binding=plan._settings_binding,
            allowed_skins={int(key): set(value)
                           for key, value in plan._content["allowed_hero_skins"].items()},
            allowed_scenes=set(plan._content["allowed_scenes"]),
            allowed_bgm=set(plan._content["allowed_bgm"]),
            allowed_archive_texts=plan._allowed_archive_texts,
            allowed_mail_ids=set(catalog.allowed_mail_ids),
            initial_mail_reads=set(catalog.initial_mail_reads),
            initial_favorites=plan._initial_favorites,
            allowed_stories=set(),
            allowed_trust_heroes=set(),
            allowed_trust_moods=set(),
            allowed_relation_groups={},
            enable_daily_sign=True,
            allowed_daily_sign_reward_ids=set(),
            enable_continuous_rewards=True,
            allowed_seven_day_reward_ids=set(),
            allowed_month_card_reward_ids={1},
            enable_role_transactions=True,
            allowed_role_targets=targets,
            allowed_role_item_ids=set(_PROVIDER_BY_ITEM),
        )

    @staticmethod
    def _bind_test_identity(fixture):
        config, _broker = fixture._broker()
        fixture.plan._gm_user_id = config.user_id

    def _next_frame(self, command, message, values):
        self.client_index += 1
        body = self.codec.encode(message, values)
        return ClientFrame(command, self.client_index,
                           self.connection._highest_server_index, body, 8)

    def _rpc(self, command, message, values):
        return self.connection.handle(self._next_frame(command, message, values))

    def _decode(self, message, frame):
        return self.codec.decode(message, frame.body)

    def _operation(self, payload, *, operation_id=None, revision=None):
        if operation_id is None:
            operation_id = str(uuid.uuid4())
        if revision is None:
            revision = self.plan._settings_store.snapshot()["revision"]
        return {"expectedRevision": revision, "operationId": operation_id,
                "payload": deepcopy(payload)}

    def _commit(self, payload, *, operation_id=None):
        prepared = h08_gm.prepare_send(self.plan, self._operation(payload, operation_id=operation_id))
        receipt = h08_gm.commit_send(self.plan, prepared)
        return prepared, receipt

    def test_mail_send_uses_native_inbox_claim_and_reopen_projection(self):
        payload = {"kind": "mail", "title": "合成邮件 / message français 📨", "sender": "Équipe 本地 🛰️",
                   "body": "中文 / déjà reçu / 🛰️\n冷重开后仍完整。", "expiryDays": 3,
                   "attachments": [{"id": 1, "num": 7}, {"id": 20002, "num": 3}]}
        before_values = deepcopy(self.plan._seed["records"])
        before_settings = self.plan._settings_store.snapshot()
        _day, _days, before_balances, _sources = self.plan._daily_sign_snapshot(
            self.plan._now(), before_settings, include_role_transactions=False,
        )
        operation_id = str(uuid.uuid4())
        request = self._operation(payload, operation_id=operation_id)

        prepared = h08_gm.prepare_send(self.plan, request)
        self.assertEqual([row[0] for row in prepared["notifications"]], [30001])
        summary = self.codec.decode("p30_pb.sc_30001",
                                    self.codec.encode("p30_pb.sc_30001", prepared["notifications"][0][2]))
        self.assertEqual(summary["total_number"], 4)
        self.assertEqual(summary["unread_number"], 2)
        receipt = h08_gm.commit_send(self.plan, prepared)
        mail_id = receipt["id"]
        self.assertEqual(receipt["delivery"], "next-login")

        duplicate = h08_gm.prepare_send(self.plan, request)
        self.assertIsNone(duplicate["transaction"])
        self.assertTrue(duplicate["receipt"]["duplicate"])
        self.assertEqual(h08_gm.commit_send(self.plan, duplicate), duplicate["receipt"])
        changed = deepcopy(request)
        changed["payload"]["body"] += " changed"
        with self.assertRaises(h08_gm.GmError) as conflict:
            h08_gm.prepare_send(self.plan, changed)
        self.assertEqual(conflict.exception.code, "gm-idempotency-conflict")
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], before_settings["revision"] + 1)
        _day, _days, after_send_balances, _sources = self.plan._daily_sign_snapshot(
            self.plan._now(), self.plan._settings_store.snapshot(), include_role_transactions=False,
        )
        self.assertEqual(after_send_balances, before_balances)
        self.assertEqual(self.plan._seed["records"], before_values)

        state = self.plan._settings_store.snapshot()
        base_catalog = self.plan._navigation_catalog
        catalog = base_catalog.with_gm(state)
        self.assertIs(catalog, base_catalog.with_gm(state))
        self.assertNotIn(mail_id, base_catalog.allowed_mail_ids)
        self.assertIn(mail_id, catalog.allowed_mail_ids)
        inbox_frames = self._rpc(30002, "p30_pb.cs_30002", {})
        inbox = self._decode("p30_pb.sc_30003", inbox_frames[0])
        generated = next(row for row in inbox["mail_list"] if row["id"] == mail_id)
        self.assertEqual(generated["title"], payload["title"])
        self.assertEqual(generated["attach_flag"], 1)

        detail_frames = self._rpc(30008, "p30_pb.cs_30008", {"id": mail_id})
        detail = self._decode("p30_pb.sc_30009", detail_frames[0])["detail_info"]
        self.assertEqual(detail["sender"], payload["sender"])
        self.assertEqual(detail["content_list"][0]["text"], payload["body"])
        self.assertEqual(detail["content_list"][0]["content_type"], 2)
        self.assertEqual(self.plan._settings_store.snapshot()["mail_reads"], [mail_id])

        claim_frames = self._rpc(30004, "p30_pb.cs_30004", {"id": mail_id})
        claim = self._decode("p30_pb.sc_30005", claim_frames[-1])
        self.assertEqual(claim["result"], 0)
        self.assertEqual(claim["success_mail_ids"], [mail_id])
        settings_after_claim = self.plan._settings_store.snapshot()
        self.assertEqual(settings_after_claim["role_transactions"][-1]["kind"], "mail_attachment_claim")
        catalog_after_claim = base_catalog.with_gm(settings_after_claim)
        self.assertIs(catalog_after_claim, catalog)
        self.assertEqual(catalog_after_claim.render_collection(settings_after_claim)["collect_total_num"], 0)
        projected = self.plan._role_projection(
            self.plan._now(), settings_after_claim,
            after_send_balances, _sources,
        )
        self.assertEqual(projected[1][1], before_balances.get(1, 0) + 7)
        self.assertEqual(projected[1][20002], before_balances.get(20002, 0) + 3)
        self.assertEqual(self.plan._seed["records"], before_values)

        settings_path = self.plan._settings_store._path
        self.plan.close()
        self.plan._settings_store = self._open_role_store(self.plan, settings_path)
        self.plan._role_transactions_enabled = True
        self.plan._daily_sign_enabled = True
        self.plan._continuous_rewards_enabled = False
        self.plan._daily_sign_seed_day = date(2026, 1, 1)
        self.plan._daily_sign_seed_days = frozenset()
        reopened_state = self.plan._settings_store.snapshot()
        reopened_catalog = self.plan._navigation_catalog.with_gm(reopened_state)
        reopened_inbox = reopened_catalog.render_inbox(reopened_state)
        self.assertIn(mail_id, {row["id"] for row in reopened_inbox["mail_list"]})
        self.assertIn(mail_id, reopened_state["mail_reads"])
        self.assertEqual(reopened_state["revision"], settings_after_claim["revision"])
        reopened_mail = next(row for row in reopened_state["role_transactions"]
                             if row.get("kind") == "gm_mail" and row.get("mail_id") == mail_id)
        self.assertEqual(reopened_mail["title"], payload["title"])
        self.assertEqual(reopened_mail["sender"], payload["sender"])
        self.assertEqual(reopened_mail["body"], payload["body"])
        reopened_projection = self.plan._role_projection(
            self.plan._now(), reopened_state,
            before_balances, _sources,
        )
        self.assertEqual(reopened_projection[1][1], projected[1][1])

    def test_character_message_uses_native_sender_and_recipient_shape(self):
        payload = {"kind": "message", "characterId": 90001002, "body": "A saved character message"}
        prepared, receipt = self._commit(payload)
        self.assertEqual(receipt["kind"], "message")
        direct = prepared["notifications"][0]
        self.assertEqual(direct[0], 19039)
        values = self.codec.decode(direct[1], self.codec.encode(direct[1], direct[2]))
        message = values["friend_msg_list"][0]
        base = message["chat_base_info"]
        self.assertEqual(base["id"], payload["characterId"])
        self.assertEqual(base["type"], 1)
        self.assertEqual(base["content"], payload["body"])
        self.assertEqual(base["chat_bubble"], 9001)
        self.assertEqual(message["receive_uid"], self.plan._gm_user_id)

        notifications = h08_gm.initialization_notifications(self.plan)
        commands = [row[0] for row in notifications]
        self.assertEqual(commands[:2], [19001, 19029])
        self.assertEqual(commands[-1], 19039)
        replay = self.codec.decode("p19_pb.sc_19039",
                                   self.codec.encode("p19_pb.sc_19039", notifications[-1][2]))
        replay_message = replay["friend_msg_list"][0]
        self.assertEqual(replay_message["chat_base_info"]["msg_id"], receipt["id"])
        self.assertEqual(replay_message["receive_uid"], self.plan._gm_user_id)

        state_before_bad_send = self.plan._settings_store.snapshot()
        bad_frames = self.connection.handle(self._next_frame(19034, "p19_pb.cs_19034", {
            "receive_uid": payload["characterId"], "type": 2, "content": "unsupported sticker",
        }))
        self.assertEqual([row.command for row in bad_frames], [19035])
        self.assertEqual(self._decode("p19_pb.sc_19035", bad_frames[0])["result"], 2)
        self.assertEqual(self.plan._settings_store.snapshot(), state_before_bad_send)

        providers = {row["command"]: row["values"] for row in self.plan._seed["records"]}
        player_provider = providers[23009]
        profile_provider = providers[32009]
        player_provider["nick"] = "Operator profile"
        seed_icon = profile_provider["icon"]

        used_asset_ids = {
            row.get("id")
            for field in ("icon_list", "icon_frame_list", "chat_bubble_list")
            for row in profile_provider.get(field, [])
            if type(row) is dict
        }
        candidate = 0x7F000001

        def next_test_asset_id():
            nonlocal candidate
            while candidate in used_asset_ids:
                candidate += 1
            value = candidate
            used_asset_ids.add(value)
            candidate += 1
            return value

        timestamp = self.plan._now()
        selected_icon = next_test_asset_id()
        profile_provider.setdefault("icon_list", []).append({
            "id": selected_icon, "obtain_time": timestamp, "lasted_time": 0,
        })
        old_frame = next_test_asset_id()
        profile_provider["icon_frame"] = old_frame
        profile_provider.setdefault("icon_frame_list", []).append({
            "id": old_frame, "obtain_time": timestamp, "lasted_time": 0,
        })
        old_bubble = next_test_asset_id()
        profile_provider["chat_bubble"] = old_bubble
        profile_provider.setdefault("chat_bubble_list", []).append({
            "id": old_bubble, "obtain_time": timestamp, "lasted_time": 0,
        })
        self.assertNotEqual(seed_icon, selected_icon)

        profile_mutations = (
            (32032, {"icon_id": selected_icon}, "p32_pb.sc_32033"),
            (32034, {"iconframe_id": 0}, "p32_pb.sc_32035"),
            (32120, {"chat_bubble": 0}, "p32_pb.sc_32121"),
        )
        for command, request, response_message in profile_mutations:
            _kind, request_message, _response, _fields, _repeated = h08_profile.RPC_SPECS[command]
            frames = self._rpc(command, request_message, request)
            self.assertEqual([row.command for row in frames], [command + 1])
            self.assertEqual(self._decode(response_message, frames[0])["result"], 0)
        self.assertEqual(profile_provider["icon"], seed_icon)
        self.assertEqual(profile_provider["icon_frame"], old_frame)
        self.assertEqual(profile_provider["chat_bubble"], old_bubble)

        echo_frames = self.connection.handle(self._next_frame(19034, "p19_pb.cs_19034", {
            "receive_uid": payload["characterId"], "type": 1, "content": "local echo",
        }))
        self.assertEqual([row.command for row in echo_frames], [19035, 19039])
        echo = self._decode("p19_pb.sc_19039", echo_frames[1])["friend_msg_list"][0]
        self.assertEqual(echo["chat_base_info"]["id"], self.plan._gm_user_id)
        echo_profile = echo["chat_base_info"]["user_profile_base"]
        self.assertEqual(echo_profile["nick"], player_provider["nick"])
        self.assertEqual(echo_profile["icon"], selected_icon)
        self.assertEqual(echo_profile["icon_frame"], 0)
        self.assertEqual(echo["receive_uid"], payload["characterId"])
        self.assertEqual(echo["chat_base_info"]["chat_bubble"], 0)
        saved = self.plan._settings_store.snapshot()["role_transactions"]
        player_rows = [row for row in saved if row.get("kind") == "gm_message" and row.get("origin") == "player"]
        self.assertEqual(len(player_rows), 1)

        ack_frame = ClientFrame(
            19036, 0, self.connection._highest_server_index,
            self.codec.encode("p19_pb.cs_19036", {
                "channel": 2, "msg_id_list": [receipt["id"], echo["chat_base_info"]["msg_id"]],
            }), 8,
        )
        self.assertEqual(self.connection.handle(ack_frame), ())
        state_after_ack = self.plan._settings_store.snapshot()
        self.assertEqual(sum(row.get("kind") == "gm_chat_read" for row in state_after_ack["role_transactions"]), 2)
        self.assertEqual([row[0] for row in h08_gm.initialization_notifications(self.plan)], [19001, 19029])

        unknown_ack = ClientFrame(
            19036, 0, self.connection._highest_server_index,
            self.codec.encode("p19_pb.cs_19036", {"channel": 2, "msg_id_list": [123456789]}), 8,
        )
        revision_before_unknown = state_after_ack["revision"]
        self.assertEqual(self.connection.handle(unknown_ack), ())
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], revision_before_unknown)
        self.assertEqual(self.plan._settings_store.snapshot()["role_transactions"], state_after_ack["role_transactions"])

        repeated_ack = ClientFrame(
            19036, 0, self.connection._highest_server_index,
            self.codec.encode("p19_pb.cs_19036", {
                "channel": 2, "msg_id_list": [receipt["id"], echo["chat_base_info"]["msg_id"]],
            }), 8,
        )
        self.assertEqual(self.connection.handle(repeated_ack), ())
        self.assertEqual(self.plan._settings_store.snapshot()["revision"], revision_before_unknown)
        followup = self.connection.handle(self._next_frame(19034, "p19_pb.cs_19034", {
            "receive_uid": payload["characterId"], "type": 1, "content": "still connected",
        }))
        self.assertEqual([row.command for row in followup], [19035, 19039])

    def test_transfer_flower_variants_are_listed_and_each_can_be_sent(self):
        expected_names = {
            30: "\u79fb\u8f6c\u4e4b\u82b1\uff08iOS\uff09",
            31: "\u79fb\u8f6c\u4e4b\u82b1\uff08\u975eiOS\uff09",
            32: "\u79fb\u8f6c\u4e4b\u82b1\uff08\u514d\u8d39\uff09",
        }
        listed = {
            item["id"]: item["name"]
            for item in h08_gm.view(self.plan)["items"]
            if item["id"] in expected_names
        }
        self.assertEqual(listed, expected_names)
        self.assertEqual({str(item_id): name for item_id, name in expected_names.items()}, {
            item_id: h08_gm.RULES_DOCUMENT["mail_item_catalog"][item_id]
            for item_id in ("30", "31", "32")
        })

        for item_id in (30, 31, 32):
            with self.subTest(item_id=item_id):
                payload = {
                    "kind": "mail",
                    "title": f"Transfer flower {item_id}",
                    "sender": "GM",
                    "body": "One platform-specific currency attachment",
                    "expiryDays": 3,
                    "attachments": [{"id": item_id, "num": item_id + 10}],
                }
                before_revision = self.plan._settings_store.snapshot()["revision"]
                prepared = h08_gm.prepare_send(self.plan, self._operation(payload))
                self.assertEqual(prepared["transaction"]["attachments"], payload["attachments"])
                receipt = h08_gm.commit_send(self.plan, prepared)
                self.assertEqual(receipt["kind"], "mail")
                self.assertEqual(receipt["delivery"], "next-login")

                state = self.plan._settings_store.snapshot()
                transaction = next(
                    row for row in state["role_transactions"]
                    if row.get("kind") == "gm_mail" and row.get("mail_id") == receipt["id"]
                )
                self.assertEqual(transaction["attachments"], payload["attachments"])
                self.assertEqual(state["revision"], before_revision + 1)

        state_before_rejection = self.plan._settings_store.snapshot()
        unsupported = {
            "kind": "mail",
            "title": "Unsupported currency",
            "sender": "GM",
            "body": "This item stays outside the GM catalog",
            "expiryDays": 3,
            "attachments": [{"id": 12, "num": 1}],
        }
        with self.assertRaises(ValueError) as caught:
            h08_gm.prepare_send(self.plan, self._operation(unsupported))
        self.assertEqual(str(caught.exception), "gm-item-unsupported")
        self.assertEqual(self.plan._settings_store.snapshot(), state_before_rejection)

    def test_no_attachment_mail_and_stale_revision_are_safe(self):
        payload = {"kind": "mail", "title": "No reward", "sender": "GM",
                   "body": "A mail without attachments", "expiryDays": 1,
                   "attachments": []}
        stale_request = self._operation(payload, revision=0)
        initial = h08_gm.prepare_send(self.plan, stale_request)
        stale_payload = {"kind": "mail", "title": "Concurrent", "sender": "GM",
                         "body": "Must not overwrite", "expiryDays": 1,
                         "attachments": []}
        stale_prepared = h08_gm.prepare_send(self.plan, self._operation(
            stale_payload, operation_id=str(uuid.uuid4()), revision=0,
        ))
        committed = h08_gm.commit_send(self.plan, initial)
        mail_id = committed["id"]
        before_stale = self.plan._settings_store.snapshot()
        with self.assertRaises(h08_gm.GmError) as caught:
            h08_gm.commit_send(self.plan, stale_prepared)
        self.assertEqual(caught.exception.code, "gm-revision-conflict")
        self.assertEqual(self.plan._settings_store.snapshot(), before_stale)

        listed = self._rpc(30002, "p30_pb.cs_30002", {})
        inbox = self._decode("p30_pb.sc_30003", listed[0])
        mail_row = next(row for row in inbox["mail_list"] if row["id"] == mail_id)
        self.assertEqual(mail_row["attach_flag"], 2)
        self.assertNotIn("attachment_list", mail_row)
        no_claim = self._rpc(30004, "p30_pb.cs_30004", {"id": mail_id})
        reply = self._decode("p30_pb.sc_30005", no_claim[-1])
        self.assertEqual(reply["result"], 0)
        self.assertEqual(reply["success_mail_ids"], [mail_id])
        final = self.plan._settings_store.snapshot()
        self.assertEqual(final["revision"], before_stale["revision"])
        self.assertEqual(final["role_transactions"], before_stale["role_transactions"])

    def test_rules_hash_covers_provenance_ranges_and_initialization_caps(self):
        document = h08_gm.RULES_DOCUMENT
        expected_hash = hashlib.sha256(json.dumps(
            document, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ).encode("ascii")).hexdigest()
        self.assertEqual(h08_gm.RULES_SHA256, expected_hash)
        self.assertEqual(document["upstream_mail_service_sha256"],
                         "e48dd1330cbb9b57d60ca1981270f24f83d8463ddbef59306461e5d2d021303c")
        self.assertEqual(document["id_ranges"]["gm_mail"], [
            h08_gm.GM_MAIL_ID_BASE,
            h08_gm.GM_MAIL_ID_BASE + h08_gm.GM_ID_RESERVE_COUNT - 1,
        ])
        self.assertEqual(document["id_ranges"]["gm_message"], [
            h08_gm.GM_MESSAGE_ID_BASE,
            h08_gm.GM_MESSAGE_ID_BASE + h08_gm.GM_ID_RESERVE_COUNT - 1,
        ])
        self.assertEqual(document["limits"]["chat_history_records"], h08_gm.MAX_CHAT_HISTORY_RECORDS)
        self.assertEqual(document["limits"]["chat_replay_batch"], h08_gm.MAX_INIT_CHAT_BATCH)
        self.assertEqual(document["limits"]["initialization_notifications"], h08_gm.MAX_INIT_NOTIFICATIONS)
        self.assertEqual(document["limits"]["mail_text_content_type"], 2)
        self.assertEqual(document["limits"]["settings_store_bytes"], 256 * 1024)
        self.assertIn("23009", document["player_echo_identity"])
        self.assertIn("current", document["player_echo_identity"])

    def test_offline_chat_batches_twenty_four_maximal_native_messages(self):
        character_id = 90001002
        text = "界" * 1000
        for _index in range(24):
            self._commit({"kind": "message", "characterId": character_id, "body": text})
        notifications = h08_gm.initialization_notifications(self.plan)
        chat_rows = [row for row in notifications if row[0] == 19039]
        self.assertGreaterEqual(len(chat_rows), 2)
        self.assertEqual([row[0] for row in notifications[:2]], [19001, 19029])
        decoded_rows = []
        for command, message, values in chat_rows:
            raw = self.codec.encode(message, values)
            self.assertLessEqual(len(raw), h08_gm.MAX_SERVER_BODY_BYTES)
            decoded = self.codec.decode(message, raw)
            self.assertLessEqual(len(decoded["friend_msg_list"]), h08_gm.MAX_INIT_CHAT_BATCH)
            decoded_rows.extend(decoded["friend_msg_list"])
        self.assertEqual(len(decoded_rows), 24)
        self.assertTrue(all(row["chat_base_info"]["content"] == text for row in decoded_rows))

    def test_invalid_chat_semantics_and_wire_failure_do_not_commit_or_advance(self):
        before_state = self.plan._settings_store.snapshot()
        before_cursor = (self.connection._last_request_index, self.connection._last_ack,
                         self.connection._highest_server_index, self.connection._next_server_index)
        semantic = self.connection.handle(self._next_frame(19034, "p19_pb.cs_19034", {
            "receive_uid": 90001002, "type": 1, "content": "valid local text",
        }))
        self.assertEqual([row.command for row in semantic], [19035, 19039])
        before_malformed = self.plan._settings_store.snapshot()
        cursor_after_valid = (self.connection._last_request_index, self.connection._last_ack,
                              self.connection._highest_server_index, self.connection._next_server_index)
        bad = ClientFrame(19034, self.client_index + 1, self.connection._highest_server_index, b"\xff", 8)
        with self.assertRaises(InitializationError):
            self.connection.handle(bad)
        self.assertEqual(self.plan._settings_store.snapshot(), before_malformed)
        self.assertEqual(cursor_after_valid,
                         (self.connection._last_request_index, self.connection._last_ack,
                          self.connection._highest_server_index, self.connection._next_server_index))
        self.assertEqual(before_state["revision"] + 1, before_malformed["revision"])
        self.assertEqual(before_cursor[0], 0)


if __name__ == "__main__":
    unittest.main()
