"""Bounded first clear of the captured hero-teaching stage."""
from copy import deepcopy
from hashlib import sha256
import json
from . import h09_teaching_owner as teaching

PROVIDER_COMMAND = 47003
EXTRA_PROVIDER_COMMANDS = (47001,)
TRANSACTION_KINDS = frozenset({'hero_trial_first_clear', teaching.KIND})
TASK_TRANSACTION_KINDS = TRANSACTION_KINDS
NO_TASK_EFFECT = True
RPC_SPECS = {}
STAGE = 4031170
HERO = 1170
REWARDS = ({'id': 1, 'num': 30}, {'id': 2, 'num': 3000})
RULES_DOCUMENT = {
    'version': 1, 'stage': STAGE, 'hero': HERO, 'npc': 117001,
    'entry': {'type': 13, 'activity_id': 0, 'battle_times': 1, 'index': 0,
              'battle_vs': 305, 'owner_id': 0, 'hero_type': 2,
              'cooperate_unique_skill_id': 0, 'cooperate_unique_skill_level': 1,
              'mimir_id': 0, 'mimir_hero_id': 0, 'restart': 0},
    'npc_card': {'level': 80, 'star': 600, 'exp': 752610,
                 'skills': [1170101, 1170201, 1170202, 1170203, 1170209, 1170305],
                 'skill_levels': [35, 35, 35, 35, 35, 1], 'weapon_exp': 99800,
                 'weapon_breakthrough': 4, 'skin': 1170, 'break_level': 6,
                 'weapon_module_level': 0, 'servant_id': 0, 'servant_stage': 0,
                 'servant_uid': 0, 'intensify_levels': [0, 0, 0, 0, 0],
                 'battle_skin': 0, 'dorm_level': 0, 'main_damage_type': 4},
    'cost': 0, 'rewards': list(REWARDS), 'progress_provider': 47003,
    'progress': {'hero_id': HERO, 'stage_id': STAGE, 'clear_times': 1},
    'policy': ('first victory grants once; repeat entry permitted; captured outcome 3 '
               'returns zero clear/drop with no save write; other unproven outcomes rejected; replay cached'),
    'combat_clear_tasks': [6002, 6004],
    'sources_sha256': {
        'stage_cfg': '6f90499c25e85b34b796fd24941d8a5d05d083258073f4f78eac5a670581bf42',
        'decoded': 'c7e1e8fe9813efa152696d013c36abcb22e47d44c5d36f3a7fc04816871d5557',
        'hero_teach_template': '58214bb3d63f17ec05bea62dcfd52e5ea2243bfbbce1ccd3a1b79ce5cdac36f8',
        'hero_teach_trace': 'c041a6b969632c556e8cb211a3b8b38b5e246d4c6adf8ce498f0f7ac0cff20fa',
        'base_stage_template': '3caa64ce83892c9ed3f0779c4a042f2432bc75f04d3e97fa9831160dd5da38f1',
        'base_stage_trace': 'd7f008fabf75e62eb468da5cc6f60376b28f8dfa9f13e05d917678d1dac824e8',
        'stage_factory': 'ed67ab807a6490249d2727558e1009751314d5e5011b96cd1b786fe893e0449f',
        'stage_factory_trace': 'f6be19488341d96b056a9f2bade70c92e33c1d020e61898a74176c473e0916fe',
    },
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(',', ':'),
                                  ensure_ascii=True).encode('ascii')).hexdigest()
LEGACY_RULES_SHA256 = RULES_SHA256
RULES_DOCUMENT = {'version': 2, 'legacy_captured_rules_sha256': LEGACY_RULES_SHA256,
    'teaching_rules_sha256': teaching.RULES_SHA256,
    'owner': 'one47003 Projector with optional47001; old first intent and35-skill player unchanged',
    'repeat': 'SQL4031170 after original first may use teaching lease without first drops'}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(',', ':'),
                                  ensure_ascii=True).encode('ascii')).hexdigest()


def validate_intent(tx):
    if type(tx) is dict and tx.get('kind') == teaching.KIND:
        return teaching.validate_intent(tx)
    if (type(tx) is not dict or set(tx) != {'kind', 'target_id', 'items', 'timestamp', 'request'}
            or tx['kind'] != 'hero_trial_first_clear' or type(tx['target_id']) is not int
            or tx['target_id'] != STAGE or tx['items'] != [] or type(tx['items']) is not list
            or type(tx['timestamp']) is not int or not 1 <= tx['timestamp'] <= 0xffffffff
            or type(tx['request']) is not dict or set(tx['request']) != {'battle_id'}
            or type(tx['request']['battle_id']) is not int
            or not 1 <= tx['request']['battle_id'] < 1 << 52):
        raise ValueError('hero-trial-intent-invalid')


