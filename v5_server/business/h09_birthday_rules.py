"""Pure birthday calendar rules pinned to the fixed client and APC v5.0.5."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json


LOCAL_TIMEZONE_OFFSET_MINUTES = 480
MAX_BIRTHDAY_LOOKBACK_YEARS = 8
MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_UINT32_MAX = 0xFFFFFFFF
_LOCAL_TIMEZONE = timezone(timedelta(minutes=LOCAL_TIMEZONE_OFFSET_MINUTES))

RULES_DOCUMENT = {
    "format_version": 1,
    "protocol": {
        "request": {"command": 12030, "message": "p12_pb.cs_12030",
                    "fields": {"month": "uint32", "day": "uint32"}},
        "response": {"command": 12031, "message": "p12_pb.sc_12031",
                      "fields": {"result": "uint32"}},
        "initialization_push": {
            "command": 12033,
            "message": "p12_pb.sc_12033",
            "direction": "server_to_client",
            "fields": {"month": "uint32", "day": "uint32"},
            "unset_value": {"month": 0, "day": 0},
        },
        "absent_client_request": "p12_pb.cs_12032",
        "separate_profile_query": {
            "command": 32019,
            "message": "p32_pb.sc_32019",
            "birthday_field": "birthday",
        },
    },
    "birthday": {
        "representation": "yearless month/day",
        "month_range": [1, 12],
        "maximum_days_by_month": list(MONTH_DAYS),
        "february_29": "valid yearless setting; no occurrence in non-leap Gregorian years",
    },
    "local_calendar": {
        "timezone_offset_minutes": LOCAL_TIMEZONE_OFFSET_MINUTES,
        "timestamp_conversion": "explicit fixed UTC+8; independent of host local timezone",
        "birthday_day_boundary": "local calendar midnight; no daily-reset-hour shift",
    },
    "eligibility": {
        "eligible_from": "max(first_set_on or today, registered_on when known)",
        "current_year_setting": "a passed birthday in the year of last_set_on bypasses eligible_from",
        "catch_up": "return only the latest eligible birthday at or before today",
        "lookback_years": MAX_BIRTHDAY_LOOKBACK_YEARS,
        "year_key": "decimal birthday year string",
    },
    "persistence": {
        "transaction_kind": "profile_birthday",
        "ledger": "existing role_transactions replay history",
        "first_setting_date": "date of the first accepted birthday setting transaction",
        "latest_setting_date": "date of the latest accepted birthday setting transaction",
        "same_value_resend": "successful result without appending a transaction",
        "legacy_baseline": "preserve valid login sc_12033 month/day; unknown setting dates remain unknown",
        "missing_baseline": "month/day 0/0",
    },
    "source_pins": {
        "apc_v5_0_5_commit": "9702320e9e33bae80e06d411d55520b2bdec2584",
        "profile_rules_py_sha256": "4cc79ac0a85023e660321f3c68b491e16a1fe361e81f6a72af5e1b2f60b6fe5a",
        "fixed_client_schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "fixed_client_bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, ensure_ascii=True, separators=(",", ":"), sort_keys=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"birthday-rules-{code}")


def _calendar_date(value: object, label: str, *, optional: bool = False) -> date | None:
    if optional and value is None:
        return None
    if type(value) is not date:
        _fail(f"{label}-invalid")
    return value


def valid_birthday(month: object, day: object) -> bool:
    """Match APC v5.0.5's yearless month/day validator, including leap day."""
    return (type(month) is int and type(day) is int and 1 <= month <= 12
            and 1 <= day <= MONTH_DAYS[month - 1])


def birthday_on(year: object, month: object, day: object) -> date | None:
    """Build this year's occurrence, returning None for a non-leap Feb 29."""
    if type(year) is not int or not 1 <= year <= 9999:
        _fail("year-invalid")
    if not valid_birthday(month, day):
        _fail("birthday-invalid")
    try:
        return date(year, month, day)
    except ValueError:
        if month == 2 and day == 29:
            return None
        _fail("birthday-occurrence-invalid")


def local_date_from_timestamp(timestamp: object) -> date:
    """Convert an account clock timestamp using the local single-player UTC+8 zone."""
    if type(timestamp) is not int or not 1 <= timestamp <= _UINT32_MAX:
        _fail("timestamp-invalid")
    try:
        return datetime.fromtimestamp(timestamp, _LOCAL_TIMEZONE).date()
    except (OverflowError, OSError, ValueError):
        _fail("timestamp-invalid")


