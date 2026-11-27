"""Static annual PC birthday mail for the pinned client/APC v5.0.5 rules.

The existing gm_mail event is both the mailbox row and the durable annual
credential.  It is written through the ordinary SQLite role transaction, so
delivery and its independent per-year operation id commit atomically.
"""
from __future__ import annotations

import re
from copy import copy

from v5_server.business import h09_birthday_rules as birthday_rules


TEMPLATE_ID = 6068
TITLE = "\u751f\u65e5\u5feb\u4e50\uff01\uff01\uff01\uff01"
SENDER = "\u5f25\u5f25\u5c14"
BODY = (
    "\u7ba1\u7406\u5458\uff0c\u7ec8\u4e8e\u53c8\u5230\u4e86\u8fd9\u4e2a\u65e5\u5b50\u3002"
    "\u867d\u8bf4\u4f60\u6574\u5929\u90fd\u5fd9\u8fd9\u5fd9\u90a3\u7684\uff0c\u4f46\u81f3\u5c11\u4eca\u5929\uff0c"
    "\u4f60\u8be5\u597d\u597d\u4f11\u606f\u4f11\u606f\uff01\u5428\u5428\u5428\u5428\u2026\u2026\u54c8\u554a~"
    "\u4e0d\u77e5\u4e0d\u89c9\u95f4\uff0c\u4f60\u90fd\u5df2\u7ecf\u6307\u6325\u5927\u5bb6\u8fd9\u4e48\u4e45\u5566\u3002"
    "\u4f60\u53bb\u5230\u4e86\u8bb8\u591a\u5730\u65b9\uff0c\u89e3\u51b3\u4e86\u8bb8\u591a\u5371\u673a\u3002"
    "\u7ed3\u8bc6\u4e86\u5f88\u591a\u65b0\u7684\u4f19\u4f34\uff0c\u4e0e\u5979\u4eec\u5efa\u7acb\u4e86\u7275\u7eca\uff0c"
    "\u90a3\u4e2a\u4e3a\u4e86\u4e3a\u4f60\u5e86\u751f\u800c\u5efa\u7acb\u7684\u795e\u79d8\u7ec4\u7ec7\u7684\u6210\u5458"
    "\u90fd\u5feb\u8d85\u8fc750\u4eba\u4e86\u3002\u542c\u8bf4\u4eca\u5e74\uff0c\u5979\u4eec\u7ed9\u4f60\u51c6\u5907\u4e86\u4e00\u4e2a"
    "\u4e0e\u4f17\u4e0d\u540c\u7684\u5927\u8ba1\u5212\uff0c\u4f60\u7edd\u5bf9\u60f3\u4e0d\u5230\uff01\u597d\u597d\u671f\u5f85\u5427\uff01"
    "\u5728\u8fd9\u91cc\uff0c\u5c31\u8ba9\u667a\u6167\u7684\u5f25\u5f25\u5c14\u5927\u4eba\u4ee3\u6240\u6709\u300cHBD\u300d"
    "\u7ec4\u7ec7\u7684\u6210\u5458\u5bf9\u4f60\u8bf4\u4e00\u58f0\u2014\u2014\u751f\u65e5\u5feb\u4e50\uff0c\u7ba1\u7406\u5458\uff01\uff01"
)
CURRENT_GIFT = (20027, 1)
MEMORIAL_STORY_BY_ITEM = {
    70001: 910201011,
    70003: 910202011,
    70005: 922031001,
    70008: 931011001,
}
_OPERATION_RE = re.compile(
    r"^bd6068ed-([0-9a-f]{4})-4b00-8000-([0-9a-f]{12})$",
)
_MAIL_EXPIRY_DAYS = 365


def operation_id_for_year(year: object) -> str:
    """Return a stable UUID-v4-shaped key reserved for the official mail."""
    if type(year) is not int or not 1 <= year <= 9999:
        raise ValueError("birthday-mail-year-invalid")
    return f"bd6068ed-{year:04x}-4b00-8000-{year:012x}"


