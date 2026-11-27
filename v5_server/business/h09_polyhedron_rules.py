"""Frozen local polyhedron policy; source descriptions do not imply native validation."""
from copy import deepcopy
from hashlib import sha256
import json
from v5_server.business.h09_polyhedron_data_contract import DATA as CONTRACT, SOURCE_SHA256 as CONTRACT_SHA256
from v5_server.business.h09_polyhedron_data_cfg import DATA as CFG, SOURCE_SHA256 as CFG_SHA256
from v5_server.business.h09_polyhedron_data_catalog import DATA as CATALOG, SOURCE_SHA256 as CATALOG_SHA256
from v5_server.business.h09_polyhedron_data_trials import DATA as TRIALS, SOURCE_SHA256 as TRIALS_SHA256
from v5_server.business.h09_polyhedron_task_rules import RULES_SHA256 as TASK_CONDITIONS_SHA256

POLICY = 'apc503-polyhedron-local-v1'
DEFAULT_ACTIVITY_ID = 4407301
ACTIVITY_ROW = {'activity_id': DEFAULT_ACTIVITY_ID, 'start_time': 1, 'state': 1,
                'stop_time': 0, 'template': 73, 'theme': 44}
SOURCES = {'polyhedron_contract.json': CONTRACT_SHA256, 'polyhedron_cfg.json': CFG_SHA256,
           'polyhedron_catalog.json': CATALOG_SHA256, 'trial_system_data.json': TRIALS_SHA256}
ROUTE = tuple(CFG['tier_routes']['1'] + CFG['tier_routes']['2'] + CFG['tier_routes']['3'])
BOSSES = {1007: 3035301, 2008: 3036301, 3010: 3037301}
STAGES = frozenset(map(int, CONTRACT['stages']))
HEROES = {int(k): {'standard_id': v['standard_id'], 'need_coin': v['need_coin']}
          for k, v in CFG['poly_heroes'].items()}
POLICY_EXP = (60,120,180,240,300,400,500,600,700,800,920,1040,1160,1280,1400,1520,1640,1760,1880,2000)
POLICY_REWARDS = {i: ((41601,35),) if i in (5,15) else ((1,800),) if i in (10,20)
                  else ((28,70 if i >= 16 else 60),) for i in range(1,21)}
RULES_DOCUMENT = {'policy': POLICY, 'sources': SOURCES,
                  'typed_task_conditions_sha256': TASK_CONDITIONS_SHA256,
                  'partial': ['APC fixed initial hp 10000 is a local compatibility baseline',
                              'APC settlement formula and partial beacon/terminal effects',
                              'no invented per-hero hp or statistics',
                              'no trial-type recruit',
                              'unknown inherited settlement is never paid again',
                              'same-body requests without nonce cannot be universally deduplicated'],
                  'route': ROUTE, 'weekly': 'Monday 05:00 UTC+8',
                  'battle_team': {'order':'leader then living selected allies',
                      'native_template_sha256':'b98a3589d981c2b93a3fe43bbba4c811652839cce6136abdf0fab8b4f241ae66'},
                  'scene_lease': 'actual battle blocks mutations; interaction shop/reroll may retain lease; gate/reward/recruit/team/combo invalidate it',
                  'fresh_missing_provider': 'theme44 activity4407301; actual unlocked account heroes only; explicit zero-claim policy10 baseline',
                  'theme44_source_sha256': '7ec06f80c3a196060ae4b857b425b97f49aeafae60c479366b4017c6a2ece04c',
                  'activity_availability': {'row':ACTIVITY_ROW,
                      'policy':'fixed local offline availability; no official operating period claim',
                      'activity_cfg_sha256':'2e2045a693a367508353887ab0324ff52dd4137da27d64b945389450d543c9d2'},
                  'policy_exp': POLICY_EXP, 'policy_rewards': POLICY_REWARDS}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode('ascii')).hexdigest()

def fail(code):
    raise ValueError('polyhedron-' + code)

def uint(value, *, positive=False, limit=0xffffffff):
    if type(value) is not int or not (1 if positive else 0) <= value <= limit:
        fail('integer-invalid')
    return value

def period_start(now):
    uint(now, positive=True)
    return 334800 + (now - 334800) // 604800 * 604800

def terminal_level(exp):
    uint(exp)
    eligible = [row for row in CONTRACT['levels'].values() if row['exp'] <= exp]
    if not eligible:
        fail('terminal-level-unavailable')
    return max(eligible, key=lambda r: r['id'])

def validate_terminals(ids, exp, previous=()):
    if type(ids) is not list or len(ids) > len(CONTRACT['terminals']) or any(type(i) is not int for i in ids) or len(set(ids)) != len(ids):
        fail('terminal-invalid')
    if not set(previous) <= set(ids):
        fail('terminal-reset-required')
    level = terminal_level(exp)
    rows = []
    for i in ids:
        row = CONTRACT['terminals'].get(str(i))
        if not row or row['need_level'] > level['id']:
            fail('terminal-level')
        rows.append(row)
    if sum(row['cost'] for row in rows) > level['point']:
        fail('terminal-points')
    reachable = {0}
    while True:
        more = {row['id'] for row in rows if row['id'] not in reachable and any(p in reachable for p in row['pre_id_list'])}
        if not more: break
        reachable.update(more)
    if not set(ids) <= reachable:
        fail('terminal-unreachable')
    return sorted(ids)

def hero_snapshot(hero, astrolabes):
    return {'hero_id': hero, 'star': 500, 'equip_list': [], 'astrolabe_list': list(astrolabes),
            'weapon': {'breakthrough': 5, 'servant': {'id': 0, 'stage': 1}},
            'skin': 0, 'break_level': 5, 'hero_slot_exclusive_skill_list': [], 'weapon_module': {'level': 0}}

