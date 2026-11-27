"""Pure teaching-stage NPC player fixtures built from the pinned catalog.

This module constructs battle-player response data only. It does not authorize
stage entry, persist heroes, grant ownership, or connect a runtime route.
"""
from copy import deepcopy

from v5_server.business import h08_battle_player
from v5_server.business import h08_chapter19_map
from v5_server.business import h09_teaching_data


SOURCE_DATA_SHA256 = "fa21fe2629c300ad429979c5a2d69a3f59b38c3d3b2c7228a68a4dc1624d133c"
if h09_teaching_data.DATA_SHA256 != SOURCE_DATA_SHA256:
    raise RuntimeError("teaching-player-source-data-mismatch")

LEGACY_STAGE_ID = 4031170
LEGACY_STANDARD_SYSTEM_ID = 117001
MIN_ENTRY_USER_LEVEL = h09_teaching_data.get_chapter_client(402)["level"]
MAX_ENTRY_USER_LEVEL = 100
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_COMMON_FIELDS = frozenset({
    "dest", "type", "activity_id", "battle_times", "index", "battle_vs",
    "cooperate_unique_skill_id", "cooperate_unique_skill_level", "hero_list",
    "mimir_info", "opts",
})
# p54_pb.enter_battle_common_info.opts is repeated. Its empty value has no
# protobuf wire entries, so a decoded normal request may omit the key.
_COMMON_FIELDS_ALLOWED_MISSING = frozenset({"opts"})
_EQUIPMENT_REFERENCE_FIELDS = (
    "weapon_key", "equip_list", "equip_pool_list", "astrolabe_id",
    "astrolabe_suit_id", "equip_exclusive_id_list", "equip_exclusive_lv_list",
)


class TeachingPlayerError(ValueError):
    """The requested teaching NPC team is outside the static player contract."""


def _fail(code):
    raise TeachingPlayerError("teaching-player-" + code)


