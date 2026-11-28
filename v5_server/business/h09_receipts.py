"""Deterministic offline receipt and capability extraction for SQLite saves.

This module consumes already validated legacy v7 state, bound seed providers,
typed replay results, or a bounded append batch. It does not validate or alter
the authoritative JSON/seed binding, invent missing progress, or decide that
an unrecognized business event is safe to ignore.

Receipt keys are canonical JSON arrays. Import sources use the pre-existing
one-based stream sequence; mutation sources use the one-based relative index
within the supplied append batch. Seed-only evidence has ``source=None`` and
is explicitly tagged ``legacy_seed``.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import date
from typing import Any


REGISTRY_VERSION = 1
STREAM_FIELDS = {
    "role": "role_transactions",
    "daily": "daily_sign_claims",
    "seven": "seven_day_sign_claims",
    "monthly": "monthly_card_claims",
}
MAX_BATCH_RECORDS = 128
DAILY_SIGN_ACTIVITY_ID = 3


class ReceiptExtractionError(ValueError):
    """A fixed-code failure for malformed extractor inputs."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _fail(code: str) -> None:
    raise ReceiptExtractionError("receipt-extraction-" + code)


def _canonical(value: Any) -> bytes:
    from v5_server.business.h09_sqlite_store import StoreError, canonical

    try:
        return canonical(value)
    except StoreError:
        _fail("value-invalid")


def _digest(value: Any) -> str:
    from v5_server.business.h09_sqlite_store import digest

    return digest(_canonical(value))


def canonical_key(parts: list[Any] | tuple[Any, ...]) -> str:
    """Encode a typed key as canonical JSON, preserving bool/int/string types."""
    if type(parts) not in (list, tuple) or not parts:
        _fail("key-shape-invalid")
    return _canonical(list(parts)).decode("ascii")


def _uint(value: Any, *, positive: bool = True, maximum: int = 0xFFFFFFFFFFFFFFFF) -> bool:
    return type(value) is int and (value >= 1 if positive else value >= 0) and value <= maximum


def _source(source: tuple[str, int], streams: set[str]) -> tuple[str, int]:
    if (type(source) is not tuple or len(source) != 2
            or type(source[0]) is not str or source[0] not in streams
            or not _uint(source[1])):
        _fail("source-invalid")
    return source


def _receipt(family: str, key_parts: list[Any], input_value: Any, result: Any,
             source: tuple[str, int] | None, origin: str) -> dict:
    if (type(family) is not str or not family
            or origin not in ("legacy_state", "legacy_seed", "mutation")
            or (source is None and origin == "mutation")):
        _fail("receipt-shape-invalid")
    streams = set(STREAM_FIELDS)
    if source is not None:
        source = _source(source, streams)
    # Validate both payloads with the storage's exact JSON rules before returning.
    _canonical(input_value)
    _canonical(result)
    return {
        "key": canonical_key(key_parts),
        "family": family,
        "input_sha256": _digest({"family": family, "key": key_parts,
                                  "input": input_value, "result": result}),
        "source": source,
        "origin": origin,
        "result": deepcopy(result),
    }


def _unsupported(report: dict, *, source: tuple[str, int] | None,
                  kind: str, reason: str, family: str | None = None) -> None:
    item = {"source": source, "kind": kind, "reason": reason}
    if family is not None:
        item["family"] = family
    report["unsupported"].append(item)


def _no_receipt(report: dict, *, source: tuple[str, int] | None,
                kind: str, reason: str) -> None:
    report["no_receipt"].append({"source": source, "kind": kind, "reason": reason})


def _result_for(event_results: Any, source: tuple[str, int], kind: str,
                family: str) -> Any:
    if type(event_results) is not dict or source not in event_results:
        _fail("typed-result-missing-" + kind)
    result = event_results[source]
    _canonical(result)
    return result


def _index_bucket(report: dict, namespace: str, kind: str) -> dict:
    bucket = report["_index_buckets"].get(namespace)
    if bucket is None:
        bucket = {"namespace": namespace, "kind": kind, "entries": {}}
        report["_index_buckets"][namespace] = bucket
    elif bucket["kind"] != kind:
        _fail("index-kind-conflict")
    return bucket


def _add_index(report: dict, namespace: str, kind: str, key: Any, value: Any = True,
               *, source: tuple[str, int] | None = None) -> None:
    if kind not in ("set", "map"):
        _fail("index-kind-invalid")
    if kind == "set" and value is not True:
        _fail("set-value-invalid")
    _canonical(key)
    _canonical(value)
    bucket = _index_bucket(report, namespace, kind)
    existing = bucket["entries"].get(_canonical(key))
    if existing is not None:
        if existing[0] != key or existing[1] != value:
            _unsupported(report, source=source, kind="index", reason="index-key-conflict")
        return
    bucket["entries"][_canonical(key)] = (deepcopy(key), deepcopy(value))


def _new_report(mode: str) -> dict:
    return {
        "registry_version": REGISTRY_VERSION,
        "mode": mode,
        "receipts": [],
        "unsupported": [],
        "no_receipt": [],
        "duplicates": [],
        "indexes": [],
        "role_capabilities": {},
        "role_highwater": {},
        "_index_buckets": {},
        "_receipt_keys": {},
    }


def _emit_receipt(report: dict, receipt: dict, *, legacy_strict: bool) -> None:
    prior = report["_receipt_keys"].get(receipt["key"])
    if prior is None:
        report["_receipt_keys"][receipt["key"]] = receipt
        report["receipts"].append(receipt)
        return
    same = (prior["input_sha256"] == receipt["input_sha256"]
            and prior["result"] == receipt["result"])
    report["duplicates"].append({
        "family": receipt["family"],
        "source": receipt["source"],
        "same_input_and_result": same,
    })
    if legacy_strict or not same:
        _unsupported(report, source=receipt["source"], kind="receipt",
                     family=receipt["family"], reason=(
                         "duplicate-receipt-key" if same else "receipt-key-conflict"))


def _period_for_task(timestamp: int, task_id: int) -> tuple[str, str]:
    from v5_server.business import h07_task_rewards as tasks

    rule = tasks.TASK_RULES.get(task_id)
    if rule is None:
        _fail("task-rule-missing")
    task_type = rule[0]
    if task_id in tasks.IDOL_STAGE_TASK_IDS or task_id in tasks.RESIDENT_TASK_IDS or task_type in tasks.PERMANENT_TASK_TYPES:
        return "permanent", "forever"
    if task_type in (tasks.DAILY_TASK_TYPE, tasks.PASSPORT_DAILY_TASK_TYPE):
        return "daily", tasks._daily_epoch(timestamp).isoformat()
    if task_id in tasks.PASSPORT_SEASON_TASK_IDS:
        return "passport-season", tasks._weekly_epoch(timestamp).isoformat()
    if task_type in tasks.WEEKLY_TASK_TYPES:
        return "weekly", tasks._weekly_epoch(timestamp).isoformat()
    _fail("task-period-unsupported")


_NO_RECEIPT_SPECIAL_CASES = {
    "big_month_card_purchase": "native currency debit and 34101 entitlement activation without a reward receipt",
    "newbie_first_purchase_notice_clear": "first-purchase-notice-read-without-reward",
    "profile_expiry_notice_ack_v1": "per-kind-expired-profile-notice-ack-without-reward",
    'profile_timed_expire_v1': 'profile-selection-expiry-without-reward',
    'vehicle_ball_v1': 'validated-activity-state-with-monotonic-buff-claim-flag',
    'kadas_race_v1': 'validated-race-unlocks-without-wallet-reward',
    'rogue_card_v1': 'validated-story-challenge-state-with-task-projection-and-no-wallet-reward',
    'newbie_task_observation': 'validated-native-user-task-observation-without-reward',
    'idol_pve_prepare_v2': 'idol-pve-attempt-without-reward-receipt',
    'idol_pve_finish_v2': 'idol-pve-score-without-reward-receipt',
    'idol_daily_refresh': 'idol-daily-state-maintenance-without-reward-receipt',
    'resident_music_record': 'music-score-progress-without-reward-receipt',
    'appearance_skin_unlock': 'permanent-appearance-without-currency-or-instance-reward',
    'idol_train': 'training-progress-without-reward-receipt',
    'idol_camp_deploy': 'idol-camp-positions-without-reward-receipt',
    'canteen_recovery': 'canteen-fatigue-anchor-without-reward-receipt',
    'canteen_furniture_upgraded': 'repeatable-item2-debit-without-reward-receipt',
    'weekly_black_zone_reset': 'owned-state-or-configuration-update',
    'canteen_single_meal': 'canteen-daily-state-without-reward-receipt',
    'chapter19_scan': 'chapter-map-progress-without-reward',
    'chapter19_collect': 'chapter-map-progress-without-reward',
    'chapter19_event': 'chapter-map-progress-without-reward',
    'chapter19_day': 'chapter-map-progress-without-reward',
    'chapter19_clue': 'chapter-map-progress-without-reward',
    'chapter_map_read': 'chapter-map-progress-without-reward',
    'chapter_map_move': 'chapter-map-progress-without-reward',
    'chapter_map_track': 'chapter-map-progress-without-reward',
    'chapter_map_quit': 'chapter-map-progress-without-reward',
    'chapter_map_advance': 'battle-bound-chapter-map-progress-without-reward',
    "dorm_deploy": "dorm-placement-without-reward-receipt",
    "dorm_recall": "dorm-placement-without-reward-receipt",
    "dorm_gift": "dorm-gift-without-reward-receipt",
    "draw_confirm": "durable-draw-response-ack-without-reward-receipt",
    "weak_guide_finish": "progress-flag-without-reward-receipt",
    "gm_chat_read": "durable-chat-ack-without-reward-receipt",
}

_MIMIR_NO_RECEIPT_POLICY = {
    "mimir_chip_manage": "mimir-chip-install-or-uninstall-without-reward-receipt",
    "mimir_chip_reset": "mimir-chip-clear-without-reward-receipt",
    "mimir_plan_apply": "mimir-plan-application-without-reward-receipt",
}


def _claim_items(items: Any) -> list[dict]:
    if type(items) is not list:
        _fail("claim-items-invalid")
    normalized = []
    for row in items:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row["id"]) or not _uint(row["num"])):
            _fail("claim-item-invalid")
        normalized.append({"id": row["id"], "num": row["num"]})
    return normalized


def _proof_for(event_proofs: Any, source: tuple[str, int], kind: str) -> dict:
    if type(event_proofs) is not dict:
        _fail("typed-transition-proof-missing-" + kind)
    proof = event_proofs.get(source)
    if (type(proof) is not dict
            or not {"before_projector", "after_projector", "values"}.issubset(proof)):
        _fail("typed-transition-proof-missing-" + kind)
    if type(proof["values"]) is not dict:
        _fail("typed-transition-values-missing-" + kind)
    return proof


def _typed_projector_pair(proof: dict, projector_type: type, kind: str) -> tuple[Any, Any]:
    before = proof.get("before_projector")
    after = proof.get("after_projector")
    if type(before) is not projector_type or type(after) is not projector_type:
        _fail("typed-projector-pair-invalid-" + kind)
    return before, after


def _provider_at(values: dict, command: int, kind: str) -> dict:
    provider = values.get(command)
    if type(provider) is not dict:
        _fail("typed-provider-missing-" + kind)
    return provider


