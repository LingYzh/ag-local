"""Bounded local compatibility for the frozen 14032 hero-fragment exchange."""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_hero_star_rules as star_rules


PROVIDER_COMMAND = 14009
REPLAY_KEY = "hero_fragment_exchange"
TRANSACTION_KINDS = frozenset({"hero_fragment_exchange", "hero_fragment_unlock"})
RPC_SPECS = {}
EXTRA_PROVIDER_COMMANDS = (32009,)
NO_TASK_EFFECT = True

_UINT32_MAX = 0xFFFFFFFF
_TARGET_ID = 1
_MAX_HERO_ROWS = 4096
_MAX_PIECE_ROWS = 4096
_OUTPUT_PROVIDER = 17009

# Frozen rows: hero rare, private, fragment item ID, and fragment item rare.
HERO_FRAGMENT_RULES: dict[int, tuple[int, int, int | None, int | None]] = {
    1001: (3, 1, None, None),
    1011: (2, 0, 11011, 4),
    1012: (3, 0, 11012, 5),
    1013: (3, 0, 11013, 5),
    1015: (3, 0, 11015, 5),
    1016: (2, 0, 11016, 4),
    1017: (2, 0, 11017, 4),
    1019: (2, 0, 11019, 4),
    1020: (3, 0, 11020, 5),
    1021: (3, 0, 11021, 5),
    1022: (3, 0, 11022, 5),
    1024: (3, 0, 11024, 5),
    1026: (2, 0, 11026, 4),
    1027: (2, 0, 11027, 4),
    1028: (3, 0, 11028, 5),
    1032: (3, 0, 11032, 5),
    1033: (2, 0, 11033, 4),
    1034: (3, 0, 11034, 5),
    1035: (2, 0, 11035, 4),
    1036: (2, 1, None, None),
    1037: (2, 0, 11037, 4),
    1038: (2, 0, 11038, 4),
    1039: (2, 0, 11039, 4),
    1041: (3, 0, 11041, 5),
    1042: (3, 0, 11042, 5),
    1043: (3, 0, 11043, 5),
    1044: (3, 0, 11044, 5),
    1045: (3, 0, 11045, 5),
    1046: (3, 0, 11046, 5),
    1047: (3, 0, 11047, 5),
    1048: (2, 0, 11048, 4),
    1049: (3, 0, 11049, 5),
    1050: (2, 0, 11050, 4),
    1052: (3, 0, 11052, 5),
    1053: (3, 0, 11053, 5),
    1054: (3, 0, 11054, 5),
    1055: (3, 0, 11055, 5),
    1056: (2, 0, 11056, 4),
    1058: (3, 0, 11058, 5),
    1059: (2, 0, 11059, 4),
    1060: (3, 0, 11060, 5),
    1061: (3, 0, 11061, 5),
    1066: (3, 0, 11066, 5),
    1067: (3, 0, 11067, 5),
    1068: (2, 0, 11068, 4),
    1070: (3, 0, 11070, 5),
    1071: (3, 0, 11071, 5),
    1072: (3, 0, 11072, 5),
    1073: (3, 0, 11073, 5),
    1074: (3, 0, 11074, 5),
    1075: (3, 0, 11075, 5),
    1076: (3, 0, 11076, 5),
    1077: (3, 0, 11077, 5),
    1080: (2, 0, 11080, 4),
    1081: (3, 0, 11081, 5),
    1083: (3, 0, 11083, 5),
    1084: (1, 0, 11084, 3),
    1085: (3, 0, 11085, 5),
    1089: (3, 0, 11089, 5),
    1093: (3, 0, 11093, 5),
    1094: (3, 0, 11094, 5),
    1095: (3, 0, 11095, 5),
    1096: (2, 0, 11096, 4),
    1097: (2, 0, 11097, 4),
    1099: (2, 0, 11099, 4),
    1111: (3, 0, 11111, 5),
    1119: (3, 0, 11119, 5),
    1127: (3, 0, 11127, 5),
    1132: (3, 0, 11132, 5),
    1133: (3, 0, 11133, 5),
    1137: (3, 0, 11137, 5),
    1138: (3, 0, 11138, 5),
    1139: (3, 0, 11139, 5),
    1148: (1, 0, 11148, 3),
    1150: (3, 0, 11150, 5),
    1156: (3, 0, 11156, 5),
    1158: (3, 0, 11158, 5),
    1166: (3, 0, 11166, 5),
    1170: (3, 0, 11170, 5),
    1184: (2, 0, 11184, 4),
    1194: (3, 0, 11194, 5),
    1197: (3, 0, 11197, 5),
    1199: (3, 0, 11199, 5),
    1211: (3, 0, 11211, 5),
    1248: (3, 0, 11248, 5),
    1284: (3, 0, 11284, 5),
    6073: (3, 1, None, None),
    6079: (3, 1, None, None),
    6080: (3, 1, None, None),
    6081: (3, 1, None, None),
    6087: (3, 1, None, None),
    6088: (3, 1, None, None),
    6089: (3, 1, None, None),
    6090: (3, 1, None, None),
    6093: (3, 1, None, None),
    6103: (2, 1, None, None),
    6104: (3, 1, None, None),
    6105: (1, 1, None, None),
    6108: (3, 1, None, None),
    6109: (3, 1, None, None),
    6110: (3, 1, None, None),
    6111: (3, 1, None, None),
    6112: (3, 1, None, None),
    6117: (3, 1, None, None),
    6133: (3, 1, None, None),
    6138: (3, 1, None, None),
    6141: (3, 1, None, None),
    6142: (3, 1, None, None),
    6147: (3, 1, None, None),
    6150: (3, 1, None, None),
    6152: (3, 1, None, None),
    9049: (3, 1, None, None),
    9055: (3, 1, None, None),
    9060: (3, 1, None, None),
    9061: (3, 1, None, None),
    9081: (3, 1, None, None),
    10006: (3, 1, None, None),
    10025: (3, 1, None, None),
    10051: (3, 1, None, None),
    10079: (3, 1, None, None),
    10097: (3, 1, None, None),
    10142: (3, 1, None, None),
}
FRAGMENT_BREAK_REWARDS: tuple[tuple[int, int], ...] = ((40901, 5), (40901, 5), (40902, 5))
SOURCE_EVIDENCE_SHA256 = {
    "HeroCfg.lua.bytes": "a506de2244fc4b9b8f88dfad45ec5445c83a07df4e3b8b876f8b7d4c152e414f",
    "ItemCfg.lua.bytes": "dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09",
    "ItemCfg2.lua.bytes": "a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6",
    "HeroStarCfg.lua.bytes": "21f73325a9622577d2dc20a48e2edaf45319c5226be50dd8226b9b0155a56f3d",
    "GameSetting.lua.bytes": "42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81",
    "HeroTools.lua.bytes": "7116103716b455f65a77ce0a7a6d9b3157e5c07447425ba148d7d23829ec6d30",
    "ShopTools.lua.bytes": "0ae2a3873784f60e6a9bed3b1a83df24076f276ecd23286fd254efdde75f4d60",
    "HeroCfg.lua.traces.json": "954a398bd8a76f72ebed7af6c01d1b6e537f78e5aab3784658a633995eebf163",
    "ItemCfg.lua.traces.json": "f032fe139b1a71262f502964673f594dbc7bf1195cfe4e1b87216b5aef8aa44d",
    "ItemCfg2.lua.traces.json": "b7eb8f8430a7ee039d73289d915a8c55b5fbaffaf5c004c47639e386cc0fb241",
    "HeroStarCfg.lua.traces.json": "3ee92c2f5d4ed0851ae1192f19fd2929876d319f498b58788cfca3a7b460bcd8",
    "GameSetting.lua.traces.json": "146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15",
    "HeroTools.lua.traces.json": "3bf311a7ce9d03239ae7e48a6c2fc12a66500b83622b91b35ab3c6eba6e5b18f",
    "ShopTools.lua.traces.json": "4f7261667d575a34c9e9976f50c3358afc45621ca15c3e35c462eb0e45ede156",
}
SOURCE_TABLE_SHA256 = "eee3e2b43f828035168006187d3babca90e8d5a29e221c8041a450760ef18643"
SOURCE_BUNDLE_SHA256 = "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"


