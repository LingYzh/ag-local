"""Manual and sweep settlement for 联防协议, native PC stage type 61."""
from __future__ import annotations

from copy import deepcopy
from secrets import randbelow

from . import h08_item_use as timed
from . import h09_pt_scroll as mode
from . import h09_pt_scroll_rules as rules
from .h07_account_snapshot import InitializationError
from .h07_gear_rpc import next_instance_ids
from .h07_role_transactions import inventory_notification
from .h08_battle_session import BattleSessionError
from .h08_resource_battle_rpc import _team
from .h08_seizure_battle import _account_state, _batch
from v5_server.network.battle_report import ModeReport
from v5_server.network.codec import CodecError


def reserved(common):
    return type(common) is dict and common.get("type") == 61


def _failure(connection, frame):
    command = {54030: 54031, 54032: 54033, 54038: 54039}[frame.command]
    return _batch(connection, frame, [(command, f"p54_pb.sc_{command}", {"result": 2})])


def _entry(connection, request, *, sweep):
    common = request.get("common_info")
    if not reserved(common) or common.get("opts", []) or (
            not sweep and request.get("is_restarted_battle") != 0):
        raise BattleSessionError("pt-scroll-entry-invalid")
    aid, dest, times = common.get("activity_id"), common.get("dest"), common.get("battle_times", 1)
    if (type(aid) is not int or aid not in rules.CATALOG or type(dest) is not int
            or str(dest) not in rules.CATALOG[aid]["stages"] or type(times) is not int or not 1 <= times <= 10):
        raise BattleSessionError("pt-scroll-stage-invalid")
    plan, now = connection._plan, connection._plan._now()
    settings = plan._settings_store.snapshot()
    values, balances, _ = _account_state(plan, settings, now)
    if not rules.is_open(values, aid, now):
        raise BattleSessionError("pt-scroll-activity-closed")
    state = values[76151]["activities"][str(aid)]
    stage = rules.CATALOG[aid]["stages"][str(dest)]
    if sweep and stage["stage_id"] not in state["clear_stage_list"]:
        raise BattleSessionError("pt-scroll-sweep-before-clear")
    cost_id, unit = stage["cost"]
    if cost_id in rules.TIMED_ITEM_ACTIVITY:
        owner = plan._sqlite_runtime.role_state["gear_projectors"].get(timed.REPLAY_KEY)
        balance = sum(r["num"] for r in timed.active_material_rows(owner, now) if r["id"] == cost_id)
    else:
        balance = balances.get(cost_id, 0)
    if balance < unit * times:
        raise BattleSessionError("pt-scroll-entry-resource-insufficient")
    player, heroes = _team(connection, values, common)
    snap = {"save_id": plan._sqlite_runtime.store.save_id, "activity_id": aid, "dest": dest,
            "times": times, "stage_mode": stage["mode"], "stage_type": 61, "window_end": state["window_end"]}
    return snap, player, heroes, (now, settings, values, balances)


def enter(connection, frame, request, sessions):
    session = None
    try:
        snap, player, heroes, _ = _entry(connection, request, sweep=False)
        stage = rules.CATALOG[snap["activity_id"]]["stages"][str(snap["dest"])]
        config = connection._base._broker._config
        session = sessions.issue(connection, config.user_id, stage_id=stage["stage_id"],
                                 wire_dest=snap["dest"], mode="pt_scroll", selection_snapshot=snap)
        session.hero_ids = heroes
        return _batch(connection, frame, [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {"result": 0, "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1", "battle_server_port": str(connection._plan._battle_udp_port)}}),
        ])
    except (ValueError, KeyError, TypeError, InitializationError, CodecError):
        if session is not None:
            sessions.cancel(session)
        return _failure(connection, frame)