def _canteen_task_claim_receipts(transaction: dict, source: tuple[str, int], *,
                                 origin: str, event_results: Any,
                                 event_proofs: Any, report: dict, put: Any) -> None:
    from v5_server.business import h08_canteen_claim as canteen

    proof = _proof_for(event_proofs, source, "canteen_task_claim")
    before, after = _typed_projector_pair(proof, canteen.Projector,
                                          "canteen_task_claim")
    values = proof["values"]
    provider = _provider_at(values, canteen.PROVIDER_COMMAND, "canteen_task_claim")
    architecture_id = transaction.get("target_id")
    if not _uint(architecture_id) or type(transaction.get("request")) is not dict:
        _fail("canteen-task-identity-invalid")
    try:
        preview, _own, _costs, _refunds = before.preview(
            transaction, {}, values, shared=True,
        )
        expected_response = preview._response
        resets = preview._reset_by_room_pos
        _canteen, _entrust, tasks, _heroes = canteen._canteen_rows(
            provider, architecture_id,
        )
    except (KeyError, TypeError, ValueError):
        _fail("canteen-task-entitlement-invalid")
    applied_rewards = _result_for(event_results, source, "canteen_task_claim",
                                  "canteen_task_claim")
    expected_rewards = []
    extras_by_pos = {row["pos"]: row for row in expected_response["extra_reward"]}
    resets_by_pos = {row["pos"]: row for row in expected_response["entrust"]}
    for claim in transaction["request"]["claims"]:
        expected_rewards.extend(extras_by_pos[claim["pos"]]["reward_list"])
    if (applied_rewards != expected_rewards or after._response != expected_response
            or preview.__dict__ != after.__dict__
            or type(before._reset_by_room_pos) is not dict
            or type(after._reset_by_room_pos) is not dict):
        _fail("canteen-task-transition-mismatch")
    claims = transaction["request"].get("claims")
    if type(claims) is not list:
        _fail("canteen-task-claims-invalid")
    for claim in claims:
        pos = claim.get("pos") if type(claim) is dict else None
        if (not _uint(pos) or pos not in tasks or pos not in extras_by_pos
                or pos not in resets_by_pos):
            _fail("canteen-task-position-invalid")
        before_row = tasks[pos]
        reset = resets_by_pos[pos]
        if (after._reset_by_room_pos.get((architecture_id, pos)) != reset
                or resets.get((architecture_id, pos)) != reset):
            _fail("canteen-task-reset-proof-invalid")
        # The exact dispatched task row is the entitlement generation. It is
        # narrower than a provider hash and does not use the client RNG seed as
        # a substitute for a stable claim identity.
        signature = deepcopy(before_row)
        signature_digest = _digest(signature)
        position_result = {
            "extra_reward": deepcopy(extras_by_pos[pos]),
            "reset": deepcopy(reset),
            "items": deepcopy(extras_by_pos[pos]["reward_list"]),
        }
        put("canteen_task_claim",
            ["canteen_task_claim", architecture_id, pos, signature_digest],
            {"architecture_id": architecture_id, "pos": pos,
             "task_generation": signature, "seed": claim["seed"]},
            position_result)


def _canteen_business_claim_receipt(transaction: dict, source: tuple[str, int], *,
                                    origin: str, event_results: Any,
                                    event_proofs: Any, report: dict, put: Any) -> None:
    from v5_server.business import h08_canteen_business as canteen

    proof = _proof_for(event_proofs, source, "canteen_business_claim")
    before, after = _typed_projector_pair(proof, canteen.Projector,
                                          "canteen_business_claim")
    values = proof["values"]
    _provider_at(values, 58001, "canteen_business_claim")
    _provider_at(values, 58003, "canteen_business_claim")
    architecture_id = transaction.get("target_id")
    timestamp = transaction.get("timestamp")
    before_state = getattr(before, "_business", None)
    after_state = getattr(after, "_business", None)
    expected_fields = {"earnings", "last_earnings_update_time",
                       "last_receive_earnings_time"}
    if (architecture_id != 4 or not _uint(timestamp)
            or type(transaction.get("request")) is not dict
            or transaction["request"] != {"architecture_id": 4}
            or type(before_state) is not dict or set(before_state) != expected_fields
            or type(after_state) is not dict or set(after_state) != expected_fields
            or not getattr(before, "_active", False)
            or not getattr(after, "_active", False)):
        _fail("canteen-business-entitlement-invalid")
    amount = before_state["earnings"]
    if not _uint(amount, positive=True):
        _no_receipt(report, source=source, kind="canteen_business_claim",
                    reason="empty-bank-claim-has-no-reward")
        return
    expected_after = deepcopy(before_state)
    expected_after["earnings"] = 0
    expected_after["last_receive_earnings_time"] = timestamp
    before_accruing = getattr(before, "_accruing", None)
    after_accruing = getattr(after, "_accruing", None)
    if (not _uint(before_accruing) or not _uint(after_accruing)
            or after_state != expected_after
            or after_accruing != before_accruing + amount
            or after._response != {"result": 0, "earnings": amount}):
        _fail("canteen-business-transition-mismatch")
    applied_rewards = _result_for(event_results, source, "canteen_business_claim",
                                  "canteen_business_claim")
    if applied_rewards != []:
        _fail("canteen-business-result-mismatch")
    # last_receive_earnings_time marks the prior collection boundary, while
    # last_earnings_update_time plus earnings identifies the accrued bank.
    signature = [before_state["last_receive_earnings_time"],
                 before_state["last_earnings_update_time"], amount]
    put("canteen_business_claim", ["canteen_business_claim", 4, *signature],
        {"architecture_id": 4, "bank_signature": signature,
         "timestamp": timestamp},
        {"response": deepcopy(after._response), "earnings": amount,
         "items": applied_rewards})


def _expired_material_claim_receipt(transaction: dict, source: tuple[str, int], *,
                                    origin: str, event_results: Any,
                                    event_proofs: Any, report: dict, put: Any) -> None:
    from v5_server.business import h08_expired_materials as expired

    proof = _proof_for(event_proofs, source, "expired_material_claim")
    before, after = _typed_projector_pair(proof, expired.Projector,
                                          "expired_material_claim")
    values = proof["values"]
    value_provider = _provider_at(values, expired.PROVIDER_COMMAND,
                                  "expired_material_claim")
    source_provider = before._provider if type(before._provider) is dict else value_provider
    try:
        preview, _own, costs, refunds = before.preview(
            transaction, {}, values, shared=True,
        )
        provider, totals = expired._validated_provider(source_provider)
    except (KeyError, TypeError, ValueError):
        _fail("expired-material-queue-invalid")
    timestamp = transaction.get("timestamp")
    if not _uint(timestamp) or type(transaction.get("request")) is not dict:
        _fail("expired-material-identity-invalid")
    applied_rewards = _result_for(event_results, source, "expired_material_claim",
                                  "expired_material_claim")
    expected_rewards = [{"id": item_id, "num": amount}
                        for item_id, amount in sorted(refunds.items()) if amount]
    if (applied_rewards != expected_rewards or after._response != {"result": 0}
            or preview._response != {"result": 0} or costs):
        _fail("expired-material-result-mismatch")
    if not totals:
        _no_receipt(report, source=source, kind="expired_material_claim",
                    reason="empty-expiry-queue-has-no-reward")
        return
    expected_provider = deepcopy(preview._provider)
    if after._provider != expected_provider:
        _fail("expired-material-queue-transition-mismatch")
    queue_signature = deepcopy(provider.get("invalid_item_list", []))
    timed_sources = proof.get("timed_sources", proof["values"].get("timed_sources", []))
    if (type(timed_sources) is not list or any(type(row) is not list or len(row) != 2
            or row[0] not in ("batch", "entitlement") or not _uint(row[1]) for row in timed_sources)
            or len({(row[0], row[1]) for row in timed_sources}) != len(timed_sources)):
        _fail("expired-material-timed-sources-invalid")
    for category, ident in timed_sources:
        put("timed_expired_claim", ["timed_expired_claim", category, ident],
            {"source_kind": category, "source_id": ident}, {"items": expected_rewards})
    signature_digest = _digest(queue_signature)
    put("expired_material_claim",
        ["expired_material_claim", signature_digest, timestamp],
        {"queue": queue_signature, "timestamp": timestamp},
        {"items": expected_rewards, "response": deepcopy(after._response)})


def _seizure_reward_receipts(transaction: dict, source: tuple[str, int], *,
                             origin: str, event_results: Any,
                             event_proofs: Any, report: dict, put: Any) -> None:
    from v5_server.business import h08_seizure_rewards as seizure

    proof = _proof_for(event_proofs, source, "seizure_reward")
    before, after = _typed_projector_pair(proof, seizure.Projector, "seizure_reward")
    values = proof["values"]
    value_provider = _provider_at(values, seizure.PROVIDER_COMMAND, "seizure_reward")
    source_provider = before._provider if type(before._provider) is dict else value_provider
    request = transaction.get("request")
    timestamp = transaction.get("timestamp")
    if type(request) is not dict or not _uint(timestamp):
        _fail("seizure-reward-identity-invalid")
    ids = seizure._normalized_ids(request.get("id_list"))
    if ids is None:
        _fail("seizure-reward-ids-invalid")
    try:
        preview, _own, costs, refunds = before.preview(
            transaction, {}, values, shared=True,
        )
        expected_provider = preview._provider
    except (KeyError, TypeError, ValueError):
        _fail("seizure-reward-period-invalid")
    rewards = seizure._reward_list(ids)
    expected_response = {"result": 0, "reward_list": rewards}
    applied_rewards = _result_for(event_results, source, "seizure_reward", "seizure_reward")
    if (applied_rewards != rewards or after._response != expected_response
            or preview._response != expected_response or costs or refunds):
        _fail("seizure-reward-result-mismatch")
    if after._provider != expected_provider:
        _fail("seizure-reward-provider-transition-mismatch")
    # The existing provider's next Thursday reset boundary is the claim cycle
    # after applying the timestamp's official clock advancement.
    period = expected_provider["refresh_timestamp"]
    for reward_id in ids:
        put("seizure_reward", ["seizure_reward", period, reward_id],
            {"period_anchor": period, "reward_id": reward_id},
            {"reward_id": reward_id, "items": rewards,
             "event_result": applied_rewards,
             "response": deepcopy(after._response)})


def _station_finish_receipt(transaction: dict, source: tuple[str, int], *,
                            origin: str, event_results: Any,
                            event_proofs: Any, report: dict, put: Any) -> None:
    from v5_server.business import h07_station as station

    proof = _proof_for(event_proofs, source, "station_finish")
    before, after = _typed_projector_pair(proof, station.Projector,
                                          "station_finish")
    values = proof["values"]
    provider_values = _provider_at(values, station.PROVIDER_COMMAND,
                                   "station_finish")
    _provider_at(values, 15009, "station_finish")
    area_id = transaction.get("target_id")
    if not _uint(area_id) or type(transaction.get("request")) is not dict:
        _fail("station-finish-identity-invalid")
    try:
        provider = before._candidate_provider(values)
        _queue, area_rows, _mimir = station._provider_rows(provider)
        queue_generation = area_rows.get(area_id)
        if type(queue_generation) is not dict:
            _fail("station-finish-queue-generation-missing")
        station._queue_row(queue_generation)
        preview, _own, costs, refunds = before.preview(
            transaction, {}, values, shared=True,
        )
    except (KeyError, TypeError, ValueError):
        _fail("station-finish-transition-invalid")
    # The queue row is the pre-transition entitlement generation. Completion
    # consumes exactly this row; a later legal dispatch gets a different
    # start/stop signature and therefore a different receipt key.
    if (area_id != transaction["request"].get("area_id")
            or area_id not in {
                row["area_id"] for row in provider_values.get("explore_queue", [])
                if type(row) is dict and _uint(row.get("area_id"))
            }):
        _fail("station-finish-provider-generation-mismatch")
    applied_rewards = _result_for(event_results, source, "station_finish",
                                  "station_finish")
    expected_rewards = [{"id": item_id, "num": amount}
                        for item_id, amount in sorted(refunds.items())]
    if (applied_rewards != expected_rewards or costs
            or after._provider != preview._provider
            or after._response != preview._response):
        _fail("station-finish-result-or-transition-mismatch")
    if any(row.get("area_id") == area_id for row in after._provider["explore_queue"]):
        _fail("station-finish-queue-not-consumed")
    signature = _digest(queue_generation)
    put("station_finish", ["station_finish", area_id, signature],
        {"area_id": area_id, "queue_generation": queue_generation,
         "timestamp": transaction["timestamp"],
         "rng_seed": transaction.get("rng_seed")},
        {"items": applied_rewards, "response": deepcopy(after._response)})


