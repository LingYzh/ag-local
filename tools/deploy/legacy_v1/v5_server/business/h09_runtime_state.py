"""Materialized role/task boundaries for SQLite-backed game state.

The legacy reducers remain the transition implementation for a bounded new
tail. Committed prefixes are restored from typed state, never scanned/hashed.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
import threading
from weakref import WeakKeyDictionary, ref

from v5_server.business.h09_history import HistoryView, PersistentMapView, PersistentSetView
from v5_server.business.h09_sqlite_store import canonical, parse, StoreError

_RUNTIMES = WeakKeyDictionary()


def lookup_runtime(history):
    owner = getattr(getattr(history, '_reader', None), '__self__', None)
    value = _RUNTIMES.get(owner)
    return None if value is None else value()


class RewardRows:
    """Indexed committed reward rows plus at most one RPC's candidate tail."""
    def __init__(self,index,count,*,namespace='role.rewards',tail=()):
        if type(count) is not int or count < 0 or namespace != 'role.rewards':
            raise ValueError('reward-rows-invalid')
        self._index = index
        self._count = count
        self.namespace = namespace
        self._tail = list(tail)

    @classmethod
    def from_store(cls,store,count,*,namespace='role.rewards'):
        index = store.index_map(namespace)
        if len(index) != count:
            raise ValueError('reward-rows-count-invalid')
        return cls(index,count,namespace=namespace)

    @property
    def logical_count(self):
        return len(self)

    @property
    def pending(self):
        return deepcopy(self._tail)

    def __len__(self):
        return self._count + len(self._tail)

    def __getitem__(self,key):
        if isinstance(key,slice):
            start,stop,step = key.indices(len(self))
            if stop - start > 128:
                raise ValueError('reward-history-page-too-large')
            return [self[i] for i in range(start,stop,step)]
        index = key + len(self) if key < 0 else key
        if not 0 <= index < len(self):
            raise IndexError('reward row index out of range')
        if index >= self._count:
            return deepcopy(self._tail[index - self._count])
        if self._index is None:
            raise ValueError('reward-rows-not-bound')
        return self._index[index + 1]

    def append(self,value):
        if len(self._tail) >= 128:
            raise ValueError('reward-candidate-too-large')
        self._tail.append(deepcopy(value))

    def __deepcopy__(self,memo):
        result = type(self)(self._index,self._count,namespace=self.namespace)
        memo[id(self)] = result
        result._tail = deepcopy(self._tail,memo)
        return result


def copy_index(value):
    return deepcopy(value) if isinstance(value,(PersistentMapView,PersistentSetView)) else type(value)(value)


def mutation_receipts(rows):
    """Adapt validated extraction provenance to the closed writer contract."""
    if type(rows) is not list:
        raise ValueError('sqlite-receipt-transition-invalid')
    result = []
    for row in rows:
        if (type(row) is not dict or set(row) != {'key','family','input_sha256','source','result','origin'}
                or row['origin'] != 'mutation'):
            raise ValueError('sqlite-receipt-transition-invalid')
        result.append({key:value for key,value in row.items() if key != 'origin'})
    return result


def _field_values(settings):
    return {key:value for key,value in settings.items()
            if key not in {'revision','format_version','binding','role_transactions',
                           'daily_sign_claims','seven_day_sign_claims','monthly_card_claims',
                           'skins','battle_skins'}}


def _small_key(settings):
    histories = []
    for field in ('role_transactions','daily_sign_claims','seven_day_sign_claims','monthly_card_claims'):
        history = settings[field]
        if not isinstance(history,HistoryView):
            raise ValueError('sqlite-history-required')
        histories.append((history.token,history.pending))
    return sha256(canonical([histories,_field_values(settings)])).hexdigest()


