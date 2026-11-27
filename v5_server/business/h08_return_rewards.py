"""Personal comeback window, observed login days, sign-in and resource retrieval."""
from collections import Counter
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json

from . import h08_return_rewards_rules as rules
from .h09_actual_login import logical_day

PROVIDER_COMMAND = 62011
# The PC return screen indexes ReturnRecommendCfg by the version on the wire.
# Version 12 recommends Kadas. Existing return transactions keep their 3001 system ID.
RECOMMEND_VERSION = 12
REPLAY_KEY = 'h08_return_rewards'
LOGIN = 'return_login'
SIGN = 'return_sign_claim'
RETRIEVE = 'return_resource_retrieve'
CREDIT = 'return_task_credit'
ADMIT = 'return_task_adopt'
CLOSE_POPUP = 'return_popup_close'
TASK = rules.RETURN_RETRIEVE_TASK[0]
# Versioned ADMIT intents materialize only recommendation tasks missing from
# the account's native task state. Historical ADMIT intents still target TASK.
RECOMMEND_TASKS = frozenset((60545, 60546, 60547, 60548))
from .h09_draw_regression_tasks import TASK_IDS as DRAW_REGRESSION_TASKS
POINT_ITEM = 35
NEED = rules.RETRIEVE_EXTRA_TASK['need']
TRANSACTION_KINDS = frozenset((LOGIN, SIGN, RETRIEVE, CREDIT, ADMIT, CLOSE_POPUP))
RPC_SPECS = {
    62012: (SIGN, 'p62_pb.cs_62012', 'p62_pb.sc_62013', {'index'}, set()),
    62016: (RETRIEVE, 'p62_pb.cs_62016', 'p62_pb.sc_62017', set(), set()),
    62020: (CLOSE_POPUP, 'p62_pb.cs_62020', 'p62_pb.sc_62021', set(), set()),
}
NO_TASK_EFFECT = True
NOTIFY_PROVIDER = False
NOTIFY_HERO = False
DAY = 86400
DURATION = rules.TRIGGER_TIME_DAYS[2] * DAY
RULES_DOCUMENT = {'config': rules.RULES_SHA256, 'trigger': '14 logical days since previous authenticated login',
    'recommendation': {'client_version': RECOMMEND_VERSION, 'tasks': sorted(RECOMMEND_TASKS),
                       'admit_version': 2, 'period': 'personal return window', 'claim': 'permanent'},
    'draw_regression_tasks': {'tasks': sorted(DRAW_REGRESSION_TASKS), 'admit_version': 3,
        'period': 'same personal return window; one reward per task and window'},
    'period': '30 days from returning login; use native 62011 for imported activity',
    'sign': 'one new eligibility per actual login day up to seven; native wire index and config ID in state',
    'retrieve': 'one initial retrieval and one further retrieval after submitting window task 60401; grant both PC tier lists together',
    'task': 'after opening, count actual task reward item 35 into assignment 60401 up to 500, with window expiry; task submission requires initial attempt spent',
    'popup': 'newly opened windows show once; a native 62020 dismisses the picture for this window',
    'receipts': 'window end and sign index or pre-decrement retrieval count'}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _uint(value, low=0):
    return type(value) is int and low <= value <= 0xffffffff


def _recognized(row):
    return type(row) is dict and row.get('return_vs_id') == rules.RETURN_VS_ID


def _active(row, now):
    if not _recognized(row) or not _uint(now, 1):
        return False
    end = row.get('end_timestamps')
    return _uint(end, 1) and end - DURATION <= now < end


def _credited(row):
    received = row.get('received_sign_list', [])
    remaining = row.get('receive_sign_index', 0)
    if (type(received) is not list or len(received) > len(rules.SIGN_IDS)
            or any(i not in rules.SIGN_IDS for i in received) or len(set(received)) != len(received)
            or not _uint(remaining) or remaining > len(rules.SIGN_IDS) - len(received)):
        raise ValueError('return-sign-state-invalid')
    return received, remaining


def needs_recommend_task_admit(row, now, end):
    """Admit missing tasks or reopen an expired, unclaimed prior-window row."""
    if row is None:
        return True
    return (row['complete_flag'] == 0 and 0 < row['expired_timestamp'] <= now
            and row['expired_timestamp'] < end)


def _items(kind, target, level):
    if kind == SIGN:
        rows = [rules.SIGN_REWARDS[rules.SIGN_IDS[target - 1]]]
    else:
        tier = rules.retrieve_level(level)
        if tier is None:
            raise ValueError('return-level-invalid')
        config = rules.RETRIEVE_ROWS[tier]
        rows = config['dundun_supply'] + config['challenge_supply']
    sums = Counter()
    for ident, count in rows:
        sums[ident] += count
    return [{'id': i, 'num': n} for i, n in sorted(sums.items())]


