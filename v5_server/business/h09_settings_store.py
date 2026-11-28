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
    def __init__(self, base, store, kind, highwater):
        self.base = base
        self.store = store
        self.kind = kind
        self.highwater = highwater
        self._index = None

    @property
    def maximum(self):
        return max(max(self.base, default=0), self.highwater)

    @property
    def index(self):
        if self._index is None:
            self._index = self.store.index_set('role-target:' + self.kind)
        return self._index

    def __contains__(self,value):
        return value in self.base or value in self.index

    def add(self,value):
        self.index.add(value)
        self.highwater = max(self.highwater,value)

    def update(self,values):
        for value in values:
            self.add(value)


class SQLiteSettingsStore(legacy.SettingsStore):
    def __init__(self,path,*,plan,save_id,readonly=False,**options):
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
            self.backend = SQLiteStateStore(path,binding=self._binding,save_id=save_id,readonly=readonly)
        except StoreError as error:
            raise legacy.SettingsStoreError(error.code) from None
        self.runtime = None
        self.maintenance_error = None
        self._login_token = None
        self._request_token = None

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
        token = getattr(self, '_request_token', None)
        if (token is not None and token['owner'] == threading.get_ident()
                and not token['committed']):
            return deepcopy(token['candidate'])
        try:
            return self.backend.snapshot()
        except StoreError as error:
            raise legacy.SettingsStoreError(error.code) from None

    def commit_archive_texts(self,archive_id,slots):
        self._ensure_open()
        from v5_server.business.h07_archive_texts import (
            ARCHIVE_HERO_IDS, owned_archive, readable_archive_text_slots,
        )
        if type(archive_id) is not int or archive_id not in ARCHIVE_HERO_IDS:
            return super().commit_archive_texts(archive_id,slots)
        if self.runtime is None:
            raise legacy.SettingsStoreError('settings-store-runtime-unavailable')
        try:
            archive = owned_archive(self.runtime.role_state.get('own',{}),archive_id)
        except ValueError:
            raise legacy.SettingsStoreError('archive-text-seed-invalid') from None
        if archive is None:
            raise legacy.SettingsStoreError('settings-store-value-not-owned')
        settings = self.snapshot()
        saved_reads = settings.get('archive_text_reads',{})
        if type(saved_reads) is not dict:
            raise legacy.SettingsStoreError('settings-store-state-invalid')
        saved = saved_reads.get(str(archive_id),[])
        try:
            readable = readable_archive_text_slots(archive,saved)
        except ValueError:
            raise legacy.SettingsStoreError('archive-text-seed-invalid') from None
        if (type(slots) is not list or not slots
                or any(type(slot) is not int or not 1 <= slot <= 5 for slot in slots)
                or len(set(slots)) != len(slots) or not set(slots).issubset(readable)):
            raise legacy.SettingsStoreError('settings-store-value-not-owned')
        return super().commit_archive_texts(archive_id,slots)

    def _maintenance_candidate(self, token, now, command=None):
        """Append bounded expiry facts to a private candidate, without committing."""
        from v5_server.business import h08_item_use
        if now < self.runtime.projection_time(now):
            # Clock rollback is a read-only observation, not a new dated fact.
            token['maintenance'] = []
            return
        current = self.runtime.role_state['gear_projectors'].get(h08_item_use.REPLAY_KEY)
        if current is None:
            current = h08_item_use.Projector({})
        candidate = token['candidate']
        while True:
            intents = h08_item_use.maintenance_transactions(current, now)
            if not intents:
                break
            candidate['role_transactions'].extend(intents)
            _, balances, sources = self.runtime.daily_wallet(now, candidate)
            private = {h08_item_use.REPLAY_KEY: None}
            self.plan._role_projection(now, candidate, balances, sources, private_projectors=private)
            current = h08_item_use.projector_from_timed_dto(private[h08_item_use.REPLAY_KEY])
        timed_pending = list(candidate['role_transactions'].pending)
        # Override maps must not resurrect expired temporary selections.
        if timed_pending:
            permanent_skins, permanent_scenes = self._permanent_selection_capabilities()
            for field in ('skins', 'battle_skins'):
                for hero, skin in list(candidate.get(field, {}).items()):
                    hero_id = int(hero)
                    if (skin and skin not in permanent_skins.get(hero_id, set())
                            and not h08_item_use.skin_active(current, hero_id, skin, now)):
                        candidate[field][hero] = 0
            scene = candidate.get('scene')
            active_scenes = {row['scene_id'] for row in h08_item_use._timed_state(current)[1].values()
                             if not row.get('queued', False) and row['expires'] > now and row['scene_id']}
            if scene is not None and scene not in permanent_scenes and scene not in active_scenes:
                candidate['scene'] = min(permanent_scenes, default=None)
        self._passport_maintenance_candidate(token, now)
        self._idol_maintenance_candidate(token, now, command)
        if command is not None:
            from . import h08_idol_rank as rank
            owner = self.runtime.role_state['gear_projectors'].get(rank.PROVIDER_COMMAND)
            if owner is not None and owner._end and now >= owner._end:
                candidate['role_transactions'].append(rank.open_intent(now))
        self._canteen_maintenance_candidate(token, now, command)
        self._polyhedron_maintenance_candidate(token, now)
        self._profile_maintenance_candidate(token, now)
        self._core_normal_period_candidate(token, now)
        token['maintenance'] = list(candidate['role_transactions'].pending)
        token['weekly_period_due'] = self._weekly_period_due(now)
        if token.get('boundary') is not None:
            token['without_boundary'] = deepcopy(candidate)
            candidate['role_transactions'].append(token['boundary'])

    def _weekly_period_due(self, now):
        """Observe only already-materialized weekly watermarks for request maintenance."""
        if now < self.runtime.projection_time(now):
            return False
        from v5_server.business import h08_weekly_mode_rules as weekly
        projector = self.runtime.role_state.get('gear_projectors', {}).get(weekly.PROVIDER_COMMAND)
        if not isinstance(projector, weekly.Projector):
            return False
        periods = getattr(projector, '_period_state', None)
        if type(periods) is not dict:
            return False
        return any(
            type(previous) is int and weekly.period_bounds(family, now)[0] > previous
            for family in ('dream', 'mythic')
            for previous in (periods.get(family),)
        )

    def _core_normal_period_candidate(self, token, now):
        confirmed = self.runtime.role_state['gear_projectors'].get((75009, 'core-normal-v1'))
        if confirmed is None or confirmed._state is None:
            return
        from . import h09_core_normal as engine, h09_core_normal_adapter as adapter

        try:
            start = engine.period_start(now)
        except ValueError:
            # The client refresh field cannot represent every uint32 timestamp.
            return
        if start <= confirmed._state['period_start']:
            return
        candidate = token['candidate']
        observed = adapter.observe(self.plan, candidate, now)
        tx = observed['projector'].make_intent('rollover', {}, now, observed['own'],
            observed['values'], observed['balances'], observed['sources'])
        if tx is not None:
            candidate['role_transactions'].append(tx)
            token['core_normal_period'] = True

    def _profile_maintenance_candidate(self, token, now):
        from . import h08_profile as profile, h09_profile_expiry as expiry

        command = profile.PROVIDER_COMMAND
        owner = self.runtime.role_state['gear_projectors'].get(command)
        current = profile._seed_provider(self.plan) if owner is None else owner._provider
        if not expiry.has_due_choice(current, now):
            return
        candidate = token['candidate']
        if candidate['role_transactions'].pending:
            _, balances, sources = self.runtime.daily_wallet(now, candidate)
            overlays = {}
            self.plan._role_projection(now, candidate, balances, sources,
                                       provider_overlays=overlays, provider_commands={command})
            current = overlays.get(command, current)
        try:
            transaction = expiry.make_transaction(current, now, self.backend.save_id)
        except ValueError:
            # Incomplete legacy entitlement data cannot justify an automatic
            # correction. Keep normal requests available with the existing choice.
            return
        if transaction is not None:
            candidate['role_transactions'].append(transaction)

    def _passport_maintenance_candidate(self, token, now):
        from v5_server.business import h07_passport as passport
        projector = self.runtime.role_state.get('passport_projector')
        if projector is None:
            values = self.plan._role_replay_values(token['candidate'], now)
            if type(values.get(34031)) is not dict:
                return
            projector = passport.PassportProjector(values)
        transactions = passport.period_maintenance_intents(projector, now)
        if transactions:
            token['candidate']['role_transactions'].extend(transactions)
            token['passport_period'] = next(
                (transaction['kind'] for transaction in transactions
                 if transaction['kind'] in {'passport_period_adopt', 'passport_period_rollover'}),
                transactions[-1]['kind'],
            )

    def _polyhedron_maintenance_candidate(self, token, now):
        from v5_server.business import h09_polyhedron_projector as mode
        from v5_server.business import h09_polyhedron_adapter as adapter
        from v5_server.business import h09_polyhedron_rules as rules
        confirmed = self.runtime.role_state['gear_projectors'].get(mode.REPLAY_KEY)
        # An unrelated login never adopts inherited mode progress or guesses
        # its missing claim history. Only an already accepted state rolls over.
        if (confirmed is None or confirmed._state is None
                or confirmed._state['legacy_provider'] is not None
                or rules.period_start(now) <= confirmed._state['period_start']):
            return
        candidate = token['candidate']
        observed = adapter.observe(self.plan, candidate, now)
        state = observed['state']
        if rules.period_start(now) <= state['period_start']:
            return
        transaction = mode.make_intent(observed['projector'], 'period', {}, now,
            observed['own'], observed['values'], observed['before'], observed['before_sources'])
        candidate['role_transactions'].append(transaction)
        token['polyhedron_period'] = True

    def _idol_maintenance_candidate(self, token, now, command):
        if command not in (None, 58166):
            return
        from v5_server.business import h08_idol_pve as idol
        candidate = token['candidate']
        values = self.plan._role_replay_values(candidate, now)
        if type(values.get(58169)) is not dict:
            return
        _, balances, sources = self.runtime.daily_wallet(now, candidate)
        overlays = {}
        self.plan._role_projection(now, candidate, balances, sources, provider_overlays=overlays,
                                   provider_commands={58001, 58169})
        values.update(overlays)
        projector = self.runtime.role_state['gear_projectors'].get(idol.REPLAY_KEY)
        if projector is None:
            projector = idol.Projector(values)
        transaction = idol.daily_intent(projector, values, now)
        if transaction is None:
            return
        token['idol_before'] = deepcopy(values[58169])
        candidate['role_transactions'].append(transaction)
        _, balances, sources = self.runtime.daily_wallet(now, candidate)
        overlays = {}
        self.plan._role_projection(now, candidate, balances, sources, provider_overlays=overlays,
                                   provider_commands={58001, 58169})
        token['idol_after'] = deepcopy(overlays.get(58169, values[58169]))

    def _canteen_maintenance_candidate(self, token, now, command):
        from v5_server.business import h08_canteen_claim as canteen
        from v5_server.business.h07_role_transactions import observe_human_canteen_claim
        candidate = token['candidate']
        records = getattr(self.plan, '_provider_records', None)
        if records is None:
            values = self.plan._role_replay_values(candidate, now)
        else:
            from .h07_account_snapshot import configured_fresh_policy
            from .h08_backhome_details import enrich_replay_values
            commands = {0, 10503, 14009, 58001, 58003, 58169}
            if command == 44024:
                commands.update((44021, 44023))
            values = {row['command']: row['values'] for row in records if row['command'] in commands}
            if configured_fresh_policy(self.plan._seed) is not None:
                values[0] = {'fresh_policy_version': 10}
            if 58001 in values:
                values = enrich_replay_values(self.plan, values)
        home = values.get(58001)
        if type(home) is not dict or not home.get('backhome_hero'):
            return
        base_values = {
            key: values[key]
            for key in (0, 10503, 58001, 58003, 58169)
            if key in values
        }
        _, balances, sources = self.runtime.daily_wallet(now, candidate)
        overlays = {}
        commands = {58001, 58169}
        if command == 44024:
            commands.update((44021, 44023))
        history = candidate['role_transactions']
        # A committed SQLite prefix restores its own role and wallet. This
        # observation renders only home/idol and, on selection, the tier menu.
        # Pending business facts still need their full replay inputs.
        scoped = records is not None and isinstance(history, HistoryView) and not history.pending
        own, projected_balances, projected_sources, _ = self.plan._role_projection(
            now, candidate, balances, sources, provider_overlays=overlays,
            provider_commands=commands, **({'values': values} if scoped else {}),
        )
        values.update(overlays)
        if command == 44024 and not candidate['role_transactions'].pending:
            token['black_zone_selection'] = (now, {key: values.get(key) for key in (44021, 44023)})
        current_home = values.get(58001)
        boundary_commands = {58130, 58132, 58134, 58136, 58100, 58102, 58018,
                             58104, 58138, 58154, 58166, 58174, 14014, 14120, 30018}
        if values.get(58169) is None and values.get(0) != {'fresh_policy_version': 10}:
            if command in boundary_commands:
                raise legacy.SettingsStoreError('settings-store-canteen-recovery-context-unavailable')
            return
        role_state = self.runtime.role_state
        txs = candidate['role_transactions']
        has_pending = bool(getattr(txs, 'pending', txs))
        projection_time = getattr(self.runtime, 'projection_time', None)
        observe_now = projection_time(now) if callable(projection_time) and not has_pending else now
        role_balances = role_state['balances'] if 'balances' in role_state else projected_balances
        role_sources = role_state['sources'] if 'sources' in role_state else projected_sources
        projector = observe_human_canteen_claim(
            observe_now, base_values, role_state['gear_projectors'], role_balances, role_sources,
            own,
        )
        if projector is None:
            projector = role_state['gear_projectors'].get(canteen.REPLAY_KEY)
            if projector is None:
                projector = canteen.Projector(values)
        normal, boundary = canteen.recovery_intents(projector, own, values, now,
                                                     boundary=command in boundary_commands)
        if normal is not None:
            token['canteen_before'] = deepcopy(current_home)
            candidate['role_transactions'].append(normal)
            _, balances, sources = self.runtime.daily_wallet(now, candidate)
            overlays = {}
            self.plan._role_projection(now, candidate, balances, sources, provider_overlays=overlays,
                                       provider_commands={58001, 58169})
            token['canteen_after'] = deepcopy(overlays.get(58001, current_home))
        token['boundary'] = boundary

    @contextmanager
    def request_transaction(self, now, command=None):
        with self._mutex, self.backend.request_index_reads():
            self._ensure_open()
            if self.runtime is None or getattr(self, '_request_token', None) is not None:
                raise legacy.SettingsStoreError('settings-store-request-transaction-active')
            # snapshot() creates fresh field containers and request-local history views.
            baseline = self.backend.snapshot()
            token = {'owner': threading.get_ident(), 'revision': baseline['revision'],
                     'commit_id': self.backend.commit_id, 'candidate': deepcopy(baseline),
                     'baseline': baseline,
                     'maintenance': [], 'weekly_period_due': False,
                     'preflight': False, 'committed': False}
            self._request_token = token
            try:
                self.runtime.discard_candidates()
                self._maintenance_candidate(token, now, command)
                yield token
            finally:
                self._request_token = None
                self.runtime.discard_candidates()

    def _commit(self,mutation):
        with self._mutex:
            token = getattr(self, '_request_token', None)
            if token is not None and token['owner'] == threading.get_ident() and token['committed']:
                raise legacy.SettingsStoreError('settings-store-request-already-committed')
            owned = token is not None and token['owner'] == threading.get_ident() and not token['committed']
            before = self.backend.snapshot()
            if owned and (not token['preflight'] or token['revision'] != before['revision']
                          or token['commit_id'] != self.backend.commit_id):
                raise legacy.SettingsStoreError('settings-store-request-preflight-invalid')
            candidate = deepcopy(token['candidate'] if owned else before)
            changed = mutation(candidate)
            if owned and not changed and token.get('boundary') is not None:
                candidate = deepcopy(token['without_boundary'])
                self.runtime.discard_candidates()
            weekly_period_due = owned and token.get('weekly_period_due') is True
            if not changed and not (owned and (token['maintenance'] or weekly_period_due)):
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
                if weekly_period_due and not appended:
                    prepared = self.runtime._prepare_due_weekly_periods(prepared,self.plan._now())
                if not appended:
                    changed_fields = sorted(key for key,value in prepared['fields'].items()
                                            if before.get(key) != value)
                    if changed_fields or not weekly_period_due:
                        appended['settings'] = [{'kind':'settings_update','timestamp':self.plan._now(),
                            'changed_fields':changed_fields}]
                self.runtime.attach_period_facts(prepared,appended,self.plan._now())
                if weekly_period_due and not appended:
                    raise ValueError('sqlite-weekly-period-fact-missing')
                self.runtime.confirm_effects(prepared,appended)
                result = self.backend.commit(expected_revision=before['revision'],
                    fields=prepared['fields'],appended=appended,domains=prepared['domains'],
                    receipts=prepared['receipts'],effects=prepared['effects'],indexes=prepared['indexes'])
                committed = True
                self.runtime.publish(prepared)
                if owned:
                    token['committed'] = True
                # Maintenance moves at most one small committed payload block;
                # permanent headers and receipts never leave their indexes.
                if self.maintenance_error is None:
                    try:
                        stream = next((key for key in ('role','daily','seven','monthly') if key in appended),'role')
                        self.backend.compact(stream,max_records=64,hot_tail=64,wait_for_batch=True)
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

    def commit_request_maintenance(self, token):
        if token is not getattr(self, '_request_token', None) or token.get('owner') != threading.get_ident():
            raise legacy.SettingsStoreError('settings-store-request-token-invalid')
        if token['committed'] or not token['maintenance'] and token.get('weekly_period_due') is not True:
            return self.snapshot()
        return self._commit(lambda _state: False)

    @contextmanager
    def actual_login_transaction(self,now):
        """Hold ownership until the caller has encoded every required frame."""
        from v5_server.business.h09_actual_login import preview
        with self.request_transaction(now) as request_token:
            self._ensure_open()
            if self.runtime is None:
                raise legacy.SettingsStoreError('settings-store-runtime-unavailable')
            if self._login_token is not None:
                raise legacy.SettingsStoreError('settings-store-login-transaction-active')
            before = self.backend.snapshot()
            try:
                clock_rollback = now < self.runtime.projection_time(now)
                state,fact = ((deepcopy(self.runtime.actual_login_state), None) if clock_rollback
                              else preview(self.runtime.actual_login_state,now))
            except ValueError:
                raise legacy.SettingsStoreError('settings-store-login-invalid') from None
            if not clock_rollback:
                from . import h08_idol_rank as rank
                from .h07_account_snapshot import configured_fresh_policy
                if configured_fresh_policy(self.plan._seed) is not None or any(r['command'] == rank.PROVIDER_COMMAND for r in self.plan._seed['records']):
                    owner = self.runtime.role_state['gear_projectors'].get(rank.PROVIDER_COMMAND)
                    intent = rank.open_intent(now)
                    if owner is None or intent['request']['week_end'] > owner._end:
                        request_token['candidate']['role_transactions'].append(intent)
                        request_token['maintenance'].append(intent)
                from . import h09_pt_scroll as pt
                captured = next((r['values'] for r in self.plan._seed['records'] if r['command']==11001),None)
                if captured is not None and any(r['command']==28001 for r in self.plan._seed['records']):
                    activities = pt.rules.activity_overlay(captured,now)
                    saved = self.runtime.role_state['gear_projectors'].get(pt.REPLAY_KEY)
                    seed_records = getattr(self.plan, '_provider_records', self.plan._seed['records'])
                    seed_tasks = pt.seed_context(seed_records, captured).get('tasks', [])
                    day = (now + 3 * 3600) // 86400
                    for activity in activities['activity_list']:
                        aid = activity['activity_id']
                        if aid not in pt.rules.CATALOG or not pt.rules.is_open({11001:{'activity_list':[activity]}},aid,now):
                            continue
                        prior = saved._provider['activities'].get(str(aid),{}) if saved else {}
                        if (prior.get('day'),prior.get('window_end')) != (day,activity['stop_time']):
                            observed = pt.make_login_transaction(aid,day,now,activity['stop_time'])
                            request_token['candidate']['role_transactions'].append(observed)
                            request_token['maintenance'].append(observed)
                        else:
                            stages = pt.mainline_task_stages(aid)
                            start, end = activity.get('start_time'), activity.get('stop_time')
                            if (not stages or type(start) is not int or type(end) is not int
                                    or not 0 <= start <= now < end):
                                continue
                            cleared = self.runtime.store.query_mainline_clear_stages(
                                stages, start, end, observed_at=now,
                                before_seq=len(request_token['candidate']['role_transactions']) + 1)
                            provider = saved._provider if saved is not None else {}
                            if cleared and pt.mainline_recovery_needed(
                                    aid, cleared, activity['stop_time'], provider, seed_tasks):
                                observed = pt.make_login_transaction(aid,day,now,activity['stop_time'])
                                request_token['candidate']['role_transactions'].append(observed)
                                request_token['maintenance'].append(observed)
                from . import h08_return_rewards as comeback
                from . import h09_draw_regression_tasks as comeback_draw_tasks
                role = self.runtime.role_state
                owner = role['gear_projectors'].get(comeback.REPLAY_KEY)
                captured_return = next((r['values'] for r in self.plan._seed['records']
                                        if r['command'] == comeback.PROVIDER_COMMAND), None)
                row = (owner._provider if owner is not None else next((r['values']
                       for r in self.plan._seed['records'] if r['command'] == comeback.PROVIDER_COMMAND), None))
                intent = (comeback.login_intent(row, self.runtime.actual_login_state['last_observed_day'], now)
                          if fact is not None else None)
                history = request_token['candidate']['role_transactions']
                end = row.get('end_timestamps') if comeback._active(row, now) else None
                if intent is not None and any(r['command'] == 12009 for r in self.plan._seed['records']):
                    history.append(intent)
                    if intent['request']['action'] == 'open':
                        end = now + comeback.DURATION
                if end and role.get('task_projector') is not None:
                    task = role['task_projector'].tasks.get(comeback.TASK)
                    if task is None or task['expired_timestamp'] < end:
                        captured = next((r['values'] for r in self.plan._seed['records']
                                         if r['command'] == comeback.PROVIDER_COMMAND), None)
                        preserve = (comeback._active(captured, now) and captured['end_timestamps'] == end
                                    and (intent is None or intent['request']['action'] != 'open'))
                        adopt = comeback._tx(comeback.ADMIT, comeback.TASK, now,
                                             {'window_end': end, 'preserve_source': preserve}, [])
                        history.append(adopt)
                        request_token['maintenance'].append(adopt)
                    draw_admissions = []
                    for task_id in sorted(comeback.DRAW_REGRESSION_TASKS):
                        existing = role['task_projector'].tasks.get(task_id)
                        if comeback_draw_tasks.needs_admit(existing, now, end):
                            draw_admissions.append(task_id)
                    if draw_admissions:
                        from . import h08_return_rewards_rules as comeback_rules
                        draw_progress = self.backend.return_window_draw_count(
                            end - comeback_rules.TRIGGER_TIME_DAYS[2] * comeback.DAY, end,
                        )
                        if (type(draw_progress) is not int or
                                not 0 <= draw_progress <= 0xffffffff):
                            raise legacy.SettingsStoreError('settings-store-draw-window-count-invalid')
                        for task_id in draw_admissions:
                            existing = role['task_projector'].tasks.get(task_id)
                            preserve_source = (
                                existing is not None and existing['expired_timestamp'] == 0
                                and comeback._active(captured_return, now)
                                and captured_return['end_timestamps'] == end
                            )
                            progress = draw_progress + (existing['progress'] if preserve_source else 0)
                            if progress > 0xffffffff:
                                raise legacy.SettingsStoreError('settings-store-draw-window-count-invalid')
                            admit = comeback._tx(comeback.ADMIT, task_id, now,
                                {'window_end': end, 'version': 3, 'progress': progress,
                                 'preserve_source': preserve_source}, [])
                            history.append(admit)
                            request_token['maintenance'].append(admit)
                    for task_id in sorted(comeback.RECOMMEND_TASKS):
                        existing = role['task_projector'].tasks.get(task_id)
                        if not comeback.needs_recommend_task_admit(existing, now, end):
                            continue
                        admit = comeback._tx(comeback.ADMIT, task_id, now,
                            {'window_end': end, 'version': 2}, [])
                        history.append(admit)
                        request_token['maintenance'].append(admit)
            token = {'state':state,'fact':fact,'revision':before['revision'],
                     'commit_id':self.backend.commit_id,'timestamp':now,'committed':False,
                     'request_token':request_token, 'clock_rollback':clock_rollback}
            self._login_token = token
            self.runtime.discard_candidates()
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
            rollback = token['timestamp'] < self.runtime.projection_time(token['timestamp'])
            if rollback != token['clock_rollback']:
                raise legacy.SettingsStoreError('settings-store-login-token-invalid')
            expected_state,expected_fact = ((deepcopy(self.runtime.actual_login_state), None) if rollback
                                            else actual.preview(self.runtime.actual_login_state,token['timestamp']))
            if (canonical(token['state']) != canonical(expected_state)
                    or canonical(token['fact']) != canonical(expected_fact)):
                raise legacy.SettingsStoreError('settings-store-login-token-invalid')
            request_token = token['request_token']
            if not request_token['preflight']:
                raise legacy.SettingsStoreError('settings-store-request-preflight-invalid')
            if expected_fact is None and not request_token['maintenance']:
                self.backend._ensure()
                token['committed'] = True
                return self.snapshot()
            committed = False
            try:
                before = self.backend.snapshot()
                if before['revision'] != token['revision']:
                    raise legacy.SettingsStoreError('settings-store-login-revision-conflict')
                candidate = deepcopy(request_token['candidate'])
                appended = ({'role': candidate['role_transactions'].pending}
                            if candidate['role_transactions'].pending else {})
                prepared = (self.runtime.prepare(candidate, appended) if appended
                            else self.runtime._prepare_fields(candidate))
                prepared = self.runtime.prepare_login(candidate,token['timestamp'],prepared=prepared)
                frontier = {stream:head.count for stream,head in self.backend.heads.items()}
                if expected_fact is not None:
                    prepared['domains']['actual-login'] = {
                        'version':1,'ruleset_id':actual.RULES_SHA256,
                        'context_sha256':self.runtime.codec.manifest_sha256,
                        'frontier':frontier,'payload':canonical(expected_state)}
                    row = {'kind':'actual_login','timestamp':token['timestamp'],**expected_fact}
                    receipt = {'key':canonical(actual.receipt_key(expected_fact['logical_day'])).decode('ascii'),
                               'family':'actual_login','input_sha256':sha256(canonical(row)).hexdigest(),
                               'source':('login',1),'result':deepcopy(expected_fact)}
                    appended['login'] = [row]
                    prepared['receipts'].append(receipt)
                self.runtime.attach_period_facts(prepared,appended,token['timestamp'])
                self.runtime.confirm_effects(prepared,appended)
                result = self.backend.commit(expected_revision=before['revision'],
                    fields=prepared['fields'],appended=appended,domains=prepared['domains'],
                    receipts=prepared['receipts'],effects=prepared['effects'],indexes=prepared['indexes'])
                committed = True
                self.runtime.publish(prepared)
                self.runtime.actual_login_state = expected_state
                token['committed'] = True
                request_token['committed'] = True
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
        result = {kind:TargetSet(ids,self.backend,kind,
                              maxima.get('servant' if kind == 'servant_lock' else 'equipment',0)
                              if kind in ('servant_lock','equip_lock') else 0)
                  for kind,ids in self._allowed_role_targets.items()}
        if self.runtime.legacy_engraving_ids:
            for kind in legacy.equipment_grant_targets():
                if kind in result:
                    result[kind].update(self.runtime.legacy_engraving_ids)
        from v5_server.business.h08_accumulate_sign import _REWARDS_BY_VERSION
        version = self.runtime.actual_login_state['business_version']
        result['accumulate_sign_open'] = {version}
        result['accumulate_sign_reward'] = set(_REWARDS_BY_VERSION[version])
        return result

    def _extend_current_owned_favor_gifts(self,transactions,targets):
        requested = set()
        for transaction in transactions:
            if type(transaction) is not dict:
                continue
            kind, target = transaction.get('kind'), transaction.get('target_id')
            if kind == 'favor_gift' and type(target) is int:
                requested.add(target)
        if not requested:
            return
        from v5_server.business.h07_archive_texts import owned_archive
        from v5_server.business.h07_favor_gifts import supported_archive_ids
        own = self.runtime.role_state['own']
        gifts = targets['favor_gift']
        eligible = {target for target in requested.intersection(supported_archive_ids())
                    if owned_archive(own, target) is not None}
        # This TargetSet belongs to the batch. Keep its persistent index lazy.
        gifts.base = gifts.base | eligible

    def next_instance_ids(self,namespace,count):
        kind = namespace + '_lock'
        ids = self._allowed_role_targets.get(kind)
        if ids is None or namespace not in ('servant', 'equip'):
            raise ValueError('instance-capabilities-unavailable')
        if namespace == 'equip' and type(count) is int and count > 0:
            self.runtime.check_legacy_engraving_equipment()
        highwater = self.backend.index_map('role-instance-highwater')
        key = 'servant' if namespace == 'servant' else 'equipment'
        legacy_max = max(self.runtime.legacy_engraving_ids, default=0) if namespace == 'equip' else 0
        first = max(max(ids, default=0), highwater.get(key, 0), legacy_max) + 1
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
            self.runtime.check_equipment_transaction_targets(transactions)
            targets = self._target_sets()
            self._extend_current_owned_favor_gifts(transactions,targets)
            history = state['role_transactions']
            previous = (history.pending[-1]['timestamp'] if history.pending
                        else self.runtime.role_state['prior_time'])
            deleted = set()
            batch_previous = None
            batch_before_previous = None
            for transaction in transactions:
                item = legacy._normalize_role_transaction(transaction,
                    allowed_role_targets=targets,allowed_role_item_ids=self._allowed_role_item_ids,
                    invalid_code='settings-store-role-transaction-invalid')
                if item['timestamp'] < previous:
                    raise legacy.SettingsStoreError('settings-store-role-transaction-invalid')
                if item['kind'] == 'hero_proficiency':
                    from v5_server.business.h07_role_transactions import validate_proficiency_pair
                    try:
                        validate_proficiency_pair(batch_previous, item)
                    except ValueError:
                        raise legacy.SettingsStoreError('settings-store-role-transaction-invalid') from None
                if item['kind'] == 'mainline_instance_reward':
                    from v5_server.business.h08_item_grants import validate_mainline_instance_pair
                    try:
                        validate_mainline_instance_pair(batch_previous, item)
                    except ValueError:
                        raise legacy.SettingsStoreError('settings-store-role-transaction-invalid') from None
                if item['kind'] == 'pt_scroll_mainline_clear':
                    from . import h09_pt_scroll
                    try:
                        h09_pt_scroll.validate_mainline_predecessors(
                            batch_previous, batch_before_previous, item)
                    except ValueError:
                        raise legacy.SettingsStoreError('settings-store-role-transaction-invalid') from None
                if item['kind'] == 'chapter_map_advance':
                    from v5_server.business.h08_chapter_v2_map import validate_advance_chain
                    try:
                        validate_advance_chain(batch_before_previous, batch_previous, item)
                    except ValueError:
                        raise legacy.SettingsStoreError('settings-store-role-transaction-invalid') from None
                if item['kind'] == 'local_product_order':
                    from .h09_local_orders import validate_pair
                    try:
                        validate_pair(batch_previous, item)
                    except ValueError:
                        raise legacy.SettingsStoreError('settings-store-role-transaction-invalid') from None
                if item['kind'] == 'mail_delete':
                    mail_id = item['target_id']
                    if (mail_id in deleted or mail_id in self.backend.index_set('mail-deleted')
                            or (mail_id not in self._initial_mail_reads and mail_id not in state['mail_reads'])
                            or state['mail_collection'].get(str(mail_id),{}).get('collected') is True):
                        raise legacy.SettingsStoreError('settings-store-state-invalid')
                    deleted.add(mail_id)
                legacy._extend_granted_role_targets(targets,item)
                history.append(item)
                batch_before_previous, batch_previous = batch_previous, item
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

    def _permanent_selection_capabilities(self):
        skins = {hero:set(ids) for hero,ids in self._allowed_skins.items()}
        scenes = set(self._allowed_scenes)
        if self.runtime is not None:
            # Imported allowlists include seed-time temporary selections. They
            # are not permanent rights merely because they were once visible.
            for record in self.plan._seed['records']:
                if record['command'] == 14009:
                    for hero in record['values'].get('hero_info_list', []):
                        ident = hero['hero_base_info']['id']
                        for row in hero.get('unlocked_skin', []):
                            if row.get('time', 0) > 0 and row.get('skin_id') != ident:
                                skins.setdefault(ident, set()).discard(row['skin_id'])
                elif record['command'] == 32009:
                    for row in record['values'].get('poster_background_list', []):
                        if row.get('lasted_time', 0) > 0:
                            scenes.discard(row['id'])
            for hero in self.runtime.role_state['own'].get('hero_info_list',[]):
                ident = hero['hero_base_info']['id']
                if hero.get('unlock') == 1:
                    skins.setdefault(ident, set()).add(ident)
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

    def selection_capabilities(self,state=None):
        skins, scenes = self._permanent_selection_capabilities()
        if self.runtime is not None:
            from v5_server.business import h08_item_use
            now = self.plan._now()
            for hero in self.runtime.role_state['own'].get('hero_info_list', []):
                ident = hero['hero_base_info']['id']
                for row in hero.get('unlocked_skin', []):
                    if type(row.get('time')) is int and row['time'] > now:
                        skins.setdefault(ident, set()).add(row['skin_id'])
            for record in self.plan._seed['records']:
                if record['command'] == 32009:
                    for row in record['values'].get('poster_background_list', []):
                        if type(row.get('lasted_time')) is int and row['lasted_time'] > now:
                            scenes.add(row['id'])
            token = getattr(self, '_request_token', None)
            projector = self.runtime.role_state['gear_projectors'].get(h08_item_use.REPLAY_KEY)
            if token is not None and token['owner'] == threading.get_ident() and token['maintenance']:
                _, balances, sources = self.runtime.daily_wallet(self.plan._now(), token['candidate'])
                private = {h08_item_use.REPLAY_KEY: None}
                self.plan._role_projection(self.plan._now(), token['candidate'], balances, sources, private_projectors=private)
                projector = h08_item_use.projector_from_timed_dto(private[h08_item_use.REPLAY_KEY])
            if projector is not None:
                for row in h08_item_use._timed_state(projector)[1].values():
                    if not row.get('queued', False) and row['expires'] > now:
                        skins.setdefault(row['hero_id'], set()).add(row['skin_id'])
                        if row['scene_id']:
                            scenes.add(row['scene_id'])
        return skins, scenes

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