class RuntimeCheckpoint:
    strict = True
    def __init__(self,runtime,kind):
        self.runtime,self.kind = runtime,kind
        self._entries = {}
        self._entry = None

    @property
    def prior_time(self):
        return self.runtime.role_state['prior_time']

    @staticmethod
    def _readonly_memo(state):
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint
        return ReplayCheckpoint._readonly_memo(state)

    def restore(self,context,ledger,now,*,read_only=False):
        if not isinstance(ledger,HistoryView):
            raise ValueError('sqlite-history-required')
        settings = dict(self.runtime.store.snapshot(),**context.get('settings',{}))
        settings['role_transactions'] = ledger
        key = _small_key(settings)
        entry = self._entries.get(key)
        if entry is None:
            state = self.runtime.base_state(self.kind,settings,now)
            count = ledger.head.count
            entry = (state,count,{}, {})
            self._entries[key] = entry
        state,count,indexes,proofs = entry
        if self.kind == 'role':
            # Each preview branch owns its uncommitted index/proof overlays.
            # A failed or abandoned branch must never affect another request.
            self.runtime._candidate_indexes = deepcopy(indexes)
            self.runtime.event_proofs = deepcopy(proofs)
        if ledger.head.commit_id != self.runtime.store.commit_id or count > len(ledger):
            raise ValueError('sqlite-checkpoint-lineage-invalid')
        if state.get('prior_time',0) > now:
            raise ValueError('sqlite-checkpoint-future')
        self._entry = (key,None,None,state,None)
        return (state if read_only else deepcopy(state,self._readonly_memo(state))),count

    def remember(self,context,ledger,state):
        settings = dict(self.runtime.store.snapshot(),**context.get('settings',{}))
        settings['role_transactions'] = ledger
        key = _small_key(settings)
        frozen,indexes,proofs = deepcopy((state,
            self.runtime._candidate_indexes if self.kind == 'role' else {},
            self.runtime.event_proofs if self.kind == 'role' else {}),self._readonly_memo(state))
        self._entries[key] = (frozen,len(ledger),indexes,proofs)
        self._entry = (key,None,None,frozen,None)
        while len(self._entries) > 4:
            self._entries.pop(next(iter(self._entries)))

    def clear(self):
        self._entries.clear()
        self._entry = None


