"""Apply local-compatible 73018 combo-skill level upgrades."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_combo_skill_upgrade_rules as rules


PROVIDER_COMMAND = 73001
DEPENDENCY_PROVIDER_COMMANDS = (14009,)
TRANSACTION_KINDS = frozenset({"combo_skill_upgrade"})
NO_TASK_EFFECT = True
RESULT_ONLY_RESPONSE = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
USE_PROVIDER_UPDATE_NOTIFICATION = True
RPC_SPECS = {
    73018: (
        "combo_skill_upgrade", "p73_pb.cs_73018", "p73_pb.sc_73019",
        {"cooperate_unique_skill_id"}, set(),
    ),
}

_UINT32_MAX = 0xFFFFFFFF
_MAX_SKILL_ROWS = 4096
_MAX_PROGRESS_ROWS = 64
_MAX_HERO_ROWS = 4096
_MAX_SKILL_INFO_ROWS = 256

RULES_DOCUMENT = {
    "rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "rpc_specs": {
        str(command): [kind, request, response, sorted(fields), sorted(repeated)]
        for command, (kind, request, response, fields, repeated) in RPC_SPECS.items()
    },
    "transaction_kind": "combo_skill_upgrade",
    "task_effect": False,
    "response_only": True,
    "full_provider_notification": False,
    "hero_notification": False,
    "incremental_notification": [73003, "p73_pb.sc_73003", "before 73019"],
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("combo-skill-upgrade-" + code)


def _uint(value: object, *, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT32_MAX


def _normalized_request(command: object, request: object) -> int | None:
    if (type(command) is not int or command != 73018
            or type(request) is not dict or set(request) != {"cooperate_unique_skill_id"}):
        return None
    skill_id = request.get("cooperate_unique_skill_id")
    if not _uint(skill_id, minimum=1) or skill_id not in rules.KNOWN_SKILL_IDS:
        return None
    return skill_id


def _provider(value: object) -> tuple[dict, dict[int, dict]]:
    if type(value) is not dict:
        _fail("provider-invalid")
    info = value.get("info")
    rows = info.get("skill_list", []) if type(info) is dict else None
    if type(rows) is not list or len(rows) > _MAX_SKILL_ROWS:
        _fail("provider-skill-list-invalid")
    by_id: dict[int, dict] = {}
    for row in rows:
        if (type(row) is not dict or not _uint(row.get("id"), minimum=1)
                or row["id"] not in rules.KNOWN_SKILL_IDS
                or not _uint(row.get("level"), minimum=1)
                or row["level"] > rules.MAX_LEVEL):
            _fail("provider-skill-row-invalid")
        skill_id = row["id"]
        if skill_id in by_id:
            _fail("provider-skill-row-duplicate")
        progress = row.get("progress_list", [])
        if type(progress) is not list or len(progress) > _MAX_PROGRESS_ROWS:
            _fail("provider-progress-list-invalid")
        seen_progress = set()
        for item in progress:
            if (type(item) is not dict or set(item) != {"id", "times"}
                    or not _uint(item.get("id"), minimum=1)
                    or item["id"] not in rules.PROGRESS_IDS
                    or not _uint(item.get("times"))
                    or item["id"] in seen_progress):
                _fail("provider-progress-row-invalid")
            seen_progress.add(item["id"])
        by_id[skill_id] = row
    return value, by_id


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {"combo_skill_upgrade": set()}
    try:
        _provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return {"combo_skill_upgrade": set()}
    # Capability is deliberately independent of current level, counters,
    # ownership, and eligibility. Those are replay-time facts.
    return {"combo_skill_upgrade": set(rules.KNOWN_SKILL_IDS)}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    skill_id = _normalized_request(command, request)
    if skill_id is None or not _uint(now, minimum=1):
        return None
    transaction = {
        "kind": "combo_skill_upgrade",
        "target_id": skill_id,
        "items": [],
        "timestamp": now,
        "request": {"cooperate_unique_skill_id": skill_id},
    }
    validate_intent(transaction)
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "combo_skill_upgrade"
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _uint(transaction.get("timestamp"), minimum=1)):
        _fail("intent-invalid")
    request = transaction.get("request")
    skill_id = _normalized_request(73018, request)
    if (skill_id is None or not _uint(transaction.get("target_id"), minimum=1)
            or transaction["target_id"] != skill_id
            or request != {"cooperate_unique_skill_id": skill_id}):
        _fail("intent-invalid")


validate_transaction = validate_intent


def validate_response(command: object, request: object, response: object) -> bool:
    return (
        _normalized_request(command, request) is not None
        and type(response) is dict and set(response) == {"result"}
        and type(response["result"]) is int and response["result"] == 0
    )


def _owned_heroes(own: object) -> dict[int, dict]:
    if type(own) is not dict or type(own.get("hero_info_list")) is not list:
        _fail("hero-provider-invalid")
    rows = own["hero_info_list"]
    if len(rows) > _MAX_HERO_ROWS:
        _fail("hero-provider-invalid")
    by_id: dict[int, dict] = {}
    for row in rows:
        base = row.get("hero_base_info") if type(row) is dict else None
        hero_id = base.get("id") if type(base) is dict else None
        unlock = row.get("unlock") if type(row) is dict else None
        if (not _uint(hero_id, minimum=1) or type(unlock) is not int or unlock not in (0, 1)):
            _fail("hero-row-invalid")
        if hero_id in by_id:
            _fail("hero-row-duplicate")
        by_id[hero_id] = row
    return by_id


def _total_related_skill_level(hero_row: dict, hero_id: int) -> int:
    base = hero_row.get("hero_base_info")
    if type(base) is not dict:
        _fail("hero-base-invalid")
    skill_info = rules.HERO_COMBO_SKILL_INFO.get(hero_id)
    if skill_info is None:
        _fail("hero-skill-config-missing")
    skill_id, template_id = skill_info
    skills = base.get("skill")
    if type(skills) is not list or len(skills) > _MAX_SKILL_INFO_ROWS:
        _fail("hero-skill-list-invalid")
    skill_levels = {}
    for row in skills:
        if (type(row) is not dict or not _uint(row.get("skill_id"), minimum=1)
                or not _uint(row.get("skill_level"))
                or row["skill_id"] in skill_levels):
            _fail("hero-skill-row-invalid")
        skill_levels[row["skill_id"]] = row["skill_level"]
    star = base.get("star")
    if not _uint(star, minimum=0) or star > 600:
        _fail("hero-star-invalid")
    base_level = skill_levels.get(skill_id, 0)  # HeroTools.GetSkillLv default.
    bonus = sum(
        amount for stage, slot, amount in rules.STAR_SKILL_UPS_BY_TEMPLATE[template_id]
        if slot == rules.COMBO_SKILL_RELATED_SKILL_SLOT and stage <= star
    )
    if base_level > _UINT32_MAX - bonus:
        _fail("hero-total-skill-level-overflow")
    return base_level + bonus


def _required_heroes(own: object, skill_id: int) -> dict[int, dict]:
    hero_rows = _owned_heroes(own)
    roles = rules.COMBO_SKILL_ROLES[skill_id]
    required = {}
    for hero_id in roles:
        row = hero_rows.get(hero_id)
        if row is None or row["unlock"] != 1:
            _fail("required-hero-not-owned")
        required[hero_id] = row
    if not required:
        _fail("combo-skill-role-config-invalid")
    return required


def _qualification_level(own: object, skill_id: int,
                         required: dict[int, dict] | None = None) -> int:
    if required is None:
        required = _required_heroes(own, skill_id)
    roles = rules.COMBO_SKILL_ROLES[skill_id]
    levels = []
    for hero_id in roles:
        levels.append(_total_related_skill_level(required[hero_id], hero_id))
    return min(levels)


def _check_gates(own: object, skill_id: int, level: int,
                 row: dict | None) -> None:
    conditions = rules.UPGRADE_CONDITIONS_BY_CURRENT_LEVEL.get(level)
    if conditions is None:
        _fail("current-level-invalid")
    required = _required_heroes(own, skill_id)
    progress_rows = [] if row is None else row.get("progress_list", [])
    progress = {item["id"]: item["times"] for item in progress_rows}
    total_skill_level = None
    for condition_id, condition_type, target in conditions:
        if condition_type == 1:
            if total_skill_level is None:
                total_skill_level = _qualification_level(own, skill_id, required)
            current = total_skill_level
        else:
            current = progress.get(condition_id, 0)
        if current < target:
            _fail("upgrade-condition-unmet")


class Projector:
    """Replay combo levels on the complete 73001 provider."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        if type(values) is not dict:
            _fail("projection-values-invalid")
        provider, _rows = _provider(values.get(PROVIDER_COMMAND))
        self._provider = deepcopy(provider)
        self._response = {"result": 0}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(values) is not dict or type(own) is not dict:
            _fail("projection-values-invalid")
        provider, rows = _provider(values.get(PROVIDER_COMMAND))
        skill_id = transaction["target_id"]
        row = rows.get(skill_id)
        level = 1 if row is None else row["level"]
        if level >= rules.MAX_LEVEL:
            _fail("max-level")
        _check_gates(own, skill_id, level, row)
        if row is None:
            # The current config has positive stored-count gates at both
            # upgrade levels, so a missing target row cannot qualify. Keep a
            # hard guard here in case a future rule change would make it do so.
            _fail("target-skill-row-missing")

        provider_candidate = deepcopy(provider)
        next_rows = provider_candidate["info"]["skill_list"]
        target_index = next(index for index, current in enumerate(next_rows)
                             if current["id"] == skill_id)
        next_rows[target_index]["level"] = level + 1
        trial = deepcopy(self)
        trial._provider = provider_candidate
        trial._response = {"result": 0}
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources):
            _fail("wallet-invalid")
        trial, _own_candidate, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        self._provider = trial._provider
        self._response = trial._response
        return []

    def render_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: object) -> dict:
        if type(values) is not dict:
            _fail("render-values-invalid")
        if self._provider is not None:
            # Role replay borrows this immutable complete provider internally;
            # apply always replaces it with a detached candidate.
            values[PROVIDER_COMMAND] = self._provider
        return values


def provider_update_notification(transaction: object, after_provider: object) -> tuple:
    validate_intent(transaction)
    _provider_value, rows = _provider(after_provider)
    row = rows.get(transaction["target_id"])
    if row is None:
        _fail("updated-skill-row-missing")
    return 73003, "p73_pb.sc_73003", {"skill": deepcopy(row)}


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "NO_TASK_EFFECT", "NOTIFY_HERO",
    "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "RESULT_ONLY_RESPONSE",
    "RPC_SPECS", "RULES_DOCUMENT", "RULES_SHA256", "TRANSACTION_KINDS",
    "USE_PROVIDER_UPDATE_NOTIFICATION", "Projector", "allowed_targets",
    "make_transaction", "provider_update_notification", "validate_intent",
    "validate_response", "validate_transaction",
]
