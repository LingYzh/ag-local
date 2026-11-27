"""Pure bridge from one version-3 newbie reward row to existing grant rules.

This module owns no newbie provider state, claim qualification, receipts, wallet
namespace, persistence, clocks, or UID allocation. Callers supply externally
reserved servant UIDs when a configured reward creates servant instances.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from v5_server.business import h08_item_grants
from v5_server.business import h09_newbie_v3_data as data


_UINT32_MAX = 0xFFFFFFFF
_HERO_ITEM_IDS = frozenset(data.SIGN_HERO_ITEM_IDS)


def _fail(code: str) -> None:
    raise ValueError(f"newbie-v3-grant-{code}")


def _configured_reward_rows() -> list[list[dict[str, int]]]:
    """Return each complete native sign, level, and point reward row."""
    rows = [data.get_sign_reward(slot) for slot in data.SIGN_SLOT_NUMBERS]
    rows.extend(data.get_level_reward(level) for level in data.LEVEL_TIERS)
    rows.extend(data.get_progress_reward(tier) for tier in data.PROGRESS_TIER_IDS)
    return rows


def _reward_signature(rewards: object) -> tuple[tuple[int, int], ...] | None:
    if type(rewards) is not list or not rewards:
        return None
    signature: list[tuple[int, int]] = []
    for row in rewards:
        if (type(row) is not dict or set(row) != {"id", "num"}
                or type(row.get("id")) is not int or row["id"] <= 0
                or row["id"] > _UINT32_MAX
                or type(row.get("num")) is not int or row["num"] <= 0
                or row["num"] > _UINT32_MAX):
            return None
        signature.append((row["id"], row["num"]))
    return tuple(signature)


def _normalize_rewards(rewards: object) -> list[dict[str, int]]:
    """Require a flat list exactly matching one complete configured row."""
    signature = _reward_signature(rewards)
    if signature is None:
        _fail("reward-list-invalid")
    configured = {
        _reward_signature(row)
        for row in _configured_reward_rows()
    }
    if signature not in configured:
        _fail("reward-not-configured")
    return deepcopy(rewards)


def _is_raw_hero(rewards: list[dict[str, int]]) -> bool:
    return len(rewards) == 1 and rewards[0]["id"] in _HERO_ITEM_IDS


def _owned_hero_unlocked(own: dict[str, Any], hero_id: int) -> bool:
    heroes = own.get("hero_info_list")
    if type(heroes) is not list:
        _fail("hero-list-invalid")
    matches = [
        row for row in heroes
        if type(row) is dict and type(row.get("hero_base_info")) is dict
        and row["hero_base_info"].get("id") == hero_id
    ]
    if len(matches) > 1:
        _fail("hero-duplicate-ownership-row")
    if not matches:
        return False
    unlock = matches[0].get("unlock")
    if type(unlock) is not int or unlock not in (0, 1):
        _fail("hero-unlock-invalid")
    return unlock == 1


def _hero_result(grant: Any, reward_list: list[dict[str, int]],
                 notifications: list[tuple[int, str, dict]]) -> dict[str, Any]:
    return {
        "own": grant.own,
        "provider_updates": deepcopy(grant.provider_updates),
        "wallet_rewards": deepcopy(grant.wallet_rewards),
        "notifications": deepcopy(notifications),
        "reward_list": deepcopy(reward_list),
    }


def _grant_hero(own: dict, values: dict, rewards: list[dict[str, int]],
                timestamp: int, servant_uids: tuple[int, ...] | list[int]) -> dict[str, Any]:
    hero_id = rewards[0]["id"]
    # first_hero_acquisition has no UID parameter. Validate its zero-servant
    # case and the supplied server timestamp through the original grant router.
    h08_item_grants.grant_rewards(
        own, values, [], timestamp, servant_uids=servant_uids,
    )

    if _owned_hero_unlocked(own, hero_id):
        from v5_server.business.h07_hero_fragment_exchange import HERO_FRAGMENT_RULES

        rule = HERO_FRAGMENT_RULES.get(hero_id)
        if type(rule) is not tuple or len(rule) < 3 or type(rule[2]) is not int:
            _fail("hero-fragment-rule-unavailable")
        fragments = [{"id": rule[2], "num": 18}]
        grant = h08_item_grants.grant_rewards(own, values, fragments, timestamp)
        return _hero_result(grant, fragments, grant.notifications)

    from v5_server.business.h08_hero_choice import first_hero_acquisition

    grant = first_hero_acquisition(own, values, hero_id, timestamp)
    hero = next(
        row for row in grant.own["hero_info_list"]
        if row["hero_base_info"]["id"] == hero_id
    )
    notifications = deepcopy(grant.notifications)
    # Preserve the sign projector's existing live hero and configured-item
    # notifications in addition to first_hero_acquisition's portrait grant.
    notifications.append((14007, "p14_pb.sc_14007", {"hero": deepcopy(hero)}))
    notifications.append((
        17023,
        "p17_pb.sc_17023",
        {"normal_items": [{"id": hero_id, "num": 1}]},
    ))
    return _hero_result(grant, rewards, notifications)


def grant_claim(own: dict, values: dict, rewards: object, timestamp: int,
                *, servant_uids: tuple[int, ...] | list[int] = ()) -> dict[str, Any]:
    """Grant one exact v3 sign, level, or point configuration reward row.

    ``rewards`` is one flat raw reward list, such as
    ``[{"id": 11084, "num": 12}]``. A raw sign hero reward is converted
    according to current ownership; all other rows use ``grant_rewards`` once.
    ``servant_uids`` are supplied by the caller and validated by original grant
    logic; this helper does not reserve or invent IDs.
    """
    if type(own) is not dict or type(values) is not dict:
        _fail("state-invalid")
    clean_rewards = _normalize_rewards(rewards)

    if _is_raw_hero(clean_rewards):
        return _grant_hero(own, values, clean_rewards, timestamp, servant_uids)

    grant = h08_item_grants.grant_rewards(
        own, values, clean_rewards, timestamp, servant_uids=servant_uids,
    )
    return {
        "own": grant.own,
        "provider_updates": deepcopy(grant.provider_updates),
        "wallet_rewards": deepcopy(grant.wallet_rewards),
        "notifications": deepcopy(grant.notifications),
        "reward_list": deepcopy(clean_rewards),
    }


__all__ = ["grant_claim"]