def _tx(kind, target, now, request, items):
    return {'kind': kind, 'target_id': target, 'timestamp': now, 'items': items, 'request': request}


def login_intent(row, previous, now, *, show_picture=True):
    if previous is None:
        return None
    today = logical_day(now)
    gap = (date.fromisoformat(today) - date.fromisoformat(previous)).days
    if gap <= 0:
        return None
    if _active(row, now):
        received, remaining = _credited(row)
        if len(received) + remaining == len(rules.SIGN_IDS):
            return None
        action = 'observe'
    elif gap >= rules.TRIGGER_TIME_DAYS[0] and now <= 0xffffffff - DURATION:
        # Preserve a newer or unidentified captured entitlement until its own end.
        if row and row.get('end_timestamps', 0) > now:
            return None
        action = 'open'
    else:
        return None
    request = {'action': action, 'previous_day': previous}
    if action == 'open' and show_picture:
        request['show_picture'] = True
    return _tx(LOGIN, rules.RETURN_VS_ID, now, request, [])


def claim(command, request, now, row):
    if not _active(row, now) or type(request) is not dict:
        return None
    if command == 62020 and not request:
        return _tx(CLOSE_POPUP, rules.RETURN_VS_ID, now, {'window_end': row['end_timestamps']}, [])
    if command == 62012 and set(request) == {'index'}:
        target = request['index']
        received, remaining = _credited(row)
        if (not _uint(target, 1) or remaining < 1 or target > len(received) + remaining
                or rules.SIGN_IDS[target - 1] in received):
            return None
        kind = SIGN
    elif command == 62016 and not request and _uint(row.get('find_time'), 1):
        target = rules.RETURN_VS_ID
        kind = RETRIEVE
    else:
        return None
    evidence = {'window_end': row['end_timestamps']}
    if kind == RETRIEVE:
        evidence['remaining'] = row['find_time']
    return _tx(kind, target, now, evidence, _items(kind, target, row['return_level']))


def make_transaction_for_plan(command, request, now, plan, settings):
    from .h07_account_snapshot import role_wallet_inputs
    balances, sources = role_wallet_inputs(plan, now, settings)
    projected = {}
    plan._role_projection(now, settings, balances, sources, provider_overlays=projected,
                          provider_commands={PROVIDER_COMMAND})
    row = projected.get(PROVIDER_COMMAND)
    if row is None:
        row = next((r['values'] for r in plan._provider_records if r['command'] == PROVIDER_COMMAND), None)
    tx = claim(command, request, now, row)
    runtime = getattr(plan, '_sqlite_runtime', None)
    if tx and tx['kind'] == RETRIEVE and runtime is not None:
        from .h09_receipts import canonical_key
        if runtime.store.receipt(canonical_key([CREDIT, row['end_timestamps'], TASK])) is not None:
            tx['request']['credit_task'] = TASK
    return tx


def allowed_targets(values):
    return {LOGIN: {rules.RETURN_VS_ID}, SIGN: set(range(1, 8)), RETRIEVE: {rules.RETURN_VS_ID},
            CREDIT: {TASK}, ADMIT: {TASK} | RECOMMEND_TASKS | DRAW_REGRESSION_TASKS,
            CLOSE_POPUP: {rules.RETURN_VS_ID}}


def validate_intent(tx):
    if (type(tx) is not dict or set(tx) != {'kind','target_id','timestamp','request','items'}
            or tx['kind'] not in TRANSACTION_KINDS or not _uint(tx['timestamp'], 1)
            or not _uint(tx['target_id'], 1) or type(tx['request']) is not dict or type(tx['items']) is not list):
        raise ValueError('return-intent-invalid')
    kind, target, req = tx['kind'], tx['target_id'], tx['request']
    if kind == LOGIN:
        if (target != rules.RETURN_VS_ID or tx['items'] or set(req) not in (
                {'action','previous_day'}, {'action','previous_day','show_picture'})
                or 'show_picture' in req and (req['show_picture'] is not True or req['action'] != 'open')
                or req['action'] not in ('open','observe') or type(req['previous_day']) is not str
                or date.fromisoformat(req['previous_day']).isoformat() != req['previous_day']):
            raise ValueError('return-login-intent-invalid')
        return
    if not _uint(req.get('window_end'), 1):
        raise ValueError('return-window-invalid')
    if kind == CLOSE_POPUP:
        if set(req) != {'window_end'} or target != rules.RETURN_VS_ID or tx['items']:
            raise ValueError('return-popup-invalid')
        return
    if kind in (ADMIT, CREDIT):
        legacy_admit = kind == ADMIT and target == TASK and set(req) == {'window_end', 'preserve_source'}
        recommend_admit = (kind == ADMIT and target in RECOMMEND_TASKS
                           and set(req) == {'window_end', 'version'}
                           and type(req['version']) is int and req['version'] == 2)
        draw_regression_admit = (kind == ADMIT and target in DRAW_REGRESSION_TASKS
                           and set(req) == {'window_end', 'version', 'progress', 'preserve_source'}
                           and type(req['version']) is int and req['version'] == 3
                           and type(req['progress']) is int and 0 <= req['progress'] <= 0xffffffff
                           and type(req['preserve_source']) is bool)
        credit = kind == CREDIT and target == TASK and set(req) == {'window_end'}
        if (not (legacy_admit or recommend_admit or draw_regression_admit or credit) or tx['items']
                or legacy_admit and type(req['preserve_source']) is not bool):
            raise ValueError('return-credit-invalid')
        return
    if kind == SIGN:
        if set(req) != {'window_end'} or target > 7 or tx['items'] != _items(SIGN, target, 1):
            raise ValueError('return-sign-intent-invalid')
    elif (set(req) not in ({'window_end','remaining'}, {'window_end','remaining','credit_task'})
          or ('credit_task' in req and req['credit_task'] != TASK) or not _uint(req['remaining'], 1)
          or target != rules.RETURN_VS_ID or not any(
              tx['items'] == _items(RETRIEVE, target, level) for level in rules.PC_LEVEL_TIERS)):
        raise ValueError('return-retrieve-intent-invalid')


