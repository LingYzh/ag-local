"""Bounded 58218 back-home lock and 58126 skin preference projections.

For 58218, the frozen client only emits the no-lock value and idol-training
lock value. A request is accepted only for a locally owned, unlocked hero
represented in 58001 whose known occupancy state is OutDorm. The occupation
rule is intentionally narrower than the unknown server-wide rule: unsupported
or occupied state returns local result 2. For 58126, a request is accepted
only for a locally owned, unlocked hero with a paired frozen skin and valid
58001 settings. The skin gate does not depend on unrelated occupation data.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 58001
DEPENDENCY_PROVIDER_COMMANDS = (14009, 58169)
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (58001, "dorm_preferences")
TRANSACTION_KINDS = frozenset({"dorm_hero_lock", "dorm_hero_skin"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RENDER_LAST = True

LOCK_NONE = 0
LOCK_FOR_IDOL_TRAINING = 1
LOCK_TYPES = frozenset({LOCK_NONE, LOCK_FOR_IDOL_TRAINING})
_UINT32_MAX = 0xFFFFFFFF
_COMMAND = 58218
_SKIN_COMMAND = 58126
_REQUEST_MESSAGE = "p58_pb.cs_58218"
_RESPONSE_MESSAGE = "p58_pb.sc_58219"
_SKIN_REQUEST_MESSAGE = "p58_pb.cs_58126"
_SKIN_RESPONSE_MESSAGE = "p58_pb.sc_58127"
SKIN_SOURCE_VIEW = 1
SKIN_SOURCE_FURNITURE = 2
SKIN_SOURCES = frozenset({SKIN_SOURCE_VIEW, SKIN_SOURCE_FURNITURE})
BACKHOME_HERO_SKIN_HERO = {
    1011: 1011, 1012: 1012, 1013: 1013, 1015: 1015, 1016: 1016, 1017: 1017,
    1019: 1019, 1020: 1020, 102003: 1020, 1021: 1021, 1022: 1022, 1024: 1024,
    1026: 1026, 1027: 1027, 1028: 1028, 1032: 1032, 1033: 1033, 1034: 1034,
    1035: 1035, 1037: 1037, 1038: 1038, 1039: 1039, 1041: 1041, 1042: 1042,
    1043: 1043, 1044: 1044, 104402: 1044, 1045: 1045, 1046: 1046, 1047: 1047,
    1048: 1048, 1049: 1049, 1050: 1050, 1052: 1052, 1053: 1053, 1054: 1054,
    1055: 1055, 1056: 1056, 1058: 1058, 1059: 1059, 1060: 1060, 1061: 1061,
    1066: 1066, 1067: 1067, 1068: 1068, 1070: 1070, 1071: 1071, 1072: 1072,
    1073: 1073, 1074: 1074, 1075: 1075, 1076: 1076, 107602: 1076, 1077: 1077,
    1080: 1080, 1081: 1081, 1083: 1083, 1084: 1084, 1085: 1085, 108502: 1085,
    1089: 1089, 1093: 1093, 1094: 1094, 1095: 1095, 109502: 1095, 1096: 1096,
    1097: 1097, 1099: 1099, 1111: 1111, 1119: 1119, 1127: 1127, 1132: 1132,
    1133: 1133, 1137: 1137, 1138: 1138, 1139: 1139, 1148: 1148, 1150: 1150,
    1156: 1156, 1158: 1158, 1166: 1166, 1170: 1170, 1184: 1184, 1194: 1194,
    1197: 1197, 1199: 1199, 1211: 1211, 1248: 1248, 1284: 1284,
}

RPC_SPECS = {
    _COMMAND: (
        "dorm_hero_lock", _REQUEST_MESSAGE, _RESPONSE_MESSAGE,
        {"hero_id", "type"}, set(),
    ),
    _SKIN_COMMAND: (
        "dorm_hero_skin", _SKIN_REQUEST_MESSAGE, _SKIN_RESPONSE_MESSAGE,
        {"hero_id", "skin_id", "source"}, set(),
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "58218 {hero_id,type}; accept only an owned unlocked hero present in 58001 and effective OutDorm state; type is 0/1. 58126 {hero_id,skin_id,source}; accept only a currently back-home owned unlocked hero and an owned BackHomeHeroSkinCfg skin for that hero; source is 1/2.",
    "duplicate": "A request whose type already equals the stored is_lock succeeds without a provider change or role-ledger append. A skin request already present in 58001.hero_setting succeeds without a provider change.",
    "unsupported_state": "Any occupancy, missing/malformed occupancy provider, or unknown state is local result 2; this is not claimed as an official failure code.",
    "effects": {
        "provider": "58001.backhome_hero[hero_id].is_lock for 58218; upsert 58001.hero_setting[{hero_id,skin_id}] for 58126. Merge only these fields so the two operations and other 58001 rows survive interleaving.",
        "own_account": "unchanged",
        "wallet": "unchanged",
        "tasks": "unchanged",
        "timers": "none",
        "notifications": "No server push. 58218 success callback updates DormData and invokes DORM_LOCK_HERO_FOR_FEATURE(hero_id,type). 58126 success callback updates DormDataTemplate.SetHeroSkinID and emits DORM_HERO_SKIN_CHANGE locally.",
    },
    "occupancy": {
        "career": "58001.canteens[].careers[].hero_id",
        "entrust": "58001.canteens[].entrust[].hero_list[]",
        "dorm": "58001.dorm[].archives_id[]",
        "idol_camp": "58169.hero_pos_list[].hero_id",
        "identity_link": "match 58001.backhome_hero by hero_id and use archives_id for dorm/entrust occupancy; conservatively check both identifiers against career and idol lists.",
        "priority": ["InIdolTraineeCamp", "InCanteenEntrust", "InCanteenJob", "InPublicDorm", "InPrivateDorm", "OutDorm"],
    },
    "source_sha256": {
        "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "p58_pb_lua": "b94260e17da821003bfd4913d4f4679a596216d6f1222aba1847f6010934bbb7",
        "BackHomeAction_lua": "0f6ffe0f328cd7136252da787d1d0babf4b3db26535426bb922fe15565bc5524",
        "BackHomeAction_trace": "87591f96ed045d33ebb21aa6ee1caba8a8d71b20694e431d6fc27abbe74c13e7",
        "DormConst_lua": "9574ae1740e9743d5ab66e83a7ecc710a9d6ee1559defc6b00c3c9b92a6d2e13",
        "DormConst_trace": "54b85e7f5b4abc787fd99c33ef932eaeada759db1f96eb72f9de08be3cf64543",
        "IdolTraineeTrainInfoPage_lua": "32bc9a5856cd5003a8b43e3195f467485d3af8afc522525ccee8c756c35a1ae6",
        "IdolTraineeTrainInfoPage_trace": "cbf1c5fd6e803c6845814e5117c4354e99bb640cf5c578f1c0ee8b617d59326c",
        "DormData_lua": "bddc73c8cc0aa8bd00023dc8bfa7ae49e802d79ce31f86691b186420ed3f2e6e",
        "DormData_trace": "0341958eed7a1e16b761c1871ab57b781ba2e236857480e321ffaafac74a2ebb",
        "DormDataTemplate_lua": "5f464511b05aad9d677b1e56561c5a4a4914191d70e8896919ef6cabe10742b9",
        "DormDataTemplate_trace": "e3fb385f2d220f3e9ac3891aec777ccf49689ccd95c3ada4ed581a525746cd39",
        "IdolTraineeData_lua": "36f53ec0f65d6f46354f9ef1ccb759970bea7374faee00eb7127a7eec897217a",
        "IdolTraineeData_trace": "a71ca9639d51269bd6b85669c7f18e3436bf2eacb22063c3a20cd67cc233b508",
        "DormAction_lua": "3b0fc610dcb033ac01a77a1f5359fa3b54bba36335d686d18e9e511eb0cb3f51",
        "DormAction_trace": "a9d99c7ba6ba5cac9204bddf5daeeeebfe3abbf7f1ecc400d223fd3e9d0ddef1",
        "BackHomeHeroSkinCfg_lua": "d7423b0283318e48785442c704f7093550a4f8b7573f1a558c2a263929833252",
        "DormHeroChangeSkinView_lua": "2ae464a2e388d8030077ea9054edee35436c628565cd1f0c7aa03436c5663bc3",
        "change_skin_end_lua": "401d099806864fc5a0405b8d69e07203dde7b30b45ac5a0296796aa341ad2b56",
    },
    "wire": {
        "cs_58218": ["hero_id:uint32 required", "type:uint32 required"],
        "sc_58219": ["result:uint32 required"],
        "request_types": {"0": "DormConst.LOCK_HERO_FOR_FEATURE.NONE", "1": "DormConst.LOCK_HERO_FOR_FEATURE.LOCK_FOR_IDOL_TRAINING"},
        "cs_58126": ["hero_id:uint32 required", "skin_id:uint32 required", "source:uint32 required"],
        "sc_58127": ["result:uint32 required"],
        "skin_sources": {"1": "DormConst.DORM_CHANGESKIN_TYPE.view", "2": "DormConst.DORM_CHANGESKIN_TYPE.furniture"},
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _fail(code: str) -> None:
    raise ValueError(f"dorm-hero-lock-{code}")


def _repeated(record: dict, field: str, error: str) -> list:
    """Apply protobuf's empty-list default while rejecting malformed values."""
    value = record.get(field, [])
    if type(value) is not list:
        _fail(error)
    return value


