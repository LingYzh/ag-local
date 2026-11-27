"""Role transaction projector for phase-one PvE auto chess."""

from copy import deepcopy
from hashlib import sha256
import json

from . import h09_autochess_progress as progress
from . import h09_autochess_session as session
from .h08_item_grants import wallet_provider

PROVIDER_COMMAND = 89201
REPLAY_KEY = (PROVIDER_COMMAND, "autochess-pve-v1")
ACTIVITY = 3740601
KIND = "autochess_pve_v1"
TRANSACTION_KINDS = frozenset((KIND,))
RPC_SPECS = {}
NO_TASK_EFFECT = False
RENDER_LAST = True
EXTRA_PROVIDER_COMMANDS = ()
DEPENDENCY_PROVIDER_COMMANDS = (15009, 28001, 11001)
MUTATIONS = frozenset(
    (89102, 89104, 89108, 89116, 89118, 89120, 89122, 89126, 89128, 89130, 89144)
)
QUERIES = frozenset((89138, 89142, 89146, 89148))
RULES_DOCUMENT = {
    "version": 1,
    "activity": ACTIVITY,
    "provider": PROVIDER_COMMAND,
    "bundle": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
    "combat": "c5611eaa539023228b1114d683d729b68892d6a4c0d54a7dd6a2dc226d59cba9",
    "mutations": sorted(MUTATIONS),
    "reward_provider": 15009,
}
RULES_SHA256 = sha256(
    json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":")).encode("ascii")
).hexdigest()


def allowed_targets(values):
    return {KIND: {ACTIVITY}}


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
        raise progress.AutoChessError("autochess-intent-invalid")
    event = tx["request"]
    if (
        type(event) is not dict
        or set(event) != {"command", "body", "sequence", "user_id"}
        or type(event["command"]) is not int
        or event["command"] not in MUTATIONS
        or type(event["body"]) is not dict
        or any(
            type(event[k]) is not int or not 0 < event[k] < 2**64
            for k in ("sequence", "user_id")
        )
    ):
        raise progress.AutoChessError("autochess-event-invalid")


validate_transaction = validate_intent


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    REPLAY_KEY = REPLAY_KEY
    RENDER_LAST = True

    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND, {}))
        progress.cleared(self._provider)
        self._run = None
        self._sequence = 0
        self._uid_floor = 0
        self._user_id = None
        self._first = None

    def simulate(self, command, body, *, sequence, user_id, now):
        if sequence != self._sequence + 1 or self._user_id not in (None, user_id):
            raise progress.AutoChessError("autochess-stale-or-foreign-intent")
        return session.execute(
            self._provider,
            self._run,
            command,
            body,
            sequence=sequence,
            user_id=user_id,
            now=now,
            uid_floor=self._uid_floor,
        )

    def apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        event = tx["request"]
        answer = self.simulate(
            event["command"],
            event["body"],
            sequence=event["sequence"],
            user_id=event["user_id"],
            now=tx["timestamp"],
        )
        changes = {}
        for item, amount in answer.items:
            owner = wallet_provider(item)
            balance = balances.get(item, 0)
            if (
                item != 80
                or owner != 15009
                or sources.get(item, owner) != owner
                or type(balance) is not int
                or not 0 <= balance <= 0xFFFFFFFF - amount
            ):
                raise progress.AutoChessError("autochess-invalid-stage-credit")
            changes[item] = balance + amount
        balances.update(changes)
        sources.update(dict.fromkeys(changes, 15009))
        self._run = answer.run
        self._provider = answer.provider
        self._first = answer.first
        self._sequence = event["sequence"]
        self._user_id = event["user_id"]
        self._uid_floor = max(self._uid_floor, (answer.run or {}).get("last_uid", 0))
        return [dict(id=i, num=n) for i, n in answer.items]

    def private_response_dto(self):
        return {
            "provider": deepcopy(self._provider),
            "run": deepcopy(self._run),
            "first": self._first,
            "sequence": self._sequence,
            "uid_floor": self._uid_floor,
            "user_id": self._user_id,
        }

    def render_into(self, values):
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values):
        values[PROVIDER_COMMAND] = self._provider
        return values
