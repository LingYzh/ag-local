"""Read-only verification of current voice entries in the isolated clone."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,re,stat,time
PRIVATE=Path(r'D:\ag-local\qa\h05\local-token-login-20261014-a')
CLONE=Path(r'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Voice')
ORIGINAL=Path(r'D:\AetherGazerStarter\AetherGazer\AetherGazer_Data\StreamingAssets\Voice')
START=time.monotonic();rows=[]
for language in ('ja','zh'):
    source=PRIVATE/('voice-index-source-20261016-a/voice_hash_'+language+'_30700321.bytes')
    raw=source.read_bytes();value=json.loads(raw)
    assert value['version']==30700321 and value['versionName']==language
    expected_count=835 if language=='ja' else 4922
    assert len(value['assetHashList'])==expected_count
    current=CLONE/language/('voice_hash_'+language+'_30700321.bytes')
    orig=ORIGINAL/language/current.name
    row={'language':language,'index_sha256':hashlib.sha256(raw).hexdigest(),'entries':len(value['assetHashList']),
         'current_named_index_present_clone':current.is_file(),'current_named_index_present_original':orig.is_file(),
         'existing_files':0,'missing_files':0,'wrong_size_files':0,'verified_md5_files':0,'wrong_md5_files':0,
         'referenced_bytes':0,'verified_bytes':0,'all_referenced_paths_plain':True}
    if current.is_file():row['clone_index_matches_official']=current.read_bytes()==raw
    if orig.is_file():row['original_index_matches_official']=orig.read_bytes()==raw
    checked_parents=set();names=set()
    for entry in value['assetHashList']:
        filename,digest,size_text=entry.split('|')
        assert re.fullmatch(r'[A-Za-z0-9_.-]+\.(?:acb|awb)',filename) and filename not in names
        assert re.fullmatch(r'[0-9a-f]{32}',digest) and re.fullmatch(r'[1-9][0-9]{0,11}',size_text)
        names.add(filename);expected_size=int(size_text);row['referenced_bytes']+=expected_size
        path=CLONE/language/digest[0]/digest[1]/(digest+'.ys')
        for parent in path.parents:
            if parent in checked_parents:continue
            if parent.exists():
                info=parent.lstat();assert not stat.S_ISLNK(info.st_mode) and not(getattr(info,'st_file_attributes',0)&0x400)
            checked_parents.add(parent)
        if not path.exists():row['missing_files']+=1;continue
        before=path.lstat();assert stat.S_ISREG(before.st_mode) and not(getattr(before,'st_file_attributes',0)&0x400)
        row['existing_files']+=1
        if before.st_size!=expected_size:row['wrong_size_files']+=1;continue
        # Verify the default Chinese pack; inventory Japanese availability without
        # reading an optional incomplete pack that has no complete local index.
        if language=='zh':
            md5=hashlib.md5(usedforsecurity=False)
            with path.open('rb') as f:
                opened=os.fstat(f.fileno())
                for block in iter(lambda:f.read(1024*1024),b''):md5.update(block)
                after_handle=os.fstat(f.fileno())
            after=path.stat()
            signature=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
            assert signature(before)==signature(opened)==signature(after_handle)==signature(after)
            if md5.hexdigest()==digest:row['verified_md5_files']+=1;row['verified_bytes']+=expected_size
            else:row['wrong_md5_files']+=1
    rows.append(row)
result={'format_version':1,'recorded_utc':datetime.now(timezone.utc).isoformat(),'tool_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'duration_seconds':round(time.monotonic()-START,3),'language_results':rows,'client_files_modified':False,'all_languages_complete':False,
        'limitations':['Japanese pack inventory is metadata-only; incomplete optional pack is not silently downloaded.','Chinese pack hashes verify current indexed assets in the clone, not all other game content or original voice assets.']}
with (PRIVATE/'voice-closure-20261016-01.json').open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps(result))