def _clear(connection, frame, snap, battle_id, heroes, elapsed_ms, dead, context, *, player_info=None):
    plan = connection._plan
    now, settings, values, balances = context
    aid, dest, times = snap["activity_id"], snap["dest"], snap["times"]
    stage = rules.CATALOG[aid]["stages"][str(dest)]
    progress = values[76151]["activities"][str(aid)]
    selected = progress["up_select"] if progress["pool_id"] == rules.rotation(aid, now)["id"] else 0
    tx = mode.make_battle_transaction(aid, dest, battle_id, now, times=times, heroes=list(heroes),
        mode=stage["mode"], elapsed_ms=elapsed_ms, dead_count=dead, up_select=selected,
        reserve=lambda count: next_instance_ids(plan, settings, count, namespace="equip"),
        first_clear=stage["stage_id"] not in progress["clear_stage_list"], activity_verified=True)
    transactions = [tx]
    cost_id, amount = stage["cost"]
    if cost_id in rules.TIMED_ITEM_ACTIVITY:
        transactions.append({"kind": "timed_material_spend", "target_id": 1, "timestamp": now, "items": [],
                             "request": {"id": cost_id, "num": amount * times}})
    groups = tx["request"]["drop_groups"]
    activities = values[11001]["activity_list"]
    timed_rows = rules.timed_material_rows(groups, activities, now, aid)
    if timed_rows:
        transactions.append(timed.make_timed_material_transaction(timed_rows, now))
    candidate = deepcopy(settings)
    candidate["role_transactions"].extend(transactions)
    after, after_balances, sources = _account_state(plan, candidate, now)
    rows = mode.state_notifications(values[76151], after[76151], aid, activities, now)
    rows.extend(mode.material_notifications(plan, transactions[1:], values[14009], values))
    changed = {item for item in balances.keys() | after_balances.keys()
               if balances.get(item, 0) != after_balances.get(item, 0)}
    if changed:
        rows.append(inventory_notification(changed, after_balances, sources, after))
    allocated = set(tx["request"]["equipment_uids"])
    if allocated:
        equipment = [dict({k: r[k] for k in ("equip_id", "prefab_id", "enchant_slot_list", "race") if k in r}, num=1)
                     for r in after[13009]["equip_list"] if r["equip_id"] in allocated]
        if len(equipment) != len(allocated):
            raise BattleSessionError("pt-scroll-equipment-grant-invalid")
        rows.append((17023, "p17_pb.sc_17023", {"equip_list": equipment}))
    sweep = player_info is not None
    response = {"result": 0, "battle_result": {"battle_id": 0 if sweep else battle_id, "result": 1,
        "dest": dest, "timestamp": now, "clear_times": times, "target_times": times,
        "use_seconds": elapsed_ms // 1000, "star_list": [], "hero_id_list": list(heroes),
        "all_drop_list": [{"battle_times": i, "gain_list": group, "extra_list": []}
                          for i, group in enumerate(groups, 1)]}}
    if sweep:
        response["player_info"] = player_info
    command = 54039 if sweep else 54033
    rows.append((command, f"p54_pb.sc_{command}", response))
    frames = _batch(connection, frame, rows, transaction=transactions, revision=settings["revision"])
    return frames, rows


def settle(connection, frame, session, sessions):
    try:
        plan = connection._plan
        snap, report = session.selection_snapshot, session.report
        if (session.owner is not connection or type(snap) is not dict
                or snap["save_id"] != plan._sqlite_runtime.store.save_id or type(report) is not ModeReport
                or report.battle_id != session.battle_id or report.player_id != session.player_id):
            raise BattleSessionError("pt-scroll-report-invalid")
        if session.settled:
            return _batch(connection, frame, deepcopy(session.response))
        now = plan._now()
        settings = plan._settings_store.snapshot()
        values, balances, _ = _account_state(plan, settings, now)
        if not rules.is_open(values, snap["activity_id"], now) or snap["window_end"] and now >= snap["window_end"]:
            raise BattleSessionError("pt-scroll-activity-closed")
        if report.outcome == 1:
            frames, rows = _clear(connection, frame, snap, session.battle_id, session.hero_ids,
                                  report.elapsed_ms, report.enemy_dead_num or 0, (now, settings, values, balances))
        else:
            result = {"battle_id": session.battle_id, "result": report.outcome, "dest": snap["dest"],
                      "timestamp": now, "clear_times": 0, "target_times": snap["times"],
                      "use_seconds": report.elapsed_ms // 1000, "star_list": [],
                      "hero_id_list": list(session.hero_ids), "all_drop_list": []}
            rows = [(54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result})]
            frames = _batch(connection, frame, rows)
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, InitializationError, CodecError):
        return _failure(connection, frame)


def sweep(connection, frame, request):
    try:
        snap, player, heroes, context = _entry(connection, request, sweep=True)
        frames, _ = _clear(connection, frame, snap, randbelow((1 << 52) - 1) + 1, heroes, 0, 0,
                           context, player_info=player["player_info"])
        return frames
    except (ValueError, KeyError, TypeError, InitializationError, CodecError):
        return _failure(connection, frame)
