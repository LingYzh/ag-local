"""Build the own-player payload for the bounded seizure battle flow."""
from __future__ import annotations

from copy import deepcopy

from v5_server.business import h07_chips as _chips
from v5_server.business import h07_chips_rules as _chip_rules
from v5_server.business import h07_formations as _formations
from v5_server.business import h07_formations_rules as _formation_rules
from v5_server.business import h08_prologue_rules as _prologue_rules


class BattlePlayerError(ValueError):
    """The requested team cannot be represented from current owned providers."""


_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_MAX_BATTLE_HEROES = 3
_HERO_TYPE_OWN = 1

# Current H07 snapshot providers do not include a dorm-level source. All 15
# heroes in the five reviewed seizure 54003 samples had dorm_level=0, so this
# is an evidence-backed compatibility value for this supported flow only. It
# is not a computed dorm level and does not apply dorm bonuses.
_CAPTURED_DORM_LEVEL_COMPATIBILITY = 0

_BATTLE_EQUIP_FIELDS = (
    "equip_id", "prefab_id", "exp", "hero_id", "is_lock",
    "now_break_level", "race",
)


def _fail(code: str) -> None:
    raise BattlePlayerError("battle-player-" + code)


def _uint(value: object, maximum: int = _UINT32_MAX, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _provider(values: object, command: int, row_name: str) -> dict:
    if type(values) is not dict:
        _fail("providers-invalid")
    value = values.get(command)
    if type(value) is not dict:
        _fail(row_name + "-provider-missing")
    return value


def _request_heroes(common: object, player_id: int) -> list[int]:
    if type(common) is not dict:
        _fail("common-info-invalid")
    rows = common.get("hero_list")
    if type(rows) is not list or not 1 <= len(rows) <= _MAX_BATTLE_HEROES:
        _fail("team-size-invalid")

    hero_ids = []
    for row in rows:
        if type(row) is not dict or set(row) - {"hero_id", "owner_id", "hero_type"}:
            _fail("team-entry-invalid")
        hero_id = row.get("hero_id")
        if not _uint(hero_id, minimum=1):
            _fail("team-hero-id-invalid")
        if row.get("hero_type") != _HERO_TYPE_OWN or type(row.get("hero_type")) is not int:
            _fail("team-hero-type-unsupported")
        if "owner_id" in row:
            owner_id = row["owner_id"]
            if not _uint(owner_id, _UINT64_MAX) or owner_id not in (0, player_id):
                _fail("team-owner-mismatch")
        if hero_id in hero_ids:
            _fail("team-hero-duplicate")
        hero_ids.append(hero_id)
    return hero_ids


def _owned_combo_level(values: dict, combo_id: int) -> int:
    """Use the cold 73001 level; the client defaults an absent skill to one."""
    if 73001 not in values:
        return 1
    provider = values[73001]
    info = provider.get("info") if type(provider) is dict else None
    rows = info.get("skill_list", []) if type(info) is dict else None
    if type(rows) is not list:
        _fail("cooperate-skill-provider-invalid")
    seen = set()
    result = 1
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("id"), minimum=1)
                or row["id"] in seen or not _uint(row.get("level"), minimum=1)
                or row["level"] > 3):
            _fail("cooperate-skill-provider-invalid")
        seen.add(row["id"])
        progress = row.get("progress_list", [])
        if type(progress) is not list:
            _fail("cooperate-skill-provider-invalid")
        progress_ids = set()
        for item in progress:
            if (type(item) is not dict or set(item) != {"id", "times"}
                    or not _uint(item.get("id"), minimum=1)
                    or item["id"] in progress_ids or not _uint(item.get("times"))):
                _fail("cooperate-skill-provider-invalid")
            progress_ids.add(item["id"])
        if row["id"] == combo_id:
            result = row["level"]
    return result


