"""Frozen local draw policy; this module does not mutate or persist a save.

The probabilities and pity rules are local compatibility policy derived from
the frozen APC 5.0.3 reference, not a claim about the official server.  Results
must be sampled once at intent creation and persisted before being applied.
"""
from __future__ import annotations

from types import MappingProxyType
from hashlib import sha256
import json

POLICY = "apc503-local-draw-v1"
HISTORY_NAMESPACE = "draw-history"
HISTORY_PAGE_SIZE = 100
POOL_GROUP = MappingProxyType({
    5030601: "hero_precision_90", 5030301: "hero_precision_70",
    3200901: "hero_precision_70", 3000801: "hero_standard_70",
    4080101: "hero_standard_70", 10002: "weapon_servant_70",
})
# The second entry is the activity voucher, when configured. It is valid only
# if actually owned; it is not a grant or a substitute for sufficient balance.
POOL_COST_ITEMS = MappingProxyType({
    5030601: (38, 62), 5030301: (38, 62), 3200901: (38, 62),
    3000801: (5, 48), 4080101: (5, 48), 10002: (19,),
})
STANDARD_S = (1066, 1093, 1058, 1139, 1013, 1032, 1119, 1067, 1024,
              1127, 1071, 1072, 1070, 1199, 1111, 1094, 1138, 1081,
              1042, 1041, 1052, 1028, 1132, 1075, 1076, 1074, 1055,
              1049, 1158, 1060, 1061, 1150, 1015)
LIMITED_S = (1095, 1284, 1197, 1022, 1021, 1020, 1156, 1089, 1248,
             1133, 1034, 1012, 1085, 1073, 1211, 1047, 1083, 1044,
             1043, 1194, 1137, 1053, 1170, 1054, 1077, 1166)
# DrawItemCfg group A has 20 entries in the pinned client.
A_HEROES = (1048, 1038, 1099, 1019, 1080, 1027, 1050, 1037, 1011, 1184,
            1059, 1096, 1026, 1097, 1056, 1035, 1033, 1068, 1017, 1016)
B_HEROES = (1084, 1148)
SERVANT_3 = (2310001, 2320001, 2330001, 2340001, 2350001, 2390001)
SERVANT_S = (2510000, 2520000, 2530000, 2540000, 2550000, 2590000)
SERVANT_A = MappingProxyType({
    2510000: (2410001, 2410002), 2520000: (2420001, 2420002),
    2530000: (2430001, 2430002), 2540000: (2440001, 2440002),
    2550000: (2450001, 2450002), 2590000: (2490001, 2490002),
})
POLICY_DOCUMENT = {
    'version': POLICY,
    'pool_groups': dict(POOL_GROUP),
    'pool_cost_items': dict(POOL_COST_ITEMS),
    'standard_s': STANDARD_S, 'limited_s': LIMITED_S, 'a_heroes': A_HEROES,
    'b_heroes': B_HEROES, 'servant_3': SERVANT_3, 'servant_s': SERVANT_S,
    'servant_a': dict(SERVANT_A), 'ssr_base': 0.016,
    'hero_sr_base': 0.078, 'servant_sr_base': 0.1108,
    'pity': {'precision_90': [80, 90], 'other': [65, 70], 'sr': 10},
    'duplicate_hero_fragments': {'5': 30, '4': 18, '3': 10},
    'rebate': {'5': 100, '4': 20, '3': 10},
    'legacy': 'first-used pool ssr count anchors shared group; unknown sr and guarantee start with new policy',
    'history': 'per-group persistent index, latest page bounded to 100',
    'delivery': 'durable pending result and state notifications; same-lease ack confirms; new session recovers before a new draw',
    'recovery': 'requires original pool and draw count; rebase state notifications on current providers',
    'notifications': ['17023', '14007', '53003', '46011', '16011'],
}
POLICY_SHA256 = sha256(json.dumps(POLICY_DOCUMENT, sort_keys=True, separators=(',', ':'),
                                  ensure_ascii=True).encode('ascii')).hexdigest()


def history_key(group: str, sequence: int) -> str:
    if (group not in POOL_GROUP.values() or type(sequence) is not int
            or not 1 <= sequence <= 0xFFFFFFFFFFFFFFFF):
        raise ValueError("draw-history-key-invalid")
    return f"{group}:{sequence:020d}"


