"""Atomic, read-list-only projection for the bounded 14510 oath-story RPC."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business import h08_oath_story_read_rules as rules


PROVIDER_COMMAND = 14501
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
REPLAY_KEY = "h08_oath_story_reads"
TRANSACTION_KINDS = frozenset({"oath_story_read"})
RPC_SPECS = {
    14510: ("oath_story_read", "p14_pb.cs_14510", "p14_pb.sc_14511",
            {"oath_plot"}, set()),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = True

_UINT32_MAX = 0xFFFFFFFF
_MAX_HERO_ROWS = 4096
_MAX_REPEATED_IDS = 4096
_COMMAND_BY_KIND = {spec[0]: command for command, spec in RPC_SPECS.items()}

RULES_DOCUMENT = {
    "rules_sha256": rules.RULES_SHA256,
    "provider_command": PROVIDER_COMMAND,
    "dependency_provider_commands": list(DEPENDENCY_PROVIDER_COMMANDS),
    "extra_provider_commands": list(EXTRA_PROVIDER_COMMANDS),
    "transaction_kind": "oath_story_read",
    "replay_key": REPLAY_KEY,
    "rpc": RPC_SPECS[14510][:3],
    "ownership_cap": "all statically supported hero IDs when 14501 is structurally valid; no row/level/oath/read-state filtering",
    "qualification": "WeddingCfg per-hero story plus ConditionCfg type 330002 and matching oath_level threshold; no oath bool or 14009 ownership gate",
    "provider_effect": "append only requested IDs not already present to the matching row's oath_plot.text_list; preserve all other fields and rows",
    "response": "14511 result-only ACK; callbacks retain request fields locally",
    "failure": "result=2 and no provider or ledger write for the complete batch",
    "notifications": "14511 only; no 14501 push, 14007 hero push, wallet, or task effect",
    "idempotence": "already-read IDs qualify normally, then yield an equal projection and zero durable writes",
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("oath-story-read-" + code)


def _uint(value: object) -> bool:
    return type(value) is int and 0 <= value <= _UINT32_MAX


def _positive_uint(value: object) -> bool:
    return type(value) is int and 1 <= value <= _UINT32_MAX


def _normalized_request(command: object, request: object) -> dict | None:
    if (type(command) is not int or command not in RPC_SPECS
            or type(request) is not dict or set(request) != {"oath_plot"}):
        return None
    oath_plot = request.get("oath_plot")
    if (type(oath_plot) is not dict
            or set(oath_plot) not in ({"hero_id"}, {"hero_id", "text_list"})):
        return None
    hero_id = oath_plot.get("hero_id")
    if not _positive_uint(hero_id) or hero_id not in rules.SUPPORTED_HERO_IDS:
        return None
    story_ids = oath_plot.get("text_list", [])
    if (type(story_ids) is not list or not 1 <= len(story_ids) <= 2
            or any(not _positive_uint(story_id) for story_id in story_ids)
            or len(story_ids) != len(set(story_ids))):
        return None
    return {"oath_plot": {"hero_id": hero_id, "text_list": list(story_ids)}}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    normalized = _normalized_request(command, request)
    if normalized is None or not _positive_uint(now):
        return None
    hero_id = normalized["oath_plot"]["hero_id"]
    transaction = {
        "kind": RPC_SPECS[command][0],
        "target_id": hero_id,
        "items": [],
        "timestamp": now,
        "request": normalized,
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    """Require initialized provider structure while keeping row qualification in replay."""
    if type(values) is not dict:
        return None
    try:
        _read_provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return None
    return make_transaction(command, request, now)


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict or set(transaction) !=
            {"kind", "target_id", "items", "timestamp", "request"}
            or type(transaction.get("kind")) is not str
            or transaction.get("kind") not in TRANSACTION_KINDS
            or not _positive_uint(transaction.get("target_id"))
            or type(transaction.get("items")) is not list
            or transaction["items"] != []
            or not _positive_uint(transaction.get("timestamp"))):
        _fail("intent-invalid")
    command = _COMMAND_BY_KIND[transaction["kind"]]
    normalized = _normalized_request(command, transaction.get("request"))
    if (normalized is None or normalized != transaction["request"]
            or normalized["oath_plot"]["hero_id"] != transaction["target_id"]):
        _fail("intent-invalid")


validate_transaction = validate_intent


def _read_provider(value: object) -> tuple[dict[int, dict], dict[int, list[int]]]:
    if type(value) is not dict:
        _fail("provider-missing-or-invalid")
    rows = value.get("hero_oath", [])
    if type(rows) is not list or len(rows) > _MAX_HERO_ROWS:
        _fail("hero-list-invalid")
    heroes: dict[int, dict] = {}
    read_lists: dict[int, list[int]] = {}
    for row in rows:
        if type(row) is not dict:
            _fail("hero-row-invalid")
        hero_id = row.get("hero_id")
        if (not _uint(hero_id) or hero_id in heroes
                or type(row.get("oath")) is not bool
                or not _uint(row.get("oath_level"))
                or type(row.get("nick")) is not str
                or type(row.get("picture_link")) is not str
                or not _uint(row.get("oath_time"))):
            _fail("hero-row-invalid")
        time_list = row.get("time_list", [])
        if (type(time_list) is not list or len(time_list) > _MAX_REPEATED_IDS
                or any(not _uint(stamp) for stamp in time_list)):
            _fail("hero-time-list-invalid")
        oath_plot = row.get("oath_plot")
        if (type(oath_plot) is not dict or not _uint(oath_plot.get("hero_id"))
                or oath_plot["hero_id"] != hero_id):
            _fail("hero-oath-plot-invalid")
        text_list = oath_plot.get("text_list", [])
        if (type(text_list) is not list or len(text_list) > _MAX_REPEATED_IDS
                or any(not _uint(story_id) for story_id in text_list)):
            _fail("hero-oath-read-list-invalid")
        heroes[hero_id] = row
        read_lists[hero_id] = text_list
    return heroes, read_lists


def allowed_targets(values: object) -> dict[str, set[int]]:
    targets = {kind: set() for kind in TRANSACTION_KINDS}
    if type(values) is not dict:
        return targets
    try:
        _read_provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return targets
    # This is a static capability. A valid empty repeated list is initialized,
    # though projector qualification still requires a matching oath row.
    return {"oath_story_read": set(rules.SUPPORTED_HERO_IDS)}


def allowed_role_targets(values: object) -> dict[str, set[int]]:
    """Compatibility alias for initialization capability builders."""
    return allowed_targets(values)


def _qualify(hero_id: int, story_id: int, heroes: dict[int, dict]) -> None:
    rule = rules.STORY_RULES.get(story_id)
    if rule is None:
        _fail("story-unknown")
    if rule.hero_id != hero_id:
        _fail("story-hero-mismatch")
    row = heroes.get(hero_id)
    if row is None:
        _fail("hero-row-missing")
    # Match the bounded P08Support GetOathLevel threshold check. The oath bool
    # and 14009 ownership/unlock are intentionally not consulted here.
    if row["oath_level"] < rule.minimum_oath_level:
        _fail("oath-level-insufficient")


def validate_response(command: object, request: object, response: object) -> bool:
    normalized = _normalized_request(command, request)
    if (normalized is None or type(response) is not dict
            or set(response) != {"result"}
            or type(response.get("result")) is not int
            or response["result"] != 0):
        return False
    hero_id = normalized["oath_plot"]["hero_id"]
    return all(rules.STORY_RULES.get(story_id) is not None
               and rules.STORY_RULES[story_id].hero_id == hero_id
               for story_id in normalized["oath_plot"]["text_list"])


def failure_response(command: object, request: object, result: object) -> dict:
    code = result if type(result) is int and 1 <= result <= _UINT32_MAX else 2
    return {"result": code}


class Projector:
    """Replay story reads without owning any other oath-row field."""

    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        provider = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(provider) if type(provider) is dict else None
        # Only fresh IDs written by this projector are retained. Rendering
        # merges them onto the latest provider so sibling oath domains survive.
        self._read_ids: dict[int, list[int]] = {}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False):
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            _fail("projection-invalid")
        provider_value = values.get(PROVIDER_COMMAND)
        if type(provider_value) is not dict:
            provider_value = self._provider
        heroes, read_lists = _read_provider(provider_value)
        request = transaction["request"]["oath_plot"]
        hero_id, story_ids = request["hero_id"], request["text_list"]
        for story_id in story_ids:
            _qualify(hero_id, story_id, heroes)

        trial = deepcopy(self)
        existing = set(read_lists[hero_id])
        additions = [story_id for story_id in story_ids
                     if story_id not in existing
                     and story_id not in trial._read_ids.get(hero_id, [])]
        if additions:
            trial._read_ids.setdefault(hero_id, []).extend(additions)
        own_candidate = own if shared else deepcopy(own)
        return trial, own_candidate, {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict[str, int]]:
        if (type(own) is not dict or type(values) is not dict
                or type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            _fail("projection-state-invalid")
        trial, _own, costs, refunds = self.preview(
            transaction, own, values, shared=True,
        )
        if costs or refunds:
            _fail("unexpected-cost")
        self._read_ids = trial._read_ids
        return []

    def _merge(self, values: object, *, detached: bool) -> dict:
        if type(values) is not dict:
            _fail("render-state-invalid")
        result = deepcopy(values) if detached else values
        if not self._read_ids:
            return result
        base = result.get(PROVIDER_COMMAND)
        if type(base) is not dict:
            base = self._provider
        heroes, _read_lists = _read_provider(base)
        provider = deepcopy(base) if detached else dict(base)
        rows = list(provider.get("hero_oath", []))
        for hero_id, additions in self._read_ids.items():
            row_index = next((index for index, row in enumerate(rows)
                              if row.get("hero_id") == hero_id), None)
            if row_index is None:
                _fail("hero-row-missing")
            row = deepcopy(rows[row_index]) if detached else dict(rows[row_index])
            plot = deepcopy(row["oath_plot"]) if detached else dict(row["oath_plot"])
            current = list(plot.get("text_list", []))
            seen = set(current)
            for story_id in additions:
                if story_id not in seen:
                    current.append(story_id)
                    seen.add(story_id)
            plot["text_list"] = current
            row["oath_plot"] = plot
            rows[row_index] = row
        provider["hero_oath"] = rows
        result[PROVIDER_COMMAND] = provider
        return result

    def render_into(self, values: object) -> dict:
        """Merge the read-list patch into a detached provider/output."""
        if type(values) is not dict:
            _fail("render-state-invalid")
        rendered = self._merge(values, detached=True)
        values.clear()
        values.update(rendered)
        return values

    def replay_into(self, values: object) -> dict:
        """Merge only read IDs into the private replay view."""
        return self._merge(values, detached=False)

    render_into_shared = render_into
