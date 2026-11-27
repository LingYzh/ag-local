from datetime import date, datetime, timezone
import json
from pathlib import Path
import unittest

from v5_server.business import h09_birthday_rules as rules


class BirthdayRulesTests(unittest.TestCase):
    def test_protocol_and_rule_pins_are_minimal_and_stable(self):
        self.assertEqual(rules.RULES_DOCUMENT["protocol"]["request"]["command"], 12030)
        self.assertEqual(rules.RULES_DOCUMENT["protocol"]["request"]["fields"],
                         {"month": "uint32", "day": "uint32"})
        self.assertEqual(rules.RULES_DOCUMENT["protocol"]["response"]["command"], 12031)
        self.assertEqual(rules.RULES_DOCUMENT["birthday"]["maximum_days_by_month"],
                         [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])

    def test_fixed_client_push_and_separate_profile_birthday_contract(self):
        protocol = rules.RULES_DOCUMENT["protocol"]
        self.assertEqual(protocol["initialization_push"], {
            "command": 12033,
            "message": "p12_pb.sc_12033",
            "direction": "server_to_client",
            "fields": {"month": "uint32", "day": "uint32"},
            "unset_value": {"month": 0, "day": 0},
        })
        self.assertEqual(protocol["absent_client_request"], "p12_pb.cs_12032")
        self.assertEqual(protocol["separate_profile_query"], {
            "command": 32019,
            "message": "p32_pb.sc_32019",
            "birthday_field": "birthday",
        })

        schema_path = (Path(__file__).resolve().parents[2] / "v5_server" / "artifacts"
                       / "app307-resource321-static" / "schema.json")
        messages = json.loads(schema_path.read_bytes())["messages"]
        by_name = {message["name"]: message for message in messages}
        self.assertNotIn("p12_pb.cs_12032", by_name)
        push_fields = {field["name"]: field for field in by_name["p12_pb.sc_12033"]["fields"]}
        self.assertEqual({name: (field["type"], field["label"])
                          for name, field in push_fields.items()},
                         {"month": ("uint32", "required"), "day": ("uint32", "required")})
        profile = by_name["p32_pb.sc_32019"]
        birthday = next(field for field in profile["fields"] if field["name"] == "birthday")
        self.assertEqual(birthday["type"], "message")
        self.assertNotEqual(profile["name"], by_name["p12_pb.sc_12033"]["name"])

    def test_rules_contract_digest_is_stable(self):
        self.assertEqual(rules.RULES_SHA256,
                         "34202757c59b011bede9b6fd950363b8ce4e4ad56aaa11943eb2d22d66c0c4a1")

    def test_role_history_preserves_legacy_value_and_first_latest_setting_dates(self):
        legacy = rules.birthday_setting_state({"month": 6, "day": 10}, [])
        self.assertEqual((legacy["month"], legacy["day"]), (6, 10))
        self.assertIsNone(legacy["first_set_at"])
        self.assertIsNone(legacy["latest_set_at"])

        first = int(datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc).timestamp())
        latest = first + 1
        transactions = [
            {"kind": "profile_birthday", "target_id": 1, "items": [],
             "timestamp": first, "request": {"month": 2, "day": 29}},
            {"kind": "profile_sign", "target_id": 1, "items": [],
             "timestamp": latest, "request": {"sign": "ok"}},
            {"kind": "profile_birthday", "target_id": 1, "items": [],
             "timestamp": latest, "request": {"month": 7, "day": 2}},
        ]
        state = rules.birthday_setting_state({"month": 6, "day": 10}, transactions)
        self.assertEqual((state["month"], state["day"]), (7, 2))
        self.assertEqual(state["first_set_at"], first)
        self.assertEqual(state["latest_set_at"], latest)
        self.assertEqual(state["first_set_on"], date(2026, 11, 20))
        self.assertEqual(state["latest_set_on"], date(2026, 11, 20))

    def test_role_history_rejects_invalid_settings_and_time_reversal(self):
        base = {"kind": "profile_birthday", "target_id": 1, "items": [],
                "timestamp": 10, "request": {"month": 2, "day": 30}}
        with self.assertRaisesRegex(ValueError, "birthday-rules-transaction-invalid"):
            rules.birthday_setting_state({"month": 0, "day": 0}, [base])
        valid = dict(base, request={"month": 2, "day": 29})
        reversed_time = dict(valid, timestamp=9)
        with self.assertRaisesRegex(ValueError, "birthday-rules-transaction-time-invalid"):
            rules.birthday_setting_state({"month": 0, "day": 0}, [valid, reversed_time])

    def test_indexed_first_and_latest_facts_resolve_without_history(self):
        first_at = int(datetime(2025, 3, 1, 1, 0, tzinfo=timezone.utc).timestamp())
        latest_at = int(datetime(2026, 4, 2, 1, 0, tzinfo=timezone.utc).timestamp())
        first = {"kind": "profile_birthday", "target_id": 1, "items": [],
                 "timestamp": first_at, "request": {"month": 2, "day": 29}}
        latest = {"kind": "profile_birthday", "target_id": 1, "items": [],
                  "timestamp": latest_at, "request": {"month": 7, "day": 2}}

        state = rules.birthday_setting_state_from_bounds(
            {"month": 6, "day": 10}, first, latest,
        )
        self.assertEqual((state["month"], state["day"]), (7, 2))
        self.assertEqual(state["first_set_at"], first_at)
        self.assertEqual(state["latest_set_at"], latest_at)
        self.assertEqual(state["first_set_on"], date(2025, 3, 1))
        self.assertEqual(state["latest_set_on"], date(2026, 4, 2))

        legacy = rules.birthday_setting_state_from_bounds(
            {"month": 6, "day": 10}, None, None,
        )
        self.assertEqual((legacy["month"], legacy["day"]), (6, 10))
        self.assertIsNone(legacy["first_set_at"])
        self.assertIsNone(legacy["latest_set_at"])

    def test_indexed_birthday_bounds_reject_inconsistent_or_reversed_rows(self):
        first = {"kind": "profile_birthday", "target_id": 1, "items": [],
                 "timestamp": 10, "request": {"month": 2, "day": 29}}
        latest = dict(first, timestamp=9)
        with self.assertRaisesRegex(ValueError, "birthday-rules-history-index-invalid"):
            rules.birthday_setting_state_from_bounds({"month": 0, "day": 0}, first, None)
        with self.assertRaisesRegex(ValueError, "birthday-rules-transaction-time-invalid"):
            rules.birthday_setting_state_from_bounds({"month": 0, "day": 0}, first, latest)

    def test_validator_matches_tag_and_accepts_yearless_february_29(self):
        for month, day in ((1, 1), (2, 29), (12, 31)):
            with self.subTest(month=month, day=day):
                self.assertTrue(rules.valid_birthday(month, day))
        for month, day in ((0, 1), (13, 1), (1, 0), (2, 30), (4, 31),
                           (True, 1), (2, True), (2.0, 29)):
            with self.subTest(month=month, day=day):
                self.assertFalse(rules.valid_birthday(month, day))

    def test_birthday_occurrences_skip_non_leap_years_including_century_year(self):
        self.assertEqual(rules.birthday_on(2024, 2, 29), date(2024, 2, 29))
        self.assertIsNone(rules.birthday_on(2025, 2, 29))
        self.assertIsNone(rules.birthday_on(2100, 2, 29))
        self.assertEqual(rules.birthday_on(2104, 2, 29), date(2104, 2, 29))

    def test_local_date_uses_fixed_utc8_not_host_local_timezone(self):
        utc_timestamp = int(datetime(2026, 1, 1, 16, 0, tzinfo=timezone.utc).timestamp())
        self.assertEqual(rules.local_date_from_timestamp(utc_timestamp), date(2026, 1, 2))
        for bad_timestamp in (0, -1, True, 1.0, 0x100000000):
            with self.subTest(timestamp=bad_timestamp), self.assertRaisesRegex(
                ValueError, "birthday-rules-timestamp-invalid",
            ):
                rules.local_date_from_timestamp(bad_timestamp)

    def test_first_setting_after_this_years_birthday_allows_one_catch_up(self):
        today = date(2026, 11, 20)
        self.assertEqual(
            rules.latest_eligible_birthday(
                5, 20, today,
                first_set_on=today,
                registered_on=date(2026, 11, 15),
                last_set_on=today,
            ),
            date(2026, 5, 20),
        )
        self.assertIsNone(rules.latest_eligible_birthday(
            12, 20, today, first_set_on=today, last_set_on=today,
        ))

    def test_known_registration_and_first_setting_bound_eligibility(self):
        today = date(2026, 11, 20)
        self.assertEqual(
            rules.latest_eligible_birthday(
                5, 20, today,
                first_set_on=date(2025, 1, 1),
                registered_on=date(2025, 5, 20),
            ),
            date(2026, 5, 20),
        )
        self.assertIsNone(rules.latest_eligible_birthday(
            5, 20, today,
            first_set_on=date(2026, 6, 1),
            registered_on=date(2020, 1, 1),
        ))
        self.assertIsNone(rules.latest_eligible_birthday(
            5, 20, today,
            first_set_on=date(2020, 1, 1),
            registered_on=date(2026, 6, 1),
        ))

    def test_offline_catch_up_returns_only_the_most_recent_eligible_year(self):
        due = rules.latest_eligible_birthday(
            12, 31, date(2025, 1, 10),
            first_set_on=date(2022, 1, 1),
            registered_on=date(2021, 1, 1),
        )
        self.assertEqual(due, date(2024, 12, 31))
        self.assertEqual(rules.birthday_year_key(due.year), "2024")
        self.assertEqual(rules.birthday_year_key(due.year), rules.birthday_year_key(2024))

    def test_leap_day_catch_up_respects_local_due_date_and_setup_cutoff(self):
        self.assertEqual(
            rules.latest_eligible_birthday(
                2, 29, date(2025, 3, 1),
                first_set_on=date(2020, 1, 1),
                registered_on=date(2020, 1, 1),
            ),
            date(2024, 2, 29),
        )
        self.assertIsNone(rules.latest_eligible_birthday(
            2, 29, date(2025, 3, 1),
            first_set_on=date(2024, 3, 1),
            registered_on=date(2020, 1, 1),
        ))
        self.assertEqual(
            rules.latest_eligible_birthday(
                2, 29, date(2104, 2, 28),
                first_set_on=date(2090, 1, 1),
                registered_on=date(2090, 1, 1),
            ),
            date(2096, 2, 29),
        )

    def test_duplicate_year_keys_are_stable_and_strictly_typed(self):
        self.assertEqual(rules.birthday_year_key(2026), "2026")
        self.assertEqual(rules.birthday_year_key(2026), rules.birthday_year_key(2026))
        for year in (0, 10000, True, "2026"):
            with self.subTest(year=year), self.assertRaisesRegex(
                ValueError, "birthday-rules-year-key-invalid",
            ):
                rules.birthday_year_key(year)

    def test_invalid_calendar_state_fails_closed(self):
        cases = (
            ((2, 30, date(2026, 11, 20)), {}, "birthday-invalid"),
            ((5, 20, datetime(2026, 11, 20)), {}, "today-invalid"),
            ((5, 20, date(2026, 11, 20)), {"first_set_on": datetime(2020, 1, 1)},
             "first-set-on-invalid"),
            ((5, 20, date(2026, 11, 20)), {"last_set_on": date(2026, 11, 21)},
             "calendar-state-future"),
        )
        for args, kwargs, code in cases:
            with self.subTest(code=code), self.assertRaisesRegex(
                ValueError, f"birthday-rules-{code}",
            ):
                rules.latest_eligible_birthday(*args, **kwargs)


if __name__ == "__main__":
    unittest.main()
