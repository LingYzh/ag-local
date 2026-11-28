"""Bounded settlement of client-configured expired-material conversions.

The server's 17007.invalid_item_list is the authoritative claim queue. The
client's pinned ItemCfg table supplies conversion rules; normal 17009 material
balances are never consumed by this transaction.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json


PROVIDER_COMMAND = 17007
TRANSACTION_KINDS = frozenset({"expired_material_claim"})
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True
# Do not send a cleared 17007 before 17019: the client computes its exchange
# popup from the old invalid queue in the successful 17019 callback. The queue
# is cleared durably here and on the next initialization, matching the sample.
_COLLECTION_TARGET = 1
_UINT32_MAX = 0xFFFF_FFFF
_INT32_MIN = -0x8000_0000
_INT32_MAX = 0x7FFF_FFFF

# Extracted from ItemCfg.lua in the pinned 5.3.1-307-321 client asset set.
# None means time_exchange_item is absent: the client clears this invalid row
# but gives no replacement item. Do not infer a conversion for other IDs.
SOURCE_ITEMCFG_SHA256 = "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09"
EXPIRED_ITEM_EXCHANGE_RULES: dict[int, tuple[int, int] | None] = {
    20006: None,
    41721: None,
    20013: (2, 10_000),
    20014: (2, 20_000),
    20015: (2, 40_000),
    20016: (2, 10_000),
    20017: (2, 20_000),
    20018: (2, 40_000),
    20019: (2, 10_000),
    20020: (2, 20_000),
    20021: (2, 40_000),
    53012: (2, 100),
    53013: (2, 100),
    53016: (2, 100),
    53017: (2, 100),
    53022: (2, 1_000),
    53027: (2, 100),
    53028: (2, 100),
    53029: (2, 50),
    53032: (2, 100),
    53033: (2, 100),
    53078: (2, 1),
    53079: (2, 100),
    53080: (2, 100),
    53083: (2, 100),
    53084: (2, 100),
    53085: (2, 100),
    53086: (2, 100),
    53087: (2, 4),
    53092: (2, 100),
    53098: (2, 100),
    53103: (2, 100),
    53104: (2, 100),
    53108: (2, 100),
    53113: (2, 100),
    53117: (2, 100),
    53119: (2, 100),
    53125: (2, 100),
    53128: (2, 100),
    53150: (2, 100),
    53152: (2, 100),
    53153: (2, 100),
    53160: (2, 100),
    53161: (2, 100),
    53163: (2, 100),
    53184: (2, 100),
    53186: (2, 100),
    53192: (2, 100),
    53195: (2, 100),
    53197: (2, 100),
    53204: (2, 100),
    53213: (2, 100),
    53214: (2, 100),
    53221: (2, 100),
    54006: (2, 100),
    54049: (2, 1),
    54063: (2, 10),
    54116: (2, 1),
}
TIMED_EXPIRED_ITEM_RULES = {item_id: (2, 10_000) for item_id in (
    1010490205, 1011970105, 1010220105, 1010760205, 1010700105, 1010740105, 1010420505,
    1110490205, 1111390705, 1110220105, 1110760205, 1110700105, 1110740105, 1110420505)}


def _rules_document() -> dict:
    return {
        "source": {"ItemCfg.lua": SOURCE_ITEMCFG_SHA256,
                   "ItemCfg2.lua": "a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6"},
        "expired_item_exchange": [
            [item_id, None if rule is None else list(rule)]
            for item_id, rule in sorted(EXPIRED_ITEM_EXCHANGE_RULES.items())
        ],
        "timed_expired_item_exchange": [[item_id, list(rule)]
                                         for item_id, rule in sorted(TIMED_EXPIRED_ITEM_RULES.items())],
        "provider": PROVIDER_COMMAND,
        "claim_target": _COLLECTION_TARGET,
        "claim_queue": "invalid_item_list",
        "normal_material_provider_untouched": 17009,
    }


RULES_SHA256 = hashlib.sha256(
    json.dumps(_rules_document(), sort_keys=True, separators=(",", ":"),
               ensure_ascii=True).encode("ascii")
).hexdigest()

RPC_SPECS = {
    17018: ("expired_material_claim", "p17_pb.cs_17018", "p17_pb.sc_17019",
            {"nothing"}, set()),
}


def _fail(code: str) -> None:
    raise ValueError(f"expired-material-{code}")


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _normalized_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    if set(request) - {"nothing"}:
        return None
    if "nothing" in request and (not _uint(request["nothing"]) or request["nothing"] != 0):
        return None
    # CS17018 carries an unused uint32 placeholder. Persist the canonical
    # semantic request so absent and explicit zero have the same ledger form.
    return {}


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if type(transaction) is not dict or set(transaction) != fields:
        _fail("intent-invalid")
    if (transaction["kind"] != "expired_material_claim"
            or type(transaction["target_id"]) is not int
            or transaction["target_id"] != _COLLECTION_TARGET
            or type(transaction["items"]) is not list or transaction["items"] != []
            or not _uint(transaction["timestamp"], positive=True)
            or type(transaction["request"]) is not dict or transaction["request"] != {}):
        _fail("intent-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, positive=True):
        return None
    return {
        "kind": RPC_SPECS[command][0],
        "target_id": _COLLECTION_TARGET,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is dict and type(values.get(PROVIDER_COMMAND)) is dict:
        targets["expired_material_claim"] = {_COLLECTION_TARGET}
    return targets


def _validate_convert_from(value: object) -> bool:
    # This optional protocol annotation does not affect ItemCfg conversion,
    # but validate its bounded schema before preserving it in the provider.
    return (type(value) is dict and set(value) == {"id", "num"}
            and _uint(value["id"], positive=True)
            and type(value["num"]) is int
            and _INT32_MIN <= value["num"] <= _INT32_MAX)


def _validated_provider(value: object) -> tuple[dict, dict[int, int]]:
    if type(value) is not dict:
        _fail("provider-missing")
    provider = deepcopy(value)
    rows = provider.get("invalid_item_list", [])
    if type(rows) is not list:
        _fail("invalid-list-shape")

    totals: dict[int, int] = {}
    allowed_fields = {"id", "num", "time_valid", "convert_from"}
    for row in rows:
        if (type(row) is not dict or not {"id", "num"}.issubset(row)
                or set(row) - allowed_fields
                or not _uint(row["id"], positive=True)
                or not _uint(row["num"], positive=True)
                or ("time_valid" in row and not _uint(row["time_valid"]))
                or ("convert_from" in row and not _validate_convert_from(row["convert_from"]))):
            _fail("invalid-row")
        item_id, amount = row["id"], row["num"]
        if item_id not in EXPIRED_ITEM_EXCHANGE_RULES and item_id not in TIMED_EXPIRED_ITEM_RULES:
            _fail("item-not-supported")
        current = totals.get(item_id, 0)
        if current > _UINT32_MAX - amount:
            _fail("item-quantity-overflow")
        totals[item_id] = current + amount
    return provider, totals


def _validate_inventory_route(values: dict, item_id: int) -> int:
    from v5_server.business.h07_task_rewards import ITEM_SOURCES

    source = ITEM_SOURCES.get(item_id)
    if source != 15009:
        _fail("refund-item-route-unsupported")
    provider = values.get(source)
    if type(provider) is not dict or type(provider.get("currency_list")) is not list:
        _fail("refund-provider-missing")
    return source


def _refunds_for(totals: dict[int, int]) -> dict[int, int]:
    refunds: dict[int, int] = {}
    for item_id, amount in totals.items():
        rule = (EXPIRED_ITEM_EXCHANGE_RULES[item_id] if item_id in EXPIRED_ITEM_EXCHANGE_RULES
                else TIMED_EXPIRED_ITEM_RULES[item_id])
        if rule is None:
            continue
        reward_id, rate = rule
        reward_amount = amount * rate
        if reward_amount > _UINT32_MAX:
            _fail("refund-overflow")
        total = refunds.get(reward_id, 0)
        if total > _UINT32_MAX - reward_amount:
            _fail("refund-overflow")
        refunds[reward_id] = total + reward_amount
    return refunds


class Projector:
    def __init__(self, values: object):
        self._provider = (deepcopy(values.get(PROVIDER_COMMAND))
                          if type(values) is dict else None)
        self._response: dict = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        provider, totals = _validated_provider(source)
        refunds = _refunds_for(totals)
        for item_id in refunds:
            _validate_inventory_route(values, item_id)

        trial = deepcopy(self)
        if totals:
            provider["invalid_item_list"] = []
            trial._provider = provider
        trial._response = {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, refunds

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict[str, int]]:
        if (type(values) is not dict or type(balances) is not dict
                or type(sources) is not dict or balances is sources):
            _fail("inventory-invalid")
        trial, _own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs:
            _fail("unexpected-cost")

        next_balances = deepcopy(balances)
        next_sources = deepcopy(sources)
        for item_id, amount in sorted(refunds.items()):
            expected_source = _validate_inventory_route(values, item_id)
            has_balance, has_source = item_id in next_balances, item_id in next_sources
            if has_balance != has_source:
                _fail("inventory-source-missing")
            if has_source and (type(next_sources[item_id]) is not int
                               or next_sources[item_id] != expected_source):
                _fail("inventory-source-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or current > _UINT32_MAX - amount:
                _fail("inventory-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = expected_source

        # Commit all mutable state only after every refund and overflow check.
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        self._provider = trial._provider
        self._response = trial._response
        return [{"id": item_id, "num": amount}
                for item_id, amount in sorted(refunds.items()) if amount]

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values