def _role_receipts(transaction: dict, source: tuple[str, int], *, origin: str,
                    event_results: Any, event_proofs: Any, seed_values: Any,
                    report: dict) -> None:
    kind = transaction.get("kind")
    target = transaction.get("target_id")
    timestamp = transaction.get("timestamp")
    request = transaction.get("request")
    items = transaction.get("items")
    if type(kind) is not str:
        _unsupported(report, source=source, kind="<missing>", reason="kind-missing")
        return

    def put(family: str, key: list[Any], input_value: Any, result: Any) -> None:
        try:
            receipt = _receipt(family, key, input_value, result, source, origin)
        except ReceiptExtractionError as exc:
            _unsupported(report, source=source, kind=kind, family=family, reason=exc.code)
            return
        _emit_receipt(report, receipt, legacy_strict=origin != "mutation")

    def typed_result(family: str) -> Any:
        return _result_for(event_results, source, kind, family)

    try:
        if kind == 'local_product_order':
            from .h09_local_orders import receipt_from_transaction, validate_transaction
            validate_transaction(transaction)
            order_id = transaction['request']['order_id']
            receipt = receipt_from_transaction(transaction)
            put('local_product_order', ['local_product_order', order_id],
                deepcopy(transaction['request']), receipt)
            return
        if kind == 'profile_timed_expire_v1':
            from .h09_profile_expiry import validate_intent
            validate_intent(transaction)
            if typed_result(kind) != []:
                _fail('profile-expiry-unexpected-reward')
            _no_receipt(report, source=source, kind=kind, reason=_NO_RECEIPT_SPECIAL_CASES[kind])
            return
        if kind == 'newbie_task_observation':
            from .h09_newbie_v3_events import validate_user_observation
            validate_user_observation(transaction)
            if typed_result(kind) != []:
                _fail('newbie-user-action-unexpected-reward')
            _no_receipt(report, source=source, kind=kind,
                reason='validated-native-user-task-observation-without-reward')
            return
        if kind == 'newbie_v3':
            from .h09_newbie_v3_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='newbie-v3-validated-current-state-without-permanent-reward')
            return
        if kind in ('skin_limited_draw', 'oath_limited_draw'):
            from .h09_limited_draw import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            return
        if kind in {'cultivate_hero_task_v1', 'cultivate_hero_daily_v1'}:
            from .h09_cultivate_hero import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            return
        if kind == 'teaching_clear_v1':
            from .h09_teaching_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            return
        if kind == 'core_normal_v1':
            from .h09_core_normal_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='core-normal-state-maintenance-without-reward')
            return
        if kind == 'core_challenge_v1':
            from .h09_core_challenge_projector import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='core-challenge-validated-state-maintenance-without-reward')
            return
        if kind == 'tower_v1':
            from .h09_tower_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            return
        if kind == 'hodur_v1':
            from .h09_hodur_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='hodur-validated-current-state-without-award-or-battle-identity')
            return
        if kind == 'osiris_v1':
            from .h09_osiris_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='osiris-validated-current-state-without-permanent-reward')
            return
        if kind == 'skuld_v1':
            from .h09_skuld_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='skuld-validated-current-state-without-permanent-reward')
            return
        if kind == 'ash_v1':
            from .h09_ash_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='ash-validated-current-state-without-first-reward')
            return
        if kind == 'rogueteam_v1':
            from v5_server.business.h09_rogueteam_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='rogueteam-validated-current-state-without-permanent-reward')
            return
        if kind == 'pinball_v1':
            from v5_server.business.h09_pinball_receipts import validate_transition
            validate_transition(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            _no_receipt(report, source=source, kind=kind,
                reason='pinball-validated-current-state-without-permanent-reward')
            return
        if kind == 'summer_board_v1':
            from . import h09_summer_board_projector as mode
            from .h09_polyhedron_receipts import _same
            from copy import deepcopy as clone
            proof = _proof_for(event_proofs,source,kind)
            previous = proof['before_projector']
            after = proof['after_projector']
            if (type(previous) is not mode.Projector or type(after) is not mode.Projector
                    or not _same(proof['transaction'],transaction)):
                raise ValueError('summer-board-invalid-proof')
            trial = clone(previous)
            point = transaction['request']['command']==60054
            balances,sources = clone(proof['values']['board_wallet_before']) if point else ({},{})
            if trial.apply(transaction,{},{},balances,sources) != typed_result(kind) or not _same(vars(trial),vars(after)):
                raise ValueError('summer-board-replay-diverged')
            if point:
                if (balances,sources) != proof['values']['board_wallet_after']:
                    raise ValueError('summer-board-point-wallet-diverged')
                for ident in transaction['request']['body']['point_reward_id_list']:
                    need,rewards=mode.points.TIERS[ident]
                    put('summer_board_point',['summer-board-point-v1',ident],
                        {'need':need,'item_id':54065},{'items':[dict(id=i,num=n) for i,n in rewards]})
                return
            first = set(after._state['completed']) - set(previous._state['completed'])
            for chapter in first:
                put('summer_board_first',['summer-board-first-v1',mode.ACTIVITY,chapter],
                    {'activity_id':mode.ACTIVITY,'chapter':chapter},{'items':[]})
            if not first:
                _no_receipt(report,source=source,kind=kind,reason='summer-board-no-new-clear')
            return
        if kind == 'autochess_pve_v1':
            from .h09_autochess_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind, reason='autochess-progress-without-first-clear')
            return
        if kind == 'summer_pub_v1':
            from .h09_summer_pub_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind, reason='summer-pub-progress-without-first-clear')
            return
        if kind in ('sphero_schedule_edit_v2', 'sphero_entrust_v1', 'sphero_leisure_v1', 'sphero_story_read_v1'):
            _no_receipt(report, source=source, kind=kind,
                reason='sphero-state-validated-rpc-without-client-operation-key')
            return
        if kind in ('sphero_battle_v1', 'sphero_schedule_v1', 'sphero_schedule_claim_v1'):
            from .h09_sphero_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            return
        if kind == 'quanzhou_v1':
            from .h09_quanzhou_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='quanzhou-validated-progress-without-permanent-reward')
            return
        if kind == 'kadas_race_v1':
            from v5_server.business import h09_kadas_projector as kadas
            kadas.validate_transition(transaction, _proof_for(event_proofs, source, kind))
            if typed_result(kind) != []:
                _fail('kadas-race-unexpected-wallet-reward')
            _no_receipt(report, source=source, kind=kind,
                reason='kadas-validated-race-unlock-without-wallet-reward')
            return
        if kind == 'rogue_card_v1':
            from v5_server.business.h09_rogue_card_receipts import validate_transition
            validate_transition(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            _no_receipt(report, source=source, kind=kind,
                reason='rogue-card-validated-state-without-wallet-reward')
            return
        if kind == 'vehicle_ball_v1':
            from v5_server.business.h09_vehicle_ball import ACTION_CLAIM_BUFF
            from v5_server.business.h09_vehicle_ball_receipts import validate_transition
            result = typed_result(kind)
            validate_transition(transaction, _proof_for(event_proofs, source, kind), result)
            intent = request['intent']
            if intent['action'] == ACTION_CLAIM_BUFF:
                body = intent['body']
                put('vehicle_ball_buff', ['vehicle-ball-buff-v1', intent['save_id'],
                    body['activity_id'], body['buff_id']], body, {'items': result})
                return
            _no_receipt(report, source=source, kind=kind,
                reason='vehicle-ball-progress-without-economic-reward')
            return
        if kind == 'polyhedron_v1':
            from v5_server.business.h09_polyhedron_receipts import receipt_specs
            specs = receipt_specs(transaction, _proof_for(event_proofs, source, kind), typed_result(kind))
            for spec in specs:
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            if not specs:
                _no_receipt(report, source=source, kind=kind,
                    reason='polyhedron-validated-current-state-without-permanent-reward')
            return
        if kind in ('newbie_sign_claim','newbie_paid_claim'):
            from v5_server.business import h09_newbie_sign as newbie
            newbie.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, newbie.Projector, kind)
            values = proof['values']; before_own = values.get('newbie_before_own'); after_own = values.get('newbie_after_own')
            if type(before_own) is not dict or type(after_own) is not dict:
                _fail('newbie-sign-owned-proof-invalid')
            expected, expected_own, _costs, _refunds = before.preview(transaction,before_own,values)
            if (_canonical(expected_own) != _canonical(after_own)
                    or _canonical(expected._provider_updates) != _canonical(after._provider_updates)
                    or _canonical(expected._response) != _canonical(after._response)
                    or _canonical(typed_result(kind)) != _canonical(expected._response['reward_list'])):
                _fail('newbie-sign-transition-invalid')
            result = expected._response['reward_list']
            if kind == 'newbie_sign_claim':
                put('newbie_sign', ['newbie_sign_day',request['day']], {'day':request['day']}, {'items':result})
                put('newbie_sign', ['newbie_sign_step',target], {'step':target}, {'items':result})
            else:
                evidence = {'type':target, 'recharge':deepcopy(values.get(59001,{}).get('newbie_recharge_reward')),
                            'monthly':deepcopy(values.get(34023)), 'passport':deepcopy(values.get(34031))}
                put('newbie_paid', ['newbie_paid_first',target], evidence, {'items':result})
            def owned_ids(value):
                return {row['hero_base_info']['id'] for row in value.get('hero_info_list', [])
                        if type(row) is dict and row.get('unlock') == 1 and type(row.get('hero_base_info')) is dict
                        and type(row['hero_base_info'].get('id')) is int}
            for hero_id in sorted(owned_ids(after_own) - owned_ids(before_own)):
                put('hero_unlock', ['hero_unlock',hero_id], {'hero_id':hero_id}, {'hero_id':hero_id,'newbie_step':target})
            return
        if kind.startswith('warchess_'):
            from v5_server.business import h09_warchess as chess
            from v5_server.business.h09_warchess_adapter import chest_index_key
            if kind not in chess.TRANSACTION_KINDS:
                _fail('warchess-kind-invalid')
            chess.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            if _canonical(proof.get('transaction')) != _canonical(transaction):
                _fail('warchess-transaction-proof-invalid')
            before, after = _typed_projector_pair(proof, chess.Projector, kind)
            values = proof['values']
            own_before, own_after = values.get('warchess_before_own'), values.get('warchess_after_own')
            if type(own_before) is not dict or _canonical(own_before) != _canonical(own_after):
                _fail('warchess-owned-proof-invalid')
            save_id, known, _cleared = chess.context(values)
            expected, dto = before.preview(transaction, own_before, values, receipts=known, save_id=save_id)
            for field in ('_provider','_next_run','_run','_fresh','_response','_claims','_rewards','_changed'):
                if _canonical(getattr(expected, field)) != _canonical(getattr(after, field)):
                    _fail('warchess-transition-invalid')
            if _canonical(typed_result(kind)) != _canonical(dto['rewards']):
                _fail('warchess-result-invalid')
            if not dto['claims']:
                _no_receipt(report, source=source, kind=kind, reason='warchess-transition-without-chest')
            for claim in dto['claims']:
                if type(claim) is not dict or set(claim) != {'chapter','event','x','z','tag','rewards'}:
                    _fail('warchess-claim-invalid')
                identity = (claim['chapter'],claim['event'],claim['x'],claim['z'],claim['tag'])
                index_key = chest_index_key(identity)
                put('warchess_chest', ['warchess_chest', *identity], {'identity':identity}, {'rewards':claim['rewards']})
                _add_index(report, 'warchess-chests:' + str(identity[0]), 'map', index_key, identity, source=source)
            return
        if kind == 'resident_music_claim':
            from v5_server.business import h09_resident_music as music, h09_resident_music_rules as music_rules
            music.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, music.Projector, kind)
            values = proof['values']
            own_before, own_after = values.get('music_before_own'), values.get('music_after_own')
            if type(own_before) is not dict or type(own_after) is not dict:
                _fail('resident-music-owned-proof-invalid')
            expected, expected_own, _cost, _refunds = before.preview(transaction, own_before, values)
            for field in ('_provider', '_completed', '_provider_updates', '_response'):
                if getattr(expected, field, None) != getattr(after, field, None):
                    _fail('resident-music-transition-invalid')
            if any(mid in before._claimed or mid not in after._claimed or mid not in expected._claimed
                   for mid in request['id_list']):
                _fail('resident-music-transition-invalid')
            result = typed_result('resident_music_claim')
            if expected_own != own_after or result != expected._response['reward_list']:
                _fail('resident-music-result-invalid')
            for mid in request['id_list']:
                configured = [{'id': item, 'num': num} for item, num in music_rules.SONGS[mid]['rewards']]
                put('resident_music', ['resident_music', mid], {'music_id': mid}, {'rewards': configured})
            return
        if kind == 'big_month_card_daily':
            from v5_server.business import h08_month_card_tip as month
            month.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, month.Projector, kind)
            expected, _own, _cost, refunds = before.preview(transaction, {}, proof['values'])
            for field in ('_provider', '_last_claim_day', '_response'):
                if getattr(expected, field, None) != getattr(after, field, None):
                    _fail('big-month-card-transition-invalid')
            result = typed_result('big_month_card_daily')
            if result != expected._response['rewards']:
                _fail('big-month-card-result-invalid')
            put('big_month_card_daily', ['big_month_card_daily', request['day']],
                {'day': request['day'], 'pool_index': request['pool_index']},
                {'rewards': deepcopy(result), 'wallet': [{'id': k, 'num': v} for k, v in sorted(refunds.items())]})
            return
        if kind == 'dorm_open':
            from v5_server.business import h08_dorm_preferences as dorm
            dorm.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, dorm.Projector, kind)
            expected, _own, costs, refunds = before.preview(transaction, {}, proof['values'])
            if (getattr(expected, '_dorm_state', None) != getattr(after, '_dorm_state', None)
                    or getattr(expected, '_provider_updates', None) != getattr(after, '_provider_updates', None)
                    or costs != ({} if target in (5, 6, 7) else {41701: 800})
                    or refunds != dict(dorm.PUBLIC_ROOM_DEFAULTS if target == 5 else dorm.PRIVATE_ROOM_DEFAULTS)):
                _fail('dorm-open-transition-invalid')
            put('dorm_open', ['dorm_open', target],
                {'room_id': target, 'request': deepcopy(request),
                 'cost': [{'id': item, 'num': amount} for item, amount in sorted(costs.items())]},
                {'room_id': target, 'furniture': [{'id': item, 'num': amount} for item, amount in sorted(refunds.items())]})
            return
        if kind == 'draw_execute':
            from v5_server.business import h08_draw_queries
            h08_draw_queries.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, h08_draw_queries.Projector, kind)
            values = proof['values']
            before_own, after_own = values.get(14009), values.get('draw_after_own')
            if type(before_own) is not dict or type(after_own) is not dict:
                _fail('draw-owned-proof-invalid')
            expected, expected_own, _cost, _refund = before.preview(transaction, before_own, values)
            for field in ('_provider', '_draw_groups', '_draw_history_counts', '_response'):
                if getattr(expected, field, None) != getattr(after, field, None):
                    _fail('draw-transition-invalid')
            pending = getattr(after, '_draw_pending', None)
            if (type(pending) is not dict or any(pending.get(key) != value
                    for key, value in expected._draw_pending.items())):
                _fail('draw-transition-invalid')
            result = typed_result('draw_execute')
            if expected_own != after_own or result != expected._response['item']:
                _fail('draw-transition-invalid')
            intent_id = request['intent_id']
            put('draw_execute', ['draw_execute', intent_id],
                {'pool': target, 'request': deepcopy(request)}, {'items': deepcopy(result)})
            def owned_ids(value):
                return {row['hero_base_info']['id'] for row in value.get('hero_info_list', [])
                        if type(row) is dict and row.get('unlock') == 1
                        and type(row.get('hero_base_info')) is dict
                        and type(row['hero_base_info'].get('id')) is int}
            for hero_id in sorted(owned_ids(after_own) - owned_ids(before_own)):
                put('hero_unlock', ['hero_unlock', hero_id], {'hero_id': hero_id},
                    {'hero_id': hero_id, 'draw_intent_id': intent_id})
            return
        if kind == 'mainline_instance_reward':
            from v5_server.business.h08_item_grants import validate_mainline_instance_transaction
            validate_mainline_instance_transaction(transaction)
            result = typed_result('mainline_instance_reward')
            if result != transaction['items']:
                _fail('mainline-instance-result-invalid')
            put('mainline_instance_reward', ['mainline_instance_reward', target],
                {'stage_id': target, 'items': deepcopy(items)},
                {'items': deepcopy(result), 'equipment_uids': deepcopy(request['equipment_uids'])})
            return
        if kind == 'hero_proficiency':
            from v5_server.business.h07_role_transactions import validate_proficiency_transaction
            validate_proficiency_transaction(transaction)
            request = transaction['request']
            put('hero_proficiency', ['hero_proficiency', request['battle_kind'], request['battle_id']],
                {'stage_id': target, **deepcopy(request)},
                {'hero_ids': deepcopy(request['hero_ids']), 'battle_times': request['battle_times']})
            return
        if kind == "mail_attachment_claim":
            if not _uint(target):
                _fail("mail-id-invalid")
            reward = _claim_items(items)
            put("mail_attachment_claim", ["mail_attachment_claim", target],
                {"mail_id": target, "items": reward}, {"mail_id": target, "items": reward})
            return
        if kind == "mail_delete":
            if not _uint(target):
                _fail("mail-id-invalid")
            put("mail_delete", ["mail_delete", target], {"mail_id": target},
                {"mail_id": target, "deleted": True})
            return
        if kind in {'oath_create', 'oath_task_claim'}:
            from v5_server.business import h08_oath_story_reads as oath
            from v5_server.business import h08_oath_story_read_rules as oath_rules
            oath.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before_projector, after_projector = _typed_projector_pair(proof, oath.Projector, kind)
            before_state = getattr(before_projector, '_oath_state', {}) or oath._initial_state(proof['values'])
            after_state = getattr(after_projector, '_oath_state', {})
            if type(after_state) is not dict or not after_state:
                _fail('oath-transition-state-invalid')
            result = typed_result(kind)
            if kind == 'oath_create':
                previous = before_state['heroes'].get(target, {})
                current = after_state['heroes'].get(target, {})
                if previous.get('oath') or current.get('oath') is not True:
                    _fail('oath-create-transition-invalid')
                put('oath_create', ['oath_create', target], {'hero_id': target}, {'hero_id': target})
                return
            ids = transaction['request']['id']
            changed = []
            for ident in ids:
                previous = before_state['tasks'].get(ident, {})
                current = after_state['tasks'].get(ident, {})
                if not previous.get('complete_flag') and current.get('complete_flag') == 1:
                    changed.append(ident)
                    put('oath_task', ['oath_task', ident], {'task_id': ident}, {'task_id': ident})
            added_rights = sorted(set(after_state['rights']) - set(before_state['rights']))
            for right_id in added_rights:
                matches = [(hero, level, item) for hero, rights in oath_rules.OATH_RIGHTS.items()
                           for ident, level, item in rights if ident == right_id]
                if len(matches) != 1:
                    _fail('oath-right-unknown')
                hero, level, item = matches[0]
                put('oath_right', ['oath_right', right_id], {'hero_id': hero, 'level': level},
                    {'right_id': right_id, 'item_id': item})
            if not changed and not added_rights:
                _fail('oath-task-transition-empty')
            return
        if kind in {"task_reward", "task_instance_reward", "task_provider_reward"}:
            if not _uint(target) or not _uint(timestamp):
                _fail("task-identity-invalid")
            period_kind, period_id = _period_for_task(timestamp, target)
            family = "task_reward_" + period_kind
            result = typed_result(family)
            from v5_server.business.h09_draw_regression_tasks import TASK_IDS
            if target in TASK_IDS and request:
                from v5_server.business import h08_return_rewards_rules
                window_end = request.get("window_end")
                duration = h08_return_rewards_rules.TRIGGER_TIME_DAYS[2] * 86400
                if (kind != "task_reward" or set(request) != {"window_end"}
                        or not _uint(window_end, maximum=0xFFFFFFFF)
                        or not window_end - duration <= timestamp < window_end):
                    _fail("draw-regression-task-receipt-window-invalid")
                window_family = "task_reward_return_window"
                put(window_family, [window_family, target, window_end],
                    {"task_id": target, "window_end": window_end}, result)
                return
            put(family, [family, target, period_id],
                {"task_id": target, "period_id": period_id}, result)
            return
        if kind == "hero_fragment_unlock":
            if not _uint(target) or not _uint(timestamp):
                _fail("hero-unlock-identity-invalid")
            result = typed_result("hero_unlock")
            put("hero_unlock", ["hero_unlock", target], {"hero_id": target}, result)
            return
        if kind == "timed_item_expire":
            from v5_server.business.h08_item_use import validate_intent
            validate_intent(transaction)
            typed_result("timed_item_expire")
            for field, category in (("batch_ids", "batch"), ("entitlement_ids", "entitlement")):
                for ident in transaction["request"][field]:
                    put("timed_item_expire", ["timed_item_expire", category, ident],
                        {"source_kind": category, "source_id": ident}, {"expired": True})
            return
        if kind == "task_activity_reward":
            from v5_server.business import h07_task_rewards as tasks

            if not _uint(target) or target not in tasks.ACTIVITY_BOX_TARGETS or not _uint(timestamp):
                _fail("activity-box-identity-invalid")
            point_id, threshold = divmod(target, 10000)
            if point_id == tasks.DAILY_ACTIVITY_POINT_ID:
                period_kind, period_id = "daily", tasks._daily_epoch(timestamp).isoformat()
            elif point_id == tasks.WEEKLY_ACTIVITY_POINT_ID:
                period_kind, period_id = "weekly", tasks._weekly_epoch(timestamp).isoformat()
            else:
                _fail("activity-box-period-unsupported")
            family = "task_activity_reward_" + period_kind
            result = typed_result(family)
            put(family, [family, point_id, threshold, period_id],
                {"activity_point_id": point_id, "threshold": threshold,
                 "period_id": period_id}, result)
            return
        if kind == "station_weekly_reward":
            from v5_server.business import h07_task_rewards as tasks

            if target != 1 or not _uint(timestamp):
                _fail("station-weekly-identity-invalid")
            period_id = tasks._weekly_epoch(timestamp).isoformat()
            result = typed_result("station_weekly_reward")
            put("station_weekly_reward", ["station_weekly_reward", period_id],
                {"period_id": period_id}, result)
            return
        if kind == 'passport_reward_v2':
            from v5_server.business import h07_passport as passport
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, passport.PassportProjector, kind)
            values = proof.get('values')
            if type(values) is not dict or type(values.get('balances')) is not dict or type(values.get('sources')) is not dict:
                _fail('passport-weekly-proof-invalid')
            expected = deepcopy(before)
            balances, sources = deepcopy(values['balances']), deepcopy(values['sources'])
            rewards = expected.apply(transaction, balances, sources)
            if (expected.providers != after.providers
                    or any(_canonical(getattr(expected, field)) != _canonical(getattr(after, field))
                           for field in ('enabled', 'status', 'xp_balance', 'weekly_gain_exp',
                                         'receive_info', '_weekly_state'))
                    or _canonical(rewards) != _canonical(typed_result(kind))):
                _fail('passport-weekly-transition-invalid')
            period = before._weekly_state['period_start']
            old = {(row['id'], row['is_pay']) for row in before.receive_info}
            new = {(row['id'], row['is_pay']) for row in after.receive_info}
            tracks = sorted(new - old)
            if not tracks or any(level != target or track not in (0, 1) for level, track in tracks):
                _fail('passport-weekly-tracks-invalid')
            for level, track in tracks:
                put('passport_weekly_reward', ['passport_weekly_reward', period, track, level],
                    {'period_start': period, 'track': track, 'level_id': level}, {'items': rewards})
            return
        if kind == "passport_reward":
            if not _uint(target) or type(items) is not list:
                _fail("passport-reward-identity-invalid")
            status = seed_values.get(34031) if type(seed_values) is dict else None
            if (type(status) is not dict or not _uint(status.get("battlepass_list_id"))):
                _fail("passport-season-evidence-missing")
            if items == []:
                track = "free"
            elif (len(items) == 1 and type(items[0]) is dict
                    and set(items[0]) == {"id", "num"}
                    and type(items[0]["id"]) is int and items[0]["id"] == 1
                    and type(items[0]["num"]) is int and items[0]["num"] == 1):
                track = "paid"
            else:
                _fail("passport-track-evidence-invalid")
            season = status["battlepass_list_id"]
            family = "passport_reward"
            result = typed_result(family)
            put(family, [family, season, track, target],
                {"season_id": season, "track": track, "level_id": target}, result)
            return
        if kind == "achievement_claim":
            ids = request.get("id") if type(request) is dict else None
            if type(ids) is not list or not ids or any(not _uint(value) for value in ids):
                _fail("achievement-ids-invalid")
            result = typed_result("achievement_claim")
            for achievement_id in ids:
                put("achievement_claim", ["achievement_claim", achievement_id],
                    {"achievement_id": achievement_id},
                    {"achievement_id": achievement_id, "event_result": result})
            return
        if kind == "chapter_mainline_clear":
            first_clear = request.get("first_clear") if type(request) is dict else None
            if type(first_clear) is not bool:
                _fail("chapter-first-clear-evidence-invalid")
            if not first_clear:
                _no_receipt(report, source=source, kind=kind,
                            reason="repeat-clear-has-no-permanent-first-clear-reward")
                return
            if not _uint(target):
                _fail("chapter-id-invalid")
            result = typed_result("chapter_first_clear")
            put("chapter_first_clear", ["chapter_first_clear", target],
                {"chapter_id": target, "battle_id": request.get("battle_id")}, result)
            return
        if kind == "chapter_star_reward":
            if (not _uint(target) or type(request) is not dict
                    or not _uint(request.get("id")) or not _uint(request.get("treasure_id"))):
                _fail("chapter-star-identity-invalid")
            result = typed_result("chapter_star_reward")
            put("chapter_star_reward", ["chapter_star_reward", request["id"],
                                        request["treasure_id"]],
                {"chapter_id": request["id"], "treasure_id": request["treasure_id"]}, result)
            return
        if kind in {"picture_reward", "hero_story_reward", "relation_story_reward",
                    "skin_story_reward", "newbie_level_reward", "hero_trial_first_clear"}:
            if not _uint(target):
                _fail("permanent-reward-target-invalid")
            family = kind
            result = typed_result(family)
            put(family, [family, target], {"target_id": target,
                                           "request": request if request is not None else {}}, result)
            return
        if kind == "sticker_suit_reward":
            from . import h08_profile as profile
            profile.validate_intent(transaction)
            ids = request["reward_id_list"]
            if not ids or typed_result(kind) != profile.suit_rewards(ids):
                _fail("sticker-suit-reward-result-invalid")
            for suit in ids:
                put(kind, [kind, suit], {"suit_id": suit}, {"reward_list": profile.suit_rewards([suit])})
            return
        if kind == "activity_point_reward":
            from v5_server.business import h08_activity_point_rewards as activity

            ids = request.get("point_reward_id_list") if type(request) is dict else None
            if type(ids) is not list or not ids or any(not _uint(value) for value in ids):
                _fail("activity-point-ids-invalid")
            result = typed_result(kind)
            for reward_id in ids:
                put(kind, [kind, activity.rules.ACTIVITY_ID, reward_id],
                    {"activity_id": activity.rules.ACTIVITY_ID, "reward_id": reward_id},
                    {"reward_id": reward_id, "event_result": result})
            return
        if kind == "race_collect_reward":
            from v5_server.business import h08_race_collect as race

            if type(request) is not dict:
                _fail("race-collect-request-invalid")
            try:
                claims = race._request_claims(request)
            except (KeyError, TypeError, ValueError):
                _fail("race-collect-ids-invalid")
            result = typed_result(kind)
            for race_id, count in claims:
                put(kind, [kind, race_id, count], {"race_id": race_id, "count": count},
                    {"race_id": race_id, "count": count, "event_result": result})
            return
        if kind == 'idol_rank_claim':
            from .h08_idol_rank import validate_intent
            validate_intent(transaction)
            result = typed_result(kind)
            if result != items:
                _fail('idol-rank-result-invalid')
            put(kind,[kind,request['cycle'],target],{'rank':target,'cycle':request['cycle']},result)
            return
        if kind in ('pt_scroll_ticket_claim','pt_scroll_battle'):
            from . import h09_pt_scroll as pt
            pt.validate_intent(transaction)
            applied = typed_result(kind)
            aid = request['activity_id']
            if kind == 'pt_scroll_battle':
                put(kind,[kind,aid,request['battle_id']],request,{'groups':request['drop_groups'],'wallet':applied})
            else:
                period = request['window_end']
                for task_id in request['task_ids']:
                    day = (timestamp + 10800)//86400 if pt.rules.TASK_ROWS[task_id]['type']==3001 else 0
                    put(kind,[kind,aid,period,'task',task_id,day], {'task':task_id},pt._task_rewards([task_id]))
                if request['times']:
                    put(kind,[kind,aid,period,'tickets',request['claimed_clears']],
                        {'times':request['times']},{'items':items,'wallet':applied})
            return
        if kind == 'return_task_credit':
            from .h08_return_rewards import validate_intent
            validate_intent(transaction)
            if typed_result(kind) != []:
                _fail('return-credit-result-invalid')
            put(kind, [kind, request['window_end'], target], request, {'additional_retrievals': 1})
            return
        if kind in ("return_sign_claim", "return_resource_retrieve"):
            from .h08_return_rewards import validate_intent
            validate_intent(transaction)
            rewards = typed_result(kind)
            if rewards != items:
                _fail("return-claim-result-invalid")
            claim_id = target if kind == "return_sign_claim" else request["remaining"]
            key = [kind, request["window_end"], claim_id]
            if 'credit_task' in request:
                key.append(request['credit_task'])
            put(kind, key, request, {"items": rewards})
            return
        if kind == "accumulate_sign_reward":
            from v5_server.business import h08_accumulate_sign as login_rewards

            ids = request.get("id_list") if type(request) is dict else None
            version = _provider_version(seed_values)
            if type(ids) is not list or not ids or version is None:
                _fail("accumulate-sign-evidence-missing")
            result = typed_result(kind)
            for reward_id in ids:
                if not _uint(reward_id):
                    _fail("accumulate-sign-id-invalid")
                put(kind, [kind, version, reward_id],
                    {"version": version, "reward_id": reward_id},
                    {"reward_id": reward_id, "event_result": result})
            return
        if kind == 'weekly_dream_normal_claim':
            from v5_server.business import h08_weekly_mode_rules as weekly
            weekly.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, weekly.Projector, kind)
            expected, _own, _costs, _refunds = before.preview(transaction, {}, proof['values'])
            if (expected._dream_normal_state != after._dream_normal_state
                    or expected._provider_updates != after._provider_updates
                    or expected._response != after._response):
                _fail('weekly-dream-normal-claim-transition-invalid')
            rewards = expected._response.get('item_list')
            if typed_result(kind) != rewards:
                _fail('weekly-dream-normal-claim-result-mismatch')
            put(kind, [kind, target, request['period_id']],
                {'star':target, 'area_id':request['area_id'], 'period_id':request['period_id']},
                {'items':rewards})
            return
        if kind == 'weekly_normal_claim':
            from v5_server.business import h08_weekly_mode_rules as weekly, h09_mythic_normal_rules as normal
            weekly.validate_intent(transaction)
            proof = _proof_for(event_proofs, source, kind)
            before, after = _typed_projector_pair(proof, weekly.Projector, kind)
            expected, _own, _costs, _refunds = before.preview(transaction, {}, proof['values'])
            if (expected._normal_state != after._normal_state
                    or expected._provider_updates != after._provider_updates
                    or expected._response != after._response):
                _fail('weekly-normal-claim-transition-invalid')
            rewards = normal.REWARDS[request['difficulty']]
            if typed_result(kind) != rewards:
                _fail('weekly-normal-claim-result-mismatch')
            put(kind, [kind, target, request['period_id']],
                {'star':target, 'difficulty':request['difficulty']}, {'items':rewards})
            return
        if kind in ("weekly_black_zone_claim", "weekly_dream_claim"):
            from v5_server.business import h08_weekly_mode_rules as weekly

            weekly.validate_intent(transaction)
            black_zone = kind == "weekly_black_zone_claim"
            ids = request["claim_ids"]
            advance_options = {'advance_id': 101} if not black_zone and target == 101 else {}
            rewards = weekly.claim_rewards(black_zone, ids, **advance_options)
            applied_rewards = typed_result(kind)
            if applied_rewards != rewards:
                _fail("weekly-claim-result-mismatch")
            # Legacy claims retain their original permanent keys. SQL claims
            # bind to the adopted stable period; old receipts are never erased.
            for claim_id in ids:
                key = [kind] + ([101] if advance_options else []) + [claim_id]
                if 'period_id' in request:
                    key.append(request['period_id'])
                put(kind, key, {"claim_id": claim_id,
                                             "reward_items": rewards},
                    {"claim_id": claim_id,
                     "items": weekly.claim_rewards(black_zone, [claim_id], **advance_options),
                     "event_result": applied_rewards})
            return
        if kind in ("total_recharge_claim", "total_recharge_append",
                    "version_recharge_claim"):
            from v5_server.business import h08_recharge_rewards as recharge

            recharge.validate_intent(transaction)
            command = recharge._COMMAND_BY_KIND[kind]
            applied_rewards = typed_result(kind)
            ids = request["id_list"]
            rows = (recharge.rules.TOTAL_RECHARGE_ROWS if command == 34012
                    else recharge.rules.VERSION_RECHARGE_ROWS)
            expected_rewards = recharge._reward_list(command, ids)
            if applied_rewards != expected_rewards:
                _fail("recharge-claim-result-invalid")
            family = ("total_recharge_claim" if command == 34012
                      else "version_recharge_claim")
            for reward_id in ids:
                version, _threshold, configured_rewards = rows[reward_id]
                reward_items = [{"id": item_id, "num": amount}
                                for item_id, amount in configured_rewards]
                put(family, [family, version, reward_id],
                    {"version": version, "reward_id": reward_id},
                    {"reward_id": reward_id, "items": reward_items,
                     "event_result": applied_rewards})
            return
        if kind == "seizure_reward":
            _seizure_reward_receipts(transaction, source, origin=origin,
                                     event_results=event_results,
                                     event_proofs=event_proofs, report=report, put=put)
            return
        if kind == "station_finish":
            _station_finish_receipt(transaction, source, origin=origin,
                                    event_results=event_results,
                                    event_proofs=event_proofs, report=report, put=put)
            return
        if kind == "expired_material_claim":
            _expired_material_claim_receipt(transaction, source, origin=origin,
                                            event_results=event_results,
                                            event_proofs=event_proofs, report=report,
                                            put=put)
            return
        if kind == "canteen_task_claim":
            _canteen_task_claim_receipts(transaction, source, origin=origin,
                                         event_results=event_results,
                                         event_proofs=event_proofs, report=report,
                                         put=put)
            return
        if kind == 'canteen_human_claim':
            from v5_server.business.h09_canteen_human_receipts import receipt_specs
            proof = _proof_for(event_proofs, source, kind)
            result = typed_result(kind)
            for spec in receipt_specs(transaction, proof, result):
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            return
        if kind == 'canteen_human_settlement':
            from v5_server.business.h09_canteen_manual_receipts import receipt_specs
            proof = _proof_for(event_proofs, source, kind)
            result = typed_result(kind)
            for spec in receipt_specs(transaction, proof, result):
                put(spec['family'], spec['key'], spec['input'], spec['result'])
            return
        if kind == "canteen_business_claim":
            _canteen_business_claim_receipt(transaction, source, origin=origin,
                                            event_results=event_results,
                                            event_proofs=event_proofs, report=report,
                                            put=put)
            return
        if kind in ("gm_mail", "gm_message"):
            operation_id = transaction.get("operation_id")
            payload_sha256 = transaction.get("payload_sha256")
            if (type(operation_id) is not str or not operation_id
                    or type(payload_sha256) is not str or len(payload_sha256) != 64):
                _fail("gm-operation-evidence-invalid")
            family = "gm_operation"
            result = {"kind": kind,
                      "mail_id": transaction.get("mail_id"),
                      "message_id": transaction.get("message_id"),
                      "payload_sha256": payload_sha256}
            put(family, [family, operation_id],
                {"operation_id": operation_id, "payload_sha256": payload_sha256}, result)
            if kind == "gm_mail":
                _add_index(report, "gm-mail-by-id", "map", transaction["mail_id"],
                           deepcopy(transaction), source=source)
            else:
                _add_index(report, "gm-message-by-id", "map", transaction["message_id"],
                           deepcopy(transaction), source=source)
            _add_index(report, "gm-operation-id", "map", operation_id,
                       {"kind": kind, "payload_sha256": payload_sha256}, source=source)
            return
        if kind == "gm_chat_read":
            if not _uint(target):
                _fail("gm-chat-message-id-invalid")
            _add_index(report, "gm-chat-read", "set", target, source=source)
            _no_receipt(report, source=source, kind=kind,
                        reason="durable-chat-ack-without-reward-receipt")
            return
        if kind == "weak_guide_finish":
            if not _uint(target):
                _fail("weak-guide-id-invalid")
            _add_index(report, "weak-guide-finished", "set", target, source=source)
            _no_receipt(report, source=source, kind=kind,
                        reason="progress-flag-without-reward-receipt")
            return
        if kind == "mail_attachment_claim":
            if not _uint(target):
                _fail("mail-id-invalid")
            _add_index(report, "mail-attachment-claimed", "set", target, source=source)
        elif kind == "mail_delete":
            if not _uint(target):
                _fail("mail-id-invalid")
            _add_index(report, "mail-deleted", "set", target, source=source)

        classification = _role_kind_classification(kind)
        if classification[0] == "no_receipt":
            _no_receipt(report, source=source, kind=kind, reason=classification[1])
        else:
            _unsupported(report, source=source, kind=kind, reason=classification[1])
    except ReceiptExtractionError as exc:
        family = _RECEIPT_FAMILY_BY_KIND.get(kind)
        _unsupported(report, source=source, kind=kind, family=family, reason=exc.code)
    except (KeyError, TypeError, ValueError, AttributeError):
        family = _RECEIPT_FAMILY_BY_KIND.get(kind)
        _unsupported(report, source=source, kind=kind, family=family,
                     reason="typed-transition-proof-invalid-" + kind)


