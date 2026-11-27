"""Frozen 68156 skin-story reward mapping from the pinned client bundle."""
from __future__ import annotations

from hashlib import sha256
import json

BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
ITEM_GRANT_RULES_SHA256 = "5beb1235359603f96284398264fec22645a3c286c6d755bb95e8269c0da462a5"

SOURCE_SHA256 = {
    "T0SkinDrawCfg.lua.bytes": "56d538220335164c7e98044dd7794df099559dbbed2d78e6eec2af4a203074ed",
    "ActivityLimitedSkinStoryCfg.lua.bytes": "e94c62d1f3e134f1084ed469870b65b8f0d32278686eba30c8d22edc5c27e1b1",
    "ActivityLimitedDrawPoolListCfg.lua.bytes": "bef63cb611ad1d14b6a83b06a7ffced1218891db87ec732adca7c27c37ff745c",
    "ActivitySkinDrawTools.lua.bytes": "d0055fd78c4230d3568d8640ff6bc0a13943dbce50615489189117576955c308",
    "ActivitySkinDrawData.lua.bytes": "5a1224eb108ffc737356f790952883cb26c5f54225eb752efaa3db85b83772d7",
    "ActivitySkinDrawAction.lua.bytes": "6f5fb843be8731046743b8f907fbe89ed00db9f59ccd68995f4ebfbe713d6167",
    "ActivitySkinDrawMainView.lua.bytes": "0cca1e9196c8374c623b6956ae1736fdf0f808ccdd0762357a9ec51cfa73ebcf",
}

TRACE_SHA256 = {
    "T0SkinDrawCfg.lua.traces.json": "dc68dfc00ba0a21527cfd3418f0c4a68e914c7fcc03a4702cdbe248e97fa7a96",
    "ActivityLimitedSkinStoryCfg.lua.traces.json": "f8ab02fe07b301410a307ad73b5bfefb641548314e9e6b67c3698befec314527",
    "ActivityLimitedDrawPoolListCfg.lua.traces.json": "4c5ef63375b76d89cbb4488a6abbd2790379525061f5cbff31c0caba343ca48a",
    "ActivitySkinDrawTools.lua.traces.json": "6c7727c08ad91e1f1293b5885a8e125ee7b0088899162558e8e9388f4af2320d",
    "ActivitySkinDrawData.lua.traces.json": "807851474ce54f0b7526661539e889d571d83561d3825dd78fdb5b46b877518a",
    "ActivitySkinDrawAction.lua.traces.json": "7f8fce91f46fba8571aabbf0ac7c70189a6ee83d64857eec8466a4e1b87bf310",
    "ActivitySkinDrawMainView.lua.traces.json": "40fe997be2223836c41c4f8e5d70e642dfb9c2edf184072b42151097a40cc367",
}

QA_EVIDENCE_SHA256 = {
    "assets/full-bundle-scan.json": "e275002fe064ac9685d3673b2e6acdaf727fdb105c9e293fd7cf62d2655efc3f",
    "assets/followup-caller-scan.json": "b3aa048e24288e19db7280c58f3e7d1d9f28fe91293206e824fc7302011ab322",
    "assets/manifest.json": "fe7e1f5ef26bc5ac0c91a74e381b6ee846e47be7d39795ad8d01d0275a9e65a0",
    "skin-story-configs-decoded.json": "3f8e383431450a10e14b9be27a02232ba9d3039d4cb96d3f9625dd3c11037825",
    "t0-pool-map.json": "0feccb1ae89c93899b65c8a2afc4c5a802bf329bd1cb4cbcd063f8cb358d1617",
    "skin-pop-callers.json": "19d8333a42d3fca65df8eb21276efa1fccc1b5e1a0330e48e7c2bedccbbc8a36",
}

SUPPORTED_SKIN_ID = 108502
REWARD_ITEM_ID = 10009
REWARD_AMOUNT = 1
STORY_ROW_TO_SKIN = {
    3722101: SUPPORTED_SKIN_ID,
    4322101: SUPPORTED_SKIN_ID,
}
REWARDS_BY_SKIN = {
    SUPPORTED_SKIN_ID: ((REWARD_ITEM_ID, REWARD_AMOUNT),),
}

RULES_DOCUMENT = {
    "bundle_sha256": BUNDLE_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "item_grant_rules_sha256": ITEM_GRANT_RULES_SHA256,
    "source_sha256": SOURCE_SHA256,
    "trace_sha256": TRACE_SHA256,
    "qa_evidence_sha256": QA_EVIDENCE_SHA256,
    "provider": {
        "command": 68155,
        "field": "skin_id",
        "meaning": "pending finish-pop entitlement map, serialized as repeated skin IDs",
        "omitted_repeated": "empty list",
        "write": "remove every occurrence of the claimed skin ID; preserve other IDs, ordering, and unrelated metadata",
    },
    "rpc": {
        "request": "68156 {skin_id:uint32}",
        "response": "68157 {result:uint32}",
        "response_reward": "none; client displays the fixed story_item itself",
    },
    "qualification": {
        "supported_skin": SUPPORTED_SKIN_ID,
        "gate": "skin ID is pending in current projected 68155.skin_id",
        "no_other_gate": "no ownership, story-read, or activity-window check",
        "duplicate_pending_ids": "boolean map semantics: one grant, remove all copies",
    },
    "config": {
        "t0_row_count": 10,
        "positive_story_rows": {
            str(row_id): {
                "skin_id": skin_id,
                "reward": [{"id": REWARD_ITEM_ID, "num": REWARD_AMOUNT}],
            }
            for row_id, skin_id in STORY_ROW_TO_SKIN.items()
        },
    },
    "effects": {
        "wallet": "grant item 10009 x 1 through h08_item_grants, source 17009",
        "provider": "68155 pending entitlement consumed once",
        "notifications": "absolute 17023 inventory delta before 68157 result ACK",
        "forbidden": "no payment, draw, task effect, hero update, or 68155 provider push",
        "failure": "result=2, no ledger/provider/wallet mutation",
    },
    "pending_marker_bytecode": {
        "Action.proto0.pc13": "KPRI c=2 (true), passed to UpdatePopListData",
        "Action.proto11.pc31": "KPRI c=1 (false), passed to UpdatePopListData",
        "Data.proto19.pc6": "TSETV writes map[skin_id]=boolean",
        "Data.proto20.pc2-9": "IST/JMP gates SendFinishPop on a truthy pending entry",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


__all__ = [
    "BUNDLE_SHA256", "ITEM_GRANT_RULES_SHA256", "REWARD_AMOUNT",
    "REWARD_ITEM_ID", "REWARDS_BY_SKIN", "RULES_DOCUMENT", "RULES_SHA256",
    "QA_EVIDENCE_SHA256", "SCHEMA_SHA256", "SOURCE_SHA256", "STORY_ROW_TO_SKIN", "SUPPORTED_SKIN_ID",
    "TRACE_SHA256",
]
