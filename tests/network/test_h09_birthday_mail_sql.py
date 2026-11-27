"""Static annual birthday mail on disposable, authenticated SQLite accounts."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from collections import Counter
from copy import copy
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
NETWORK_TESTS = ROOT / "tests" / "network"
for directory in (ROOT, NETWORK_TESTS):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import test_h09_birthday_initialization_login as birthday_fixture
from v5_server.business import h08_gm
from v5_server.business.h07_initialization import InitializationError
from v5_server.business import h09_birthday_mail as birthday_mail
from v5_server.network.framing import ClientFrame


NOW = int(datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc).timestamp())


class BirthdayMailSqlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fixtures = []

    def fixture(self, *, current_core=True, now=NOW, output_dir=None):
        namespace = birthday_fixture._core_factory_namespace(
            Path(self.temp.name) if output_dir is None else Path(output_dir),
            now, seizure_enabled=current_core,
        )
        self.addCleanup(
            setattr, namespace["auth"], "NOW", namespace["previous_auth_now"],
        )
        fixture = birthday_fixture._ModernSqlFixture(namespace, skip=False)
        self.fixtures.append(fixture)
        self.addCleanup(fixture.close)
        return fixture

    @staticmethod
    def gm_mail_rows(fixture):
        store = fixture.plan._sqlite_runtime.store
        indexed = store.index_map("gm-view-order").page(limit=100, reverse=False)
        return [
            row for _key, row in indexed
            if type(row) is dict and row.get("kind") == "gm_mail"
        ]

    @staticmethod
    def official_rows(fixture):
        return [
            row for row in BirthdayMailSqlTests.gm_mail_rows(fixture)
            if birthday_mail.is_official_birthday_transaction(row)
        ]

    @staticmethod
    def inbox_mail(fixture, mail_id):
        settings = fixture.plan._settings_store.snapshot()
        catalog = fixture.plan._navigation_catalog.with_gm(settings)
        mail = next(
            row for row in catalog.render_inbox(settings, now=fixture.plan._now())["mail_list"]
            if row["id"] == mail_id
        )
        return mail, catalog.detail(mail_id)

    @staticmethod
    def send_fixture_mail(fixture, operation_id, item_id):
        settings = fixture.plan._settings_store.snapshot()
        prepared = h08_gm.prepare_send(fixture.plan, {
            "expectedRevision": settings["revision"],
            "operationId": operation_id,
            "payload": {
                "kind": "mail",
                "title": "fixture",
                "sender": "fixture",
                "body": "controlled SQLite fixture mail",
                "expiryDays": 30,
                "attachments": [{"id": item_id, "num": 1}],
            },
        })
        return h08_gm.commit_send(fixture.plan, prepared)["id"]

    @staticmethod
    def send_legacy_static_birthday_mail(fixture):
        settings = fixture.plan._settings_store.snapshot()
        prepared = h08_gm.prepare_send(fixture.plan, {
            "expectedRevision": settings["revision"],
            "operationId": str(uuid.uuid4()),
            "payload": {
                "kind": "mail",
                "title": birthday_mail.TITLE,
                "sender": birthday_mail.SENDER,
                "body": birthday_mail.BODY,
                "expiryDays": 30,
                "attachments": [
                    {"id": 20027, "num": 1},
                    {"id": 70005, "num": 1},
                ],
            },
        })
        return h08_gm.commit_send(fixture.plan, prepared)["id"]

    def test_new_sqlite_repeats_cold_open_and_cross_year_are_idempotent(self):
        fixture = self.fixture(current_core=True)
        fixture.open()
        self.assertEqual(self.official_rows(fixture), [])

        response, frames, _request = fixture.call(12030, {"month": 11, "day": 20})
        self.assertEqual(response, {"result": 0})
        setting_summaries = [frame for frame in frames if frame.command == 30001]
        self.assertEqual(len(setting_summaries), 1)
        self.assertEqual([frame.command for frame in frames], [12031, 30001])
        self.assertEqual(frames[1].server_index, frames[0].server_index + 1)
        summary = fixture.plan._codec.decode("p30_pb.sc_30001", setting_summaries[0].body)
        self.assertGreaterEqual(summary["total_number"], 1)
        first = self.official_rows(fixture)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["operation_id"], birthday_mail.operation_id_for_year(2026))
        mail, detail = self.inbox_mail(fixture, first[0]["mail_id"])
        self.assertEqual(mail["mail_template_id"], 6068)
        self.assertEqual(detail["mail_template_id"], 6068)
        self.assertEqual(mail["title"], birthday_mail.TITLE)
        self.assertEqual(detail["sender"], birthday_mail.SENDER)
        self.assertEqual(detail["content_list"][0]["text"], birthday_mail.BODY)
        self.assertEqual(
            mail["attachment_list"],
            [{"id": item_id, "number": 1} for item_id in (20027, 70001, 70003, 70005, 70008)],
        )

        repeated, _frames, _request = fixture.call(12030, {"month": 11, "day": 20})
        self.assertEqual(repeated, {"result": 0})
        fixture.reconnect()
        self.assertEqual(len(self.official_rows(fixture)), 1)
        fixture.cold()
        self.assertEqual(len(self.official_rows(fixture)), 1)

        fixture.auth.NOW = int(datetime(2027, 11, 20, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture.cold()
        delivered = self.official_rows(fixture)
        self.assertEqual(len(delivered), 2)
        self.assertEqual(
            {row["operation_id"] for row in delivered},
            {birthday_mail.operation_id_for_year(2026), birthday_mail.operation_id_for_year(2027)},
        )
        login_summaries = [frame for frame in fixture.init_frames if frame.command == 30001]
        self.assertGreaterEqual(len(login_summaries), 2)
        latest_summary = fixture.plan._codec.decode(
            "p30_pb.sc_30001", login_summaries[-1].body,
        )
        self.assertGreaterEqual(latest_summary["total_number"], 1)
        fixture.cold()
        self.assertEqual(len(self.official_rows(fixture)), 2)

    def test_previous_year_catch_up_is_classified_and_does_not_suppress_current_year(self):
        before_birthday = int(datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture = self.fixture(now=before_birthday)
        fixture.open()
        response, frames, _request = fixture.call(12030, {"month": 12, "day": 31})
        self.assertEqual(response, {"result": 0})
        self.assertEqual([frame.command for frame in frames], [12031])
        self.assertEqual(self.official_rows(fixture), [])

        fixture.auth.NOW = int(datetime(2027, 1, 15, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture.cold()
        previous_year_rows = self.official_rows(fixture)
        self.assertEqual(len(previous_year_rows), 1)
        previous_year = previous_year_rows[0]
        self.assertEqual(birthday_mail.operation_year(previous_year["operation_id"]), 2026)
        self.assertEqual(
            birthday_mail.birthday_rules.local_date_from_timestamp(
                previous_year["created_at"],
            ).year,
            2027,
        )
        mail_id = previous_year["mail_id"]
        mail, detail = self.inbox_mail(fixture, mail_id)
        self.assertEqual(mail["mail_template_id"], 6068)
        self.assertEqual(detail["mail_template_id"], 6068)
        claim, claim_frames, _request = fixture.call(30004, {"id": mail_id})
        self.assertEqual(claim["result"], 0)
        story_push = next(frame for frame in claim_frames if frame.command == 52001)
        unlocked = fixture.plan._codec.decode("p52_pb.sc_52001", story_push.body)["plot_info"]
        story_ids = set(birthday_mail.MEMORIAL_STORY_BY_ITEM.values())
        self.assertTrue(story_ids.issubset(
            {row["id"] for row in unlocked if row.get("is_view") == 0}
        ))
        claim_count = sum(
            row.get("kind") == "mail_attachment_claim" and row.get("target_id") == mail_id
            for row in fixture.plan._settings_store.snapshot()["role_transactions"]
        )
        self.assertEqual(claim_count, 1)

        fixture.cold()
        self.assertEqual(len(self.official_rows(fixture)), 1)
        fixture.auth.NOW = int(datetime(2027, 12, 31, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture.cold()
        annual_rows = self.official_rows(fixture)
        self.assertEqual(len(annual_rows), 2)
        self.assertEqual(
            {birthday_mail.operation_year(row["operation_id"]) for row in annual_rows},
            {2026, 2027},
        )
        current_year = next(
            row for row in annual_rows
            if birthday_mail.operation_year(row["operation_id"]) == 2027
        )
        self.assertEqual(
            birthday_mail.birthday_rules.local_date_from_timestamp(
                current_year["created_at"],
            ).year,
            2027,
        )
        current_mail, current_detail = self.inbox_mail(fixture, current_year["mail_id"])
        self.assertEqual(current_mail["mail_template_id"], 6068)
        self.assertEqual(current_detail["mail_template_id"], 6068)
        self.assertEqual(current_mail["attachment_list"], [{"id": 20027, "number": 1}])
        claim, _frames, _request = fixture.call(30004, {"id": current_year["mail_id"]})
        self.assertEqual(claim["result"], 0)
        fixture.cold()
        self.assertEqual(len(self.official_rows(fixture)), 2)
        provider = next(frame for frame in fixture.init_frames if frame.command == 52001)
        plot = fixture.plan._codec.decode("p52_pb.sc_52001", provider.body)["plot_info"]
        story_counts = Counter(row["id"] for row in plot if row.get("is_view") == 0)
        self.assertEqual({story_id: story_counts[story_id] for story_id in story_ids},
                         {story_id: 1 for story_id in story_ids})

    def test_legacy_mail_without_annual_key_uses_delivery_date_year(self):
        before_birthday = int(datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture = self.fixture(current_core=False, now=before_birthday)
        fixture.open()
        legacy_mail_id = self.send_legacy_static_birthday_mail(fixture)
        response, _frames, _request = fixture.call(12030, {"month": 12, "day": 31})
        self.assertEqual(response, {"result": 0})

        fixture.auth.NOW = int(datetime(2027, 1, 15, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture.cold()
        rows = self.official_rows(fixture)
        self.assertEqual([row["mail_id"] for row in rows], [legacy_mail_id])
        self.assertIsNone(birthday_mail.operation_year(rows[0]["operation_id"]))
        self.assertEqual(
            birthday_mail.birthday_rules.local_date_from_timestamp(
                rows[0]["created_at"],
            ).year,
            2026,
        )
        legacy_summary, legacy_detail = self.inbox_mail(fixture, legacy_mail_id)
        self.assertEqual(legacy_summary["mail_template_id"], 6068)
        self.assertEqual(legacy_detail["mail_template_id"], 6068)
        claim, claim_frames, _request = fixture.call(30004, {"id": legacy_mail_id})
        self.assertEqual(claim["result"], 0)
        self.assertTrue(any(frame.command == 52001 for frame in claim_frames))

        fixture.auth.NOW = int(datetime(2027, 12, 31, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture.cold()
        rows = self.official_rows(fixture)
        self.assertEqual(len(rows), 2)
        current_year = next(
            row for row in rows
            if birthday_mail.operation_year(row["operation_id"]) == 2027
        )
        mail, detail = self.inbox_mail(fixture, current_year["mail_id"])
        self.assertEqual(mail["mail_template_id"], 6068)
        self.assertEqual(detail["mail_template_id"], 6068)
        attachments = {row["id"] for row in mail["attachment_list"]}
        self.assertNotIn(70005, attachments)
        self.assertTrue({20027, 70001, 70003, 70008}.issubset(attachments))
        claim, claim_frames, _request = fixture.call(30004, {"id": current_year["mail_id"]})
        self.assertEqual(claim["result"], 0)
        story_push = next(frame for frame in claim_frames if frame.command == 52001)
        plot = fixture.plan._codec.decode("p52_pb.sc_52001", story_push.body)["plot_info"]
        unlocked = {row["id"] for row in plot if row.get("is_view") == 0}
        self.assertEqual(unlocked, set(birthday_mail.MEMORIAL_STORY_BY_ITEM.values()))
        fixture.cold()
        self.assertEqual(len(self.official_rows(fixture)), 2)

    def test_mail_attempt_is_limited_to_successful_login_and_birthday_setting(self):
        fixture = self.fixture()
        records = list(fixture.plan._provider_records)
        position = next(index for index, row in enumerate(records)
                        if row["command"] == 12033)
        records[position] = dict(records[position], values={"month": 11, "day": 20})
        fixture.plan._provider_records = tuple(records)

        with patch.object(birthday_mail, "ensure_official_mail",
                          wraps=birthday_mail.ensure_official_mail) as ensure:
            frames = fixture.open()
            self.assertEqual(ensure.call_count, 1)
            self.assertEqual(frames[-1].command, 30001)
            indexes = [frame.server_index for frame in frames]
            self.assertEqual(indexes, list(range(indexes[0], indexes[0] + len(indexes))))
            ensure.reset_mock()

            pool = next(row["values"]["draw_info_list"] for row in fixture.plan._seed["records"]
                        if row["command"] == 16015)[0]
            response, _frames, _request = fixture.call(16012, {"id": pool["id"]})
            self.assertEqual(response["result"], 0)
            self.assertEqual(ensure.call_count, 0)
            invalid, _frames, _request = fixture.call(12030, {"month": 2, "day": 30})
            self.assertEqual(invalid["result"], 2)
            self.assertEqual(ensure.call_count, 0)

        failed_output = Path(self.temp.name) / "failed-login"
        failed_output.mkdir()
        failed = self.fixture(output_dir=failed_output)
        records = list(failed.plan._provider_records)
        position = next(index for index, row in enumerate(records)
                        if row["command"] == 12033)
        records[position] = dict(records[position], values={"month": 11, "day": 20})
        failed.plan._provider_records = tuple(records)
        failed.game, failed.broker = failed.auth.authenticate(failed.plan, failed.session)
        with patch.object(birthday_mail, "ensure_official_mail",
                          wraps=birthday_mail.ensure_official_mail) as ensure:
            with self.assertRaises(InitializationError):
                failed.game.handle(ClientFrame(10200, 0, 1, b"", 8))
            self.assertEqual(ensure.call_count, 0)
        self.assertEqual(self.official_rows(failed), [])

    def test_existing_sqlite_skips_owned_and_pending_mementos_and_unlocks_after_claim(self):
        # V12 is the older account baseline; the test persists it into the
        # current SQLite store and reopens that same save after delivery.
        fixture = self.fixture(current_core=False)
        fixture.open()
        pending_mail = self.send_fixture_mail(fixture, str(uuid.uuid4()), 70001)
        owned_mail = self.send_fixture_mail(fixture, str(uuid.uuid4()), 70003)
        claim, _frames, _request = fixture.call(30004, {"id": owned_mail})
        self.assertEqual(claim["result"], 0)
        self.assertEqual(claim["success_mail_ids"], [owned_mail])

        response, _frames, _request = fixture.call(12030, {"month": 11, "day": 20})
        self.assertEqual(response, {"result": 0})
        official = self.official_rows(fixture)
        self.assertEqual(len(official), 1)
        mail_id = official[0]["mail_id"]
        mail, _detail = self.inbox_mail(fixture, mail_id)
        attachment_ids = {row["id"] for row in mail["attachment_list"]}
        self.assertNotIn(70001, attachment_ids)  # active, unclaimed email
        self.assertNotIn(70003, attachment_ids)  # already claimed into inventory
        self.assertTrue({20027, 70005, 70008}.issubset(attachment_ids))
        self.assertIn(pending_mail, {
            row["id"] for row in fixture.plan._navigation_catalog.with_gm(
                fixture.plan._settings_store.snapshot(),
            ).render_inbox(fixture.plan._settings_store.snapshot(), now=fixture.plan._now())["mail_list"]
        })

        claim, claim_frames, _request = fixture.call(30004, {"id": mail_id})
        self.assertEqual(claim["result"], 0)
        self.assertEqual(claim["success_mail_ids"], [mail_id])
        story_pushes = [frame for frame in claim_frames if frame.command == 52001]
        self.assertEqual(len(story_pushes), 1)
        immediate_plot = fixture.plan._codec.decode(
            "p52_pb.sc_52001", story_pushes[0].body,
        )["plot_info"]
        self.assertTrue({922031001, 931011001}.issubset(
            {row["id"] for row in immediate_plot if row.get("is_view") == 0}
        ))
        after_claim = fixture.plan._settings_store.snapshot()
        claim_count = sum(
            row.get("kind") == "mail_attachment_claim"
            and row.get("target_id") == mail_id
            for row in after_claim["role_transactions"]
        )
        self.assertEqual(claim_count, 1)
        balance_after_claim = fixture.plan._daily_sign_snapshot(
            fixture.plan._now(), after_claim, include_role_transactions=False,
        )[2]
        _own, balance_after_claim, _sources, _rewards = fixture.plan._role_projection(
            fixture.plan._now(), after_claim,
            balance_after_claim,
            fixture.plan._daily_sign_snapshot(
                fixture.plan._now(), after_claim, include_role_transactions=False,
            )[3],
        )
        self.assertEqual(balance_after_claim[20027], 1)
        self.assertEqual(balance_after_claim[70005], 1)
        self.assertEqual(balance_after_claim[70008], 1)

        repeated_claim, _frames, _request = fixture.call(30004, {"id": mail_id})
        self.assertEqual(repeated_claim["result"], 0)
        self.assertEqual(fixture.plan._settings_store.snapshot()["revision"],
                         after_claim["revision"])
        fixture.cold()
        providers = [row for row in fixture.init_frames if row.command == 52001]
        self.assertEqual(len(providers), 1)
        plot = fixture.plan._codec.decode("p52_pb.sc_52001", providers[0].body)["plot_info"]
        unlocked = {row["id"] for row in plot if row.get("is_view") == 0}
        self.assertTrue({922031001, 931011001}.issubset(unlocked))
        reopened = fixture.plan._settings_store.snapshot()
        self.assertEqual(
            sum(row.get("kind") == "mail_attachment_claim" and row.get("target_id") == mail_id
                for row in reopened["role_transactions"]),
            1,
        )
        self.assertNotIn(922031001, reopened["story_completions"])

    def test_sqlite_transaction_failure_leaves_annual_key_retryable(self):
        fixture = self.fixture(current_core=True)
        fixture.open()
        connection = fixture.plan._sqlite_runtime.store._conn
        connection.execute(
            "CREATE TRIGGER birthday_mail_fault BEFORE INSERT ON journal_records "
            "WHEN NEW.kind='gm_mail' BEGIN SELECT RAISE(ABORT,'birthday-mail-fault'); END"
        )
        before = fixture.plan._settings_store.snapshot()
        before_birthday_count = sum(
            row.get("kind") == "profile_birthday" for row in before["role_transactions"]
        )
        response, _frames, _request = fixture.call(12030, {"month": 11, "day": 20})
        self.assertEqual(response, {"result": 0})
        failed = fixture.plan._settings_store.snapshot()
        self.assertEqual(failed["revision"], before["revision"] + 1)
        self.assertEqual(
            sum(row.get("kind") == "profile_birthday" for row in failed["role_transactions"]),
            before_birthday_count + 1,
        )
        self.assertEqual(self.official_rows(fixture), [])

        connection.execute("DROP TRIGGER birthday_mail_fault")
        response, _frames, _request = fixture.call(12030, {"month": 11, "day": 20})
        self.assertEqual(response, {"result": 0})
        delivered = self.official_rows(fixture)
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0]["operation_id"], birthday_mail.operation_id_for_year(2026))
        fixture.cold()
        self.assertEqual(len(self.official_rows(fixture)), 1)

    def test_old_sqlite_static_mail_without_annual_key_suppresses_same_year_duplicate(self):
        fixture = self.fixture(current_core=False)
        fixture.open()
        # The previous writer stored both summary and detail with template 0.
        with patch.object(birthday_mail, "is_official_birthday_transaction", return_value=False):
            legacy_mail_id = self.send_legacy_static_birthday_mail(fixture)
        legacy_mail, detail = self.inbox_mail(fixture, legacy_mail_id)
        self.assertEqual((legacy_mail["mail_template_id"], detail["mail_template_id"]), (0, 0))
        fixture.cold()
        legacy_mail, detail = self.inbox_mail(fixture, legacy_mail_id)
        self.assertEqual(legacy_mail["mail_template_id"], 6068)
        self.assertEqual(detail["mail_template_id"], 6068)

        response, frames, _request = fixture.call(12030, {"month": 11, "day": 20})
        self.assertEqual(response, {"result": 0})
        state = fixture.plan._settings_store.snapshot()
        self.assertIsNone(h08_gm._existing_operation(
            state["role_transactions"], birthday_mail.operation_id_for_year(2026),
        ))
        official = self.official_rows(fixture)
        self.assertEqual([row["mail_id"] for row in official], [legacy_mail_id])
        self.assertNotIn(30001, [row.command for row in frames])

        claim, claim_frames, _request = fixture.call(30004, {"id": legacy_mail_id})
        self.assertEqual(claim["success_mail_ids"], [legacy_mail_id])
        story_pushes = [frame for frame in claim_frames if frame.command == 52001]
        self.assertEqual(len(story_pushes), 1)
        immediate_plot = fixture.plan._codec.decode(
            "p52_pb.sc_52001", story_pushes[0].body,
        )["plot_info"]
        self.assertIn(922031001, {row["id"] for row in immediate_plot if row.get("is_view") == 0})
        fixture.cold()
        provider = next(row for row in fixture.init_frames if row.command == 52001)
        plot = fixture.plan._codec.decode("p52_pb.sc_52001", provider.body)["plot_info"]
        self.assertIn(922031001, {row["id"] for row in plot if row.get("is_view") == 0})

    def test_captured_birthday_mail_supplies_delivery_year_without_local_gm_fact(self):
        fixture = self.fixture(current_core=False)
        runtime = fixture.plan._sqlite_runtime
        settings = fixture.plan._settings_store.snapshot()
        # A template in the imported mailbox predates local GM operations.
        captured = copy(runtime.navigation_catalog)
        captured._inbox = {"mail_list": [
            {"id": 13, "mail_template_id": 6068, "date": NOW},
        ]}
        with patch.object(runtime, "navigation_catalog", captured):
            self.assertTrue(birthday_mail._has_mail_for_year(fixture.plan, settings, 2026))
            self.assertFalse(birthday_mail._has_mail_for_year(fixture.plan, settings, 2027))

    def test_february_29_skips_non_leap_years_and_sends_on_next_occurrence(self):
        fixture = self.fixture(current_core=True)
        fixture.open()
        response, _frames, _request = fixture.call(12030, {"month": 2, "day": 29})
        self.assertEqual(response, {"result": 0})
        self.assertEqual(self.official_rows(fixture), [])

        fixture.auth.NOW = int(datetime(2027, 2, 28, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture.cold()
        self.assertEqual(self.official_rows(fixture), [])

        fixture.auth.NOW = int(datetime(2028, 2, 29, 12, 0, tzinfo=timezone.utc).timestamp())
        fixture.cold()
        delivered = self.official_rows(fixture)
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0]["operation_id"], birthday_mail.operation_id_for_year(2028))


if __name__ == "__main__":
    unittest.main()
