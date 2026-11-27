"""Replay formation proposals and local battle-entry team snapshots."""
from __future__ import annotations

from copy import copy, deepcopy

from v5_server.business import h07_chips
from v5_server.business import h07_chips_rules as chip_rules
from v5_server.business import h07_formations_rules as rules
from v5_server.business.h09_warchess_rules import MULTI_BATTLES


PROVIDER_COMMAND = 63005
TRANSACTION_KINDS = frozenset({"formation_save", "formation_delete", "formation_battle", "formation_current_save", "formation_multi_chess"})
RULES_SHA256 = rules.RULES_SHA256
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
RESULT_ONLY_RESPONSE = True

RPC_SPECS = {
    63006: ("formation_multi_chess", "p63_pb.cs_63006", "p63_pb.sc_63007",
            {"team_type", "cont_team", "data"}, set()),
    63000: ("formation_current_save", "p63_pb.cs_63000", "p63_pb.sc_63001",
            {"team_type", "cont_team"}, set()),
    63010: ("formation_save", "p63_pb.cs_63010", "p63_pb.sc_63011",
            {"team_type", "cont_team", "data"}, set()),
    63002: ("formation_delete", "p63_pb.cs_63002", "p63_pb.sc_63003",
            {"team_type", "cont_id"}, set()),
}

_UINT32_MAX = 0xFFFFFFFF
_UINT64_MAX = 0xFFFFFFFFFFFFFFFF
_COLLECTION_TARGET = 1
# Group and per-slot team counts are decoded-structure safety budgets. The
# client proposal slot limit below is pinned separately from GameSetting.
_MAX_FORMATION_GROUPS = 64
_MAX_SLOTS_PER_GROUP = rules.PROPOSAL_SLOT_LIMIT
_MAX_TEAMS_PER_SLOT = 64
_MAX_TAGS = len(rules.FORMATION_TAG_IDS)
_MIMIR_IDS = frozenset(
    chip_id for chip_id, config in chip_rules.CHIPS.items() if config[0] == 1
)
_MIMIR_CHIP_IDS = frozenset(
    chip_id for chip_id, config in chip_rules.CHIPS.items() if config[0] == 2
)
_HERO_CHIP_SUBJECTS = {
    chip_id: config[1] for chip_id, config in chip_rules.CHIPS.items()
    if config[0] == 3
}


def _fail(code: str) -> None:
    raise ValueError(f"formation-{code}")


def _uint(value: object, *, maximum: int = _UINT32_MAX) -> bool:
    return type(value) is int and 0 <= value <= maximum


def _valid_name(value: object) -> bool:
    if type(value) is not str or not value or len(value) > rules.NAME_LIMIT:
        return False
    try:
        value.encode("utf-8", "strict")
    except UnicodeEncodeError:
        return False
    return any(not character.isspace() for character in value) and not any(
        ord(character) < 32 or ord(character) == 127 for character in value
    )


def _normalize_hero(value: object) -> dict | None:
    if type(value) is not dict or not {"hero_id", "hero_type"}.issubset(value):
        return None
    if set(value) - {"hero_id", "hero_type", "owner_id"}:
        return None
    hero_id, hero_type = value.get("hero_id"), value.get("hero_type")
    if (not _uint(hero_id) or hero_id == 0
            or hero_type != rules.OWNED_HERO_TYPE or not _uint(hero_type)):
        return None
    result = {"hero_id": hero_id, "hero_type": hero_type}
    if "owner_id" in value:
        owner_id = value["owner_id"]
        if not _uint(owner_id, maximum=_UINT64_MAX) or owner_id != 0:
            # Trial/borrowed-hero owner semantics are not represented by this RPC.
            return None
        result["owner_id"] = owner_id
    return result


