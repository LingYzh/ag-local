"""Narrow handlers for captured, deterministic query/notification requests.

These handlers follow the current client callbacks and deliberately avoid
inventing server-owned state for local-only actions. The parent connection
registers this module in its extension dispatch.
"""
from __future__ import annotations

from typing import Any

from v5_server.network.codec import CodecError
from v5_server.network.framing import ClientFrame


# Captured IDs are consumed as local red-dot updates. Other well-formed uint32
# values are discarded as advisory pushes; they are never acknowledged or saved.
CAPTURED_RED_DOT_IDS = frozenset({400001012, 400001053, 400001170})
_CAPTURED_FRIEND_REFRESH_TYPES = frozenset({1})
_MAX_SERVER_INDEX = 0xFFFF
_MYTHIC_RANK_ID = 1
_MATRIX_RANK_ID = 2
_MYTHIC_CHILD_ID = 0
_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF


def _decode_expired_currency_request(connection: Any, frame: ClientFrame) -> dict:
    # The wire capture has an empty cs_15024 body even though the static schema
    # marks its compatibility field `nothing` as required. Treat that exact
    # empty body as the captured zero default; all nonempty bodies use the
    # normal strict schema decoder.
    if frame.body == b"":
        connection._validate_postauth_header(frame, heartbeat=False)
        if (not 1 <= frame.index <= _MAX_SERVER_INDEX or
                frame.index <= connection._last_request_index):
            connection._reject(frame.command, "invalid-owned-rpc-request-index")
        return {"nothing": 0}
    return connection._decode_owned_rpc(
        frame, "p15_pb.cs_15024", "expired-currency-query-payload-invalid", {"nothing"}
    )


def _handle_expired_currency_query(connection: Any, frame: ClientFrame) -> tuple:
    request = _decode_expired_currency_request(connection, frame)
    if request["nothing"] != 0:
        return connection._encode_owned_rpc_reply(
            frame, 15025, "p15_pb.sc_15025", "expired_currency_query_not_supported",
            response_values={"result": 2},
        )
    # Client success callback only clears its expired-currency prompt/list. It
    # does not redeem or grant currency, so the local account projection stays
    # untouched.
    return connection._encode_owned_rpc_reply(
        frame, 15025, "p15_pb.sc_15025", "expired_currency_prompt_cleared"
    )


def _handle_friend_refresh(connection: Any, frame: ClientFrame) -> tuple:
    request = connection._decode_owned_rpc(
        frame, "p19_pb.cs_19030", "friends-refresh-payload-invalid", {"type"}
    )
    if request["type"] not in _CAPTURED_FRIEND_REFRESH_TYPES:
        return connection._encode_owned_rpc_reply(
            frame, 19031, "p19_pb.sc_19031", "friends_refresh_type_not_supported",
            response_values={"result": 2},
        )
    # The captured callback only reports success. The local provider has no
    # remote friend service, so no friend list or account state is changed.
    return connection._encode_owned_rpc_reply(
        frame, 19031, "p19_pb.sc_19031", "friends_refresh_local_acknowledged"
    )


def _handle_recommend_equip_check(connection: Any, frame: ClientFrame) -> tuple:
    request = connection._decode_owned_rpc(
        frame, "p32_pb.cs_32042", "recommend-equip-check-payload-invalid", {"role_id"}
    )
    role_id = request["role_id"]
    # In this client path role_id identifies the hero being checked. Match the
    # same current account ownership projection used by the adjacent voice check.
    if role_id not in connection._owned_hero_ids():
        return connection._encode_owned_rpc_reply(
            frame, 32043, "p32_pb.sc_32043", "recommend_equip_check_role_not_owned",
            response_values={"result": 2},
        )
    from .h09_newbie_v3_adapter import user_action_reply
    response = user_action_reply(connection, frame, role_id, 'owned_recommend_equip_check_acknowledged')
    if response is not None:
        return response
    return connection._encode_owned_rpc_reply(
        frame, 32043, "p32_pb.sc_32043", "owned_recommend_equip_check_acknowledged"
    )


def _current_local_rank_identity(connection: Any, frame: ClientFrame) -> tuple[int, str, int, int]:
    # The H06 broker owns the current local SessionConfig. The profile fields
    # come from the bound local player providers; this query never reads or
    # copies an official rank row. Nick is immutable in this phase; avatar and
    # frame selections come from the current persisted profile projection.
    try:
        user_id = connection._base._broker._config.user_id
        records = connection._plan._seed["records"]
    except (AttributeError, KeyError, TypeError):
        connection._reject(frame.command, "rank-local-identity-unavailable")
    if type(user_id) is not int or not 0 <= user_id <= _UINT64_MAX or type(records) is not list:
        connection._reject(frame.command, "rank-local-identity-invalid")

    providers = {}
    for record in records:
        if type(record) is not dict or record.get("command") not in (23009, 32009):
            continue
        command = record["command"]
        if command in providers or type(record.get("values")) is not dict:
            connection._reject(frame.command, "rank-local-profile-invalid")
        providers[command] = record["values"]
    player = providers.get(23009)
    profile = providers.get(32009)
    if player is None or profile is None:
        connection._reject(frame.command, "rank-local-profile-unavailable")
    plan = connection._plan
    if getattr(plan, "_role_transactions_enabled", False):
        from v5_server.business.h07_account_snapshot import InitializationError
        from v5_server.business.h07_settings_store import SettingsStoreError
        try:
            now = plan._now()
            settings = plan._settings_store.snapshot()
            _day, _days, balances, sources = plan._daily_sign_snapshot(
                now, settings, include_role_transactions=False,
            )
            overlays = {}
            plan._role_projection(now, settings, balances, sources,
                provider_overlays=overlays, provider_commands={32009})
            profile = overlays.get(32009, profile)
        except (InitializationError, SettingsStoreError, ValueError):
            connection._reject(frame.command, "rank-local-profile-projection-invalid")
    nick = player.get("nick")
    portrait = profile.get("icon")
    icon_frame = profile.get("icon_frame")
    if (type(nick) is not str or type(portrait) is not int or
            not 0 <= portrait <= _UINT32_MAX or type(icon_frame) is not int or
            not 0 <= icon_frame <= _UINT32_MAX):
        connection._reject(frame.command, "rank-local-profile-invalid")
    return user_id, nick, portrait, icon_frame


