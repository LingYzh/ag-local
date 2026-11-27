"""Replay bounded Mimir chip-plan edits against the 50001 provider."""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json

from v5_server.business import h07_chips_rules as chip_rules


PROVIDER_COMMAND = 50001
REPLAY_KEY = (50001, "mimir_plans")
TRANSACTION_KINDS = frozenset({
    "mimir_plan_save", "mimir_plan_delete", "mimir_plan_rename",
})
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
_UINT32_MAX = 0xFFFFFFFF
_PLAN_CAPACITY = 10
_SECONDARY_LIMIT = 2
_NAME_LIMIT = 16
_COLLECTION_TARGET = 1

# These limits come from GameSetting.lua in the admitted 5.3.1/307/321 bundle.
_CONFIG = {
    "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "plan_capacity": _PLAN_CAPACITY,
    "secondary_limit": _SECONDARY_LIMIT,
    "name_limit": _NAME_LIMIT,
    "chip_rules": chip_rules.RULES_SHA256,
}
RULES_SHA256 = sha256(json.dumps(
    _CONFIG, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()

APPLY_RULES_DOCUMENT = {
    'command': 50014, 'response': 50015, 'provider': 50001,
    'request': ['kernel_chip_id', 'proposal_id'],
    'kernel': 'unlocked configured type 1',
    'proposal': 'existing projected proposal, up to two unique unlocked type 2 chips',
    'role_restrictions': 'reject nonzero subject or role type',
    'effect': 'result-only callback applies the selected proposal to the client ChipData cache',
    'persistence': '50014 accepted full replacement is committed in h07_chips.Projector private current-loadout DTO; no wallet mutation or extra 50001 push',
    'caller': 'current scheme UI uses dataTemplate/sectionProxy, direct 50014 caller not proven',
    'chip_rules': chip_rules.RULES_SHA256,
    'source_sha256': {
        'schema': '917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0',
        'bundle': 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
        'chip_action_trace': '70a496f80b4c26fdf285ccb28f16249d8e75e2152e30c0420ef4b2f4093269cf',
        'chip_data_trace': 'b3b30b7eb820c92fbdce5c3a3fedce087c755bcc38eda91065eed7324f812d2f',
    },
}
APPLY_RULES_SHA256 = sha256(json.dumps(
    APPLY_RULES_DOCUMENT, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
).encode('ascii')).hexdigest()

RPC_SPECS = {
    50008: ("mimir_plan_save", "p50_pb.cs_50008", "p50_pb.sc_50009",
            {"id", "name", "secondary"}, {"secondary"}),
    50010: ("mimir_plan_delete", "p50_pb.cs_50010", "p50_pb.sc_50011",
            {"id"}, set()),
    50012: ("mimir_plan_rename", "p50_pb.cs_50012", "p50_pb.sc_50013",
            {"id", "name"}, set()),
}


def _fail(code: str) -> None:
    raise ValueError(f"mimir-plan-{code}")


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _valid_name(value: object) -> bool:
    if type(value) is not str or not value or len(value) > _NAME_LIMIT:
        return False
    try:
        value.encode("utf-8", "strict")
    except UnicodeEncodeError:
        return False
    return any(not character.isspace() for character in value) and not any(
        ord(character) < 32 or ord(character) == 127 for character in value
    )


def _normalized_secondary(value: object) -> list[int] | None:
    if type(value) is not list or len(value) > _SECONDARY_LIMIT:
        return None
    seen = set()
    seen_spec_chars = set()
    result = []
    for chip_id in value:
        if (not _uint(chip_id, minimum=1) or chip_id in seen
                or chip_rules.CHIPS.get(chip_id, (None,))[0] != 2):
            return None
        spec_char = chip_rules.CHIPS[chip_id][1]
        if spec_char and spec_char in seen_spec_chars:
            return None
        if spec_char:
            seen_spec_chars.add(spec_char)
        seen.add(chip_id)
        result.append(chip_id)
    return result


def _normalized_request(command: object, request: object) -> dict | None:
    if type(command) is not int or command not in RPC_SPECS or type(request) is not dict:
        return None
    kind, _request_message, _response_message, fields, repeated = RPC_SPECS[command]
    if set(request) - fields or not (fields - repeated).issubset(request):
        return None
    normalized = dict(request)
    for field in repeated:
        normalized.setdefault(field, [])
    if command == 50008:
        secondary = _normalized_secondary(normalized["secondary"])
        if (not _uint(normalized["id"], minimum=1)
                or not _valid_name(normalized["name"]) or secondary is None):
            return None
        normalized["secondary"] = secondary
    elif command == 50010:
        if not _uint(normalized["id"], minimum=1):
            return None
    elif not _uint(normalized["id"], minimum=1) or not _valid_name(normalized["name"]):
        return None
    return normalized


def validate_intent(transaction: object) -> None:
    if type(transaction) is not dict or set(transaction) != {
            "kind", "target_id", "items", "timestamp", "request"}:
        _fail("intent-invalid")
    kind, target_id, items, timestamp, request = (
        transaction["kind"], transaction["target_id"], transaction["items"],
        transaction["timestamp"], transaction["request"],
    )
    command = next((cmd for cmd, spec in RPC_SPECS.items() if spec[0] == kind), None)
    normalized = _normalized_request(command, request)
    if (command is None or normalized is None or normalized != request
            or type(target_id) is not int or target_id != _COLLECTION_TARGET or items != []
            or not _uint(timestamp, minimum=1)):
        _fail("intent-invalid")


def make_transaction(command: int, request: object, now: int) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _uint(now, minimum=1):
        return None
    return {
        "kind": RPC_SPECS[command][0],
        # The target is the proposal collection; the client-selected ID lives
        # in request so a newly created ID is not constrained by the seed ACL.
        "target_id": _COLLECTION_TARGET,
        "items": [],
        "timestamp": now,
        "request": deepcopy(normalized),
    }


def _proposal_rows(provider: object) -> list[dict]:
    if type(provider) is not dict:
        _fail("provider-invalid")
    rows = provider.get("proposals", [])
    if type(rows) is not list:
        _fail("provider-invalid")
    seen = set()
    for row in rows:
        if (type(row) is not dict or not {"id", "name"}.issubset(row)
                or set(row) - {"id", "name", "secondary"}
                or not _uint(row.get("id"), minimum=1)
                or type(row.get("name")) is not str or row["id"] in seen):
            _fail("provider-invalid")
        secondary = row.get("secondary", [])
        if _normalized_secondary(secondary) is None:
            _fail("provider-invalid")
        seen.add(row["id"])
    return rows


def _owned_secondary(provider: dict, requested: list[int]) -> bool:
    unlocked = provider.get("unlock_secondary_chip", [])
    if type(unlocked) is not list:
        return False
    seen = set()
    for chip_id in unlocked:
        if not _uint(chip_id, minimum=1) or chip_id in seen:
            return False
        seen.add(chip_id)
    return all(chip_id in seen for chip_id in requested)


def validate_apply_request(provider: object, request: object) -> None:
    """Validate the stateless client-side application of a saved plan."""
    if (type(request) is not dict or set(request) != {'kernel_chip_id', 'proposal_id'}
            or not _uint(request.get('kernel_chip_id'), minimum=1)
            or not _uint(request.get('proposal_id'), minimum=1)):
        _fail('apply-request-invalid')
    kernel = request['kernel_chip_id']
    if chip_rules.CHIPS.get(kernel, (None,))[0] != 1 or type(provider) is not dict:
        _fail('apply-kernel-invalid')
    unlocked = provider.get('unlock_kernel_chip')
    if (type(unlocked) is not list or any(not _uint(x, minimum=1)
            or chip_rules.CHIPS.get(x, (None,))[0] != 1 for x in unlocked)
            or len(unlocked) != len(set(unlocked)) or kernel not in unlocked):
        _fail('apply-kernel-unowned')
    rows = _proposal_rows(provider)
    proposal = next((row for row in rows if row['id'] == request['proposal_id']), None)
    if proposal is None:
        _fail('apply-proposal-unowned')
    secondary = proposal.get('secondary', [])
    if _normalized_secondary(secondary) is None or not _owned_secondary(provider, secondary):
        _fail('apply-secondary-unowned')
    # Frozen ChipCfg's admitted type-2 rows have no hero/role restriction.
    if any(chip_rules.CHIPS[chip_id][1:3] != (0, 0) for chip_id in secondary):
        _fail('apply-secondary-restriction-unsupported')


def handle_apply_rpc(connection, frame):
    """Route 50014 through the shared durable gear transaction boundary."""
    if frame.command != 50014 or not getattr(connection._plan, '_role_transactions_enabled', False):
        return None
    from v5_server.business.h07_gear_rpc import handle_gear_rpc
    return handle_gear_rpc(connection, frame)


def allowed_targets(values: object) -> dict[str, set[int]]:
    """Plan edits target the account-owned proposal collection."""
    return {kind: {_COLLECTION_TARGET} for kind in TRANSACTION_KINDS}


def validate_response(command: int, request: object, response_values: object) -> bool:
    if (_normalized_request(command, request) is None
            or type(response_values) is not dict
            or type(response_values.get("result")) is not int
            or response_values.get("result") != 0):
        return False
    if command == 50008:
        return set(response_values) == {"result"}
    if command in (50010, 50012):
        return set(response_values) == {"result"}
    return False


def failure_response(command: int, request: object, result: int) -> dict:
    return {"result": result if _uint(result) else 2}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY

    def __init__(self, values: object):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        self._response: dict = {"result": 0}

    def replay_into(self, values):
        if self._provider is not None:
            base = values.get(PROVIDER_COMMAND)
            result = dict(base) if type(base) is dict else {}
            if "proposals" in self._provider:
                result["proposals"] = self._provider["proposals"]
            else:
                result.pop("proposals", None)
            values[PROVIDER_COMMAND] = result
        return values

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict[int, int], dict[int, int]]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        source = values.get(PROVIDER_COMMAND)
        if type(source) is dict:
            provider = deepcopy(source)
        else:
            provider = deepcopy(self._provider)
        if self._provider is not None:
            if "proposals" in self._provider:
                provider["proposals"] = deepcopy(self._provider["proposals"])
            else:
                provider.pop("proposals", None)
        proposals = _proposal_rows(provider)
        request = transaction["request"]
        plan_id = request["id"] if "id" in request else None
        index = next((i for i, row in enumerate(proposals) if row["id"] == plan_id), None)
        trial = copy(self)
        own_candidate = own if shared else deepcopy(own)

        if transaction["kind"] == "mimir_plan_save":
            if index is None and len(proposals) >= _PLAN_CAPACITY:
                _fail("capacity-exceeded")
            secondary = request["secondary"]
            if not _owned_secondary(provider, secondary):
                _fail("secondary-chip-not-owned")
            row = {} if index is None else deepcopy(proposals[index])
            row.update({"id": request["id"], "name": request["name"],
                        "secondary": list(secondary)})
            if index is None:
                proposals.append(row)
            else:
                proposals[index] = row
            provider["proposals"] = proposals
            trial._response = {"result": 0}
        elif transaction["kind"] == "mimir_plan_rename":
            if index is None:
                _fail("proposal-not-owned")
            proposals[index]["name"] = request["name"]
            provider["proposals"] = proposals
            trial._response = {"result": 0}
        else:
            if index is None:
                _fail("proposal-not-owned")
            del proposals[index]
            provider["proposals"] = proposals
            trial._response = {"result": 0}

        trial._provider = provider
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: dict, values: dict,
              balances: dict, sources: dict) -> list[dict[str, int]]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("inventory-invalid")
        trial, own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        self._provider = trial._provider
        self._response = trial._response
        if own_candidate is not own:
            own.clear()
            own.update(own_candidate)
        return []

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            base = values.get(PROVIDER_COMMAND)
            # Rendering into a detached/empty result still has to carry the
            # provider snapshot this projector was created from. The provider
            # is shared with h07_chips, so dropping its other fields here makes
            # the next projector see an invalid 50001 DTO.
            result = (deepcopy(base) if type(base) is dict else
                      deepcopy(self._provider) if type(self._provider) is dict else {})
            if "proposals" in self._provider:
                result["proposals"] = deepcopy(self._provider["proposals"])
            else:
                result.pop("proposals", None)
            values[PROVIDER_COMMAND] = result
        return values