def _normalize_team(value: object) -> dict | None:
    fields = {"team_index", "cooperate_unique_skill_id", "mimir_info"}
    if (type(value) is not dict or not fields.issubset(value)
            or set(value) - fields - {"hero_list"}):
        return None
    team_index = value.get("team_index")
    combo_id = value.get("cooperate_unique_skill_id")
    heroes = value.get("hero_list", [])
    mimir = value.get("mimir_info")
    if (not _uint(team_index) or not _uint(combo_id) or type(heroes) is not list
            or len(heroes) > rules.MAX_HERO_POS_COUNT or type(mimir) is not dict):
        return None

    normalized_heroes = []
    seen_heroes = set()
    for hero in heroes:
        row = _normalize_hero(hero)
        if row is None or row["hero_id"] in seen_heroes:
            return None
        normalized_heroes.append(row)
        seen_heroes.add(row["hero_id"])

    combo_roles = rules.COMBO_SKILL_ROLES.get(combo_id)
    if combo_id != 0 and (combo_roles is None or not set(combo_roles).issubset(seen_heroes)):
        return None

    mimir_fields = {"mimir_id", "chip_list", "hero_id", "hero_chip_list"}
    if (not {"mimir_id", "hero_id"}.issubset(mimir)
            or set(mimir) - mimir_fields):
        return None
    mimir_id = mimir.get("mimir_id")
    mimir_hero_id = mimir.get("hero_id")
    chips = mimir.get("chip_list", [])
    hero_chips = mimir.get("hero_chip_list", [])
    if (not _uint(mimir_id) or mimir_hero_id != 0 or type(mimir_hero_id) is not int
            or type(chips) is not list or len(chips) > rules.MIMIR_CHIP_LIMIT
            or type(hero_chips) is not list or hero_chips):
        return None
    normalized_chips = []
    seen_chips = set()
    seen_spec_chars = set()
    for chip_id in chips:
        if (not _uint(chip_id) or chip_id not in _MIMIR_CHIP_IDS
                or chip_id in seen_chips):
            return None
        spec_char = chip_rules.CHIPS[chip_id][1]
        if spec_char and spec_char in seen_spec_chars:
            return None
        if spec_char:
            seen_spec_chars.add(spec_char)
        normalized_chips.append(chip_id)
        seen_chips.add(chip_id)
    return {
        "team_index": team_index,
        "hero_list": normalized_heroes,
        "cooperate_unique_skill_id": combo_id,
        "mimir_info": {
            "mimir_id": mimir_id,
            "chip_list": normalized_chips,
            "hero_id": 0,
            "hero_chip_list": [],
        },
    }


def _normalize_save(request: dict) -> dict | None:
    if set(request) != {"team_type", "cont_team", "data"}:
        return None
    team_type = request.get("team_type")
    cont_team, data = request.get("cont_team"), request.get("data")
    if (type(team_type) is not int or team_type != rules.PROPOSAL_TEAM_TYPE
            or type(cont_team) is not dict or type(data) is not dict):
        return None
    if set(cont_team) - {"cont_id", "teams"} or "cont_id" not in cont_team:
        return None
    if set(data) - {"cont_id", "name", "tags"} or not {"cont_id", "name"}.issubset(data):
        return None
    cont_id, data_cont_id = cont_team.get("cont_id"), data.get("cont_id")
    if (not _uint(cont_id) or cont_id == 0 or cont_id > rules.PROPOSAL_SLOT_LIMIT
            or data_cont_id != cont_id or type(data_cont_id) is not int):
        return None

    raw_teams = cont_team.get("teams", [])
    if type(raw_teams) is not list or len(raw_teams) > _MAX_TEAMS_PER_SLOT:
        return None
    normalized_teams = []
    seen_team_indices = set()
    has_hero = False
    for team in raw_teams:
        row = _normalize_team(team)
        if row is None or row["team_index"] in seen_team_indices:
            return None
        seen_team_indices.add(row["team_index"])
        has_hero = has_hero or bool(row["hero_list"])
        normalized_teams.append(row)
    # The client checks TEAM_SET_NEEDED before SaveProposal; empty team rows are
    # allowed in a multi-index container, but the proposal must contain a hero.
    if not has_hero:
        return None

    name = data.get("name")
    tags = data.get("tags", [])
    if (not _valid_name(name) or type(tags) is not list or len(tags) > _MAX_TAGS
            or any(not _uint(tag, maximum=_UINT32_MAX) or tag not in rules.FORMATION_TAG_IDS
                   for tag in tags)
            or len(tags) != len(set(tags))):
        return None
    return {
        "team_type": team_type,
        "cont_team": {"cont_id": cont_id, "teams": normalized_teams},
        "data": {"cont_id": cont_id, "name": name, "tags": list(tags)},
    }