def _rules_document() -> dict:
    from v5_server.business import h08_hero_choice_rules, h08_item_grant_rules
    return {
        "sources": SOURCE_EVIDENCE_SHA256,
        "source_table_sha256": SOURCE_TABLE_SHA256,
        "source_bundle_sha256": SOURCE_BUNDLE_SHA256,
        "heroes": [[hero_id, *rule] for hero_id, rule in sorted(HERO_FRAGMENT_RULES.items())],
        "fragment_break_num": [list(row) for row in FRAGMENT_BREAK_REWARDS],
        "fragment_unlock": {"request": 14016, "response": 14017,
                            "cost_by_hero_rare": [[1, 20], [2, 30], [3, 50]],
                            "hero_rules_sha256": h08_hero_choice_rules.RULES_SHA256,
                            "grant_rules_sha256": h08_item_grant_rules.RULES_SHA256,
                            "policy": "local APC compatibility; no official success capture"},
        "fragment_rare_index": "fragment_item_rare_minus_2",
        "fragment_mapping_basis": "HeroCfg hero IDs joined to ItemCfg and ItemCfg2 type-3 icon rows",
        "star_reserve": {
            "source_rules_sha256": star_rules.RULES_SHA256,
            "piece_list_key": "hero_id",
            "current_stage_inclusive": True,
            "terminal_stage": 600,
            "retain_piece_cost_by_current_cfg_id_inclusive": [
                [stage, reserve_for_star(stage)]
                for stage in [*sorted(star_rules.STAR_RULES), 600]
            ],
        },
        "wallet": {"output_provider": _OUTPUT_PROVIDER,
                   "output_item_ids": sorted({row[0] for row in FRAGMENT_BREAK_REWARDS})},
        "transaction": {"kind": "hero_fragment_exchange", "target_id": _TARGET_ID,
                        "items": [], "request_command": 14032,
                        "response_command": 14033, "response_fields": ["result"]},
        "event_codes": {"success": "hero_fragments_exchanged",
                        "empty": "hero_fragment_exchange_empty",
                        "rejected": "hero_fragment_exchange_rejected"},
        "rpc_notifications": [
            {"command": 14019, "message": "p14_pb.sc_14019",
             "field": "piece_list", "mode": "changed_absolute_rows"},
            {"command": 17023, "message": "p17_pb.sc_17023",
             "field": "normal_items", "mode": "changed_absolute_rows"},
        ],
        "compatibility": "bounded local rule derived from frozen client rules; official success capture unavailable",
        "eligible_heroes": {"unlock": 1, "private": 0, "fragment_item_required": True},
        "unsupported_private_heroes": "preserve pieces without exchange",
        "unmapped_fragment_heroes": "preserve pieces without exchange",
        "unmapped_locked_heroes": "preserve pieces without exchange",
        "surplus_policy": "exchange only piece_count minus inclusive current-to-600 reserve when positive",
        "task_effect": False,
        "limits": {"hero_rows": _MAX_HERO_ROWS, "piece_rows": _MAX_PIECE_ROWS,
                   "wallet_amount": _UINT32_MAX},
    }


