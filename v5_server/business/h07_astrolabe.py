"""Replay explicit hero-astrolabe unlock/equip RPCs against frozen 307/321 rules."""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_character_growth as growth
from v5_server.business import h07_character_growth_rules as growth_rules
from v5_server.business import h07_astrolabe_rules as rules


PROVIDER_COMMAND = 14009
TRANSACTION_KINDS = frozenset({
    "astrolabe_unlock", "astrolabe_equip",
    "astrolabe_equip_all", "astrolabe_unload_all",
    "astrolabe_equip_by_list",
})
NOTIFY_PROVIDER = False
NOTIFY_HERO = True
HERO_NOTIFY_EXCLUDED_KINDS = frozenset({"astrolabe_equip_by_list"})
RESULT_ONLY_RESPONSE = True

RULES_DOCUMENT = {
    "astrolabe_rules_sha256": rules.RULES_SHA256,
    "batch_equip": {
        "kind": "astrolabe_equip_by_list",
        "request": "71116 hero_id/astrolabe_id_list[]",
        "response": "71117 result only",
        "action": {
            "source": "AstrolabeAction.lua",
            "source_sha256": "e1af457f508dbae944de78ab393428ca301401223e9f45834bd53ba1a070ea38",
            "trace_sha256": "08a65eee5971f32ad5cf9fe0c013c599825cad270df3760951452afe7b5ec837",
            "prototype": 8,
            "send_pcs": [0, 3, 4, 6, 7],
            "success_callback_prototype": 7,
            "success_check_pc": 0,
            "local_update_pcs": [5, 7, 10],
            "local_notify_pcs": [11, 12, 14, 15, 18],
        },
        "hero_data": {
            "source": "HeroData.lua",
            "source_sha256": "d18ac9a3f7856a31fb1cf9dfb3f0ace3ee5de7c3a030b4b2941b0e1dcee4a507",
            "trace_sha256": "d39a516817e6df6b8a6d2db305e9146bc17e0557ab60d2546ff4edc56e54aecc",
            "prototype": 13,
            "lookup_pcs": [0, 1],
            "replace_using_astrolabe_pc": 2,
            "local_notify_pcs": [3, 4, 6, 7, 9],
            "semantics": "assign the request list in order, including an empty list",
        },
        "ui_and_rules": {
            "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
            "normal_ui_source_sha256": "a97c783532246caa1918f29d26502966d6177d8cbd0aa2566bb5240316d0e354",
            "normal_ui_trace_sha256": "16c7dda51a69c098bf53b1925ae119e1dba0bf73fb0d7a597429dec9801692b9",
            "normal_proxy_source_sha256": "58e320a9cd69e4b64fcd20c01f7d6783fa51456bd41cdae90d5b714e2e7e18a5",
            "normal_proxy_trace_sha256": "7cb9088cecbd562aa1a39adb9139ffaba10b7f39d09913eeb8f84b319a655dbe",
            "normal_ui_batch_call_found": False,
            "normal_proxy_equip_prototypes": [8, 10],
            "astrolabe_tools_source_sha256": "58aaf51bd220182ade3a3b898bf09e3492aedff48727e1a2c375432e8cd197b1",
            "astrolabe_tools_trace_sha256": "f00d3e15ce2e97ec179bc03a37e778cedaffce84690fe9123a599dd01b5234d4",
            "hero_astrolabe_cfg_source_sha256": "0861461bbefb22e761c64c98c4e08df480fdbed8fff0ed25604e9b23dfe4bbca",
            "hero_astrolabe_cfg_trace_sha256": "506d5bc267f069e40555335d7ccb8a53ce5fcbe9fc9424a9a829ab4f0e48d5e3",
            "max_nodes_by_role_type": {"0": 9, "1": 3},
            "server_checks": ["owned hero", "configured node owner", "unlocked nodes", "capacity"],
            "local_policy": {
                "duplicate_node_ids": "reject",
                "identical_ordered_configuration": "success no-op",
                "list_order": "preserve request order",
            },
        },
        "notifications": {
            "client_success_callback_updates_hero_data": True,
            "exclude_kind_from_server_14007": True,
        },
        "evidence_limit": "no successful 71116 server packet is present in the retained decoded captures",
    },
    "condition_1007": {
        "consumer": {
            "source": "CAB-win64/P08Support.lua",
            "source_sha256": "b5c1c80a3408c48b134fd225d9e9c6d3447de26d2145050be7390043658bf65f",
            "trace_sha256": "4b3d785c1bef1e1dd3fd9b81ab24aa6ea96363972ff6b69a503e055fe7004127",
            "branch_evidence_sha256": "feac9b34abe6ef963d7b7c3b71ab1bf4724a26921250487343ee81bbe8acc1ec",
            "definition_count_in_bundle": 1,
            "bundle_assets_scanned": 10267,
            "function": "IsConditionAchieved",
            "compare_pc": 194,
            "branch_pc_range": [195, 214],
            "consumer_expression": "HeroData.GetHeroData(heroId).weapon_info.level >= params[1]",
        },
        "template": {
            "source": "DefalutHeroDataTemplate.lua",
            "source_sha256": "504b85dbc87e0d4fd2ca28fcfe0d86241b0783ae2528238d027192397c11c998",
            "trace_sha256": "fa3423b414f442acc1731be6e9fa52720849853449bc6d4930df2461560235b0",
            "prototype": 1,
            "pc_range": [30, 42],
            "mapping": "base.weapon.exp -> WeaponTools.ExpToLv -> weapon_info.level; exp and breakthrough are copied into weapon_info",
        },
        "server_projection": {
            "provider_field": "14009.hero_info_list[].hero_base_info.weapon.exp",
            "level_helper": "h07_character_growth._weapon_level",
            "growth_rules_sha256": growth_rules.RULES_SHA256,
            "comparison": "derived weapon_info.level >= params[1]",
            "module_level_is_qualification_source": False,
            "strict_types": "weapon is an exact dict; weapon.exp is an exact uint32 int",
        },
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

RPC_SPECS = {
    14026: ("astrolabe_unlock", "p14_pb.cs_14026", "p14_pb.sc_14027",
            {"id", "astrolabe_id"}, set()),
    # Successful current wire requests explicitly carry 1=equip, 2=unload.
    # Never infer a toggle: duplicate equips must not silently unload a node.
    14028: ("astrolabe_equip", "p14_pb.cs_14028", "p14_pb.sc_14029",
            {"id", "astrolabe_id", "operation"}, set()),
    14038: ("astrolabe_equip_all", "p14_pb.cs_14038", "p14_pb.sc_14039",
            {"hero_id", "astrolabe_suit_id"}, set()),
    14040: ("astrolabe_unload_all", "p14_pb.cs_14040", "p14_pb.sc_14041",
            {"hero_id"}, set()),
    71116: ("astrolabe_equip_by_list", "p71_pb.cs_71116", "p71_pb.sc_71117",
            {"hero_id", "astrolabe_id_list"}, {"astrolabe_id_list"}),
}

_UINT32_MAX = 0xFFFFFFFF
# HeroTools.IsSpHero treats role_type 0 as SP. Capacity values are frozen into
# The aggregate rules document also binds the 1007 consumer and its weapon-EXP derivation.
_MAX_NODES = rules.MAX_NODES_BY_ROLE_TYPE
_SUIT_NODES = {}
for _node_id, (_owners, _suit_id, _pos, _pre, _condition, _item_id, _amount) in rules.NODES.items():
    _SUIT_NODES.setdefault(_suit_id, []).append(_node_id)
for _suit_id in _SUIT_NODES:
    _SUIT_NODES[_suit_id].sort(key=lambda node_id: (rules.NODES[node_id][2], node_id))
_HERO_IDS = frozenset(rules.HEROES)
_SUIT_IDS = frozenset(_SUIT_NODES)


def _fail(code: str) -> None:
    raise ValueError("astrolabe-" + code)


def _uint(value: object, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _normalized_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    _kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if set(request) - fields or not (set(fields) - repeated).issubset(request):
        return None
    normalized = dict(request)
    if command == 14028 and (type(normalized.get("operation")) is not int
                             or normalized["operation"] not in (1, 2)):
        return None
    for field in repeated:
        normalized.setdefault(field, [])
    if command in (14026, 14028):
        if (not _uint(normalized.get("id"), 1)
                or not _uint(normalized.get("astrolabe_id"), 1)
                or normalized["astrolabe_id"] not in rules.NODES
                or normalized["id"] not in rules.NODES[normalized["astrolabe_id"]][0]):
            return None
    elif command == 14038:
        if (not _uint(normalized.get("hero_id"), 1)
                or normalized["hero_id"] not in _HERO_IDS
                or not _uint(normalized.get("astrolabe_suit_id"), 1)
                or normalized["astrolabe_suit_id"] not in _SUIT_IDS
                or normalized["astrolabe_suit_id"] not in rules.HEROES[normalized["hero_id"]][4]):
            return None
    elif command == 71116:
        hero_id = normalized.get("hero_id")
        if not _uint(hero_id, 1) or hero_id not in _HERO_IDS:
            return None
        try:
            node_ids = _node_list(
                normalized.get("astrolabe_id_list"), hero_id, "equip-list-invalid",
            )
        except ValueError:
            return None
        capacity = _MAX_NODES.get(rules.HEROES[hero_id][0])
        if capacity is None or len(node_ids) > capacity:
            return None
    elif (not _uint(normalized.get("hero_id"), 1)
          or normalized["hero_id"] not in _HERO_IDS):
        return None
    return normalized


def allowed_targets(values):
    # Ownership, unlocks and conditions are rechecked against the current
    # replayed own-account state. This static allowlist only bounds ledger IDs.
    return {
        "astrolabe_unlock": set(rules.NODES),
        "astrolabe_equip": set(rules.NODES),
        "astrolabe_equip_all": set(_HERO_IDS),
        "astrolabe_unload_all": set(_HERO_IDS),
        "astrolabe_equip_by_list": set(_HERO_IDS),
    }


def _expected(command: int, request: dict):
    if command == 14026:
        node_id = request["astrolabe_id"]
        row = rules.NODES[node_id]
        return "astrolabe_unlock", node_id, [{"id": row[5], "num": row[6]}]
    if command == 14028:
        return "astrolabe_equip", request["astrolabe_id"], []
    if command == 14038:
        return "astrolabe_equip_all", request["hero_id"], []
    if command == 14040:
        return "astrolabe_unload_all", request["hero_id"], []
    if command == 71116:
        return "astrolabe_equip_by_list", request["hero_id"], []
    return None


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}):
        _fail("intent-invalid")
    kind, target_id, items, timestamp, request = (
        transaction["kind"], transaction["target_id"], transaction["items"],
        transaction["timestamp"], transaction["request"],
    )
    if (type(kind) is not str or kind not in TRANSACTION_KINDS
            or not _uint(target_id, 1) or type(items) is not list
            or not _uint(timestamp, 1) or type(request) is not dict):
        _fail("intent-invalid")
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    if command is None:
        _fail("intent-kind-invalid")
    normalized = _normalized_request(command, request)
    if normalized is None or normalized != request:
        _fail("request-invalid")
    expected_kind, expected_target, expected_items = _expected(command, request)
    if (kind != expected_kind or target_id != expected_target
            or items != expected_items):
        _fail("intent-request-mismatch")
    for item in items:
        if (type(item) is not dict or set(item) != {"id", "num"}
                or not _uint(item.get("id"), 1) or not _uint(item.get("num"), 1)):
            _fail("intent-items-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, 1):
        return None
    kind, target_id, items = _expected(command, normalized)
    candidate = {"kind": kind, "target_id": target_id, "items": items,
                 "timestamp": now, "request": normalized}
    try:
        validate_intent(candidate)
    except ValueError:
        return None
    return candidate


def _hero_rows(own: object) -> dict[int, dict]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("heroes-invalid")
    result = {}
    for row in own["hero_info_list"]:
        base = row.get("hero_base_info") if type(row) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id, 1) or hero_id in result:
            _fail("heroes-invalid")
        result[hero_id] = row
    return result


def _owned_hero(heroes: dict[int, dict], hero_id: int) -> dict:
    if hero_id not in _HERO_IDS:
        _fail("hero-unconfigured")
    row = heroes.get(hero_id)
    if row is None or row.get("unlock") != 1:
        _fail("hero-unowned")
    return row


def _node_for_hero(hero_id: int, node_id: int):
    row = rules.NODES.get(node_id)
    if row is None:
        _fail("node-unconfigured")
    if hero_id not in row[0]:
        _fail("node-owner-mismatch")
    return row


def _node_list(value: object, hero_id: int, code: str) -> list[int]:
    if type(value) is not list:
        _fail(code)
    result = []
    seen = set()
    for node_id in value:
        if not _uint(node_id, 1) or node_id in seen:
            _fail(code)
        _node_for_hero(hero_id, node_id)
        seen.add(node_id)
        result.append(node_id)
    return result


def _hero_astrolabe_state(hero_id: int, hero: dict):
    base = hero.get("hero_base_info")
    if type(base) is not dict:
        _fail("hero-state-invalid")
    # 14009 owns the wire-side `unlock_astrolabe` field. HeroData converts it
    # into the internal `unlocked_astrolabe` name after decoding; transaction
    # replay must keep the provider shape that the codec accepts.
    unlocked = _node_list(base.get("unlock_astrolabe", []), hero_id, "unlocked-state-invalid")
    using = _node_list(base.get("using_astrolabe", []), hero_id, "using-state-invalid")
    # An equipped node is necessarily unlocked; older wire snapshots can omit
    # the private unlock list while still carrying the public equipped list.
    unlocked_set = set(unlocked) | set(using)
    role_type = rules.HEROES[hero_id][0]
    capacity = _MAX_NODES.get(role_type)
    if capacity is None:
        _fail("hero-type-unsupported")
    if len(using) > capacity:
        _fail("using-state-over-capacity")
    return base, unlocked_set, using, capacity


def already_equipped(own, request):
    """An omitted list in an old save represents an empty configuration."""
    hero_id = request["hero_id"]
    hero = _owned_hero(_hero_rows(own), hero_id)
    _, _, using, _ = _hero_astrolabe_state(hero_id, hero)
    return using == request["astrolabe_id_list"]


def _teaching_clear(values: dict, hero_id: int, stage_id: int) -> bool:
    provider = values.get(47003)
    if type(provider) is not dict or type(provider.get("hero_teaching_list")) is not list:
        _fail("teaching-provider-unavailable")
    matches = [row for row in provider["hero_teaching_list"]
               if type(row) is dict and row.get("hero_id") == hero_id]
    if len(matches) > 1:
        _fail("teaching-provider-invalid")
    if not matches:
        return False
    stages = matches[0].get("stage_list")
    if type(stages) is not list:
        _fail("teaching-provider-invalid")
    stage_rows = [row for row in stages if type(row) is dict and row.get("id") == stage_id]
    if len(stage_rows) > 1:
        _fail("teaching-provider-invalid")
    if not stage_rows:
        return False
    clear_times = stage_rows[0].get("clear_times")
    if not _uint(clear_times):
        _fail("teaching-provider-invalid")
    return clear_times > 0


def _chapter_clear(values: dict, stage_id: int) -> bool:
    provider = values.get(24009)
    if type(provider) is not dict or type(provider.get("user_chapter_list")) is not list:
        _fail("chapter-provider-unavailable")
    matches = [row for row in provider["user_chapter_list"]
               if type(row) is dict and row.get("id") == stage_id]
    if not matches:
        return False
    clear_times = []
    for row in matches:
        value = row.get("clear_times")
        if not _uint(value):
            _fail("chapter-provider-invalid")
        clear_times.append(value)
    return max(clear_times) > 0


def _skill_rows(hero: dict) -> dict[int, int]:
    base = hero.get("hero_base_info")
    rows = base.get("skill") if type(base) is dict else None
    if type(rows) is not list:
        _fail("skill-state-invalid")
    result = {}
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("skill_id"), 1)
                or not _uint(row.get("skill_level")) or row["skill_id"] in result):
            _fail("skill-state-invalid")
        result[row["skill_id"]] = row["skill_level"]
    return result