def _provider_version(values: Any) -> int | None:
    if type(values) is not dict:
        return None
    provider = values.get(17027)
    if type(provider) is not dict:
        return None
    version = provider.get("version")
    if not _uint(version):
        return None
    return version


def _role_kind_classification(kind: str) -> tuple[str, str]:
    if kind in _RECEIPT_FAMILY_BY_KIND:
        return "receipt", _RECEIPT_FAMILY_BY_KIND[kind]
    if kind in _NO_RECEIPT_SPECIAL_CASES:
        return "no_receipt", _NO_RECEIPT_SPECIAL_CASES[kind]
    if kind in _MIMIR_NO_RECEIPT_POLICY:
        return "no_receipt", _MIMIR_NO_RECEIPT_POLICY[kind]
    if kind in _NO_RECEIPT_POLICY:
        return "no_receipt", _NO_RECEIPT_POLICY[kind]
    if kind in UNSUPPORTED_ROLE_KINDS:
        return "unsupported", UNSUPPORTED_ROLE_KINDS[kind]
    return "unsupported", "enabled-kind-has-no-extractor-policy"


def _known_role_kinds() -> set[str]:
    from v5_server.business import h07_gear_rpc, h07_settings_store

    kinds = set(h07_settings_store._ROLE_TRANSACTION_KINDS)
    for module in h07_gear_rpc.modules():
        kinds.update(module.TRANSACTION_KINDS)
    return kinds