def _fail(code: str) -> None:
    raise ValueError("hero-fragment-exchange-" + code)


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def reserve_for_star(stage: object) -> int:
    """Return the inclusive fragment requirement from `stage` through 600."""
    if type(stage) is not int or stage not in star_rules.STAR_RULES and stage != 600:
        _fail("hero-star-invalid")
    reserve = 0
    visited = set()
    while stage != 600:
        if stage in visited:
            _fail("hero-star-rules-invalid")
        visited.add(stage)
        transition = star_rules.STAR_RULES.get(stage)
        if (type(transition) is not tuple or len(transition) != 3
                or not _uint(transition[0], minimum=1)
                or not _uint(transition[1], minimum=0)):
            _fail("hero-star-rules-invalid")
        next_stage, piece_cost, _gold = transition
        if reserve > _UINT32_MAX - piece_cost:
            _fail("hero-star-reserve-overflow")
        reserve += piece_cost
        stage = next_stage
    return reserve


RULES_DOCUMENT = _rules_document()
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict or not HERO_FRAGMENT_RULES:
        return {}
    own = values.get(PROVIDER_COMMAND)
    inventory = values.get(_OUTPUT_PROVIDER)
    if (type(own) is not dict or type(own.get("hero_info_list")) is not list
            or type(own.get("piece_list")) is not list
            or type(inventory) is not dict or type(inventory.get("material_list")) is not list):
        return {}
    from v5_server.business.h08_hero_choice_rules import DEFAULT_PORTRAITS, HERO_TEMPLATES
    unlockable = {hero_id for hero_id, (rare, private, fragment, _fr) in HERO_FRAGMENT_RULES.items()
                  if rare in (1, 2, 3) and not private and fragment is not None
                  and hero_id in HERO_TEMPLATES and hero_id in DEFAULT_PORTRAITS}
    return {"hero_fragment_exchange": {_TARGET_ID}, "hero_fragment_unlock": unlockable}


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp"}
            or type(transaction.get("kind")) is not str
            or transaction["kind"] not in TRANSACTION_KINDS
            or type(transaction.get("target_id")) is not int
            or (transaction["kind"] == "hero_fragment_exchange" and transaction["target_id"] != _TARGET_ID)
            or (transaction["kind"] == "hero_fragment_unlock" and transaction["target_id"] not in unlockable_heroes())
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if (command == 14016 and type(command) is int and type(request) is dict
            and set(request) == {"id"} and type(request["id"]) is int
            and request["id"] in unlockable_heroes() and _uint(now, minimum=1)):
        return {"kind": "hero_fragment_unlock", "target_id": request["id"],
                "items": [], "timestamp": now}
    if (type(command) is not int or command != 14032 or type(request) is not dict
            or request != {} or type(now) is not int or not 1 <= now <= _UINT32_MAX):
        return None
    transaction = {"kind": "hero_fragment_exchange", "target_id": _TARGET_ID,
                   "items": [], "timestamp": now}
    validate_intent(transaction)
    return transaction