def _validate_loadout(common: dict, player_ids: list[int], values: dict,
                      own_provider: dict) -> None:
    combo_id = common.get("cooperate_unique_skill_id")
    combo_level = common.get("cooperate_unique_skill_level")
    if not _uint(combo_id) or not _uint(combo_level):
        _fail("cooperate-skill-invalid")
    if combo_id == 0:
        if combo_level not in (0, 1):
            _fail("cooperate-skill-level-unsupported")
    elif (combo_id not in _formation_rules.COMBO_SKILL_ROLES
          or combo_level != _owned_combo_level(values, combo_id)):
        # Role membership is checked below. Selected levels must match the
        # authoritative replay, including a persisted normal skill upgrade.
        _fail("cooperate-skill-unsupported")

    mimir_rows = common.get("mimir_info")
    if type(mimir_rows) is not list or len(mimir_rows) != 1:
        _fail("mimir-shape-unsupported")
    mimir = mimir_rows[0]
    if type(mimir) is not dict or set(mimir) - {
            "mimir_id", "chip_list", "hero_id", "hero_chip_list"}:
        _fail("mimir-shape-unsupported")
    mimir_id = mimir.get("mimir_id")
    mimir_hero_id = mimir.get("hero_id")
    chips = mimir.get("chip_list", [])
    hero_chips = mimir.get("hero_chip_list", [])
    if (not _uint(mimir_id) or mimir_hero_id != 0 or type(mimir_hero_id) is not int
            or type(chips) is not list or type(hero_chips) is not list or hero_chips):
        _fail("mimir-shape-unsupported")

    generic_chips = []
    selected_hero_chips = []
    seen_chips = set()
    for chip_id in chips:
        if not _uint(chip_id, minimum=1) or chip_id in seen_chips:
            _fail("mimir-chip-invalid")
        seen_chips.add(chip_id)
        config = _chip_rules.CHIPS.get(chip_id)
        if config is None:
            _fail("mimir-chip-unconfigured")
        chip_type = config[0]
        if chip_type == 2:
            generic_chips.append(chip_id)
        elif chip_type == 3:
            subject_hero = config[1]
            if subject_hero not in player_ids:
                _fail("hero-chip-subject-not-selected")
            selected_hero_chips.append((chip_id, subject_hero))
        else:
            _fail("mimir-chip-type-unsupported")

    if len(generic_chips) > _formation_rules.MIMIR_CHIP_LIMIT:
        _fail("mimir-chip-limit-exceeded")
    current_mimir_chips = _chips.mimir_loadout_for_kernel(values, mimir_id)
    if current_mimir_chips is not None and current_mimir_chips != generic_chips:
        _fail("mimir-chip-loadout-mismatch")

    # Reuse the formation RPC's configured combo role checks and Mimir/type-2
    # ownership checks. The battle request accepts owner_id=player_id, while
    # the saved formation normalizer only accepts zero, so pass normalized
    # owned-hero references after _request_heroes has checked ownership shape.
    team = {
        "team_index": 0,
        "hero_list": [{"hero_id": hero_id, "hero_type": _HERO_TYPE_OWN}
                      for hero_id in player_ids],
        "cooperate_unique_skill_id": combo_id,
        "mimir_info": {
            "mimir_id": mimir_id,
            "chip_list": generic_chips,
            "hero_id": 0,
            "hero_chip_list": [],
        },
    }
    normalized = _formations._normalize_team(team)
    if normalized is None:
        _fail("team-loadout-invalid")
    try:
        _formations._validate_ownership(
            {"cont_team": {"teams": [normalized]}}, own_provider, values,
        )
    except ValueError as exc:
        raise BattlePlayerError("battle-player-team-loadout-invalid") from exc

    if selected_hero_chips:
        chip_provider = values.get(50001)
        try:
            _chips._provider(chip_provider)
        except ValueError as exc:
            raise BattlePlayerError("battle-player-hero-chip-state-invalid") from exc
        unlocked = set(chip_provider["unlock_hero_chip"])
        state_by_hero = {row["hero_id"]: set(row.get("secondary", []))
                         for row in chip_provider.get("hero_chip_state", [])}
        for chip_id, hero_id in selected_hero_chips:
            if chip_id not in unlocked:
                _fail("hero-chip-unowned")
            if chip_id not in state_by_hero.get(hero_id, set()):
                _fail("hero-chip-not-installed")


def _owned_heroes(provider: dict) -> dict[int, dict]:
    rows = provider.get("hero_info_list")
    if type(rows) is not list or not rows:
        _fail("heroes-invalid")
    result = {}
    for row in rows:
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("hero-row-invalid")
        hero_id = row["hero_base_info"].get("id")
        if not _uint(hero_id, minimum=1) or hero_id in result:
            _fail("hero-row-invalid")
        result[hero_id] = row
    return result


def _servants(provider: dict) -> dict[int, dict]:
    rows = provider.get("servant_list")
    if type(rows) is not list:
        _fail("servants-invalid")
    result = {}
    for row in rows:
        if type(row) is not dict:
            _fail("servant-row-invalid")
        uid = row.get("uid")
        servant_id = row.get("id")
        stage = row.get("stage")
        if (not _uint(uid, _UINT64_MAX, minimum=1) or uid in result or
                not _uint(servant_id, minimum=1) or not _uint(stage) or
                not _uint(row.get("is_locked"))):
            _fail("servant-row-invalid")
        result[uid] = row
    return result