def registry_snapshot() -> dict:
    """Return explicit coverage for every currently enabled role transaction kind."""
    kinds = _known_role_kinds()
    classifications = {kind: _role_kind_classification(kind) for kind in kinds}
    return {
        "version": REGISTRY_VERSION,
        "streams": dict(STREAM_FIELDS),
        "role_kinds": {kind: {"status": value[0], "family_or_reason": value[1]}
                       for kind, value in sorted(classifications.items())},
        "counts": {
            name: sum(1 for status, _detail in classifications.values() if status == name)
            for name in ("receipt", "no_receipt", "unsupported")
        },
    }


def _role_capability_indexes(report: dict, transactions: list,
                             initial_targets: Any, *, source_mode: str) -> None:
    from v5_server.business.h07_settings_store import (
        SettingsStoreError, _extend_granted_role_targets,
    )

    if type(initial_targets) is not dict:
        _unsupported(report, source=None, kind="role_capabilities",
                     reason="validated-base-role-targets-required")
        return
    targets: dict[str, set[int]] = {}
    for kind, ids in initial_targets.items():
        if (type(kind) is not str or type(ids) not in (set, frozenset)
                or any(not _uint(value) for value in ids)):
            _unsupported(report, source=None, kind="role_capabilities",
                         reason="validated-base-role-targets-invalid")
            return
        targets[kind] = set(ids)
    for index, transaction in enumerate(transactions, 1):
        try:
            _extend_granted_role_targets(targets, transaction)
        except (SettingsStoreError, KeyError, TypeError, ValueError):
            source = ("role", index) if source_mode == "legacy" else None
            _unsupported(report, source=source,
                         kind=transaction.get("kind", "<missing>")
                         if type(transaction) is dict else "<invalid>",
                         reason="role-capability-extension-failed")
            return
    report["role_capabilities"] = {
        kind: sorted(ids) for kind, ids in sorted(targets.items())
    }
    highwater = {
        "servant": max(targets.get("servant_lock", ()), default=0),
        "equipment": max(targets.get("equip_lock", ()), default=0),
    }
    report["role_highwater"] = highwater
    for kind, ids in sorted(targets.items()):
        for item in sorted(ids):
            _add_index(report, "role-target:" + kind, "set", item)
    _add_index(report, "role-instance-highwater", "map", "servant", highwater["servant"])
    _add_index(report, "role-instance-highwater", "map", "equipment", highwater["equipment"])


