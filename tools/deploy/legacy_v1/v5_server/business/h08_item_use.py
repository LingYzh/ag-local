"""Intent-backed use of the frozen ordinary currency and choice packages."""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_hero_choice_rules as hero_rules


PROVIDER_COMMAND = 17009
RPC_SPECS = {}
TRANSACTION_KINDS = frozenset({"ordinary_item_use", "asset_item_use", "hero_item_use"})
EXTRA_PROVIDER_COMMANDS = (13009, 32009, 46011, 58001)
NO_TASK_EFFECT = True
TASK_TRANSACTION_KINDS = frozenset({"asset_item_use"})

_KIND = "ordinary_item_use"
_TARGET_ID = 1
_MAX_ROWS = 128
_MAX_FIXED_COUNT = 999
_MAX_MULTI_CHOICE_COUNT = 999
_UINT32_MAX = 0xFFFFFFFF
_SOURCE_ITEMCFG_SHA256 = "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09"
_SOURCE_ITEMCFG2_SHA256 = "a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6"
_SOURCE_ITEMUSE_VIEW_SHA256 = "d29a423840e206daecc27caac2352de05c224f9b6440e695ce28cbf5b7127d1e"
_SOURCE_STORE_ITEM_INFO_SHA256 = "8064350896b7f5e1f09ed8d943cc9953d52d4b8a33678ed270636583043bb069"
_SOURCE_OPTIONAL_ITEM_SELECT_VIEW_SHA256 = "b5c522ec1ca19568be40ef70836d109481ad9ccc1a43d474ce0700d4296594bb"
_ITEM_CATALOG_SHA256 = "983784cf3209e4d06c3ad107adf6d65f37c97d62e073b11e67cc30f7d8c92c8f"

# ItemCfg param order and quantities are per box. Fixed packages permit a local
# count of 1..999 and multiply these amounts by that count. The captured 515
# servant and 516 fragment selectors also send one selected index across a
# multi-box use; all other choice packages remain single-use locally.
FIXED_CURRENCY_PACKAGES: dict[int, tuple[int, int]] = {
    22001: (2, 1_000),
    22002: (2, 2_000),
    22003: (2, 5_000),
    22004: (2, 1_000_000),
}

FIXED_MATERIAL_PACKAGES: dict[int, tuple[tuple[int, int], ...]] = {
    30032: ((40502, 6), (40301, 50), (2, 2_000)),
    30061: ((40103, 150), (40203, 100), (40803, 340), (40411, 30),
            (40412, 20), (40413, 20), (40414, 10), (40301, 4_700),
            (40501, 170), (40502, 170), (40503, 100), (40603, 300), (2, 160_000)),
    30062: ((25, 12_000), (43, 3_000), (40504, 150), (40701, 200)),
    30063: ((40203, 80), (2, 400_000), (41501, 60), (40504, 30)),
    30057: tuple((item_id, 1) for item_id in range(91020, 91025)),
}
FIXED_FURNITURE_PACKAGES = {
    30064: tuple((item_id, {952203: 4, 952207: 2, 952219: 2,
                           952222: 2, 952228: 2}.get(item_id, 1))
                 for item_id in range(952201, 952232)),
    30065: ((952605, 3), (952614, 2), (952607, 6), (952606, 3)),
    30066: ((952616, 2), (952601, 6), (952611, 4), (952612, 2),
            (952613, 4), (952615, 3), (952602, 3)),
    30067: ((952614, 4), (952610, 7), (952609, 6)),
    30068: ((952608, 5), (952604, 12), (952617, 4), (952618, 2),
            (952619, 2), (952603, 4)),
    30069: ((952616, 3), (952601, 6), (952611, 3), (952612, 3),
            (952613, 3), (952615, 1), (952620, 2), (952602, 1)),
}
FIXED_PACKAGES = {
    **{item_id: (reward,) for item_id, reward in FIXED_CURRENCY_PACKAGES.items()},
    **FIXED_MATERIAL_PACKAGES,
    **FIXED_FURNITURE_PACKAGES,
}

