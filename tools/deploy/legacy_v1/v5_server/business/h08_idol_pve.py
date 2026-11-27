"""Bounded local-compatible stage 101 producer."""
from copy import deepcopy
import hashlib
import json
import secrets
from v5_server.business import h08_idol_score as score
from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS, SOURCE_SHA256 as ARCHIVE_SOURCE_SHA256

PROVIDER_COMMAND = 58189
DEPENDENCY_PROVIDER_COMMANDS = (58169, 58001)
REPLAY_KEY = (58189, 'idol_pve')
TRANSACTION_KINDS = frozenset(('idol_pve_prepare','idol_pve_finish'))
MUST_COMMIT_KINDS = TRANSACTION_KINDS
NO_TASK_EFFECT = True
REPLAY_TASK_STATE = True
NOTIFY_PROVIDER = False
NOTIFY_PROVIDER_KINDS = frozenset({'idol_pve_finish'})
RPC_SPECS = {
    58186: ('idol_pve_prepare','p58_pb.cs_58186','p58_pb.sc_58187',{'stage_id'},set()),
    58164: ('idol_pve_finish','p58_pb.cs_58164','p58_pb.sc_58165',{'battle_type','acc_event'},set()),
}

# Frozen config slice: BackHomeHeroCfg 1084, IdolPveNpcCfg 903901 and
# IdolTraineeSkillEffectCfg. Attribute/current ownership come from replay.
def _effect(effect_id, axis, percent, duration, trigger):
    return {'id':effect_id,'effect_type':1,'unique':[axis,percent],'object':1,
            'condition':0,'con_param':'','round':duration,'trigger_time':trigger,
            'probability':100,'valid_probability':100}

PLAYER_EFFECT = _effect(10840201,1,20,6,0)
NPC_EFFECTS = [_effect(9039010202,5,10,5,0),_effect(9039010201,4,10,5,3)]
NPC_ATTRS = [220,220,220,240,240]
NPC_WEIGHTS = [20,15,15,25,25]
PLAYER_WEIGHTS = [26,17,23,17,17]
RULES_DOCUMENT = {'version':1, 'scope':'stage101 hero1084; unsupported active skills reject',
                  'score_rules_sha256':score.RULES_SHA256,
                  'source_sha256':{
                    'bundle':'d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
                    'schema':'917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0',
                    'stage':'7b671deab0ea55883a0835a8483b40afcfd67cf4f08b2c0fce409e55b6e3c460',
                    'music':'b72ee6cb80578529a0342bdef20f45b27daa8504924d1d23bc24a1631b658868',
                    'npc':'3297d1ae40f01a59b0c960af83877a9ba7acbb419e309bc594fe5e786df71244',
                    'hero':'dee22f9003e0495f18ee3289fe778c917e882d27b06be032826f642efca813a2',
                    'skill':'3545947e928ee8fac0aa110997aaab0998d5a142b86c2a65fca6fb899ba770bd',
                    'effect':'7ed2595306bae587ca072d734ebf949900a2cbf80326e5d30d663fdad44a6e4c',
                    'settings':'42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81',
                    'chapter':'3648194d1d0b0e91cfa7454410795b9afa0e229a73a2320de4393e667984ce02',
                    'assignment':'732fa4fca90d5422097eac5f947f103dc4c892741d61d869c9dbc6307c097612',
                    'result_ui':'825dda8bcebac02592c6a800040174521b319e747fb30b905fc234cb2c90e6aa',
                    'skill_ui':'b2517e137737b60b82eddd7ca9af3091b17cbca215804f7fb9038c9cee7d6031',
                    'train_ui':'32bc9a5856cd5003a8b43e3195f467485d3af8afc522525ccee8c756c35a1ae6',
                    'action':'3dc9afdde7e2bb920e3cd2ce93cff89fa1a160c359a12470cbe59954f9ddca72',
                    'battle_ui':'60741c8e3d5e1a5234f4ed9c4be627bcf828ff4434dc37f066982e0eb78e537f'},
                  'stage':101,'npc':903901,'rounds':9,'coefficient':20,
                  'player_thresholds':[1000,1400],'player_weights':PLAYER_WEIGHTS,
                  'npc_weights':NPC_WEIGHTS,'npc_attributes':NPC_ATTRS,
                  'player_effect':PLAYER_EFFECT,'npc_effects':NPC_EFFECTS,
                  'selection':'sha256 counter weighted local policy',
                  'snapshot':'freeze validated server-owned 58169 attributes and one local seed per pending battle',
                  'identity':'58169 actor 1084 joins unique 58001 archives_id 1084; home form and actor are independently owned and unlocked',
                  'archive_forms_1084':list(ARCHIVE_HERO_IDS[1084]),
                  'archive_source_sha256':dict(ARCHIVE_SOURCE_SHA256),
                  'identity_capture_sha256':'6f212ced80c6470eeb544ec959af23275c801234aff94d2744953aa04246d4d4',
                  'skin':'current using_skin=0 only; default attacker skin 1084',
                  'settlement':'sum comparison local win 1 loss 2; ties reject',
                  'progress':'best score and clear on win; task progress for existing threshold rows, no rewards',
                  'task_thresholds':{'10101':3400,'10102':3700,'10103':4500},
                  'allowed_finish_event':{'give_flower_times':0,'light_fireworks_times':0,'reinforce_times':[0,1]}}
