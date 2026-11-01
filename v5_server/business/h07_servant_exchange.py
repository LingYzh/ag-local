"""Bounded local servant merge/decompose replay for frozen RPC contracts."""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_servants_rules as servant_rules
from v5_server.business import h08_item_grant_rules as item_rules

PROVIDER_COMMAND = 46011
DEPENDENCY_PROVIDER_COMMANDS = (15009, 17009, 12099, 52001)
EXTRA_PROVIDER_COMMANDS = (52001,)
TRANSACTION_KINDS = frozenset({"servant_decompose", "servant_merge"})
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = False
RPC_SPECS = {
    46030: (
        "servant_merge", "p46_pb.cs_46030", "p46_pb.sc_46031",
        {"servant_id", "cost_uid_list"}, {"cost_uid_list"},
    ),
    46032: (
        "servant_decompose", "p46_pb.cs_46032", "p46_pb.sc_46033",
        {"servant_list"}, {"servant_list"},
    ),
}

UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF
MAX_DECOMPOSE_UIDS = 4096
OUTPUT_ITEM_ID = 40201
GOLD_ITEM_ID = 2
MERGE_GOLD_COST = 100
MERGE_DONOR_BY_RACE = {
    1: 2510000, 2: 2520000, 3: 2530000,
    4: 2540000, 5: 2550000, 9: 2590000,
}
HIDE_TYPE_HERO = 1
HIDE_TYPE_WEAPON_SERVANT = 2
ELIGIBLE_STAR_LEVELS = frozenset((3, 4))
RETURN_BY_STAR = {
    3: ((OUTPUT_ITEM_ID, 1),),
    4: ((OUTPUT_ITEM_ID, 3),),
    5: ((OUTPUT_ITEM_ID, 5),),
}

# Runtime target set after GetAllPrivateWeaponServantIdList and the exact
# GetNotSummonable predicate (summon_blocked == 1). These are all type-2,
# star-5, display_type-0 entries. The display_type value means no illustration
# or owned-hero gate applies to these target rows.
MERGE_TARGETS = frozenset({
    2510001, 2510002, 2510003, 2510004, 2510005, 2510006, 2510007,
    2510008, 2510009, 2510010, 2510012, 2510013, 2510014,
    2520001, 2520002, 2520003, 2520004, 2520005, 2520006, 2520007,
    2520008, 2520009, 2520010, 2520011, 2520012, 2520013,
    2530001, 2530002, 2530003, 2530004, 2530005, 2530006, 2530007,
    2530008, 2530009, 2530010, 2530011, 2530012, 2530013, 2530014,
    2540001, 2540002, 2540003, 2540004, 2540005, 2540006, 2540008,
    2540009, 2540010, 2540011, 2540012, 2540013, 2540014, 2540015,
    2540016,
    2550001, 2550002, 2550004, 2550005, 2550006, 2550007, 2550008,
    2550009, 2550010, 2550011, 2550012, 2550013, 2550014,
    2590001, 2590003, 2590004, 2590005, 2590006, 2590007, 2590008,
    2590009, 2590010, 2590011, 2590012, 2590013, 2590014, 2590015,
})

# ConfigHelper's static initialization assigns HeroCfg[hero].spec_servant by
# walking WeaponServantCfg.all and writing the servant's spec_char[1].
HERO_SPEC_SERVANT = {
    1011: 2520002, 1012: 2590010, 1013: 2550002, 1015: 2520008,
    1016: 2550007, 1017: 2520007, 1019: 2520001, 1020: 2550010,
    1021: 2510014, 1022: 2510013, 1024: 2520003, 1026: 2550004,
    1027: 2550001, 1028: 2540006, 1032: 2540008, 1033: 2540009,
    1034: 2520010, 1035: 2520004, 1037: 2540004, 1038: 2510001,
    1039: 2510002, 1041: 2510004, 1042: 2510005, 1043: 2550014,
    1044: 2520013, 1045: 2550997, 1046: 2550996, 1047: 2520012,
    1048: 2530002, 1049: 2530011, 1050: 2530006, 1052: 2550009,
    1053: 2590012, 1054: 2590014, 1055: 2530009, 1056: 2550005,
    1058: 2530008, 1059: 2510003, 1060: 2590008, 1061: 2590009,
    1066: 2530003, 1067: 2510006, 1068: 2550006, 1070: 2590001,
    1071: 2590004, 1072: 2590005, 1073: 2590011, 1074: 2590007,
    1075: 2590003, 1076: 2590006, 1077: 2590015, 1080: 2540001,
    1081: 2540010, 1083: 2550013, 1084: 2540002, 1085: 2540014,
    1089: 2550012, 1093: 2530004, 1094: 2540003, 1095: 2520009,
    1096: 2510008, 1097: 2510007, 1099: 2530001, 1111: 2520005,
    1119: 2520006, 1127: 2550008, 1132: 2540011, 1133: 2540013,
    1137: 2540016, 1138: 2510009, 1139: 2510010, 1148: 2530005,
    1150: 2530012, 1156: 2550011, 1158: 2530010, 1166: 2530014,
    1170: 2590013, 1184: 2540005, 1194: 2540015, 1197: 2510012,
    1199: 2530007, 1211: 2520011, 1248: 2530013, 1284: 2540012,
}

BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
RAW_SOURCES = {
    "GameSetting.lua": {
        "asset_sha256": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
        "trace_sha256": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
    },
    "ItemCfg.lua": {
        "asset_sha256": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
        "trace_sha256": "f032fe139b1a71262f502964673f594dbc7bf1195cfe4e1b87216b5aef8aa44d",
    },
    "ServantAction.lua": {
        "asset_sha256": "37c478c466af2e15eae47bb540fb36bc34cf5e74ffa50672754751fbeae0a895",
        "trace_sha256": "c45e7f1e4b486e2f43c2a2eba771bdfff46e416acf06fac6d1169a1c83f531d4",
    },
    "ServantTools.lua": {
        "asset_sha256": "f7020a326e2dd7e71f74fad0e95ebb1c3cd48e4ac1183b14a253d7c8f4aedbb6",
        "trace_sha256": "6d508faf659bf315775071dfdd9a9c659179e301269f08bd3747189b00e731eb",
    },
    "WeaponServantCfg.lua": {
        "asset_sha256": "9d2ed512ed7d18939dc107d5a17069711c562eeb50622789f9e1f0a1c4e9b9fa",
        "trace_sha256": "0d66d2b145a4ce8222b2dbfb639711635025955038441101a76314bf328c8ab2",
    },
    "WeaponServantData.lua": {
        "asset_sha256": "e358a889e70e9a3b5bde6c76a18a9b281a6adde6e18e42a8afd65872069a3214",
        "trace_sha256": "4b2fcdb785b963ff51e00cf7c02777a98ecbf860236c195b059c6db367253f86",
    },
    "WeaponServantDecomposeView.lua": {
        "asset_sha256": "49d0a34a68d92ad2178a0d4781e27258e5ee62e2c86ba50b2905466b6115d718",
        "trace_sha256": "b3f648646c7459f5f19577c3b3d9faeeec2f96376d8acab77dcf2bb8da5ff7cf",
    },
    "WeaponEffectCfg.lua": {
        "asset_sha256": "6a36010e71374ef2cecb08df821e3ec06f4215c178e461dfdaa19edaa2fa6af5",
        "trace_sha256": "883c777285ffd16f6743c28475aabcc9eec19ce3202e530bb6a6d64be2ffc1a3",
    },
    "HeroCfg.lua": {
        "asset_sha256": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
        "trace_sha256": "954a398bd8a76f72ebed7af6c01d1b6e537f78e5aab3784658a633995eebf163",
    },
    "HeroTools.lua": {
        "asset_sha256": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
        "trace_sha256": "3bf311a7ce9d03239ae7e48a6c2fc12a66500b83622b91b35ab3c6eba6e5b18f",
    },
    "ConfigHelper.lua": {
        "asset_sha256": "c765106d3903daded4c170acc0586d2a3f8410bddf7c3db526aa9aa397ff0319",
        "trace_sha256": "ca11f63d25472dcf730e556f61125861ba0a892e97a65ed0a1af89b374a3ff26",
    },
    "HideInfoData.lua": {
        "asset_sha256": "f319912b16bed33937bac0f77c4b9d31515e8e276528280684960d8711e205a3",
        "trace_sha256": "09835ca68b5fb0a564076036fc7d7eda28ad4349b54d9ae4ade60ebc539f53b7",
    },
    "IllustratedAction.lua": {
        "asset_sha256": "5739e6608f7ca46bc0b8c5d5a4a071544cd6d9d3ced4fabcb62ea9868dd28474",
        "trace_sha256": "41bee5d36a6933ccafc0f6a3754f09682bee3d3f57a1683bc6ff2c56c428aff5",
    },
    "IllustratedData.lua": {
        "asset_sha256": "ba20f7e5b662c3c28388aa2e98a08bc6eb295498e4e1b3258b17f243ee4aa81a",
        "trace_sha256": "82785d2a07cea9b256506436f2de97141d4aa827b90c678831f12251c1c2c9bd",
    },
    "PlayerAction.lua": {
        "asset_sha256": "33e0ca65184c89e41746fc9a1fd18d61fa9a753d1f5d9cdd8216e93a813f2834",
        "trace_sha256": "780c163889455b70c42de46d4d36cb1ae844d760beffdb43940c9ddfb6bf4aab",
    },
}


def _fail(code: str) -> None:
    raise ValueError("servant-decompose-" + code)


