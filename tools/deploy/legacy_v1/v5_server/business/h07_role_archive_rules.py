"""Pure ownership and read-gate rules for the role archive.

Evidence locations are preserved in SOURCE_SHA256 and the static QA data:
``qa/h07/role-detail-static-usage-20261018-a.json`` section ``hero_1095_static``
lists the GameSetting condition IDs and ConditionCfg rows.  GameSetting's
hero_super_plot_unlock_condition.value is [5002, 5005]; those ConditionCfg
rows are type 1019 with params [2] and [5].  The anecdote condition is 5015,
also type 1019 with params [5].  P08Support proto 24, PCs 456-463, handles
type 1019 by calling ``ArchiveData.GetTrustLevel(heroId)`` and comparing the
result with params[1]; the corresponding 14009 field is
hero_info_list[*].trust.level.  At PC 456, ISNEN's operand 22 is the number-
constant index for type tag 1019, not a threshold value.
NewHeroArchiveStoryItemView proto 9 applies the anecdote condition to the
exact hero form id.

NewHeroArchivePlotItemView proto 12 PCs 41-47 select the super condition by
slot. PCs 57-93 test the archive's HeroRecordCfg.hero_id forms, and PCs
94-116 require enough previous super reads and ordinary plot reads. The
ordinary UI check compares video_list count with HeroRecordCfg.plot_id length;
the pure rule also verifies the exact plot ID subset to prevent unrelated
video entries from satisfying that count. The 71111/71113 response rows are
synchronized separately, so sync_archive_unlocks creates rows on ownership
and trust gates alone and never clears existing read flags.

ArchiveTools proto 5 is the 71106 gate: type 1 checks exact hero unlock,
type 2 checks owned skin, and type 3 checks IllustratedData. The current
14009 value carries the first two evidence-backed ownership forms below;
the illustration collection state is not represented, so type 3 remains
ineligible here instead of guessing.

HeroAnedoteCfg.lua in the pinned current bundle contains 27 exact hero-id and
reward-item/count pairs.  They are recovered from its proto-0 static table
constants and the repeated reward-field assignments, not from an ID formula.
"""
from __future__ import annotations

import hashlib
import json
from types import MappingProxyType

from .h07_archive_texts import ARCHIVE_HERO_IDS
from .h07_role_stories import STORY_RULES, SUPER_STORY_PICTURES


CURRENT_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"

SOURCE_SHA256 = MappingProxyType({
    "ArchiveAction.lua": "f33a6bf774bdc1d21594253b7ae0a9975dfe9ba67a38dbd297f1895472a0c313",
    "ArchiveData.lua": "64e5b99ab21f0eb609ae9836e6b95ad0912ae579ac54b07c6f9e246c217a8be7",
    "ArchiveTools.lua": "739a8cca10520c5285804bb274fd274a97095f3e314de90a081d3c80f87854f2",
    "ConditionCfg.lua": "22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "HeroAnedoteCfg.lua": "93949a8b7172e56c0999ac34d3126eed97bf1ef7cbf7b3920130b645fb4f0064",
    "HeroRecordCfg.lua": "d4dd9c9016b12bf4fc3d7f7a331305f74c6c8e543bf2b5c2d4f06e2f49eaad0c",
    "NewHeroArchiveDetailView.lua": "ffd4214a282df1fab9c06c5ac598f91c606c95ea68502b3172aafbc08f75303e",
    "NewHeroArchivePlotItemView.lua": "91745add86ed4b3f2ad003a6694bd7acac885f70e2e509bf61f2ae7aee12dd50",
    "NewHeroArchiveStoryItemView.lua": "bb59ab07fd4079293d85e9ff1b07237067a973bb02499adc7cc37131c3d392b9",
    "P08Support.lua": "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f",
    "StoryCfg.lua": "629ac69017af15601d4d80b407242a460e11069ea345a450c6a8ef5d280cacd5",
})

# GameSetting.hero_super_plot_unlock_condition.value is [5002, 5005]; their
# ConditionCfg type-1019 params are [2] and [5].  The list is 1-indexed by the
# archive super-heart slot index used by NewHeroArchivePlotItemView.
SUPER_MIN_TRUST = MappingProxyType({1: 2, 2: 5})
# GameSetting.hero_anecdote_unlock_condition.value is [5015], whose
# ConditionCfg type-1019 params are [5].
HERO_STORY_MIN_TRUST = 5