def _validate_servant_ownership(heroes: dict[int, dict], servants: dict[int, dict]) -> dict[int, int]:
    owners = {}
    for hero_id, row in heroes.items():
        base = row["hero_base_info"]
        weapon = base.get("weapon")
        if type(weapon) is not dict:
            _fail("hero-weapon-invalid")
        uid = weapon.get("servant_uid", 0)
        if not _uint(uid, _UINT32_MAX):
            _fail("hero-servant-uid-invalid")
        if uid == 0:
            if "servant" in base:
                _fail("hero-servant-reference-invalid")
            continue
        if uid not in servants or uid in owners:
            _fail("hero-servant-reference-invalid")
        owners[uid] = hero_id
    return owners


def _equip_rows(provider: dict) -> dict[int, dict]:
    rows = provider.get("equip_list")
    if type(rows) is not list:
        _fail("equipment-invalid")
    result = {}
    for row in rows:
        if type(row) is not dict:
            _fail("equipment-row-invalid")
        equip_id = row.get("equip_id")
        prefab_id = row.get("prefab_id")
        if not _uint(equip_id, minimum=1) or equip_id in result or not _uint(prefab_id, minimum=1):
            _fail("equipment-row-invalid")
        result[equip_id] = row
    return result


def _copy_enchant_slots(value: object) -> list[dict]:
    if type(value) is not list:
        _fail("equipment-enchant-invalid")
    result = []
    seen = set()
    for row in value:
        if type(row) is not dict:
            _fail("equipment-enchant-invalid")
        slot_id = row.get("id")
        effects = row.get("effect_list", [])
        if not _uint(slot_id) or slot_id in seen or type(effects) is not list:
            _fail("equipment-enchant-invalid")
        seen.add(slot_id)
        copied_effects = []
        for effect in effects:
            if (type(effect) is not dict or not _uint(effect.get("id"), minimum=1) or
                    not _uint(effect.get("level"))):
                _fail("equipment-enchant-invalid")
            copied_effects.append({"id": effect["id"], "level": effect["level"]})
        # p13 carries preview_list; p54 has no such field.
        result.append({"id": slot_id, "effect_list": copied_effects})
    return result


def _battle_equipment(hero_id: int, row: dict) -> dict:
    equip_id = row["equip_id"]
    if "hero_id" not in row:
        _fail("equipment-owner-missing")
    owner = row["hero_id"]
    if not _uint(owner, minimum=1) or owner != hero_id:
        _fail("equipment-owner-mismatch")
    result = {}
    for name in _BATTLE_EQUIP_FIELDS:
        if name not in row:
            continue
        value = row[name]
        if name == "is_lock":
            if type(value) is not bool:
                _fail("equipment-row-invalid")
        elif not _uint(value):
            _fail("equipment-row-invalid")
        result[name] = value
    result["equip_id"] = equip_id
    result["prefab_id"] = row["prefab_id"]
    result["enchant_slot_list"] = _copy_enchant_slots(row.get("enchant_slot_list", []))
    # race_preview and enchant preview_list are client-only p13 fields.
    return result


def _hero_base(row: dict, hero_id: int, servants: dict[int, dict]) -> dict:
    source = row.get("hero_base_info")
    if type(source) is not dict:
        _fail("hero-base-invalid")
    if source.get("id") != hero_id:
        _fail("hero-base-id-mismatch")
    required = ("id", "level", "star", "exp", "weapon", "using_skin",
                "break_level", "weapon_module_level", "battle_using_skin")
    for name in required:
        if name not in source:
            _fail("hero-base-incomplete")
    for name in ("id", "level", "star", "exp", "using_skin", "break_level",
                 "weapon_module_level", "battle_using_skin"):
        if not _uint(source[name]):
            _fail("hero-base-invalid")
    weapon = source["weapon"]
    if (type(weapon) is not dict or not _uint(weapon.get("exp")) or
            not _uint(weapon.get("breakthrough"))):
        _fail("hero-weapon-invalid")
    uid = weapon.get("servant_uid", 0)
    if not _uint(uid, _UINT32_MAX):
        _fail("hero-servant-uid-invalid")

    result = deepcopy(source)
    if uid:
        servant = servants.get(uid)
        if servant is None:
            _fail("hero-servant-reference-invalid")
        resolved = {"id": servant["id"], "stage": servant["stage"]}
        current = source.get("servant")
        if type(current) is dict and any(
                current.get(key) != value for key, value in resolved.items() if key in current):
            _fail("hero-servant-reference-mismatch")
        result["servant"] = resolved
    return result


