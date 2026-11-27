"""Native activity and initialization adapters for Cultivate Hero."""
from copy import deepcopy
from . import h09_cultivate_hero as mode


def available(plan):
    return (getattr(plan, "_sqlite_runtime", None) is not None
            and getattr(plan, "_role_transactions_enabled", False) is True)


def is_v13(plan):
    from .h07_account_snapshot import FRESH_POLICY_V13, configured_fresh_policy
    return configured_fresh_policy(plan._seed) is FRESH_POLICY_V13


def activity_overlay(plan, provider, now, *, target_sqlite=False):
    fresh_v13 = is_v13(plan)
    supported_sqlite = available(plan) or target_sqlite
    if not fresh_v13 and not supported_sqlite:
        return deepcopy(provider)
    return mode.activity_overlay(provider, fresh_v13=fresh_v13,
                                 supported_sqlite=supported_sqlite, now=now)


def login_notification(plan, now, *, projected=None, target_sqlite=False):
    if (not getattr(plan, "_role_transactions_enabled", False)
            or not (is_v13(plan) or available(plan) or target_sqlite)):
        return None
    from .h07_gear_rpc import _seed_values
    if projected is None:
        projected = plan._provider_values(now)
    # Account overlays target the last provider for each command in captured logins.
    values = {item[0]: value for item, value in zip(plan._items, projected, strict=True)
              if item[0] in (11001, 14009)}
    own = values.get(14009, {})
    activity = activity_overlay(plan, values.get(11001, {}), now,
                                target_sqlite=target_sqlite)
    if mode.ACTIVITY_ID not in mode.visible_activity_ids(activity, now):
        return None
    runtime = getattr(plan, "_sqlite_runtime", None)
    projector = (runtime.role_state.get("gear_projectors", {}).get(mode.REPLAY_KEY)
                if runtime is not None else None)
    if projector is None:
        projector = mode.Projector(_seed_values(plan))
    payload = projector.login_payload(own, activity, now)
    return 64077, "p64_pb.sc_64077", payload


def daily_point_provider(projector):
    point = getattr(projector, "point1", None)
    if type(point) is not dict or point.get("activity_pt_id") != 1:
        return {"activity_pt_id": 1, "active_point": 0}
    return {"activity_pt_id": 1, "active_point": point.get("active_point", 0)}