_INSTANCE_HIGHWATER_KINDS = frozenset({
    "draw_execute", "pt_scroll_battle",
    "mainline_instance_reward",
    "equip_battle", "equip_sweep", "servant_merge", "configured_shop_purchase",
    "daily_shop_assets_buy", "asset_item_use", "newbie_level_reward", "task_instance_reward",
})


def _requires_instance_highwater(transaction):
    if transaction.get('kind') in _INSTANCE_HIGHWATER_KINDS:
        return True
    request = transaction.get('request')
    if transaction.get('kind') == 'tower_v1' and type(request) is dict:
        allocation = request.get('allocation')
        return type(allocation) is dict and any(allocation.get(key) for key in ('equipment_uids', 'servant_uids'))
    body = request.get('body') if type(request) is dict else None
    return (transaction.get('kind') == 'newbie_v3' and type(body) is dict
            and request.get('action') == 'claim_level' and body.get('level') == 60)


def extract_role_capability_delta(transaction: dict, *, highwater: Any) -> dict:
    """Apply the source capability extender to one event using indexed high-water only.

    This helper is bounded by the new event. It intentionally does not walk the
    role ledger or materialize existing PersistentSetView contents.
    """
    if type(transaction) is not dict or type(highwater) is not dict:
        _fail("capability-delta-input-invalid")
    kind = transaction.get("kind")
    if type(kind) is not str:
        _fail("capability-delta-kind-invalid")
    if _requires_instance_highwater(transaction) and not {
            "servant", "equipment"}.issubset(highwater):
        _fail("instance-highwater-required")
    servant = highwater.get("servant", 0)
    equipment = highwater.get("equipment", 0)
    if not _uint(servant, positive=False) or not _uint(equipment, positive=False):
        _fail("instance-highwater-invalid")
    targets: dict[str, set[int]] = {
        "servant_lock": ({servant} if servant else set()),
        "equip_lock": ({equipment} if equipment else set()),
    }
    before = {name: set(values) for name, values in targets.items()}
    from v5_server.business.h07_settings_store import _extend_granted_role_targets

    _extend_granted_role_targets(targets, transaction)
    delta = {name: sorted(values - before.get(name, set()))
             for name, values in sorted(targets.items())
             if values - before.get(name, set())}
    after = {
        "servant": max([servant, *delta.get("servant_lock", [])], default=0),
        "equipment": max([equipment, *delta.get("equip_lock", [])], default=0),
    }
    indexes = []
    for name, ids in delta.items():
        indexes.append({"namespace": "role-target:" + name, "kind": "set",
                        "entries": [(item, True) for item in ids]})
    if after != {"servant": servant, "equipment": equipment}:
        indexes.append({"namespace": "role-instance-highwater", "kind": "map",
                        "entries": [(name, value) for name, value in sorted(after.items())
                                    if value != highwater.get(name, 0)]})
    return {"granted": delta, "highwater": after, "indexes": indexes}


def _finalize_indexes(report: dict) -> None:
    output = []
    for namespace, bucket in sorted(report["_index_buckets"].items()):
        entries = list(bucket["entries"].values())
        entries.sort(key=lambda pair: _canonical(pair[0]))
        output.append({"namespace": namespace, "kind": bucket["kind"], "entries": entries})
    report["indexes"] = output
    del report["_index_buckets"]
    del report["_receipt_keys"]


_BATTLE_KIND_DOMAIN = {
    "chapter_story_replay": "story",
    "chapter_battle": "story",
    "chapter_mainline_clear": "story",
    "resource_battle": "resource",
    "resource_sweep": "resource",
    "equip_battle": "equipment",
    "equip_sweep": "equipment",
    "joint_battle": "joint",
    "joint_sweep": "joint",
    "seizure_battle_result": "seizure_score",
}


def capture_settled_battle_indexes(projectors: Any) -> dict:
    """Extract exact battle IDs and signatures from typed replay projector state."""
    if type(projectors) is not dict:
        _fail("projector-map-invalid")
    known_domains = set(_BATTLE_KIND_DOMAIN.values())
    indexes = []
    unsupported = []
    for domain, projector in sorted(projectors.items()):
        if domain not in known_domains:
            unsupported.append({"domain": domain, "reason": "unknown-settled-battle-domain"})
            continue
        settled = getattr(projector, "_settled_battles", None)
        if type(settled) is not dict:
            unsupported.append({"domain": domain, "reason": "typed-settled-battle-map-missing"})
            continue
        entries = []
        for battle_id, signature in settled.items():
            if not _uint(battle_id):
                unsupported.append({"domain": domain, "reason": "settled-battle-id-invalid"})
                continue
            try:
                _canonical(signature)
            except ReceiptExtractionError:
                unsupported.append({"domain": domain, "reason": "settled-battle-signature-invalid"})
                continue
            entries.append((battle_id, deepcopy(signature)))
        entries.sort(key=lambda pair: pair[0])
        indexes.append({"namespace": "settled-battles:" + domain,
                        "kind": "map", "entries": entries})
    return {"indexes": indexes, "unsupported": unsupported}


def _capture_legacy_battle_indexes(report: dict, transactions: list,
                                   projectors: Any) -> None:
    required: dict[str, set[int]] = defaultdict(set)
    for index, transaction in enumerate(transactions, 1):
        if type(transaction) is not dict:
            continue
        kind = transaction.get("kind")
        domain = _BATTLE_KIND_DOMAIN.get(kind)
        if domain is None:
            continue
        request = transaction.get("request")
        if (not _uint(transaction.get("target_id")) or type(request) is not dict
                or not _uint(request.get("battle_id"))):
            _unsupported(report, source=("role", index), kind=kind,
                         reason="validated-battle-target-or-id-missing")
            continue
        required[domain].add(request["battle_id"])
    if not required:
        return
    if type(projectors) is not dict:
        for domain, battle_ids in sorted(required.items()):
            _unsupported(report, source=None, kind="settled_battles",
                         reason="typed-projector-missing-" + domain)
        return
    captured = capture_settled_battle_indexes(projectors)
    for item in captured["unsupported"]:
        _unsupported(report, source=None, kind="settled_battles", reason=item["reason"])
    maps = {item["namespace"].split(":", 1)[1]: dict(item["entries"])
            for item in captured["indexes"]}
    for domain, battle_ids in sorted(required.items()):
        if domain not in maps:
            _unsupported(report, source=None, kind="settled_battles",
                         reason="typed-projector-missing-" + domain)
            continue
        for battle_id in sorted(battle_ids):
            if battle_id not in maps[domain]:
                _unsupported(report, source=None, kind="settled_battles",
                             reason="typed-signature-missing-" + domain)
                continue
            _add_index(report, "settled-battles:" + domain, "map", battle_id,
                       maps[domain][battle_id])


def _extract_direct_stream(report: dict, stream: str, claims: Any,
                           *, origin: str, legacy_strict: bool) -> None:
    if type(claims) is not list:
        _unsupported(report, source=None, kind=STREAM_FIELDS[stream],
                     reason="validated-stream-list-required")
        return
    for index, claim in enumerate(claims, 1):
        source = (stream, index)
        try:
            if type(claim) is not dict or type(claim.get("day")) is not str:
                _fail("claim-row-invalid")
            day = claim["day"]
            parsed = date.fromisoformat(day)
            if parsed.isoformat() != day:
                _fail("claim-day-invalid")
            if stream == "daily":
                if (set(claim) != {"day", "reward_id", "reward_num"}
                        or not _uint(claim["reward_id"]) or not _uint(claim["reward_num"])):
                    _fail("daily-claim-invalid")
                family = "daily_sign"
                key = [family, DAILY_SIGN_ACTIVITY_ID, day]
                reward = {"id": claim["reward_id"], "num": claim["reward_num"]}
                input_value = {"activity_id": DAILY_SIGN_ACTIVITY_ID, "day": day,
                               "reward": reward}
            elif stream == "seven":
                if (set(claim) != {"day", "activity_id", "reward_id", "reward_num"}
                        or not _uint(claim["activity_id"]) or not _uint(claim["reward_id"])
                        or not _uint(claim["reward_num"])):
                    _fail("seven-claim-invalid")
                family = "seven_day_sign"
                key = [family, claim["activity_id"], day]
                reward = {"id": claim["reward_id"], "num": claim["reward_num"]}
                input_value = {"activity_id": claim["activity_id"], "day": day,
                               "reward": reward}
            elif stream == "monthly":
                if (set(claim) != {"day", "reward_id", "reward_num"}
                        or not _uint(claim["reward_id"]) or not _uint(claim["reward_num"])):
                    _fail("monthly-claim-invalid")
                family = "small_month_card"
                key = [family, day]
                reward = {"id": claim["reward_id"], "num": claim["reward_num"]}
                input_value = {"day": day, "reward": reward}
            else:
                _fail("stream-unsupported")
            receipt = _receipt(family, key, input_value, {"items": [reward]},
                               source, origin)
            _emit_receipt(report, receipt, legacy_strict=legacy_strict)
        except (ReceiptExtractionError, ValueError):
            _unsupported(report, source=source, kind=STREAM_FIELDS.get(stream, stream),
                         reason="validated-claim-shape-invalid")


