"""Pure teaching-clear delegation for the existing hero-trial progress owner.

This module deliberately does not define a Projector, route, database writer,
or receipt journal.  Its callers attach the optional base-teaching provider to
the original :mod:`h08_hero_trial` owner and dispatch only ``teaching_clear_v1``
through these functions.
"""
from copy import deepcopy
from hashlib import sha256
import json
import uuid

from . import h09_teaching_data as data
from . import h09_teaching_progress as progress


KIND = "teaching_clear_v1"
BASE = progress.BASE
HERO = progress.HERO
_UINT32_MAX = 0xFFFFFFFF
_INT32_MAX = 0x7FFFFFFF
_BATTLE_ID_LIMIT = 1 << 52
_MISSING = object()

RULES_DOCUMENT = {
    "version": 1,
    "kind": KIND,
    "catalog_sha256": data.DATA_SHA256,
    "progress_rules_sha256": progress.RULES_SHA256,
    "target": "native Chapter 402/403 members only; stage id is target id",
    "request_fields": ["battle_id", "save_id", "user_level", "before_sha256",
                       "after_sha256", "rules_sha256"],
    "identity": "positive battle id below 2^52; canonical UUID4 save id; exact account level 5..100",
    "fresh": "only exact original provider 0 marker {fresh_policy_version:10} proves missing zero state",
    "unknown": "missing inherited provider remains null in the finite owner hash and cannot clear",
    "progress_hash": "canonical SHA256 of only normalized providers 47001 and 47003, including null",
    "first_drops": "native guaranteed currency drops from the catalog when current clear count is zero",
    "repeat": "accepted repeats increment uint32 progress and carry no items",
    "owner": "original h08_hero_trial.Projector; 47003 remains _provider and 47001 is optional _base_provider",
    "wallet": "original h08_item_grants route; currency source 15009; response balance capped at int32",
    "excluded": ["account EXP", "stamina", "NPC ownership", "RNG", "history", "second Projector"],
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"),
                                  ensure_ascii=True).encode("ascii")).hexdigest()


def _fail(code):
    raise ValueError("teaching-owner-" + code)


def _projector(projector):
    # Keep h08 free of an import cycle: the integration wrapper can import this
    # module only when it dispatches the new kind.
    from . import h08_hero_trial

    if type(projector) is not h08_hero_trial.Projector:
        _fail("projector-type-invalid")
    if not hasattr(projector, "_provider"):
        _fail("hero-owner-missing")
    return projector


def _values(values):
    if type(values) is not dict:
        _fail("values-invalid")
    return values


def _fresh(values):
    marker = values.get(0)
    return (type(marker) is dict and set(marker) == {"fresh_policy_version"}
            and type(marker["fresh_policy_version"]) is int
            and marker["fresh_policy_version"] == 10)


def _timestamp(value):
    if type(value) is not int or not 1 <= value <= _UINT32_MAX:
        _fail("timestamp-invalid")
    return value


def _save_id(value):
    if type(value) is not str:
        _fail("save-id-invalid")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        _fail("save-id-invalid")
    if parsed.version != 4 or str(parsed) != value:
        _fail("save-id-invalid")
    return value


def _live_save_id(values):
    marker = values.get(-77)
    if (type(marker) is not dict or set(marker) != {"version", "save_id"}
            or type(marker.get("version")) is not int or marker["version"] != 1):
        _fail("live-save-marker-invalid")
    return _save_id(marker["save_id"])


def _user_level(values):
    provider = values.get(12009)
    if type(provider) is not dict:
        _fail("user-provider-missing")
    level = provider.get("user_level")
    if type(level) is not int or not 5 <= level <= 100:
        _fail("user-level-invalid")
    return level


def _provider(projector, command, values):
    if command == HERO:
        provider = projector._provider
    else:
        # A pre-extension reader can lack _base_provider. In that case the
        # current decoded 47001 value is safer than a cached or synthetic None.
        provider = getattr(projector, "_base_provider", _MISSING)
        if provider is _MISSING:
            provider = values.get(BASE)
    if provider is None:
        return None
    return progress.validate_provider(command, provider)


def _owner_pair(projector, values):
    projector = _projector(projector)
    values = _values(values)
    fresh = _fresh(values)
    pair = {BASE: _provider(projector, BASE, values),
            HERO: _provider(projector, HERO, values)}
    if fresh:
        baselines = progress.fresh_providers()
        for command in (BASE, HERO):
            if pair[command] is None:
                pair[command] = baselines[command]
    return pair


def _canonical_provider(command, provider):
    if provider is None:
        return None
    normalized = progress.validate_provider(command, provider)
    if command == BASE:
        normalized["base_stage_list"].sort(key=lambda row: row["id"])
    else:
        owners = normalized["hero_teaching_list"]
        for row in owners:
            row["stage_list"].sort(key=lambda stage: stage["id"])
        owners.sort(key=lambda row: row["hero_id"])
    return normalized