def _handle_mythic_rank_query(connection: Any, frame: ClientFrame) -> tuple:
    request = connection._decode_owned_rpc(
        frame, "p69_pb.cs_69002", "mythic-rank-query-payload-invalid",
        {"rank_id", "children_id_list"}, repeated_fields={"children_id_list"},
    )
    # The fixed black-zone result view queries MATRIX with the same child 0
    # default used by the MYTHIC menu. The SQL runtime supports that result view.
    local_matrix = (request['rank_id'] == _MATRIX_RANK_ID
                    and getattr(connection._plan, '_sqlite_runtime', None) is not None)
    if ((request['rank_id'] != _MYTHIC_RANK_ID and not local_matrix)
            or request['children_id_list'] != [_MYTHIC_CHILD_ID]):
        return connection._encode_owned_rpc_reply(
            frame, 69003, "p69_pb.sc_69003", "mythic_rank_query_branch_not_supported",
            response_values={"result": 2},
        )

    user_id, nick, portrait, icon_frame = _current_local_rank_identity(connection, frame)
    # Both views can display the captured unsigned rank-0 sentinel without
    # creating a leaderboard entry or changing the local battle results.
    return connection._encode_owned_rpc_reply(
        frame, 69003, "p69_pb.sc_69003", "mythic_rank_unranked_local_query",
        response_values={
            "result": 0,
            "children_rank_list": [{
                "children_id": _MYTHIC_CHILD_ID,
                "my_rank": {
                    "user_id": user_id,
                    "score": 0,
                    "difficulty": 0,
                    "rank": 0,
                    "nick": nick,
                    "portrait": portrait,
                    "frame": icon_frame,
                    "timestamp": 0,
                },
                "total": 0,
            }],
        },
    )


def _handle_my_shared_dance_statistics(connection: Any, frame: ClientFrame) -> tuple:
    connection._decode_owned_rpc(frame, "p58_pb.cs_58216", "dance-statistics-payload-invalid", set())
    # There is no remote sharing service in the local account.
    return connection._encode_owned_rpc_reply(
        frame, 58217, "p58_pb.sc_58217", "local_shared_dance_statistics_empty",
        response_values={"result": 0, "sequence_statistics_list": []},
    )


def _handle_cricket_opponents(connection: Any, frame: ClientFrame) -> tuple:
    request = connection._decode_owned_rpc(
        frame, "p58_pb.cs_58180", "cricket-opponents-payload-invalid", {"battle_type"},
    )
    if request["battle_type"] != 1:
        return connection._encode_owned_rpc_reply(
            frame, 58181, "p58_pb.sc_58181", "cricket-opponents-type-not-supported",
            response_values={"result": 2},
        )
    return connection._encode_owned_rpc_reply(
        frame, 58181, "p58_pb.sc_58181", "local_cricket_opponents_empty",
        response_values={"result": 0, "pvp_fight_list": []},
    )


def _handle_red_point_push(connection: Any, frame: ClientFrame) -> tuple:
    connection._validate_auxiliary_push_header(frame)
    try:
        request = connection._plan._codec.decode("p56_pb.cs_56002", frame.body)
    except CodecError:
        connection._reject(frame.command, "red-point-push-payload-invalid")
    red_dot = request.get("red_dot")
    if set(request) != {"red_dot"} or type(red_dot) is not int:
        connection._reject(frame.command, "red-point-push-not-supported")
    # 56002 is a one-way client notification. Do not send the schema's sc_56003
    # message: the client mutates local RedPointData after Push. Unknown but
    # well-formed numeric IDs are consumed without affecting the local account.
    event_code = (
        "captured_red_point_notification_consumed"
        if red_dot in CAPTURED_RED_DOT_IDS
        else "unsupported_red_point_notification_discarded"
    )
    return connection._accept_auxiliary_push(frame, event_code)


def handle_captured_queries_rpc(connection: Any, frame: ClientFrame):
    """Handle captured actions with bounded local semantics."""
    if not isinstance(frame, ClientFrame):
        return None
    handlers = {
        15024: _handle_expired_currency_query,
        19030: _handle_friend_refresh,
        32042: _handle_recommend_equip_check,
        69002: _handle_mythic_rank_query,
        56002: _handle_red_point_push,
        58180: _handle_cricket_opponents,
        58216: _handle_my_shared_dance_statistics,
    }
    handler = handlers.get(frame.command)
    return None if handler is None else handler(connection, frame)


__all__ = ["CAPTURED_RED_DOT_IDS", "handle_captured_queries_rpc"]