CHOICE_PACKAGES: dict[int, tuple[tuple[int, int], ...]] = {
    30091: tuple((item_id, 10) for item_id in range(40302, 40310)),
    30092: tuple((item_id, 300) for item_id in range(40302, 40310)),
    30093: tuple((item_id, 500) for item_id in range(40302, 40310)),
    30094: ((40504, 96), (40415, 60)),
    30095: ((40701, 40), (60, 600)),
    30096: ((40504, 96), (40415, 60)),
    30097: ((40701, 40), (60, 600)),
    30053: ((90007, 1), (90008, 1), (90009, 1), (90010, 1)),
    30056: ((38, 10), (41201, 30)),
    30058: ((24, 20), (30059, 1)),
    30078: ((24, 30), (30079, 1)),
    30201: ((38, 10), (41201, 30)),
}
FRAGMENT_MULTI_CHOICE_PACKAGES = {
    30009: ((11075, 1), (11076, 1), (11074, 1), (11055, 1), (11049, 1),
            (11158, 1), (11060, 1), (11061, 1), (11150, 1), (11015, 1),
            (11066, 1), (11093, 1), (11013, 1), (11058, 1), (11139, 1),
            (11032, 1), (11132, 1), (11127, 1), (11119, 1), (11067, 1),
            (11070, 1), (11071, 1), (11072, 1), (11052, 1), (11138, 1),
            (11081, 1), (11199, 1), (11111, 1), (11042, 1), (11094, 1),
            (11041, 1), (11024, 1), (11028, 1)),
    30026: ((11066, 1), (11093, 1), (11013, 1), (11058, 1), (11139, 1), (11032, 1)),
    30090: ((11012, 5), (11034, 5), (11133, 5), (11248, 5), (11089, 5),
            (11156, 5), (11020, 5), (11021, 5), (11022, 5), (11197, 5),
            (11284, 5), (11095, 5), (11015, 5), (11150, 5), (11061, 5),
            (11060, 5), (11055, 5), (11049, 5), (11158, 5), (11076, 5),
            (11075, 5), (11074, 5), (11081, 5), (11070, 5), (11072, 5),
            (11071, 5), (11132, 5), (11127, 5), (11052, 5), (11028, 5),
            (11024, 5), (11067, 5), (11119, 5), (11042, 5), (11041, 5),
            (11032, 5), (11111, 5), (11013, 5), (11138, 5), (11139, 5),
            (11058, 5), (11199, 5), (11094, 5), (11093, 5), (11066, 5)),
    30203: ((11150, 10), (11248, 10)),
}
SERVANT_CHOICE_PACKAGES = {
    30023: tuple((item_id, 1) for item_id in (2530003, 2530004, 2550002, 2530008, 2510010, 2540008)),
    30025: tuple((item_id, 1) for item_id in (2510999, 2520999, 2530999, 2540999, 2550999, 2590999)),
    30030: tuple((item_id, 1) for item_id in (2530003, 2540010, 2510005, 2520003, 2540003, 2530007)),
    30033: tuple((item_id, 1) for item_id in (2510010, 2510005, 2540006, 2530008, 2540010, 2510004)),
    30034: tuple((item_id, 1) for item_id in (2530003, 2590001, 2550008, 2540010, 2540006, 2590005, 2510009, 2510005)),
    30036: tuple((item_id, 1) for item_id in (2550002, 2540011, 2590005, 2520005, 2520003, 2550009)),
    30037: tuple((item_id, 1) for item_id in (2510009, 2530003, 2540006, 2510006, 2540010, 2550008)),
    30038: tuple((item_id, 1) for item_id in (2510005, 2530004, 2520006, 2590001, 2590004, 2510010)),
    30039: tuple((item_id, 1) for item_id in (2510009, 2510004, 2540003, 2530007, 2540008, 2530003)),
    30046: tuple((item_id, 1) for item_id in (2510009, 2520006, 2540006, 2530007, 2520003, 2540003)),
    30070: tuple((item_id, 1) for item_id in (2530003, 2530004, 2530008, 2510010, 2550002, 2540008, 2520006, 2510006, 2520003, 2550008, 2590004, 2590005, 2590001, 2530007, 2520005, 2540003, 2510009, 2540010, 2510005, 2510004, 2550009, 2540006, 2540011, 2590003, 2590006, 2590007, 2530009, 2530011, 2530010, 2590008, 2590009, 2530012, 2520008)),
    30071: tuple((item_id, 1) for item_id in (2530007, 2520005, 2540003, 2510004, 2540011, 2520006, 2510010, 2510006, 2530003, 2590001, 2550008, 2540010, 2540006, 2590005, 2510009, 2510005)),
    30076: tuple((item_id, 1) for item_id in (2530004, 2540003, 2530007, 2530008, 2510010, 2510009, 2550002, 2520005, 2540008, 2510004, 2510005, 2520006, 2510006, 2520003, 2540006, 2550009, 2550008, 2540011, 2590004, 2590005, 2590001, 2540010, 2590007, 2590003, 2590006, 2530010, 2530011, 2530009, 2590008, 2590009, 2530012, 2520008, 2520009, 2540012, 2510012, 2510013, 2510014, 2550010, 2550011, 2550012, 2530013, 2530003)),
    30077: tuple((item_id, 1) for item_id in (2510000, 2520000, 2530000, 2540000, 2550000, 2590000)),
    30081: tuple((item_id, 1) for item_id in (2540003, 2590001, 2510009, 2550002, 2520006, 2540011)),
    30083: tuple((item_id, 1) for item_id in (2540003, 2590001, 2510009, 2550002, 2520006, 2540011)),
    30085: tuple((item_id, 1) for item_id in (2530007, 2520005, 2540003, 2510004, 2540011, 2520006, 2510010, 2510006, 2530003, 2590001, 2550008, 2540010, 2540006, 2590005, 2510009, 2510005, 2530012, 2590006, 2590007, 2530010, 2590008)),
    30086: tuple((item_id, 1) for item_id in (2550008, 2510005, 2510004, 2510010, 2530009, 2540008)),
    30087: tuple((item_id, 1) for item_id in (2510009, 2590008, 2540010, 2540006, 2520005, 2510006)),
    30088: tuple((item_id, 1) for item_id in (2550002, 2530004, 2520006, 2530007, 2530003, 2530012)),
    30205: tuple((item_id, 1) for item_id in (2530003, 2530004, 2530008, 2510010, 2550002, 2540008, 2520006, 2510006, 2520003, 2550008, 2590004, 2590005, 2590001, 2530007, 2520005, 2540003, 2510009, 2540010, 2510005, 2510004, 2550009, 2540006, 2540011, 2590003, 2590006, 2590007, 2530009, 2530011, 2530010, 2590008, 2590009, 2530012, 2520008)),
    30208: tuple((item_id, 1) for item_id in (2530003, 2530004, 2540003, 2530007, 2530008, 2510010, 2510009, 2550002, 2520005, 2540008, 2510004, 2510005, 2520006, 2510006, 2520003, 2540006, 2550009, 2550008, 2540011, 2590004, 2590005, 2590001, 2540010, 2590007, 2590003, 2590006, 2530010, 2530011, 2530009, 2590008, 2590009, 2530012, 2520008, 2520009, 2540012, 2510012, 2510013, 2510014, 2550010, 2550011, 2550012, 2530013, 2540013, 2520010, 2590010, 2540014, 2590011, 2520011, 2520012, 2550013, 2520013, 2550014, 2540015)),
}
MULTI_BOX_CHOICE_PACKAGES = {
    **FRAGMENT_MULTI_CHOICE_PACKAGES,
    **SERVANT_CHOICE_PACKAGES,
}
ASSET_CHOICE_PACKAGES = {
    30024: ((103701, 1), (101301, 1), (104801, 1), (109303, 1),
            (104201, 1), (103203, 1), (119901, 1)),
    30059: ((2540006, 1), (2520005, 1), (2590005, 1)),
    30079: ((2590001, 1), (2510010, 1), (2540010, 1)),
    30080: ((2520005, 1), (2520003, 1), (2550009, 1)),
    **FRAGMENT_MULTI_CHOICE_PACKAGES,
    **SERVANT_CHOICE_PACKAGES,
}
CHOICE_PACKAGES.update(ASSET_CHOICE_PACKAGES)
BLOCKED_CHOICE_PACKAGES = {30054: "trial-skin-expiry-contract-pending"}

