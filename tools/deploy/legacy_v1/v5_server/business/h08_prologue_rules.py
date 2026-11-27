"""Frozen, config-derived rules for supported new-prologue trial stages.

The trial templates below are generated from pinned client constants. The
1030001/2 templates are cross-checked against the 54003 wire sample; templates
for later stages are config-derived and identified as inferred. Compatibility
defaults absent from standard-hero tables are recorded separately and are not
attributed to HSS.
"""
from __future__ import annotations

from hashlib import sha256
import json


SOURCE_SHA256 = {
    "qa/h08-battle-next-20261022/session-research/client-assets-story-20261022-a/BattleChapterStageCfg.lua.bytes": "e8c15891bc027d64515e479409e8c3a99bef7c061f09d518c56ba9d05a42cecb",
    "qa/h08-battle-next-20261022/session-research/client-assets-story-20261022-a/ChapterCfg.lua.bytes": "858712a01355e8b64b3dd5e4f4f14f300104000ec65c505793753b53a6024743",
    "qa/h07/prologue-player-current-assets-20261023/HeroStandardSystemCfg.lua.bytes": "a8dcc460692082d98097416b69eec46e18b87146cf546edd1bae10292870bdc6",
    "qa/h07/prologue-player-current-assets-20261023/HeroCfg.lua.bytes": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
    "qa/h07/formations-rules-20261022/ComboSkillCfg.lua.bytes": "eb46ac65477d8928e2b718b4ba9cb5907ddb6a97e300cbacb6ed2dc6c7330412",
    "qa/h07/current-chip-contract-20261022-a/ChipCfg.lua.bytes": "445e3d60b1cee20c85f4671388b5dae4e25c1e67032c365b2df996933d776223",
    "qa/h07/current-progression-star-20261018-a/HeroStarUpTemplateCfg.lua.bytes": "71f0b1c79c1c40cdddac4baff952c76dd1675ab5750d6f58655cdbfdbc10ee94",
    "qa/h07/current-progression-cfg-20261018-a/HeroStarSkillCfg.lua.bytes": "47d33e2dac20b38fe5e46c014e8d343610404839944f7d803ec0b1f68ae0b6ce",
    "qa/h07/current-exp-contract-20261021-a/GameLevelSetting.lua.bytes": "abb05af2e7541892f47d399b9a0ea383a044c3adb2ad52c54399d639ced0a4b6",
    "qa/h07/current-exp-contract-20261021-a/HeroTools.lua.bytes": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
    "qa/h07/prologue-player-template-assets-20261023/BattleTeamDataTemplate.lua.bytes": "0318657f6746d23fc183141fd6bd2e16f0ba5d7d2d311431724e1bcbeae5b552",
    "qa/h07/prologue-player-template-assets-20261023/CooperationHeroDataTemplate.lua.bytes": "d8d0a47374a32c66a1b6e99eababbd1c1317051275deeb704f8c1cce4c1ec5e4",
    "qa/h07/prologue-player-template-assets-20261023/TemplateHeroDataTemplate.lua.bytes": "918bf5ea967837855002e9506d8265de5c18bc58b6618b5eff895e0b7eee33a1",
    "v5_server/artifacts/app307-resource321-static/schema.json": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    "prologue_trial_wire_sample.decoded.json": "c7e1e8fe9813efa152696d013c36abcb22e47d44c5d36f3a7fc04816871d5557",
    "mainline_first_clear.decoded.json": "a351703df70e85706759a42ff8b8021d25d4452df1f5b5a9c48a5dbb0719e5ea",
}


