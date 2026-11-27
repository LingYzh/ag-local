"""Pinned static recharge reward rows from the inspected LuaJIT config tables."""
from __future__ import annotations


BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
TOTAL_RECHARGE_CFG_SHA256 = "5782b679d7acab1b0d0b3f1ad760aab7046c387abb9bc6adda57a49e2a2890ff"
VERSION_RECHARGE_CFG_SHA256 = "b322879086855e06a43cf171175d6f80eb5fabfda022946398553eac37163af7"
PAY_ACTION_SHA256 = "e12009ccaf09a94ce16c6d41a06a1c8540810cb0b850158b70f8948347dffed4"
RECHARGE_DATA_SHA256 = "fbf1d5eb523d8c67cc2b0cc1dbd3410dc0479c9edb9e7c9b26d32e88cd745688"
TOTAL_RECHARGE_CFG_TRACE_SHA256 = "6b4fdd7a8fac49b05225fb2f6891e9345681a42660884854c85781428ed15a72"
VERSION_RECHARGE_CFG_TRACE_SHA256 = "f78b69869bfcd6677d9e96b8a19b31cf3f4f3c8e3a2fba76bccad1992a7b586e"
PAY_ACTION_TRACE_SHA256 = "0f536850047afb354ac37e3dfca14abfdd53106f5fe7344d1cf866206100d467"
RECHARGE_DATA_TRACE_SHA256 = "371fa86715ec2881a939374d9cd4dd0a858acb6014cf8d702b990ebd0c92addb"
TOTAL_RECHARGE_VIEW_SHA256 = "b0d9f4a7665db64902a4b5f7c48d63962b15996eb9ed5a9c9a971e087d6ac899"
TOTAL_RECHARGE_VIEW_TRACE_SHA256 = "ad2ee3cbb39de4651eba98c506b4c08572aee3bc3991f3030845394bea7455ea"
RECHARGE_APPEND_POP_SHA256 = "a31dfad4fa4487cf515980befde962ea7927e847e39d3cf3a2e20b934d69cd17"
RECHARGE_APPEND_POP_TRACE_SHA256 = "a7b887221879d7303f9cf919b69d4c97189af1ffd4c00e9fcd767418208d4633"

TOTAL_TARGET_VERSION = 2

# Each row is (version, total recharge threshold, ordered (item id, amount) rows).
TOTAL_RECHARGE_ROWS = {
    1: (1, 6, ((5, 1), (22001, 5), (40102, 5))),
    2: (1, 30, ((2450002, 1), (22002, 5), (40202, 5))),
    3: (1, 100, ((510001, 1), (520001, 1), (530001, 1))),
    4: (1, 500, ((540002, 1), (550002, 1), (560002, 1))),
    5: (1, 1000, ((5, 10), (40301, 500), (40103, 10))),
    6: (1, 2000, ((19, 10), (40701, 15), (40203, 10))),
    7: (1, 3000, ((38, 15), (41002, 30), (40803, 10))),
    8: (1, 5000, ((19, 25), (40603, 10), (40701, 20))),
    9: (1, 7500, ((30022, 1), (40603, 15), (41201, 10))),
    10: (1, 10000, ((2709, 1), (40603, 20), (41201, 15))),
    11: (2, 6, ((38, 1),)),
    12: (2, 30, ((30025, 1),)),
    13: (2, 100, ((38, 5),)),
    14: (2, 300, ((38, 5), (5, 5))),
    15: (2, 500, ((40902, 450),)),
    16: (2, 1000, ((30077, 1),)),
    17: (2, 2000, ((19, 5), (30093, 3))),
    18: (2, 3000, ((38, 5), (40604, 3))),
    19: (2, 5000, ((19, 5), (30093, 3))),
    20: (2, 7500, ((38, 10), (41201, 10))),
    21: (2, 10000, ((41201, 5), (30062, 1))),
    22: (2, 15000, ((30075, 1), (8012, 1), (40604, 3), (22004, 1))),
    23: (2, 20000, ((30076, 1), (30057, 1), (40604, 3), (22004, 1))),
    24: (2, 25000, ((30075, 1), (9101, 1), (40604, 3), (22004, 1))),
    25: (2, 30000, ((2720, 1), (2200102, 1), (40604, 3), (22004, 1))),
}

# Each row is (version, time-limited recharge threshold, ordered item rewards).
VERSION_RECHARGE_ROWS = {
    1: (1, 6, ((38, 1),)),
    2: (1, 30, ((40604, 1),)),
    3: (1, 100, ((38, 5),)),
    4: (1, 300, ((30075, 1),)),
    5: (1, 500, ((30076, 1),)),
    6: (1, 1000, ((2719, 1), (2200101, 1))),
    7: (2, 6, ((38, 1),)),
    8: (2, 30, ((40604, 1),)),
    9: (2, 100, ((38, 5),)),
    10: (2, 300, ((30207, 1),)),
    11: (2, 500, ((30208, 1),)),
    12: (2, 1000, ((2725, 1), (2200111, 1))),
}

TOTAL_IDS_BY_VERSION = {
    version: tuple(item_id for item_id, row in TOTAL_RECHARGE_ROWS.items()
                   if row[0] == version)
    for version in (1, TOTAL_TARGET_VERSION)
}
VERSION_IDS_BY_VERSION = {
    version: tuple(item_id for item_id, row in VERSION_RECHARGE_ROWS.items()
                   if row[0] == version)
    for version in (1, 2)
}

__all__ = [
    "BUNDLE_SHA256", "PAY_ACTION_SHA256", "PAY_ACTION_TRACE_SHA256",
    "RECHARGE_DATA_SHA256", "RECHARGE_DATA_TRACE_SHA256", "SCHEMA_SHA256",
    "TOTAL_RECHARGE_VIEW_SHA256", "TOTAL_RECHARGE_VIEW_TRACE_SHA256",
    "RECHARGE_APPEND_POP_SHA256", "RECHARGE_APPEND_POP_TRACE_SHA256",
    "TOTAL_RECHARGE_CFG_SHA256", "TOTAL_RECHARGE_CFG_TRACE_SHA256",
    "TOTAL_RECHARGE_ROWS", "TOTAL_TARGET_VERSION", "TOTAL_IDS_BY_VERSION",
    "VERSION_RECHARGE_CFG_SHA256", "VERSION_RECHARGE_CFG_TRACE_SHA256",
    "VERSION_RECHARGE_ROWS", "VERSION_IDS_BY_VERSION",
]