# Exact HeroAnedoteCfg.lua reward pairs, keyed by the config row's hero id.
HERO_STORY_REWARDS = MappingProxyType({
    1011: ((11011, 10),),
    1019: ((11019, 10),),
    1022: ((11022, 10),),
    1028: ((11028, 10),),
    1033: ((11033, 10),),
    1039: ((11039, 10),),
    1041: ((11041, 10),),
    1048: ((11048, 10),),
    1049: ((11049, 10),),
    1050: ((11050, 10),),
    1066: ((11066, 10),),
    1075: ((11075, 10),),
    1081: ((11081, 10),),
    1084: ((11084, 10),),
    1093: ((11093, 10),),
    1095: ((11095, 10),),
    1099: ((11099, 10),),
    1111: ((11111, 10),),
    1119: ((11119, 10),),
    1127: ((11127, 10),),
    1133: ((11133, 10),),
    1139: ((11139, 10),),
    1148: ((11148, 10),),
    1150: ((11150, 10),),
    1184: ((11184, 10),),
    1199: ((11199, 10),),
    1284: ((11284, 10),),
})


def _rules_payload() -> list:
    return [
        [[slot, trust] for slot, trust in sorted(SUPER_MIN_TRUST.items())],
        [[story_id, archive_id, slot]
         for story_id, (archive_id, slot, _pictures)
         in sorted(SUPER_STORY_PICTURES.items())],
        [[archive_id, list(hero_ids)]
         for archive_id, hero_ids in sorted(ARCHIVE_HERO_IDS.items())],
        [[archive_id, sorted(story_id for story_id, rule in STORY_RULES.items()
                             if rule[0] == archive_id)]
         for archive_id in sorted({rule[0] for rule in STORY_RULES.values()})],
        [HERO_STORY_MIN_TRUST],
        [[hero_id, [list(reward) for reward in rewards]]
         for hero_id, rewards in sorted(HERO_STORY_REWARDS.items())],
    ]


RULES_SHA256 = hashlib.sha256(
    json.dumps(_rules_payload(), separators=(",", ":"), ensure_ascii=True).encode("ascii")
).hexdigest()


def _valid_id(value: object) -> bool:
    return type(value) is int and 0 < value <= 0xFFFFFFFF


def _owned_hero_rows(own: object) -> dict[int, tuple[int, dict]]:
    """Return unlocked, supported hero forms as id -> (trust level, row)."""
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        return {}
    forms = {hero_id for hero_ids in ARCHIVE_HERO_IDS.values() for hero_id in hero_ids}
    owned: dict[int, tuple[int, dict]] = {}
    for row in own["hero_info_list"]:
        if type(row) is not dict or row.get("unlock") != 1 or type(row.get("unlock")) is not int:
            continue
        trust = row.get("trust")
        if type(trust) is not dict:
            continue
        base = row.get("hero_base_info")
        hero_id = base.get("id") if type(base) is dict else None
        trust_level = trust.get("level")
        if (_valid_id(hero_id) and hero_id in forms
                and type(trust_level) is int and trust_level >= 0):
            owned[hero_id] = (trust_level, row)
    return owned


def _archive_id_for_hero(hero_id: int) -> int | None:
    for archive_id, hero_ids in ARCHIVE_HERO_IDS.items():
        if hero_id in hero_ids:
            return archive_id
    return None


def _archive_row(own: object, archive_id: int) -> dict | None:
    if type(own) is not dict or type(own.get("archives")) is not list:
        return None
    for row in own["archives"]:
        if type(row) is dict and row.get("archive_id") == archive_id:
            return row
    return None


def _is_viewed(entry: object) -> bool:
    return type(entry) is dict and entry.get("is_viewed") is True


def _video_story_ids(value: object) -> set[int]:
    """Extract story IDs from the repeated 14009 video_list field."""
    result: set[int] = set()
    if type(value) is not list:
        return result
    for entry in value:
        if _valid_id(entry):
            result.add(entry)
        elif type(entry) is dict:
            for field in ("story_id", "plot_id", "video_id", "id"):
                story_id = entry.get(field)
                if _valid_id(story_id):
                    result.add(story_id)
                    break
    return result


def _indexed_entry(rows: object, field: str, expected: int) -> dict | None:
    if type(rows) is not list:
        return None
    return next((row for row in rows
                 if type(row) is dict and row.get(field) == expected
                 and type(row.get(field)) is int), None)


def _merge_indexed_entry(rows: object, field: str, expected: int) -> list | None:
    """Ensure one repeated row exists, preserving present fields and flags."""
    if rows is None:
        rows = []
    if type(rows) is not list:
        return None
    if _indexed_entry(rows, field, expected) is None:
        rows.append({field: expected, "is_viewed": False})
    rows.sort(key=lambda row: (0, row[field]) if type(row) is dict
              and type(row.get(field)) is int else (1, 0))
    return rows