class SQLiteRuntimeState:
    def __init__(self,plan,store):
        from v5_server.business.h09_state_codec import StateCodec
        from v5_server.business.h09_state_parts import StateParts
        from v5_server.business.h07_role_transactions import RULES_SHA256
        self.plan,self.store = plan,store
        externals = {'protocol_codec':plan._codec}
        externals.update({f'seed:{i}:{row["command"]}':row['values']
                         for i,row in enumerate(plan._seed['records'])})
        self.codec = StateCodec(externals=externals,store=store)
        header = store.initial_checkpoint_header()
        if header is None or header['context_sha256'] != self.codec.manifest_sha256:
            raise ValueError('sqlite-initial-checkpoint-missing-or-incompatible')
        self.parts = StateParts(self.codec)
        self.rules = RULES_SHA256
        self._active_settings = None
        self.event_proofs = {}
        self._candidate_indexes = {}
        self._actual_login_candidate = None
        self._actual_login_candidate_owner = None
        self.role_checkpoint = RuntimeCheckpoint(self,'role')
        self.task_checkpoint = RuntimeCheckpoint(self,'task')
        self.reload()
        _RUNTIMES[store] = ref(self)

    def reload(self):
        states = {}
        self.domain_payloads = {}
        for domain in ('runtime-state','claims','fields'):
            saved = self.store.load_domain(domain,require_current=True)
            if (saved is None or saved['version'] != 1 or saved['ruleset_id'] != self.rules
                    or saved['context_sha256'] != self.codec.manifest_sha256
                    or saved['frontier'] != {key:head.count for key,head in self.store.heads.items()}):
                raise ValueError('sqlite-domain-manifest-incompatible')
            states[domain] = saved['payload'] if domain == 'runtime-state' else json.loads(saved['payload'])
            self.domain_payloads[domain] = saved['payload']
        self.parts_hashes = {}
        def load_part(name):
            saved = self.store.load_domain('state:' + name)
            if (saved is None or saved['version'] != 1 or saved['ruleset_id'] != self.rules
                    or saved['context_sha256'] != self.codec.manifest_sha256):
                raise ValueError('sqlite-state-part-incompatible')
            self.parts_hashes[name] = sha256(saved['payload']).hexdigest()
            self.domain_payloads['state:' + name] = saved['payload']
            return saved['payload']
        self.role_state,self.task_state = self.parts.decode(states['runtime-state'],load_part)
        bind_battle_indexes(self.role_state,self.store)
        navigation = self.store.load_domain('navigation')
        if navigation is None:
            # Pre-activation candidates stored this immutable catalog inside
            # the mail projector. Production imports also store it explicitly,
            # including accounts which have never claimed a mail attachment.
            mail = self.role_state.get('mail_projector')
            if mail is None:
                raise ValueError('sqlite-navigation-state-missing')
            self.navigation_catalog = mail._catalog
        else:
            if (navigation['version'] != 1 or navigation['ruleset_id'] != self.rules
                    or navigation['context_sha256'] != self.codec.manifest_sha256):
                raise ValueError('sqlite-navigation-state-incompatible')
            self.navigation_catalog = self.codec.decode(navigation['payload'],validate_root=False)
            self.domain_payloads['navigation'] = navigation['payload']
        metadata = self.store.load_domain('metadata',require_current=True)
        if metadata is None:
            raise ValueError('sqlite-metadata-state-missing')
        self.domain_payloads['metadata'] = metadata['payload']
        self.manifest_hash = sha256(states['runtime-state']).hexdigest()
        self.manifest_payload = states['runtime-state']
        self.claims,self.fields = states['claims'],states['fields']
        self._reload_actual_login()
        self.role_checkpoint.clear()
        self.task_checkpoint.clear()

    def _seed_actual_login_provider(self):
        return next((row['values'] for row in self.plan._seed['records']
                     if row['command'] == 17027), None)

    def _reload_actual_login(self):
        from v5_server.business import h09_actual_login as actual
        head = self.store.heads.get('login')
        if head is None:
            raise ValueError('sqlite-actual-login-head-missing')
        saved = self.store.load_domain('actual-login')
        if saved is None:
            if head.count:
                raise ValueError('sqlite-actual-login-domain-missing')
            self.actual_login_state = actual.initialize(
                self._seed_actual_login_provider(),
                self.plan._claim_day_start(self.plan._daily_sign_seed_day),
                self.plan._seed['format_version'] == 6)
            return
        if (saved['version'] != 1 or saved['ruleset_id'] != actual.RULES_SHA256
                or saved['context_sha256'] != self.codec.manifest_sha256
                or type(saved['frontier']) is not dict
                or set(saved['frontier']) != set(self.store.heads)
                or any(type(value) is not int or not 0 <= value <= self.store.heads[key].count
                       for key,value in saved['frontier'].items())
                or saved['frontier'].get('login') != head.count):
            raise ValueError('sqlite-actual-login-domain-incompatible')
        decoded = parse(saved['payload'])
        if canonical(decoded) != saved['payload']:
            raise ValueError('sqlite-actual-login-domain-invalid')
        state = actual.validate(decoded)
        if head.count:
            row = next(self.store.read_history(head,head.count - 1,1))
            keys = {'kind','timestamp','logical_day','before','after','version'}
            if (type(row) is not dict or set(row) != keys or row['kind'] != 'actual_login'
                    or actual.logical_day(row['timestamp']) != row['logical_day']
                    or row['logical_day'] != state['last_observed_day']
                    or type(row['before']) is not int or type(row['after']) is not int
                    or row['before'] < 0 or row['after'] - row['before'] not in (0,1)
                    or row['after'] != state['login_days']
                    or type(row['version']) is not int or row['version'] != state['business_version']):
                raise ValueError('sqlite-actual-login-fact-invalid')
            key = canonical(actual.receipt_key(row['logical_day'])).decode('ascii')
            receipt = self.store.receipt(key)
            # Bind the receipt to the precise committed login fact.
            source = self.store.receipt_provenance(key)
            fact = {key:row[key] for key in ('logical_day','before','after','version')}
            if (source != {'origin':'mutation','source':('login',head.count)}
                    or receipt is None or receipt['family'] != 'actual_login'
                    or receipt['input_sha256'] != sha256(canonical(row)).hexdigest()
                    or canonical(receipt['result']) != canonical(fact)):
                raise ValueError('sqlite-actual-login-receipt-invalid')
        elif state['last_observed_day'] is not None:
            raise ValueError('sqlite-actual-login-fact-missing')
        self.actual_login_state = state
        self.domain_payloads['actual-login'] = saved['payload']

    def actual_login_provider(self,provider=None):
        from v5_server.business.h09_actual_login import overlay
        if provider is None:
            projector = self.role_state.get('gear_projectors',{}).get(17027)
            provider = getattr(projector,'_provider',None) if projector is not None else None
            if provider is None:
                provider = self._seed_actual_login_provider()
        state = (self._actual_login_candidate if self._actual_login_candidate is not None
                 and getattr(self,'_actual_login_candidate_owner',None) == threading.get_ident()
                 else self.actual_login_state)
        return overlay(state,provider)

    def activate(self,settings):
        self._active_settings = settings

    def observe_transition(self,position,transaction,before,after,values):
        relative = position - self.store.heads['role'].count
        self.event_proofs[('role',relative)] = {
            'before_projector':before,'after_projector':after,'values':values}

    def bind_projector(self,module,projector):
        if module.__name__.rsplit('.',1)[-1] == 'h08_accumulate_sign':
            projector._provider = self.actual_login_provider(getattr(projector,'_provider',None))
        domains = {'h08_story_replay':'story','h08_equip_battles':'equipment',
                   'h08_resource_battles':'resource','h08_joint_rotation':'joint',
                   'h08_seizure_rewards':'seizure_score'}
        domain = domains.get(module.__name__.rsplit('.',1)[-1])
        from v5_server.business.h07_gear_rpc import projector_key
        path = 'role.gear.' + str(projector_key(module))
        for field,kind in (('_settled_battles','map'),('_reserved_ids','set'),('_claimed','set'),('_deleted','set')):
            value = getattr(projector,field,None)
            if value is None:
                continue
            canonical = 'settled-battles:' + domain if field == '_settled_battles' and domain else None
            self._bind_index(path,projector,field,kind,canonical)

    def _bind_index(self,path,projector,field,kind,namespace=None):
        value = getattr(projector,field,None)
        if not isinstance(value,(PersistentMapView,PersistentSetView)) and type(value) is not (dict if kind == 'map' else set):
            return
        namespace = namespace or (value.namespace if isinstance(value,(PersistentMapView,PersistentSetView))
                                  else state_index_namespace(path,projector,field))
        if namespace in self._candidate_indexes:
            view = self._candidate_indexes[namespace]
        elif isinstance(value,(PersistentMapView,PersistentSetView)) and value.namespace == namespace:
            view = value
        else:
            view = self.store.index_map(namespace) if kind == 'map' else self.store.index_set(namespace)
            if type(value) is dict:
                for key,item in value.items():
                    view[key] = item
            elif type(value) is set:
                view.update(value)
        setattr(projector,field,view)
        self._candidate_indexes[namespace] = view

    def accept_projector(self,module,projector):
        for field in ('_settled_battles','_reserved_ids','_claimed','_deleted'):
            view = getattr(projector,field,None)
            if isinstance(view,(PersistentMapView,PersistentSetView)):
                self._candidate_indexes[view.namespace] = view

    def base_state(self,kind,settings,now):
        source = self.role_state if kind == 'role' else self.task_state
        state = deepcopy(source,RuntimeCheckpoint._readonly_memo(source))
        if kind == 'role':
            _summary,gains = self.claim_summary(settings,self.plan._logical_daily_sign_day(now))
            for item_id,amount in gains:
                provider,balance = self.plan._sign_reward_balance(
                    state['balances'],state['sources'],item_id,amount,'sqlite-sign-balance-invalid')
                state['balances'][item_id],state['sources'][item_id] = balance,provider
            self._apply_fields(state['own'],settings)
            if state.get('mail_projector') is not None:
                state['mail_projector']._catalog = self.catalog_for(settings)
        return state

    def _apply_fields(self,own,settings):
        """Apply only new non-ledger progress; never reset trained trust state."""
        previous = self.fields
        archives = {row['archive_id']:row for row in own.get('archives',[])}
        for ident,slots in settings.get('archive_text_reads',{}).items():
            added = set(slots) - set(previous.get('archive_text_reads',{}).get(ident,[]))
            if added and int(ident) in archives:
                row = archives[int(ident)]
                row['text_list'] = sorted(set(row.get('text_list',[])) | added)
        if settings.get('favorite_overrides',{}) != previous.get('favorite_overrides',{}):
            favorites = set(self.plan._initial_favorites)
            for ident,enabled in settings.get('favorite_overrides',{}).items():
                favorites.add(int(ident)) if enabled else favorites.discard(int(ident))
            own['favorites'] = sorted(favorites)
        heroes = {row['hero_base_info']['id']:row for row in own.get('hero_info_list',[])}
        for ident,mood in settings.get('trust_unlocks',{}).items():
            if ident in previous.get('trust_unlocks',{}):
                continue
            hero = heroes.get(int(ident))
            if hero is None or hero.get('trust',{}).get('level',0) != 0:
                raise ValueError('sqlite-trust-unlock-invalid')
            trust = hero.setdefault('trust',{})
            trust.update(level=1,exp=0,mood=mood)
        catalog = self.plan._progression_catalog
        for ident,groups in settings.get('relation_unlocks',{}).items():
            added = set(groups) - set(previous.get('relation_unlocks',{}).get(ident,[]))
            if not added:
                continue
            row = catalog._relation_index.get(int(ident))
            if row is None or row['hero_id'] not in heroes:
                raise ValueError('sqlite-relation-unlock-invalid')
            tiers = heroes[row['hero_id']].setdefault('trust',{}).setdefault('relation',{}).setdefault('tier_list',[])
            tier = next((x for x in tiers if x['tier'] == row['tier']),None)
            if tier is None:
                tier = {'tier':row['tier'],'upgrade_complete_list':[]}
                tiers.append(tier)
            tier['upgrade_complete_list'] = sorted(set(tier.get('upgrade_complete_list',[])) | added)
        for ident in set(settings.get('story_completions',[])) - set(previous.get('story_completions',[])):
            story = catalog._story_index.get(ident)
            if story is not None and 'super_index' not in story and story['archive_id'] in archives:
                archive = archives[story['archive_id']]
                archive['video_list'] = sorted(set(archive.get('video_list',[])) | {ident})

    def claim_summary(self,settings,logical_day):
        from v5_server.business.h07_continuous_rewards import (
            SEVEN_DAY_ACTIVITY_ID,MONTHLY_CARD_REWARD,reward_for_cumulative_sign)
        from v5_server.business.h07_daily_sign_rewards import reward_for
        result = deepcopy(self.claims)
        gains = []
        for stream,field in (('daily','daily_sign_claims'),('seven','seven_day_sign_claims'),('monthly','monthly_card_claims')):
            for claim in settings[field].pending:
                day = date.fromisoformat(claim['day'])
                if (self.plan._claim_before_seed(day) or day > logical_day
                        or claim['day'] <= result.get(stream + '_latest','')):
                    raise ValueError('sqlite-sign-day-invalid')
                if stream == 'daily':
                    month = claim['day'][:7]
                    ordinal = result['daily_month_counts'].get(month,0) + 1
                    expected = reward_for(day.month,ordinal)
                    result['daily_month_counts'] = {month:ordinal}
                elif stream == 'seven':
                    if claim.get('activity_id') != SEVEN_DAY_ACTIVITY_ID:
                        raise ValueError('sqlite-seven-activity-invalid')
                    expected = reward_for_cumulative_sign(SEVEN_DAY_ACTIVITY_ID,result['seven_count'] + 1)
                    result['seven_count'] += 1
                    result['seven_last'] = self.plan._claim_day_start(day)
                else:
                    seed = self.plan._month_card_seed
                    if (day <= self.plan._daily_sign_seed_day or seed['monthly_card_num'] == 0
                            or seed['monthly_card_timestamp'] < self.plan._claim_day_start(day)):
                        raise ValueError('sqlite-monthly-rights-invalid')
                    expected = MONTHLY_CARD_REWARD
                if expected != (claim['reward_id'],claim['reward_num']):
                    raise ValueError('sqlite-sign-reward-invalid')
                result[stream + '_latest'] = claim['day']
                gains.append(expected)
        if any(value and value > logical_day.isoformat() for key,value in result.items() if key.endswith('_latest')):
            raise ValueError('sqlite-sign-clock-invalid')
        return result,gains

    def daily_snapshot(self,now,settings,*,include_role_transactions=True):
        logical = self.plan._logical_daily_sign_day(now)
        if logical < self.plan._daily_sign_seed_day:
            raise ValueError('daily-sign-clock-before-seed')
        summary,gains = self.claim_summary(settings,logical)
        prefix = logical.isoformat()[:7]
        keys = [f'{prefix}-{day:02}' for day in range(1,32)]
        stored = self.store.index_map('claims.daily').get_many(keys)
        signed = {int(key[-2:]) for key,value in zip(keys,stored,strict=True) if value is not None}
        if (logical.year,logical.month) == (self.plan._daily_sign_seed_day.year,self.plan._daily_sign_seed_day.month):
            signed.update(self.plan._daily_sign_seed_days)
        signed.update(int(row['day'][-2:]) for row in settings['daily_sign_claims'].pending if row['day'].startswith(prefix))
        balances,sources = dict(self.role_state['balances']),dict(self.role_state['sources'])
        for item,amount in gains:
            provider,balance = self.plan._sign_reward_balance(balances,sources,item,amount,'sqlite-sign-balance-invalid')
            balances[item],sources[item] = balance,provider
        if include_role_transactions:
            _own,balances,sources,_rewards = self.plan._role_projection(now,settings,balances,sources)
        return logical,sorted(signed),balances,sources

    def continuous_state(self,logical_day,settings):
        summary,_gains = self.claim_summary(settings,logical_day)
        month_signed = (self.plan._month_card_seed['is_sign'] if logical_day == self.plan._daily_sign_seed_day else 0)
        if self.store.index_map('claims.monthly').get(logical_day.isoformat()) is not None:
            month_signed = 1
        if any(row['day'] == logical_day.isoformat() for row in settings['monthly_card_claims'].pending):
            month_signed = 1
        return summary['seven_count'],summary['seven_last'],month_signed,[]

    def catalog_for(self,settings):
        from copy import copy
        source = self.navigation_catalog
        rows = [row for row in settings['role_transactions'].pending if row['kind'] == 'gm_mail']
        if not rows:
            return source
        result = copy(source)
        for field in ('_inbox','_details','_collect_details'):
            setattr(result,field,deepcopy(getattr(source,field)))
        for field in ('_mail_ids','_initial_mail_reads','_wire_perpetual_mail_ids'):
            setattr(result,field,frozenset(getattr(source,field)))
        for row in rows:
            result._append_gm_mail(row)
        return result

    def shop_read_ids(self,settings,candidates):
        index = self.store.index_set('shop-read-marks')
        return ({ident for ident in candidates if ident in index}
                | {row['target_id'] for row in settings['role_transactions'].pending
                   if row['kind'] == 'shop_read_mark'})

    def _domain(self,payload,frontier):
        return {'version':1,'ruleset_id':self.rules,'context_sha256':self.codec.manifest_sha256,
                'frontier':frontier,'payload':payload}

    def _prepare_fields(self,settings):
        """Closed scalar commands affect settings and, at most, the own DTO.

        No journal tail means no domain transition or clock advancement. These
        commands cannot create references into another checkpoint part.
        """
        own = deepcopy(self.role_state['own'])
        self._apply_fields(own,settings)
        role = dict(self.role_state,own=own)
        payload = self.codec.encode(own,validate_root=False)
        hashes = dict(self.parts_hashes)
        hashes['role.own'] = sha256(payload).hexdigest()
        manifest_doc = json.loads(self.manifest_payload)
        manifest_doc['parts']['role.own'] = hashes['role.own']
        manifest = canonical(manifest_doc)
        frontier = {stream:head.count for stream,head in self.store.heads.items()}
        fields = {key:value for key,value in settings.items() if key not in {
            'format_version','binding','revision','role_transactions','daily_sign_claims',
            'seven_day_sign_claims','monthly_card_claims'}}
        domains = {'runtime-state':self._domain(manifest,frontier),
                   'fields':self._domain(canonical(fields),frontier),
                   'claims':self._domain(canonical(self.claims),frontier),
                   'metadata':self._domain(canonical(self.metadata(role)),frontier)}
        if hashes['role.own'] != self.parts_hashes['role.own']:
            domains['state:role.own'] = self._domain(payload,frontier)
        return {'fields':fields,'domains':domains,'receipts':[],'indexes':[],'effects':{},
                'role':role,'task':self.task_state,'claims':self.claims,
                'part_hashes':hashes,'manifest_hash':sha256(manifest).hexdigest(),
                'manifest_payload':manifest}

    def prepare(self,settings,appended):
        from v5_server.business.h07_task_rewards import project_task_state
        from v5_server.business.h09_receipts import extract_transaction_batch
        if not appended:
            return self._prepare_fields(settings)
        self.activate(settings)
        now = self.plan._now()
        _day,_signed,balances,sources = self.daily_snapshot(now,settings,include_role_transactions=False)
        overlays = {}
        self.plan._role_projection(now,settings,balances,sources,provider_overlays=overlays)
        role = self.role_checkpoint._entry[3]
        values = self.plan._role_replay_values(settings,now)
        project_task_state(values,settings,now,checkpoint=self.task_checkpoint)
        task = self.task_checkpoint._entry[3]
        claims,_gains = self.claim_summary(settings,self.plan._logical_daily_sign_day(now))
        role_results = {('role',index):role['row_rewards'][settings['role_transactions'].head.count + index - 1]
                        for index in range(1,len(appended.get('role',[])) + 1)}
        domain_map = {'story':'h08_story_replay','equipment':'h08_equip_battles',
                      'resource':'h08_resource_battles','joint':'h08_joint_rotation',
                      'seizure_score':'h08_seizure_rewards'}
        battle_updates = {namespace.split(':',1)[1]:view for namespace,view in self._candidate_indexes.items()
                          if namespace.startswith('settled-battles:')}
        for domain,module in domain_map.items():
            projector = next((p for p in role['gear_projectors'].values()
                              if type(p).__module__.endswith('.' + module)),None)
            if projector is not None:
                battle_updates.setdefault(domain,getattr(projector,'_settled_battles',{}))
        highwater = self.store.index_map('role-instance-highwater')
        seed_values = {r['command']:r['values'] for r in self.plan._seed['records']}
        # Generated/legacy-missing seeds have no 17027. Reward identity must use
        # the same authoritative version supplied to the live projector.
        seed_values[17027] = self.actual_login_provider()
        report = extract_transaction_batch(appended,role_results=role_results,
            battle_index_updates=battle_updates,seed_values=seed_values,
            role_highwater={'servant':highwater.get('servant',0),'equipment':highwater.get('equipment',0)},
            event_proofs=self.event_proofs)
        if report['unsupported']:
            raise ValueError('sqlite-receipt-transition-unsupported')
        # The writer supplies mutation provenance; legacy imports retain the
        # extractor's explicit seed/state origin through their separate path.
        receipts = mutation_receipts(report['receipts'])
        indexes = {}
        for item in report['indexes']:
            view = (self.store.index_map(item['namespace']) if item['kind'] == 'map'
                    else self.store.index_set(item['namespace']))
            for key,value in item['entries']:
                if item['kind'] == 'map':
                    view[key] = value
                else:
                    view.add(key)
            indexes[view.namespace] = view
        rewards = self.store.index_map('role.rewards')
        for index,value in enumerate(role['row_rewards'].pending,role['row_rewards']._count + 1):
            rewards[index] = value
        if rewards.pending:
            indexes[rewards.namespace] = rewards
        for stream,rows in appended.items():
            if stream in ('daily','seven','monthly'):
                view = self.store.index_map('claims.' + stream)
                for row in rows:
                    view[row['day']] = row
                indexes[view.namespace] = view
        shop_reads = self.store.index_set('shop-read-marks')
        for row in appended.get('role',[]):
            if row['kind'] == 'shop_read_mark':
                shop_reads.add(row['target_id'])
        if shop_reads.pending:
            indexes[shop_reads.namespace] = shop_reads
        gm_high = self.store.index_map('gm-highwater')
        gm_pending = self.store.index_map('gm-pending-messages')
        gm_order = self.store.index_map('gm-view-order')
        for row in appended.get('role',[]):
            if row['kind'] == 'gm_mail':
                from v5_server.business import h08_gm as gm
                expected = gm_high.get('mail',gm.GM_MAIL_ID_BASE - 1) + 1
                while expected in self.plan._settings_store._allowed_mail_ids:
                    expected += 1
                if row['mail_id'] != expected or row['mail_id'] in self.store.index_map('gm-mail-by-id'):
                    raise ValueError('sqlite-gm-mail-id-conflict')
                gm_high['mail'] = row['mail_id']
                gm_high['authored'] = gm_high.get('authored',0) + 1
            elif row['kind'] == 'gm_message':
                from v5_server.business import h08_gm as gm
                if (row['message_id'] != gm_high.get('message',gm.GM_MESSAGE_ID_BASE - 1) + 1
                        or row['message_id'] in self.store.index_map('gm-message-by-id')):
                    raise ValueError('sqlite-gm-message-id-conflict')
                gm_high['message'] = row['message_id']
                if row['origin'] == 'gm':
                    gm_high['authored'] = gm_high.get('authored',0) + 1
                gm_pending[f'{row["message_id"]:020}'] = row
            elif row['kind'] == 'gm_chat_read':
                key = f'{row["target_id"]:020}'
                if key not in gm_pending:
                    raise ValueError('sqlite-gm-ack-target-invalid')
                del gm_pending[key]
            if row['kind'] in ('gm_mail','gm_message'):
                from v5_server.business.h08_gm import gm_view_key
                gm_order[gm_view_key(row)] = row
        from v5_server.business.h08_gm import MAX_GM_AUTHORED_RECORDS
        if gm_high.get('authored',0) > MAX_GM_AUTHORED_RECORDS:
            raise ValueError('sqlite-gm-authored-limit')
        for view in (gm_high,gm_pending,gm_order):
            if view.pending:
                indexes[view.namespace] = view
        for _path,projector in state_projectors(role,task):
            for field,kind in (('_settled_battles','map'),('_reserved_ids','set'),('_claimed','set'),('_deleted','set')):
                self._bind_index(_path,projector,field,kind)
        for view in self._candidate_indexes.values():
            if view.pending:
                indexes[view.namespace] = view
        frontier = {stream:head.count + len(appended.get(stream,[])) for stream,head in self.store.heads.items()}
        manifest,parts = self.parts.encode(role,task)
        fields = {key:value for key,value in settings.items() if key not in {
            'format_version','binding','revision','role_transactions','daily_sign_claims',
            'seven_day_sign_claims','monthly_card_claims'}}
        metadata = self.metadata(role)
        domains = {'runtime-state':self._domain(manifest,frontier),
                   'claims':self._domain(canonical(claims),frontier),
                   'fields':self._domain(canonical(fields),frontier),
                   'metadata':self._domain(canonical(metadata),frontier)}
        navigation = self.catalog_for(settings)
        if any(row['kind'] == 'gm_mail' for row in appended.get('role',[])):
            domains['navigation'] = self._domain(self.codec.encode(navigation,validate_root=False),frontier)
        part_hashes = {name:sha256(payload).hexdigest() for name,payload in parts.items()}
        for name,payload in parts.items():
            if part_hashes[name] != self.parts_hashes.get(name):
                domains['state:' + name] = self._domain(payload,frontier)
        transition = {'before':self.manifest_hash,'after':sha256(manifest).hexdigest()}
        effects = {(stream,i):{'transition':transition,'position':i,'records':len(rows),
                               'rewards':role_results.get((stream,i),[])}
                   for stream,rows in appended.items() for i in range(1,len(rows) + 1)}
        return {'fields':fields,'domains':domains,'receipts':receipts,'indexes':list(indexes.values()),
                'effects':effects,'role':role,'task':task,'claims':claims,
                'part_hashes':part_hashes,'manifest_hash':transition['after'],'manifest_payload':manifest,
                'navigation':navigation}

    def metadata(self,role):
        task = role.get('task_projector')
        level = getattr(task,'user_level',None)
        if level is None:
            level = next(r['values']['user_level'] for r in self.plan._seed['records'] if r['command'] == 12009)
        nick = next(r['values']['nick'] for r in self.plan._seed['records'] if r['command'] == 23009)
        return {'nickname':nick,'level':level,
                'origin':'new' if self.plan._seed['format_version'] == 6 else 'inherited'}

    def confirm_effects(self,prepared,appended):
        from v5_server.business.h09_confirmed_effects import build_delta
        for name in prepared['domains']:
            if name not in self.domain_payloads:
                old = self.store.load_domain(name)
                if old is not None:
                    self.domain_payloads[name] = old['payload']
        prepared['appended'] = appended
        frontier = {stream:head.count + len(appended.get(stream,[]))
                    for stream,head in self.store.heads.items()}
        for value in prepared['domains'].values():
            value['frontier'] = frontier
        delta = build_delta(self.domain_payloads,self.fields,prepared,self.store.heads)
        first = next((stream,1) for stream,rows in appended.items() if rows)
        anchor = [first[0],self.store.heads[first[0]].count + 1]
        prepared['effects'] = {(stream,index):(
            {'format':'ag-local-effect-v1','delta':delta} if (stream,index) == first
            else {'format':'ag-local-effect-ref-v1','anchor':anchor})
            for stream,rows in appended.items() for index in range(1,len(rows) + 1)}

    def publish(self,prepared):
        self.role_state,self.task_state = prepared['role'],prepared['task']
        self.fields,self.claims = prepared['fields'],prepared['claims']
        self.parts_hashes,self.manifest_hash = prepared['part_hashes'],prepared['manifest_hash']
        self.manifest_payload = prepared['manifest_payload']
        self.navigation_catalog = prepared.get('navigation',self.navigation_catalog)
        self.domain_payloads.update({name:state['payload'] for name,state in prepared['domains'].items()})
        bind_state_indexes(self.role_state,self.task_state,self.store)
        self.role_state['row_rewards'] = RewardRows.from_store(self.store,self.store.heads['role'].count)
        self.role_checkpoint.clear()
        self.task_checkpoint.clear()
        self._active_settings = None
        self.event_proofs.clear()
        self._candidate_indexes.clear()

    def discard_candidates(self):
        self.role_checkpoint.clear()
        self.task_checkpoint.clear()
        self._active_settings = None
        self.event_proofs.clear()
        self._candidate_indexes.clear()


