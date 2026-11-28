"""Project zero-cost story replays and configured no-drop 10300 battle clears."""
from __future__ import annotations

from copy import copy
from v5_server.business.h07_gear_rpc import clone_provider_value as deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_prologue_rules as prologue_rules
from v5_server.business import h08_story_rules as rules
from v5_server.business import h07_character_growth_rules as growth_rules


PROVIDER_COMMAND = 24009
TRANSACTION_KINDS = frozenset({"chapter_story_replay", "chapter_battle", "chapter_mainline_clear"})
NO_TASK_EFFECT = True
TASK_TRANSACTION_KINDS = frozenset({"chapter_battle", "chapter_mainline_clear"})
RESULT_ONLY_RESPONSE = True
RPC_SPECS: dict = {}
EXTRA_PROVIDER_COMMANDS = (46011,)
LEGACY_MAINLINE_STORY_REPLAY_FALLBACKS = frozenset({
    1030306, 1010601, 1010607, 1010811,
    1010911, 1010912, 1011001, 1011018, 1011019,
})
_UINT32_MAX = 0xFFFF_FFFF
_UINT64_MAX = 0xFFFF_FFFF_FFFF_FFFF
_FATIGUE_COMMAND = 15009
_ACCOUNT_EXP_COMMAND = 23009
_CHAPTER_BATTLE_TASKS = frozenset({
    6007, 6009, 71003, 81005, 81007, 81008, 100012,
})
_CHAPTER_CLEAR_TASKS = frozenset({6002, 6004})
# Never expand this set: historical chapter_battle intents retain the original
# cost/EXP semantics even after the official first-clear contract is enabled.
LEGACY_BATTLE_STAGES = frozenset(range(1030001, 1030007))
RESURRECTION_STAGES = frozenset(
    stage_id for stage_id, row in rules.MAINLINE_STAGES.items()
    if row.get("resurrection_cost", 0) > 0
)
RESURRECTION_STAR_STAGES = frozenset(
    stage_id for stage_id, row in rules.MAINLINE_STAGES.items()
    if any(condition[0] in (13, 14) for condition in row.get("star_conditions", ()))
)
RESURRECTION_REPORT_STAGES = RESURRECTION_STAGES | RESURRECTION_STAR_STAGES
HIT_COUNT_STAGES = frozenset(stage for stage, row in rules.ordinary.STAGE_RULES.items()
                             if any(cond[0] == 3 for cond in row["star_conditions"]))
CHAPTER_FIVE_RESURRECTION_STAGES = frozenset(
    stage_id for stage_id in RESURRECTION_STAGES
    if 1030501 <= stage_id <= 1030508
)
CHAPTER_SIX_RESURRECTION_STAGES = frozenset(
    stage_id for stage_id in RESURRECTION_STAGES
    if 1010601 <= stage_id <= 1010613
)
CHAPTER_SEVEN_EIGHT_RESURRECTION_STAGES = frozenset(
    stage_id for stage_id in RESURRECTION_STAGES
    if 1010701 <= stage_id <= 1010811
)
CHAPTER_SEVEN_EIGHT_RESURRECTION_REPORT_STAGES = frozenset(
    stage_id for stage_id in RESURRECTION_REPORT_STAGES
    if 1010701 <= stage_id <= 1010811
)
CHAPTER_NINE_TEN_RESURRECTION_REPORT_STAGES = frozenset(
    stage_id for stage_id in RESURRECTION_REPORT_STAGES
    if 1010901 <= stage_id <= 1011019
)
CHAPTER_ELEVEN_RESURRECTION_REPORT_STAGES = frozenset(
    stage_id for stage_id in RESURRECTION_REPORT_STAGES if 1011101 <= stage_id <= 1011119
)
MISSING_RESURRECTION_ZERO_STAGES = (
    CHAPTER_FIVE_RESURRECTION_STAGES | CHAPTER_SIX_RESURRECTION_STAGES
    | CHAPTER_SEVEN_EIGHT_RESURRECTION_REPORT_STAGES
    | CHAPTER_NINE_TEN_RESURRECTION_REPORT_STAGES
    | CHAPTER_ELEVEN_RESURRECTION_REPORT_STAGES
    | (RESURRECTION_REPORT_STAGES & rules.ordinary.BATTLES.keys())
)