def _request_values(request: object) -> tuple[int, int] | None:
    if (type(request) is not dict or set(request) != {"hero_id", "type"}
            or not _uint(request.get("hero_id"), positive=True)
            or type(request.get("type")) is not int
            or request["type"] not in LOCK_TYPES):
        return None
    return request["hero_id"], request["type"]


def _skin_request_values(request: object) -> tuple[int, int, int] | None:
    if (type(request) is not dict
            or set(request) != {"hero_id", "skin_id", "source"}
            or not _uint(request.get("hero_id"), positive=True)
            or not _uint(request.get("skin_id"), positive=True)
            or type(request.get("source")) is not int
            or request["source"] not in SKIN_SOURCES
            or BACKHOME_HERO_SKIN_HERO.get(request["skin_id"]) != request["hero_id"]):
        return None
    return request["hero_id"], request["skin_id"], request["source"]


def _owned_hero_ids(own: object) -> set[int]:
    if type(own) is not dict:
        _fail("own-provider-invalid")
    result: set[int] = set()
    seen: set[int] = set()
    for row in _repeated(own, "hero_info_list", "own-provider-invalid"):
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("own-hero-row-invalid")
        hero_id = row["hero_base_info"].get("id")
        unlocked = row.get("unlock")
        if (not _uint(hero_id, positive=True) or type(unlocked) is not int
                or unlocked not in (0, 1) or hero_id in seen):
            _fail("own-hero-row-invalid")
        seen.add(hero_id)
        if unlocked == 1:
            result.add(hero_id)
    return result


