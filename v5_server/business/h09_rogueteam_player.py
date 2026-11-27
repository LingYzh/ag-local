"""Build the p54 own-player payload for a selected RogueTeam battle team.

Roster authorization remains in ``h09_rogueteam_heroes``. Permanent hero
payloads and loadout ownership checks reuse the bounded H08 battle helpers;
trial payloads come only from the pinned RogueTeam trial templates.
"""
from . import h08_battle_player as _battle_player
from . import h09_rogueteam as _engine
from . import h09_rogueteam_heroes as _heroes
from . import h09_rogueteam_trial_rules as _trials

_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF


class RogueTeamPlayerError(ValueError):
    """The current RogueTeam selection cannot form an own-player payload."""


def _fail(code):
    raise RogueTeamPlayerError("rogue-player-" + code)


def _uint(value, maximum=_UINT32_MAX, *, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def _validate_entry(active, common):
    if type(active) is not dict:
        _fail("active-invalid")
    node_id = active.get("node_id")
    if not _uint(node_id, minimum=1):
        _fail("active-node-invalid")

    # The bridge validates full active admission and attempt ownership. This
    # core check binds the request to an actual current battle node (node_id,
    # not the stage param sent by the engine).
    _engine._context(active)

    if type(common) is not dict:
        _fail("common-invalid")
    exact = {
        "type": 78,
        "activity_id": 0,
        "battle_times": 1,
        "battle_vs": 305,
    }
    for name, expected in exact.items():
        if type(common.get(name)) is not int or common[name] != expected:
            _fail("entry-" + name.replace("_", "-") + "-invalid")
    if not _uint(common.get("dest"), minimum=1) or common["dest"] != node_id:
        _fail("entry-destination-invalid")
    if type(common.get("index", 0)) is not int or common.get("index", 0) != 0:
        _fail("entry-index-invalid")
    opts = common.get("opts", [])
    if type(opts) is not list or opts:
        _fail("entry-options-invalid")
    return node_id


def _account_heroes(values):
    own_provider = _battle_player._provider(values, 14009, "heroes")
    rows = own_provider.get("hero_info_list")
    if type(rows) is not list:
        _fail("hero-provider-invalid")
    owned_by_id = _battle_player._owned_heroes(own_provider) if rows else {}

    owned_ids = set()
    for hero_id, row in owned_by_id.items():
        unlock = row.get("unlock")
        if not _uint(unlock):
            _fail("hero-unlock-invalid")
        if unlock == 1:
            owned_ids.add(hero_id)
    return own_provider, owned_by_id, frozenset(owned_ids)


def _detached_loadout_owner_view(owned_by_id, selected):
    """Temporarily satisfy H08's hero-owner gate for exact selected trials.

    These minimal rows exist only in a detached view passed to the existing
    loadout validator. They never enter ``values`` or a player hero payload.
    """
    # The loadout owner gate reads only ID/unlock for the selected 1..3 rows.
    # Keep this view bounded; no copy of every permanent hero or equipment.
    rows = []
    for selected_row in selected:
        standard_id = selected_row["temp_id"]
        hero_id = selected_row["hero_id"]
        rows.append({"unlock": 1 if standard_id else owned_by_id[hero_id]['unlock'],
                     "hero_base_info": {"id": hero_id}})
    return {"hero_info_list": rows}


def build_player(values, active, common, player_id, *, channel, server):
    """Return ``(p54_pb.sc_54003 body, engine team)`` for one current battle.

    The response preserves request order. The second item contains only the
    exact real ``hero_id``/``temp_id`` pairs accepted by
    ``h09_rogueteam.prepare_battle``; it carries no RogueTeam HP state.
    """
    if not _uint(player_id, _UINT64_MAX, minimum=1):
        _fail("player-id-invalid")
    if not _uint(channel) or not _uint(server):
        _fail("session-location-invalid")

    _validate_entry(active, common)
    own_provider, owned_by_id, actual_owned = _account_heroes(values)
    selected = _heroes.battle_team(
        active.get("heroes"), common.get("hero_list"), actual_owned, player_id,
    )
    selected_ids = [row["hero_id"] for row in selected]

    # Reuse H08's exact combo, Mimir, generic-chip, hero-chip and ownership
    # policy. The detached owner view is limited to the selected exact trials;
    # combo levels and all chip ownership/state are still read from values.
    loadout_owner_view = _detached_loadout_owner_view(owned_by_id, selected)
    _battle_player._validate_loadout(
        common, selected_ids, values, loadout_owner_view,
    )

    user_provider = _battle_player._provider(values, 12009, "user")
    level = user_provider.get("user_level")
    if not _uint(level):
        _fail("user-level-invalid")

    normal_ids = [row["hero_id"] for row in selected if row["temp_id"] == 0]
    equip_by_id = {}
    servants = {}
    if normal_ids:
        equip_by_id = _battle_player._equip_rows(
            _battle_player._provider(values, 13009, "equipment"),
        )
        servants = _battle_player._servants(
            _battle_player._provider(values, 46011, "servants"),
        )
        _battle_player._validate_servant_ownership(owned_by_id, servants)

    battle_heroes = []
    for row in selected:
        if row["temp_id"]:
            battle_heroes.append(_trials.trial_hero(row["temp_id"]))
        else:
            hero_id = row["hero_id"]
            battle_heroes.append(_battle_player._battle_hero(
                hero_id, owned_by_id[hero_id], equip_by_id, servants,
            ))

    player = {
        "player_info": {
            "player_id": player_id,
            "player_battle_info": {
                "channel": channel,
                "server": server,
                "level": level,
                "hero_list": battle_heroes,
            },
        },
    }
    engine_team = [
        {"hero_id": row["hero_id"], "temp_id": row["temp_id"]}
        for row in selected
    ]
    return player, engine_team


__all__ = ["RogueTeamPlayerError", "build_player"]
