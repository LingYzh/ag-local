"""Frozen, pure preview rules for RogueTeam activity 1101 point claims.

This module only validates a proposed batch and projects its real reward items.
It does not read or write wallets, profile providers, clocks, SQL, or 88309.point.
"""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from types import MappingProxyType

BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
ACTIVITY_ID = 1101
NATIVE_NEED_ITEM_ID = 0
POINT_ITEM_ID = 70
MAX_POINT_BALANCE = 0x7fffffff
PERMANENT_RECEIPT_IDENTITY = ("save_uuid", "activity_id", "reward_id")
SOURCE_SHA256 = {
    'qa/h07/rogue-rewards-config-20261114/ActivityPointRewardCfg.lua.bytes': '478189b1af1ba395d0de7306705a78f894cac934bfcb5bcec548cd2b6d9139cc',
    'qa/h07/rogue-rewards-config-20261114/manifest.json': '9b58caad6b6132646f613f9dafba5e79175a32aaaf3a01388b1f537ad41f40b1',
    'qa/upstream-20261109/v5_server/activity_point_reward_cfg.json': '4ece54ce1cff39a713f8c141dbea1d00815b40c3276bf14c559f1b3d498e33bf',
    'qa/upstream-20261109/v5_server/minigame_point_service.py': 'efb72433f381c5e11a3a053effff9f3cbd420422cd2fd2c28c8c7452ebad4490',
    'qa/upstream-20261109/v5_server/rogueteam_cfg.json': '2d2a8c417356bef029e54c9b441360c6d7acd0f7847c3d8614cbe399ef004f5a',
    'tools/research/current_config_tables.py': 'd1bf24a02a714c84337c5b43d05cae107ae65a0e440ea80f6f3f871bafa56320',
    'v5_server/business/h08_item_grant_rules.py': '0141a224ae77123248e9a9b8c56c79bc2b59006db12d2f64936a9d9c997e73d3',
    'v5_server/business/h08_item_grants.py': 'd5ae58a07aae8afacba1b8aa3a634fda0534a648851b5db2f4d03addbab21e31',
}

# Each row is (held item-70 threshold, exact native reward pairs).
POINT_REWARDS = MappingProxyType({
    110101: (35, ((2, 60000),)),
    110102: (70, ((40603, 20),)),
    110103: (105, ((1, 200),)),
    110104: (140, ((2, 60000),)),
    110105: (175, ((40603, 20),)),
    110106: (210, ((1, 200),)),
    110107: (245, ((40104, 15),)),
    110108: (280, ((2, 60000),)),
    110109: (315, ((1, 200),)),
    110110: (350, ((91001, 1),)),
    110111: (385, ((40603, 20),)),
    110112: (420, ((2, 60000),)),
    110113: (455, ((1, 200),)),
    110114: (490, ((40603, 20),)),
    110115: (525, ((40104, 15),)),
    110116: (560, ((1, 200),)),
    110117: (595, ((2, 60000),)),
    110118: (630, ((40603, 20),)),
    110119: (665, ((1, 200),)),
    110120: (700, ((91002, 1),)),
    110121: (735, ((2, 60000),)),
    110122: (770, ((40603, 20),)),
    110123: (805, ((40104, 15),)),
    110124: (840, ((1, 200),)),
    110125: (875, ((2, 60000),)),
    110126: (910, ((40603, 20),)),
    110127: (945, ((2, 60000),)),
    110128: (980, ((1, 200),)),
    110129: (1015, ((40603, 20),)),
    110130: (1050, ((91003, 1),)),
    110131: (1085, ((40104, 15),)),
    110132: (1120, ((2, 60000),)),
    110133: (1155, ((40603, 20),)),
    110134: (1190, ((1, 200),)),
    110135: (1225, ((2916, 1),)),
    110136: (1260, ((2, 60000),)),
    110137: (1295, ((40603, 20),)),
    110138: (1330, ((1, 200),)),
    110139: (1365, ((40104, 15),)),
    110140: (1400, ((2200011, 1),)),
    110141: (1435, ((40603, 20),)),
    110142: (1470, ((2, 60000),)),
    110143: (1505, ((1, 200),)),
    110144: (1540, ((40603, 20),)),
    110145: (1575, ((40104, 15),)),
    110146: (1610, ((1, 200),)),
    110147: (1645, ((2, 60000),)),
    110148: (1680, ((40603, 20),)),
    110149: (1715, ((1, 200),)),
    110150: (1750, ((8015, 1),)),
    110151: (1785, ((2, 60000),)),
    110152: (1820, ((40603, 20),)),
    110153: (1855, ((40104, 15),)),
    110154: (1890, ((1, 200),)),
    110155: (1925, ((2, 60000),)),
    110156: (1960, ((40603, 20),)),
    110157: (1995, ((2, 60000),)),
    110158: (2030, ((1, 200),)),
    110159: (2065, ((40603, 20),)),
    110160: (2100, ((9011, 1),)),
})