def _owned_skin_ids(own: object) -> dict[int, set[int]]:
    if type(own) is not dict:
        _fail("own-provider-invalid")
    result: dict[int, set[int]] = {}
    seen_heroes: set[int] = set()
    for row in _repeated(own, "hero_info_list", "own-provider-invalid"):
        if type(row) is not dict or type(row.get("hero_base_info")) is not dict:
            _fail("own-hero-row-invalid")
        hero_id = row["hero_base_info"].get("id")
        unlocked = row.get("unlock")
        if (not _uint(hero_id, positive=True) or type(unlocked) is not int
                or unlocked not in (0, 1) or hero_id in seen_heroes):
            _fail("own-hero-row-invalid")
        seen_heroes.add(hero_id)
        skin_ids: set[int] = set()
        seen_skins: set[int] = set()
        for skin in _repeated(row, "unlocked_skin", "own-skin-list-invalid"):
            if (type(skin) is not dict
                    or not _uint(skin.get("skin_id"), positive=True)
                    or not _uint(skin.get("time"))
                    or skin["skin_id"] in seen_skins):
                _fail("own-skin-row-invalid")
            seen_skins.add(skin["skin_id"])
            if unlocked == 1:
                skin_ids.add(skin["skin_id"])
        if unlocked == 1:
            result[hero_id] = skin_ids
    return result