RULES_DOCUMENT = {
    "format": 3,
    "story_rules_sha256": rules.RULES_SHA256,
    "prologue_rules_sha256": prologue_rules.RULES_SHA256,
    "owned_hero_growth_rules_sha256": growth_rules.RULES_SHA256,
    "chapter_eleven_fall_count": {
        "stage_id": 1011118,
        "condition": [10, 8],
        "policy": "opcode 132 nested field 6, omitted scalar zero on a validated report; old transactions without a counter retain an unmet star",
    },
    "chapter_battle_policy": {
        "stages": sorted(LEGACY_BATTLE_STAGES),
        "successful_outcome_only": 1,
        "request_fields": ["battle_id", "outcome", "elapsed_ms", "dead_count"],
        "progress": "increment clear_times; 3 ordered 0/1 star flags are monotonic OR",
        "missing_target_row": "zero progress; create row on successful settlement",
        "stage_prerequisites": "all configured predecessor clear_times >= 1, checked at entry and preview",
        "cost": {"item_id": 4, "amount": 10, "source": 15009},
        "account_exp": 20,
        "hero_exp": 20,
        "drop_lib_id": 0,
        "level_up_refund": "H07 account-level fatigue reward table",
        "fatigue_clock": "15009.last_fatigue_recover_time = transaction.timestamp",
        "task_transaction_kinds": ["chapter_battle"],
        "task_progress": {task_id: 10 for task_id in sorted(_CHAPTER_BATTLE_TASKS)},
    },
    "mainline_policy": {
        "kind": "chapter_mainline_clear",
        "stages": sorted(rules.MAINLINE_STAGES),
        "first_clear": "validated against current 24009; rewards/cost/EXP once",
        "replay": "clear/stars only; no stamina, EXP or drops",
        "legacy_replay_fallback_stages": sorted(LEGACY_MAINLINE_STORY_REPLAY_FALLBACKS),
        "completed_mainline_replay_fallback_stages": sorted(rules.LEGACY_MAINLINE_REPLAY_FALLBACKS),
        "prerequisite_lookup": "unconfigured IDs listed by trusted mainline prerequisite rules may read one existing validated 24009 row; these IDs do not become battle targets",
        "unknown_reward_route": "reject before spending or progress mutation",
        "combat_clear_tasks": {task_id: 1 for task_id in sorted(_CHAPTER_CLEAR_TASKS)},
        "combat_clear_assignment_cfg_sha256": "732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612",
        "combat_clear_task_basis": "AssignmentCfg condition 402 parameter 0, plus observed first/repeat deltas for the bounded combat stages",
        "combat_clear_task_policy": "successful bounded combat first clears and repeats; pure stories have no event; preserve legacy chapter_battle semantics",
        "owned_hero_exp": "1030108 first clear adds configured EXP to raw cumulative EXP up to global maximum, and derives level capped by current break; trial heroes and repeats are unchanged",
        "resurrection_policy": {
            stage_id: {"report_field": 9, "item_id": 2, "fee_each": rules.MAINLINE_STAGES[stage_id].get("resurrection_cost", 0),
                      "successful_replay_charges": True,
                      "charge_only_when_fee_configured": True,
                      "missing_report_field": (
                          "zero only on a structurally complete Chapter 5 ordinary battle UDP report"
                          if stage_id in CHAPTER_FIVE_RESURRECTION_STAGES else
                          "zero only on a structurally complete Chapter 6 ordinary battle UDP report"
                          if stage_id in CHAPTER_SIX_RESURRECTION_STAGES else
                          "zero only on a structurally complete Chapter 7/8 ordinary battle UDP report"
                          if stage_id in CHAPTER_SEVEN_EIGHT_RESURRECTION_REPORT_STAGES else
                          "zero only on a structurally complete Chapter 9/10 ordinary battle UDP report"
                          if stage_id in CHAPTER_NINE_TEN_RESURRECTION_REPORT_STAGES else
                          "zero only on a structurally complete Chapter 11 ordinary battle UDP report"
                          if stage_id in CHAPTER_ELEVEN_RESURRECTION_REPORT_STAGES else
                          "unknown; reject settlement rather than assume zero"
                      ),
                      "condition_13": "resurrect_times == 0",
                      "condition_14": "resurrect_times <= configured limit"}
            for stage_id in sorted(RESURRECTION_REPORT_STAGES)
        },
        "resurrection_fee_stages": sorted(RESURRECTION_STAGES),
        "resurrection_star_stages": sorted(RESURRECTION_STAR_STAGES),
        "chapter_five_missing_resurrection_zero_stages": sorted(CHAPTER_FIVE_RESURRECTION_STAGES),
        "chapter_six_missing_resurrection_zero_stages": sorted(CHAPTER_SIX_RESURRECTION_STAGES),
        "chapter_seven_eight_missing_resurrection_zero_stages": sorted(CHAPTER_SEVEN_EIGHT_RESURRECTION_REPORT_STAGES),
        "chapter_nine_ten_missing_resurrection_zero_stages": sorted(CHAPTER_NINE_TEN_RESURRECTION_REPORT_STAGES),
        "chapter_eleven_missing_resurrection_zero_stages": sorted(CHAPTER_ELEVEN_RESURRECTION_REPORT_STAGES),
        "resurrection_count_policy": "parse and validate field 9 for either configured resurrection fees or star condition 13/14; charge item 2 only when resurrection_cost is configured",
        "resurrection_fee_atomicity": "insufficient item_id 2 rejects the whole settlement before progress, stamina, EXP, or rewards commit",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, maximum: int = _UINT32_MAX, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _fail(reason: str) -> None:
    raise ValueError(f"story-replay-{reason}")


def find_progress(provider: object, stage_id: object) -> dict | None:
    """Return a detached unique progress row for an existing replay stage."""
    if (type(stage_id) is not int or stage_id not in rules.SUPPORTED_STAGE_IDS
            or type(provider) is not dict
            or type(provider.get("user_chapter_list")) is not list):
        return None
    matches = [row for row in provider["user_chapter_list"]
               if type(row) is dict and row.get("id") == stage_id]
    if len(matches) != 1:
        return None
    row = matches[0]
    if (not _uint(row.get("id"), minimum=1)
            or not _uint(row.get("clear_times"))):
        return None
    if ("star_list" in row
            and (type(row["star_list"]) is not list
                 or any(not _uint(star_id) for star_id in row["star_list"]))):
        return None
    return deepcopy(row)


def _legal_battle_provider(provider: object) -> bool:
    if (type(provider) is not dict
            or type(provider.get("user_chapter_list")) is not list):
        return False
    for row in provider["user_chapter_list"]:
        if (type(row) is not dict or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("clear_times"))):
            return False
        stars = row.get("star_list", [])
        if (type(stars) is not list
                or any(not _uint(star) for star in stars)):
            return False
    return True


def _battle_progress_entry(provider: object, stage_id: object, *,
                           allow_unconfigured: bool = False,
                           require_existing: bool = False) -> tuple[dict, int | None] | None:
    if (type(stage_id) is not int
            or (not allow_unconfigured
                and stage_id not in (set(prologue_rules.STAGES) | set(rules.MAINLINE_STAGES)))
            or not _uint(stage_id, minimum=1)
            or not _legal_battle_provider(provider)):
        return None
    rows = provider["user_chapter_list"]
    matches = [(index, row) for index, row in enumerate(rows)
               if row["id"] == stage_id]
    if len(matches) > 1:
        return None
    if not matches:
        if require_existing:
            return None
        return ({"id": stage_id, "clear_times": 0, "star_list": [0, 0, 0]}, None)
    index, source = matches[0]
    stars = source.get("star_list", [])
    if stars == []:
        stars = [0, 0, 0]
    if (type(stars) is not list or len(stars) != 3
            or any(type(star) is not int or star not in (0, 1) for star in stars)):
        return None
    row = deepcopy(source)
    row["star_list"] = list(stars)
    return row, index


def battle_progress(provider: object, stage_id: object) -> dict | None:
    """Return target progress, treating an absent prologue row as zero progress."""
    entry = _battle_progress_entry(provider, stage_id)
    return None if entry is None else entry[0]


def chapter19_open_rows(chapter_rows, user_level, *, after_stage=None):
    """The Chapter 19 location panel only lists stages present in sc_24009."""
    if user_level < 60 or (after_stage is not None and after_stage != 1031830
                           and after_stage not in rules._CHAPTER19_SUPPORTED):
        return []
    known = {}
    for row in chapter_rows:
        known[row['id']] = row['clear_times']
    if not known.get(1031830):
        return []
    result = []
    for stage in rules._CHAPTER19_SUPPORTED:
        if stage in known:
            continue
        prerequisites = rules.MAINLINE_STAGES[stage]['prerequisites']
        if after_stage is not None and after_stage not in prerequisites:
            continue
        if all(known.get(required) for required in prerequisites):
            result.append({'id': stage, 'clear_times': 0, 'star_list': [0, 0, 0]})
    return result


def can_enter_battle(values: object, stage_id: object) -> bool:
    """Check stage availability against current progress, not frozen ACL state."""
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    if not _legal_battle_provider(provider):
        return False
    target = _battle_progress_entry(provider, stage_id)
    if target is None or target[0]["clear_times"] >= _UINT32_MAX:
        return False
    stage = rules.MAINLINE_STAGES.get(stage_id, prologue_rules.STAGES.get(stage_id))
    if stage is None:
        return False
    if (stage_id in rules.LEGACY_MAINLINE_REPLAY_FALLBACKS
            and target[0]["clear_times"] > 0):
        return True
    if stage_id in rules._CHAPTER19_SUPPORTED or stage_id in rules._V2_SUPPORTED:
        user = values.get(12009)
        required_level = (rules._V2_SUPPORTED[stage_id]['level'] if stage_id in rules._V2_SUPPORTED else 60)
        if type(user) is not dict or type(user.get('user_level')) is not int or user['user_level'] < required_level:
            return False
    prerequisites = stage["prerequisites"] + rules.MAINLINE_CHAPTER_PREREQUISITES.get(stage_id, ())
    for prerequisite in prerequisites:
        progress = _battle_progress_entry(provider, prerequisite)
        if progress is None and ((stage_id in rules._V2_SUPPORTED and prerequisite == 1032228)
                                 or (stage_id in rules._CHAPTER19_SUPPORTED and prerequisite == 1031830)):
            matches = [row for row in provider['user_chapter_list'] if row['id'] == prerequisite]
            if len(matches) == 1:
                progress = (matches[0], None)
        elif progress is None and stage_id in rules.MAINLINE_STAGES:
            progress = _battle_progress_entry(
                provider, prerequisite, allow_unconfigured=True, require_existing=True,
            )
        if progress is None or progress[0]["clear_times"] < 1:
            return False
    return True


def allowed_targets(values: object) -> dict[str, set[int]]:
    """Expose seed-frozen ACL targets; battle prerequisites remain dynamic."""
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    replay_targets = set()
    if (type(provider) is dict
            and type(provider.get("user_chapter_list")) is list):
        for stage_id in rules.SUPPORTED_STAGE_IDS:
            progress = find_progress(provider, stage_id)
            if (progress is not None
                    and 1 <= progress["clear_times"] < _UINT32_MAX):
                replay_targets.add(stage_id)
    battle_targets = set(prologue_rules.STAGES) if _legal_battle_provider(provider) else set()
    return {
        "chapter_story_replay": replay_targets,
        "chapter_battle": set(LEGACY_BATTLE_STAGES) if battle_targets else set(),
        "chapter_mainline_clear": set(rules.MAINLINE_STAGES) if _legal_battle_provider(provider) else set(),
    }


def make_transaction(stage_id: int, battle_id: int, now: int) -> dict | None:
    """Build a replay intent; current progress is revalidated by the projector."""
    if (not _uint(stage_id, minimum=1) or stage_id not in rules.SUPPORTED_STAGE_IDS
            or not _uint(battle_id, maximum=_UINT64_MAX, minimum=1)
            or not _uint(now, minimum=1)):
        return None
    transaction = {
        "kind": "chapter_story_replay",
        "target_id": stage_id,
        "items": [],
        "timestamp": now,
        "request": {"battle_id": battle_id},
    }
    validate_intent(transaction)
    return transaction


def make_battle_transaction(stage_id: int, battle_id: int, outcome: int,
                            elapsed_ms: int, dead_count: int, now: int) -> dict | None:
    """Build a successful settlement intent from a server-bound report."""
    if (type(stage_id) is not int or stage_id not in LEGACY_BATTLE_STAGES
            or not _uint(battle_id, maximum=_UINT64_MAX, minimum=1)
            or type(outcome) is not int or outcome != 1
            or not _uint(elapsed_ms) or not _uint(dead_count)
            or not _uint(now, minimum=1)):
        return None
    transaction = {
        "kind": "chapter_battle",
        "target_id": stage_id,
        "items": [],
        "timestamp": now,
        "request": {
            "battle_id": battle_id,
            "outcome": outcome,
            "elapsed_ms": elapsed_ms,
            "dead_count": dead_count,
        },
    }
    validate_intent(transaction)
    return transaction


def make_mainline_transaction(values: dict, stage_id: int, battle_id: int,
                              outcome: int, elapsed_ms: int, dead_count: int,
                              now: int, *, hero_ids: tuple[int, ...] = (),
                              resurrect_times: int | None = None, fall_down_num: int | None = None,
                              hit_count: int | None = None) -> dict | None:
    if stage_id not in rules.MAINLINE_STAGES or not can_enter_battle(values, stage_id):
        return None
    if stage_id in RESURRECTION_REPORT_STAGES:
        if not _uint(resurrect_times):
            return None
    elif resurrect_times is None:
        resurrect_times = 0
    if not _uint(resurrect_times):
        return None
    row = battle_progress(values[PROVIDER_COMMAND], stage_id)
    if row is None:
        return None
    servant_uid = 0
    if stage_id == 1030101 and row["clear_times"] == 0:
        try:
            servant_uid = _next_servant_uid(values)
        except ValueError:
            return None
    request = {"battle_id": battle_id, "outcome": outcome,
               "elapsed_ms": elapsed_ms, "dead_count": dead_count,
               "first_clear": row["clear_times"] == 0,
               "hero_ids": list(hero_ids), "servant_uid": servant_uid}
    if stage_id in RESURRECTION_REPORT_STAGES:
        request["resurrect_times"] = resurrect_times
    if fall_down_num is not None:
        request["fall_down_num"] = fall_down_num
    if stage_id in HIT_COUNT_STAGES:
        request["hit_count"] = hit_count
    transaction = {
        "kind": "chapter_mainline_clear", "target_id": stage_id, "items": [],
        "timestamp": now,
        "request": request,
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    common = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != common
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    kind = transaction["kind"]
    target_id = transaction["target_id"]
    request = transaction["request"]
    if kind == "chapter_story_replay":
        if (not _uint(target_id, minimum=1)
                or target_id not in rules.SUPPORTED_STAGE_IDS
                or type(request) is not dict or set(request) != {"battle_id"}
                or not _uint(request.get("battle_id"),
                             maximum=_UINT64_MAX, minimum=1)):
            _fail("intent-invalid")
        return
    if kind in ("chapter_battle", "chapter_mainline_clear"):
        new = kind == "chapter_mainline_clear"
        fields = {"battle_id", "outcome", "elapsed_ms", "dead_count"}
        if new:
            fields |= {"first_clear", "hero_ids", "servant_uid"}
            if type(target_id) is int and target_id in RESURRECTION_REPORT_STAGES:
                fields.add("resurrect_times")
            if target_id == 1011118 and type(request) is dict and "fall_down_num" in request:
                fields.add("fall_down_num")
                if not _uint(request["fall_down_num"]):
                    _fail("battle-fall-count-invalid")
            if type(target_id) is int and target_id in HIT_COUNT_STAGES:
                fields.add("hit_count")
                if type(request) is not dict or not _uint(request.get("hit_count")):
                    _fail("battle-hit-count-invalid")
        if (type(target_id) is not int or target_id not in (rules.MAINLINE_STAGES if new else LEGACY_BATTLE_STAGES)
                or type(request) is not dict
                or set(request) != fields
                or not _uint(request.get("battle_id"), maximum=_UINT64_MAX, minimum=1)
                or type(request.get("outcome")) is not int or request["outcome"] != 1
                or not _uint(request.get("elapsed_ms"))
                or not _uint(request.get("dead_count"))):
            _fail("battle-intent-invalid")
        if new:
            heroes = request["hero_ids"]
            from v5_server.business.h08_chapter19_map import OWNED_STAGES
            from v5_server.business.h08_chapter_v2_map import OWNED_STAGES as V2_OWNED_STAGES
            hybrid_stages = prologue_rules.CHAPTER_MAINLINE_HYBRID_STAGES
            owned_stages = ({1030108, 1030109} | OWNED_STAGES | V2_OWNED_STAGES
                            | prologue_rules.CHAPTER_MAINLINE_OWNED_STAGES)
            hybrid_open_slots = prologue_rules.CHAPTER_MAINLINE_OPEN_SLOTS
            if (type(request["first_clear"]) is not bool or type(heroes) is not list
                    or len(heroes) > 3
                    or any(not _uint(hero_id, minimum=1) for hero_id in heroes)
                    or len(set(heroes)) != len(heroes)
                    or not _uint(request["servant_uid"], maximum=_UINT64_MAX)
                    or (bool(request["servant_uid"]) != (target_id == 1030101 and request["first_clear"]))
                    or target_id not in (owned_stages | hybrid_stages) and heroes
                    or target_id in owned_stages and not heroes
                    or target_id in hybrid_stages
                    and len(heroes) > hybrid_open_slots[target_id]):
                _fail("mainline-intent-invalid")
            if (target_id in RESURRECTION_REPORT_STAGES
                    and not _uint(request.get("resurrect_times"))):
                _fail("mainline-resurrection-invalid")
        return
    _fail("intent-kind-invalid")


def battle_stars(outcome: int, elapsed_ms: int, dead_count: int, *,
                 stage_id: int | None = None,
                 resurrect_times: int | None = None, fall_down_num: int | None = None,
                 hit_count: int | None = None) -> list[dict[str, int]]:
    """Build the observed 54033 star results for either win or quit reports."""
    if (type(outcome) is not int or outcome not in (1, 3)
            or not _uint(elapsed_ms) or not _uint(dead_count)):
        _fail("battle-report-invalid")
    seconds = elapsed_ms // 1000
    stage = rules.MAINLINE_STAGES.get(stage_id, {})
    if stage_id in RESURRECTION_REPORT_STAGES:
        if not _uint(resurrect_times):
            _fail("battle-resurrection-unreported")
    elif resurrect_times is None:
        resurrect_times = 0
    if "star_conditions" in stage:
        if not _uint(resurrect_times):
            _fail("battle-resurrection-invalid")
        result = []
        for index, condition in enumerate(stage["star_conditions"]):
            kind = condition[0]
            if kind == 8:
                achieved = outcome == 1
            elif kind == 1:
                achieved = dead_count <= condition[1]
            elif kind == 2:
                achieved = dead_count == 0
            elif kind == 3:
                achieved = _uint(hit_count) and hit_count <= condition[1]
            elif kind == 13:
                achieved = resurrect_times == 0
            elif kind == 14:
                achieved = resurrect_times <= condition[1]
            elif kind == 4:
                achieved = elapsed_ms <= condition[1] * 1000
            elif kind == 10 and stage_id == 1011118:
                # Older transactions did not record falls and keep their original result.
                achieved = _uint(fall_down_num) and fall_down_num <= condition[1]
            else:
                _fail("star-condition-unsupported")
            achieved = bool(outcome == 1 and achieved)
            result.append({"star_id": 101 + index, "now_progress": int(achieved),
                           "need_progress": 1, "is_achieve": int(achieved)})
        return result
    limit = stage.get("seconds", 300)
    result = [
        {"star_id": 101, "now_progress": outcome, "need_progress": 1,
         "is_achieve": int(outcome == 1)},
        {"star_id": 102, "now_progress": dead_count, "need_progress": 1,
         "is_achieve": int(dead_count <= 1)},
        {"star_id": 103, "now_progress": seconds, "need_progress": limit,
         "is_achieve": int(seconds <= limit)},
    ]
    return result[:stage.get("stars", 3)]


def account_experience_reward(transaction: object) -> int:
    """Return the fixed account EXP event consumed by TaskProjector."""
    if type(transaction) is not dict or transaction.get("kind") not in TASK_TRANSACTION_KINDS:
        return 0
    validate_intent(transaction)
    if transaction["kind"] == "chapter_mainline_clear":
        return (rules.MAINLINE_STAGES[transaction["target_id"]]["user_exp"]
                if transaction["request"]["first_clear"] else 0)
    return prologue_rules.STAGES[transaction["target_id"]]["user_exp"]


def task_progress(transaction: object, refunds: object) -> dict[int, int]:
    """Return only current configured task deltas for successful 10300 clears."""
    if type(transaction) is not dict or transaction.get("kind") not in TASK_TRANSACTION_KINDS:
        return {}
    validate_intent(transaction)
    if type(refunds) is not dict:
        _fail("task-refunds-invalid")
    cost = (rules.MAINLINE_STAGES[transaction["target_id"]]["cost"]
            if transaction["kind"] == "chapter_mainline_clear" and transaction["request"]["first_clear"]
            else 10 if transaction["kind"] == "chapter_battle" else 0)
    result = {task_id: cost for task_id in _CHAPTER_BATTLE_TASKS} if cost else {}
    from v5_server.business.h08_chapter19_map import TRIAL_STAGES, OWNED_STAGES
    from v5_server.business.h08_chapter_v2_map import TRIAL_STAGES as V2_TRIAL_STAGES, OWNED_STAGES as V2_OWNED_STAGES
    if (transaction["kind"] == "chapter_mainline_clear"
            and (rules.MAINLINE_STAGES[transaction["target_id"]]["stars"] == 3
                 or transaction['target_id'] in TRIAL_STAGES or transaction['target_id'] in OWNED_STAGES
                 or transaction['target_id'] in V2_TRIAL_STAGES or transaction['target_id'] in V2_OWNED_STAGES)):
        result.update({task_id: 1 for task_id in _CHAPTER_CLEAR_TASKS})
    return result


def _level_up_fatigue_refund(values: dict, exp_reward: int) -> int:
    from v5_server.business import h07_task_rewards

    provider = values.get(_ACCOUNT_EXP_COMMAND)
    if type(provider) is not dict or not _uint(provider.get("total_exp")):
        _fail("account-exp-provider-invalid")
    current_exp = provider["total_exp"]
    if current_exp > _UINT32_MAX - exp_reward:
        _fail("account-exp-overflow")
    old_level = h07_task_rewards.level_for_total_exp(current_exp)
    new_level = h07_task_rewards.level_for_total_exp(current_exp + exp_reward)
    if new_level <= old_level:
        return 0
    return sum(h07_task_rewards.FATIGUE_UPGRADE_REWARD[level - 1]
               for level in range(old_level + 1, new_level + 1))


def mainline_rewards(transaction: dict) -> list[dict[str, int]]:
    validate_intent(transaction)
    if transaction["kind"] != "chapter_mainline_clear" or not transaction["request"]["first_clear"]:
        return []
    return [{"id": item_id, "num": amount}
            for item_id, amount in rules.MAINLINE_STAGES[transaction["target_id"]]["rewards"]]


def _hero_reward_routes(own: dict) -> dict[int, str]:
    from v5_server.business.h08_item_grants import _locked_hero_row
    hero_rows = own.get("hero_info_list") if type(own) is dict else None
    if type(hero_rows) is not list:
        _fail("hero-reward-branch-unsupported")
    by_id = {}
    for row in hero_rows:
        base = row.get("hero_base_info") if type(row) is dict else None
        ident = base.get("id") if type(base) is dict else None
        if not _uint(ident, minimum=1) or ident in by_id:
            _fail("hero-reward-branch-unsupported")
        by_id[ident] = row
    result = {}
    for hero_id, max_star in rules.MAX_TRANSCENDED_REWARD_HEROES.items():
        row = by_id.get(hero_id)
        if row is None or row == _locked_hero_row(hero_id):
            result[hero_id] = "new"
        elif (type(row.get("unlock")) is int and row["unlock"] == 1 and
              type(row["hero_base_info"].get("star")) is int and
              row["hero_base_info"]["star"] == max_star):
            result[hero_id] = "fragment"
        else:
            _fail("hero-reward-branch-unsupported")
    return result


def _mainline_reward_routes(transaction: dict, own: dict, values: dict) -> None:
    rewards = mainline_rewards(transaction)
    if any(reward["id"] in rules.MAX_TRANSCENDED_REWARD_HEROES for reward in rewards):
        _hero_reward_routes(own)
    for reward in rewards:
        if reward["id"] in rules.MAX_TRANSCENDED_REWARD_HEROES:
            continue
        if reward["id"] == 2340001:
            if transaction["request"]["servant_uid"] != _next_servant_uid(values):
                _fail("servant-uid-conflict")
            continue
        source = rules.MAINLINE_ITEM_SOURCES.get(reward["id"])
        field = {15009: "currency_list", 17009: "material_list"}.get(source)
        provider = values.get(source)
        if field is None or type(provider) is not dict or type(provider.get(field)) is not list:
            _fail("reward-route-unsupported")


def _mainline_fragment_candidate(transaction: dict, own: dict) -> dict:
    if (transaction["kind"] != "chapter_mainline_clear" or transaction["target_id"] != 1030007
            or not transaction["request"]["first_clear"]):
        return own
    routes = _hero_reward_routes(own)
    result = deepcopy(own)
    from v5_server.business.h08_item_grants import _locked_hero_row
    for hero_id, route in routes.items():
        if route == "new":
            existing = next((row for row in result["hero_info_list"] if row["hero_base_info"]["id"] == hero_id), None)
            if existing is None:
                existing = _locked_hero_row(hero_id)
                result["hero_info_list"].append(existing)
            existing["unlock"] = 1
    from v5_server.business.h07_favor_gifts import ensure_owned_archives
    from v5_server.business.h07_role_archive_rules import sync_archive_unlocks
    ensure_owned_archives(result)
    sync_archive_unlocks(result)
    rows = result.get("piece_list")
    if type(rows) is not list:
        _fail("hero-piece-list-invalid")
    by_id = {}
    for row in rows:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), minimum=1) or not _uint(row.get("num"))
                or row["id"] in by_id):
            _fail("hero-piece-row-invalid")
        by_id[row["id"]] = row
    for hero_id, (_fragment_id, amount) in rules.MAINLINE_HERO_FRAGMENT_REWARDS.items():
        if routes[hero_id] != "fragment":
            continue
        row = by_id.get(hero_id)
        if row is None:
            row = {"id": hero_id, "num": 0}
            rows.append(row)
        if row["num"] > _UINT32_MAX - amount:
            _fail("hero-piece-overflow")
        row["num"] += amount
    return result


