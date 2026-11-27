"""Pure bounded polyhedron state machine. No database, transport or APC imports.

Only prepare_intent consumes RNG. The returned tape belongs in the durable
intent and replay is deterministic. External grants are returned as effects;
the existing role transaction coordinator must validate and commit them.
"""
from copy import deepcopy
from hashlib import sha256
import json
import random
import uuid
from v5_server.business import h09_polyhedron_rules as rules

POLICY = rules.POLICY
UINT64_MAX = (1 << 64) - 1
RPC_ACTIONS = {18010:'start',18012:'reward',18014:'gate',18016:'reset',18018:'abandon',
               18020:'recruit',18022:'shop_buy',18024:'shop_refresh',18026:'shop_heal',
               18028:'team',18030:'reroll',18032:'terminal',18034:'clear_redpoint',
               66000:'claim',66002:'terminal_reset',66004:'astrolabe',66034:'beacon',
               66036:'unlock_hero',66038:'combo'}

def response_for(command, effects):
    """Construct the operation ACK after the caller preflights all effects."""
    if type(command) is not int or command not in RPC_ACTIONS: rules.fail('command-unknown')
    payload={'result':0}
    if command==66000: payload['reward_list']=deepcopy(effects['items'])
    return [command+1, f'p{command//1000}_pb.sc_{command+1}', payload]

class _Tape:
    def __init__(self, rng=None, tape=None):
        self.rng = rng
        self.tape = [] if tape is None else list(tape)
        self.replay = tape is not None
        self.pos = 0
    def pick(self, options):
        if not options: rules.fail('random-empty')
        if self.replay:
            if self.pos >= len(self.tape): rules.fail('random-tape-short')
            row = self.tape[self.pos]
            if type(row) is not list or len(row) != 2 or type(row[0]) is not int or row[0] != len(options) or type(row[1]) is not int or not 0 <= row[1] < row[0]:
                rules.fail('random-tape-invalid')
            index = row[1]
        else:
            index = self.rng.randrange(len(options))
            if type(index) is not int or not 0 <= index < len(options): rules.fail('random-result-invalid')
            self.tape.append([len(options),index])
        self.pos += 1
        return options[index]
    def sample(self, options, count):
        pool = list(options); out = []
        for _ in range(min(count,len(pool))):
            value = self.pick(pool); pool.remove(value); out.append(value)
        return out
    def finish(self):
        if self.replay and self.pos != len(self.tape): rules.fail('random-tape-extra')

def _save_id(value):
    try: parsed=uuid.UUID(value)
    except (ValueError,TypeError,AttributeError): rules.fail('save-id-invalid')
    if parsed.version != 4 or str(parsed) != value: rules.fail('save-id-invalid')
    return value

def fresh_state(save_id, activity_id, owned_heroes, now):
    """Create an explicit synthetic/new-account baseline; never import old claims."""
    _save_id(save_id); rules.uint(activity_id,positive=True); rules.uint(now,positive=True)
    if type(owned_heroes) is not list or any(type(h) is not int for h in owned_heroes): rules.fail('hero-list-invalid')
    heroes = sorted(set(owned_heroes) & set(rules.HEROES))
    return {'version':1,'save_id':save_id,'revision':0,'last_time':now,'activity_id':activity_id,
            'next_run':1,'run':None,'end_info':None,'period_start':rules.period_start(now),
            'claims':[],'exp45':0,'terminal_exp':0,'terminal_ids':[],'reset_times':1,
            'heroes':{str(h):[] for h in heroes},'beacons':[],'cleared_difficulties':[],
            'samples':{},'already_challenge_times':0,'is_new':0,'lifetime':{},
            'claims_known':True,'legacy_provider':None}

