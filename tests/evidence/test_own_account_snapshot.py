import unittest
from datetime import datetime, timezone

from tools.evidence.own_account_snapshot import SnapshotInputError, build_snapshot


CAPTURE_SHA = "a" * 64
SCHEMA_SHA = "b" * 64
MARKER_TIMESTAMP = int(datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc).timestamp())
VERIFY_TIMESTAMP = 316800
ANCHOR_DELTA = VERIFY_TIMESTAMP - 345600


def row(
    direction, ordinal, command, message, values, *, index=None, server_index=None,
    timestamp_ns=None, flow="synthetic-flow",
):
    result = {
        "direction": direction,
        "ordinal": ordinal,
        "command": command,
        "index": index if index is not None else 0,
        "message": message,
        "values": values,
        "timestamp_ns": (
            (7_500_000_000 if direction == "client_to_server" else ordinal * 1_000_000_000)
            if timestamp_ns is None else timestamp_ns
        ),
        "wire_sha256": "c" * 64,
        "flow": flow,
    }
    if direction == "server_to_client":
        result["server_index"] = server_index if server_index is not None else 0
    else:
        result["ack"] = 0
    return result


def baseline_rows():
    return [
        row("server_to_client", 0, 10043, "p10_pb.sc_10043", {"auth": "synthetic-secret-marker"}),
        row("server_to_client", 1, 17009, "p17_pb.sc_17009", {"material_list": [{"id": 7, "num": 40}]}),
        row("server_to_client", 2, 15009, "p15_pb.sc_15009", {"currency_list": [{"id": 8, "num": 50}]}),
        row("server_to_client", 3, 53001, "p53_pb.sc_53001", {
            "achievement_list": [{"id": 9, "progress": 1, "achieve_time": 2, "complete_flag": 0}],
            "story_line": [],
        }),
        row("server_to_client", 4, 11013, "p11_pb.sc_11013", {"year": 2026, "month": 10, "day": 17, "sign_list": [16, 11]}),
        row("server_to_client", 5, 11015, "p11_pb.sc_11015", {"activity_id": 4400101, "sign_count": 4, "last_sign_time": 123}),
        row("server_to_client", 6, 34023, "p34_pb.sc_34023", {"is_sign": 0}),
        row("server_to_client", 7, 10201, "p10_pb.sc_10201", {
            "initialized": True,
            "timestamp": MARKER_TIMESTAMP,
            "verify_timestamp": VERIFY_TIMESTAMP,
        }),
    ]


