"""Pure current-state p49 exploration; all publication belongs to caller CAS.

No service, database, clock or upstream code is invoked here. A caller builds
an intent once, previews on a detached projector, pre-encodes all returned
frames and commits the intent, provider changes and receipt keys together.
"""
from copy import deepcopy
import secrets
import uuid
from v5_server.business import h09_warchess_rules as rules
from v5_server.business import h09_warchess_hex_rules as native_hex

PROVIDER_COMMAND=49001
REPLAY_KEY=(49001,'warchess')
TRANSACTION_KINDS=frozenset({'warchess_enter','warchess_move','warchess_interact',
    'warchess_quit','warchess_battle_enter','warchess_battle_result'})
RPC_SPECS={}
CUSTOM_RPC_SPECS={49002:('warchess_enter',{'chapter_id'},set()),
           49004:('warchess_move',{'path'},{'path'}),
           49006:('warchess_interact',{'pos','param','type'},set()),
           49008:('warchess_quit',set(),set()),
           49016:(None,set(),set()),49024:(None,{'type'},set())}
NO_TASK_EFFECT=True
DEPENDENCY_PROVIDER_COMMANDS=(15009,17009)
EXTRA_PROVIDER_COMMANDS=(32009,)
RULES_DOCUMENT=rules.RULES_DOCUMENT
RULES_SHA256=rules.RULES_SHA256
SEED_RULES_SHA256=rules.SEED_RULES_SHA256
CFG=rules.DATA

def fail(code): raise ValueError('warchess-'+code)
def uint(value,positive=False): return type(value) is int and int(positive)<=value<=0xffffffff
def uint64(value,positive=False): return type(value) is int and int(positive)<=value<=0xffffffffffffffff
def save_identity(value):
    if type(value) is not str:return False
    try: parsed=uuid.UUID(value)
    except (ValueError,AttributeError):return False
    return parsed.version==4 and str(parsed)==value
def context(values):
    value=values.get(-49) if type(values) is dict else None
    if (type(value) is not dict or set(value)!={'format_version','save_id','receipts','cleared_stages'}
            or type(value['format_version']) is not int or value['format_version']!=1 or not save_identity(value['save_id'])
            or type(value['receipts']) not in (list,tuple) or len(value['receipts'])>10
            or type(value['cleared_stages']) not in (list,tuple)
            or any(not uint(stage,True) for stage in value['cleared_stages'])):fail('context')
    receipts=[]
    for row in value['receipts']:
        if (type(row) not in (tuple,list) or len(row)!=5 or not uint(row[0],True)
                or row[1] not in (10203,10204) or any(not uint(v) for v in row[2:])):fail('context-receipt')
        receipts.append(tuple(row))
    if len(receipts)!=len(set(receipts)):fail('context-receipt')
    if len({row[0] for row in receipts})>1:fail('context-receipt')
    return value['save_id'],tuple(receipts),tuple(value['cleared_stages'])
def position(value):
    if (type(value) is not dict or set(value)!={'x','z'} or
            any(type(value[k]) is not int or not -0x80000000<=value[k]<=0x7fffffff for k in ('x','z'))):
        fail('position')
    return value['x'],value['z']
def pos(x,z):return {'x':x,'z':z}

def decode_rpc(codec,command,body):
    """Decode exact fixed p49 fields; no server state or effects are touched."""
    spec=CUSTOM_RPC_SPECS.get(command)
    if spec is None:fail('rpc-command')
    request=codec.decode(f'p49_pb.cs_{command}',body)
    if type(request) is not dict:fail('rpc-request')
    if command==49004:request.setdefault('path',[])
    if command==49006:request.setdefault('param',0)
    if set(request)!=spec[1]:fail('rpc-fields')
    if command==49016:fail('cannon-unsupported')
    if command==49024:fail('ship-control-unsupported')
    return spec[0],request

def handle_rpc(connection,frame):
    """Dispatch skeleton; the separately installed CAS adapter is mandatory."""
    spec=CUSTOM_RPC_SPECS.get(frame.command)
    if spec is None:return None
    request=connection._decode_owned_rpc(frame,f'p49_pb.cs_{frame.command}',
        'warchess-payload-invalid',spec[1],repeated_fields=spec[2],
        optional_fields={'param'} if frame.command==49006 else set())
    if frame.command==49006:request.setdefault('param',0)
    if frame.command in (49016,49024):
        return connection._encode_owned_rpc_reply(frame,frame.command+1,f'p49_pb.sc_{frame.command+1}',
            'warchess-unsupported',response_values={'result':2})
    adapter=getattr(connection._plan,'_warchess_rpc_adapter',None)
    if not callable(adapter):
        from v5_server.business.h07_account_snapshot import InitializationError
        raise InitializationError('warchess-adapter-unavailable')
    return adapter(connection,frame,spec[0],request)

def fresh_provider():
    groups={}
    for key,level in CFG['levels'].items():
        groups.setdefault(level['type'],[]).append({'chapter_id':int(key),'box':[]})
    return {'chess_map_list':[{'activity_id':group,'chapter':0,'chapter_info':sorted(rows,key=lambda r:r['chapter_id'])}
                              for group,rows in sorted(groups.items())]}

def fresh_open_provider():
    """Fresh policy only; existing recorded opening timestamps must be retained."""
    return {'chess_open_info_list':[{'chapter_id':int(cid),'timestamp':0}
                                    for cid in sorted(CFG['levels'],key=int)]}

def task_lower_bounds(receipts):
    """Derive only provable permanent progress from distinct indexed chests."""
    unique={tuple(row) for row in receipts}
    if any(len(row)!=5 or any(not uint(v) for v in row) or row[1] not in (10203,10204)
           or str(row[0]) not in CFG['levels'] for row in unique):fail('receipt-invalid')
    by_chapter={}
    for cid,eid,x,z,tag in unique:
        counts=by_chapter.setdefault(cid,{10203:0,10204:0});counts[eid]+=1
    return _task_bounds(by_chapter)

def task_lower_bounds_from_provider(provider):
    """Use only the validated committed/candidate overview's confirmed counts."""
    checked=Projector({PROVIDER_COMMAND:provider})._provider
    by_chapter={}
    for group in checked['chess_map_list']:
        for row in group['chapter_info']:
            counts={10203:0,10204:0}
            for box in row.get('box',[]):counts[box['id']]=box['num']
            by_chapter[row['chapter_id']]=counts
    return _task_bounds(by_chapter)

