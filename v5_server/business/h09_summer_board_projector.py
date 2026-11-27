"""Transactional owner of SummerBoard map state, using fixed-client request bodies."""

from copy import deepcopy
from . import (
    h09_summer_board_board as board,
    h09_summer_board_session as session,
    h09_summer_board_points as points,
)
from .h08_item_grants import wallet_provider

ACTIVITY = 283011
KIND = "summer_board_v1"
PROVIDER_COMMAND = 85035
REPLAY_KEY = (PROVIDER_COMMAND, KIND)
TRANSACTION_KINDS = frozenset({KIND})
RPC_SPECS = {}
NO_TASK_EFFECT = False
RENDER_LAST = True
EXTRA_PROVIDER_COMMANDS = ()
DEPENDENCY_PROVIDER_COMMANDS = (28001, 51001, 60107, 60201, 15009, 17009)
RULES_DOCUMENT = {
    "activity": ACTIVITY,
    "commands": session.COMMANDS,
    "client": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "maps": "f48b4be01b1d910ebc7a1b8c67f90d33a6a95c9c589ab0242897f838911fa0a1",
}
RULES_DOCUMENT.update(
    version=1,
    contract_sha256="3744258a56e0046d88f46103477165dfba93738dcde177f8195a8ac1d3f27e46",
    map_projection_sha256="d647ee5edfeeb8ead3b46adb36e2904ec686755cb5968f9f4ca3b2b4de522dbb",
    point_activity=280004,
    point_currency=54065,
    tiers=points.TIERS,
    battle_commands=(54030, 54032),
)
from hashlib import sha256
import json

RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True).encode()).hexdigest()
FIELDS = {
    85000: ("chapter_id",),
    85010: ("next_pos",),
    85012: (),
    85014: (),
    85016: ("prop_id", "params"),
    85018: ("prop_id", "chance_id"),
    85020: ("chance_id",),
    85022: ("chance_id", "result", "score"),
    85024: ("prop_id", "replace_prop_id"),
    85026: ("task_id",),
    85028: (),
    85036: ("prop_id",),
    85038: (),
}


def allowed_targets(values):
    return {KIND: {ACTIVITY}}


FIELDS[60054] = ("point_reward_id_list",)
BATTLE_FIELDS = ("run_id", "token", "chance_id", "battle_id")
INTERNAL = {54030: BATTLE_FIELDS, 54032: (*BATTLE_FIELDS, "outcome")}


def validate_intent(tx):
    if (
        type(tx) is not dict
        or set(tx) != {"kind", "target_id", "items", "timestamp", "request"}
        or tx["kind"] != KIND
        or tx["target_id"] != ACTIVITY
        or tx["items"] != []
        or type(tx["timestamp"]) is not int
        or not 0 < tx["timestamp"] <= 0xFFFFFFFF
    ):
        raise ValueError("summer-board-intent-invalid")
    ev = tx["request"]
    if (
        type(ev) is not dict
        or set(ev) != {"command", "body", "sequence", "user_id"}
        or type(ev["command"]) is not int
        or ev["command"] not in (*FIELDS, *INTERNAL)
        or type(ev["body"]) is not dict
        or any(
            type(ev[k]) is not int or not 0 < ev[k] < 2**64
            for k in ("user_id", "sequence")
        )
    ):
        raise ValueError("summer-board-event-invalid")
    fields = set((INTERNAL if ev["command"] in INTERNAL else FIELDS)[ev["command"]])
    body = ev["body"]
    if not fields - {"params"} <= body.keys() <= fields:
        raise ValueError("summer-board-fields-invalid")
    for k, v in body.items():
        if k in ("run_id", "token"):
            valid = (
                type(v) is str and len(v) == 32 and set(v) <= set("0123456789abcdef")
            )
        elif k == "battle_id":
            valid = type(v) is int and 0 < v < 2**52
        elif k == "outcome":
            valid = type(v) is int and v in (1, 2, 3)
        elif k == "point_reward_id_list":
            valid = (
                type(v) is list
                and 0 < len(v) <= len(points.TIERS)
                and all(type(i) is int and i in points.TIERS for i in v)
                and len(set(v)) == len(v)
            )
        elif k == "next_pos":
            valid = board._position(v) and set(v) == {"x", "z"}
        elif k == "params":
            valid = (
                isinstance(v, list) and len(v) <= 8 and all(board._uint(n) for n in v)
            )
        else:
            valid = board._uint(v)
        if not valid:
            raise ValueError("summer-board-value-invalid")


validate_transaction = validate_intent


