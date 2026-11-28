"""Atomic local product orders over the durable role transaction ledger."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import re
import uuid

from v5_server.business import h08_recharge_rewards_rules as rules

_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_ORDER_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z", re.ASCII)
_REQUEST_FIELDS = {"order_id", "product_id", "product_name", "listed_price_fen",
                   "currency", "product_kind", "coupon_item_id", "coupon_discount_fen",
                   "final_price_fen", "limit", "receipt_revision"}
RULES_SHA256 = sha256(json.dumps(
    {"catalog": rules.offline_products(),
     "semantics": "offline-free-listed-price-no-recharge;coupon-unlocks-priced-sku;atomic-role-marker-v1"},
    sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


class LocalOrderError(RuntimeError):
    """A bounded business error suitable for the owned GM control surface."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _fail(code: str) -> None:
    raise LocalOrderError("order-" + code)


def _store(plan):
    store = getattr(plan, "_settings_store", None)
    if (store is None or getattr(plan, "_role_transactions_enabled", False) is not True
            or getattr(store, "runtime", None) is None):
        _fail("not-ready")
    return store


def _order_id(value):
    if type(value) is not str or not _ORDER_ID_RE.fullmatch(value):
        _fail("invalid-request")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        _fail("invalid-request")
    if parsed.version != 4 or str(parsed) != value:
        _fail("invalid-request")
    return value


def _request(value):
    if type(value) is not dict or set(value) - {"orderId", "productId", "expectedRevision"}:
        _fail("invalid-request")
    order_id = _order_id(value.get("orderId"))
    product_id = value.get("productId")
    if type(product_id) is not int or not 1 <= product_id <= _UINT32_MAX:
        _fail("invalid-request")
    expected = value.get("expectedRevision")
    if "expectedRevision" in value and (type(expected) is not int or not 0 <= expected <= _UINT64_MAX):
        _fail("invalid-request")
    return order_id, product_id, expected


def _canonical_items(rows):
    if type(rows) not in (tuple, list):
        _fail("projection-invalid")
    totals = {}
    for row in rows:
        if type(row) in (tuple, list) and len(row) == 2:
            item_id, amount = row
        elif type(row) is dict and set(row) == {"id", "num"}:
            item_id, amount = row["id"], row["num"]
        else:
            _fail("projection-invalid")
        if (type(item_id) is not int or not 1 <= item_id <= _UINT32_MAX
                or type(amount) is not int or not 1 <= amount <= _UINT32_MAX
                or totals.get(item_id, 0) > _UINT32_MAX - amount):
            _fail("projection-invalid")
        totals[item_id] = totals.get(item_id, 0) + amount
    return [{"id": item_id, "num": amount} for item_id, amount in sorted(totals.items())]


def _active_coupon(plan, now, balances=None):
    runtime = getattr(plan, "_sqlite_runtime", None)
    projectors = runtime.role_state.get("gear_projectors", {}) if runtime is not None else {}
    from v5_server.business import h08_item_use
    projector = projectors.get(h08_item_use.REPLAY_KEY)
    timed_count, expiry = 0, None
    if isinstance(projector, h08_item_use.Projector):
        active = [row for row in h08_item_use.active_material_rows(projector, now)
                  if row["id"] == 41721]
        timed_count = sum(row["num"] for row in active)
        expiry = min((row["time_valid"] for row in active), default=None)
    if timed_count:
        return {"available": True, "itemId": 41721, "expiresAt": expiry, "count": timed_count}
    if balances is None:
        balances = runtime.role_state.get("balances", {}) if runtime is not None else {}
    permanent_count = balances.get(41720, 0)
    if permanent_count:
        return {"available": True, "itemId": 41720, "expiresAt": None, "count": permanent_count}
    return {"available": False, "itemId": 41720, "expiresAt": None, "count": 0}


