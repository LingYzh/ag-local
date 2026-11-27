"""Pinned rows and source evidence for the bounded 60054 point rewards."""
from __future__ import annotations


BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"

ACTIVITY_POINT_REWARD_CFG_SHA256 = "478189b1af1ba395d0de7306705a78f894cac934bfcb5bcec548cd2b6d9139cc"
ACTIVITY_POINT_REWARD_CFG_TRACE_SHA256 = "b309de81031da7c2cf63e99766ecf4b588995e68756ace2393b21a09d9ac4fe8"
ACTIVITY_ACCUMULATIVE_DATA_SHA256 = "6ac3ebb80ba91ae45b8917e006ca88108a6666c4ed7ec5b17dfdd47deb68a801"
ACTIVITY_ACCUMULATIVE_DATA_TRACE_SHA256 = "6750b626e4a9b1f6e314dd1f0054f67b41241185164f87dd8fe75ae68b6edcf2"
ACTIVITY_ACCUMULATIVE_ACTION_SHA256 = "b3c63671965185c1eb3462114f6433699b22c183e5fe8c9b4ef1c923718ed809"
ACTIVITY_ACCUMULATIVE_ACTION_TRACE_SHA256 = "bf35d06c85c645a89c71e35d77f24fcc1ce9f03044301cfa460f9bfe3b411d2d"
ACTIVITY_DATA_TEMPLATE_SHA256 = "794c63e6e7764eba16bb442e718f77e7434749e7aafec6c86afab366ff8fe02c"
ACTIVITY_DATA_TEMPLATE_TRACE_SHA256 = "304515546e154ccdcfbd8438318288d0150301878d4523daeaf4106d6aa615ac"

ACTIVITY_ID = 3639701
NEED_ITEM_ID = 79

# Each row preserves every relevant static field; reward rows are ordered.
REWARD_ROWS = {
    363970101: {
        "id": 363970101, "activity_id": ACTIVITY_ID, "need": 10,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970102: {
        "id": 363970102, "activity_id": ACTIVITY_ID, "need": 20,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970103: {
        "id": 363970103, "activity_id": ACTIVITY_ID, "need": 30,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970104: {
        "id": 363970104, "activity_id": ACTIVITY_ID, "need": 40,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970105: {
        "id": 363970105, "activity_id": ACTIVITY_ID, "need": 50,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970106: {
        "id": 363970106, "activity_id": ACTIVITY_ID, "need": 60,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970107: {
        "id": 363970107, "activity_id": ACTIVITY_ID, "need": 70,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970108: {
        "id": 363970108, "activity_id": ACTIVITY_ID, "need": 80,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970109: {
        "id": 363970109, "activity_id": ACTIVITY_ID, "need": 90,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
    363970110: {
        "id": 363970110, "activity_id": ACTIVITY_ID, "need": 100,
        "need_item_id": NEED_ITEM_ID, "system_key": 0, "special_level": "",
        "reward_item_list": ((1, 50), (40103, 10), (2, 20000)),
    },
}

REWARD_IDS = tuple(REWARD_ROWS)

__all__ = [
    "ACTIVITY_ACCUMULATIVE_ACTION_SHA256", "ACTIVITY_ACCUMULATIVE_ACTION_TRACE_SHA256",
    "ACTIVITY_ACCUMULATIVE_DATA_SHA256", "ACTIVITY_ACCUMULATIVE_DATA_TRACE_SHA256",
    "ACTIVITY_DATA_TEMPLATE_SHA256", "ACTIVITY_DATA_TEMPLATE_TRACE_SHA256",
    "ACTIVITY_ID", "ACTIVITY_POINT_REWARD_CFG_SHA256",
    "ACTIVITY_POINT_REWARD_CFG_TRACE_SHA256", "BUNDLE_SHA256", "NEED_ITEM_ID",
    "REWARD_IDS", "REWARD_ROWS", "SCHEMA_SHA256",
]
