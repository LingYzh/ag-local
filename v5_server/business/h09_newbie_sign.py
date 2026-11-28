"""Fixed version-one newbie sign, bound to real daily claims and ownership."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

PROVIDER_COMMAND = 14009
REPLAY_KEY = (59001, 'newbie_sign')
DEPENDENCY_PROVIDER_COMMANDS = (59001, 32009, 34023, 34031, 15009, 17009)
NOTICE_KIND = "newbie_first_purchase_notice_clear"
NOTICE_FIELDS = {
    59016: ("first_monthly_card_reward", "is_new_tag_role_reward"),
    59018: ("first_monthly_card_reward", "is_new_tag_sign_reward"),
    59020: ("first_recharge_reward", "is_new_recharge_6"),
    59022: ("first_recharge_reward", "is_new_recharge_18"),
    59024: ("first_battlepass_reward", "is_new_battlepass_reward"),
}
NOTICE_PROVIDERS = (59001, 59009, 59011)
EXTRA_PROVIDER_COMMANDS = (*NOTICE_PROVIDERS, 32009)
TRANSACTION_KINDS = frozenset({'newbie_sign_claim','newbie_paid_claim', NOTICE_KIND})
RPC_SPECS = {}
NO_TASK_EFFECT = True
REWARDS = ((1037,1),(5,10),(5,10),(11037,18),(1011,1),(11011,18),(19,10),
           (1019,1),(11019,18),(1027,1),(11027,18),(1080,1),(11080,18),(1038,1),(19,10))
HEROES = frozenset((1037,1011,1019,1027,1080,1038))
RULES_DOCUMENT = {'version':1, 'bundle':'d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
    'noob_version_cfg':'7762a31cfe579f929b81a73661989783a23fadb5e044c6ebc52f53e9474ad6a8',
    'sign_cfg':'1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225',
    'rewards':REWARDS, 'policy':'version 1; one actual claim per UTC+8 05 day; no backfill; duplicate hero to 18 fragments using local W07 policy',
    'paid':'only captured first recharge status 1, or monthly flag plus current valid monthly card, or battlepass status 1 plus current valid paid passport; unsupported subtypes fail closed'}
SIGN_POLICY_SHA256 = sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest()
RULES_DOCUMENT = dict(RULES_DOCUMENT, first_purchase_notice_fields=NOTICE_FIELDS,
                      first_purchase_notice_providers=NOTICE_PROVIDERS)
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest()

def fail(code): raise ValueError('newbie-sign-' + code)
def uint(value, positive=False): return type(value) is int and int(positive) <= value <= 0xffffffff
def day(timestamp):
    if not uint(timestamp, True): fail('time-invalid')
    return (datetime.fromtimestamp(timestamp, timezone(timedelta(hours=8))) - timedelta(hours=5)).date().isoformat()

def validate_intent(tx):
    if (type(tx) is not dict or set(tx) != {'kind','target_id','items','timestamp','request'}
            or tx.get('kind') not in TRANSACTION_KINDS or not uint(tx.get('target_id'), True)
            or tx.get('items') != [] or not uint(tx.get('timestamp'), True) or type(tx.get('request')) is not dict):
        fail('intent-invalid')
    if tx['kind'] == NOTICE_KIND:
        if tx['target_id'] not in NOTICE_FIELDS or tx['request']:
            fail('notice-intent-invalid')
    elif tx['kind'] == 'newbie_sign_claim':
        if tx['target_id'] > len(REWARDS) or tx['request'] != {'day':day(tx['timestamp'])}: fail('intent-invalid')
    elif (tx['target_id'] not in (1,2,3) or tx['request'] != {'type':tx['target_id'],'reward_type':0}
          or type(tx['request'].get('type')) is not int or type(tx['request'].get('reward_type')) is not int):
        fail('intent-invalid')

def validate_transaction(tx): validate_intent(tx)
def allowed_targets(values): return {'newbie_sign_claim':set(range(1,16)), 'newbie_paid_claim':{1,2,3}, NOTICE_KIND:set(NOTICE_FIELDS)}

def _notice_updates(values, command):
    """Clear just this flag in each captured representation of the same entitlement."""
    group, field = NOTICE_FIELDS[command]
    updates = {}
    for key in NOTICE_PROVIDERS:
        provider = values.get(key)
        if provider is None:
            continue
        reward = provider.get('newbie_recharge_reward', {})
        branch = reward.get(group, {})
        if branch.get(field) is True:
            updates[key] = deepcopy(provider)
            updates[key]['newbie_recharge_reward'][group][field] = False
    return updates


class Projector:
    def __init__(self, values):
        self._provider = None
        self._provider_updates = {}
        self._response = {'result':0, 'reward_list':[]}
        self._notifications = []
    def private_response_dto(self):
        return {'response':deepcopy(self._response), 'notifications':deepcopy(self._notifications)}
    def preview(self, tx, own, values, *, shared=False):
        validate_intent(tx)
        if type(own) is not dict or type(own.get('hero_info_list')) is not list or type(values) is not dict:
            fail('state-invalid')
        provider = values.get(59001)
        if tx['kind'] == 'newbie_paid_claim':
            return self._preview_paid(tx, own, values, provider)
        sign = provider.get('newbie_sign') if type(provider) is dict else None
        if (type(sign) is not dict or set(sign) != {'now_sign_times','last_sign_timestamp'}
                or not uint(sign.get('now_sign_times')) or sign['now_sign_times'] >= len(REWARDS)
                or not uint(sign.get('last_sign_timestamp')) or type(provider.get('is_completed')) is not int
                or provider.get('is_completed') not in (0,1)
                or tx['target_id'] != sign['now_sign_times'] + 1):
            fail('not-eligible')
        if sign['last_sign_timestamp'] and day(sign['last_sign_timestamp']) >= day(tx['timestamp']):
            fail('already-signed')
        item, amount = REWARDS[tx['target_id'] - 1]
        result = {'id':item, 'num':amount}; notes = []; updates = {}; candidate = deepcopy(own)
        projected = dict(values); ordinary = []
        if item in HEROES:
            matches = [row for row in candidate['hero_info_list'] if type(row) is dict
                       and type(row.get('hero_base_info')) is dict and row['hero_base_info'].get('id') == item]
            if len(matches) > 1 or (matches and (type(matches[0].get('unlock')) is not int
                                                 or matches[0].get('unlock') not in (0,1))):
                fail('hero-invalid')
            if matches and matches[0].get('unlock') == 1:
                from v5_server.business.h07_hero_fragment_exchange import HERO_FRAGMENT_RULES
                fragment = HERO_FRAGMENT_RULES[item][2]
                ordinary = [{'id':fragment,'num':18}]; result = dict(ordinary[0])
            else:
                from v5_server.business.h08_hero_choice import first_hero_acquisition
                grant = first_hero_acquisition(candidate, projected, item, tx['timestamp'])
                candidate = grant.own; updates.update(grant.provider_updates); projected.update(grant.provider_updates)
                notes.extend(grant.notifications)
                hero = next(row for row in candidate['hero_info_list'] if row['hero_base_info']['id'] == item)
                notes.append((14007,'p14_pb.sc_14007',{'hero':deepcopy(hero)}))
                notes.append((17023,'p17_pb.sc_17023',{'normal_items':[{'id':item,'num':1}]}))
        else:
            ordinary = [{'id':item,'num':amount}]
        refunds = {}
        if ordinary:
            from v5_server.business.h08_item_grants import grant_rewards
            grant = grant_rewards(candidate, projected, ordinary, tx['timestamp'])
            candidate = grant.own; updates.update(grant.provider_updates); notes.extend(grant.notifications)
            refunds = grant.wallet_rewards
        next_provider = deepcopy(provider)
        next_provider['newbie_sign'] = {'now_sign_times':tx['target_id'], 'last_sign_timestamp':tx['timestamp']}
        updates[59001] = next_provider
        trial = deepcopy(self); trial._provider_updates = updates; trial._notifications = notes
        trial._response = {'result':0, 'reward_list':[result]}
        return trial, candidate, {}, refunds
    def _preview_paid(self, tx, own, values, provider):
        from v5_server.business.h08_item_grants import grant_rewards
        recharge = provider.get('newbie_recharge_reward') if type(provider) is dict else None
        if (type(provider) is not dict or type(provider.get('is_completed')) is not int
                or provider['is_completed'] not in (0,1) or type(recharge) is not dict): fail('paid-not-eligible')
        next_provider = deepcopy(provider); state = next_provider['newbie_recharge_reward']; kind = tx['target_id']
        if kind == 1:
            first = state.get('first_recharge_reward')
            if type(first) is not dict or type(first.get('first_gear_recharge_reward')) is not int or first['first_gear_recharge_reward'] != 1:
                fail('paid-not-eligible')
            first['first_gear_recharge_reward'] = 2; first['is_new_recharge_6'] = False
            rewards = [{'id':30202,'num':1}]
        elif kind == 2:
            monthly = state.get('first_monthly_card_reward'); card = values.get(34023)
            if (type(monthly) is not dict or monthly.get('flag') is not True or monthly.get('role_reward_flag') is not False
                    or type(card) is not dict or not uint(card.get('monthly_card_num'),True)
                    or not uint(card.get('monthly_card_timestamp'),True) or card['monthly_card_timestamp'] < tx['timestamp']):
                fail('paid-not-eligible')
            monthly['role_reward_flag'] = True; monthly['is_new_tag_role_reward'] = False
            rewards = [{'id':30204,'num':1}]
        else:
            from v5_server.business.h07_passport import PAID_ENTITLEMENT_LEVEL
            passport = state.get('first_battlepass_reward'); status = values.get(34031)
            if (type(passport) is not dict or type(passport.get('first_battlepass_reward')) is not int
                    or passport['first_battlepass_reward'] != 1 or type(status) is not dict
                    or type(status.get('pay_level')) is not int or status['pay_level'] not in (PAID_ENTITLEMENT_LEVEL, 202)
                    or type(status.get('is_start')) is not int or status['is_start'] != 1
                    or not uint(status.get('start_timestamp'),True) or status['start_timestamp'] > tx['timestamp']
                    or not uint(status.get('end_timestamp'),True) or status['end_timestamp'] < tx['timestamp']):
                fail('paid-not-eligible')
            passport['first_battlepass_reward'] = 2; passport['is_new_battlepass_reward'] = False
            rewards = [{'id':107301,'num':1},{'id':6033,'num':1}]
        grant = grant_rewards(own,values,rewards,tx['timestamp'])
        trial = deepcopy(self); trial._provider_updates = dict(grant.provider_updates)
        trial._provider_updates[59001] = next_provider; trial._notifications = list(grant.notifications)
        before = {row['hero_base_info']['id']:row for row in own['hero_info_list']}
        for hero in grant.own['hero_info_list']:
            if before.get(hero['hero_base_info']['id']) != hero:
                trial._notifications.append((14007,'p14_pb.sc_14007',{'hero':deepcopy(hero)}))
        if 32009 in grant.provider_updates:
            trial._notifications.append((32009,'p32_pb.sc_32009',deepcopy(grant.provider_updates[32009])))
        trial._response = {'result':0,'reward_list':rewards}
        return trial, grant.own, {}, grant.wallet_rewards
    def apply(self, tx, own, values, balances, sources):
        if tx.get('kind') == NOTICE_KIND:
            validate_intent(tx)
            updates = _notice_updates(values, tx['target_id'])
            if not updates:
                fail('notice-already-cleared')
            self._provider_updates = updates
            self._notifications = []
            self._response = {'result': 0, 'reward_list': []}
            return []
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        from v5_server.business.h08_item_grants import wallet_provider
        trial, candidate, costs, refunds = self.preview(tx, own, preview_values_with_balances(values,balances,sources))
        if costs: fail('cost-invalid')
        next_balances, next_sources = dict(balances), dict(sources)
        for item, amount in refunds.items():
            source = wallet_provider(item)
            if source not in (15009,17009) or (item in next_sources and next_sources[item] != source): fail('wallet-source')
            value = next_balances.get(item,0)
            if not uint(value) or value > 0xffffffff - amount: fail('wallet-overflow')
            next_balances[item] = value + amount; next_sources[item] = source
        self.__dict__.update(trial.__dict__); own.clear(); own.update(candidate)
        balances.clear(); balances.update(next_balances); sources.clear(); sources.update(next_sources)
        return deepcopy(self._response['reward_list'])
    def render_into(self, values): return values
    replay_into = render_into

def _dismiss_notice(connection, frame):
    from .h07_gear_rpc import _seed_values
    command = frame.command
    connection._decode_owned_rpc(frame, f'p59_pb.cs_{command}', 'newbie-notice-payload-invalid', set())
    plan = connection._plan
    settings = plan._settings_store.snapshot()
    now = plan._now()
    _, _, balances, sources = plan._daily_sign_snapshot(now, settings, include_role_transactions=False)
    overlays = {}
    plan._role_projection(now, settings, balances, sources, provider_overlays=overlays,
                          provider_commands=set(NOTICE_PROVIDERS))
    seed = _seed_values(plan)
    current = {key: overlays.get(key, seed.get(key)) for key in NOTICE_PROVIDERS}
    setting = None
    if _notice_updates(current, command):
        transaction = {'kind': NOTICE_KIND, 'target_id': command, 'request': {}, 'items': [], 'timestamp': now}
        setting = ('role_transaction', (transaction, settings['revision']))
    return connection._encode_owned_rpc_reply(
        frame, command + 1, f'p59_pb.sc_{command + 1}', 'newbie_first_purchase_notice_read',
        setting=setting, response_values={'result': 0})


def handle_rpc(connection, frame):
    if frame.command in NOTICE_FIELDS and getattr(connection._plan, '_sqlite_runtime', None) is not None:
        return _dismiss_notice(connection, frame)
    if frame.command not in (59002,59006): return None
    request = connection._decode_owned_rpc(frame, f'p59_pb.cs_{frame.command}', 'newbie-sign-payload-invalid',
        set() if frame.command == 59002 else {'type','reward_type'})
    from v5_server.business.h07_initialization import InitializationError
    from v5_server.business.h07_gear_rpc import _seed_values
    from v5_server.business.h07_role_transactions import inventory_notification
    plan = connection._plan
    def reply(result, *, tx=None, revision=None, notes=(), rewards=()):
        return connection._encode_owned_rpc_reply(frame,frame.command+1,f'p59_pb.sc_{frame.command+1}',
            'newbie_sign_claimed' if result == 0 else 'newbie_sign_rejected',
            setting=('role_transaction',(tx,revision)) if tx is not None else None,
            notifications=list(notes), response_values={'result':result,'reward_list':list(rewards)})
    if getattr(plan, '_sqlite_runtime', None) is None: return reply(2)
    try:
        now = plan._now(); settings = plan._settings_store.snapshot()
        _,_,balances,sources = plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
        before_providers = {}
        before_own,before,_,_ = plan._role_projection(now,settings,balances,sources,
            provider_overlays=before_providers,provider_commands={59001,32009,34023,34031,53001})
        seed = _seed_values(plan); provider = before_providers.get(59001,seed.get(59001))
        if frame.command == 59002:
            sign = provider.get('newbie_sign') if type(provider) is dict else None
            if type(sign) is not dict or not uint(sign.get('now_sign_times')): return reply(2)
            tx = {'kind':'newbie_sign_claim','target_id':sign['now_sign_times']+1,'items':[],
                  'timestamp':now,'request':{'day':day(now)}}
        else:
            tx = {'kind':'newbie_paid_claim','target_id':request['type'],'items':[],
                  'timestamp':now,'request':request}
            validate_intent(tx)
        candidate = deepcopy(settings); candidate['role_transactions'].append(tx)
        after_providers = {}; private = {REPLAY_KEY:None}
        after_own,after,after_sources,_ = plan._role_projection(now,candidate,balances,sources,
            provider_overlays=after_providers,provider_commands={59001,32009,34023,34031,53001},private_projectors=private)
        dto = private[REPLAY_KEY]; notes = [tuple(note) for note in dto['notifications']]
        changed = sorted(item for item in set(before)|set(after) if before.get(item,0)!=after.get(item,0))
        if changed: notes.insert(0,inventory_notification(changed,after,after_sources,seed))
        from v5_server.business.h08_achievement import progress_notification
        before_achievement = before_providers.get(53001,seed.get(53001))
        after_achievement = after_providers.get(53001,seed.get(53001))
        note = (progress_notification(before_achievement, after_achievement)
                if type(before_achievement) is dict and type(after_achievement) is dict else None)
        if note is not None: notes.append(note)
        return reply(0,tx=tx,revision=settings['revision'],notes=notes,rewards=dto['response']['reward_list'])
    except InitializationError as error:
        if str(error.code).startswith('newbie-sign-'): return reply(2)
        raise
    except ValueError: return reply(2)