def _uint(value: object, *, minimum: int = 0, maximum: int = UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _provider_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    if type(provider) is not dict or type(provider.get("servant_list")) is not list:
        _fail("provider-invalid")
    rows = provider["servant_list"]
    if len(rows) > 100000:
        _fail("provider-list-too-large")
    by_uid: dict[int, dict] = {}
    for row in rows:
        if type(row) is not dict:
            _fail("row-invalid")
        uid = row.get("uid")
        servant_id = row.get("id")
        stage = row.get("stage")
        locked = row.get("is_locked")
        if (not _uint(uid, minimum=1, maximum=UINT64_MAX)
                or uid in by_uid
                or not _uint(servant_id, minimum=1)
                or not _uint(stage, minimum=1)
                or not _uint(locked, maximum=1)):
            _fail("row-invalid")
        by_uid[uid] = row
    return rows, by_uid


def _material_rows(values: object) -> dict[int, dict]:
    provider = values.get(17009) if type(values) is dict else None
    rows = provider.get("material_list") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("material-provider-invalid")
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict
                or set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"))
                or ("time_valid" in row and not _uint(row["time_valid"]))
                or row["id"] in by_id):
            _fail("material-row-invalid")
        by_id[row["id"]] = row
    return by_id


def _output_is_permanent() -> bool:
    row = item_rules.ITEM_RULES.get(OUTPUT_ITEM_ID)
    return (type(row) is dict and row.get("type") == 6
            and row.get("time_configured") is False)


def _hero_references(own: object, by_uid: dict[int, dict]) -> set[int]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("own-invalid")
    referenced: set[int] = set()
    hero_ids: set[int] = set()
    for row in own["hero_info_list"]:
        if type(row) is not dict:
            _fail("hero-row-invalid")
        base = row.get("hero_base_info")
        hero_id = base.get("id") if type(base) is dict else None
        weapon = base.get("weapon") if type(base) is dict else None
        if (not _uint(hero_id, minimum=1) or hero_id in hero_ids
                or type(weapon) is not dict):
            _fail("hero-row-invalid")
        hero_ids.add(hero_id)
        uid = weapon.get("servant_uid", 0)
        if not _uint(uid, maximum=UINT64_MAX):
            _fail("hero-servant-invalid")
        if uid:
            if uid not in by_uid:
                _fail("hero-servant-invalid")
            referenced.add(uid)
    return referenced


def _currency_rows(values: object) -> dict[int, dict]:
    provider = values.get(15009) if type(values) is dict else None
    rows = provider.get("currency_list") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("currency-provider-invalid")
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict
                or set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"))
                or ("time_valid" in row and not _uint(row["time_valid"]))
                or row["id"] in by_id):
            _fail("currency-row-invalid")
        by_id[row["id"]] = row
    return by_id


def _merge_request(request: object, *, canonical: bool = True) -> tuple[int, int]:
    if type(request) is not dict or set(request) != {"cost_uid_list", "new_uid"}:
        _fail("merge-request-invalid")
    uids = request["cost_uid_list"]
    if type(uids) is not list or len(uids) != 1:
        _fail("merge-cost-uid-list-invalid")
    donor_uid = uids[0]
    new_uid = request["new_uid"]
    if (not _uint(donor_uid, minimum=1, maximum=UINT64_MAX)
            or not _uint(new_uid, minimum=1, maximum=UINT64_MAX)
            or donor_uid == new_uid):
        _fail("merge-uid-invalid")
    return donor_uid, new_uid


def _hidden_servants(values: object) -> set[int]:
    provider = values.get(12099) if type(values) is dict else None
    rows = provider.get("hide_list") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 10000:
        _fail("hide-provider-invalid")
    hidden: set[int] = set()
    for row in rows:
        if (type(row) is not dict or set(row) != {"type", "id_list"}
                or not _uint(row.get("type"), minimum=1)
                or row["type"] not in (HIDE_TYPE_HERO, HIDE_TYPE_WEAPON_SERVANT, 3, 4)
                or type(row.get("id_list")) is not list or len(row["id_list"]) > 100000):
            _fail("hide-row-invalid")
        for ident in row["id_list"]:
            if not _uint(ident, minimum=1):
                _fail("hide-id-invalid")
            if row["type"] == HIDE_TYPE_WEAPON_SERVANT:
                hidden.add(ident)
            elif row["type"] == HIDE_TYPE_HERO:
                mapped = HERO_SPEC_SERVANT.get(ident)
                if mapped is not None:
                    hidden.add(mapped)
    return hidden


def _illustrated_servants(values: object, target_id: int) -> tuple[dict, bool]:
    provider = values.get(52001) if type(values) is dict else None
    rows = provider.get("servant_info") if type(provider) is dict else None
    if type(provider) is not dict or type(rows) is not list or len(rows) > 100000:
        _fail("illustrated-provider-invalid")
    candidate = dict(provider)
    copied = [dict(row) if type(row) is dict else row for row in rows]
    seen: set[int] = set()
    found = False
    for row in copied:
        if (type(row) is not dict
                or set(row) not in ({"id"}, {"id", "is_view"})
                or not _uint(row.get("id"), minimum=1)
                or ("is_view" in row and not _uint(row["is_view"]))
                or row["id"] in seen):
            _fail("illustrated-row-invalid")
        seen.add(row["id"])
        found = found or row["id"] == target_id
    if not found:
        copied.append({"id": target_id, "is_view": 0})
    candidate["servant_info"] = copied
    return candidate, found