_PACKAGE_SOURCES = {item_id: 17009 for item_id in (
    *FIXED_PACKAGES, *CHOICE_PACKAGES, *hero_rules.HERO_CHOICE_PACKAGES,
)}
_OUTPUT_PROVIDERS = {
    2: 15009,
    25: 15009,
    43: 15009,
    60: 15009,
    24: 15009,
    38: 15009,
    **{item_id: 17009 for item_id in (
        *range(40302, 40310), 40415, 40504, 40701,
        40502, 40301, 40103, 40203, 40803, 40411, 40412, 40413,
        40414, 40501, 40503, 40603, 41501,
        *range(91020, 91025),
        *range(90007, 90011), 41201, 30059, 30079,
    )},
    **{item_id: 58001 for rewards in FIXED_FURNITURE_PACKAGES.values()
       for item_id, _amount in rewards},
}
_PROVIDER_FIELDS = {15009: "currency_list", 17009: "material_list", 58001: "furnitures"}


def _rules_document() -> dict:
    return {
        "sources": {
            "ItemCfg.lua": _SOURCE_ITEMCFG_SHA256,
            "ItemCfg2.lua": _SOURCE_ITEMCFG2_SHA256,
            "ItemUseView.lua": _SOURCE_ITEMUSE_VIEW_SHA256,
            "StoreItemInfo.lua": _SOURCE_STORE_ITEM_INFO_SHA256,
            "OptionalItemSelectView.lua": _SOURCE_OPTIONAL_ITEM_SELECT_VIEW_SHA256,
            "GM_item_catalog": _ITEM_CATALOG_SHA256,
        },
        "fixed_currency_packages": [
            [item_id, reward_id, amount]
            for item_id, (reward_id, amount) in sorted(FIXED_CURRENCY_PACKAGES.items())
        ],
        "choice_packages": [
            [item_id, [list(option) for option in options]]
            for item_id, options in sorted(CHOICE_PACKAGES.items())
        ],
        "multi_box_fragment_choice_packages": [
            [item_id, [list(option) for option in options]]
            for item_id, options in sorted(FRAGMENT_MULTI_CHOICE_PACKAGES.items())
        ],
        "multi_box_servant_choice_packages": [
            [item_id, [list(option) for option in options]]
            for item_id, options in sorted(SERVANT_CHOICE_PACKAGES.items())
        ],
        "fixed_material_packages": [
            [item_id, [list(reward) for reward in rewards]]
            for item_id, rewards in sorted(FIXED_MATERIAL_PACKAGES.items())
        ],
        "fixed_furniture_packages": [
            [item_id, [list(reward) for reward in rewards]]
            for item_id, rewards in sorted(FIXED_FURNITURE_PACKAGES.items())
        ],
        "hero_choice_rules_sha256": hero_rules.RULES_SHA256,
        "source_provider": 17009,
        "blocked_choice_packages": BLOCKED_CHOICE_PACKAGES,
        "output_providers": sorted(
            [item_id, provider] for item_id, provider in _OUTPUT_PROVIDERS.items()
        ),
        "limits": {"rows": _MAX_ROWS, "fixed_count": _MAX_FIXED_COUNT,
                   "choice_count": 1,
                   "multi_box_choice_count": _MAX_MULTI_CHOICE_COUNT,
                   "servant_instances_per_transaction": 4096,
                   "selection_index_base": 1},
    }


