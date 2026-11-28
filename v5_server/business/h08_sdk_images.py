"""Bounded local-only SDK image facade and persistent content-addressed store."""
from __future__ import annotations

import asyncio
import base64
import email.utils
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import time
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlsplit

from . import h05_tls_resources_probe as resources

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_DIMENSION = 4096
MAX_STORE_BYTES = 64 * 1024 * 1024
MAX_OBJECTS = 64
MAX_BODY_BYTES = 8192
CREDENTIAL_TTL = 300
MAX_ISSUERS = 64
DATE_SKEW = 300
STS_PATH = '/mix-sdk-api/pass/oss/getStsUploadToken'
HOST = 'open.ys4fun.com'
BASE = 'https://' + HOST
MODULE = 'v5_server.business.h08_sdk_images'
HANDLERS = (
    'GET https://open.ys4fun.com/mix-sdk-api/pass/oss/getStsUploadToken',
    'PUT https://open.ys4fun.com/aglocal-media/v1/*',
    'GET https://open.ys4fun.com/aglocal-media/v1/*',
)
PREFIX = 'aglocal-media/v1/'
_OBJECT = re.compile(
    r'/aglocal-media/v1/[0-9a-f]{32}/[0-9a-f]{32}/'
    r'(?:room_edit/picture_[A-Za-z0-9_-]{1,100}|oath/picture_[0-9]{1,20}_[0-9]{1,10})\.jpg\Z'
)
_TOKEN = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+\Z")


class ImageError(ValueError):
    pass


def _safe_path(path: Path, *, directory=None, missing=False):
    """Reject existing links/reparse points at every component, including parents."""
    path = path.absolute()
    for part in (list(reversed(path.parents)) + [path]):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if missing:
                continue
            raise ImageError('missing') from None
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ImageError('link')
        if part != path and not stat.S_ISDIR(info.st_mode):
            raise ImageError('parent')
        if part == path and directory is True and not stat.S_ISDIR(info.st_mode):
            raise ImageError('directory')
        if part == path and directory is False and not stat.S_ISREG(info.st_mode):
            raise ImageError('file')


def _jpeg_dimensions(data: bytes):
    if len(data) < 12 or data[:2] != b'\xff\xd8' or data[-2:] != b'\xff\xd9':
        raise ImageError('jpeg')
    p, dims, saw_scan = 2, None, False
    while p < len(data) - 2:
        if data[p] != 0xff:
            raise ImageError('jpeg-marker')
        while p < len(data) and data[p] == 0xff:
            p += 1
        if p >= len(data):
            raise ImageError('jpeg-marker')
        marker = data[p]
        p += 1
        if marker in (0xd8, 0xd9, 0x00) or 0xd0 <= marker <= 0xd7:
            raise ImageError('jpeg-marker')
        if p + 2 > len(data):
            raise ImageError('jpeg-length')
        size = int.from_bytes(data[p:p+2], 'big')
        if size < 2 or p + size > len(data) - 2:
            raise ImageError('jpeg-length')
        if marker in (0xc0, 0xc1, 0xc2):
            if dims is not None or size < 8:
                raise ImageError('jpeg-sof')
            h = int.from_bytes(data[p+3:p+5], 'big')
            w = int.from_bytes(data[p+5:p+7], 'big')
            components = data[p+7]
            if not components or size != 8 + 3 * components or not (1 <= w <= MAX_IMAGE_DIMENSION and 1 <= h <= MAX_IMAGE_DIMENSION):
                raise ImageError('jpeg-dimensions')
            dims = (w, h)
        if marker == 0xda:
            if dims is None or size < 6:
                raise ImageError('jpeg-scan')
            p += size
            # Check stuffed entropy and restart markers; final EOI must be exact.
            while p < len(data)-2:
                if data[p] == 0xff:
                    if p+1 >= len(data)-2 or data[p+1] not in (0x00, *range(0xd0, 0xd8)):
                        raise ImageError('jpeg-entropy')
                    p += 2
                else:
                    p += 1
            saw_scan = True
            break
        p += size
    if dims is None or not saw_scan:
        raise ImageError('jpeg-incomplete')
    return dims


