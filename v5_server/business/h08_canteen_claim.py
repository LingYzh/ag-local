"""Canteen claims and dispatch; new wire IDs resolve against current provider rows.

Dispatch intents store canonical hero IDs. Existing intents replay unchanged.
Contextual RPC factories emit versioned V2 dispatch kinds; context-free
transaction/make_transaction helpers retain legacy kinds for old fixtures and
callers that cannot supply exact owned-form levels.
"""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json
import secrets
import random


PROVIDER_COMMAND = 58001
DEPENDENCY_PROVIDER_COMMANDS = (58169,)
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (58001, "canteen_task_claim")
TRANSACTION_KINDS = frozenset({"canteen_slot_unlock", "canteen_task_claim", "canteen_task_dispatch", "canteen_task_dispatch_v2", "canteen_task_cancel", "canteen_task_batch_dispatch", "canteen_task_batch_dispatch_v2", "canteen_task_refresh", "canteen_group_meal", "canteen_single_meal", "canteen_recovery", "rhythm_game_settlement"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = False
NOTIFY_PROVIDER = False
RENDER_LAST = True
USE_ITEM_GRANT_NOTIFICATIONS = True
CUSTOM_INVENTORY_NOTIFICATIONS = True

_COMMAND = 58018
_REQUEST_MESSAGE = "p58_pb.cs_58018"
_RESPONSE_MESSAGE = "p58_pb.sc_58019"
_UINT32_MAX = 0xFFFFFFFF
_EXPECTED_RULES_SHA256 = "148255d54851aef202366d592be9b491469b808888911b87a9f9a98ea74c3573"

RPC_SPECS = {
    58024: ("canteen_slot_unlock", "p58_pb.cs_58024", "p58_pb.sc_58025", {"pos"}, set()),
    58012: ("canteen_task_refresh", "p58_pb.cs_58012", "p58_pb.sc_58013", {"architecture_id", "pos"}, set()),
    58138: ("canteen_group_meal", "p58_pb.cs_58138", "p58_pb.sc_58139", {"type", "hero_id"}, set()),
    58154: ("rhythm_game_settlement", "p58_pb.cs_58154", "p58_pb.sc_58155", {"stage_id", "percentage_complete", "hero_id"}, set()),
    58100: ("canteen_task_batch_dispatch_v2", "p58_pb.cs_58100", "p58_pb.sc_58101",
            {"architecture_id", "entrust_list"}, {"entrust_list"}),
    58102: ("canteen_task_dispatch_v2", "p58_pb.cs_58102", "p58_pb.sc_58103",
            {"architecture_id", "pos", "hero_list", "duration"}, {"hero_list"}),
    _COMMAND: (
        "canteen_task_claim", _REQUEST_MESSAGE, _RESPONSE_MESSAGE,
        {"architecture_id", "pos"}, {"pos"},
    ),
}


def _fail(code: str) -> None:
    raise ValueError(code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and 0 <= value <= _UINT32_MAX
            and (not positive or value > 0))


from v5_server.business.h08_canteen_claim_rules import (
    RULES_DOCUMENT as _CLAIM_RULES_DOCUMENT, RULES_SHA256 as CLAIM_RULES_SHA256,
)
from v5_server.business.h08_canteen_dispatch_rules import POLICY, POLICY_SHA256, SKILL_TYPES

RULES_DOCUMENT = deepcopy(_CLAIM_RULES_DOCUMENT)
RULES_DOCUMENT["dispatch_policy"] = deepcopy(POLICY)
RULES_DOCUMENT['archive_ownership'] = {
    'policy': 'fixed home display form may dispatch or receive a single meal when the same archive has an actually owned unlocked private=0 form; no acquisition or hero-row rewrite',
    'evidence': 'fixed ArchiveHeroCfg, BackHomeHeroCfg and HeroCfg; same archive identity as human canteen staffing',
    'upstream_meal': 'frozen APC account_db.feed_dorm_hero resolves selected form to archive; existing actual-owned form semantics preserved',
}
RULES_DOCUMENT['single_meal_policy'] = {
    'policy': 'fixed HeroInteractView type2, owned matching archive only; fatigue at most 120, one daily, +20; fresh group ignores locked unowned archive rows; 120 to 140 per user observation 2026-11-10',
    'fresh_clock': 'when seed clock is zero use bound 58001 creation timestamp; no synthetic login or daily claim',
    'hero_interact_view_sha256': '19f040d6579ae3f4bc23899e2e72fdd76254391590636efb0ee5b209dedbfc9b',
    'dorm_action_sha256': '3b0fc610dcb033ac01a77a1f5359fa3b54bba36335d686d18e9e511eb0cb3f51',
    'game_setting_sha256': '42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81',
}
RULES_DOCUMENT['natural_recovery_policy'] = {
    'source': 'frozen APC account_db.py sha256 d722a54d142113fc2cdfb4d94b0b1d4ab18c9e56285c268a0ada9a07975b6809 and pinned GameSetting',
    'adoption': 'first actual game observation adopts current value and timestamp; never backfill old history',
    'rates': 'per 600 seconds: no room 25%, public/idol 100%, private level 100..150%, active job/entrust 0%; entrust resumes at its validated due time',
    'partial_legacy': 'observe only owned archives with an existing valid home row; missing archives remain unchanged',
    'clock': 'integer fractional carry, cap 120 without reducing higher existing fatigue, no backwards accrual',
    'boundary': 'settle old assignment before accepted occupancy or fatigue mutation in same atomic request',
}
from v5_server.business.h09_dorm_skill_effects import RULES_SHA256 as _RECOVERY_SKILL_RULES_SHA256
RULES_DOCUMENT['native_recovery_skills'] = {
    'rules_sha256': _RECOVERY_SKILL_RULES_SHA256, 'version': 2, 'denominator': 6000000,
    'migration': 'settle v1 at old base to boundary, carry times100; no retroactive skill bonus',
    'level_boundary_commands': [14014, 14120, 30018],
}
RULES_DOCUMENT['dispatch_skill_policy_v2'] = {
    'version': 2, 'native_skill_rules_sha256': _RECOVERY_SKILL_RULES_SHA256,
    'dispatch_kinds': ['canteen_task_dispatch_v2', 'canteen_task_batch_dispatch_v2'],
    'generation': ['architecture_id', 'pos', 'task_id', 'tags', 'start_time', 'duration', 'hero_list'],
    'snapshot_room_type': 1,
    'cost': 'base-floor(base*min(100,sum(active selected type10 percent))/100); divide exact total evenly across 1..3 members',
    'reserve': 'upfront actual per-member fatigue amount; cancellation refunds exactly the recorded amount; completion adds no recovery',
    'success': 'snapshot active exact-form type8 bonus and clamped base+tags+bonus percent at dispatch; later levels do not alter chance',
    'identity': 'exact selected permanent form own level only; unowned/locked exact form level zero; incomplete own level fails closed',
    'legacy': 'old dispatch kinds keep fixed120 cost, old qualification and old cancellation semantics',
}
RULES_DOCUMENT["slot_unlock"] = {'room': 4, 'slots': [1, 2, 3, 4], 'conditions': [0, 81003, 81005, 0], 'minimum_private_rooms': [0, 3, 5, 0], 'initial_tasks': [1, 20001, 30001, 20003], 'existing': 'return the existing row including its progress'}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=True).encode("ascii")).hexdigest()
if RULES_SHA256 != _EXPECTED_RULES_SHA256:
    raise RuntimeError("canteen-combined-rules-hash-mismatch")


def _canonical_request(request: object) -> tuple[int, list[int]] | None:
    if type(request) is not dict or set(request) != {"architecture_id", "pos"}:
        return None
    architecture_id = request.get("architecture_id")
    positions = request.get("pos")
    if (not _uint(architecture_id, positive=True) or type(positions) is not list
            or not 1 <= len(positions) <= 4
            or any(not _uint(pos, positive=True) for pos in positions)
            or len(set(positions)) != len(positions)):
        return None
    return architecture_id, list(positions)


def _transaction(command: object, request: object, now: object,
                 seeds: list[int]) -> dict | None:
    parsed = _canonical_request(request)
    if command != _COMMAND or parsed is None or not _uint(now, positive=True):
        return None
    architecture_id, positions = parsed
    if len(seeds) != len(positions) or any(not _uint(seed) for seed in seeds):
        return None
    return {
        "kind": "canteen_task_claim",
        "target_id": architecture_id,
        "items": [],
        "timestamp": now,
        "request": {
            "architecture_id": architecture_id,
            "claims": [{"pos": pos, "seed": seed}
                       for pos, seed in zip(positions, seeds, strict=True)],
        },
    }


def make_transaction(command: object, request: object, now: object) -> dict | None:
    parsed = _canonical_request(request)
    if parsed is None:
        return None
    return _transaction(command, request, now,
                        [secrets.randbits(32) for _ in parsed[1]])


def _values_from_plan(plan: object) -> dict:
    seed = getattr(plan, "_seed", None)
    records = seed.get("records") if type(seed) is dict else None
    if type(records) is not list:
        _fail("canteen-seed-unavailable")
    result = {}
    for row in records:
        if type(row) is dict and type(row.get("command")) is int:
            result[row["command"]] = row.get("values")
    from v5_server.business.h07_account_snapshot import FRESH_POLICY_V10, configured_fresh_policy
    if configured_fresh_policy(seed) is FRESH_POLICY_V10:
        result[0] = {'fresh_policy_version': 10}
    return result


def _provider_from_values(values: object) -> tuple[dict, dict, dict]:
    if type(values) is not dict:
        _fail("canteen-values-invalid")
    provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict or type(provider.get("canteens")) is not list:
        _fail("canteen-provider-unavailable")
    return provider, values.get(17009) if type(values.get(17009)) is dict else {}, values


def _canteen_rows(provider: dict, architecture_id: int) -> tuple[dict, list, dict, dict]:
    matches = [row for row in provider["canteens"]
               if type(row) is dict and row.get("id") == architecture_id]
    if len(matches) != 1:
        _fail("canteen-architecture-not-owned")
    canteen = matches[0]
    entrust = canteen.get("entrust", [])
    backhome = provider.get("backhome_hero")
    if type(entrust) is not list or type(backhome) is not list:
        _fail("canteen-state-unavailable")
    tasks = {}
    for row in entrust:
        pos = row.get("pos") if type(row) is dict else None
        if not _uint(pos, positive=True) or pos in tasks:
            _fail("canteen-task-state-invalid")
        tasks[pos] = row
    heroes = {}
    archives = {}
    for row in backhome:
        if type(row) is not dict:
            _fail("canteen-hero-state-invalid")
        hero_id, archive_id, fatigue = row.get("hero_id"), row.get("archives_id"), row.get("fatigue")
        if (not _uint(hero_id, positive=True) or not _uint(archive_id, positive=True)
                or not _uint(fatigue) or hero_id in heroes or archive_id in archives):
            _fail("canteen-hero-state-invalid")
        heroes[hero_id] = row
        archives[archive_id] = row
    return canteen, entrust, tasks, heroes