def from_legacy(save_id, provider, balances, now):
    """Adopt only evidenced current fields; opaque old runs cannot earn again."""
    if type(provider) is not dict or type(balances) is not dict:
        rules.fail('legacy-provider-invalid')
    required={'game','decision','terminal','activity_id','already_challenge_times','is_new'}
    if not required<=set(provider) or type(provider['game']) is not dict:
        rules.fail('legacy-provider-invalid')
    rows=provider.get('unlocked_hero_list',[])
    if type(rows) is not list or any(type(r) is not dict or type(r.get('hero_id')) is not int or type(r.get('astrolabe_id_list',[])) is not list for r in rows):
        rules.fail('legacy-hero-invalid')
    state=fresh_state(save_id,provider['activity_id'],[r['hero_id'] for r in rows],now)
    state['heroes']={str(r['hero_id']):list(r.get('astrolabe_id_list',[])) for r in rows}
    state['claims']=list(provider['decision'].get('apply_id_list',[]))
    state['terminal_ids']=list(provider['terminal'].get('upgrade_id_list',[]))
    state['reset_times']=rules.uint(provider['terminal']['reset_times'])
    state['beacons']=list(provider.get('beacon_id_list',[]))
    state['cleared_difficulties']=list(provider.get('clear_difficulty_list',[]))
    state['samples']={str(r['id']):r['state'] for r in provider.get('manual',{}).get('sample_list',[])}
    state['already_challenge_times']=rules.uint(provider['already_challenge_times'])
    state['is_new']=rules.uint(provider['is_new'])
    if 45 not in balances or 46 not in balances: rules.fail('legacy-currency-unknown')
    state['exp45']=rules.uint(balances[45]); state['terminal_exp']=rules.uint(balances[46])
    # Old captures do not prove a complete permanent weekly claim ledger.
    state['claims_known']=False
    if provider['game'].get('state')!=1:
        state['legacy_provider']=deepcopy(provider)
    return state