def _battle_hero(
    hero_id: int,
    row: dict,
    equip_by_id: dict[int, dict],
    servants: dict[int, dict],
) -> dict:
    if type(row.get("unlock")) is not int or row["unlock"] != 1:
        _fail("hero-not-owned")
    base = _hero_base(row, hero_id, servants)
    source_slots = row.get("equip", [])
    if type(source_slots) is not list:
        _fail("hero-equipment-invalid")
    slots = []
    seen_pos = set()
    seen_equip = set()
    for slot in source_slots:
        if type(slot) is not dict:
            _fail("hero-equipment-invalid")
        pos, equip_id = slot.get("pos"), slot.get("equip_id")
        if (not _uint(pos, minimum=1) or pos > 6 or pos in seen_pos or
                not _uint(equip_id)):
            _fail("hero-equipment-invalid")
        seen_pos.add(pos)
        # p14 sends all six current slots; equip_id=0 denotes an empty slot.
        if equip_id == 0:
            continue
        if equip_id in seen_equip:
            _fail("hero-equipment-invalid")
        equip = equip_by_id.get(equip_id)
        if equip is None:
            _fail("hero-equipment-missing")
        seen_equip.add(equip_id)
        slots.append((pos, _battle_equipment(hero_id, equip)))
    slots.sort(key=lambda item: item[0])

    trust = row.get("trust")
    if type(trust) is not dict:
        _fail("hero-trust-missing")
    return {
        "hero_base_info": base,
        "hero_type": _HERO_TYPE_OWN,
        "equip_list": [item for _pos, item in slots],
        "dorm_level": _CAPTURED_DORM_LEVEL_COMPATIBILITY,
        "trust": deepcopy(trust),
    }


def build_player(
    values: object,
    common: object,
    player_id: int,
    *,
    channel: int,
    server: int,
) -> dict:
    """Return the p54_pb.sc_54003 body for an own battle team.

    common is the decoded p54_pb.enter_battle_common_info from the 54030
    request. Selection order is preserved. channel and server must come from
    the already validated local SessionConfig.
    """
    if not _uint(player_id, _UINT64_MAX, minimum=1):
        _fail("player-id-invalid")
    if not _uint(channel) or not _uint(server):
        _fail("session-location-invalid")

    requested = _request_heroes(common, player_id)
    own_provider = _provider(values, 14009, "heroes")
    heroes = _owned_heroes(own_provider)
    for hero_id in requested:
        row = heroes.get(hero_id)
        if row is None or type(row.get("unlock")) is not int or row["unlock"] != 1:
            _fail("hero-not-owned")
    _validate_loadout(common, requested, values, own_provider)
    equip_provider = _provider(values, 13009, "equipment")
    servant_provider = _provider(values, 46011, "servants")
    user_provider = _provider(values, 12009, "user")

    user_level = user_provider.get("user_level")
    if not _uint(user_level):
        _fail("user-level-invalid")
    equip_by_id = _equip_rows(equip_provider)
    servants = _servants(servant_provider)
    _validate_servant_ownership(heroes, servants)

    battle_heroes = []
    for hero_id in requested:
        row = heroes.get(hero_id)
        if row is None:
            _fail("hero-not-owned")
        battle_heroes.append(_battle_hero(hero_id, row, equip_by_id, servants))

    return {
        "player_info": {
            "player_id": player_id,
            "player_battle_info": {
                "channel": channel,
                "server": server,
                "hero_list": battle_heroes,
                "level": user_level,
            },
        },
    }


def _prologue_error(code: str) -> None:
    raise BattlePlayerError("prologue-player-" + code)