def _task_config(task_id: object) -> dict:
    if not _uint(task_id, positive=True):
        _fail("canteen-task-id-invalid")
    config = RULES_DOCUMENT["tasks"].get(str(task_id))
    if type(config) is not dict or config.get("id") != task_id:
        _fail("canteen-task-unsupported")
    return config


def _validate_tags(config: dict, raw_tags: object) -> list[tuple[int, int]]:
    if type(raw_tags) is not list:
        _fail("canteen-task-tags-invalid")
    groups = config.get("tag_list")
    limits = config.get("tag_max")
    if (type(groups) is not list or type(limits) is not list or len(groups) != len(limits)
            or any(type(limit) is not list or len(limit) != 2
                   or any(not _uint(item) for item in limit) for limit in limits)):
        _fail("canteen-task-tag-rules-invalid")
    counts = [0] * len(groups)
    result = []
    for tag_row in raw_tags:
        if type(tag_row) is not dict or set(tag_row) != {"type", "tag"}:
            _fail("canteen-task-tags-invalid")
        tag_type, tag_value = tag_row["type"], tag_row["tag"]
        if (not _uint(tag_type, positive=True) or not _uint(tag_value)
                or tag_type not in (1, 2, 3, 4)):
            _fail("canteen-task-tags-invalid")
        pair = [tag_type, tag_value]
        candidates = [index for index, group in enumerate(groups)
                      if type(group) is list and pair in group
                      and counts[index] < limits[index][1]]
        if not candidates:
            _fail("canteen-task-tag-not-configured")
        counts[candidates[0]] += 1
        result.append((tag_type, tag_value))
    return result


def _hero_tag(hero_id: int, tag_type: int) -> int:
    hero = RULES_DOCUMENT["heroes"].get(str(hero_id))
    if type(hero) is not dict:
        _fail("canteen-hero-config-unsupported")
    field = {
        1: "range_type",
        2: "race",
        3: "attack_attribute_1",
        4: "mechanism_type_1",
    }[tag_type]
    value = hero.get(field)
    if not _uint(value):
        _fail("canteen-hero-tag-config-invalid")
    return value


def _skill_bonus(hero_ids: list[int], *, active_records: object = None) -> int:
    skills = RULES_DOCUMENT["special_skills"]
    bonus = 0
    if active_records is not None:
        from v5_server.business import h09_dorm_skill_effects as native
        if type(active_records) is not list or len(active_records) > 6:
            _fail("canteen-active-skills-invalid")
        seen = set()
        for record in active_records:
            if (type(record) not in (list, tuple) or len(record) != 2
                    or type(record[0]) is not int or record[0] not in hero_ids
                    or not _uint(record[1], positive=True)
                    or tuple(record) in seen):
                _fail("canteen-active-skills-invalid")
            seen.add(tuple(record))
            skill_id = record[1]
            skill = native.DATA["skills"].get(skill_id)
            if type(skill) is not dict:
                _fail("canteen-active-skills-invalid")
            skill_type = skill.get("type")
            if skill_type == 7:
                _fail("canteen-fatigue-skill-unsupported")
            if skill_type == 9:
                _fail("canteen-reward-skill-unsupported")
            if skill_type == 8:
                if (skill_id != 134 or skill.get("condition") != [3]
                        or skill.get("param") != [20]):
                    _fail("canteen-success-skill-unsupported")
                bonus += 20
        return bonus
    for hero_id in hero_ids:
        hero = RULES_DOCUMENT["heroes"].get(str(hero_id))
        if type(hero) is not dict or type(hero.get("dorm_skill_ids")) is not list:
            _fail("canteen-hero-skills-unavailable")
        for skill_id in hero["dorm_skill_ids"]:
            skill = skills.get(str(skill_id))
            if type(skill) is not dict:
                continue
            skill_type = skill.get("type")
            if skill_type == 9:
                _fail("canteen-reward-skill-unsupported")
            if skill_type == 8:
                if (skill_id != 134 or skill.get("condition") != [3]
                        or skill.get("param") != [20]):
                    _fail("canteen-success-skill-unsupported")
                bonus += 20
    return bonus


def success_percent(task_id: int, tag_rows: object, hero_ids: list[int], *,
                    active_records: object = None) -> int:
    config = _task_config(task_id)
    tags = _validate_tags(config, tag_rows)
    if type(hero_ids) is not list or not hero_ids:
        _fail("canteen-task-heroes-unavailable")
    bonus = _skill_bonus(hero_ids, active_records=active_records)
    if not tags:
        return 0
    matched = sum(
        _hero_tag(hero_id, tag_type) == tag_value
        for tag_type, tag_value in tags
        for hero_id in hero_ids
    )
    score = config["base_success"] + config["tag_success"] * matched + bonus
    return min(100, max(0, score))


def extra_draw(seed: int, architecture_id: int, pos: int, task_id: int) -> int:
    if not all(_uint(value, positive=True) for value in (architecture_id, pos, task_id)) or not _uint(seed):
        _fail("canteen-rng-input-invalid")
    token = f"canteen-extra-v1:{seed}:{architecture_id}:{pos}:{task_id}".encode("ascii")
    return int.from_bytes(sha256(token).digest()[:8], "big") % 100


def _wallet_snapshot(values: dict) -> dict[int, int]:
    provider = values.get(PROVIDER_COMMAND)
    materials = values.get(17009)
    ingredients_rows = provider.get("ingredients") if type(provider) is dict else None
    normal_rows = materials.get("material_list") if type(materials) is dict else None
    if type(ingredients_rows) is not list or type(normal_rows) is not list:
        _fail("canteen-wallet-unavailable")
    wallet = {}
    for rows, field in ((ingredients_rows, "id"), (normal_rows, "id")):
        for row in rows:
            if type(row) is not dict:
                _fail("canteen-wallet-invalid")
            item_id, amount = row.get(field), row.get("num")
            if (not _uint(item_id, positive=True)
                    or not _uint(amount) or item_id in wallet):
                _fail("canteen-wallet-invalid")
            wallet[item_id] = amount
    return wallet


def _reward_for(config: dict, duration: int, extra: bool) -> list[dict]:
    tier = next((row for row in config.get("time", [])
                 if type(row) is list and len(row) == 2 and row[0] == duration), None)
    if tier is None or not _uint(tier[1], positive=True):
        _fail("canteen-duration-unsupported")
    result = []
    seen = set()
    for entry in config.get("reward_list", []):
        if (type(entry) is not list or len(entry) != 2
                or not _uint(entry[0], positive=True) or not _uint(entry[1], positive=True)
                or entry[0] in seen
                or not (51000 <= entry[0] <= 51099 or entry[0] == 41701)):
            _fail("canteen-config-reward-invalid")
        seen.add(entry[0])
        amount = entry[1] * tier[1] // 100
        if extra:
            pct = RULES_DOCUMENT["game_setting"]["canteen_task_success_percent"]
            amount = amount * (100 + pct) // 100
        if not _uint(amount, positive=True):
            _fail("canteen-reward-overflow")
        result.append({"id": entry[0], "num": amount})
    if not result:
        _fail("canteen-config-reward-empty")
    return result


def _validate_assignment(provider: dict, architecture_id: int, pos: int,
                         now: int) -> tuple[dict, dict, dict, dict]:
    canteen, _entrust, tasks, heroes = _canteen_rows(provider, architecture_id)
    row = tasks.get(pos)
    if row is None:
        _fail("canteen-position-invalid")
    task_id = row.get("id")
    config = _task_config(task_id)
    if row.get("pos") != pos:
        _fail("canteen-position-invalid")
    start_time, duration = row.get("start_time"), row.get("duration")
    hero_ids = row.get("hero_list")
    if (not _uint(start_time) or start_time == 0 or type(hero_ids) is not list
            or not hero_ids):
        _fail("canteen-task-not-assigned")
    if (not _uint(duration, positive=True)
            or not any(type(tier) is list and len(tier) == 2 and tier[0] == duration
                       for tier in config.get("time", []))):
        _fail("canteen-duration-unsupported")
    deadline = start_time + duration * 60
    if deadline > _UINT32_MAX:
        _fail("canteen-deadline-overflow")
    if now < deadline:
        _fail("canteen-task-not-due")
    num_max = row.get("num_max")
    if (type(num_max) is not int or num_max != 3 or not 1 <= len(hero_ids) <= num_max
            or any(not _uint(hero_id, positive=True) for hero_id in hero_ids)
            or len(set(hero_ids)) != len(hero_ids)):
        _fail("canteen-task-assignment-invalid")
    if any(hero_id not in heroes for hero_id in hero_ids):
        _fail("canteen-task-hero-unavailable")
    tags = _validate_tags(config, row.get("tags"))
    if tags and type(row.get("tags")) is not list:
        _fail("canteen-task-tags-invalid")
    # A hero cannot be attached to two simultaneously active task positions.
    for other_pos, other in tasks.items():
        if other_pos == pos or type(other) is not dict:
            continue
        other_start = other.get("start_time")
        other_heroes = other.get("hero_list")
        if (_uint(other_start) and other_start > 0 and type(other_heroes) is list
                and any(hero_id in other_heroes for hero_id in hero_ids)):
            _fail("canteen-task-hero-overlap")
    for hero_id in hero_ids:
        static = RULES_DOCUMENT["heroes"].get(str(hero_id))
        if type(static) is not dict:
            _fail("canteen-hero-config-unsupported")
    return row, config, heroes, {"hero_ids": list(hero_ids), "tags": tags}


