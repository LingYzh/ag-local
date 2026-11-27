"""Local Core Verification reward bridge for timed profile cosmetics.

This module routes only rewards from the closed Core Verification item-ID
set. Eligibility, claim state, receipts, persistence and RPC publication stay
with the caller.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from types import MappingProxyType

from v5_server.business import h08_item_grants
from v5_server.business import h09_core_verification_data

_UINT32_MAX = 0xFFFFFFFF
_MAX_ROWS = 256

_EXPECTED_CORE_REWARD_ITEM_IDS = frozenset({
    1, 2, 60,
    2946, 2947, 2948, 2951, 2952, 2953,
    30091, 40414, 40415, 40603,
    2200008, 2200009, 2200010, 2200116, 2200117, 2200118,
})


def _configured_core_reward_item_ids() -> frozenset[int]:
    """Read the configured closure through the Core data module's getters."""
    item_ids: set[int] = set()

    def add_pair_rows(rows: object) -> None:
        if type(rows) is not list:
            raise RuntimeError("core-timed-grants-config-reward-list-invalid")
        for row in rows:
            if type(row) is not dict or type(row.get("reward")) is not list:
                raise RuntimeError("core-timed-grants-config-reward-row-invalid")
            for pair in row["reward"]:
                if (type(pair) is not list or len(pair) != 2
                        or type(pair[0]) is not int or pair[0] <= 0
                        or type(pair[1]) is not int or pair[1] <= 0):
                    raise RuntimeError("core-timed-grants-config-reward-pair-invalid")
                item_ids.add(pair[0])

    for cycle in range(17):
        add_pair_rows(h09_core_verification_data.get_normal_rewards_for_cycle(cycle))

    for reward_id in h09_core_verification_data.CHALLENGE_REWARD_IDS:
        row = h09_core_verification_data.get_challenge_reward(reward_id)
        if type(row) is not dict or type(row.get("reward")) is not list:
            raise RuntimeError("core-timed-grants-config-challenge-reward-invalid")
        for pair in row["reward"]:
            if (type(pair) is not list or len(pair) != 2
                    or type(pair[0]) is not int or pair[0] <= 0
                    or type(pair[1]) is not int or pair[1] <= 0):
                raise RuntimeError("core-timed-grants-config-reward-pair-invalid")
            item_ids.add(pair[0])

    for profile_id in h09_core_verification_data.MODE4_PROFILE_IDS:
        profile = h09_core_verification_data.get_mode4_profile(profile_id)
        if type(profile) is not dict or type(profile.get("tasks")) is not dict:
            raise RuntimeError("core-timed-grants-config-mode4-profile-invalid")
        for task in profile["tasks"].values():
            if type(task) is not dict or type(task.get("items")) is not list:
                raise RuntimeError("core-timed-grants-config-mode4-task-invalid")
            for reward in task["items"]:
                if (type(reward) is not dict or set(reward) != {"id", "num"}
                        or type(reward["id"]) is not int or reward["id"] <= 0
                        or type(reward["num"]) is not int or reward["num"] <= 0):
                    raise RuntimeError("core-timed-grants-config-mode4-item-invalid")
                item_ids.add(reward["id"])

    return frozenset(item_ids)


CORE_REWARD_ITEM_IDS = _configured_core_reward_item_ids()
if CORE_REWARD_ITEM_IDS != _EXPECTED_CORE_REWARD_ITEM_IDS:
    raise RuntimeError("core-timed-grants-config-item-closure-mismatch")

TIMED_DURATION_DAYS = MappingProxyType({
    2200008: 56,
    2200009: 56,
    2200010: 56,
    2200116: 28,
    2200117: 28,
    2200118: 28,
    2946: 56,
    2947: 56,
    2948: 56,
    2951: 28,
    2952: 28,
    2953: 28,
})
_TIMED_ITEM_TYPES = MappingProxyType({
    **{item_id: 11 for item_id in (
        2200008, 2200009, 2200010, 2200116, 2200117, 2200118,
    )},
    **{item_id: 12 for item_id in (2946, 2947, 2948, 2951, 2952, 2953)},
})
_PROFILE_FIELDS = MappingProxyType({11: "icon_list", 12: "icon_frame_list"})

_POLICY_DESCRIPTOR = {
    "base_expiry": "max(now,active_old_expiry)",
    "duration_days": {str(item_id): days
                       for item_id, days in TIMED_DURATION_DAYS.items()},
    "duration_seconds": "days*86400*num",
    "expiry_field": "lasted_time",
    "expiry_representation": "absolute_uint32_unix_seconds",
    "fresh_or_expired_base": "now",
    "max_expiry": _UINT32_MAX,
    "notification": {
        "command": 17023,
        "message": "p17_pb.sc_17023",
        "num": 1,
        "time_valid": "absolute_deadline",
    },
    "obtain_time_on_renewal": "now",
    "overflow": "reject_without_publishing_outputs",
    "permanent": "lasted_time_zero_is_idempotent_and_silent",
    "profile_item_routes": {
        str(item_id): _PROFILE_FIELDS[item_type]
        for item_id, item_type in _TIMED_ITEM_TYPES.items()
    },
    "profile_fields": {str(item_type): field
                        for item_type, field in _PROFILE_FIELDS.items()},
    "renewal_policy": "local-core-timed-profile-v1",
    "time_source": "caller_supplied_timestamp",
}
_POLICY_CANONICAL = json.dumps(
    _POLICY_DESCRIPTOR, ensure_ascii=True, separators=(",", ":"), sort_keys=True,
)
POLICY_SHA256 = sha256(_POLICY_CANONICAL.encode("ascii")).hexdigest()