def _skill_additions(hero_id: int, hero: dict) -> dict[int, int]:
    base = hero["hero_base_info"]
    star = base.get("star")
    if not _uint(star):
        _fail("hero-state-invalid")
    template = rules.HEROES[hero_id][2]
    additions = {}
    for stage, bonuses in rules.STAR_BONUSES.get(template, ()):
        if stage > star:
            continue
        for skill_id, amount in bonuses:
            additions[skill_id] = additions.get(skill_id, 0) + amount
    return additions


def _condition(condition_id: int, hero_id: int, own: dict, values: dict,
               heroes: dict[int, dict], *, task_only: bool = False) -> bool:
    if condition_id == 0:
        return True
    rule = rules.CONDITIONS.get(condition_id)
    if rule is None:
        _fail("condition-unconfigured")
    kind, params = rule
    if kind == 1008:
        if params or hero_id not in rules.HEROES:
            _fail("condition-unconfigured")
        if task_only:
            return True
        stage_id = rules.HEROES[hero_id][3]
        if not _uint(stage_id, 1):
            return False
        return _teaching_clear(values, hero_id, stage_id)
    if kind == 1011:
        if len(params) != 1 or not _uint(params[0], 1):
            _fail("condition-unconfigured")
        if task_only:
            return True
        return _chapter_clear(values, params[0])
    if len(params) != 1 or not _uint(params[0]):
        _fail("condition-unconfigured")
    threshold = params[0]
    hero = _owned_hero(heroes, hero_id)
    base = hero.get("hero_base_info")
    if type(base) is not dict:
        _fail("hero-state-invalid")
    if kind == 1002:
        skill_rows = _skill_rows(hero)
        additions = _skill_additions(hero_id, hero)
        actual = sum(level + additions.get(skill_id, 0)
                     for skill_id, level in skill_rows.items())
    elif kind == 1004:
        clear_times = hero.get("clear_times")
        if not _uint(clear_times):
            _fail("hero-state-invalid")
        # GameSetting.mastery_level_max.value[1] is 100 in the frozen client.
        actual = min(clear_times, 100)
    elif kind == 1007:
        weapon = base.get("weapon")
        exp = weapon.get("exp") if type(weapon) is dict else None
        if not _uint(exp):
            _fail("hero-state-invalid")
        actual = growth._weapon_level(exp)
    elif kind == 1009:
        skill_rows = _skill_rows(hero)
        additions = _skill_additions(hero_id, hero)
        # HeroTools.GetExSkillId is the frozen formula hero_id * 1000 + 209.
        ex_skill = hero_id * 1000 + 209
        actual = skill_rows.get(ex_skill, 0) + additions.get(ex_skill, 0)
    elif kind == 1010:
        actual = base.get("break_level")
        if not _uint(actual):
            _fail("hero-state-invalid")
    else:
        _fail("condition-unsupported")
    return actual >= threshold