def mainline_fragment_notifications(transaction: dict, own: dict, before: dict | None = None) -> list[tuple]:
    """Return the two captured absolute fragment-item updates, never another grant."""
    validate_intent(transaction)
    if (transaction["kind"] != "chapter_mainline_clear" or transaction["target_id"] != 1030007
            or not transaction["request"]["first_clear"]):
        return []
    counts = {row["id"]: row["num"] for row in own["piece_list"]}
    routes = _hero_reward_routes(before) if before is not None else {hero: "fragment" for hero in counts}
    return [(17023, "p17_pb.sc_17023", {"normal_items": [{"id": fragment, "num": counts[hero]}]})
            for hero, (fragment, _amount) in rules.MAINLINE_HERO_FRAGMENT_REWARDS.items()
            if routes.get(hero) == "fragment" and hero in counts]


def _mainline_owned_exp(transaction: dict, own: dict) -> dict:
    request = transaction["request"]
    from v5_server.business.h08_chapter19_map import OWNED_STAGES
    from v5_server.business.h08_chapter_v2_map import OWNED_STAGES as V2_OWNED_STAGES
    from v5_server.business.h08_prologue_rules import (
        CHAPTER_MAINLINE_OWNED_STAGES, CHAPTER_MAINLINE_HYBRID_STAGES,
    )
    if transaction["target_id"] not in (
            {1030108, 1030109} | OWNED_STAGES | V2_OWNED_STAGES
            | CHAPTER_MAINLINE_OWNED_STAGES | CHAPTER_MAINLINE_HYBRID_STAGES) or not request["first_clear"]:
        return own
    from v5_server.business.h07_character_growth import _level_for_exp
    growth = growth_rules
    rows = own.get("hero_info_list")
    if type(rows) is not list:
        _fail("battle-hero-exp-policy-unsupported")
    result = deepcopy(own)
    for hero_id in request["hero_ids"]:
        matches = [row for row in rows if type(row) is dict
                   and type(row.get("hero_base_info")) is dict
                   and row["hero_base_info"].get("id") == hero_id]
        if len(matches) != 1:
            _fail("battle-hero-exp-policy-unsupported")
        row, base = matches[0], matches[0]["hero_base_info"]
        config = growth.HERO_RULES.get(hero_id)
        break_rows = growth.HERO_BREAK_RULES.get(config["race"]) if type(config) is dict else None
        current_break = base.get("break_level", 0)
        level_rule = break_rows.get(current_break) if type(break_rows) is dict and _uint(current_break) else None
        if (type(row.get("unlock")) is not int or row["unlock"] != 1
                or not _uint(base.get("level"), minimum=1)
                or not _uint(base.get("exp"), maximum=growth.HERO_LEVEL_EXP_SUM[-1])
                or type(level_rule) is not dict):
            _fail("battle-hero-exp-policy-unsupported")
        max_level = level_rule["max_level"]
        if _level_for_exp(base["exp"], max_level, growth.HERO_LEVEL_EXP_SUM,
                          "battle-hero-exp-state-invalid") != base["level"]:
            _fail("battle-hero-exp-state-invalid")
        accepted = min(rules.MAINLINE_STAGES[transaction["target_id"]]["hero_exp"],
                       growth.HERO_LEVEL_EXP_SUM[-1] - base["exp"])
        target = next(hero["hero_base_info"] for hero in result["hero_info_list"]
                      if hero["hero_base_info"]["id"] == hero_id)
        target["exp"] = base["exp"] + accepted
        target["level"] = _level_for_exp(target["exp"], max_level, growth.HERO_LEVEL_EXP_SUM,
                                        "battle-hero-exp-state-invalid")
    return result