def captured_claims(records):
    claims = set()
    found = False
    for rec in records:
        provider = rec["values"]
        if rec["command"] == 60107:
            ids = provider.get("reward_info_list", [])
        elif rec["command"] == 60201 and provider.get("activity_id") == 280004:
            ids = provider.get("reward_list", [])
        else:
            continue
        found = True
        if type(ids) is not list or not all(type(i) is int and i > 0 for i in ids):
            raise ValueError("summer-board-invalid-captured-receipts")
        claims.update(i for i in ids if i in points.TIERS)
    return sorted(claims) if found else None


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = True

    def __init__(self, values):
        self._state = session.initial()
        self._user_id = None
        existing = values.get(60107, {}).get("reward_info_list", [])
        legacy = values.get(60201, {})
        previous = (
            legacy.get("reward_list", []) if legacy.get("activity_id") == 280004 else []
        )
        self._claimed = sorted((set(existing) | set(previous)) & points.TIERS.keys())
        captured = values.get(-85035)
        self._point_history = (
            captured is not None
            or values.get(0) == {"fresh_policy_version": 10}
            or 60107 in values
        )
        self._claimed = sorted(set(self._claimed) | set(captured or []))
        history = {
            r["id"]: r["data"] for r in values.get(51001, {}).get("data_list", [])
        }
        self._state["completed"] = sorted(
            {
                chapter
                for ident, rule in board.CFG["conditions"].items()
                if history.get(int(ident)) == 1
                for chapter in rule["params"]
            }
        )

    def history_overlay(self, prior):
        rows = {r["id"]: r for r in prior.get("data_list", [])}
        for ident, rule in board.CFG["conditions"].items():
            if all(chapter in self._state["completed"] for chapter in rule["params"]):
                rows[int(ident)] = dict(id=int(ident), data=1)
        return dict(prior, data_list=list(rows.values()))

    def simulate(self, event):
        if (
            self._user_id not in (None, event["user_id"])
            or event["sequence"] != self._state["sequence"] + 1
        ):
            raise ValueError("summer-board-stale-or-foreign")
        if event["command"] in INTERNAL:
            new = deepcopy(self._state)
            active, body = new["active"], event["body"]
            if (
                active is None
                or active["run_id"] != body["run_id"]
                or active["map"].get("nested_token") != body["token"]
            ):
                raise ValueError("summer-board-stale-encounter")
            m = active["map"]
            chance = board.player(m)["chance"]
            spec = board.CFG["nested"].get(str(chance["chance_id"]))
            if (
                not spec
                or not spec["type"]
                or not chance["is_unlock"]
                or chance["chance_id"] != body["chance_id"]
            ):
                raise ValueError("summer-board-invalid-encounter")
            if event["command"] == 54030:
                if m.get("nested_bid") == body["battle_id"]:
                    raise ValueError("summer-board-repeated-ticket")
                m["nested_bid"] = body["battle_id"]
                m.pop("nested_result", None)
            else:
                if m.get("nested_bid") != body["battle_id"] or "nested_result" in m:
                    raise ValueError("summer-board-stale-ticket")
                m["nested_result"] = dict(
                    bid=body["battle_id"], win=body["outcome"] == 1
                )
            new["sequence"] += 1
            return new, []
        return session.transition(
            self._state, event["command"], event["body"], str(event["user_id"])
        )

    def apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        ev = tx["request"]
        if ev["command"] == 60054:
            if (
                self._user_id not in (None, ev["user_id"])
                or ev["sequence"] != self._state["sequence"] + 1
            ):
                raise ValueError("summer-board-stale-or-foreign")
            ids = ev["body"]["point_reward_id_list"]
            score = balances.get(54065, 0)
            if not self._point_history or any(
                i in self._claimed or score < points.TIERS[i][0] for i in ids
            ):
                raise ValueError("summer-board-point-not-claimable")
            from collections import Counter

            total = Counter()
            for ident in ids:
                for item, count in points.TIERS[ident][1]:
                    total[item] += count
            for item, count in total.items():
                provider = wallet_provider(item)
                current = balances.get(item, 0)
                if (
                    provider not in (15009, 17009)
                    or sources.get(item, provider) != provider
                    or type(current) is not int
                    or not 0
                    <= current
                    <= (0x7FFFFFFF if provider == 15009 else 0xFFFFFFFF) - count
                ):
                    raise ValueError("summer-board-wallet-invalid")
            for item, count in total.items():
                balances[item] = balances.get(item, 0) + count
                sources[item] = wallet_provider(item)
            self._state["sequence"] += 1
            self._user_id = ev["user_id"]
            self._claimed = sorted(set(self._claimed) | set(ids))
            return [dict(id=item, num=count) for item, count in total.items()]
        new, _ = self.simulate(tx["request"])
        if new["sequence"] != tx["request"]["sequence"]:
            raise ValueError("summer-board-read-only-transition")
        self._state = new
        self._user_id = tx["request"]["user_id"]
        return []

    def private_response_dto(self):
        return deepcopy(self._state)

    def render_into(self, values):
        active = self._state["active"]
        values[PROVIDER_COMMAND] = dict(
            chapter_id=active["chapter_id"] if active else 0
        )
        return values

    replay_into = render_into