def _prologue_combo_skill_level(values: object, entry_rules: dict) -> int:
    provider_command = entry_rules.get("cooperate_unique_skill_level_provider")
    combo_id = entry_rules["cooperate_unique_skill_id"]
    default_level = 1
    if type(provider_command) is not int or type(values) is not dict:
        _prologue_error("combo-skill-provider-invalid")
    if provider_command not in values:
        return default_level

    provider = values[provider_command]
    if type(provider) is not dict or set(provider) != {"info"}:
        _prologue_error("combo-skill-provider-invalid")
    info = provider["info"]
    if type(info) is not dict or set(info) - {"skill_list"}:
        _prologue_error("combo-skill-provider-invalid")
    skill_rows = info.get("skill_list", [])
    if type(skill_rows) is not list:
        _prologue_error("combo-skill-provider-invalid")

    seen_skill_ids = set()
    combo_level = default_level
    for row in skill_rows:
        if (type(row) is not dict or
                not {"id", "level"}.issubset(row) or
                set(row) - {"id", "level", "progress_list"}):
            _prologue_error("combo-skill-provider-invalid")
        skill_id = row["id"]
        level = row["level"]
        if not _uint(skill_id, minimum=1) or not _uint(level, minimum=1):
            _prologue_error("combo-skill-provider-invalid")
        if skill_id in seen_skill_ids:
            _prologue_error("combo-skill-provider-duplicate")
        seen_skill_ids.add(skill_id)

        progress_rows = row.get("progress_list", [])
        if type(progress_rows) is not list:
            _prologue_error("combo-skill-provider-invalid")
        seen_progress_ids = set()
        for progress in progress_rows:
            if (type(progress) is not dict or set(progress) != {"id", "times"} or
                    not _uint(progress.get("id"), minimum=1) or
                    not _uint(progress.get("times"))):
                _prologue_error("combo-skill-provider-invalid")
            if progress["id"] in seen_progress_ids:
                _prologue_error("combo-skill-provider-duplicate")
            seen_progress_ids.add(progress["id"])

        if skill_id == combo_id:
            if level > entry_rules["cooperate_unique_skill_max_level"]:
                _prologue_error("combo-skill-provider-invalid")
            combo_level = level
    return combo_level


def _validate_prologue_entry(common: object, player_id: int, values: object) -> dict:
    if type(common) is not dict:
        _prologue_error("common-info-invalid")

    stage_id = common.get("dest")
    if type(stage_id) is not int or stage_id not in _prologue_rules.STAGES:
        _prologue_error("stage-unsupported")
    stage = _prologue_rules.STAGES[stage_id]

    entry_rules = _prologue_rules.ENTRY_RULES[stage_id]
    for field in ("type", "activity_id", "battle_times", "battle_vs",
                  "cooperate_unique_skill_id"):
        expected = entry_rules[field]
        value = common.get(field)
        if type(value) is not int or value != expected:
            _prologue_error("entry-" + field.replace("_", "-") + "-unsupported")

    expected_combo_level = entry_rules["cooperate_unique_skill_level"]
    if expected_combo_level is None:
        expected_combo_level = _prologue_combo_skill_level(values, entry_rules)
    combo_level = common.get("cooperate_unique_skill_level")
    if type(combo_level) is not int or combo_level != expected_combo_level:
        _prologue_error("entry-cooperate-unique-skill-level-unsupported")

    refs = common.get("hero_list")
    if type(refs) is not list or len(refs) != len(stage["standard_ids"]):
        _prologue_error("team-shape-invalid")
    for ref, standard_id in zip(refs, stage["standard_ids"]):
        if type(ref) is not dict or set(ref) - {"hero_id", "hero_type", "owner_id"}:
            _prologue_error("team-entry-invalid")
        if (type(ref.get("hero_id")) is not int or ref["hero_id"] != standard_id or
                type(ref.get("hero_type")) is not int or
                ref["hero_type"] != entry_rules["hero_type"]):
            _prologue_error("team-standard-id-or-order-invalid")
        if "owner_id" in ref:
            owner_id = ref["owner_id"]
            if (not _uint(owner_id, _UINT64_MAX) or
                    owner_id not in (0, player_id)):
                _prologue_error("team-owner-mismatch")

    mimir_rows = common.get("mimir_info")
    expected_mimir = entry_rules["mimir_info"]
    if type(mimir_rows) is not list or len(mimir_rows) != len(expected_mimir):
        _prologue_error("mimir-shape-invalid")
    for actual, expected in zip(mimir_rows, expected_mimir):
        # Protobuf omits empty repeated fields. Only configured empty lists
        # may be absent; nonempty fixed chips and all scalar fields are required.
        optional_empty = {key for key in ("chip_list", "hero_chip_list")
                          if key in expected and expected[key] == []}
        if (type(actual) is not dict or set(actual) - set(expected) or
                set(expected) - set(actual) - optional_empty):
            _prologue_error("mimir-or-chip-loadout-unsupported")
        for key, expected_value in expected.items():
            actual_value = actual.get(key, []) if key in optional_empty else actual[key]
            if key in ("chip_list", "hero_chip_list"):
                if type(actual_value) is not list or actual_value != expected_value:
                    _prologue_error("mimir-or-chip-loadout-unsupported")
            elif type(actual_value) is not int or actual_value != expected_value:
                _prologue_error("mimir-or-chip-loadout-unsupported")
    return stage