RULES_SHA256 = hashlib.sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def allowed_targets(values):
    # Stage capability is a fixed config key; ownership is rechecked in replay.
    return {kind:{101} for kind in TRANSACTION_KINDS}


def validate_intent(tx):
    if type(tx) is not dict or set(tx) != {'kind','target_id','items','timestamp','request'}:
        raise ValueError('idol-intent')
    if tx['kind'] not in TRANSACTION_KINDS or type(tx['target_id']) is not int or tx['target_id'] != 101 or tx['items'] != [] or type(tx['timestamp']) is not int or not 1 <= tx['timestamp'] <= 0xffffffff:
        raise ValueError('idol-intent')
    req = tx['request']
    if type(req) is not dict:
        raise ValueError('idol-request')
    if tx['kind'] == 'idol_pve_prepare':
        seed = req.get('seed')
        attrs = req.get('attributes')
        if (set(req) != {'seed','attributes'} or type(seed) is not str or len(seed) != 64
                or any(c not in '0123456789abcdef' for c in seed)
                or type(attrs) is not list or len(attrs) != 5
                or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in attrs)
                or sum(attrs) >= 1400):
            raise ValueError('idol-seed')
    else:
        event = req.get('acc_event')
        if (set(req) != {'battle_type','acc_event'} or type(req['battle_type']) is not int or req['battle_type'] != 3
                or type(event) is not dict or set(event) != {'give_flower_times','light_fireworks_times','reinforce_times'}
                or any(type(v) is not int for v in event.values()) or event['give_flower_times'] != 0
                or event['light_fireworks_times'] != 0 or event['reinforce_times'] not in (0,1)):
            raise ValueError('idol-finish-request')


def make_transaction_for_plan(command, request, now, plan, settings):
    if type(now) is not int or not 1 <= now <= 0xffffffff or type(request) is not dict:
        return None
    if command == 58186:
        if request != {'stage_id':101} or type(request.get('stage_id')) is not int:
            return None
        payload = None
        history = settings['role_transactions']
        if type(history) is list:
            recent = reversed(history)
        else:
            from v5_server.business.h09_history import HistoryView
            if not isinstance(history, HistoryView):
                raise ValueError('idol-history-invalid')
            backend = getattr(history._reader, '__self__', None)
            if backend is None or backend.heads.get('role') != history.head:
                raise ValueError('idol-history-invalid')
            rows = backend.query_latest_facts('role', kinds=['idol_pve_finish', 'idol_pve_prepare'], limit=1)
            recent = iter(list(reversed(history.pending)) + [row for _, row in rows])
        for tx in recent:
            if tx.get('kind') == 'idol_pve_finish':
                break
            if tx.get('kind') == 'idol_pve_prepare':
                payload = deepcopy(tx['request'])
                break
        if payload is None:
            from v5_server.business.h07_account_snapshot import OwnAccountPlan
            _day, _days, initial, sources = plan._daily_sign_snapshot(now,settings,include_role_transactions=False)
            overlays = {}
            own, _balances, _sources, _rewards = plan._role_projection(
                now,settings,initial,sources,provider_overlays=overlays,
                provider_commands={58169,58001})
            seed_values = OwnAccountPlan._role_replay_values(plan,settings,now)
            seed_values.update(overlays)
            attrs = _eligible_attributes(seed_values,own)
            payload = {'seed':secrets.token_hex(32),'attributes':attrs}
        kind = 'idol_pve_prepare'
    elif command == 58164:
        kind, payload = 'idol_pve_finish', deepcopy(request)
    else:
        return None
    tx = {'kind':kind,'target_id':101,'items':[],'timestamp':now,'request':payload}
    try:
        validate_intent(tx)
    except ValueError:
        return None
    return tx