def unlockable_heroes() -> set[int]:
    from v5_server.business.h08_hero_choice_rules import DEFAULT_PORTRAITS, HERO_TEMPLATES
    return {hero_id for hero_id, (rare, private, fragment, _fr) in HERO_FRAGMENT_RULES.items()
            if rare in (1, 2, 3) and not private and fragment is not None
            and hero_id in HERO_TEMPLATES and hero_id in DEFAULT_PORTRAITS}


def preview_hero_unlock(transaction, own, values):
    """Pure projection; returns the shared acquisition result and remaining pieces."""
    validate_intent(transaction)
    if transaction["kind"] != "hero_fragment_unlock":
        _fail("intent-invalid")
    candidate, heroes, pieces = _scan_own(own, allow_incomplete_locked=True)
    hero_id = transaction["target_id"]
    if hero_id in heroes and heroes[hero_id][1]:
        _fail("already-owned")
    row = pieces.get(hero_id)
    cost = {1: 20, 2: 30, 3: 50}[HERO_FRAGMENT_RULES[hero_id][0]]
    if row is None or row["num"] < cost:
        _fail("pieces-insufficient")
    next(row for row in candidate["piece_list"] if row["id"] == hero_id)["num"] -= cost
    from v5_server.business.h08_hero_choice import first_hero_acquisition
    result = first_hero_acquisition(candidate, values, hero_id, transaction["timestamp"])
    return result


def _validate_static_table() -> None:
    if (len(HERO_FRAGMENT_RULES) != 122 or not FRAGMENT_BREAK_REWARDS
            or any(not _uint(hero_id, minimum=1)
                   or type(rule) is not tuple or len(rule) != 4
                   or not _uint(rule[0]) or type(rule[1]) is not int or rule[1] not in (0, 1)
                   or ((rule[2] is None) != (rule[3] is None))
                   or (rule[2] is not None and not _uint(rule[2], minimum=1))
                   or (rule[3] is not None and not _uint(rule[3], minimum=1))
                   or (rule[1] == 0 and rule[2] is None)
                   or (rule[1] == 1 and rule[2] is not None)
                   for hero_id, rule in HERO_FRAGMENT_RULES.items())
            or len(HERO_FRAGMENT_RULES) != len(set(HERO_FRAGMENT_RULES))
            or sum(rule[1] == 0 and rule[2] is not None for rule in HERO_FRAGMENT_RULES.values()) != 84
            or sum(rule[1] == 1 and rule[2] is None for rule in HERO_FRAGMENT_RULES.values()) != 38):
        _fail("static-rules-unavailable")
    if (any(type(row) is not tuple or len(row) != 2
            or not _uint(row[0], minimum=1) or not _uint(row[1], minimum=1)
            for row in FRAGMENT_BREAK_REWARDS)
            or len(SOURCE_EVIDENCE_SHA256) != 14
            or not all(type(value) is str and len(value) == 64
                       and all(char in "0123456789abcdef" for char in value)
                       for value in SOURCE_EVIDENCE_SHA256.values())
            or any(type(value) is not str or len(value) != 64
                   or any(char not in "0123456789abcdef" for char in value)
                   for value in (SOURCE_TABLE_SHA256, SOURCE_BUNDLE_SHA256))):
        _fail("static-rules-invalid")
    if FRAGMENT_BREAK_REWARDS != ((40901, 5), (40901, 5), (40902, 5)):
        _fail("static-rules-invalid")