def _build_mainline_hybrid_player(values, common, player_id, *, channel, server):
    stage_id = common.get("dest") if type(common) is dict else None
    if stage_id not in _prologue_rules.CHAPTER_MAINLINE_HYBRID_STAGES:
        _prologue_error("stage-unsupported")
    stage = _prologue_rules.STAGES[stage_id]
    trial_data = _prologue_rules.CHAPTER_MAINLINE_TRIAL_DATA_BY_STAGE[stage_id]
    fixed_ids = stage["standard_ids"]
    refs = common.get("hero_list")
    if (type(refs) is not list
            or not len(fixed_ids) <= len(refs) <= len(fixed_ids) + stage["open_slots"]):
        _prologue_error("team-shape-invalid")

    fixed_common = dict(common)
    fixed_common["hero_list"] = refs[:len(fixed_ids)]
    _validate_prologue_entry(fixed_common, player_id, values)

    owned_refs = refs[len(fixed_ids):]
    for ref in owned_refs:
        if (type(ref) is not dict or set(ref) - {"hero_id", "hero_type", "owner_id"}
                or not _uint(ref.get("hero_id"), minimum=1)
                or type(ref.get("hero_type")) is not int or ref["hero_type"] != _HERO_TYPE_OWN):
            _prologue_error("team-entry-invalid")
        if "owner_id" in ref and (
                not _uint(ref["owner_id"], _UINT64_MAX)
                or ref["owner_id"] not in (0, player_id)):
            _prologue_error("team-owner-mismatch")

    trial_data = trial_data["standard"]
    fixed_hero_ids = {
        trial_data[str(standard_id)]["hero_id"] for standard_id in fixed_ids
    }
    if any(ref["hero_id"] in fixed_hero_ids for ref in owned_refs):
        _prologue_error("team-trial-owned-hero-duplicate")

    own_cards = []
    player_level = _provider(values, 12009, "user").get("user_level")
    if not _uint(player_level):
        _prologue_error("user-level-invalid")
    if owned_refs:
        owned_common = dict(common)
        owned_common["hero_list"] = owned_refs
        # Some mainline hybrid entries define the combo/Mimir loadout for the
        # fixed trial team. Validate local heroes through the existing owned
        # hero/loadout path without treating that fixed trial loadout as the
        # player's saved formation.
        entry_rules = _prologue_rules.ENTRY_RULES[stage_id]
        if entry_rules["cooperate_unique_skill_id"] != 0 or entry_rules["mimir_info"][0].get("mimir_id"):
            owned_common["cooperate_unique_skill_id"] = 0
            owned_common["cooperate_unique_skill_level"] = 1
            owned_common["mimir_info"] = [{"mimir_id": 0, "hero_id": 0}]
        owned_player = build_player(
            values, owned_common, player_id, channel=channel, server=server,
        )
        own_cards = owned_player["player_info"]["player_battle_info"]["hero_list"]
        player_level = owned_player["player_info"]["player_battle_info"]["level"]

    trial_cards = [_prologue_trial_hero(ident, stage_id=stage_id) for ident in fixed_ids]
    return {"player_info": {"player_id": player_id, "player_battle_info": {
        "channel": channel, "server": server, "level": player_level,
        "hero_list": trial_cards + own_cards,
    }}}