def run_hero(hero):
    if hero not in HEROES: fail('hero-unknown')
    return {'hero_id':hero, 'template_id': HEROES[hero]['standard_id'], 'health':10000, 'max_health':10000,
            'reborn_cold_down':0, 'difference_attribute_list':[], 'injured':0, 'heal':0, 'damage':0}

def trial_hero(hero):
    """Build a type-2 temporary battle template from pinned standard data."""
    if hero not in HEROES: fail('hero-unknown')
    standard=HEROES[hero]['standard_id']; cfg=TRIALS['std_cfgs'][str(standard)]
    meta=TRIALS['hero_cfgs'][str(hero)]; skill_level=cfg['skill_lv']
    skills=[{'skill_id':i,'skill_level':1 if i in meta['avoid'] else skill_level}
            for i in meta['skills'] if i>0]
    exclusive=[]
    for index,(ids,levels) in enumerate(zip(cfg.get('equip_exclusive_id_list',[]),cfg.get('equip_exclusive_lv_list',[])),1):
        pairs=[{'skill_id':i,'skill_level':v} for i,v in zip(ids,levels)]
        if pairs: exclusive.append({'slot_id':index,'skill_list':pairs,'talent_points':sum(levels)})
    base={'id':standard,'level':cfg['hero_lv'],'star':cfg['star_lv'],
          'exp':TRIALS['level_cfgs'][str(cfg['hero_lv'])]['hero_exp'], 'skill':skills,
          'weapon':{'exp':TRIALS['level_cfgs'][str(cfg['weapon_level'])]['weapon_exp'],
                    'breakthrough':cfg['weapon_break'],'servant_uid':0},
          'servant':{'id':cfg['weapon_key'],'stage':cfg['weapon_stage']},
          'using_astrolabe':list(cfg['astrolabe_id']),'unlock_astrolabe':list(cfg['astrolabe_id']),
          'using_skin':cfg['skin_id'],'battle_using_skin':cfg['skin_id'],'break_level':cfg['hero_break'],
          'exclusive_skill_list':exclusive,'weapon_module_level':cfg['weapon_module_level'],
          'skill_intensify_attribute_list':[{'index':i,'level':v} for i,v in enumerate(cfg['skill_element'],1) if v>0]}
    equipment=[]
    for index,prefab in enumerate(cfg['equip_list'],1):
        if not prefab: continue
        star=TRIALS['eq_stars'].get(str(prefab),5)
        exp=TRIALS['exp_cfgs'][str(cfg['equip_lv'])].get('exp_sum_'+str(star),0)
        pools=cfg.get('equip_pool_list',[])
        slots=[]
        for slot,pool in enumerate(pools[index-1] if index<=len(pools) else [],1):
            effects=[{'id':i,'level':v} for i,v in TRIALS['pool_cfgs'].get(str(pool),[])]
            if effects: slots.append({'id':slot,'effect_list':effects})
        equipment.append({'equip_id':standard*100+index,'prefab_id':prefab,'exp':exp,'hero_id':hero,
                          'is_lock':True,'now_break_level':max(0,cfg['break_lv']-1),
                          'enchant_slot_list':slots,'race':hero})
    return {'hero_base_info':base,'hero_type':2,'equip_list':equipment,'dorm_level':0,'main_damage_type':0}

def stage_candidates(tier, event_type):
    major = tier // 1000
    prefix = 3034000 + major * 1000
    if event_type == 2: return [prefix + 401]
    if event_type == 5: return [prefix + 601]
    if tier in BOSSES or event_type in (6,7): return [prefix + 301 + i for i in range(4)]
    if event_type in (1002,3002): return [prefix + 205 + i for i in range(4)]
    return [prefix + 105 + i for i in range(8)]

def attributes(run):
    a={1:1,2:1000,7:0,8:run['rolls'],15:4,16:3,17:1,18:0,28:0,30:1,33:0,34:0}
    beacons, terminals = run['start_info']['beacon_id_list'], run['start_info']['terminal_id_list']
    for ident, changes in {3:{6:200},4:{34:1},5:{1:1,30:1},7:{18:2},8:{28:100},9:{15:3},10:{32:-1000},13:{33:500}}.items():
        if ident in beacons:
            for k,v in changes.items(): a[k]=a.get(k,0)+v
    for ident, changes in {2001:{15:1,16:1},3002:{18:1},3008:{17:1},3012:{7:2},1101:{1:1,30:1},3010:{28:50}}.items():
        if ident in terminals:
            for k,v in changes.items(): a[k]=a.get(k,0)+v
    return [{'id':k,'value':v} for k,v in sorted(a.items())]

def settlement(run, full):
    tier=run['tier']; major=tier//1000; level=tier%1000
    count=min(25,max(1,level+(0 if major==1 else 7 if major==2 else 15)))
    diff=run['start_info']['difficulty']; arts=run['artifacts']; heroes=run['heroes']
    raw=count*180+(3500 if full else (major-1)*1000)+sum(200 if a['id']<70000 else 100 for a in arts)+run['coins']//2+len(heroes)*300
    # Integer arithmetic reproduces the documented rational multipliers without float drift.
    point=raw*(100+15*(diff-1))//100
    bounty=3 if 13 in run['start_info']['beacon_id_list'] else 2
    decision=(count*60+(800 if full else (major-1)*250)+len(arts)*20)*(100+10*(diff-1))*bounty//200
    terminal=(count*80+(1000 if full else (major-1)*350)+len(arts)*25)*(100+10*(diff-1))*bounty//200
    return {'point':uint(point), 'decision_exp':uint(decision), 'terminal_exp':uint(terminal)}