def _scan_own(own: object, *, allow_incomplete_locked: bool = False) -> tuple[dict, dict[int, int], dict[int, int]]:
    _validate_static_table()
    if type(own) is not dict:
        _fail("owned-state-invalid")
    heroes = own.get("hero_info_list")
    pieces = own.get("piece_list")
    if (type(heroes) is not list or len(heroes) > _MAX_HERO_ROWS
            or type(pieces) is not list or len(pieces) > _MAX_PIECE_ROWS):
        _fail("owned-state-invalid")

    hero_rows = {}
    unmapped_locked_ids = set()
    for row in heroes:
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("hero-row-invalid")
        base = row["hero_base_info"]
        hero_id = base.get("id")
        unlock = row.get("unlock")
        stage = base.get("star", 0) if allow_incomplete_locked and unlock == 0 else base.get("star")
        if (not _uint(hero_id, minimum=1) or hero_id in hero_rows
                or type(unlock) is not int or unlock not in (0, 1)
                or not _uint(stage)):
            _fail("hero-row-invalid")
        reserve = reserve_for_star(stage) if unlock != 0 else 0
        if hero_id not in HERO_FRAGMENT_RULES:
            if unlock != 0:
                _fail("hero-mapping-unavailable")
            unmapped_locked_ids.add(hero_id)
            supported = False
        else:
            _hero_rare, private, fragment_id, fragment_rare = HERO_FRAGMENT_RULES[hero_id]
            supported = private == 0 and fragment_id is not None and fragment_rare is not None
        hero_rows[hero_id] = (row, unlock != 0, reserve, supported)

    piece_rows = {}
    for row in pieces:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), minimum=1)
                or (row["id"] not in HERO_FRAGMENT_RULES
                    and row["id"] not in unmapped_locked_ids)
                or row["id"] in piece_rows
                or not _uint(row.get("num"))):
            _fail("piece-row-invalid")
        piece_rows[row["id"]] = row
    return deepcopy(own), hero_rows, piece_rows


def _provider_rows(values: object) -> tuple[list, dict[int, dict]]:
    provider = values.get(_OUTPUT_PROVIDER) if type(values) is dict else None
    rows = provider.get("material_list") if type(provider) is dict else None
    if type(rows) is not list:
        _fail("output-provider-unavailable")
    by_id = {}
    for row in rows:
        if (type(row) is not dict or set(row) not in ({"id", "num"}, {"id", "num", "time_valid"})
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"))
                or ("time_valid" in row and not _uint(row["time_valid"]))
                or row["id"] in by_id):
            _fail("output-provider-invalid")
        by_id[row["id"]] = row
    return rows, by_id