def _prologue_trial_hero(standard_id: int, *, stage_id: int | None = None) -> dict:
    if stage_id in _prologue_rules.CHAPTER_MAINLINE_TRIAL_DATA_BY_STAGE:
        from v5_server.business import h08_chapter19_map
        return h08_chapter19_map.trial_hero(
            standard_id, _prologue_rules.CHAPTER_MAINLINE_TRIAL_DATA_BY_STAGE[stage_id],
        )
    if standard_id in (107, 305):
        from v5_server.business import h08_chapter19_map
        return h08_chapter19_map.trial_hero(
            standard_id, _prologue_rules.CHAPTER_FIVE_TRIAL_DATA,
        )
    if standard_id in (100101, 109, 116603):
        from v5_server.business import h08_chapter19_map
        return h08_chapter19_map.trial_hero(
            standard_id, _prologue_rules.CHAPTER_EARLY_TRIAL_DATA,
        )
    if standard_id == 109:
        from v5_server.business import h08_chapter19_map
        return h08_chapter19_map.trial_hero(
            standard_id, _prologue_rules.CHAPTER_THREE_TRIAL_DATA,
        )
    if standard_id in (101, 103, 104, 301, 319, 320):
        from v5_server.business import h08_chapter19_map
        return h08_chapter19_map.trial_hero(
            standard_id, _prologue_rules.CHAPTER_FOUR_TRIAL_DATA,
        )
    if standard_id in (111, 112, 113, 115):
        from v5_server.business import h08_chapter19_map
        return h08_chapter19_map.trial_hero(
            standard_id, _prologue_rules.CHAPTER_SIX_TRIAL_DATA,
        )
    if standard_id == 114:
        from v5_server.business import h08_chapter19_map
        return h08_chapter19_map.trial_hero(
            standard_id, _prologue_rules.CHAPTER_SEVEN_EIGHT_TRIAL_DATA,
        )
    template = _prologue_rules.TRIAL_HEROES.get(standard_id)
    if type(template) is not dict:
        _prologue_error("trial-template-missing")

    skill_ids = template["skill_ids"]
    skill_avoids = set(template["skill_avoid"])
    slot_additions = template["star_slot_additions"]
    if len(skill_ids) != 6 or len(slot_additions) != 5:
        _prologue_error("trial-skill-template-invalid")

    skills = []
    for index, skill_id in enumerate(skill_ids, start=1):
        if type(skill_id) is not int or skill_id < 0:
            _prologue_error("trial-skill-template-invalid")
        if skill_id in skill_avoids:
            skill_level = 1
        elif index <= len(slot_additions):
            skill_level = template["skill_base_level"] + slot_additions[index - 1]
        else:
            skill_level = template["skill_base_level"]
        skills.append({"skill_id": skill_id, "skill_level": skill_level})

    skill_elements = template["skill_element"]
    if len(skill_elements) != 5:
        _prologue_error("trial-skill-attribute-template-invalid")

    hero_base = {
        "id": standard_id,
        "level": template["hero_level"],
        "star": template["star"],
        "exp": template["hero_exp"],
        "using_skin": template["skin_id"],
        "battle_using_skin": _prologue_rules.SAMPLE_COMPATIBILITY["values"][
            "battle_using_skin"],
        "break_level": template["break_level"],
        "weapon_module_level": template["weapon_module_level"],
        "weapon": {
            "breakthrough": template["weapon_breakthrough"],
            "exp": template["weapon_exp"],
            "servant_uid": 0,
        },
        "servant": deepcopy(_prologue_rules.SAMPLE_COMPATIBILITY["values"][
            "no_weapon_key_servant"]),
        "skill": skills,
        "skill_intensify_attribute_list": [
            {"index": index, "level": level}
            for index, level in enumerate(skill_elements, start=1)
        ],
    }
    return {
        "hero_base_info": hero_base,
        "hero_type": 2,
        "dorm_level": _prologue_rules.SAMPLE_COMPATIBILITY["values"]["dorm_level"],
        "main_damage_type": _prologue_rules.SAMPLE_COMPATIBILITY["values"][
            "main_damage_type"],
    }


