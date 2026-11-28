"""Intent-backed use of the frozen ordinary currency and choice packages."""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_hero_choice_rules as hero_rules
from .h09_pt_scroll_rules import TIMED_ITEM_ACTIVITY as PT_MATERIAL_ACTIVITIES

# ItemCfg binds the training activity's temporary currency to this window.
TIMED_MATERIAL_ACTIVITIES = {**PT_MATERIAL_ACTIVITIES, 54096: 4318901}
TIMED_SHOP_REWARD_ITEMS = frozenset({41721})


PROVIDER_COMMAND = 17009
REPLAY_KEY = "timed_item_use"
RPC_SPECS = {}
TRANSACTION_KINDS = frozenset({"ordinary_item_use", "asset_item_use", "hero_item_use",
                               "timed_item_choice", "timed_item_activate", "timed_item_expire",
                               "timed_material_grant","timed_material_spend"})
EXTRA_PROVIDER_COMMANDS = (13009, 17007, 32009, 46011, 58001)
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
# ItemCfg subtype 513 records (item, quantity, weight). Store each roll in
# the consumed-box transaction so a restored account receives identical rewards.
WISH_BOXES = {
    box: ((servant, 1, 10), (38, 20, 25), (19, 20, 25), (1, 4000, 20), (41201, 30, 20))
    for box, servant in ((30041, 2530000), (30043, 2550000), (30060, 2520000))
}


