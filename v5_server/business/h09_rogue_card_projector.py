"""Role-ledger projector for RogueCard (activity 4142701).

The client owns the card algorithm and score. This projector owns the forum,
challenge unlocks, active battle leases, durable snapshots and settlement
collections. It has no SQL, clock, RNG, wallet or task-table authority.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from . import h09_rogue_card_rules as rules


PROVIDER_COMMAND = rules.PROVIDER_COMMAND
REPLAY_KEY = rules.REPLAY_KEY
TRANSACTION_KINDS = rules.TRANSACTION_KINDS
RPC_SPECS = rules.RPC_SPECS
NO_TASK_EFFECT = rules.NO_TASK_EFFECT
DEPENDENCY_PROVIDER_COMMANDS = rules.DEPENDENCY_PROVIDER_COMMANDS
EXTRA_PROVIDER_COMMANDS = rules.EXTRA_PROVIDER_COMMANDS
RENDER_LAST = rules.RENDER_LAST
MAX_STATE_BYTES = rules.MAX_STATE_BYTES
RULES_DOCUMENT = rules.RULES_DOCUMENT
RULES_SHA256 = rules.RULES_SHA256

_STATE_FIELDS = frozenset({"version", "save_id", "provider", "runs", "statistics"})
_RUN_FIELDS = frozenset({"phase", "battle_id", "stage_id", "thread_id", "deck", "diff",
                         "save", "rollback", "receipt"})
_STAT_FIELDS = frozenset({"counters", "wins", "offsets"})
_COUNTER_FIELDS = {
    "use_card_num": "411010",
    "discard_num": "411011",
    "use_gold_num": "411012",
    "use_enhance_num": "411013",
    "gain_joker_num": "411014",
    "use_a_num": "411015",
}


def _fail(code):
    rules.fail(code)


def _is_uint(value, *, positive=False, maximum=0xFFFFFFFF):
    return type(value) is int and int(positive) <= value <= maximum


def _tree(value, *, label="state"):
    active = set()

    def visit(node, depth):
        if depth > 64:
            _fail(label + "-invalid")
        typ = type(node)
        if typ in (type(None), bool, int, str):
            return
        if typ not in (list, dict):
            _fail(label + "-invalid")
        ident = id(node)
        if ident in active:
            _fail(label + "-invalid")
        active.add(ident)
        try:
            if typ is list:
                for item in node:
                    visit(item, depth + 1)
            else:
                for key, item in node.items():
                    if type(key) not in (str, int):
                        _fail(label + "-invalid")
                    visit(item, depth + 1)
        finally:
            active.remove(ident)

    visit(value, 0)
    rules.canonical_bytes(value)


def _default_provider():
    return {
        "story": {"thread_id": 0, "thread_state": 0, "battle_id": 0,
                  "finish_thread_list": [], "like_thread_list": [],
                  "post_thread_list": [], "view_thread_list": []},
        "challenge": {"deck": 0, "diff": 0, "state": 0, "battle_id": 0,
                      "status_list": []},
        "gather_card_list": [],
        "gather_enhance_list": [],
        "gather_weal_woe_list": [],
    }


def _provider_check(provider):
    if type(provider) is not dict:
        _fail("provider-invalid")
    _tree(provider)
    for branch in ("story", "challenge"):
        value = provider.get(branch)
        if value is not None and type(value) is not dict:
            _fail("provider-invalid")
    for field in ("gather_card_list", "gather_enhance_list", "gather_weal_woe_list"):
        value = provider.get(field)
        if value is not None and (type(value) is not list
                or any(not _is_uint(item) for item in value)):
            _fail("provider-invalid")
    return provider


def _ensure_branch(provider, name):
    branch = provider.get(name)
    if branch is None:
        branch = {}
        provider[name] = branch
    if type(branch) is not dict:
        _fail("provider-invalid")
    return branch


def _list(provider, name, field):
    branch = _ensure_branch(provider, name) if name else provider
    value = branch.get(field)
    if value is None:
        return []
    if type(value) is not list:
        _fail("provider-invalid")
    return value


def _post(thread_id):
    rules.uint(thread_id, "thread-id", positive=True)
    return rules.CFG["posts"].get(str(thread_id))


def _stage(stage_id):
    rules.uint(stage_id, "stage-id", positive=True)
    return rules.CFG["stages"].get(str(stage_id))


def _current_stat(provider, deck):
    rows = _list(provider, "challenge", "status_list")
    matches = [row for row in rows if type(row) is dict and row.get("deck") == deck]
    if len(matches) > 1:
        _fail("challenge-status-invalid")
    return matches[0] if matches else None


def _mode_name(battle_type):
    if type(battle_type) is int and battle_type == 1:
        return "story"
    if type(battle_type) is int and battle_type == 2:
        return "challenge"
    _fail("battle-type-invalid")


def _fresh_run(*, phase="idle", stage_id=0, battle_id=0, thread_id=0, deck=0, diff=0):
    return {"phase": phase, "battle_id": battle_id, "stage_id": stage_id,
            "thread_id": thread_id, "deck": deck, "diff": diff,
            "save": None, "rollback": None, "receipt": None}


def _adopt_run(provider, name):
    branch = provider.get(name) or {}
    if name == "story":
        bid = branch.get("battle_id", 0)
        tid = branch.get("thread_id", 0)
        post = _post(tid) if _is_uint(tid, positive=True) else None
        stage_id = post.get("balatro_id", 0) if post else 0
        if (_is_uint(bid, positive=True, maximum=(1 << 64) - 1)
                and branch.get("thread_state") == 3
                and post is not None and post.get("type") == 1
                and _is_uint(stage_id, positive=True)):
            return _fresh_run(phase="active", battle_id=bid, stage_id=stage_id, thread_id=tid)
        return _fresh_run(phase="expired", battle_id=bid if _is_uint(bid) else 0,
                          stage_id=stage_id if _is_uint(stage_id) else 0,
                          thread_id=tid if _is_uint(tid) else 0)
    bid = branch.get("battle_id", 0)
    deck, diff = branch.get("deck", 0), branch.get("diff", 0)
    if (_is_uint(bid, positive=True, maximum=(1 << 64) - 1)
            and branch.get("state") == 1
            and _is_uint(deck, positive=True) and str(deck) in rules.CFG["decks"]
            and _is_uint(diff) and str(diff) in rules.CFG["difficulties"]):
        return _fresh_run(phase="active", battle_id=bid, stage_id=201, deck=deck, diff=diff)
    return _fresh_run(phase="expired", battle_id=bid if _is_uint(bid) else 0,
                      stage_id=201, deck=deck if _is_uint(deck) else 0,
                      diff=diff if _is_uint(diff) else 0)


def _validate_stats(value):
    if type(value) is not dict or set(value) != _STAT_FIELDS:
        _fail("statistics-invalid")
    counters, wins, offsets = value["counters"], value["wins"], value["offsets"]
    if type(counters) is not dict or type(wins) is not dict or type(offsets) is not dict:
        _fail("statistics-invalid")
    for condition, count in counters.items():
        if type(condition) is not str or not condition.isdecimal() or not _is_uint(count):
            _fail("statistics-invalid")
    for pair, count in wins.items():
        if type(pair) is not str or pair.count(":") != 1 or not _is_uint(count):
            _fail("statistics-invalid")
    for task_id, count in offsets.items():
        if type(task_id) is not str or not task_id.isdecimal() or not _is_uint(count):
            _fail("statistics-invalid")


def _validate_state(state):
    if (type(state) is not dict or set(state) != _STATE_FIELDS
            or type(state.get("version")) is not int or state.get("version") != 1):
        _fail("state-invalid")
    rules.require_save_id(state.get("save_id"))
    _provider_check(state.get("provider"))
    runs = state.get("runs")
    if type(runs) is not dict or set(runs) != {"story", "challenge"}:
        _fail("state-invalid")
    for name, run in runs.items():
        if type(run) is not dict or set(run) != _RUN_FIELDS:
            _fail("state-invalid")
        if run["phase"] not in {"idle", "intro", "active", "won", "done", "interrupted", "expired"}:
            _fail("state-invalid")
        for field in ("battle_id", "stage_id", "thread_id", "deck", "diff"):
            if not _is_uint(run[field], maximum=(1 << 64) - 1 if field == "battle_id" else 0xFFFFFFFF):
                _fail("state-invalid")
        for field in ("save", "rollback", "receipt"):
            if run[field] is not None and type(run[field]) is not dict:
                _fail("state-invalid")
    _validate_stats(state.get("statistics"))
    _tree(state)
    return state


def _ensure_state(provider, save_id):
    provider = deepcopy(provider) if provider is not None else _default_provider()
    _provider_check(provider)
    if provider.get("story") is None:
        provider["story"] = {}
    if provider.get("challenge") is None:
        provider["challenge"] = {}
    state = {
        "version": 1,
        "save_id": rules.require_save_id(save_id),
        "provider": provider,
        "runs": {"story": _adopt_run(provider, "story"),
                 "challenge": _adopt_run(provider, "challenge")},
        "statistics": {"counters": {}, "wins": {}, "offsets": {}},
    }
    return _validate_state(state)


def _set(provider, branch, field, value):
    target = _ensure_branch(provider, branch) if branch else provider
    target[field] = value


def _append_unique(provider, branch, field, value):
    values = _list(provider, branch, field)
    if value not in values:
        values.append(value)
        _set(provider, branch, field, values)


def _finish_post(provider, thread_id):
    current = _list(provider, "story", "finish_thread_list")
    if thread_id in current:
        return False
    _append_unique(provider, "story", "finish_thread_list", thread_id)
    return True


def _collect(provider, info):
    if type(info) is not dict:
        _fail("settle-info-invalid")
    for source, target, catalog in (
        ("use_item_id", "gather_card_list", "cards"),
        ("enhance_id", "gather_enhance_list", "enhances"),
        ("weal_woe_id", "gather_weal_woe_list", "weal_woe"),
    ):
        values = info.get(source, [])
        if values is None:
            values = []
        if (type(values) is not list
                or any(type(item) is not int or item < 0
                       or (item != 0 and str(item) not in rules.CFG[catalog]) for item in values)):
            _fail("collection-invalid")
        for item in values:
            if item:
                _append_unique(provider, None, target, item)


def _capture_task_offsets(state, values):
    if type(values) is not dict:
        return
    provider = values.get(28001)
    if type(provider) is not dict:
        return
    rows = provider.get('assignment_list', [])
    if type(rows) is not list:
        _fail('task-provider-invalid')
    from . import h09_rogue_card_task_rules as task_rules
    selected = [deepcopy(row) for row in rows
                if type(row) is dict and type(row.get('id')) is int
                and row['id'] in task_rules.TASK_IDS]
    if selected:
        task_rules.capture_offsets(state, selected)


def _statistics(state, info, *, battle_type, won, deck=0, diff=0):
    if type(info) is not dict:
        _fail("settle-info-invalid")
    counters = state["statistics"]["counters"]
    gains = {}
    for field, condition in _COUNTER_FIELDS.items():
        value = info.get(field, 0)
        if not _is_uint(value, maximum=0x7FFFFFFF):
            _fail("statistics-invalid")
        gains[condition] = value
    hand_count = len(rules.CFG["hand_types"])
    contain = info.get("hand_type_contain_num", [])
    if contain is None:
        contain = []
    if (type(contain) is not list or len(contain) not in (0, hand_count)
            or any(not _is_uint(item) for item in contain)):
        _fail("hand-type-statistics-invalid")
    gains["411016"] = contain[-3] if contain else 0
    gains["411017"] = contain[-4] if contain else 0
    for condition, value in gains.items():
        if value > 0xFFFFFFFF - counters.get(condition, 0):
            _fail("statistics-overflow")
        counters[condition] = counters.get(condition, 0) + value
    if battle_type == 2 and won:
        key = f"{deck}:{diff}"
        if state["statistics"]["wins"].get(key, 0) == 0xFFFFFFFF:
            _fail("statistics-overflow")
        state["statistics"]["wins"][key] = state["statistics"]["wins"].get(key, 0) + 1


def _challenge_unlock(provider, deck, diff):
    deck_cfg = rules.CFG["decks"].get(str(deck))
    if deck_cfg is None or str(diff) not in rules.CFG["difficulties"]:
        _fail("challenge-parameters-invalid")
    condition = rules.CFG["conditions"].get(str(deck_cfg.get("condition")))
    if condition:
        args = condition.get("params")
        if type(args) is not list or not args:
            _fail("challenge-condition-invalid")
        kind = condition.get("type")
        if kind == 12701:
            unlocked = args[0] in _list(provider, "story", "finish_thread_list")
        elif kind == 12702 and len(args) == 2:
            row = _current_stat(provider, args[0])
            unlocked = row is not None and row.get("max_diff", 0) >= args[1]
        else:
            _fail("challenge-condition-unsupported")
        if not unlocked:
            _fail("challenge-locked")
    status = _current_stat(provider, deck)
    cleared = status.get("max_diff", 0) if status is not None else 0
    if type(cleared) is not int or not 0 <= cleared <= 0xFFFFFFFF or diff > cleared + 1:
        _fail("challenge-difficulty-locked")


def _save_check(provider, run, battle_type, saved):
    if type(saved) is not dict or saved.get("stage_id") != run["stage_id"]:
        _fail("save-stage-invalid")
    _tree(saved, label="save")
    if battle_type == 2:
        branch = provider.get("challenge") or {}
        deck = saved.get("deck_id") or branch.get("deck", 0)
        diff = saved.get("difficulty") or branch.get("diff", 0)
        if type(deck) is not int or deck != branch.get("deck") or type(diff) is not int or diff != branch.get("diff"):
            _fail("save-challenge-invalid")
    probe = deepcopy(provider)
    _collect(probe, saved.get("settle_data") or {})


def _require_active(state, battle_id, battle_type):
    name = _mode_name(battle_type)
    run = state["runs"][name]
    branch = state["provider"].get(name) or {}
    provider_id = branch.get("battle_id", 0)
    if (not _is_uint(battle_id, positive=True, maximum=(1 << 64) - 1)
            or battle_id != provider_id or battle_id != run["battle_id"]
            or run["phase"] != "active"):
        _fail("battle-expired")
    return name, run


def _apply_intent(before, intent, timestamp, values):
    name = intent["action"]
    body = intent["body"]
    state = deepcopy(before)
    provider = state["provider"]
    _capture_task_offsets(state, values)
    result = {"result": {"result": 0}, "post_finished": False}
    changed = False

    if name in ("begin", "reback"):
        thread_id = rules.uint(body.get("thread_id"), "thread-id", positive=True)
        post = _post(thread_id)
        if post is None or post.get("type") != 1:
            _fail("post-invalid")
        if post.get("pre_id") and post["pre_id"] not in _list(provider, "story", "finish_thread_list"):
            _fail("post-locked")
        story = _ensure_branch(provider, "story")
        story.update(thread_id=thread_id, thread_state=1, battle_id=0)
        _append_unique(provider, "story", "post_thread_list", thread_id)
        state["runs"]["story"] = _fresh_run(phase="intro", stage_id=post.get("balatro_id", 0), thread_id=thread_id)
        if not post.get("balatro_id"):
            result["post_finished"] = _finish_post(provider, thread_id)
            story.update(thread_id=0, thread_state=0, battle_id=0)
            state["runs"]["story"]["phase"] = "done"
        changed = True
    elif name == "story":
        thread_id = rules.uint(body.get("thread_id"), "thread-id", positive=True)
        story_id = rules.uint(body.get("story_id", 0), "story-id")
        index = rules.uint(body.get("story_id_index"), "story-index")
        post = _post(thread_id)
        if post is None or index not in (1, 2) or story_id != post.get("story_id" + str(index)):
            _fail("story-invalid")
        story = _ensure_branch(provider, "story")
        if thread_id in _list(provider, "story", "finish_thread_list") and story.get("thread_id") != thread_id:
            return before, {"action": name, "body": deepcopy(body), "post_finished": False,
                            "response": result["result"], "unchanged": True}
        if story.get("thread_id") != thread_id:
            _fail("story-thread-mismatch")
        if index == 1:
            if story.get("thread_state") not in (1, 2, 3):
                _fail("story-phase-invalid")
            if post.get("balatro_id") == 0:
                result["post_finished"] = _finish_post(provider, thread_id)
                story.update(thread_state=0, thread_id=0, battle_id=0)
                state["runs"]["story"] = _fresh_run(phase="done", thread_id=thread_id)
            elif story.get("thread_state") < 3:
                story["thread_state"] = 2
        else:
            if thread_id not in _list(provider, "story", "finish_thread_list"):
                _fail("post-not-finished")
            story.update(thread_state=0, thread_id=0, battle_id=0)
            state["runs"]["story"] = _fresh_run(phase="done", thread_id=thread_id)
        changed = True
    elif name == "like":
        thread_id = rules.uint(body.get("thread_id"), "thread-id", positive=True)
        post = _post(thread_id)
        if post is None:
            _fail("post-invalid")
        if post.get("pre_id") and post["pre_id"] not in _list(provider, "story", "finish_thread_list"):
            _fail("post-locked")
        values = _list(provider, "story", "like_thread_list")
        if thread_id in values:
            values.remove(thread_id)
        else:
            values.append(thread_id)
        _set(provider, "story", "like_thread_list", values)
        changed = True
    elif name == "view":
        thread_id = rules.uint(body.get("thread_id"), "thread-id", positive=True)
        post = _post(thread_id)
        if post is None:
            _fail("post-invalid")
        if post.get("pre_id") and post["pre_id"] not in _list(provider, "story", "finish_thread_list"):
            _fail("post-locked")
        if thread_id not in _list(provider, "story", "view_thread_list"):
            _append_unique(provider, "story", "view_thread_list", thread_id)
            changed = True
    elif name == "enter":
        stage_id = rules.uint(body.get("stage_id"), "stage-id", positive=True)
        stage = _stage(stage_id)
        if stage is None:
            _fail("stage-invalid")
        battle_id = rules.uint(body.get("battle_id"), "battle-id", positive=True,
                               maximum=(1 << 63) - 1)
        if stage.get("type") == 1:
            story = _ensure_branch(provider, "story")
            thread_id = story.get("thread_id", 0)
            post = _post(thread_id) if _is_uint(thread_id, positive=True) else None
            if (post is None or post.get("balatro_id") != stage_id
                    or story.get("thread_state") not in (1, 2, 3)):
                _fail("story-stage-mismatch")
            if body.get("deck", 0) or body.get("diff", 0):
                _fail("story-challenge-parameters")
            story.update(thread_state=3, battle_id=battle_id)
            _append_unique(provider, "story", "post_thread_list", thread_id)
            state["runs"]["story"] = _fresh_run(phase="active", battle_id=battle_id,
                stage_id=stage_id, thread_id=thread_id)
        elif stage.get("type") == 2:
            deck = rules.uint(body.get("deck", 0), "deck-id", positive=True)
            diff = rules.uint(body.get("diff", 0), "difficulty")
            _challenge_unlock(provider, deck, diff)
            _ensure_branch(provider, "challenge").update(
                deck=deck, diff=diff, state=1, battle_id=battle_id)
            state["runs"]["challenge"] = _fresh_run(phase="active", battle_id=battle_id,
                stage_id=stage_id, deck=deck, diff=diff)
        else:
            _fail("stage-type-invalid")
        result["result"]["battle_id"] = battle_id
        changed = True
    elif name == "save":
        battle_id = body.get("battle_id")
        battle_type = body.get("battle_type")
        mode, run = _require_active(state, battle_id, battle_type)
        saved = body.get("save_data")
        _save_check(provider, run, battle_type, saved)
        run["save"] = deepcopy(saved)
        state["runs"][mode] = run
        changed = True
    elif name in ("continue", "read"):
        battle_id = body.get("battle_id")
        battle_type = body.get("battle_type")
        mode, run = _require_active(state, battle_id, battle_type)
        if type(run.get("save")) is not dict:
            _fail("save-missing")
        result["result"].update(battle_id=battle_id, save_data=deepcopy(run["save"]))
        if name == "continue" and type(run.get("rollback")) is dict:
            result["result"]["save_rollback"] = deepcopy(run["rollback"])
    elif name == "rollback":
        battle_id = body.get("battle_id")
        battle_type = body.get("battle_type")
        mode, run = _require_active(state, battle_id, battle_type)
        if battle_type != 1:
            _fail("challenge-rollback-unsupported")
        checkpoint = body.get("save_rollback")
        _save_check(provider, run, battle_type, checkpoint)
        run["rollback"] = deepcopy(checkpoint)
        state["runs"][mode] = run
        changed = True
    elif name == "interrupt":
        battle_id = body.get("battle_id")
        battle_type = body.get("battle_type")
        mode_name = _mode_name(battle_type)
        previous = state["runs"][mode_name]
        if (previous.get("phase") == "interrupted" and previous.get("battle_id") == battle_id
                and type(previous.get("receipt")) is dict):
            return before, {"action": name, "body": deepcopy(body), "post_finished": False,
                            "response": deepcopy(previous["receipt"]), "unchanged": True}
        mode_name, run = _require_active(state, battle_id, battle_type)
        info = deepcopy((run.get("save") or {}).get("settle_data") or {})
        _collect(provider, info)
        _statistics(state, info, battle_type=battle_type, won=False,
                    deck=run["deck"], diff=run["diff"])
        response = {"result": 0, "battle_id": battle_id, "battle_type": battle_type}
        saved_settle = (run.get("save") or {}).get("settle_data")
        if type(saved_settle) is dict:
            response["settle_info"] = deepcopy(saved_settle)
        if mode_name == "story":
            _ensure_branch(provider, "story").update(thread_id=0, thread_state=0, battle_id=0)
        else:
            _ensure_branch(provider, "challenge").update(state=0, battle_id=0)
        run.update(phase="interrupted", save=None, rollback=None, receipt=deepcopy(response))
        state["runs"][mode_name] = run
        result["result"] = response
        changed = True
    elif name == "complete_story":
        thread_id = rules.uint(body.get("thread_id"), "thread-id", positive=True)
        joker_result = rules.uint(body.get("joker_result"), "joker-result")
        info = body.get("info")
        run = state["runs"]["story"]
        story = _ensure_branch(provider, "story")
        if run.get("phase") in ("won", "done") and run.get("thread_id") == thread_id:
            return before, {"action": name, "body": deepcopy(body), "post_finished": False,
                            "response": result["result"], "unchanged": True}
        post = _post(thread_id)
        if (post is None or story.get("thread_id") != thread_id or story.get("thread_state") != 3
                or not _is_uint(story.get("battle_id"), positive=True, maximum=(1 << 64) - 1)
                or run.get("phase") != "active" or run.get("thread_id") != thread_id
                or post.get("balatro_id") != run.get("stage_id") or joker_result != 1):
            _fail("story-settlement-invalid")
        _collect(provider, info or {})
        _statistics(state, info or {}, battle_type=1, won=True)
        result["post_finished"] = _finish_post(provider, thread_id)
        story.update(thread_state=4, battle_id=0)
        run.update(phase="won", save=None, rollback=None, receipt={"result": 0})
        state["runs"]["story"] = run
        changed = True
    elif name == "complete_challenge":
        deck = rules.uint(body.get("deck"), "deck-id", positive=True)
        diff = rules.uint(body.get("diff"), "difficulty")
        info = body.get("info")
        run = state["runs"]["challenge"]
        challenge = _ensure_branch(provider, "challenge")
        if run.get("phase") == "won" and run.get("deck") == deck and run.get("diff") == diff:
            return before, {"action": name, "body": deepcopy(body), "post_finished": False,
                            "response": result["result"], "unchanged": True}
        if (challenge.get("state") != 1
                or not _is_uint(challenge.get("battle_id"), positive=True, maximum=(1 << 64) - 1)
                or run.get("phase") != "active" or challenge.get("deck") != deck
                or challenge.get("diff") != diff or run.get("deck") != deck or run.get("diff") != diff):
            _fail("challenge-settlement-invalid")
        _collect(provider, info or {})
        _statistics(state, info or {}, battle_type=2, won=True, deck=deck, diff=diff)
        row = _current_stat(provider, deck)
        if row is None:
            rows = _list(provider, "challenge", "status_list")
            rows.append({"deck": deck, "max_diff": diff})
            _set(provider, "challenge", "status_list", rows)
        else:
            row["max_diff"] = max(row.get("max_diff", 0), diff)
        challenge.update(state=0, battle_id=0)
        run.update(phase="won", save=None, rollback=None, receipt={"result": 0})
        state["runs"]["challenge"] = run
        changed = True
    else:
        _fail("action-invalid")

    effects = {"action": name, "body": deepcopy(body), "post_finished": result["post_finished"],
               "response": result["result"], "unchanged": not changed}
    return _validate_state(state), effects


def validate_intent(tx):
    if (type(tx) is not dict or set(tx) != {"kind", "target_id", "items", "timestamp", "request"}
            or tx.get("kind") not in TRANSACTION_KINDS
            or type(tx.get("target_id")) is not int or tx["target_id"] != rules.ACTIVITY_ID
            or type(tx.get("items")) is not list or tx["items"] != []
            or type(tx.get("request")) is not dict or set(tx["request"]) != {"intent"}):
        _fail("intent-invalid")
    rules.uint(tx.get("timestamp"), "timestamp", positive=True)
    intent = tx["request"]["intent"]
    if (type(intent) is not dict or set(intent) != {"save_id", "action", "body"}
            or type(intent.get("action")) is not str or type(intent.get("body")) is not dict):
        _fail("intent-invalid")
    rules.require_save_id(intent.get("save_id"))
    if intent["action"] not in {"begin", "reback", "story", "like", "view", "enter", "save",
                                "continue", "read", "interrupt", "rollback", "complete_story",
                                "complete_challenge"}:
        _fail("intent-invalid")
    schemas = {
        "begin": ({"thread_id"}, set()), "reback": ({"thread_id"}, set()),
        "story": ({"thread_id", "story_id", "story_id_index"}, set()),
        "like": ({"thread_id"}, set()), "view": ({"thread_id"}, set()),
        "enter": ({"stage_id", "battle_id"}, {"deck", "diff"}),
        "save": ({"battle_id", "battle_type", "save_data"}, {"check_sum"}),
        "continue": ({"battle_id", "battle_type"}, set()),
        "read": ({"battle_id", "battle_type"}, set()),
        "interrupt": ({"battle_id", "battle_type"}, set()),
        "rollback": ({"battle_id", "battle_type", "save_rollback"}, set()),
        "complete_story": ({"thread_id", "joker_result", "info"}, set()),
        "complete_challenge": ({"deck", "diff", "info"}, set()),
    }
    required, optional = schemas[intent["action"]]
    body = intent["body"]
    if not required.issubset(body) or set(body) - required - optional:
        _fail("intent-invalid")
    for key in ("thread_id", "story_id", "story_id_index", "deck", "diff", "stage_id", "battle_type"):
        if key in body:
            rules.uint(body[key], "intent-" + key)
    for key in ("battle_id",):
        if key in body:
            rules.uint(body[key], "intent-" + key, positive=True, maximum=(1 << 64) - 1)
    for key in ("save_data", "save_rollback"):
        if key in body and type(body[key]) is not dict:
            _fail("intent-invalid")
    if "check_sum" in body and type(body["check_sum"]) is not str:
        _fail("intent-invalid")
    if "info" in body and type(body["info"]) is not dict:
        _fail("intent-invalid")
    _tree(intent)


validate_transaction = validate_intent


def allowed_targets(values):
    provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
    enabled = type(provider) is dict or rules.fresh_policy_enabled(values)
    return {"rogue_card_v1": {rules.ACTIVITY_ID} if enabled else set()}


def _context(values):
    context = values.get(rules.CONTEXT_KEY) if type(values) is dict else None
    if (type(context) is not dict or set(context) != {"version", "save_id"}
            or type(context.get("version")) is not int or context.get("version") != 1):
        _fail("context-invalid")
    return rules.require_save_id(context.get("save_id"))


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values):
        if type(values) is not dict:
            _fail("provider-unavailable")
        raw = values.get(PROVIDER_COMMAND)
        if raw is None and not rules.fresh_policy_enabled(values):
            _fail("provider-unavailable")
        if raw is not None:
            _provider_check(raw)
        self._provider = deepcopy(raw) if raw is not None else _default_provider()
        self._state = None
        self._effects = {}
        self._changed = False

    def validate_current(self):
        if type(self._provider) is not dict:
            _fail("state-invalid")
        _provider_check(self._provider)
        if type(self._effects) is not dict or type(self._changed) is not bool:
            _fail("state-invalid")
        if self._state is None:
            if self._effects or self._changed:
                _fail("state-invalid")
            return
        _validate_state(self._state)
        if self._provider != self._state["provider"]:
            _fail("state-invalid")
        _tree(self._effects)

    def current(self, values, now):
        self.validate_current()
        rules.uint(now, "timestamp", positive=True)
        save_id = _context(values)
        if self._state is None:
            return _ensure_state(self._provider, save_id)
        if self._state["save_id"] != save_id:
            _fail("save-mismatch")
        return deepcopy(self._state)

    def _apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        if (type(own) is not dict or type(balances) is not dict
                or type(sources) is not dict or balances is sources):
            _fail("owner-invalid")
        before = self.current(values, tx["timestamp"])
        intent = tx["request"]["intent"]
        if intent["save_id"] != before["save_id"]:
            _fail("save-mismatch")
        after, effects = _apply_intent(before, intent, tx["timestamp"], values)
        changed = after != before
        trial = deepcopy(self)
        trial._state = after
        trial._provider = deepcopy(after["provider"])
        trial._effects = effects
        trial._changed = changed
        trial.validate_current()
        return trial, deepcopy(balances), deepcopy(sources)

    def preview(self, tx, own, values, balances, sources):
        return self._apply(tx, own, values, balances, sources)

    def apply(self, tx, own, values, balances, sources):
        trial, _balances, _sources = self._apply(tx, own, values, balances, sources)
        self.__dict__.update(trial.__dict__)
        return []

    def private_response_dto(self):
        self.validate_current()
        return {"effects": deepcopy(self._effects), "changed": self._changed,
                "state": deepcopy(self._state)}

    def private_state_dto(self):
        self.validate_current()
        return deepcopy(self._state)

    def render_into(self, values):
        if type(values) is not dict:
            _fail("values-invalid")
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values):
        if type(values) is not dict:
            _fail("values-invalid")
        values[PROVIDER_COMMAND] = self._provider
        return values


def make_intent(projector, action, body, now, values):
    if type(projector) is not Projector or type(action) is not str or type(body) is not dict:
        _fail("intent-invalid")
    rules.uint(now, "timestamp", positive=True)
    intent = {"save_id": _context(values), "action": action, "body": deepcopy(body)}
    tx = {"kind": "rogue_card_v1", "target_id": rules.ACTIVITY_ID,
          "items": [], "timestamp": now, "request": {"intent": intent}}
    validate_intent(tx)
    projector.preview(tx, {}, values, {}, {})
    return tx


__all__ = [
    "PROVIDER_COMMAND", "REPLAY_KEY", "TRANSACTION_KINDS", "RPC_SPECS", "NO_TASK_EFFECT",
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "RENDER_LAST", "MAX_STATE_BYTES",
    "RULES_DOCUMENT", "RULES_SHA256", "Projector", "allowed_targets", "validate_intent",
    "validate_transaction", "make_intent",
]