def _task_bounds(by_chapter):
    progress={}
    for cid,counts in by_chapter.items():
        cfg=CFG['levels'][str(cid)]
        progress[cid]=min(100,counts[10203]*cfg['sbox_progress']+counts[10204]*cfg['lbox_progress'])
    out={}
    for ident,cfg in CFG['tasks'].items():
        cond=cfg['condition'];params=cfg['additional_parameter'] or []
        if cond==460:
            event={1:10203,2:10204}.get(params[0] if params else 0)
            value=sum(row[event] for row in by_chapter.values()) if event else 0
        elif cond in (462,463):
            targets=[item for item in params if item] or list(progress)
            value=sum(progress.get(cid,0)>=(100 if cond==463 else CFG['levels'].get(str(cid),{}).get('success_progress',101)) for cid in targets)
        else:continue
        if value:out[int(ident)]=min(cfg['need'],value)
    return out

def _fixed_rewards(drop):
    row=CFG['drops'].get(str(drop))
    if (type(row) is not dict or row['weight_drop'] or row['random_drop'] or row['weight_drop_count']
            or any(type(r) is not list or len(r)<3 or r[2]!=100 for r in row['base_drop'])):
        fail('drop-unsupported')
    return [{'id':int(r[0]),'num':int(r[1])} for r in row['base_drop']]

def _choice_draw(artifacts, number):
    rarity=CFG['rarities'][str(min(number,max(map(int,CFG['rarities']))))]['rare_weight']
    available=[int(i) for i,r in CFG['items'].items() if not r['identify_buff'] and int(i) not in artifacts]
    result=[]
    for _ in range(3):
        weighted=[(i,w) for i,w in enumerate(rarity,1) if w>0 and
                  any(CFG['items'][str(item)]['item_rare']==i for item in available)]
        total=sum(weight for _,weight in weighted)
        if not total:fail('artifact-candidates')
        pick=secrets.randbelow(total)
        for kind,weight in weighted:
            if pick<weight:break
            pick-=weight
        candidates=[i for i in available if CFG['items'][str(i)]['item_rare']==kind]
        chosen=candidates[secrets.randbelow(len(candidates))]
        available.remove(chosen);result.append(chosen)
    return result