RULES_DOCUMENT = _rules_document()
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("ordinary-item-use-" + code)


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _provider_available(values: dict, provider_id: int) -> list:
    field = _PROVIDER_FIELDS.get(provider_id)
    provider = values.get(provider_id) if type(values) is dict else None
    rows = provider.get(field) if type(provider) is dict and field else None
    if type(rows) is not list:
        _fail("inventory-provider-unavailable")
    return rows


def _validate_seed_item(values: dict, item_id: int, provider_id: int) -> None:
    """Fail closed on ambiguous or expiring metadata for relevant seed rows."""
    rows = _provider_available(values, provider_id)
    id_field = "furniture_id" if provider_id == 58001 else "id"
    matches = [row for row in rows if type(row) is dict and row.get(id_field) == item_id]
    if len(matches) > 1:
        _fail("provider-item-duplicate")
    if not matches:
        # A package or reward acquired in a prior durable transaction may not
        # have existed in the original seed. Its live source is checked later.
        return
    row = matches[0]
    if provider_id == 58001:
        if (set(row) != {"furniture_id", "num", "give_num"}
                or not _uint(row.get("furniture_id"), minimum=1)
                or not _uint(row.get("num")) or not _uint(row.get("give_num"))):
            _fail("provider-item-invalid")
        return
    if (set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
            or not _uint(row.get("id"), minimum=1)
            or not _uint(row.get("num"))
            or ("time_valid" in row and
                (type(row["time_valid"]) is not int or row["time_valid"] != 0))):
        _fail("provider-item-invalid")


def allowed_targets(values: object) -> dict[str, set[int]]:
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    if type(provider) is dict and type(provider.get("material_list")) is list:
        return {kind: {_TARGET_ID} for kind in TRANSACTION_KINDS}
    return {}