def _settlement(rows, key):
    records = [r[key] for r in rows]
    return {'sum_score':sum(r['sum_score'] for r in records),
            'peculiarity_score':sum(r['peculiarity_score'] for r in records),
            'skill_add_score':sum(max(0,r['skill_score']) for r in records),
            'skill_decrease_score':sum(max(0,-r['skill_score']) for r in records)}


def _eligible_attributes(values, own):
    data = values.get(58169)
    if type(data) is not dict or data.get('attack_hero_id_list') != [1084]:
        raise ValueError('idol-lineup')
    home = values.get(58001,{}).get('backhome_hero',[])
    matches = [x for x in home if type(x) is dict and type(x.get('archives_id')) is int and x['archives_id'] == 1084]
    if len(matches) != 1 or type(matches[0].get('hero_id')) is not int or matches[0]['hero_id'] not in ARCHIVE_HERO_IDS[1084]:
        raise ValueError('idol-backhome-ownership')
    owned = [x for x in own.get('hero_info_list',[]) if type(x) is dict and x.get('unlock') == 1 and x.get('hero_base_info',{}).get('id') == 1084]
    if len(owned) != 1:
        raise ValueError('idol-hero-ownership')
    base_owned = [x for x in own.get('hero_info_list',[]) if type(x) is dict and x.get('unlock') == 1 and x.get('hero_base_info',{}).get('id') == matches[0]['hero_id']]
    if len(base_owned) != 1:
        raise ValueError('idol-home-hero-ownership')
    # Captured 1084 skin_id is the default. Non-default skin mapping is unproven.
    if owned[0]['hero_base_info'].get('using_skin') != 0:
        raise ValueError('idol-skin-unsupported')
    heroes = [h for h in data.get('hero_list',[]) if type(h) is dict and h.get('hero_id') == 1084]
    if len(heroes) != 1:
        raise ValueError('idol-hero-data')
    attrs = heroes[0].get('attribute_list')
    if type(attrs) is not list or len(attrs) != 5 or any(type(v) is not int or not 0 <= v <= 1_000_000 for v in attrs):
        raise ValueError('idol-attributes')
    total = sum(attrs)
    if total >= 1400:
        raise ValueError('idol-active-unsupported')
    return list(attrs)


def _begin(attrs, seed):
    total = sum(attrs)
    player_effects = [PLAYER_EFFECT] if total >= 1000 else []
    score.validate_effects(attrs,player_effects)
    score.validate_effects(NPC_ATTRS,NPC_EFFECTS)
    raw = bytes.fromhex(seed)
    player_styles = score.styles(raw,PLAYER_WEIGHTS,domain='attacker')
    npc_styles = score.styles(raw,NPC_WEIGHTS,domain='defender')
    rounds = []
    for index, (a,b) in enumerate(zip(player_styles,npc_styles),1):
        rounds.append({'round_index':index,
            'attack_user_action':{'atk_style_id':a,'skill_id':0},
            'defend_user_action':{'atk_style_id':b,'skill_id':0},
            'attack_user_score':score.score_round(attrs,player_effects,index,a),
            'defend_user_score':score.score_round(NPC_ATTRS,NPC_EFFECTS,index,b)})
    attacker = _settlement(rounds,'attack_user_score')
    defender = _settlement(rounds,'defend_user_score')
    if attacker['sum_score'] == defender['sum_score']:
        raise ValueError('idol-tie-unsupported')
    return {'seed':seed,'attacker':attacker,'defender':defender,'win':attacker['sum_score'] > defender['sum_score'],
            'response':{'result':0,'attacker_skin_id':1084,'defender_skin_id':903901,
              'prepare_info':{'attacker_active_buff_list':[x['id'] for x in player_effects],
                              'defender_active_buff_list':[x['id'] for x in NPC_EFFECTS]},'round_list':rounds}}