def operation_year(operation_id: object) -> int | None:
    if type(operation_id) is not str:
        return None
    match = _OPERATION_RE.fullmatch(operation_id)
    if match is None:
        return None
    year = int(match.group(1), 16)
    if (not 1 <= year <= 9999 or match.group(2) != f"{year:012x}"
            or operation_id != operation_id_for_year(year)):
        return None
    return year


def is_official_birthday_transaction(transaction: object) -> bool:
    """Recognize new annual events and exact static mails already in old saves."""
    if type(transaction) is not dict or transaction.get("kind") != "gm_mail":
        return False
    year = operation_year(transaction.get("operation_id"))
    attachments = transaction.get("attachments")
    if (transaction.get("title") != TITLE
            or transaction.get("sender") != SENDER
            or transaction.get("body") != BODY
            or type(attachments) is not list):
        return False
    try:
        created_year = birthday_rules.local_date_from_timestamp(
            transaction.get("created_at"),
        ).year
    except ValueError:
        return False
    by_item = {}
    for row in attachments:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or type(row.get("id")) is not int or type(row.get("num")) is not int):
            return False
        if row["id"] in by_item or row["num"] != 1:
            return False
        by_item[row["id"]] = row["num"]
    if (by_item.get(CURRENT_GIFT[0]) != CURRENT_GIFT[1]
            or not set(by_item) <= {CURRENT_GIFT[0], *MEMORIAL_STORY_BY_ITEM}):
        return False
    if year is None:
        # Prior local saves can contain this exact static template in the
        # ordinary mailbox without the new annual operation key.
        return True
    # Eligibility can catch up the most recent birthday after New Year.  The
    # annual operation key names that birthday, while created_at names the
    # later delivery date.
    return (created_year - year in (0, 1)
            and transaction.get("expiry_days") == _MAIL_EXPIRY_DAYS)


def _seed_birthday(plan) -> dict:
    records = getattr(plan, "_provider_records", plan._seed["records"])
    return next((row["values"] for row in records if row["command"] == 12033),
                {"month": 0, "day": 0})


def _indexed_mail(store, row):
    from .h08_gm import gm_view_key
    key = gm_view_key({"kind": "gm_mail", "created_at": row["date"], "mail_id": row["id"]})
    return store.index_map("gm-view-order").get(key)


def restore_legacy_templates(catalog, store):
    """Retag old locally authored static mails in the read view of a saved catalog."""
    restored = None
    for position, row in enumerate(catalog._inbox["mail_list"]):
        if (row.get("mail_template_id") != 0 or row.get("title") != TITLE
                or not row.get("date") or not is_official_birthday_transaction(_indexed_mail(store, row))):
            continue
        if restored is None:
            restored = copy(catalog)
            restored._inbox = dict(catalog._inbox, mail_list=list(catalog._inbox["mail_list"]))
            restored._details = dict(catalog._details)
            restored._collect_details = dict(catalog._collect_details)
        mail_id = row["id"]
        restored._inbox["mail_list"][position] = dict(row, mail_template_id=TEMPLATE_ID)
        for details in (restored._details, restored._collect_details):
            details[mail_id] = dict(details[mail_id], mail_template_id=TEMPLATE_ID)
    return restored if restored is not None else catalog


def _has_mail_for_year(plan, settings: dict, year: int) -> bool:
    from v5_server.business.h08_gm import _existing_operation

    transactions = settings["role_transactions"]
    if _existing_operation(transactions, operation_id_for_year(year)) is not None:
        return True

    runtime = plan._sqlite_runtime
    for row in runtime.navigation_catalog._inbox["mail_list"]:
        if (row.get("mail_template_id") != TEMPLATE_ID or not row.get("date")
                or birthday_rules.local_date_from_timestamp(row["date"]).year != year):
            continue
        # A captured template or an old unkeyed GM mail belongs to its delivery
        # year. A catch-up with a durable key belongs to the named birthday.
        transaction = _indexed_mail(runtime.store, row)
        if transaction is None or operation_year(transaction.get("operation_id")) is None:
            return True
    return False


