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


# Local fulfillment catalogue. Prices are PaymentCfg fen. A fixed package uses its
# ShopCfg goods id, not the shared price id, to select its actual contents.
_OFFLINE_PRODUCT_ROWS = (
    (1, '60移转之花', 600, 'flower', ((32, 60),), 0),
    (2, '300移转之花', 3000, 'flower', ((32, 300),), 0),
    (3, '980移转之花', 9800, 'flower', ((32, 980),), 0),
    (4, '1980移转之花', 19800, 'flower', ((32, 1980),), 0),
    (5, '3280移转之花', 32800, 'flower', ((32, 3280),), 0),
    (6, '6480移转之花', 64800, 'flower', ((32, 6480),), 0),
    (101, '恒定观测', 3000, 'month', ((32, 300),), 0),
    (111, '恒定观测-特权折扣', 2100, 'month', ((32, 300),), 0),
    (201, '进阶合约', 6800, 'passport', (), 0),
    (202, '深度合约', 12800, 'passport', (), 0),
    (203, '进阶合约升级', 6000, 'passport', (), 0),
    (211, '进阶合约-特权折扣', 4700, 'passport', (), 0),
    (212, '深度合约-特权折扣', 8900, 'passport', (), 0),
    (213, '进阶合约升级-特权折扣', 4200, 'passport', (), 0),
    (221, '联动进阶合约', 4700, 'passport', (), 0),
    (222, '联动深度合约', 10700, 'passport', (), 0),
    (223, '联动进阶合约升级', 6000, 'passport', (), 0),
    (231, '联动进阶合约-回归', 3200, 'passport', (), 0),
    (232, '联动深度合约-回归', 7400, 'passport', (), 0),
    (233, '联动进阶合约升级-回归', 4200, 'passport', (), 0),
    (241, '恒定观测-9折', 2700, 'month', ((32, 300),), 0),
    (242, '恒定观测-8折', 2400, 'month', ((32, 300),), 0),
    (243, '恒定观测-7折', 2100, 'month', ((32, 300),), 0),
    (251, '进阶合约-9折', 6100, 'passport', (), 0),
    (252, '进阶合约-8折', 5400, 'passport', (), 0),
    (253, '进阶合约-7折', 4700, 'passport', (), 0),
    (261, '深度合约-9折', 11500, 'passport', (), 0),
    (262, '深度合约-8折', 10200, 'passport', (), 0),
    (263, '深度合约-7折', 8900, 'passport', (), 0),
    (271, '进阶合约升级-9折', 5400, 'passport', (), 0),
    (272, '进阶合约升级-8折', 4800, 'passport', (), 0),
    (273, '进阶合约升级-7折', 4200, 'passport', (), 0),
    (1037011, '夜之寄生·霍德尔女仆皮肤折后价', 12800, 'costume_voucher', ((1037011, 1),), 1),
    (1037012, '夜之寄生·霍德尔女仆皮肤原价', 19800, 'costume_voucher', ((1037011, 1),), 1),
    (4171001, '誓约之戒', 4900, 'ring', ((41710, 1),), 0),
    (4171002, '誓约之戒折扣价', 2900, 'ring', ((41710, 1),), 0),
    (3009001, '庆典幸运心愿盒 · 2023', 9800, 'pack', ((30041, 1),), 1),
    (3009003, '庆典幸运心愿盒 · 2024', 9800, 'pack', ((30043, 1),), 1),
    (3009004, '吾乃冥王！庆典心愿盒', 9800, 'pack', ((30060, 1),), 1),
    (3000001, '限时精确超值包 · 2022/5', 32800, 'pack', ((38, 20), (1, 1000), (40301, 2500)), 1),
    (3000002, '限时精确特惠包 · 2022/5', 19800, 'pack', ((38, 20),), 1),
    (3000003, '限时精确养成包 · 2022/5', 12800, 'pack', ((38, 10), (40103, 20), (40301, 1000)), 1),
    (3000004, '限时钥从补给包 · 2022/5', 6000, 'pack', ((19, 6), (40203, 25)), 1),
    (3000005, '限时精确助力包 · 2022/5', 3000, 'pack', ((38, 3), (40103, 10), (40203, 10)), 1),
    (3000011, '限时精确超值包 · 2022/6', 32800, 'pack', ((38, 20), (1, 1000), (40301, 2500)), 1),
    (3000012, '限时精确特惠包 · 2022/6', 19800, 'pack', ((38, 20),), 1),
    (3000013, '限时精确养成包 · 2022/6', 12800, 'pack', ((38, 10), (40103, 20), (40301, 1000)), 1),
    (3000014, '限时钥从补给包 · 2022/6', 6000, 'pack', ((19, 6), (40203, 25)), 1),
    (3000015, '限时精确助力包 · 2022/6', 3000, 'pack', ((38, 3), (40103, 10), (40203, 10)), 1),
    (3000025, '限时精确超值包 · 2022/7', 32800, 'pack', ((38, 20), (1, 1000), (40301, 2500)), 1),
    (3000026, '限时精确特惠包 · 2022/7', 19800, 'pack', ((38, 20),), 1),
    (3000027, '限时精确养成包 · 2022/7', 12800, 'pack', ((38, 10), (40103, 20), (40301, 1000)), 1),
    (3000028, '限时钥从补给包 · 2022/7', 6000, 'pack', ((19, 6), (40203, 25)), 1),
    (3000029, '限时精确助力包 · 2022/7', 3000, 'pack', ((38, 3), (40103, 10), (40203, 10)), 1),
    (3000041, '限时精确超值包 · 3000041', 32800, 'pack', ((38, 20), (1, 1000), (40301, 2500)), 1),
    (3000042, '限时精确特惠包 · 3000042', 19800, 'pack', ((38, 20),), 1),
    (3000043, '限时精确养成包 · 3000043', 12800, 'pack', ((38, 10), (40103, 20), (40301, 1000)), 1),
    (3000044, '限时钥从补给包 · 3000044', 6000, 'pack', ((19, 6), (40203, 25)), 1),
    (3000045, '限时精确助力包 · 3000045', 3000, 'pack', ((38, 3), (40103, 10), (40203, 10)), 1),
    (3000048, '限时精确助力包 · 3000048', 3000, 'pack', ((38, 3), (40103, 10), (40203, 10)), 1),
    (3000049, '限时钥从补给包 · 3000049', 6000, 'pack', ((19, 6), (40203, 25)), 1),
    (3000050, '限时精确养成包 · 3000050', 12800, 'pack', ((38, 10), (40103, 20), (40301, 1000)), 1),
    (3000051, '限时精确特惠包 · 3000051', 19800, 'pack', ((38, 20),), 1),
    (3000052, '限时精确超值包 · 3000052', 32800, 'pack', ((38, 20), (1, 1000), (40301, 2500)), 1),
    (3001278, '清凉盛夏超值换装包 · 2024/7', 16800, 'pack', ((38, 5), (19, 5), (24, 168)), 1),
    (3001339, '金蛇贺岁超值换装包 · 2025/1', 16800, 'pack', ((38, 5), (19, 5), (24, 168)), 1),
    (3001391, '清凉大作战超值换装包 · 2025/7', 16800, 'pack', ((38, 5), (19, 5), (24, 168)), 1),
    (3001445, '马到成功超值换装包 · 2026/2', 16800, 'pack', ((38, 5), (19, 5), (24, 168)), 1),
    (3001458, '牛奶黑巧超值换装包 · 2026/4', 16800, 'pack', ((38, 5), (19, 5), (24, 168)), 1),
)


_OFFLINE_BY_ID = {row[0]: row for row in _OFFLINE_PRODUCT_ROWS}
DEEP_PASS_PRODUCTS = frozenset((202, 212, 222, 232, 261, 262, 263))
UPGRADE_PASS_PRODUCTS = frozenset((203, 213, 223, 233, 271, 272, 273))
MONTH_PRODUCTS = frozenset(row[0] for row in _OFFLINE_PRODUCT_ROWS if row[3] == "month")


def resolve_product(product_id):
    if type(product_id) is not int or product_id not in _OFFLINE_BY_ID:
        raise ValueError("order-product-unknown")
    ident, name, price, kind, items, limit = _OFFLINE_BY_ID[product_id]
    return {"product_id": ident, "name": name, "listed_price_fen": price,
            "currency": "CNY", "kind": kind, "items": items, "limit": limit,
            "coupon_discount_fen": 2000 if ident == 4171002 else 0}


def offline_products():
    return [resolve_product(ident) for ident in _OFFLINE_BY_ID]