# Each row matches BattleChapterStageCfg[stage_id] and ChapterCfg[10300].
# prerequisites comes from pre_need_unlock_id_list; standard_ids are the
# ordered type-2 hero references read from static stage configuration.
STAGES = {
    1030001: {
        "chapter_id": 10300,
        "prerequisites": (),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (318,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030002: {
        "chapter_id": 10300,
        "prerequisites": (1030001,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (318, 251),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030003: {
        "chapter_id": 10300,
        "prerequisites": (1030002,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (251,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030004: {
        "chapter_id": 10300,
        "prerequisites": (1030003,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (251, 252, 253),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030005: {
        "chapter_id": 10300,
        "prerequisites": (1030004,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (318,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030006: {
        "chapter_id": 10300,
        "prerequisites": (1030005,),
        "cost": 10,
        "user_exp": 20,
        "hero_exp": 20,
        "standard_ids": (251, 252, 253),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 0,
        "team_type": 1,
        "cont_id": 0,
    },
    1030007: {
        "chapter_id": 10300, "prerequisites": (1030006,),
        "cost": 10, "user_exp": 20, "hero_exp": 20,
        "standard_ids": (318,),
        "star_conditions": ((8,), (1, 1), (4, 300)),
        "drop_lib_id": 1010006, "team_type": 1, "cont_id": 0,
    },
    1030108: {
        "chapter_id": 10301, "prerequisites": (1030103,),
        "cost": 15, "user_exp": 40, "hero_exp": 40,
        "standard_ids": (),
        "star_conditions": ((8,), (1, 1), (4, 120)),
        "drop_lib_id": 1010103, "team_type": 0, "cont_id": 0,
    },
}


# Extracted HeroStandardSystemCfg/HeroCfg fields plus values derived from the
# pinned level and star-skill tables. Star additions are indexed by skill slot:
# each slot receives +10 at star 600 for these templates. The final skill is
# in HeroCfg.avoid and therefore remains level 1. This reproduces the observed
# 1030001/2 rows and derives later-stage rows without copying account heroes
# or captured message bodies.
TRIAL_HEROES = {
    318: {
        "hero_config_id": 6147,
        "hero_level": 80,
        "star": 600,
        "hero_exp": 752610,
        "skin_id": 6147,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (0, 0, 0, 0, 0, 6147305),
        "skill_avoid": (6147305, 6147306),
        "star_up_skill_template": 2,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
    251: {
        "hero_config_id": 1084,
        "hero_level": 1,
        "star": 600,
        "hero_exp": 0,
        "skin_id": 1084,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (1084101, 1084201, 1084202, 1084203, 1084209, 1084305),
        "skill_avoid": (1084305, 1084306),
        "star_up_skill_template": 1,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
    252: {
        "hero_config_id": 1148,
        "hero_level": 1,
        "star": 600,
        "hero_exp": 0,
        "skin_id": 1148,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (1148101, 1148201, 1148202, 1148203, 1148209, 1148305),
        "skill_avoid": (1148305, 1148306),
        "star_up_skill_template": 2,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
    253: {
        "hero_config_id": 1039,
        "hero_level": 1,
        "star": 600,
        "hero_exp": 0,
        "skin_id": 1039,
        "break_level": 0,
        "weapon_module_level": 0,
        "weapon_level": 1,
        "weapon_exp": 0,
        "weapon_breakthrough": 0,
        "weapon_key": 0,
        "weapon_stage": 1,
        "skill_base_level": 1,
        "skill_ids": (1039101, 1039201, 1039202, 1039203, 1039209, 1039305),
        "skill_avoid": (1039305, 1039306),
        "star_up_skill_template": 4,
        "star_slot_additions": (10, 10, 10, 10, 10),
        "skill_element": (0, 0, 0, 0, 0),
    },
}


_DEFAULT_ENTRY_RULES = {
    "type": 1,
    "activity_id": 0,
    "battle_times": 1,
    "battle_vs": 305,
    "cooperate_unique_skill_id": 0,
    "cooperate_unique_skill_level": 1,
    "mimir_info": ({"mimir_id": 0, "hero_id": 0},),
    "hero_type": 2,
    "hero_owner_id": "0_or_local_player_id",
}
_FIXED_CHIP_ENTRY_RULES = {
    "cooperate_unique_skill_id": 5,
    "cooperate_unique_skill_level": None,
    "cooperate_unique_skill_level_provider": 73001,
    "cooperate_unique_skill_max_level": 3,
    "mimir_info": ({
        "mimir_id": 6,
        "chip_list": (104, 105),
        "hero_id": 0,
        "hero_chip_list": (),
    },),
}
ENTRY_RULES = {}
for stage_id in STAGES:
    entry = {
        **_DEFAULT_ENTRY_RULES,
        "mimir_info": tuple(dict(row) for row in _DEFAULT_ENTRY_RULES["mimir_info"]),
    }
    if stage_id in (1030004, 1030006):
        entry.update(_FIXED_CHIP_ENTRY_RULES)
        entry["mimir_info"] = tuple(
            {
                key: list(value) if key in ("chip_list", "hero_chip_list") else value
                for key, value in row.items()
            }
            for row in _FIXED_CHIP_ENTRY_RULES["mimir_info"]
        )
    ENTRY_RULES[stage_id] = entry
ENTRY_RULES[1030108]["hero_type"] = 1


SAMPLE_COMPATIBILITY = {
    "sample_sha256": SOURCE_SHA256["prologue_trial_wire_sample.decoded.json"],
    "scope": {"stage_ids": (1030001, 1030002), "standard_ids": (318, 251)},
    "values": {
        "battle_using_skin": 0,
        "no_weapon_key_servant": {"id": 0, "stage": 0},
        "dorm_level": 0,
        "main_damage_type": 0,
    },
    "policy": "Observed fixed wire defaults for this scope; not derived from HSS/HeroCfg.",
    "extension": {
        "stage_ids": (1030003, 1030005),
        "official_sample": False,
        "reused_values": (
            "battle_using_skin",
            "no_weapon_key_servant",
            "dorm_level",
            "main_damage_type",
        ),
        "basis": (
            "Both stages use the existing sampled type-2 templates 251/318; "
            "static stage config keeps the same default team type, no fixed "
            "manager/chips, and combo skill 0. Wire compatibility values are "
            "carried forward from the 1030001/2 sample and were not captured "
            "for 1030003/5."
        ),
    },
    "fixed_chip_extension": {
        "stage_ids": (1030004, 1030006),
        "official_sample": False,
        "reused_values": (
            "battle_using_skin",
            "no_weapon_key_servant",
            "dorm_level",
            "main_damage_type",
        ),
        "basis": (
            "Static stage config selects trial templates 251/252/253, fixed manager 6 with chips 104/105, "
            "and combo skill 5. HSS/HeroCfg plus pinned level/star-skill config derive the trial rows; "
            "the combo level is read from the 73001 provider with client-equivalent default 1. "
            "The shared wire compatibility values remain inferred from the 1030001/2 sample."
        ),
    },
}


RULES_DOCUMENT = {
    "format": 3,
    "source_sha256": SOURCE_SHA256,
    "chapter": {"id": 10300, "type": 1, "activity_id": 0},
    "stage_rules": STAGES,
    "entry_rules": ENTRY_RULES,
    "trial_heroes": TRIAL_HEROES,
    "derivation": {
        "hero_exp": "LevelToExp: sum GameLevelSetting.hero_level_exp1 for levels below hero_level",
        "weapon_exp": "GameLevelSetting.weapon_lv_exp_sum at configured weapon_level",
        "skills": "HeroCfg.skills in slot order; base HSS.skill_lv plus eligible type-2 HeroStarSkillCfg.params by slot; HeroCfg.avoid skills forced to level 1",
        "skill_intensify_attribute_list": "HSS.skill_element mapped to one-based index and level",
        "cooperate_unique_skill_level": "For fixed combo ids, read the matching id/level from 73001.info.skill_list; a missing row defaults to 1 as in ComboSkillData.GetCurComboSkillLevel, with the ComboSkillCfg maximum enforced",
        "configuration_claim": "Static derivation for 1030001/2 cross-checked against 54003 samples; later-stage trial rows are inferred from pinned config; no claim that the official server implementation calls the client Lua helper",
    },
    "sample_compatibility": SAMPLE_COMPATIBILITY,
    "effects": {
        "trial_stages_no_owned_hero_write": tuple(range(1030001, 1030008)),
        "trial_stages_no_equip_or_trust_payload": tuple(range(1030001, 1030008)),
        "no_drop_stages": tuple(range(1030001, 1030007)),
        "owned_team_stage": 1030108,
        "first_clear_rewards": "h08_story_rules.MAINLINE_STAGES; separately validated inventory routes",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
EXPECTED_RULES_SHA256 = "a988cf9c102d9ce0f9d632892b27ced33a303e5d8fd206040721a3aee9e92033"
if RULES_SHA256 != EXPECTED_RULES_SHA256:
    raise RuntimeError("prologue trial rules hash mismatch")


__all__ = [
    "ENTRY_RULES",
    "EXPECTED_RULES_SHA256",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "SAMPLE_COMPATIBILITY",
    "SOURCE_SHA256",
    "STAGES",
    "TRIAL_HEROES",
]