def allowed_targets(values):
    known = type(values) is dict and (type(values.get(PROVIDER_COMMAND)) is dict
        or values.get(0) == {'fresh_policy_version': 10})
    result = {'hero_trial_first_clear': {STAGE} if known else set()}
    result.update(teaching.allowed_targets(values if type(values) is dict else {}))
    return result


def make_transaction(battle_id, now):
    tx = {'kind': 'hero_trial_first_clear', 'target_id': STAGE, 'items': [],
          'timestamp': now, 'request': {'battle_id': battle_id}}
    validate_intent(tx)
    return tx


def _rows(provider):
    if type(provider) is not dict or type(provider.get('hero_teaching_list')) is not list:
        raise ValueError('hero-trial-provider-invalid')
    rows = provider['hero_teaching_list']
    ids = set()
    for row in rows:
        if (type(row) is not dict or type(row.get('hero_id')) is not int
                or row['hero_id'] <= 0 or row['hero_id'] in ids
                or type(row.get('stage_list', [])) is not list):
            raise ValueError('hero-trial-provider-invalid')
        ids.add(row['hero_id'])
        stages = set()
        for stage in row.get('stage_list', []):
            if (type(stage) is not dict or type(stage.get('id')) is not int
                    or stage['id'] <= 0 or stage['id'] in stages
                    or type(stage.get('clear_times')) is not int
                    or not 0 <= stage['clear_times'] <= 0xffffffff):
                raise ValueError('hero-trial-progress-invalid')
            stages.add(stage['id'])
    return rows


def can_enter(values):
    """Return first-clear eligibility (repeat teaching entry is also permitted)."""
    rows = _rows(values.get(PROVIDER_COMMAND) if type(values) is dict else None)
    return not any(stage['id'] == STAGE and stage['clear_times'] > 0
                   for row in rows if row['hero_id'] == HERO
                   for stage in row.get('stage_list', []))


def validate_entry_state(values):
    _rows(values.get(PROVIDER_COMMAND) if type(values) is dict else None)


def task_progress(transaction, refunds):
    validate_intent(transaction)
    if transaction['kind'] == teaching.KIND:
        return {}
    return {6002: 1, 6004: 1}


class Projector:
    def __init__(self, values):
        self._provider = deepcopy(values.get(PROVIDER_COMMAND)) if type(values) is dict else None
        if type(values) is dict and (47001 in values or values.get(0) == {'fresh_policy_version': 10}):
            teaching.bootstrap(self, values)

    def preview(self, transaction, own, values, *, shared=False):
        if type(transaction) is dict and transaction.get('kind') == teaching.KIND:
            return teaching.preview(self, transaction, own, values, shared)
        validate_intent(transaction)
        if type(own) is not dict or type(values) is not dict:
            raise ValueError('hero-trial-projection-invalid')
        provider = deepcopy(self._provider)
        if not can_enter({PROVIDER_COMMAND: provider}):
            raise ValueError('hero-trial-already-cleared')
        rows = _rows(provider)
        row = next((r for r in rows if r['hero_id'] == HERO), None)
        if row is None:
            row = {'hero_id': HERO, 'stage_list': []}
            rows.append(row)
        stages = row.setdefault('stage_list', [])
        stage = next((s for s in stages if s['id'] == STAGE), None)
        if stage is None:
            stages.append({'id': STAGE, 'clear_times': 1})
        else:
            stage['clear_times'] = 1
        trial = deepcopy(self)
        trial._provider = provider
        return trial, own if shared else deepcopy(own), {}, {}

    def apply(self, transaction, own, values, balances, sources):
        if type(transaction) is dict and transaction.get('kind') == teaching.KIND:
            return teaching.apply(self, transaction, own, values, balances, sources)
        if type(balances) is not dict or type(sources) is not dict or balances is sources:
            raise ValueError('hero-trial-wallet-invalid')
        trial, _, _, _ = self.preview(transaction, own, values, shared=True)
        provider = values.get(15009)
        if type(provider) is not dict or type(provider.get('currency_list')) is not list:
            raise ValueError('hero-trial-wallet-provider-missing')
        next_balances, next_sources = dict(balances), dict(sources)
        for reward in REWARDS:
            ident, amount = reward['id'], reward['num']
            if (ident in next_balances) != (ident in next_sources):
                raise ValueError('hero-trial-wallet-source-missing')
            if ident in next_sources and next_sources[ident] != 15009:
                raise ValueError('hero-trial-wallet-source-conflict')
            current = next_balances.get(ident, 0)
            if type(current) is not int or not 0 <= current <= 0xffffffff - amount:
                raise ValueError('hero-trial-wallet-overflow')
            next_balances[ident], next_sources[ident] = current + amount, 15009
        balances.clear(); balances.update(next_balances)
        sources.clear(); sources.update(next_sources)
        self._provider = trial._provider
        return deepcopy(list(REWARDS))

    def render_into(self, values):
        return teaching.render_into(self, values)

    def replay_into(self, values):
        return teaching.render_into(self, values)
