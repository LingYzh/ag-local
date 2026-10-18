"""Fetch two exact anonymous 307/321 voice indexes named by the pinned manifest."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib,ipaddress,json,socket,ssl,sys
from pathlib import Path
import urllib.error,urllib.request
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.research.fetch_current_voice_manifest import NoRedirect, plain
OUTPUT_ROOT=ROOT/'qa/h05/local-token-login-20261014-a'
MANIFEST=OUTPUT_ROOT/'voice-manifest-source-20261016-b/voice_package_list_307_321.bytes'
MANIFEST_SHA256='91e9b8bac5aaf8ea1de1cd287b2abee261c8023d5e4acf05539f997bc64fabc9'
HOST='download-eo.ys4fun.com'
MAX_BYTES=8*1024*1024

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True,type=Path);args=parser.parse_args()
    output=args.output
    if not output.is_absolute() or output.parent!=OUTPUT_ROOT or output.exists():parser.error('new reviewed direct child required')
    plain(output,True);plain(MANIFEST)
    manifest_raw=MANIFEST.read_bytes();assert hashlib.sha256(manifest_raw).hexdigest()==MANIFEST_SHA256
    manifest=json.loads(manifest_raw)
    assert manifest=={'infos':[{'name':'ja','version':30700321,'size':1397423},{'name':'zh','version':30700321,'size':6601309}]}
    output.mkdir()
    benchmark=ipaddress.ip_network('198.18.0.0/15')
    addresses={v[4][0] for v in socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)}
    assert addresses and all(ipaddress.ip_address(v).is_global or (ipaddress.ip_address(v).version==4 and ipaddress.ip_address(v) in benchmark) for v in addresses)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    rows=[]
    for item in manifest['infos']:
        name='voice_hash_'+item['name']+'_30700321.bytes'
        row={'filename':name,'host':HOST,'anonymous_get':True,'tls_verification_enabled':True,'redirects_followed':False,'credentials_or_query_sent':False}
        try:
            with opener.open(urllib.request.Request('https://'+HOST+'/pc/resources/'+name,method='GET'),timeout=20) as response:
                row['http_status']=response.status;raw=response.read(MAX_BYTES+1)
            assert row['http_status']==200 and 0<len(raw)<=MAX_BYTES
            with (output/name).open('xb') as f:f.write(raw)
            row.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),saved=True,bytes_equal_package_declared_size=len(raw)==item['size'])
        except urllib.error.HTTPError as e:row.update(http_status=e.code,saved=False)
        except (OSError,ValueError,AssertionError,urllib.error.URLError) as e:row.update(error_type=type(e).__name__,saved=False)
        rows.append(row)
    result={'format_version':1,'recorded_utc':datetime.now(timezone.utc).isoformat(),'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'manifest_sha256':MANIFEST_SHA256,'requests':rows,'all_saved':all(r.get('saved') for r in rows),'admitted_for_serving':False,'client_or_profile_modified':False}
    with (output/'fetch-report.json').open('x',encoding='utf-8') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(result));return 0 if result['all_saved'] else 1

if __name__=='__main__':raise SystemExit(main())