def _normalize_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command != 17012 or type(request) is not dict:
        return None
    if set(request) != {"use_item_list"}:
        return None
    raw_rows = request["use_item_list"]
    if type(raw_rows) is not list or not 1 <= len(raw_rows) <= _MAX_ROWS:
        return None
    rows = []
    seen = set()
    for raw in raw_rows:
        if type(raw) is not dict or set(raw) not in (
                {"item_info"}, {"item_info", "use_list"}):
            return None
        info = raw["item_info"]
        if type(info) is not dict or set(info) not in (
                {"id", "num"}, {"id", "num", "time_valid"}):
            return None
        item_id, count = info.get("id"), info.get("num")
        if (not _uint(item_id, minimum=1) or item_id not in _PACKAGE_SOURCES
                or not _uint(count, minimum=1) or item_id in seen):
            return None
        if "time_valid" in info and (
                type(info["time_valid"]) is not int or info["time_valid"] != 0):
            return None
        use_list = raw.get("use_list", [])
        if type(use_list) is not list or any(not _uint(index, minimum=1) for index in use_list):
            return None

        row = {"id": item_id, "num": count}
        if item_id in FIXED_PACKAGES:
            if count > _MAX_FIXED_COUNT or use_list:
                return None
        else:
            options = (hero_rules.HERO_CHOICE_PACKAGES[item_id] if item_id in hero_rules.HERO_CHOICE_PACKAGES
                       else CHOICE_PACKAGES[item_id])
            max_count = (_MAX_MULTI_CHOICE_COUNT
                         if item_id in MULTI_BOX_CHOICE_PACKAGES else 1)
            if (count > max_count or len(use_list) != 1
                    or use_list[0] > len(options)):
                return None
            row["selection_index"] = use_list[0]
        seen.add(item_id)
        rows.append(row)
    if any(row["id"] in hero_rules.HERO_CHOICE_PACKAGES for row in rows) and len(rows) != 1:
        return None
    return {"use_item_list": rows}