def _progress_sha256(pair):
    # String keys make the hash DTO explicit and independent of Python's JSON
    # treatment of integer mapping keys.
    dto = {str(BASE): _canonical_provider(BASE, pair[BASE]),
           str(HERO): _canonical_provider(HERO, pair[HERO])}
    return sha256(json.dumps(dto, sort_keys=True, separators=(",", ":"),
                            ensure_ascii=True).encode("ascii")).hexdigest()


def _copy_owner(projector):
    return deepcopy(_projector(projector))


def _planned_clear(stage_id, pair):
    # The helper owns all membership, finite-row, repeat and uint32 checks.
    state = {BASE: deepcopy(pair[BASE]), HERO: deepcopy(pair[HERO])}
    planned = progress.apply_win(stage_id, state, fresh=False)
    next_pair = {BASE: deepcopy(pair[BASE]), HERO: deepcopy(pair[HERO])}
    next_pair[planned["command"]] = progress.validate_provider(
        planned["command"], planned["provider"])
    return planned, next_pair


def _wallet_grant(own, values, items, timestamp):
    from . import h08_item_grants

    try:
        grant = h08_item_grants.grant_rewards(own, values, items, timestamp)
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError("teaching-owner-wallet-invalid") from exc
    if (set(grant.wallet_rewards) != set(grant.wallet_sources)
            or any(h08_item_grants.wallet_provider(item_id) != 15009
                   or source != 15009
                   for item_id, source in grant.wallet_sources.items())):
        _fail("wallet-route-invalid")
    return grant


def _valid_hash(value):
    return (type(value) is str and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def validate_intent(tx):
    """Validate the complete immutable shape of a new teaching clear intent."""
    fields = {"kind", "target_id", "items", "timestamp", "request"}
    if (type(tx) is not dict or set(tx) != fields or tx.get("kind") != KIND
            or type(tx.get("target_id")) is not int):
        _fail("intent-invalid")
    try:
        plan = progress.stage_plan(tx["target_id"])
    except (TypeError, ValueError) as exc:
        raise ValueError("teaching-owner-stage-invalid") from exc
    _timestamp(tx["timestamp"])
    request = tx["request"]
    request_fields = {"battle_id", "save_id", "user_level", "before_sha256",
                      "after_sha256", "rules_sha256"}
    if type(request) is not dict or set(request) != request_fields:
        _fail("request-invalid")
    battle_id = request.get("battle_id")
    if (type(battle_id) is not int or not 1 <= battle_id < _BATTLE_ID_LIMIT):
        _fail("battle-id-invalid")
    try:
        _save_id(request.get("save_id"))
    except ValueError as exc:
        raise ValueError("teaching-owner-save-id-invalid") from exc
    user_level = request.get("user_level")
    if type(user_level) is not int or not 5 <= user_level <= 100:
        _fail("user-level-invalid")
    if (not _valid_hash(request.get("before_sha256"))
            or not _valid_hash(request.get("after_sha256"))):
        _fail("progress-hash-invalid")
    if request.get("rules_sha256") != RULES_SHA256:
        _fail("rules-pin-invalid")
    items = tx["items"]
    if type(items) is not list:
        _fail("items-invalid")
    for row in items:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or type(row.get("id")) is not int or row["id"] <= 0
                or type(row.get("num")) is not int or row["num"] <= 0
                or row["id"] > _UINT32_MAX or row["num"] > _UINT32_MAX):
            _fail("items-invalid")
    if items not in ([], plan["rewards"]):
        _fail("items-invalid")
    return None


def bootstrap(projector, values):
    """Attach the optional 47001 provider to the existing 47003 owner.

    The original ``_provider`` remains the 47003 owner. Missing inherited
    providers remain ``None``; only a trusted fresh marker may initialize the
    in-memory zero baselines. Rendering those baselines writes no record.
    """
    projector = _projector(projector)
    values = _values(values)
    if projector._provider is not None:
        progress.validate_provider(HERO, projector._provider)
    fresh = _fresh(values)
    if projector._provider is None and fresh:
        projector._provider = deepcopy(progress.fresh_providers()[HERO])
    base_provider = getattr(projector, "_base_provider", _MISSING)
    if base_provider is _MISSING:
        base_provider = values.get(BASE)
        if base_provider is not None:
            base_provider = progress.validate_provider(BASE, base_provider)
        elif fresh:
            base_provider = progress.fresh_providers()[BASE]
        projector._base_provider = deepcopy(base_provider)
    elif base_provider is None and fresh:
        projector._base_provider = deepcopy(progress.fresh_providers()[BASE])
    elif base_provider is not None:
        progress.validate_provider(BASE, base_provider)
    return projector


def allowed_targets(values):
    """Return the native member stages whose owning progress is authoritative."""
    values = _values(values)
    fresh = _fresh(values)
    result = set()
    for command, members in ((BASE, progress.BASE_IDS), (HERO, progress.HERO_IDS)):
        provider = values.get(command)
        if provider is not None:
            try:
                progress.validate_provider(command, provider)
            except (TypeError, ValueError) as exc:
                raise ValueError("teaching-owner-provider-invalid") from exc
            result.update(members)
        elif fresh:
            result.update(members)
    return {KIND: result}


