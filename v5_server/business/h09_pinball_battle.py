"""Hella Pinball's Boss trial through the existing battle-session lease.

This bridge owns no storage. Entry only validates and issues a transient lease;
the win path previews the single Pinball role transaction and lets the existing
battle batch perform the only CAS.
"""
from copy import deepcopy

from v5_server.business import h09_pinball as engine
from v5_server.business import h09_pinball_adapter as adapter
from v5_server.business import h09_pinball_battle_rules as rules
from v5_server.business import h09_pinball_projector as mode
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.network.battle_report import ModeReport


STAGES = frozenset({5300105})
STAGE_ID = 5300105
BOSS_STAGE_ID = 40605
ACTIVITY_ID = 3840801
HERO_ID = 235
HERO_TYPE = 2
MODE = "pinball"


def reserved(common):
    """Reserve this battle type and destination from all generic handlers."""
    return type(common) is dict and (
        common.get("type") == 603
        or type(common.get("dest")) is int and common["dest"] in STAGES
    )


def _reject(code):
    raise BattleSessionError("pinball-battle-" + code)


def _validate_common(values, state, common, player_id):
    if type(common) is not dict:
        _reject("common-invalid")
    expected = {
        "type": 603,
        "dest": STAGE_ID,
        "activity_id": ACTIVITY_ID,
        "battle_times": 1,
        "index": 0,
        "battle_vs": 305,
        "cooperate_unique_skill_id": 0,
    }
    for field, value in expected.items():
        actual = common.get(field, 0 if field == "index" else None)
        if type(actual) is not int or actual != value:
            _reject("entry-invalid")
    level = common.get("cooperate_unique_skill_level")
    if type(level) is not int or level not in (0, 1):
        _reject("entry-invalid")
    opts = common.get("opts", [])
    if type(opts) is not list or opts:
        _reject("entry-invalid")

    refs = common.get("hero_list")
    if type(refs) is not list or len(refs) != 1:
        _reject("team-invalid")
    ref = refs[0]
    if (type(ref) is not dict or set(ref) - {"hero_id", "hero_type", "owner_id"}
            or type(ref.get("hero_id")) is not int or ref["hero_id"] != HERO_ID
            or type(ref.get("hero_type")) is not int or ref["hero_type"] != HERO_TYPE
            or type(ref.get("owner_id", 0)) is not int
            or ref.get("owner_id", 0) not in (0, player_id)):
        _reject("team-invalid")

    # The existing mode helper is the sole Mimir ownership/loadout validator.
    from v5_server.business.h09_polyhedron_battle import _mimir
    _mimir(common, values)

    stage_id, _battle = engine.battle_entry_stage(state, common["dest"], common["activity_id"])
    if stage_id != BOSS_STAGE_ID:
        _reject("boss-stage-invalid")


def build_player(values, state, common, player_id, *, channel, server):
    """Build the exact system-hero player body for the single Pinball Boss."""
    if type(player_id) is not int or not 0 < player_id < 1 << 64:
        _reject("player-invalid")
    for value in (channel, server):
        if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
            _reject("location-invalid")
    if type(values) is not dict:
        _reject("values-invalid")

    _validate_common(values, state, common, player_id)
    user = values.get(12009)
    level = user.get("user_level") if type(user) is dict else None
    if type(level) is not int or not 0 <= level <= 0xFFFFFFFF:
        _reject("user-level-invalid")

    return {"player_info": {"player_id": player_id, "player_battle_info": {
        "channel": channel,
        "server": server,
        "level": level,
        "hero_list": [rules.trial_hero()],
    }}}


def _business_error(error):
    return isinstance(error, (BattleSessionError, engine.PinballError))


def enter(connection, frame, request, sessions):
    from v5_server.business.h08_seizure_battle import _batch, _failure

    session = None
    try:
        if (type(request) is not dict
                or type(request.get("is_restarted_battle")) is not int
                or request["is_restarted_battle"] != 0):
            _reject("restart-unsupported")

        plan = connection._plan
        if not adapter.available(plan):
            _reject("sql-required")
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now)
        config = connection._base._broker._config
        player = build_player(observed["values"], observed["state"],
                              request.get("common_info"), config.user_id,
                              channel=config.channel_id, server=config.server_id)
        projector = observed["projector"]
        if type(projector) is not mode.Projector:
            _reject("projector-invalid")

        session = sessions.issue(
            connection,
            config.user_id,
            stage_id=STAGE_ID,
            mode=MODE,
            selection_snapshot={},
            wire_dest=STAGE_ID,
        )
        if (session.owner is not connection or session.player_id != config.user_id
                or type(session.battle_id) is not int or not 0 < session.battle_id < 1 << 52
                or session.stage_id != STAGE_ID or session.wire_dest != STAGE_ID
                or type(session.battle_times) is not int or session.battle_times != 1
                or session.mode != MODE):
            _reject("lease-invalid")
        session.hero_ids = (HERO_ID,)
        session.selection_snapshot = {
            "owner": connection,
            "player_id": config.user_id,
            "bid": session.battle_id,
            "mode": MODE,
            "save_id": adapter.context(plan)["save_id"],
            "activity_id": ACTIVITY_ID,
            "stage_id": STAGE_ID,
            "before_projector": deepcopy(projector.__dict__),
        }
        rows = [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0,
                "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1",
                "battle_server_port": str(plan._battle_udp_port),
            }}),
        ]
        return _batch(connection, frame, rows)
    except Exception as error:
        if session is not None:
            sessions.cancel(session)
        if _business_error(error):
            return _failure(connection, frame)
        raise