def failure_response(command, request, result):
    if command == 62020:
        return {'result': result}
    return {'result': result, 'item_list': []}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND

    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND))
        self._observed_day = None
        self._response = None

    def preview(self, tx, own, values, *, shared=False):
        validate_intent(tx)
        row, now = self._provider, tx['timestamp']
        trial = deepcopy(self)
        if tx['kind'] == LOGIN:
            req = tx['request']
            if (self._observed_day == logical_day(now)
                    or tx != login_intent(row, req['previous_day'], now, show_picture=req.get('show_picture', False))):
                raise ValueError('return-login-observation-invalid')
            if req['action'] == 'open':
                level = values.get(12009, {}).get('user_level')
                if not _uint(level, 1):
                    raise ValueError('return-account-level-missing')
                trial._provider = dict(end_timestamps=now + DURATION, return_vs_id=rules.RETURN_VS_ID,
                    return_level=level, mul_times=0, receive_sign_index=1, received_sign_list=[],
                    left_day=rules.TRIGGER_TIME_DAYS[2], find_time=1, open_draw_sign=False,
                    pic_sign=req.get('show_picture', False))
            else:
                trial._provider['receive_sign_index'] += 1
            trial._observed_day = logical_day(now)
            trial._response = None
            return trial, own, {}, {}
        if tx['kind'] in (ADMIT, CREDIT, CLOSE_POPUP):
            if not _active(row, now) or row['end_timestamps'] != tx['request']['window_end']:
                raise ValueError('return-window-unavailable')
            if tx['kind'] == ADMIT:
                return trial, own, {}, {}
            if tx['kind'] == CLOSE_POPUP:
                trial._provider['pic_sign'] = False
                trial._response = {'result': 0}
                return trial, own, {}, {}
            if row.get('find_time') != 0:
                raise ValueError('return-credit-unavailable')
            trial._provider['find_time'] = 1
            trial._response = None
            return trial, own, {}, {}
        cmd, body = (62012, {'index': tx['target_id']}) if tx['kind'] == SIGN else (62016, {})
        expected = claim(cmd, body, now, row)
        if expected and 'credit_task' in tx['request']:
            expected['request']['credit_task'] = TASK
        if expected != tx:
            raise ValueError('return-reward-ineligible')
        if tx['kind'] == SIGN:
            trial._provider.setdefault('received_sign_list', []).append(rules.SIGN_IDS[tx['target_id'] - 1])
            trial._provider['receive_sign_index'] -= 1
        else:
            trial._provider['find_time'] -= 1
        from .h08_item_grants import grant_rewards
        grant = grant_rewards(own, values, tx['items'], now)
        if grant.provider_updates or grant.own != own:
            raise ValueError('return-reward-unexpected-owner')
        trial._response = {'result': 0, 'item_list': deepcopy(tx['items'])}
        return trial, own, {}, grant.wallet_rewards

    def apply(self, tx, own, values, balances, sources):
        trial, _, _, rewards = self.preview(tx, own, values)
        if rewards:
            from .h08_configured_shop import _apply_wallet_delta
            from .h08_item_grants import wallet_provider
            new, owners = _apply_wallet_delta(balances, sources, {}, rewards,
                                             {i: wallet_provider(i) for i in rewards}, values)
            balances.clear()
            balances.update(new)
            sources.clear()
            sources.update(owners)
        self._provider = trial._provider
        self._observed_day = trial._observed_day
        self._response = trial._response
        return deepcopy(tx['items'])

    def render_into(self, values):
        if self._provider is not None:
            values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    replay_into = render_into