def _state_identity(state):
    return sha256(json.dumps(state,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')).hexdigest()

def prepare_intent(state, action, body, now, *, rng=None):
    if type(state) is not dict or type(action) is not str or type(body) is not dict: rules.fail('intent-shape')
    rules.uint(now,positive=True)
    tape=_Tape(rng=rng if rng is not None else random.SystemRandom())
    trial=deepcopy(state)
    effects=_mutate(trial,action,deepcopy(body),now,tape)
    tape.finish()
    event={'policy':POLICY,'save_id':state['save_id'],'revision':state['revision'],
           'state_sha256':_state_identity(state),'timestamp':now,'action':action,
           'body':deepcopy(body),'random_tape':tape.tape}
    return event,trial,effects

def apply_intent(state, event):
    if (type(event) is not dict or set(event)!={'policy','save_id','revision','state_sha256','timestamp','action','body','random_tape'}
            or event['policy']!=POLICY or event['save_id']!=state.get('save_id')
            or type(event['revision']) is not int or event['revision']!=state.get('revision')
            or event['state_sha256']!=_state_identity(state) or type(event['body']) is not dict
            or type(event['action']) is not str or type(event['random_tape']) is not list):
        rules.fail('intent-identity')
    tape=_Tape(tape=event['random_tape']); trial=deepcopy(state)
    effects=_mutate(trial,event['action'],deepcopy(event['body']),event['timestamp'],tape)
    tape.finish()
    return trial,effects

def _require_fields(body, fields):
    if set(body)!=set(fields): rules.fail('request-shape')

def _next_tier(tier):
    if tier not in rules.ROUTE: rules.fail('tier-invalid')
    index=rules.ROUTE.index(tier)
    if index+1 >= len(rules.ROUTE): rules.fail('tier-finished')
    return rules.ROUTE[index+1]

def _stage(tier,kind,tape):
    choices=[i for i in rules.stage_candidates(tier,kind) if i in rules.STAGES]
    return tape.pick(choices)

def _gates(tier,run,tape):
    if tier in rules.BOSSES:
        major=tier//1000; event=6001 if major==1 else 6002 if major==2 else 7001
        return [{'index':1,'event':{'id':event,'stage_id':rules.BOSSES[tier], 'reward_type':3007 if major<3 else 0}}]
    major=tier//1000; level=tier%1000
    types=tape.sample([3001,3002,3003,3004,3005,3006,3008,3009],2)
    rows=[(1,3000+major,3,types[0])]
    if level in (3,6): rows.append((2,5000+major,5,5))
    elif level in (2,5) and 10 not in run['start_info']['beacon_id_list']: rows.append((2,2000+major,2,2))
    elif level==4: rows.append((2,4000+major,4,4))
    else: rows.append((2,3002000+major,3002,types[1]))
    rows.append((3,1000+major,1,1))
    if 4 in run['start_info']['beacon_id_list'] and major==1: rows.append((4,8000+major,8,7))
    return [{'index':i,'event':{'id':event,'stage_id':_stage(tier,kind,tape),'reward_type':reward}} for i,event,kind,reward in rows]

def _artifacts(run, reward_type, tape):
    owned={x['id'] for x in run['artifacts']}; heroes={x['hero_id'] for x in run['heroes']}
    all_rows=rules.CFG['artifacts']
    common=[int(k) for k,v in all_rows.items() if int(k) not in owned and (not v.get('exclusive_hero_id') or v['exclusive_hero_id'] in heroes)]
    if reward_type==3007:
        special=[int(k) for k,v in all_rows.items() if int(k) not in owned and v.get('exclusive_hero_id') in heroes]
        chosen=tape.sample(special,3)
        chosen+=tape.sample([x for x in common if x not in chosen],3-len(chosen))
        return tape.sample(chosen,len(chosen))
    candidates=[i for i in rules.CFG['artifacts_by_sub_type'].get(str(reward_type),[]) if i not in owned]
    if candidates and heroes and tape.pick(list(range(5)))==0:
        special=[int(k) for k,v in all_rows.items() if int(k) not in owned and v.get('exclusive_hero_id') in heroes]
        if special:
            selected=tape.sample(special,1)+tape.sample(candidates,2)
            return tape.sample(selected,len(selected))
    return tape.sample(candidates if len(candidates)>=3 else common,3)

def _shop(run,tape):
    owned={x['id'] for x in run['artifacts']}; heroes={x['hero_id'] for x in run['heroes']}
    all_rows=rules.CFG['artifacts']
    common=[int(k) for k,v in all_rows.items() if int(k) not in owned and not v.get('exclusive_hero_id')]
    special=[int(k) for k,v in all_rows.items() if int(k) not in owned and v.get('exclusive_hero_id') in heroes]
    attrs={x['id']:x['value'] for x in rules.attributes(run)}; count=attrs[15]
    selected=tape.sample(special,1); selected+=tape.sample(common,max(0,count-len(selected)))
    selected=tape.sample(selected,len(selected))
    items=[{'item':{'class':6,'params':[x]},'price':tape.pick([300,350,400,450]),'is_available':1} for x in selected]
    items.append({'item':{'class':4,'params':[201]},'price':500,'is_available':1})
    return {'refresh_times':0,'recover_times':0,'item_list':items}

def _set_pending(run,kind,payload):
    run['pending']={'kind':kind,'revision':run['pending']['revision']+1 if run.get('pending') else 1,'payload':payload}

def _option(run,tape):
    if run['tier']==3010:
        run['state']=3; run['pending']=None; return
    gates=_gates(_next_tier(run['tier']),run,tape)
    run['stage'].update(save_point=3,reward={'round':0,'item_list':[]},params=[],gate_list=gates)
    run['stage'].pop('shop',None)
    _set_pending(run,'gate',{'gates':deepcopy(gates)})

def _add_artifact(state,run,ident,level=1):
    if str(ident) not in rules.CFG['artifacts']: rules.fail('artifact-invalid')
    row=next((x for x in run['artifacts'] if x['id']==ident),None)
    if row is None: run['artifacts'].append({'id':ident,'level':level,'life_time':0})
    else: row['level']+=level
    state['samples'][str(ident)]=2

def _require_run(state):
    run=state.get('run')
    if type(run) is not dict or run.get('state')!=2: rules.fail('run-inactive')
    return run

def _pending(run,kind):
    row=run.get('pending')
    if type(row) is not dict or row.get('kind')!=kind: rules.fail('pending-kind')
    return row['payload']

def _identity(run,body):
    for key,expected in (('run_id',run['run_id']),('node',run['node']),('stage',run['stage']['stage_id'])):
        if type(body.get(key)) is not int or body[key]!=expected: rules.fail('battle-identity')

def battle_heroes(run):
    """The native template always places the leader first, then living allies."""
    leader=run['start_info']['leader']['hero_id']
    living={hero['hero_id'] for hero in run['heroes'] if hero['health']>0}
    return [leader]+[hero for hero in run['fight'] if hero!=leader and hero in living]

def _scene_mutation(run, *, clear=False):
    latest=run.get('latest')
    if latest is not None:
        if latest['pending_kind']=='battle': rules.fail('battle-pending')
        if latest['pending_kind']!=run['pending']['kind']: rules.fail('attempt-invalid')
        if clear: run['latest']=None

def _settle(state,run,full,effects):
    if run.get('settled'): rules.fail('run-already-settled')
    result=rules.settlement(run,full); run['settled']=True; run['state']=3; run['pending']=None; run['latest']=None
    state['end_info']=deepcopy(result)
    effects['items']=[{'id':45,'num':result['decision_exp']},{'id':46,'num':result['terminal_exp']},{'id':29,'num':result['point']}]
    effects['receipts']=[['polyhedron_run',run['run_id']]]
    if full and run['start_info']['difficulty'] not in state['cleared_difficulties']:
        state['cleared_difficulties'].append(run['start_info']['difficulty']); state['cleared_difficulties'].sort()
    if full:
        leader=run['start_info']['leader']['hero_id']
        state['lifetime']['leaders']=sorted(set(state['lifetime'].get('leaders',[])) | {leader})
        if run.get('last_hp_report_complete'):
            hero=next(row for row in run['heroes'] if row['hero_id']==leader)
            if hero['health']*1000 >= hero['max_health']*800:
                state['lifetime']['healthy_difficulty']=max(state['lifetime'].get('healthy_difficulty',0),run['start_info']['difficulty'])
    state['lifetime']['score']=state['lifetime'].get('score',0)+result['point']
    state['exp45']=rules.uint(state['exp45']+result['decision_exp'])
    state['terminal_exp']=rules.uint(state['terminal_exp']+result['terminal_exp'])
    effects['end_info']=result

def _mutate(state, action, body, now, tape):
    rules.uint(now,positive=True)
    if now < state['last_time']: rules.fail('time-backward')
    if state['version']!=1 or state['next_run']>UINT64_MAX: rules.fail('state-invalid')
    effects={'items':[],'receipts':[],'notifications':[]}
    if state.get('legacy_provider') is not None:
        if action!='clear_legacy': rules.fail('legacy-run-unknown')
        _require_fields(body,())
        if state['legacy_provider']['game'].get('state')!=3: rules.fail('legacy-run-active')
        state['legacy_provider']=None
        state['revision']+=1; state['last_time']=now
        effects['notifications'].append([18001,'p18_pb.sc_18001',render(state)])
        return effects
    if action!='period' and rules.period_start(now)!=state['period_start']:
        rules.fail('period-maintenance-required')
    if action=='period':
        _require_fields(body,())
        period=rules.period_start(now)
        if period<state['period_start']: rules.fail('period-backward')
        if period==state['period_start']: rules.fail('period-unchanged')
        state['period_start']=period; state['claims']=[]; state['claims_known']=True; state['exp45']=0; state['reset_times']=1
        effects['set_items']=[{'id':45,'num':0}]
    elif action=='start':
        _require_fields(body,('hero_id_list','beacon_id_list','difficulty'))
        if state['run'] is not None: rules.fail('run-exists')
        heroes=body['hero_id_list']; beacons=body['beacon_id_list']; difficulty=body['difficulty']
        if type(heroes) is not list or len(heroes)!=1 or type(heroes[0]) is not int or str(heroes[0]) not in state['heroes'] or heroes[0] not in rules.HEROES: rules.fail('leader-invalid')
        if type(beacons) is not list or any(type(x) is not int for x in beacons) or len(set(beacons))!=len(beacons) or not set(beacons)<=set(state['beacons']): rules.fail('beacon-invalid')
        if len(beacons)>len(set(state['terminal_ids']) & {3001,3005,3011}): rules.fail('beacon-slots')
        if type(difficulty) is not int or str(difficulty) not in rules.CONTRACT['difficulties']: rules.fail('difficulty-invalid')
        required=rules.CONTRACT['difficulties'][str(difficulty)]['unlock_difficulty']
        if required and max(state['cleared_difficulties'],default=0)<required: rules.fail('difficulty-locked')
        if state['next_run']>=UINT64_MAX: rules.fail('run-id-exhausted')
        hero=heroes[0]; stage=_stage(1001,1,tape)
        run={'run_id':state['next_run'],'state':2,'settled':False,'tier':1001,'node':1,'attempt':0,'latest':None,
             'start_info':{'leader':rules.hero_snapshot(hero,state['heroes'][str(hero)]),'beacon_id_list':list(beacons),
                           'difficulty':difficulty,'terminal_id_list':list(state['terminal_ids'])},
             'event':{'id':1001,'stage_id':stage,'reward_type':3001},
             'stage':{'stage_id':stage,'save_point':1,'reward':{'round':0,'item_list':[]},'params':[],
                      'gate_list':[],'attribute_modify_list':[]},
             'heroes':[rules.run_hero(hero)],'fight':[hero],'artifacts':[],'effects':[],
             'coins':600+(200 if 1 in beacons else 0)+(100 if 3001 in state['terminal_ids'] else 0),
             'rolls':3+(2 if 3003 in state['terminal_ids'] else 0),'combo':0,'pending':None}
        _set_pending(run,'battle',{})
        state['next_run']+=1; state['run']=run; state['end_info']=None
    elif action=='battle_enter':
        _require_fields(body,('run_id','node','stage','attempt','bid'))
        run=_require_run(state); _identity(run,body)
        if run['pending']['kind'] not in ('battle','shop','recruit','gate','reward'): rules.fail('pending-kind')
        attempt=rules.uint(body['attempt'],positive=True,limit=UINT64_MAX); bid=rules.uint(body['bid'],positive=True,limit=UINT64_MAX)
        if attempt!=run['attempt']+1: rules.fail('attempt-invalid')
        run['attempt']=attempt
        if run['pending']['kind']=='battle': run['last_hp_report_complete']=False
        run['latest']={'save_id':state['save_id'],'run_id':run['run_id'],'node':run['node'],'tier':run['tier'],
                       'stage':run['stage']['stage_id'],'attempt':attempt,'bid':bid,
                       'pending_kind':run['pending']['kind'],'heroes':battle_heroes(run)}
        effects['battle']=deepcopy(run['latest'])
        effects['battle']['type']=52
        effects['battle']['templates']=[rules.trial_hero(h) for h in battle_heroes(run)]
    elif action=='battle_result':
        _require_fields(body,('run_id','node','stage','attempt','bid','outcome','characters','kills'))
        run=_require_run(state); _identity(run,body); context=run.get('latest')
        if type(context) is not dict or any(type(body.get(k)) is not int or body[k]!=context[k] for k in ('attempt','bid')) or context['pending_kind']!=run['pending']['kind']: rules.fail('attempt-invalid')
        outcome=rules.uint(body['outcome'],positive=True)
        if outcome not in (1,2,3): rules.fail('battle-outcome')
        chars=body['characters']
        if context['pending_kind']=='battle' and chars is not None and chars!=[]:
            if type(chars) is not list: rules.fail('battle-hp-invalid')
            measured={}
            for row in chars:
                if type(row) is not dict or set(row)!={'hero_id','health','max_health'}: rules.fail('battle-hp-invalid')
                ident=rules.uint(row['hero_id'],positive=True); hp=rules.uint(row['health']); maximum=rules.uint(row['max_health'],positive=True,limit=2147483647)
                if ident in measured or hp>maximum: rules.fail('battle-hp-invalid')
                measured[ident]=(hp,maximum)
            if set(measured)!=set(context['heroes']): rules.fail('battle-hp-team')
            for hero in run['heroes']:
                if hero['hero_id'] in measured: hero['health'],hero['max_health']=measured[hero['hero_id']]
            run['last_hp_report_complete']=True
        kills=rules.uint(body['kills'],limit=2147483647)
        run['latest']=None
        if context['pending_kind']=='battle':
            state['lifetime']['kills']=state['lifetime'].get('kills',0)+kills
            if outcome==1:
                event=run['event']; event_type=rules.CFG['events'][str(event['id'])]['event_type']
                gain=1000 if run['tier'] in rules.BOSSES or event_type in (6,7) else 700 if event_type in (1002,3002) or event['id']>=1002000 else 400
                run['coins']+=gain; state['lifetime']['coins']=state['lifetime'].get('coins',0)+gain
                if event_type==4:
                    items=[{'class':4,'params':[201]},{'class':4,'params':[202]}]
                elif event_type==8:
                    owned=[x['id'] for x in run['artifacts']] or [70501,70551,70601]
                    items=[{'class':5,'params':[x]} for x in tape.sample(owned,3)]
                elif event_type in (3,3002,6,7,9) or event['reward_type']>=3000:
                    reward=3007 if run['tier'] in rules.BOSSES or event_type in (6,7) else event['reward_type']
                    items=[{'class':6,'params':[x]} for x in _artifacts(run,reward,tape)]
                else: items=[]
                if items:
                    run['stage'].update(save_point=2,reward={'round':0,'item_list':items},params=[],gate_list=[])
                    _set_pending(run,'reward',{'items':deepcopy(items)})
                elif run['tier']==3010:
                    _settle(state,run,True,effects)
                else: _option(run,tape)
    elif action=='gate':
        _require_fields(body,('index',)); run=_require_run(state)
        _scene_mutation(run,clear=True)
        if run['pending']['kind'] not in ('gate','shop'): rules.fail('pending-kind')
        gates=run['stage']['gate_list']; index=rules.uint(body['index'],positive=True)
        gate=next((g for g in gates if g['index']==index),None)
        if gate is None: rules.fail('gate-invalid')
        run['tier']=_next_tier(run['tier']); run['node']+=1; run['event']=deepcopy(gate['event'])
        cfg=rules.CFG['events'].get(str(run['event']['id']))
        if cfg is None: rules.fail('event-invalid')
        kind=cfg['event_type']; stage=gate['event']['stage_id']
        run['stage']={'stage_id':stage,'save_point':1,'reward':{'round':0,'item_list':[]},
                      'params':[],'gate_list':[],'attribute_modify_list':[]}
        if kind in (2,5):
            if run['tier']==3010: rules.fail('terminal-interaction-invalid')
            gates=_gates(_next_tier(run['tier']),run,tape); run['stage']['gate_list']=gates
            if kind==5:
                run['stage']['save_point']=3; run['stage']['shop']=_shop(run,tape)
                _set_pending(run,'shop',{})
            else:
                available=[x for x in rules.HEROES if x not in {h['hero_id'] for h in run['heroes']}]
                selected=tape.sample(available,3); params=[]
                for i,h in enumerate(selected): params.extend([h,2 if i%2==0 else 3])
                run['stage']['params']=params; _set_pending(run,'recruit',{'params':list(params)})
        else:
            if kind==8: state['lifetime']['upgrade_gates']=state['lifetime'].get('upgrade_gates',0)+1
            _set_pending(run,'battle',{})
    elif action=='reward':
        _require_fields(body,('index',)); run=_require_run(state); items=_pending(run,'reward')['items']
        _scene_mutation(run,clear=True)
        index=rules.uint(body['index'])
        if index>len(items): rules.fail('reward-index')
        if index==0:
            amount=150+next((x['value'] for x in rules.attributes(run) if x['id']==28),0)
            run['coins']+=amount; state['lifetime']['coins']=state['lifetime'].get('coins',0)+amount
        else:
            chosen=items[index-1]; kind=chosen['class']; ident=chosen['params'][0]
            if kind in (5,6):
                level=2 if kind==6 and 3 in run['start_info']['beacon_id_list'] and tape.pick(list(range(5)))==0 else 1
                _add_artifact(state,run,ident,level)
            elif kind==4:
                if not any(x['id']==ident for x in run['effects']): run['effects'].append({'id':ident,'life_time':0})
            else: rules.fail('reward-class')
        if run['tier']==3010: _settle(state,run,True,effects)
        else: _option(run,tape)
    elif action=='reroll':
        _require_fields(body,()); run=_require_run(state); items=_pending(run,'reward')['items']
        _scene_mutation(run)
        if run['rolls']<=0 or not items or any(x['class']!=6 for x in items): rules.fail('reroll-unavailable')
        run['rolls']-=1
        chosen=_artifacts(run,run['event']['reward_type'],tape)
        items=[{'class':6,'params':[x]} for x in chosen]
        run['stage']['reward']['round']+=1; run['stage']['reward']['item_list']=items
        _set_pending(run,'reward',{'items':deepcopy(items)})
    elif action=='recruit':
        _require_fields(body,('hero_id',)); run=_require_run(state); params=_pending(run,'recruit')['params']
        _scene_mutation(run,clear=True)
        hero=rules.uint(body['hero_id'])
        if hero:
            pairs=dict(zip(params[::2],params[1::2],strict=True)); typ=pairs.get(hero)
            if typ not in (2,3) or hero not in rules.HEROES or hero in {x['hero_id'] for x in run['heroes']}: rules.fail('recruit-invalid')
            cost=rules.HEROES[hero]['need_coin'] if typ==2 else 0
            if run['coins']<cost: rules.fail('coins-insufficient')
            run['coins']-=cost; run['heroes'].append(rules.run_hero(hero))
            if len(run['fight'])<3: run['fight'].append(hero)
        run['stage']['save_point']=3; run['stage']['params']=[]
        _set_pending(run,'gate',{'gates':deepcopy(run['stage']['gate_list'])})
    elif action in ('shop_buy','shop_refresh','shop_heal'):
        run=_require_run(state); _pending(run,'shop')
        _scene_mutation(run)
        shop=run['stage']['shop']; attrs={x['id']:x['value'] for x in rules.attributes(run)}
        if action=='shop_buy':
            _require_fields(body,('index',)); index=rules.uint(body['index'],positive=True)
            if index>len(shop['item_list']): rules.fail('shop-index')
            row=shop['item_list'][index-1]
            if not row['is_available'] or run['coins']<row['price']: rules.fail('shop-unavailable')
            run['coins']-=row['price']; row['is_available']=0; item=row['item']
            if item['class']==6: _add_artifact(state,run,item['params'][0])
            elif item['class']==4 and not any(e['id']==item['params'][0] for e in run['effects']): run['effects'].append({'id':item['params'][0],'life_time':0})
            state['lifetime']['shop_buys']=state['lifetime'].get('shop_buys',0)+1
        elif action=='shop_refresh':
            _require_fields(body,()); count=shop['refresh_times']
            if count>=attrs[16]: rules.fail('shop-refresh-limit')
            cost=0 if count<attrs[18] else 100*(count-attrs[18]+1)
            if run['coins']<cost: rules.fail('coins-insufficient')
            run['coins']-=cost; stock=_shop(run,tape); shop['item_list']=stock['item_list']; shop['refresh_times']+=1
        else:
            _require_fields(body,()); count=shop['recover_times']
            if count>=attrs[17] or run['coins']<100*count: rules.fail('shop-heal-unavailable')
            run['coins']-=100*count; shop['recover_times']+=1
            for hero in run['heroes']: hero['health']=min(hero['max_health'],hero['health']+hero['max_health']//2)
    elif action=='team':
        _require_fields(body,('fight_id_list',)); run=_require_run(state); team=body['fight_id_list']
        _scene_mutation(run,clear=True)
        if type(team) is not list or not 1<=len(team)<=3 or any(type(x) is not int for x in team) or len(set(team))!=len(team) or not set(team)<={h['hero_id'] for h in run['heroes']} or run['start_info']['leader']['hero_id'] not in team: rules.fail('team-invalid')
        run['fight']=list(team)
    elif action=='abandon':
        _require_fields(body,())
        run=state.get('run')
        if type(run) is dict and run.get('state')==3 and run.get('settled') and type(state.get('end_info')) is dict:
            # A repeated result is a read, never a second settlement fact.
            effects['end_info']=deepcopy(state['end_info'])
            effects['notifications']=[[18005,'p18_pb.sc_18005',{'end_info':deepcopy(state['end_info'])}],
                                      [18001,'p18_pb.sc_18001',render(state)]]
            return effects
        run=_require_run(state); _settle(state,run,False,effects)
    elif action=='reset':
        _require_fields(body,())
        if type(state['run']) is not dict or state['run']['state']!=3 or not state['run']['settled']: rules.fail('reset-invalid')
        state['run']=None; state['end_info']=None
    elif action=='terminal':
        _require_fields(body,('upgrade_id_list',))
        state['terminal_ids']=rules.validate_terminals(body['upgrade_id_list'],state['terminal_exp'],state['terminal_ids'])
    elif action=='terminal_reset':
        _require_fields(body,())
        if not state['terminal_ids'] or state['reset_times']<=0: rules.fail('terminal-reset-unavailable')
        state['terminal_ids']=[]; state['reset_times']-=1
    elif action=='astrolabe':
        _require_fields(body,('hero_id','astrolabe_id_list')); hero=rules.uint(body['hero_id'],positive=True); ids=body['astrolabe_id_list']
        if str(hero) not in state['heroes'] or type(ids) is not list or len(ids)>3 or len(set(ids))!=len(ids) or any(type(x) is not int for x in ids): rules.fail('astrolabe-invalid')
        for ident in ids:
            row=rules.CONTRACT['astrolabes'].get(str(ident))
            if not row or row['hero_astrolabe_suit_id']//1000!=hero or row['pre_astrolabe_id'] not in (0,*ids): rules.fail('astrolabe-invalid')
        state['heroes'][str(hero)]=list(ids)
    elif action=='beacon':
        _require_fields(body,('beacon_id',)); ident=rules.uint(body['beacon_id'],positive=True)
        cfg=rules.CONTRACT['beacons'].get(str(ident))
        if cfg is None: rules.fail('beacon-invalid')
        if ident in state['beacons']: rules.fail('beacon-already-unlocked')
        condition=cfg['condition']
        if condition:
            row=rules.CONTRACT['conditions'].get(str(condition))
            if not row or not row['params']: rules.fail('beacon-condition-unknown')
            progress=state['lifetime']; kind=row['type']
            value={3001:max(state['cleared_difficulties'],default=0),3002:rules.terminal_level(state['terminal_exp'])['id'],
                   3003:progress.get('coins',0),3004:progress.get('healthy_difficulty',0),3005:progress.get('upgrade_gates',0),
                   3006:len(progress.get('leaders',[])),3007:progress.get('score',0),3008:progress.get('shop_buys',0),3009:progress.get('kills',0)}.get(kind)
            if value is None or value<row['params'][0]: rules.fail('beacon-condition')
        state['beacons'].append(ident); state['beacons'].sort()
    elif action=='unlock_hero':
        # owned_heroes is trusted coordinator evidence, never a wire field.
        _require_fields(body,('hero_id','owned_heroes','mapping_items'))
        hero=rules.uint(body['hero_id'],positive=True)
        if type(body['owned_heroes']) is not list or hero not in body['owned_heroes'] or hero not in rules.HEROES or str(hero) in state['heroes'] or rules.uint(body['mapping_items'])<1: rules.fail('hero-unavailable')
        state['heroes'][str(hero)]=[]; effects['costs']=[{'id':44,'num':1}]
    elif action=='combo':
        _require_fields(body,('cooperate_unique_skill_id',)); run=_require_run(state); ident=rules.uint(body['cooperate_unique_skill_id'])
        _scene_mutation(run,clear=True)
        cfg=rules.CONTRACT['combos'].get(str(ident))
        if ident and (cfg is None or not set(cfg['cooperate_role_ids'])<=set(run['fight'])): rules.fail('combo-invalid')
        run['combo']=ident
    elif action=='clear_redpoint':
        _require_fields(body,()); state['is_new']=0
    elif action=='claim':
        _require_fields(body,('type','level')); typ=rules.uint(body['type'],positive=True); level=rules.uint(body['level'])
        if not state['claims_known']: rules.fail('legacy-claims-unknown')
        if typ not in (1,2): rules.fail('claim-type')
        eligible=[i for i,threshold in enumerate(rules.POLICY_EXP,1) if state['exp45']>=threshold]
        if typ==1: selected=[i for i in eligible if i not in state['claims']]
        else:
            if level not in eligible or level in state['claims']: rules.fail('claim-unavailable')
            selected=[level]
        if not selected: rules.fail('claim-unavailable')
        totals={}
        for ident in selected:
            state['claims'].append(ident)
            effects['receipts'].append(['polyhedron_week',state['period_start'],ident])
            for item,num in rules.POLICY_REWARDS[ident]: totals[item]=totals.get(item,0)+num
        state['claims'].sort(); effects['items']=[{'id':i,'num':totals[i]} for i in sorted(totals)]
    else: rules.fail('action-unknown')
    state['revision']+=1; state['last_time']=now
    effects['notifications'].append([18001,'p18_pb.sc_18001',render(state)])
    if effects.get('end_info') is not None:
        effects['notifications'].insert(0,[18005,'p18_pb.sc_18005',{'end_info':deepcopy(effects['end_info'])}])
    return effects

def render(state):
    """Render only authoritative current DTO; no random sampling or history."""
    if state.get('legacy_provider') is not None:
        return deepcopy(state['legacy_provider'])
    run=state['run']; game={'state':1}
    if run is not None:
        game={'state':run['state'],'start_info':deepcopy(run['start_info']),'progress':progress(run)}
    return {'game':game,'decision':{'apply_id_list':list(state['claims'])},
            'terminal':{'reset_times':state['reset_times'],'upgrade_id_list':list(state['terminal_ids'])},
            'beacon_id_list':list(state['beacons']),
            'unlocked_hero_list':[{'hero_id':int(h),'astrolabe_id_list':list(a)} for h,a in sorted(state['heroes'].items(),key=lambda x:int(x[0]))],
            'activity_id':state['activity_id'],'clear_difficulty_list':list(state['cleared_difficulties']),
            'manual':{'sample_list':[{'id':int(k),'state':v} for k,v in sorted(state['samples'].items(),key=lambda x:int(x[0]))]},
            'already_challenge_times':state['already_challenge_times'],'is_new':state['is_new']}

def progress(run):
    return {'tier_id':run['tier'],'event':deepcopy(run['event']),'stage':deepcopy(run['stage']),
            'hero_list':deepcopy(run['heroes']),'fight_hero_id_list':list(run['fight']),
            'artifact_list':deepcopy(run['artifacts']),'effect_list':deepcopy(run['effects']),
            'attribute_list':rules.attributes(run),'stackable_item_list':[{'id':1,'num':run['coins']}],
            'cooperate_unique_skill_id':run['combo']}

def initialization_notifications(state):
    frames=[[18001,'p18_pb.sc_18001',render(state)]]
    if state['end_info'] is not None: frames.append([18005,'p18_pb.sc_18005',{'end_info':deepcopy(state['end_info'])}])
    return frames