FIXED_SKIN_VOUCHERS = {1037011: ((103701, 1),)}
FIXED_PACKAGES = {
    **FIXED_SKIN_VOUCHERS,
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
BLOCKED_CHOICE_PACKAGES = {}

# Pinned ItemCfg2 rows; only the first option has a complete official 17012
# capture. Remaining options follow the same frozen table as local policy.
TIMED_CHOICE_OPTIONS = (1010490205, 1011970105, 1010220105, 1010760205,
                        1010700105, 1010740105, 1010420505)
_TIMED_SKIN_ITEMS = (1110490205, 1111390705, 1110220105, 1110760205,
                     1110700105, 1110740105, 1110420505)
_TIMED_BACKGROUND_ITEMS = (4601205, 4601305, 4601405, 4600105, None, None, None)
_TIMED_MAX_LIVE = 1024
_TIMED_MAINTENANCE_LIMIT = 128

_PACKAGE_SOURCES = {item_id: 17009 for item_id in (
    *FIXED_PACKAGES, *WISH_BOXES, *CHOICE_PACKAGES, *hero_rules.HERO_CHOICE_PACKAGES,
)}
_PACKAGE_SOURCES[30054] = 17009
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
        "timed_trial": {"source_sha256": _SOURCE_ITEMCFG2_SHA256,
                        "options": list(TIMED_CHOICE_OPTIONS),
                        "skin_items": list(_TIMED_SKIN_ITEMS),
                        "background_items": list(_TIMED_BACKGROUND_ITEMS),
                        "film_days": 30, "entitlement_days": 5,
                        "refresh": "next UTC+8 05:00", "max_live": _TIMED_MAX_LIVE,
                        "collision_policy": "preserve permanent ownership; overlapping temporary grants display latest expiry",
                        "capture": "trial-main-timeline: option 1; others static local policy"},
        "timed_shop_rewards": {"item_id": 41721, "duration_days": 7,
                                "business_day": "Asia/Shanghai-local-date-after-05:00-boundary",
                                "expires_at": "business_day_plus_7_days_at_05:00",
                                "expiry_provider": 17007},
        "source_provider": 17009,
        "blocked_choice_packages": BLOCKED_CHOICE_PACKAGES,
        "fixed_skin_vouchers": FIXED_SKIN_VOUCHERS,
        "wish_boxes": WISH_BOXES,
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
        if item_id == 30054:
            # Timed transactions use the batch-aware entry point instead.
            return None
        if "time_valid" in info and (
                type(info["time_valid"]) is not int or info["time_valid"] != 0):
            return None
        use_list = raw.get("use_list", [])
        if type(use_list) is not list or any(not _uint(index, minimum=1) for index in use_list):
            return None

        row = {"id": item_id, "num": count}
        if item_id in FIXED_PACKAGES or item_id in WISH_BOXES:
            if (item_id in FIXED_SKIN_VOUCHERS and count != 1) or count > _MAX_FIXED_COUNT or use_list:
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
    normalized_rows = []
    for row in rows:
        if type(row) is not dict or set(row) not in (
                {"id", "num"}, {"id", "num", "selection_index"}, {"id", "num", "rolls"}):
            return None
        if type(row["id"]) is not int:
            return None
        if row["id"] in WISH_BOXES:
            rolls = row.get("rolls")
            if (type(rolls) is not list or len(rolls) != row["num"] or
                    any(type(i) is not int or not 0 <= i < len(WISH_BOXES[row["id"]]) for i in rolls)):
                return None
        elif "rolls" in row:
            return None
        normalized_rows.append({k: v for k, v in row.items() if k != "rolls"})
        info = {"id": row.get("id"), "num": row.get("num")}
        raw = {"item_info": info}
        if "selection_index" in row:
            raw["use_list"] = [row["selection_index"]]
        elif row.get("id") in FIXED_PACKAGES:
            raw["use_list"] = []
        wire_rows.append(raw)
    normalized = _normalize_request(17012, {"use_item_list": wire_rows})
    return request if normalized == {"use_item_list": normalized_rows} else None


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if type(transaction) is not dict or set(transaction) != fields:
        _fail("intent-invalid")
    kind, request = transaction.get("kind"), transaction.get("request")
    if type(request) is not dict:
        _fail("intent-invalid")
    if kind in {"timed_item_choice", "timed_item_activate", "timed_item_expire", "timed_material_grant","timed_material_spend"}:
        if (transaction.get("target_id") != 1 or type(transaction.get("target_id")) is not int
                or transaction.get("items") != [] or not _uint(transaction.get("timestamp"), minimum=1)):
            _fail("intent-invalid")
        if kind == "timed_item_choice":
            valid = (set(request) == {"selection_index", "count", "batch_id", "expires"}
                     and _uint(request.get("selection_index"), minimum=1)
                     and request["selection_index"] <= len(TIMED_CHOICE_OPTIONS)
                     and _uint(request.get("count"), minimum=1) and request["count"] <= _MAX_FIXED_COUNT
                     and _uint(request.get("batch_id"), minimum=1)
                     and request.get("expires") == _timed_expiry(transaction["timestamp"], 30))
        elif kind == "timed_item_activate":
            valid = (set(request) == {"batch_id", "item_id", "time_valid", "entitlement_id", "expires"}
                     and all(_uint(request.get(key), minimum=1) for key in
                             ("batch_id", "item_id", "time_valid", "entitlement_id", "expires"))
                     and request["item_id"] in TIMED_CHOICE_OPTIONS
                     and request["time_valid"] > transaction["timestamp"]
                     and request["expires"] == _timed_expiry(transaction["timestamp"], 5))
        elif kind == "timed_material_spend":
            from .h09_pt_scroll_rules import PT_ACTIVITY_WINDOW_ITEMS
            valid = (set(request)=={'id','num'} and _uint(request['id'],minimum=1)
                     and request['id'] in (PT_ACTIVITY_WINDOW_ITEMS.keys() | TIMED_SHOP_REWARD_ITEMS)
                     and _uint(request['num'],minimum=1))
        elif kind == "timed_material_grant":
            rows = request.get("rows")
            valid = (set(request) == {"rows"} and type(rows) is list and 0 < len(rows) <= 64
                     and all(_valid_timed_material_grant_row(row, transaction["timestamp"])
                             for row in rows)
                     and rows == sorted(rows, key=lambda row: (
                         row["id"], row.get("activity_id", 0), row["time_valid"])))
        else:
            valid = (set(request) == {"batch_ids", "entitlement_ids"}
                     and all(type(request.get(key)) is list and
                             all(_uint(value, minimum=1) for value in request[key]) and
                             request[key] == sorted(set(request[key]))
                             for key in ("batch_ids", "entitlement_ids"))
                     and 0 < len(request.get("batch_ids", [])) + len(request.get("entitlement_ids", [])) <= _TIMED_MAINTENANCE_LIMIT)
        if not valid:
            _fail("timed-intent-invalid")
        return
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
    needs_assets = any((row["id"] in ASSET_CHOICE_PACKAGES or row["id"] in FIXED_SKIN_VOUCHERS or row["id"] in WISH_BOXES)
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
                 "asset_item_use" if any((row["id"] in ASSET_CHOICE_PACKAGES or row["id"] in FIXED_SKIN_VOUCHERS or row["id"] in WISH_BOXES)
                                        for row in normalized["use_item_list"]) else _KIND),
        "target_id": _TARGET_ID,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    for row in normalized["use_item_list"]:
        if row["id"] in WISH_BOXES:
            from random import SystemRandom
            options = WISH_BOXES[row["id"]]
            row["rolls"] = SystemRandom().choices(range(len(options)),
                                                  weights=[v[2] for v in options], k=row["num"])
    if candidate["kind"] == "asset_item_use":
        candidate["request"].update(servant_uids=[], equipment_uids=[])
    try:
        validate_intent(candidate)
    except ValueError:
        return None
    return candidate


def make_timed_material_transaction(rows, now):
    if (not _uint(now, minimum=1) or type(rows) is not list or not 0 < len(rows) <= 64
            or any(type(row) is not dict for row in rows)):
        return None
    normalized = deepcopy(rows)
    normalized.sort(key=lambda row: (row.get("id", 0), row.get("activity_id", 0),
                                     row.get("time_valid", 0)))
    transaction = {"kind": "timed_material_grant", "target_id": 1, "items": [],
                   "timestamp": now, "request": {"rows": normalized}}
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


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
        if item_id in WISH_BOXES:
            for index in row["rolls"]:
                reward_id, amount, _ = WISH_BOXES[item_id][index]
                rewards[reward_id] = rewards.get(reward_id, 0) + amount
        elif item_id in FIXED_PACKAGES:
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


def _timed_expiry(now, days):
    from datetime import datetime, timedelta, timezone
    if not _uint(now, minimum=1) or days not in (5, 30):
        _fail("timed-clock-invalid")
    zone = timezone(timedelta(hours=8))
    local = datetime.fromtimestamp(now, zone)
    refresh = local.replace(hour=5, minute=0, second=0, microsecond=0)
    if local >= refresh:
        refresh += timedelta(days=1)
    expiry = int((refresh + timedelta(days=days)).timestamp())
    if not _uint(expiry, minimum=1):
        _fail("timed-clock-overflow")
    return expiry


def thoth_discount_coupon_expiry(now):
    """Return the local compatibility expiry for shop-granted item 41721.

    The 05:00 boundary defines the business date. Its expiry is seven business
    dates later at 05:00 Asia/Shanghai (fixed UTC+8).
    """
    from datetime import datetime, time, timedelta, timezone
    if not _uint(now, minimum=1):
        _fail("timed-clock-invalid")
    zone = timezone(timedelta(hours=8))
    local = datetime.fromtimestamp(now, zone)
    business_date = (local - timedelta(hours=5)).date()
    boundary = datetime.combine(business_date + timedelta(days=7), time(5), tzinfo=zone)
    expiry = int(boundary.timestamp())
    if not _uint(expiry, minimum=now + 1):
        _fail("timed-clock-overflow")
    return expiry


def _valid_timed_material_grant_row(row, timestamp):
    if type(row) is not dict or not _uint(row.get("num"), minimum=1):
        return False
    if (set(row) == {"id", "num", "activity_id", "time_valid"}
            and type(row.get("id")) is int and row["id"] in TIMED_MATERIAL_ACTIVITIES):
        return (row.get("activity_id") == TIMED_MATERIAL_ACTIVITIES[row["id"]]
                and _uint(row.get("time_valid"), minimum=timestamp + 1))
    return (set(row) == {"id", "num", "time_valid"}
            and row.get("id") in TIMED_SHOP_REWARD_ITEMS
            and row["time_valid"] == thoth_discount_coupon_expiry(timestamp))


def _timed_state(projector):
    batches = getattr(projector, "_timed_batches", {})
    entitlements = getattr(projector, "_timed_entitlements", {})
    watermark = getattr(projector, "_expiry_watermark", 0)
    next_id = getattr(projector, "_next_timed_batch_id", 1)
    if (type(batches) is not dict or type(entitlements) is not dict
            or len(batches) > _TIMED_MAX_LIVE or len(entitlements) > _TIMED_MAX_LIVE
            or not _uint(watermark) or not _uint(next_id, minimum=1)
            or set(batches).intersection(entitlements)):
        _fail("timed-state-invalid")
    for ident, row in batches.items():
        if (not _uint(ident, minimum=1) or ident >= next_id or type(row) is not dict
                or set(row) not in ({"item_id", "count", "expires"}, {"item_id", "count", "expires", "queued"})
                or (row.get("item_id") not in TIMED_CHOICE_OPTIONS
                    and row.get("item_id") not in TIMED_MATERIAL_ACTIVITIES
                    and row.get("item_id") not in TIMED_SHOP_REWARD_ITEMS)
                or not _uint(row.get("count"), minimum=1) or not _uint(row.get("expires"), minimum=1)
                or ("queued" in row and row["queued"] is not True)):
            _fail("timed-state-invalid")
    fields = {"hero_id", "skin_id", "skin_item_id", "scene_id", "background_item_id", "expires", "obtained", "source_batch_id"}
    from v5_server.business.h08_item_grant_rules import ITEM_RULES
    for ident, row in entitlements.items():
        if (not _uint(ident, minimum=1) or ident >= next_id or type(row) is not dict
                or set(row) not in (fields, fields | {"queued"})
                or not _uint(row.get("expires"), minimum=1) or not _uint(row.get("obtained"), minimum=1)
                or not _uint(row.get("source_batch_id"), minimum=1) or row["source_batch_id"] >= ident
                or ("queued" in row and row["queued"] is not True)
                or row.get("skin_item_id") not in _TIMED_SKIN_ITEMS):
            _fail("timed-state-invalid")
        skin = ITEM_RULES.get(row["skin_item_id"])
        index = _TIMED_SKIN_ITEMS.index(row["skin_item_id"])
        background_id = _TIMED_BACKGROUND_ITEMS[index] or 0
        background = ITEM_RULES.get(background_id) if background_id else None
        if (type(skin) is not dict or row.get("hero_id") != skin.get("hero_id")
                or row.get("skin_id") != skin.get("skin_id") or row.get("background_item_id") != background_id
                or row.get("scene_id") != (background.get("scene_id") if background else 0)
                or row["expires"] <= row["obtained"]):
            _fail("timed-state-invalid")
    return batches, entitlements, watermark, next_id


def active_material_rows(projector, now):
    batches, _, _, _ = _timed_state(projector)
    totals = {}
    for row in batches.values():
        if not row.get("queued", False) and row["expires"] > now and row["count"]:
            key = (row["item_id"], row["expires"])
            totals[key] = totals.get(key, 0) + row["count"]
    return [{"id": item_id, "num": count, "time_valid": expiry}
            for (item_id, expiry), count in sorted(totals.items())]


def skin_active(projector, hero_id, skin_id, now):
    return any(not row.get("queued", False) and row["hero_id"] == hero_id and row["skin_id"] == skin_id and row["expires"] > now
               for row in _timed_state(projector)[1].values())


def project_timed_own(projector, own, now, *, detached=False):
    candidate = own if detached else deepcopy(own)
    heroes = {row["hero_base_info"]["id"]: row for row in candidate.get("hero_info_list", [])}
    for row in _timed_state(projector)[1].values():
        if row.get("queued", False) or row["expires"] <= now:
            continue
        if row["hero_id"] not in heroes:
            from v5_server.business.h08_item_grants import _locked_hero_row
            hero = _locked_hero_row(row["hero_id"])
            candidate["hero_info_list"].append(hero)
            heroes[row["hero_id"]] = hero
        skins = heroes[row["hero_id"]].setdefault("unlocked_skin", [])
        existing = next((skin for skin in skins if skin.get("skin_id") == row["skin_id"]), None)
        if existing is None:
            skins.append({"skin_id": row["skin_id"], "time": row["expires"]})
        elif existing.get("time") != 0:
            existing["time"] = max(existing["time"], row["expires"])
    return candidate


def project_timed_scenes(projector, values, now):
    result = deepcopy(values)
    provider = result.get(32009)
    if type(provider) is not dict:
        if any(not row.get("queued", False) and row["expires"] > now and row["scene_id"]
               for row in _timed_state(projector)[1].values()):
            _fail("timed-scene-provider-unavailable")
        return result
    scenes = provider.setdefault("poster_background_list", [])
    if type(scenes) is not list:
        _fail("timed-scene-provider-invalid")
    for row in _timed_state(projector)[1].values():
        if row.get("queued", False) or row["expires"] <= now or not row["scene_id"]:
            continue
        existing = next((scene for scene in scenes if scene.get("id") == row["scene_id"]), None)
        if existing is None:
            scenes.append({"id": row["scene_id"], "lasted_time": row["expires"],
                           "obtain_time": row["obtained"]})
        elif existing.get("lasted_time") != 0 and existing["lasted_time"] < row["expires"]:
            existing.update(lasted_time=row["expires"], obtain_time=row["obtained"])
    return result


def maintenance_transactions(projector, now):
    if not _uint(now, minimum=1):
        _fail("timed-clock-invalid")
    batches, entitlements, watermark, _ = _timed_state(projector)
    if now < watermark:
        _fail("timed-clock-before-watermark")
    due = sorted((row["expires"], "batch", ident) for ident, row in batches.items()
                 if not row.get("queued", False) and row["expires"] <= now)
    due += sorted((row["expires"], "entitlement", ident) for ident, row in entitlements.items()
                  if not row.get("queued", False) and row["expires"] <= now)
    due = sorted(due)[:_TIMED_MAINTENANCE_LIMIT]
    if not due:
        return []
    return [{"kind": "timed_item_expire", "target_id": 1, "items": [], "timestamp": now,
             "request": {"batch_ids": sorted(i for _, kind, i in due if kind == "batch"),
                         "entitlement_ids": sorted(i for _, kind, i in due if kind == "entitlement")}}]


def projector_from_timed_dto(dto):
    if type(dto) is not dict or set(dto) != {"timed_batches", "timed_entitlements", "expiry_watermark", "next_timed_batch_id"}:
        _fail("timed-dto-invalid")
    projector = Projector({})
    projector._timed_batches = deepcopy(dto["timed_batches"])
    projector._timed_entitlements = deepcopy(dto["timed_entitlements"])
    projector._expiry_watermark = dto["expiry_watermark"]
    projector._next_timed_batch_id = dto["next_timed_batch_id"]
    return projector


def consume_expired_queue(projector, provider):
    """Detach a claimed queue's exact generated sources; preserve seed rows."""
    from collections import Counter
    if type(provider) is not dict or type(provider.get("invalid_item_list", [])) is not list:
        _fail("timed-expiry-provider-invalid")
    available = Counter((row.get("id"), row.get("num"), row.get("time_valid", 0))
                        for row in provider.get("invalid_item_list", []) if type(row) is dict)
    trial = copy(projector)
    batches, entitlements, watermark, next_id = _timed_state(projector)
    trial._timed_batches, trial._timed_entitlements = deepcopy(batches), deepcopy(entitlements)
    trial._expiry_watermark, trial._next_timed_batch_id = watermark, next_id
    sources = []
    for category, rows in (("batch", trial._timed_batches), ("entitlement", trial._timed_entitlements)):
        for ident, row in sorted(list(rows.items())):
            if not row.get("queued", False):
                continue
            key = ((row["item_id"], row["count"], row["expires"]) if category == "batch" else
                   (row["skin_item_id"], 1, row["expires"]))
            if available[key] <= 0:
                _fail("timed-expiry-queue-mismatch")
            available[key] -= 1
            sources.append([category, ident])
            del rows[ident]
    return trial, sources


def build_timed_transaction(projector, request, now):
    if type(request) is not dict or set(request) != {"use_item_list"}:
        return None
    rows = request["use_item_list"]
    if type(rows) is not list or len(rows) != 1 or type(rows[0]) is not dict:
        return None
    row = rows[0]
    if set(row) not in ({"item_info"}, {"item_info", "use_list"}) or type(row["item_info"]) is not dict:
        return None
    info = row["item_info"]
    batches, _, _, next_id = _timed_state(projector)
    if info.get("id") == 30054:
        if (set(info) not in ({"id", "num"}, {"id", "num", "time_valid"})
                or info.get("time_valid", 0) != 0 or type(info.get("time_valid", 0)) is not int
                or type(row.get("use_list")) is not list or len(row["use_list"]) != 1):
            return None
        tx = {"kind": "timed_item_choice", "target_id": 1, "items": [], "timestamp": now,
              "request": {"selection_index": row["use_list"][0], "count": info.get("num"),
                          "batch_id": next_id, "expires": _timed_expiry(now, 30)}}
    elif info.get("id") in TIMED_CHOICE_OPTIONS:
        if (set(info) != {"id", "num", "time_valid"} or info.get("num") != 1
                or type(info.get("num")) is not int or row.get("use_list", []) != []):
            return None
        candidates = sorted(ident for ident, batch in batches.items()
                            if batch["item_id"] == info["id"] and batch["expires"] == info["time_valid"]
                            and batch["count"] and batch["expires"] > now)
        if not candidates:
            return None
        tx = {"kind": "timed_item_activate", "target_id": 1, "items": [], "timestamp": now,
              "request": {"batch_id": candidates[0], "item_id": info["id"], "time_valid": info["time_valid"],
                          "entitlement_id": next_id, "expires": _timed_expiry(now, 5)}}
    else:
        return None
    try:
        validate_intent(tx)
    except ValueError:
        return None
    return tx


class Projector:
    """Apply package intent to the shared inventory wallet, never provider data."""
    PROVIDER_COMMAND = 17009

    def __init__(self, values: object):
        # Item use changes wallet balances. The 17009 projection is owned by
        # the seed and other domains, so this projector never renders it.
        self._provider = None
        self._response = {"result": 0}
        self._provider_updates = {}
        self._grant_sources = {}
        self._notifications = []
        self._timed_batches = {}
        self._timed_entitlements = {}
        self._expiry_watermark = 0
        self._next_timed_batch_id = 1

    def private_response_dto(self):
        batches, entitlements, watermark, next_id = _timed_state(self)
        return {"timed_batches": deepcopy(batches), "timed_entitlements": deepcopy(entitlements),
                "expiry_watermark": watermark, "next_timed_batch_id": next_id}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        if transaction["kind"].startswith(("timed_item_", "timed_material_")):
            return self._preview_timed(transaction, own, values, shared=shared)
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

    def _preview_timed(self, transaction, own, values, *, shared=False):
        from v5_server.business.h08_item_grant_rules import ITEM_RULES
        trial = copy(self)
        batches, entitlements, watermark, next_id = _timed_state(self)
        trial._timed_batches = deepcopy(batches)
        trial._timed_entitlements = deepcopy(entitlements)
        trial._expiry_watermark = watermark
        trial._next_timed_batch_id = next_id
        trial._provider_updates = {}
        trial._grant_sources = {}
        trial._notifications = []
        own_candidate = own if shared else deepcopy(own)
        request, kind, now = transaction["request"], transaction["kind"], transaction["timestamp"]
        if now < watermark:
            _fail("timed-clock-before-watermark")
        if kind in ("timed_material_grant","timed_material_spend"):
            rows = request.get('rows',[])
            touched = set()
            if kind == 'timed_material_spend':
                due = request['num']
                for batch_id,batch in sorted(trial._timed_batches.items(), key=lambda kv:(kv[1]['expires'],kv[0])):
                    if batch['item_id'] != request['id'] or batch['expires'] <= now or batch.get('queued'):
                        continue
                    used = min(due,batch['count'])
                    batch['count'] -= used
                    due -= used
                    touched.add((batch['item_id'],batch['expires']))
                    if not batch['count']:
                        del trial._timed_batches[batch_id]
                    if not due:
                        break
                if due:
                    _fail('timed-material-insufficient')
            for row in rows:
                key = row['id'],row['time_valid']
                touched.add(key)
                existing = next((b for b in trial._timed_batches.values()
                                 if (b['item_id'],b['expires'])==key),None)
                if existing is not None:
                    if existing['count'] > _UINT32_MAX - row['num']:
                        _fail('timed-material-overflow')
                    existing['count'] += row['num']
                    continue
                if len(trial._timed_batches) >= _TIMED_MAX_LIVE or next_id >= _UINT32_MAX:
                    _fail("timed-batch-invalid")
                trial._timed_batches[next_id] = {"item_id": row["id"],
                    "count": row["num"], "expires": row["time_valid"]}
                next_id += 1
            trial._next_timed_batch_id = next_id
            aggregates = {key:sum(b['count'] for b in trial._timed_batches.values()
                                  if (b['item_id'],b['expires'])==key) for key in touched}
            trial._notifications = [(17023, "p17_pb.sc_17023", {"normal_items": [
                {"id": item_id, "num": count, "time_valid": expires}
                for (item_id, expires), count in sorted(aggregates.items())]})]
            trial._response = {"result": 0, "drop_list": [
                {"id": row["id"], "num": row["num"], "time_valid": row["time_valid"]}
                for row in rows]}
            costs = {}
        elif kind == "timed_item_choice":
            if request["batch_id"] != next_id or len(batches) >= _TIMED_MAX_LIVE or next_id >= _UINT32_MAX:
                _fail("timed-batch-invalid")
            item_id = TIMED_CHOICE_OPTIONS[request["selection_index"] - 1]
            trial._timed_batches[next_id] = {"item_id": item_id, "count": request["count"], "expires": request["expires"]}
            trial._next_timed_batch_id += 1
            trial._response = {"result": 0, "drop_list": [{"id": item_id, "num": request["count"]}]}
            costs = {30054: request["count"]}
            aggregate = sum(row["count"] for row in trial._timed_batches.values()
                            if row["item_id"] == item_id and row["expires"] == request["expires"])
            trial._notifications = [(17023, "p17_pb.sc_17023", {"normal_items": [
                {"id": item_id, "num": aggregate, "time_valid": request["expires"]}]})]
        elif kind == "timed_item_activate":
            batch = trial._timed_batches.get(request["batch_id"])
            if (batch is None or batch["item_id"] != request["item_id"] or batch["expires"] != request["time_valid"]
                    or batch["expires"] <= now or batch["count"] < 1 or request["entitlement_id"] != next_id
                    or len(entitlements) >= _TIMED_MAX_LIVE or next_id >= _UINT32_MAX):
                _fail("timed-batch-invalid")
            # When wire rows aggregate identical expiry batches, consume oldest first.
            matching = [ident for ident, row in batches.items() if row["item_id"] == batch["item_id"]
                        and row["expires"] == batch["expires"] and row["count"] > 0]
            if request["batch_id"] != min(matching):
                _fail("timed-batch-order-invalid")
            batch["count"] -= 1
            if not batch["count"]:
                del trial._timed_batches[request["batch_id"]]
            index = TIMED_CHOICE_OPTIONS.index(request["item_id"])
            skin_item, background_item = _TIMED_SKIN_ITEMS[index], _TIMED_BACKGROUND_ITEMS[index]
            skin = ITEM_RULES.get(skin_item)
            background = ITEM_RULES.get(background_item) if background_item else None
            if type(skin) is not dict or skin.get("type") != 8 or (background_item and type(background) is not dict):
                _fail("timed-rule-invalid")
            entitlement = {"hero_id": skin["hero_id"], "skin_id": skin["skin_id"],
                           "skin_item_id": skin_item, "scene_id": background["scene_id"] if background else 0,
                           "background_item_id": background_item or 0, "expires": request["expires"],
                           "obtained": now, "source_batch_id": request["batch_id"]}
            trial._timed_entitlements[next_id] = entitlement
            trial._next_timed_batch_id += 1
            # Validate both entitlement views before any transaction is saved.
            project_timed_own(trial, own, now)
            project_timed_scenes(trial, values, now)
            drops = ([{"id": background_item, "num": 1}] if background_item else []) + [{"id": skin_item, "num": 1}]
            trial._response = {"result": 0, "drop_list": drops}
            current_hero = next((row for row in own.get("hero_info_list", [])
                                 if row.get("hero_base_info", {}).get("id") == entitlement["hero_id"]), {})
            permanent_skin = any(row.get("skin_id") == entitlement["skin_id"] and row.get("time") == 0
                                 for row in current_hero.get("unlocked_skin", []))
            normal = ([] if permanent_skin else
                      [{"id": entitlement["skin_id"], "num": 1, "time_valid": request["expires"]}])
            profile = values.get(32009, {})
            permanent_scene = any(row.get("id") == entitlement["scene_id"] and row.get("lasted_time") == 0
                                  for row in profile.get("poster_background_list", [])) if background else False
            if background and not permanent_scene:
                normal.append({"id": entitlement["scene_id"], "num": 1, "time_valid": request["expires"]})
            remaining = sum(row["count"] for row in trial._timed_batches.values()
                            if row["item_id"] == request["item_id"] and row["expires"] == request["time_valid"])
            trial._notifications = ([(17023, "p17_pb.sc_17023", {"normal_items": normal})] if normal else [])
            trial._notifications.append((17023, "p17_pb.sc_17023", {"normal_items": [{"id": request["item_id"],
                                      "num": remaining, "time_valid": request["time_valid"]}]}))
            costs = {}
        else:
            expected = maintenance_transactions(self, now)
            if not expected or expected[0] != transaction:
                _fail("timed-expiry-intent-invalid")
            source = values.get(17007, {"invalid_item_list": []})
            if type(source) is not dict or type(source.get("invalid_item_list", [])) is not list:
                _fail("timed-expiry-provider-invalid")
            provider = deepcopy(source)
            queue = provider.setdefault("invalid_item_list", [])
            for ident in request["batch_ids"]:
                row = trial._timed_batches[ident]
                row["queued"] = True
                queue.append({"id": row["item_id"], "num": row["count"], "time_valid": row["expires"]})
            for ident in request["entitlement_ids"]:
                row = trial._timed_entitlements[ident]
                row["queued"] = True
                queue.append({"id": row["skin_item_id"], "num": 1, "time_valid": row["expires"]})
            # Seed/projected temporary rows may already exist. Remove only an
            # expired temporary row when no later entitlement remains; never
            # remove a permanent skin or scene.
            own_candidate = deepcopy(own)
            heroes = {row["hero_base_info"]["id"]: row for row in own_candidate.get("hero_info_list", [])}
            scene_provider = deepcopy(values.get(32009))
            for ident in request["entitlement_ids"]:
                entitlement = trial._timed_entitlements[ident]
                hero_id, skin_id = entitlement["hero_id"], entitlement["skin_id"]
                hero = heroes.get(hero_id)
                if hero is not None and not skin_active(trial, hero_id, skin_id, now):
                    skins = hero.get("unlocked_skin", [])
                    permanent = any(x.get("skin_id") == skin_id and x.get("time") == 0 for x in skins)
                    hero["unlocked_skin"] = [x for x in skins if not (x.get("skin_id") == skin_id
                        and type(x.get("time")) is int and 0 < x["time"] <= now)]
                    if not permanent:
                        for field in ("using_skin", "battle_using_skin"):
                            if hero["hero_base_info"].get(field) == skin_id:
                                hero["hero_base_info"][field] = 0
                scene_id = entitlement["scene_id"]
                if scene_id and type(scene_provider) is dict:
                    others = any(not x.get("queued", False) and x["scene_id"] == scene_id and x["expires"] > now
                                 for x in trial._timed_entitlements.values())
                    if not others:
                        rows = scene_provider.get("poster_background_list", [])
                        permanent = any(x.get("id") == scene_id and x.get("lasted_time") == 0 for x in rows)
                        scene_provider["poster_background_list"] = [x for x in rows if not (x.get("id") == scene_id
                            and type(x.get("lasted_time")) is int and 0 < x["lasted_time"] <= now)]
                        if not permanent and scene_provider.get("poster_background_id") == scene_id:
                            defaults = [x["id"] for x in scene_provider["poster_background_list"]
                                        if x.get("lasted_time") == 0 and _uint(x.get("id"), minimum=1)]
                            scene_provider["poster_background_id"] = min(defaults, default=0)
            trial._expiry_watermark = now
            trial._provider_updates = {17007: provider}
            if type(scene_provider) is dict and scene_provider != values.get(32009):
                trial._provider_updates[32009] = scene_provider
            trial._response = {"result": 0, "drop_list": []}
            costs = {}
        return trial, own_candidate, costs, {}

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


def _handle_timed_item_rpc(connection, frame, request):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError
    from v5_server.business.h09_history import is_history
    from v5_server.business.h07_gear_rpc import preview_values_with_balances
    plan = connection._plan
    try:
        store = plan._settings_store
        settings = store.snapshot()
        ledger = settings.get("role_transactions")
        if not is_history(ledger) or type(settings.get("revision")) is not int:
            _fail("timed-settings-invalid")
        now = plan._now()
        _, _, base_balances, base_sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
        before_overlays = {}
        private = {REPLAY_KEY: None}
        before_own, before, before_sources, before_rows = plan._role_projection(
            now, settings, dict(base_balances), dict(base_sources),
            provider_overlays=before_overlays, private_projectors=private)
        if len(before_rows) != len(ledger):
            _fail("timed-projection-incomplete")
        projector = projector_from_timed_dto(private[REPLAY_KEY])
        if maintenance_transactions(projector, now):
            _fail("timed-maintenance-required")
        raw_rows = request.get("use_item_list") if type(request) is dict and set(request) == {"use_item_list"} else None
        if type(raw_rows) is not list or not 1 <= len(raw_rows) <= _MAX_ROWS:
            _fail("timed-request-invalid")
        seed = {entry["command"]: entry["values"] for entry in plan._seed["records"]}
        live = preview_values_with_balances({**seed, **before_overlays}, before, before_sources)
        trial_own, trial_balances, trial_sources = deepcopy(before_own), dict(before), dict(before_sources)
        transactions, notifications, drops = [], [], []
        for raw_row in raw_rows:
            transaction = build_timed_transaction(projector, {"use_item_list": [raw_row]}, now)
            if transaction is None:
                _fail("timed-request-invalid")
            trial, _, costs, rewards = projector.preview(transaction, trial_own, live)
            if rewards:
                _fail("timed-wallet-mismatch")
            drops.extend(trial._response["drop_list"])
            projector.apply(transaction, trial_own, live, trial_balances, trial_sources)
            transactions.append(transaction)
            notifications.extend(trial._notifications)
            if costs:
                if set(costs) != {30054} or trial_sources.get(30054) != 17009:
                    _fail("timed-wallet-mismatch")
                notifications.append((17023, "p17_pb.sc_17023", {"normal_items": [{"id": 30054, "num": trial_balances[30054]}]}))
        if len(notifications) > 8:
            merged = {}
            for _, _, note in notifications:
                for item in note["normal_items"]:
                    merged[(item["id"], item.get("time_valid", 0))] = item
            notifications = [(17023, "p17_pb.sc_17023", {"normal_items": list(merged.values())})]
        candidate = deepcopy(settings)
        candidate["role_transactions"].extend(transactions)
        after_own, after, after_sources, after_rows = plan._role_projection(
            now, candidate, dict(base_balances), dict(base_sources))
        actual_drops = [item for rows in after_rows[-len(transactions):] for item in rows]
        expected_own = project_timed_own(projector, trial_own, now)
        if (len(after_rows) != len(candidate["role_transactions"]) or actual_drops != drops
                or expected_own != after_own or after != trial_balances or after_sources != trial_sources):
            _fail("timed-projection-mismatch")
    except (ValueError, InitializationError, SettingsStoreError):
        return _failure_reply(connection, frame)
    try:
        return connection._encode_owned_rpc_reply(frame, 17013, "p17_pb.sc_17013", "timed_item_used",
            setting=(("role_transaction", (transactions[0], settings["revision"])) if len(transactions) == 1
                     else ("role_transactions", (transactions, settings["revision"]))),
            response_values={"result": 0, "drop_list": drops}, notifications=notifications)
    except (InitializationError, SettingsStoreError):
        return _failure_reply(connection, frame)


def handle_item_use_rpc(connection, frame, request):
    """Handle a strictly decoded ordinary 17012 request with one role CAS."""
    if (getattr(frame, "command", None) != 17012
            or not getattr(connection._plan, "_role_transactions_enabled", False)):
        return None
    if (type(request) is dict and type(request.get("use_item_list")) is list
            and any(type(row) is dict and type(row.get("item_info")) is dict
                    and row["item_info"].get("id") in (30054, *TIMED_CHOICE_OPTIONS)
                    for row in request["use_item_list"])):
        return _handle_timed_item_rpc(connection, frame, request)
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
