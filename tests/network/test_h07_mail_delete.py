"""Synthetic catalog and temporary-store tests for bounded single deletion."""
from copy import deepcopy
from pathlib import Path
import tempfile
import json
import unittest

from tests.network import test_h07_navigation as nav_fixture
from tests.network import test_h07_character_growth as growth_fixture
from tests.network import test_h08_gm as gm_fixture
from v5_server.business import h07_mail_attachments as mail
from v5_server.business import h07_navigation as navigation
from v5_server.business.h07_settings_store import SettingsStore, SettingsStoreError
from v5_server.network.framing import ClientFrame


class MailDeleteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nav_fixture.H07NavigationTests.setUpClass()
        growth_fixture.H07CharacterGrowthTests.setUpClass()
        cls.codec = nav_fixture.H07NavigationTests.codec

    def setUp(self):
        self.fixture = nav_fixture.H07NavigationTests("runTest")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.catalog = self.fixture.make_catalog()
        self.mail_id = nav_fixture.MAIL_IDS[1]
        item = next(x for x in self.catalog._inbox["mail_list"] if x["id"] == self.mail_id)
        item.update(attach_flag=0, attachment_list=[], mail_template_id=0)
        self.catalog._details[self.mail_id]["attachment_list"] = []
        self.catalog._collect_details[self.mail_id]["attachment_list"] = []
        unread = nav_fixture.MAIL_IDS[0]
        unread_item = next(x for x in self.catalog._inbox["mail_list"] if x["id"] == unread)
        unread_item.update(attach_flag=0, attachment_list=[], mail_template_id=0)
        self.catalog._details[unread]["attachment_list"] = []
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "settings.json"
        self.store = self.open_store()
        self.addCleanup(lambda: self.store.close())

    def open_store(self):
        return SettingsStore(
            self.path, binding={"session_config_sha256": "1"*64, "seed_sha256": "2"*64,
                                "content_config_sha256": "3"*64},
            allowed_skins={}, allowed_scenes=set(), allowed_bgm=set(),
            allowed_mail_ids=self.catalog.allowed_mail_ids,
            initial_mail_reads=self.catalog.initial_mail_reads,
            enable_daily_sign=True, enable_continuous_rewards=True, enable_role_transactions=True,
            allowed_role_targets={"mail_delete": mail.allowed_mail_delete_targets(self.catalog)},
        )

    def transaction(self, mail_id=None):
        return {"kind": "mail_delete", "target_id": self.mail_id if mail_id is None else mail_id,
                "items": [], "timestamp": 1800000000}

    def test_store_commit_reopen_and_views(self):
        self.store.commit_role_transaction(self.transaction(), expected_revision=0)
        settings = self.store.snapshot()
        self.assertEqual(self.catalog.render_summary(settings), {"total_number": 2, "unread_number": 1})
        self.assertNotIn(self.mail_id, [x["id"] for x in self.catalog.render_inbox(settings)["mail_list"]])
        self.assertEqual(self.catalog.render_collection(settings)["collect_total_num"], 0)
        with self.assertRaises(SettingsStoreError):
            self.store.commit_mail_read(self.mail_id)
        with self.assertRaises(SettingsStoreError):
            self.store.commit_mail_collection(self.mail_id, True, 1800000000)
        with self.assertRaises(SettingsStoreError):
            self.store.commit_role_transaction(self.transaction(), expected_revision=1)
        connection = growth_fixture._GrowthConnection(None, self.codec)
        frame = ClientFrame(30008, 1, 0, b"", 8)
        with self.assertRaises(ValueError):
            navigation._handle_mail_detail(connection, frame, self.catalog, settings,
                                           {"id": self.mail_id})
        with self.assertRaises(ValueError):
            navigation._handle_collection_toggle(connection, frame, self.catalog, settings,
                                                  {"mail_id": self.mail_id, "opt": 1})
        self.store.close()
        self.store = self.open_store()
        self.assertEqual(self.store.snapshot(), settings)

    def test_store_requires_read_and_noncollection_and_cas(self):
        unread_id = nav_fixture.MAIL_IDS[0]
        with self.assertRaises(SettingsStoreError):
            self.store.commit_role_transaction(self.transaction(unread_id), expected_revision=0)
        self.store.commit_mail_collection(self.mail_id, True, 1800000000)
        with self.assertRaises(SettingsStoreError):
            self.store.commit_role_transaction(self.transaction(), expected_revision=1)
        with self.assertRaises(SettingsStoreError):
            self.store.commit_role_transaction(self.transaction(), expected_revision=0)
        self.assertEqual(self.store.snapshot()["role_transactions"], [])

    def test_cold_load_rejects_deleted_but_unread_or_collected(self):
        self.store.commit_role_transaction(self.transaction(), expected_revision=0)
        self.store.close()
        original = json.loads(self.path.read_text(encoding="utf8"))
        unread = nav_fixture.MAIL_IDS[0]
        for mutation in ("unread", "collected", "duplicate"):
            state = deepcopy(original)
            if mutation == "unread":
                state["role_transactions"][0]["target_id"] = unread
            elif mutation == "collected":
                state["mail_collection"][str(self.mail_id)] = {"collected": True, "collect_date": 1800000000}
            else:
                state["role_transactions"].append(deepcopy(state["role_transactions"][0]))
            self.path.write_text(json.dumps(state), encoding="utf8")
            with self.assertRaises(SettingsStoreError):
                self.open_store()
        self.path.write_text(json.dumps(original), encoding="utf8")
        self.store = self.open_store()

    def test_projector_rejects_attachments_template_and_duplicate(self):
        projector = mail.MailProjector({}, self.catalog)
        self.assertEqual(projector.apply(self.transaction(), {}, {}), [])
        with self.assertRaises(ValueError):
            projector.apply(self.transaction(), {}, {})
        item = next(x for x in self.catalog._inbox["mail_list"] if x["id"] == self.mail_id)
        item["attach_flag"] = 2
        self.assertTrue(self.catalog.delete_source_eligible(self.mail_id))
        item["attach_flag"] = 0
        for change in ({"attach_flag": 1}, {"mail_template_id": 5},
                       {"attachment_list": [{"id": 1, "number": 1}]}):
            before = deepcopy(item)
            item.update(change)
            self.assertFalse(self.catalog.delete_source_eligible(self.mail_id))
            item.clear(); item.update(before)
        self.catalog._details[self.mail_id]["attachment_list"] = [{"id": 1, "number": 1}]
        self.assertFalse(self.catalog.delete_source_eligible(self.mail_id))

    def test_rpc_success_duplicate_and_cas_failure(self):
        case = self
        class Plan:
            _role_transactions_enabled = True
            _navigation_catalog = case.catalog
            _settings_store = case.store
            def _now(self):
                return 1800000000
            def _daily_sign_snapshot(self, now, settings, include_role_transactions=False):
                return None, [], {}, {}
            def _role_projection(self, now, settings, balances, sources):
                projector = mail.MailProjector({}, self._navigation_catalog)
                rows = [projector.apply(tx, balances, sources) for tx in settings["role_transactions"]]
                return {}, balances, sources, rows
            def _save_setting(self, kind, transaction, revision):
                self._settings_store.commit_role_transaction(transaction, expected_revision=revision)
        plan = Plan()
        connection = growth_fixture._GrowthConnection(plan, self.codec)
        def request(mail_id, index):
            body = self.codec.encode("p30_pb.cs_30006", {"id": mail_id})
            return mail.handle_mail_rpc(connection, ClientFrame(30006, index, 0, body, 8), 1800000000)
        frames = request(self.mail_id, 1)
        self.assertEqual([f.command for f in frames], [30007])
        self.assertEqual(self.codec.decode("p30_pb.sc_30007", frames[0].body), {"id_list": [self.mail_id]})
        for index, target in enumerate((self.mail_id, 0, 987654), 2):
            response = request(target, index)
            self.assertEqual(self.codec.decode("p30_pb.sc_30007", response[0].body), {})
        self.assertEqual(self.store.snapshot()["revision"], 1)

    def test_rpc_cas_failure_returns_empty_without_write(self):
        case = self
        class Plan:
            _role_transactions_enabled = True
            _navigation_catalog = case.catalog
            _settings_store = case.store
            def _daily_sign_snapshot(self, *args, **kwargs):
                return None, [], {}, {}
            def _role_projection(self, now, settings, balances, sources):
                projector = mail.MailProjector({}, self._navigation_catalog)
                return {}, balances, sources, [projector.apply(tx, balances, sources)
                                              for tx in settings["role_transactions"]]
            def _save_setting(self, *args):
                raise SettingsStoreError("revision-conflict")
        connection = growth_fixture._GrowthConnection(Plan(), self.codec)
        body = self.codec.encode("p30_pb.cs_30006", {"id": self.mail_id})
        response = mail.handle_mail_rpc(connection, ClientFrame(30006, 1, 0, body, 8), 1800000000)
        self.assertEqual(self.codec.decode("p30_pb.sc_30007", response[0].body), {})
        self.assertEqual(self.store.snapshot()["revision"], 0)