def _normalize_chess(request):
    if set(request) != {"team_type", "cont_team", "data"} or request["team_type"] != rules.MULTI_CHESS_TEAM_TYPE:
        return None
    cont, data = request["cont_team"], request["data"]
    if (type(cont) is not dict or set(cont) != {"cont_id", "teams"} or not _uint(cont["cont_id"], maximum=0)
            or type(data) is not dict or set(data) - {"chess_data_info_1", "chess_data_info_2"}
            or data.get("chess_data_info_2", []) != []):
        return None
    coords = data.get("chess_data_info_1")
    if type(coords) is not list or len(coords) != 1:
        return None
    pos = coords[0]
    if (type(pos) is not dict or set(pos) != {"cont_id", "x", "z"} or
            not all(_uint(v) for v in pos.values()) or pos["cont_id"] != cont["cont_id"]):
        return None
    if type(cont["teams"]) is not list or not any(
            point[1:] == (pos["x"], pos["z"]) and len(cont["teams"]) == len(stages)
            for point, stages in MULTI_BATTLES.items()):
        return None
    teams = [_normalize_team(team) for team in cont["teams"]]
    if any(not t or not t["hero_list"] for t in teams):
        return None
    if [t["team_index"] for t in teams] != list(range(1, len(teams)+1)):
        return None
    return {"team_type": rules.MULTI_CHESS_TEAM_TYPE, "cont_team": {"cont_id": cont["cont_id"], "teams": teams},
            "data": {"chess_data_info_1": [dict(pos)], "chess_data_info_2": []}}


def _normalized_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    if command == 63010:
        return _normalize_save(request)
    if command == 63006:
        return _normalize_chess(request)
    if command == 63000:
        return _normalized_current_request(request)
    if (set(request) != {"team_type", "cont_id"}
            or request.get("team_type") != rules.PROPOSAL_TEAM_TYPE
            or not _uint(request.get("cont_id"), maximum=rules.PROPOSAL_SLOT_LIMIT)
            or request.get("cont_id") == 0):
        return None
    return {"team_type": rules.PROPOSAL_TEAM_TYPE, "cont_id": request["cont_id"]}


def _normalized_current_request(request: object) -> dict | None:
    if (type(request) is not dict or set(request) != {"team_type", "cont_team"}
            or type(request.get("team_type")) is not int
            or request["team_type"] != rules.CURRENT_TEAM_TYPE):
        return None
    container = request.get("cont_team")
    if (type(container) is not dict or set(container) != {"cont_id", "teams"}
            or type(container.get("cont_id")) is not int
            or container["cont_id"] != rules.CURRENT_CONT_ID
            or type(container.get("teams")) is not list or len(container["teams"]) != 2):
        return None
    teams = [_normalize_team(team) for team in container["teams"]]
    if (any(team is None or not team["hero_list"] for team in teams)
            or {team["team_index"] for team in teams} != rules.CURRENT_TEAM_INDICES):
        return None
    return {"team_type": rules.CURRENT_TEAM_TYPE,
            "cont_team": {"cont_id": rules.CURRENT_CONT_ID, "teams": teams}}


def _normalized_battle_request(request: object) -> dict | None:
    if (type(request) is not dict or set(request) != {"team_type", "cont_team"}
            or type(request.get("team_type")) is not int
            or request["team_type"] != rules.SEIZURE_TEAM_TYPE):
        return None
    cont_team = request.get("cont_team")
    if (type(cont_team) is not dict or set(cont_team) != {"cont_id", "teams"}
            or cont_team.get("cont_id") != rules.SEIZURE_CONT_ID
            or type(cont_team.get("cont_id")) is not int
            or type(cont_team.get("teams")) is not list
            or len(cont_team["teams"]) != 1):
        return None
    team = _normalize_team(cont_team["teams"][0])
    if (team is None or team["team_index"] != rules.SEIZURE_TEAM_INDEX
            or not team["hero_list"]):
        return None
    return {
        "team_type": rules.SEIZURE_TEAM_TYPE,
        "cont_team": {"cont_id": rules.SEIZURE_CONT_ID, "teams": [team]},
    }