def _fail(code: str) -> None:
    raise ValueError("core-timed-grants-" + code)


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value > 0 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _timestamp(value: object) -> int:
    if not _uint(value, positive=True):
        _fail("timestamp-invalid")
    return value


def _validated_core_rewards(rewards: object) -> tuple[list[dict], Counter[int]]:
    if type(rewards) is not list or len(rewards) > _MAX_ROWS:
        _fail("reward-list-invalid")

    parsed: list[dict] = []
    timed_totals: Counter[int] = Counter()
    for row in rewards:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or not _uint(row.get("id"), positive=True)
                or not _uint(row.get("num"), positive=True)):
            _fail("reward-row-invalid")
        item_id = row["id"]
        if item_id not in CORE_REWARD_ITEM_IDS:
            _fail("item-outside-core-reward-closure")
        rule = h08_item_grants.ITEM_RULES.get(item_id)
        if type(rule) is not dict:
            _fail("item-rule-unavailable")
        expected_type = _TIMED_ITEM_TYPES.get(item_id)
        if expected_type is not None:
            if rule.get("type") != expected_type:
                _fail("timed-item-rule-mismatch")
            timed_totals[item_id] += row["num"]
        elif rule.get("type") in (11, 12):
            _fail("unexpected-profile-item-in-core-closure")
        parsed.append({"id": item_id, "num": row["num"]})

    return parsed, timed_totals


def _merge_timed_notifications(
    notifications: list[tuple[int, str, dict]], items: list[dict],
) -> list[tuple[int, str, dict]]:
    result = deepcopy(notifications)
    if not items:
        return result

    for index, note in enumerate(result):
        if (type(note) is tuple and len(note) == 3
                and note[0] == 17023 and note[1] == "p17_pb.sc_17023"):
            payload = note[2]
            if type(payload) is not dict:
                _fail("notification-payload-invalid")
            normal_items = payload.setdefault("normal_items", [])
            if type(normal_items) is not list:
                _fail("notification-items-invalid")
            normal_items.extend(items)
            result[index] = (note[0], note[1], payload)
            return result

    result.append((17023, "p17_pb.sc_17023", {"normal_items": items}))
    return result


def grant_rewards(
    own: object, values: object, rewards: object, timestamp: object,
) -> h08_item_grants.GrantResult:
    """Route a configured Core reward list through canonical local providers.

    Limited portrait and frame entries use the existing 32009 ownership lists
    with an absolute Unix expiry. The renewal behavior is an explicit local
    compatibility policy, not a claim about live upstream grant semantics.
    """
    if type(own) is not dict or type(values) is not dict:
        _fail("state-invalid")
    now = _timestamp(timestamp)
    parsed, timed_totals = _validated_core_rewards(rewards)
    timed_ids = TIMED_DURATION_DAYS.keys()
    generic_rewards = [row for row in parsed if row["id"] not in timed_ids]

    generic_result = h08_item_grants.grant_rewards(
        own, values, generic_rewards, now,
    )
    if not timed_totals:
        return generic_result

    profile_source = generic_result.provider_updates.get(32009, values.get(32009))
    if type(profile_source) is not dict:
        _fail("profile-provider-unavailable")
    profile = deepcopy(profile_source)
    parsed_profile_rows = {
        field: h08_item_grants._profile_rows(
            profile, field, "lasted_item_info", now,
        )
        for field in _PROFILE_FIELDS.values()
        if field in profile
    }
    notices: list[dict] = []

    for item_type, field in _PROFILE_FIELDS.items():
        group = [item_id for item_id in sorted(timed_totals)
                 if _TIMED_ITEM_TYPES[item_id] == item_type]
        if not group:
            continue
        rows, by_id = parsed_profile_rows.get(field) or h08_item_grants._profile_rows(
            profile, field, "lasted_item_info", now,
        )
        for item_id in group:
            existing = by_id.get(item_id)
            if existing is not None and existing["lasted_time"] == 0:
                continue

            old_expiry = 0 if existing is None else existing["lasted_time"]
            base = max(now, old_expiry)
            duration = TIMED_DURATION_DAYS[item_id] * 86400 * timed_totals[item_id]
            deadline = base + duration
            if deadline > _UINT32_MAX:
                _fail("expiry-overflow")

            if existing is None:
                row = {"id": item_id, "lasted_time": deadline, "obtain_time": now}
                rows.append(row)
                by_id[item_id] = row
            else:
                existing["lasted_time"] = deadline
                existing["obtain_time"] = now
            notices.append({"id": item_id, "num": 1, "time_valid": deadline})

    notices.sort(key=lambda row: row["id"])
    updates = deepcopy(generic_result.provider_updates)
    if profile != profile_source:
        updates[32009] = profile
    notifications = _merge_timed_notifications(generic_result.notifications, notices)
    return h08_item_grants.GrantResult(
        own=generic_result.own,
        provider_updates=updates,
        wallet_rewards=generic_result.wallet_rewards,
        wallet_sources=generic_result.wallet_sources,
        notifications=notifications,
    )


__all__ = [
    "CORE_REWARD_ITEM_IDS",
    "POLICY_SHA256",
    "TIMED_DURATION_DAYS",
    "grant_rewards",
]
