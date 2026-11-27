"""Static client-rule projection for ordinary archive favor gifts.

The rule constants are derived from the pinned current client bundle. They
describe the local HeroFileGiftPage precompute path; official server-side
validation or additional behavior is unknown and is not claimed here.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from types import MappingProxyType
from typing import Any

from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS


CURRENT_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SOURCE_SHA256 = MappingProxyType({
    "ArchiveData.lua": "64e5b99ab21f0eb609ae9836e6b95ad0912ae579ac54b07c6f9e246c217a8be7",
    "GameDisplayCfg.lua": "1cfbb385be5e43d673d1bc087cb69dcdb7a14335a38881e78cfa2babd96b42cf",
    "GameLevelSetting.lua": "abb05af2e7541892f47d399b9a0ea383a044c3adb2ad52c54399d639ced0a4b6",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "HeroAction.lua": "39b1f8e4659478213aa6cbc6efcf4ab4b75d6892d139c41168a4e2d18cbcef8f",
    "HeroConst.lua": "70cd68df51db246fd67c95b02908d6faf7fabf290bdf3b11b18aa83938bee82b",
    "HeroFileGiftPage.lua": "b9f9cc122ad7722f95a8237665e65b3c48ae1324b7d3e20bf45fa62854718b02",
    "HeroRecordCfg.lua": "d4dd9c9016b12bf4fc3d7f7a331305f74c6c8e543bf2b5c2d4f06e2f49eaad0c",
    "ItemCfg.lua": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "ItemConst.lua": "449c5aab363719bcca904d5495e74657825aad29ee1d8a77ffb7ed242cf05240",
})

MAX_UINT32 = 0xFFFFFFFF
MAX_BATCH_ITEMS = 32
MAX_FAVOR_EXP = 1000
FAVOR_GIFT_EXP_LIKED = 10
FAVOR_GIFT_EXP_OTHER = 5

_LIKED_GIFT_BY_ARCHIVE = MappingProxyType({
    1011: 50003, 1012: 50054, 1013: 50028, 1015: 50049, 1016: 50033,
    1017: 50034, 1019: 50001, 1020: 50052, 1021: 50050, 1022: 50051,
    1024: 50005, 1026: 50025, 1027: 50011, 1028: 50035, 1032: 50010,
    1033: 50013, 1034: 50055, 1035: 50004, 1037: 50017, 1038: 50019,
    1039: 50007, 1041: 50008, 1042: 50031, 1043: 50062, 1044: 50063,
    1045: 50058, 1046: 50059, 1047: 50061, 1048: 50006, 1049: 50045,
    1050: 50018, 1052: 50032, 1053: 50064, 1054: 50065, 1055: 50043,
    1056: 50029, 1058: 50026, 1059: 50024, 1060: 50046, 1061: 50047,
    1066: 50014, 1067: 50009, 1068: 50027, 1070: 50040, 1071: 50039,
    1072: 50041, 1073: 50056, 1074: 50044, 1075: 50036, 1076: 50042,
    1077: 50066, 1080: 50012, 1081: 50030, 1083: 50060, 1084: 50002,
    1085: 50057, 1089: 50053, 1093: 50015, 1094: 50022, 1095: 50048,
    1096: 50023, 1097: 50021, 1099: 50016,
})
_SUPPORTED_ITEM_IDS = frozenset({
    50001, 50002, 50003, 50004, 50005, 50006, 50007, 50008, 50009, 50010,
    50011, 50012, 50013, 50014, 50015, 50016, 50017, 50018, 50019, 50020,
    50021, 50022, 50023, 50024, 50025, 50026, 50027, 50028, 50029, 50030,
    50031, 50032, 50033, 50034, 50035, 50036, 50039, 50040, 50041, 50042,
    50043, 50044, 50045, 50046, 50047, 50048, 50049, 50050, 50051, 50052,
    50053, 50054, 50055, 50056, 50057, 50058, 50059, 50060, 50061, 50062,
    50063, 50064, 50065, 50066,
})
_RULES_METADATA = {
    "archive_gift_item_type": 10,
    "archive_gift_sub_type": 1,
    "gift_exp_liked": FAVOR_GIFT_EXP_LIKED,
    "gift_exp_other": FAVOR_GIFT_EXP_OTHER,
    "liked_gift_by_archive": [[archive_id, item_id]
                              for archive_id, item_id in sorted(_LIKED_GIFT_BY_ARCHIVE.items())],
    "max_batch_items": MAX_BATCH_ITEMS,
    "max_favor_exp": MAX_FAVOR_EXP,
    "supported_item_ids": sorted(_SUPPORTED_ITEM_IDS),
    "uint32_max": MAX_UINT32,
}
RULES_SHA256 = sha256(json.dumps(
    _RULES_METADATA, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def supported_item_ids() -> tuple[int, ...]:
    """Return current type 10/sub-type 1 archive gift IDs in numeric order."""
    return tuple(sorted(_SUPPORTED_ITEM_IDS))


def supported_archive_ids() -> tuple[int, ...]:
    """Return archive IDs with one current ordinary-favor gift mapping."""
    return tuple(sorted(_LIKED_GIFT_BY_ARCHIVE))


def ensure_owned_archives(own: dict) -> None:
    """Add missing canonical archive rows for owned forms using zero defaults.

    ArchiveData.GetArchive in the pinned client creates absent rows with zero
    EXP and empty gift/text/video/story lists. The client derives level 1 from
    zero EXP rather than transmitting ``lv``. Its empty selected-picture table
    is normalized here to the required wire record ``{type: 0, id: 0}``.
    ``ARCHIVE_HERO_IDS`` binds forms to canonical IDs from the same bundle.
    Callers must pass a private account copy; this helper mutates ``own``.
    """
    if type(own) is not dict:
        return
    hero_rows = own.get("hero_info_list")
    if type(hero_rows) is not list:
        return
    archives = own.get("archives")
    if archives is None:
        archives = []
        own["archives"] = archives
    if type(archives) is not list:
        return

    supported = set(_LIKED_GIFT_BY_ARCHIVE)
    forms = {form for archive_id, hero_forms in ARCHIVE_HERO_IDS.items()
             if archive_id in supported for form in hero_forms}
    owned_forms = set()
    for row in hero_rows:
        if type(row) is not dict or type(row.get("unlock")) is not int or row["unlock"] != 1:
            continue
        base = row.get("hero_base_info")
        hero_id = base.get("id") if type(base) is dict else None
        if type(hero_id) is int and 1 <= hero_id <= MAX_UINT32 and hero_id in forms:
            owned_forms.add(hero_id)

    missing = sorted(
        archive_id
        for archive_id, hero_forms in ARCHIVE_HERO_IDS.items()
        if archive_id in supported and owned_forms.intersection(hero_forms)
    )
    existing = {
        row.get("archive_id")
        for row in archives
        if type(row) is dict and type(row.get("archive_id")) is int
    }
    for archive_id in missing:
        if archive_id in existing:
            continue
        archives.append({
            "archive_id": archive_id,
            "exp": 0,
            "gift_list": [],
            "text_list": [],
            "video_list": [],
            "selected_picture": {"type": 0, "id": 0},
            "hero_story_list": [],
            "super_heart_link_list": [],
        })


def _uint(value: Any, *, allow_zero: bool = False) -> bool:
    lower = 0 if allow_zero else 1
    return type(value) is int and lower <= value <= MAX_UINT32


def _read_gift_counts(value: Any) -> tuple[dict[int, int], str]:
    """Validate existing gift history and retain its list/map representation."""
    counts: dict[int, int] = {}
    if type(value) is list:
        if len(value) > len(_SUPPORTED_ITEM_IDS):
            raise ValueError("favor-gift-archive-invalid")
        for row in value:
            if type(row) is not dict or set(row) != {"id", "num"}:
                raise ValueError("favor-gift-archive-invalid")
            item_id, count = row["id"], row["num"]
            if not _uint(item_id) or not _uint(count, allow_zero=True) or item_id in counts:
                raise ValueError("favor-gift-archive-invalid")
            counts[item_id] = count
        return counts, "list"
    if type(value) is dict:
        if len(value) > len(_SUPPORTED_ITEM_IDS):
            raise ValueError("favor-gift-archive-invalid")
        key_types = {type(key) for key in value}
        if len(key_types) > 1:
            raise ValueError("favor-gift-archive-invalid")
        for key, count in value.items():
            if type(key) is int:
                item_id = key
            elif (type(key) is str and len(key) <= 10 and key.isascii()
                  and key.isdecimal() and str(int(key)) == key):
                item_id = int(key)
            else:
                raise ValueError("favor-gift-archive-invalid")
            if not _uint(item_id) or not _uint(count, allow_zero=True) or item_id in counts:
                raise ValueError("favor-gift-archive-invalid")
            counts[item_id] = count
        return counts, "int-map" if all(type(k) is int for k in value) else "str-map"
    raise ValueError("favor-gift-archive-invalid")


def favor_gift(archive_id: int, archive: dict, items: list[dict]) -> dict:
    """Project one ordinary gift batch onto a copied archive record.

    Items must be unique ``{"id": item_id, "num": quantity}`` records.
    This function never debits inventory and models only static client rules.
    """
    if not _uint(archive_id) or archive_id not in _LIKED_GIFT_BY_ARCHIVE:
        raise ValueError("favor-gift-unsupported-archive")
    if type(archive) is not dict:
        raise ValueError("favor-gift-archive-invalid")
    if "archive_id" in archive and (
            type(archive["archive_id"]) is not int or archive["archive_id"] != archive_id):
        raise ValueError("favor-gift-archive-invalid")
    exp = archive.get("exp")
    if type(exp) is not int or not 0 <= exp <= MAX_FAVOR_EXP:
        raise ValueError("favor-gift-archive-invalid")
    if exp == MAX_FAVOR_EXP:
        raise ValueError("favor-gift-exp-at-cap")
    if type(items) is not list or not 1 <= len(items) <= MAX_BATCH_ITEMS:
        raise ValueError("favor-gift-items-invalid")

    seen: set[int] = set()
    raw_delta = 0
    normalized: list[tuple[int, int]] = []
    liked_item_id = _LIKED_GIFT_BY_ARCHIVE[archive_id]
    for item in items:
        if type(item) is not dict or set(item) != {"id", "num"}:
            raise ValueError("favor-gift-items-invalid")
        item_id, quantity = item["id"], item["num"]
        if not _uint(item_id) or not _uint(quantity) or item_id not in _SUPPORTED_ITEM_IDS:
            raise ValueError("favor-gift-unsupported-item")
        if item_id in seen:
            raise ValueError("favor-gift-items-invalid")
        seen.add(item_id)
        normalized.append((item_id, quantity))
        raw_delta += quantity * (FAVOR_GIFT_EXP_LIKED if item_id == liked_item_id else FAVOR_GIFT_EXP_OTHER)

    old_counts, representation = _read_gift_counts(archive.get("gift_list", []))
    new_counts = dict(old_counts)
    for item_id, quantity in normalized:
        new_count = old_counts.get(item_id, 0) + quantity
        if new_count > MAX_UINT32:
            raise ValueError("favor-gift-count-overflow")
        new_counts[item_id] = new_count

    result = deepcopy(archive)
    result["exp"] = min(exp + raw_delta, MAX_FAVOR_EXP)
    if representation == "list":
        order = [row["id"] for row in archive.get("gift_list", [])]
        order.extend(item_id for item_id, _ in normalized if item_id not in old_counts)
        result["gift_list"] = [{"id": item_id, "num": new_counts[item_id]} for item_id in order]
    elif representation == "int-map":
        result["gift_list"] = new_counts
    else:
        result["gift_list"] = {str(item_id): count for item_id, count in new_counts.items()}
    return result