class OwnAccountSnapshotTests(unittest.TestCase):
    def test_absolute_inventory_patch_no_reward_double_count_and_provenance(self):
        rows = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=22),
            row("server_to_client", 8, 17023, "p17_pb.sc_17023", {
                "normal_items": [{"id": 7, "num": 12}],
                "reward_list": [{"id": 7, "num": 999}],
            }),
            row("server_to_client", 9, 11011, "p11_pb.sc_11011", {"result": 0}, index=22),
            row("server_to_client", 10, 34025, "p34_pb.sc_34025", {"result": 0, "is_sign": 0, "reward_list": [{"id": 8, "num": 999}]}),
        ]
        result = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)
        before = result["before_claim"]["state"]
        after = result["after_observed_updates"]["state"]
        self.assertEqual(before["materials"][7]["num"], 40)
        self.assertEqual(after["materials"][7]["num"], 12)
        self.assertEqual(after["currencies"][8]["num"], 50)
        self.assertEqual(after["daily_sign"]["sign_list"], [16, 11, 17])
        self.assertEqual(after["monthly_card"]["is_sign"], 1)
        self.assertEqual(result["source"], {"capture_sha256": CAPTURE_SHA, "schema_sha256": SCHEMA_SHA})
        self.assertEqual(result["before_claim"]["records"][0]["source_ordinal"], 1)
        self.assertEqual(result["before_claim"]["records"][0]["source_timestamp_ns"], 1_000_000_000)
        self.assertEqual(result["before_claim"]["records"][0]["source_wire_sha256"], "c" * 64)
        self.assertEqual(result["before_claim"]["records"][0]["index"], 0)
        self.assertEqual(result["before_claim"]["records"][0]["server_index"], 0)
        self.assertIsNone(result["before_claim"]["records"][0]["ack"])
        self.assertNotIn("synthetic-secret-marker", repr(result))
        self.assertEqual(result, build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA))

    def test_achievement_patch_preserves_unreceived_optional_field(self):
        rows = baseline_rows() + [
            row("server_to_client", 8, 53003, "p53_pb.sc_53003", {
                "achievement_progress": [{"id": 9, "progress": 5, "achieve_time": 6}],
            }),
        ]
        state = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]["state"]
        self.assertEqual(state["achievements"][9], {"id": 9, "progress": 5, "achieve_time": 6, "complete_flag": 0})

    def test_unknown_ids_and_other_updates_are_explicitly_retained(self):
        rows = baseline_rows() + [
            row("server_to_client", 8, 17023, "p17_pb.sc_17023", {"normal_items": [{"id": 77, "num": 3}]}),
            row("server_to_client", 9, 53003, "p53_pb.sc_53003", {"achievement_progress": [{"id": 77, "progress": 1, "achieve_time": 2}]}),
            row("server_to_client", 10, 27013, "p27_pb.sc_27013", {"opaque": True}),
            row("server_to_client", 11, 77777, "p77_pb.sc_77777", {"opaque": True}),
        ]
        updates = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]
        reasons = {item.get("reason") for item in updates["unresolved"]}
        self.assertIn("id_not_present_or_ambiguous_in_initial_materials_and_currencies", reasons)
        self.assertIn("id_not_present_in_initial_achievement_list", reasons)
        self.assertEqual(updates["ephemeral"][0]["source_command"], 27013)
        self.assertEqual(updates["unresolved"][-1]["record"]["message"], "p77_pb.sc_77777")

    def test_nonempty_non_normal_17023_fields_are_unresolved(self):
        rows = baseline_rows() + [
            row("server_to_client", 8, 17023, "p17_pb.sc_17023", {
                "normal_items": [],
                "equip_list": [{"id": 12}],
                "back_home_list": [1],
                "weapon_list": [{"id": 13}],
                "rand_item": {"id": 14},
            }),
        ]
        unresolved = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]["unresolved"]
        fields = {item["field"] for item in unresolved if item["kind"] == "inventory_update_field"}
        self.assertEqual(fields, {"equip_list", "back_home_list", "weapon_list", "rand_item"})

    def test_auth_commands_10038_and_10039_are_excluded(self):
        rows = baseline_rows()
        for item in rows:
            item["ordinal"] += 2
        rows.insert(0, row("server_to_client", 0, 10038, "p10_pb.sc_10038", {"opaque": "x"}))
        rows.insert(1, row("server_to_client", 1, 10039, "p10_pb.sc_10039", {"opaque": "x"}))
        records = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["before_claim"]["records"]
        commands = {item["command"] for item in records}
        self.assertNotIn(10038, commands)
        self.assertNotIn(10039, commands)
        self.assertNotIn(10043, commands)

    def test_weekly_sign_recovers_count_and_refresh_time(self):
        rows = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 4400101}, index=23),
            row("server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=23),
        ]
        updates = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]
        expected_fresh_time = int(datetime(2026, 10, 17, 5, 0, tzinfo=timezone.utc).timestamp()) + ANCHOR_DELTA
        self.assertEqual(updates["state"]["weekly_sign"]["sign_count"], 5)
        self.assertEqual(updates["state"]["weekly_sign"]["last_sign_time"], expected_fresh_time)
        self.assertEqual(updates["completeness"], "observed_updates_recovered")
        self.assertEqual(updates["pending_transactions"], [])
        self.assertEqual(updates["resolved_transactions"][0]["classification"], "resolved")
        self.assertEqual(updates["resolved_transactions"][0]["resolution"]["kind"], "weekly_sign_recovery")

    def test_nonzero_sign_response_does_not_apply_sign_state(self):
        rows = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=24),
            row("server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 1}, index=24),
        ]
        updates = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]
        self.assertEqual(updates["state"]["daily_sign"]["sign_list"], [16, 11])
        self.assertIn("unsuccessful_response", {x["reason"] for x in updates["unresolved"]})

    def test_daily_sign_does_not_duplicate_an_existing_logical_day(self):
        rows = baseline_rows()
        rows[4]["values"]["sign_list"].append(17)
        rows.extend([
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=31),
            row("server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=31),
        ])
        updates = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]
        self.assertEqual(updates["state"]["daily_sign"]["sign_list"], [16, 11, 17])
        self.assertIn("daily_sign_logical_day_already_present", {item["reason"] for item in updates["unresolved"]})
        self.assertEqual(updates["resolved_transactions"], [])
        self.assertEqual(len(updates["pending_transactions"]), 1)

    def test_unanswered_sign_request_stays_unresolved_and_pending(self):
        rows = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=32),
        ]
        updates = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]
        self.assertIn("request_without_response", {item["reason"] for item in updates["unresolved"]})
        self.assertEqual(len(updates["pending_transactions"]), 1)
        self.assertEqual(updates["resolved_transactions"], [])

    def test_duplicate_request_or_response_index_never_applies_sign_twice(self):
        duplicate_requests = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=33),
            row("client_to_server", 2, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=33),
            row("server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=33),
        ]
        request_updates = build_snapshot(
            duplicate_requests, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA
        )["after_observed_updates"]
        self.assertEqual(request_updates["state"]["daily_sign"]["sign_list"], [16, 11])
        self.assertIn("request_response_correlation_not_unique", {item["reason"] for item in request_updates["unresolved"]})

        duplicate_responses = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=34),
            row("server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=34),
            row("server_to_client", 9, 11011, "p11_pb.sc_11011", {"result": 0}, index=34),
        ]
        response_updates = build_snapshot(
            duplicate_responses, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA
        )["after_observed_updates"]
        self.assertEqual(response_updates["state"]["daily_sign"]["sign_list"], [16, 11])
        self.assertEqual(response_updates["resolved_transactions"], [])
        self.assertEqual(len(response_updates["pending_transactions"]), 1)

    def test_sign_response_must_share_initial_flow_and_fit_safe_time_window(self):
        mismatched_flow = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=35),
            row("server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=35, flow="other-flow"),
        ]
        flow_updates = build_snapshot(
            mismatched_flow, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA
        )["after_observed_updates"]
        self.assertEqual(flow_updates["state"]["daily_sign"]["sign_list"], [16, 11])
        self.assertIn("sign_request_response_not_in_initial_marker_flow", {item["reason"] for item in flow_updates["unresolved"]})

        too_late = baseline_rows() + [
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=36),
            row(
                "server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=36,
                timestamp_ns=7_000_000_000 + 301_000_000_000,
            ),
        ]
        time_updates = build_snapshot(
            too_late, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA
        )["after_observed_updates"]
        self.assertEqual(time_updates["state"]["daily_sign"]["sign_list"], [16, 11])
        self.assertIn("sign_response_outside_processing_time_window", {item["reason"] for item in time_updates["unresolved"]})

    def test_daily_sign_rejects_refresh_boundary_and_year_month_mismatch(self):
        refresh_boundary = int(datetime(2026, 10, 17, 5, 0, tzinfo=timezone.utc).timestamp())
        server_boundary = refresh_boundary + ANCHOR_DELTA
        near_boundary = baseline_rows()
        near_boundary[-1]["values"]["timestamp"] = server_boundary - 150
        near_boundary.extend([
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=37),
            row(
                "server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=37,
                timestamp_ns=7_000_000_000 + 31_000_000_000,
            ),
        ])
        boundary_updates = build_snapshot(
            near_boundary, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA
        )["after_observed_updates"]
        self.assertEqual(boundary_updates["state"]["daily_sign"]["sign_list"], [16, 11])
        self.assertIn("sign_response_near_daily_refresh_boundary", {item["reason"] for item in boundary_updates["unresolved"]})

        month_boundary = int(datetime(2026, 11, 1, 5, 0, tzinfo=timezone.utc).timestamp())
        month_server_boundary = month_boundary + ANCHOR_DELTA
        mismatched_month = baseline_rows()
        mismatched_month[4]["values"].update({"year": 2026, "month": 10, "day": 31})
        mismatched_month[-1]["values"]["timestamp"] = month_server_boundary - 1
        mismatched_month.extend([
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=38),
            row(
                "server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=38,
                timestamp_ns=7_000_000_000 + 181_000_000_000,
            ),
        ])
        month_updates = build_snapshot(
            mismatched_month, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA
        )["after_observed_updates"]
        self.assertEqual(month_updates["state"]["daily_sign"]["sign_list"], [16, 11])
        mismatch = next(item for item in month_updates["unresolved"] if item["kind"] == "sign_transaction")
        self.assertEqual(mismatch["reason"], "initial_daily_sign_year_month_does_not_match_logical_day")

    def test_daily_sign_can_cross_day_and_month_when_initial_month_matches(self):
        day_boundary = int(datetime(2026, 10, 17, 5, 0, tzinfo=timezone.utc).timestamp())
        day_server_boundary = day_boundary + ANCHOR_DELTA
        next_day = baseline_rows()
        next_day[-1]["values"]["timestamp"] = day_server_boundary - 1
        next_day.extend([
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=39),
            row(
                "server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=39,
                timestamp_ns=7_000_000_000 + 181_000_000_000,
            ),
        ])
        day_updates = build_snapshot(next_day, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]
        self.assertEqual(day_updates["state"]["daily_sign"]["sign_list"], [16, 11, 17])

        month_boundary = int(datetime(2026, 11, 1, 5, 0, tzinfo=timezone.utc).timestamp())
        month_server_boundary = month_boundary + ANCHOR_DELTA
        next_month = baseline_rows()
        next_month[4]["values"].update({"year": 2026, "month": 11, "day": 1, "sign_list": [31]})
        next_month[-1]["values"]["timestamp"] = month_server_boundary - 1
        next_month.extend([
            row("client_to_server", 1, 11010, "p11_pb.cs_11010", {"activity_id": 3}, index=40),
            row(
                "server_to_client", 8, 11011, "p11_pb.sc_11011", {"result": 0}, index=40,
                timestamp_ns=7_000_000_000 + 181_000_000_000,
            ),
        ])
        month_updates = build_snapshot(next_month, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)["after_observed_updates"]
        self.assertEqual(month_updates["state"]["daily_sign"]["sign_list"], [31, 1])

    def test_rejects_missing_or_duplicate_initial_marker_and_baseline(self):
        rows = baseline_rows()
        with self.assertRaises(SnapshotInputError):
            build_snapshot(rows[:-1], capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)
        with self.assertRaises(SnapshotInputError):
            build_snapshot(rows + [row("server_to_client", 8, 10201, "p10_pb.sc_10201", {})], capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)
        rows[-1]["ordinal"] = 10
        with self.assertRaises(SnapshotInputError):
            build_snapshot(rows + [row("server_to_client", 8, 17009, "p17_pb.sc_17009", {"material_list": []})], capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)

    def test_rejects_bad_hash_and_ambiguous_inventory_match(self):
        with self.assertRaises(SnapshotInputError):
            build_snapshot(baseline_rows(), capture_sha256="not-a-hash", schema_sha256=SCHEMA_SHA)
        rows = baseline_rows()
        rows[2]["values"]["currency_list"].append({"id": 7, "num": 4})
        rows.append(row("server_to_client", 8, 17023, "p17_pb.sc_17023", {"normal_items": [{"id": 7, "num": 3}]}))
        result = build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)
        self.assertIn("id_not_present_or_ambiguous_in_initial_materials_and_currencies", {x["reason"] for x in result["after_observed_updates"]["unresolved"]})

    def test_rejects_unbounded_row_iterable(self):
        def unbounded_rows():
            while True:
                yield row("server_to_client", 0, 10043, "p10_pb.sc_10043", {})

        with self.assertRaises(SnapshotInputError):
            build_snapshot(unbounded_rows(), capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)

    def test_rejects_excessive_value_depth_and_aggregate_text(self):
        too_deep = "leaf"
        for _ in range(34):
            too_deep = [too_deep]
        rows = baseline_rows()
        rows[1]["values"]["extra"] = too_deep
        with self.assertRaises(SnapshotInputError):
            build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)

        rows = baseline_rows()
        large = "x" * (8 * 1024 * 1024)
        rows[1]["values"]["a"] = large
        rows[1]["values"]["b"] = large
        rows[1]["values"]["c"] = "x"
        with self.assertRaises(SnapshotInputError):
            build_snapshot(rows, capture_sha256=CAPTURE_SHA, schema_sha256=SCHEMA_SHA)


if __name__ == "__main__":
    unittest.main()

