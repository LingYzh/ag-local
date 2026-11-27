"""Bounded 58218 back-home lock and 58126 skin preference projections.

For 58218, the frozen client only emits the no-lock value and idol-training
lock value. A request is accepted only for a locally owned, unlocked hero
represented in 58001 whose known occupancy state is OutDorm. The occupation
rule is intentionally narrower than the unknown server-wide rule: unsupported
or occupied state returns local result 2. For 58126, a request is accepted
only for a locally owned, unlocked hero with a paired frozen skin and valid
58001 settings. The skin gate does not depend on unrelated occupation data.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 58001
DEPENDENCY_PROVIDER_COMMANDS = (14009, 58169, 58003)
EXTRA_PROVIDER_COMMANDS = (58003,)
REPLAY_KEY = (58001, "dorm_preferences")
TRANSACTION_KINDS = frozenset({"dorm_hero_lock", "dorm_hero_skin", "dorm_open", "dorm_deploy", "dorm_recall", "dorm_gift", "dorm_room_positions"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO_KINDS = frozenset({'dorm_gift'})
RENDER_LAST = True

LOCK_NONE = 0
LOCK_FOR_IDOL_TRAINING = 1
LOCK_TYPES = frozenset({LOCK_NONE, LOCK_FOR_IDOL_TRAINING})
_UINT32_MAX = 0xFFFFFFFF
_COMMAND = 58218
_SKIN_COMMAND = 58126
_REQUEST_MESSAGE = "p58_pb.cs_58218"
_RESPONSE_MESSAGE = "p58_pb.sc_58219"
_SKIN_REQUEST_MESSAGE = "p58_pb.cs_58126"
_SKIN_RESPONSE_MESSAGE = "p58_pb.sc_58127"
SKIN_SOURCE_VIEW = 1
SKIN_SOURCE_FURNITURE = 2
SKIN_SOURCES = frozenset({SKIN_SOURCE_VIEW, SKIN_SOURCE_FURNITURE})
BACKHOME_HERO_SKIN_HERO = {
    1011: 1011, 1012: 1012, 1013: 1013, 1015: 1015, 1016: 1016, 1017: 1017,
    1019: 1019, 1020: 1020, 102003: 1020, 1021: 1021, 1022: 1022, 1024: 1024,
    1026: 1026, 1027: 1027, 1028: 1028, 1032: 1032, 1033: 1033, 1034: 1034,
    1035: 1035, 1037: 1037, 1038: 1038, 1039: 1039, 1041: 1041, 1042: 1042,
    1043: 1043, 1044: 1044, 104402: 1044, 1045: 1045, 1046: 1046, 1047: 1047,
    1048: 1048, 1049: 1049, 1050: 1050, 1052: 1052, 1053: 1053, 1054: 1054,
    1055: 1055, 1056: 1056, 1058: 1058, 1059: 1059, 1060: 1060, 1061: 1061,
    1066: 1066, 1067: 1067, 1068: 1068, 1070: 1070, 1071: 1071, 1072: 1072,
    1073: 1073, 1074: 1074, 1075: 1075, 1076: 1076, 107602: 1076, 1077: 1077,
    1080: 1080, 1081: 1081, 1083: 1083, 1084: 1084, 1085: 1085, 108502: 1085,
    1089: 1089, 1093: 1093, 1094: 1094, 1095: 1095, 109502: 1095, 1096: 1096,
    1097: 1097, 1099: 1099, 1111: 1111, 1119: 1119, 1127: 1127, 1132: 1132,
    1133: 1133, 1137: 1137, 1138: 1138, 1139: 1139, 1148: 1148, 1150: 1150,
    1156: 1156, 1158: 1158, 1166: 1166, 1170: 1170, 1184: 1184, 1194: 1194,
    1197: 1197, 1199: 1199, 1211: 1211, 1248: 1248, 1284: 1284,
}

# Frozen dorm_gift_cfg.json, sha256 3663d676658fe615017240a95bd4c247fb8a561ff5e6e0e785af3a523461235f.
DORM_GIFT_LIMITS = {951001: 10,
 951002: 1,
 951003: 1,
 951004: 1,
 951005: 1,
 951007: 1,
 951008: 10,
 951009: 10,
 951010: 10,
 951011: 10,
 951012: 4,
 951018: 10,
 951021: 10,
 951023: 1,
 951024: 10,
 951025: 10,
 951026: 10,
 951101: 1,
 951102: 1,
 951103: 1,
 951104: 10,
 951105: 10,
 951106: 10,
 951107: 10,
 951108: 10,
 951109: 10,
 951110: 10,
 951111: 10,
 951112: 10,
 951113: 10,
 951114: 10,
 951115: 1,
 951116: 10,
 951117: 1,
 951118: 10,
 951119: 1,
 951120: 10,
 951121: 10,
 951122: 10,
 951123: 1,
 951124: 4,
 951125: 10,
 951126: 10,
 951127: 1,
 951128: 1,
 951131: 1,
 951201: 10,
 951202: 1,
 951203: 1,
 951204: 1,
 951205: 1,
 951206: 1,
 951207: 10,
 951208: 10,
 951209: 1,
 951210: 10,
 951211: 10,
 951212: 10,
 951213: 10,
 951214: 4,
 951215: 10,
 951216: 10,
 951217: 1,
 951218: 10,
 951219: 1,
 951220: 1,
 951221: 1,
 951222: 1,
 951223: 1,
 951401: 1,
 951402: 1,
 951403: 1,
 951404: 10,
 951405: 10,
 951406: 10,
 951407: 10,
 951408: 10,
 951409: 1,
 951410: 10,
 951411: 10,
 951412: 10,
 951413: 10,
 951414: 10,
 951415: 10,
 951416: 1,
 951417: 10,
 951418: 10,
 951419: 10,
 951420: 10,
 951422: 1,
 951423: 1,
 951424: 10,
 951425: 1,
 951426: 1,
 951427: 1,
 951428: 1,
 951501: 10,
 951502: 1,
 951503: 10,
 951504: 10,
 951505: 10,
 951506: 10,
 951507: 10,
 951601: 10,
 951602: 10,
 951603: 10,
 951604: 10,
 951605: 1,
 951606: 1,
 951607: 1,
 951608: 1,
 951609: 1,
 951610: 10,
 951611: 10,
 951612: 10,
 951613: 10,
 951614: 10,
 951615: 1,
 951616: 1,
 951617: 1,
 951618: 1,
 951701: 10,
 951702: 10,
 951703: 10,
 951704: 10,
 951705: 10,
 951706: 10,
 951707: 10,
 951708: 1,
 951801: 10,
 951802: 10,
 951803: 10,
 951804: 10,
 951805: 10,
 951806: 10,
 951807: 10,
 951901: 10,
 951902: 10,
 951903: 1,
 951904: 1,
 951905: 10,
 951906: 10,
 951907: 10,
 951908: 1,
 951909: 1,
 951910: 10,
 951911: 10,
 951912: 1,
 951913: 1,
 951914: 4,
 951915: 1,
 951916: 1,
 951917: 10,
 951918: 10,
 951919: 1,
 951920: 1,
 951921: 1,
 952002: 10,
 952003: 1,
 952004: 10,
 952005: 10,
 952006: 10,
 952007: 10,
 952008: 10,
 952009: 10,
 952010: 10,
 952011: 10,
 952012: 10,
 952013: 10,
 952014: 10,
 952015: 1,
 952016: 1,
 952017: 1,
 952018: 1,
 952019: 1,
 952020: 10,
 952021: 1,
 952022: 4,
 952023: 1,
 952024: 1,
 952101: 10,
 952102: 1,
 952103: 10,
 952104: 10,
 952105: 1,
 952106: 10,
 952107: 10,
 952108: 10,
 952109: 10,
 952110: 10,
 952111: 10,
 952112: 10,
 952113: 10,
 952114: 10,
 952115: 10,
 952116: 10,
 952117: 4,
 952118: 10,
 952119: 10,
 952120: 1,
 952121: 1,
 952122: 1,
 952123: 1,
 952124: 1,
 952125: 1,
 952126: 1,
 952127: 1,
 952128: 1,
 952201: 10,
 952202: 10,
 952203: 10,
 952204: 10,
 952205: 10,
 952206: 10,
 952207: 10,
 952208: 10,
 952209: 10,
 952210: 10,
 952211: 10,
 952212: 1,
 952213: 1,
 952214: 1,
 952215: 1,
 952216: 1,
 952217: 1,
 952218: 1,
 952219: 8,
 952220: 10,
 952221: 10,
 952222: 10,
 952223: 10,
 952224: 10,
 952225: 10,
 952226: 10,
 952227: 10,
 952228: 10,
 952229: 1,
 952230: 1,
 952231: 1,
 952401: 10,
 952402: 10,
 952403: 10,
 952404: 10,
 952405: 10,
 952406: 1,
 952407: 1,
 952408: 10,
 952409: 10,
 952410: 10,
 952411: 1,
 952412: 1,
 952413: 10,
 952414: 1,
 952415: 10,
 952416: 10,
 952417: 10,
 952418: 10,
 952419: 10,
 952420: 1,
 952421: 10,
 952422: 10,
 952423: 10,
 952426: 1,
 952501: 10,
 952502: 10,
 952503: 10,
 952504: 10,
 952505: 1,
 952506: 10,
 952507: 1,
 952508: 1,
 952509: 1,
 952510: 1,
 952601: 1,
 952602: 1,
 952603: 1,
 952604: 10,
 952605: 10,
 952606: 10,
 952607: 10,
 952608: 10,
 952609: 10,
 952610: 10,
 952611: 10,
 952612: 10,
 952613: 10,
 952614: 10,
 952615: 1,
 952616: 10,
 952617: 10,
 952618: 1,
 952619: 1,
 952620: 1,
 952701: 10,
 952702: 10,
 952703: 10,
 952704: 10,
 952705: 10,
 952706: 10,
 952707: 10,
 952708: 1,
 952709: 1,
 952710: 10,
 952711: 10,
 952712: 10,
 952713: 10,
 952714: 10,
 952715: 1,
 952716: 10,
 952717: 1,
 952718: 1,
 952719: 1,
 952801: 10,
 952802: 1,
 952803: 10,
 952804: 10,
 952805: 10,
 952806: 10,
 952807: 10,
 952808: 10,
 952809: 1,
 952810: 1,
 952811: 10,
 952812: 10,
 952813: 10,
 952814: 10,
 952815: 10,
 952816: 10,
 952817: 10,
 952818: 10,
 952819: 10,
 952820: 10,
 952821: 10,
 952822: 1,
 952823: 1,
 952824: 1,
 952901: 1,
 952902: 1,
 952903: 1,
 952904: 1,
 952905: 10,
 952906: 10,
 952907: 10,
 952908: 10,
 952909: 10,
 952910: 10,
 952911: 10,
 952912: 16,
 952913: 10,
 952914: 10,
 952915: 10,
 952916: 10,
 952917: 10,
 952918: 10,
 952919: 1,
 952920: 1,
 952921: 1,
 953001: 10,
 953002: 10,
 953003: 10,
 954001: 10,
 954002: 10,
 954003: 10,
 955001: 10,
 955002: 10,
 955003: 10,
 955004: 10,
 955005: 10,
 955006: 10,
 955007: 10,
 955008: 1,
 955009: 10,
 955010: 10,
 955011: 10,
 955012: 10,
 955013: 10,
 955014: 10,
 955015: 10,
 955016: 10,
 955017: 10,
 955018: 10,
 955019: 1,
 955020: 1,
 955021: 1}
PRIVATE_ROOM_IDS = frozenset(range(6, 68))
OPEN_ROOM_IDS = PRIVATE_ROOM_IDS | {5}
PUBLIC_DOOR = 101
FIRST_FLOOR_PRIVATE_DOORS = 7
DOORS_PER_UPPER_FLOOR = 11
PRIVATE_DOORS = range(PUBLIC_DOOR + 1, PUBLIC_DOOR + 1 + FIRST_FLOOR_PRIVATE_DOORS + 5 * DOORS_PER_UPPER_FLOOR)
PUBLIC_ROOM_DEFAULTS = ((961001,1),(961002,1),(961003,1),(961004,1),(39,10000),(41701,700),
                        (951001,1),(951006,1),(951017,1),(951019,1),(951020,1),(951022,1),(951009,1),(951010,1))
PRIVATE_ROOM_DEFAULTS = ((951013,1),(951014,1),(951027,1))

RPC_SPECS = {
    58130: ('dorm_open', 'p58_pb.cs_58130', 'p58_pb.sc_58131', {'architecture_id', 'pos_id'}, set()),
    58132: ('dorm_deploy', 'p58_pb.cs_58132', 'p58_pb.sc_58133', {'architecture_id', 'hero_id'}, {'hero_id'}),
    58134: ('dorm_recall', 'p58_pb.cs_58134', 'p58_pb.sc_58135', {'architecture_id', 'hero_id'}, set()),
    58136: ('dorm_gift', 'p58_pb.cs_58136', 'p58_pb.sc_58137', {'hero_id', 'furniture'}, {'furniture'}),
    58146: ('dorm_room_positions', 'p58_pb.cs_58146', 'p58_pb.sc_58147', {'dorm_pos_list'}, {'dorm_pos_list'}),
    _COMMAND: (
        "dorm_hero_lock", _REQUEST_MESSAGE, _RESPONSE_MESSAGE,
        {"hero_id", "type"}, set(),
    ),
    _SKIN_COMMAND: (
        "dorm_hero_skin", _SKIN_REQUEST_MESSAGE, _SKIN_RESPONSE_MESSAGE,
        {"hero_id", "skin_id", "source"}, set(),
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    'fresh_dorm_policy': {'source_account_db': 'd722a54d142113fc2cdfb4d94b0b1d4ab18c9e56285c268a0ada9a07975b6809',
        'source_gifts': '3663d676658fe615017240a95bd4c247fb8a561ff5e6e0e785af3a523461235f',
        'client_config_sha256': '3bbf853bc475c4d40b4a29d0d697b712ccd1f7cca4ea24bd3fd90b1f4d27c938',
        'open': 'public room 5 and private rooms 6..67; rooms 5/6/7 free, later 41701 x800; exact BackHomeCfg default items',
        'position': 'old local 1..62 accepted; native public 101, private 102..163 (7 first floor and 11 on each of 5 upper floors); 58146 swaps owned private doors on the same floor atomically',
        'deploy': 'owned archive, single private occupant and no second private room',
        'gift': 'whole configured batch backed by ungifted stock and per-room limits'},
    'gift_trust': 'each item grants 500 trust exp to exactly the owned requested form or sole owned form of that archive, capped at its current level; trust level 0 remains locked, never auto-upgrade',
    'canteen_occupancy': 'join only existing58001/58003 rooms; omitted protobuf repeated archives_id means empty, explicit malformed or divergent occupants still reject; no room or occupant inferred from unknown data',
    "scope": "58218 {hero_id,type}; accept only an owned unlocked hero present in 58001 and effective OutDorm state; type is 0/1. 58126 {hero_id,skin_id,source}; accept only a currently back-home owned unlocked hero and an owned BackHomeHeroSkinCfg skin for that hero; source is 1/2.",
    "duplicate": "A request whose type already equals the stored is_lock succeeds without a provider change or role-ledger append. A skin request already present in 58001.hero_setting succeeds without a provider change.",
    "unsupported_state": "Any occupancy, missing/malformed occupancy provider, or unknown state is local result 2; this is not claimed as an official failure code.",
    "effects": {
        "provider": "58001.backhome_hero[hero_id].is_lock for 58218; upsert 58001.hero_setting[{hero_id,skin_id}] for 58126. Merge only these fields so the two operations and other 58001 rows survive interleaving.",
        "own_account": "unchanged",
        "wallet": "unchanged",
        "tasks": "unchanged",
        "timers": "none",
        "notifications": "No server push. 58218 success callback updates DormData and invokes DORM_LOCK_HERO_FOR_FEATURE(hero_id,type). 58126 success callback updates DormDataTemplate.SetHeroSkinID and emits DORM_HERO_SKIN_CHANGE locally.",
    },
    "occupancy": {
        "career": "58001.canteens[].careers[].hero_id",
        "entrust": "58001.canteens[].entrust[].hero_list[]",
        "dorm": "58001.dorm[].archives_id[]",
        "idol_camp": "58169.hero_pos_list[].hero_id",
        "identity_link": "match 58001.backhome_hero by hero_id and use archives_id for dorm/entrust occupancy; conservatively check both identifiers against career and idol lists.",
        "priority": ["InIdolTraineeCamp", "InCanteenEntrust", "InCanteenJob", "InPublicDorm", "InPrivateDorm", "OutDorm"],
    },
    "source_sha256": {
        "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "p58_pb_lua": "b94260e17da821003bfd4913d4f4679a596216d6f1222aba1847f6010934bbb7",
        "BackHomeAction_lua": "0f6ffe0f328cd7136252da787d1d0babf4b3db26535426bb922fe15565bc5524",
        "BackHomeAction_trace": "87591f96ed045d33ebb21aa6ee1caba8a8d71b20694e431d6fc27abbe74c13e7",
        "DormConst_lua": "9574ae1740e9743d5ab66e83a7ecc710a9d6ee1559defc6b00c3c9b92a6d2e13",
        "DormConst_trace": "54b85e7f5b4abc787fd99c33ef932eaeada759db1f96eb72f9de08be3cf64543",
        "IdolTraineeTrainInfoPage_lua": "32bc9a5856cd5003a8b43e3195f467485d3af8afc522525ccee8c756c35a1ae6",
        "IdolTraineeTrainInfoPage_trace": "cbf1c5fd6e803c6845814e5117c4354e99bb640cf5c578f1c0ee8b617d59326c",
        "DormData_lua": "bddc73c8cc0aa8bd00023dc8bfa7ae49e802d79ce31f86691b186420ed3f2e6e",
        "DormData_trace": "0341958eed7a1e16b761c1871ab57b781ba2e236857480e321ffaafac74a2ebb",
        "DormDataTemplate_lua": "5f464511b05aad9d677b1e56561c5a4a4914191d70e8896919ef6cabe10742b9",
        "DormDataTemplate_trace": "e3fb385f2d220f3e9ac3891aec777ccf49689ccd95c3ada4ed581a525746cd39",
        "IdolTraineeData_lua": "36f53ec0f65d6f46354f9ef1ccb759970bea7374faee00eb7127a7eec897217a",
        "IdolTraineeData_trace": "a71ca9639d51269bd6b85669c7f18e3436bf2eacb22063c3a20cd67cc233b508",
        "DormAction_lua": "3b0fc610dcb033ac01a77a1f5359fa3b54bba36335d686d18e9e511eb0cb3f51",
        "DormAction_trace": "a9d99c7ba6ba5cac9204bddf5daeeeebfe3abbf7f1ecc400d223fd3e9d0ddef1",
        "BackHomeHeroSkinCfg_lua": "d7423b0283318e48785442c704f7093550a4f8b7573f1a558c2a263929833252",
        "DormHeroChangeSkinView_lua": "2ae464a2e388d8030077ea9054edee35436c628565cd1f0c7aa03436c5663bc3",
        "change_skin_end_lua": "401d099806864fc5a0405b8d69e07203dde7b30b45ac5a0296796aa341ad2b56",
    },
    "wire": {
        "cs_58218": ["hero_id:uint32 required", "type:uint32 required"],
        "sc_58219": ["result:uint32 required"],
        "request_types": {"0": "DormConst.LOCK_HERO_FOR_FEATURE.NONE", "1": "DormConst.LOCK_HERO_FOR_FEATURE.LOCK_FOR_IDOL_TRAINING"},
        "cs_58126": ["hero_id:uint32 required", "skin_id:uint32 required", "source:uint32 required"],
        "sc_58127": ["result:uint32 required"],
        "skin_sources": {"1": "DormConst.DORM_CHANGESKIN_TYPE.view", "2": "DormConst.DORM_CHANGESKIN_TYPE.furniture"},
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _fail(code: str) -> None:
    raise ValueError(f"dorm-hero-lock-{code}")


def _repeated(record: dict, field: str, error: str) -> list:
    """Apply protobuf's empty-list default while rejecting malformed values."""
    value = record.get(field, [])
    if type(value) is not list:
        _fail(error)
    return value


