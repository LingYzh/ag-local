"""Pure staff eligibility; a displayed home form never grants a hero."""
from hashlib import sha256
import json
from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS, SOURCE_SHA256 as ARCHIVE_SOURCES
from v5_server.business.h07_hero_fragment_exchange import HERO_FRAGMENT_RULES, RULES_SHA256 as HERO_RULES_SHA256
from v5_server.business import h09_backhome_skills as skills

_FORM_ARCHIVE={form:archive for archive,forms in ARCHIVE_HERO_IDS.items() for form in forms}
PUBLIC_HALL_ID=5
PUBLIC_HALL_CAPACITY=skills.DATA['settings']['dorm_lobby_hero_max'][0]
RULES_DOCUMENT={'version':1,'archive_sources':dict(ARCHIVE_SOURCES),'hero_rules_sha256':HERO_RULES_SHA256,
    'home_skill_rules_sha256':skills.RULES_SHA256,
    'public_hall_id':PUBLIC_HALL_ID,
    'public_hall_capacity':PUBLIC_HALL_CAPACITY,
    'public_hall_source_sha256':{'BackHomeCfg':skills.DATA['sources']['BackHomeCfg'],
                                 'GameSetting':skills.DATA['sources']['GameSetting']},
    'identity':'staff form is a fixed BackHome form of an archive with at least one actually owned and unlocked private=0 form; selection never grants ownership',
    'eligibility':'NPC only configured job; human archive unlocked, fatigue>=1, no other job, selected entrust or training occupancy; no private room mutation',
    'same_job':'same form may be idempotent; a different form from the same already employed archive is unavailable',
    'source':'fixed 307/321 RestaurantJobSetView, CanteenAction, DormHeroTools and explicit local policy'}
RULES_SHA256=sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def _result(form,archive,reason):
    return {'allowed':reason is None,'form_id':form,'archive_id':archive,'reason':reason}

def _archive(ident):
    if ident in ARCHIVE_HERO_IDS:return ident
    return _FORM_ARCHIVE.get(ident)

def staff_eligibility(own,home,idol,job,form):
    """Return a detached eligibility result; all account inputs are read-only."""
    if (type(job) is not int or job not in (1,2,3) or type(form) is not int or form<=0
            or type(own) is not dict or type(home) is not dict or type(idol) is not dict):
        return _result(form,None,'input-invalid')
    canteens=home.get('canteens')
    if type(canteens) is not list:return _result(form,None,'canteen-unavailable')
    halls=[r for r in canteens if type(r) is dict and r.get('id')==4]
    if len(halls)!=1 or type(halls[0].get('careers',[])) is not list or type(halls[0].get('entrust',[])) is not list:
        return _result(form,None,'canteen-unavailable')
    npc=skills.DATA['npcs'].get(form)
    if npc is not None:
        return _result(form,None,None if npc['job']==job else 'npc-job-mismatch')
    archive=_FORM_ARCHIVE.get(form)
    if archive is None or form not in skills.DATA['heroes']:
        return _result(form,None,'form-unavailable')
    entries=own.get('hero_info_list')
    if type(entries) is not list:return _result(form,archive,'own-unavailable')
    owned=[]
    for row in entries:
        if type(row) is not dict or type(row.get('hero_base_info')) is not dict:continue
        hero=row['hero_base_info'].get('id');unlock=row.get('unlock')
        if (type(hero) is int and type(unlock) is int and unlock==1 and _FORM_ARCHIVE.get(hero)==archive
                and hero in HERO_FRAGMENT_RULES and HERO_FRAGMENT_RULES[hero][1]==0):owned.append(hero)
    if not owned:return _result(form,archive,'archive-not-owned')
    heroes=home.get('backhome_hero')
    if type(heroes) is not list:return _result(form,archive,'home-unavailable')
    matches=[row for row in heroes if type(row) is dict and row.get('archives_id')==archive]
    if len(matches)!=1:return _result(form,archive,'archive-unavailable')
    row=matches[0]
    if type(row.get('is_lock')) is not int or row['is_lock']!=0:return _result(form,archive,'archive-locked')
    if type(row.get('fatigue')) is not int or not 1<=row['fatigue']<=0xffffffff:
        return _result(form,archive,'fatigue-low')
    seen_jobs=set()
    for career in halls[0].get('careers',[]):
        if (type(career) is not dict or type(career.get('type')) is not int or career['type'] not in (1,2,3)
                or career['type'] in seen_jobs or type(career.get('hero_id')) is not int or career['hero_id']<0):
            return _result(form,archive,'career-invalid')
        seen_jobs.add(career['type'])
        other=career['hero_id']
        if _archive(other)==archive:
            if career['type']!=job:return _result(form,archive,'other-job')
            if other!=form:return _result(form,archive,'same-archive-other-form-employed')
    for task in halls[0].get('entrust',[]):
        if type(task) is not dict or type(task.get('hero_list',[])) is not list:
            return _result(form,archive,'entrust-invalid')
        if any(type(other) is not int for other in task.get('hero_list',[])):
            return _result(form,archive,'entrust-invalid')
        if any(_archive(other)==archive for other in task.get('hero_list',[])):
            return _result(form,archive,'entrust-selected')
    positions=idol.get('hero_pos_list',[])
    if (type(idol.get('exercise_times_info')) is not dict or type(idol.get('pvp_stage_info')) is not dict
            or type(positions) is not list):return _result(form,archive,'training-unavailable')
    for position in positions:
        if type(position) is not dict or type(position.get('hero_id')) is not int:
            return _result(form,archive,'training-invalid')
        if _archive(position['hero_id'])==archive:return _result(form,archive,'training-occupied')
    return _result(form,archive,None)