def make_transaction(projector, stage_id, battle_id, now, own, values):
    """Build a no-side-effect clear intent bound to the current finite owner."""
    projector = _projector(projector)
    values = _values(values)
    if type(own) is not dict:
        _fail("own-invalid")
    if type(battle_id) is not int or not 1 <= battle_id < _BATTLE_ID_LIMIT:
        _fail("battle-id-invalid")
    _timestamp(now)
    before = _owner_pair(projector, values)
    planned, after = _planned_clear(stage_id, before)
    request = {
        "battle_id": battle_id,
        "save_id": _live_save_id(values),
        "user_level": _user_level(values),
        "before_sha256": _progress_sha256(before),
        "after_sha256": _progress_sha256(after),
        "rules_sha256": RULES_SHA256,
    }
    tx = {"kind": KIND, "target_id": stage_id,
          "items": deepcopy(planned["rewards"]), "timestamp": now,
          "request": request}
    validate_intent(tx)
    return tx


def _transition(projector, tx, own, values, shared=False):
    """Prepare one validated progress transition and one original grant result."""
    projector = _projector(projector)
    values = _values(values)
    validate_intent(tx)
    if type(own) is not dict or type(shared) is not bool:
        _fail("projection-invalid")
    request = tx["request"]
    if request["save_id"] != _live_save_id(values):
        _fail("save-id-mismatch")
    if request["user_level"] != _user_level(values):
        _fail("user-level-mismatch")

    before = _owner_pair(projector, values)
    if request["before_sha256"] != _progress_sha256(before):
        _fail("before-hash-mismatch")
    planned, after = _planned_clear(tx["target_id"], before)
    if tx["items"] != planned["rewards"]:
        _fail("items-mismatch")
    if request["after_sha256"] != _progress_sha256(after):
        _fail("after-hash-mismatch")

    grant = _wallet_grant(own, values, tx["items"], tx["timestamp"])
    next_owner = _copy_owner(projector)
    if planned["command"] == HERO:
        next_owner._provider = deepcopy(after[HERO])
    else:
        next_owner._base_provider = deepcopy(after[BASE])
    next_own = own if shared else deepcopy(own)
    return next_owner, next_own, grant


def preview(projector, tx, own, values, shared=False):
    """Verify all bindings and return a detached next owner and currency deltas."""
    next_owner, next_own, grant = _transition(projector, tx, own, values, shared)
    return next_owner, next_own, {}, dict(grant.wallet_rewards)


def apply(projector, tx, own, values, balances, sources):
    """Atomically advance this owner and the original 15009 wallet maps.

    Validation and deterministic grant routing finish before any caller-owned
    input changes. The ``own`` argument is never modified because this kind
    grants only the catalog's native currencies.
    """
    projector = _projector(projector)
    values = _values(values)
    if type(balances) is not dict or type(sources) is not dict or balances is sources:
        _fail("wallet-maps-invalid")
    next_owner, _shared_own, grant = _transition(
        projector, tx, own, values, shared=True)

    next_balances = dict(balances)
    next_sources = dict(sources)
    for item_id, delta in grant.wallet_rewards.items():
        if (type(item_id) is not int or item_id <= 0 or type(delta) is not int
                or delta <= 0 or grant.wallet_sources.get(item_id) != 15009):
            _fail("wallet-delta-invalid")
        if (item_id in next_balances) != (item_id in next_sources):
            _fail("wallet-source-missing")
        if item_id in next_sources and next_sources[item_id] != 15009:
            _fail("wallet-source-conflict")
        current = next_balances.get(item_id, 0)
        if type(current) is not int or not 0 <= current <= _UINT32_MAX:
            _fail("wallet-balance-invalid")
        if current + delta > _INT32_MAX:
            _fail("wallet-response-overflow")
        next_balances[item_id] = current + delta
        next_sources[item_id] = 15009

    # Only 47003 or 47001 changes for this target; the next owner was built
    # from this owner's current snapshot, preserving any interleaved legacy
    # 4031170 mutation on the other provider.
    balances.clear()
    balances.update(next_balances)
    sources.clear()
    sources.update(next_sources)
    projector._provider = deepcopy(next_owner._provider)
    if hasattr(next_owner, "_base_provider"):
        projector._base_provider = deepcopy(next_owner._base_provider)
    elif hasattr(projector, "_base_provider"):
        del projector._base_provider
    return deepcopy(tx["items"])


def render_into(projector, values):
    """Render both owned providers without replacing unknown state by ``None``."""
    projector = _projector(projector)
    values = _values(values)
    fresh = _fresh(values)
    for command, field in ((BASE, "_base_provider"), (HERO, "_provider")):
        provider = _provider(projector, command, values)
        if provider is not None:
            values[command] = deepcopy(provider)
        elif fresh:
            values[command] = deepcopy(progress.fresh_providers()[command])
        # Unknown inherited progress is intentionally omitted. In particular,
        # never write None on top of a provider another reader already supplied.
    return values


__all__ = ["BASE", "HERO", "KIND", "RULES_DOCUMENT", "RULES_SHA256",
           "allowed_targets", "apply", "bootstrap", "make_transaction",
           "preview", "render_into", "validate_intent"]
