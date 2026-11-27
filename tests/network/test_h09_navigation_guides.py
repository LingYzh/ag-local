from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from v5_server.business.h07_client_guides import render_guide_overlay
from v5_server.business.h07_navigation import NavigationCatalog
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, import_validated_legacy
from v5_server.business import h08_gm
from v5_server.business.h09_receipts import canonical_key
from types import SimpleNamespace


class NavigationGuideIndexTests(TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))

    def test_sqlite_navigation_and_guides_use_bounded_indexes(self):
        binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
                   "content_config_sha256": "3" * 64}
        state = {"format_version": 7, "binding": binding, "revision": 1,
                 "role_transactions": [
                     {"kind": "weak_guide_finish", "target_id": 1202, "items": [], "timestamp": 1},
                     {"kind": "weak_guide_finish", "target_id": 1005, "items": [], "timestamp": 2},
                     {"kind": "mail_attachment_claim", "target_id": 10, "items": [], "timestamp": 3},
                     {"kind": "mail_delete", "target_id": 11, "items": [], "timestamp": 4}],
                 "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": [],
                 "mail_reads": []}
        indexes = [{"namespace": name, "kind": "set", "entries": [(key, True) for key in keys]} for name, keys in (
            ("weak-guide-finished", [1202, 1005]), ("mail-attachment-claimed", [10]), ("mail-deleted", [11]))]
        path = (self.directory / "save.sqlite3").resolve()
        import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                                binding=binding, domains={}, indexes=indexes)
        with SQLiteStateStore(path, binding=binding, save_id="fixture", readonly=True) as backend:
            settings = backend.snapshot()
            settings["role_transactions"].append({"kind": "weak_guide_finish", "target_id": 1301,
                                                  "items": [], "timestamp": 5})
            values = {12111: {"mod_guide_list": [1701]}}
            catalog = object.__new__(NavigationCatalog)
            catalog._mail_ids = frozenset({10, 11, 12})
            catalog._initial_mail_reads = frozenset()
            with patch.object(HistoryView, "__iter__", side_effect=AssertionError("full history read")):
                render_guide_overlay(values, settings, now=5)
                assert values[12111]["mod_guide_list"] == [1701, 1202, 1005, 1301]
                assert catalog._read_ids(settings) == {10}
                deleted = catalog.deleted_mail_ids(settings)
                assert 11 in deleted and 12 not in deleted

                catalog._inbox = {'mail_list': [
                    {'id': 10, 'timeout_timestamp': 4, 'attach_flag': 1},
                    {'id': 11, 'timeout_timestamp': 8, 'attach_flag': 0},
                    {'id': 12, 'timeout_timestamp': 5, 'attach_flag': 0},
                ]}
                catalog._wire_perpetual_mail_ids = {10}
                for now, expected in ((4, {'total_number': 2, 'unread_number': 1}),
                                      (5, {'total_number': 1, 'unread_number': 0})):
                    with patch.object(catalog, 'render_inbox', side_effect=AssertionError('copied inbox')):
                        self.assertEqual(catalog.render_summary(settings, now=now), expected)
                    rows = catalog.render_inbox(settings, now=now)['mail_list']
                    self.assertEqual(len(rows), expected['total_number'])
                    self.assertEqual(sum(row['read_flag'] == 1 for row in rows), expected['unread_number'])
                    self.assertEqual(rows[0]['attach_flag'], 2)

    def test_sqlite_gm_view_and_idempotency_are_indexed(self):
        binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
                   "content_config_sha256": "3" * 64}
        transaction = {"kind": "gm_mail", "mail_id": 100, "title": "Hello", "created_at": 7,
                       "operation_id": "op", "payload_sha256": "4" * 64, "timestamp": 7}
        state = {"format_version": 7, "binding": binding, "revision": 1, "role_transactions": [transaction],
                 "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": []}
        receipt = {"key": canonical_key(["gm_operation", "op"]), "family": "gm_operation",
                   "input_sha256": "5" * 64, "source": ("role", 1), "origin": "legacy_state",
                   "result": {"kind": "gm_mail", "mail_id": 100, "message_id": None,
                              "payload_sha256": "4" * 64}}
        path = (self.directory / "gm.sqlite3").resolve()
        import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                                binding=binding, domains={}, receipts=[receipt], indexes=[
                                    {"namespace": "gm-view-order", "kind": "map",
                                     "entries": [(h08_gm.gm_view_key(transaction), transaction)]}])
        with SQLiteStateStore(path, binding=binding, save_id="fixture", readonly=True) as backend:
            plan = SimpleNamespace(_settings_store=backend, _role_transactions_enabled=True)
            with patch.object(HistoryView, "__iter__", side_effect=AssertionError("full history read")), \
                    patch.object(h08_gm, "_plan_user_id"), patch.object(h08_gm, "_eligible_characters", return_value=[]):
                assert h08_gm.view(plan)["history"][0]["id"] == 100
                found = h08_gm._existing_operation(backend.snapshot()["role_transactions"], "op")
                assert found["mail_id"] == 100 and found["payload_sha256"] == "4" * 64

    def test_gm_import_indexes_preserve_pending_and_next_id(self):
        import uuid
        character_id = next(iter(h08_gm._ROSTER_BY_ID))
        def message(offset, origin):
            payload = {"kind": "message", "characterId": character_id, "body": "hello"}
            return {"kind": "gm_message", "target_id": 1, "items": [], "timestamp": offset + 1,
                    "operation_id": str(uuid.uuid4()), "payload_sha256": h08_gm._canonical_hash(payload),
                    "message_id": h08_gm.GM_MESSAGE_ID_BASE + offset, "character_id": character_id,
                    "created_at": offset + 1, "body": "hello", "origin": origin}
        first, second = message(0, "gm"), message(1, "player")
        ack = {"kind": "gm_chat_read", "target_id": first["message_id"], "items": [], "timestamp": 3}
        indexes = h08_gm.initial_gm_indexes([first, second, ack], base_mail_ids=set())
        highwater, pending, display = (dict(index["entries"]) for index in indexes)
        assert highwater == {"mail": h08_gm.GM_MAIL_ID_BASE - 1,
                             "message": second["message_id"], "authored": 1}
        assert list(pending) == [f'{second["message_id"]:020d}']
        assert len(display) == 2
        second["message_id"] += 1
        with self.assertRaisesRegex(h08_gm.GmError, "gm-index-id-sequence-invalid"):
            h08_gm.initial_gm_indexes([first, second], base_mail_ids=set())

    def test_sqlite_chat_replay_pages_all_pending_without_history_scan(self):
        binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
                   "content_config_sha256": "3" * 64}
        state = {"format_version": 7, "binding": binding, "revision": 1, "role_transactions": [],
                 "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": []}
        messages = [{"kind": "gm_message", "message_id": h08_gm.GM_MESSAGE_ID_BASE + i,
                     "timestamp": i + 1} for i in range(130)]
        index = {"namespace": "gm-pending-messages", "kind": "map", "entries": [
            (f'{row["message_id"]:020d}', row) for row in messages]}
        path = (self.directory / "chat.sqlite3").resolve()
        import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                                binding=binding, domains={}, indexes=[index])
        with SQLiteStateStore(path, binding=binding, save_id="fixture", readonly=True) as backend:
            plan = SimpleNamespace(_settings_store=backend, _role_transactions_enabled=True, _now=lambda: 200)
            encode = lambda _plan, _message, value: (value, b"ok")
            with patch.object(HistoryView, "__iter__", side_effect=AssertionError("full history read")), \
                    patch.object(h08_gm, "_plan_user_id"), patch.object(h08_gm, "_eligible_characters", return_value=[]), \
                    patch.object(h08_gm, "_record_for_message", side_effect=lambda _plan, row: row), \
                    patch.object(h08_gm, "_codec_roundtrip", side_effect=encode), \
                    patch.object(h08_gm, "_codec_roundtrip_unbounded", side_effect=encode):
                notifications = h08_gm.initialization_notifications(plan)
            assert sum(len(values["friend_msg_list"]) for _, _, values in notifications) == 130

    def test_sqlite_prepare_message_uses_highwater_not_history(self):
        import uuid
        binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
                   "content_config_sha256": "3" * 64}
        state = {"format_version": 7, "binding": binding, "revision": 1, "role_transactions": [],
                 "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": []}
        index = {"namespace": "gm-highwater", "kind": "map", "entries": [
            ("mail", h08_gm.GM_MAIL_ID_BASE - 1), ("message", h08_gm.GM_MESSAGE_ID_BASE - 1), ("authored", 0)]}
        path = (self.directory / "prepare.sqlite3").resolve()
        import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                                binding=binding, domains={}, indexes=[index])
        with SQLiteStateStore(path, binding=binding, save_id="fixture", readonly=True) as backend:
            character_id = next(iter(h08_gm._ROSTER_BY_ID))
            plan = SimpleNamespace(_settings_store=backend, _role_transactions_enabled=True, _now=lambda: 100)
            request = {"expectedRevision": 1, "operationId": str(uuid.uuid4()),
                       "payload": {"kind": "message", "characterId": character_id, "body": "hello"}}
            with patch.object(HistoryView, "__iter__", side_effect=AssertionError("full history read")), \
                    patch.object(h08_gm, "_plan_user_id"), \
                    patch.object(h08_gm, "_eligible_characters", return_value=[{"char_id": character_id}]), \
                    patch.object(h08_gm, "_validate_candidate_projection"), \
                    patch.object(h08_gm, "_message_values", return_value={}), \
                    patch.object(h08_gm, "_codec_roundtrip", return_value=({}, b"ok")):
                prepared = h08_gm.prepare_send(plan, request)
            assert prepared["transaction"]["message_id"] == h08_gm.GM_MESSAGE_ID_BASE

    def test_sqlite_gm_view_orders_all_history_by_created_time(self):
        binding = {"session_config_sha256": "1" * 64, "seed_sha256": "2" * 64,
                   "content_config_sha256": "3" * 64}
        rows = [{"kind": "gm_mail", "mail_id": h08_gm.GM_MAIL_ID_BASE + i, "title": str(i),
                 "created_at": 200 - i, "timestamp": 200} for i in range(150)]
        state = {"format_version": 7, "binding": binding, "revision": 1, "role_transactions": rows,
                 "daily_sign_claims": [], "seven_day_sign_claims": [], "monthly_card_claims": []}
        index = {"namespace": "gm-view-order", "kind": "map", "entries": [
            (h08_gm.gm_view_key(row), row) for row in rows]}
        path = (self.directory / "order.sqlite3").resolve()
        import_validated_legacy(path, state=state, original_json=canonical(state), save_id="fixture",
                                binding=binding, domains={}, indexes=[index])
        with SQLiteStateStore(path, binding=binding, save_id="fixture", readonly=True) as backend:
            plan = SimpleNamespace(_settings_store=backend, _role_transactions_enabled=True)
            with patch.object(HistoryView, "__iter__", side_effect=AssertionError("full history read")), \
                    patch.object(h08_gm, "_plan_user_id"), patch.object(h08_gm, "_eligible_characters", return_value=[]):
                result = h08_gm.view(plan)["history"]
            expected = sorted(rows, key=lambda row: (row["created_at"], row["mail_id"]))[-20:]
            assert [row["id"] for row in result] == [row["mail_id"] for row in expected]