# Each route tuple is (kind, ItemCfg table, ItemCfg type, provider, profile field, wire shape).
REWARD_ROUTES = MappingProxyType({
    1: ('currency', 'ItemCfg', 1, 15009, None, None),
    2: ('currency', 'ItemCfg', 1, 15009, None, None),
    2916: ('profile_entitlement', 'ItemCfg', 12, 32009, 'icon_frame_list', 'lasted_item_info'),
    8015: ('profile_entitlement', 'ItemCfg', 23, 32009, 'information_background_list', 'lasted_item_info'),
    9011: ('profile_entitlement', 'ItemCfg', 26, 32009, 'chat_bubble_list', 'lasted_item_info'),
    40104: ('material', 'ItemCfg', 6, 17009, None, None),
    40603: ('material', 'ItemCfg', 6, 17009, None, None),
    91001: ('material', 'ItemCfg', 20, 17009, None, None),
    91002: ('material', 'ItemCfg', 20, 17009, None, None),
    91003: ('material', 'ItemCfg', 20, 17009, None, None),
    2200011: ('profile_entitlement', 'ItemCfg2', 11, 32009, 'icon_list', 'lasted_item_info'),
})

_VALID_IDS = frozenset(POINT_REWARDS)
_MAX_IDS = len(POINT_REWARDS)


def _canonical_sha256(document: dict) -> str:
    payload = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(payload.encode("ascii")).hexdigest()


def _data_document() -> dict:
    return {
        "point_rewards": {
            str(reward_id): {"need": need, "reward": [list(pair) for pair in rewards]}
            for reward_id, (need, rewards) in POINT_REWARDS.items()
        },
        "reward_routes": {
            str(item_id): {
                "kind": route[0],
                "item_cfg_table": route[1],
                "item_type": route[2],
                "provider_command": route[3],
                "profile_field": route[4],
                "wire_shape": route[5],
            }
            for item_id, route in REWARD_ROUTES.items()
        },
    }


DATA_SHA256 = _canonical_sha256(_data_document())