def _request_values(request: object) -> tuple[int, int] | None:
    if (type(request) is not dict or set(request) != {"hero_id", "type"}
            or not _uint(request.get("hero_id"), positive=True)
            or type(request.get("type")) is not int
            or request["type"] not in LOCK_TYPES):
        return None
    return request["hero_id"], request["type"]


def _skin_request_values(request: object) -> tuple[int, int, int] | None:
    if (type(request) is not dict
            or set(request) != {"hero_id", "skin_id", "source"}
            or not _uint(request.get("hero_id"), positive=True)
            or not _uint(request.get("skin_id"), positive=True)
            or type(request.get("source")) is not int
            or request["source"] not in SKIN_SOURCES
            or BACKHOME_HERO_SKIN_HERO.get(request["skin_id"]) != request["hero_id"]):
        return None
    return request["hero_id"], request["skin_id"], request["source"]


def _owned_hero_ids(own: object) -> set[int]:
    if type(own) is not dict:
        _fail("own-provider-invalid")
    result: set[int] = set()
    seen: set[int] = set()
    for row in _repeated(own, "hero_info_list", "own-provider-invalid"):
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("own-hero-row-invalid")
        hero_id = row["hero_base_info"].get("id")
        unlocked = row.get("unlock")
        if (not _uint(hero_id, positive=True) or type(unlocked) is not int
                or unlocked not in (0, 1) or hero_id in seen):
            _fail("own-hero-row-invalid")
        seen.add(hero_id)
        if unlocked == 1:
            result.add(hero_id)
    return result


