"""Save and delete private Idol Dance DIY sequences in the role's native slots."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json


PROVIDER_COMMAND = 58195
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = (58195, "dance_diy_sequence")
TRANSACTION_KINDS = frozenset({"dance_diy_sequence_delete", "dance_diy_sequence_save"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
RENDER_LAST = True

_COMMAND = 58200
_UINT32_MAX = 0xFFFFFFFF
_MAX_SEQUENCE_ROWS = 4096
_REQUEST_FIELDS = {"pos"}
_SAVE_COMMAND = 58198
_PRIVATE_POSITIONS = frozenset(range(1, 11))
_SCENES = frozenset({101, 102, 103, 104, 105})
# One editor slot per segment across the native song's tracks.
_MUSIC_SLOTS = {1001: 16, 1002: 9, 1003: 10, 1004: 8, 1005: 10}
_ACTIONS = frozenset({
    0, 1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1101, 1102,
    2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008, 2009, 2101,
    3001, 3002, 3003, 3004, 3005, 3006, 3007, 3008, 3009, 3101,
    4001, 4002, 4003, 4004, 4005, 4006, 4007, 4008, 4101,
    5001, 5002, 5003, 5004, 5005, 5006, 5007, 5008, 5101,
})
RPC_SPECS = {
    _SAVE_COMMAND: (
        "dance_diy_sequence_save", "p58_pb.cs_58198", "p58_pb.sc_58199",
        {"sequence"}, set(),
    ),
    _COMMAND: (
        "dance_diy_sequence_delete", "p58_pb.cs_58200", "p58_pb.sc_58201",
        _REQUEST_FIELDS, set(),
    ),
}

RULES_DOCUMENT = {
    "format": 2,
    "scope": "Create or replace a private 58195.sequence_list row by slot. Delete may also remove an existing legacy position.",
    "save_catalog": {"positions": sorted(_PRIVATE_POSITIONS), "scenes": sorted(_SCENES),
                     "song_slots": _MUSIC_SLOTS, "action_ids": sorted(_ACTIONS)},
    "duplicate": "A missing position is rejected; the client sends an existing MyData row once and its success callback removes it locally.",
    "effects": {
        "provider": "58195.sequence_list slot edit; preserve shared rows and imported metadata.",
        "wallet": "unchanged",
        "tasks": "unchanged",
        "timers": "none",
        "notifications": "Result only. The client updates its private slot after success.",
    },
    "source_sha256": {
        "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "IdolTraineeAction": "7d62667839164fb976c1dd3e2e90c0336755428b985bd354b9e388a8ac961e0a",
        "DanceEditView": "502ff617adc9974721a4cbf15ed4fbd54535fbf9abb8d0d202c810bd89f1a855",
        "IdolTraineeConst": "df3715e60c4cde178fe32110bfb0b7f8605cfb0375b27b5479e6ed5327718d22",
        "DanceDIYMainView": "a881de479534df7cb2bf14c4203e99f13ea852914df501216b70d8bf17ad264d",
        "IdolTraineeData": "36f53ec0f65d6f46354f9ef1ccb759970bea7374faee00eb7127a7eec897217a",
    },
    "wire": {
        "cs_58200": ["pos:uint32 required"],
        "sc_58201": ["result:uint32 required"],
        "ui_scope": "DanceDIYMainView.OnDelItem sends only when item.source == DataSource.MyData (1); IdolTraineeData.GetDanceDIYAvailableSlotIdx starts at pos=1 and checks through DanceDIYSlotLimit.",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _sequence_rows(values: object) -> tuple[dict, dict[int, dict]]:
    if type(values) is not dict:
        raise ValueError("dance-sequence-values-invalid")
    provider = values.get(PROVIDER_COMMAND, {})
    if type(provider) is not dict:
        raise ValueError("dance-sequence-provider-invalid")
    rows_value = provider.get("sequence_list", [])
    if type(rows_value) is not list or len(rows_value) > _MAX_SEQUENCE_ROWS:
        raise ValueError("dance-sequence-list-invalid")
    rows: dict[int, dict] = {}
    for row in rows_value:
        if (type(row) is not dict or not _uint(row.get("pos"), positive=True)
                or type(row.get("base_sequence")) is not dict
                or row["pos"] in rows):
            raise ValueError("dance-sequence-row-invalid")
        rows[row["pos"]] = row
    return provider, rows


def _valid_save_row(row):
    if type(row) is not dict or set(row) != {"pos", "base_sequence"}:
        return False
    if not _uint(row["pos"]) or row["pos"] not in _PRIVATE_POSITIONS:
        return False
    base = row["base_sequence"]
    if type(base) is not dict or set(base) != {"scene_id", "music_id", "action_id_list"}:
        return False
    scene, song, actions = base["scene_id"], base["music_id"], base["action_id_list"]
    return (_uint(scene) and scene in _SCENES and _uint(song) and song in _MUSIC_SLOTS
            and type(actions) is list and len(actions) == _MUSIC_SLOTS[song]
            and all(_uint(action) and action in _ACTIONS for action in actions))


def make_transaction(command: object, request: object, now: object) -> dict | None:
    if type(command) is not int or type(request) is not dict or not _uint(now, positive=True):
        return None
    if command == _SAVE_COMMAND and set(request) == {"sequence"} and _valid_save_row(request["sequence"]):
        pos = request["sequence"]["pos"]
    elif command == _COMMAND and set(request) == _REQUEST_FIELDS and _uint(request["pos"], positive=True):
        pos = request["pos"]
    else:
        return None
    return {
        "kind": RPC_SPECS[command][0],
        "target_id": pos,
        "items": [],
        "timestamp": now,
        "request": deepcopy(request),
    }


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    transaction = make_transaction(command, request, now)
    if transaction is None:
        return None
    try:
        _provider, rows = _sequence_rows(values)
    except ValueError:
        return None
    return transaction if command == _SAVE_COMMAND or transaction["target_id"] in rows else None


def make_transaction_for_plan(command, request, now, plan, settings):
    # Slot ownership is resolved against the projected state during preview,
    # including new slots created since the immutable seed.
    return make_transaction(command, request, now)


def already_saved(provider, row):
    _, rows = _sequence_rows({PROVIDER_COMMAND: provider})
    saved = rows.get(row["pos"], {}).get("base_sequence", {})
    return all(saved.get(key) == value for key, value in row["base_sequence"].items())


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or not _uint(transaction.get("target_id"), positive=True)
            or type(transaction.get("items")) is not list or transaction["items"] != []):
        raise ValueError("dance-sequence-intent-invalid")
    command = _SAVE_COMMAND if transaction["kind"] == "dance_diy_sequence_save" else _COMMAND
    if transaction != make_transaction(command, transaction["request"], transaction["timestamp"]):
        raise ValueError("dance-sequence-intent-invalid")


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    try:
        _provider, rows = _sequence_rows(values)
    except ValueError:
        return {kind: set() for kind in TRANSACTION_KINDS}
    return {"dance_diy_sequence_delete": set(rows) | _PRIVATE_POSITIONS,
            "dance_diy_sequence_save": set(_PRIVATE_POSITIONS)}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    RENDER_LAST = RENDER_LAST

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND, {}) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        self._delete_positions: set[int] = set()
        self._saved_sequences: dict[int, dict] = {}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", object, dict, dict]:
        validate_intent(transaction)
        _provider, rows = _sequence_rows(values)
        pos = transaction["target_id"]
        trial = deepcopy(self)
        # Historical checkpoints only have the deletion set.
        if not hasattr(trial, "_saved_sequences"):
            trial._saved_sequences = {}
        if transaction["kind"] == "dance_diy_sequence_save":
            trial._saved_sequences[pos] = deepcopy(transaction["request"]["sequence"]["base_sequence"])
            trial._delete_positions.discard(pos)
        else:
            if pos in trial._delete_positions or (pos not in rows and pos not in trial._saved_sequences):
                raise ValueError("dance-sequence-position-not-owned")
            trial._saved_sequences.pop(pos, None)
            trial._delete_positions.add(pos)
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            raise ValueError("dance-sequence-inventory-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            raise ValueError("dance-sequence-unexpected-inventory-effect")
        self._delete_positions = trial._delete_positions
        self._saved_sequences = trial._saved_sequences
        return []

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            raise ValueError("dance-sequence-render-invalid")
        edits = getattr(self, "_saved_sequences", {})
        if not self._delete_positions and not edits:
            return values
        provider = values.get(PROVIDER_COMMAND)
        if provider is None:
            provider = self._provider if self._provider is not None else {}
        if type(provider) is not dict:
            raise ValueError("dance-sequence-provider-invalid")
        rows = provider.get("sequence_list", [])
        if type(rows) is not list:
            raise ValueError("dance-sequence-list-invalid")
        # Validate before filtering so malformed rows cannot silently disappear.
        _provider, by_pos = _sequence_rows({PROVIDER_COMMAND: provider})
        candidate = deepcopy(provider) if detached else dict(provider)
        output = []
        for row in candidate.get("sequence_list", []):
            pos = row["pos"]
            if pos in self._delete_positions:
                continue
            if pos in edits:
                row = {**row, "base_sequence": {**row["base_sequence"], **deepcopy(edits[pos])}}
            output.append(row)
        for pos in sorted(edits.keys() - by_pos.keys()):
            output.append({"pos": pos, "base_sequence": deepcopy(edits[pos])})
        candidate["sequence_list"] = output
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
    "already_saved", "make_transaction_for_plan", "make_transaction_from_seed",
    "validate_intent", "validate_transaction",
]
