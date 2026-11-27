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
    if task_id in tasks.IDOL_STAGE_TASK_IDS or task_type in tasks.PERMANENT_TASK_TYPES:
        return "permanent", "forever"
    if task_type in (tasks.DAILY_TASK_TYPE, tasks.PASSPORT_DAILY_TASK_TYPE):
        return "daily", tasks._daily_epoch(timestamp).isoformat()
    if task_type in tasks.WEEKLY_TASK_TYPES:
        return "weekly", tasks._weekly_epoch(timestamp).isoformat()
    _fail("task-period-unsupported")


_NO_RECEIPT_SPECIAL_CASES = {
    "weak_guide_finish": "progress-flag-without-reward-receipt",
    "gm_chat_read": "durable-chat-ack-without-reward-receipt",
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
        if kind == "task_reward":
            if not _uint(target) or not _uint(timestamp):
                _fail("task-identity-invalid")
            period_kind, period_id = _period_for_task(timestamp, target)
            family = "task_reward_" + period_kind
            result = typed_result(family)
            put(family, [family, target, period_id],
                {"task_id": target, "period_id": period_id}, result)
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
        if kind in ("weekly_black_zone_claim", "weekly_dream_claim"):
            from v5_server.business import h08_weekly_mode_rules as weekly

            weekly.validate_intent(transaction)
            black_zone = kind == "weekly_black_zone_claim"
            ids = request["claim_ids"]
            rewards = weekly.claim_rewards(black_zone, ids)
            applied_rewards = typed_result(kind)
            if applied_rewards != rewards:
                _fail("weekly-claim-result-mismatch")
            # The reducer preserves paid claim IDs across mode resets. It has
            # no validated automatic reward rollover, so IDs are permanent.
            for claim_id in ids:
                put(kind, [kind, claim_id], {"claim_id": claim_id,
                                             "reward_items": rewards},
                    {"claim_id": claim_id,
                     "items": weekly.claim_rewards(black_zone, [claim_id]),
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
    "equip_battle", "equip_sweep", "servant_merge", "configured_shop_purchase",
    "daily_shop_assets_buy", "asset_item_use", "newbie_level_reward",
})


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
    if kind in _INSTANCE_HIGHWATER_KINDS and not {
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

        if highwater_available or kind not in _INSTANCE_HIGHWATER_KINDS:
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
        elif kind in _INSTANCE_HIGHWATER_KINDS:
            _unsupported(report, source=source, kind=kind,
                         reason="instance-highwater-required")

    report["role_highwater"] = (dict(current_highwater)
                                if highwater_available else {})
    _finalize_indexes(report)
    return report


# Exact receipt families have narrow extractors. Other business kinds must be
# listed in an explicit no-receipt policy or an explicit unsupported table.
_RECEIPT_FAMILY_BY_KIND = {
    "mail_attachment_claim": "mail_attachment_claim",
    "mail_delete": "mail_delete",
    "task_reward": "task_reward_periodic_or_permanent",
    "task_activity_reward": "task_activity_reward_periodic",
    "station_weekly_reward": "station_weekly_reward",
    "passport_reward": "passport_reward",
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
    "race_collect_reward": "race_collect_reward",
    "accumulate_sign_reward": "accumulate_sign_reward",
    "gm_mail": "gm_operation",
    "gm_message": "gm_operation",
    "station_finish": "station_finish",
    "weekly_black_zone_claim": "weekly_black_zone_claim",
    "weekly_dream_claim": "weekly_dream_claim",
    "seizure_reward": "seizure_reward",
    "total_recharge_claim": "total_recharge_claim",
    "total_recharge_append": "total_recharge_claim",
    "version_recharge_claim": "version_recharge_claim",
    "expired_material_claim": "expired_material_claim",
    "canteen_task_claim": "canteen_task_claim",
    "canteen_business_claim": "canteen_business_claim",
}

UNSUPPORTED_ROLE_KINDS = {
}


_NO_RECEIPT_GROUPS = {
    "repeatable_purchase_or_consumption": {
        "favor_gift", "trust_gift", "stamina_purchase", "gold_purchase",
        "stamina_dessert", "stamina_item", "station_shop_purchase",
        "general_shop_purchase", "fixed_shop_purchase", "passport_level_buy",
        "station_skill", "station_unlock",
        "station_weekly_open",
        "station_shop_purchase", "daily_shop_assets_buy", "daily_shop_buy",
        "daily_shop_refresh", "configured_shop_purchase", "hero_fragment_exchange",
        "trust_gift_exchange", "item_exchange", "diamond_exchange", "asset_item_use",
        "ordinary_item_use", "hero_item_use", "servant_decompose", "servant_merge",
        "equip_decompose", "weapon_module_upgrade", "combo_skill_upgrade",
        "transition_gift_pt_upgrade", "stamina_purchase", "gold_purchase",
        "hero_break", "weapon_break", "hero_skill", "hero_attribute", "hero_exp",
        "weapon_exp", "hero_one_key", "weapon_one_key", "hero_star",
    },
    "owned_state_or_configuration_update": {
        "trust_upgrade", "archive_wallpaper_hero", "super_story_read", "picture_view",
        "station_dispatch", "joint_refresh",
        "mythic_difficulty", "mythic_final_difficulty", "weekly_mode_reset",
        "weekly_mode_select", "weekly_boss_reset", "weekly_boss_select",
        "weekly_black_zone_select", "profile_background", "profile_bubble",
        "profile_frame", "profile_heroes", "profile_icon", "profile_sign",
        "profile_sticker_layout", "profile_sticker_show", "profile_tags",
        "battle_auto_decompose", "battle_equip_target", "equip_break", "equip_exp",
        "equip_inherit", "equip_lock", "equip_one_key", "equip_unload_all", "equip_wear",
        "servant_lock", "servant_refine", "servant_wear", "equip_directional",
        "equip_enchant_confirm", "equip_enchant_discard", "equip_enchant_roll",
        "hero_race_roll", "race_confirm", "race_roll", "chip_install", "chip_unlock",
        "astrolabe_equip", "astrolabe_equip_all", "astrolabe_equip_by_list",
        "astrolabe_unload_all", "astrolabe_unlock", "mimir_plan_delete", "mimir_plan_rename",
        "mimir_plan_save", "equip_plan_apply", "equip_plan_delete", "equip_plan_rename",
        "equip_plan_save", "formation_battle", "formation_current_save", "formation_delete",
        "formation_save", "story_chat_break", "story_chat_choice", "story_chat_icon",
        "story_chat_read", "hall_interaction", "achievement_story_read", "polyhedron_redpoint",
        "draw_new_tag_read", "draw_up_select", "shop_read_mark", "transition_skill_save",
        "dorm_hero_lock", "dorm_hero_skin", "dance_diy_sequence_delete",
        "rogue_collection_view", "letter_read_mark", "accumulate_sign_open",
        "month_card_expiry_tip_clear", "mythic_difficulty_read_mark", "mythic_hot_level_read_mark",
        "module_material_resolve", "loading_set_change",
        "loading_set_save", "oath_story_read",
        "unclaimed_tip_read", "dorm_layout_save", "idol_pve_prepare", "canteen_group_meal",
        "canteen_task_batch_dispatch", "canteen_task_cancel", "canteen_task_dispatch",
        "canteen_task_refresh", "canteen_business_job", "canteen_business_menu",
        "canteen_business_start", "normal_guide_finish",
        "weekly_boss_complete", "weekly_black_zone_complete",
        "weekly_black_zone_stage_complete", "idol_pve_finish",
    },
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
