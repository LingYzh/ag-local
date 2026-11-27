"""Replay current-client hero and weapon growth intent transactions."""
from __future__ import annotations

from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_character_growth_rules as rules
from v5_server.business import h07_hero_star_rules as star_rules

_UINT32_MAX = 0xFFFFFFFF
TRANSACTION_KINDS = frozenset({
    "hero_break",
    "weapon_break",
    "hero_skill",
    "hero_attribute",
    "hero_exp",
    "hero_one_key",
    "weapon_exp",
    "weapon_one_key",
    "hero_star",
})
BASE_RULES_SHA256 = rules.RULES_SHA256
HERO_ONE_KEY_MAX_LEVEL = rules.HERO_LEVEL_MAX
HERO_ONE_KEY_BREAK_STAGES = frozenset(
    stage
    for stage_rows in rules.HERO_BREAK_RULES.values()
    for stage in stage_rows
    if stage + 1 in stage_rows
)
HERO_ONE_KEY_MAX_BREAKS = len(HERO_ONE_KEY_BREAK_STAGES)
HERO_ONE_KEY_EVIDENCE_TRACE_SHA256 = (
    "52100a90547a2cec55fb39e7e913561e040aa1b3ab2340b9d5f972a4399c0c56"
)
HERO_ONE_KEY_RULE_METADATA = {
    "kind": "hero_one_key",
    "level_range": (1, HERO_ONE_KEY_MAX_LEVEL),
    "target_must_exceed_current_level": True,
    "break_stages": sorted(HERO_ONE_KEY_BREAK_STAGES),
    "maximum_break_stages": HERO_ONE_KEY_MAX_BREAKS,
    "break_list_policy": "exact-set-of-required-starting-break-times",
    "break_cost_policy": "sum-all-required-HeroBreakCfg-gold-and-material-rows",
    "break_user_level_policy": "check-each-required-HeroBreakCfg-row",
    "exp_policy": (
        "require-positive-HERO_EXP_ITEMS-covering-target-threshold-minus-current-exp; "
        "set-exp-exactly-to-HERO_LEVEL_EXP_SUM[target-1]"
    ),
    "funding_policy": "spend-all-selected-exp-items-and-break-costs-before-refund-credit",
    "refund_policy": rules.HERO_EXP_REFUND_POLICY,
    "refund_capture_sha256": rules.HERO_EXP_REFUND_CAPTURE_SHA256,
    "hero_exp_items": dict(rules.HERO_EXP_ITEMS),
    "bundle_sha256": rules.BUNDLE_SHA256,
    "rules_sha256": BASE_RULES_SHA256,
    "source_sha256": dict(rules.SOURCE_SHA256),
    "trace_sha256": dict(rules.TRACE_SHA256),
    "evidence_trace_sha256": {
        "qa/h07/current-one-key-growth-20261021-a/HeroOneKeyUpgrandView.lua.traces.json": (
            HERO_ONE_KEY_EVIDENCE_TRACE_SHA256
        ),
    },
}
HERO_ONE_KEY_RULES_SHA256 = sha256(json.dumps(
    HERO_ONE_KEY_RULE_METADATA, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
WEAPON_ONE_KEY_MAX_LEVEL = max(rules.WEAPON_EXP_LIMITS)
WEAPON_ONE_KEY_MAX_BREAKTHROUGH_TIMES = len(rules.WEAPON_BREAK_RULES)
WEAPON_ONE_KEY_RULE_METADATA = {
    "kind": "weapon_one_key",
    "level_range": (1, WEAPON_ONE_KEY_MAX_LEVEL),
    "target_must_exceed_current_level": True,
    "breakthrough_times_policy": (
        "exact-count-of-consecutive-break-rows-required-to-reach-target-level; "
        "zero-is-valid-within-current-cap"
    ),
    "break_cost_policy": (
        "sum-WEAPON_BREAK_RULES-rows-starting-at-current-breakthrough; "
        "check-each-row-user-level-and-target-level"
    ),
    "exp_policy": (
        "require-WEAPON_EXP_ITEMS-covering-target-threshold-minus-current-exp; "
        "set-exp-exactly-to-WEAPON_LEVEL_EXP_SUM[target-level-1]; "
        "charge-gold-only-for-accepted-exp"
    ),
    "funding_policy": "spend-all-selected-exp-items-and-break-costs-before-refund-credit",
    "refund_policy": rules.WEAPON_ONE_KEY_REFUND_POLICY,
    "weapon_exp_items": dict(rules.WEAPON_EXP_ITEMS),
    "weapon_exp_limits": tuple(rules.WEAPON_EXP_LIMITS),
    "weapon_break_rules": deepcopy(rules.WEAPON_BREAK_RULES),
    "bundle_sha256": rules.BUNDLE_SHA256,
    "rules_sha256": BASE_RULES_SHA256,
    "source_sha256": dict(rules.SOURCE_SHA256),
    "trace_sha256": dict(rules.TRACE_SHA256),
    "evidence": {
        "decoded_sha256": rules.WEAPON_ONE_KEY_DECODED_SHA256,
        "capture_sha256": rules.WEAPON_ONE_KEY_CAPTURE_SHA256,
        "weapon_action_source_sha256": rules.WEAPON_ONE_KEY_SOURCE_SHA256["WeaponAction.lua"],
        "weapon_action_trace_sha256": rules.WEAPON_ONE_KEY_TRACE_SHA256["WeaponAction.lua"],
    },
}
WEAPON_ONE_KEY_RULES_SHA256 = sha256(json.dumps(
    WEAPON_ONE_KEY_RULE_METADATA, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()
RULES_SHA256 = sha256(json.dumps({
    "growth_rules_sha256": BASE_RULES_SHA256,
    "hero_one_key_rules_sha256": HERO_ONE_KEY_RULES_SHA256,
    "weapon_one_key_rules_sha256": WEAPON_ONE_KEY_RULES_SHA256,
}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
_SKILL_ITEM_IDS = frozenset(rules.SKILL_ITEM_IDS)
_ATTRIBUTE_INDEX_IDS = frozenset(rules.ATTRIBUTE_INDEX_IDS)
_ITEM_SOURCES = rules.ITEM_SOURCES


def _fail(code: str):
    raise ValueError(f"growth-{code}")


def _uint(value: object, *, minimum: int = 0, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def allowed_growth_item_ids() -> set[int]:
    """Return only item ids that may occur in persisted growth intents."""
    return set(rules.GROWTH_ITEM_IDS)


def validate_intent_shape(transaction: object) -> bool:
    """Validate the storage shape without depending on mutable account state."""
    if type(transaction) is not dict:
        return False
    if "kind" not in transaction:
        return False
    kind = transaction["kind"]
    fields = {"kind", "target_id", "items", "timestamp"}
    if kind == "hero_one_key":
        fields |= {"level", "break_list"}
    elif kind == "weapon_one_key":
        fields |= {"level", "breakthrough_times"}
    if set(transaction) != fields:
        return False
    target_id = transaction["target_id"]
    items = transaction["items"]
    timestamp = transaction["timestamp"]
    if (type(kind) is not str or kind not in TRANSACTION_KINDS or
            not _uint(target_id, minimum=1) or not _uint(timestamp, minimum=1) or
            type(items) is not list):
        return False
    if kind in {"hero_break", "weapon_break", "hero_star"}:
        return items == []
    if kind == "hero_one_key":
        level = transaction["level"]
        break_list = transaction["break_list"]
        if (not _uint(level, minimum=1, maximum=HERO_ONE_KEY_MAX_LEVEL) or
                type(break_list) is not list or
                len(break_list) > HERO_ONE_KEY_MAX_BREAKS or
                any(not _uint(stage) or stage not in HERO_ONE_KEY_BREAK_STAGES
                    for stage in break_list) or
                len(set(break_list)) != len(break_list)):
            return False
    elif kind == "weapon_one_key":
        if (not _uint(transaction["level"], minimum=1,
                      maximum=WEAPON_ONE_KEY_MAX_LEVEL) or
                not _uint(transaction["breakthrough_times"],
                          maximum=WEAPON_ONE_KEY_MAX_BREAKTHROUGH_TIMES)):
            return False
    if kind in {"hero_exp", "hero_one_key", "weapon_exp", "weapon_one_key"}:
        configured = (rules.WEAPON_EXP_ITEMS
                      if kind in {"weapon_exp", "weapon_one_key"} else rules.HERO_EXP_ITEMS)
        if not 1 <= len(items) <= len(configured):
            return False
        seen = set()
        total_exp = 0
        for item in items:
            if type(item) is not dict or set(item) != {"id", "num"}:
                return False
            item_id, num = item["id"], item["num"]
            if (not _uint(item_id, minimum=1) or not _uint(num, minimum=1) or
                    item_id not in configured or item_id in seen):
                return False
            seen.add(item_id)
            total_exp += configured[item_id] * num
            if total_exp > _UINT32_MAX:
                return False
        return True
    if len(items) != 1 or type(items[0]) is not dict or set(items[0]) != {"id", "num"}:
        return False
    item_id, num = items[0]["id"], items[0]["num"]
    if not _uint(item_id, minimum=1) or not _uint(num, minimum=1):
        return False
    if kind == "hero_skill":
        return item_id in _SKILL_ITEM_IDS and num <= rules.SKILL_LEVEL_MAX
    return item_id in _ATTRIBUTE_INDEX_IDS and num <= rules.ATTRIBUTE_LEVEL_MAX


def _validated_transaction(transaction: object) -> dict:
    if not validate_intent_shape(transaction):
        _fail("transaction-invalid")
    return deepcopy(transaction)


def _base_for(hero_row: dict, hero_id: int) -> dict:
    base = hero_row.get("hero_base_info")
    if type(base) is not dict or base.get("id") != hero_id:
        _fail("hero-state-invalid")
    return base


def _hero_rows(own: dict) -> dict[int, dict]:
    rows = own.get("hero_info_list")
    if type(rows) is not list:
        _fail("hero-list-invalid")
    result = {}
    for row in rows:
        if type(row) is not dict:
            _fail("hero-state-invalid")
        base = row.get("hero_base_info")
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id, minimum=1) or hero_id in result:
            _fail("hero-state-invalid")
        result[hero_id] = row
    return result


def allowed_growth_targets(own: dict) -> dict[str, set[int]]:
    """Return configured growth targets among currently owned, unlocked heroes."""
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        return targets
    for row in own["hero_info_list"]:
        if type(row) is not dict or row.get("unlock") != 1:
            continue
        base = row.get("hero_base_info")
        hero_id = base.get("id") if type(base) is dict else None
        hero_rule = rules.HERO_RULES.get(hero_id) if type(hero_id) is int else None
        if hero_rule is None:
            continue
        if hero_rule["race"] in rules.HERO_BREAK_RULES:
            targets["hero_break"].add(hero_id)
            targets["hero_one_key"].add(hero_id)
        if type(base.get("weapon")) is dict:
            targets["weapon_break"].add(hero_id)
            targets["weapon_exp"].add(hero_id)
            targets["weapon_one_key"].add(hero_id)
        targets["hero_exp"].add(hero_id)
        targets["hero_star"].add(hero_id)
        skill_rows = base.get("skill")
        if (type(skill_rows) is list and any(
                type(skill) is dict and skill.get("skill_id") in hero_rule["skills"][:5]
                for skill in skill_rows)):
            targets["hero_skill"].add(hero_id)
        if hero_id in rules.ATTRIBUTE_UPGRADE_RULES:
            targets["hero_attribute"].add(hero_id)
    return targets


def _find_owned_hero(own: dict, hero_id: int) -> tuple[dict, dict]:
    rows = _hero_rows(own)
    hero = rows.get(hero_id)
    if hero is None or hero.get("unlock") != 1:
        _fail("hero-not-owned")
    base = _base_for(hero, hero_id)
    if hero_id not in rules.HERO_RULES:
        _fail("hero-config-missing")
    return hero, base


def _user_level(values: dict) -> int:
    player = values.get(12009) if type(values) is dict else None
    level = player.get("user_level") if type(player) is dict else None
    if not _uint(level):
        _fail("user-level-unavailable")
    return level


def _provider_available(values: dict, provider: int) -> None:
    record = values.get(provider) if type(values) is dict else None
    field = "currency_list" if provider == 15009 else "material_list" if provider == 17009 else None
    if field is None or type(record) is not dict or type(record.get(field)) is not list:
        _fail("inventory-provider-unavailable")


def _spend_costs(
    costs: list[tuple[int, int]] | tuple[tuple[int, int], ...],
    values: dict,
    balances: dict[int, int],
    sources: dict[int, int],
) -> None:
    totals: dict[int, int] = {}
    for row in costs:
        if type(row) not in (tuple, list) or len(row) != 2:
            _fail("cost-config-invalid")
        item_id, amount = row
        if not _uint(item_id, minimum=1) or not _uint(amount, minimum=1):
            _fail("cost-config-invalid")
        totals[item_id] = totals.get(item_id, 0) + amount
        if totals[item_id] > _UINT32_MAX:
            _fail("cost-overflow")
    for item_id in sorted(totals):
        provider = _ITEM_SOURCES.get(item_id)
        if provider not in (15009, 17009):
            _fail("cost-source-unknown")
        _provider_available(values, provider)
        current = balances.get(item_id, 0)
        if not _uint(current):
            _fail("inventory-value-invalid")
        source = sources.get(item_id)
        if item_id in balances and source != provider:
            _fail("inventory-source-conflict")
        if item_id not in balances and source is not None and source != provider:
            _fail("inventory-source-conflict")
        if current < totals[item_id]:
            _fail("inventory-insufficient")
        balances[item_id] = current - totals[item_id]
        sources[item_id] = provider


def _preview_hero_break(base: dict, values: dict) -> list[tuple[int, int]]:
    hero_id = base["id"]
    hero_rule = rules.HERO_RULES[hero_id]
    break_level = base.get("break_level")
    level = base.get("level")
    if not _uint(break_level) or not _uint(level, minimum=1):
        _fail("hero-level-state-invalid")
    row = rules.HERO_BREAK_RULES.get(hero_rule["race"], {}).get(break_level)
    if row is None:
        _fail("hero-break-config-missing")
    if level < row["max_level"] or level >= rules.HERO_LEVEL_MAX:
        _fail("hero-break-level-required")
    if _user_level(values) < row["user_level"]:
        _fail("hero-break-user-level-required")
    costs = [(rules.GOLD_ITEM_ID, row["cost_gold"])]
    costs.extend(row["materials"])
    base["break_level"] = break_level + 1
    return costs


def _weapon_level(total_exp: int) -> int:
    if not _uint(total_exp):
        _fail("weapon-exp-state-invalid")
    for index in range(len(rules.WEAPON_LEVEL_EXP_SUM) - 1, -1, -1):
        if total_exp >= rules.WEAPON_LEVEL_EXP_SUM[index]:
            return index + 1
    _fail("weapon-exp-config-invalid")


def _preview_weapon_break(base: dict, values: dict) -> list[tuple[int, int]]:
    weapon = base.get("weapon")
    if type(weapon) is not dict:
        _fail("weapon-state-missing")
    breakthrough = weapon.get("breakthrough")
    if not _uint(breakthrough):
        _fail("weapon-break-state-invalid")
    row = rules.WEAPON_BREAK_RULES.get(breakthrough)
    if row is None:
        _fail("weapon-break-max-level")
    weapon_level = _weapon_level(weapon.get("exp"))
    if weapon_level < row["weapon_level"]:
        _fail("weapon-break-level-required")
    if _user_level(values) < row["user_level"]:
        _fail("weapon-break-user-level-required")
    weapon["breakthrough"] = breakthrough + 1
    return list(row["cost"])


def _skill_row_and_slot(base: dict, hero_id: int, skill_id: int) -> tuple[dict, int]:
    configured = rules.HERO_RULES[hero_id]["skills"]
    try:
        slot = configured[:5].index(skill_id) + 1
    except ValueError:
        _fail("skill-not-configured-for-hero")
    skill_rows = base.get("skill")
    if type(skill_rows) is not list:
        _fail("skill-state-missing")
    matches = [row for row in skill_rows if type(row) is dict and row.get("skill_id") == skill_id]
    if len(matches) != 1:
        _fail("skill-state-invalid")
    return matches[0], slot


def _preview_hero_skill(
    base: dict,
    hero_id: int,
    skill_id: int,
    steps: int,
    values: dict,
) -> list[tuple[int, int]]:
    skill, slot = _skill_row_and_slot(base, hero_id, skill_id)
    current = skill.get("skill_level")
    break_level = base.get("break_level")
    if not _uint(current, minimum=1, maximum=rules.SKILL_LEVEL_MAX) or not _uint(break_level):
        _fail("skill-level-state-invalid")
    if current + steps > rules.SKILL_LEVEL_MAX:
        _fail("skill-level-cap")
    costs = []
    for target_level in range(current + 1, current + steps + 1):
        level_rule = rules.SKILL_UPGRADE_RULES.get(target_level, {}).get(slot)
        if level_rule is None:
            _fail("skill-upgrade-config-missing")
        if break_level < level_rule["break_level"]:
            _fail("skill-break-level-required")
        costs.extend(level_rule["cost"])
    skill["skill_level"] = current + steps
    return costs


def _preview_hero_attribute(
    base: dict,
    hero_id: int,
    index: int,
    steps: int,
    values: dict,
) -> list[tuple[int, int]]:
    configured = rules.ATTRIBUTE_UPGRADE_RULES.get(hero_id)
    if configured is None or index not in rules.ATTRIBUTE_INDEX_IDS:
        _fail("attribute-config-missing")
    raw_rows = base.get("skill_intensify_attribute_list")
    if raw_rows is None:
        raw_rows = []
    if type(raw_rows) is not list:
        _fail("attribute-state-invalid")
    rows_by_index = {}
    for row in raw_rows:
        if (type(row) is not dict or not _uint(row.get("index"), minimum=1, maximum=5)
                or not _uint(row.get("level"), maximum=rules.ATTRIBUTE_LEVEL_MAX)
                or row["index"] in rows_by_index):
            _fail("attribute-state-invalid")
        rows_by_index[row["index"]] = row
    current_row = rows_by_index.get(index)
    current = current_row.get("level", 0) if current_row is not None else 0
    if current > rules.ATTRIBUTE_LEVEL_MAX or current + steps > rules.ATTRIBUTE_LEVEL_MAX:
        _fail("attribute-level-cap")
    costs = []
    for target_level in range(current + 1, current + steps + 1):
        level_rule = configured.get(target_level)
        if level_rule is None or index not in level_rule:
            _fail("attribute-upgrade-config-missing")
        costs.extend(level_rule[index])
    if current_row is None:
        base["skill_intensify_attribute_list"] = raw_rows
        raw_rows.append({"index": index, "level": current + steps})
    else:
        current_row["level"] = current + steps
    return costs


def _level_for_exp(total_exp: int, max_level: int, thresholds: tuple[int, ...], code: str) -> int:
    if (not _uint(total_exp) or not _uint(max_level, minimum=1) or
            max_level > len(thresholds)):
        _fail(code)
    level = 0
    for index, threshold in enumerate(thresholds[:max_level]):
        if total_exp < threshold:
            break
        level = index + 1
    if level < 1:
        _fail(code)
    return level


def _experience_from_items(items: list[dict], configured: dict[int, int], code: str) -> int:
    total = 0
    for item in items:
        amount = configured[item["id"]] * item["num"]
        total += amount
        if total > _UINT32_MAX:
            _fail(code)
    if total <= 0:
        _fail(code)
    return total


def _refund_items(overflow: int, configured: dict[int, int]) -> list[tuple[int, int]]:
    if not _uint(overflow):
        _fail("exp-overflow-invalid")
    remaining = overflow
    refunds = []
    for item_id in sorted(configured, reverse=True):
        amount, remaining = divmod(remaining, configured[item_id])
        if amount:
            refunds.append((item_id, amount))
    return refunds


def _preview_hero_one_key(
    base: dict,
    hero_id: int,
    transaction: dict,
    values: dict,
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    hero_rule = rules.HERO_RULES[hero_id]
    current_break = base.get("break_level")
    current_level = base.get("level")
    current_exp = base.get("exp")
    target_level = transaction["level"]
    if (not _uint(current_break) or
            not _uint(current_level, minimum=1, maximum=rules.HERO_LEVEL_MAX) or
            not _uint(current_exp)):
        _fail("hero-one-key-state-invalid")

    break_rules = rules.HERO_BREAK_RULES.get(hero_rule["race"])
    current_rule = break_rules.get(current_break) if type(break_rules) is dict else None
    if current_rule is None:
        _fail("hero-one-key-break-config-missing")
    current_cap = current_rule.get("max_level")
    if not _uint(current_cap, minimum=1, maximum=rules.HERO_LEVEL_MAX):
        _fail("hero-one-key-break-config-invalid")
    if (current_level > current_cap or
            current_exp > rules.HERO_LEVEL_EXP_SUM[current_cap - 1] or
            _level_for_exp(current_exp, current_cap, rules.HERO_LEVEL_EXP_SUM,
                           "hero-one-key-state-invalid") != current_level):
        _fail("hero-one-key-state-inconsistent")
    if target_level <= current_level:
        _fail("hero-one-key-target-not-higher")

    required_breaks = []
    break_costs = []
    stage = current_break
    final_cap = current_cap
    while target_level > final_cap:
        break_rule = break_rules.get(stage)
        next_rule = break_rules.get(stage + 1)
        if break_rule is None or next_rule is None:
            _fail("hero-one-key-break-max-level")
        row_user_level = break_rule.get("user_level")
        next_cap = next_rule.get("max_level")
        cost_gold = break_rule.get("cost_gold")
        materials = break_rule.get("materials")
        if (not _uint(row_user_level) or
                not _uint(next_cap, minimum=1, maximum=rules.HERO_LEVEL_MAX) or
                next_cap <= final_cap or not _uint(cost_gold) or
                type(materials) not in (tuple, list)):
            _fail("hero-one-key-break-config-invalid")
        if _user_level(values) < row_user_level:
            _fail("hero-one-key-user-level-required")
        required_breaks.append(stage)
        if cost_gold:
            break_costs.append((rules.GOLD_ITEM_ID, cost_gold))
        break_costs.extend(materials)
        stage += 1
        final_cap = next_cap

    if set(transaction["break_list"]) != set(required_breaks):
        _fail("hero-one-key-break-list-mismatch")
    if target_level > final_cap:
        _fail("hero-one-key-break-max-level")

    target_exp = rules.HERO_LEVEL_EXP_SUM[target_level - 1]
    needed_exp = target_exp - current_exp
    if needed_exp <= 0:
        _fail("hero-one-key-target-not-higher")
    raw_exp = _experience_from_items(
        transaction["items"], rules.HERO_EXP_ITEMS, "hero-one-key-exp-overflow",
    )
    if raw_exp < needed_exp:
        _fail("hero-one-key-exp-insufficient")

    costs = [(item["id"], item["num"]) for item in transaction["items"]]
    costs.extend(break_costs)
    base["break_level"] = current_break + len(required_breaks)
    base["level"] = target_level
    base["exp"] = target_exp
    return costs, _refund_items(raw_exp - needed_exp, rules.HERO_EXP_ITEMS)


def _preview_hero_exp(base: dict, hero_id: int, transaction: dict) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    hero_rule = rules.HERO_RULES[hero_id]
    break_level = base.get("break_level")
    level = base.get("level")
    total_exp = base.get("exp")
    if (not _uint(break_level) or not _uint(level, minimum=1, maximum=rules.HERO_LEVEL_MAX) or
            not _uint(total_exp)):
        _fail("hero-exp-state-invalid")
    break_rule = rules.HERO_BREAK_RULES.get(hero_rule["race"], {}).get(break_level)
    if break_rule is None:
        _fail("hero-exp-cap-config-missing")
    max_level = break_rule.get("max_level")
    if not _uint(max_level, minimum=1, maximum=rules.HERO_LEVEL_MAX):
        _fail("hero-exp-cap-config-invalid")
    cap_exp = rules.HERO_LEVEL_EXP_SUM[max_level - 1]
    if total_exp > cap_exp or _level_for_exp(total_exp, max_level,
                                             rules.HERO_LEVEL_EXP_SUM,
                                             "hero-exp-state-invalid") != level:
        _fail("hero-exp-state-inconsistent")
    if total_exp >= cap_exp:
        _fail("hero-exp-at-cap")
    raw_exp = _experience_from_items(transaction["items"], rules.HERO_EXP_ITEMS,
                                     "hero-exp-overflow")
    accepted = min(raw_exp, cap_exp - total_exp)
    if accepted <= 0:
        _fail("hero-exp-at-cap")
    overflow = raw_exp - accepted
    base["exp"] = total_exp + accepted
    base["level"] = _level_for_exp(base["exp"], max_level,
                                   rules.HERO_LEVEL_EXP_SUM,
                                   "hero-exp-state-invalid")
    costs = [(item["id"], item["num"]) for item in transaction["items"]]
    return costs, _refund_items(overflow, rules.HERO_EXP_ITEMS)


def _preview_weapon_exp(base: dict, hero_id: int, transaction: dict) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    weapon = base.get("weapon")
    if type(weapon) is not dict:
        _fail("weapon-state-missing")
    breakthrough = weapon.get("breakthrough")
    total_exp = weapon.get("exp")
    if not _uint(breakthrough) or breakthrough >= len(rules.WEAPON_EXP_LIMITS) or not _uint(total_exp):
        _fail("weapon-exp-state-invalid")
    max_level = rules.WEAPON_EXP_LIMITS[breakthrough]
    cap_exp = rules.WEAPON_LEVEL_EXP_SUM[max_level - 1]
    if total_exp > cap_exp:
        _fail("weapon-exp-state-inconsistent")
    if total_exp >= cap_exp:
        _fail("weapon-exp-at-cap")
    raw_exp = _experience_from_items(transaction["items"], rules.WEAPON_EXP_ITEMS,
                                     "weapon-exp-overflow")
    accepted = min(raw_exp, cap_exp - total_exp)
    if accepted <= 0:
        _fail("weapon-exp-at-cap")
    overflow = raw_exp - accepted
    weapon["exp"] = total_exp + accepted
    costs = [(item["id"], item["num"]) for item in transaction["items"]]
    costs.append((rules.GOLD_ITEM_ID, accepted))
    return costs, _refund_items(overflow, rules.WEAPON_EXP_ITEMS)


def _preview_weapon_one_key(
    base: dict,
    transaction: dict,
    values: dict,
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    weapon = base.get("weapon")
    if type(weapon) is not dict:
        _fail("weapon-one-key-state-missing")
    breakthrough = weapon.get("breakthrough")
    total_exp = weapon.get("exp")
    if (not _uint(breakthrough) or breakthrough >= len(rules.WEAPON_EXP_LIMITS) or
            not _uint(total_exp)):
        _fail("weapon-one-key-state-invalid")

    current_cap = rules.WEAPON_EXP_LIMITS[breakthrough]
    if current_cap > len(rules.WEAPON_LEVEL_EXP_SUM):
        _fail("weapon-one-key-config-invalid")
    current_level = _weapon_level(total_exp)
    if (current_level > current_cap or
            total_exp > rules.WEAPON_LEVEL_EXP_SUM[current_cap - 1]):
        _fail("weapon-one-key-state-inconsistent")

    target_level = transaction["level"]
    if target_level <= current_level:
        _fail("weapon-one-key-target-not-higher")
    target_exp = rules.WEAPON_LEVEL_EXP_SUM[target_level - 1]
    needed_exp = target_exp - total_exp
    if needed_exp <= 0:
        _fail("weapon-one-key-target-not-higher")

    required_breaks = 0
    final_cap = current_cap
    break_costs: list[tuple[int, int]] = []
    stage = breakthrough
    while target_level > final_cap:
        row = rules.WEAPON_BREAK_RULES.get(stage)
        if stage + 1 >= len(rules.WEAPON_EXP_LIMITS):
            _fail("weapon-one-key-break-max-level")
        next_cap = rules.WEAPON_EXP_LIMITS[stage + 1]
        if (type(row) is not dict or
                not _uint(row.get("user_level")) or
                not _uint(row.get("weapon_level"), minimum=1) or
                type(row.get("cost")) not in (tuple, list) or
                next_cap <= final_cap):
            _fail("weapon-one-key-break-config-invalid")
        if target_level < row["weapon_level"]:
            _fail("weapon-one-key-break-level-required")
        if _user_level(values) < row["user_level"]:
            _fail("weapon-one-key-user-level-required")
        break_costs.extend(row["cost"])
        required_breaks += 1
        stage += 1
        final_cap = next_cap

    if transaction["breakthrough_times"] != required_breaks:
        _fail("weapon-one-key-breakthrough-times-mismatch")
    if target_level > final_cap:
        _fail("weapon-one-key-break-max-level")

    raw_exp = _experience_from_items(
        transaction["items"], rules.WEAPON_EXP_ITEMS, "weapon-one-key-exp-overflow",
    )
    if raw_exp < needed_exp:
        _fail("weapon-one-key-exp-insufficient")

    weapon["exp"] = target_exp
    weapon["breakthrough"] = breakthrough + required_breaks
    costs = [(item["id"], item["num"]) for item in transaction["items"]]
    costs.append((rules.GOLD_ITEM_ID, needed_exp))
    costs.extend(break_costs)
    return costs, _refund_items(raw_exp - needed_exp, rules.WEAPON_EXP_ITEMS)


def _preview_inplace(transaction: dict, own: dict, values: dict) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    hero_id = transaction["target_id"]
    _hero, base = _find_owned_hero(own, hero_id)
    kind = transaction["kind"]
    if kind == "hero_star":
        stage = base.get("star")
        if not _uint(stage) or stage not in star_rules.STAR_RULES:
            _fail("hero-star-terminal-or-invalid")
        rows = own.get("piece_list")
        if type(rows) is not list:
            _fail("hero-piece-list-invalid")
        seen = set()
        target_row = None
        for row in rows:
            if (type(row) is not dict or set(row) != {"id", "num"} or
                    not _uint(row.get("id"), minimum=1) or not _uint(row.get("num")) or
                    row["id"] in seen):
                _fail("hero-piece-list-invalid")
            seen.add(row["id"])
            if row["id"] == hero_id:
                target_row = row
        next_stage, pieces, gold = star_rules.STAR_RULES[stage]
        if target_row is None or target_row["num"] < pieces:
            _fail("hero-piece-insufficient")
        target_row["num"] -= pieces
        base["star"] = next_stage
        costs, refunds = [(rules.GOLD_ITEM_ID, gold)], []
    elif kind == "hero_break":
        costs, refunds = _preview_hero_break(base, values), []
    elif kind == "weapon_break":
        costs, refunds = _preview_weapon_break(base, values), []
    elif kind == "hero_skill":
        item = transaction["items"][0]
        costs, refunds = _preview_hero_skill(base, hero_id, item["id"], item["num"], values), []
    elif kind == "hero_attribute":
        item = transaction["items"][0]
        costs, refunds = _preview_hero_attribute(base, hero_id, item["id"], item["num"], values), []
    elif kind == "hero_exp":
        costs, refunds = _preview_hero_exp(base, hero_id, transaction)
    elif kind == "hero_one_key":
        costs, refunds = _preview_hero_one_key(base, hero_id, transaction, values)
    elif kind == "weapon_exp":
        costs, refunds = _preview_weapon_exp(base, hero_id, transaction)
    elif kind == "weapon_one_key":
        costs, refunds = _preview_weapon_one_key(base, transaction, values)
    else:
        _fail("kind-invalid")
    return costs, refunds


def _aggregate_costs(costs: list[tuple[int, int]]) -> dict[int, int]:
    totals: dict[int, int] = {}
    for item_id, amount in costs:
        if not _uint(item_id, minimum=1) or not _uint(amount, minimum=1):
            _fail("cost-config-invalid")
        totals[item_id] = totals.get(item_id, 0) + amount
        if totals[item_id] > _UINT32_MAX:
            _fail("cost-overflow")
    return totals


def preview_growth_transaction(
    transaction: dict,
    own: dict,
    values: dict,
) -> tuple[dict, dict[int, int]]:
    """Preview one growth intent from immutable account/config values.

    The account and wallet values are never mutated; returned ownership is a fresh
    copy and costs are derived only from the current growth state and pinned rules.
    """
    own_candidate, costs, _refunds = _preview_growth_detailed(transaction, own, values)
    return own_candidate, costs


def _preview_growth_detailed(
    transaction: dict,
    own: dict,
    values: dict,
) -> tuple[dict, dict[int, int], dict[int, int]]:
    transaction = _validated_transaction(transaction)
    if type(own) is not dict or type(values) is not dict:
        _fail("projection-invalid")
    own_candidate = deepcopy(own)
    costs, refunds = _preview_inplace(transaction, own_candidate, values)
    return own_candidate, _aggregate_costs(costs), _aggregate_costs(refunds)


def _credit_refunds(
    refunds: dict[int, int],
    values: dict,
    balances: dict[int, int],
    sources: dict[int, int],
) -> None:
    if not refunds:
        return
    _provider_available(values, 17009)
    for item_id in sorted(refunds):
        provider = _ITEM_SOURCES.get(item_id)
        amount = refunds[item_id]
        if provider != 17009 or not _uint(amount, minimum=1):
            _fail("refund-source-unknown")
        current = balances.get(item_id, 0)
        if not _uint(current):
            _fail("inventory-value-invalid")
        source = sources.get(item_id)
        if item_id in balances and source != provider:
            _fail("inventory-source-conflict")
        if item_id not in balances and source is not None and source != provider:
            _fail("inventory-source-conflict")
        if current + amount > _UINT32_MAX:
            _fail("refund-overflow")
        balances[item_id] = current + amount
        sources[item_id] = provider


def apply_growth_transaction(
    transaction: dict,
    own: dict,
    values: dict,
    balances: dict,
    sources: dict,
) -> list[dict]:
    """Apply one valid intent atomically to cloned hero and wallet projections."""
    if (type(own) is not dict or type(values) is not dict or
            type(balances) is not dict or type(sources) is not dict):
        _fail("projection-invalid")
    own_candidate, cost_totals, refund_totals = _preview_growth_detailed(transaction, own, values)
    balances_candidate = dict(balances)
    sources_candidate = dict(sources)
    costs = [(item_id, amount) for item_id, amount in sorted(cost_totals.items())]
    _spend_costs(costs, values, balances_candidate, sources_candidate)
    _credit_refunds(refund_totals, values, balances_candidate, sources_candidate)
    own.clear()
    own.update(own_candidate)
    balances.clear()
    balances.update(balances_candidate)
    sources.clear()
    sources.update(sources_candidate)
    if transaction.get("kind") == "hero_one_key":
        return [{"id": item_id, "num": amount}
                for item_id, amount in sorted(refund_totals.items())]
    return []


_RPC = {
    14012: ("hero_star", "p14_pb.cs_14012", "p14_pb.sc_14013", {"id"}),
    14014: ("hero_exp", "p14_pb.cs_14014", "p14_pb.sc_14015", {"id", "item_list"}),
    14030: ("hero_skill", "p14_pb.cs_14030", "p14_pb.sc_14031", {"hero_id", "skill_id", "num"}),
    14036: ("hero_break", "p14_pb.cs_14036", "p14_pb.sc_14037", {"hero_id"}),
    14044: ("hero_attribute", "p14_pb.cs_14044", "p14_pb.sc_14045", {"hero_id", "index", "num"}),
    14120: ("hero_one_key", "p14_pb.cs_14120", "p14_pb.sc_14121",
            {"hero_id", "break_list", "level", "item_list"}),
    46016: ("weapon_exp", "p46_pb.cs_46016", "p46_pb.sc_46017", {"hero_id", "material_list"}),
    46018: ("weapon_break", "p46_pb.cs_46018", "p46_pb.sc_46019", {"hero_id"}),
    46034: ("weapon_one_key", "p46_pb.cs_46034", "p46_pb.sc_46035",
            {"hero_id", "material_list", "servant_list", "target_level", "breakthrough_times"}),
}


def _seed_values(plan) -> dict:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        return {}
    values = {
        row["command"]: deepcopy(row["values"])
        for row in records
        if (type(row) is dict and type(row.get("command")) is int and
            type(row.get("values")) is dict)
    }
    from v5_server.business.h07_gear_rpc import with_chapter_progress
    return with_chapter_progress(values, records)


def _reply(connection, frame, response_message: str, result: int, *,
           transaction: dict | None = None, revision: int | None = None,
           notifications: list | None = None, response_fields: dict | None = None,
           event_code: str):
    command = frame.command + 1
    setting = None
    if transaction is not None:
        setting = ("role_transaction", (transaction, revision))
    response_values = {"result": result}
    if response_fields is not None:
        response_values.update(response_fields)
    return connection._encode_owned_rpc_reply(
        frame, command, response_message, event_code,
        setting=setting,
        response_values=response_values,
        notifications=[] if notifications is None else notifications,
    )


def _request_exp_items(raw_items: object, configured: dict[int, int]) -> list[dict] | None:
    if type(raw_items) is not list or not 1 <= len(raw_items) <= len(configured):
        return None
    items = []
    seen = set()
    total_exp = 0
    for row in raw_items:
        if type(row) is not dict or set(row) != {"id", "num"}:
            return None
        item_id, num = row["id"], row["num"]
        if (not _uint(item_id, minimum=1) or not _uint(num, minimum=1) or
                item_id not in configured or item_id in seen):
            return None
        seen.add(item_id)
        total_exp += configured[item_id] * num
        if total_exp > _UINT32_MAX:
            return None
        items.append({"id": item_id, "num": num})
    return sorted(items, key=lambda item: item["id"])


def _request_transaction(frame_command: int, request: dict, kind: str, now: int) -> dict | None:
    hero_id = request.get("id") if frame_command in {14012, 14014} else request.get("hero_id")
    if not _uint(hero_id, minimum=1) or not _uint(now, minimum=1):
        return None
    if frame_command == 14014:
        items = _request_exp_items(request.get("item_list"), rules.HERO_EXP_ITEMS)
        if items is None:
            return None
    elif frame_command == 14120:
        level = request.get("level")
        break_list = request.get("break_list")
        if (not _uint(level, minimum=1, maximum=HERO_ONE_KEY_MAX_LEVEL) or
                type(break_list) is not list or
                len(break_list) > HERO_ONE_KEY_MAX_BREAKS or
                any(not _uint(stage) or stage not in HERO_ONE_KEY_BREAK_STAGES
                    for stage in break_list) or
                len(set(break_list)) != len(break_list)):
            return None
        items = _request_exp_items(request.get("item_list"), rules.HERO_EXP_ITEMS)
        if items is None:
            return None
    elif frame_command == 46016:
        servant_list = request.get("servant_list", [])
        if type(servant_list) is not list or servant_list:
            return None
        items = _request_exp_items(request.get("material_list"), rules.WEAPON_EXP_ITEMS)
        if items is None:
            return None
    elif frame_command == 46034:
        servant_list = request.get("servant_list", [])
        level = request.get("target_level")
        breakthrough_times = request.get("breakthrough_times")
        if (type(servant_list) is not list or servant_list or
                not _uint(level, minimum=1, maximum=WEAPON_ONE_KEY_MAX_LEVEL) or
                not _uint(breakthrough_times,
                          maximum=WEAPON_ONE_KEY_MAX_BREAKTHROUGH_TIMES)):
            return None
        items = _request_exp_items(request.get("material_list"), rules.WEAPON_EXP_ITEMS)
        if items is None:
            return None
    elif frame_command == 14030:
        skill_id, num = request.get("skill_id"), request.get("num")
        items = [{"id": skill_id, "num": num}]
    elif frame_command == 14044:
        index, num = request.get("index"), request.get("num")
        items = [{"id": index, "num": num}]
    else:
        items = []
    transaction = {"kind": kind, "target_id": hero_id, "items": items, "timestamp": now}
    if frame_command == 14120:
        transaction.update(level=level, break_list=sorted(break_list))
    elif frame_command == 46034:
        transaction.update(level=level, breakthrough_times=breakthrough_times)
    return transaction if validate_intent_shape(transaction) else None


def _decode_weapon_exp_request(connection, frame, request_message: str,
                               required_fields: set[str]) -> dict | None:
    """Decode 46016 while accepting an omitted or empty repeated servant_list."""
    from v5_server.business.h07_account_snapshot import MAX_SERVER_INDEX
    from v5_server.network.codec import CodecError

    connection._validate_postauth_header(frame, heartbeat=False)
    if (not 1 <= frame.index <= MAX_SERVER_INDEX or
            frame.index <= connection._last_request_index):
        connection._reject(frame.command, "invalid-owned-rpc-request-index")
    try:
        request = connection._plan._codec.decode(request_message, frame.body)
    except CodecError:
        return None
    if type(request) is not dict:
        return None
    allowed_fields = required_fields | {"servant_list"}
    if not required_fields.issubset(request) or not set(request).issubset(allowed_fields):
        return None
    return request


def _decode_weapon_one_key_request(connection, frame, request_message: str,
                                   fields: set[str]) -> dict | None:
    """Decode 46034 while accepting omitted or empty repeated lists."""
    from v5_server.business.h07_account_snapshot import MAX_SERVER_INDEX
    from v5_server.network.codec import CodecError

    connection._validate_postauth_header(frame, heartbeat=False)
    if (not 1 <= frame.index <= MAX_SERVER_INDEX or
            frame.index <= connection._last_request_index):
        connection._reject(frame.command, "invalid-owned-rpc-request-index")
    try:
        request = connection._plan._codec.decode(request_message, frame.body)
    except CodecError:
        return None
    if type(request) is not dict:
        return None
    optional = {"material_list", "servant_list"}
    required = fields - optional
    if not required.issubset(request) or not set(request).issubset(fields):
        return None
    for field in optional:
        request.setdefault(field, [])
    return request


def handle_growth_rpc(connection, frame):
    """Handle current-client growth RPCs with intent-backed persistence."""
    spec = _RPC.get(getattr(frame, "command", None))
    if spec is None or not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    kind, request_message, response_message, fields = spec
    plan = connection._plan
    if frame.command == 46016:
        request = _decode_weapon_exp_request(connection, frame, request_message, fields)
        if request is None:
            return _reply(connection, frame, response_message, 2, event_code="growth_rejected")
    elif frame.command == 46034:
        request = _decode_weapon_one_key_request(connection, frame, request_message, fields)
        if request is None:
            return _reply(connection, frame, response_message, 2, event_code="growth_rejected")
    else:
        try:
            request = connection._decode_owned_rpc(
                frame, request_message, "growth-rpc-payload-invalid", fields,
                **({"repeated_fields": {"break_list", "item_list"}}
                   if frame.command == 14120 else {}),
            )
        except LookupError:
            return None
    if getattr(plan, "_settings_store", None) is None:
        return _reply(connection, frame, response_message, 2, event_code="growth_rejected")
    now = plan._now()
    transaction = _request_transaction(frame.command, request, kind, now)
    if transaction is None:
        return _reply(connection, frame, response_message, 2, event_code="growth_rejected")
    try:
        settings = plan._settings_store.snapshot()
        ledger = settings.get("role_transactions") if type(settings) is dict else None
        if type(ledger) is not list:
            if type(ledger).__module__ != "v5_server.business.h09_history":
                raise ValueError("growth-settings-invalid")
            from v5_server.business.h09_history import HistoryView
            if not isinstance(ledger, HistoryView):
                raise ValueError("growth-settings-invalid")
        if (type(settings) is not dict or type(settings.get("revision")) is not int or
                ledger is None):
            raise ValueError("growth-settings-invalid")
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        seed_values = _seed_values(plan)
        achievement_enabled = type(seed_values.get(53001)) is dict
        before_achievement_overlays, after_achievement_overlays = {}, {}
        if achievement_enabled:
            before_own, before_balances, _before_sources, _before_rewards = plan._role_projection(
                now, settings, dict(base_balances), dict(base_sources),
                provider_overlays=before_achievement_overlays,
                provider_commands={53001},
            )
        else:
            before_own, before_balances, _before_sources, _before_rewards = plan._role_projection(
                now, settings, dict(base_balances), dict(base_sources),
            )
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        if achievement_enabled:
            after_own, after_balances, after_sources, row_rewards = plan._role_projection(
                now, candidate, dict(base_balances), dict(base_sources),
                provider_overlays=after_achievement_overlays,
                provider_commands={53001},
            )
        else:
            after_own, after_balances, after_sources, row_rewards = plan._role_projection(
                now, candidate, dict(base_balances), dict(base_sources),
            )
        if len(row_rewards) != len(candidate["role_transactions"]):
            raise ValueError("growth-projection-incomplete")
        changed = sorted(
            item_id for item_id in set(before_balances) | set(after_balances)
            if before_balances.get(item_id, 0) != after_balances.get(item_id, 0)
        )
        notifications = []
        if kind == "hero_star":
            piece = next(row for row in after_own["piece_list"]
                         if row["id"] == transaction["target_id"])
            notifications.append((14019, "p14_pb.sc_14019", {"piece_list": [deepcopy(piece)]}))
        if achievement_enabled:
            from v5_server.business.h08_achievement import progress_notification
            before_achievement = before_achievement_overlays.get(53001, seed_values[53001])
            after_achievement = after_achievement_overlays.get(53001, seed_values[53001])
            progress_update = progress_notification(before_achievement, after_achievement)
            if progress_update is not None:
                notifications.append(progress_update)
        from v5_server.business.h07_task_rewards import task_progress_notifications
        progress = task_progress_notifications(seed_values, settings, candidate, now)
        if progress is not None:
            notifications.append(progress)
        if changed:
            from v5_server.business.h07_role_transactions import inventory_notification
            notifications.append(inventory_notification(
                changed, after_balances, after_sources, seed_values,
            ))
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (ValueError, InitializationError, SettingsStoreError)):
            return _reply(connection, frame, response_message, 2, event_code="growth_rejected")
        raise
    try:
        response_fields = None
        if frame.command == 14120:
            response_fields = {"item_list": row_rewards[-1]}
        return _reply(
            connection, frame, response_message, 0,
            transaction=transaction, revision=settings["revision"],
            notifications=notifications, response_fields=response_fields,
            event_code="growth_updated",
        )
    except Exception as error:
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        if isinstance(error, (InitializationError, SettingsStoreError)):
            return _reply(connection, frame, response_message, 2, event_code="growth_rejected")
        raise