def _prepare(provider: dict, architecture_id: int, positions: list[int], now: int, *,
             skill_snapshots_by_pos: object = None) -> list[dict]:
    if not _uint(architecture_id, positive=True) or not _uint(now, positive=True):
        _fail("canteen-request-invalid")
    if type(positions) is not list or not 1 <= len(positions) <= 4:
        _fail("canteen-position-list-invalid")
    if (any(not _uint(pos, positive=True) for pos in positions)
            or len(set(positions)) != len(positions)):
        _fail("canteen-position-list-invalid")
    if skill_snapshots_by_pos is not None and type(skill_snapshots_by_pos) is not dict:
        _fail("canteen-active-skills-invalid")
    prepared = []
    for pos in positions:
        row, config, heroes, assignment = _validate_assignment(
            provider, architecture_id, pos, now,
        )
        hero_ids = assignment["hero_ids"]
        snapshot = (skill_snapshots_by_pos or {}).get(pos)
        if snapshot is None:
            chance = success_percent(row["id"], row.get("tags"), hero_ids)
        else:
            if (type(snapshot) is not dict
                    or set(snapshot) != {"active_records", "success_percent"}
                    or not _uint(snapshot.get("success_percent"))
                    or snapshot["success_percent"] > 100):
                _fail("canteen-active-skills-invalid")
            chance = success_percent(row["id"], row.get("tags"), hero_ids,
                                    active_records=snapshot["active_records"])
            if chance != snapshot["success_percent"]:
                _fail("canteen-skill-snapshot-invalid")
        for hero_id in hero_ids:
            hero_row = heroes[hero_id]
            if not _uint(hero_row.get("archives_id"), positive=True) or not _uint(hero_row.get("fatigue")):
                _fail("canteen-fatigue-state-invalid")
        prepared.append({"pos": pos, "row": row, "config": config,
                         "hero_ids": hero_ids, "chance": chance})
    return prepared


def _simulate(transaction: dict, values: dict, *,
              skill_snapshots_by_pos: object = None) -> tuple[dict, list[dict], list[tuple[int, str, dict]], dict]:
    validate_intent(transaction)
    architecture_id = transaction["request"]["architecture_id"]
    claims = transaction["request"]["claims"]
    positions = [claim["pos"] for claim in claims]
    now = transaction["timestamp"]
    provider, _materials, values = _provider_from_values(values)
    prepared = _prepare(provider, architecture_id, positions, now,
                        skill_snapshots_by_pos=skill_snapshots_by_pos)
    by_pos = {claim["pos"]: claim["seed"] for claim in claims}
    wallet = _wallet_snapshot(values)
    running = dict(wallet)
    outcome_by_pos = {}
    reset_by_pos = {}
    notes = []
    for item in prepared:
        pos, row, config, chance = item["pos"], item["row"], item["config"], item["chance"]
        seed = by_pos[pos]
        extra = int(extra_draw(seed, architecture_id, pos, row["id"]) < chance)
        reward_list = _reward_for(config, row["duration"], bool(extra))
        for reward in reward_list:
            item_id, amount = reward["id"], reward["num"]
            after = running.get(item_id, 0) + amount
            if after > _UINT32_MAX:
                _fail("canteen-inventory-cap")
            running[item_id] = after
        ingredient_rows = [
            {"id": item_id, "num": running[item_id]}
            for item_id in sorted((r["id"] for r in reward_list if 51000 <= r["id"] <= 51099), reverse=True)
        ]
        normal_rows = [
            {"id": item_id, "num": running[item_id]}
            for item_id in sorted(r["id"] for r in reward_list if r["id"] == 41701)
        ]
        push = {}
        if ingredient_rows:
            push["back_home_list"] = ingredient_rows
        if normal_rows:
            push["normal_items"] = normal_rows
        notes.append((17023, "p17_pb.sc_17023", push))
        reset = deepcopy(row)
        reset["hero_list"] = []
        reset["start_time"] = 0
        reset_by_pos[pos] = reset
        outcome_by_pos[pos] = {
            "extra_reward": extra,
            "reward_list": reward_list,
            "chance": chance,
            "draw": extra_draw(seed, architecture_id, pos, row["id"]),
            "reset": reset,
        }

    fatigue_by_archive = {}
    _canteen, _entrust, _tasks, hero_rows = _canteen_rows(provider, architecture_id)
    for item in prepared:
        for hero_id in item["hero_ids"]:
            hero = hero_rows[hero_id]
            archive_id = hero["archives_id"]
            fatigue_by_archive[archive_id] = hero["fatigue"]
    fatigue_list = [{"archives_id": archive_id, "fatigue": fatigue_by_archive[archive_id]}
                    for archive_id in sorted(fatigue_by_archive)]
    reverse_positions = list(reversed(positions))
    response = {
        "result": 0,
        "extra_reward": [
            {"extra_reward": outcome_by_pos[pos]["extra_reward"], "pos": pos,
             "reward_list": deepcopy(outcome_by_pos[pos]["reward_list"])}
            for pos in reverse_positions
        ],
        "entrust": [deepcopy(outcome_by_pos[pos]["reset"]) for pos in reverse_positions],
        "fatigue_list": fatigue_list,
    }
    return response, [outcome_by_pos[pos] for pos in positions], notes, reset_by_pos


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    parsed = _canonical_request(request)
    if command != _COMMAND or parsed is None or not _uint(now, positive=True):
        return None
    architecture_id, positions = parsed
    try:
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        _prepare(provider, architecture_id, positions, now)
    except (ValueError, TypeError, KeyError):
        return None
    return _transaction(command, request, now,
                        [secrets.randbits(32) for _ in positions])


def make_transaction_for_plan(command: object, request: object, now: object,
                              plan: object, settings: object) -> dict | None:
    parsed = _canonical_request(request)
    if command != _COMMAND or parsed is None or not _uint(now, positive=True):
        return None
    architecture_id, positions = parsed
    try:
        if type(settings) is not dict:
            return None
        values = _values_from_plan(plan)
        _day, _days, balances, sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        overlays = {}
        plan._role_projection(
            now, settings, balances, sources,
            provider_overlays=overlays, provider_commands={PROVIDER_COMMAND},
        )
        provider = overlays.get(PROVIDER_COMMAND, values.get(PROVIDER_COMMAND))
        _prepare(provider, architecture_id, positions, now)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    return _transaction(command, request, now,
                        [secrets.randbits(32) for _ in positions])


def validate_intent(transaction: object) -> None:
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("canteen-intent-invalid")
    request = transaction.get("request")
    if type(request) is not dict or set(request) != {"architecture_id", "claims"}:
        _fail("canteen-intent-invalid")
    architecture_id, claims = request.get("architecture_id"), request.get("claims")
    if (not _uint(architecture_id, positive=True) or architecture_id != transaction["target_id"]
            or type(claims) is not list or not 1 <= len(claims) <= 4):
        _fail("canteen-intent-invalid")
    positions = []
    for claim in claims:
        if (type(claim) is not dict or set(claim) != {"pos", "seed"}
                or not _uint(claim.get("pos"), positive=True)
                or claim.get("pos") > 4 or not _uint(claim.get("seed"))):
            _fail("canteen-intent-invalid")
        positions.append(claim["pos"])
    if len(set(positions)) != len(positions):
        _fail("canteen-intent-invalid")


validate_transaction = validate_intent


def validate_response(command: object, request: object, response: object) -> bool:
    if command != _COMMAND or type(response) is not dict:
        return False
    if response.get("result") != 0:
        return False
    if set(response) != {"result", "extra_reward", "entrust", "fatigue_list"}:
        return False
    parsed = _canonical_request(request)
    if parsed is None:
        return False
    positions = parsed[1]
    extras, entrust, fatigue = response["extra_reward"], response["entrust"], response["fatigue_list"]
    if type(extras) is not list or type(entrust) is not list or type(fatigue) is not list:
        return False
    if len(extras) != len(positions) or len(entrust) != len(positions):
        return False
    try:
        if {row["pos"] for row in extras} != set(positions):
            return False
        if {row["pos"] for row in entrust} != set(positions):
            return False
        if any(type(row) is not dict or set(row) != {"extra_reward", "pos", "reward_list"}
               or row["extra_reward"] not in (0, 1)
               or not _uint(row["pos"], positive=True)
               or type(row["reward_list"]) is not list for row in extras):
            return False
        if any(type(row) is not dict or row.get("start_time") != 0
               or row.get("hero_list") != [] or row.get("pos") not in positions
               for row in entrust):
            return False
        if any(type(row) is not dict or set(row) != {"archives_id", "fatigue"}
               or not _uint(row["archives_id"], positive=True) or not _uint(row["fatigue"])
               for row in fatigue):
            return False
        if len({row["archives_id"] for row in fatigue}) != len(fatigue):
            return False
        return True
    except (KeyError, TypeError):
        return False


def failure_response(command: object, request: object, result: object) -> dict:
    if command == 58154:
        from . import h09_rhythm_game
        return h09_rhythm_game.failure_response(command, request, result)
    if command != _COMMAND or not _uint(result):
        return {"result": 2}
    return {"result": result}


def allowed_targets(values: object) -> dict[str, set[int]]:
    result = set()
    if type(values) is dict:
        provider = values.get(PROVIDER_COMMAND)
        if type(provider) is dict and type(provider.get("canteens")) is list:
            result = {row["id"] for row in provider["canteens"]
                      if type(row) is dict and _uint(row.get("id"), positive=True)}
    return {"canteen_task_claim": result}