def _canonical_intent_request(request: object) -> dict | None:
    if type(request) is not dict or set(request) != {"use_item_list"}:
        return None
    rows = request["use_item_list"]
    if type(rows) is not list or not 1 <= len(rows) <= _MAX_ROWS:
        return None
    wire_rows = []
    for row in rows:
        if type(row) is not dict or set(row) not in (
                {"id", "num"}, {"id", "num", "selection_index"}):
            return None
        info = {"id": row.get("id"), "num": row.get("num")}
        raw = {"item_info": info}
        if "selection_index" in row:
            raw["use_list"] = [row["selection_index"]]
        elif row.get("id") in FIXED_PACKAGES:
            raw["use_list"] = []
        wire_rows.append(raw)
    normalized = _normalize_request(17012, {"use_item_list": wire_rows})
    return normalized if normalized == request else None


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if type(transaction) is not dict or set(transaction) != fields:
        _fail("intent-invalid")
    kind, request = transaction.get("kind"), transaction.get("request")
    if type(request) is not dict:
        _fail("intent-invalid")
    canonical_request = request
    if kind == "asset_item_use":
        if set(request) != {"use_item_list", "servant_uids", "equipment_uids"}:
            _fail("intent-invalid")
        for field, maximum in (("servant_uids", 0xFFFFFFFFFFFFFFFF),
                               ("equipment_uids", _UINT32_MAX)):
            ids = request[field]
            if (type(ids) is not list or len(ids) > 4096
                    or any(type(uid) is not int or not 1 <= uid <= maximum for uid in ids)
                    or ids != sorted(set(ids))):
                _fail("intent-invalid")
        canonical_request = {"use_item_list": request["use_item_list"]}
    if (kind not in TRANSACTION_KINDS
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != _TARGET_ID
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)
            or _canonical_intent_request(canonical_request) is None):
        _fail("intent-invalid")
    needs_assets = any(row["id"] in ASSET_CHOICE_PACKAGES
                       for row in canonical_request["use_item_list"])
    needs_hero = any(row["id"] in hero_rules.HERO_CHOICE_PACKAGES
                     for row in canonical_request["use_item_list"])
    if needs_hero != (kind == "hero_item_use") or needs_assets != (kind == "asset_item_use"):
        _fail("intent-invalid")


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalize_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    candidate = {
        "kind": ("hero_item_use" if normalized["use_item_list"][0]["id"] in hero_rules.HERO_CHOICE_PACKAGES else
                 "asset_item_use" if any(row["id"] in ASSET_CHOICE_PACKAGES
                                        for row in normalized["use_item_list"]) else _KIND),
        "target_id": _TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    if candidate["kind"] == "asset_item_use":
        candidate["request"].update(servant_uids=[], equipment_uids=[])
    try:
        validate_intent(candidate)
    except ValueError:
        return None
    return candidate


def _effects(transaction: dict) -> tuple[dict[int, int], dict[int, int]]:
    validate_intent(transaction)
    costs: dict[int, int] = {}
    rewards: dict[int, int] = {}
    for row in transaction["request"]["use_item_list"]:
        item_id, count = row["id"], row["num"]
        source_total = costs.get(item_id, 0) + count
        if source_total > _UINT32_MAX:
            _fail("cost-overflow")
        costs[item_id] = source_total
        if item_id in FIXED_PACKAGES:
            for reward_id, per_box in FIXED_PACKAGES[item_id]:
                amount = per_box * count
                if amount > _UINT32_MAX:
                    _fail("reward-overflow")
                rewards[reward_id] = rewards.get(reward_id, 0) + amount
                if rewards[reward_id] > _UINT32_MAX:
                    _fail("reward-overflow")
        else:
            option_index = row["selection_index"]
            reward_id, per_box = (hero_rules.HERO_CHOICE_PACKAGES[item_id] if item_id in hero_rules.HERO_CHOICE_PACKAGES
                                  else CHOICE_PACKAGES[item_id])[option_index - 1]
            amount = per_box * (count if item_id in MULTI_BOX_CHOICE_PACKAGES else 1)
            if amount > _UINT32_MAX:
                _fail("reward-overflow")
            rewards[reward_id] = rewards.get(reward_id, 0) + amount
            if rewards[reward_id] > _UINT32_MAX:
                _fail("reward-overflow")
    return costs, rewards


def _validate_relevant_seed_rows(values: dict, transaction: dict,
                                 rewards: dict[int, int]) -> None:
    _provider_available(values, PROVIDER_COMMAND)
    relevant = set()
    for row in transaction["request"]["use_item_list"]:
        item_id = row["id"]
        source_provider = _PACKAGE_SOURCES.get(item_id)
        if source_provider != PROVIDER_COMMAND:
            _fail("source-provider-unknown")
        relevant.add((item_id, source_provider))
    for reward_id in rewards:
        provider_id = _OUTPUT_PROVIDERS.get(reward_id)
        if provider_id is None and transaction["kind"] in {"asset_item_use", "hero_item_use"}:
            continue
        if provider_id not in _PROVIDER_FIELDS:
            _fail("reward-provider-unknown")
        relevant.add((reward_id, provider_id))
    for item_id, provider_id in relevant:
        _validate_seed_item(values, item_id, provider_id)


class Projector:
    """Apply package intent to the shared inventory wallet, never provider data."""

    def __init__(self, values: object):
        # Item use changes wallet balances. The 17009 projection is owned by
        # the seed and other domains, so this projector never renders it.
        self._provider = None
        self._response = {"result": 0}
        self._provider_updates = {}
        self._grant_sources = {}
        self._notifications = []

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        costs, rewards = _effects(transaction)
        _validate_relevant_seed_rows(values, transaction, rewards)
        trial = copy(self)
        # Each ledger entry publishes only its own secondary grants.
        trial._provider_updates = {}
        trial._grant_sources = {}
        trial._notifications = []
        trial._response = {
            "result": 0,
            "drop_list": [{"id": item_id, "num": amount}
                          for item_id, amount in sorted(rewards.items())],
        }
        if transaction["kind"] == "hero_item_use":
            from v5_server.business.h08_hero_choice import unlock_hero
            hero_id = next(iter(rewards))
            from v5_server.business.h08_item_grants import grant_rewards
            own_candidate = unlock_hero(own, hero_id)
            grant = grant_rewards(own_candidate, values,
                                  [{"id": hero_rules.DEFAULT_PORTRAITS[hero_id], "num": 1}],
                                  transaction["timestamp"])
            if grant.wallet_rewards or grant.wallet_sources:
                _fail("hero-portrait-wallet-invalid")
            own_candidate = grant.own
            trial._provider_updates = grant.provider_updates
            trial._grant_sources = {}
            trial._notifications = [*grant.notifications,
                (17023, "p17_pb.sc_17023", {"normal_items": [{"id": hero_id, "num": 1}]}),
            ]
            rewards = {}
        elif transaction["kind"] == "asset_item_use":
            from v5_server.business.h08_item_grants import grant_rewards
            from v5_server.business.h08_configured_shop import _validate_unowned_permanent_rewards
            _validate_unowned_permanent_rewards(
                own, values, trial._response["drop_list"], transaction["timestamp"],
            )
            grant = grant_rewards(own, values, trial._response["drop_list"],
                                  transaction["timestamp"],
                                  servant_uids=transaction["request"]["servant_uids"],
                                  equipment_uids=transaction["request"]["equipment_uids"])
            trial._provider_updates = grant.provider_updates
            trial._grant_sources = grant.wallet_sources
            trial._notifications = grant.notifications
            rewards = grant.wallet_rewards
            own_candidate = grant.own
        else:
            for reward_id in rewards:
                _provider_available(values, _OUTPUT_PROVIDERS[reward_id])
            own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, costs, rewards

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, own_candidate, costs, rewards = self.preview(
            transaction, own, values, shared=False,
        )
        next_balances = dict(balances)
        next_sources = dict(sources)

        for item_id, amount in sorted(costs.items()):
            provider_id = _PACKAGE_SOURCES[item_id]
            if (item_id not in next_balances or item_id not in next_sources
                    or not _uint(next_balances[item_id])
                    or type(next_sources[item_id]) is not int
                    or next_sources[item_id] != provider_id
                    or next_balances[item_id] < amount):
                _fail("source-insufficient-or-invalid")
            next_balances[item_id] -= amount

        for item_id, amount in sorted(rewards.items()):
            provider_id = trial._grant_sources.get(item_id, _OUTPUT_PROVIDERS.get(item_id))
            if provider_id not in _PROVIDER_FIELDS:
                _fail("reward-provider-unknown")
            has_balance = item_id in next_balances
            has_source = item_id in next_sources
            if has_balance != has_source:
                _fail("inventory-source-missing")
            if has_source and (type(next_sources[item_id]) is not int
                               or next_sources[item_id] != provider_id):
                _fail("inventory-source-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or current > _UINT32_MAX - amount:
                _fail("reward-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = provider_id

        # Publish only after all sources, namespaces, and resulting balances
        # have passed preflight. `own` and seed/provider values remain untouched.
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        own.clear()
        own.update(own_candidate)
        self.__dict__.update(trial.__dict__)
        return deepcopy(trial._response["drop_list"])

    def render_into(self, values: dict) -> dict:
        return values


def _failure_reply(connection, frame):
    return connection._encode_owned_rpc_reply(
        frame, 17013, "p17_pb.sc_17013", "ordinary_item_use_rejected",
        response_values={"result": 2}, notifications=[],
    )


def handle_item_use_rpc(connection, frame, request):
    """Handle a strictly decoded ordinary 17012 request with one role CAS."""
    if (getattr(frame, "command", None) != 17012
            or not getattr(connection._plan, "_role_transactions_enabled", False)):
        return None
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    plan = connection._plan
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return _failure_reply(connection, frame)
    now = plan._now()
    transaction = make_transaction(frame.command, request, now)
    if transaction is None:
        return _failure_reply(connection, frame)

    try:
        settings = store.snapshot()
        ledger = settings.get("role_transactions") if type(settings) is dict else None
        if type(ledger) is not list:
            if type(ledger).__module__ != "v5_server.business.h09_history":
                raise ValueError("ordinary-item-use-settings-invalid")
            from v5_server.business.h09_history import HistoryView
            if not isinstance(ledger, HistoryView):
                raise ValueError("ordinary-item-use-settings-invalid")
        if (type(settings) is not dict
                or type(settings.get("revision")) is not int
                or settings["revision"] < 0
                or (type(ledger) is list and len(ledger) >= 1024)):
            raise ValueError("ordinary-item-use-settings-invalid")
        has_instances = transaction["kind"] == "asset_item_use"
        has_grants = transaction["kind"] in {"asset_item_use", "hero_item_use"}
        if has_instances:
            from v5_server.business.h07_gear_rpc import next_instance_ids
            from v5_server.business.h08_item_grants import (
                equipment_reward_count, servant_reward_count,
            )
            _costs, reward_map = _effects(transaction)
            grant_rows = [{"id": item_id, "num": amount}
                          for item_id, amount in sorted(reward_map.items())]
            transaction["request"]["servant_uids"] = next_instance_ids(
                plan, settings, servant_reward_count(grant_rows), "servant")
            transaction["request"]["equipment_uids"] = next_instance_ids(
                plan, settings, equipment_reward_count(grant_rows), "equip")
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        before_overlays = {}
        projection_options = {"provider_overlays": before_overlays} if has_grants else {}
        before_own, before_balances, _before_sources, before_rewards = plan._role_projection(
            now, settings, dict(base_balances), dict(base_sources),
            **projection_options,
        )
        if len(before_rewards) != len(ledger):
            raise ValueError("ordinary-item-use-projection-incomplete")

        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        _after_own, after_balances, after_sources, row_rewards = plan._role_projection(
            now, candidate, dict(base_balances), dict(base_sources),
        )
        if len(row_rewards) != len(candidate["role_transactions"]):
            raise ValueError("ordinary-item-use-projection-incomplete")
        expected_costs, expected_rewards = _effects(transaction)
        grant_notifications = []
        expected_wallet_rewards = expected_rewards
        expected_wallet_sources = _OUTPUT_PROVIDERS
        if has_grants:
            from v5_server.business.h07_gear_rpc import preview_values_with_balances
            seed_values = {row["command"]: row["values"] for row in plan._seed["records"]}
            live_values = preview_values_with_balances(
                {**seed_values, **before_overlays}, before_balances, _before_sources,
            )
            trial, _candidate, _costs, expected_wallet_rewards = Projector(live_values).preview(
                transaction, before_own, live_values,
            )
            expected_wallet_sources = trial._grant_sources
            grant_notifications = trial._notifications
        rewards = row_rewards[-1]
        expected_drop_list = [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(expected_rewards.items())
        ]
        if rewards != expected_drop_list:
            raise ValueError("ordinary-item-use-projection-reward-mismatch")

        source_ids = set(expected_costs)
        reward_ids = set(expected_wallet_rewards)
        if source_ids & reward_ids:
            raise ValueError("ordinary-item-use-inventory-overlap")
        for item_id, amount in expected_costs.items():
            if (item_id not in before_balances or item_id not in after_balances
                    or before_balances[item_id] - after_balances[item_id] != amount
                    or after_sources.get(item_id) != PROVIDER_COMMAND):
                raise ValueError("ordinary-item-use-source-delta-mismatch")
        for item_id, amount in expected_wallet_rewards.items():
            old = before_balances.get(item_id, 0)
            if (item_id not in after_balances or after_balances[item_id] - old != amount
                    or after_sources.get(item_id) != expected_wallet_sources[item_id]):
                raise ValueError("ordinary-item-use-reward-delta-mismatch")

        # All eligible package results fit the normal-items namespace. Aggregate
        # one absolute reward frame, then one absolute source-consumption frame.
        reward_frame_rows = []
        for item_id in sorted(reward_ids):
            provider_id = expected_wallet_sources[item_id]
            if (item_id not in after_balances or after_sources.get(item_id) != provider_id
                    or not _uint(after_balances[item_id])):
                raise ValueError("ordinary-item-use-notification-invalid")
            reward_frame_rows.append({"id": item_id, "num": after_balances[item_id]})
        source_frame_rows = []
        for item_id in sorted(source_ids):
            if (item_id not in after_balances
                    or after_sources.get(item_id) != PROVIDER_COMMAND
                    or not _uint(after_balances[item_id])):
                raise ValueError("ordinary-item-use-notification-invalid")
            source_frame_rows.append({"id": item_id, "num": after_balances[item_id]})
        from v5_server.business.h07_role_transactions import inventory_notification
        seed_values = {row["command"]: row["values"]
                       for row in plan._seed["records"]} if hasattr(plan, "_seed") else {}
        notifications = [*grant_notifications,
            *([inventory_notification(reward_ids, after_balances, after_sources, seed_values)]
              if reward_ids else []),
            (17023, "p17_pb.sc_17023", {"normal_items": source_frame_rows}),
        ]
    except (ValueError, InitializationError, SettingsStoreError):
        return _failure_reply(connection, frame)

    try:
        return connection._encode_owned_rpc_reply(
            frame, 17013, "p17_pb.sc_17013", "ordinary_item_used",
            setting=("role_transaction", (transaction, settings["revision"])),
            response_values={"result": 0, "drop_list": expected_drop_list},
            notifications=notifications,
        )
    except (SettingsStoreError, InitializationError) as error:
        # _save_setting wraps settings-store CAS errors in InitializationError.
        # Keep those business rejections local, while preserving the existing
        # protocol failure for response-encoding and other initialization bugs.
        if (isinstance(error, InitializationError)
                and not getattr(error, "code", "").startswith("settings-store-role-")):
            raise
        return _failure_reply(connection, frame)