def _owned_skin_ids(own: object) -> dict[int, set[int]]:
    if type(own) is not dict:
        _fail("own-provider-invalid")
    result: dict[int, set[int]] = {}
    seen_heroes: set[int] = set()
    for row in _repeated(own, "hero_info_list", "own-provider-invalid"):
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("own-hero-row-invalid")
        hero_id = row["hero_base_info"].get("id")
        unlocked = row.get("unlock")
        if (not _uint(hero_id, positive=True) or type(unlocked) is not int
                or unlocked not in (0, 1) or hero_id in seen_heroes):
            _fail("own-hero-row-invalid")
        seen_heroes.add(hero_id)
        skin_ids: set[int] = set()
        seen_skins: set[int] = set()
        for skin in _repeated(row, "unlocked_skin", "own-skin-list-invalid"):
            if (type(skin) is not dict
                    or not _uint(skin.get("skin_id"), positive=True)
                    or not _uint(skin.get("time"))
                    or skin["skin_id"] in seen_skins):
                _fail("own-skin-row-invalid")
            seen_skins.add(skin["skin_id"])
            if unlocked == 1:
                skin_ids.add(skin["skin_id"])
        if unlocked == 1:
            result[hero_id] = skin_ids
    return result


def _backhome_rows(provider: object) -> tuple[dict, dict[int, dict]]:
    if type(provider) is not dict:
        _fail("backhome-provider-invalid")
    by_hero: dict[int, dict] = {}
    archives: set[int] = set()
    for row in _repeated(provider, "backhome_hero", "backhome-provider-invalid"):
        if type(row) is not dict:
            _fail("backhome-row-invalid")
        hero_id = row.get("hero_id")
        archive_id = row.get("archives_id")
        locked = row.get("is_lock")
        if (not _uint(hero_id, positive=True) or not _uint(archive_id, positive=True)
                or type(locked) is not int or locked not in LOCK_TYPES
                or hero_id in by_hero or archive_id in archives):
            _fail("backhome-row-invalid")
        by_hero[hero_id] = row
        archives.add(archive_id)
    return provider, by_hero


