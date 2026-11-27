"""Compatibility command surface over incremental SQLite state commits."""
from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from hashlib import sha256
import logging
import threading

from v5_server.business import h07_settings_store as legacy
from v5_server.business.h09_history import HistoryView
from v5_server.business.h09_sqlite_store import SQLiteStateStore, StoreError, canonical


class TargetSet:
    """Known baseline capabilities plus indexed permanent acquisitions."""
    def __init__(self,base,index,maximum):
        self.base,self.index = base,index
        self.maximum = max(max(base,default=0),maximum)

    def __contains__(self,value):
        return value in self.base or value in self.index

    def add(self,value):
        self.index.add(value)
        self.maximum = max(self.maximum,value)

    def update(self,values):
        for value in values:
            self.add(value)


class SQLiteSettingsStore(legacy.SettingsStore):
    def __init__(self,path,*,plan,save_id,**options):
        # Reuse the reviewed bounded command validators, not the JSON reader,
        # whole-state copier or full-ledger commit implementation.
        self._path = path
        self._binding = legacy._copy_binding(options['binding'])
        self._allowed_skins = legacy._copy_allowed_skins(options['allowed_skins'])
        self._allowed_scenes = legacy._copy_allowed_scenes(options['allowed_scenes'])
        self._allowed_bgm = legacy._copy_allowed_bgm(options['allowed_bgm'])
        self._allowed_archive_texts = legacy._copy_allowed_archive_texts(options.get('allowed_archive_texts'))
        self._allowed_mail_ids = legacy._copy_allowed_mail_ids(options.get('allowed_mail_ids'))
        self._initial_mail_reads = legacy._copy_initial_ids(options.get('initial_mail_reads'),self._allowed_mail_ids)
        self._initial_favorites = legacy._copy_initial_ids(options.get('initial_favorites'),set(self._allowed_skins))
        for key in ('stories','trust_heroes','trust_moods','daily_sign_reward_ids',
                    'seven_day_reward_ids','month_card_reward_ids','role_item_ids'):
            setattr(self,'_allowed_' + key,legacy._copy_allowed_ids(options.get('allowed_' + key)))
        self._allowed_relation_groups = legacy._copy_allowed_relation_groups(options.get('allowed_relation_groups'))
        self._allowed_role_targets = legacy._copy_allowed_role_targets(options.get('allowed_role_targets'))
        self._enable_daily_sign = options.get('enable_daily_sign',False)
        self._enable_continuous_rewards = options.get('enable_continuous_rewards',False)
        self._enable_role_transactions = options.get('enable_role_transactions',False)
        self._mutex = threading.RLock()
        self._closed = False
        self.plan = plan
        try:
            self.backend = SQLiteStateStore(path,binding=self._binding,save_id=save_id)
        except StoreError as error:
            raise legacy.SettingsStoreError(error.code) from None
        self.runtime = None
        self.maintenance_error = None
        self._login_token = None

    def attach_runtime(self):
        from v5_server.business.h09_runtime_state import SQLiteRuntimeState
        if not self.backend.is_import_sealed():
            raise legacy.SettingsStoreError('settings-store-import-not-sealed')
        self.runtime = SQLiteRuntimeState(self.plan,self.backend)
        self.plan._sqlite_runtime = self.runtime
        self.plan._role_replay_checkpoint = self.runtime.role_checkpoint
        self.plan._task_replay_checkpoint = self.runtime.task_checkpoint

    def _ensure_open(self):
        if self._closed:
            raise legacy.SettingsStoreError('settings-store-closed')

    def snapshot(self):
        self._ensure_open()
        try:
            return self.backend.snapshot()
        except StoreError as error:
            raise legacy.SettingsStoreError(error.code) from None

    def _commit(self,mutation):
        with self._mutex:
            before = self.snapshot()
            candidate = deepcopy(before)
            if not mutation(candidate):
                self.backend._ensure()
                return before
            if self.runtime is None:
                raise legacy.SettingsStoreError('settings-store-runtime-unavailable')
            appended = {}
            for stream,field in (('role','role_transactions'),('daily','daily_sign_claims'),
                                 ('seven','seven_day_sign_claims'),('monthly','monthly_card_claims')):
                value = candidate[field]
                if not isinstance(value,HistoryView) or value.token != before[field].token:
                    raise legacy.SettingsStoreError('settings-store-history-lineage-invalid')
                if value.pending:
                    appended[stream] = value.pending
            committed = False
            try:
                prepared = self.runtime.prepare(candidate,appended)
                if not appended:
                    appended['settings'] = [{'kind':'settings_update','timestamp':self.plan._now(),
                        'changed_fields':sorted(key for key,value in prepared['fields'].items()
                                                if before.get(key) != value)}]
                self.runtime.confirm_effects(prepared,appended)
                result = self.backend.commit(expected_revision=before['revision'],
                    fields=prepared['fields'],appended=appended,domains=prepared['domains'],
                    receipts=prepared['receipts'],effects=prepared['effects'],indexes=prepared['indexes'])
                committed = True
                self.runtime.publish(prepared)
                # Maintenance moves at most one small committed payload block;
                # permanent headers and receipts never leave their indexes.
                if self.maintenance_error is None:
                    try:
                        stream = next((key for key in ('role','daily','seven','monthly') if key in appended),'role')
                        self.backend.compact(stream,max_records=64,hot_tail=64)
                    except StoreError as error:
                        self.maintenance_error = error.code
                        logging.getLogger(__name__).error('SQLite save maintenance failed: %s',error.code)
                return result
            except BaseException as error:
                self.runtime.discard_candidates()
                from v5_server.business.h07_initialization import InitializationError
                if committed or getattr(error,'code',None) == 'sqlite-save-transaction-outcome-unknown':
                    self.close()
                    raise legacy.SettingsStoreError('sqlite-save-transaction-outcome-unknown') from None
                if isinstance(error,(StoreError,ValueError,InitializationError)):
                    raise legacy.SettingsStoreError(getattr(error,'code','settings-store-candidate-invalid')) from None
                raise

    @contextmanager
    def actual_login_transaction(self,now):
        """Hold ownership until the caller has encoded every required frame."""
        from v5_server.business.h09_actual_login import preview
        with self._mutex:
            self._ensure_open()
            if self.runtime is None:
                raise legacy.SettingsStoreError('settings-store-runtime-unavailable')
            if self._login_token is not None:
                raise legacy.SettingsStoreError('settings-store-login-transaction-active')
            before = self.snapshot()
            try:
                state,fact = preview(self.runtime.actual_login_state,now)
            except ValueError:
                raise legacy.SettingsStoreError('settings-store-login-invalid') from None
            token = {'state':state,'fact':fact,'revision':before['revision'],
                     'commit_id':self.backend.commit_id,'timestamp':now,'committed':False}
            self._login_token = token
            self.runtime._actual_login_candidate = state
            self.runtime._actual_login_candidate_owner = threading.get_ident()
            try:
                yield token
            finally:
                self.runtime._actual_login_candidate = None
                self.runtime._actual_login_candidate_owner = None
                self._login_token = None
                self.runtime.discard_candidates()

    def commit_actual_login(self,token):
        """Publish an actual-login candidate after response preparation succeeds."""
        from v5_server.business import h09_actual_login as actual
        with self._mutex:
            self._ensure_open()
            if token is not self._login_token or type(token) is not dict or token['committed']:
                raise legacy.SettingsStoreError('settings-store-login-token-invalid')
            if token['revision'] != self.backend.revision or token['commit_id'] != self.backend.commit_id:
                raise legacy.SettingsStoreError('settings-store-login-revision-conflict')
            expected_state,expected_fact = actual.preview(self.runtime.actual_login_state,token['timestamp'])
            if (canonical(token['state']) != canonical(expected_state)
                    or canonical(token['fact']) != canonical(expected_fact)):
                raise legacy.SettingsStoreError('settings-store-login-token-invalid')
            if expected_fact is None:
                self.backend._ensure()
                token['committed'] = True
                return self.snapshot()
            committed = False
            try:
                before = self.snapshot()
                if before['revision'] != token['revision']:
                    raise legacy.SettingsStoreError('settings-store-login-revision-conflict')
                prepared = self.runtime._prepare_fields(before)
                frontier = {stream:head.count for stream,head in self.backend.heads.items()}
                prepared['domains']['actual-login'] = {
                    'version':1,'ruleset_id':actual.RULES_SHA256,
                    'context_sha256':self.runtime.codec.manifest_sha256,
                    'frontier':frontier,'payload':canonical(expected_state)}
                row = {'kind':'actual_login','timestamp':token['timestamp'],**expected_fact}
                receipt = {'key':canonical(actual.receipt_key(expected_fact['logical_day'])).decode('ascii'),
                           'family':'actual_login','input_sha256':sha256(canonical(row)).hexdigest(),
                           'source':('login',1),'result':deepcopy(expected_fact)}
                appended = {'login':[row]}
                prepared['receipts'] = [receipt]
                self.runtime.confirm_effects(prepared,appended)
                result = self.backend.commit(expected_revision=before['revision'],
                    fields=prepared['fields'],appended=appended,domains=prepared['domains'],
                    receipts=prepared['receipts'],effects=prepared['effects'],indexes=prepared['indexes'])
                committed = True
                self.runtime.publish(prepared)
                self.runtime.actual_login_state = expected_state
                token['committed'] = True
                if self.maintenance_error is None:
                    try:
                        self.backend.compact('login',max_records=64,hot_tail=64)
                    except StoreError as error:
                        self.maintenance_error = error.code
                        logging.getLogger(__name__).error('SQLite save maintenance failed: %s',error.code)
                return result
            except BaseException as error:
                self.runtime.discard_candidates()
                from v5_server.business.h07_initialization import InitializationError
                if committed or getattr(error,'code',None) == 'sqlite-save-transaction-outcome-unknown':
                    self.close()
                    raise legacy.SettingsStoreError('sqlite-save-transaction-outcome-unknown') from None
                if isinstance(error,(StoreError,ValueError,InitializationError)):
                    raise legacy.SettingsStoreError(getattr(error,'code','settings-store-candidate-invalid')) from None
                raise

    def _target_sets(self):
        maxima = self.backend.index_map('role-instance-highwater')
        result = {kind:TargetSet(ids,self.backend.index_set('role-target:' + kind),
                              maxima.get('servant' if kind == 'servant_lock' else 'equipment',0)
                              if kind in ('servant_lock','equip_lock') else 0)
                  for kind,ids in self._allowed_role_targets.items()}
        from v5_server.business.h08_accumulate_sign import _REWARDS_BY_VERSION
        version = self.runtime.actual_login_state['business_version']
        result['accumulate_sign_open'] = {version}
        result['accumulate_sign_reward'] = set(_REWARDS_BY_VERSION[version])
        return result

    def next_instance_ids(self,namespace,count):
        kind = namespace + '_lock'
        values = self._target_sets().get(kind)
        if values is None:
            raise ValueError('instance-capabilities-unavailable')
        first = values.maximum + 1
        maximum = (1 << (64 if namespace == 'servant' else 32)) - 1
        if type(count) is not int or not 0 <= count <= 4096 or first + count - 1 > maximum:
            raise ValueError('instance-reservation-overflow')
        return list(range(first,first + count))

    def commit_role_transactions(self,transactions,*,expected_revision):
        if not self._enable_role_transactions or type(transactions) is not list or not 1 <= len(transactions) <= 128:
            raise legacy.SettingsStoreError('settings-store-role-transaction-invalid')
        def update(state):
            if type(expected_revision) is not int or state['revision'] != expected_revision:
                raise legacy.SettingsStoreError('settings-store-role-revision-conflict')
            targets = self._target_sets()
            history = state['role_transactions']
            previous = self.runtime.role_state['prior_time']
            deleted = set()
            for transaction in transactions:
                item = legacy._normalize_role_transaction(transaction,
                    allowed_role_targets=targets,allowed_role_item_ids=self._allowed_role_item_ids,
                    invalid_code='settings-store-role-transaction-invalid')
                if item['timestamp'] < previous:
                    raise legacy.SettingsStoreError('settings-store-role-transaction-invalid')
                if item['kind'] == 'mail_delete':
                    mail_id = item['target_id']
                    if (mail_id in deleted or mail_id in self.backend.index_set('mail-deleted')
                            or (mail_id not in self._initial_mail_reads and mail_id not in state['mail_reads'])
                            or state['mail_collection'].get(str(mail_id),{}).get('collected') is True):
                        raise legacy.SettingsStoreError('settings-store-state-invalid')
                    deleted.add(mail_id)
                legacy._extend_granted_role_targets(targets,item)
                history.append(item)
                previous = item['timestamp']
            return True
        return self._commit(update)

    def _claim(self,stream,field,claim,expected_revision):
        day = legacy._validate_daily_sign_day(claim.get('day'))
        if (type(claim.get('reward_id')) is not int or type(claim.get('reward_num')) is not int
                or not 1 <= claim['reward_num'] <= legacy._UINT32_MAX
                or ('activity_id' in claim and (type(claim['activity_id']) is not int
                    or not 1 <= claim['activity_id'] <= legacy._UINT32_MAX))):
            raise legacy.SettingsStoreError('settings-store-daily-sign-invalid')
        allowed = {'daily':self._allowed_daily_sign_reward_ids,'seven':self._allowed_seven_day_reward_ids,
                   'monthly':self._allowed_month_card_reward_ids}[stream]
        if claim.get('reward_id') not in allowed:
            raise legacy.SettingsStoreError('settings-store-value-not-owned')
        added = False
        def update(state):
            nonlocal added
            if expected_revision is not None and (type(expected_revision) is not int or state['revision'] != expected_revision):
                raise legacy.SettingsStoreError('settings-store-value-conflict')
            existing = self.backend.index_map('claims.' + stream).get(day)
            if existing is not None:
                if existing != claim:
                    raise legacy.SettingsStoreError('settings-store-value-conflict')
                return False
            state[field].append(claim)
            added = True
            return True
        return self._commit(update),added

    def commit_daily_sign(self,day,reward_id,reward_num,*,expected_revision=None):
        if not self._enable_daily_sign:
            raise legacy.SettingsStoreError('settings-store-daily-sign-disabled')
        return self._claim('daily','daily_sign_claims',{'day':day,'reward_id':reward_id,'reward_num':reward_num},expected_revision)

    def commit_seven_day_sign(self,day,activity_id,reward_id,reward_num,*,expected_revision=None):
        if not self._enable_continuous_rewards:
            raise legacy.SettingsStoreError('settings-store-continuous-rewards-disabled')
        return self._claim('seven','seven_day_sign_claims',{'day':day,'activity_id':activity_id,
            'reward_id':reward_id,'reward_num':reward_num},expected_revision)

    def commit_monthly_card_sign(self,day,reward_id,reward_num,*,expected_revision=None):
        if not self._enable_continuous_rewards:
            raise legacy.SettingsStoreError('settings-store-continuous-rewards-disabled')
        return self._claim('monthly','monthly_card_claims',{'day':day,'reward_id':reward_id,'reward_num':reward_num},expected_revision)

    def selection_capabilities(self,state=None):
        skins = {hero:set(ids) for hero,ids in self._allowed_skins.items()}
        scenes = set(self._allowed_scenes)
        if self.runtime is not None:
            for hero in self.runtime.role_state['own'].get('hero_info_list',[]):
                ident = hero['hero_base_info']['id']
                for row in hero.get('unlocked_skin',[]):
                    if row.get('time',0) == 0:
                        skins.setdefault(ident,set()).add(row['skin_id'])
            values = {}
            for projector in self.runtime.role_state['gear_projectors'].values():
                projector.render_into(values)
            for row in values.get(32009,{}).get('poster_background_list',[]):
                if row.get('lasted_time') == 0:
                    scenes.add(row['id'])
        return skins,scenes

    def _mail_owned(self,mail_id):
        return (type(mail_id) is int and 1 <= mail_id <= legacy._UINT64_MAX
                and (mail_id in self._allowed_mail_ids
                     or mail_id in self.backend.index_map('gm-mail-by-id'))
                and mail_id not in self.backend.index_set('mail-deleted'))

    def commit_mail_read(self,mail_id):
        def update(state):
            if not self._mail_owned(mail_id):
                raise legacy.SettingsStoreError('settings-store-value-not-owned')
            if mail_id in self._initial_mail_reads or mail_id in state['mail_reads']:
                return False
            state['mail_reads'] = sorted([*state['mail_reads'],mail_id])
            return True
        return self._commit(update)

    def commit_mail_collection(self,mail_id,collected,collect_date):
        def update(state):
            if (not self._mail_owned(mail_id) or type(collected) is not bool
                    or not legacy._is_uint(collect_date,legacy._UINT32_MAX)
                    or (collected and collect_date == 0) or (not collected and collect_date != 0)):
                raise legacy.SettingsStoreError('settings-store-value-not-owned')
            key = str(mail_id)
            if state['mail_collection'].get(key,{'collected':False})['collected'] is collected:
                return False
            state['mail_collection'][key] = {'collected':collected,'collect_date':collect_date}
            return True
        return self._commit(update)

    def close(self):
        backend = getattr(self,'backend',None)
        if backend is not None:
            backend.close()
        self._closed = True
