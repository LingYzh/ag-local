"""Local compatibility for the month-card expiry-tip acknowledgement (34116)."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json

from v5_server.network.framing import server_window_end


PROVIDER_COMMAND = 34101
TRANSACTION_KINDS = frozenset({
    "month_card_expiry_tip_clear", "big_month_card_daily", "big_month_card_purchase",
})
DEPENDENCY_PROVIDER_COMMANDS = ()
EXTRA_PROVIDER_COMMANDS = ()
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
RESULT_ONLY_RESPONSE = True

_UINT32_MAX = 0xFFFFFFFF
_TARGET = 1
BIG_POOL = {1: (40103, 3), 2: (40203, 3), 3: (40803, 4),
            4: (40701, 1), 5: (40504, 5), 6: (40603, 2)}
BIG_MILESTONES = {
    2: {201: (1, 38, 10), 202: (7, 1, 200), 203: (14, 19, 10), 204: (21, 1, 300)},
    1: {101: (1, 1, 200), 102: (7, 38, 10), 103: (14, 1, 300), 104: (21, 19, 10)},
}

RPC_SPECS = {
    34116: ("month_card_expiry_tip_clear", "p34_pb.cs_34116",
            "p34_pb.sc_34117", set(), set()),
}

RULES_DOCUMENT = {
    "format": 1,
    "scope": "34116 clears expiry tip; 34110 claims one daily reward under an actually active card.",
    "provider_command": PROVIDER_COMMAND,
    "big_daily_local_policy": "APC503 six equal-choice entries, each at most five per 30-day card; one real eligible claim per UTC+8 05:00 day; fixed 100 item1 and reached configured milestones, no missed-day grants",
    "provider_field": "is_expire_tip",
    "34114_purchase": {
        "request": "empty p34_pb.cs_34114; result-only p34_pb.sc_34115",
        "price": {"item_id": 32, "amount": 900},
        "pc_wallet_priority": [32, 31],
        "cycle": "one purchase per active 31-day logical-card window; a later purchase resets daily progress",
        "commit": "wallet debit and 34101 entitlement update share one role_transaction commit",
        "receipt": "local role_transaction is the durable purchase record; no reward receipt is emitted",
    },
    "qualification": "No client-proven expiry or card-ownership predicate; require only a valid initialized provider and empty request.",
    "effects": {
        "34116": "empty request; successful 34117 result=0; set is_expire_tip=0; already zero is a success no-op",
        "34110": "actual purchase interval, one persisted daily receipt, chosen pool row and milestones committed atomically; no missing-day grants",
        "preservation": "preserve buy_timestamp, is_sign, total_sign_times, template_id and all provider extensions",
        "reward_cost_notification": "none; no item, wallet, task, 34101 provider push, or extra notification",
    },
    "source": {
        "bundle_sha256": "d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019",
        "schema_sha256": "917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0",
        "BigMonthCardAction_sha256": "a6e2676b3a5141eff8e8a5b652c5fd0c829c8bc573c918c1a652651260339d41",
        "BigMonthCardData_sha256": "f784850b520606591790a44faf29fe6c2fbfccf4e0afea14d39c732371e69428",
        "BigMonthCardPage_sha256": "a9fe35e48baaabe97f20a810700ba2cf20bc14de14ac9074d80eca07b9ff23ba",
    },
}
RULES_SHA256 = sha256(json.dumps(
    RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
).encode("ascii")).hexdigest()


def _uint(value: object, *, positive: bool = False) -> bool:
    return (type(value) is int and (value >= 1 if positive else value >= 0)
            and value <= _UINT32_MAX)


def _provider(value: object) -> dict:
    if type(value) is not dict:
        raise ValueError("month-card-tip-provider-invalid")
    provider = deepcopy(value)
    if not _uint(provider.get("is_expire_tip")):
        raise ValueError("month-card-tip-provider-field-invalid")
    return provider


def _card_cycle_end(buy_timestamp: int) -> int:
    from datetime import datetime, timedelta, timezone
    zone = timezone(timedelta(hours=8))
    local = datetime.fromtimestamp(buy_timestamp, zone)
    boundary = local.replace(hour=5, minute=0, second=0, microsecond=0)
    if boundary > local:
        boundary -= timedelta(days=1)
    return int(boundary.timestamp()) + 31 * 86400


def _card_active(provider: dict, now: int) -> bool:
    buy_timestamp = provider.get("buy_timestamp", 0)
    if not _uint(buy_timestamp):
        raise ValueError("month-card-buy-timestamp-invalid")
    return buy_timestamp > 0 and now < _card_cycle_end(buy_timestamp)


def _purchase_costs(values: dict) -> dict[int, int]:
    from v5_server.business.h08_configured_shop import _currency_held
    item_id, amount = 32, 900
    free = min(_currency_held(values, item_id), amount)
    remaining = amount - free
    paid = min(_currency_held(values, 31), remaining)
    if paid != remaining:
        raise ValueError("month-card-wallet-cost-unavailable")
    return {ident: count for ident, count in ((32, free), (31, paid)) if count}


def make_transaction(command: object, request: object, now: object) -> dict | None:
    # This action has no wire target. The seed-aware factory below binds the
    # intent to the initialized provider without inventing an expiry predicate.
    return None


def make_transaction_from_seed(command: object, request: object, now: object,
                               values: object) -> dict | None:
    if (type(command) is int and command == 34114 and type(request) is dict
            and not request and _uint(now, positive=True) and type(values) is dict):
        try:
            provider = _provider(values.get(PROVIDER_COMMAND))
            if _card_active(provider, now):
                return None
            _purchase_costs(values)
        except (ValueError, KeyError, TypeError, OverflowError):
            return None
        transaction = {
            "kind": "big_month_card_purchase",
            "target_id": _TARGET,
            "items": [],
            "timestamp": now,
            "request": {},
        }
        try:
            validate_intent(transaction)
        except ValueError:
            return None
        return transaction
    if (type(command) is not int or command != 34116 or type(request) is not dict
            or request or not _uint(now, positive=True) or type(values) is not dict):
        return None
    try:
        _provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return None
    transaction = {
        "kind": "month_card_expiry_tip_clear",
        "target_id": _TARGET,
        "items": [],
        "timestamp": now,
        "request": {},
    }
    try:
        validate_intent(transaction)
    except ValueError:
        return None
    return transaction


def validate_intent(transaction: object) -> None:
    if (type(transaction) is not dict
            or set(transaction) != {"kind", "target_id", "items", "timestamp", "request"}
            or transaction.get("kind") not in TRANSACTION_KINDS
            or type(transaction.get("target_id")) is not int
            or transaction["target_id"] != _TARGET
            or type(transaction.get("items")) is not list or transaction["items"]
            or not _uint(transaction.get("timestamp"), positive=True)
            or type(transaction.get("request")) is not dict):
        raise ValueError("month-card-tip-intent-invalid")
    request = transaction['request']
    if transaction['kind'] == 'month_card_expiry_tip_clear':
        if request:
            raise ValueError('month-card-tip-intent-invalid')
    elif transaction['kind'] == 'big_month_card_purchase':
        if request:
            raise ValueError('month-card-purchase-intent-invalid')
    elif (set(request) != {'day', 'pool_index'} or request.get('day') != logical_day(transaction['timestamp'])
          or type(request.get('pool_index')) is not int or request['pool_index'] not in BIG_POOL):
        raise ValueError('month-card-daily-intent-invalid')


validate_transaction = validate_intent


def allowed_targets(values: object) -> dict[str, set[int]]:
    if type(values) is not dict:
        return {kind: set() for kind in TRANSACTION_KINDS}
    try:
        _provider(values.get(PROVIDER_COMMAND))
    except ValueError:
        return {kind: set() for kind in TRANSACTION_KINDS}
    return {kind: {_TARGET} for kind in TRANSACTION_KINDS}


def logical_day(timestamp):
    from v5_server.business.h09_actual_login import logical_day as observed_day
    return observed_day(timestamp)


def _legacy_claim_day(provider, values):
    if type(provider) is not dict or provider.get('is_sign') != 1:
        return None
    clock = values.get(10503, {}) if type(values) is dict else {}
    timestamp = clock.get('timestamp') if type(clock) is dict else None
    return logical_day(timestamp) if _uint(timestamp, positive=True) else '9999-12-31'


def eligible_pool(provider, now, last_day):
    p = _provider(provider)
    buy = p.get('buy_timestamp')
    if not _uint(buy, positive=True) or not _uint(now, positive=True) or now < buy:
        raise ValueError('month-card-inactive')
    if now >= _card_cycle_end(buy):
        raise ValueError('month-card-expired')
    day = logical_day(now)
    if last_day is not None and (type(last_day) is not str or day <= last_day):
        raise ValueError('month-card-already-claimed')
    total, template = p.get('total_sign_times'), p.get('template_id')
    records, claimed = p.get('daily_record', []), p.get('total_sign_receive_list', [])
    if (type(total) is not int or not 0 <= total < 30 or template not in BIG_MILESTONES
            or type(records) is not list or type(claimed) is not list
            or any(type(r) is not dict or set(r) != {'index', 'times'}
                   or type(r['index']) is not int or r['index'] not in BIG_POOL
                   or type(r['times']) is not int or not 0 <= r['times'] <= 5 for r in records)
            or len({r['index'] for r in records}) != len(records)
            or any(type(x) is not int or x not in BIG_MILESTONES[template] for x in claimed)
            or len(set(claimed)) != len(claimed)):
        raise ValueError('month-card-state-invalid')
    counts = {r['index']: r['times'] for r in records}
    available = [index for index in BIG_POOL if counts.get(index, 0) < 5]
    if not available:
        raise ValueError('month-card-pool-exhausted')
    return p, day, counts, available


def validate_response(command: object, request: object, response: object) -> bool:
    return (type(command) is int and command == 34116 and type(request) is dict and not request
            and type(response) is dict and set(response) == {"result"}
            and type(response["result"]) is int and response["result"] == 0)


def failure_response(command: object, request: object, result: object) -> dict[str, int]:
    code = result if _uint(result, positive=True) else 2
    return {"result": code}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values: object):
        source = values.get(PROVIDER_COMMAND) if type(values) is dict else None
        self._provider = deepcopy(source) if type(source) is dict else None
        self._last_claim_day = _legacy_claim_day(source, values)

    def private_response_dto(self):
        return {'provider': deepcopy(self._provider), 'last_claim_day': getattr(self, '_last_claim_day', None),
                'response': deepcopy(getattr(self, '_response', None))}

    def preview(self, transaction: object, own: object, values: object,
                *, shared: bool = False) -> tuple["Projector", dict, dict, dict]:
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            raise ValueError("month-card-tip-context-invalid")
        source = self._provider if self._provider is not None else values.get(PROVIDER_COMMAND)
        candidate = _provider(source)
        if transaction['kind'] == 'big_month_card_purchase':
            if _card_active(candidate, transaction['timestamp']):
                raise ValueError('month-card-already-purchased')
            costs = _purchase_costs(values)
            template = candidate.get('template_id')
            if template not in BIG_MILESTONES:
                template = 2
            candidate.update(
                buy_timestamp=transaction['timestamp'],
                is_expire_tip=0,
                is_sign=0,
                total_sign_times=0,
                total_sign_receive_list=[],
                daily_record=[],
                template_id=template,
            )
            trial = deepcopy(self)
            trial._provider = candidate
            trial._last_claim_day = None
            trial._grant_sources = {}
            trial._response = {'result': 0}
            return trial, own if shared else deepcopy(own), costs, {}
        if transaction['kind'] == 'big_month_card_daily':
            from collections import Counter
            from v5_server.business.h08_item_grants import grant_rewards
            candidate, day, counts, available = eligible_pool(
                candidate, transaction['timestamp'], getattr(self, '_last_claim_day', _legacy_claim_day(candidate, values)))
            index = transaction['request']['pool_index']
            if day != transaction['request']['day'] or index not in available:
                raise ValueError('month-card-pool-selection-invalid')
            counts[index] = counts.get(index, 0) + 1
            total = candidate['total_sign_times'] + 1
            claimed = list(candidate.get('total_sign_receive_list', []))
            item, quantity = BIG_POOL[index]
            aggregate = Counter({item: quantity, 1: 100})
            for ident, (need, reward, amount) in BIG_MILESTONES[candidate['template_id']].items():
                if total >= need and ident not in claimed:
                    claimed.append(ident)
                    aggregate[reward] += amount
            rewards = [{'id': ident, 'num': amount} for ident, amount in sorted(aggregate.items())]
            grant = grant_rewards(own, values, rewards, transaction['timestamp'])
            candidate.update(is_sign=1, total_sign_times=total,
                             total_sign_receive_list=sorted(claimed),
                             daily_record=[{'index': ident, 'times': count}
                                           for ident, count in sorted(counts.items())])
            trial = deepcopy(self)
            trial._provider = candidate
            trial._last_claim_day = day
            trial._grant_sources = grant.wallet_sources
            trial._response = {'result': 0, 'rewards': rewards,
                               'daily_record': deepcopy(candidate['daily_record']), 'is_sign': 1,
                               'total_sign_times': total,
                               'total_sign_receive_list': list(candidate['total_sign_receive_list'])}
            return trial, grant.own, {}, grant.wallet_rewards
        candidate["is_expire_tip"] = 0
        trial = deepcopy(self)
        trial._provider = candidate
        trial._response = {"result": 0}
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction: object, own: object, values: object,
              balances: object, sources: object) -> list[dict]:
        if (type(balances) is not dict or type(sources) is not dict
                or balances is sources or set(balances) != set(sources)):
            raise ValueError("month-card-tip-wallet-invalid")
        trial, _own, costs, wallet_rewards = self.preview(
            transaction, own, values, shared=True,
        )
        if transaction['kind'] in {'big_month_card_daily', 'big_month_card_purchase'}:
            from v5_server.business.h08_configured_shop import _apply_wallet_delta
            updated, updated_sources = _apply_wallet_delta(
                balances, sources, costs, wallet_rewards, trial._grant_sources, values)
            balances.clear(); balances.update(updated)
            sources.clear(); sources.update(updated_sources)
            if transaction['kind'] == 'big_month_card_daily':
                self._last_claim_day = trial._last_claim_day
                self._grant_sources = trial._grant_sources
            else:
                self._last_claim_day = None
        self._provider = trial._provider
        self._response = trial._response
        return deepcopy(trial._response.get('rewards', []))

    def render_into(self, values: dict) -> dict:
        if type(values) is not dict:
            raise ValueError("month-card-tip-render-invalid")
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def replay_into(self, values: dict) -> dict:
        return self.render_into(values)


def handle_daily_rpc(connection, frame):
    if frame.command == 34114:
        return _handle_purchase_rpc(connection, frame)
    if frame.command != 34110:
        return None
    import sys
    from secrets import SystemRandom
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h06_session import SessionEvent
    from v5_server.business.h07_gear_rpc import _seed_values, projector_key
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.network.codec import CodecError
    connection._decode_owned_rpc(frame, 'p34_pb.cs_34110', 'month-card-daily-payload-invalid', set())
    plan = connection._plan
    if getattr(plan, '_sqlite_runtime', None) is None or getattr(plan, '_settings_store', None) is None:
        return _daily_failure(connection, frame)
    try:
        now = plan._now(); settings = plan._settings_store.snapshot()
        _, _, initial, initial_sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
        overlays, private = {}, {projector_key(sys.modules[__name__]): None}
        _, before, _sources, _ = plan._role_projection(now, settings, initial, initial_sources,
                                                       provider_overlays=overlays, private_projectors=private)
        values = dict(_seed_values(plan)); values.update(overlays)
        dto = private[projector_key(sys.modules[__name__])]
        provider = dto['provider']
        last = dto['last_claim_day']
        if last is None:
            last = _legacy_claim_day(provider, values)
        _, day, _, available = eligible_pool(provider, now, last)
        index = SystemRandom().choice(available)
        tx = {'kind': 'big_month_card_daily', 'target_id': 1, 'items': [], 'timestamp': now,
              'request': {'day': day, 'pool_index': index}}
        candidate = deepcopy(settings); candidate['role_transactions'].append(tx)
        overlays, private = {}, {projector_key(sys.modules[__name__]): None}
        _, after, sources, _ = plan._role_projection(now, candidate, initial, initial_sources,
                                                     provider_overlays=overlays, private_projectors=private)
        dto = private[projector_key(sys.modules[__name__])]
        changed = sorted(ident for ident in set(before) | set(after)
                         if before.get(ident, 0) != after.get(ident, 0))
        inventory = inventory_notification(changed, after, sources, values)
        notes = ([] if inventory is None else [inventory])
        rows = [*notes, (34111, 'p34_pb.sc_34111', dto['response']),
                (34101, 'p34_pb.sc_34101', dto['provider'])]
        start = connection._next_server_index
        if start + len(rows) - 1 > server_window_end(connection._last_ack):
            connection._reject(frame.command, 'server-index-exhausted')
        frames = tuple(connection._server_frame(command, plan._codec.encode(message, payload), start + index,
                       index=frame.index if command == 34111 else 0)
                       for index, (command, message, payload) in enumerate(rows))
        plan._save_setting('role_transaction', tx, settings['revision'])
        connection._last_request_index = frame.index; connection._last_ack = frame.server_index
        connection._highest_server_index = start + len(frames) - 1
        connection._next_server_index = start + len(frames)
        connection._events.append(SessionEvent('initialization', frame.command, 'big_month_card_daily_claimed'))
        return frames
    except InitializationError:
        raise
    except (ValueError, KeyError, TypeError, CodecError):
        return _daily_failure(connection, frame)


def _daily_failure(connection, frame):
    return connection._encode_owned_rpc_reply(frame, 34111, 'p34_pb.sc_34111', 'big_month_card_daily_rejected',
        response_values={'result': 2, 'is_sign': 0, 'total_sign_times': 0,
                         'daily_record': [], 'total_sign_receive_list': [], 'rewards': []})


def _handle_purchase_rpc(connection, frame):
    import sys
    from v5_server.business.h07_account_snapshot import InitializationError
    from v5_server.business.h06_session import SessionEvent
    from v5_server.business.h07_gear_rpc import _seed_values, projector_key
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.network.codec import CodecError
    connection._decode_owned_rpc(frame, 'p34_pb.cs_34114', 'big-month-card-purchase-payload-invalid', set())
    plan = connection._plan
    if getattr(plan, '_sqlite_runtime', None) is None or getattr(plan, '_settings_store', None) is None:
        return _purchase_failure(connection, frame)
    try:
        now = plan._now()
        settings = plan._settings_store.snapshot()
        _, _, initial, initial_sources = plan._daily_sign_snapshot(
            now, settings, include_role_transactions=False,
        )
        key = projector_key(sys.modules[__name__])
        overlays, private = {}, {key: None}
        _, before, _sources, _ = plan._role_projection(
            now, settings, initial, initial_sources,
            provider_overlays=overlays, private_projectors=private,
        )
        values = dict(_seed_values(plan))
        values.update(overlays)
        transaction = make_transaction_from_seed(34114, {}, now, values)
        if transaction is None:
            return _purchase_failure(connection, frame)
        candidate = deepcopy(settings)
        candidate['role_transactions'].append(transaction)
        overlays, private = {}, {key: None}
        _, after, sources, _ = plan._role_projection(
            now, candidate, initial, initial_sources,
            provider_overlays=overlays, private_projectors=private,
        )
        dto = private[key]
        if (type(dto) is not dict or type(dto.get('provider')) is not dict
                or dto.get('response') != {'result': 0}):
            return _purchase_failure(connection, frame)
        changed = sorted(ident for ident in set(before) | set(after)
                         if before.get(ident, 0) != after.get(ident, 0))
        inventory = inventory_notification(changed, after, sources, values)
        rows = ([] if inventory is None else [inventory])
        rows.extend([
            (34101, 'p34_pb.sc_34101', dto['provider']),
            (34115, 'p34_pb.sc_34115', {'result': 0}),
        ])
        start = connection._next_server_index
        if start + len(rows) - 1 > server_window_end(connection._last_ack):
            connection._reject(frame.command, 'server-index-exhausted')
        frames = tuple(connection._server_frame(
            command, plan._codec.encode(message, payload), start + index,
            index=frame.index if command == 34115 else 0,
        ) for index, (command, message, payload) in enumerate(rows))
        plan._save_setting('role_transaction', transaction, settings['revision'])
        connection._last_request_index = frame.index
        connection._last_ack = frame.server_index
        connection._highest_server_index = start + len(frames) - 1
        connection._next_server_index = start + len(frames)
        connection._events.append(SessionEvent('initialization', frame.command,
                                               'big_month_card_purchased'))
        return frames
    except InitializationError:
        raise
    except (ValueError, KeyError, TypeError, CodecError, OverflowError):
        return _purchase_failure(connection, frame)


def _purchase_failure(connection, frame):
    return connection._encode_owned_rpc_reply(
        frame, 34115, 'p34_pb.sc_34115', 'big_month_card_purchase_rejected',
        response_values={'result': 2},
    )


__all__ = [
    "DEPENDENCY_PROVIDER_COMMANDS", "EXTRA_PROVIDER_COMMANDS", "NO_TASK_EFFECT",
    "NOTIFY_HERO", "NOTIFY_PROVIDER", "PROVIDER_COMMAND", "Projector",
    "RESULT_ONLY_RESPONSE", "RULES_DOCUMENT", "RULES_SHA256", "RPC_SPECS",
    "TRANSACTION_KINDS", "allowed_targets", "failure_response",
    "make_transaction", "make_transaction_from_seed", "validate_intent",
    "validate_response", "validate_transaction",
]