def _preview(transaction: object, own: object, values: object) -> tuple[dict, dict[int, int], set[int]]:
    validate_intent(transaction)
    if type(values) is not dict:
        _fail("projection-invalid")
    own_candidate, heroes, pieces = _scan_own(own)
    _provider_rows_list, output_items = _provider_rows(values)

    reward_by_rare = {index + 3: row for index, row in enumerate(FRAGMENT_BREAK_REWARDS)}
    reward_totals: dict[int, int] = {}
    changed_pieces = set()
    candidate_piece_rows = {row["id"]: row for row in own_candidate["piece_list"]}
    for hero_id, (_hero, unlocked, reserve, supported) in heroes.items():
        if not unlocked or not supported:
            continue
        piece_row = pieces.get(hero_id)
        count = 0 if piece_row is None else piece_row["num"]
        if count <= reserve:
            continue
        fragment_count = count - reserve
        _hero_rare, _private, fragment_id, fragment_rare = HERO_FRAGMENT_RULES[hero_id]
        if fragment_id is None:
            # Some known heroes have no configured exchange-item row in the
            # frozen item tables, so their pieces remain untouched.
            continue
        reward = reward_by_rare.get(fragment_rare)
        if reward is None:
            _fail("fragment-rarity-unconfigured")
        reward_id, ratio = reward
        amount = fragment_count * ratio
        if amount > _UINT32_MAX:
            _fail("reward-overflow")
        total = reward_totals.get(reward_id, 0) + amount
        if total > _UINT32_MAX:
            _fail("reward-overflow")
        reward_totals[reward_id] = total
        candidate_piece_rows[hero_id]["num"] = reserve
        changed_pieces.add(hero_id)
    rewards = {item_id: amount for item_id, amount in reward_totals.items() if amount}
    if any(output_items.get(item_id, {}).get("time_valid", 0) != 0 for item_id in rewards):
        _fail("output-item-nonpermanent")
    return own_candidate, rewards, changed_pieces


class Projector:
    def __init__(self, values: object):
        self._provider = None
        self._provider_updates = {}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        if transaction.get("kind") == "hero_fragment_unlock":
            result = preview_hero_unlock(transaction, own, values)
            trial = copy(self)
            trial._provider_updates = result.provider_updates
            return trial, result.own, {}, {}
        own_candidate, rewards, _changed = _preview(transaction, own, values)
        return copy(self), own_candidate, {}, rewards

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("inventory-invalid")
        if transaction.get("kind") == "hero_fragment_unlock":
            result = preview_hero_unlock(transaction, own, values)
            own.clear()
            own.update(result.own)
            self._provider_updates = result.provider_updates
            return []
        self._provider_updates = {}
        own_candidate, rewards, _changed = _preview(transaction, own, values)
        next_balances, next_sources = dict(balances), dict(sources)
        for item_id, current in next_balances.items():
            if (not _uint(item_id, minimum=1) or not _uint(current)
                    or type(next_sources[item_id]) is not int
                    or next_sources[item_id] not in (15009, 17009, 58001)):
                _fail("inventory-invalid")
        for item_id, amount in sorted(rewards.items()):
            has_balance = item_id in next_balances
            has_source = item_id in next_sources
            if has_balance != has_source:
                _fail("inventory-source-missing")
            if has_source and (type(next_sources[item_id]) is not int
                               or next_sources[item_id] != _OUTPUT_PROVIDER):
                _fail("inventory-source-conflict")
            current = next_balances.get(item_id, 0)
            if not _uint(current) or amount > _UINT32_MAX - current:
                _fail("reward-overflow")
            next_balances[item_id] = current + amount
            next_sources[item_id] = _OUTPUT_PROVIDER

        rewards_list = [{"id": item_id, "num": amount}
                        for item_id, amount in sorted(rewards.items())]
        # Publish both owned pieces and wallet maps only after every candidate
        # row and source namespace has passed validation.
        own.clear()
        own.update(own_candidate)
        balances.clear()
        balances.update(next_balances)
        sources.clear()
        sources.update(next_sources)
        return rewards_list

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        return values

    def replay_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-invalid")
        return values


def _failure_reply(connection, frame):
    if frame.command == 14016:
        return connection._encode_owned_rpc_reply(
            frame, 14017, "p14_pb.sc_14017", "hero_fragment_unlock_rejected",
            response_values={"result": 2}, notifications=[])
    return connection._encode_owned_rpc_reply(
        frame, 14033, "p14_pb.sc_14033", "hero_fragment_exchange_rejected",
        response_values={"result": 2}, notifications=[],
    )