def build_prologue_player(
    values: object,
    common: object,
    player_id: int,
    *,
    channel: int,
    server: int,
) -> dict:
    """Build p54 sc_54003 for fixed prologue and chapter battle stages.

    The type-2 trial heroes are produced from the pinned static templates.
    Values observed only in the wire samples remain explicit, bounded
    compatibility defaults in h08_prologue_rules.SAMPLE_COMPATIBILITY.
    """
    if not _uint(player_id, _UINT64_MAX, minimum=1):
        _prologue_error("player-id-invalid")
    if not _uint(channel) or not _uint(server):
        _prologue_error("session-location-invalid")

    from v5_server.business import h09_chapter_empty_team
    if type(common) is dict and common.get("dest") in h09_chapter_empty_team.STAGES:
        try:
            h09_chapter_empty_team.validate_entry(common)
        except ValueError as error:
            _prologue_error(str(error))
        user_level = _provider(values, 12009, "user").get("user_level")
        if not _uint(user_level):
            _prologue_error("user-level-invalid")
        return {
            "player_info": {
                "player_id": player_id,
                "player_battle_info": {
                    "channel": channel,
                    "server": server,
                    "level": user_level,
                    "hero_list": [],
                },
            },
        }

    from v5_server.business import h08_chapter19_map
    from v5_server.business import h08_chapter_v2_map
    trial_stages = dict(h08_chapter19_map.TRIAL_STAGES)
    trial_stages.update(h08_chapter_v2_map.TRIAL_STAGES)
    if type(common) is dict and common.get('dest') in trial_stages:
        selected = h08_chapter19_map.validate_trial_team(common['dest'], common, player_id, trial_stages)
        trial_data = (h08_chapter_v2_map.rules.TRIAL_DATA if common['dest'] in h08_chapter_v2_map.TRIAL_STAGES
                      else h08_chapter19_map.rules.TRIAL_DATA)
        if (common.get('cooperate_unique_skill_id', 0) != 0
                or common.get('cooperate_unique_skill_level', 0) not in (0, 1)):
            _prologue_error('chapter19-combo-unsupported')
        rows = common.get('mimir_info', [])
        if type(rows) is not list or len(rows) > 1 or any(
                type(row) is not dict or row.get('mimir_id', 0) != 0 or row.get('hero_id', 0) != 0
                or row.get('chip_list', []) or row.get('hero_chip_list', []) for row in rows):
            _prologue_error('chapter19-mimir-unsupported')
        level = _provider(values, 12009, 'user').get('user_level')
        if not _uint(level):
            _prologue_error('user-level-invalid')
        return {'player_info': {'player_id': player_id, 'player_battle_info': {
            'channel': channel, 'server': server, 'level': level,
            'hero_list': [h08_chapter19_map.trial_hero(ident, trial_data) for ident in selected]}}}

    if type(common) is dict and common.get("dest") in (
            _prologue_rules.CHAPTER_MAINLINE_HYBRID_STAGES):
        return _build_mainline_hybrid_player(
            values, common, player_id, channel=channel, server=server,
        )

    if type(common) is dict and common.get("dest") in (
            {1030108, 1030109} | h08_chapter19_map.OWNED_STAGES
            | h08_chapter_v2_map.OWNED_STAGES | _prologue_rules.CHAPTER_MAINLINE_OWNED_STAGES):
        for field, expected in (("type", 1), ("activity_id", 0),
                                ("battle_times", 1), ("battle_vs", 305)):
            if type(common.get(field)) is not int or common[field] != expected:
                _prologue_error("entry-" + field + "-unsupported")
        free_slots = _prologue_rules.CHAPTER_MAINLINE_OPEN_SLOTS.get(common["dest"])
        refs = common.get("hero_list")
        if free_slots and (type(refs) is not list or len(refs) > free_slots):
            _prologue_error("team-shape-invalid")
        return build_player(values, common, player_id, channel=channel, server=server)

    stage = _validate_prologue_entry(common, player_id, values)
    user_provider = _provider(values, 12009, "user")
    user_level = user_provider.get("user_level")
    if not _uint(user_level):
        _prologue_error("user-level-invalid")

    return {
        "player_info": {
            "player_id": player_id,
            "player_battle_info": {
                "channel": channel,
                "server": server,
                "hero_list": [
                    _prologue_trial_hero(standard_id, stage_id=common.get("dest"))
                    for standard_id in stage["standard_ids"]
                ],
                "level": user_level,
            },
        },
    }


def build_hero_trial_player(values, common, player_id, *, channel, server):
    """Build the one captured 117001 NPC card; never borrow account hero data."""
    if not _uint(player_id, _UINT64_MAX, minimum=1) or not _uint(channel) or not _uint(server):
        _fail('hero-trial-identity-invalid')
    if type(common) is not dict:
        _fail('hero-trial-common-invalid')
    expected = {'type': 13, 'dest': 4031170, 'activity_id': 0, 'battle_times': 1,
                'index': 0, 'battle_vs': 305, 'cooperate_unique_skill_id': 0,
                'cooperate_unique_skill_level': 1}
    if any(type(common.get(k)) is not int or common[k] != v for k, v in expected.items()):
        _fail('hero-trial-common-invalid')
    if (common.get('hero_list') != [{'hero_id': 117001, 'owner_id': 0, 'hero_type': 2}]
            or common.get('mimir_info') != [{'mimir_id': 0, 'hero_id': 0}]
            or common.get('opts', [])):
        _fail('hero-trial-team-invalid')
    user = _provider(values, 12009, 'user')
    if not _uint(user.get('user_level')):
        _fail('hero-trial-level-invalid')
    card = {'hero_base_info': {
        'id': 117001, 'level': 80, 'star': 600, 'exp': 752610,
        'skill': [{'skill_id': ident, 'skill_level': 35 if i < 5 else 1}
                  for i, ident in enumerate((1170101, 1170201, 1170202, 1170203, 1170209, 1170305))],
        'weapon': {'exp': 99800, 'breakthrough': 4, 'servant_uid': 0},
        'servant': {'id': 0, 'stage': 0}, 'using_skin': 1170, 'break_level': 6,
        'weapon_module_level': 0, 'skill_intensify_attribute_list': [
            {'index': i, 'level': 0} for i in range(1, 6)], 'battle_using_skin': 0},
        'hero_type': 2, 'dorm_level': 0, 'main_damage_type': 4}
    return {'player_info': {'player_id': player_id, 'player_battle_info': {
        'channel': channel, 'server': server, 'hero_list': [card], 'level': user['user_level']}}}


__all__ = ["BattlePlayerError", "build_player", "build_prologue_player", "build_hero_trial_player"]