def catalog(plan):
    store = _store(plan)
    settings = store.snapshot()
    now = plan._now()
    coupon = _active_coupon(plan, now)
    limits = store.backend.index_map("local-order-limits")
    from v5_server.business import h07_passport
    passport = store.runtime.role_state.get("passport_projector")
    if passport is None:
        values = {row["command"]: row["values"] for row in plan._seed["records"]}
        passport = h07_passport.PassportProjector(values)
    default_track_open = passport.enabled
    products = []
    for product in rules.offline_products():
        if (default_track_open and product["kind"] == "passport"
                and product["product_id"] not in rules.DEEP_PASS_PRODUCTS
                and product["product_id"] not in rules.UPGRADE_PASS_PRODUCTS):
            continue
        limit = product.get("limit", 0)
        purchased = limits.get(product["product_id"], 0)
        products.append({
            "productId": product["product_id"],
            "name": product["name"],
            "listedPriceFen": product["listed_price_fen"],
            "currency": product["currency"],
            "kind": product["kind"],
            "grants": _canonical_items(product.get("items", ())),
            "couponDiscountFen": product.get("coupon_discount_fen", 0),
            "limit": limit,
            "purchased": purchased,
            "remaining": None if not limit else max(0, limit - purchased),
        })
    return {"revision": settings["revision"], "products": products, "coupon": coupon}


def _receipt_key(order_id):
    from v5_server.business.h09_receipts import canonical_key
    return canonical_key(["local_product_order", order_id])


def _public_receipt(stored, *, duplicate):
    result = deepcopy(stored)
    result["duplicate"] = bool(duplicate)
    return result


def _stored_order(store, order_id, product_id):
    found = store.backend.receipt(_receipt_key(order_id))
    if found is None:
        return None
    if found["family"] != "local_product_order":
        _fail("idempotency-conflict")
    result = found["result"]
    if type(result) is not dict or result.get("orderId") != order_id:
        _fail("receipt-invalid")
    if result.get("productId") != product_id:
        _fail("idempotency-conflict")
    return result


def _validate_product_row(product):
    if (type(product) is not dict or type(product.get("product_id")) is not int
            or type(product.get("name")) is not str or type(product.get("listed_price_fen")) is not int
            or product["listed_price_fen"] < 0 or type(product.get("currency")) is not str
            or type(product.get("kind")) is not str or type(product.get("limit", 0)) is not int
            or product.get("limit", 0) < 0):
        _fail("product-unsupported")
    return product


def _order_receipt(order_id, product, coupon_item_id, revision, items):
    return {
        "orderId": order_id,
        "status": "fulfilled",
        "productId": product["product_id"],
        "listedPriceFen": product["listed_price_fen"],
        "currency": product["currency"],
        "discountFen": product.get("coupon_discount_fen", 0),
        # The listed price already reflects the discounted SKU. The coupon unlocks it;
        # it is not subtracted from listed_price_fen a second time.
        "finalPriceFen": product["listed_price_fen"],
        "chargedFen": 0,
        "actualRecharge": False,
        "couponItemId": coupon_item_id,
        "grants": deepcopy(items),
        "revision": revision,
    }


def receipt_from_transaction(transaction):
    request = transaction["request"]
    return _order_receipt(
        request["order_id"], rules.resolve_product(request["product_id"]),
        request["coupon_item_id"], request["receipt_revision"], transaction["items"],
    )


def validate_transaction(transaction):
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != fields
            or transaction.get("kind") != "local_product_order" or transaction.get("target_id") != 1
            or type(transaction.get("target_id")) is not int
            or type(transaction.get("timestamp")) is not int
            or not 1 <= transaction["timestamp"] <= _UINT32_MAX):
        raise ValueError("local-order-transaction-invalid")
    request = transaction.get("request")
    if type(request) is not dict or set(request) != _REQUEST_FIELDS:
        raise ValueError("local-order-request-invalid")
    try:
        _order_id(request["order_id"])
        product = _validate_product_row(rules.resolve_product(request["product_id"]))
    except (LocalOrderError, ValueError, TypeError):
        raise ValueError("local-order-product-invalid") from None
    items = _canonical_items(transaction["items"])
    expected_items = _canonical_items(product.get("items", ()))
    discount = product.get("coupon_discount_fen", 0)
    coupon_item_id = request["coupon_item_id"]
    if discount:
        if coupon_item_id not in (41720, 41721):
            raise ValueError("local-order-coupon-invalid")
    elif coupon_item_id is not None:
        raise ValueError("local-order-coupon-invalid")
    if (items != expected_items
            or request["product_name"] != product["name"]
            or request["listed_price_fen"] != product["listed_price_fen"]
            or request["currency"] != product["currency"]
            or request["product_kind"] != product["kind"]
            or request["coupon_discount_fen"] != discount
            or request["final_price_fen"] != product["listed_price_fen"]
            or request["limit"] != product.get("limit", 0)
            or type(request["receipt_revision"]) is not int
            or not 1 <= request["receipt_revision"] <= _UINT64_MAX):
        raise ValueError("local-order-catalog-mismatch")
    if any(type(request[field]) is not int or request[field] < 0
           for field in ("listed_price_fen", "coupon_discount_fen", "final_price_fen", "limit")):
        raise ValueError("local-order-request-invalid")
    return deepcopy(transaction)