def _backhome_rows(provider: object) -> tuple[dict, dict[int, dict]]:
    if type(provider) is not dict:
        _fail("backhome-provider-invalid")
    by_hero: dict[int, dict] = {}
    archives: set[int] = set()
    for row in _repeated(provider, "backhome_hero", "backhome-provider-invalid"):
        if type(row) is not dict:
            _fail("backhome-row-invalid")
        hero_id = row.get("hero_id")
        archive_id = row.get("archives_id")
        locked = row.get("is_lock")
        if (not _uint(hero_id, positive=True) or not _uint(archive_id, positive=True)
                or type(locked) is not int or locked not in LOCK_TYPES
                or hero_id in by_hero or archive_id in archives):
            _fail("backhome-row-invalid")
        by_hero[hero_id] = row
        archives.add(archive_id)
    return provider, by_hero


def _occupied_ids(provider: dict, idol_provider: object) -> tuple[set[int], set[int]]:
    """Return occupied hero ids and archive ids; reject incomplete status sources."""
    occupied_hero_ids: set[int] = set()
    occupied_archive_ids: set[int] = set()
    for canteen in _repeated(provider, "canteens", "canteen-provider-invalid"):
        if type(canteen) is not dict:
            _fail("canteen-provider-invalid")
        for career in _repeated(canteen, "careers", "canteen-provider-invalid"):
            if type(career) is not dict or not _uint(career.get("hero_id"), positive=True):
                _fail("career-row-invalid")
            occupied_hero_ids.add(career["hero_id"])
        for entrust in _repeated(canteen, "entrust", "canteen-provider-invalid"):
            if type(entrust) is not dict:
                _fail("entrust-row-invalid")
            for hero_id in _repeated(entrust, "hero_list", "entrust-row-invalid"):
                if not _uint(hero_id, positive=True):
                    _fail("entrust-row-invalid")
                occupied_hero_ids.add(hero_id)

    for dorm in _repeated(provider, "dorm", "dorm-provider-invalid"):
        if type(dorm) is not dict:
            _fail("dorm-provider-invalid")
        for archive_id in _repeated(dorm, "archives_id", "dorm-row-invalid"):
            if not _uint(archive_id, positive=True):
                _fail("dorm-row-invalid")
            occupied_archive_ids.add(archive_id)

    if type(idol_provider) is not dict:
        _fail("idol-provider-invalid")
    for row in _repeated(idol_provider, "hero_pos_list", "idol-provider-invalid"):
        if (type(row) is not dict or not _uint(row.get("hero_id"), positive=True)
                or not _uint(row.get("pos"))):
            _fail("idol-row-invalid")
        occupied_hero_ids.add(row["hero_id"])
    return occupied_hero_ids, occupied_archive_ids


def _eligible_row(hero_id: int, own: object, values: object) -> tuple[dict, dict]:
    if type(values) is not dict:
        _fail("projection-values-invalid")
    provider, by_hero = _backhome_rows(values.get(PROVIDER_COMMAND))
    row = by_hero.get(hero_id)
    if row is None:
        _fail("hero-not-in-backhome-provider")
    if hero_id not in _owned_hero_ids(own):
        _fail("hero-not-owned-or-unlocked")
    occupied_hero_ids, occupied_archive_ids = _occupied_ids(
        provider, values.get(58169),
    )
    archive_id = row["archives_id"]
    # The normal client state resolver reports idol camp, entrust, job, public
    # dorm, private dorm, then OutDorm. We admit only the final state; checking
    # both wire hero and archive IDs is conservative where submodels use either.
    if (hero_id in occupied_hero_ids or archive_id in occupied_hero_ids
            or archive_id in occupied_archive_ids or hero_id in occupied_archive_ids):
        _fail("hero-occupied-or-state-unknown")
    return provider, row