def _next_servant_uid(values: dict) -> int:
    from v5_server.business.h07_servants import _provider_rows
    try:
        _rows, by_uid = _provider_rows(values.get(46011))
    except ValueError:
        _fail("servant-provider-invalid")
    result = max(by_uid, default=0) + 1
    if result > _UINT64_MAX:
        _fail("servant-uid-overflow")
    return result


class Projector:
    """Replay story and configured chapter clears against one 24009 projector."""

    def __init__(self, values: object):
        source = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(source) if type(source) is dict else None
        fatigue = values.get(_FATIGUE_COMMAND) if type(values) is dict else None
        self._fatigue_provider = deepcopy(fatigue) if type(fatigue) is dict else None
        self._fatigue_dirty = False
        self._settled_battles: dict[int, tuple] = {}
        self._response = {"result": 0}
        self._provider_updates = {}

    def advance(self, now: object) -> None:
        # Neither supported story replay nor the configured chapter rows have a
        # projector-owned wall-clock reset.
        if not _uint(now, minimum=1):
            _fail("clock-invalid")

    def _preview_story(self, transaction: dict, own: dict, values: dict,
                       *, shared: bool) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        if type(source) is not dict:
            _fail("progress-provider-missing")
        provider = deepcopy(source)
        stage_id = transaction["target_id"]
        rows = provider.get("user_chapter_list")
        if type(rows) is not list:
            _fail("progress-list-invalid")
        indexes = [index for index, row in enumerate(rows)
                   if type(row) is dict and row.get("id") == stage_id]
        if len(indexes) != 1:
            _fail("progress-not-unique")

        battle_id = transaction["request"]["battle_id"]
        signature = ("chapter_story_replay", stage_id, transaction["timestamp"])
        previous = self._settled_battles.get(battle_id)
        if previous is not None:
            _fail("battle-duplicate" if previous == signature else "battle-conflict")

        progress = find_progress(provider, stage_id)
        if progress is None:
            _fail("progress-row-invalid")
        clear_times = progress["clear_times"]
        if clear_times < 1:
            _fail("stage-not-cleared")
        if clear_times == _UINT32_MAX:
            _fail("clear-times-overflow")

        row = deepcopy(rows[indexes[0]])
        row["clear_times"] = clear_times + 1
        rows[indexes[0]] = row
        trial = copy(self) if shared else deepcopy(self)
        trial._provider = provider
        if type(self._settled_battles) is dict:
            trial._settled_battles = dict(self._settled_battles)
        else:
            from v5_server.business.h09_runtime_state import copy_index
            trial._settled_battles = copy_index(self._settled_battles)
        trial._settled_battles[battle_id] = signature
        trial._response = {"result": 0}
        trial._provider_updates = {}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def _preview_battle(self, transaction: dict, own: dict, values: dict,
                        *, shared: bool) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        if not _legal_battle_provider(source):
            _fail("progress-provider-invalid")
        stage_id = transaction["target_id"]
        battle_values = dict(values)
        battle_values[PROVIDER_COMMAND] = source
        if not can_enter_battle(battle_values, stage_id):
            _fail("stage-locked-or-invalid")

        row_entry = _battle_progress_entry(source, stage_id)
        if row_entry is None:
            _fail("progress-row-invalid")
        row, row_index = row_entry
        if row["clear_times"] == _UINT32_MAX:
            _fail("clear-times-overflow")

        request = transaction["request"]
        mainline = transaction["kind"] == "chapter_mainline_clear"
        first_clear = row["clear_times"] == 0
        if mainline:
            if request["first_clear"] != first_clear:
                _fail("first-clear-conflict")
            _mainline_reward_routes(transaction, own, values)
        battle_id = request["battle_id"]
        signature = (transaction["kind"], stage_id, transaction["timestamp"],
                     request["outcome"], request["elapsed_ms"], request["dead_count"])
        if "resurrect_times" in request:
            signature += (request["resurrect_times"],)
        if "fall_down_num" in request:
            signature += (request["fall_down_num"],)
        if "hit_count" in request:
            signature += (request["hit_count"],)
        previous = self._settled_battles.get(battle_id)
        if previous is not None:
            _fail("battle-duplicate" if previous == signature else "battle-conflict")

        resurrect_times = request.get("resurrect_times", 0)
        stars = battle_stars(request["outcome"], request["elapsed_ms"], request["dead_count"],
                             stage_id=stage_id if mainline else None,
                             resurrect_times=resurrect_times, fall_down_num=request.get("fall_down_num"),
                             hit_count=request.get("hit_count"))
        row["clear_times"] += 1
        row["star_list"] = [
            int(bool(row["star_list"][index]) or (index < len(stars) and bool(stars[index]["is_achieve"])))
            for index in range(3)
        ]
        provider = deepcopy(source)
        if row_index is None:
            provider["user_chapter_list"].append(row)
        else:
            provider["user_chapter_list"][row_index] = row

        trial = copy(self) if shared else deepcopy(self)
        trial._provider = provider
        if type(self._settled_battles) is dict:
            trial._settled_battles = dict(self._settled_battles)
        else:
            from v5_server.business.h09_runtime_state import copy_index
            trial._settled_battles = copy_index(self._settled_battles)
        trial._settled_battles[battle_id] = signature
        trial._response = {"result": 0}
        trial._provider_updates = {}
        if mainline and first_clear and stage_id == 1030101:
            servants = deepcopy(values[46011])
            servants["servant_list"].append({"uid": request["servant_uid"],
                "id": 2340001, "stage": 1, "is_locked": 0})
            trial._provider_updates = {46011: servants}
        own_candidate = (_mainline_owned_exp(transaction, own) if mainline
                         else own if shared else deepcopy(own))
        if mainline:
            own_candidate = _mainline_fragment_candidate(transaction, own_candidate)
        if not shared and own_candidate is own:
            own_candidate = deepcopy(own)
        stage = rules.MAINLINE_STAGES[stage_id] if mainline else prologue_rules.STAGES[stage_id]
        cost = stage["cost"] if not mainline or first_clear else 0
        exp_reward = account_experience_reward(transaction)
        resurrection_fee = (stage.get("resurrection_cost", 0) * resurrect_times
                            if mainline else 0)
        if resurrection_fee > _UINT32_MAX:
            _fail("resurrection-fee-overflow")
        if mainline and not cost and not exp_reward and not resurrection_fee:
            return trial, own_candidate, {}, {}

        refunds = {}
        costs = {}
        if cost or exp_reward:
            fatigue_source = (self._fatigue_provider if self._fatigue_provider is not None
                              else values.get(_FATIGUE_COMMAND))
            if (type(fatigue_source) is not dict
                    or not _uint(fatigue_source.get("last_fatigue_recover_time"))):
                _fail("fatigue-provider-invalid")
            if transaction["timestamp"] < fatigue_source["last_fatigue_recover_time"]:
                _fail("fatigue-clock-stale")
            fatigue_provider = deepcopy(fatigue_source)
            fatigue_provider["last_fatigue_recover_time"] = transaction["timestamp"]
            fatigue_refund = _level_up_fatigue_refund(values, exp_reward)
            trial._fatigue_provider = fatigue_provider
            trial._fatigue_dirty = True
            refunds = {4: fatigue_refund} if fatigue_refund else {}
            if cost:
                costs[4] = cost
        if resurrection_fee:
            costs[2] = resurrection_fee
        return trial, own_candidate, costs, refunds

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        if transaction["kind"] == "chapter_story_replay":
            return self._preview_story(transaction, own, values, shared=shared)
        return self._preview_battle(transaction, own, values, shared=shared)

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict[str, int]]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources or type(values) is not dict):
            _fail("inventory-invalid")
        trial, _own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if transaction["kind"] == "chapter_mainline_clear":
            from v5_server.business import h07_task_rewards
            next_balances, next_sources = dict(balances), dict(sources)
            for item_id, cost in costs.items():
                expected_source = (_FATIGUE_COMMAND if item_id == 4
                                  else rules.MAINLINE_ITEM_SOURCES.get(item_id))
                if (expected_source is None or next_sources.get(item_id) != expected_source
                        or not _uint(next_balances.get(item_id))):
                    _fail("fatigue-source-invalid" if item_id == 4 else "inventory-source-invalid")
                if next_balances[item_id] < cost:
                    _fail("fatigue-insufficient" if item_id == 4 else "currency-insufficient")
                next_balances[item_id] -= cost
            rewards = mainline_rewards(transaction)
            for item_id, amount in list(refunds.items()) + [(row["id"], row["num"]) for row in rewards]:
                if item_id == 2340001 or item_id in rules.MAX_TRANSCENDED_REWARD_HEROES:
                    continue
                expected = (_FATIGUE_COMMAND if item_id == 4 else rules.MAINLINE_ITEM_SOURCES.get(item_id))
                if expected is None or (item_id in next_sources and next_sources[item_id] != expected):
                    _fail("inventory-source-invalid")
                current = next_balances.get(item_id, 0)
                if not _uint(current) or current > _UINT32_MAX - amount:
                    _fail("inventory-overflow")
                next_balances[item_id] = current + amount
                next_sources[item_id] = expected
            self.__dict__.update(trial.__dict__)
            if _own_candidate is not own:
                own.clear()
                own.update(_own_candidate)
            balances.clear()
            balances.update(next_balances)
            sources.clear()
            sources.update(next_sources)
            return rewards + [{"id": item_id, "num": amount} for item_id, amount in refunds.items()]
        if not costs and not refunds:
            self._provider = trial._provider
            self._provider_updates = trial._provider_updates
            self._settled_battles = trial._settled_battles
            self._response = trial._response
            return []

        from v5_server.business import h07_task_rewards
        item_id = 4
        expected_source = h07_task_rewards.ITEM_SOURCES.get(item_id)
        if expected_source != _FATIGUE_COMMAND or sources.get(item_id) != expected_source:
            _fail("fatigue-source-invalid")
        balance = balances.get(item_id, 0)
        if not _uint(balance):
            _fail("fatigue-balance-invalid")
        cost = costs.get(item_id, 0)
        refund = refunds.get(item_id, 0)
        if balance < cost:
            _fail("fatigue-insufficient")
        updated = balance - cost + refund
        if updated > _UINT32_MAX:
            _fail("fatigue-overflow")

        next_balances = dict(balances)
        next_balances[item_id] = updated
        self._provider = trial._provider
        self._provider_updates = trial._provider_updates
        self._fatigue_provider = trial._fatigue_provider
        self._fatigue_dirty = trial._fatigue_dirty
        self._settled_battles = trial._settled_battles
        self._response = trial._response
        balances.clear()
        balances.update(next_balances)
        return ([{"id": item_id, "num": refund}] if refund else [])

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        if self._fatigue_dirty and self._fatigue_provider is not None:
            values[_FATIGUE_COMMAND] = deepcopy(self._fatigue_provider)
        return values


