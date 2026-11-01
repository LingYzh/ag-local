"""Pinned reward data for the current seven-day sign-in and account snapshot.

The table was recovered from the 5.3.1/307/321 client configuration. It maps
ActivityCumulativeSignCfg config_list entries 30001 through 30007 to the
corresponding SignCfg rewards. The monthly card value is an official own-account
observation, not a universal value inferred from static configuration.
"""
from __future__ import annotations

from types import MappingProxyType


SEVEN_DAY_ACTIVITY_ID = 4400101
# ActivityCumulativeSignCfg[4400101].repeated = 1. The protocol count is
# cumulative; only the reward lookup wraps to its seven configured entries.
SEVEN_DAY_REPEATED = True
SEVEN_DAY_PERIOD = 7
SIGN_CFG_ASSET_SHA256 = '1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225'
SEVEN_DAY_ACTIVITY_ASSET_SHA256 = '1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313'
CURRENT_BUNDLE_SHA256 = 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019'
OFFICIAL_REWARD_CAPTURE_SHA256 = 'b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da'
# Current own-account observation only; not a universal monthly-card entitlement.
MONTHLY_CARD_REWARD = (1, 90)

__all__ = [
    'SEVEN_DAY_ACTIVITY_ID',
    'SIGN_CFG_ASSET_SHA256',
    'SEVEN_DAY_ACTIVITY_ASSET_SHA256',
    'CURRENT_BUNDLE_SHA256',
    'OFFICIAL_REWARD_CAPTURE_SHA256',
    'MONTHLY_CARD_REWARD',
    'reward_for_seven_day',
    'reward_for_cumulative_sign',
    'SEVEN_DAY_REPEATED',
    'SEVEN_DAY_PERIOD',
    'supported_reward_ids',
]

_SEVEN_DAY_REWARDS = MappingProxyType({
    1: (38, 20),       # SignCfg 30001
    2: (20003, 20),    # SignCfg 30002
    3: (24, 80),       # SignCfg 30003
    4: (38, 20),       # SignCfg 30004
    5: (20003, 30),    # SignCfg 30005
    6: (24, 100),      # SignCfg 30006
    7: (32, 2000),     # SignCfg 30007
})


def reward_for_seven_day(activity_id: int, ordinal: int) -> tuple[int, int]:
    """Return the configured reward for one day of the supported activity.

    Raises ValueError for unsupported activities, invalid ordinals, or days
    outside the seven-day table.
    """
    if type(activity_id) is not int or activity_id != SEVEN_DAY_ACTIVITY_ID:
        raise ValueError('activity_id must be 4400101')
    if type(ordinal) is not int or not 1 <= ordinal <= 7:
        raise ValueError('ordinal must be an integer from 1 through 7')
    return _SEVEN_DAY_REWARDS[ordinal]


def supported_reward_ids() -> set[int]:
    """Return a new set of IDs used by packaged or observed reward values."""
    return {
        reward_id for reward_id, _ in _SEVEN_DAY_REWARDS.values()
    } | {MONTHLY_CARD_REWARD[0]}


def reward_for_cumulative_sign(activity_id: int, count: int) -> tuple[int, int]:
    """Resolve a cumulative claim count using the pinned repeat policy."""
    if type(count) is not int or not 1 <= count <= 0xFFFFFFFF:
        raise ValueError('count must be a positive uint32')
    ordinal = (count - 1) % SEVEN_DAY_PERIOD + 1 if SEVEN_DAY_REPEATED else count
    return reward_for_seven_day(activity_id, ordinal)