class LocalImageStore:
    def __init__(self, root: Path, *, clock=time.time):
        self.root = Path(root).absolute()
        self.clock = clock
        self.credentials = {}
        _safe_path(self.root, missing=True)
        self.root.mkdir(parents=True, exist_ok=True)
        _safe_path(self.root, directory=True)
        self.objects = self.root / 'objects'
        _safe_path(self.objects, missing=True)
        self.objects.mkdir(exist_ok=True)
        _safe_path(self.objects, directory=True)
        self.index_path = self.root / 'index.json'
        self.index = self._load()

    def _load(self):
        if not self.index_path.exists() and not self.index_path.is_symlink():
            _safe_path(self.index_path, missing=True)
            return {}
        _safe_path(self.index_path, directory=False)
        if self.index_path.stat().st_size > 65536:
            raise ImageError('index-size')
        try:
            obj = resources._base._decode_json(self.index_path.read_bytes())
        except Exception:
            raise ImageError('index-json') from None
        if type(obj) is not dict or set(obj) != {'version', 'objects'} or type(obj['version']) is not int or obj['version'] != 1 or type(obj['objects']) is not dict or len(obj['objects']) > MAX_OBJECTS:
            raise ImageError('index-shape')
        total = 0
        for path, meta in obj['objects'].items():
            if not isinstance(path, str) or not _OBJECT.fullmatch(path) or type(meta) is not dict or set(meta) != {'sha256', 'bytes', 'width', 'height'}:
                raise ImageError('index-entry')
            digest = meta['sha256']
            if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or any(type(meta[k]) is not int for k in ('bytes','width','height')) or not 0 < meta['bytes'] <= MAX_IMAGE_BYTES:
                raise ImageError('index-entry')
            f = self.objects / (digest + '.jpg')
            _safe_path(f, directory=False)
            if f.stat().st_size != meta['bytes']:
                raise ImageError('index-content')
            b = f.read_bytes()
            if len(b) != meta['bytes'] or hashlib.sha256(b).hexdigest() != digest or _jpeg_dimensions(b) != (meta['width'],meta['height']):
                raise ImageError('index-content')
            total += len(b)
        if total > MAX_STORE_BYTES:
            raise ImageError('quota')
        self._disk_usage()
        return obj['objects']

    def _disk_usage(self):
        _safe_path(self.objects, directory=True)
        count = size = 0
        for f in self.objects.iterdir():
            if not re.fullmatch(r'[0-9a-f]{64}\.jpg', f.name):
                raise ImageError('unknown-file')
            _safe_path(f, directory=False)
            n = f.stat().st_size
            if not 0 < n <= MAX_IMAGE_BYTES:
                raise ImageError('object-size')
            count += 1
            size += n
        if count > MAX_OBJECTS or size > MAX_STORE_BYTES:
            raise ImageError('quota')
        return count, size

    def issue(self):
        now = int(self.clock())
        self.credentials = {k:v for k,v in self.credentials.items() if v['expires'] > now}
        if len(self.credentials) >= MAX_ISSUERS:
            raise ImageError('issuer-quota')
        key, secret, token, session = (secrets.token_hex(16), secrets.token_hex(32), secrets.token_hex(32), secrets.token_hex(16))
        prefix = PREFIX + session + '/'
        self.credentials[key] = {'secret':secret,'token':token,'expires':now+CREDENTIAL_TTL,'prefix':prefix}
        return {'accessKeyId':key,'securityToken':token,'bucket':'open','accessKeySecret':secret,'endpoint':'https://ys4fun.com','prefix':prefix,'expiration':datetime.fromtimestamp(now+CREDENTIAL_TTL, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}

    def put(self, path, data):
        if not _OBJECT.fullmatch(path) or len(data) > MAX_IMAGE_BYTES:
            raise ImageError('object')
        dims = _jpeg_dimensions(data)
        sha = hashlib.sha256(data).hexdigest()
        meta = {'sha256':sha,'bytes':len(data),'width':dims[0],'height':dims[1]}
        if path in self.index:
            if self.index[path] != meta:
                raise ImageError('conflict')
            if self.read(path) != data:
                raise ImageError('conflict')
            return meta
        count, size = self._disk_usage()
        target = self.objects / (sha + '.jpg')
        exists = target.exists() or target.is_symlink()
        if len(self.index) >= MAX_OBJECTS or sum(v['bytes'] for v in self.index.values()) + len(data) > MAX_STORE_BYTES or (not exists and (count >= MAX_OBJECTS or size + len(data) > MAX_STORE_BYTES)):
            raise ImageError('quota')
        _safe_path(self.objects, directory=True)
        if exists:
            _safe_path(target, directory=False)
            if target.read_bytes() != data:
                raise ImageError('conflict')
        else:
            _safe_path(target, missing=True)
            # Publish only fully written bytes, with exclusive hard-link creation.
            temp = self.root / ('.object-' + secrets.token_hex(16) + '.tmp')
            _safe_path(temp, missing=True)
            try:
                with temp.open('xb') as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                _safe_path(self.objects, directory=True)
                os.link(temp, target)
            finally:
                if temp.exists():
                    temp.unlink()
        updated = dict(self.index)
        updated[path] = meta
        payload = json.dumps({'version':1,'objects':updated}, sort_keys=True, separators=(',',':')).encode('ascii')
        tmp = self.root / ('.index-' + secrets.token_hex(16) + '.tmp')
        _safe_path(self.root, directory=True)
        _safe_path(tmp, missing=True)
        try:
            with tmp.open('xb') as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            _safe_path(self.index_path, missing=True)
            os.replace(tmp, self.index_path)
        finally:
            if tmp.exists():
                tmp.unlink()
        self.index = updated
        return meta

    def read(self, path):
        meta = self.index.get(path)
        if not meta:
            raise ImageError('not-found')
        f = self.objects / (meta['sha256'] + '.jpg')
        _safe_path(f, directory=False)
        if f.stat().st_size != meta['bytes']:
            raise ImageError('object-corrupt')
        data = f.read_bytes()
        if len(data) != meta['bytes'] or hashlib.sha256(data).hexdigest() != meta['sha256']:
            raise ImageError('object-corrupt')
        return data

    def validate_picture_link(self, url, *, category='room_edit'):
        try:
            if type(url) is not str or '?' in url or '#' in url:
                return False
            u = urlsplit(url)
            if u.scheme != 'https' or u.netloc not in (HOST, HOST + ':443') or u.query or u.fragment or not _OBJECT.fullmatch(u.path):
                return False
            if u.path.rsplit('/', 2)[-2] != category:
                return False
            self.read(u.path)
            return True
        except (ValueError, TypeError, OSError, ImageError):
            return False

    def close(self):
        self.credentials.clear()


def _headers(raw):
    if type(raw) is not bytes or len(raw) > 32768 or not raw.endswith(b'\r\n\r\n'):
        raise ImageError('header')
    rows = raw[:-4].split(b'\r\n')
    if len(rows) > 101:
        raise ImageError('header')
    parts = rows[0].split(b' ')
    if len(parts) != 3 or parts[2] != b'HTTP/1.1' or any(not 33 <= c <= 126 for c in parts[1]):
        raise ImageError('request-line')
    headers = {}
    for row in rows[1:]:
        name, sep, val = row.partition(b':')
        name = name.lower()
        if not sep or not _TOKEN.fullmatch(name) or name in headers or any(c < 32 or c > 126 for c in val):
            raise ImageError('header')
        headers[name] = val.strip()
    if headers.get(b'host') not in (HOST.encode(), (HOST + ':443').encode()) or b'transfer-encoding' in headers or b'connection' in headers and headers[b'connection'].lower() not in (b'close', b'keep-alive'):
        raise ImageError('host')
    return parts[0].decode('ascii'), parts[1].decode('ascii'), headers


def _length(headers, limit):
    value = headers.get(b'content-length', b'0')
    if not re.fullmatch(rb'0|[1-9][0-9]{0,9}', value):
        raise ImageError('length')
    n = int(value)
    if n > limit:
        raise ImageError('size')
    return n


def _response(data=b'', content_type=b'application/octet-stream', extra=b''):
    return b'HTTP/1.1 200 OK\r\nContent-Type: '+content_type+b'\r\nContent-Length: '+str(len(data)).encode()+b'\r\nConnection: close\r\n'+extra+b'\r\n'+data


class SdkImageExtension:
    def __init__(self, delegate, store, app_id, channel_id):
        self.delegate, self.store = delegate, store
        self.app_id, self.channel_id = str(app_id), str(channel_id)

    def __getattr__(self, name):
        return getattr(self.delegate, name)

    async def handle_request(self, reader, raw, role):
        return await self._handle(reader, None, raw, role)

    async def handle_stream_request(self, reader, writer, raw, role):
        return await self._handle(reader, writer, raw, role)

    async def _handle(self, reader, writer, raw, role):
        first = raw.split(b'\r\n',1)[0].split(b' ')
        target = first[1] if len(first) > 1 else b''
        route = target.split(b'?',1)[0]
        if route != STS_PATH.encode() and not route.startswith(b'/aglocal-media/'):
            return await self.delegate.handle_request(reader, raw, role)
        kind = 'sdk-image-sts' if route == STS_PATH.encode() else 'sdk-image-object'
        stage = 'header'
        try:
            method, target, h = _headers(raw)
            if role != 'update':
                raise ImageError('role')
            if kind == 'sdk-image-sts':
                stage = 'sts-query'
                if method != 'GET' or b'expect' in h:
                    raise ImageError('method')
                path, sep, query = target.partition('?')
                if not sep or '%' in query or '+' in query:
                    raise ImageError('query')
                pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=5)
                q = dict(pairs)
                if len(q) != 5 or set(q) != {'appId','channelId','timestamp','nonce','signature'} or q['appId'] != self.app_id or q['channelId'] != self.channel_id or not all(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', v) for v in q.values()) or not re.fullmatch(r'[0-9a-fA-F]{32}',q['signature']) or not re.fullmatch(r'[0-9]{10,13}',q['timestamp']):
                    raise ImageError('query')
                timestamp = int(q['timestamp'])
                if timestamp > 9999999999:
                    timestamp //= 1000
                if abs(self.store.clock() - timestamp) > DATE_SKEW:
                    raise ImageError('timestamp')
                stage = 'sts-body'
                n = _length(h, MAX_BODY_BYTES)
                body = await self._read(reader, n)
                if body:
                    content_type = h.get(b'content-type',b'').split(b';',1)[0].lower()
                    if content_type == b'application/json':
                        obj = resources._base._decode_json(body)
                        if type(obj) is not dict or len(obj) > 32 or any(type(k) is not str or len(k) > 64 or type(v) not in (str,int,float,bool,type(None)) or len(str(v)) > 2048 for k,v in obj.items()):
                            raise ImageError('body')
                    elif content_type == b'application/x-www-form-urlencoded':
                        text = body.decode('utf8')
                        if re.search(r'%(?![0-9a-fA-F]{2})', text):
                            raise ImageError('body')
                        pairs = parse_qsl(text,keep_blank_values=True,strict_parsing=True,max_num_fields=32)
                        if len(dict(pairs)) != len(pairs) or any(not k or len(k)>64 or len(v)>2048 for k,v in pairs):
                            raise ImageError('body')
                    else:
                        raise ImageError('body')
                data = json.dumps({'errorCode':'0','data':self.store.issue()},separators=(',',':')).encode()
                return resources.ExtensionResult(_response(data,b'application/json'),kind,events=(('sdk_image',{'stage':'sts-issued','body_bytes':n}),))
            stage = 'object-path'
            if '?' in target or not _OBJECT.fullmatch(target):
                raise ImageError('path')
            if method == 'GET':
                if _length(h, 0) or b'expect' in h:
                    raise ImageError('body')
                data = self.store.read(target)
                return resources.ExtensionResult(_response(data,b'image/jpeg'),kind,events=(('sdk_image',{'stage':'get-complete','body_bytes':len(data)}),))
            if method != 'PUT':
                raise ImageError('method')
            n = _length(h, MAX_IMAGE_BYTES)
            if not n or h.get(b'content-type') != b'image/jpeg':
                raise ImageError('content-type')
            stage = 'put-authorization'
            auth = h.get(b'authorization',b'').decode('ascii')
            m = re.fullmatch(r'OSS ([0-9a-f]{32}):([A-Za-z0-9+/]{27}=)', auth)
            if not m:
                raise ImageError('authorization')
            cred = self.store.credentials.get(m.group(1))
            if not cred or cred['expires'] <= self.store.clock() or not target.startswith('/'+cred['prefix']) or not hmac.compare_digest(h.get(b'x-oss-security-token',b''),cred['token'].encode()):
                raise ImageError('credential')
            date = h.get(b'date',b'').decode('ascii')
            dt = email.utils.parsedate_to_datetime(date)
            if dt is None or dt.tzinfo is None or abs(self.store.clock()-dt.timestamp()) > DATE_SKEW:
                raise ImageError('date')
            if h.get(b'x-oss-storage-class') != b'Standard' or set(k for k in h if k.startswith(b'x-oss-')) != {b'x-oss-security-token',b'x-oss-storage-class'}:
                raise ImageError('oss-header')
            md5 = h.get(b'content-md5',b'').decode('ascii')
            canonical = '\n'.join(['PUT',md5,'image/jpeg',date,'x-oss-security-token:'+cred['token'],'x-oss-storage-class:Standard','/open'+target])
            signature = base64.b64encode(hmac.new(cred['secret'].encode(),canonical.encode(),hashlib.sha1).digest()).decode()
            if not hmac.compare_digest(signature,m.group(2)):
                raise ImageError('signature')
            stage = 'put-body'
            expect = h.get(b'expect')
            if expect is not None:
                if expect.lower() != b'100-continue' or writer is None:
                    raise ImageError('expect')
                writer.write(b'HTTP/1.1 100 Continue\r\n\r\n')
                await writer.drain()
            data = await self._read(reader, n)
            digest = hashlib.md5(data).digest()
            if md5 and not hmac.compare_digest(md5,base64.b64encode(digest).decode()):
                raise ImageError('md5')
            stage = 'put-store'
            meta = self.store.put(target,data)
            extra = b'ETag: "'+digest.hex().encode()+b'"\r\nx-oss-request-id: '+secrets.token_hex(16).encode()+b'\r\n'
            return resources.ExtensionResult(_response(extra=extra),kind,events=(('sdk_image',{'stage':'put-complete','body_bytes':len(data),'width':meta['width'],'height':meta['height']}),))
        except (ImageError, ValueError, TypeError, UnicodeError, OSError, OverflowError, RecursionError, asyncio.TimeoutError, asyncio.IncompleteReadError, resources._base._DuplicateJsonKey):
            return resources.ExtensionResult(resources.REFUSAL_RESPONSE,kind,events=(('sdk_image',{'stage':stage}),),status=400)

    async def _read(self, reader, n):
        if not n:
            return b''
        if reader is None:
            raise ImageError('reader')
        return await asyncio.wait_for(reader.readexactly(n),timeout=resources.REQUEST_TIMEOUT_SECONDS)