def _apply_preview(transaction: dict, own: dict, values: dict, *, task_only: bool):
    validate_intent(transaction)
    if type(own) is not dict or type(values) is not dict:
        _fail("projection-invalid")
    heroes = _hero_rows(own)
    request = transaction["request"]
    trial_own = deepcopy(own)
    trial_heroes = _hero_rows(trial_own)
    costs = {}
    hero_id = request.get("id", request.get("hero_id"))
    if transaction["kind"] in ("astrolabe_unlock", "astrolabe_equip"):
        node_id = request["astrolabe_id"]
        node = _node_for_hero(hero_id, node_id)
    else:
        node_id = None
        node = None
    hero = _owned_hero(trial_heroes, hero_id)
    base, unlocked, using, capacity = _hero_astrolabe_state(hero_id, hero)
    # If an older 14009 snapshot omitted unlock_astrolabe, an equipped node
    # still proves its unlocked state. Materialize that fact before any unload
    # operation so unloading cannot erase it from later replay decisions.
    base["unlock_astrolabe"] = sorted(unlocked)

    if transaction["kind"] == "astrolabe_unlock":
        if node_id in unlocked:
            return None, trial_own, {}, {}
        prerequisite = node[3]
        if prerequisite and prerequisite not in unlocked:
            _fail("prerequisite-unmet")
        if not _condition(node[4], hero_id, trial_own, values, trial_heroes, task_only=task_only):
            _fail("condition-unmet")
        item_id, amount = node[5], node[6]
        if item_id != 2 or not _uint(amount, 1):
            _fail("cost-unconfigured")
        unlocked.add(node_id)
        base["unlock_astrolabe"] = sorted(unlocked)
        costs[item_id] = amount
    elif transaction["kind"] == "astrolabe_equip":
        if request["operation"] == 2:
            base["using_astrolabe"] = [value for value in using if value != node_id]
        elif node_id not in using:
            if node_id not in unlocked:
                _fail("node-locked")
            if len(using) >= capacity:
                _fail("capacity-exceeded")
            using.append(node_id)
            base["using_astrolabe"] = using
    elif transaction["kind"] == "astrolabe_equip_all":
        suit_id = request["astrolabe_suit_id"]
        suite = [candidate for candidate in _SUIT_NODES[suit_id]
                 if hero_id in rules.NODES[candidate][0]]
        if not suite or any(candidate not in unlocked for candidate in suite):
            _fail("suit-not-fully-unlocked")
        if len(suite) > capacity:
            _fail("capacity-exceeded")
        if using != suite:
            base["using_astrolabe"] = suite
    elif transaction["kind"] == "astrolabe_equip_by_list":
        equipped = _node_list(
            request["astrolabe_id_list"], hero_id, "equip-list-invalid",
        )
        if len(equipped) > capacity:
            _fail("capacity-exceeded")
        if any(candidate not in unlocked for candidate in equipped):
            _fail("node-locked")
        if using != equipped:
            base["using_astrolabe"] = equipped
    elif transaction["kind"] == "astrolabe_unload_all":
        if using:
            base["using_astrolabe"] = []
    else:
        _fail("intent-kind-invalid")
    return None, trial_own, costs, {}


