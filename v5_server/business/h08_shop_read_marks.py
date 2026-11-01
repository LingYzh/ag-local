"""Read the new-content tag of an existing owned shop, without changing stock."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

PROVIDER_COMMAND = 20009
REPLAY_KEY = (20009, "read_marks")
TRANSACTION_KINDS = frozenset({"shop_read_mark"})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RPC_SPECS = {
    20020: ("shop_read_mark", "p20_pb.cs_20020", "p20_pb.sc_20021", {"shop_id"}, set()),
}
RULES_DOCUMENT = {
    "format": 1,
    "scope": "Only existing shop_item_list rows; clear is_need_tag, preserve everything else.",
    "duplicate": "An already clear tag is a successful no-op with no ledger append.",
    "notification": "Result only; ShopAction invokes ShopData.UpdateRedPoint after success.",
    "source": {
        "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "ShopAction_sha256": "5adf5723262a460ba9d942e2f6d348c774c672e486bb82a2e16094a4d22ade3e",
        "ShopAction_prototypes": [25, 26],
        "ShopData_sha256": "c979124e39b7a0aaa6758d80e7d50a38d7c90ffc8c2e855c62679ceac33695ae",
        "ShopData_prototypes": {"load_is_need_tag": 3, "clear_tag": 8},
    },
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


def _uint(value, *, positive=False):
    return type(value) is int and (1 if positive else 0) <= value <= 0xFFFFFFFF


def _shops(values):
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    if type(provider) is not dict or type(provider.get("shop_item_list")) is not list:
        raise ValueError("shop-read-provider-invalid")
    rows = {}
    for row in provider["shop_item_list"]:
        if (type(row) is not dict or not _uint(row.get("shop_id"), positive=True)
                or row["shop_id"] in rows or type(row.get("is_need_tag")) is not bool):
            raise ValueError("shop-read-row-invalid")
        rows[row["shop_id"]] = row
    return provider, rows


def allowed_targets(values):
    try:
        targets = set(_shops(values)[1])
    except ValueError:
        targets = set()
    return {"shop_read_mark": targets}


def make_transaction(command, request, now):
    if (type(command) is not int or command != 20020 or type(request) is not dict
            or set(request) != {"shop_id"} or not _uint(request["shop_id"], positive=True)
            or not _uint(now, positive=True)):
        return None
    return {"kind": "shop_read_mark", "target_id": request["shop_id"],
            "items": [], "timestamp": now, "request": {}}


def validate_intent(transaction):
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "shop_read_mark"
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"]
            or type(transaction.get("request")) is not dict or transaction["request"]
            or not _uint(transaction.get("timestamp"), positive=True)):
        raise ValueError("shop-read-intent-invalid")


validate_transaction = validate_intent


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    # Stock projectors own whole shop rows. Merge these independent field-level
    # marks afterward, including when a stock projector is created on a read.
    RENDER_LAST = True

    def __init__(self, values):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._read_shops = set()

    def preview(self, transaction, own, values, *, shared=False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            raise ValueError("shop-read-own-invalid")
        _provider, rows = _shops(values)
        target = transaction["target_id"]
        if target not in rows:
            raise ValueError("shop-read-shop-not-owned")
        trial = deepcopy(self)
        trial._read_shops.add(target)
        candidate = dict(values)
        trial._merge(candidate, detached=True)
        trial._provider = candidate[PROVIDER_COMMAND]
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction, own, values, balances, sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            raise ValueError("shop-read-wallet-invalid")
        trial, _own, _costs, _refunds = self.preview(transaction, own, values, shared=True)
        self.__dict__.update(trial.__dict__)
        return []

    def _merge(self, values, *, detached, partial=False):
        if type(values) is not dict:
            raise ValueError("shop-read-render-invalid")
        if not self._read_shops:
            return values
        context = (values if PROVIDER_COMMAND in values else
                   {PROVIDER_COMMAND: {"shop_item_list": []} if partial else self._provider})
        provider, rows = _shops(context)
        missing = self._read_shops - rows.keys()
        if missing and not partial:
            raise ValueError("shop-read-shop-disappeared")
        if missing:
            # Public overlays may contain only the rows owned by a stock
            # projector. Supply just our missing marked rows from the current
            # validated view, leaving other domains' rows untouched.
            cached_rows = _shops({PROVIDER_COMMAND: self._provider})[1]
            if not missing.issubset(cached_rows):
                raise ValueError("shop-read-shop-disappeared")
            provider = dict(provider, shop_item_list=[*provider["shop_item_list"],
                *(cached_rows[ident] for ident in sorted(missing))])
        # Merge only tags into the current view. Never restore a stale copy of
        # goods, refresh counters or another shop from this projector's cache.
        candidate = dict(provider)
        candidate["shop_item_list"] = [
            dict(row, is_need_tag=False) if row["shop_id"] in self._read_shops else row
            for row in provider["shop_item_list"]
        ]
        values[PROVIDER_COMMAND] = deepcopy(candidate) if detached else candidate
        return values

    def render_into(self, values):
        return self._merge(values, detached=True, partial=True)

    def replay_into(self, values):
        return self._merge(values, detached=False)