def validate_pair(previous, transaction):
    validate_transaction(transaction)
    request = transaction["request"]
    if request["coupon_item_id"] == 41721:
        if (type(previous) is not dict or previous.get("kind") != "timed_material_spend"
                or previous.get("timestamp") != transaction["timestamp"]
                or previous.get("target_id") != 1 or previous.get("items") != []
                or previous.get("request") != {"id": 41721, "num": 1}):
            raise ValueError("local-order-timed-coupon-pair-invalid")
    return True


def _project_settings(plan, now, settings):
    from v5_server.business.h07_account_snapshot import InitializationError
    try:
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False)
        own, balances, sources, _rewards = plan._role_projection(
            now, settings, base_balances, base_sources)
    except (ValueError, InitializationError) as error:
        _fail("projection-invalid")
    return own, balances, sources, base_balances, base_sources


def _project_notifications(plan, now, settings, transactions, balances_before,
                           sources_before, balances_after, sources_after):
    from v5_server.business.h07_role_transactions import inventory_notification
    seed_values = {row["command"]: row["values"] for row in plan._seed["records"]}
    notes = []
    changed = {item_id for item_id in set(balances_before) | set(balances_after)
               if balances_before.get(item_id, 0) != balances_after.get(item_id, 0)}
    if changed:
        notes.append(inventory_notification(changed, balances_after, sources_after, seed_values))
    if any(tx.get("kind") == "timed_material_spend" and tx.get("request", {}).get("id") == 41721
           for tx in transactions):
        runtime = plan._sqlite_runtime
        from v5_server.business import h08_item_use
        projector = runtime.role_state.get("gear_projectors", {}).get(h08_item_use.REPLAY_KEY)
        if isinstance(projector, h08_item_use.Projector):
            spent = next((row for row in h08_item_use.active_material_rows(projector, now)
                          if row["id"] == 41721), None)
            if spent is not None:
                remaining = max(0, spent["num"] - 1)
                notes.append((17023, "p17_pb.sc_17023", {"normal_items": [{
                    "id": 41721, "num": remaining, "time_valid": spent["time_valid"]}]}))
    if any(tx.get("kind") == "passport_local_entitlement" for tx in transactions):
        from v5_server.business.h07_passport import render_passport_overlay
        values = plan._role_replay_values(settings, now)
        render_passport_overlay(values, settings, now)
        if type(values.get(34031)) is dict:
            notes.append((34031, "p34_pb.sc_34031", deepcopy(values[34031])))
    if any(tx.get("kind") == "local_product_order"
           and rules.resolve_product(tx["request"]["product_id"])["kind"] == "month"
           for tx in transactions):
        from v5_server.business.h08_recharge_rewards import month_card_after_purchase
        notes.append((34023, "p34_pb.sc_34023", month_card_after_purchase(plan, now)))
    return notes


