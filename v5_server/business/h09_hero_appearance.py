"""Explicit APC503 appearance policy, with strict current ownership and IDs."""
from __future__ import annotations

from copy import deepcopy
from v5_server.business import h09_hero_appearance_rules as rules
from v5_server.business import h08_item_grants as grants

PROVIDER_COMMAND=14009
REPLAY_KEY=(14009,'hero_appearance')
DEPENDENCY_PROVIDER_COMMANDS=(32009,)
EXTRA_PROVIDER_COMMANDS=(32009,)
TRANSACTION_KINDS=frozenset({'appearance_skin_unlock'})
RPC_SPECS={}
NO_TASK_EFFECT=True
NOTIFY_HERO=True
NOTIFY_PROVIDER=False
RULES_DOCUMENT=rules.RULES_DOCUMENT
RULES_SHA256=rules.RULES_SHA256


def fail(code):raise ValueError('appearance-'+code)


def uint(value):return type(value) is int and 0<value<=0xFFFFFFFF


def owned_hero(own,hero_id):
    if type(own) is not dict or type(own.get('hero_info_list')) is not list:fail('own-invalid')
    rows=[row for row in own['hero_info_list'] if type(row) is dict
          and type(row.get('hero_base_info')) is dict and row['hero_base_info'].get('id')==hero_id]
    if len(rows)!=1:fail('hero-not-owned')
    row=rows[0]
    unlock=row.get('unlock',1)
    if type(unlock) is not int or unlock!=1 or not uint(row['hero_base_info'].get('star')):fail('hero-not-owned')
    return row


def make_transaction(command,request,now):
    if (command!=14110 or type(request) is not dict or set(request)!={'skin_id'}
            or not uint(request['skin_id']) or request['skin_id'] not in rules.SKINS or not uint(now)):
        return None
    return {'kind':'appearance_skin_unlock','target_id':request['skin_id'],'items':[],
            'timestamp':now,'request':dict(request)}


def validate_intent(transaction):
    if (type(transaction) is not dict or set(transaction)!={'kind','target_id','items','timestamp','request'}
            or transaction.get('kind')!='appearance_skin_unlock' or transaction.get('items')!=[]
            or not uint(transaction.get('timestamp')) or not uint(transaction.get('target_id'))
            or transaction['target_id'] not in rules.SKINS
            or transaction.get('request')!={'skin_id':transaction['target_id']}):fail('intent-invalid')


def validate_transaction(transaction):
    try:validate_intent(transaction);return True
    except ValueError:return False


def allowed_targets(values):
    return {'appearance_skin_unlock':set(rules.SKINS)}


class Projector:
    PROVIDER_COMMAND=PROVIDER_COMMAND

    def __init__(self,values):
        self._provider=None
        self._provider_updates={}

    def preview(self,transaction,own,values,*,shared=False):
        validate_intent(transaction)
        skin_id=transaction['target_id'];hero_id,portrait_id,scene_id=rules.SKINS[skin_id]
        owned_hero(own,hero_id)
        profile=values.get(32009) if type(values) is dict else None
        if type(profile) is not dict:fail('profile-missing')
        candidate=own if shared else deepcopy(own)
        hero=owned_hero(candidate,hero_id)
        skins=hero.setdefault('unlocked_skin',[])
        if type(skins) is not list:fail('skin-list-invalid')
        seen=set();current=None
        for row in skins:
            if (type(row) is not dict or set(row)!={'skin_id','time'} or not uint(row.get('skin_id'))
                    or type(row.get('time')) is not int or not 0<=row['time']<=0xFFFFFFFF
                    or row['skin_id'] in seen):fail('skin-row-invalid')
            seen.add(row['skin_id'])
            if row['skin_id']==skin_id:current=row
        if current is None:skins.append({'skin_id':skin_id,'time':0})
        else:current['time']=0
        changed_profile=deepcopy(profile)
        grants._grant_profile_item(changed_profile,portrait_id,grants._PROFILE_ROUTES[11],transaction['timestamp'])
        if scene_id is not None:
            grants._grant_profile_item(changed_profile,scene_id,grants._PROFILE_ROUTES[21],transaction['timestamp'])
        trial=deepcopy(self);trial._provider_updates={}
        if changed_profile!=profile:trial._provider_updates[32009]=changed_profile
        return trial,candidate,{},{}

    def apply(self,transaction,own,values,balances,sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:fail('wallet-invalid')
        trial,candidate,costs,refunds=self.preview(transaction,own,values)
        if costs or refunds:fail('unexpected-wallet-change')
        own.clear();own.update(candidate)
        self._provider_updates=trial._provider_updates
        return []

    def render_into(self,values):
        # Secondary profile updates are accepted in ledger order by the shared
        # canonical owner. Never render a stale duplicate of that provider.
        return values

    replay_into=render_into


def handle_rpc(connection,frame):
    if frame.command not in (14110,14122):return None
    from v5_server.business.h07_gear_rpc import _decode_request
    from v5_server.business.h07_initialization import InitializationError
    from v5_server.network.codec import CodecError
    plan=connection._plan
    if not getattr(plan,'_role_transactions_enabled',False):return None
    fields={'skin_id'} if frame.command==14110 else {'hero_id'}
    request=_decode_request(connection,frame,f'p14_pb.cs_{frame.command}',fields,set())
    def reply(result,*,transaction=None,revision=None,notifications=()):
        value={'result':result}
        if frame.command==14122:value['value']=100 if result==0 else 0
        return connection._encode_owned_rpc_reply(frame,frame.command+1,f'p14_pb.sc_{frame.command+1}',
            'appearance_updated' if frame.command==14110 else 'hero_heart_value_read',
            setting=('role_transaction',(transaction,revision)) if transaction is not None else None,
            notifications=list(notifications),response_values=value)
    try:
        settings=plan._settings_store.snapshot();now=plan._now()
        _,_,balances,sources=plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
        before_providers={}
        before,_,_,_=plan._role_projection(now,settings,balances,sources,provider_overlays=before_providers,
                                           provider_commands={14009,32009})
        if frame.command==14122:
            if not uint(request['hero_id']):return reply(2)
            owned_hero(before,request['hero_id'])
            return reply(0)
        transaction=make_transaction(frame.command,request,now)
        if transaction is None:return reply(2)
        candidate=deepcopy(settings);candidate['role_transactions'].append(transaction)
        after_providers={}
        after,_,_,_=plan._role_projection(now,candidate,balances,sources,provider_overlays=after_providers,
                                          provider_commands={14009,32009})
        original={row['command']:row['values'] for row in plan._seed['records']}
        before_profile=before_providers.get(32009,original.get(32009))
        after_profile=after_providers.get(32009,before_profile)
        if before==after and before_profile==after_profile:return reply(0)
        notes=[]
        old_heroes={row['hero_base_info']['id']:row for row in before['hero_info_list']}
        for hero in after['hero_info_list']:
            if old_heroes.get(hero['hero_base_info']['id'])!=hero:
                notes.append((14007,'p14_pb.sc_14007',{'hero':hero}))
        if before_profile!=after_profile:notes.append((32009,'p32_pb.sc_32009',after_profile))
        return reply(0,transaction=transaction,revision=settings['revision'],notifications=notes)
    except InitializationError as error:
        if str(error.code).startswith('appearance-'):return reply(2)
        raise
    except CodecError:raise
    except ValueError:return reply(2)
    # Initialization/storage failures, including unknown commit outcomes, stay
    # fatal; a business failure must never invite another economic action.