__all__ = [
    "EXTRA_PROVIDER_COMMANDS",
    "LEGACY_BATTLE_STAGES",
    "NO_TASK_EFFECT",
    "PROVIDER_COMMAND",
    "RESULT_ONLY_RESPONSE",
    "RESURRECTION_STAGES",
    "RESURRECTION_STAR_STAGES",
    "RESURRECTION_REPORT_STAGES",
    "CHAPTER_FIVE_RESURRECTION_STAGES",
    "CHAPTER_SIX_RESURRECTION_STAGES",
    "CHAPTER_SEVEN_EIGHT_RESURRECTION_STAGES",
    "CHAPTER_SEVEN_EIGHT_RESURRECTION_REPORT_STAGES",
    "CHAPTER_NINE_TEN_RESURRECTION_REPORT_STAGES",
    "CHAPTER_ELEVEN_RESURRECTION_REPORT_STAGES",
    "MISSING_RESURRECTION_ZERO_STAGES",
    "RULES_DOCUMENT",
    "RULES_SHA256",
    "LEGACY_MAINLINE_STORY_REPLAY_FALLBACKS",
    "RPC_SPECS",
    "TASK_TRANSACTION_KINDS",
    "TRANSACTION_KINDS",
    "Projector",
    "account_experience_reward",
    "allowed_targets",
    "battle_progress",
    "battle_stars",
    "can_enter_battle",
    "find_progress",
    "make_battle_transaction",
    "make_mainline_transaction",
    "mainline_rewards",
    "make_transaction",
    "task_progress",
    "validate_intent",
]