def state_projectors(role,task):
    pending = []
    for key in ('task_projector','resource_projector','shop_projector','mail_projector','passport_projector'):
        if role.get(key) is not None:
            pending.append(('role.' + key,role[key]))
    pending.extend(('role.gear.' + str(key),value) for key,value in role.get('gear_projectors',{}).items())
    if task.get('projector') is not None:
        pending.append(('task.projector',task['projector']))
    seen = set()
    for path,projector in pending:
        if id(projector) in seen:
            continue
        seen.add(id(projector))
        yield path,projector
        pending.extend((path + '.gear.' + str(key),value)
                       for key,value in getattr(projector,'_gear_projectors',{}).items())


def state_index_specs(role,task):
    result = []
    for path,projector in state_projectors(role,task):
        for field,kind in (('_settled_battles','map'),('_reserved_ids','set'),('_claimed','set'),('_deleted','set')):
            value = getattr(projector,field,None)
            if type(value) is not (dict if kind == 'map' else set):
                continue
            namespace = state_index_namespace(path,projector,field)
            entries = list(value.items()) if kind == 'map' else [(key,True) for key in sorted(value)]
            result.append({'namespace':namespace,'kind':kind,'entries':entries,'path':path,'field':field})
    return result


def state_index_namespace(path,projector,field):
    symbol = type(projector).__module__ + '.' + type(projector).__name__
    return 'state:' + sha256((path + ':' + symbol + ':' + field).encode('utf-8')).hexdigest()[:32]


def bind_battle_indexes(role,store):
    domains = {'h08_story_replay':'story','h08_equip_battles':'equipment',
               'h08_resource_battles':'resource','h08_joint_rotation':'joint',
               'h08_seizure_rewards':'seizure_score'}
    for projector in role['gear_projectors'].values():
        domain = domains.get(type(projector).__module__.rsplit('.',1)[-1])
        if domain is not None:
            projector._settled_battles = store.index_map('settled-battles:' + domain)


def bind_state_indexes(role,task,store,specs=None):
    indexed = {(item['path'],item['field']):item for item in (specs or [])}
    for path,projector in state_projectors(role,task):
        for field in ('_settled_battles','_reserved_ids','_claimed','_deleted'):
            value = getattr(projector,field,None)
            if isinstance(value,(PersistentMapView,PersistentSetView)):
                namespace,kind = value.namespace,value.kind
            elif (path,field) in indexed:
                item = indexed[(path,field)]
                namespace,kind = item['namespace'],item['kind']
            else:
                continue
            setattr(projector,field,store.index_map(namespace) if kind == 'map' else store.index_set(namespace))