def history_page(history, counts: dict, group: str, *, before: int | None = None,
                 limit: int = HISTORY_PAGE_SIZE) -> list[dict]:
    """Read a bounded chronological page via exact indexed keys."""
    if (group not in POOL_GROUP.values() or type(counts) is not dict
            or type(limit) is not int or not 1 <= limit <= HISTORY_PAGE_SIZE):
        raise ValueError("draw-history-query-invalid")
    count = counts.get(group, 0)
    if type(count) is not int or not 0 <= count <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError("draw-history-count-invalid")
    if before is not None and (type(before) is not int or not 1 <= before <= count + 1):
        raise ValueError("draw-history-cursor-invalid")
    end = count if before is None else before - 1
    keys = [history_key(group, i) for i in range(max(1, end - limit + 1), end + 1)]
    rows = history.get_many(keys) if hasattr(history, "get_many") else [history.get(k) for k in keys]
    if any(type(row) is not dict for row in rows):
        raise ValueError("draw-history-entry-missing")
    return rows


def valid_cost(pool: object, count: object, cost: object, balance: object) -> bool:
    """Check the complete client-supplied cost against frozen configuration."""
    return (type(pool) is int and pool in POOL_COST_ITEMS
            and type(count) is int and count in (1, 10)
            and type(cost) is dict and set(cost) == {"id", "num"}
            and type(cost["id"]) is int and cost["id"] in POOL_COST_ITEMS[pool]
            and type(cost["num"]) is int and cost["num"] == count
            and type(balance) is int and balance >= count)


def ssr_probability(group: str, since: int) -> float:
    """Probability at the one-based position of the next draw."""
    if group not in POOL_GROUP.values() or type(since) is not int or since < 1:
        raise ValueError("draw-pity-invalid")
    soft, hard = (80, 90) if group == "hero_precision_90" else (65, 70)
    if since >= hard:
        return 1.0
    return 0.016 if since <= soft else 0.016 + (since - soft) * (0.984 / (hard - soft))


def sample(pool: int, up: int, state: dict, count: int, rng) -> tuple[list[dict], dict]:
    """Sample a new intent only; return fixed item/rarity rows and next pity.

    The caller owns balance checks, UID allocation, grants, SQL transaction and
    serialization. Never invoke this function for replay or reconstruction.
    """
    if (type(pool) is not int or pool not in POOL_GROUP or type(count) is not int
            or count not in (1, 10) or type(up) is not int
            or type(state) is not dict or set(state) != {"since_ssr", "since_sr", "up_guaranteed"}
            or any(type(state[k]) is not int or state[k] < 0 for k in ("since_ssr", "since_sr"))
            or type(state["up_guaranteed"]) is not bool):
        raise ValueError("draw-sample-invalid")
    group = POOL_GROUP[pool]
    weapon = group == "weapon_servant_70"
    if weapon and up not in SERVANT_S:
        raise ValueError("draw-up-invalid")
    # 4080101 is present in the captured provider with no selected UP. The
    # standard pool then samples its ordinary S candidates, as APC does.
    if not weapon and up not in (STANDARD_S + LIMITED_S) and not (
            group == "hero_standard_70" and up == 0):
        raise ValueError("draw-up-invalid")
    ssr, sr, guaranteed = state["since_ssr"], state["since_sr"], state["up_guaranteed"]
    rows = []
    for _ in range(count):
        ssr += 1
        sr += 1
        if rng.random() < ssr_probability(group, ssr):
            ssr = 0
            if weapon or group == "hero_precision_90":
                item = up
            elif group == "hero_precision_70":
                if guaranteed or rng.random() < 0.5:
                    item, guaranteed = up, False
                else:
                    item, guaranteed = rng.choice(tuple(x for x in LIMITED_S if x != up)), True
            else:
                item = up if up in STANDARD_S else rng.choice(STANDARD_S)
            rarity = 5
        elif sr >= 10 or rng.random() < (0.1108 if weapon else 0.078):
            sr = 0
            item = rng.choice(SERVANT_A[up] if weapon else A_HEROES)
            rarity = 4
        else:
            item = (rng.choice(B_HEROES) if not weapon and rng.random() < 0.06 / (0.06 + 0.846)
                    else rng.choice(SERVANT_3))
            rarity = 3
        rows.append({"id": item, "rarity": rarity, "rebate": {5: 100, 4: 20, 3: 10}[rarity]})
    return rows, {"since_ssr": ssr, "since_sr": sr, "up_guaranteed": guaranteed}