def _skin_setting_rows(provider: object) -> tuple[list[dict], dict[int, dict]]:
    if type(provider) is not dict:
        _fail("backhome-provider-invalid")
    rows = _repeated(provider, "hero_setting", "hero-setting-list-invalid")
    by_hero: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict
                or not _uint(row.get("hero_id"), positive=True)
                or not _uint(row.get("skin_id"), positive=True)
                or row["hero_id"] in by_hero):
            _fail("hero-setting-row-invalid")
        by_hero[row["hero_id"]] = row
    return rows, by_hero


def _eligible_skin(hero_id: int, skin_id: int, own: object,
                   values: object) -> tuple[dict, dict[int, dict]]:
    if type(values) is not dict:
        _fail("projection-values-invalid")
    provider, by_hero = _backhome_rows(values.get(PROVIDER_COMMAND))
    if hero_id not in by_hero:
        _fail("hero-not-in-backhome-provider")
    skins = _owned_skin_ids(own)
    if skin_id not in skins.get(hero_id, set()):
        _fail("skin-not-owned-by-unlocked-hero")
    rows, settings = _skin_setting_rows(provider)
    return provider, settings


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or not _uint(now, positive=True)):
        return None
    if command == _COMMAND:
        normalized = _request_values(request)
        if normalized is None:
            return None
        hero_id, lock_type = normalized
        kind = "dorm_hero_lock"
        normalized_request = {"hero_id": hero_id, "type": lock_type}
        target_id = hero_id
    else:
        normalized_skin = _skin_request_values(request)
        if normalized_skin is None:
            return None
        hero_id, skin_id, source = normalized_skin
        kind = "dorm_hero_skin"
        normalized_request = {"hero_id": hero_id, "skin_id": skin_id,
                              "source": source}
        target_id = hero_id
    return {
        "kind": kind,
        "target_id": target_id,
        "items": [],
        "timestamp": now,
        "request": normalized_request,
    }


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None:
        return None
    try:
        own = values.get(14009) if type(values) is dict else None
        if command == _COMMAND:
            _eligible_row(transaction["target_id"], own, values)
        else:
            _eligible_skin(transaction["target_id"], transaction["request"]["skin_id"],
                           own, values)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    required = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(transaction) is not dict or set(transaction) != required
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        _fail("intent-invalid")
    if transaction["kind"] == "dorm_hero_lock":
        normalized = _request_values(transaction.get("request"))
        if normalized is None or normalized[0] != transaction["target_id"]:
            _fail("intent-invalid")
    else:
        normalized_skin = _skin_request_values(transaction.get("request"))
        if normalized_skin is None or normalized_skin[0] != transaction["target_id"]:
            _fail("intent-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    result: set[int] = set()
    skin_targets: set[int] = set()
    if type(values) is not dict:
        return {"dorm_hero_lock": result, "dorm_hero_skin": skin_targets}
    try:
        provider, by_hero = _backhome_rows(values.get(PROVIDER_COMMAND))
    except ValueError:
        return {"dorm_hero_lock": result, "dorm_hero_skin": skin_targets}
    try:
        occupied_hero_ids, occupied_archive_ids = _occupied_ids(
            provider, values.get(58169),
        )
        owned = _owned_hero_ids(values.get(14009))
    except ValueError:
        occupied_hero_ids, occupied_archive_ids, owned = set(), set(), set()
    for hero_id, row in by_hero.items():
        archive_id = row["archives_id"]
        if (hero_id in owned
                and hero_id not in occupied_hero_ids
                and archive_id not in occupied_hero_ids
                and archive_id not in occupied_archive_ids
                and hero_id not in occupied_archive_ids):
            result.add(hero_id)
    try:
        unlocked_skins = _owned_skin_ids(values.get(14009))
        _setting_rows, _settings_by_hero = _skin_setting_rows(provider)
    except ValueError:
        unlocked_skins = {}
    for hero_id in by_hero:
        if hero_id in unlocked_skins and any(
                BACKHOME_HERO_SKIN_HERO.get(skin_id) == hero_id
                for skin_id in unlocked_skins[hero_id]):
            skin_targets.add(hero_id)
    return {"dorm_hero_lock": result, "dorm_hero_skin": skin_targets}


class Projector:
    """Persist lock/skin preferences as field-scoped overlays on 58001."""

    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        # h07 ReplayCheckpoint borrows this frozen seed provider for read-only
        # restore. Keep the existing local name as an alias for render fallback.
        self._base_provider = self._provider
        self._lock_by_hero: dict[int, int] = {}
        self._skin_by_hero: dict[int, int] = {}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        trial = deepcopy(self)
        if transaction["kind"] == "dorm_hero_lock":
            hero_id, lock_type = _request_values(transaction["request"])
            _provider, row = _eligible_row(hero_id, own, values)
            if row["is_lock"] != lock_type:
                trial._lock_by_hero[hero_id] = lock_type
        else:
            hero_id, skin_id, _source = _skin_request_values(transaction["request"])
            _provider, settings = _eligible_skin(hero_id, skin_id, own, values)
            current = settings.get(hero_id)
            if current is None or current["skin_id"] != skin_id:
                trial._skin_by_hero[hero_id] = skin_id
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-inventory-effect")
        self._lock_by_hero = trial._lock_by_hero
        self._skin_by_hero = trial._skin_by_hero
        return []

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if not self._lock_by_hero and not self._skin_by_hero:
            return values
        provider = values.get(PROVIDER_COMMAND)
        if provider is None:
            provider = self._provider
        source, by_hero = _backhome_rows(provider)
        candidate = deepcopy(source) if detached else dict(source)
        backhome_rows = _repeated(candidate, "backhome_hero", "backhome-provider-invalid")
        if self._lock_by_hero and not detached:
            backhome_rows = deepcopy(backhome_rows)
            candidate["backhome_hero"] = backhome_rows
        candidate_rows = {row["hero_id"]: row for row in backhome_rows}
        for hero_id, lock_type in self._lock_by_hero.items():
            row = candidate_rows.get(hero_id)
            if row is None:
                _fail("hero-disappeared-during-render")
            row["is_lock"] = lock_type
        if self._skin_by_hero:
            setting_rows, _setting_by_hero = _skin_setting_rows(candidate)
            merged_settings = deepcopy(setting_rows) if not detached else list(setting_rows)
            setting_by_hero = {row["hero_id"]: row for row in merged_settings}
            for hero_id, skin_id in self._skin_by_hero.items():
                if hero_id not in candidate_rows:
                    _fail("hero-disappeared-during-render")
                setting = setting_by_hero.get(hero_id)
                if setting is None:
                    merged_settings.append({"hero_id": hero_id, "skin_id": skin_id})
                else:
                    setting["skin_id"] = skin_id
            candidate["hero_setting"] = merged_settings
        values[PROVIDER_COMMAND] = candidate
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)


__all__ = [
    "BACKHOME_HERO_SKIN_HERO", "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS",
    "LOCK_FOR_IDOL_TRAINING", "LOCK_NONE", "LOCK_TYPES", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "SKIN_SOURCE_FURNITURE", "SKIN_SOURCE_VIEW",
    "SKIN_SOURCES",
    "RENDER_LAST", "REPLAY_KEY", "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT",
    "RULES_SHA256", "TRANSACTION_KINDS", "Projector", "allowed_targets", "make_transaction",
    "make_transaction_from_seed", "validate_intent", "validate_transaction",
]
