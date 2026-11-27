"""Run the pinned historical JSON interpreter in a separate offline process."""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

LEGACY_RULESET='440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4'
MANIFEST_SHA256='e18449cd9a96d72b32fb1e1dabf91129dd82ea4147720aae0b0637d86265ad3e'
READER=Path(__file__).with_name('legacy_v1')


def require(condition,code):
    if not condition:raise ValueError('legacy-reader-'+code)


def plain(path):
    path=Path(path)
    require(path.is_absolute() and '..' not in path.parts and not str(path).startswith('\\\\'),'path-invalid')
    for part in (path,*path.parents):
        info=part.lstat()
        require(not part.is_symlink() and not getattr(info,'st_file_attributes',0)&0x400,'path-reparse')
    require(path.resolve(strict=True)==path,'path-invalid')
    return path


def verify_reader():
    raw=plain(READER/'legacy-manifest.json').read_bytes()
    require(sha256(raw).hexdigest()==MANIFEST_SHA256,'manifest-pin')
    manifest=json.loads(raw)
    require(manifest.get('format')=='ag-local-frozen-json-reader-v1'
            and manifest.get('source_ruleset')==LEGACY_RULESET
            and manifest.get('state_schema_version')==1,'manifest-invalid')
    paths=set()
    for row in manifest['files']:
        name=row['path']
        require(type(name) is str and re.fullmatch(r'[A-Za-z0-9_./-]+\.py',name)
                and not name.startswith('/') and all(part not in ('','.','..') for part in name.split('/'))
                and name not in paths,'file-name-invalid')
        paths.add(name)
        require(sha256(plain(READER/name).read_bytes()).hexdigest()==row['sha256'],'file-pin')
    # Import search must not discover an extra file omitted from the trusted
    # closure. Bytecode is disabled, and no archive supplies this directory.
    actual=set()
    for path in READER.rglob('*'):
        plain(path)
        if path.is_file():actual.add(path.relative_to(READER).as_posix())
    require(actual==paths|{'legacy-manifest.json','README.md'},'file-closure')
    return manifest


def migrate_legacy(profile,target,*,now=None,target_save_id=None):
    verify_reader()
    target=Path(target).resolve()
    plain(target.parent)
    require(not target.exists(),'target-must-be-new')
    command=[sys.executable,'-B','-I','-X','utf8',str(Path(__file__).resolve()),'--worker',
             '--profile',str(profile),'--target',str(target)]
    if now is not None:command.extend(('--now',str(now)))
    if target_save_id is not None:command.extend(('--candidate-save-id',target_save_id))
    completed=subprocess.run(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        creationflags=0x08000000 if os.name=='nt' else 0,check=False)
    require(completed.returncode==0 and len(completed.stdout)<=4*1024*1024,'worker-failed')
    result=json.loads(completed.stdout)
    require(result.get('passed') is True and result.get('legacy_reader_manifest_sha256')==MANIFEST_SHA256
            and result.get('target')==str(target) and result.get('config',{}).get('role_gift_rules_sha256')==LEGACY_RULESET,
            'worker-result-invalid')
    # Current code audits confirmed data only; it never interprets old intents.
    from v5_server.business.h09_sqlite_store import SQLiteStateStore
    from v5_server.business.h09_confirmed_effects import verify_reconstruction
    config=result['config']
    with SQLiteStateStore(target,binding=config['binding'],save_id=config['save_id'],readonly=True) as store:
        checked=verify_reconstruction(store)
        require(store.revision==result['revision'] and store.is_import_sealed()
                and store._conn.execute('SELECT COUNT(*) FROM claim_receipts').fetchone()[0]==result['receipts'],
                'current-data-verification-failed')
        result['current_data_reconstruction_commits']=checked['commits']
    return result


def worker(profile,target,now,target_save_id):
    verify_reader()
    # A fresh interpreter is essential: current business modules must not have
    # been imported before selecting this exact historical code closure.
    require(not any(name=='v5_server' or name.startswith('v5_server.') for name in sys.modules),'module-contamination')
    sys.path.insert(0,str(READER))
    filename=READER/'tools/deploy/migrate_sqlite_save.py'
    spec=importlib.util.spec_from_file_location('frozen_v1_migration',filename)
    migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    inputs=migration.MigrationInputs(profile)
    config=json.loads(inputs.artifact('settings_store_config'))
    require(config.get('format_version')==7 and config.get('role_gift_rules_sha256')==LEGACY_RULESET,'source-ruleset')
    result=migration.migrate(profile,target,now=now,target_save_id=target_save_id)
    result['legacy_reader_manifest_sha256']=MANIFEST_SHA256
    # Full private reconstruction evidence remains in the migration workdir.
    # The structured reply needs only its count, heads and canonical digest.
    reconstruction=result.get('reconstruction')
    if type(reconstruction) is dict and 'snapshot' in reconstruction:
        snapshot=reconstruction.pop('snapshot')
        reconstruction['snapshot_sha256']=sha256(migration.canonical(snapshot)).hexdigest()
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker',action='store_true');parser.add_argument('--profile',required=True)
    parser.add_argument('--target',required=True);parser.add_argument('--now',type=int)
    parser.add_argument('--candidate-save-id')
    args=parser.parse_args()
    try:
        require(args.worker,'worker-required')
        result=worker(args.profile,args.target,args.now,args.candidate_save_id)
        print(json.dumps(result,ensure_ascii=True,separators=(',',':')))
    except Exception as error:
        code=str(error)
        if not re.fullmatch(r'legacy-reader-[a-z0-9-]+',code):code='legacy-reader-worker-failed'
        print(json.dumps({'error':code}),file=sys.stderr)
        raise SystemExit(1)