class Projector:
    PROVIDER_COMMAND = PROVIDER_COMMAND
    def __init__(self, values):
        self._provider = deepcopy(values[PROVIDER_COMMAND])
        self._pending = None
        self._response = None
        self._changed = False

    def apply(self, tx, own, values, balances, sources):
        validate_intent(tx)
        if tx['kind'] == 'idol_pve_prepare':
            if self._pending is None:
                self._pending = _begin(tx['request']['attributes'], tx['request']['seed'])
                self._changed = True
            elif self._pending['seed'] == tx['request']['seed']:
                self._changed = False
            else:
                raise ValueError('idol-pending-conflict')
            self._response = deepcopy(self._pending['response'])
        else:
            if self._pending is None:
                raise ValueError('idol-no-pending')
            pending = self._pending
            self._response = {'result':0,'battle_result':1 if pending['win'] else 2,
                              'attacker_data':pending['attacker'],'defender_data':pending['defender']}
            # Checkpoint roots may be borrowed read-only; replace before edit.
            self._provider = deepcopy(self._provider)
            chapters = self._provider.get('chapter_list',[])
            matches = [stage for c in chapters if c.get('chapter_id') == 1 for stage in c.get('stage_list',[]) if stage.get('stage_id') == 101]
            if len(matches) != 1 or type(matches[0].get('score')) is not int or type(matches[0].get('is_clear')) is not bool:
                raise ValueError('idol-progress')
            matches[0]['score'] = max(matches[0]['score'],pending['attacker']['sum_score'])
            matches[0]['is_clear'] = matches[0]['is_clear'] or pending['win']
            self._pending = None
            self._changed = True
        return []

    def replay_into(self, values):
        values[PROVIDER_COMMAND] = self._provider
        return values

    def render_into(self, values):
        values[PROVIDER_COMMAND] = deepcopy(self._provider)
        return values

    def private_response_dto(self):
        return {'private_state_changed':self._changed,'response':deepcopy(self._response)}

    def preview(self, transaction, own, values, *, shared=False):
        projected = deepcopy(self)
        projected.apply(transaction, own, values, {}, {})
        return projected, deepcopy(own), {}, {}


def task_progress_for_projector(transaction, projector):
    if transaction['kind'] != 'idol_pve_finish':
        return {}
    result = projector._response
    if type(result) is not dict or result.get('result') != 0:
        raise ValueError('idol-task-result')
    points = result['attacker_data']['sum_score']
    return {task_id:1 for task_id,threshold in ((10101,3400),(10102,3700),(10103,4500)) if points >= threshold}


def response_for_transition(command, request, transaction, dto):
    if type(dto) is not dict or set(dto) != {'private_state_changed','response'} or type(dto['private_state_changed']) is not bool or type(dto['response']) is not dict:
        raise ValueError('idol-dto')
    return deepcopy(dto['response'])


def validate_response(command, request, response):
    if command == 58186:
        return type(response) is dict and set(response) == {'result','attacker_skin_id','defender_skin_id','prepare_info','round_list'} and response['result'] == 0 and len(response['round_list']) == 9
    if command == 58164:
        return type(response) is dict and set(response) == {'result','battle_result','attacker_data','defender_data'} and response['result'] == 0 and response['battle_result'] in (1,2)
    return False


def failure_response(command, request, result):
    if command == 58186:
        return {'result':result,'attacker_skin_id':0,'defender_skin_id':0,'prepare_info':{'attacker_active_buff_list':[],'defender_active_buff_list':[]},'round_list':[]}
    return {'result':result,'battle_result':0}