def _attachments_for_delivery(plan, settings: dict, now: int, catalog) -> list[dict]:
    _logical_day, _signed_days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    _own, balances, _sources, _rewards = plan._role_projection(
        now, settings, balances, sources,
    )
    active_unclaimed = set()
    for mail in catalog.render_inbox(settings, now=now)["mail_list"]:
        if mail.get("attach_flag") != 1:
            continue
        active_unclaimed.update(
            row["id"] for row in mail.get("attachment_list", [])
            if type(row) is dict and type(row.get("id")) is int
        )
    attachments = [{"id": CURRENT_GIFT[0], "num": CURRENT_GIFT[1]}]
    for item_id in sorted(MEMORIAL_STORY_BY_ITEM):
        if balances.get(item_id, 0) > 0 or item_id in active_unclaimed:
            continue
        attachments.append({"id": item_id, "num": 1})
    return attachments


def ensure_official_mail(plan, settings: dict | None, now: int, *,
                         birthday_state: dict | None = None) -> bool:
    """Attempt one eligible static delivery; expected storage failures are retryable."""
    from v5_server.business import h08_gm, h08_profile
    from v5_server.business.h07_settings_store import SettingsStoreError
    from v5_server.business.h07_account_snapshot import InitializationError

    try:
        if (type(now) is not int
                or getattr(plan, "_sqlite_runtime", None) is None
                or not getattr(plan, "_role_transactions_enabled", False)
                or getattr(plan, "_navigation_catalog", None) is None):
            return False
        if settings is None:
            settings = plan._settings_store.snapshot()
        if type(settings) is not dict:
            return False
        birthday = (birthday_state if type(birthday_state) is dict else
                    h08_profile.birthday_state_for_settings(
                        _seed_birthday(plan), settings, plan._sqlite_runtime,
                    ))
        if birthday["month"] == 0:
            return False
        today = birthday_rules.local_date_from_timestamp(now)
        eligible = birthday_rules.latest_eligible_birthday(
            birthday["month"], birthday["day"], today,
            first_set_on=birthday["first_set_on"],
            registered_on=None,
            last_set_on=birthday["latest_set_on"],
        )
        if eligible is None or _has_mail_for_year(plan, settings, eligible.year):
            return False
        catalog = plan._navigation_catalog.with_gm(settings)
        attachments = _attachments_for_delivery(plan, settings, now, catalog)
        operation_id = operation_id_for_year(eligible.year)
        prepared = h08_gm.prepare_send(plan, {
            "expectedRevision": settings["revision"],
            "operationId": operation_id,
            "payload": {
                "kind": "mail",
                "title": TITLE,
                "sender": SENDER,
                "body": BODY,
                "expiryDays": _MAIL_EXPIRY_DAYS,
                "attachments": attachments,
            },
        })
        receipt = h08_gm.commit_send(plan, prepared)
        return receipt.get("duplicate") is False
    except (h08_gm.GmError, SettingsStoreError, InitializationError,
            ValueError, TypeError, KeyError, IndexError):
        return False


def apply_claimed_story_unlocks(values: dict, plan, settings: dict) -> None:
    """Project claimed mementos as unread story entries without marking completion."""
    catalog = plan._navigation_catalog.with_gm(settings)
    official_ids = {
        item["id"] for item in catalog._inbox["mail_list"]
        if item.get("mail_template_id") == TEMPLATE_ID
    }
    if not official_ids:
        return
    claimed = catalog._claimed_attachment_ids(settings, candidates=official_ids)
    story_ids = set()
    for mail_id in claimed:
        detail = catalog.detail(mail_id)
        if type(detail) is not dict or detail.get("mail_template_id") != TEMPLATE_ID:
            continue
        for item in detail.get("attachment_list", []):
            if type(item) is dict and type(item.get("id")) is int:
                story_id = MEMORIAL_STORY_BY_ITEM.get(item["id"])
                if story_id is not None:
                    story_ids.add(story_id)
    plot_info = values.get(52001, {}).get("plot_info")
    if type(plot_info) is not list:
        return
    by_id = {row.get("id"): row for row in plot_info if type(row) is dict}
    for story_id in sorted(story_ids):
        if story_id not in by_id:
            plot_info.append({"id": story_id, "is_view": 0})