def _occupied_ids(provider: dict, idol_provider: object) -> tuple[set[int], set[int]]:
    """Return occupied hero ids and archive ids; reject incomplete status sources."""
    occupied_hero_ids: set[int] = set()
    occupied_archive_ids: set[int] = set()
    for canteen in _repeated(provider, "canteens", "canteen-provider-invalid"):
        if type(canteen) is not dict:
            _fail("canteen-provider-invalid")
        for career in _repeated(canteen, "careers", "canteen-provider-invalid"):
            if type(career) is not dict or not _uint(career.get("hero_id"), positive=True):
                _fail("career-row-invalid")
            occupied_hero_ids.add(career["hero_id"])
        for entrust in _repeated(canteen, "entrust", "canteen-provider-invalid"):
            if type(entrust) is not dict:
                _fail("entrust-row-invalid")
            for hero_id in _repeated(entrust, "hero_list", "entrust-row-invalid"):
                if not _uint(hero_id, positive=True):
                    _fail("entrust-row-invalid")
                occupied_hero_ids.add(hero_id)

    for dorm in _repeated(provider, "dorm", "dorm-provider-invalid"):
        if type(dorm) is not dict:
            _fail("dorm-provider-invalid")
        for archive_id in _repeated(dorm, "archives_id", "dorm-row-invalid"):
            if not _uint(archive_id, positive=True):
                _fail("dorm-row-invalid")
            occupied_archive_ids.add(archive_id)

    if type(idol_provider) is not dict:
        _fail("idol-provider-invalid")
    for row in _repeated(idol_provider, "hero_pos_list", "idol-provider-invalid"):
        if (type(row) is not dict or not _uint(row.get("hero_id"), positive=True)
                or not _uint(row.get("pos"))):
            _fail("idol-row-invalid")
        occupied_hero_ids.add(row["hero_id"])
    return occupied_hero_ids, occupied_archive_ids