def _handle_unlock_rpc(connection, frame):
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError
    from v5_server.business.h09_history import is_history
    plan = connection._plan
    try:
        request = connection._decode_owned_rpc(frame, "p14_pb.cs_14016",
            "hero-fragment-unlock-payload-invalid", {"id"})
    except LookupError:
        return None
    now = plan._now()
    transaction = make_transaction(frame.command, request, now)
    store = getattr(plan, "_settings_store", None)
    if store is None or transaction is None:
        return _failure_reply(connection, frame)
    try:
        settings = store.snapshot()
        ledger = settings.get("role_transactions")
        if (type(settings.get("revision")) is not int or not is_history(ledger)
                or (type(ledger) is list and len(ledger) >= 1024)):
            _fail("settings-invalid")
        _, _, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False)
        before_overlays = {}
        before_own, before_balances, before_sources, rows = plan._role_projection(
            now, settings, dict(base_balances), dict(base_sources), provider_overlays=before_overlays)
        if len(rows) != len(ledger):
            _fail("projection-incomplete")
        hero_id = transaction["target_id"]
        matches = [row for row in before_own.get("hero_info_list", [])
                   if row.get("hero_base_info", {}).get("id") == hero_id]
        if len(matches) > 1:
            _fail("hero-row-invalid")
        if matches and matches[0].get("unlock") == 1:
            return connection._encode_owned_rpc_reply(frame, 14017, "p14_pb.sc_14017",
                "hero_fragment_unlock_already_owned", response_values={"result": 0}, notifications=[])
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        after_overlays = {}
        after_own, after_balances, after_sources, after_rows = plan._role_projection(
            now, candidate, dict(base_balances), dict(base_sources), provider_overlays=after_overlays)
        if (len(after_rows) != len(candidate["role_transactions"]) or after_rows[-1] != []
                or before_balances != after_balances or before_sources != after_sources):
            _fail("projection-invalid")
        seed_values = {row["command"]: row["values"] for row in plan._seed["records"]}
        live_values = {**seed_values, **before_overlays}
        grant = preview_hero_unlock(transaction, before_own, live_values)
        if grant.own != after_own:
            _fail("projection-mismatch")
        after_pieces = {row["id"]: row["num"] for row in after_own["piece_list"]}
        notifications = [(14019, "p14_pb.sc_14019",
                          {"piece_list": [{"id": hero_id, "num": after_pieces[hero_id]}]})]
        normal = []
        for command, message, payload in grant.notifications:
            if command != 17023 or message != "p17_pb.sc_17023" or set(payload) != {"normal_items"}:
                _fail("notification-invalid")
            normal.extend(payload["normal_items"])
        normal.append({"id": hero_id, "num": 1})
        notifications.append((17023, "p17_pb.sc_17023", {"normal_items": normal}))
        if 53001 in seed_values:
            from v5_server.business.h08_achievement import progress_notification
            note = progress_notification(before_overlays.get(53001, seed_values[53001]),
                                         after_overlays.get(53001, seed_values[53001]))
            if note is not None:
                notifications.append(note)
    except (ValueError, InitializationError, SettingsStoreError):
        return _failure_reply(connection, frame)
    try:
        return connection._encode_owned_rpc_reply(frame, 14017, "p14_pb.sc_14017",
            "hero_fragment_unlocked", setting=("role_transaction", (transaction, settings["revision"])),
            response_values={"result": 0}, notifications=notifications)
    except (InitializationError, SettingsStoreError):
        return _failure_reply(connection, frame)