def _merge_target_race(target_id: object) -> int:
    if (not _uint(target_id, minimum=1) or target_id not in MERGE_TARGETS
            or target_id not in HERO_SPEC_SERVANT.values()):
        _fail("merge-target-unsupported")
    config = servant_rules.SERVANT_CONFIG.get(target_id)
    if type(config) is not tuple or len(config) != 4:
        _fail("merge-target-config-unknown")
    starlevel, servant_type, race, _exclusive_hero = config
    if starlevel != 5 or servant_type != 2:
        _fail("merge-target-config-invalid")
    if race not in MERGE_DONOR_BY_RACE:
        _fail("merge-target-race-unsupported")
    return race


def _merge_candidates(
    provider: object, own: object, values: object, target_id: object, request: object,
) -> tuple[dict, dict, int, dict]:
    if type(values) is not dict:
        _fail("projection-invalid")
    race = _merge_target_race(target_id)
    donor_uid, new_uid = _merge_request(request)
    rows, by_uid = _provider_rows(provider)
    if new_uid in by_uid:
        _fail("merge-new-uid-collision")
    referenced = _hero_references(own, by_uid)
    donor = by_uid.get(donor_uid)
    if donor is None:
        _fail("merge-donor-unowned")
    if donor["is_locked"] != 0:
        _fail("merge-donor-locked")
    if donor_uid in referenced:
        _fail("merge-donor-equipped")
    if donor["stage"] != 1:
        _fail("merge-donor-stage-unsupported")
    donor_config = servant_rules.SERVANT_CONFIG.get(donor["id"])
    if type(donor_config) is not tuple or len(donor_config) != 4:
        _fail("merge-donor-config-unknown")
    starlevel, servant_type, donor_race, _exclusive_hero = donor_config
    if (donor["id"] != MERGE_DONOR_BY_RACE[race] or donor_race != race
            or starlevel != 5 or servant_type != 3):
        _fail("merge-donor-race-mismatch")
    hidden = _hidden_servants(values)
    if target_id in hidden:
        _fail("merge-target-hidden")
    currencies = _currency_rows(values)
    gold = currencies.get(GOLD_ITEM_ID)
    if gold is None or gold.get("time_valid", 0) != 0:
        _fail("merge-gold-unavailable")
    if gold["num"] < MERGE_GOLD_COST:
        _fail("merge-gold-insufficient")
    illustrated_candidate, _already_known = _illustrated_servants(values, target_id)
    candidate = dict(provider)
    candidate["servant_list"] = [dict(row) for row in rows if row["uid"] != donor_uid]
    candidate["servant_list"].append({
        "uid": new_uid, "id": target_id, "stage": 1, "is_locked": 0,
    })
    return candidate, illustrated_candidate, donor["id"], {"servant_uid": new_uid}


def _request_uids(request: object, *, canonical: bool) -> list[int]:
    if type(request) is not dict or set(request) != {"servant_list"}:
        _fail("request-invalid")
    uids = request["servant_list"]
    if type(uids) is not list or not 1 <= len(uids) <= MAX_DECOMPOSE_UIDS:
        _fail("uid-list-invalid")
    if any(not _uint(uid, minimum=1, maximum=UINT64_MAX) for uid in uids):
        _fail("uid-invalid")
    if len(set(uids)) != len(uids):
        _fail("uid-duplicate")
    if canonical and uids != sorted(uids):
        _fail("uid-order-invalid")
    return list(uids)


def _rewards_for(
    provider: object, own: object, values: object, request: object,
) -> tuple[dict[int, int], list[dict]]:
    uids = _request_uids(request, canonical=True)
    _rows, by_uid = _provider_rows(provider)
    referenced = _hero_references(own, by_uid)
    material_by_id = _material_rows(values)
    if not _output_is_permanent():
        _fail("output-item-not-permanent")
    material = material_by_id.get(OUTPUT_ITEM_ID)
    if material is not None and material.get("time_valid", 0) != 0:
        _fail("output-item-not-permanent")
    total = 0
    for uid in uids:
        row = by_uid.get(uid)
        if row is None:
            _fail("servant-unowned")
        if row["is_locked"] != 0:
            _fail("servant-locked")
        if uid in referenced:
            _fail("servant-equipped")
        if row["stage"] != 1:
            _fail("servant-stage-unsupported")
        config = servant_rules.SERVANT_CONFIG.get(row["id"])
        if type(config) is not tuple or len(config) != 4:
            _fail("servant-config-unknown")
        starlevel, servant_type, _race, _exclusive_hero_id = config
        if starlevel not in ELIGIBLE_STAR_LEVELS or servant_type != 1:
            _fail("servant-star-unsupported")
        rewards = RETURN_BY_STAR.get(starlevel)
        if rewards is None:
            _fail("servant-return-unconfigured")
        for item_id, amount in rewards:
            if item_id != OUTPUT_ITEM_ID or not _uint(amount, minimum=1):
                _fail("servant-return-invalid")
            if amount > UINT32_MAX - total:
                _fail("reward-overflow")
            total += amount
    if total <= 0:
        _fail("reward-empty")
    reward_rows = [{"id": OUTPUT_ITEM_ID, "num": total}]
    return {OUTPUT_ITEM_ID: total}, reward_rows


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), minimum=1, maximum=UINT64_MAX)
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"), minimum=1)
            or type(transaction.get("request")) is not dict):
        _fail("intent-invalid")
    if transaction["kind"] == "servant_decompose":
        if transaction["target_id"] != 1:
            _fail("intent-invalid")
        _request_uids(transaction["request"], canonical=True)
        return
    _merge_target_race(transaction["target_id"])
    _merge_request(transaction["request"])


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if (type(command) is not int or command != 46032
            or type(request) is not dict or set(request) != {"servant_list"}
            or not _uint(now, minimum=1)):
        return None
    try:
        uids = _request_uids(request, canonical=False)
        return {
            "kind": "servant_decompose", "target_id": 1, "items": [],
            "timestamp": now, "request": {"servant_list": sorted(uids)},
        }
    except ValueError:
        return None