def _uint(value, maximum=_UINT32_MAX, *, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def _normalized_trial_data(npc):
    """Adapt the pinned teaching rows to chapter19_map.trial_hero's input shape."""
    if type(npc) is not dict:
        _fail("npc-row-invalid")
    standard = npc.get("standard_system")
    hero = npc.get("hero_cfg")
    hero_level = npc.get("hero_level_row")
    weapon_level = npc.get("weapon_level_row")
    if (type(standard) is not dict or type(hero) is not dict
            or type(hero_level) is not dict or type(weapon_level) is not dict):
        _fail("npc-config-missing")

    standard_id = standard.get("id")
    owner_id = standard.get("hero_id")
    hero_level_id = standard.get("hero_lv")
    weapon_level_id = standard.get("weapon_level")
    if (not _uint(standard_id, minimum=1) or not _uint(owner_id, minimum=1)
            or not _uint(hero_level_id, minimum=1) or not _uint(weapon_level_id, minimum=1)
            or npc.get("id") != standard_id or npc.get("owner_id") != owner_id
            or hero.get("id") != owner_id):
        _fail("npc-config-mismatch")
    if hero_level_id == weapon_level_id:
        _fail("npc-level-config-key-collision")

    for field in _EQUIPMENT_REFERENCE_FIELDS:
        if field not in standard or standard[field]:
            _fail("npc-equipment-reference-present")

    normalized = {
        "standard": {str(standard_id): deepcopy(standard)},
        "heroes": {str(owner_id): deepcopy(hero)},
        "levels": {
            str(hero_level_id): deepcopy(hero_level),
            str(weapon_level_id): deepcopy(weapon_level),
        },
        # Every referenced equipment/pool field is empty in this catalog.
        # Empty lookup tables make accidental future references fail closed.
        "equip_stars": {},
        "pools": {},
        "equip_exp_by_level": {},
    }
    return standard_id, normalized


def native_cards(stage_id):
    """Build detached NPC hero cards for any catalog stage, including 6020304.

    This is a static constructor, not stage-entry authorization. Unknown integer
    stage IDs return ``None``; non-integer IDs (including ``bool``) raise
    ``TypeError`` through the pinned catalog getter.
    """
    stage = h09_teaching_data.get_stage(stage_id)
    if stage is None:
        return None
    players = h09_teaching_data.get_stage_npcs(stage_id)
    if type(players) is not list:
        _fail("stage-npc-rows-invalid")
    if any(type(row) is not dict for row in players):
        _fail("stage-npc-rows-invalid")

    ordered = sorted(players, key=lambda row: row["slot"])
    slots = [row.get("slot") for row in ordered]
    if (any(not _uint(slot, minimum=1) for slot in slots)
            or len(set(slots)) != len(slots)):
        _fail("stage-npc-slot-invalid")

    cards = []
    for row in ordered:
        standard_id, normalized = _normalized_trial_data(row.get("npc"))
        cards.append(h08_chapter19_map.trial_hero(standard_id, normalized))
    return cards


def _active_stage(stage_id):
    if not _uint(stage_id, minimum=1):
        _fail("stage-id-invalid")
    stage = h09_teaching_data.get_stage(stage_id)
    if stage is None:
        _fail("stage-unknown")
    membership = stage.get("chapter_membership")
    if (type(membership) is not dict or membership.get("status") != "member"
            or membership.get("chapter_ids") not in ([402], [403])):
        _fail("stage-not-chapter-member")
    kind = stage.get("kind")
    expected_type = {"base": 12, "hero": 13}.get(kind)
    expected_chapter = {"base": 402, "hero": 403}.get(kind)
    if (expected_type is None or stage.get("type") != expected_type
            or membership["chapter_ids"] != [expected_chapter]
            or stage.get("dest") != stage_id):
        _fail("stage-kind-type-mismatch")
    return stage


def _validate_identity(player_id, channel, server):
    if not _uint(player_id, _UINT64_MAX, minimum=1):
        _fail("player-id-invalid")
    if not _uint(channel):
        _fail("channel-invalid")
    if not _uint(server):
        _fail("server-invalid")


def _user_level(values):
    if type(values) is not dict:
        _fail("values-invalid")
    provider = values.get(12009)
    if type(provider) is not dict:
        _fail("user-provider-missing")
    level = provider.get("user_level")
    if (not _uint(level) or not MIN_ENTRY_USER_LEVEL <= level <= MAX_ENTRY_USER_LEVEL):
        _fail("user-level-invalid")
    return level


def _expected_standard_ids(stage):
    refs = stage.get("npc_refs")
    if type(refs) is not list or any(type(row) is not dict for row in refs):
        _fail("stage-npc-refs-invalid")
    ordered = sorted(refs, key=lambda row: row.get("slot", -1))
    slots = [row.get("slot") for row in ordered]
    standard_ids = [row.get("standard_system_id") for row in ordered]
    if (not ordered or any(not _uint(slot, minimum=1) for slot in slots)
            or len(set(slots)) != len(slots)
            or any(not _uint(ident, minimum=1) for ident in standard_ids)):
        _fail("stage-npc-refs-invalid")
    return standard_ids


def _validate_common(stage, common):
    if type(common) is not dict:
        _fail("common-fields-invalid")
    present_fields = set(common)
    if (present_fields - _COMMON_FIELDS
            or _COMMON_FIELDS - present_fields - _COMMON_FIELDS_ALLOWED_MISSING):
        _fail("common-fields-invalid")
    stage_id = stage["id"]
    native = stage["native"]
    if stage["type"] not in (12, 13):
        _fail("stage-type-invalid")
    combo_id = native.get("combo_skill_id", 0)
    if not _uint(combo_id):
        _fail("stage-combo-invalid")
    expected_scalars = {
        "dest": stage_id,
        "type": stage["type"],
        "activity_id": 0,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
        "cooperate_unique_skill_id": combo_id,
        "cooperate_unique_skill_level": 1,
    }
    for field, expected in expected_scalars.items():
        value = common.get(field)
        if type(value) is not int or value != expected:
            _fail("common-" + field.replace("_", "-") + "-invalid")

    expected_ids = _expected_standard_ids(stage)
    team = common.get("hero_list")
    if type(team) is not list or len(team) != len(expected_ids):
        _fail("team-size-invalid")
    for row, standard_id in zip(team, expected_ids):
        if type(row) is not dict or set(row) != {"hero_id", "hero_type", "owner_id"}:
            _fail("team-entry-invalid")
        if (type(row["hero_id"]) is not int or row["hero_id"] != standard_id
                or type(row["hero_type"]) is not int or row["hero_type"] != 2
                or type(row["owner_id"]) is not int or row["owner_id"] != 0):
            _fail("team-entry-mismatch")

    mimir = common.get("mimir_info")
    if (type(mimir) is not list or len(mimir) != 1
            or type(mimir[0]) is not dict
            or set(mimir[0]) != {"mimir_id", "hero_id"}
            or type(mimir[0]["mimir_id"]) is not int or mimir[0]["mimir_id"] != 0
            or type(mimir[0]["hero_id"]) is not int or mimir[0]["hero_id"] != 0):
        _fail("mimir-info-invalid")
    opts = common.get("opts", [])
    if type(opts) is not list or opts != []:
        _fail("opts-invalid")
    return expected_ids


def build_player(values, common, player_id, channel, server):
    """Return a ``p54_pb.sc_54003`` player body for a real chapter member.

    The captured 4031170 NPC entry is delegated unchanged to the original h08
    builder. Other members use native hero-standard rows at local skill level
    and are limited to the explicitly bounded account level policy.
    """
    if type(common) is not dict:
        _fail("common-info-invalid")
    stage_id = common.get("dest")
    if not _uint(stage_id, minimum=1):
        _fail("stage-id-invalid")
    stage = _active_stage(stage_id)

    if stage_id == LEGACY_STAGE_ID:
        if _expected_standard_ids(stage) != [LEGACY_STANDARD_SYSTEM_ID]:
            _fail("legacy-stage-reference-mismatch")
        return h08_battle_player.build_hero_trial_player(
            values, common, player_id, channel=channel, server=server)

    _validate_identity(player_id, channel, server)
    user_level = _user_level(values)
    _validate_common(stage, common)
    cards = native_cards(stage_id)
    if type(cards) is not list or len(cards) != len(stage["npc_refs"]):
        _fail("stage-cards-invalid")
    return {
        "player_info": {
            "player_id": player_id,
            "player_battle_info": {
                "channel": channel,
                "server": server,
                "level": user_level,
                "hero_list": deepcopy(cards),
            },
        },
    }


__all__ = [
    "LEGACY_STAGE_ID", "LEGACY_STANDARD_SYSTEM_ID", "MAX_ENTRY_USER_LEVEL",
    "MIN_ENTRY_USER_LEVEL", "SOURCE_DATA_SHA256", "TeachingPlayerError",
    "build_player", "native_cards",
]
