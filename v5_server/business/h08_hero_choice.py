"""Unlock an already projected, complete locked hero without inventing state."""
from copy import deepcopy
from v5_server.business.h08_hero_choice_rules import DEFAULT_PORTRAITS, HERO_TEMPLATES


def _numbers(row, names):
    return type(row) is dict and all(type(row.get(k)) is int and 0 <= row[k] <= 0xffffffff for k in names)


def unlock_hero(own, hero_id):
    if (type(own) is not dict or type(own.get("hero_info_list")) is not list
            or hero_id not in DEFAULT_PORTRAITS or hero_id not in HERO_TEMPLATES):
        raise ValueError("hero-choice-template-or-provider-invalid")
    matches = []
    seen = set()
    for row in own["hero_info_list"]:
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            raise ValueError("hero-choice-row-invalid")
        ident = row["hero_base_info"].get("id")
        if type(ident) is not int or ident <= 0 or ident > 0xffffffff or ident in seen:
            raise ValueError("hero-choice-id-invalid")
        seen.add(ident)
        if ident == hero_id:
            matches.append(row)
    if len(matches) != 1:
        raise ValueError("hero-choice-missing")
    row = matches[0]
    base = row["hero_base_info"]
    trust = row.get("trust")
    if (type(row.get("unlock")) is not int or row["unlock"] != 0
            or not _numbers(row, ("clear_times", "weapon_module_assignment"))
            or not _numbers(base, ("id", "level", "star", "exp", "using_skin", "break_level", "weapon_module_level", "battle_using_skin"))
            or not _numbers(base.get("weapon"), ("exp", "breakthrough"))
            or not _numbers(trust, ("level", "exp", "mood"))
            or type(trust.get("relation")) is not dict):
        raise ValueError("hero-choice-locked-row-incomplete")
    candidate = deepcopy(own)
    next(x for x in candidate["hero_info_list"] if x["hero_base_info"]["id"] == hero_id)["unlock"] = 1
    return candidate


def unlock_fragment_shadow(own, hero_id):
    """Apply the same owned-hero transition to task-only replay."""
    from v5_server.business.h08_item_grants import _locked_hero_row
    if (type(own) is not dict or type(own.get("hero_info_list")) is not list
            or hero_id not in HERO_TEMPLATES or hero_id not in DEFAULT_PORTRAITS):
        raise ValueError("hero-choice-template-or-provider-invalid")
    candidate = deepcopy(own)
    star, skills = HERO_TEMPLATES[hero_id]
    template = {"star": star, "skill_ids": list(skills)}
    matches = [row for row in candidate["hero_info_list"]
               if type(row) is dict and type(row.get("hero_base_info")) is dict
               and row["hero_base_info"].get("id") == hero_id]
    if len(matches) > 1:
        raise ValueError("hero-choice-id-invalid")
    if not matches:
        candidate["hero_info_list"].append(_locked_hero_row(hero_id, template=template))
    else:
        row = matches[0]
        if row.get("unlock") != 0 or type(row.get("unlock")) is not int:
            raise ValueError("hero-choice-locked-row-incomplete")
        defaults = _locked_hero_row(hero_id, template=template)
        def fill_missing(target, template):
            for key, value in template.items():
                if key not in target:
                    target[key] = deepcopy(value)
                elif type(value) is dict and type(target[key]) is dict:
                    fill_missing(target[key], value)
        fill_missing(row, defaults)
        base = row["hero_base_info"]
        for field in ("level", "star"):
            if base.get(field) == 0:
                base[field] = defaults["hero_base_info"][field]
        if base.get("skill") == []:
            base["skill"] = deepcopy(defaults["hero_base_info"]["skill"])
    candidate = unlock_hero(candidate, hero_id)
    base = next(row["hero_base_info"] for row in candidate["hero_info_list"]
                if row["hero_base_info"]["id"] == hero_id)
    for field in ("using_skin", "battle_using_skin"):
        if base[field] == 0:
            base[field] = hero_id
    return candidate


def first_hero_acquisition(own, values, hero_id, timestamp):
    """Create or unlock a hero once and grant its default portrait atomically."""
    from v5_server.business.h08_item_grants import grant_rewards
    from v5_server.business import h07_favor_gifts, h07_role_archive_rules
    candidate = unlock_fragment_shadow(own, hero_id)
    h07_favor_gifts.ensure_owned_archives(candidate)
    h07_role_archive_rules.sync_archive_unlocks(candidate)
    grant = grant_rewards(candidate, values,
                          [{"id": DEFAULT_PORTRAITS[hero_id], "num": 1}], timestamp)
    if grant.wallet_rewards or grant.wallet_sources:
        raise ValueError("hero-choice-portrait-wallet-invalid")
    return grant


def earned_hero_targets(transaction):
    """Derive ledger ID capabilities from one validated prior acquisition.

    These IDs only admit intent shape; each domain still checks replayed own,
    equipment, resources and other current prerequisites.
    """
    from v5_server.business import h08_item_use, h07_character_growth_rules as growth
    from v5_server.business import h07_servants_rules as servants, h07_trust_gifts as trust
    from v5_server.business import h08_dorm_preferences as dorm
    if type(transaction) is not dict or transaction.get("kind") != "hero_item_use":
        raise ValueError("hero-choice-acquisition-invalid")
    _costs, rewards = h08_item_use._effects(transaction)
    if len(rewards) != 1:
        raise ValueError("hero-choice-acquisition-invalid")
    hero_id, count = next(iter(rewards.items()))
    if count != 1 or hero_id not in HERO_TEMPLATES:
        raise ValueError("hero-choice-acquisition-invalid")
    return hero_targets(hero_id)


def hero_targets(hero_id, *, allow_choice_templates=False):
    """Capabilities for a known hero; replay still validates ownership."""
    from v5_server.business import h07_character_growth_rules as growth
    from v5_server.business import h07_servants_rules as servants, h07_trust_gifts as trust
    from v5_server.business import h08_dorm_preferences as dorm
    from v5_server.business.h08_item_grant_rules import HERO_TEMPLATES as GRANT_TEMPLATES
    if hero_id not in GRANT_TEMPLATES and not (allow_choice_templates and hero_id in HERO_TEMPLATES):
        raise ValueError("hero-choice-acquisition-invalid")
    kinds = {"equip_wear", "equip_unload_all", "dorm_hero_lock"}
    if hero_id in dorm.BACKHOME_HERO_SKIN_HERO.values():
        kinds.add("dorm_hero_skin")
    if hero_id in servants.HERO_RACE:
        kinds.add("servant_wear")
    if hero_id in trust.supported_hero_ids():
        kinds.update(("trust_gift", "trust_upgrade"))
    rule = growth.HERO_RULES.get(hero_id)
    if rule is not None:
        kinds.update(("hero_exp", "hero_star", "hero_skill", "weapon_break",
                      "weapon_exp", "weapon_one_key"))
        if rule["race"] in growth.HERO_BREAK_RULES:
            kinds.update(("hero_break", "hero_one_key"))
        if hero_id in growth.ATTRIBUTE_UPGRADE_RULES:
            kinds.add("hero_attribute")
    return {kind: {hero_id} for kind in kinds}