RULES_DOCUMENT = {
    "version": 1,
    "kind": "rogueteam-point-claim-preview",
    "source_pins": SOURCE_SHA256,
    "data_sha256": DATA_SHA256,
    "qualification": {
        "activity_id": ACTIVITY_ID,
        "native_need_item_id": NATIVE_NEED_ITEM_ID,
        "point_item_id": POINT_ITEM_ID,
        "threshold_field": "native row need",
        "balance_semantics": "held item 70 balance compared independently to every requested row",
        "decrements_item_70": False,
        "ignores_rogueteam_user_point": True,
        "ignores_sc_88309_point": True,
        "balance_range": [0, MAX_POINT_BALANCE],
    },
    "permanent_identity": {
        "local_key_fields": list(PERMANENT_RECEIPT_IDENTITY),
        "activity_id": ACTIVITY_ID,
        "reward_id_range": [110101, 110160],
        "upstream_reference_key_fields": ["uid", "activity_id", "reward_id"],
    },
    "claimed_flag_union": {
        "legacy_source": "claimed_ids",
        "permanent_index_source": "indexed_ids",
        "both_sources_use_full_native_reward_ids": True,
        "known_legacy_full_reward_ids": list(range(110101, 110110)),
        "legacy_ids_are_caller_supplied_not_auto_added": True,
        "merge_semantics": "set union",
        "ordinal_aliases_allowed": False,
        "duplicate_in_either_source_rejects_whole_batch": True,
        "new_permanent_ids": "the full IDs in this request",
    },
    "batch_validation": {
        "request_count_range": [1, 60],
        "claim_directory_max_each": 60,
        "ids_are_strict_non_bool_ints": True,
        "all_ids_in_native_range_110101_110160": True,
        "unique_within_each_directory": True,
        "unknown_other_activity_and_duplicate_requests_reject_whole_batch": True,
        "insufficient_threshold_rejects_whole_batch": True,
        "no_partial_result_or_mutation_on_failure": True,
    },
    "result_shape": {
        "claimed_ids": "sorted union of legacy flags, permanent index, and request IDs",
        "permanent_ids": "sorted batch request IDs",
        "reward_list": "aggregate exact reward item IDs by ascending item ID",
    },
    "side_effects": {
        "wallet_or_profile_grant": False,
        "clock": False,
        "sql": False,
    },
}
RULES_SHA256 = _canonical_sha256(RULES_DOCUMENT)


def _fail(code: str) -> None:
    raise ValueError("rogueteam-point-" + code)


def _id_directory(value: object, field: str) -> set[int]:
    if type(value) not in (list, tuple) or len(value) > _MAX_IDS:
        _fail(field + "-directory-invalid")
    ids = list(value)
    if any(type(item_id) is not int or item_id not in _VALID_IDS for item_id in ids):
        _fail(field + "-id-invalid")
    if len(set(ids)) != len(ids):
        _fail(field + "-duplicate")
    return set(ids)


def _request_ids(value: object) -> list[int]:
    if type(value) not in (list, tuple) or not 1 <= len(value) <= _MAX_IDS:
        _fail("request-invalid")
    ids = list(value)
    if any(type(item_id) is not int or item_id not in _VALID_IDS for item_id in ids):
        _fail("request-id-invalid")
    if len(set(ids)) != len(ids):
        _fail("request-duplicate")
    return ids


def preview_claim(claimed_ids, reward_ids, item70_balance, indexed_ids=()):
    """Validate a whole claim batch and return copied claim/reward deltas.

    Qualification uses the held item-70 balance for every selected threshold;
    it is never decremented. The permanent-ID index is an additional duplicate
    source. All IDs are full native reward IDs 110101..110160.
    """
    claimed = _id_directory(claimed_ids, "claimed")
    indexed = _id_directory(indexed_ids, "indexed")
    requested = _request_ids(reward_ids)
    if type(item70_balance) is not int or not 0 <= item70_balance <= MAX_POINT_BALANCE:
        _fail("point-balance-invalid")
    if set(requested).intersection(claimed | indexed):
        _fail("already-claimed")

    total_rewards: Counter[int] = Counter()
    for reward_id in requested:
        need, rewards = POINT_REWARDS[reward_id]
        if item70_balance < need:
            _fail("insufficient-point-item")
        for item_id, amount in rewards:
            total_rewards[item_id] += amount

    result = {
        "claimed_ids": sorted(claimed | indexed | set(requested)),
        "permanent_ids": sorted(requested),
        "reward_list": [
            {"id": item_id, "num": total_rewards[item_id]}
            for item_id in sorted(total_rewards)
        ],
    }
    return deepcopy(result)


__all__ = [
    "ACTIVITY_ID", "BUNDLE_SHA256", "DATA_SHA256", "MAX_POINT_BALANCE",
    "NATIVE_NEED_ITEM_ID", "PERMANENT_RECEIPT_IDENTITY", "POINT_ITEM_ID",
    "POINT_REWARDS", "REWARD_ROUTES", "RULES_DOCUMENT", "RULES_SHA256",
    "SOURCE_SHA256", "preview_claim",
]
