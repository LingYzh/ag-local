"""Current 307/321 heart-link text eligibility, shared by every archive.

Only ordinary 14102 text reads are covered. Trust, story completion and rewards
use other contracts. Numeric metadata is compiled from the pinned client assets.
"""
from __future__ import annotations

from types import MappingProxyType


CURRENT_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SOURCE_SHA256 = MappingProxyType({
    "HeroRecordCfg.lua": "d4dd9c9016b12bf4fc3d7f7a331305f74c6c8e543bf2b5c2d4f06e2f49eaad0c",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "ConditionCfg.lua": "22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580",
    "GameLevelSetting.lua": "abb05af2e7541892f47d399b9a0ea383a044c3adb2ad52c54399d639ced0a4b6",
    "HeroConst.lua": "70cd68df51db246fd67c95b02908d6faf7fabf290bdf3b11b18aa83938bee82b",
    "HeroHeartLinkPage.lua": "22048decc74bbb85fcdf9171b5fcc51d34d95a889777df91ac6e6c4375d49608",
    "P08Support.lua": "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f",
    "ArchiveData.lua": "64e5b99ab21f0eb609ae9836e6b95ad0912ae579ac54b07c6f9e246c217a8be7",
    "LvTools.lua": "1acc6c0f655ba265a548bc1ba0c76805aa2cf02e6df5e40a5dd2cb3ddc5310a0",
})
# heart_chain_unlock_condition -> 3001..3005 -> type 1012, favor levels 1..5.
# P08Support.IsConditionAchieved compares params[1] <= ArchiveData.GetArchive(...).lv.
# LvTools.LoveExpToLevel consumes 100, 200, 300, 400 experience; equality levels up.
MINIMUM_EXP = (0, 100, 300, 600, 1000)
# All 63 current records have nonempty heart_chain1..heart_chain5. Forms share
# one archive: owning an unlocked alternate form is sufficient for that archive.
ARCHIVE_HERO_IDS = MappingProxyType({
    1011: (1011, 1111, 1211),
    1012: (1012,),
    1013: (1013,),
    1015: (1015,),
    1016: (1016,),
    1017: (1017,),
    1019: (1019, 1119),
    1020: (1020,),
    1021: (1021,),
    1022: (1022,),
    1024: (1024,),
    1026: (1026,),
    1027: (1027, 1127),
    1028: (1028,),
    1032: (1032, 1132),
    1033: (1033, 1133),
    1034: (1034,),
    1035: (1035,),
    1037: (1037, 1137),
    1038: (1038, 1138),
    1039: (1039, 1139),
    1041: (1041,),
    1042: (1042,),
    1043: (1043,),
    1044: (1044,),
    1045: (1045,),
    1046: (1046,),
    1047: (1047,),
    1048: (1148, 1048, 1248),
    1049: (1049,),
    1050: (1050, 1150),
    1052: (1052,),
    1053: (1053,),
    1054: (1054,),
    1055: (1055,),
    1056: (1056, 1156),
    1058: (1058, 1158),
    1059: (1059,),
    1060: (1060,),
    1061: (1061,),
    1066: (1066, 1166),
    1067: (1067,),
    1068: (1068,),
    1070: (1070, 1170),
    1071: (1071,),
    1072: (1072,),
    1073: (1073,),
    1074: (1074,),
    1075: (1075,),
    1076: (1076,),
    1077: (1077,),
    1080: (1080,),
    1081: (1081,),
    1083: (1083,),
    1084: (1084, 1184, 1284),
    1085: (1085,),
    1089: (1089,),
    1093: (1093,),
    1094: (1094, 1194),
    1095: (1095,),
    1096: (1096,),
    1097: (1097, 1197),
    1099: (1099, 1199),
})


def archive_text_slots(exp: int) -> set[int]:
    """Return the current favor-gated slots for a validated archive EXP."""
    if type(exp) is not int or not 0 <= exp <= 0xFFFFFFFF:
        raise ValueError("archive-text-seed-invalid")
    return {slot for slot, minimum in enumerate(MINIMUM_EXP, 1) if exp >= minimum}


def readable_archive_text_slots(archive: dict, previous_reads=()) -> set[int]:
    """Return currently unlocked slots plus read markers already on the account."""
    if type(archive) is not dict:
        raise ValueError("archive-text-seed-invalid")
    slots = archive_text_slots(archive.get("exp"))
    text_list = archive.get("text_list", [])
    if type(text_list) is not list:
        raise ValueError("archive-text-seed-invalid")
    for saved in (text_list, previous_reads):
        if type(saved) not in (list, tuple, set):
            raise ValueError("archive-text-seed-invalid")
        slots.update(slot for slot in saved if type(slot) is int and 1 <= slot <= 5)
    return slots


def _empty_archive(archive_id: int) -> dict:
    return {
        "archive_id": archive_id,
        "exp": 0,
        "gift_list": [],
        "text_list": [],
        "video_list": [],
        "selected_picture": {"type": 0, "id": 0},
        "hero_story_list": [],
        "super_heart_link_list": [],
    }


def owned_archive(own: dict, archive_id: int) -> dict | None:
    """Return one owned canonical archive row without changing the account."""
    forms = ARCHIVE_HERO_IDS.get(archive_id) if type(archive_id) is int else None
    if forms is None or type(own) is not dict:
        return None
    hero_rows = own.get("hero_info_list")
    if type(hero_rows) is not list:
        return None
    if not any(
        type(row) is dict and type(row.get("unlock")) is int and row["unlock"] == 1
        and type(row.get("hero_base_info")) is dict
        and row["hero_base_info"].get("id") in forms
        for row in hero_rows
    ):
        return None
    archives = own.get("archives", [])
    if type(archives) is not list:
        raise ValueError("archive-text-seed-invalid")
    for archive in archives:
        if type(archive) is dict and archive.get("archive_id") == archive_id:
            return archive
    return _empty_archive(archive_id)


def eligible_archive_texts(own: dict) -> dict[int, set[int]]:
    """Derive readable slots from owned forms and shared archive favor EXP.

    This is a projection of the bound account seed. Gift/EXP mutation is not
    supported yet; such mutations must recompute eligibility when introduced.
    Existing read flags are merged separately and never reset here.
    """
    if type(own) is not dict or type(own.get("hero_info_list")) is not list or type(own.get("archives", [])) is not list:
        raise ValueError("archive-text-seed-invalid")
    owned = set()
    for hero in own["hero_info_list"]:
        base = hero.get("hero_base_info") if type(hero) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        if type(hero_id) is not int or not 1 <= hero_id <= 0xFFFFFFFF:
            raise ValueError("archive-text-seed-invalid")
        if type(hero.get("unlock")) is int and hero["unlock"] == 1:
            owned.add(hero_id)
    result = {}
    seen = set()
    for archive in own.get("archives", []):
        archive_id = archive.get("archive_id") if type(archive) is dict else None
        if type(archive_id) is not int or not 1 <= archive_id <= 0xFFFFFFFF or archive_id in seen:
            raise ValueError("archive-text-seed-invalid")
        seen.add(archive_id)
        forms = ARCHIVE_HERO_IDS.get(archive_id)
        if forms is None or not owned.intersection(forms):
            continue
        exp = archive.get("exp")
        if type(exp) is not int or not 0 <= exp <= 0xFFFFFFFF:
            raise ValueError("archive-text-seed-invalid")
        result[archive_id] = archive_text_slots(exp)
    return result