def replay(pool: int, up: int, state: dict, rows: list[dict]) -> dict:
    """Validate and apply already selected rows without consulting an RNG."""
    if (type(pool) is not int or pool not in POOL_GROUP or type(up) is not int
            or type(state) is not dict or set(state) != {"since_ssr", "since_sr", "up_guaranteed"}
            or any(type(state[k]) is not int or state[k] < 0 for k in ("since_ssr", "since_sr"))
            or type(state["up_guaranteed"]) is not bool
            or type(rows) is not list or len(rows) not in (1, 10)):
        raise ValueError("draw-replay-invalid")
    group = POOL_GROUP[pool]
    weapon = group == "weapon_servant_70"
    if (weapon and up not in SERVANT_S) or (not weapon and up not in STANDARD_S + LIMITED_S
            and not (group == "hero_standard_70" and up == 0)):
        raise ValueError("draw-up-invalid")
    ssr, sr, guaranteed = state["since_ssr"], state["since_sr"], state["up_guaranteed"]
    for row in rows:
        if (type(row) is not dict or set(row) != {"id", "rarity", "rebate"}
                or type(row["id"]) is not int or type(row["rarity"]) is not int
                or row["rarity"] not in (3, 4, 5) or type(row["rebate"]) is not int
                or row["rebate"] != {5: 100, 4: 20, 3: 10}[row["rarity"]]):
            raise ValueError("draw-result-invalid")
        item, rarity = row["id"], row["rarity"]
        ssr += 1
        sr += 1
        if rarity != 5 and ssr_probability(group, ssr) == 1:
            raise ValueError("draw-ssr-pity-violated")
        if rarity == 3 and sr >= 10:
            raise ValueError("draw-sr-pity-violated")
        if rarity == 5:
            if weapon or group == "hero_precision_90":
                allowed = (up,)
            elif group == "hero_precision_70":
                allowed = (up,) if guaranteed else (up,) + LIMITED_S
            else:
                allowed = (up,) if up in STANDARD_S else STANDARD_S
            if item not in allowed:
                raise ValueError("draw-result-invalid")
            if group == "hero_precision_70":
                guaranteed = item != up
            ssr = 0
        elif rarity == 4:
            if item not in (SERVANT_A[up] if weapon else A_HEROES):
                raise ValueError("draw-result-invalid")
            sr = 0
        elif item not in (SERVANT_3 if weapon else SERVANT_3 + B_HEROES):
            raise ValueError("draw-result-invalid")
    return {"since_ssr": ssr, "since_sr": sr, "up_guaranteed": guaranteed}


def settle(own: dict, values: dict, rows: list[dict], timestamp: int,
           servant_uids: list[int]) -> dict:
    """Derive deterministic acquisition effects for already selected results.

    This is a candidate operation. Its caller must atomically commit the
    returned effects with cost, pity, history, and prepared response frames.
    """
    from copy import deepcopy
    from v5_server.business.h07_hero_fragment_exchange import HERO_FRAGMENT_RULES
    from v5_server.business.h08_hero_choice import first_hero_acquisition
    from v5_server.business.h08_item_grants import grant_rewards

    if (type(own) is not dict or type(values) is not dict or type(rows) is not list
            or len(rows) not in (1, 10) or type(servant_uids) is not list
            or type(own.get("hero_info_list")) is not list):
        raise ValueError("draw-settlement-invalid")
    candidate = deepcopy(own)
    providers = deepcopy(values)
    updates, notes, rewards, result_items = {}, [], [], []
    for row in rows:
        if (type(row) is not dict or set(row) != {"id", "rarity", "rebate"}
                or type(row["id"]) is not int or type(row["rarity"]) is not int
                or row["rarity"] not in (3, 4, 5)
                or type(row["rebate"]) is not int
                or row["rebate"] != {3: 10, 4: 20, 5: 100}[row["rarity"]]):
            raise ValueError("draw-result-invalid")
        item_id = row["id"]
        eligible = ({5: STANDARD_S + LIMITED_S + SERVANT_S,
                     4: A_HEROES + tuple(x for pair in SERVANT_A.values() for x in pair),
                     3: B_HEROES + SERVANT_3}[row["rarity"]])
        if item_id not in eligible:
            raise ValueError("draw-result-invalid")
        if item_id in STANDARD_S + LIMITED_S + A_HEROES + B_HEROES:
            matches = [h for h in candidate["hero_info_list"]
                       if type(h) is dict and type(h.get("hero_base_info")) is dict
                       and h["hero_base_info"].get("id") == item_id]
            if len(matches) > 1 or (matches and (type(matches[0].get("unlock")) is not int
                                                or matches[0]["unlock"] not in (0, 1))):
                raise ValueError("draw-hero-state-invalid")
            if matches and matches[0]["unlock"] == 1:
                fragment = HERO_FRAGMENT_RULES[item_id][2]
                amount = {5: 30, 4: 18, 3: 10}[row["rarity"]]
                if type(fragment) is not int or fragment <= 0:
                    raise ValueError("draw-fragment-rule-invalid")
                rewards.append({"id": fragment, "num": amount})
                result_items.append({"id": fragment, "num": amount,
                                     "convert_from": {"id": item_id, "num": 1}})
            else:
                grant = first_hero_acquisition(candidate, providers, item_id, timestamp)
                candidate = grant.own
                updates.update(grant.provider_updates)
                providers.update(grant.provider_updates)
                notes.extend(grant.notifications)
                result_items.append({"id": item_id, "num": 1})
        elif item_id in SERVANT_3 + SERVANT_S + tuple(x for pair in SERVANT_A.values() for x in pair):
            rewards.append({"id": item_id, "num": 1})
            result_items.append({"id": item_id, "num": 1})
        else:
            raise ValueError("draw-result-invalid")
    rewards.append({"id": 36, "num": sum(row["rebate"] for row in rows)})
    grant = grant_rewards(candidate, providers, rewards, timestamp, servant_uids=servant_uids)
    updates.update(grant.provider_updates)
    notes.extend(grant.notifications)
    return {"own": grant.own, "provider_updates": updates,
            "wallet_rewards": grant.wallet_rewards, "wallet_sources": grant.wallet_sources,
            "notifications": notes, "items": result_items}