def prepare_purchase(plan, request, *, now=None):
    store = _store(plan)
    order_id, product_id, expected_revision = _request(request)
    settings = store.snapshot()
    saved = _stored_order(store, order_id, product_id)
    if saved is not None:
        return {"receipt": _public_receipt(saved, duplicate=True), "notifications": [],
                "transactions": [], "expected_revision": settings["revision"], "duplicate": True}
    revision = settings["revision"]
    if expected_revision is not None and expected_revision != revision:
        _fail("revision-conflict")
    if now is None:
        now = plan._now()
    if type(now) is not int or not 1 <= now <= _UINT32_MAX:
        _fail("not-ready")
    try:
        product = _validate_product_row(rules.resolve_product(product_id))
    except (ValueError, TypeError):
        _fail("product-unsupported")
    limit = product.get("limit", 0)
    limits = store.backend.index_map("local-order-limits")
    purchased = limits.get(product_id, 0)
    if limit and purchased >= limit:
        _fail("limit-reached")
    try:
        from v5_server.business import h08_recharge_rewards
        fulfillment = h08_recharge_rewards.build_fulfillment(
            plan, product, order_id, now, settings,
        )
    except (ValueError, TypeError, KeyError):
        _fail("product-unsupported")
    if type(fulfillment) is not dict or set(fulfillment) != {"items", "transactions"}:
        _fail("projection-invalid")
    items = _canonical_items(fulfillment["items"])
    if items != _canonical_items(product.get("items", ())):
        _fail("projection-invalid")
    side_transactions = fulfillment["transactions"]
    if type(side_transactions) is not list or len(side_transactions) > 120:
        _fail("projection-invalid")
    coupon_item_id = None
    coupon_discount = product.get("coupon_discount_fen", 0)
    if coupon_discount:
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False)
        _own, balances_before, _sources, _rewards = plan._role_projection(
            now, settings, base_balances, base_sources)
        coupon = _active_coupon(plan, now, balances_before)
        if not coupon["available"]:
            _fail("coupon-unavailable")
        coupon_item_id = coupon["itemId"]
    else:
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False)
        _own, balances_before, _sources, _rewards = plan._role_projection(
            now, settings, base_balances, base_sources)
    _own_before, balances_before, sources_before = _own, balances_before, _sources
    candidate = deepcopy(settings)
    candidate["role_transactions"].extend(deepcopy(side_transactions))
    if coupon_item_id == 41721:
        timed_spend = {"kind": "timed_material_spend", "target_id": 1, "items": [],
                       "timestamp": now, "request": {"id": 41721, "num": 1}}
        candidate["role_transactions"].append(timed_spend)
    marker_request = {
        "order_id": order_id,
        "product_id": product_id,
        "product_name": product["name"],
        "listed_price_fen": product["listed_price_fen"],
        "currency": product["currency"],
        "product_kind": product["kind"],
        "coupon_item_id": coupon_item_id,
        "coupon_discount_fen": coupon_discount,
        "final_price_fen": product["listed_price_fen"],
        "limit": limit,
        "receipt_revision": revision + 1,
    }
    marker = {"kind": "local_product_order", "target_id": 1, "items": items,
              "timestamp": now, "request": marker_request}
    validate_transaction(marker)
    candidate["role_transactions"].append(marker)
    try:
        _own_after, balances_after, sources_after, row_rewards = plan._role_projection(
            now, candidate, base_balances, base_sources)
        if len(row_rewards) != len(candidate["role_transactions"]):
            _fail("projection-invalid")
    except LocalOrderError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError):
        _fail("projection-invalid")
    all_transactions = deepcopy(side_transactions)
    if coupon_item_id == 41721:
        all_transactions.append(timed_spend)
    all_transactions.append(marker)
    notes = _project_notifications(plan, now, candidate, all_transactions,
                                    balances_before, sources_before,
                                    balances_after, sources_after)
    receipt = _order_receipt(order_id, product, coupon_item_id, revision + 1, items)
    return {"receipt": _public_receipt(receipt, duplicate=False),
            "notifications": notes,
            "transactions": all_transactions,
            "expected_revision": revision,
            "duplicate": False}


def commit_purchase(plan, prepared):
    store = _store(plan)
    if type(prepared) is not dict or type(prepared.get("receipt")) is not dict:
        _fail("invalid-request")
    if prepared.get("duplicate") is True:
        return deepcopy(prepared["receipt"])
    order_id = prepared["receipt"].get("orderId")
    product_id = prepared["receipt"].get("productId")
    try:
        store.commit_role_transactions(prepared["transactions"],
                                       expected_revision=prepared["expected_revision"])
    except Exception as error:
        code = getattr(error, "code", "")
        saved = _stored_order(store, order_id, product_id)
        if saved is not None:
            return _public_receipt(saved, duplicate=True)
        if "revision-conflict" in code:
            _fail("revision-conflict")
        if "limit" in code:
            _fail("limit-reached")
        if isinstance(error, LocalOrderError):
            raise
        _fail("commit-failed")
    saved = _stored_order(store, order_id, product_id)
    if saved is None:
        _fail("commit-failed")
    return _public_receipt(saved, duplicate=False)


def purchase(plan, request, *, now=None):
    prepared = prepare_purchase(plan, request, now=now)
    return commit_purchase(plan, prepared)


__all__ = ["LocalOrderError", "catalog", "commit_purchase", "prepare_purchase",
           "purchase", "receipt_from_transaction", "validate_transaction", "validate_pair",
           "RULES_SHA256"]
