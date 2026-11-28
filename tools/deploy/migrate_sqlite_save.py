"""Offline, copy-first JSON -> SQLite migration; never activates a deployment.

The original is read as immutable bytes. Legacy normalization and full semantic
replay run only against a private copy. The candidate must pass a separate cold
runtime comparison before this command reports success.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

from v5_server.business.h07_account_snapshot import OwnAccountPlan
from v5_server.business.h07_role_transactions import RULES_SHA256
from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, import_validated_legacy
from v5_server.business.h09_runtime_state import (
    RewardRows, RuntimeCheckpoint, SQLiteRuntimeState, bind_state_indexes, bind_battle_indexes, state_index_specs)
from v5_server.business.h09_state_codec import StateCodec
from v5_server.business.h09_state_parts import StateParts


def digest(raw):
    return sha256(raw).hexdigest()


def _sqlite_task_checkpoint(task):
    """Remove the one JSON-only cursor before strict SQLite migration.

    The JSON replay cache may carry compact, reconstructible projection cursors.
    SQLite derives passport periods from the authoritative role owner, so those
    cache-only fields must not be copied into its closed task-root schema. Other
    fields pass through so the strict state codec still rejects unknown roots.
    """
    return {field: value for field, value in task.items()
            if field != "passport_period_start"}


def read(path):
    return json.loads(Path(path).read_bytes())


class MigrationInputs:
    def __init__(self,profile_path):
        self.profile = read(profile_path)
        self.approved = read(self.profile['approved_manifest']['path'])
        expected = self.profile['approved_manifest']['sha256']
        if digest(Path(self.profile['approved_manifest']['path']).read_bytes()) != expected:
            raise ValueError('migration-approved-manifest-changed')
        deployment = self.profile['deployment_instance']
        raw = Path(deployment['path']).read_bytes()
        if digest(raw) != deployment['sha256']:
            raise ValueError('migration-deployment-changed')
        self.save_id = json.loads(raw)['installation_id']

    def artifact(self,name):
        item = self.approved['artifacts'][name]
        raw = Path(item['path']).read_bytes()
        if digest(raw) != item['sha256']:
            raise ValueError('migration-artifact-changed:' + name)
        return raw

    def plan(self,config,now):
        plan = OwnAccountPlan(self.artifact('schema'),self.artifact('content_config'),
            self.artifact('seed'),self.artifact('login_plan'),
            session_config_sha256=self.approved['artifacts']['local_session_config']['sha256'],
            clock=lambda:now)
        try:
            plan.configure_navigation(self.artifact('navigation_catalog'),
                self.approved['artifacts']['navigation_catalog']['sha256'])
            plan.configure_progression(self.artifact('progression_catalog'),
                self.approved['artifacts']['progression_catalog']['sha256'])
            plan.configure_settings(canonical(config))
            return plan
        except BaseException:
            plan.close()
            raise


def initialization_packets(plan,now):
    result = []
    projected = plan._provider_values(now, include_birthday=True)
    for (command,_provider,message),body in zip(plan._items,plan._encode_provider_bodies(now, projected=projected),strict=True):
        if plan._initialization_record_enabled(command,now):
            result.append([command,message,digest(body)])
    from v5_server.business.h08_weekly_modes import initialization_notifications as weekly
    from v5_server.business.h08_gm import initialization_notifications as gm
    for producer in (weekly,gm):
        for command,message,value in producer(plan):
            result.append([command,message,digest(plan._codec.encode(message,value))])
    from v5_server.business.h09_cultivate_adapter import login_notification as cultivate_login
    notification = cultivate_login(plan, now, projected=projected)
    if notification is not None:
        command,message,value = notification
        activity_positions = [index for index,row in enumerate(result) if row[0] == 11001]
        position = (activity_positions[-1] + 1 if activity_positions else
                    next((index for index,row in enumerate(result) if row[0] == 10201),len(result)))
        result.insert(position,[command,message,digest(plan._codec.encode(message,value))])
    return result


def _expected_quanzhou_packets(plan, packets, values, save_id, now):
    """Derive admitted activity and quest packets exclusively from the source save."""
    from v5_server.business import h09_quanzhou as engine
    from v5_server.business import h09_quanzhou_adapter as adapter
    from v5_server.business import h09_quanzhou_projector as mode

    from v5_server.business.h09_sphero_adapter import activity_overlay as sphero_overlay

    quanzhou = adapter.login_available(plan)
    sphero = getattr(plan, "_sphero_admitted", False)
    from v5_server.business.h09_cultivate_adapter import activity_overlay as cultivate_overlay, is_v13 as cultivate_v13, available as cultivate_available
    from v5_server.business.h09_cultivate_adapter import login_notification as cultivate_login
    cultivate = (cultivate_v13(plan) or cultivate_available(plan)
                 or getattr(plan, "_role_transactions_enabled", False) is True)
    if not (quanzhou or sphero or cultivate):
        return packets
    expected = []
    for command, message, original_digest in packets:
        if command == 11001:
            value = adapter.activity_overlay(values[command]) if quanzhou else values[command]
            if sphero:
                value = sphero_overlay(plan, value)
            if cultivate:
                value = cultivate_overlay(plan, value, now, target_sqlite=True)
        elif command == 28801 and quanzhou:
            source = dict(values)
            source[mode.REPLAY_KEY] = {"version": 1, "save_id": save_id}
            state = mode.Projector(source).current(source, user_level=adapter._user_level(source))
            value = engine.render(state, source)[command]
        else:
            expected.append([command, message, original_digest])
            continue
        expected.append([command, message, digest(plan._codec.encode(message, value))])
    if cultivate and not any(row[0] == 64077 for row in expected):
        notification = cultivate_login(plan, now, target_sqlite=True)
        if notification is not None:
            command, message, value = notification
            positions = [i for i,row in enumerate(expected) if row[0] == 11001]
            anchor = (positions[-1] + 1 if positions else
                      next((i for i,row in enumerate(expected) if row[0] == 10201), len(expected)))
            expected.insert(anchor, [command, message,
                digest(plan._codec.encode(message, value))])
    if sphero:
        commands = {row[0] for row in expected}
        additions = []
        for cmd, payload in (
            (83016, {'activity_id': 242841, 'entrust_refresh_times': 0, 'challenge_times': 0}),
            (83017, {'activity_id': 242841}),
        ):
            if cmd not in commands:
                message = f'p83_pb.sc_{cmd}'
                additions.append([cmd, message, digest(plan._codec.encode(message, payload))])
        anchor = next((i for i, row in enumerate(expected) if row[0] == 17009), len(expected))
        expected[anchor:anchor] = additions
    return expected


def _claims(plan,state,now):
    logical = plan._logical_daily_sign_day(now)
    count,last,_signed,_gains = plan._continuous_reward_state(logical,state)
    counts = {plan._daily_sign_seed_day.isoformat()[:7]:len(plan._daily_sign_seed_days)}
    for row in state['daily_sign_claims']:
        month = row['day'][:7]
        counts[month] = counts.get(month,0) + 1
    latest_month = max(counts)
    return {'seven_count':count,'seven_last':last,'daily_month_counts':{latest_month:counts[latest_month]},
            **{stream + '_latest':max((row['day'] for row in state[field]),default='')
               for stream,field in (('daily','daily_sign_claims'),('seven','seven_day_sign_claims'),
                                    ('monthly','monthly_card_claims'))}}


def migrate(profile_path,target,*,now=None,target_save_id=None):
    """Create and verify one candidate. Caller owns later native QA/activation."""
    inputs = MigrationInputs(profile_path)
    config = json.loads(inputs.artifact('settings_store_config'))
    from tools.deploy.legacy_json_bridge import LEGACY_RULESET, migrate_legacy
    if (config.get('format_version') == 7 and config.get('role_gift_rules_sha256') == LEGACY_RULESET
            and RULES_SHA256 != LEGACY_RULESET):
        return migrate_legacy(profile_path,target,now=now,target_save_id=target_save_id)
    if target_save_id is not None:
        try:
            ident = uuid.UUID(target_save_id)
        except (ValueError,TypeError,AttributeError):
            raise ValueError('migration-candidate-save-id-invalid') from None
        if ident.version != 4 or str(ident) != target_save_id or target_save_id == inputs.save_id:
            raise ValueError('migration-candidate-save-id-invalid')
    source = Path(inputs.profile['store_path'])
    source_raw = source.read_bytes()
    source_hash = digest(source_raw)
    target = Path(target).resolve()
    if target.exists() or target == source.resolve():
        raise ValueError('migration-target-must-be-new')
    now = int(time.time()) if now is None else now
    work = Path(tempfile.mkdtemp(prefix='sqlite-migration-',dir=target.parent))
    copy = work/'legacy.json'
    copy.write_bytes(source_raw)
    config = json.loads(inputs.artifact('settings_store_config'))
    config['path'] = str(copy)
    plan = inputs.plan(config,now)
    try:
        proofs = {}
        battle_projectors = {}
        domain_map = {'story':'h08_story_replay','equipment':'h08_equip_battles',
                      'resource':'h08_resource_battles','joint':'h08_joint_rotation',
                      'seizure_score':'h08_seizure_rewards'}
        def observe(position,transaction,before,after,values):
            proofs[('role',position)] = {'before_projector':before,'after_projector':after,'values':values}
            domain = next((domain for domain,module in domain_map.items()
                           if type(after).__module__.endswith('.' + module)),None)
            if domain is not None:
                previous = battle_projectors.get(domain)
                merged = {} if previous is None else dict(previous._settled_battles)
                merged.update(after._settled_battles)
                captured = deepcopy(after)
                captured._settled_battles = merged
                battle_projectors[domain] = captured
        plan._migration_transition_observer = observe
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint
        plan._role_replay_checkpoint = ReplayCheckpoint()
        plan._task_replay_checkpoint = ReplayCheckpoint()
        golden = initialization_packets(plan,now)
        state = plan._settings_store.snapshot()
        role = plan._role_replay_checkpoint._entry[3]
        task = plan._task_replay_checkpoint._entry[3]
        role = deepcopy(role,RuntimeCheckpoint._readonly_memo(role))
        task = deepcopy(task,RuntimeCheckpoint._readonly_memo(task))
        task = _sqlite_task_checkpoint(task)
        values = {command:value for (command,_provider,_message),value
                  in zip(plan._items,plan._provider_values(now),strict=True)}
        golden = _expected_quanzhou_packets(plan, golden, values, target_save_id or inputs.save_id, now)
        from v5_server.business.h09_receipts import extract_validated_legacy
        report = extract_validated_legacy(state,seed={row['command']:row['values'] for row in plan._seed['records']},
            replay_outputs={'role_results':{('role',i):row for i,row in enumerate(role['row_rewards'],1)},
                            'values':values,'projectors':battle_projectors,'event_proofs':proofs},
            base_role_targets=plan._settings_store._allowed_role_targets)
        if report['unsupported'] or report['duplicates']:
            (work/'receipt-failures.json').write_bytes(canonical(report))
            raise ValueError('migration-receipt-proof-incomplete:' + str(work))
        specs = state_index_specs(role,task)
        indexes = [{k:item[k] for k in ('namespace','kind','entries')} for item in specs]
        indexes.extend(report['indexes'])
        indexes.append({'namespace':'role.rewards','kind':'map',
                        'entries':list(enumerate(role['row_rewards'],1))})
        indexes.append({'namespace':'shop-read-marks','kind':'set','entries':[
            (ident,True) for ident in sorted({row['target_id'] for row in state['role_transactions']
                                            if row['kind'] == 'shop_read_mark'})]})
        for stream,field in (('daily','daily_sign_claims'),('seven','seven_day_sign_claims'),('monthly','monthly_card_claims')):
            indexes.append({'namespace':'claims.' + stream,'kind':'map',
                            'entries':[(row['day'],row) for row in state[field]]})
        from v5_server.business.h08_gm import initial_gm_indexes
        indexes.extend(initial_gm_indexes(state['role_transactions'],base_mail_ids=set(plan._navigation_catalog._mail_ids)))
        # Duplicate namespaces are an implementation error, never silently merged.
        if len({item['namespace'] for item in indexes}) != len(indexes):
            raise ValueError('migration-index-namespace-conflict')
        save_id = inputs.save_id if target_save_id is None else target_save_id
        import_validated_legacy(target,state=state,original_json=source_raw,save_id=save_id,
            binding=state['binding'],domains={},receipts=report['receipts'],indexes=indexes,
            replay_sha256=digest(canonical(golden)))
        backend = SQLiteStateStore(target,binding=state['binding'],save_id=save_id)
        try:
            bind_state_indexes(role,task,backend,specs)
            bind_battle_indexes(role,backend)
            role['row_rewards'] = RewardRows.from_store(backend,len(state['role_transactions']))
            externals = {'protocol_codec':plan._codec}
            externals.update({f'seed:{i}:{row["command"]}':row['values'] for i,row in enumerate(plan._seed['records'])})
            codec = StateCodec(externals=externals,store=backend)
            frontier = {key:head.count for key,head in backend.heads.items()}
            fields = {key:value for key,value in state.items() if key not in {
                'format_version','binding','revision','role_transactions','daily_sign_claims',
                'seven_day_sign_claims','monthly_card_claims'}}
            metadata_runtime = object.__new__(SQLiteRuntimeState)
            metadata_runtime.plan = plan
            manifest,parts = StateParts(codec).encode(role,task)
            payloads = {'runtime-state':manifest,**{'state:' + name:payload for name,payload in parts.items()},
                        'claims':canonical(_claims(plan,state,now)),'fields':canonical(fields),
                        'metadata':canonical(metadata_runtime.metadata(role)),
                        'navigation':codec.encode(plan._navigation_catalog.with_gm(state),validate_root=False)}
            domains = {name:{'version':1,'ruleset_id':RULES_SHA256,'context_sha256':codec.manifest_sha256,
                             'frontier':frontier,'payload':payload} for name,payload in payloads.items()}
            backend.install_import_domains(domains)
            backend.full_verify()
            compacted = 0
            for stream in ('role','daily','seven','monthly'):
                while moved := backend.compact(stream,max_records=64,hot_tail=64):
                    compacted += moved
            backend.full_verify()
            from v5_server.business.h09_confirmed_effects import capture_initial, verify_reconstruction
            backend.install_initial_checkpoint(capture_initial(backend),codec.manifest_sha256)
            backend.seal_import()
            reconstruction = verify_reconstruction(backend)
            reconstruction = {'commits':reconstruction['commits'],
                              'snapshot_sha256':digest(canonical(reconstruction['snapshot']))}
        finally:
            backend.close()
    finally:
        plan.close()
    sql_config = dict(config,format_version=8,path=str(target),storage_kind='sqlite-events-v1',save_id=save_id)
    cold = inputs.plan(sql_config,now)
    try:
        restored = initialization_packets(cold,now)
        warm = initialization_packets(cold,now)
        if golden != restored or golden != warm:
            mismatch = [row for row in zip(golden,restored) if row[0] != row[1]]
            (work/'packet-mismatch.json').write_bytes(canonical(mismatch))
            raise ValueError('migration-cold-wire-mismatch:' + str(work))
        metrics = dict(cold._settings_store.backend.metrics)
    finally:
        cold.close()
    if digest(source.read_bytes()) != source_hash:
        raise ValueError('migration-source-changed-during-verification')
    result = {'passed':True,'kind':'offline-real-save-copy-runtime-migration-not-native-gameplay',
              'source_sha256':source_hash,'source_format':json.loads(source_raw)['format_version'],
              'revision':state['revision'],'source_save_id':inputs.save_id,'target_save_id':save_id,
              'packets':len(golden),'packet_sha256':digest(canonical(golden)),
              'receipts':len(report['receipts']),'indexes':len(indexes),'compacted_records':compacted,'runtime_metrics':metrics,
              'reconstruction':reconstruction,
              'config':sql_config,'target':str(target),'work':str(work)}
    (work/'migration-result.json').write_bytes(canonical(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',required=True)
    parser.add_argument('--target',required=True)
    parser.add_argument('--now',type=int)
    parser.add_argument('--candidate-save-id',help='Distinct installation ID for an isolated QA import only')
    args = parser.parse_args()
    print(json.dumps(migrate(args.profile,args.target,now=args.now,target_save_id=args.candidate_save_id),indent=2))


if __name__ == '__main__':
    main()
