"""Local entry, menu, and settlement handlers for two bounded battle modes.

All provider mutations are typed local intents replayed by
``h08_weekly_mode_rules``. UDP outcome, owner, endpoint peer, and report nonce
remain owned by the shared battle session/endpoint path.
"""
from __future__ import annotations

from copy import deepcopy

from v5_server.business import h08_weekly_mode_rules as rules
from v5_server.business.h08_battle_session import BattleSessionError
from v5_server.network.battle_report import PrologueReport
from v5_server.network.codec import CodecError


RPC_COMMANDS = frozenset({44024, 44028, 44030, 45202, 45104, 45102, 45112, 45204, 45106})
_WEEKLY_MODES = frozenset({"black_zone", "dream_reconstruction"})
_PROJECTION_COMMANDS = frozenset({44023, 45101, 45201})


def _soft_failure(connection, frame, response_command: int, response_message: str):
    return connection._encode_owned_rpc_reply(
        frame, response_command, response_message, "weekly_mode_business_rejected",
        response_values={"result": 2},
    )


def _state(plan, settings, now):
    """Read providers through the replayed ledger without touching the seed."""
    from v5_server.business.h07_gear_rpc import _seed_values

    _day, _days, balances, sources = plan._daily_sign_snapshot(
        now, settings, include_role_transactions=False,
    )
    overlays = {}
    _own, balances, sources, _rewards = plan._role_projection(
        now, settings, balances, sources,
        provider_overlays=overlays,
        provider_commands=set(_PROJECTION_COMMANDS),
    )
    values = dict(_seed_values(plan))
    values.update(overlays)
    return values, overlays, balances, sources


def _active_battle(connection):
    sessions = getattr(connection._plan, "_battle_sessions", None)
    session = sessions.current() if sessions is not None else None
    return session if session is not None and not session.settled else None


def initialization_notifications(plan):
    """Restore the selected advance before the client can open its mode UI.

    45101 has no imported seed row, so it supplements the fixed seed batch.
    Sending mode2 without its advance state leaves the frozen view uninitialized.
    """
    store = getattr(plan, "_settings_store", None)
    if store is None:
        return []
    settings = store.snapshot()
    _values, overlays, _balances, _sources = _state(plan, settings, plan._now())
    current = overlays.get(45101)
    if current is None:
        return []
    provider = rules.validate_mode_provider(current)
    return [(45101, "p45_pb.sc_45101", provider)]


def _decode_weekly_request(connection, frame):
    if frame.command in (44024, 44028, 44030):
        return connection._decode_owned_rpc(
            frame, f"p44_pb.cs_{frame.command}", "weekly-black-zone-request-invalid",
            {"difficulty_id"} if frame.command != 44030 else set(),
        )
    if frame.command == 45202:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45202", "weekly-mode-select-invalid", {"select"},
        )
    if frame.command == 45104:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45104", "weekly-boss-select-invalid",
            {"id", "affix_index_list", "time_index_list", "diffculty_index"},
            repeated_fields={"affix_index_list", "time_index_list"},
        )
    if frame.command == 45204:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45204", "weekly-mode-reset-invalid", set(),
        )
    if frame.command == 45106:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45106", "weekly-boss-reset-invalid", {"boss_id"},
        )
    if frame.command == 45102:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45102", "weekly-cycle-claim-invalid", {"point"},
        )
    if frame.command == 45112:
        return connection._decode_owned_rpc(
            frame, "p45_pb.cs_45112", "weekly-cycle-claim-invalid", set(),
        )
    return None


def _mode_reply(connection, frame, *, transaction, revision, providers, result_command,
                result_message, event_code):
    notifications = []
    for command, message, value in providers:
        notifications.append((command, message, deepcopy(value)))
    return connection._encode_owned_rpc_reply(
        frame, result_command, result_message, event_code,
        notifications=notifications,
        setting=("role_transaction", (transaction, revision)),
        response_values={"result": 0},
    )


