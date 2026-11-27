"""Frozen current-client equipment decomposition policy (13024/13025)."""
from __future__ import annotations

from hashlib import sha256
import json

from v5_server.business import h07_equipment_rules as equipment_rules


BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"
SCHEMA_SHA256 = "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0"
SOURCE_SHA256 = {
    "EquipAction.lua": "07219034f4e104e4c47557dac11b3a1095fdc11908efb342864f85a5a5b0b375",
    "EquipData.lua": "e97cf29a8bd2fd8163e773902c4ba42e2ae7a776712c982560ccc54e74f9d7a3",
    "EquipDecomposeView.lua": "9a7a3c83756c12e8bb065d22184f35d236a2588b415b26e229dd7ba9739019c6",
    "EquipTools.lua": "0c2d8068aa3e1656ff97515df60a707e0c2f1103aa9dc646ff269d4dde480c70",
    "EquipMaterialCfg.lua": "2a86034142be18b96063e543a7c97e2eb1fc41b79bcfbc975ec16299b7a30dd3",
    "GameSetting.lua": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "ItemCfg.lua": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
}
TRACE_SHA256 = {
    "EquipAction.lua": "fc00740d56ccad2293b8def464fbd6dfa0496517f7201c1712d47644b566d0fc",
    "EquipData.lua": "6402ac6db9842008b9125a977754361b1f7adc93b7fb5d83257258da4db64c7f",
    "EquipDecomposeView.lua": "1539b2114d30bec5d3a3e90be275fabfa6499a421323a1ef5a05602d4656ad97",
    "EquipTools.lua": "223909b145bacd069e976e4b112573c716c0b6ecd9b1f55d57ba7173511c0b57",
}

# EquipTools computes floor(exp * 0.8) in a Lua number. For the uint32 exp
# field, integer floor(exp * 4 / 5) is equivalent and avoids inventing a
# platform-specific floating-point rounding rule.
EXP_RETENTION_NUMERATOR = 4
EXP_RETENTION_DENOMINATOR = 5
BREAK_EXP_RETURN = 0  # EquipTools.CountBreakExp is a frozen constant-zero helper.
EXP_ITEM_ORDER = (40803, 40802, 40801)  # 500, 100, 50 experience per item.

# GameSetting.equip_resolve_num.value indexes by starlevel - 4.
STAR_RESOLVE_REWARDS = {
    5: ((41002, 5),),
    6: ((41002, 10),),
    7: ((41002, 10),),
}
MAX_SELECTED_EQUIPMENT = 4096

ITEM_SOURCES = dict(equipment_rules.ITEM_SOURCES)

POLICY = {
    "bundle_sha256": BUNDLE_SHA256,
    "schema_sha256": SCHEMA_SHA256,
    "source_sha256": SOURCE_SHA256,
    "trace_sha256": TRACE_SHA256,
    "equipment_rules_sha256": equipment_rules.RULES_SHA256,
    "request": "13024 equip_id_list, nonempty unique owned ids",
    "response": "13025 result plus sorted aggregated return_mat_list",
    "eligible": [
        "known current prefab with valid EXP and breakthrough state",
        "unlocked (is_lock false/0)",
        "not equipped; row hero_id is zero and no 14009 hero slot references it",
        "not referenced by a 14009 saved equipment proposal",
    ],
    "experience_refund": {
        "client_expression": "floor(exp * 0.8) + CountBreakExp(equip) + base_exp_equip_star[starlevel]",
        "integer_equivalent_for_uint32_exp": "floor(exp * 4 / 5)",
        "break_exp": BREAK_EXP_RETURN,
        "base_exp_by_star": equipment_rules.BASE_EXP_BY_STAR,
        "greedy_item_ids": list(EXP_ITEM_ORDER),
        "exp_per_item": equipment_rules.EXP_ITEMS,
        "rounding": "decompose each selected equipment independently; discard remainder below 50",
    },
    "breakthrough_refund": {
        "cost_ids_by_star": equipment_rules.BREAK_COST_RETURN_COST_IDS_BY_STAR,
        "item_lists": equipment_rules.BREAK_COSTS,
        "levels": "return entries 1..now_break_level in EquipData.GetBreakCostReturn order",
        "current_prefab_counts_by_star": {2: 492, 3: 492, 4: 492, 5: 3444},
    },
    "star_resolve_refund": {
        "index_expression": "starlevel - numeric constant 4",
        "table_rows_by_resulting_index": {1: (41002, 5), 2: (41002, 10), 3: (41002, 10)},
        "rewards_by_starlevel": STAR_RESOLVE_REWARDS,
        "current_prefabs_with_resolve_reward": [5],
    },
    "wallet": "refund-only; use frozen item source namespaces and atomic uint32 overflow checks",
    "notifications": [
        "one absolute 17023 with removed equip rows (num 0) and material/currency amounts",
        "then 13025 result and return_mat_list",
        "no 13009 or 14007 push; no task event identified",
    ],
    "persistence": "13009 full-provider overlay sharing projector key 13009; 14009 unchanged",
    "scope": "frozen deterministic local compatibility; no official-success capture claimed",
}
RULES_SHA256 = sha256(json.dumps(
    POLICY, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