class SyntheticGmMailDeleteTests(unittest.TestCase):
    def test_empty_gm_mail_read_delete_and_cold_store(self):
        harness = gm_fixture.H08GmTests("runTest")
        harness.setUpClass()
        harness.setUp()
        self.addCleanup(harness.doCleanups)
        prepared, _ = harness._commit({"kind": "mail", "title": "Synthetic",
                                       "sender": "GM", "body": "Fixture",
                                       "expiryDays": 1, "attachments": []})
        mail_id = prepared["transaction"]["mail_id"]
        plan = harness.plan
        self.assertTrue(plan._navigation_catalog.with_gm(plan._settings_store.snapshot())
                        .delete_source_eligible(mail_id))
        plan._settings_store.commit_mail_read(mail_id)
        frame = harness._next_frame(30006, "p30_pb.cs_30006", {"id": mail_id})
        response = mail.handle_mail_rpc(harness.connection, frame, plan._now())
        self.assertEqual(harness.codec.decode("p30_pb.sc_30007", response[0].body),
                         {"id_list": [mail_id]})
        settings = plan._settings_store.snapshot()
        path = plan._settings_store._path
        plan._settings_store.close()
        plan._settings_store = harness._open_role_store(plan, path)
        self.assertEqual(plan._settings_store.snapshot(), settings)
        self.assertNotIn(mail_id, [row["id"] for row in plan._navigation_catalog
                         .with_gm(settings).render_inbox(settings)["mail_list"]])

