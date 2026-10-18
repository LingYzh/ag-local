"""One unsigned captcha-init metadata query; no captured client fields are reused."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import ssl
from urllib.parse import urlencode
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
URL = 'https://open.ys4fun.com/sdk-api/pass/captcha/init'
APP_ID = 'bd2fc85f8ecd35fd13deec46560bb36a'
LIMIT = 32768


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def shape(value, depth=0):
    if depth > 8:
        return 'depth-limit'
    if type(value) is dict:
        if len(value) > 128 or any(not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', key) for key in value):
            raise ValueError('response-key-shape')
        return {key: shape(item, depth+1) for key, item in value.items()}
    if type(value) is list:
        return {'type':'array','count':len(value),'item_shapes':[shape(item, depth+1) for item in value[:8]]}
    return {str:'string',bool:'boolean',int:'integer',float:'number',type(None):'null'}[type(value)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    if (ROOT/'qa/h05').resolve() not in output.parents or output.exists():
        parser.error('use a new private qa/h05 directory')
    output.mkdir(parents=True,exist_ok=False)
    body=urlencode({'appId':APP_ID,'timestamp':str(int(datetime.now(timezone.utc).timestamp()*1000)),
                    'nonce':secrets.token_hex(3)}).encode('ascii')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request=urllib.request.Request(URL,data=body,method='POST',headers={
        'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'})
    report={'format_version':1,'recorded_utc':datetime.now(timezone.utc).isoformat(),
        'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'host':'open.ys4fun.com','path':'/sdk-api/pass/captcha/init','method':'POST',
        'request_field_names':['appId','timestamp','nonce'],'signature_sent':False,
        'captured_client_fields_reused':False,'account_password_phone_device_sent':False,
        'cookies_authorization_sent':False,'redirects_followed':False,'ambient_proxy_used':False,
        'tls_verification_enabled':True,'request_count':1,'max_response_bytes':LIMIT,
        'client_acceptance_proven':False}
    try:
        try:
            response=opener.open(request,timeout=15)
        except urllib.error.HTTPError as error:
            response=error
        with response:
            raw=response.read(LIMIT+1)
            if len(raw)>LIMIT:
                raise ValueError('response-limit')
            with (output/'body.bin').open('xb') as stream:stream.write(raw)
            report.update(status=response.code,body_bytes=len(raw),body_sha256=hashlib.sha256(raw).hexdigest())
            value=json.loads(raw.decode('utf-8'))
            report['body_shape']=shape(value)
            code=value.get('errorCode') if type(value) is dict else None
            if type(code) in (str,int) and re.fullmatch(r'[0-9]{1,8}',str(code)):
                report['error_code']=code
    except (OSError,ValueError,TypeError,KeyError,UnicodeError,RecursionError) as error:
        report['failure_class']=type(error).__name__
    with (output/'report.json').open('x',encoding='utf-8') as stream:
        stream.write(json.dumps(report,indent=2)+'\n')
    print(json.dumps({key:report[key] for key in ('status','body_bytes','body_sha256','error_code','failure_class') if key in report}))
    return 0 if 'status' in report else 1


if __name__=='__main__':
    raise SystemExit(main())