def make_transaction_for_plan(
    command: object, request: object, now: object, plan: object, settings: object,
) -> dict | None:
    if type(command) is int and command == 46032:
        return make_transaction(command, request, now)
    if (type(command) is not int or command != 46030
            or type(request) is not dict
            or set(request) != {"servant_id", "cost_uid_list"}
            or not _uint(request.get("servant_id"), minimum=1)
            or type(request.get("cost_uid_list")) is not list
            or len(request["cost_uid_list"]) != 1
            or not _uint(now, minimum=1)):
        return None
    try:
        _merge_target_race(request["servant_id"])
        donor_uid = request["cost_uid_list"][0]
        if not _uint(donor_uid, minimum=1, maximum=UINT64_MAX):
            return None
        from v5_server.business.h07_gear_rpc import next_instance_ids
        new_uid = next_instance_ids(plan, settings, 1, "servant")[0]
        transaction = {
            "kind": "servant_merge", "target_id": request["servant_id"],
            "items": [], "timestamp": now,
            "request": {"cost_uid_list": [donor_uid], "new_uid": new_uid},
        }
        validate_intent(transaction)
        return transaction
    except (ValueError, IndexError, TypeError, OverflowError):
        return None


def validate_response(command: object, request: object, response: object) -> bool:
    if type(command) is int and command == 46030:
        return (type(response) is dict and set(response) == {"result", "servant_uid"}
                and _uint(response.get("result"), maximum=UINT32_MAX)
                and response["result"] == 0
                and _uint(response.get("servant_uid"), minimum=1, maximum=UINT64_MAX))
    if (type(command) is not int or command != 46032
            or type(response) is not dict
            or set(response) != {"result", "return_list"}
            or not _uint(response.get("result"), maximum=UINT32_MAX)
            or response["result"] != 0
            or type(response.get("return_list")) is not list
            or len(response["return_list"]) != 1):
        return False
    row = response["return_list"][0]
    return (type(row) is dict and set(row) == {"id", "num"}
            and row.get("id") == OUTPUT_ITEM_ID
            and _uint(row.get("id"), minimum=1)
            and _uint(row.get("num"), minimum=1))


def _candidate_provider(values: object) -> dict:
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    rows, _by_uid = _provider_rows(provider)
    candidate = dict(provider)
    candidate["servant_list"] = [dict(row) for row in rows]
    return candidate


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {"servant_merge": set(MERGE_TARGETS)}
    try:
        _provider_rows(values.get(PROVIDER_COMMAND) if type(values) is dict else None)
        _material_rows(values)
        if not _output_is_permanent():
            return targets
    except (ValueError, TypeError, OverflowError):
        return targets
    targets["servant_decompose"] = {1}
    return targets


def _wallet_after_rewards(
    rewards: dict[int, int], values: object, balances: object, sources: object,
) -> tuple[dict[int, int], dict[int, int]]:
    if (type(values) is not dict or type(balances) is not dict
            or type(sources) is not dict or balances is sources
            or set(balances) != set(sources)):
        _fail("wallet-invalid")
    material_by_id = _material_rows(values)
    next_balances, next_sources = dict(balances), dict(sources)
    for item_id, current in next_balances.items():
        if (not _uint(item_id, minimum=1) or not _uint(current)
                or type(next_sources[item_id]) is not int
                or next_sources[item_id] not in (15009, 17009, 58001)):
            _fail("wallet-invalid")
    for item_id, amount in sorted(rewards.items()):
        if item_id != OUTPUT_ITEM_ID or not _uint(amount, minimum=1):
            _fail("reward-invalid")
        row = material_by_id.get(item_id)
        if row is not None and row.get("time_valid", 0) != 0:
            _fail("output-item-not-permanent")
        has_balance, has_source = item_id in next_balances, item_id in next_sources
        if has_balance != has_source:
            _fail("wallet-source-missing")
        if has_source and next_sources[item_id] != 17009:
            _fail("wallet-source-conflict")
        current = next_balances.get(item_id, 0)
        if row is not None:
            if has_balance and current != row["num"]:
                _fail("wallet-provider-conflict")
            if not has_balance and row["num"] != 0:
                _fail("wallet-source-missing")
        elif has_balance and current != 0:
            _fail("wallet-provider-missing")
        if not _uint(current) or amount > UINT32_MAX - current:
            _fail("wallet-overflow")
        next_balances[item_id] = current + amount
        next_sources[item_id] = 17009
    return next_balances, next_sources


