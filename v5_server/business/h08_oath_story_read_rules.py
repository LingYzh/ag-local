"""Pinned static contracts for the bounded 14510 oath-story read RPC."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True)
class OathStoryRule:
    hero_id: int
    condition_id: int
    minimum_oath_level: int


STORY_RULES = {
    210490111: OathStoryRule(1049, 115011, 2),
    210490112: OathStoryRule(1049, 115012, 3),
    210950111: OathStoryRule(1095, 115018, 2),
    210950112: OathStoryRule(1095, 115019, 3),
    210840111: OathStoryRule(1284, 115005, 2),
    210840112: OathStoryRule(1284, 115006, 3),
}
HERO_STORY_IDS = {
    hero_id: tuple(story_id for story_id, rule in STORY_RULES.items()
                   if rule.hero_id == hero_id)
    for hero_id in (1049, 1095, 1284)
}
SUPPORTED_HERO_IDS = frozenset(HERO_STORY_IDS)
SUPPORTED_STORY_IDS = frozenset(STORY_RULES)

# APC 503 compatibility policy, cross-checked against the pinned WeddingCfg
# and WeddingAssignmentCfg. These are definitions, never player progress.
OATH_HEROES = {
    1284: {'ring_id': 41711, 'gate': 'archive_favor', 'story_id': 210840104, 'stage_id': 1031927},
    1049: {'ring_id': 41710, 'gate': 'hero_trust', 'story_id': 210490104, 'stage_id': 1031731},
    1095: {'ring_id': 41710, 'gate': 'hero_trust', 'story_id': 210950104, 'stage_id': 1031926},
}
OATH_TASKS = {
    hero * 100 + index: {
        'hero_id': hero, 'level': 1 if index <= 4 else 2,
        'condition': (410000, 800, 110, 2022, 410003, 410001, 410002, 401)[index - 1],
        'need': (3, 1, 1, 1, 20, 1, 2, 1)[index - 1],
        'parameter': (config['story_id'] if index == 2 else config['stage_id'] if index == 8 else 0),
    }
    for hero, config in OATH_HEROES.items() for index in range(1, 9)
}
OATH_RIGHTS = {
    1284: ((1284203, 2, 2938), (1284303, 3, 7201), (1284304, 3, 9016)),
    1049: ((1049203, 2, 2939), (1049303, 3, 7202), (1049304, 3, 9017)),
    1095: ((1095203, 2, 2949), (1095206, 3, 7203), (1095207, 3, 9021)),
}
WEEKLY_WIN_KINDS = frozenset({
    'weekly_normal_complete', 'weekly_black_zone_complete', 'weekly_black_zone_stage_complete',
    'weekly_dream_normal_complete', 'weekly_boss_complete',
})
RENAME_COOLDOWN_SECONDS = 30 * 86400

SOURCE_SHA256 = {
    "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
    "OathCollectionContentAction.lua": "2552ec2769eb1122d6b8d45527de77b98dbe4871293dba80010c4a4c6b39118c",
    "OathCollectionContentAction.lua.traces.json": "763bdf85795b1aa3e2792fd5a299a32e08999499ebe1764fac338a81becff0e6",
    "OathCollectionContentData.lua": "46dfcf62b9fb7c2610c93ae45cd087960b7842356e97fbb32c5f87fdca842105",
    "OathCollectionContentData.lua.traces.json": "0e108e7ff630fbb1d5f7df935003b2b058bc43ab7bd8937fe60607cc8c94035a",
    "WeddingCfg.lua": "59423c48b9cbc761210e120d9f416e770cd01037e35909aa31bcf71118dae035",
    "WeddingCfg.lua.traces.json": "53ee51b624381199cbeeecfac5b99ef51d479a3410a44ff5fb08603067d25bce",
    "ConditionCfg.lua": "22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580",
    "ConditionCfg.lua.traces.json": "09f9c201e3fae0a84359763243c8c8b5b6b8690eed86e61fa0b2430aea6e7bb5",
    "P08Support.lua": "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f",
    "P08Support.lua.traces.json": "4b3d785c1bef1e1dd3fd9b81ab24aa6ea96363972ff6b69a503e055fe7004127",
    "WeddingAssignmentCfg.lua": "c18d6f9dac05f383eb9c5e27e28e49a5251c8d5f916e12191275a019a88ebd69",
    "APC503/oath_service.py": "597c4ae9d64d48d586c61414c8720814a3f5862ff1f3e6e8785ac6c13f3ea64e",
    "APC503/oath_rights_service.py": "430ad084ddfcec910167d0452e1eea169635ff9da8022b9fd08a172835bffadf",
}

RULES_DOCUMENT = {
    "source_sha256": SOURCE_SHA256,
    "static_story_rules": {
        story_id: {
            "hero_id": rule.hero_id,
            "condition_id": rule.condition_id,
            "condition_type": 330002,
            "minimum_oath_level": rule.minimum_oath_level,
        }
        for story_id, rule in STORY_RULES.items()
    },
    "local_oath_heroes": OATH_HEROES,
    "local_oath_tasks": OATH_TASKS,
    "local_oath_rights": OATH_RIGHTS,
    "rename_cooldown_seconds": RENAME_COOLDOWN_SECONDS,
    "rpc": {
        "request": "14510 { oath_plot: { hero_id, text_list[] } }",
        "response": "14511 { result }",
        "kind": "oath_story_read",
        "replay_key": "h08_oath_story_reads",
    },
    "capability": "all three configured hero IDs when 14501 is structurally valid; independent of row existence, oath flag, level, and existing read IDs",
    "qualification": "each story must belong to the requested hero; matching 14501 hero_oath row oath_level must meet its 330002 threshold; the oath bool and 14009 ownership/unlock are not gates",
    "request_batch": "one or two unique story IDs; the entire request validates before any read-list update",
    "provider_update": "append only newly read IDs to the matching row oath_plot.text_list; preserve existing order, unknown history, all other row/provider fields, and omit creation of a missing hero row",
    "idempotence": "all already-read IDs return result 0 with no provider, ledger, wallet, task, hero, or notification writes",
    "failure": "result 2 and no writes for malformed provider/rows, missing hero row, insufficient oath level, unknown story, wrong hero, or duplicate request IDs",
    "notifications": "14511 ACK only; no 14501 push, 14007 hero push, wallet update, or task progress",
    "cold_state": "14501={} is a valid initialized provider with an empty repeated hero_oath list, but cannot satisfy a story read without a matching row",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