def _super_gate_met(owned: dict[int, tuple[int, dict]], archive_id: int, slot: int) -> bool:
    minimum = SUPER_MIN_TRUST.get(slot)
    if minimum is None:
        return False
    return any(
        trust_level >= minimum
        for hero_id, (trust_level, _row) in owned.items()
        if hero_id in ARCHIVE_HERO_IDS.get(archive_id, ())
    )


def hero_story_eligible(own: dict, hero_id: int) -> bool:
    """Return whether the exact unlocked hero form passes the 71108 story gate.

    Read status is a separate server flag; this predicate answers the static
    ownership/trust gate and does not change truth after a story is viewed.
    """
    if (not _valid_id(hero_id) or _archive_id_for_hero(hero_id) is None
            or hero_id not in HERO_STORY_REWARDS):
        return False
    hero = _owned_hero_rows(own).get(hero_id)
    return hero is not None and hero[0] >= HERO_STORY_MIN_TRUST


def super_story_eligible(own: dict, story_id: int) -> bool:
    """Return whether a super story can be started under the visible UI gates.

    Besides the per-slot owned-form trust condition, video_list must contain
    this archive's ordinary plot IDs, and every earlier super slot must have
    its nested is_viewed flag set.
    """
    rule = SUPER_STORY_PICTURES.get(story_id) if _valid_id(story_id) else None
    if rule is None:
        return False
    archive_id, slot, _pictures = rule
    owned = _owned_hero_rows(own)
    if not _super_gate_met(owned, archive_id, slot):
        return False
    archive = _archive_row(own, archive_id)
    if archive is None:
        return False
    normal_story_ids = {
        story_id for story_id, story_rule in STORY_RULES.items()
        if story_rule[0] == archive_id
    }
    if not normal_story_ids.issubset(_video_story_ids(archive.get("video_list"))):
        return False
    if slot <= 1:
        return True
    super_rows = archive.get("super_heart_link_list")
    return all(
        _is_viewed(_indexed_entry(super_rows, "index", previous_slot))
        for previous_slot in range(1, slot)
    )


def sync_archive_unlocks(own: dict) -> None:
    """Merge eligible 71111/71113 rows into a cloned 14009 value dictionary.

    New rows are created only for owned forms that meet their static trust
    threshold. Existing row objects and read flags are left untouched. The
    method is intentionally in-memory only; it performs no RPC or persistence.
    """
    owned = _owned_hero_rows(own)
    if not owned or type(own) is not dict or type(own.get("archives")) is not list:
        return
    archives_by_id = {
        row.get("archive_id"): row
        for row in own["archives"]
        if type(row) is dict and _valid_id(row.get("archive_id"))
    }
    for hero_id, (trust_level, _hero_row) in owned.items():
        if trust_level < HERO_STORY_MIN_TRUST or hero_id not in HERO_STORY_REWARDS:
            continue
        archive_id = _archive_id_for_hero(hero_id)
        archive = archives_by_id.get(archive_id)
        if archive is None:
            continue
        story_rows = _merge_indexed_entry(
            archive.get("hero_story_list"), "hero_id", hero_id
        )
        if story_rows is not None:
            archive["hero_story_list"] = story_rows
    for _story_id, (archive_id, slot, _pictures) in SUPER_STORY_PICTURES.items():
        if not _super_gate_met(owned, archive_id, slot):
            continue
        archive = archives_by_id.get(archive_id)
        if archive is None:
            continue
        super_rows = _merge_indexed_entry(
            archive.get("super_heart_link_list"), "index", slot
        )
        if super_rows is not None:
            archive["super_heart_link_list"] = super_rows


def wallpaper_eligible(own: dict, archive_id: int, wallpaper_type: int, item_id: int) -> bool:
    """Pure 71106 wall/illustration eligibility for evidenced item types.

    ArchiveTools.CheckWallPaperIsUnlock checks type 1 against the exact
    hero's unlocked state and type 2 through GetHasOwnedSkin. Type 3 checks
    IllustratedData state, which is not part of the current 14009 seed shape,
    so this helper returns False for it rather than inferring ownership.
    """
    if not _valid_id(archive_id) or not _valid_id(item_id) or type(wallpaper_type) is not int:
        return False
    if wallpaper_type == 1:
        if item_id not in ARCHIVE_HERO_IDS.get(archive_id, ()):
            return False
        hero = _owned_hero_rows(own).get(item_id)
        return hero is not None
    if wallpaper_type == 2:
        if type(own) is not dict or type(own.get("hero_info_list")) is not list:
            return False
        for hero in own["hero_info_list"]:
            if type(hero) is not dict or type(hero.get("unlocked_skin")) is not list:
                continue
            if any(type(skin) is dict and skin.get("skin_id") == item_id
                   and type(skin.get("skin_id")) is int
                   for skin in hero["unlocked_skin"]):
                return True
        return False
    return False