def _wallet_after_merge_cost(
    values: object, balances: object, sources: object,
) -> tuple[dict[int, int], dict[int, int]]:
    if (type(values) is not dict or type(balances) is not dict
            or type(sources) is not dict or balances is sources
            or set(balances) != set(sources)):
        _fail("wallet-invalid")
    currency_by_id = _currency_rows(values)
    next_balances, next_sources = dict(balances), dict(sources)
    for item_id, current in next_balances.items():
        if (not _uint(item_id, minimum=1) or not _uint(current)
                or type(next_sources[item_id]) is not int
                or next_sources[item_id] not in (15009, 17009, 58001)):
            _fail("wallet-invalid")
    item_id = GOLD_ITEM_ID
    row = currency_by_id.get(item_id)
    has_balance, has_source = item_id in next_balances, item_id in next_sources
    if has_balance != has_source:
        _fail("wallet-source-missing")
    if has_source and next_sources[item_id] != 15009:
        _fail("wallet-source-conflict")
    current = next_balances.get(item_id, 0)
    if row is None:
        if has_balance and current != 0:
            _fail("wallet-provider-missing")
        _fail("merge-gold-unavailable")
    if row.get("time_valid", 0) != 0:
        _fail("merge-gold-unavailable")
    if has_balance and current != row["num"]:
        _fail("wallet-provider-conflict")
    if not has_balance and row["num"] != 0:
        _fail("wallet-source-missing")
    if current < MERGE_GOLD_COST:
        _fail("merge-gold-insufficient")
    next_balances[item_id] = current - MERGE_GOLD_COST
    next_sources[item_id] = 15009
    return next_balances, next_sources