def handle_weekly_mode_rpc(connection, frame):
    """Handle captured selection/claim actions after root routes menu RPCs here."""
    if frame.command not in RPC_COMMANDS:
        return None
    request = _decode_weekly_request(connection, frame)
    response_command = {
        44024: 44025, 44028: 44029, 44030: 44031,
        45202: 45203, 45104: 45105, 45102: 45103, 45112: 45113,
        45204: 45205, 45106: 45107,
    }[frame.command]
    response_message = f"p{response_command // 1000}_pb.sc_{response_command}"
    if _active_battle(connection) is not None:
        return _soft_failure(connection, frame, response_command, response_message)
    if getattr(connection._plan, "_settings_store", None) is None:
        return _soft_failure(connection, frame, response_command, response_message)
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    plan = connection._plan
    try:
        now = plan._now()
        settings = plan._settings_store.snapshot()
        if frame.command in (44028, 44030, 45102, 45112):
            from v5_server.business.h07_role_transactions import inventory_notification

            before_values, _before_overlays, before, before_sources = _state(plan, settings, now)
            ids = rules.claim_ids(frame.command, request, before_values)
            if not ids:
                return connection._encode_owned_rpc_reply(
                    frame, response_command, response_message, "weekly_reward_empty",
                    response_values={"result": 0, "item_list": []},
                )
            transaction = rules.make_claim_transaction(frame.command, request, before_values, now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, _overlays, after, after_sources = _state(plan, candidate, now)
            rewards = rules.claim_rewards(frame.command in (44028, 44030), ids)
            changed = sorted(item_id for item_id in set(before) | set(after)
                             if before.get(item_id, 0) != after.get(item_id, 0))
            if not changed:
                return _soft_failure(connection, frame, response_command, response_message)
            inventory = inventory_notification(changed, after, after_sources, before_values)
            return connection._encode_owned_rpc_reply(
                frame, response_command, response_message, "weekly_reward_claimed",
                notifications=[inventory],
                setting=("role_transaction", (transaction, settings["revision"])),
                response_values={"result": 0, "item_list": rewards},
            )

        if frame.command == 44024:
            transaction = rules.make_black_zone_select_transaction(request["difficulty_id"], now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            current, _before, _balances, _sources = _state(plan, settings, now)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            provider = overlays.get(44023)
            if type(provider) is not dict:
                return _soft_failure(connection, frame, response_command, response_message)
            if rules.validate_black_zone_provider(current.get(44023)) == provider:
                return connection._encode_owned_rpc_reply(
                    frame, response_command, response_message, "weekly_black_zone_selection_unchanged",
                    response_values={"result": 0},
                )
            return _mode_reply(
                connection, frame, transaction=transaction, revision=settings["revision"],
                providers=[(44023, "p44_pb.sc_44023", rules.black_zone_notification_provider(provider))],
                result_command=response_command, result_message=response_message,
                event_code="weekly_black_zone_selected",
            )
        if frame.command == 45202:
            transaction = rules.make_mode_select_transaction(request["select"], now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            provider = overlays.get(45101)
            mode_provider = overlays.get(45201)
            # Preserve the observed response ordering: mode, advance state, result.
            if type(provider) is not dict or type(mode_provider) is not dict:
                return _soft_failure(connection, frame, response_command, response_message)
            return _mode_reply(
                connection, frame, transaction=transaction,
                revision=settings["revision"],
                providers=[
                    (45201, "p45_pb.sc_45201", mode_provider),
                    (45101, "p45_pb.sc_45101", provider),
                ],
                result_command=response_command, result_message=response_message,
                event_code="weekly_mode_selected",
            )

        if frame.command == 45204:
            transaction = rules.make_mode_reset_transaction(now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            mode_provider = overlays.get(45201)
            if (type(mode_provider) is not dict or mode_provider.get("mode") != 0
                    or overlays.get(45101) is not None):
                return _soft_failure(connection, frame, response_command, response_message)
            return _mode_reply(
                connection, frame, transaction=transaction,
                revision=settings["revision"], providers=[],
                result_command=response_command, result_message=response_message,
                event_code="weekly_mode_reset",
            )

        if frame.command == 45106:
            transaction = rules.make_boss_reset_transaction(request["boss_id"], now)
            if transaction is None:
                return _soft_failure(connection, frame, response_command, response_message)
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            provider = overlays.get(45101)
            if type(provider) is not dict:
                return _soft_failure(connection, frame, response_command, response_message)
            rules.validate_mode_provider(provider)
            return _mode_reply(
                connection, frame, transaction=transaction,
                revision=settings["revision"], providers=[],
                result_command=response_command, result_message=response_message,
                event_code="weekly_boss_reset",
            )

        transaction = rules.make_boss_select_transaction(
            request["id"], request["affix_index_list"], request["time_index_list"],
            request["diffculty_index"], now,
        )
        if transaction is None:
            return _soft_failure(connection, frame, response_command, response_message)
        _current, current_overlays, _balances, _sources = _state(plan, settings, now)
        current_provider = current_overlays.get(45101)
        if (type(current_provider) is not dict
                or current_provider.get("advance_id") != rules.MODE_SELECT):
            return _soft_failure(connection, frame, response_command, response_message)
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        _values, overlays, _balances, _sources = _state(plan, candidate, now)
        if type(overlays.get(45101)) is not dict:
            return _soft_failure(connection, frame, response_command, response_message)
        return _mode_reply(
            connection, frame, transaction=transaction,
            revision=settings["revision"], providers=[],
            result_command=response_command, result_message=response_message,
            event_code="weekly_boss_selected",
        )
    except (InitializationError, SettingsStoreError, rules.WeeklyModeError,
            ValueError, KeyError, TypeError, CodecError):
        return _soft_failure(connection, frame, response_command, response_message)


def _validate_common(common, *, expected_type, expected_dest, expected_index,
                     allowed_activity_ids=(0,)):
    if (type(common) is not dict
            or type(common.get("type")) is not int or common["type"] != expected_type
            or type(common.get("dest")) is not int or common["dest"] != expected_dest
            or type(common.get("activity_id", 0)) is not int
            or common.get("activity_id", 0) not in allowed_activity_ids
            or type(common.get("battle_times", 1)) is not int or common.get("battle_times", 1) != 1
            or type(common.get("index", 0)) is not int or common.get("index", 0) != expected_index
            or type(common.get("battle_vs", 305)) is not int or common.get("battle_vs", 305) != 305
            or common.get("opts", []) != []):
        raise BattleSessionError("weekly-battle-entry-out-of-scope")


def _battle_batch(connection, frame, rows, *, transaction=None, revision=None,
                  provider_push_commands=frozenset()):
    from v5_server.business.h06_session import SessionEvent
    from v5_server.business.h07_initialization import MAX_SERVER_INDEX

    start = connection._next_server_index
    if rows and start + len(rows) - 1 > MAX_SERVER_INDEX:
        connection._reject(frame.command, "server-index-exhausted")
    frames = tuple(connection._server_frame(
        command, connection._plan._codec.encode(message, values), start + offset,
        index=0 if command in provider_push_commands else frame.index,
    ) for offset, (command, message, values) in enumerate(rows))
    if transaction is not None:
        connection._plan._save_setting("role_transaction", transaction, revision)
    connection._last_request_index = frame.index
    connection._last_ack = frame.server_index
    if frames:
        connection._highest_server_index = start + len(frames) - 1
        connection._next_server_index = start + len(frames)
    connection._events.append(SessionEvent("initialization", frame.command, "weekly_mode_battle_replied"))
    return frames


def enter(connection, frame, request, sessions):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h08_battle_player import build_player

    session = None
    try:
        if _active_battle(connection) is not None:
            raise BattleSessionError("weekly-battle-already-active")
        if request.get("is_restarted_battle") != 0 or type(request.get("is_restarted_battle")) is not int:
            raise BattleSessionError("weekly-battle-entry-restarted")
        common = request["common_info"]
        mode_type = common.get("type") if type(common) is dict else None
        plan = connection._plan
        now = plan._now()
        settings = plan._settings_store.snapshot()
        values, overlays, _balances, _sources = _state(plan, settings, now)
        config = connection._base._broker._config

        if mode_type == 35:
            selection = rules.black_zone_battle_selection(values, common.get("dest"), common.get("index", 0))
            _validate_common(
                common, expected_type=35, expected_dest=selection.wire_dest,
                # Client MYTHIC_FINAL is 105, also observed in the successful
                # dual-team entry capture; zero retains the existing contract.
                expected_index=0, allowed_activity_ids=(0, 105),
            )
            mode = "black_zone"
        elif mode_type == 100:
            provider = overlays.get(45101)
            if type(provider) is not dict:
                raise BattleSessionError("weekly-dream-advance-unselected")
            boss_id = common.get("index")
            selection = rules.battle_selection(provider, boss_id)
            _validate_common(
                common, expected_type=100, expected_dest=selection.stage_id,
                expected_index=selection.boss_id,
            )
            mode = "dream_reconstruction"
        else:
            raise BattleSessionError("weekly-battle-mode-unsupported")

        player = build_player(
            values, common, config.user_id,
            channel=config.channel_id, server=config.server_id,
        )
        session = sessions.issue(
            connection, config.user_id,
            stage_id=selection.stage_id, mode=mode,
            selection_snapshot=selection, wire_dest=selection.wire_dest,
        )
        session.hero_ids = tuple(row["hero_id"] for row in common["hero_list"])
        rows = [
            (54031, "p54_pb.sc_54031", {"result": 0}),
            (54003, "p54_pb.sc_54003", player),
            (54007, "p54_pb.sc_54007", {"battle_start": {
                "result": 0, "battle_id": session.battle_id,
                "battle_server_ip": "127.0.0.1",
                "battle_server_port": str(plan._battle_udp_port),
            }}),
        ]
        return _battle_batch(connection, frame, rows)
    except (ValueError, KeyError, TypeError, CodecError, InitializationError):
        if session is not None:
            sessions.cancel(session)
        command = {54030: 54031, 54032: 54033}[frame.command]
        message = f"p54_pb.sc_{command}"
        return connection._encode_owned_rpc_reply(
            frame, command, message, "weekly_battle_entry_rejected",
            response_values={"result": 2},
        )


def settle(connection, frame, session, sessions):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    try:
        if session.settled:
            return _battle_batch(
                connection, frame, deepcopy(session.response),
                provider_push_commands=(
                    frozenset({44023}) if session.mode == "black_zone"
                    and session.report.outcome == 1 else
                    frozenset({45101}) if session.mode == "dream_reconstruction"
                    and session.report.outcome == 1 else frozenset()
                ),
            )
        if (session.mode not in _WEEKLY_MODES or type(session.report) is not PrologueReport
                or type(session.selection_snapshot) is not rules.WeeklyBattleSelection):
            raise BattleSessionError("weekly-battle-result-not-ready")
        selection = session.selection_snapshot
        if selection.mode == "black_zone":
            current_settings = connection._plan._settings_store.snapshot()
            current_values, _overlays, _balances, _sources = _state(
                connection._plan, current_settings, connection._plan._now(),
            )
            expected = rules.black_zone_battle_selection(current_values, selection.wire_dest)
            if expected != selection:
                raise BattleSessionError("weekly-black-zone-selection-stale")
            expected_stage, expected_wire_dest = expected.stage_id, expected.wire_dest
        else:
            expected_stage = rules.BOSS_RULES.get(selection.boss_id, {}).get("stage_id")
            expected_wire_dest = expected_stage
        if (selection.mode != session.mode or expected_stage != session.stage_id
                or expected_wire_dest != session.wire_dest):
            raise BattleSessionError("weekly-battle-selection-session-mismatch")
        report = session.report
        if report.outcome not in (1, 3):
            raise BattleSessionError("weekly-battle-result-invalid")
        plan = connection._plan
        now = plan._now()
        result = {
            "battle_id": session.battle_id,
            "result": report.outcome,
            "dest": session.wire_dest if session.wire_dest is not None else session.stage_id,
            "timestamp": now,
            "clear_times": int(report.outcome == 1),
            "target_times": 1,
            "use_seconds": report.elapsed_ms // 1000 if report.outcome == 1 else 0,
            "star_list": [],
            "all_drop_list": [{"battle_times": 1, "gain_list": [], "extra_list": []}],
            "hero_id_list": list(session.hero_ids),
        }
        rows = []
        transaction = None
        revision = None
        provider_push_commands = frozenset()
        if report.outcome == 1 and session.mode in _WEEKLY_MODES:
            settings = plan._settings_store.snapshot()
            if session.mode == "black_zone":
                use_seconds = report.elapsed_ms // 1000
                transaction = rules.make_black_zone_complete_transaction(
                    selection, report.outcome, use_seconds, now,
                )
            else:
                transaction = rules.make_boss_complete_transaction(selection, report.outcome, now)
            if transaction is None:
                raise BattleSessionError("weekly-complete-intent-invalid")
            candidate = deepcopy(settings)
            candidate["role_transactions"].append(transaction)
            _values, overlays, _balances, _sources = _state(plan, candidate, now)
            if session.mode == "black_zone":
                provider = overlays.get(44023)
                if type(provider) is not dict:
                    raise BattleSessionError("weekly-black-zone-provider-unavailable")
                rows.append((44023, "p44_pb.sc_44023",
                             rules.black_zone_notification_provider(provider)))
                provider_push_commands = frozenset({44023})
            else:
                provider = overlays.get(45101)
                if type(provider) is not dict:
                    raise BattleSessionError("weekly-boss-provider-unavailable")
                rows.append((45101, "p45_pb.sc_45101", provider))
                provider_push_commands = frozenset({45101})
            revision = settings["revision"]
        rows.append((54033, "p54_pb.sc_54033", {"result": 0, "battle_result": result}))
        frames = _battle_batch(
            connection, frame, rows, transaction=transaction, revision=revision,
            provider_push_commands=provider_push_commands,
        )
        sessions.mark_settled(session, tuple(deepcopy(rows)))
        return frames
    except (ValueError, KeyError, TypeError, CodecError, InitializationError,
            SettingsStoreError):
        return connection._encode_owned_rpc_reply(
            frame, 54033, "p54_pb.sc_54033", "weekly_battle_settlement_rejected",
            response_values={"result": 2},
        )


__all__ = ["RPC_COMMANDS", "enter", "handle_weekly_mode_rpc", "initialization_notifications", "settle"]