def login_provider(row, now):
    if not _active(row, now):
        return None
    return dict(row, return_vs_id=RECOMMEND_VERSION,
                left_day=(row['end_timestamps'] - now + DAY - 1) // DAY)


def render_recommendation_tasks(tasks, earlier_batches, last_batch, now):
    owned = {ident: tasks[ident] for ident in sorted(RECOMMEND_TASKS) if ident in tasks}
    if not owned:
        return
    visible = {ident: row for ident, row in owned.items()
               if now is None or not row['expired_timestamp'] or now < row['expired_timestamp']}
    # Keep each captured task in its first packet. Only new tasks go in the last one.
    for batch in (*earlier_batches, last_batch):
        merged = []
        for row in batch:
            ident = row['id']
            if ident not in owned:
                merged.append(row)
            elif ident in visible:
                merged.append(dict(visible.pop(ident)))
        batch[:] = merged
    last_batch.extend(dict(row) for row in visible.values())


def observe_task(tasks, tx):
    now = tx['timestamp']
    if tx['kind'] == ADMIT:
        end = tx['request']['window_end']
        if not end - DURATION <= now < end:
            raise ValueError('return-task-window-invalid')
        if tx['request'].get('version') == 2:
            target = tx['target_id']
            if target not in RECOMMEND_TASKS:
                raise ValueError('return-task-admit-invalid')
            row = tasks.get(target)
            # Claimed rows, permanent source rows, and still-live prior windows
            # are authoritative. Only an expired unclaimed window may reopen.
            if needs_recommend_task_admit(row, now, end):
                tasks[target] = dict(id=target, progress=0, complete_flag=0,
                                     expired_timestamp=end)
            return
        if tx['request'].get('version') == 3:
            from .h09_draw_regression_tasks import admitted_row
            target = tx['target_id']
            if target not in DRAW_REGRESSION_TASKS:
                raise ValueError('draw-regression-admit-invalid')
            tasks[target] = admitted_row(
                target, tasks.get(target), tx['request']['progress'],
                tx['request']['preserve_source'], now, end,
            )
            return
        row = tasks.get(TASK)
        if row and row['expired_timestamp'] == 0 and tx['request']['preserve_source']:
            tasks[TASK] = dict(row, expired_timestamp=end)
        elif not row or row['expired_timestamp'] < end:
            tasks[TASK] = dict(id=TASK, progress=0, complete_flag=0, expired_timestamp=end)
    elif tx['kind'] == CREDIT:
        row = tasks.get(TASK)
        if (not row or row['complete_flag'] != 0 or row['progress'] < NEED
                or now >= row['expired_timestamp'] or tx['request']['window_end'] != row['expired_timestamp']):
            raise ValueError('return-task-ineligible')
        tasks[TASK] = dict(row, complete_flag=1)


def observe_points(tasks, rewards, now):
    row = tasks.get(TASK)
    if (row and not row['complete_flag'] and row['progress'] < NEED
            and row['expired_timestamp'] - DURATION <= now < row['expired_timestamp']):
        gain = sum(item['num'] for item in rewards if item['id'] == POINT_ITEM)
        if gain:
            tasks[TASK] = dict(row, progress=min(NEED, row['progress'] + gain))


def submit_task(connection, frame, plan, now, settings, row):
    from .h07_account_snapshot import InitializationError, role_wallet_inputs
    from .h07_task_rewards import _task_rejection_reply, _encode_task_success
    if (not row or row['progress'] < NEED
            or not row['expired_timestamp'] - DURATION <= now < row['expired_timestamp']):
        return _task_rejection_reply(connection, frame)
    command = frame.command + 1
    params = dict(response_values={'result': 0, 'reward_list': []})
    if not row['complete_flag']:
        tx = _tx(CREDIT, TASK, now, {'window_end':row['expired_timestamp']}, [])
        trial = deepcopy(settings)
        trial['role_transactions'].append(tx)
        initial, sources = role_wallet_inputs(plan, now, settings)
        projected = {}
        try:
            plan._role_projection(now, trial, initial, sources, provider_overlays=projected,
                                  provider_commands={PROVIDER_COMMAND})
        except (ValueError, InitializationError):
            return _task_rejection_reply(connection, frame)
        params['notifications'] = [(62011, 'p62_pb.sc_62011', login_provider(projected[62011], now)),
            (28007, 'p28_pb.sc_28007', {'progress_list':[dict(row, complete_flag=1)]})]
        params['setting'] = ('role_transaction', (tx, settings['revision']))
    return _encode_task_success(connection, frame, command, f'p28_pb.sc_{command}',
                                'return_task_submitted', **params)
