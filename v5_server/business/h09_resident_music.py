"""Bounded current music records and atomic permanent claims for resident play."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from v5_server.business import h09_resident_music_rules as rules
from v5_server.business import h08_item_grants as grants

PROVIDER_COMMAND=61047
REPLAY_KEY=(61047,'resident_music')
DEPENDENCY_PROVIDER_COMMANDS=(32009,)
EXTRA_PROVIDER_COMMANDS=(32009,)
TRANSACTION_KINDS=frozenset({'resident_music_record','resident_music_claim'})
RPC_SPECS={}
NO_TASK_EFFECT=True
REPLAY_TASK_STATE=True
RULES_DOCUMENT=rules.RULES_DOCUMENT
RULES_SHA256=rules.RULES_SHA256
_UINT32_MAX=0xFFFFFFFF
_MAX_CLAIM=48

def fail(code):raise ValueError('resident-music-'+code)
def uint(value,positive=False):return type(value) is int and int(positive)<=value<=_UINT32_MAX

def fresh_provider():
    return {'challenge_info':[{'id':mid,'score':0,'sign':0} for mid in sorted(rules.SONGS)]}

def activity_overlay(provider):
    """Availability is a local code policy, never a progress or claim fact."""
    if type(provider) is not dict or type(provider.get('activity_list')) is not list:fail('activity-provider-invalid')
    result=deepcopy(provider);rows=result['activity_list'];positions={}
    for index,row in enumerate(rows):
        if type(row) is not dict or not uint(row.get('activity_id'),True) or row['activity_id'] in positions:
            fail('activity-row-invalid')
        positions[row['activity_id']]=index
    for ident,row in sorted(rules.ACTIVITIES.items()):
        if ident in positions:rows[positions[ident]]=deepcopy(row)
        else:rows.append(deepcopy(row))
    return result

def make_transaction(command,request,now):
    if not uint(now,True) or type(request) is not dict:return None
    if command==61048:
        valid=(set(request)=={'id','score','other_data','state'} and uint(request.get('id'),True)
               and request['id'] in rules.SONGS and uint(request.get('score'))
               and type(request.get('state')) is int and request['state'] in (1,2,3)
               and type(request.get('other_data')) is list and len(request['other_data'])<=128
               and all(uint(value) for value in request['other_data']))
        kind='resident_music_record'
    elif command==61050:
        ids=request.get('id_list')
        valid=(set(request)=={'id_list'} and type(ids) is list and 1<=len(ids)<=_MAX_CLAIM
               and all(uint(mid,True) and mid in rules.SONGS for mid in ids) and len(ids)==len(set(ids)))
        kind='resident_music_claim'
    else:return None
    if not valid:return None
    return {'kind':kind,'target_id':1,'items':[],'timestamp':now,'request':deepcopy(request)}

def validate_intent(tx):
    if (type(tx) is not dict or set(tx)!={'kind','target_id','items','timestamp','request'}
            or type(tx.get('kind')) is not str or type(tx.get('target_id')) is not int
            or tx['target_id']!=1 or type(tx.get('items')) is not list or tx['items']!=[]):fail('intent-invalid')
    command={'resident_music_record':61048,'resident_music_claim':61050}.get(tx.get('kind'))
    if command is None or make_transaction(command,tx.get('request'),tx.get('timestamp'))!=tx:fail('intent-invalid')

def validate_transaction(tx):validate_intent(tx)
def allowed_targets(values):return {kind:{1} for kind in TRANSACTION_KINDS}

def task_progress_for_projector(tx,projector):
    if tx['kind']!='resident_music_record':return {}
    activity=rules.SONGS[tx['request']['id']]['activity_id']
    return {ident:1 for ident,row in rules.TASKS.items() if row['song_activity']==activity}

class Projector:
    def __init__(self,values):
        source=values.get(PROVIDER_COMMAND) if type(values) is dict else None
        if source is None:source={'challenge_info':[]}
        if type(source) is not dict or set(source)!={'challenge_info'} or type(source['challenge_info']) is not list:
            fail('provider-invalid')
        records={}
        for row in source['challenge_info']:
            if (type(row) is not dict or set(row)!={'id','score','sign'} or not uint(row['id'],True)
                    or row['id'] not in rules.SONGS or row['id'] in records or not uint(row['score'])
                    or type(row['sign']) is not int or row['sign'] not in (0,1,2,3)):fail('record-invalid')
            records[row['id']]=deepcopy(row)
        self._provider={'challenge_info':[records.get(mid,{'id':mid,'score':0,'sign':0}) for mid in sorted(rules.SONGS)]}
        self._claimed=set()
        # A score push contains no historical reward flag. Unknown is never
        # converted into unclaimed; fresh policy10 is the explicit zero origin.
        self._unknown_claims=(set() if values.get(0)=={'fresh_policy_version':10} else
                              {mid for mid,row in rules.SONGS.items() if row['rewards']})
        self._completed=set()
        self._provider_updates={}
        self._response={'result':0}
        self._notifications=[]
        self._changed=False

    def private_response_dto(self):
        return {'response':deepcopy(self._response),'notifications':deepcopy(self._notifications),'changed':self._changed}

    def preview(self,tx,own,values,*,shared=False):
        validate_intent(tx)
        if type(own) is not dict or type(values) is not dict:fail('state-invalid')
        trial=deepcopy(self);trial._provider_updates={};trial._notifications=[];trial._response={'result':0};trial._changed=False
        records={row['id']:row for row in trial._provider['challenge_info']}
        request=tx['request']
        if tx['kind']=='resident_music_record':
            mid=request['id'];row=records[mid];activity=rules.SONGS[mid]['activity_id']
            if (request['score']>=row['score'] and (request['score'],request['state'])!=(row['score'],row['sign'])):
                row.update(score=request['score'],sign=request['state']);trial._changed=True
            if activity not in trial._completed:trial._completed.add(activity);trial._changed=True
            return trial,own if shared else deepcopy(own),{},{}
        totals=Counter()
        for mid in request['id_list']:
            cfg=rules.SONGS[mid];row=records[mid]
            if not cfg['rewards']:fail('task-rewards-only')
            if mid in trial._unknown_claims:fail('legacy-claim-eligibility-unknown')
            if mid in trial._claimed:fail('already-claimed')
            target=cfg['target']
            if (row['sign'] not in (1,2,3) or type(target) is not int or not 1<=target<=len(rules.GRADES)
                    or row['score']*100<cfg['total_score']*rules.GRADES[target-1]):fail('score-not-ready')
            for iid,num in cfg['rewards']:totals[iid]+=num
        if any(not uint(num,True) for num in totals.values()):fail('reward-overflow')
        ordinary=[{'id':iid,'num':num} for iid,num in sorted(totals.items())]
        granted=grants.grant_rewards(own,values,ordinary,tx['timestamp'])
        trial._provider_updates=granted.provider_updates;trial._notifications=granted.notifications
        refunds=dict(granted.wallet_rewards)
        trial._claimed.update(request['id_list']);trial._changed=True
        trial._response={'result':0,'reward_list':[{'id':iid,'num':num} for iid,num in sorted(totals.items())]}
        return trial,granted.own,{},refunds

    def apply(self,tx,own,values,balances,sources):
        if type(balances) is not dict or type(sources) is not dict or balances is sources:fail('wallet-invalid')
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        trial,next_own,costs,refunds=self.preview(tx,own,preview_values_with_balances(values,balances,sources))
        if costs:fail('unexpected-cost')
        next_balances,next_sources=dict(balances),dict(sources)
        for iid,num in refunds.items():
            source=grants.wallet_provider(iid)
            if source not in (15009,17009) or (iid in next_sources and next_sources[iid]!=source):fail('wallet-source')
            current=next_balances.get(iid,0)
            if not uint(current) or current>_UINT32_MAX-num:fail('wallet-overflow')
            next_balances[iid]=current+num;next_sources[iid]=source
        self.__dict__.update(trial.__dict__)
        own.clear();own.update(next_own);balances.clear();balances.update(next_balances);sources.clear();sources.update(next_sources)
        return deepcopy(self._response.get('reward_list',[]))

    def render_into(self,values):
        values[PROVIDER_COMMAND]=deepcopy(self._provider);return values
    replay_into=render_into

def handle_rpc(connection,frame):
    if frame.command not in (61048,61050):return None
    from v5_server.business.h07_gear_rpc import _decode_request,_seed_values,preview_values_with_balances
    from v5_server.business.h07_initialization import InitializationError
    from v5_server.business.h07_role_transactions import inventory_notification
    from v5_server.business.h07_task_rewards import task_progress_notifications
    from v5_server.network.codec import CodecError
    plan=connection._plan
    if not getattr(plan,'_role_transactions_enabled',False):return None
    fields={'id','score','other_data','state'} if frame.command==61048 else {'id_list'}
    repeated={'other_data'} if frame.command==61048 else {'id_list'}
    request=_decode_request(connection,frame,f'p61_pb.cs_{frame.command}',fields,repeated)
    def reply(result,*,tx=None,revision=None,notes=(),response=None):
        value=response or ({'result':result} if frame.command==61048 else {'result':result,'reward_list':[]})
        return connection._encode_owned_rpc_reply(frame,frame.command+1,f'p61_pb.sc_{frame.command+1}',
            'resident_music_updated' if result==0 else 'resident_music_rejected',
            setting=('role_transaction',(tx,revision)) if tx is not None else None,
            notifications=list(notes),response_values=value)
    try:
        settings=plan._settings_store.snapshot();now=plan._now();tx=make_transaction(frame.command,request,now)
        if tx is None:return reply(2)
        _,_,initial,sources=plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
        commands={61047,32009,28001}
        before_providers={};before_own,before,before_sources,_=plan._role_projection(now,settings,initial,sources,
            provider_overlays=before_providers,provider_commands=commands)
        candidate=deepcopy(settings);candidate['role_transactions'].append(tx)
        after_providers={};private={REPLAY_KEY:None}
        after_own,after,after_sources,_=plan._role_projection(now,candidate,initial,sources,
            provider_overlays=after_providers,provider_commands=commands,private_projectors=private)
        dto=private[REPLAY_KEY]
        if type(dto) is not dict or set(dto)!={'response','notifications','changed'} or type(dto['changed']) is not bool:
            fail('private-response-invalid')
        seed=_seed_values(plan)
        progress=task_progress_notifications(seed,settings,candidate,now,checkpoint=plan._task_replay_checkpoint)
        changed=[iid for iid in set(before)|set(after) if before.get(iid,0)!=after.get(iid,0)]
        notes=[]
        inventory=inventory_notification(changed,after,after_sources,seed) if changed else None
        # Merge routed profile/fragments with absolute current wallet balances.
        if inventory is not None:notes.append(inventory)
        for command,message,payload in dto['notifications']:
            if command!=17023 or message!='p17_pb.sc_17023' or type(payload) is not dict:fail('grant-notification-invalid')
            if inventory is None:
                inventory=(17023,'p17_pb.sc_17023',{});notes.append(inventory)
            for field,rows in payload.items():
                if type(rows) is not list:fail('grant-notification-invalid')
                target=inventory[2].setdefault(field,[])
                seen={row['id'] for row in target if type(row) is dict and 'id' in row}
                target.extend(deepcopy(row) for row in rows if row.get('id') not in seen)
        if before_own!=after_own:
            # Use the established absolute fragment delta, without sending a
            # full hero initialization snapshot for a small piece reward.
            if before_own.get('hero_info_list')!=after_own.get('hero_info_list'):fail('unexpected-hero-reward')
            old_pieces={row['id']:row['num'] for row in before_own.get('piece_list',[])}
            pieces=[deepcopy(row) for row in after_own.get('piece_list',[]) if old_pieces.get(row['id'],0)!=row['num']]
            if pieces:notes.append((14019,'p14_pb.sc_14019',{'piece_list':pieces}))
        for command in (61047,32009):
            before_value=before_providers.get(command,seed.get(command))
            after_value=after_providers.get(command,seed.get(command))
            if before_value!=after_value:notes.append((command,f'p{command//1000}_pb.sc_{command}',after_value))
        if progress is not None:notes.append(progress)
        if (not dto['changed'] and not changed and before_own==after_own and not notes):return reply(0,response=dto['response'])
        return reply(0,tx=tx,revision=settings['revision'],notes=notes,response=dto['response'])
    except InitializationError as error:
        if str(error.code).startswith('resident-music-'):
            return reply(2)
        raise
    except CodecError:raise
    except ValueError:return reply(2)
