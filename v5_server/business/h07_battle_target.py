"""Persist the configured engraving target; battle rewards remain separate."""
from copy import deepcopy
from hashlib import sha256
import json

PROVIDER_COMMAND = 43001
TRANSACTION_KINDS = frozenset({"battle_equip_target"})
RESULT_ONLY_RESPONSE = True
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
# EquipSuitCfg.stage_up_list == 1, as filtered by SuitSelectView (321).
SUITS = tuple(i for i in range(8, 83) if i not in (18, 20, 44))
FRESH_STAGE_BASE = 30001
RULES_SHA256 = sha256(json.dumps({"format": 1, "suits": SUITS,
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019"},
    sort_keys=True).encode("ascii")).hexdigest()
RPC_SPECS = {43004: ("battle_equip_target", "p43_pb.cs_43004", "p43_pb.sc_43005",
                      {"equip_suit_id"}, set())}


def allowed_targets(values):
    return {"battle_equip_target": set(SUITS)}


def validate_intent(transaction):
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") != "battle_equip_target"
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] not in SUITS
            or type(transaction.get("timestamp")) is not int
            or not 0 <= transaction["timestamp"] <= 0xFFFFFFFF
            or transaction.get("items") != []
            or type(transaction.get("request")) is not dict
            or set(transaction["request"]) != {"equip_suit_id"}
            or type(transaction["request"]["equip_suit_id"]) is not int
            or transaction["request"]["equip_suit_id"] != transaction["target_id"]):
        raise ValueError("battle-equip-target-intent-invalid")


def make_transaction(command, request, now):
    if command != 43004 or type(request) is not dict:
        return None
    tx = {"kind": "battle_equip_target", "target_id": request.get("equip_suit_id"),
          "items": [], "timestamp": now, "request": deepcopy(request)}
    try:
        validate_intent(tx)
    except ValueError:
        return None
    return tx


class Projector:
    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND))

    def preview(self, transaction, own, values, *, shared=False):
        validate_intent(transaction)
        provider = self._provider
        if (type(provider) is not dict
                or not {"stage_base_id", "equip_suit_id", "next_refresh_time"}.issubset(provider)):
            raise ValueError("battle-equip-target-provider-invalid")
        trial = Projector({PROVIDER_COMMAND: provider})
        trial._provider["equip_suit_id"] = transaction["target_id"]
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction, own, values, balances, sources):
        trial, _own, _costs, _refunds = self.preview(transaction, own, values, shared=True)
        self._provider = trial._provider
        return []

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values


def current_provider(provider, now):
    """Advance the deadline without changing the rotation or guarantees."""
    result = deepcopy(provider)
    deadline = result.get("next_refresh_time") if type(result) is dict else None
    if type(deadline) is not int or not 0 < deadline <= 0xFFFFFFFF:
        raise ValueError("battle-equip-target-clock-invalid")
    if deadline <= now:
        result["next_refresh_time"] = deadline + ((now - deadline) // 86400 + 1) * 86400
    return result


def fresh_provider(deadline):
    return {
        "stage_base_id": FRESH_STAGE_BASE,
        "equip_suit_id": SUITS[0],
        "next_refresh_time": deadline,
        "insure_list": [{"difficulty": difficulty, "insure_times": 0}
                        for difficulty in range(1, 6)],
    }


def handle_query(connection, frame):
    if frame.command != 43002 or not getattr(connection._plan, "_role_transactions_enabled", False):
        return None
    connection._decode_owned_rpc(frame, "p43_pb.cs_43002", "battle-target-query-invalid", set())
    plan = connection._plan
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h07_gear_rpc import _seed_values
    try:
        now, settings = plan._now(), plan._settings_store.snapshot()
        _, _, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
        overlays = {}
        plan._role_projection(now, settings, balances, sources, provider_overlays=overlays,
                              provider_commands={PROVIDER_COMMAND})
        seed = _seed_values(plan).get(PROVIDER_COMMAND)
        provider = current_provider(overlays.get(PROVIDER_COMMAND, seed), now)
    except (ValueError, InitializationError):
        return connection._encode_owned_rpc_reply(frame, 43003, "p43_pb.sc_43003",
            "battle_target_unavailable", response_values={"result": 2})
    return connection._encode_owned_rpc_reply(frame, 43003, "p43_pb.sc_43003",
        "battle_target_read", response_values={"result": 0},
        notifications=[(43001, "p43_pb.sc_43001", provider)])