def _eligible_row(hero_id: int, own: object, values: object) -> tuple[dict, dict]:
    if type(values) is not dict:
        _fail("projection-values-invalid")
    provider, by_hero = _backhome_rows(values.get(PROVIDER_COMMAND))
    row = by_hero.get(hero_id)
    if row is None:
        _fail("hero-not-in-backhome-provider")
    if hero_id not in _owned_hero_ids(own):
        _fail("hero-not-owned-or-unlocked")
    occupied_hero_ids, occupied_archive_ids = _occupied_ids(
        provider, values.get(58169),
    )
    archive_id = row["archives_id"]
    # The normal client state resolver reports idol camp, entrust, job, public
    # dorm, private dorm, then OutDorm. We admit only the final state; checking
    # both wire hero and archive IDs is conservative where submodels use either.
    if (hero_id in occupied_hero_ids or archive_id in occupied_hero_ids
            or archive_id in occupied_archive_ids or hero_id in occupied_archive_ids):
        _fail("hero-occupied-or-state-unknown")
    return provider, row


def _skin_setting_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    if type(provider) is not dict:
        _fail("backhome-provider-invalid")
    rows = _repeated(provider, "hero_setting", "hero-setting-list-invalid")
    by_hero: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict
                or not _uint(row.get("hero_id"), positive=True)
                or not _uint(row.get("skin_id"), positive=True)
                or row["hero_id"] in by_hero):
            _fail("hero-setting-row-invalid")
        by_hero[row["hero_id"]] = row
    return rows, by_hero


def _eligible_skin(hero_id: int, skin_id: int, own: object,
                   values: object) -> tuple[dict, dict[int, dict]]:
    if type(values) is not dict:
        _fail("projection-values-invalid")
    provider, by_hero = _backhome_rows(values.get(PROVIDER_COMMAND))
    if hero_id not in by_hero:
        _fail("hero-not-in-backhome-provider")
    skins = _owned_skin_ids(own)
    if skin_id not in skins.get(hero_id, set()):
        _fail("skin-not-owned-by-unlocked-hero")
    rows, settings = _skin_setting_rows(provider)
    return provider, settings


def _native_door(room):
    pos = room['pos_id']
    if 1 <= pos <= len(PRIVATE_DOORS):
        return PUBLIC_DOOR if room['id'] == 5 else PUBLIC_DOOR + pos
    return pos


def _floor(pos):
    first_floor_end = PUBLIC_DOOR + FIRST_FLOOR_PRIVATE_DOORS
    return 1 if pos <= first_floor_end else 2 + (pos - first_floor_end - 1) // DOORS_PER_UPPER_FLOOR


