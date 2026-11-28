"""Project the frozen, hash-bound set of ordinary mail attachment stacks."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.network.framing import server_window_end
from v5_server.business.h08_mail_catalog import (
    CATALOG_SHA256, ITEM_CONFIG_SHA256, PROVIDER_BY_ITEM,
)


_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_ITEM_CONFIG_SHA256 = ITEM_CONFIG_SHA256
_PROVIDER_BY_ITEM = PROVIDER_BY_ITEM
_MAIL_REWARD_IDS = frozenset(_PROVIDER_BY_ITEM)
TRANSACTION_KINDS = frozenset({"mail_attachment_claim", "mail_delete"})

DELETE_RULES_SHA256 = sha256(json.dumps({
    "kind": "mail_delete",
    "source_sha256": {
        "MailAction.lua": "861dd9556f234d30d70f3e30c38072df5ba3727c653cd804c175928d57b8f843",
        "MailData.lua": "a8bd7b23eec31236e1de51b0e48ec492f053c0c450eb631887dcdac06141dd84",
        "MailBoxView.lua": "24c6674c3e2e394a647720cd4480826cb7b7d344971efee6c56ef5425ab8b460",
    },
    "single_owned_read_only": True,
    "attachment_flags": [0, 2],
    "summary_and_detail_attachments_empty": True,
    "template_id": 0,
    "collection_excluded": True,
    "response_fields": ["id_list", "no_need_data"],
    "persistence": "format7-typed-ledger-tombstone",
}, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()

_RULES_DOCUMENT = {
    "format_version": 3,
    "transaction_kind": "mail_attachment_claim",
    "accepted_items": _PROVIDER_BY_ITEM,
    "max_distinct_items": 32,
    "claim_source": "immutable-navigation-catalog-summary",
    "date_rule": "mail-date<=claim-time<timeout-or-no-timeout",
    "item_config_sha256": _ITEM_CONFIG_SHA256,
    "catalog_sha256": CATALOG_SHA256,
    "accepted_item_policy": "Frozen non-expiring ItemCfg type 1 independent currency stacks from 15009; ordinary type 4/5/6/10 stacks from 17009, including unopened boxes; excludes owned instances, unlock assets, immediate use, expiry templates and derived counters",
}
RULES_SHA256 = sha256(json.dumps(
    _RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError(f"mail-attachment-{code}")


def _uint(value: object, maximum: int = _UINT32_MAX, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= maximum


def validate_mail_rewards(raw: object) -> list[dict]:
    """Validate source rewards and return canonical, sorted id/num pairs."""
    if type(raw) is not list or not 1 <= len(raw) <= 32:
        _fail("reward-list-invalid")
    normalized = []
    seen = set()
    for row in raw:
        if type(row) is not dict or set(row) != {"id", "number"}:
            _fail("reward-shape-invalid")
        item_id, number = row["id"], row["number"]
        if (not _uint(item_id, minimum=1) or item_id not in _PROVIDER_BY_ITEM
                or not _uint(number, minimum=1) or item_id in seen):
            _fail("reward-unsupported-or-duplicate")
        seen.add(item_id)
        normalized.append({"id": item_id, "num": number})
    return sorted(normalized, key=lambda item: item["id"])


def _summary(catalog, mail_id: int) -> dict | None:
    method = getattr(catalog, "attachment_claim_rule", None)
    if not callable(method):
        _fail("catalog-invalid")
    source = method(mail_id)
    if source is None:
        return None
    if type(source) is not dict:
        _fail("source-invalid")
    return deepcopy(source)


def _source_rewards(source: dict) -> list[dict]:
    try:
        return validate_mail_rewards(source.get("attachment_list"))
    except ValueError as error:
        raise ValueError(str(error)) from None


def _provider_has_item(values: dict, item_id: int, provider_id: int) -> bool:
    provider = values.get(provider_id)
    if type(provider) is not dict:
        return False
    field = "currency_list" if provider_id == 15009 else "material_list"
    rows = provider.get(field)
    if type(rows) is not list:
        return False
    matches = [row for row in rows if type(row) is dict and row.get("id") == item_id]
    if len(matches) > 1:
        _fail("provider-item-duplicate")
    if not matches:
        return True
    row = matches[0]
    if (set(row) not in ({"id", "num", "time_valid"}, {"id", "num"})
            or not _uint(row["id"], minimum=1)
            or not _uint(row["num"])
            or ("time_valid" in row and
                (type(row["time_valid"]) is not int or row["time_valid"] != 0))):
        _fail("provider-item-invalid")
    return True


class MailProjector:
    """Replay one-time mail claims against immutable catalog and seed providers."""

    def __init__(self, values: dict, catalog):
        if type(values) is not dict:
            _fail("provider-values-invalid")
        self._values = deepcopy(values)
        self._catalog = catalog
        self._claimed = set()
        self._deleted = set()

    def apply(self, transaction: dict, balances: dict, sources: dict) -> list[dict]:
        if type(transaction) is not dict or set(transaction) != {
            "kind", "target_id", "items", "timestamp",
        }:
            _fail("transaction-invalid")
        mail_id = transaction["target_id"]
        timestamp = transaction["timestamp"]
        if (type(transaction["kind"]) is not str
                or transaction["kind"] not in TRANSACTION_KINDS
                or not _uint(mail_id, _UINT64_MAX, minimum=1)
                or transaction["items"] != []
                or not _uint(timestamp, minimum=1)):
            _fail("transaction-invalid")
        if type(balances) is not dict or type(sources) is not dict:
            _fail("inventory-invalid")
        if transaction["kind"] == "mail_delete":
            if mail_id in self._deleted or not self._catalog.delete_source_eligible(mail_id):
                _fail("delete-source-invalid-or-duplicate")
            self._deleted.add(mail_id)
            return []
        if mail_id in self._claimed:
            _fail("already-claimed")

        source = _summary(self._catalog, mail_id)
        if source is None:
            _fail("source-missing")
        if source.get("attach_flag") != 1:
            _fail("source-not-claimable")
        if (not _uint(source.get("date"), minimum=1)
                or not _uint(source.get("timeout_timestamp"))
                or source["date"] > timestamp
                or (source["timeout_timestamp"] != 0
                    and timestamp >= source["timeout_timestamp"])):
            _fail("source-expired-or-not-yet-active")

        rewards = _source_rewards(source)
        next_balances, next_sources = dict(balances), dict(sources)
        for reward in rewards:
            item_id, amount = reward["id"], reward["num"]
            provider_id = _PROVIDER_BY_ITEM[item_id]
            if not _provider_has_item(self._values, item_id, provider_id):
                _fail("provider-missing")
            old_source = next_sources.get(item_id)
            if item_id in next_balances and old_source != provider_id:
                _fail("inventory-namespace-conflict")
            if item_id not in next_balances and old_source not in (None, provider_id):
                _fail("inventory-namespace-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current):
                _fail("inventory-value-invalid")
            if current > _UINT32_MAX - amount:
                _fail("inventory-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = provider_id

        # Commit in-memory effects only after every source/provider/balance passed.
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._claimed.add(mail_id)
        return rewards


def allowed_mail_targets(catalog) -> set[int]:
    """Return catalog mail ids that have an attachable, supported reward rule."""
    mail_ids = getattr(catalog, "allowed_mail_ids", None)
    if type(mail_ids) not in (set, frozenset):
        _fail("catalog-invalid")
    result = set()
    for mail_id in mail_ids:
        if not _uint(mail_id, _UINT64_MAX, minimum=1):
            continue
        source = _summary(catalog, mail_id)
        if source is None or source.get("attach_flag") != 1:
            continue
        try:
            _source_rewards(source)
        except ValueError:
            continue
        result.add(mail_id)
    return result


def allowed_mail_delete_targets(catalog) -> set[int]:
    return {mail_id for mail_id in catalog.allowed_mail_ids
            if catalog.delete_source_eligible(mail_id)}


def _handle_delete(connection, frame, now):
    plan = connection._plan
    request = connection._decode_owned_rpc(
        frame, "p30_pb.cs_30006", "mail-delete-payload-invalid", {"id"},
    )
    def reply(ids, setting=None):
        return connection._encode_owned_rpc_reply(
            frame, 30007, "p30_pb.sc_30007", "mail_deleted" if ids else "mail_delete_rejected",
            setting=setting, response_values={"id_list": ids, "no_need_data": []},
        )
    mail_id = request.get("id")
    if not _uint(mail_id, _UINT64_MAX, minimum=1) or not _uint(now, minimum=1):
        return reply([])
    try:
        settings = plan._settings_store.snapshot()
        catalog = plan._navigation_catalog.with_gm(settings)
        if (not catalog.delete_source_eligible(mail_id)
                or mail_id in catalog.deleted_mail_ids(settings)
                or mail_id not in catalog._read_ids(settings)
                or settings["mail_collection"].get(str(mail_id), {}).get("collected") is True):
            return reply([])
        transaction = {"kind": "mail_delete", "target_id": mail_id,
                       "items": [], "timestamp": now}
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, _balances, _sources, rows = plan._role_projection(
            now, candidate, balances, sources,
        )
        if len(rows) != len(candidate["role_transactions"]) or rows[-1] != []:
            return reply([])
        # Evaluate all resulting views before the sole compare-and-swap commit.
        catalog.render_summary(candidate, now=now)
        catalog.render_inbox(candidate, now=now)
        catalog.render_collection(candidate)
        return reply([mail_id], ("role_transaction", (transaction, settings["revision"])))
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (ValueError, InitializationError, SettingsStoreError)):
            return reply([])
        raise


def _inventory_push(changed, balances, sources):
    normal = []
    for item_id in sorted(changed):
        if sources.get(item_id) not in (15009, 17009):
            _fail("inventory-namespace-invalid")
        normal.append({"id": item_id, "num": balances[item_id]})
    return (17023, "p17_pb.sc_17023", {"normal_items": normal})


def _active_source(source: dict, timestamp: int) -> bool:
    return (
        _uint(source.get("date"), minimum=1)
        and _uint(source.get("timeout_timestamp"))
        and source["date"] <= timestamp
        and (source["timeout_timestamp"] == 0
             or timestamp < source["timeout_timestamp"])
    )


def _aggregate_rewards(rows: list[list[dict]]) -> list[dict]:
    totals = {}
    for rewards in rows:
        for reward in rewards:
            item_id, amount = reward["id"], reward["num"]
            current = totals.get(item_id, 0)
            if not _uint(amount, minimum=1) or current > _UINT32_MAX - amount:
                _fail("batch-reward-overflow")
            totals[item_id] = current + amount
    return [{"id": item_id, "num": totals[item_id]} for item_id in sorted(totals)]


def _handle_batch_mail(connection, frame, now: int, catalog, settings, transactions):
    """Project every currently claimable catalog mail as one atomic ledger batch."""
    if type(transactions) is list:
        claimed = {
            row["target_id"] for row in transactions
            if type(row) is dict and row.get("kind") == "mail_attachment_claim"
            and _uint(row.get("target_id"), _UINT64_MAX, minimum=1)
        }
    else:
        claimed = catalog._claimed_attachment_ids(settings)
    try:
        eligible = allowed_mail_targets(catalog)
    except ValueError:
        return _reply(connection, frame, {"result": 2})

    selected = []
    for mail_id in sorted(eligible):
        if mail_id in claimed:
            continue
        source = _summary(catalog, mail_id)
        if source is None or source.get("attach_flag") != 1 or not _active_source(source, now):
            continue
        selected.append((mail_id, _source_rewards(source)))

    if not selected:
        return _reply(connection, frame, {
            "result": 0, "attachment_list": [], "success_mail_ids": [],
        }, event="mail_attachment_batch_empty")

    new_transactions = [
        {"kind": "mail_attachment_claim", "target_id": mail_id,
         "items": [], "timestamp": now}
        for mail_id, _rewards in selected
    ]
    candidate = deepcopy(settings)
    candidate["role_transactions"].extend(new_transactions)
    plan = connection._plan
    _day, _days, initial, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    _own, before, _before_sources, _before_rewards = plan._role_projection(
        now, settings, initial, sources,
    )
    _own, after, after_sources, row_rewards = plan._role_projection(
        now, candidate, initial, sources,
    )
    projected = row_rewards[-len(new_transactions):]
    if len(projected) != len(selected) or any(
        actual != expected
        for actual, (_mail_id, expected) in zip(projected, selected)
    ):
        return _reply(connection, frame, {"result": 2})

    rewards = _aggregate_rewards(projected)
    changed = {
        item_id for item_id in set(before) | set(after)
        if before.get(item_id, 0) != after.get(item_id, 0)
    }
    notifications = [_inventory_push(changed, after, after_sources)] if changed else []
    response_values = {
        "result": 0,
        "attachment_list": rewards,
        "success_mail_ids": [mail_id for mail_id, _rewards in selected],
    }
    return _reply(
        connection, frame, response_values, notifications=notifications,
        setting=("role_transactions", (new_transactions, settings["revision"])),
        event="mail_attachment_batch_claimed",
    )


def _reply(connection, frame, values, *, notifications=None, setting=None, event="mail_attachment_rejected"):
    from v5_server.business.h06_session import SessionEvent
    from v5_server.network.codec import CodecError

    pushes = [] if notifications is None else notifications
    if type(pushes) is not list or len(pushes) > 8:
        connection._reject(frame.command, "mail-attachment-notifications-invalid")
    server_index = connection._next_server_index
    if server_index + len(pushes) > server_window_end(connection._last_ack):
        connection._reject(frame.command, "server-index-exhausted")
    try:
        prepared = []
        for offset, (command, message, body_values) in enumerate(pushes):
            encoded = connection._plan._codec.encode(message, body_values)
            prepared.append(connection._server_frame(command, encoded, server_index + offset, index=0))
        response_body = connection._plan._codec.encode("p30_pb.sc_30005", values)
    except CodecError:
        connection._reject(frame.command, "mail-attachment-response-invalid")
    response = connection._server_frame(
        30005, response_body, server_index + len(prepared), index=frame.index,
    )
    if setting is not None:
        kind, args = setting
        try:
            connection._plan._save_setting(kind, *args)
        except Exception as error:
            from v5_server.business.h07_account_snapshot import InitializationError
            from v5_server.business.h07_settings_store import SettingsStoreError
            if not isinstance(error, (InitializationError, SettingsStoreError)):
                raise
            return _reply(
                connection, frame, {"result": 2}, event="mail_attachment_rejected",
            )
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    connection._highest_server_index = response.server_index
    connection._next_server_index = response.server_index + 1
    connection._events.append(SessionEvent("initialization", frame.command, event))
    return (*prepared, response)


def handle_mail_rpc(connection, frame, now=None):
    """Handle only one observed single-mail attachment claim request (30004)."""
    if getattr(frame, "command", None) not in (30004, 30006):
        return None
    plan = connection._plan
    if (not getattr(plan, "_role_transactions_enabled", False)
            or getattr(plan, "_navigation_catalog", None) is None
            or getattr(plan, "_settings_store", None) is None):
        return None
    if now is None:
        now = plan._now()
    if frame.command == 30006:
        return _handle_delete(connection, frame, now)
    request = connection._decode_owned_rpc(
        frame, "p30_pb.cs_30004", "mail-attachment-payload-invalid", {"id"},
    )
    mail_id = request.get("id")
    if not _uint(mail_id, _UINT64_MAX) or not _uint(now, minimum=1):
        return _reply(connection, frame, {"result": 2})
    try:
        settings = plan._settings_store.snapshot()
        transactions = settings.get("role_transactions")
        if type(transactions) is not list:
            if type(transactions).__module__ != "v5_server.business.h09_history":
                return _reply(connection, frame, {"result": 2})
            from v5_server.business.h09_history import HistoryView
            if not isinstance(transactions, HistoryView):
                return _reply(connection, frame, {"result": 2})
        with_gm = getattr(plan._navigation_catalog, "with_gm", None)
        catalog = with_gm(settings) if callable(with_gm) else plan._navigation_catalog
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (ValueError, InitializationError, SettingsStoreError)):
            return _reply(connection, frame, {"result": 2})
        raise
    if mail_id == 0:
        try:
            from v5_server.business.h07_account_snapshot import InitializationError
            from v5_server.business.h07_settings_store import SettingsStoreError
            seed = getattr(plan, "_seed", None)
            records = seed.get("records") if type(seed) is dict else None
            if type(records) is not list:
                return _reply(connection, frame, {"result": 2})
            return _handle_batch_mail(connection, frame, now, catalog, settings, transactions)
        except Exception as error:
            from v5_server.business.h07_account_snapshot import InitializationError
            from v5_server.business.h07_settings_store import SettingsStoreError
            if isinstance(error, (ValueError, InitializationError, SettingsStoreError)):
                return _reply(connection, frame, {"result": 2})
            raise
    try:
        source = _summary(catalog, mail_id)
    except ValueError:
        return _reply(connection, frame, {"result": 2})
    if source is None:
        return _reply(connection, frame, {"result": 2})

    try:
        claimed = (any(type(row) is dict and row.get("kind") == "mail_attachment_claim"
                       and row.get("target_id") == mail_id for row in transactions)
                   if type(transactions) is list else mail_id in catalog._claimed_attachment_ids(settings))
        if source.get("attach_flag") == 2 or claimed:
            return _reply(connection, frame, {
                "result": 0, "success_mail_ids": [mail_id],
            }, event="mail_attachment_duplicate")
        if source.get("attach_flag") != 1:
            return _reply(connection, frame, {"result": 2})

        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        seed = getattr(plan, "_seed", None)
        records = seed.get("records") if type(seed) is dict else None
        if type(records) is not list:
            return _reply(connection, frame, {"result": 2})
        values = {row["command"]: deepcopy(row["values"]) for row in records
                  if type(row) is dict and type(row.get("command")) is int
                  and type(row.get("values")) is dict}
        _day, _days, initial, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        _own, before, before_sources, _before_rewards = plan._role_projection(
            now, settings, initial, sources,
        )
        transaction = {
            "kind": "mail_attachment_claim", "target_id": mail_id,
            "items": [], "timestamp": now,
        }
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        _own, after, after_sources, row_rewards = plan._role_projection(
            now, candidate, initial, sources,
        )
        rewards = validate_mail_rewards(source.get("attachment_list"))
        if not row_rewards or row_rewards[-1] != rewards:
            return _reply(connection, frame, {"result": 2})
        changed = {item_id for item_id in set(before) | set(after)
                   if before.get(item_id, 0) != after.get(item_id, 0)}
        notifications = []
        if changed:
            notifications.append(_inventory_push(changed, after, after_sources))
        from v5_server.business.h09_birthday_mail import (
            MEMORIAL_STORY_BY_ITEM, TEMPLATE_ID, apply_claimed_story_unlocks,
        )
        memorial_claim = (
            source.get("mail_template_id") == TEMPLATE_ID
            and any(row.get("id") in MEMORIAL_STORY_BY_ITEM
                    for row in source.get("attachment_list", [])
                    if type(row) is dict)
        )
        if memorial_claim and type(values.get(52001)) is dict:
            if plan._progression_catalog is not None:
                plan._progression_catalog.apply_overlays(values, candidate)
            apply_claimed_story_unlocks(values, plan, candidate)
            notifications.append((52001, "p52_pb.sc_52001", values[52001]))
        response_values = {
            "result": 0,
            "attachment_list": [{"id": row["id"], "num": row["num"]} for row in rewards],
            "success_mail_ids": [mail_id],
        }
        return _reply(
            connection, frame, response_values, notifications=notifications,
            setting=("role_transaction", (transaction, settings["revision"])),
            event="mail_attachment_claimed",
        )
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (ValueError, InitializationError, SettingsStoreError)):
            return _reply(connection, frame, {"result": 2})
        raise


__all__ = [
    "RULES_SHA256", "TRANSACTION_KINDS", "MailProjector", "allowed_mail_targets",
    "handle_mail_rpc", "validate_mail_rewards",
]