def _accumulate_sign_seed_receipts(report: dict, providers: list[tuple[str, Any]],
                                   role_transactions: list, *, origin: str) -> None:
    from v5_server.business import h08_accumulate_sign

    role_sources: dict[tuple[int, int], tuple[str, int]] = {}
    for index, transaction in enumerate(role_transactions, 1):
        if type(transaction) is not dict or transaction.get("kind") != "accumulate_sign_reward":
            continue
        ids = transaction.get("request", {}).get("id_list") if type(transaction.get("request")) is dict else None
        version = _provider_version(providers[0][1] if providers else None)
        if type(ids) is not list or version is None:
            _unsupported(report, source=("role", index), kind="accumulate_sign_reward",
                         reason="accumulate-sign-version-evidence-missing")
            continue
        for reward_id in ids:
            role_sources[(version, reward_id)] = ("role", index)

    seen: set[tuple[int, int]] = set()
    for provider_origin, provider_values in providers:
        provider = provider_values.get(17027) if type(provider_values) is dict else None
        if type(provider) is not dict:
            continue
        version = provider.get("version")
        if not _uint(version):
            _unsupported(report, source=None, kind="accumulate_sign_seed",
                         reason="accumulate-sign-version-invalid")
            continue
        # 17027.award_ids is protobuf repeated data. The frozen provider
        # reducer defines an absent field as its exact wire default ``[]``;
        # preserve omission in the seed and emit no fabricated grant.
        award_ids = provider.get("award_ids", [])
        if type(award_ids) is not list:
            _unsupported(report, source=None, kind="accumulate_sign_seed",
                         reason="award-ids-field-invalid")
            continue
        if any(not _uint(reward_id) for reward_id in award_ids):
            _unsupported(report, source=None, kind="accumulate_sign_seed",
                         reason="award-ids-field-invalid")
            continue
        for reward_id in award_ids:
            pair = (version, reward_id)
            if pair in seen:
                continue
            seen.add(pair)
            if version not in h08_accumulate_sign._REWARDS_BY_VERSION or reward_id not in h08_accumulate_sign._REWARDS_BY_VERSION[version]:
                _unsupported(report, source=None, kind="accumulate_sign_seed",
                             reason="award-id-not-in-bound-version")
                continue
            source = role_sources.get(pair)
            source_origin = ("legacy_state" if source is not None else provider_origin)
            reward = [{"id": item_id, "num": count}
                      for item_id, count in h08_accumulate_sign._REWARDS_BY_VERSION[version][reward_id][1]]
            receipt = _receipt("accumulate_sign_reward",
                               ["accumulate_sign_reward", version, reward_id],
                               {"version": version, "reward_id": reward_id},
                               {"reward_id": reward_id, "items": reward}, source,
                               source_origin)
            _emit_receipt(report, receipt, legacy_strict=origin == "legacy_state")


def extract_validated_legacy(state: Any, *, seed: Any,
                             replay_outputs: Any = None,
                             base_role_targets: Any = None) -> dict:
    """Extract receipts and initial indexes from a validated logical v7 state.

    ``replay_outputs`` may contain ``role_results`` keyed by (stream, sequence),
    typed ``event_proofs`` keyed the same way, and
    actual typed battle ``projectors`` keyed by story/equipment/resource/joint/
    seizure_score, and final typed provider values under ``values``. The caller
    remains responsible for matching these inputs to the immutable seed/JSON
    binding; this function never reparses or rewrites either source.
    """
    report = _new_report("legacy")
    outputs = replay_outputs if type(replay_outputs) is dict else {}
    if (type(state) is not dict or state.get("format_version") != 7
            or type(state.get("revision")) is not int):
        _unsupported(report, source=None, kind="legacy_state",
                     reason="validated-v7-state-required")
        _finalize_indexes(report)
        return report
    missing = [field for field in STREAM_FIELDS.values() if field not in state]
    if missing:
        _unsupported(report, source=None, kind="legacy_state",
                     reason="four-authoritative-streams-missing")
        _finalize_indexes(report)
        return report
    if any(type(state[field]) is not list for field in STREAM_FIELDS.values()):
        _unsupported(report, source=None, kind="legacy_state",
                     reason="validated-stream-list-required")
        _finalize_indexes(report)
        return report

    event_results = outputs.get("role_results", {})
    event_proofs = outputs.get("event_proofs", {})
    role = state[STREAM_FIELDS["role"]]
    for stream in ("daily", "seven", "monthly"):
        _extract_direct_stream(report, stream, state[STREAM_FIELDS[stream]],
                               origin="legacy_state", legacy_strict=True)
    for index, transaction in enumerate(role, 1):
        source = ("role", index)
        if type(transaction) is not dict:
            _unsupported(report, source=source, kind="<invalid>", reason="validated-role-row-invalid")
            continue
        kind = transaction.get("kind")
        if kind == 'chapter_map_advance':
            from v5_server.business.h08_chapter_v2_map import validate_advance_chain
            try:
                validate_advance_chain(role[index - 3] if index > 2 else None,
                                       role[index - 2] if index > 1 else None, transaction)
            except ValueError:
                _unsupported(report, source=source, kind=kind, reason='chapter-map-battle-invalid')
                continue
        if kind == 'mainline_instance_reward':
            from v5_server.business.h08_item_grants import validate_mainline_instance_pair
            try:
                validate_mainline_instance_pair(role[index - 2] if index > 1 else None, transaction)
            except ValueError:
                _unsupported(report, source=source, kind=kind, reason='mainline-instance-pair-invalid')
                continue
        if kind == 'pt_scroll_mainline_clear':
            from . import h09_pt_scroll
            try:
                h09_pt_scroll.validate_mainline_chain(role, index)
            except ValueError:
                _unsupported(report, source=source, kind=kind, reason='pt-mainline-pair-invalid')
                continue
        if kind == 'hero_proficiency':
            from v5_server.business.h07_role_transactions import validate_proficiency_pair
            try:
                validate_proficiency_pair(role[index - 2] if index > 1 else None, transaction)
            except ValueError:
                _unsupported(report, source=source, kind=kind, reason='hero-proficiency-battle-invalid')
                continue
        classification = _role_kind_classification(kind) if type(kind) is str else ("unsupported", "kind-missing")
        _role_receipts(transaction, source, origin="legacy_state",
                       event_results=event_results, event_proofs=event_proofs,
                       seed_values=seed,
                       report=report)
        if kind in ("mail_attachment_claim", "mail_delete"):
            namespace = "mail-attachment-claimed" if kind == "mail_attachment_claim" else "mail-deleted"
            _add_index(report, namespace, "set", transaction.get("target_id"), source=source)
        domain = _BATTLE_KIND_DOMAIN.get(kind)
        if domain is not None:
            # The extractor uses only validator-proven target_id/request.battle_id fields.
            request = transaction.get("request")
            if (not _uint(transaction.get("target_id")) or type(request) is not dict
                    or not _uint(request.get("battle_id"))):
                _unsupported(report, source=source, kind=kind,
                             reason="validated-battle-target-or-id-missing")
        if kind == "weak_guide_finish" and _uint(transaction.get("target_id")):
            _add_index(report, "weak-guide-finished", "set", transaction["target_id"], source=source)
        if kind == "gm_mail" and _uint(transaction.get("mail_id")):
            _add_index(report, "gm-mail-by-id", "map", transaction["mail_id"],
                       transaction, source=source)
        if kind == "gm_message" and _uint(transaction.get("message_id")):
            _add_index(report, "gm-message-by-id", "map", transaction["message_id"],
                       transaction, source=source)

    providers = []
    if type(seed) is dict:
        providers.append(("legacy_seed", seed))
    final_values = outputs.get("values")
    if type(final_values) is dict:
        providers.append(("legacy_state", final_values))
    _accumulate_sign_seed_receipts(report, providers, role, origin="legacy_state")

    _capture_legacy_battle_indexes(report, role, outputs.get("projectors"))
    targets = base_role_targets
    if targets is None:
        targets = outputs.get("base_role_targets")
    _role_capability_indexes(report, role, targets, source_mode="legacy")

    _finalize_indexes(report)
    return report


def _batch_inputs(appended: Any) -> tuple[dict[str, list], int]:
    if type(appended) is not dict or set(appended) - set(STREAM_FIELDS):
        _fail("batch-streams-invalid")
    normalized = {}
    total = 0
    for stream, rows in appended.items():
        if type(rows) is not list:
            _fail("batch-stream-list-invalid")
        normalized[stream] = rows
        total += len(rows)
    if total > MAX_BATCH_RECORDS:
        _fail("batch-limit-exceeded")
    return normalized, total


def extract_transaction_batch(appended: Any, *, role_results: Any = None,
                              event_proofs: Any = None,
                              battle_index_updates: Any = None,
                              seed_values: Any = None,
                              role_highwater: Any = None) -> dict:
    """Extract one bounded transaction batch with mutation-relative sources.

    ``role_results`` and ``event_proofs`` are keyed by (stream, one-based
    relative index). For battle
    events, ``battle_index_updates`` is keyed by typed projector domain and maps
    the validator-proven request battle_id to the exact signature produced by
    that transaction's typed projector. No full legacy history is consulted.
    """
    report = _new_report("mutation")
    try:
        rows_by_stream, _total = _batch_inputs(appended)
    except ReceiptExtractionError as exc:
        _unsupported(report, source=None, kind="batch", reason=exc.code)
        _finalize_indexes(report)
        return report
    results = role_results if type(role_results) is dict else {}
    proofs = event_proofs if type(event_proofs) is dict else {}
    battle_updates = battle_index_updates if type(battle_index_updates) is dict else {}
    highwater_available = type(role_highwater) is dict
    current_highwater = dict(role_highwater) if highwater_available else None

    for stream in ("daily", "seven", "monthly"):
        for index, claim in enumerate(rows_by_stream.get(stream, []), 1):
            # Appended rows are relative to this commit and have mutation origin.
            temp = _new_report("mutation")
            _extract_direct_stream(temp, stream, [claim], origin="mutation", legacy_strict=False)
            for item in temp["receipts"]:
                item["source"] = (stream, index)
                _emit_receipt(report, item, legacy_strict=False)
            report["unsupported"].extend(
                {**item, "source": (stream, index)} for item in temp["unsupported"]
            )

    role_rows = rows_by_stream.get("role", [])
    for index, transaction in enumerate(role_rows, 1):
        source = ("role", index)
        if type(transaction) is not dict:
            _unsupported(report, source=source, kind="<invalid>", reason="validated-role-row-invalid")
            continue
        if transaction.get('kind') == 'chapter_map_advance':
            from v5_server.business.h08_chapter_v2_map import validate_advance_chain
            try:
                validate_advance_chain(role_rows[index - 3] if index > 2 else None,
                                       role_rows[index - 2] if index > 1 else None, transaction)
            except ValueError:
                _unsupported(report, source=source, kind='chapter_map_advance', reason='chapter-map-battle-invalid')
                continue
        if transaction.get('kind') == 'mainline_instance_reward':
            from v5_server.business.h08_item_grants import validate_mainline_instance_pair
            try:
                validate_mainline_instance_pair(role_rows[index - 2] if index > 1 else None, transaction)
            except ValueError:
                _unsupported(report, source=source, kind='mainline_instance_reward', reason='mainline-instance-pair-invalid')
                continue
        if transaction.get('kind') == 'pt_scroll_mainline_clear':
            from . import h09_pt_scroll
            try:
                h09_pt_scroll.validate_mainline_chain(role_rows, index)
            except ValueError:
                _unsupported(report, source=source, kind='pt_scroll_mainline_clear',
                             reason='pt-mainline-pair-invalid')
                continue
        if transaction.get('kind') == 'hero_proficiency':
            from v5_server.business.h07_role_transactions import validate_proficiency_pair
            try:
                validate_proficiency_pair(role_rows[index - 2] if index > 1 else None, transaction)
            except ValueError:
                _unsupported(report, source=source, kind='hero_proficiency', reason='hero-proficiency-battle-invalid')
                continue
        if transaction.get('kind') == 'local_product_order':
            from .h09_local_orders import validate_pair
            try:
                validate_pair(role_rows[index - 2] if index > 1 else None, transaction)
            except ValueError:
                _unsupported(report, source=source, kind='local_product_order',
                             reason='local-order-coupon-pair-invalid')
                continue
        _role_receipts(transaction, source, origin="mutation",
                       event_results=results, event_proofs=proofs,
                       seed_values=seed_values,
                       report=report)
        kind = transaction.get("kind")
        if kind in ("mail_attachment_claim", "mail_delete"):
            namespace = "mail-attachment-claimed" if kind == "mail_attachment_claim" else "mail-deleted"
            _add_index(report, namespace, "set", transaction.get("target_id"), source=source)
        if kind == "weak_guide_finish" and _uint(transaction.get("target_id")):
            _add_index(report, "weak-guide-finished", "set", transaction["target_id"], source=source)
        if kind == "gm_mail" and _uint(transaction.get("mail_id")):
            _add_index(report, "gm-mail-by-id", "map", transaction["mail_id"],
                       transaction, source=source)
        if kind == "gm_message" and _uint(transaction.get("message_id")):
            _add_index(report, "gm-message-by-id", "map", transaction["message_id"],
                       transaction, source=source)
        domain = _BATTLE_KIND_DOMAIN.get(kind)
        if domain is not None:
            request = transaction.get("request")
            if (not _uint(transaction.get("target_id")) or type(request) is not dict
                    or not _uint(request.get("battle_id"))):
                _unsupported(report, source=source, kind=kind,
                             reason="validated-battle-target-or-id-missing")
                continue
            battle_id = request["battle_id"]
            signatures = battle_updates.get(domain)
            if type(signatures) is dict:
                signature = signatures.get(battle_id)
            else:
                # PersistentMapView exposes indexed get() only on the hot path;
                # never iterate or materialize a lifetime settled-battle map.
                getter = getattr(signatures, "get", None)
                signature = getter(battle_id) if callable(getter) else None
            if signature is None:
                _unsupported(report, source=source, kind=kind,
                             reason="typed-battle-signature-missing")
                continue
            _add_index(report, "settled-battles:" + domain, "map", battle_id,
                       signature, source=source)

        if highwater_available or not _requires_instance_highwater(transaction):
            try:
                delta = extract_role_capability_delta(
                    transaction,
                    highwater={"servant": (current_highwater or {}).get("servant", 0),
                               "equipment": (current_highwater or {}).get("equipment", 0)},
                )
            except ReceiptExtractionError as exc:
                _unsupported(report, source=source, kind=kind or "<missing>", reason=exc.code)
            else:
                for namespace in delta["indexes"]:
                    for key, value in namespace["entries"]:
                        _add_index(report, namespace["namespace"], namespace["kind"], key, value,
                                   source=source)
                if highwater_available:
                    current_highwater = delta["highwater"]
        elif _requires_instance_highwater(transaction):
            _unsupported(report, source=source, kind=kind,
                         reason="instance-highwater-required")

    report["role_highwater"] = (dict(current_highwater)
                                if highwater_available else {})
    _finalize_indexes(report)
    return report