def latest_eligible_birthday(
    month: object,
    day: object,
    today: object,
    *,
    first_set_on: object = None,
    registered_on: object = None,
    last_set_on: object = None,
) -> date | None:
    """Select one latest due birthday, including a same-year setting catch-up."""
    if not valid_birthday(month, day):
        _fail("birthday-invalid")
    today = _calendar_date(today, "today")
    first_set_on = _calendar_date(first_set_on, "first-set-on", optional=True)
    registered_on = _calendar_date(registered_on, "registered-on", optional=True)
    last_set_on = _calendar_date(last_set_on, "last-set-on", optional=True)
    if any(value is not None and value > today
           for value in (first_set_on, registered_on, last_set_on)):
        _fail("calendar-state-future")

    eligible_from = first_set_on or today
    if registered_on is not None:
        eligible_from = max(eligible_from, registered_on)
    set_this_year = last_set_on is not None and last_set_on.year == today.year

    first_year = max(1, today.year - MAX_BIRTHDAY_LOOKBACK_YEARS)
    for year in range(today.year, first_year - 1, -1):
        occurrence = birthday_on(year, month, day)
        if occurrence is None or occurrence > today:
            continue
        if set_this_year and occurrence.year == today.year:
            return occurrence
        return occurrence if occurrence >= eligible_from else None
    return None


def birthday_year_key(year: object) -> str:
    """Return the stable per-year idempotency key used by the upstream ledger."""
    if type(year) is not int or not 1 <= year <= 9999:
        _fail("year-key-invalid")
    return str(year)


def _birthday_setting_transaction(transaction: object) -> tuple[int, int, int]:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "profile_birthday"
            or transaction.get("target_id") != 1
            or type(transaction.get("target_id")) is not int
            or transaction.get("items") != []
            or type(transaction.get("timestamp")) is not int
            or not 1 <= transaction["timestamp"] <= _UINT32_MAX
            or type(transaction.get("request")) is not dict
            or set(transaction["request"]) != {"month", "day"}):
        _fail("transaction-invalid")
    request = transaction["request"]
    if not valid_birthday(request.get("month"), request.get("day")):
        _fail("transaction-invalid")
    return request["month"], request["day"], transaction["timestamp"]


def birthday_setting_state_from_bounds(
    seed_value: object,
    first_transaction: object,
    latest_transaction: object,
) -> dict:
    """Resolve a birthday using the indexed first and latest matching facts."""
    if (type(seed_value) is not dict or set(seed_value) != {"month", "day"}
            or type(seed_value.get("month")) is not int
            or type(seed_value.get("day")) is not int):
        _fail("seed-invalid")
    month, day = seed_value["month"], seed_value["day"]
    if (month, day) != (0, 0) and not valid_birthday(month, day):
        _fail("seed-invalid")
    if (first_transaction is None) != (latest_transaction is None):
        _fail("history-index-invalid")

    first_timestamp = latest_timestamp = None
    if first_transaction is not None:
        _first_month, _first_day, first_timestamp = _birthday_setting_transaction(
            first_transaction,
        )
        month, day, latest_timestamp = _birthday_setting_transaction(
            latest_transaction,
        )
        if first_timestamp > latest_timestamp:
            _fail("transaction-time-invalid")

    return {
        "month": month,
        "day": day,
        "first_set_at": first_timestamp,
        "latest_set_at": latest_timestamp,
        "first_set_on": (local_date_from_timestamp(first_timestamp)
                          if first_timestamp is not None else None),
        "latest_set_on": (local_date_from_timestamp(latest_timestamp)
                          if latest_timestamp is not None else None),
    }


def birthday_setting_state(seed_value: object, transactions: object) -> dict:
    """Resolve the current birthday and setting dates from seed plus role history.

    Historical transaction timestamps are the durable first/latest setting
    anchors. A captured valid birthday without a corresponding local setting
    transaction remains intact with unknown setting dates.
    """
    if (type(seed_value) is not dict or set(seed_value) != {"month", "day"}
            or type(seed_value.get("month")) is not int
            or type(seed_value.get("day")) is not int):
        _fail("seed-invalid")
    month, day = seed_value["month"], seed_value["day"]
    if (month, day) != (0, 0) and not valid_birthday(month, day):
        _fail("seed-invalid")
    if type(transactions) in (list, tuple):
        rows = transactions
    else:
        _fail("history-invalid")

    first_timestamp = None
    latest_timestamp = None
    for transaction in rows:
        if type(transaction) is not dict or transaction.get("kind") != "profile_birthday":
            continue
        month, day, timestamp = _birthday_setting_transaction(transaction)
        if latest_timestamp is not None and timestamp < latest_timestamp:
            _fail("transaction-time-invalid")
        if first_timestamp is None:
            first_timestamp = timestamp
        latest_timestamp = timestamp

    return {
        "month": month,
        "day": day,
        "first_set_at": first_timestamp,
        "latest_set_at": latest_timestamp,
        "first_set_on": (local_date_from_timestamp(first_timestamp)
                          if first_timestamp is not None else None),
        "latest_set_on": (local_date_from_timestamp(latest_timestamp)
                          if latest_timestamp is not None else None),
    }