class Projector:
    def __init__(self, values):
        # Astrolabe state lives on each hero's own 14009 record. This module
        # intentionally never snapshots or renders a provider overlay.
        self._provider = None

    def preview(self, transaction, own, values, *, shared=False):
        """Strictly preview a request, including 24009/47003 condition checks."""
        _trial, own_candidate, costs, refunds = _apply_preview(
            transaction, own, values, task_only=False,
        )
        return copy(self), own_candidate, costs, refunds

    def preview_for_tasks(self, transaction, own, values, *, shared=True):
        """Replay a previously account-validated intent without seed-only progress.

        The task-only projector may see only the final 24009 wire packet. It
        still enforces static ownership, unlock, predecessor, fee and state
        invariants, but it skips external stage-teaching/chapter-clear checks;
        full account replay always calls strict ``preview`` first.
        """
        _trial, own_candidate, costs, refunds = _apply_preview(
            transaction, own, values, task_only=True,
        )
        return copy(self), own_candidate, costs, refunds

    def apply(self, transaction, own, values, balances, sources):
        if (type(own) is not dict or type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        _trial, candidate, costs, _refunds = _apply_preview(
            transaction, own, values, task_only=False,
        )
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, amount in costs.items():
            current, source = balances.get(item_id, 0), sources.get(item_id)
            if (not _uint(current) or current < amount or source not in (None, 15009)
                    or (item_id in balances and source != 15009)
                    or type(values.get(15009)) is not dict):
                _fail("inventory-insufficient-or-invalid")
            next_balances[item_id], next_sources[item_id] = current - amount, 15009
        own.clear()
        own.update(candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return []

    def render_into(self, values):
        if type(values) is not dict:
            _fail("render-invalid")
        return values
