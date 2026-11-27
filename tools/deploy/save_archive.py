"""Verified data-only SQLite backups. Archives never supply executable code."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

from v5_server.business.h09_sqlite_schema import SCHEMA_SQL
from v5_server.business.h09_sqlite_store import SQLiteStateStore
from v5_server.business.h09_confirmed_effects import verify_reconstruction

FORMAT = 'ag-local-backup-v1'
ROLES = ('content_config','seed','login_plan','navigation_catalog','progression_catalog',
         'local_sdk_cache_seed','sdk_token_response','local_mix_identity','local_session_config',
         'settings_store_config')
MEMBERS = frozenset({'save.sqlite3',*(f'data/{role}.json' for role in ROLES)})
MAX_JSON = 16*1024*1024


def require(condition,code):
    if not condition:
        raise ValueError('save-backup-'+code)


def parse(raw):
    def pairs(rows):
        value={}
        for key,item in rows:
            require(key not in value,'duplicate-json-key')
            value[key]=item
        return value
    return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=pairs,
        parse_constant=lambda _:require(False,'json-number'))


def canonical(value):
    return (json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')


def plain(path,*,directory=False):
    path=Path(path)
    require(path.is_absolute() and '..' not in path.parts and not str(path).startswith('\\\\'),'path-invalid')
    for part in (path,*path.parents):
        info=part.lstat()
        require(not part.is_symlink() and not getattr(info,'st_file_attributes',0)&0x400,'path-reparse')
    require(path.resolve(strict=True)==path and (path.is_dir() if directory else path.is_file()),'path-invalid')
    return path


def digest_file(path):
    result=sha256()
    with plain(path).open('rb') as stream:
        before=os.fstat(stream.fileno())
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            result.update(chunk)
        after=os.fstat(stream.fileno())
    identity=lambda value:(value.st_dev,value.st_ino,value.st_size,value.st_mtime_ns)
    require(identity(before)==identity(after)==identity(Path(path).lstat()),'file-drift')
    return result.hexdigest(),before.st_size


def pinned(spec,*,limit=MAX_JSON):
    path=plain(spec['path'])
    require(path.stat().st_size<=limit,'artifact-too-large')
    raw=path.read_bytes()
    require(sha256(raw).hexdigest()==spec['sha256'],'pin-mismatch')
    return raw


def _schema_rows(connection):
    return connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()


def _verify_sqlite(path,binding,save_id):
    with SQLiteStateStore(path,binding=binding,save_id=save_id,readonly=True) as store:
        with closing(sqlite3.connect(':memory:')) as expected:
            expected.executescript(SCHEMA_SQL)
            require(_schema_rows(store._conn)==_schema_rows(expected),'schema-unrecognized')
        store.full_verify()
        require(store.is_import_sealed(),'import-not-sealed')
        reconstructed=verify_reconstruction(store)
        metadata=store.load_domain('metadata',require_current=True)
        require(metadata is not None,'metadata-missing')
        value=parse(metadata['payload'])
        require(type(value) is dict and set(value)=={'nickname','level','origin'}
                and type(value['nickname']) is str and type(value['level']) is int
                and value['level']>=0 and value['origin'] in ('new','inherited'),'metadata-invalid')
        return {'revision':store.revision,'commit_id':store.commit_id,'metadata':value,
                'confirmed_commits':reconstructed['commits']}


def export_backup(profile_path,profile_sha,destination,*,work_root,name):
    """Explicit user operation; ordinary startup never invokes this audit/copy."""
    profile=parse(pinned({'path':str(profile_path),'sha256':profile_sha}))
    require(profile.get('format_version')==4 and profile.get('store_kind')=='sqlite-events-v1','sqlite-profile-required')
    approved=parse(pinned(profile['approved_manifest']))
    deployment=parse(pinned(profile['deployment_instance']))
    payloads={f'data/{role}.json':pinned(approved['artifacts'][role]) for role in ROLES}
    config=parse(payloads['data/settings_store_config.json'])
    require(config.get('format_version')==8 and config.get('storage_kind')=='sqlite-events-v1','config-invalid')
    binding={key:sha256(payloads[f'data/{role}.json']).hexdigest() for key,role in (
        ('session_config_sha256','local_session_config'),('seed_sha256','seed'),('content_config_sha256','content_config'))}
    require(config.get('binding')==binding and config.get('save_id')==deployment['installation_id']
            and config.get('path')==profile['store_path'],'binding-invalid')
    require(type(name) is str and 1<=len(name)<=120 and all(c.isprintable() for c in name),'name-invalid')
    destination=Path(destination)
    plain(destination.parent,directory=True)
    require(destination.is_absolute() and destination.suffix=='.agbackup' and not destination.exists(),'destination-must-be-new')
    work=plain(work_root,directory=True)/('save-export-'+str(uuid.uuid4()))
    work.mkdir()
    database=work/'save.sqlite3'
    with SQLiteStateStore(profile['store_path'],binding=binding,save_id=config['save_id'],readonly=True) as store:
        store.backup(database)
    summary=_verify_sqlite(database,binding,config['save_id'])
    database_hash,database_size=digest_file(database)
    files=[{'path':'save.sqlite3','sha256':database_hash,'size':database_size}]
    files.extend({'path':path,'sha256':sha256(raw).hexdigest(),'size':len(raw)} for path,raw in sorted(payloads.items()))
    manifest={'format':FORMAT,'source_save_id':config['save_id'],'binding':binding,
              'name':name,'created_utc':datetime.now(timezone.utc).isoformat(),
              'revision':summary['revision'],'commit_id':summary['commit_id'],
              'metadata':summary['metadata'],'files':files}
    temporary=destination.parent/(destination.name+'.'+str(uuid.uuid4())+'.tmp')
    with temporary.open('xb') as output:
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED,allowZip64=True) as archive:
            archive.writestr('manifest.json',canonical(manifest))
            archive.write(database,'save.sqlite3')
            for path,raw in sorted(payloads.items()):archive.writestr(path,raw)
        output.flush();os.fsync(output.fileno())
    checked=inspect_backup(temporary,work_root=work)
    require(checked['revision']==summary['revision'] and checked['commit_id']==summary['commit_id'],'export-verification-mismatch')
    temporary.rename(destination)
    return {'verified':True,'path':str(destination),'sha256':digest_file(destination)[0],
            'name':name,'created_utc':manifest['created_utc'],**summary}


def inspect_backup(archive_path,*,work_root,check_runtime=False):
    """Validate exact ZIP members and content before treating SQLite as a save."""
    archive_path=plain(archive_path)
    work=plain(work_root,directory=True)/('save-inspect-'+str(uuid.uuid4()))
    work.mkdir()
    with zipfile.ZipFile(archive_path,'r') as archive:
        entries=archive.infolist()
        names=[row.filename for row in entries]
        require(len(names)==len(set(names)) and set(names)==MEMBERS|{'manifest.json'},'members-invalid')
        require(all(not row.is_dir() and not row.flag_bits&1 and (row.external_attr>>16)&0o170000!=0o120000 for row in entries),'entry-type-invalid')
        require(0<archive.getinfo('manifest.json').file_size<=128*1024,'manifest-size-invalid')
        manifest=parse(archive.read('manifest.json'))
        require(type(manifest) is dict and set(manifest)=={'format','source_save_id','binding','name','created_utc','revision','commit_id','metadata','files'}
                and manifest['format']==FORMAT,'manifest-invalid')
        require(type(manifest['name']) is str and 1<=len(manifest['name'])<=120
                and all(c.isprintable() for c in manifest['name']),'name-invalid')
        commit=manifest['commit_id']
        digest_part=commit[7:] if type(commit) is str and commit.startswith('import-') else commit
        require(type(manifest['revision']) is int and 0<=manifest['revision']<=0xffffffffffffffff
                and type(commit) is str and type(digest_part) is str
                and ((commit.startswith('import-') and len(digest_part)==64) or len(commit)==32)
                and all(c in '0123456789abcdef' for c in digest_part),'identity-invalid')
        require(type(manifest['created_utc']) is str
                and datetime.fromisoformat(manifest['created_utc']).utcoffset()==timezone.utc.utcoffset(None),'date-invalid')
        require(type(manifest['files']) is list and len(manifest['files'])==len(MEMBERS),'manifest-files-invalid')
        files={row['path']:row for row in manifest['files'] if type(row) is dict
               and set(row)=={'path','sha256','size'} and type(row['path']) is str}
        require(set(files)==MEMBERS and len(files)==len(manifest['files']),'manifest-files-invalid')
        payloads={}
        for name,row in files.items():
            require(type(row['size']) is int and row['size']>=0 and row['size']==archive.getinfo(name).file_size,'member-size-mismatch')
            require(type(row['sha256']) is str and len(row['sha256'])==64 and all(c in '0123456789abcdef' for c in row['sha256']),'digest-invalid')
            require(name=='save.sqlite3' or row['size']<=MAX_JSON,'artifact-too-large')
        # Refuse an archive that cannot be staged with working space, without
        # imposing a new lifetime-history limit on the actual SQLite format.
        import shutil
        require(sum(row['size'] for row in files.values())*3+64*1024*1024<=shutil.disk_usage(work).free,'insufficient-disk-space')
        for name,row in sorted(files.items()):
            checksum=sha256();copied=0
            target=work/('save.sqlite3' if name=='save.sqlite3' else name.replace('/','-'))
            with archive.open(name,'r') as source,target.open('xb') as output:
                for chunk in iter(lambda:source.read(1024*1024),b''):
                    copied+=len(chunk);require(copied<=row['size'],'member-size-mismatch')
                    checksum.update(chunk);output.write(chunk)
            require(copied==row['size'] and checksum.hexdigest()==row['sha256'],'member-digest-mismatch')
            payloads[name]=target
    config=parse(payloads['data/settings_store_config.json'].read_bytes())
    binding={key:files[f'data/{role}.json']['sha256'] for key,role in (
        ('session_config_sha256','local_session_config'),('seed_sha256','seed'),('content_config_sha256','content_config'))}
    require(manifest['binding']==binding and config.get('binding')==binding
            and config.get('save_id')==manifest['source_save_id'] and config.get('format_version')==8
            and config.get('storage_kind')=='sqlite-events-v1','binding-invalid')
    summary=_verify_sqlite(payloads['save.sqlite3'],binding,manifest['source_save_id'])
    require(all(summary[key]==manifest[key] for key in ('revision','commit_id','metadata')),'state-summary-mismatch')
    runtime_compatible=None
    if check_runtime:
        from v5_server.business.h07_role_transactions import RULES_SHA256
        from v5_server.business.h09_runtime_state import compatible_ruleset
        runtime_compatible=compatible_ruleset(config.get('role_gift_rules_sha256'),RULES_SHA256)
    return {'verified':True,'name':manifest['name'],'created_utc':manifest['created_utc'],
            'source_save_id':manifest['source_save_id'],'binding':binding,'archive_sha256':digest_file(archive_path)[0],
            'database':str(payloads['save.sqlite3']),'artifacts':{role:str(payloads[f'data/{role}.json']) for role in ROLES},
            'work':str(work),'runtime_compatible':runtime_compatible,**summary}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('export','inspect'))
    parser.add_argument('--work-root',required=True)
    parser.add_argument('--profile');parser.add_argument('--profile-sha')
    parser.add_argument('--destination');parser.add_argument('--name')
    parser.add_argument('--archive')
    parser.add_argument('--check-runtime',action='store_true')
    args=parser.parse_args()
    if args.action=='export':
        result=export_backup(args.profile,args.profile_sha,args.destination,work_root=args.work_root,name=args.name)
    else:result=inspect_backup(args.archive,work_root=args.work_root,check_runtime=args.check_runtime)
    print(json.dumps(result,ensure_ascii=True,separators=(',',':')))


if __name__=='__main__':
    try:main()
    except Exception as error:
        code=str(error)
        if not code.startswith('save-backup-') or not all(c.isalnum() or c=='-' for c in code):code='save-backup-failed'
        print(json.dumps({'error':code}),file=sys.stderr)
        raise SystemExit(1)