def _validate_selection(connection, session, plan):
    selected = session.selection_snapshot
    config = connection._base._broker._config
    if (type(selected) is not dict
            or selected.get("owner") is not connection
            or selected.get("player_id") != config.user_id
            or session.owner is not connection
            or session.player_id != config.user_id
            or selected.get("bid") != session.battle_id
            or session.mode != MODE or selected.get("mode") != MODE
            or session.stage_id != STAGE_ID or selected.get("stage_id") != STAGE_ID
            or selected.get("activity_id") != ACTIVITY_ID
            or session.hero_ids != (HERO_ID,)
            or type(session.battle_times) is not int or session.battle_times != 1
            or session.wire_dest != STAGE_ID
            or type(selected.get("before_projector")) is not dict):
        _reject("selection-invalid")
    if selected.get("save_id") != adapter.context(plan)["save_id"]:
        _reject("selection-invalid")
    return selected


def _settled_projector(projector, dto):
    if (type(dto) is not dict or set(dto) != {"effects", "changed", "state"}
            or type(dto["effects"]) is not dict
            or type(dto["changed"]) is not bool
            or type(dto["state"]) is not dict):
        _reject("projector-response-invalid")
    if (dto["effects"].get("action") != engine.ACTION_BOSS_FINISH
            or dto["effects"].get("items") != []
            or dto["changed"] is not True):
        _reject("projector-response-invalid")

    settled = deepcopy(projector)
    settled._state = deepcopy(dto["state"])
    settled._provider = engine.render(dto["state"])
    settled._provider_updates = {}
    settled._effects = deepcopy(dto["effects"])
    settled._changed = dto["changed"]
    settled.validate_current()
    return settled


def _cached_result(session):
    response = session.response
    if (type(response) is not tuple or not response
            or type(response[-1]) is not tuple or len(response[-1]) != 3
            or response[-1][0] != 54033
            or response[-1][1] != "p54_pb.sc_54033"):
        _reject("cached-response-invalid")
    return deepcopy(response[-1])


def settle(connection, frame, session, sessions):
    from v5_server.business.h08_seizure_battle import _batch, _failure

    try:
        plan = connection._plan
        if not adapter.available(plan):
            _reject("sql-required")
        selected = _validate_selection(connection, session, plan)
        settings, now = plan._settings_store.snapshot(), plan._now()
        observed = adapter.observe(plan, settings, now)
        projector = observed["projector"]
        if type(projector) is not mode.Projector:
            _reject("projector-invalid")

        if session.settled:
            if projector.__dict__ != selected.get("settled_projector"):
                _reject("receipt-stale")
            return _batch(connection, frame, [_cached_result(session)])

        if projector.__dict__ != selected["before_projector"]:
            _reject("selection-stale")
        report = session.report
        if type(report) is not ModeReport:
            _reject("report-not-ready")
        if report.battle_id != session.battle_id or report.player_id != session.player_id:
            _reject("report-identity-invalid")

        result = {
            "battle_id": session.battle_id,
            "result": report.outcome,
            "dest": STAGE_ID,
            "timestamp": now,
            "clear_times": int(report.outcome == 1),
            "target_times": 1,
            "use_seconds": report.elapsed_ms // 1000,
            "star_list": [],
            "all_drop_list": [{"battle_times": 1, "gain_list": [], "extra_list": []}],
            "hero_id_list": [HERO_ID],
        }
        rows = []
        transaction = revision = None
        settled = projector
        if report.outcome == 1:
            transaction, dto, notes, _values = adapter.preview(
                plan,
                settings,
                now,
                engine.ACTION_BOSS_FINISH,
                {"stage_id": BOSS_STAGE_ID, "barrier_id": STAGE_ID,
                 "from_battle": True, "win": True},
                observation=observed,
            )
            settled = _settled_projector(projector, dto)
            rows.extend(notes)
            revision = settings["revision"]
        rows.append((54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result}))
        if transaction is None:
            frames = _batch(connection, frame, rows)
        else:
            frames = _batch(connection, frame, rows, transaction=transaction, revision=revision)
        selected["settled_projector"] = deepcopy(settled.__dict__)
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except Exception as error:
        if _business_error(error):
            return _failure(connection, frame)
        raise


__all__ = ["STAGES", "reserved", "build_player", "enter", "settle"]