class Projector:
    """Replay claims as a 58001.canteens[].entrust-only field overlay."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._reset_by_room_pos: dict[tuple[int, int], dict] = {}
        self._response = {"result": 0}
        self._notifications: list[tuple[int, str, dict]] = []

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        response, _outcomes, notifications, resets = _simulate(transaction, values)
        trial = deepcopy(self)
        architecture_id = transaction["request"]["architecture_id"]
        trial._reset_by_room_pos.update({
            (architecture_id, pos): row for pos, row in resets.items()
        })
        trial._response = response
        trial._notifications = notifications
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object, *,
              skill_snapshots_by_pos: object = None) -> list[dict]:
        validate_intent(transaction)
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("canteen-inventory-invalid")
        response, outcomes, notifications, resets = _simulate(
            transaction, values, skill_snapshots_by_pos=skill_snapshots_by_pos,
        )
        trial_balances = dict(balances)
        initial_balances = dict(balances)
        trial_sources = dict(sources)
        provider_wallet = _wallet_snapshot(values)
        total_rewards = []
        for outcome in outcomes:
            for reward in outcome["reward_list"]:
                item_id, amount = reward["id"], reward["num"]
                source = 58001 if 51000 <= item_id <= 51099 else 17009
                if item_id in trial_sources and trial_sources[item_id] != source:
                    _fail("canteen-inventory-namespace-conflict")
                if item_id in initial_balances and item_id in provider_wallet:
                    if initial_balances[item_id] != provider_wallet[item_id]:
                        _fail("canteen-wallet-projection-mismatch")
                current = trial_balances.get(item_id, provider_wallet.get(item_id, 0))
                if not _uint(current) or current > _UINT32_MAX - amount:
                    _fail("canteen-inventory-cap")
                trial_balances[item_id] = current + amount
                trial_sources[item_id] = source
                total_rewards.append({"id": item_id, "num": amount})
        # Publish candidate wallet and reset state only after every item passes.
        balances.clear()
        balances.update(trial_balances)
        sources.clear()
        sources.update(trial_sources)
        architecture_id = transaction["request"]["architecture_id"]
        self._reset_by_room_pos.update({
            (architecture_id, pos): row for pos, row in resets.items()
        })
        self._response = response
        self._notifications = notifications
        return total_rewards

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            _fail("canteen-render-values-invalid")
        if not self._reset_by_room_pos:
            return values
        provider = values.get(PROVIDER_COMMAND)
        if provider is None:
            provider = self._provider
        if type(provider) is not dict or type(provider.get("canteens")) is not list:
            _fail("canteen-render-provider-invalid")
        candidate = deepcopy(provider) if detached else dict(provider)
        source_rows = candidate["canteens"]
        rows = list(source_rows) if not detached else source_rows
        by_arch = {}
        for index, row in enumerate(rows):
            if type(row) is not dict or not _uint(row.get("id"), positive=True) or row["id"] in by_arch:
                _fail("canteen-render-state-invalid")
            by_arch[row["id"]] = index
        if not set(arch for arch, _pos in self._reset_by_room_pos) <= set(by_arch):
            _fail("canteen-render-canteen-disappeared")
        for architecture_id in sorted({arch for arch, _pos in self._reset_by_room_pos}):
            index = by_arch[architecture_id]
            source_canteen = rows[index]
            canteen = deepcopy(source_canteen) if detached else dict(source_canteen)
            entrust = canteen.get("entrust", [])
            if type(entrust) is not list:
                _fail("canteen-render-entrust-invalid")
            new_entrust = list(entrust)
            by_pos = {}
            for task_index, task in enumerate(new_entrust):
                pos = task.get("pos") if type(task) is dict else None
                if not _uint(pos, positive=True) or pos in by_pos:
                    _fail("canteen-render-entrust-invalid")
                by_pos[pos] = task_index
            patches = {pos: row for (arch, pos), row in self._reset_by_room_pos.items()
                       if arch == architecture_id}
            missing = set(patches) - by_pos.keys()
            if missing:
                seeded = next(c for c in self._provider["canteens"] if c["id"] == architecture_id)
                if missing.intersection(r["pos"] for r in seeded.get("entrust", [])) or not missing <= {1, 2, 3, 4}:
                    _fail("canteen-render-task-disappeared")
            for pos, reset in patches.items():
                if pos in by_pos:
                    new_entrust[by_pos[pos]] = deepcopy(reset)
                else:
                    new_entrust.append(deepcopy(reset))
            canteen["entrust"] = new_entrust
            rows[index] = canteen
        candidate["canteens"] = rows
        values[PROVIDER_COMMAND] = candidate
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)


def __getattr__(name: str):
    if name == "USE_ITEM_GRANT_NOTIFICATIONS":
        return USE_ITEM_GRANT_NOTIFICATIONS
    raise AttributeError(name)


__all__ = [
    "CUSTOM_INVENTORY_NOTIFICATIONS", "DEPENDENCY_PROVIDER_COMMANDS",
    "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT", "NOTIFY_PROVIDER",
    "PROVIDER_COMMAND", "RENDER_LAST", "REPLAY_KEY", "RESULT_ONLY_RESPONSE",
    "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256", "TRANSACTION_KINDS",
    "USE_ITEM_GRANT_NOTIFICATIONS", "Projector", "allowed_targets",
    "extra_draw", "failure_response", "make_transaction",
    "make_transaction_for_plan", "make_transaction_from_seed",
    "success_percent", "validate_intent", "validate_response",
    "validate_transaction",
]





# Dispatch and cancellation share the claim projector and its field ownership.
import sys as _sys
from v5_server.business import h08_dorm_preferences as occupancy
from v5_server.business.h07_gear_rpc import preview_values_with_balances
_claim = _sys.modules[__name__]
_claim_validate_intent = validate_intent
_claim_validate_response = validate_response
_claim_factory_for_plan = make_transaction_for_plan
_claim_factory_from_seed = make_transaction_from_seed
_claim_factory = make_transaction
_claim_allowed_targets = allowed_targets

# Explicit local compatibility policies; neither is an asserted official RNG
# or reset producer. The seed and policy version are persisted with refreshes.
_REFRESH_POLICY = 1
_DAY_OFFSET = 3 * 60 * 60

def _clock(values):
    clock = values.get(10503) if type(values) is dict else None
    timestamp = clock.get("timestamp") if type(clock) is dict else None
    if not _uint(timestamp, positive=True) and type(values) is dict and values.get(0) == {'fresh_policy_version': 10}:
        home = values.get(58001)
        timestamp = home.get('last_fatigue_update_time') if type(home) is dict else None
    return timestamp if _uint(timestamp, positive=True) else None

def _daily_provider_valid(provider):
    if (type(provider) is not dict or type(provider.get("canteens")) is not list
            or type(provider.get("backhome_hero")) is not list):
        return False
    arches, heroes, archives = set(), set(), set()
    for canteen in provider["canteens"]:
        if type(canteen) is not dict or not _uint(canteen.get("id"), positive=True) or canteen["id"] in arches or type(canteen.get("entrust", [])) is not list:
            return False
        arches.add(canteen["id"])
        positions = set()
        for row in canteen.get("entrust", []):
            if (type(row) is not dict or not _uint(row.get("pos"), positive=True)
                    or row["pos"] in positions or not _uint(row.get("refresh_times", 0))):
                return False
            positions.add(row["pos"])
    for row in provider["backhome_hero"]:
        if type(row) is not dict:
            return False
        hid, aid = row.get("hero_id"), row.get("archives_id")
        if (not _uint(hid, positive=True) or not _uint(aid, positive=True)
                or hid in heroes or aid in archives or not _uint(row.get("fatigue"))
                or not _uint(row.get("feed_times", 0)) or not _uint(row.get("total_feed_times", 0))):
            return False
        heroes.add(hid)
        archives.add(aid)
    return True

def _new_transaction(command, request, now, seed=None):
    if not _uint(now, positive=True) or type(request) is not dict:
        return None
    if command == 58024:
        if set(request) != {"pos"} or type(request["pos"]) is not int or request["pos"] not in (1, 2, 3, 4):
            return None
        return {"kind": "canteen_slot_unlock", "target_id": 4, "items": [],
                "timestamp": now, "request": {"pos": request["pos"]}}
    if command == 58012:
        if (set(request) != {"architecture_id", "pos"}
                or not _uint(request.get("architecture_id"), positive=True)
                or not _uint(request.get("pos"), positive=True)):
            return None
        seed = secrets.randbits(32) if seed is None else seed
        if not _uint(seed):
            return None
        return {"kind": "canteen_task_refresh", "target_id": request["architecture_id"],
                "items": [], "timestamp": now, "request": {**request, "seed": seed,
                                                            "policy": _REFRESH_POLICY}}
    if command == 58138 and request == {"type": 1, "hero_id": 0} and type(request.get("type")) is int and type(request.get("hero_id")) is int:
        return {"kind": "canteen_group_meal", "target_id": 1, "items": [],
                "timestamp": now, "request": deepcopy(request)}
    if (command == 58138 and set(request) == {'type', 'hero_id'} and type(request['type']) is int
            and request['type'] == 2 and _uint(request['hero_id'], positive=True)):
        return {'kind': 'canteen_single_meal', 'target_id': 1, 'items': [],
                'timestamp': now, 'request': deepcopy(request)}
    return None

def _validate_new(txn):
    if type(txn) is dict and txn.get("kind") == "rhythm_game_settlement":
        from . import h09_rhythm_game
        return h09_rhythm_game.validate_intent(txn)
    if (type(txn) is not dict or set(txn) != {"kind", "target_id", "items", "timestamp", "request"}
            or not _uint(txn.get("target_id"), positive=True) or type(txn.get("items")) is not list):
        _fail("canteen-intent-invalid")
    request = txn.get("request")
    if txn.get('kind') == 'canteen_recovery':
        if txn['target_id'] != 1 or txn['items'] != [] or not _uint(txn.get('timestamp'), positive=True) or request not in ({'mode':'observe'}, {'mode':'boundary'}):
            _fail('canteen-intent-invalid')
        return
    if txn.get("kind") == "canteen_slot_unlock":
        expected = _new_transaction(58024, request, txn.get("timestamp"))
    elif txn.get("kind") == "canteen_task_refresh" and type(request) is dict and set(request) == {"architecture_id", "pos", "seed", "policy"}:
        if type(request["policy"]) is not int or request["policy"] != _REFRESH_POLICY or not _uint(request["seed"]):
            _fail("canteen-intent-invalid")
        wire = {key: request[key] for key in ("architecture_id", "pos")}
        expected = _new_transaction(58012, wire, txn.get("timestamp"), request["seed"])
    elif txn.get("kind") in ("canteen_group_meal", "canteen_single_meal"):
        expected = _new_transaction(58138, request, txn.get("timestamp"))
    else:
        expected = None
    if expected != txn:
        _fail("canteen-intent-invalid")

def _refreshed_task(row, arch, seed):
    task_ids = sorted(int(key) for key in RULES_DOCUMENT["tasks"] if int(key) != row["id"])
    token = f"canteen-refresh-v{_REFRESH_POLICY}:{seed}:{arch}:{row['pos']}".encode("ascii")
    rng = random.Random(int.from_bytes(sha256(token).digest(), "big"))
    config = _task_config(rng.choice(task_ids))
    tags = []
    for group, limits in zip(config["tag_list"], config["tag_max"], strict=True):
        choices = [pair for pair in group if pair not in tags]
        count = rng.randint(limits[0], limits[1])
        if count > len(choices):
            _fail("canteen-refresh-rules-invalid")
        tags.extend(rng.sample(choices, count))
    result = {"pos": row["pos"], "id": config["id"],
              "tags": [{"type": pair[0], "tag": pair[1]} for pair in tags],
              "num_max": config["need"][1], "refresh_times": row["refresh_times"] + 1,
              "start_time": 0, "duration": 0, "hero_list": []}
    _validate_tags(config, result["tags"])
    return result

def transaction(request, now):
    """Build server-owned intent. Omitted hero_list/duration means cancellation."""
    if type(request) is not dict or not _claim._uint(now, positive=True):
        return None
    if (set(request) == {"architecture_id", "pos"}
            or (set(request) == {"architecture_id", "pos", "hero_list"}
                and request["hero_list"] == [])):
        kind = "canteen_task_cancel"
        request = {"architecture_id": request["architecture_id"], "pos": request["pos"]}
    elif set(request) == {"architecture_id", "pos", "hero_list", "duration"}:
        kind = "canteen_task_dispatch"
    else:
        return None
    arch, pos = request.get("architecture_id"), request.get("pos")
    if not _claim._uint(arch, positive=True) or not _claim._uint(pos, positive=True) or pos > 4:
        return None
    if kind.endswith("dispatch"):
        heroes, duration = request["hero_list"], request["duration"]
        if (type(heroes) is not list or not 1 <= len(heroes) <= 3
                or any(not _claim._uint(h, positive=True) for h in heroes)
                or len(set(heroes)) != len(heroes) or duration not in POLICY["durations"]
                or type(duration) is not int):
            return None
    return {"kind": kind, "target_id": arch, "items": [], "timestamp": now,
            "request": deepcopy(request)}


def batch_transaction(request, now):
    if (type(request) is not dict or set(request) != {"architecture_id", "entrust_list"}
            or not _uint(now, positive=True) or not _uint(request.get("architecture_id"), positive=True)):
        return None
    entries = request["entrust_list"]
    if type(entries) is not list or not 1 <= len(entries) <= 4:
        return None
    positions, heroes = set(), set()
    for entry in entries:
        if type(entry) is not dict or set(entry) != {"pos", "hero_list", "duration"}:
            return None
        child = transaction({"architecture_id": request["architecture_id"], **entry}, now)
        if child is None or child["kind"] != "canteen_task_dispatch":
            return None
        if entry["pos"] in positions or heroes.intersection(entry["hero_list"]):
            return None
        positions.add(entry["pos"])
        heroes.update(entry["hero_list"])
    return {"kind": "canteen_task_batch_dispatch", "target_id": request["architecture_id"],
            "items": [], "timestamp": now, "request": deepcopy(request)}


def _dispatch_transaction_v2(request, now):
    txn = transaction(request, now)
    if txn is not None and txn["kind"] == "canteen_task_dispatch":
        txn["kind"] = "canteen_task_dispatch_v2"
    return txn


def _batch_dispatch_transaction_v2(request, now):
    txn = batch_transaction(request, now)
    if txn is not None:
        txn["kind"] = "canteen_task_batch_dispatch_v2"
    return txn


def _check_skill(hero_id):
    hero = _claim.RULES_DOCUMENT["heroes"].get(str(hero_id))
    if type(hero) is not dict or type(hero.get("dorm_skill_ids")) is not list:
        raise ValueError("canteen-hero-skills-unavailable")
    for skill_id in hero["dorm_skill_ids"]:
        skill_type = SKILL_TYPES.get(str(skill_id))
        if type(skill_type) is not int:
            raise ValueError("canteen-fatigue-skill-unknown")
        if skill_type in (7, 10):
            raise ValueError("canteen-fatigue-skill-unsupported")


def _v2_active_skill_snapshot(own, hero_ids):
    """Freeze exact-form skill activation for a new dispatch generation."""
    from v5_server.business import h09_dorm_skill_effects as native

    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("canteen-own-levels-unavailable")
    levels = []
    records = []
    for form in hero_ids:
        level = native.owned_level(own, form)
        active = native.active_skills(form, level, room_type=1)
        levels.append({"hero_id": form, "level": level})
        for skill_id in active:
            skill = native.DATA["skills"].get(skill_id)
            if type(skill) is not dict:
                _fail("canteen-active-skill-unknown")
            if skill.get("type") in (7, 9):
                _fail("canteen-fatigue-skill-unsupported")
            records.append([form, skill_id])
    _skill_bonus(hero_ids, active_records=records)
    reduction_percent = min(100, sum(
        native.character_bonus(records, 10, form) for form in hero_ids
    ))
    return {
        "selected_form_levels": levels,
        "active_records": records,
        "cost_reduction_percent": reduction_percent,
    }


def _v2_dispatch_cost(base_cost, hero_ids, skill_snapshot):
    from v5_server.business import h09_dorm_skill_effects as native
    return native.dispatch_cost(
        base_cost, hero_ids, skill_snapshot["active_records"],
    )


def _dispatch_generation(architecture_id, pos, row):
    return {
        "architecture_id": architecture_id,
        "pos": pos,
        "task_id": row.get("id"),
        "tags": deepcopy(row.get("tags")),
        "start_time": row.get("start_time"),
        "duration": row.get("duration"),
        "hero_list": deepcopy(row.get("hero_list")),
    }


def _claim_skill_snapshots(projector, txn, provider):
    architecture_id = txn["target_id"]
    _canteen, _entrust, tasks, _heroes = _canteen_rows(provider, architecture_id)
    snapshots = {}
    for claim in txn["request"]["claims"]:
        pos = claim["pos"]
        reserve = projector._reserves.get((architecture_id, pos))
        if type(reserve) is not dict or reserve.get("version") != 2:
            continue
        required = {"version", "generation", "start_time", "duration", "hero_list",
                    "amounts", "skill_policy", "skill_snapshot"}
        if set(reserve) != required:
            _fail("canteen-reserve-invalid")
        row = tasks.get(pos)
        if (row is None or reserve["generation"] !=
                _dispatch_generation(architecture_id, pos, row)
                or reserve["start_time"] != row.get("start_time")
                or reserve["duration"] != row.get("duration")
                or reserve["hero_list"] != row.get("hero_list")):
            _fail("canteen-reserve-generation-mismatch")
        policy = reserve["skill_policy"]
        snapshot = reserve["skill_snapshot"]
        if (type(policy) is not dict or set(policy) != {"version", "rules_sha256"}
                or policy.get("version") != 2
                or policy.get("rules_sha256") != _RECOVERY_SKILL_RULES_SHA256
                or type(snapshot) is not dict
                or set(snapshot) != {"selected_form_levels", "active_records",
                                     "success_percent", "cost_reduction_percent",
                                     "total_fatigue_cost"}):
            _fail("canteen-reserve-invalid")
        hero_ids = reserve["hero_list"]
        levels = snapshot["selected_form_levels"]
        records = snapshot["active_records"]
        if (type(hero_ids) is not list or type(levels) is not list
                or len(levels) != len(hero_ids)
                or any(type(level_row) is not dict
                       or set(level_row) != {"hero_id", "level"}
                       or level_row["hero_id"] != hero_ids[i]
                       or not _uint(level_row["level"])
                       for i, level_row in enumerate(levels))):
            _fail("canteen-reserve-invalid")
        _skill_bonus(hero_ids, active_records=records)
        expected_records = []
        from v5_server.business import h09_dorm_skill_effects as native
        for level_row in levels:
            expected_records.extend(
                [[level_row["hero_id"], skill_id]
                 for skill_id in native.active_skills(
                     level_row["hero_id"], level_row["level"], room_type=1,
                 )]
            )
        if expected_records != records:
            _fail("canteen-skill-snapshot-invalid")
        chance = success_percent(row["id"], row.get("tags"), hero_ids,
                                 active_records=records)
        if chance != snapshot["success_percent"]:
            _fail("canteen-skill-snapshot-invalid")
        config = _task_config(row.get("id"))
        reduction = min(100, sum(
            native.character_bonus(records, 10, form) for form in hero_ids
        ))
        total_cost = native.dispatch_cost(config["cost"], hero_ids, records)
        if (reduction != snapshot["cost_reduction_percent"]
                or total_cost != snapshot["total_fatigue_cost"]
                or total_cost % len(hero_ids)
                or type(reserve["amounts"]) is not dict
                or reserve["amounts"] != {
                    form: total_cost // len(hero_ids) for form in hero_ids
                }):
            _fail("canteen-reserve-invalid")
        snapshots[pos] = {"active_records": deepcopy(records),
                          "success_percent": chance}
    return snapshots or None


_RECOVERY_THRESHOLDS = ((0,100),(400,105),(1000,110),(1800,115),(3000,120),
                        (6000,125),(12000,130),(21000,135),(33000,140),(48000,150))


def _recovery_rates(own, values):
    """Resolve only trusted current ownership and occupancy, never old history."""
    from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
    if type(own) is not dict or type(own.get('hero_info_list')) is not list or type(values) is not dict:
        _fail('canteen-recovery-own-invalid')
    home = values.get(58001)
    if type(home) is not dict or type(home.get('backhome_hero')) is not list:
        _fail('canteen-recovery-home-invalid')
    owned_forms = {row['hero_base_info']['id'] for row in own['hero_info_list']
                   if type(row) is dict and row.get('unlock') == 1
                   and type(row.get('hero_base_info')) is dict and _uint(row['hero_base_info'].get('id'), positive=True)}
    form_archive = {form: archive for archive, forms in ARCHIVE_HERO_IDS.items() for form in forms}
    owned = {form_archive[form] for form in owned_forms if form in form_archive}
    rows = {}
    for row in home['backhome_hero']:
        if (type(row) is not dict or not _uint(row.get('archives_id'), positive=True)
                or not _uint(row.get('hero_id'), positive=True) or not _uint(row.get('fatigue'))
                or row['archives_id'] in rows):
            _fail('canteen-recovery-hero-invalid')
        rows[row['archives_id']] = row
    # Inherited snapshots may omit some owned archives from 58001. They have
    # no trustworthy fatigue or occupancy baseline and are not reconstructed.
    owned &= rows.keys()
    jobs, entrust_until = set(), {}
    for canteen in home.get('canteens', []):
        if type(canteen) is not dict:
            _fail('canteen-recovery-canteen-invalid')
        for row in canteen.get('careers', []):
            if type(row) is not dict or not _uint(row.get('hero_id'), positive=True):
                _fail('canteen-recovery-career-invalid')
            if row['hero_id'] in form_archive: jobs.add(form_archive[row['hero_id']])
            elif row['hero_id'] in ARCHIVE_HERO_IDS: jobs.add(row['hero_id'])
        for row in canteen.get('entrust', []):
            if type(row) is not dict or type(row.get('hero_list', [])) is not list:
                _fail('canteen-recovery-entrust-invalid')
            if row.get('start_time', 0):
                if not _uint(row['start_time'], positive=True) or not _uint(row.get('duration'), positive=True):
                    _fail('canteen-recovery-entrust-invalid')
                due = row['start_time'] + row['duration'] * 60
                if due > _UINT32_MAX:
                    _fail('canteen-recovery-entrust-invalid')
                for hero in row['hero_list']:
                    archive = form_archive.get(hero, hero if hero in ARCHIVE_HERO_IDS else None)
                    if archive is not None:
                        entrust_until[archive] = max(entrust_until.get(archive, 0), due)
    rooms = {}
    for room in home.get('dorm', []):
        if (type(room) is not dict or not _uint(room.get('id'), positive=True)
                or not _uint(room.get('exp', 0)) or type(room.get('archives_id', [])) is not list):
            _fail('canteen-recovery-room-invalid')
        for archive in room.get('archives_id', []):
            if archive in rooms:
                _fail('canteen-recovery-occupancy-duplicate')
            rooms[archive] = room
    idol = values.get(58169)
    if idol is None and values.get(0) == {'fresh_policy_version': 10}:
        idol = {'hero_pos_list': []}
    if type(idol) is not dict or type(idol.get('hero_pos_list', [])) is not list:
        _fail('canteen-recovery-idol-unavailable')
    training = set()
    for row in idol.get('hero_pos_list', []):
        if type(row) is not dict or not _uint(row.get('hero_id')):
            _fail('canteen-recovery-idol-invalid')
        hero = row['hero_id']
        if hero in form_archive: training.add(form_archive[hero])
        elif hero in ARCHIVE_HERO_IDS: training.add(hero)
    from v5_server.business import h09_dorm_skill_effects as native
    active_records = []
    for archive in sorted(owned):
        form = rows[archive]['hero_id']
        configured = native.DATA['heroes'].get(form, [])
        if not any(native.DATA['skills'][ident]['type'] in (5, 6) for ident in configured):
            continue
        room = rooms.get(archive)
        room_type = (1 if archive in jobs or archive in entrust_until else
                     3 if room is not None and room['id'] >= 6 else
                     2 if room is not None and room['id'] == 5 else
                     1 if room is not None else None)
        for ident in native.active_skills(form, native.owned_level(own, form), room_type=room_type):
            if native.DATA['skills'][ident]['type'] in (5, 6):
                active_records.append((form, ident))
    rates = {}
    for archive in owned:
        room = rooms.get(archive)
        if archive in jobs:
            rate = 0
        elif room is not None and room['id'] >= 6:
            rate = next(rate for threshold, rate in reversed(_RECOVERY_THRESHOLDS) if room.get('exp', 0) >= threshold)
        elif room is not None or archive in training:
            rate = 100
        else:
            rate = 25
        base_numerator = rate * 100
        # Native OutDorm returns its base before querying either skill kind.
        # Jobs are zero; a due entrust only resumes its established base rate.
        if rate and (room is not None or archive in training) and archive not in jobs:
            form = rows[archive]['hero_id']
            numerator = native.recovery_numerator(rate,
                native.character_bonus(active_records, 5, form),
                native.character_bonus(active_records, 6, form))
        else:
            numerator = base_numerator
        rates[archive] = (rows[archive], numerator, entrust_until.get(archive, 0), base_numerator)
    return rates


def recovery_intent(projector, own, values, now, *, boundary=False):
    """Return a proposed private observation only when it changes durable state."""
    if not isinstance(projector, Projector) or not _uint(now, positive=True) or type(boundary) is not bool:
        _fail('canteen-recovery-input-invalid')
    tx = {'kind':'canteen_recovery', 'target_id':1, 'items':[], 'timestamp':now,
          'request':{'mode':'boundary' if boundary else 'observe'}}
    # Recovery replaces anchor rows. The day rollover may also replace
    # dispatch and feed entries. Detach the writable tables before preview.
    trial = copy(projector)
    trial._fatigue = dict(projector._fatigue)
    trial._feed = dict(projector._feed)
    trial._reset_by_room_pos = dict(projector._reset_by_room_pos)
    before = (getattr(projector, '_recovery_state', {}), projector._fatigue)
    trial._mutate(tx, own, values, {}, {})
    return tx if before != (trial._recovery_state, trial._fatigue) else None


def recovery_intents(projector, own, values, now, *, boundary=False):
    """Separate ordinary observation from an optional provisional boundary."""
    normal = recovery_intent(projector, own, values, now)
    if not boundary:
        return normal, None
    trial = deepcopy(projector)
    if normal is not None:
        trial.apply(normal, own, values, {}, {})
    current = trial.render_into({key: values[key] for key in (58001, 58169, 0) if key in values})
    provisional = recovery_intent(trial, own, current, now, boundary=True)
    return normal, provisional


def recovery_notification(before, after):
    """Return only actual fatigue changes; no message for adoption/anchor only."""
    def rows(value):
        if type(value) is not dict or type(value.get('backhome_hero')) is not list:
            _fail('canteen-recovery-home-invalid')
        result = {}
        for row in value['backhome_hero']:
            if (type(row) is not dict or not _uint(row.get('archives_id'), positive=True)
                    or not _uint(row.get('fatigue')) or row['archives_id'] in result):
                _fail('canteen-recovery-home-invalid')
            result[row['archives_id']] = row['fatigue']
        return result
    old, new = rows(before), rows(after)
    if set(old) != set(new):
        _fail('canteen-recovery-home-invalid')
    changed = [{'archives_id': aid, 'fatigue': new[aid]} for aid in sorted(new) if old[aid] != new[aid]]
    return (58027, 'p58_pb.sc_58027', {'fatigue_list': changed}) if changed else None


class Projector(_claim.Projector):
    """One replay stream owns task and fatigue fields; reserve is never on wire."""
    def __init__(self, values):
        super().__init__(values)
        self._reserves = {}
        self._fatigue = {}
        self._feed = {}
        self._recovery_state = {}
        seed_time = _clock(values)
        self._cycle_day = ((seed_time + _DAY_OFFSET) // 86400
                           if seed_time and _daily_provider_valid(self._provider) else None)

    def apply_canteen_work_fatigue(self, home, changes):
        """Install validated absolute fatigue on this detached candidate only.

        Business supplies archive-keyed before/after values; this projector
        remains the single owner of the hero-keyed authoritative values.
        """
        if (type(home) is not dict or type(home.get('backhome_hero')) is not list
                or type(changes) is not dict):
            _fail('canteen-work-fatigue-invalid')
        by_archive = {}
        for row in home['backhome_hero']:
            if (type(row) is not dict or not _uint(row.get('archives_id'), positive=True)
                    or not _uint(row.get('hero_id'), positive=True)
                    or not _uint(row.get('fatigue')) or row['archives_id'] in by_archive):
                _fail('canteen-work-fatigue-invalid')
            by_archive[row['archives_id']] = row
        updates = {}
        for archive, change in changes.items():
            row = by_archive.get(archive)
            if (type(archive) is not int or row is None or type(change) is not dict
                    or set(change) != {'before', 'after'}
                    or not _uint(change['before']) or not _uint(change['after'])
                    or change['before'] != row['fatigue'] or change['after'] > change['before']):
                _fail('canteen-work-fatigue-invalid')
            updates[row['hero_id']] = change['after']
        self._fatigue.update(updates)

    def daily_reset_due(self, now):
        return (self._cycle_day is not None and _uint(now, positive=True)
                and (now + _DAY_OFFSET) // 86400 > self._cycle_day)

    def advance(self, now):
        if not self.daily_reset_due(now):
            return
        day = (now + _DAY_OFFSET) // 86400
        provider = self.render_into({58001: deepcopy(self._provider)})[58001]
        if type(provider.get("canteens")) is list:
            for canteen in provider["canteens"]:
                if type(canteen) is not dict or not _uint(canteen.get("id"), positive=True):
                    continue
                for row in canteen.get("entrust", []):
                    if type(row) is dict and _uint(row.get("pos"), positive=True) and _uint(row.get("refresh_times")):
                        updated = deepcopy(row)
                        updated["refresh_times"] = 0
                        self._reset_by_room_pos[(canteen["id"], row["pos"])] = updated
        if type(provider.get("backhome_hero")) is list:
            for row in provider["backhome_hero"]:
                if type(row) is dict and _uint(row.get("archives_id"), positive=True) and _uint(row.get("feed_times")):
                    archive = row["archives_id"]
                    self._feed[archive] = {**self._feed.get(archive, {}), "feed_times": 0}
        self._cycle_day = day

    def _merge(self, values, *, detached):
        result = super()._merge(values, detached=detached)
        if self._fatigue or self._feed:
            source = result.get(58001, self._provider)
            provider = deepcopy(source) if detached else dict(source)
            if not detached:
                provider["backhome_hero"] = list(source["backhome_hero"])
            seen = set()
            for index, hero in enumerate(provider["backhome_hero"]):
                hid = hero.get("hero_id")
                archive = hero.get("archives_id")
                if not detached and (hid in self._fatigue or archive in self._feed):
                    hero = hero.copy()
                    provider["backhome_hero"][index] = hero
                if hid in self._fatigue:
                    hero["fatigue"] = self._fatigue[hid]
                    seen.add(hid)
                if archive in self._feed:
                    hero.update(self._feed[archive])
            if seen != set(self._fatigue):
                raise ValueError("canteen-render-hero-disappeared")
            result[58001] = provider
        return result

    def _mutate(self, txn, own, values, balances, sources):
        kind = txn.get("kind") if type(txn) is dict else None
        if kind == "rhythm_game_settlement":
            _validate_new(txn)
            from . import h09_rhythm_game
            return h09_rhythm_game.mutate(self, txn, own, values, balances, sources)
        if kind == "canteen_slot_unlock":
            _validate_new(txn)
            from .h08_backhome_details import initial_entrust
            from .h08_dorm_preferences import PRIVATE_ROOM_IDS
            home = self.replay_into({58001: values[58001]})[58001]
            _, _, tasks, _ = _canteen_rows(home, 4)
            pos = txn["request"]["pos"]
            row = tasks.get(pos)
            if row is None or row.get("id") == 0:
                if row and (row.get("start_time") or row.get("hero_list")):
                    _fail("canteen-task-state-invalid")
                private_rooms = {r["id"] for r in home.get("dorm", []) if r["id"] in PRIVATE_ROOM_IDS}
                if len(private_rooms) < (0, 3, 5, 0)[pos - 1]:
                    _fail("canteen-slot-locked")
                row = initial_entrust(pos)
                self._reset_by_room_pos[(4, pos)] = row
            self._response = {"result": 0, "entrust": deepcopy(row)}
            self._notifications = []
            return []
        if kind in ("canteen_task_refresh", "canteen_group_meal", "canteen_single_meal", "canteen_recovery"):
            _validate_new(txn)
            if self._cycle_day is None:
                _fail("canteen-clock-unavailable")
        self.advance(txn.get("timestamp") if type(txn) is dict else None)
        # Recovery only reads home, idol placement and the trusted fresh marker.
        # Other provider roots can be large and are never mutated by this path.
        current = (self.replay_into({key: values[key] for key in (58001, 58169, 0) if key in values})
                   if kind == 'canteen_recovery' else self.render_into(deepcopy(values)))
        if kind == 'canteen_recovery':
            rates = _recovery_rates(own, current)
            states = dict(getattr(self, '_recovery_state', {}))
            boundary = txn['request']['mode'] == 'boundary'
            now = txn['timestamp']
            for archive, (row, rate, release, legacy_rate) in rates.items():
                state = states.get(archive)
                if state is None:
                    states[archive] = {'version': 2, 'anchor': now, 'carry': 0}
                    continue
                legacy = type(state) is dict and set(state) == {'anchor', 'carry'}
                if (type(state) is not dict or not (legacy or
                        set(state) == {'version', 'anchor', 'carry'} and type(state['version']) is int and state['version'] == 2)
                        or not _uint(state['anchor'], positive=True) or type(state['carry']) is not int
                        or not 0 <= state['carry'] < (60000 if legacy else 6000000)):
                    _fail('canteen-recovery-state-invalid')
                if now < state['anchor']:
                    continue
                effective = max(now, state['anchor'])
                fatigue = row['fatigue']
                if fatigue >= 120:
                    if legacy or boundary and (effective > state['anchor'] or state['carry']):
                        states[archive] = {'version': 2, 'anchor': effective, 'carry': 0}
                    continue
                active_seconds = max(0, effective - max(state['anchor'], release))
                carry_before = state['carry'] * 100 if legacy else state['carry']
                # A policy migration is an explicit boundary: elapsed time
                # before it retains the old base, not a retrospective skill.
                gain, carry = divmod(carry_before + active_seconds * (legacy_rate if legacy else rate), 6000000)
                if gain:
                    updated = min(120, fatigue + gain)
                    self._fatigue[row['hero_id']] = updated
                    states[archive] = {'version': 2, 'anchor': effective, 'carry': 0 if updated == 120 else carry}
                elif legacy or boundary and effective > state['anchor']:
                    states[archive] = {'version': 2, 'anchor': effective, 'carry': carry}
            self._recovery_state = states
            return []
        if kind == "canteen_task_refresh":
            request = txn["request"]
            _, _, tasks, _ = _canteen_rows(current[58001], txn["target_id"])
            row = tasks.get(request["pos"])
            if (row is None or not _uint(row.get("refresh_times")) or row["refresh_times"] >= 1
                    or row.get("start_time") != 0
                    or row.get("hero_list", []) != [] or (txn["target_id"], request["pos"]) in self._reserves):
                _fail("canteen-refresh-unavailable")
            _task_config(row.get("id"))
            updated = _refreshed_task(row, txn["target_id"], request["seed"])
            self._reset_by_room_pos[(txn["target_id"], request["pos"])] = updated
            self._response = {"result": 0, "entrust": deepcopy(updated)}
            self._notifications = []
            return []
        if kind in ("canteen_group_meal", "canteen_single_meal"):
            provider = current.get(58001)
            if type(provider) is not dict or type(provider.get("backhome_hero")) is not list:
                _fail("canteen-hero-state-invalid")
            archives = own.get("archives") if type(own) is dict else None
            if type(archives) is not list:
                _fail("canteen-owned-archives-invalid")
            owned = set()
            for archive in archives:
                aid = archive.get("archive_id") if type(archive) is dict else None
                if not _uint(aid, positive=True) or aid in owned:
                    _fail("canteen-owned-archives-invalid")
                owned.add(aid)
            seen_heroes, seen_archives, changed = set(), set(), 0
            fatigue_list = []
            for row in provider["backhome_hero"]:
                if type(row) is not dict:
                    _fail("canteen-hero-state-invalid")
                hid, aid, fatigue = row.get("hero_id"), row.get("archives_id"), row.get("fatigue")
                feed, total = row.get("feed_times", 0), row.get("total_feed_times", 0)
                if (not _uint(hid, positive=True) or not _uint(aid, positive=True)
                        or hid in seen_heroes or aid in seen_archives or not _uint(fatigue)
                        or not _uint(feed) or not _uint(total)):
                    _fail("canteen-hero-state-invalid")
                seen_heroes.add(hid); seen_archives.add(aid)
                if aid not in owned:
                    if values.get(0) == {'fresh_policy_version': 10} and row.get('is_lock') == 1:
                        continue
                    _fail('canteen-hero-state-invalid')
                if kind == 'canteen_single_meal':
                    from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
                    selected = txn['request']['hero_id']
                    if selected not in ARCHIVE_HERO_IDS.get(aid, ()):
                        continue
                    from v5_server.business import h09_canteen_staff as staff
                    actual = occupancy._owned_hero_ids(own)
                    same_archive = any(form in staff.HERO_FRAGMENT_RULES
                        and staff.HERO_FRAGMENT_RULES[form][1] == 0
                        and staff._FORM_ARCHIVE.get(form) == aid for form in actual)
                    if selected not in actual and not (same_archive
                            and selected in staff.skills.DATA['heroes']
                            and staff._FORM_ARCHIVE.get(selected) == aid):
                        _fail('canteen-hero-not-owned')
                if feed < 1 and fatigue <= 120:
                    if fatigue > _UINT32_MAX - 20 or feed == _UINT32_MAX or total == _UINT32_MAX:
                        _fail("canteen-meal-overflow")
                    fatigue += 20
                    self._fatigue[hid] = fatigue
                    self._feed[aid] = {"feed_times": feed + 1, "total_feed_times": total + 1}
                    changed += 1
                fatigue_list.append({"archives_id": aid, "fatigue": fatigue})
            if not changed:
                _fail("canteen-meal-unavailable")
            self._response = {"result": 0, "fatigue_list": fatigue_list}
            self._notifications = []
            return []
        if kind == "canteen_task_claim":
            current = preview_values_with_balances(current, balances, sources)
            snapshots = _claim_skill_snapshots(self, txn, current[58001])
            rewards = super().apply(
                txn, own, current, balances, sources,
                skill_snapshots_by_pos=snapshots,
            )
            for row in txn["request"]["claims"]:
                self._reserves.pop((txn["target_id"], row["pos"]), None)
            return rewards
        if kind in ("canteen_task_batch_dispatch", "canteen_task_batch_dispatch_v2"):
            factory = (_batch_dispatch_transaction_v2 if kind.endswith("_v2")
                       else batch_transaction)
            if factory(txn.get("request"), txn.get("timestamp")) != txn:
                raise ValueError("canteen-intent-invalid")
            for entry in txn["request"]["entrust_list"]:
                child_factory = (_dispatch_transaction_v2 if kind.endswith("_v2")
                                 else transaction)
                child = child_factory({"architecture_id": txn["target_id"], **entry}, txn["timestamp"])
                self._mutate(child, own, values, balances, sources)
            return []
        if type(txn) is not dict or set(txn) != {"kind", "target_id", "items", "timestamp", "request"}:
            raise ValueError("canteen-intent-invalid")
        request = txn["request"]
        is_v2 = kind == "canteen_task_dispatch_v2"
        expected = (_dispatch_transaction_v2(request, txn["timestamp"])
                    if is_v2 else transaction(request, txn["timestamp"]))
        if expected != txn or txn["items"] != []:
            raise ValueError("canteen-intent-invalid")
        arch, pos = txn["target_id"], request["pos"]
        provider = current[58001]
        _, _, tasks, heroes = _claim._canteen_rows(provider, arch)
        row = tasks.get(pos)
        if row is None:
            raise ValueError("canteen-position-invalid")
        config = _claim._task_config(row.get("id"))
        _claim._validate_tags(config, row.get("tags"))
        key = (arch, pos)
        if kind in ("canteen_task_dispatch", "canteen_task_dispatch_v2"):
            ids, duration = request["hero_list"], request["duration"]
            if (row.get("start_time") != 0 or row.get("hero_list", []) != []
                    or key in self._reserves):
                raise ValueError("canteen-task-not-idle")
            if (row.get("num_max") != 3 or config.get("need") != [1, 3]
                    or config.get("cost") != 120 or 120 % len(ids)
                    or not any(t[0] == duration for t in config.get("time", []))
                    or txn["timestamp"] + duration * 60 > _claim._UINT32_MAX):
                raise ValueError("canteen-dispatch-config-unsupported")
            owned = occupancy._owned_hero_ids(own)
            from v5_server.business import h09_canteen_staff as staff
            public_archives = {staff._FORM_ARCHIVE[form] for form in owned
                if form in staff._FORM_ARCHIVE and form in staff.HERO_FRAGMENT_RULES
                and staff.HERO_FRAGMENT_RULES[form][1] == 0}
            occupied_heroes, occupied_archives = occupancy._occupied_ids(provider, current.get(58169))
            # Do not create work that the existing reward producer cannot claim.
            if is_v2:
                skill_snapshot = _v2_active_skill_snapshot(own, ids)
                total_cost = _v2_dispatch_cost(config["cost"], ids, skill_snapshot)
                if total_cost % len(ids):
                    raise ValueError("canteen-dispatch-cost-not-divisible")
                chance = success_percent(row["id"], row.get("tags"), ids,
                                         active_records=skill_snapshot["active_records"])
                skill_snapshot["success_percent"] = chance
                skill_snapshot["total_fatigue_cost"] = total_cost
            else:
                _claim._skill_bonus(ids)
                total_cost = 120
            share = total_cost // len(ids)
            reserve = {}
            for hid in ids:
                hero = heroes.get(hid)
                if (hero is None or (hid not in owned and not (
                        hid in staff.skills.DATA['heroes']
                        and staff._FORM_ARCHIVE.get(hid) == hero['archives_id']
                        and hero['archives_id'] in public_archives))):
                    raise ValueError("canteen-hero-unavailable")
                archive = hero["archives_id"]
                if hid in occupied_heroes or archive in occupied_heroes or hid in occupied_archives or archive in occupied_archives:
                    raise ValueError("canteen-hero-occupied")
                if not is_v2:
                    _check_skill(hid)
                if hero["fatigue"] < share:
                    raise ValueError("canteen-fatigue-insufficient")
                reserve[hid] = share
            for hid, amount in reserve.items():
                self._fatigue[hid] = heroes[hid]["fatigue"] - amount
            updated = deepcopy(row)
            updated.update(hero_list=list(ids), duration=duration, start_time=txn["timestamp"])
            if is_v2:
                self._reserves[key] = {
                    "version": 2,
                    "generation": _dispatch_generation(arch, pos, updated),
                    "start_time": txn["timestamp"], "duration": duration,
                    "hero_list": list(ids), "amounts": reserve,
                    "skill_policy": {
                        "version": 2,
                        "rules_sha256": _RECOVERY_SKILL_RULES_SHA256,
                    },
                    "skill_snapshot": skill_snapshot,
                }
            else:
                self._reserves[key] = {"start_time": txn["timestamp"], "duration": duration,
                                       "hero_list": list(ids), "amounts": reserve}
        elif kind == "canteen_task_cancel":
            reserve = self._reserves.get(key)
            if (reserve is None or row.get("start_time") != reserve["start_time"]
                    or row.get("duration") != reserve["duration"]
                    or row.get("hero_list") != reserve["hero_list"]):
                raise ValueError("canteen-reserve-unavailable")
            if (reserve.get("version") == 2 and reserve.get("generation") !=
                    _dispatch_generation(arch, pos, row)):
                raise ValueError("canteen-reserve-generation-mismatch")
            if txn["timestamp"] < reserve["start_time"] or txn["timestamp"] >= reserve["start_time"] + reserve["duration"] * 60:
                raise ValueError("canteen-cancel-time-invalid")
            for hid, amount in reserve["amounts"].items():
                if hid not in heroes or heroes[hid]["fatigue"] > _claim._UINT32_MAX - amount:
                    raise ValueError("canteen-refund-invalid")
                self._fatigue[hid] = heroes[hid]["fatigue"] + amount
            updated = deepcopy(row)
            updated.update(hero_list=[], duration=0, start_time=0)
            del self._reserves[key]
        else:
            raise ValueError("canteen-intent-invalid")
        self._reset_by_room_pos[key] = updated
        post = self.render_into(deepcopy(current))[58001]
        self._response = {"result": 0}
        self._notifications = [(58027, "p58_pb.sc_58027", {"fatigue_list": [
            {"archives_id": h["archives_id"], "fatigue": h["fatigue"]}
            for h in post["backhome_hero"]]})]
        return []

    def apply(self, txn, own, values, balances, sources):
        # Commit only after full validation; retain candidate on failure nowhere.
        trial = deepcopy(self)
        new_balances, new_sources = deepcopy(balances), deepcopy(sources)
        rewards = trial._mutate(txn, own, values, new_balances, new_sources)
        self.__dict__ = trial.__dict__
        balances.clear(); balances.update(new_balances)
        sources.clear(); sources.update(new_sources)
        return rewards

    def private_response_dto(self):
        return {"response": deepcopy(self._response), "notifications": deepcopy(self._notifications)}

    def preview(self, txn, own, values, *, shared=False):
        trial = deepcopy(self)
        trial._mutate(txn, own, values, {}, {})
        return trial, own if shared else deepcopy(own), {}, {}


def validate_intent(txn):
    if type(txn) is dict and txn.get("kind") in ("canteen_slot_unlock", "canteen_task_refresh", "canteen_group_meal", "canteen_single_meal", "canteen_recovery", "rhythm_game_settlement"):
        return _validate_new(txn)
    if type(txn) is dict and txn.get("kind") == "canteen_task_claim":
        return _claim_validate_intent(txn)
    if type(txn) is dict and txn.get("kind") in (
            "canteen_task_batch_dispatch", "canteen_task_batch_dispatch_v2"):
        factory = (_batch_dispatch_transaction_v2
                   if txn.get("kind") == "canteen_task_batch_dispatch_v2"
                   else batch_transaction)
        if factory(txn.get("request"), txn.get("timestamp")) != txn:
            _fail("canteen-intent-invalid")
        return
    if type(txn) is dict and txn.get("kind") == "canteen_task_dispatch_v2":
        if _dispatch_transaction_v2(txn.get("request"), txn.get("timestamp")) != txn:
            _fail("canteen-intent-invalid")
        return
    if type(txn) is not dict or transaction(txn.get("request"), txn.get("timestamp")) != txn:
        _fail("canteen-intent-invalid")

validate_transaction = validate_intent

def _dispatch_with_provider(command, request, now, provider, *, own=None,
                            use_v2=False):
    factory = batch_transaction if command == 58100 else transaction
    raw = factory(request, now)
    if raw is None or raw["kind"] == "canteen_task_cancel":
        return raw
    try:
        _, _, _, rows = _canteen_rows(provider, raw["target_id"])
        candidates = {}
        for hero_id, row in rows.items():
            for wire_id in (hero_id, row["archives_id"]):
                candidates.setdefault(wire_id, set()).add(hero_id)
        normalized = deepcopy(request)
        entries = normalized["entrust_list"] if command == 58100 else [normalized]
        for entry in entries:
            ids = []
            for wire_id in entry["hero_list"]:
                matches = candidates.get(wire_id, set())
                if len(matches) != 1:
                    return None
                ids.append(next(iter(matches)))
            entry["hero_list"] = ids
        result = factory(normalized, now)
        if result is None or not use_v2 or result["kind"] == "canteen_task_cancel":
            return result
        entries = (result["request"]["entrust_list"] if command == 58100
                   else [result["request"]])
        for entry in entries:
            _v2_active_skill_snapshot(own, entry["hero_list"])
        result["kind"] = ("canteen_task_batch_dispatch_v2" if command == 58100
                          else "canteen_task_dispatch_v2")
        return result
    except (ValueError, TypeError, KeyError):
        return None


def make_transaction_for_plan(command, request, now, plan, settings):
    if command == 58154:
        from . import h09_rhythm_game
        return h09_rhythm_game.make_transaction(command, request, now)
    if command == 58024:
        return _new_transaction(command, request, now)
    if command in (58012, 58138):
        try:
            values = _values_from_plan(plan)
            if _clock(values) is None:
                return None
            return _new_transaction(command, request, now)
        except (ValueError, TypeError, KeyError, AttributeError):
            return None
    if command in (58100, 58102):
        factory = batch_transaction if command == 58100 else transaction
        raw = factory(request, now)
        if raw is None or raw["kind"] == "canteen_task_cancel":
            return raw
        try:
            if type(settings) is not dict:
                return None
            values = _values_from_plan(plan)
            _day, _days, balances, sources = plan._daily_sign_snapshot(
                now, settings, include_role_transactions=False,
            )
            overlays = {}
            own, _projected, _sources, _rewards = plan._role_projection(
                now, settings, balances, sources,
                provider_overlays=overlays, provider_commands={PROVIDER_COMMAND},
            )
            provider = overlays.get(PROVIDER_COMMAND, values.get(PROVIDER_COMMAND))
            return _dispatch_with_provider(command, request, now, provider,
                                           own=own, use_v2=True)
        except (ValueError, TypeError, KeyError, AttributeError):
            return None
    return _claim_factory_for_plan(command, request, now, plan, settings)

def make_transaction_from_seed(command, request, now, values):
    if command == 58154:
        from . import h09_rhythm_game
        return h09_rhythm_game.make_transaction(command, request, now)
    if command == 58024:
        return _new_transaction(command, request, now)
    if command in (58012, 58138):
        return _new_transaction(command, request, now) if _clock(values) is not None else None
    if command in (58100, 58102):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        own = values.get(14009) if type(values) is dict else None
        return _dispatch_with_provider(command, request, now, provider,
                                       own=own, use_v2=True)
    return _claim_factory_from_seed(command, request, now, values)

def make_transaction(command, request, now):
    if command == 58154:
        from . import h09_rhythm_game
        return h09_rhythm_game.make_transaction(command, request, now)
    if command in (58012, 58024, 58138):
        return _new_transaction(command, request, now)
    if command == 58100:
        return batch_transaction(request, now)
    if command == 58102:
        return transaction(request, now)
    return _claim_factory(command, request, now)

def allowed_targets(values):
    result = _claim_allowed_targets(values)
    result["canteen_slot_unlock"] = {4} & result["canteen_task_claim"]
    result["canteen_task_dispatch"] = set(result["canteen_task_claim"])
    result["canteen_task_dispatch_v2"] = set(result["canteen_task_claim"])
    result["canteen_task_cancel"] = set(result["canteen_task_claim"])
    result["canteen_task_batch_dispatch"] = set(result["canteen_task_claim"])
    result["canteen_task_batch_dispatch_v2"] = set(result["canteen_task_claim"])
    provider = values.get(58001) if type(values) is dict else None
    valid_clock = _clock(values) is not None and _daily_provider_valid(provider)
    result["canteen_task_refresh"] = set(result["canteen_task_claim"]) if valid_clock else set()
    heroes = provider.get("backhome_hero") if type(provider) is dict else None
    result["canteen_group_meal"] = ({1} if valid_clock and type(heroes) is list and any(
        type(row) is dict and _uint(row.get("archives_id"), positive=True) for row in heroes) else set())
    result['canteen_single_meal'] = set(result['canteen_group_meal'])
    result['canteen_recovery'] = set(result['canteen_group_meal'])
    from . import h09_rhythm_game
    result.update(h09_rhythm_game.allowed_targets(values))
    return result

def validate_response(command, request, response):
    if command == 58154:
        from . import h09_rhythm_game
        return h09_rhythm_game.validate_response(command, request, response)
    if command in (58012, 58024):
        return (type(response) is dict and set(response) == {"result", "entrust"}
                and response["result"] == 0 and type(response["entrust"]) is dict
                and response["entrust"].get("pos") == request.get("pos"))
    if command == 58138:
        if type(response) is not dict or set(response) != {"result", "fatigue_list"} or response["result"] != 0 or type(response["fatigue_list"]) is not list:
            return False
        rows = response["fatigue_list"]
        return (all(type(row) is dict and set(row) == {"archives_id", "fatigue"}
                    and _uint(row["archives_id"], positive=True) and _uint(row["fatigue"]) for row in rows)
                and len({row["archives_id"] for row in rows}) == len(rows))
    if command in (58100, 58102):
        return type(response) is dict and response == {"result": 0}
    return _claim_validate_response(command, request, response)

def response_for_transition(command, request, txn, dto):
    if (type(dto) is not dict or set(dto) != {"response", "notifications"}
            or type(dto["response"]) is not dict or type(dto["notifications"]) is not list):
        _fail("canteen-private-dto-invalid")
    return deepcopy(dto["response"])

def notifications_for_transition(command, txn, dto):
    response_for_transition(command, {}, txn, dto)
    return deepcopy(dto["notifications"])
