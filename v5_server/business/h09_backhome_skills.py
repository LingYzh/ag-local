"""Pure native skill coefficients; callers separately authorize every assignment."""
from fractions import Fraction
from v5_server.business import h09_backhome_skill_rules as rules

DATA=rules.RULES_DOCUMENT
RULES_SHA256=rules.RULES_SHA256

def fail(code):raise ValueError('backhome-skills-'+code)
def integer(value):return type(value) is int
def rows(value):
    if value=={} or value=='':return []
    if type(value) is not list:fail('array')
    return value

def _skill(ident,*,job=None):
    cfg=DATA['skills'].get(ident)
    if type(cfg) is not dict:fail('skill-missing')
    condition=rows(cfg.get('condition',[]))
    if condition and condition!=[1,job]:return None
    return cfg

def canteen_coefficients(jobs,furniture,food,*,dynamic_popularity=0,levels=None):
    """Derive exact fractions from already authorized native config IDs.

    This function grants no eligibility, items or fatigue. In particular a
    HeroCfg/BackHomeHeroCfg ID alone never proves ownership or availability.
    ``levels=None`` retains the pure oracle's pre-authorized skill contract;
    production callers pass exact-form levels, where an absent form has level 0.
    """
    if (type(jobs) is not dict or any(not integer(k) or k not in (1,2,3) for k in jobs)
            or type(furniture) is not list or type(food) is not dict
            or not integer(dynamic_popularity) or dynamic_popularity<0
            or levels is not None and (type(levels) is not dict or any(
                not integer(form) or form not in DATA['heroes']
                or not integer(level) or not 0 <= level <= 0xffffffff
                for form,level in levels.items()))):fail('input')
    active=[];fatigue={}
    seen=set()
    for job,ident in sorted(jobs.items()):
        if not integer(ident) or ident<=0 or ident in seen:fail('job')
        seen.add(ident)
        npc=DATA['npcs'].get(ident)
        if npc is not None:
            if npc['job']!=job:fail('npc-job')
            skill_ids=rows(npc['skills'])
        elif ident in DATA['heroes']:
            if levels is None:
                skill_ids=rows(DATA['heroes'][ident])
            else:
                from v5_server.business import h09_dorm_skill_effects as dorm_skills
                skill_ids=dorm_skills.active_skills(
                    ident, levels.get(ident, 0), room_type=1, job_type=job)
            fatigue[ident]=100
        else:fail('hero-config-missing')
        for skill_id in skill_ids:
            skill=_skill(skill_id,job=job)
            if skill is None:continue
            active.append(skill)
            if skill['type']==3:
                params=rows(skill['param'])
                if len(params)!=1 or not integer(params[0]):fail('fatigue-params')
                if npc is None:fatigue[ident]-=params[0]
    storage=DATA['settings']['dorm_canteen_storage_default'][0]
    menu_slots=DATA['settings']['dorm_canteen_sell_default'][0]
    seen_slots=set()
    for entry in furniture:
        if (type(entry) is not dict or set(entry)!={'uid','level'} or not integer(entry['uid'])
                or not integer(entry['level']) or entry['uid'] in seen_slots or entry['uid'] not in DATA['furniture_slots']):fail('furniture')
        seen_slots.add(entry['uid']);cfg=DATA['furniture_types'][DATA['furniture_slots'][entry['uid']]]
        level=entry['level']
        if not 1<=level<=len(cfg['skills']):fail('furniture-level')
        storage+=cfg['storage'][level-1];menu_slots+=cfg['sell_max'][level-1]
        for skill_id in rows(cfg['skills'][level-1]):
            skill=_skill(skill_id)
            if skill is not None:active.append(skill)
    cook_type,cost,price=(food.get(k) for k in ('cook_type','cost_time','sell'))
    if any(not integer(v) or v<=0 for v in (cook_type,cost,price)):fail('food')
    speed=rise=popularity=0
    for skill in active:
        kind,params=skill['type'],rows(skill['param'])
        if kind in (1,2):
            if len(params)!=2 or any(not integer(v) for v in params):fail('food-skill-params')
            if params[0] not in (0,cook_type):continue
            if kind==1:speed+=params[1]
            else:rise+=params[1]
        elif kind==4:
            if len(params)!=1 or not integer(params[0]):fail('popular-params')
            popularity+=params[0]
    if speed>=100 or rise<=-100 or any(not 0<=pct<=100 for pct in fatigue.values()):fail('coefficient-range')
    total_popularity=max(0,popularity+dynamic_popularity)
    tick=next(seconds for threshold,seconds in reversed(DATA['settings']['canteen_popular_cost_time']) if total_popularity>=threshold)
    return {'storage':storage,'menu_slots':menu_slots,'popularity':popularity,'tick_seconds':tick,
            'cook_speed_percent':speed,'price_percent':rise,
            'physical_per_tick':Fraction(6000,cost*(100-speed)),
            'price_per_dish':Fraction(price*(100+rise),100),
            'fatigue_per_tick':{hero:Fraction(DATA['settings']['dorm_canteen_fatigue_cost'][0]*pct,10000)
                                for hero,pct in fatigue.items()}}