def handle_rpc(connection, frame):
    if (getattr(frame, "command", None) not in (14016, 14032)
            or not getattr(connection._plan, "_role_transactions_enabled", False)):
        return None
    if frame.command == 14016:
        return _handle_unlock_rpc(connection, frame)
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_settings_store import SettingsStoreError

    plan = connection._plan
    try:
        request = connection._decode_owned_rpc(
            frame, "p14_pb.cs_14032", "hero-fragment-exchange-payload-invalid", set(),
        )
    except LookupError:
        return None
    store = getattr(plan, "_settings_store", None)
    transaction = make_transaction(frame.command, request, plan._now())
    if store is None or transaction is None:
        return _failure_reply(connection, frame)

    try:
        settings = store.snapshot()
        ledger = settings.get("role_transactions") if type(settings) is dict else None
        if type(ledger) is not list:
            if type(ledger).__module__ != "v5_server.business.h09_history":
                raise ValueError("hero-fragment-exchange-settings-invalid")
            from v5_server.business.h09_history import HistoryView
            if not isinstance(ledger, HistoryView):
                raise ValueError("hero-fragment-exchange-settings-invalid")
        if (type(settings) is not dict or type(settings.get("revision")) is not int
                or not 0 <= settings["revision"] <= 0xFFFFFFFFFFFFFFFF
                or (type(ledger) is list and len(ledger) >= 1024)):
            raise ValueError("hero-fragment-exchange-settings-invalid")
        now = plan._now()
        _day, _days, base_balances, base_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        before_own, before_balances, before_sources, before_rows = plan._role_projection(
            now, settings, dict(base_balances), dict(base_sources),
        )
        if len(before_rows) != len(settings["role_transactions"]):
            raise ValueError("hero-fragment-exchange-projection-incomplete")
        candidate = deepcopy(settings)
        candidate["role_transactions"].append(transaction)
        after_own, after_balances, after_sources, after_rows = plan._role_projection(
            now, candidate, dict(base_balances), dict(base_sources),
        )
        if len(after_rows) != len(candidate["role_transactions"]):
            raise ValueError("hero-fragment-exchange-projection-incomplete")
        rewards = after_rows[-1]
        if (type(rewards) is not list or any(
                type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), minimum=1)
                or not _uint(row.get("num"), minimum=1) for row in rewards)):
            raise ValueError("hero-fragment-exchange-reward-invalid")
        if len({row["id"] for row in rewards}) != len(rewards):
            raise ValueError("hero-fragment-exchange-reward-invalid")

        old_pieces = {row["id"]: row["num"] for row in before_own.get("piece_list", [])}
        new_piece_rows = {row["id"]: row for row in after_own.get("piece_list", [])}
        changed_piece_ids = sorted(
            item_id for item_id in set(old_pieces) | set(new_piece_rows)
            if old_pieces.get(item_id, 0) != new_piece_rows.get(item_id, {}).get("num", 0)
        )
        piece_push = [deepcopy(new_piece_rows[item_id]) for item_id in changed_piece_ids]
        before_keys = set(before_balances) | set(after_balances)
        changed_wallet = sorted(
            item_id for item_id in before_keys
            if before_balances.get(item_id, 0) != after_balances.get(item_id, 0)
        )
        expected_rewards = {row["id"]: row["num"] for row in rewards}
        if set(changed_wallet) != set(expected_rewards):
            raise ValueError("hero-fragment-exchange-wallet-delta-invalid")
        for item_id, amount in expected_rewards.items():
            if (after_balances.get(item_id, 0) - before_balances.get(item_id, 0) != amount
                    or after_sources.get(item_id) != _OUTPUT_PROVIDER
                    or before_sources.get(item_id) not in (None, _OUTPUT_PROVIDER)):
                raise ValueError("hero-fragment-exchange-wallet-source-invalid")
        if not changed_piece_ids and not changed_wallet:
            return connection._encode_owned_rpc_reply(
                frame, 14033, "p14_pb.sc_14033", "hero_fragment_exchange_empty",
                response_values={"result": 0}, notifications=[],
            )
        if not changed_piece_ids or not changed_wallet or not rewards:
            raise ValueError("hero-fragment-exchange-delta-incomplete")
        seed_values = {row["command"]: row["values"] for row in plan._seed["records"]}
        from v5_server.business.h07_role_transactions import inventory_notification
        notifications = [
            (14019, "p14_pb.sc_14019", {"piece_list": piece_push}),
            inventory_notification(changed_wallet, after_balances, after_sources, seed_values),
        ]
    except (ValueError, InitializationError, SettingsStoreError):
        return _failure_reply(connection, frame)

    try:
        return connection._encode_owned_rpc_reply(
            frame, 14033, "p14_pb.sc_14033", "hero_fragments_exchanged",
            setting=("role_transaction", (transaction, settings["revision"])),
            response_values={"result": 0}, notifications=notifications,
        )
    except (InitializationError, SettingsStoreError):
        return _failure_reply(connection, frame)


__all__ = [
    "FRAGMENT_BREAK_REWARDS", "HERO_FRAGMENT_RULES", "NO_TASK_EFFECT",
    "PROVIDER_COMMAND", "REPLAY_KEY", "RULES_DOCUMENT", "RULES_SHA256",
    "RPC_SPECS", "TRANSACTION_KINDS", "Projector", "allowed_targets",
    "handle_rpc", "make_transaction", "reserve_for_star", "validate_intent",
]
