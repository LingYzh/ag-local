"""Mark a currently unlocked Rogue Team relic as viewed in its collection."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 88305
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (88305, "rogue_collection_view")
TRANSACTION_KINDS = frozenset({"rogue_collection_view"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RENDER_LAST = True

_COMMAND = 88312
_UINT32_MAX = 0xFFFFFFFF
_MAX_PROVIDER_ROWS = 4096
_TYPE_RELIC = 3
_TEMPLATE_ITEM_TEMP = {100001: 1}
# Static table rows from RogueTeamItemCfg for the only frozen RogueTeamCfg
# template in this bundle (item_temp 1, ITEM_TYPE.RELIC 3).
_RELIC_ITEM_IDS_BY_TEMP = {
    1: frozenset({
        1310001, 1310002, 1310003, 1310004, 1310005, 1310006, 1310007,
        1310008, 1310009, 1310010, 1310011, 1310012, 1310013, 1310014,
        1310015, 1310016, 1310017, 1310018, 1310019, 1310020, 1310021,
        1310022, 1310023, 1310024, 1310025, 1310026, 1310027, 1310028,
        1310029, 1310030, 1310031, 1310032, 1310033, 1310034, 1310035,
        1310036, 1310037, 1310038, 1310039, 1310040, 1310041, 1310042,
        1310043, 1310044, 1310045, 1310046, 1310048, 1310049, 1310050,
        1310051, 1310052, 1310053, 1310054, 1310055, 1310056, 1320001,
        1320002, 1320003, 1320004, 1320005, 1320006, 1330001, 1330002,
        1330003,
    }),
}
_REQUEST_FIELDS = {"template_id", "colllection_id", "type"}
RPC_SPECS = {
    _COMMAND: (
        "rogue_collection_view", "p88_pb.cs_88312", "p88_pb.sc_88313",
        _REQUEST_FIELDS, {"colllection_id"},
    ),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "Mark IDs as viewed only for the current supported template 100001 and its frozen item_temp=1 relic IDs; IDs must already occur in 88305.unlock_collection.",
    "duplicate": "Already viewed IDs are successful no-ops; request IDs are de-duplicated in order and provider view_collection remains unique.",
    "effects": {
        "provider": "88305.view_collection set union only; preserve template, current collection_list, unlock_collection, progress and unknown metadata.",
        "wallet": "unchanged",
        "tasks": "unchanged",
        "timers": "none",
        "notifications": "result only; successful client callback calls UpdateViewedIllustrated and emits CHALLENGE_ROGUE_TEAM_VIWED_ILLUSTRADED locally.",
    },
    "qualification": {
        "ui": "The relic panel builds configured relic IDs, includes only IDs where IsIllustratedUnlock is true and IsIllustratedViewd is false, then sends type=3.",
        "provider": "Do not require membership in current collection_list: the caller does not test it, and that list is current-run collection state.",
        "config": "RogueTeamCfg[template_id].item_temp joined with RogueTeamItemCfg rows having type=ITEM_TYPE.RELIC (3).",
    },
    "frozen_allowlist": {
        "template_item_temp": {str(template): item_temp
                                for template, item_temp in _TEMPLATE_ITEM_TEMP.items()},
        "relic_item_ids_by_item_temp": {
            str(item_temp): sorted(item_ids)
            for item_temp, item_ids in _RELIC_ITEM_IDS_BY_TEMP.items()
        },
    },
    "source_sha256": {
        "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "ChallengeRogueTeamAction": "c63bc865a420f2f32d6a37bc2d92cfbe4a9a3f26453c0e44c3ee08650f536819",
        "ChallengeRogueTeamIllustratedData": "6c1b11f8719545387c72c08eced7bdc309700c67471e23afa68a09056570c5da",
        "ChallengeRogueTeamConst": "a00ef0fd2224b9b3cbf907500dd2421e70668f7b34c50b1cd5d4873ec08f0783",
        "ChallengeRogueTeamIllustratedRelicPanel": "2714f522597c226d760a8ee34695676de614cc46005593498c87e1338bcd01bc",
        "RogueTeamCfg": "cdf62843402b0cbf159aac4c05479409f1e7befc6e3db3ee7f7924457046671d",
        "RogueTeamItemCfg": "7d44db364a5239f6e78a20c530ca3f5e6c52bb2aa7e469ad6fc39788f3a87965",
    },
    "wire": {
        "cs_88312": ["template_id:uint32 required", "colllection_id:uint32 repeated", "type:uint32 required"],
        "sc_88313": ["result:uint32 required"],
        "relic_type": 3,
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _normalize_request(request: object) -> dict | None:
    if type(request) is not dict or set(request) != _REQUEST_FIELDS:
        return None
    template_id = request.get("template_id")
    collection_ids = request.get("colllection_id")
    collection_type = request.get("type")
    if (not _uint(template_id, positive=True)
            or template_id not in _TEMPLATE_ITEM_TEMP
            or collection_type != _TYPE_RELIC or type(collection_type) is not int
            or type(collection_ids) is not list or not collection_ids
            or len(collection_ids) > len(_valid_relic_ids(template_id))):
        return None
    if any(not _uint(ident, positive=True) for ident in collection_ids):
        return None
    return {
        "template_id": template_id,
        "colllection_id": list(dict.fromkeys(collection_ids)),
        "type": _TYPE_RELIC,
    }


def _collection_state(values: object) -> tuple[dict, set[int], set[int]]:
    if type(values) is not dict:
        raise ValueError("rogue-collection-values-invalid")
    provider = values.get(PROVIDER_COMMAND)
    if type(provider) is not dict:
        raise ValueError("rogue-collection-provider-invalid")
    template_id = provider.get("template_id")
    if (not _uint(template_id, positive=True)
            or template_id not in _TEMPLATE_ITEM_TEMP):
        raise ValueError("rogue-collection-template-unsupported")
    unlocked_value = provider.get("unlock_collection", [])
    viewed_value = provider.get("view_collection", [])
    collection_value = provider.get("collection_list", [])
    if (type(unlocked_value) is not list or len(unlocked_value) > _MAX_PROVIDER_ROWS
            or type(viewed_value) is not list or len(viewed_value) > _MAX_PROVIDER_ROWS
            or type(collection_value) is not list
            or len(collection_value) > _MAX_PROVIDER_ROWS):
        raise ValueError("rogue-collection-repeated-invalid")
    unlocked: set[int] = set()
    for ident in unlocked_value:
        if not _uint(ident, positive=True) or ident in unlocked:
            raise ValueError("rogue-collection-unlock-invalid")
        unlocked.add(ident)
    viewed: set[int] = set()
    for ident in viewed_value:
        if not _uint(ident, positive=True) or ident in viewed:
            raise ValueError("rogue-collection-view-invalid")
        viewed.add(ident)
    for row in collection_value:
        item_list = row.get("item_list", []) if type(row) is dict else None
        if (type(row) is not dict or not _uint(row.get("type"), positive=True)
                or type(item_list) is not list or len(item_list) > _MAX_PROVIDER_ROWS):
            raise ValueError("rogue-collection-current-list-invalid")
        for ident in item_list:
            if not _uint(ident, positive=True):
                raise ValueError("rogue-collection-current-item-invalid")
    return provider, unlocked, viewed


def _valid_relic_ids(template_id: int) -> frozenset[int]:
    item_temp = _TEMPLATE_ITEM_TEMP.get(template_id)
    return _RELIC_ITEM_IDS_BY_TEMP.get(item_temp, frozenset())


def _validate_eligible(request: dict, values: object) -> tuple[dict, set[int], set[int]]:
    provider, unlocked, viewed = _collection_state(values)
    if provider["template_id"] != request["template_id"]:
        raise ValueError("rogue-collection-template-mismatch")
    relic_ids = _valid_relic_ids(request["template_id"])
    if not relic_ids or any(ident not in relic_ids or ident not in unlocked
                            for ident in request["colllection_id"]):
        raise ValueError("rogue-collection-item-not-unlocked-relic")
    return provider, unlocked, viewed


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if type(command) is not int or command != _COMMAND or not _uint(now, positive=True):
        return None
    normalized = _normalize_request(request)
    if normalized is None:
        return None
    return {
        "kind": "rogue_collection_view",
        "target_id": normalized["template_id"],
        "items": [],
        "timestamp": now,
        "request": normalized,
    }


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None:
        return None
    try:
        _validate_eligible(transaction["request"], values)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "rogue_collection_view"
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), positive=True)):
        raise ValueError("rogue-collection-intent-invalid")
    normalized = _normalize_request(transaction.get("request"))
    if normalized is None or normalized["template_id"] != transaction["target_id"]:
        raise ValueError("rogue-collection-intent-invalid")
    if normalized != transaction["request"]:
        raise ValueError("rogue-collection-intent-noncanonical")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    try:
        provider, _unlocked, _viewed = _collection_state(values)
        targets = {provider["template_id"]}
    except ValueError:
        targets = set()
    return {"rogue_collection_view": targets}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._view_ids: list[int] = []

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        _provider, _unlocked, viewed = _validate_eligible(
            transaction["request"], values,
        )
        trial = deepcopy(self)
        for ident in transaction["request"]["colllection_id"]:
            if ident not in viewed and ident not in trial._view_ids:
                trial._view_ids.append(ident)
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            raise ValueError("rogue-collection-inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            raise ValueError("rogue-collection-unexpected-inventory-effect")
        self._view_ids = trial._view_ids
        return []

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            raise ValueError("rogue-collection-render-invalid")
        if not self._view_ids:
            return values
        provider = values.get(PROVIDER_COMMAND)
        if provider is None:
            provider = self._provider
        if type(provider) is not dict:
            raise ValueError("rogue-collection-provider-invalid")
        template_id = provider.get("template_id")
        request = {
            "template_id": template_id,
            "colllection_id": list(self._view_ids),
            "type": _TYPE_RELIC,
        }
        _provider, _unlocked, viewed = _validate_eligible(
            request, {PROVIDER_COMMAND: provider},
        )
        candidate = deepcopy(provider) if detached else dict(provider)
        candidate["view_collection"] = list(provider.get("view_collection", [])) + [
            ident for ident in self._view_ids if ident not in viewed
        ]
        values[PROVIDER_COMMAND] = candidate
        return values

    def render_into(self, values: object) -> dict:
        return self._merge(values, detached=True)

    def replay_into(self, values: object) -> dict:
        return self._merge(values, detached=False)


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "RENDER_LAST", "REPLAY_KEY",
    "RESULT_ONLY_RESPONSE", "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256",
    "TRANSACTION_KINDS", "Projector", "allowed_targets", "make_transaction",
    "make_transaction_from_seed", "validate_intent", "validate_transaction",
]