# Exact receipt families have narrow extractors. Other business kinds must be
# listed in an explicit no-receipt policy or an explicit unsupported table.
_RECEIPT_FAMILY_BY_KIND = {
    'local_product_order': 'local_product_order',
    'idol_rank_claim': 'idol_rank_claim',
    'skin_limited_draw': 'skin_limited_draw',
    'oath_limited_draw': 'oath_limited_draw',
    'pt_scroll_ticket_claim':'pt_scroll_ticket_claim',
    'pt_scroll_battle':'pt_scroll_battle',
    "resident_music_claim": "resident_music",
    "big_month_card_daily": "big_month_card_daily",
    "dorm_open": "dorm_open",
    "draw_execute": "draw_execute",
    "mainline_instance_reward": "mainline_instance_reward",
    "hero_proficiency": "hero_proficiency",
    "oath_create": "oath_create",
    "oath_task_claim": "oath_task",
    "mail_attachment_claim": "mail_attachment_claim",
    "mail_delete": "mail_delete",
    "task_reward": "task_reward_periodic_or_permanent",
    "task_instance_reward": "task_reward_periodic_or_permanent",
    "task_provider_reward": "task_reward_periodic_or_permanent",
    "hero_fragment_unlock": "hero_unlock",
    "timed_item_expire": "timed_item_expire",
    "task_activity_reward": "task_activity_reward_periodic",
    "station_weekly_reward": "station_weekly_reward",
    "passport_reward": "passport_reward",
    "passport_reward_v2": "passport_weekly_reward",
    "achievement_claim": "achievement_claim",
    "chapter_mainline_clear": "chapter_first_clear",
    "chapter_star_reward": "chapter_star_reward",
    "picture_reward": "picture_reward",
    "hero_story_reward": "hero_story_reward",
    "relation_story_reward": "relation_story_reward",
    "skin_story_reward": "skin_story_reward",
    "newbie_level_reward": "newbie_level_reward",
    "hero_trial_first_clear": "hero_trial_first_clear",
    "activity_point_reward": "activity_point_reward",
    "sticker_suit_reward": "sticker_suit_reward",
    "race_collect_reward": "race_collect_reward",
    "accumulate_sign_reward": "accumulate_sign_reward",
    "return_task_credit": "return_task_credit",
    "return_sign_claim": "return_sign_claim",
    "return_resource_retrieve": "return_resource_retrieve",
    "gm_mail": "gm_operation",
    "gm_message": "gm_operation",
    "station_finish": "station_finish",
    "weekly_black_zone_claim": "weekly_black_zone_claim",
    "weekly_dream_claim": "weekly_dream_claim",
    "weekly_normal_claim": "weekly_normal_claim",
    "weekly_dream_normal_claim": "weekly_dream_normal_claim",
    "newbie_sign_claim": "newbie_sign",
    "newbie_paid_claim": "newbie_paid",
    "polyhedron_v1": "polyhedron",
    "summer_board_v1": "summer_board_first",
    "autochess_pve_v1": "autochess_first",
    "summer_pub_v1": "summer_pub_first",
    "quanzhou_v1": "quanzhou",
    "sphero_battle_v1": "sphero_battle",
    "sphero_schedule_v1": "sphero_schedule",
    "sphero_schedule_claim_v1": "sphero_schedule_claim",
    "cultivate_hero_task_v1": "cultivate_hero_task",
    "cultivate_hero_daily_v1": "cultivate_hero_daily",
    "pinball_v1": "pinball",
    "rogueteam_v1": "rogueteam",
    "ash_v1": "ash_first",
    "skuld_v1": "skuld",
    "osiris_v1": "osiris",
    "hodur_v1": "hodur",
    "tower_v1": "tower",
    "core_normal_v1": "core_normal",
    "core_challenge_v1": "core_challenge",
    "teaching_clear_v1": "teaching",
    "newbie_v3": "newbie_v3",
    "warchess_enter": "warchess_chest",
    "warchess_move": "warchess_chest",
    "warchess_interact": "warchess_chest",
    "warchess_quit": "warchess_chest",
    "warchess_battle_enter": "warchess_chest",
    "warchess_battle_result": "warchess_chest",
    "seizure_reward": "seizure_reward",
    "total_recharge_claim": "total_recharge_claim",
    "total_recharge_append": "total_recharge_claim",
    "version_recharge_claim": "version_recharge_claim",
    "expired_material_claim": "expired_material_claim",
    "canteen_task_claim": "canteen_task_claim",
    "canteen_business_claim": "canteen_business_claim",
    "canteen_human_claim": "canteen_human_claim",
    "canteen_human_settlement": "canteen_manual_settlement",
}

UNSUPPORTED_ROLE_KINDS = {
}


_NO_RECEIPT_GROUPS = {
    "repeatable_purchase_or_consumption": {
        "favor_gift", "trust_gift", "stamina_purchase", "gold_purchase",
        "stamina_dessert", "stamina_item", "station_shop_purchase",
        "general_shop_purchase", "fixed_shop_purchase", "passport_level_buy", "passport_level_buy_v2",
        "station_skill", "station_unlock",
        "station_weekly_open",
        "station_shop_purchase", "daily_shop_assets_buy", "daily_shop_buy",
        "daily_shop_refresh", "configured_shop_purchase", "hero_fragment_exchange",
        "trust_gift_exchange", "item_exchange", "diamond_exchange", "asset_item_use",
        "timed_material_grant", "timed_material_spend", "pt_scroll_select", "pt_scroll_login", "idol_weekly_open",
        "ordinary_item_use", "hero_item_use", "timed_item_choice", "timed_item_activate", "servant_decompose", "servant_merge",
        "equip_decompose", "weapon_module_upgrade", "combo_skill_upgrade",
        "transition_gift_pt_upgrade", "stamina_purchase", "gold_purchase",
        "hero_break", "weapon_break", "hero_skill", "hero_attribute", "hero_exp",
        "weapon_exp", "hero_one_key", "weapon_one_key", "hero_star",
    },
    "owned_state_or_configuration_update": {
        "sphero_schedule_edit_v2", "sphero_entrust_v1", "sphero_leisure_v1", "sphero_story_read_v1",
        "trust_upgrade", "archive_wallpaper_hero", "super_story_read", "picture_view",
        "station_dispatch", "joint_refresh",
        "mythic_difficulty", "mythic_final_difficulty", "weekly_mode_reset",
        "weekly_mode_select", "weekly_boss_reset", "weekly_boss_select", "weekly_boss_team",
        "weekly_normal_select", "weekly_normal_read", "weekly_normal_begin", "weekly_normal_complete",
        "weekly_dream_normal_begin", "weekly_dream_normal_complete", "weekly_dream_normal_reset",
        "passport_period_adopt", "passport_period_rollover", "passport_period_free_track",
        "passport_local_entitlement",
        "weekly_black_zone_select", "profile_background", "profile_bubble",
        "profile_nickname", "profile_birthday",
        "profile_frame", "profile_heroes", "profile_icon", "profile_sign",
        "profile_sticker_layout", "profile_sticker_show", "profile_tags",
        "profile_lobby_settings", "profile_lobby_modules", "profile_random_display", "profile_special_view",
        "battle_auto_decompose", "battle_equip_target", "equip_break", "equip_exp",
        "equip_inherit", "equip_lock", "equip_one_key", "equip_unload_all", "equip_wear",
        "servant_lock", "servant_refine", "servant_wear", "equip_directional",
        "equip_enchant_confirm", "equip_enchant_discard", "equip_enchant_roll",
        "hero_race_roll", "race_confirm", "race_roll", "chip_install", "chip_unlock",
        "astrolabe_equip", "astrolabe_equip_all", "astrolabe_equip_by_list",
        "astrolabe_unload_all", "astrolabe_unlock", "mimir_plan_delete", "mimir_plan_rename",
        "mimir_plan_save", "equip_plan_apply", "equip_plan_delete", "equip_plan_rename",
        "equip_plan_save", "equip_plan_save_common", "formation_battle", "formation_current_save", "formation_delete", "formation_multi_chess",
        "formation_save", "story_chat_break", "story_chat_choice", "story_chat_icon",
        "story_chat_read", "hall_interaction", "achievement_story_read", "polyhedron_redpoint",
        "pt_scroll_mainline_clear",
        "draw_new_tag_read", "draw_up_select", "shop_read_mark", "transition_skill_save",
        "dorm_hero_lock", "dorm_hero_skin", "dance_diy_sequence_delete", "dance_diy_sequence_save",
        "rogue_collection_view", "letter_read_mark", "accumulate_sign_open",
        "month_card_expiry_tip_clear", "mythic_difficulty_read_mark", "mythic_hot_level_read_mark",
        "module_material_resolve", "loading_set_change",
        "loading_set_save", "oath_story_read",
        "oath_photo", "oath_rename",
        "unclaimed_tip_read", "dorm_layout_save", "dorm_template_mutation", "dorm_room_positions", "idol_pve_prepare", "canteen_group_meal",
        "canteen_task_batch_dispatch", "canteen_task_batch_dispatch_v2",
        "canteen_task_cancel", "canteen_task_dispatch", "canteen_task_dispatch_v2",
        "return_login", "return_task_adopt", "return_popup_close", "canteen_task_refresh", "canteen_slot_unlock", "canteen_business_job", "canteen_business_menu",
        "canteen_human_job", "canteen_human_menu", "canteen_human_mode",
        "canteen_business_start", "normal_guide_finish",
        "weekly_boss_complete", "weekly_black_zone_complete",
        "weekly_black_zone_stage_complete", "idol_pve_finish",
    },
    "projector_owned_daily_effect": {"rhythm_game_settlement"},
    "settled_battle_signature_index": {
        "chapter_story_replay", "chapter_battle", "resource_battle",
        "resource_sweep", "equip_battle", "equip_sweep", "joint_battle",
        "joint_sweep", "seizure_battle_result",
    },
}

_NO_RECEIPT_POLICY = {
    kind: reason
    for group, kinds in _NO_RECEIPT_GROUPS.items()
    for kind in kinds
    for reason in (group,)
}