def _move_rooms(request, room_map, detail_map):
    moves = {row['architecture_id']: row['pos_id'] for row in request['dorm_pos_list']}
    if not moves.keys() <= room_map.keys():
        _fail('dorm-room-not-owned')
    occupied = {_native_door(room) for ident, room in room_map.items() if ident not in moves}
    if occupied.intersection(moves.values()):
        _fail('dorm-door-occupied')
    for ident, pos in moves.items():
        previous = _native_door(room_map[ident])
        if previous not in PRIVATE_DOORS or _floor(previous) != _floor(pos):
            _fail('dorm-door-floor-mismatch')
        room_map[ident]['pos_id'] = detail_map[ident]['pos_id'] = pos


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or not _uint(now, positive=True)):
        return None
    if command == 58146:
        rows = request.get('dorm_pos_list') if type(request) is dict and set(request) == {'dorm_pos_list'} else None
        if (type(rows) is not list or not 1 <= len(rows) <= len(PRIVATE_DOORS)
                or any(type(row) is not dict or set(row) != {'architecture_id', 'pos_id'}
                       or type(row['architecture_id']) is not int or row['architecture_id'] not in PRIVATE_ROOM_IDS
                       or type(row['pos_id']) is not int or row['pos_id'] not in PRIVATE_DOORS for row in rows)
                or len({row['architecture_id'] for row in rows}) != len(rows)
                or len({row['pos_id'] for row in rows}) != len(rows)):
            return None
        return {'kind': 'dorm_room_positions', 'target_id': min(row['architecture_id'] for row in rows),
                'items': [], 'timestamp': now, 'request': deepcopy(request)}
    if command in (58130, 58132, 58134, 58136):
        fields = {58130: {'architecture_id', 'pos_id'}, 58132: {'architecture_id', 'hero_id'},
                  58134: {'architecture_id', 'hero_id'}, 58136: {'hero_id', 'furniture'}}[command]
        if type(request) is not dict or set(request) != fields:
            return None
        hero = request.get('hero_id')
        room = request.get('architecture_id')
        if command != 58136 and (type(room) is not int or room not in OPEN_ROOM_IDS):
            return None
        if command == 58130:
            pos = request['pos_id']
            if (not _uint(pos, positive=True) or
                    (pos > len(PRIVATE_DOORS) and not (pos == PUBLIC_DOOR if room == 5 else pos in PRIVATE_DOORS))):
                return None
        if command == 58132 and (type(hero) is not list or len(hero) != 1 or not _uint(hero[0], positive=True)):
            return None
        if command in (58134, 58136) and not _uint(hero, positive=True):
            return None
        if command == 58136:
            items = request['furniture']
            if (type(items) is not list or not 1 <= len(items) <= 128
                    or any(type(item) is not dict or set(item) != {'id', 'num'}
                           or item['id'] not in DORM_GIFT_LIMITS or not _uint(item['num'], positive=True)
                           for item in items)
                    or len({item['id'] for item in items}) != len(items)):
                return None
        kind = {58130:'dorm_open', 58132:'dorm_deploy', 58134:'dorm_recall', 58136:'dorm_gift'}[command]
        return {'kind': kind, 'target_id': hero if command == 58136 else room,
                'items': [], 'timestamp': now, 'request': deepcopy(request)}
    if command == _COMMAND:
        normalized = _request_values(request)
        if normalized is None:
            return None
        hero_id, lock_type = normalized
        kind = "dorm_hero_lock"
        normalized_request = {"hero_id": hero_id, "type": lock_type}
        target_id = hero_id
    else:
        normalized_skin = _skin_request_values(request)
        if normalized_skin is None:
            return None
        hero_id, skin_id, source = normalized_skin
        kind = "dorm_hero_skin"
        normalized_request = {"hero_id": hero_id, "skin_id": skin_id,
                              "source": source}
        target_id = hero_id
    return {
        "kind": kind,
        "target_id": target_id,
        "items": [],
        "timestamp": now,
        "request": normalized_request,
    }


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None:
        return None
    if command in (58130, 58132, 58134, 58136, 58146):
        return transaction
    try:
        own = values.get(14009) if type(values) is dict else None
        if command == _COMMAND:
            _eligible_row(transaction["target_id"], own, values)
        else:
            _eligible_skin(transaction["target_id"], transaction["request"]["skin_id"],
                           own, values)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    if transaction['kind'] in ('dorm_open', 'dorm_deploy', 'dorm_recall', 'dorm_gift', 'dorm_room_positions'):
        command = {'dorm_open': 58130, 'dorm_deploy': 58132, 'dorm_recall': 58134,
                   'dorm_gift': 58136, 'dorm_room_positions': 58146}[transaction['kind']]
        if make_transaction(command, transaction['request'], transaction['timestamp']) != transaction:
            _fail('intent-invalid')
    elif transaction["kind"] == "dorm_hero_lock":
        normalized = _request_values(transaction.get("request"))
        if normalized is None or normalized[0] != transaction["target_id"]:
            _fail("intent-invalid")
    else:
        normalized_skin = _skin_request_values(transaction.get("request"))
        if normalized_skin is None or normalized_skin[0] != transaction["target_id"]:
            _fail("intent-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    result: set[int] = set()
    skin_targets: set[int] = set()
    if type(values) is not dict:
        return {'dorm_hero_lock': result, 'dorm_hero_skin': skin_targets}
    try:
        provider, by_hero = _backhome_rows(values.get(PROVIDER_COMMAND))
    except ValueError:
        return {'dorm_hero_lock': result, 'dorm_hero_skin': skin_targets}
    try:
        occupied_hero_ids, occupied_archive_ids = _occupied_ids(
            provider, values.get(58169),
        )
        owned = _owned_hero_ids(values.get(14009))
    except ValueError:
        occupied_hero_ids, occupied_archive_ids, owned = set(), set(), set()
    for hero_id, row in by_hero.items():
        archive_id = row["archives_id"]
        if (hero_id in owned
                and hero_id not in occupied_hero_ids
                and archive_id not in occupied_hero_ids
                and archive_id not in occupied_archive_ids
                and hero_id not in occupied_archive_ids):
            result.add(hero_id)
    try:
        unlocked_skins = _owned_skin_ids(values.get(14009))
        _setting_rows, _settings_by_hero = _skin_setting_rows(provider)
    except ValueError:
        unlocked_skins = {}
    for hero_id in by_hero:
        if hero_id in unlocked_skins and any(
                BACKHOME_HERO_SKIN_HERO.get(skin_id) == hero_id
                for skin_id in unlocked_skins[hero_id]):
            skin_targets.add(hero_id)
    targets = {'dorm_hero_lock': result, 'dorm_hero_skin': skin_targets}
    if type(values.get(58003)) is dict:
        targets.update({'dorm_open': set(OPEN_ROOM_IDS), 'dorm_deploy': set(OPEN_ROOM_IDS),
                        'dorm_recall': set(OPEN_ROOM_IDS), 'dorm_room_positions': set(PRIVATE_ROOM_IDS),
                        'dorm_gift': set(BACKHOME_HERO_SKIN_HERO) | set(row['archives_id'] for row in by_hero.values())})
    return targets


class Projector:
    """Persist lock/skin preferences as field-scoped overlays on 58001."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        # h07 ReplayCheckpoint borrows this frozen seed provider for read-only
        # restore. Keep the existing local name as an alias for render fallback.
        self._base_provider = self._provider
        self._lock_by_hero: dict[int, int] = {}
        self._skin_by_hero: dict[int, int] = {}
        self._dorm_state: dict = {}
        self._provider_updates: dict = {}

    def apply_canteen_occupancy(self, home, rich, previous_form, next_form, public_capacity=None):
        """Update only existing room occupancy on a detached accepted candidate."""
        from v5_server.business import h09_backhome_skills as skills, h09_canteen_staff as staff
        if public_capacity is None:
            public_capacity = staff.PUBLIC_HALL_CAPACITY
        if (type(home) is not dict or type(rich) is not dict or type(public_capacity) is not int
                or public_capacity < 0 or type(previous_form) is not int or type(next_form) is not int
                or previous_form < 0 or next_form < 0):
            _fail('canteen-room-invalid')
        for form in (previous_form, next_form):
            if form == 0 or form in staff._FORM_ARCHIVE:
                continue
            npc = skills.DATA['npcs'].get(form)
            if npc is None or npc.get('job') not in (1, 2, 3):
                _fail('canteen-room-invalid')
        rooms = deepcopy(_repeated(home, 'dorm', 'dorm-provider-invalid'))
        details = deepcopy(_repeated(rich, 'dorms', 'dorm-provider-invalid'))
        room_map = {r['id']: r for r in rooms if type(r) is dict and r.get('id') in OPEN_ROOM_IDS}
        detail_map = {r['id']: r for r in details if type(r) is dict and r.get('id') in OPEN_ROOM_IDS}
        if len(room_map) != len(rooms) or len(detail_map) != len(details) or set(room_map) != set(detail_map):
            _fail('dorm-room-join-invalid')
        private_occupants = set()
        for ident, room in room_map.items():
            # Empty protobuf repeated fields are absent from decoded old
            # providers. Their omission has the same meaning as an empty list.
            a, b = room.get('archives_id', []), detail_map[ident].get('archives_id', [])
            if (type(a) is not list or type(b) is not list or a != b
                    or any(not _uint(v, positive=True) for v in a) or len(set(a)) != len(a)):
                _fail('dorm-room-join-invalid')
            if ident in PRIVATE_ROOM_IDS:
                if len(a) > 1 or any(v in private_occupants for v in a):
                    _fail('dorm-hero-occupied')
                private_occupants.update(a)
        old_archive = staff._FORM_ARCHIVE.get(previous_form)
        new_archive = staff._FORM_ARCHIVE.get(next_form)
        if old_archive == new_archive:
            return False
        public = room_map.get(staff.PUBLIC_HALL_ID)
        if public is not None:
            public.setdefault('archives_id', [])
        changed = False
        if public is not None and new_archive in public['archives_id']:
            public['archives_id'] = [a for a in public['archives_id'] if a != new_archive]
            changed = True
        if old_archive is not None and public is not None:
            occupied = any(old_archive in room.get('archives_id', []) for room in rooms)
            if not occupied and len(public['archives_id']) < public_capacity:
                public['archives_id'].append(old_archive)
                changed = True
        if not changed:
            return False
        furnitures = deepcopy(_repeated(home, 'furnitures', 'dorm-provider-invalid')) if 'furnitures' in home else []
        detail_map[staff.PUBLIC_HALL_ID]['archives_id'] = deepcopy(public['archives_id'])
        self._dorm_state = {'dorm': rooms, 'furnitures': furnitures}
        updated_rich = deepcopy(rich)
        updated_rich['dorms'] = details
        self._provider_updates = {58003: updated_rich}
        return True

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        trial = deepcopy(self)
        trial._provider_updates = {}
        if transaction['kind'] in ('dorm_open', 'dorm_deploy', 'dorm_recall', 'dorm_gift', 'dorm_room_positions'):
            own_candidate = own if shared else deepcopy(own)
            home = deepcopy(values.get(58001))
            rich = deepcopy(values.get(58003))
            if type(home) is not dict or type(rich) is not dict:
                _fail('dorm-providers-unavailable')
            # Wallet synchronization may materialize newly earned furniture
            # after this projector's field overlay ran. Restore accepted gift
            # counters onto those rows before checking stock again.
            prior = getattr(self, '_dorm_state', {})
            if prior:
                gift_counts = {row['furniture_id']: row['give_num'] for row in prior.get('furnitures', [])}
                for row in home.get('furnitures', []):
                    if row.get('furniture_id') in gift_counts:
                        row['give_num'] = gift_counts[row['furniture_id']]
            rooms = _repeated(home, 'dorm', 'dorm-provider-invalid')
            details = _repeated(rich, 'dorms', 'dorm-provider-invalid')
            home['dorm'], rich['dorms'] = rooms, details
            room_map = {r['id']: r for r in rooms if type(r) is dict and _uint(r.get('id'), positive=True)}
            detail_map = {r['id']: r for r in details if type(r) is dict and _uint(r.get('id'), positive=True)}
            if len(room_map) != len(rooms) or len(detail_map) != len(details) or set(room_map) != set(detail_map):
                _fail('dorm-room-join-invalid')
            kind, request = transaction['kind'], transaction['request']
            costs, refunds = {}, {}
            if kind == 'dorm_room_positions':
                _move_rooms(request, room_map, detail_map)
            elif kind == 'dorm_open':
                room_id, pos = request['architecture_id'], request['pos_id']
                if (room_id in room_map or any(r.get('pos_id') == pos for r in rooms)
                        or (pos >= PUBLIC_DOOR and any(_native_door(r) == pos for r in rooms))):
                    _fail('dorm-room-exists')
                cost = 0 if room_id in (5, 6, 7) else 800
                if cost: costs[41701] = cost
                from v5_server.business.h08_item_grants import grant_rewards
                grant_values = dict(values)
                for command, field in ((15009, 'currency_list'), (17009, 'material_list'), (58001, 'furnitures')):
                    provider = grant_values.get(command)
                    if type(provider) is not dict:
                        _fail('dorm-grant-provider-missing')
                    grant_values[command] = dict(provider)
                    grant_values[command].setdefault(field, [])
                defaults = PUBLIC_ROOM_DEFAULTS if room_id == 5 else PRIVATE_ROOM_DEFAULTS
                grant = grant_rewards(own, grant_values, [{'id': ident, 'num': count} for ident, count in defaults], transaction['timestamp'])
                if grant.provider_updates.keys() - {58001} or len(grant.wallet_rewards) != len(defaults):
                    _fail('dorm-grant-invalid')
                refunds = grant.wallet_rewards
                room = {'id': room_id, 'pos_id': pos, 'archives_id': [], 'exp': 0,
                        'liked_num': 0, 'give_furnitures': []}
                rooms.append(room)
                details.append(dict(deepcopy(room), layout={'temp_id': 0, 'furniture_pos_list': [
                    {'type': t, 'default_suit_id': 0, 'furniture_pos': []} for t in range(1, 6)]}))
            else:
                from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
                hero = request['hero_id'][0] if kind == 'dorm_deploy' else request['hero_id']
                archive = next((aid for aid, forms in ARCHIVE_HERO_IDS.items() if hero in forms), None)
                if archive is None or not _owned_hero_ids(own).intersection(ARCHIVE_HERO_IDS[archive]):
                    _fail('dorm-hero-not-owned')
                if kind == 'dorm_gift':
                    matches = [r for r in rooms if r['id'] in PRIVATE_ROOM_IDS and r.get('archives_id') == [archive]]
                    if len(matches) != 1:
                        _fail('dorm-gift-room-invalid')
                    room = matches[0]
                    inventory = {row['furniture_id']: row for row in _repeated(home, 'furnitures', 'inventory-invalid')}
                    gifts = {row['id']: row for row in _repeated(room, 'give_furnitures', 'gift-invalid')}
                    for item in request['furniture']:
                        stock, gifted = inventory.get(item['id']), gifts.get(item['id'])
                        previous = gifted.get('num', 0) if gifted else 0
                        if (type(stock) is not dict or not _uint(stock.get('num')) or not _uint(stock.get('give_num'))
                                or stock['num'] - stock['give_num'] < item['num']
                                or previous + item['num'] > DORM_GIFT_LIMITS[item['id']]):
                            _fail('dorm-gift-stock-invalid')
                    for item in request['furniture']:
                        stock = inventory[item['id']]
                        stock['give_num'] += item['num']
                        gifted = gifts.get(item['id'])
                        if gifted is None:
                            gifted = {'id': item['id'], 'num': 0}; room.setdefault('give_furnitures', []).append(gifted)
                        gifted['num'] += item['num']
                    room['exp'] += 1000 * sum(item['num'] for item in request['furniture'])
                    if room['exp'] > _UINT32_MAX:
                        _fail('dorm-gift-exp-overflow')
                    from v5_server.business import h07_trust_gifts as trust_rules
                    forms = [row for row in own.get('hero_info_list', []) if type(row) is dict
                             and row.get('unlock') == 1 and type(row.get('hero_base_info')) is dict
                             and row['hero_base_info'].get('id') in ARCHIVE_HERO_IDS[archive]]
                    exact = [row for row in forms if row['hero_base_info']['id'] == hero]
                    chosen = exact if exact else forms
                    if len(chosen) != 1:
                        _fail('dorm-gift-form-ambiguous')
                    own_candidate = deepcopy(own)
                    target = next(row for row in own_candidate['hero_info_list']
                                  if row['hero_base_info']['id'] == chosen[0]['hero_base_info']['id'])
                    state = target.get('trust')
                    if type(state) is dict and state.get('level') == 0 and state.get('exp') == 0:
                        pass  # Unopened trust has no level-zero experience cap.
                    else:
                        updated, level, exp, _mood = trust_rules._trust_state(state, mood_required=False)
                        updated['exp'] = min(trust_rules._LEVEL_EXP_CAPS[level],
                                             exp + 500 * sum(item['num'] for item in request['furniture']))
                        target['trust'] = updated
                else:
                    room = room_map.get(request['architecture_id'])
                    if room is None:
                        _fail('dorm-room-missing')
                    occupants = room.get('archives_id', [])
                    if kind == 'dorm_deploy':
                        if room['id'] in PRIVATE_ROOM_IDS and occupants and occupants != [archive]:
                            _fail('dorm-room-occupied')
                        if room['id'] in PRIVATE_ROOM_IDS and any(other['id'] != room['id'] and other['id'] in PRIVATE_ROOM_IDS
                               and archive in other.get('archives_id', []) for other in rooms):
                            _fail('dorm-hero-occupied')
                        room['archives_id'] = ([archive] if room['id'] in PRIVATE_ROOM_IDS else
                                               list(dict.fromkeys([*occupants, archive])))
                    elif archive not in occupants:
                        _fail('dorm-hero-not-in-room')
                    else:
                        room['archives_id'] = [item for item in occupants if item != archive]
                detail = detail_map[room['id']]
                for key in ('archives_id', 'exp', 'give_furnitures'):
                    detail[key] = deepcopy(room.get(key, [] if key != 'exp' else 0))
            trial._dorm_state = {'dorm': deepcopy(rooms), 'furnitures': deepcopy(home.get('furnitures', []))}
            trial._provider_updates = {58003: rich}
            return trial, own_candidate, costs, refunds
        if transaction["kind"] == "dorm_hero_lock":
            hero_id, lock_type = _request_values(transaction["request"])
            _provider, row = _eligible_row(hero_id, own, values)
            if row["is_lock"] != lock_type:
                trial._lock_by_hero[hero_id] = lock_type
        else:
            hero_id, skin_id, _source = _skin_request_values(transaction["request"])
            _provider, settings = _eligible_skin(hero_id, skin_id, own, values)
            current = settings.get(hero_id)
            if current is None or current["skin_id"] != skin_id:
                trial._skin_by_hero[hero_id] = skin_id
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, candidate_own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        for ident, amount in costs.items():
            if type(balances.get(ident)) is not int or balances[ident] < amount:
                _fail('dorm-insufficient-funds')
        from v5_server.business.h08_item_grants import wallet_provider
        for ident, amount in refunds.items():
            provider = wallet_provider(ident)
            if provider is None or sources.get(ident, provider) != provider or balances.get(ident, 0) > _UINT32_MAX - amount:
                _fail('dorm-furniture-invalid')
        for ident, amount in costs.items(): balances[ident] -= amount
        for ident, amount in refunds.items():
            balances[ident] = balances.get(ident, 0) + amount; sources[ident] = wallet_provider(ident)
        if candidate_own is not own:
            own.clear(); own.update(candidate_own)
        self._lock_by_hero = trial._lock_by_hero
        self._skin_by_hero = trial._skin_by_hero
        self._dorm_state = getattr(trial, '_dorm_state', {})
        self._provider_updates = getattr(trial, '_provider_updates', {})
        return []

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if not self._lock_by_hero and not self._skin_by_hero and not getattr(self, '_dorm_state', {}):
            return values
        provider = values.get(PROVIDER_COMMAND)
        if provider is None:
            provider = self._provider
        source, by_hero = _backhome_rows(provider)
        candidate = deepcopy(source) if detached else dict(source)
        state = getattr(self, '_dorm_state', {})
        if state:
            candidate['dorm'] = deepcopy(state['dorm'])
            prior_gifts = {row['furniture_id']: row.get('give_num', 0) for row in state['furnitures']}
            candidate['furnitures'] = deepcopy(candidate.get('furnitures', []))
            present = {row['furniture_id'] for row in candidate['furnitures']}
            candidate['furnitures'].extend(deepcopy(row) for row in state['furnitures']
                                           if row['furniture_id'] not in present)
            for row in candidate['furnitures']:
                if row['furniture_id'] in prior_gifts:
                    row['give_num'] = prior_gifts[row['furniture_id']]
        backhome_rows = _repeated(candidate, "backhome_hero", "backhome-provider-invalid")
        if self._lock_by_hero and not detached:
            backhome_rows = deepcopy(backhome_rows)
            candidate["backhome_hero"] = backhome_rows
        candidate_rows = {row["hero_id"]: row for row in backhome_rows}
        for hero_id, lock_type in self._lock_by_hero.items():
            row = candidate_rows.get(hero_id)
            if row is None:
                _fail("hero-disappeared-during-render")
            row["is_lock"] = lock_type
        if self._skin_by_hero:
            setting_rows, _setting_by_hero = _skin_setting_rows(candidate)
            merged_settings = deepcopy(setting_rows) if not detached else list(setting_rows)
            setting_by_hero = {row["hero_id"]: row for row in merged_settings}
            for hero_id, skin_id in self._skin_by_hero.items():
                if hero_id not in candidate_rows:
                    _fail("hero-disappeared-during-render")
                setting = setting_by_hero.get(hero_id)
                if setting is None:
                    merged_settings.append({"hero_id": hero_id, "skin_id": skin_id})
                else:
                    setting["skin_id"] = skin_id
            candidate["hero_setting"] = merged_settings
        values[PROVIDER_COMMAND] = candidate
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)


__all__ = [
    "BACKHOME_HERO_SKIN_HERO", "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS",
    "LOCK_FOR_IDOL_TRAINING", "LOCK_NONE", "LOCK_TYPES", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "SKIN_SOURCE_FURNITURE", "SKIN_SOURCE_VIEW",
    "SKIN_SOURCES",
    "RENDER_LAST", "REPLAY_KEY", "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT",
    "RULES_SHA256", "TRANSACTION_KINDS", "Projector", "allowed_targets", "make_transaction",
    "make_transaction_from_seed", "validate_intent", "validate_transaction",
]