def validate_intent(transaction: object) -> None:
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if type(transaction) is not dict or set(transaction) != fields:
        _fail("intent-invalid")
    kind = transaction.get("kind")
    if kind == "formation_battle":
        normalized = _normalized_battle_request(transaction.get("request"))
        valid_target = transaction.get("target_id") in rules.SEIZURE_STAGE_IDS
    else:
        command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
        normalized = _normalized_request(command, transaction.get("request"))
        valid_target = transaction.get("target_id") == (
            rules.CURRENT_CONT_ID if kind == "formation_current_save" else _COLLECTION_TARGET)
        if command is None:
            normalized = None
    if (kind not in TRANSACTION_KINDS or normalized is None
            or normalized != transaction.get("request")
            or not _uint(transaction.get("target_id"), maximum=_UINT32_MAX)
            or not valid_target
            or transaction.get("items") != []
            or not _uint(transaction.get("timestamp"), maximum=_UINT32_MAX)
            or transaction.get("timestamp") == 0):
        _fail("intent-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, maximum=_UINT32_MAX) or now == 0:
        return None
    return {
        "kind": RPC_SPECS[command][0],
        # New cont_id values are not seed-time ACL members; the target is the
        # current player's proposal collection, while the request carries its
        # exact slot key.
        "target_id": rules.CURRENT_CONT_ID if command == 63000 else _COLLECTION_TARGET,
        "items": [],
        "timestamp": now,
        "request": deepcopy(normalized),
    }


def allowed_targets(values: object) -> dict[str, set[int]]:
    if (type(values) is not dict or type(values.get(PROVIDER_COMMAND)) is not dict
            or type(values.get(14009)) is not dict):
        return {}
    return {
        "formation_save": {_COLLECTION_TARGET},
        "formation_delete": {_COLLECTION_TARGET},
        "formation_battle": set(rules.SEIZURE_STAGE_IDS),
        "formation_current_save": {rules.CURRENT_CONT_ID},
        "formation_multi_chess": {_COLLECTION_TARGET},
    }


def _owned_heroes(own: object) -> dict[int, dict]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("heroes-invalid")
    result = {}
    for row in own["hero_info_list"]:
        base = row.get("hero_base_info") if type(row) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        if not _uint(hero_id) or hero_id == 0 or hero_id in result:
            _fail("heroes-invalid")
        result[hero_id] = row
    return result


def _validate_ownership(request: dict, own: object, values: dict) -> None:
    heroes = _owned_heroes(own)
    for team in request["cont_team"]["teams"]:
        for entry in team["hero_list"]:
            hero = heroes.get(entry["hero_id"])
            if (hero is None or type(hero.get("unlock")) is not int
                    or hero.get("unlock") != 1):
                _fail("hero-unowned")

    needs_chip_state = any(
        team["mimir_info"]["mimir_id"] != 0 or team["mimir_info"]["chip_list"]
        for team in request["cont_team"]["teams"]
    )
    chip_provider = values.get(50001)
    if not needs_chip_state and chip_provider is None:
        return
    if type(chip_provider) is not dict:
        _fail("chip-state-unavailable")
    unlocks = {}
    for field, expected in (("unlock_kernel_chip", _MIMIR_IDS),
                            ("unlock_secondary_chip", _MIMIR_CHIP_IDS)):
        rows = chip_provider.get(field, [])
        if (type(rows) is not list or any(not _uint(item) or item not in expected for item in rows)
                or len(rows) != len(set(rows))):
            _fail("chip-state-invalid")
        unlocks[field] = set(rows)
    for team in request["cont_team"]["teams"]:
        mimir = team["mimir_info"]
        if mimir["mimir_id"] == 0 and mimir["chip_list"]:
            _fail("mimir-chip-unowned")
        if mimir["mimir_id"] and mimir["mimir_id"] not in unlocks["unlock_kernel_chip"]:
            _fail("mimir-unowned")
        if any(chip not in unlocks["unlock_secondary_chip"] for chip in mimir["chip_list"]):
            _fail("mimir-chip-unowned")
        if mimir["mimir_id"]:
            current = h07_chips.mimir_loadout_for_kernel(values, mimir["mimir_id"])
            if current is not None and current != mimir["chip_list"]:
                _fail("mimir-chip-loadout-mismatch")


def _proposal_group(provider: dict, *, create: bool) -> dict | None:
    groups = provider.get("formation_teams_info_list", [])
    if type(groups) is not list or len(groups) > _MAX_FORMATION_GROUPS:
        _fail("provider-invalid")
    seen_types = set()
    target = None
    for group in groups:
        if type(group) is not dict or not _uint(group.get("team_type")):
            _fail("provider-invalid")
        team_type = group["team_type"]
        if team_type in seen_types:
            _fail("provider-duplicate-team-type")
        seen_types.add(team_type)
        if team_type == rules.PROPOSAL_TEAM_TYPE:
            target = group
    if target is not None:
        cont_teams = target.get("cont_teams", [])
        data_rows = target.get("data", [])
        if (type(cont_teams) is not list or type(data_rows) is not list
                or len(cont_teams) > _MAX_SLOTS_PER_GROUP
                or len(data_rows) > _MAX_SLOTS_PER_GROUP):
            _fail("provider-invalid")
        cont_ids = []
        data_ids = []
        for row in cont_teams:
            if (type(row) is not dict
                    or not _uint(row.get("cont_id"), maximum=rules.PROPOSAL_SLOT_LIMIT)
                    or row.get("cont_id") == 0):
                _fail("provider-invalid")
            cont_ids.append(row["cont_id"])
        for row in data_rows:
            if (type(row) is not dict
                    or not _uint(row.get("cont_id"), maximum=rules.PROPOSAL_SLOT_LIMIT)
                    or row.get("cont_id") == 0):
                _fail("provider-invalid")
            data_ids.append(row["cont_id"])
        if (len(cont_ids) != len(set(cont_ids)) or len(data_ids) != len(set(data_ids))
                or set(cont_ids) != set(data_ids)):
            _fail("provider-slot-index-invalid")
        if create:
            target.setdefault("cont_teams", cont_teams)
            target.setdefault("data", data_rows)
    elif create:
        if len(groups) >= _MAX_FORMATION_GROUPS:
            _fail("provider-capacity-invalid")
        target = {"team_type": rules.PROPOSAL_TEAM_TYPE, "cont_teams": [], "data": []}
        groups.append(target)
        provider["formation_teams_info_list"] = groups
    return target


def _provider(value: object) -> dict:
    if type(value) is not dict:
        _fail("provider-unavailable")
    groups = value.get("formation_teams_info_list", [])
    if type(groups) is not list or len(groups) > _MAX_FORMATION_GROUPS:
        _fail("provider-invalid")
    return value


def _semantic_battle_team(value: object) -> dict:
    normalized = _normalize_team(value)
    if normalized is None:
        _fail("battle-provider-team-invalid")
    # A locally owned hero can be encoded with owner_id omitted or zero. It is
    # identity metadata, not a distinct formation choice.
    for hero in normalized["hero_list"]:
        hero.pop("owner_id", None)
    return normalized


def _apply_current_teams(provider: dict, desired: list[dict]) -> bool:
    groups = provider.get("teams_info_list")
    if type(groups) is not list or len(groups) > _MAX_FORMATION_GROUPS:
        _fail("current-provider-invalid")
    types = [row.get("team_type") if type(row) is dict else None for row in groups]
    if any(not _uint(value) for value in types) or len(types) != len(set(types)):
        _fail("current-provider-invalid")
    target = next((row for row in groups if row["team_type"] == rules.CURRENT_TEAM_TYPE), None)
    if target is None or type(target.get("cont_teams")) is not list:
        _fail("current-provider-container-unavailable")
    containers = target["cont_teams"]
    ids = [row.get("cont_id") if type(row) is dict else None for row in containers]
    if (len(containers) > _MAX_FORMATION_GROUPS or any(not _uint(i) for i in ids)
            or len(ids) != len(set(ids))):
        _fail("current-provider-containers-invalid")
    container = next((row for row in containers if row["cont_id"] == rules.CURRENT_CONT_ID), None)
    if container is None or type(container.get("teams")) is not list:
        _fail("current-provider-teams-unavailable")
    teams = container["teams"]
    indices = [row.get("team_index") if type(row) is dict else None for row in teams]
    if (len(teams) > _MAX_TEAMS_PER_SLOT or any(not _uint(i) for i in indices)
            or len(indices) != len(set(indices)) or not rules.CURRENT_TEAM_INDICES.issubset(indices)):
        _fail("current-provider-teams-invalid")
    changed = False
    for new in desired:
        existing = teams[indices.index(new["team_index"])]
        # Compare only the known configuration, leaving provider extensions intact.
        known = {key: existing[key] for key in ("team_index", "hero_list", "cooperate_unique_skill_id", "mimir_info") if key in existing}
        if type(known.get("mimir_info")) is dict:
            known["mimir_info"] = {key: value for key, value in known["mimir_info"].items()
                                   if key in {"mimir_id", "chip_list", "hero_id", "hero_chip_list"}}
        if _semantic_battle_team(known) != _semantic_battle_team(new):
            existing["hero_list"] = deepcopy(new["hero_list"])
            existing["cooperate_unique_skill_id"] = new["cooperate_unique_skill_id"]
            existing["mimir_info"].update(deepcopy(new["mimir_info"]))
            changed = True
    return changed


def _apply_battle_team(provider: dict, team: dict) -> bool:
    groups = provider.get("teams_info_list", [])
    if type(groups) is not list or len(groups) > _MAX_FORMATION_GROUPS:
        _fail("battle-provider-invalid")
    seen_types = set()
    target = None
    for group in groups:
        if type(group) is not dict or not _uint(group.get("team_type")):
            _fail("battle-provider-invalid")
        team_type = group["team_type"]
        if team_type in seen_types:
            _fail("battle-provider-duplicate-team-type")
        seen_types.add(team_type)
        if team_type == rules.SEIZURE_TEAM_TYPE:
            target = group

    if target is None:
        if len(groups) >= _MAX_FORMATION_GROUPS:
            _fail("battle-provider-capacity-invalid")
        target = {"team_type": rules.SEIZURE_TEAM_TYPE, "cont_teams": []}
        groups.append(target)
        provider["teams_info_list"] = groups

    containers = target.get("cont_teams", [])
    if type(containers) is not list or len(containers) > _MAX_FORMATION_GROUPS:
        _fail("battle-provider-containers-invalid")
    seen_cont_ids = set()
    container = None
    for row in containers:
        if (type(row) is not dict or not _uint(row.get("cont_id"))
                or "teams" in row and type(row["teams"]) is not list):
            _fail("battle-provider-containers-invalid")
        cont_id = row["cont_id"]
        if cont_id in seen_cont_ids:
            _fail("battle-provider-duplicate-cont-id")
        seen_cont_ids.add(cont_id)
        if cont_id == rules.SEIZURE_CONT_ID:
            container = row

    if container is None:
        if len(containers) >= _MAX_FORMATION_GROUPS:
            _fail("battle-provider-container-capacity-invalid")
        container = {"cont_id": rules.SEIZURE_CONT_ID, "teams": []}
        containers.append(container)
        target["cont_teams"] = containers

    teams = container.get("teams", [])
    if type(teams) is not list or len(teams) > _MAX_TEAMS_PER_SLOT:
        _fail("battle-provider-teams-invalid")
    seen_indices = set()
    selected_index = None
    for index, row in enumerate(teams):
        normalized = _normalize_team(row)
        if normalized is None or normalized["team_index"] in seen_indices:
            _fail("battle-provider-duplicate-team-index")
        seen_indices.add(normalized["team_index"])
        if normalized["team_index"] == rules.SEIZURE_TEAM_INDEX:
            selected_index = index

    if selected_index is None:
        if len(teams) >= _MAX_TEAMS_PER_SLOT:
            _fail("battle-provider-team-capacity-invalid")
        teams.append(deepcopy(team))
        container["teams"] = teams
        return True

    current = _semantic_battle_team(teams[selected_index])
    desired = _semantic_battle_team(team)
    if current == desired:
        return False
    teams[selected_index] = deepcopy(team)
    return True


class Projector:
    """Apply one formation-owned change to its 63005 provider subtree."""

    def __init__(self, values: object):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        provider = deepcopy(
            self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        )
        _provider(provider)
        request = transaction["request"]
        trial = copy(self)
        own_candidate = own if shared else deepcopy(own)

        if transaction["kind"] == "formation_current_save":
            _validate_ownership(request, own, values)
            _apply_current_teams(provider, request["cont_team"]["teams"])
            trial._provider = provider
            trial._response = {"result": 0}
            return trial, own_candidate, {}, {}

        if transaction["kind"] == "formation_multi_chess":
            _validate_ownership(request, own, values)
            groups = provider.setdefault("chess_teams_info_list", [])
            group = next((g for g in groups if g.get("team_type") == rules.MULTI_CHESS_TEAM_TYPE), None)
            if group is None:
                group = {"team_type": rules.MULTI_CHESS_TEAM_TYPE, "cont_teams": [], "data": {}}
                groups.append(group)
            cont = request["cont_team"]
            for rows, replacement in ((group.setdefault("cont_teams", []), cont),
                                      (group.setdefault("data", {}).setdefault("chess_data_info_1", []),
                                       request["data"]["chess_data_info_1"][0])):
                match = next((i for i,r in enumerate(rows) if r["cont_id"] == cont["cont_id"]), None)
                if match is None:
                    rows.append(deepcopy(replacement))
                else:
                    rows[match] = deepcopy(replacement)
            trial._provider = provider
            trial._response = {"result": 0}
            return trial, own_candidate, {}, {}

        if transaction["kind"] == "formation_battle":
            _validate_ownership(request, own, values)
            _apply_battle_team(
                provider, request["cont_team"]["teams"][0],
            )
            trial._provider = provider
            trial._response = {"result": 0}
            return trial, own_candidate, {}, {}

        group = _proposal_group(provider, create=transaction["kind"] == "formation_save")

        if transaction["kind"] == "formation_delete":
            if group is not None:
                cont_teams = group.get("cont_teams", [])
                data_rows = group.get("data", [])
                cont_index = next((index for index, row in enumerate(cont_teams)
                                   if row["cont_id"] == request["cont_id"]), None)
                data_index = next((index for index, row in enumerate(data_rows)
                                  if row["cont_id"] == request["cont_id"]), None)
                if cont_index is not None and data_index is not None:
                    del cont_teams[cont_index]
                    del data_rows[data_index]
            trial._provider = provider
            trial._response = {"result": 0}
            return trial, own_candidate, {}, {}

        _validate_ownership(request, own, values)
        if group is None:
            _fail("provider-group-unavailable")
        cont_teams = group["cont_teams"]
        data_rows = group["data"]
        cont_id = request["cont_team"]["cont_id"]
        cont_index = next((index for index, row in enumerate(cont_teams)
                           if row["cont_id"] == cont_id), None)
        data_index = next((index for index, row in enumerate(data_rows)
                           if row["cont_id"] == cont_id), None)
        if (cont_index is None) != (data_index is None):
            _fail("provider-slot-index-invalid")
        if cont_index is None:
            if len(cont_teams) >= _MAX_SLOTS_PER_GROUP:
                _fail("provider-capacity-exceeded")
            cont_teams.append(deepcopy(request["cont_team"]))
            data_rows.append(deepcopy(request["data"]))
        else:
            cont_teams[cont_index].update(deepcopy(request["cont_team"]))
            data_rows[data_index].update(deepcopy(request["data"]))

        trial._provider = provider
        trial._response = {"result": 0}
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        self._provider = trial._provider
        self._response = trial._response
        return []

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def make_battle_transaction(
    stage_id: object,
    common: object,
    now: object,
    own: object,
    values: object,
    player_id: object,
) -> dict | None:
    """Prepare the local current-team snapshot for a supported type-53 entry.

    The client capture does not issue 63000 in this flow. This transaction is
    therefore a local compatibility policy, recorded only when the validated
    selected team differs from the persisted 63005 team type 11 / cont 0 / slot
    0. It is intentionally not exposed as an RPC.
    """
    if (not _uint(stage_id) or stage_id not in rules.SEIZURE_STAGE_IDS
            or not _uint(now) or now == 0
            or not _uint(player_id, maximum=_UINT64_MAX) or player_id == 0
            or type(common) is not dict or type(values) is not dict):
        _fail("battle-entry-invalid")

    hero_rows = common.get("hero_list")
    if (type(hero_rows) is not list
            or not 1 <= len(hero_rows) <= rules.MAX_HERO_POS_COUNT):
        _fail("battle-team-invalid")
    normalized_heroes = []
    for row in hero_rows:
        if (type(row) is not dict or set(row) - {"hero_id", "hero_type", "owner_id"}
                or not _uint(row.get("hero_id")) or row["hero_id"] == 0
                or type(row.get("hero_type")) is not int
                or row["hero_type"] != rules.OWNED_HERO_TYPE):
            _fail("battle-team-invalid")
        if "owner_id" in row:
            owner_id = row["owner_id"]
            if (not _uint(owner_id, maximum=_UINT64_MAX)
                    or owner_id not in (0, player_id)):
                _fail("battle-owner-invalid")
        # Store one canonical owned-hero owner representation, independent of
        # whether the accepted common_info omitted owner_id or used local uid.
        normalized_heroes.append({
            "hero_id": row["hero_id"],
            "hero_type": rules.OWNED_HERO_TYPE,
            "owner_id": 0,
        })

    combo_id = common.get("cooperate_unique_skill_id")
    mimir_rows = common.get("mimir_info")
    if (not _uint(combo_id) or type(mimir_rows) is not list or len(mimir_rows) != 1
            or type(mimir_rows[0]) is not dict):
        _fail("battle-loadout-invalid")
    mimir = mimir_rows[0]
    chip_list = mimir.get("chip_list", [])
    if (set(mimir) - {"mimir_id", "chip_list", "hero_id", "hero_chip_list"}
            or not _uint(mimir.get("mimir_id"))
            or type(mimir.get("hero_id")) is not int or mimir["hero_id"] != 0
            or type(chip_list) is not list
            or type(mimir.get("hero_chip_list", [])) is not list
            or mimir.get("hero_chip_list", [])):
        _fail("battle-loadout-invalid")
    selected_hero_ids = {row["hero_id"] for row in normalized_heroes}
    mimir_chips = []
    for chip_id in chip_list:
        if not _uint(chip_id) or chip_id == 0:
            _fail("battle-loadout-invalid")
        chip = chip_rules.CHIPS.get(chip_id)
        if chip is None:
            _fail("battle-loadout-invalid")
        if chip[0] == 2:
            mimir_chips.append(chip_id)
        elif chip[0] == 3:
            if chip[1] not in selected_hero_ids:
                _fail("battle-loadout-invalid")
            # Type-3 hero chips are installed on the 50001 provider, not saved
            # as part of the global Mimir team configuration.
        else:
            _fail("battle-loadout-invalid")

    team = _normalize_team({
        "team_index": rules.SEIZURE_TEAM_INDEX,
        "hero_list": normalized_heroes,
        "cooperate_unique_skill_id": combo_id,
        "mimir_info": {
            "mimir_id": mimir["mimir_id"],
            "chip_list": mimir_chips,
            "hero_id": 0,
            "hero_chip_list": [],
        },
    })
    if team is None:
        _fail("battle-loadout-invalid")
    request = _normalized_battle_request({
        "team_type": rules.SEIZURE_TEAM_TYPE,
        "cont_team": {
            "cont_id": rules.SEIZURE_CONT_ID,
            "teams": [team],
        },
    })
    if request is None:
        _fail("battle-loadout-invalid")
    transaction = {
        "kind": "formation_battle",
        "target_id": stage_id,
        "items": [],
        "timestamp": now,
        "request": request,
    }
    validate_intent(transaction)
    _validate_ownership(request, own, values)
    projected, _own, costs, refunds = Projector(values).preview(transaction, own, values)
    if costs or refunds:
        _fail("battle-unexpected-cost")
    current = values.get(PROVIDER_COMMAND)
    if projected._provider == current:
        return None
    return transaction