def _source_digest() -> str:
    payload = {
        "servant_config": {
            str(item_id): list(config)
            for item_id, config in sorted(servant_rules.SERVANT_CONFIG.items())
        },
        "return_by_star": {
            str(star): [list(row) for row in rows]
            for star, rows in sorted(RETURN_BY_STAR.items())
        },
        "merge_targets": sorted(MERGE_TARGETS),
        "hero_spec_servant": {
            str(hero_id): servant_id
            for hero_id, servant_id in sorted(HERO_SPEC_SERVANT.items())
        },
        "merge_donor_by_race": {
            str(race): item_id for race, item_id in sorted(MERGE_DONOR_BY_RACE.items())
        },
        "merge_gold_cost": {str(GOLD_ITEM_ID): MERGE_GOLD_COST},
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(raw.encode("ascii")).hexdigest()


CONFIG_TABLE_SHA256 = _source_digest()
_RULES_PAYLOAD = {
    "bundle_sha256": BUNDLE_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "sources": RAW_SOURCES,
    "servant_rules_sha256": servant_rules.RULES_SHA256,
    "item_rules_sha256": item_rules.RULES_SHA256,
    "config_table_sha256": CONFIG_TABLE_SHA256,
    "return_by_star": {
        str(star): [list(row) for row in rows]
        for star, rows in sorted(RETURN_BY_STAR.items())
    },
    "eligible_star_levels": sorted(ELIGIBLE_STAR_LEVELS),
    "eligible_stage": 1,
    "uid_limit": MAX_DECOMPOSE_UIDS,
    "merge_targets": sorted(MERGE_TARGETS),
    "hero_spec_servant": {
        str(hero_id): servant_id
        for hero_id, servant_id in sorted(HERO_SPEC_SERVANT.items())
    },
    "merge_donor_by_race": {
        str(race): item_id for race, item_id in sorted(MERGE_DONOR_BY_RACE.items())
    },
    "merge_gold_cost": {str(GOLD_ITEM_ID): MERGE_GOLD_COST},
    "policy": (
        "Decompose is limited to unlocked, unequipped type-1 star-3/4 servants at stage 1; "
        "merge is limited to the 82 statically derived visible private type-2 targets and "
        "one unlocked, unequipped same-race stage-1 donor, with gold item 2 x 100."
    ),
}
RULES_SHA256 = sha256(json.dumps(
    _RULES_PAYLOAD, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
RULES_DOCUMENT = {
    "scope": "Bounded local compatibility derived from frozen client rules; no official successful 46030/46031 or 46032/46033 capture is available.",
    "provider_command": PROVIDER_COMMAND,
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "rpc": {
        "request": "p46_pb.cs_46032",
        "response": "p46_pb.sc_46033",
        "response_fields": ["result", "return_list"],
        "response_policy": "Preview builds result=0 and aggregated permanent item rows; server-schema fields are result and repeated item_hrl_pb.item_net_rec.",
        "provider_update": "Existing 17023 aggregation emits absolute normal_items and weapon_list removals from 46011 diffs.",
        "provider_notification": False,
        "hero_notification": False,
        "task_effect": False,
        "task_state_replay": True,
    },
    "merge": {
        "rpc": {
            "request": "p46_pb.cs_46030",
            "response": "p46_pb.sc_46031",
            "response_fields": ["result", "servant_uid"],
            "local_response": "{result:0,servant_uid:new_uid}",
            "official_success_capture": False,
        },
        "intent": {
            "kind": "servant_merge",
            "target_id": "servant_id",
            "request": {"cost_uid_list": "one uint64 donor UID", "new_uid": "reserved uint64"},
            "uid_reservation": "gear.next_instance_ids over durable consumed-instance history",
        },
        "targets": {
            "count": len(MERGE_TARGETS),
            "ids": sorted(MERGE_TARGETS),
            "config": "type 2, starlevel 5, display_type 0, spec_char[1] > 0 and summon_blocked != 1",
            "display_type_illustration_gate": False,
            "hero_ownership_gate": False,
        },
        "visibility": {
            "provider": 12099,
            "hide_types": {"HERO": HIDE_TYPE_HERO, "WEAPON_SERVANT": HIDE_TYPE_WEAPON_SERVANT},
            "hero_mapping_provider": "ConfigHelper runtime assignment HeroCfg[hero].spec_servant",
            "direct_servant_hide": True,
            "hero_spec_servant_hide": True,
        },
        "donor": {
            "count": 1,
            "item_by_race": {str(race): item_id for race, item_id in sorted(MERGE_DONOR_BY_RACE.items())},
            "stage": 1,
            "reject_locked": True,
            "reject_all_hero_references_including_locked_heroes": True,
            "same_race_as_target": True,
        },
        "cost": {"item_id": GOLD_ITEM_ID, "num": MERGE_GOLD_COST,
                 "provider": 15009, "source": 15009},
        "provider_update": {
            "46011": "remove donor and add {uid:new_uid,id:target,stage:1,is_locked:0}",
            "52001": "append {id:target,is_view:0} only when absent; preserve existing rows",
            "notification": "17023 old servant UID num=0 and new UID num=1 precede reply",
        },
        "unknown_official_semantics": [
            "Official failure result codes and UID allocation algorithm are not captured; local UID reservation follows the existing durable gear history mechanism.",
            "Client callback details are static evidence; no official successful 46030/46031 packet was sampled.",
        ],
    },
    "selection": {
        "request_field": "servant_list",
        "uid_type": "uint64",
        "uid_limit": MAX_DECOMPOSE_UIDS,
        "uid_order": "sorted unique in persisted intent",
        "target_id": 1,
        "eligible_star_levels": sorted(ELIGIBLE_STAR_LEVELS),
        "eligible_stage": 1,
        "reject_locked": True,
        "reject_all_hero_references_including_locked_heroes": True,
        "reject_stage_other_than_one": True,
        "reject_unknown_or_unsupported_config": True,
        "reject_star_5": True,
    },
    "returns": {
        "item_id": OUTPUT_ITEM_ID,
        "by_starlevel": {
            str(star): [{"id": item_id, "num": amount} for item_id, amount in rows]
            for star, rows in sorted(RETURN_BY_STAR.items())
        },
        "quote_reads_stage": False,
        "quote_applies_stage_multiplier": False,
        "server_stage_multiplier_unverified": True,
        "output_source_provider": 17009,
        "output_must_be_permanent": True,
        "insufficient_or_overflow_mutates_nothing": True,
    },
    "unclosed": [
        "46032 stage greater than one is conservatively rejected; UI permits stage>0 but server return behavior is not captured.",
        "46032 star five is hidden by the decompose UI; its configured base return exists but eligibility is not established.",
        "No official successful 46030/46031 or 46032/46033 packet capture is available; merge remains a bounded local compatibility contract.",
    ],
    "sources": RAW_SOURCES,
    "config_table_sha256": CONFIG_TABLE_SHA256,
    "servant_rules_sha256": servant_rules.RULES_SHA256,
    "item_rules_sha256": item_rules.RULES_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "rules_sha256": RULES_SHA256,
}


class Projector:
    """Replay bounded servant merge and decompose intents against provider 46011."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        if type(values) is not dict:
            _fail("values-invalid")
        try:
            self._provider = deepcopy(_candidate_provider(values))
        except ValueError:
            # Task shadow replay may receive a deliberately partial provider
            # view. Account preview remains strict and reloads from `values`.
            self._provider = None
        self._response = {"result": 0, "return_list": []}
        self._provider_updates: dict[int, dict] = {}

    def preview(
        self, transaction: object, own: object, values: object,
        *, shared: bool = False,
    ) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        # Shared replay may have advanced 46011 since this instance was made.
        candidate_provider = _candidate_provider(values)
        trial = copy(self)
        trial._provider_updates = {}
        if transaction["kind"] == "servant_decompose":
            rewards, reward_rows = _rewards_for(
                candidate_provider, own, values, transaction["request"],
            )
            removed = set(transaction["request"]["servant_list"])
            candidate_provider["servant_list"] = [
                row for row in candidate_provider["servant_list"] if row["uid"] not in removed
            ]
            trial._provider = candidate_provider
            trial._response = {"result": 0, "return_list": deepcopy(reward_rows)}
            return trial, deepcopy(own), {}, rewards
        candidate_provider, illustrated, _consumed_id, response = _merge_candidates(
            candidate_provider, own, values, transaction["target_id"], transaction["request"],
        )
        trial._provider = candidate_provider
        trial._response = {"result": 0, **response}
        trial._provider_updates = {52001: illustrated}
        return trial, deepcopy(own), {GOLD_ITEM_ID: MERGE_GOLD_COST}, {}

    def preview_for_tasks(
        self, transaction: object, own: object, values: object,
        *, shared: bool = True,
    ) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        """Carry only already-account-validated servant UID/cost effects."""
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("task-projection-invalid")
        source = values.get(PROVIDER_COMMAND)
        if type(source) is dict:
            provider = deepcopy(source)
        elif self._provider is not None:
            provider = deepcopy(self._provider)
        else:
            provider = {"servant_list": []}
        rows = provider.get("servant_list")
        if type(rows) is not list:
            rows = []
        trial = copy(self)
        trial._provider_updates = {}
        if transaction["kind"] == "servant_decompose":
            removed = set(transaction["request"]["servant_list"])
            provider["servant_list"] = [
                row for row in rows
                if type(row) is not dict or row.get("uid") not in removed
            ]
            trial._response = {"result": 0, "return_list": []}
            costs: dict[int, int] = {}
        else:
            donor_uid, new_uid = _merge_request(transaction["request"])
            donor = next((row for row in rows
                          if type(row) is dict and row.get("uid") == donor_uid), None)
            provider["servant_list"] = [
                row for row in rows
                if type(row) is not dict or row.get("uid") != donor_uid
            ]
            present = any(type(row) is dict and row.get("uid") == new_uid
                          for row in provider["servant_list"])
            if not present:
                provider["servant_list"].append({
                    "uid": new_uid, "id": transaction["target_id"],
                    "stage": 1, "is_locked": 0,
                })
            trial._response = {"result": 0, "servant_uid": new_uid}
            costs = {GOLD_ITEM_ID: MERGE_GOLD_COST}
        trial._provider = provider
        return trial, own if shared else deepcopy(own), costs, {}

    def apply(
        self, transaction: object, own: dict, values: dict,
        balances: dict[int, int], sources: dict[int, int],
    ) -> list[dict[str, int]]:
        trial, _own_candidate, costs, rewards = self.preview(
            transaction, own, values, shared=True,
        )
        if transaction["kind"] == "servant_decompose":
            if costs:
                _fail("unexpected-cost")
            next_balances, next_sources = _wallet_after_rewards(
                rewards, values, balances, sources,
            )
        else:
            if costs != {GOLD_ITEM_ID: MERGE_GOLD_COST} or rewards:
                _fail("merge-wallet-delta-invalid")
            next_balances, next_sources = _wallet_after_merge_cost(
                values, balances, sources,
            )
        reward_rows = [
            {"id": item_id, "num": amount}
            for item_id, amount in sorted(rewards.items())
        ]
        # Publish provider and wallet candidates only after every check passes.
        self._provider = trial._provider
        self._response = trial._response
        self._provider_updates = trial._provider_updates
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return reward_rows

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = self._provider
        return values


__all__ = [
    "BUNDLE_SHA256", "CONFIG_TABLE_SHA256", "DEPENDENCY_PROVIDER_COMMANDS",
    "ELIGIBLE_STAR_LEVELS", "EXTRA_PROVIDER_COMMANDS", "GOLD_ITEM_ID",
    "HERO_SPEC_SERVANT", "MAX_DECOMPOSE_UIDS", "MERGE_DONOR_BY_RACE",
    "MERGE_GOLD_COST", "MERGE_TARGETS", "NO_TASK_EFFECT", "NOTIFY_HERO",
    "NOTIFY_PROVIDER", "OUTPUT_ITEM_ID", "PROVIDER_COMMAND", "RAW_SOURCES",
    "REPLAY_TASK_STATE", "RESULT_ONLY_RESPONSE", "RETURN_BY_STAR",
    "RULES_DOCUMENT", "RULES_SHA256", "RPC_SPECS", "SCHEMA_SHA256",
    "TRANSACTION_KINDS", "Projector", "allowed_targets", "make_transaction",
    "make_transaction_for_plan", "validate_intent", "validate_response",
]