def project_draw(provider: dict, groups: dict, counts: dict, history, pending,
                 own: dict, values: dict, transaction: dict) -> dict:
    """Apply a fixed draw intent to detached state; never call an RNG here."""
    from copy import deepcopy
    if (type(provider) is not dict or type(provider.get("draw_info_list")) is not list
            or type(groups) is not dict or type(counts) is not dict or pending is not None
            or type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or transaction["kind"] != "draw_execute" or transaction["items"] != []):
        raise ValueError("draw-projection-invalid")
    pool, request = transaction["target_id"], transaction["request"]
    if (type(pool) is not int or pool not in POOL_GROUP or type(request) is not dict
            or set(request) != {"intent_id", "policy", "up", "cost", "rows", "servant_uids"}
            or type(request["intent_id"]) is not str or len(request["intent_id"]) != 32
            or any(c not in '0123456789abcdef' for c in request["intent_id"])
            or request["policy"] != POLICY or type(request["rows"]) is not list
            or len(request["rows"]) not in (1, 10)
            or not valid_cost(pool, len(request["rows"]), request["cost"], len(request["rows"]))
            or type(transaction["timestamp"]) is not int or not 1 <= transaction["timestamp"] <= 0xffffffff):
        raise ValueError("draw-intent-invalid")
    matches = [row for row in provider["draw_info_list"]
               if type(row) is dict and row.get("id") == pool]
    if (len(matches) != 1 or matches[0].get("up") != request["up"]
            or type(matches[0].get("ssr_draw_times")) is not int
            or matches[0]["ssr_draw_times"] < 0):
        raise ValueError("draw-provider-invalid")
    group = POOL_GROUP[pool]
    previous = groups.get(group)
    if previous is None:
        pity = {"since_ssr": matches[0]["ssr_draw_times"], "since_sr": 0,
                "up_guaranteed": False}
        baseline_pool = pool
    elif (type(previous) is dict and set(previous) ==
          {"since_ssr", "since_sr", "up_guaranteed", "legacy_baseline_pool"}):
        pity = {k: previous[k] for k in ("since_ssr", "since_sr", "up_guaranteed")}
        baseline_pool = previous["legacy_baseline_pool"]
        if type(baseline_pool) is not int or POOL_GROUP.get(baseline_pool) != group:
            raise ValueError("draw-baseline-invalid")
    else:
        raise ValueError("draw-group-invalid")
    next_pity = replay(pool, request["up"], pity, request["rows"])
    granted = settle(own, values, request["rows"], transaction["timestamp"],
                     request["servant_uids"])
    next_provider, next_groups, next_counts, next_history = deepcopy((provider, groups, counts, history))
    next_groups[group] = dict(next_pity, legacy_baseline_pool=baseline_pool)
    for row in next_provider["draw_info_list"]:
        if type(row) is dict and POOL_GROUP.get(row.get("id")) == group:
            row["ssr_draw_times"] = next_pity["since_ssr"]
    count = next_counts.get(group, 0)
    if type(count) is not int or not 0 <= count <= 0xffffffffffffffff - len(request["rows"]):
        raise ValueError("draw-history-count-invalid")
    for row in request["rows"]:
        count += 1
        key = history_key(group, count)
        if key in next_history:
            raise ValueError("draw-history-duplicate")
        next_history[key] = {"item": {"id": row["id"], "num": 1},
                             "draw_timestamp": transaction["timestamp"]}
    next_counts[group] = count
    return {"provider": next_provider, "groups": next_groups, "counts": next_counts,
            "history": next_history, "grant": granted, "cost": request["cost"],
            "pity": next_pity}
