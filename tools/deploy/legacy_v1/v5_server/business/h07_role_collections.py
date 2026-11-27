"""Role-story CG view and reward transactions, bounded by current client rules."""
from __future__ import annotations

from copy import deepcopy

from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
from v5_server.business import h07_role_stories as rules


def picture_rules():
    return {**rules.PICTURE_RULES, **rules.SUPER_PICTURE_RULES}


def allowed_picture_targets(own):
    owned = {row["hero_base_info"]["id"] for row in own.get("hero_info_list", [])
             if row.get("unlock") == 1}
    archives = {row["archive_id"] for row in own.get("archives", [])}
    allowed_archives = {aid for aid, forms in ARCHIVE_HERO_IDS.items()
                        if aid in archives and owned.intersection(forms)}
    result = set()
    for picture, (story, _rewards) in picture_rules().items():
        table = rules.STORY_RULES if story in rules.STORY_RULES else rules.SUPER_STORY_PICTURES
        if table[story][0] in allowed_archives:
            result.add(picture)
    return result


def initial_picture_state(values):
    provider = values.get(52001, {})
    rows = provider.get("inbetweening_info", [])
    if type(rows) is not list or len(rows) > 4096:
        raise ValueError("role-picture-state-invalid")
    result = {}
    for row in rows:
        if (type(row) is not dict or set(row) != {"id", "is_receive", "is_view"} or
                type(row["id"]) is not int or not 1 <= row["id"] <= 0xFFFFFFFF or
                row["id"] in result or type(row["is_receive"]) is not int or
                row["is_receive"] not in (0, 1) or type(row["is_view"]) is not int or
                row["is_view"] not in (0, 1)):
            raise ValueError("role-picture-state-invalid")
        result[row["id"]] = deepcopy(row)
    return result


def apply_picture_transaction(transaction, pictures, balances, sources):
    target, kind = transaction["target_id"], transaction["kind"]
    if transaction["items"] != [] or target not in picture_rules() or target not in pictures:
        raise ValueError("role-picture-not-unlocked")
    row = pictures[target]
    if kind == "picture_view":
        if row["is_view"]:
            raise ValueError("role-picture-duplicate-view")
        row["is_view"] = 1
        return []
    if kind != "picture_reward" or row["is_receive"]:
        raise ValueError("role-picture-duplicate-reward")
    rewards = [{"id": item_id, "num": amount} for item_id, amount in picture_rules()[target][1]]
    for reward in rewards:
        item_id, amount = reward["id"], reward["num"]
        if item_id not in balances or sources.get(item_id) not in (15009, 17009):
            raise ValueError("role-picture-inventory-unavailable")
        if balances[item_id] > 0xFFFFFFFF - amount:
            raise ValueError("role-picture-inventory-overflow")
        balances[item_id] += amount
    row["is_receive"] = 1
    return rewards


def render_picture_overlay(values, settings):
    pictures = initial_picture_state(values)
    transactions = settings.get("role_transactions", [])
    if type(transactions).__module__ == "v5_server.business.h09_history":
        from copy import deepcopy
        from v5_server.business.h09_history import HistoryView
        from v5_server.business.h09_runtime_state import lookup_runtime
        if not isinstance(transactions, HistoryView):
            raise ValueError("role-picture-history-invalid")
        runtime = lookup_runtime(transactions)
        if runtime is None:
            raise ValueError("role-picture-history-invalid")
        pictures = deepcopy(runtime.role_state["pictures"])
        transactions = transactions.iter_pending()
    for transaction in transactions:
        kind = transaction["kind"]
        if kind not in ("picture_view", "picture_reward"):
            continue
        target = transaction["target_id"]
        if target not in pictures:
            raise ValueError("role-picture-not-unlocked")
        pictures[target]["is_view" if kind == "picture_view" else "is_receive"] = 1
    if 52001 in values:
        values[52001]["inbetweening_info"] = [pictures[key] for key in sorted(pictures)]


def handle_collection_rpc(connection, frame):
    from v5_server.business.h07_account_snapshot import InitializationError
    if frame.command not in (52004, 52014) or not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    plan = connection._plan
    view = frame.command == 52014
    request = connection._decode_owned_rpc(
        frame, f"p52_pb.cs_{frame.command}", "role-picture-payload-invalid",
        {"id", "type"} if view else {"id_list"},
    )
    if view and request["type"] != rules.ILLUSTRATION:
        connection._reject(frame.command, "role-picture-type-not-supported")
    targets = [request["id"]] if view else request["id_list"]
    if (type(targets) is not list or not 1 <= len(targets) <= 128 or
            any(type(target) is not int or not 1 <= target <= 0xFFFFFFFF for target in targets) or
            len(targets) != len(set(targets))):
        connection._reject(frame.command, "role-picture-targets-invalid")
    settings = plan._settings_store.snapshot()
    now = plan._now()
    values = {item[0]: value for item, value in zip(plan._items, plan._provider_values(now), strict=True)}
    pictures = initial_picture_state(values)
    allowed = allowed_picture_targets(values[14009])
    if not set(targets).issubset(allowed & set(pictures)):
        connection._reject(frame.command, "role-picture-not-unlocked")
    flag = "is_view" if view else "is_receive"
    fresh = [target for target in targets if not pictures[target][flag]]
    kind = "picture_view" if view else "picture_reward"
    transactions = [{"kind": kind, "target_id": target, "items": [], "timestamp": now}
                    for target in fresh]
    notifications, rewards = [], []
    if transactions:
        candidate = deepcopy(settings)
        candidate["role_transactions"].extend(transactions)
        try:
            _day, _days, initial, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
            _own, before, _sources, _rewards = plan._role_projection(now, settings, initial, sources)
            _own, after, _sources, row_rewards = plan._role_projection(now, candidate, initial, sources)
        except (ValueError, InitializationError) as error:
            connection._reject(frame.command, str(error))
        changed = sorted(item_id for item_id in after if after[item_id] != before.get(item_id, 0))
        if changed:
            notifications.append((17023, "p17_pb.sc_17023", {
                "normal_items": [{"id": item_id, "num": after[item_id]} for item_id in changed],
            }))
        rewards = [reward for row in row_rewards[-len(transactions):] for reward in row]
    return connection._encode_owned_rpc_reply(
        frame, frame.command + 1, f"p52_pb.sc_{frame.command + 1}",
        "local_role_picture_viewed" if view else "local_role_picture_reward_claimed",
        response_values={"result": 0} if view else {"result": 0, "item_list": rewards},
        notifications=notifications,
        setting=("role_transactions", (transactions, settings["revision"])) if transactions else None,
    )