class Projector:
    """Persist only baseline overview, next run counter and the active run."""
    def __init__(self,values):
        if type(values) is not dict:fail('values')
        provider=values.get(PROVIDER_COMMAND)
        if provider is None and values.get(0)!={'fresh_policy_version':10}:fail('overview-unavailable')
        self._provider=deepcopy(fresh_provider() if provider is None else provider)
        if type(self._provider) is dict:self._provider.setdefault('chess_map_list',[])
        if type(self._provider) is not dict or type(self._provider.get('chess_map_list')) is not list:fail('overview')
        groups=set();chapters=set()
        for group in self._provider['chess_map_list']:
            if type(group) is dict:group.setdefault('chapter_info',[])
            if (type(group) is not dict or not uint(group.get('activity_id')) or group['activity_id'] in groups
                    or not uint(group.get('chapter')) or type(group.get('chapter_info')) is not list):fail('overview')
            groups.add(group['activity_id'])
            for row in group['chapter_info']:
                if (type(row) is not dict or not uint(row.get('chapter_id'),True) or row['chapter_id'] in chapters
                        or str(row['chapter_id']) not in CFG['levels']
                        or CFG['levels'][str(row['chapter_id'])]['type']!=group['activity_id']
                        or type(row.get('box',[])) is not list):fail('overview')
                chapters.add(row['chapter_id']);ids=set()
                for box in row.get('box',[]):
                    if (type(box) is not dict or set(box)!={'id','num'} or box['id'] not in (10203,10204)
                            or box['id'] in ids or not uint(box['num'])):fail('overview')
                    limit=CFG['levels'][str(row['chapter_id'])]['sbox_num' if box['id']==10203 else 'lbox_num']
                    if box['num']>limit:fail('overview')
                    ids.add(box['id'])
        self._next_run=1
        self._run=None
        self._fresh=values.get(0)=={'fresh_policy_version':10}
        self._response={'result':0}
        self._notifications=[]
        self._claims=[]
        self._rewards=[]
        self._provider_updates={}
        self._changed=False

    def private_response_dto(self):
        return {'response':deepcopy(self._response),'notifications':deepcopy(self._notifications),
                'claims':deepcopy(self._claims),'rewards':deepcopy(self._rewards),'changed':self._changed}
    def private_state_dto(self):
        """Return a detached bounded current view, with no store/index handles."""
        return {'provider':deepcopy(self._provider),'next_run':self._next_run,
                'run':deepcopy(self._run),'fresh':self._fresh}

    def validate_current(self):
        if not uint64(self._next_run,True) or type(self._fresh) is not bool:fail('state-invalid')
        run=self._run
        if run is None:return
        fields={'version','id','chapter','map','overlay','pending','events','event_counts','counts',
                'eligibility','choice_count','next_node','stop'}
        if (type(run) is not dict or set(run)!=fields or type(run['version']) is not int or run['version']!=1
                or not uint64(run['id'],True) or run['id']>=self._next_run
                or not uint(run['chapter'],True) or str(run['chapter']) not in rules.MAPS
                or type(run['map']) is not dict or type(run['overlay']) is not dict
                or type(run['events']) is not list or len(run['events'])>4096
                or type(run['event_counts']) is not dict or len(run['event_counts'])>256
                or any(type(k) is not str or not uint(v) for k,v in run['event_counts'].items())
                or type(run['counts']) is not dict or not set(run['counts'])<={'10203','10204'}
                or any(not uint(v) for v in run['counts'].values())
                or type(run['eligibility']) is not dict or set(run['eligibility'])!={'10203','10204'}
                or any(v not in ('zero','full','unknown') for v in run['eligibility'].values())
                or not uint(run['choice_count']) or not uint64(run['next_node'],True)
                or type(run['stop']) is not bool):fail('state-invalid')
        native=rules.MAPS[str(run['chapter'])]
        x,z=position(run['map'].get('pos'))
        if f'{x},{z}' not in native['tiles'] or len(run['overlay'])>len(native['tiles']):fail('state-invalid')
        for key,row in run['overlay'].items():
            if type(key) is not str or key not in native['tiles'] or type(row) is not dict:fail('state-invalid')
            rx,rz=position(row.get('pos'))
            if key!=f'{rx},{rz}' or not uint(row.get('tag')) or row['tag']>len(native['extend']):fail('state-invalid')
        pending=run['pending']
        if pending is not None:
            if (type(pending) is not dict or pending.get('kind') not in ('battle','artifact','purify','revive')
                    or type(pending.get('pos')) is not list or len(pending['pos'])!=2
                    or any(type(v) is not int for v in pending['pos']) or not uint(pending.get('tag'))
                    or f"{pending['pos'][0]},{pending['pos'][1]}" not in native['tiles']
                    or pending['tag']>len(native['extend']) or type(pending.get('rest')) is not list
                    or len(pending['rest'])>1024):fail('state-invalid')
            if pending['kind']=='battle' and (not uint64(pending.get('node'),True)
                    or not uint64(pending.get('attempt')) or not uint(pending.get('stage_id'),True)):
                fail('state-invalid')
            if pending['kind']=='artifact':
                choices=pending.get('choices')
                if (type(choices) is not list or len(choices)!=3 or
                        any(not uint(i,True) or str(i) not in CFG['items'] or CFG['items'][str(i)]['identify_buff'] for i in choices)
                        or len(set(choices))!=3):fail('state-invalid')
            if pending['kind']=='battle':
                battle=pending.get('battle');last=pending.get('last_bid')
                if last is not None and (type(last) is not int or not 1<=last<2**52):fail('state-invalid')
                if battle is not None:
                    fields={'save_id','run','chapter','token','attempt','bid','hero_ids','stage_id','index'}
                    if (type(battle) is not dict or set(battle)!=fields or not save_identity(battle['save_id'])
                            or not uint64(battle['run'],True) or battle['run']!=run['id']
                            or not uint(battle['chapter'],True) or battle['chapter']!=run['chapter']
                            or not uint64(battle['attempt'],True) or battle['attempt']!=pending['attempt']
                            or type(battle['bid']) is not int or not 1<=battle['bid']<2**52 or battle['bid']!=last
                            or not uint(battle['stage_id'],True) or battle['stage_id']!=pending['stage_id']
                            or not uint(battle['index'],True) or battle['index']!=pending['pos'][1]*native['width']+pending['pos'][0]+1
                            or type(battle['token']) is not str or battle['token']!=f"{run['id']}:{pending['node']}:{pending['attempt']}"
                            or type(battle['hero_ids']) is not list or not 1<=len(battle['hero_ids'])<=3
                            or any(not uint(i,True) for i in battle['hero_ids'])
                            or len(set(battle['hero_ids']))!=len(battle['hero_ids'])):fail('state-invalid')
    def render_into(self,values):
        values[PROVIDER_COMMAND]=deepcopy(self._provider);return values
    replay_into=render_into

    def _level(self,cid):
        level=CFG['levels'].get(str(cid));native=rules.MAPS.get(str(cid))
        if type(level) is not dict or type(native) is not dict or cid not in rules.SPAWN:fail('chapter-unknown')
        return level,native
    def _grid(self,coord):
        run=self._run;native=rules.MAPS[str(run['chapter'])];x,z=coord;key=f'{x},{z}'
        if key not in native['tiles']:fail('outside-map')
        row=run['overlay'].get(key);tag=row['tag'] if row else 0
        if not uint(tag) or tag>len(native['extend']):fail('invalid-tag')
        raw=native['extend'][tag-1] if tag else native['tiles'][key]
        return {'typeID':raw['typeID'],'status':row['state'] if row else raw['status'],
                'tag':tag,'rotation':row['rotation'] if row else raw['rotationY'],
                'params':raw['paramList'],'attribute':deepcopy(row['attribute']) if row else []}
    def _hex(self,grid):
        try:return native_hex.lookup_hex(grid['typeID'],grid['status'])
        except ValueError:fail('tile-config')
    def _change(self,coord,tag=None,state=None,rotation=None):
        grid=self._grid(coord);native=rules.MAPS[str(self._run['chapter'])]
        if tag is not None:
            if not uint(tag) or tag>len(native['extend']):fail('invalid-tag')
            raw=native['extend'][tag-1] if tag else native['tiles'][f'{coord[0]},{coord[1]}']
            grid.update(tag=tag,status=raw['status'],rotation=raw['rotationY'],attribute=[])
        if state is not None:grid['status']=state
        if rotation is not None:grid['rotation']=rotation%360
        self._run['overlay'][f'{coord[0]},{coord[1]}']={'tag':grid['tag'],'pos':pos(*coord),
            'state':grid['status'],'attribute':grid['attribute'],'rotation':grid['rotation']}
    def _actions(self,coord):
        grid=self._grid(coord)
        if not grid['params']:return []
        pool=CFG['pools'].get(str(grid['params'][0]))
        if type(pool) is not dict:fail('event-pool')
        return deepcopy(pool['event_group'] or [])
    def _mark(self,eid,coord,tag):
        row=[eid,*coord,tag]
        if row not in self._run['events']:self._run['events'].append(row)
    def _progress(self):
        level,_=self._level(self._run['chapter'])
        return min(100,self._run['counts'].get('10203',0)*level['sbox_progress']+
                       self._run['counts'].get('10204',0)*level['lbox_progress'])
    def _grid_is_changed(self,coord):
        row=self._run['overlay'].get(f'{coord[0]},{coord[1]}')
        return type(row) is dict and uint(row.get('tag'),True)
    def _seal_cells(self, cfg):
        x, z, radius, _ = cfg['params']
        tiles = rules.MAPS[str(self._run['chapter'])]['tiles']
        cells = {}
        for dx in range(-radius, radius + 1):
            for dz in range(max(-radius, dx - radius), min(radius, dx + radius) + 1):
                coord = x + dx, z + dz
                if f'{coord[0]},{coord[1]}' not in tiles:
                    continue
                grid = self._grid(coord)
                if grid['params']:
                    secondary = CFG['pools'][str(grid['params'][0])]['event_group_second']
                    if any(row[0] == 15001 for row in secondary):
                        cells[coord] = grid['status']
        return cells

    def _walk_seal(self, event, cfg, coord):
        visited, solved = cfg['params'][3]
        cells = self._seal_cells(cfg)
        if cells.get(coord) == 0:
            self._change(coord, state=visited)
            event['progress'] -= 1
            if event['progress'] > 0:
                return False
            for tile in cells:
                self._change(tile, state=solved)
            self._run['stop'] = True
            return True
        for tile, state in cells.items():
            if state == visited:
                self._change(tile, state=0)
        self._run['map']['event_list'].remove(event)
        self._queue(cfg['event_list2'], coord, None, [])
        return False

    def _globals(self,start=False,executing_coord=None,*,walk=False):
        exec_coord=None
        if executing_coord is not None:
            if (type(executing_coord) not in (tuple,list) or len(executing_coord)!=2
                    or any(type(v) is not int or not -0x80000000<=v<=0x7fffffff for v in executing_coord)):
                fail('position')
            exec_coord=(executing_coord[0],executing_coord[1])
        run=self._run
        for event in list(run['map']['event_list']):
            if not any(row['id']==event['id'] for row in run['map']['event_list']):continue
            cfg=CFG['globals'][str(event['id'])];kind=cfg['type'];params=cfg['params']
            if (kind not in (1,2,3,4,8,10) and event['id'] not in rules.DYNAMIC_EVENTS
                    and event['id'] not in rules.AREA_EVENTS):
                fail('global-unsupported-'+str(kind))
            ready=start if kind==1 else False
            if kind==2:event['progress']=self._progress();ready=event['progress']>=params[0]
            elif kind==3:
                event['progress']=next((r['num'] for r in run['map']['bag']['item'] if r['type']==params[0]),0)
                ready=event['progress']>=params[1]
            elif kind==4:event['progress']=run['event_counts'].get(str(params[0]),0);ready=event['progress']>=params[1]
            elif kind==6 and walk:
                event['progress']-=1
                ready=event['progress']<0
            elif kind==8:ready=event['progress']>=params[0]
            elif kind==9 and walk:ready=self._walk_seal(event,cfg,exec_coord)
            elif kind==5 and event['id'] in rules.AREA_EVENTS and walk:
                if cfg['map_id']!=run['chapter']:fail('global-config')
                ready=exec_coord is not None and exec_coord in rules.AREA_POINTS[event['id']]
            elif kind==10:
                if (type(params) is not list or not params or any(type(pair) not in (list,tuple) or len(pair)!=2
                        or any(type(v) is not int or not -0x80000000<=v<=0x7fffffff for v in pair) for pair in params)):
                    fail('global-config')
                ready=(exec_coord is not None
                       and any((pair[0],pair[1])==exec_coord for pair in params)
                       and all(self._grid_is_changed((pair[0],pair[1])) for pair in params))
            if ready:
                run['map']['event_list'].remove(event)
                if kind==5:run['stop']=True
                self._queue(cfg['event_list'] or [],position(run['map']['pos']),None,[])
                if run['pending']:fail('global-pending-unsupported')
    def _queue(self,actions,coord,tag,choices,depth=0):
        if depth>32:fail('event-depth')
        run=self._run;tag=self._grid(coord)['tag'] if tag is None else tag
        queue=deepcopy(actions);steps=0
        while queue:
            steps+=1
            if steps>1024:fail('event-limit')
            row=queue.pop(0);eid=row[0];p=row[1:]
            if eid in (10000,10102,10103,10104,10105,10107,10108,10307,10701,10702,10703):pass
            elif eid==10101:
                native=rules.MAPS[str(run['chapter'])]
                item={'index':coord[1]*native['width']+coord[0]+1,'tag':tag,'log':p[0]}
                if item not in run['map']['log']:run['map']['log'].append(item)
            elif eid==10106:self._mark(eid,coord,tag)
            elif eid in (10201, 10207):
                stages = rules.MULTI_BATTLES.get((run['chapter'], *coord), ()) if eid==10207 else (p[0],)
                if not stages or any(str(stage) not in CFG['stages'] for stage in stages):fail('stage-unknown')
                if [eid,*coord,tag] in run['events']:continue
                if not uint64(run['next_node'],True) or run['next_node']==0xffffffffffffffff:fail('node-exhausted')
                run['pending']={'kind':'battle','pos':list(coord),'tag':tag,'stage_id':stages[0],
                    'rest':queue,'event':eid,'node':run['next_node'],'attempt':0,'battle':None,'last_bid':None}
                run['next_node']+=1;return
            elif eid==10202:
                if not choices:fail('choice-intent-missing')
                selected=choices.pop(0)
                available=CFG['items'];owned=run['map']['bag']['artifact']
                weights=CFG['rarities'][str(min(run['choice_count']+1,max(map(int,CFG['rarities']))))]['rare_weight']
                if (type(selected) is not list or len(selected)!=3 or
                    any(not uint(i,True) or str(i) not in available or available[str(i)]['identify_buff'] or i in owned
                        or not 1<=available[str(i)]['item_rare']<=len(weights)
                        or weights[available[str(i)]['item_rare']-1]<=0 for i in selected)
                    or len(set(selected))!=3):
                    fail('choice-intent-invalid')
                run['choice_count']+=1
                run['pending']={'kind':'artifact','pos':list(coord),'tag':tag,'rest':queue,'event':eid,'choices':selected}
                self._notifications.append((49011,'p49_pb.sc_49011',{'tag':tag,'pos':pos(*coord),'event_id':eid,'attribute':selected}))
                return
            elif eid in (10203,10204):
                identity=[run['chapter'],eid,coord[0],coord[1],tag]
                key=tuple(identity)
                if key not in self._known_receipts:
                    status=run['eligibility'][str(eid)]
                    if status=='unknown':fail('legacy-chest-eligibility-unknown')
                    if status!='full':
                        rewards=_fixed_rewards(p[0]);self._claims.append({'chapter':run['chapter'],
                            'event':eid,'x':coord[0],'z':coord[1],'tag':tag,'rewards':deepcopy(rewards)})
                        self._known_receipts.add(key)
                        run['counts'][str(eid)]=run['counts'].get(str(eid),0)+1
                        self._rewards.extend(rewards)
                self._mark(eid,coord,tag)
            elif eid==10205:
                item=CFG['items'].get(str(p[0]))
                if not item or not item['identify_buff']:fail('debuff-config')
                if p[0] not in run['map']['bag']['artifact']:run['map']['bag']['artifact'].append(p[0])
                run['stop']=True
            elif eid in (10206,10404):
                run['pending']={'kind':'purify' if eid==10206 else 'revive','pos':list(coord),'tag':tag,'rest':queue,'event':eid};return
            elif eid in (10301,10310):
                if eid==10310 and len(p)!=1:fail('event-parameters')
                self._change(coord,tag=p[0])
            elif eid in (10302,10311):
                if eid==10311 and len(p)!=3:fail('event-parameters')
                self._change((p[0],p[1]),tag=p[2])
            elif eid in (10303,10304,10308,10309):
                target=coord if eid in (10303,10308) else (p[0],p[1]);cycle=p[0] if target==coord and eid in (10303,10308) else p[2]
                if type(cycle) is not list or not cycle:fail('state-cycle')
                old=self._grid(target)['status'];self._change(target,state=cycle[(cycle.index(old)+1)%len(cycle)] if old in cycle else cycle[0])
            elif eid==10305:self._change(coord,rotation=self._grid(coord)['rotation']+p[0]*60)
            elif eid==10306:self._change((p[0],p[1]),rotation=self._grid((p[0],p[1]))['rotation']+p[2]*60)
            elif eid in (10401,10402):
                for hero in run['map']['hp_list']:
                    if hero['hp']>0:hero['hp']=max(0,min(10000,hero['hp']+p[0]*100*(1 if eid==10401 else -1)))
                run['stop']|=eid==10402
            elif eid==10403:
                target=(p[0],p[1])
                if self._hex(self._grid(target))['move']<=0:fail('teleport')
                run['map']['pos']=pos(*target);run['stop']=True
            elif eid in (10405,13005):
                if p:fail('event-parameters')
                run['stop']=True
            elif eid in (10501,10502):
                item=CFG['objects'].get(str(p[0]))
                if type(item) is not dict or type(p[1]) is not int or p[1]<0:fail('item-config')
                items=run['map']['bag']['item'];old=next((r['num'] for r in items if r['type']==p[0]),0)
                if eid==10502 and old<p[1]:return
                value=old+p[1]*(1 if eid==10501 else -1)
                if item['max']>0:value=min(value,item['max'])
                run['map']['bag']['item']=[r for r in items if r['type']!=p[0]]+([{'type':p[0],'num':value}] if value else [])
                if eid==10502:self._change(coord,state=p[2])
            elif eid in (10601,10603):
                target=coord if eid==10601 else (p[0],p[1]);cases=p[0] if eid==10601 else p[2]
                nested=next((r[1] for r in cases if r[0]==self._grid(target)['status']),[]);queue=deepcopy(nested)+queue
            elif eid==10602:queue=deepcopy(p[0])+queue
            elif eid==10901:
                attributes=self._grid(coord)['attribute']
                if (attributes[0] if attributes else 0)<=p[0]:self._change(coord,tag=p[1])
                else:return
            elif eid==10902:
                for event in run['map']['event_list']:
                    if CFG['globals'][str(event['id'])]['type']==8:event['progress']+=p[0]
            elif eid==11001:run['map']['guide_pos']=[p[0],p[1]]
            elif eid==11002:
                if len(p[0])<2 or len(p[0])%2:fail('guide-path')
                run['map']['guide_pos']=p[0][-2:]
            elif eid==12001:
                if p:fail('event-parameters')
                run['map']['event_list']=[row for row in run['map']['event_list'] if CFG['globals'][str(row['id'])]['type']!=6]
            elif eid==12002:
                if p:fail('event-parameters')
                run['map']['event_list']=[row for row in run['map']['event_list'] if CFG['globals'][str(row['id'])]['type']!=7]
            elif eid==12003:
                if (len(p)!=1 or not uint(p[0],True) or p[0] not in rules.DYNAMIC_EVENTS
                        or CFG['globals'][str(p[0])]['map_id']!=run['chapter']):
                    fail('event-unsupported-12003')
                active=run['map']['event_list']
                if not any(event['id']==p[0] for event in active):
                    cfg = CFG['globals'][str(p[0])]
                    if p[0] in rules.SEAL_EVENTS:
                        remaining = sum(state == 0 for state in self._seal_cells(cfg).values())
                        if remaining:
                            active.append({'id':p[0], 'progress':remaining})
                    else:
                        active[:]=[event for event in active if event['id'] not in rules.PAINTING_TIMERS]
                        active.append({'id':p[0],'progress':cfg['params'][0]})
            elif eid==15002:
                if len(p)!=1 or not uint(p[0]):fail('event-parameters')
                run['map']['event_list']=[row for row in run['map']['event_list'] if CFG['globals'][str(row['id'])]['type']!=p[0]]
            elif eid==16007:
                if (len(p)!=3 or type(p[0]) is not int or type(p[1]) is not int
                        or not -0x80000000<=p[0]<=0x7fffffff or not -0x80000000<=p[1]<=0x7fffffff or not uint(p[2])):
                    fail('event-parameters')
                self._grid((p[0],p[1]))
            else:fail('event-unsupported-'+str(eid))
            prior=run['event_counts'].get(str(eid),0)
            if not uint(prior) or prior==0xffffffff:fail('event-counter-exhausted')
            run['event_counts'][str(eid)]=prior+1

    def _map_wire(self):
        run=self._run;out=deepcopy(run['map']);out['map']=list(deepcopy(run['overlay']).values())
        grouped={}
        for eid,x,z,tag in run['events']:
            grouped.setdefault(eid,[]).append({'pos':pos(x,z),'tag':tag})
        out['event_info']=[{'event_id':eid,'pos_list':rows} for eid,rows in sorted(grouped.items())]
        return out

    def _overview_row(self,cid):
        level,_=self._level(cid)
        groups=[r for r in self._provider['chess_map_list'] if r.get('activity_id')==level['type']]
        if len(groups)!=1:fail('overview-group')
        rows=[r for r in groups[0].get('chapter_info',[]) if r.get('chapter_id')==cid]
        if len(rows)!=1:fail('overview-chapter')
        return groups[0],rows[0]

    def _enter(self,cid):
        level,native=self._level(cid)
        if self._run is not None:
            if self._run['chapter']!=cid:fail('active-chapter')
            self._response={'result':0,'map_info':self._map_wire()}
            pending=self._run['pending']
            if pending and pending['kind']=='artifact':
                self._notifications.append((49011,'p49_pb.sc_49011',{'tag':pending['tag'],
                    'pos':pos(*pending['pos']),'event_id':10202,'attribute':deepcopy(pending['choices'])}))
            return
        if any(group.get('chapter') for group in self._provider['chess_map_list']):
            fail('legacy-active-requires-explicit-quit')
        predecessor=level['unlock_level']
        if predecessor:
            source=CFG['levels'].get(str(predecessor))
            if not source:fail('chapter-predecessor')
            _group,previous=self._overview_row(predecessor)
            counts={eid:next((r['num'] for r in previous.get('box',[]) if r['id']==eid),0)
                    for eid in (10203,10204)}
            progress=min(100,counts[10203]*source['sbox_progress']+counts[10204]*source['lbox_progress'])
            if progress<level['success_progress']:fail('chapter-predecessor')
        condition=level['unlock_condition']
        if condition:
            if (type(condition) is not list or len(condition)!=2 or condition[0] not in (1,2)
                    or type(condition[1]) is not list or len(condition[1])<2):fail('story-prerequisite-unsupported')
            if condition[1][1] not in self._story_clears:fail('story-prerequisite')
        for event in CFG['globals'].values():
            if (event['map_id']==cid and event['type'] not in (1,2,3,4,8,10)
                    and event['id'] not in rules.DYNAMIC_EVENTS and event['id'] not in rules.AREA_EVENTS):
                fail('global-unsupported-'+str(event['type']))
        group,row=self._overview_row(cid)
        counts={str(v['id']):v['num'] for v in row.get('box',[]) if type(v) is dict and uint(v.get('num'))}
        eligibility={}
        for eid,total in ((10203,level['sbox_num']),(10204,level['lbox_num'])):
            key=str(eid)
            if self._fresh:eligibility[key]='zero'
            elif key not in counts:eligibility[key]='unknown'
            elif counts[key]==0:eligibility[key]='zero'
            # Only the first map has audited exact per-category box totals;
            # other map count equality alone cannot prove identity coverage.
            elif cid==4040101 and counts[key]==total:eligibility[key]='full'
            elif counts[key]==sum(1 for r in self._known_receipts if r[0]==cid and r[1]==eid):eligibility[key]='zero'
            else:eligibility[key]='unknown'
        x,z=rules.SPAWN[cid]
        fog=bool(level['is_fog'])
        wire={'pos':pos(x,z),'direction':0,'is_fog':fog,
            'fog':[0xffffffff]*((native['width']*native['height']+31)//32) if fog else [native['width'],native['height']],
            'map':[],'bag':{'item':[],'artifact':[]},'hp_list':[],'log':[],
            'event_list':[{'id':int(i),'progress':0} for i,r in CFG['globals'].items()
                          if r['map_id']==cid and r['id'] not in rules.DYNAMIC_EVENTS],
            'is_viewed_log':False,'guide_pos':[],'event_info':[]}
        if not uint64(self._next_run,True) or self._next_run==0xffffffffffffffff:fail('run-exhausted')
        self._run={'version':1,'id':self._next_run,'chapter':cid,'map':wire,'overlay':{},'pending':None,
                   'events':[],'event_counts':{},'counts':counts,'eligibility':eligibility,
                   'choice_count':0,'next_node':1,'stop':False}
        self._next_run+=1
        group['chapter']=cid
        for chapter,eid,x,z,tag in sorted(self._known_receipts):
            if chapter!=cid or eid not in (10203,10204) or f'{x},{z}' not in native['tiles']:continue
            if tag:self._change((x,z),tag=tag)
            actions=self._actions((x,z))
            if any(r[0]==eid for r in actions):
                for action in actions:
                    if action[0]==10301:self._change((x,z),tag=action[1])
                self._mark(eid,(x,z),tag)
        self._response={'result':0,'map_info':self._map_wire()}
        self._globals(start=True);self._changed=True

    def _move(self,path,choices):
        if self._run is None:fail('no-active-run')
        if type(path) is not list or len(path)>1024:fail('path')
        if self._run['pending'] is not None:fail('pending')
        coords=[position(item) for item in path]
        current=position(self._run['map']['pos'])
        # Validate every step before executing any event or publishing a prefix.
        for index,target in enumerate(coords):
            if index==0 and target==current:continue
            delta=(target[0]-current[0],target[1]-current[1])
            if delta not in rules.DIRECTIONS or self._hex(self._grid(target))['move']<=0:fail('path-invalid')
            current=target
        current=position(self._run['map']['pos']);self._run['stop']=False
        for index,target in enumerate(coords):
            if index==0 and target==current:continue
            delta=(target[0]-current[0],target[1]-current[1])
            if self._hex(self._grid(target))['move']<=0:fail('path-changed')
            self._run['map']['pos']=pos(*target);self._run['map']['direction']=rules.DIRECTIONS.index(delta);current=target
            if self._hex(self._grid(target))['interact']==2:
                self._queue(self._actions(target),target,None,choices)
            if self._run['pending'] is None:self._globals(executing_coord=target,walk=True)
            if self._run['stop'] or self._run['pending']:break
        self._changed=bool(coords);self._response={'result':0}

    def _interact(self,request,choices):
        if self._run is None:fail('no-active-run')
        if type(request) is not dict or set(request)!={'pos','type','param'}:fail('interaction')
        coord=position(request['pos']);kind=request['type'];param=request['param']
        if type(kind) is not int or kind not in (1,2) or not uint(param):fail('interaction')
        current=position(self._run['map']['pos'])
        if coord!=current and (coord[0]-current[0],coord[1]-current[1]) not in rules.DIRECTIONS:fail('remote')
        pending=self._run['pending']
        if pending:
            if pending['pos']!=list(coord) or kind!=1:fail('wrong-pending')
            if pending['kind']=='artifact' and param==0:
                self._notifications.append((49011,'p49_pb.sc_49011',{'tag':pending['tag'],
                    'pos':pos(*coord),'event_id':10202,'attribute':deepcopy(pending['choices'])}))
                self._response={'result':0};return
            if pending['kind']=='battle' and param==0:
                self._response={'result':0};return
            if not param:fail('pending-selection-required')
            if pending['kind']=='artifact':
                if param not in pending['choices']:fail('choice-unissued')
                self._run['map']['bag']['artifact'].append(param)
            elif pending['kind']=='purify':
                if param not in self._run['map']['bag']['artifact'] or not CFG['items'][str(param)]['identify_buff']:fail('purify-invalid')
                self._run['map']['bag']['artifact'].remove(param)
            elif pending['kind']=='revive':
                hero=next((h for h in self._run['map']['hp_list'] if h['id']==param),None)
                if hero is None or hero['hp']!=0:fail('revive-invalid')
                hero['hp']=10000
            else:fail('pending-kind')
            self._run['pending']=None;self._mark(pending['event'],coord,pending['tag'])
            self._queue(pending['rest'],coord,pending['tag'],choices)
        else:
            if kind!=1:fail('secondary-interaction-unsupported')
            if param:fail('choice-unsolicited')
            if self._hex(self._grid(coord))['interact']==0:fail('tile-not-interactive')
            self._queue(self._actions(coord),coord,None,choices)
        if self._run['pending'] is None:self._globals(executing_coord=coord)
        self._changed=True;self._response={'result':0}

    def _battle_enter(self,request,own,save_id):
        run=self._run;pending=run and run['pending']
        fields={'save_id','run','chapter','type','stage_id','index','battle_times','activity_id','hero_ids','bid'}
        if type(request) is not dict or set(request)!=fields or not pending or pending['kind']!='battle':fail('battle-entry')
        heroes=request['hero_ids'];native=rules.MAPS[str(run['chapter'])]
        owned={r['hero_base_info']['id'] for r in own.get('hero_info_list',[]) if type(r) is dict and r.get('unlock')==1 and type(r.get('hero_base_info')) is dict}
        if (request['save_id']!=save_id or not uint64(request['run'],True) or request['run']!=run['id']
                or not uint(request['chapter'],True) or request['chapter']!=run['chapter']
                or not uint(request['type']) or request['type']!=15
                or not uint(request['stage_id'],True) or request['stage_id']!=pending['stage_id']
                or not uint(request['battle_times']) or request['battle_times']!=1
                or not uint(request['index'],True) or request['index']!=pending['pos'][1]*native['width']+pending['pos'][0]+1
                or not uint(request['activity_id']) or request['activity_id']!=CFG['levels'][str(run['chapter'])]['type']
                or type(request['bid']) is not int or not 1<=request['bid']<2**52
                or request['bid']==pending['last_bid']
                or type(heroes) is not list or not 1<=len(heroes)<=3
                or any(type(h) is not int or h not in owned for h in heroes)
                or len(set(heroes))!=len(heroes)):fail('battle-entry')
        hp={h['id']:h['hp'] for h in run['map']['hp_list']}
        if any(hp.get(h,10000)<=0 for h in heroes):fail('battle-defeated-hero')
        if not uint64(pending['attempt']) or pending['attempt']==0xffffffffffffffff:fail('attempt-exhausted')
        pending['attempt']+=1
        pending['last_bid']=request['bid']
        token=f"{run['id']}:{pending['node']}:{pending['attempt']}"
        pending['battle']={'save_id':save_id,'run':run['id'],'chapter':run['chapter'],'token':token,
                           'attempt':pending['attempt'],'bid':request['bid'],'hero_ids':list(heroes),
                           'stage_id':pending['stage_id'],'index':request['index']}
        self._response=deepcopy(pending['battle']);self._changed=True

    def _battle_result(self,request,choices,save_id):
        run=self._run;pending=run and run['pending'];battle=pending and pending.get('battle')
        if (not battle or battle['save_id']!=save_id or type(request) is not dict or set(request)!={'identity','result','characters'}
                or type(request['identity']) is not dict or set(request['identity'])!=set(battle)
                or any(type(request['identity'][k]) is not type(v) for k,v in battle.items())
                or any(type(h) is not int for h in request['identity']['hero_ids'])
                or request['identity']!=battle or type(request['result']) is not int or request['result'] not in (1,2,3)):
            fail('battle-result-identity')
        report=request['characters']
        if report is not None:
            if type(report) is not list or len(report)!=len(battle['hero_ids']):fail('battle-report')
            hp=[]
            for row in report:
                if (type(row) is not dict or set(row)!={'hero_id','hero_blood','hero_max_blood'}
                        or type(row['hero_id']) is not int or type(row['hero_blood']) is not int
                        or type(row['hero_max_blood']) is not int or not 0<row['hero_max_blood']<=0x7fffffff
                        or not 0<=row['hero_blood']<=row['hero_max_blood']):fail('battle-report')
                hp.append({'id':row['hero_id'],'hp':row['hero_blood']*10000//row['hero_max_blood']})
            if {r['id'] for r in hp}!=set(battle['hero_ids']) or len({r['id'] for r in hp})!=len(hp):fail('battle-report')
            current={r['id']:r for r in run['map']['hp_list']};current.update({r['id']:r for r in hp})
            run['map']['hp_list']=list(current.values())
            self._notifications.append((49013,'p49_pb.sc_49013',{'hp_list':hp}))
        if request['result']==1:
            coord=tuple(pending['pos'])
            if pending['event'] == 10207:
                stages = rules.MULTI_BATTLES[(run['chapter'], *coord)]
                wave = stages.index(battle['stage_id'])
                if wave + 1 < len(stages):
                    pending.update(stage_id=stages[wave+1], battle=None)
                    self._changed=True;self._response={'result':0}
                    return
            run['pending']=None;self._mark(pending['event'],coord,pending['tag'])
            self._queue(pending['rest'],coord,pending['tag'],choices)
            if run['pending'] is None:self._globals(executing_coord=coord)
        else:pending['battle']=None
        self._changed=True;self._response={'result':0}

    def _execute(self,kind,request,choices,own,save_id):
        if kind=='warchess_enter':
            if set(request)!={'chapter_id'} or not uint(request['chapter_id'],True):fail('request')
            self._enter(request['chapter_id'])
        elif kind=='warchess_move':
            if set(request)!={'path'}:fail('request')
            self._move(request['path'],choices)
        elif kind=='warchess_interact':self._interact(request,choices)
        elif kind=='warchess_battle_enter':self._battle_enter(request,own,save_id)
        elif kind=='warchess_battle_result':self._battle_result(request,choices,save_id)
        elif kind=='warchess_quit':
            if request:fail('request')
            if self._run is None:
                active=[g for g in self._provider['chess_map_list'] if g.get('chapter')]
                if not active:fail('no-active-run')
                for group in active:group['chapter']=0
            else:
                group,_=self._overview_row(self._run['chapter']);group['chapter']=0
                self._run=None
            self._changed=True;self._response={'result':0}
        else:fail('kind')
        if choices:fail('unused-choice-intent')
        if self._run is not None:
            _,row=self._overview_row(self._run['chapter'])
            row['box']=[{'id':int(k),'num':v} for k,v in sorted(self._run['counts'].items()) if v]

    def preview(self,tx,own,values,*,receipts=(),save_id=''):
        validate_intent(tx)
        self.validate_current()
        if type(own) is not dict or type(values) is not dict or not save_identity(save_id):fail('context')
        expected=(self._run['id'] if self._run is not None else
                  self._next_run if tx['kind']=='warchess_enter' else 0)
        if tx['request']['save_id']!=save_id or tx['request']['run']!=expected:fail('stale-run')
        chapter=(tx['request']['body'].get('chapter_id') if tx['kind']=='warchess_enter' else
                 self._run['chapter'] if self._run is not None else None)
        if any(len(row)!=5 or row[0]!=chapter for row in receipts):fail('context-receipt-chapter')
        trial=deepcopy(self);trial._response={'result':0};trial._notifications=[];trial._claims=[];trial._rewards=[];trial._provider_updates={};trial._changed=False
        trial._known_receipts={tuple(row) for row in receipts}
        trial._story_clears=set(values.get(-49,{}).get('cleared_stages',[]))
        trial._execute(tx['kind'],deepcopy(tx['request']['body']),deepcopy(tx['request']['choices']),own,save_id)
        del trial._known_receipts,trial._story_clears
        return trial,trial.private_response_dto()

    def apply(self,tx,own,values,balances,sources):
        """Detached projection plus shared grants; caller owns atomic persistence."""
        if type(balances) is not dict or type(sources) is not dict or balances is sources:fail('wallet')
        save_id,receipts,_stages=context(values)
        from v5_server.business.h07_gear_rpc import preview_values_with_balances
        from v5_server.business import h08_item_grants as grants
        projected=preview_values_with_balances(values,balances,sources)
        projected[-49]=values[-49]
        trial,dto=self.preview(tx,own,projected,receipts=receipts,save_id=save_id)
        next_own=deepcopy(own);next_balances=dict(balances);next_sources=dict(sources)
        if dto['rewards']:
            granted=grants.grant_rewards(own,projected,dto['rewards'],tx['timestamp'])
            next_own=granted.own;trial._provider_updates=granted.provider_updates
            trial._notifications.extend(granted.notifications)
            for iid,num in granted.wallet_rewards.items():
                source=grants.wallet_provider(iid)
                if source not in (15009,17009) or (iid in next_sources and next_sources[iid]!=source):fail('wallet-source')
                current=next_balances.get(iid,0)
                if not uint(current) or current>0xffffffff-num:fail('wallet-overflow')
                next_balances[iid]=current+num;next_sources[iid]=source
        self.__dict__.update(trial.__dict__)
        own.clear();own.update(next_own);balances.clear();balances.update(next_balances);sources.clear();sources.update(next_sources)
        return deepcopy(dto['rewards'])


def validate_intent(tx):
    if (type(tx) is not dict or set(tx)!={'kind','target_id','items','timestamp','request'}
            or type(tx.get('kind')) is not str or tx.get('kind') not in TRANSACTION_KINDS
            or type(tx.get('target_id')) is not int or tx['target_id']!=1 or tx.get('items')!=[]
            or not uint(tx.get('timestamp'),True) or type(tx.get('request')) is not dict
            or set(tx['request'])!={'body','choices','run','save_id'} or not uint64(tx['request']['run'])
            or not save_identity(tx['request']['save_id'])
            or type(tx['request']['body']) is not dict
            or type(tx['request']['choices']) is not list or len(tx['request']['choices'])>32):fail('intent')

validate_transaction=validate_intent

def allowed_targets(values):
    return {kind:{1} for kind in TRANSACTION_KINDS}

def make_intent(projector,kind,body,now,own,values,*,receipts=(),save_id=''):
    """Construct random choices only when an actual reachable queue asks for one."""
    if (not isinstance(projector,Projector) or type(kind) is not str or kind not in TRANSACTION_KINDS
            or type(body) is not dict or not uint(now,True) or not save_identity(save_id)):fail('intent')
    projector.validate_current()
    choices=[]
    run=(projector._run['id'] if projector._run is not None else
         projector._next_run if kind=='warchess_enter' else 0)
    for _ in range(33):
        tx={'kind':kind,'target_id':1,'items':[],'timestamp':now,'request':{'body':deepcopy(body),'choices':deepcopy(choices),'run':run,'save_id':save_id}}
        trial=deepcopy(projector);trial._response={'result':0};trial._notifications=[];trial._claims=[];trial._rewards=[];trial._provider_updates={};trial._changed=False
        trial._known_receipts={tuple(row) for row in receipts}
        trial._story_clears=set(values.get(-49,{}).get('cleared_stages',[]))
        try:
            trial._execute(kind,deepcopy(body),deepcopy(choices),own,save_id)
            return tx
        except ValueError as exc:
            if str(exc)!='warchess-choice-intent-missing':raise
            choices.append(_choice_draw(trial._run['map']['bag']['artifact'],trial._run['choice_count']+1))
    fail('choice-limit')
