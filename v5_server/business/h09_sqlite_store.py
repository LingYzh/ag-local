"""Transactional per-save facts, receipts and materialized state.

This module never imports game handlers or executes persisted class names.
Legacy conversion is an explicit caller operation; normal opening is bounded
to the current header and state. Full integrity/history scans are opt-in.
"""
from __future__ import annotations

from contextlib import contextmanager
from collections import OrderedDict
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import struct
import threading
import uuid
import zlib

from v5_server.business.h09_history import HistoryHead, HistoryView, PersistentMapView, PersistentSetView, _key
from v5_server.business.h09_sqlite_schema import SCHEMA_SQL

APPLICATION_ID = 0x41474C53
SCHEMA_VERSION = 1
STREAM_FIELDS = {'role': 'role_transactions', 'daily': 'daily_sign_claims',
                 'seven': 'seven_day_sign_claims', 'monthly': 'monthly_card_claims'}
MAX_RECORD_BYTES = 1024 * 1024
MAX_BLOCK_RECORDS = 64
_TARGET_BLOCK_BYTES = 256 * 1024
MAX_STATE_BYTES = 64 * 1024 * 1024
_PAYLOAD_MAGIC = b'\x00AGZ1'
_HASH = re.compile(r'[0-9a-f]{64}\Z', re.ASCII)
_ACTIVE = set()
_ACTIVE_LOCK = threading.Lock()


class StoreError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _fail(code):
    raise StoreError('sqlite-save-' + code)


def canonical(value):
    try:
        return json.dumps(value,ensure_ascii=True,allow_nan=False,sort_keys=True,
                          separators=(',', ':')).encode('ascii')
    except (ValueError,TypeError,UnicodeError,RecursionError):
        _fail('value-invalid')


def digest(raw):
    return sha256(raw).hexdigest()


def encode_persisted_payload(raw):
    """Optionally compress bounded canonical bytes into the v1 envelope."""
    if type(raw) is not bytes or len(raw) > MAX_STATE_BYTES:
        _fail('payload-invalid')
    if len(raw) < 2048:
        return raw
    packed = zlib.compress(raw,6)
    envelope = _PAYLOAD_MAGIC + struct.pack('>I',len(raw)) + sha256(raw).digest() + packed
    return envelope if len(envelope) <= len(raw)-128 and len(envelope)*10 <= len(raw)*9 else raw


def decode_persisted_payload(data):
    """Decode one bounded envelope or return an unwrapped legacy JSON payload."""
    if type(data) is not bytes or len(data) > MAX_STATE_BYTES + 65536:
        _fail('payload-invalid')
    if not data.startswith(b'\x00'):
        if len(data) > MAX_STATE_BYTES:
            _fail('payload-invalid')
        return data
    header_size = len(_PAYLOAD_MAGIC) + 4 + 32
    if not data.startswith(_PAYLOAD_MAGIC) or len(data) <= header_size:
        _fail('payload-invalid')
    size = struct.unpack('>I',data[len(_PAYLOAD_MAGIC):len(_PAYLOAD_MAGIC)+4])[0]
    if size > MAX_STATE_BYTES:
        _fail('payload-invalid')
    expected_hash = data[len(_PAYLOAD_MAGIC)+4:header_size]
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(data[header_size:],size+1)
    except zlib.error:
        _fail('payload-invalid')
    if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(raw) != size or sha256(raw).digest() != expected_hash):
        _fail('payload-invalid')
    return raw


def parse(raw):
    def pairs(items):
        result = {}
        for key,value in items:
            if key in result:
                _fail('duplicate-key')
            result[key] = value
        return result
    def constant(_):
        _fail('value-invalid')
    try:
        return json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)
    except (ValueError,TypeError,UnicodeError,RecursionError):
        _fail('value-invalid')


def _index_encode(value):
    """Encode only closed built-in value types; never persist executable names."""
    budget = [100000]
    def encode(item, depth):
        budget[0] -= 1
        if depth > 64 or budget[0] < 0:
            _fail('index-value-invalid')
        kind = type(item)
        if item is None:
            return ['null']
        if kind is bool:
            return ['bool',item]
        if kind is int:
            return ['int',str(item)]
        if kind is float and math.isfinite(item):
            return ['float',item.hex()]
        if kind is str:
            return ['str',item]
        if kind in (list,tuple):
            return ['list' if kind is list else 'tuple',[encode(v,depth+1) for v in item]]
        if kind is dict:
            pairs = []
            for key,val in item.items():
                if type(key) not in (str,int,bool):
                    _fail('index-value-invalid')
                pairs.append([encode(key,depth+1),encode(val,depth+1)])
            return ['dict',pairs]
        _fail('index-value-invalid')
    try:
        raw = canonical(['index-value-v1',encode(value,0)])
    except (RecursionError, ValueError, OverflowError):
        _fail('index-value-invalid')
    if len(raw) > MAX_RECORD_BYTES:
        _fail('index-value-too-large')
    return raw


def _index_decode(raw):
    if type(raw) is not bytes or len(raw) > MAX_RECORD_BYTES:
        _fail('index-value-invalid')
    value = parse(raw)
    budget = [100000]
    def decode(node,depth):
        budget[0] -= 1
        if depth > 64 or budget[0] < 0 or type(node) is not list or not node or type(node[0]) is not str:
            _fail('index-value-invalid')
        tag = node[0]
        if tag == 'null' and len(node) == 1:
            return None
        if len(node) != 2:
            _fail('index-value-invalid')
        data = node[1]
        if tag == 'bool' and type(data) is bool:
            return data
        if tag == 'str' and type(data) is str:
            return data
        if tag == 'int' and type(data) is str:
            try:
                result = int(data)
                if str(result) == data:
                    return result
            except ValueError:
                pass
        if tag == 'float' and type(data) is str:
            try:
                result = float.fromhex(data)
                if math.isfinite(result) and result.hex() == data:
                    return result
            except (ValueError,OverflowError):
                pass
        if tag in ('list','tuple') and type(data) is list:
            result = [decode(v,depth+1) for v in data]
            return result if tag == 'list' else tuple(result)
        if tag == 'dict' and type(data) is list:
            result = {}
            for pair in data:
                if type(pair) is not list or len(pair) != 2:
                    _fail('index-value-invalid')
                key = decode(pair[0],depth+1)
                if type(key) not in (str,int,bool) or key in result:
                    _fail('index-value-invalid')
                result[key] = decode(pair[1],depth+1)
            return result
        _fail('index-value-invalid')
    if type(value) is not list or len(value) != 2 or value[0] != 'index-value-v1':
        _fail('index-value-invalid')
    try:
        decoded = decode(value[1],0)
        if _index_encode(decoded) != raw:
            _fail('index-value-invalid')
        return decoded
    except (RecursionError,ValueError,OverflowError):
        _fail('index-value-invalid')
def revision_text(value):
    if type(value) is not int or not 0 <= value <= 0xFFFFFFFFFFFFFFFF:
        _fail('revision-invalid')
    return str(value)


def _binding(value):
    keys = {'session_config_sha256', 'seed_sha256', 'content_config_sha256'}
    if (type(value) is not dict or set(value) != keys
            or any(type(v) is not str or not _HASH.fullmatch(v) for v in value.values())):
        _fail('binding-invalid')
    return dict(value)


def _path(value):
    path = Path(value)
    if (not path.is_absolute() or str(path) != os.path.normpath(str(path))
            or path.suffix not in ('.sqlite3', '.db')
            or str(path).startswith(('\\\\?\\', '\\\\.\\'))):
        _fail('path-invalid')
    for item in (*reversed(path.parents), path):
        try:
            info = item.lstat()
        except FileNotFoundError:
            if item == path:
                continue
            _fail('path-unavailable')
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0) & 0x400:
            _fail('path-invalid')
        if item == path and not stat.S_ISREG(info.st_mode):
            _fail('path-invalid')
    return path


def _connect(path, *, readonly):
    try:
        conn = sqlite3.connect(path.as_uri() + ('?mode=ro' if readonly else '?mode=rw'),
                               uri=True,timeout=2.0,isolation_level=None)
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA trusted_schema=OFF')
        if conn.execute('PRAGMA journal_mode').fetchone()[0] != 'delete':
            conn.close()
            _fail('journal-mode-invalid')
        if readonly:
            conn.execute('PRAGMA query_only=ON')
        else:
            conn.execute('PRAGMA synchronous=EXTRA')
            if conn.execute('PRAGMA synchronous').fetchone()[0] != 3:
                conn.close()
                _fail('synchronous-invalid')
        return conn
    except sqlite3.Error:
        _fail('open-failed')


def _check_sidecars(path):
    for suffix in ('-journal', '-wal', '-shm'):
        sidecar = Path(str(path) + suffix)
        try:
            info = sidecar.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or getattr(info,'st_file_attributes',0) & 0x400:
            _fail('journal-invalid')
        # WAL is not part of the supported save protocol.
        if suffix != '-journal':
            _fail('journal-mode-invalid')


def receipts_for_ids(store, namespace, ids):
    """Read a fixed activity catalog whose receipts use [namespace, save_id, id]."""
    keys = {ident: canonical([namespace, store.save_id, ident]).decode('ascii') for ident in ids}
    found = store.receipts_by_key(list(keys.values()))
    return {ident: found[key] for ident, key in keys.items() if key in found}


class SQLiteStateStore:
    def __init__(self,path,*,binding,save_id,readonly=False):
        self.path = _path(path)
        self.binding = _binding(binding)
        if type(save_id) is not str or not 1 <= len(save_id) <= 128:
            _fail('identity-invalid')
        self.save_id = save_id
        self.readonly = readonly
        self._mutex = threading.RLock()
        self._index_reader = None
        self._mainline_clear_cache = OrderedDict()
        self._conn = None
        self._lock_fd = None
        self._closed = False
        self._reserved = False
        self.metrics = {'history_rows_read':0,'state_rows_read':0,'records_written':0,
                        'domain_bytes_written':0,'effect_bytes_written':0}
        self._key = os.path.normcase(str(self.path))
        try:
            if not readonly:
                with _ACTIVE_LOCK:
                    if self._key in _ACTIVE:
                        _fail('owned')
                    _ACTIVE.add(self._key)
                    self._reserved = True
                self._acquire_lock()
            _check_sidecars(self.path)
            self._conn = _connect(self.path,readonly=readonly)
            info = self.path.stat()
            self._identity = (info.st_dev,info.st_ino)
            self._data_version = self._conn.execute('PRAGMA data_version').fetchone()[0]
            if (self._conn.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                    or self._conn.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION):
                _fail('schema-invalid')
            self._refresh_header()
        except BaseException:
            self.close()
            raise

    def _acquire_lock(self):
        lock_path = Path(str(self.path) + '.lock')
        try:
            if lock_path.exists():
                info = lock_path.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0) & 0x400:
                    _fail('lock-invalid')
            fd = os.open(lock_path,os.O_RDWR | os.O_CREAT | getattr(os,'O_BINARY',0),0o600)
            self._lock_fd = fd
            if os.name == 'nt':
                import msvcrt
                if os.fstat(fd).st_size == 0:
                    os.write(fd,b'\0')
                os.lseek(fd,0,os.SEEK_SET)
                msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            _fail('owned')

    def _ensure(self):
        if self._closed or self._conn is None:
            _fail('closed')
        _path(self.path)
        _check_sidecars(self.path)
        info = self.path.stat()
        if (info.st_dev,info.st_ino) != self._identity:
            _fail('external-replace')
        if self._conn.execute('PRAGMA data_version').fetchone()[0] != self._data_version:
            _fail('external-change')

    def _refresh_header(self):
        row = self._conn.execute('''SELECT save_id,session_config_sha256,seed_sha256,
            content_config_sha256,current_commit_id FROM save_meta WHERE singleton=1''').fetchone()
        if row is None or row[:4] != (self.save_id,self.binding['session_config_sha256'],
                                      self.binding['seed_sha256'],self.binding['content_config_sha256']):
            _fail('binding-mismatch')
        self.commit_id = row[4]
        revision = self._conn.execute('SELECT logical_revision FROM commits WHERE commit_id=?',
                                      (self.commit_id,)).fetchone()
        try:
            valid_revision = revision is not None and revision[0] == revision_text(int(revision[0]))
        except (ValueError, TypeError, OverflowError):
            valid_revision = False
        if not valid_revision:
            _fail('revision-invalid')
        self.revision = int(revision[0])
        self.heads = {stream:HistoryHead(self.save_id,self.commit_id,stream,count,chain)
                      for stream,count,chain in self._conn.execute(
                          'SELECT stream,record_count,chain_head FROM stream_heads')}
        if not set(STREAM_FIELDS).issubset(self.heads):
            _fail('heads-invalid')

    def snapshot(self):
        with self._mutex:
            self._ensure()
            row = self._conn.execute('SELECT canonical_payload,payload_sha256,commit_id FROM current_fields WHERE singleton=1').fetchone()
            if row is None or row[2] != self.commit_id or len(row[0]) > MAX_STATE_BYTES or digest(row[0]) != row[1]:
                _fail('fields-invalid')
            result = parse(row[0])
            if type(result) is not dict:
                _fail('fields-invalid')
            result.update(format_version=7,binding=dict(self.binding),revision=self.revision)
            for stream,field in STREAM_FIELDS.items():
                result[field] = HistoryView(self.heads[stream],self.read_history)
            return result

    def _block(self,block_id):
        row = self._conn.execute('SELECT codec,raw_bytes,raw_sha256,packed_sha256,payload,record_count FROM cold_blocks WHERE block_id=?',(block_id,)).fetchone()
        if row is None:
            _fail('block-missing')
        codec,size,raw_hash,packed_hash,data,count = row
        if not 0 < size <= MAX_RECORD_BYTES or not 0 < len(data) <= MAX_RECORD_BYTES + 65536 or digest(data) != packed_hash:
            _fail('block-invalid')
        if codec == 'zlib-v1':
            decoder = zlib.decompressobj()
            try:
                raw = decoder.decompress(data,size + 1)
            except zlib.error:
                _fail('block-invalid')
            if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                _fail('block-invalid')
        elif codec == 'raw-v1':
            raw = data
        else:
            _fail('block-codec-invalid')
        if len(raw) != size or digest(raw) != raw_hash:
            _fail('block-invalid')
        records = parse(raw)
        if type(records) is not list or len(records) != count or not 1 <= count <= MAX_BLOCK_RECORDS:
            _fail('block-invalid')
        headers = self._conn.execute('SELECT block_offset,stream,stream_seq,payload_raw_bytes,payload_sha256 FROM journal_records WHERE block_id=? ORDER BY block_offset',(block_id,)).fetchall()
        if len(headers) != count:
            _fail('block-map-invalid')
        for index,(offset,stream,seq,size,raw_hash) in enumerate(headers):
            item = records[index]
            if (offset != index or type(item) is not dict or set(item) != {'stream','stream_seq','payload'}
                    or item['stream'] != stream or type(item['stream_seq']) is not int or item['stream_seq'] != seq):
                _fail('block-map-invalid')
            payload = canonical(item['payload'])
            if len(payload) != size or digest(payload) != raw_hash:
                _fail('block-map-invalid')
        return records

    def read_history(self,head,offset,limit):
        with self._mutex:
            self._ensure()
            if (head.save_id != self.save_id or head.stream not in self.heads
                    or type(offset) is not int or type(limit) is not int
                    or offset < 0 or limit < 0 or offset + limit > head.count):
                _fail('cursor-invalid')
            rows = self._conn.execute('''SELECT stream_seq,payload_sha256,payload_raw_bytes,
                hot_payload,block_id,block_offset FROM journal_records
                WHERE stream=? AND stream_seq>? AND stream_seq<=? ORDER BY stream_seq''',
                (head.stream,offset,offset + limit)).fetchall()
            if len(rows) != limit:
                _fail('history-gap')
            result = []
            blocks = {}
            for expected,row in enumerate(rows,offset + 1):
                seq,payload_hash,size,raw,block_id,block_offset = row
                if seq != expected:
                    _fail('history-gap')
                if raw is None:
                    block = blocks.setdefault(block_id,None)
                    if block is None:
                        block = blocks[block_id] = self._block(block_id)
                    if not 0 <= block_offset < len(block):
                        _fail('block-map-invalid')
                    item = block[block_offset]
                    if type(item) is not dict or set(item) != {'stream','stream_seq','payload'} or item.get('stream') != head.stream or item.get('stream_seq') != seq:
                        _fail('block-map-invalid')
                    raw = canonical(item['payload'])
                if len(raw) != size or size > MAX_RECORD_BYTES or digest(raw) != payload_hash:
                    _fail('record-invalid')
                result.append(parse(raw))
            self.metrics['history_rows_read'] += len(result)
            return iter(result)

    def load_domain(self,domain,*,require_current=False):
        with self._mutex:
            self._ensure()
            row = self._conn.execute('''SELECT codec_version,ruleset_id,context_sha256,
                frontier_payload,payload,payload_sha256,commit_id FROM domain_states WHERE domain=?''',(domain,)).fetchone()
            if row is None:
                return None
            return self._read_domain_row(row, require_current=require_current)

    def _read_domain_row(self, row, *, require_current=False):
        version,rules,context,frontier,raw,raw_hash,commit_id = row
        if require_current and commit_id != self.commit_id:
            _fail('domain-stale')
        if len(raw) > MAX_STATE_BYTES + 65536 or digest(raw) != raw_hash:
            _fail('domain-invalid')
        self.metrics['state_rows_read'] += 1
        return {'version':version,'ruleset_id':rules,'context_sha256':context,
                'frontier':parse(frontier),'payload':decode_persisted_payload(raw)}

    def load_previous_payloads(self, names):
        """Read the existing bases of newly touched domains, including inactive layouts."""
        result = {}
        with self._mutex:
            self._ensure()
            for start in range(0, len(names), 128):
                batch = names[start:start + 128]
                parameters = ','.join('?' for _ in batch)
                rows = self._conn.execute(f'''SELECT domain,codec_version,ruleset_id,context_sha256,
                    frontier_payload,payload,payload_sha256,commit_id FROM domain_states
                    WHERE domain IN ({parameters})''', batch)
                for name, *row in rows:
                    result[name] = self._read_domain_row(row)['payload']
        return result

    def _require_open_import(self):
        row = self._conn.execute('SELECT c.source_kind, i.sealed FROM save_meta m JOIN commits c ON c.commit_id=m.current_commit_id JOIN import_state i ON i.singleton=1 WHERE m.singleton=1').fetchone()
        if row != ('legacy_import',0) or self._conn.execute('SELECT COUNT(*) FROM commits').fetchone()[0] != 1:
            _fail('import-sealed')

    def is_import_sealed(self):
        """Read the persisted activation guard without changing the import."""
        with self._mutex:
            self._ensure()
            row = self._conn.execute('SELECT sealed FROM import_state WHERE singleton=1').fetchone()
            if row is None or row[0] not in (0,1):
                _fail('import-state-invalid')
            return row[0] == 1

    def initial_checkpoint_header(self):
        """Inspect bounded checkpoint metadata; never fetch the state payload."""
        with self._mutex:
            self._ensure()
            rows = self._conn.execute('''SELECT p.checkpoint_id,p.commit_id,p.format_version,
                p.context_sha256,p.frontier_payload,p.codec_manifest,p.payload_sha256,p.validation_policy,
                c.source_kind,c.parent_commit_id FROM projection_checkpoints p
                LEFT JOIN commits c ON c.commit_id=p.commit_id LIMIT 2''').fetchall()
            if not rows:
                return None
            if len(rows) != 1:
                _fail('checkpoint-invalid')
            checkpoint_id,commit_id,version,context,frontier,manifest,payload_hash,policy,kind,parent = rows[0]
            if (checkpoint_id != 'initial-'+commit_id or version != 1 or kind != 'legacy_import' or parent is not None
                    or type(context) is not str or not _HASH.fullmatch(context)
                    or type(payload_hash) is not str or not _HASH.fullmatch(payload_hash)
                    or policy != 'versioned-state-and-tail-v1'
                    or type(frontier) is not bytes or len(frontier) > 4096
                    or type(manifest) is not bytes or len(manifest) > 4096):
                _fail('checkpoint-invalid')
            counts = parse(frontier)
            if (type(counts) is not dict or set(counts) != set(self.heads)
                    or any(type(counts[name]) is not int or not 0 <= counts[name] <= head.count
                           for name,head in self.heads.items())
                    or canonical(counts) != frontier
                    or manifest != canonical({'format':'ag-local-initial-state-v1','context_sha256':context})):
                _fail('checkpoint-invalid')
            return {'format':'ag-local-initial-state-v1','context_sha256':context,
                    'frontier':counts,'commit_id':commit_id,'payload_sha256':payload_hash}

    def install_import_domains(self, domains):
        """Install checked DTOs while an offline legacy import remains open."""
        if type(domains) is not dict:
            _fail('domain-invalid')
        written = 0
        with self._mutex, self._transaction():
            self._require_open_import()
            for name,state in domains.items():
                if (type(name) is not str or not name or type(state) is not dict
                        or set(state) != {'payload','version','ruleset_id','context_sha256','frontier'}
                        or type(state['version']) is not int or state['version'] <= 0
                        or type(state['ruleset_id']) is not str or not state['ruleset_id']
                        or type(state['context_sha256']) is not str or not _HASH.fullmatch(state['context_sha256'])
                        or type(state['payload']) is not bytes or len(state['payload']) > MAX_STATE_BYTES):
                    _fail('domain-invalid')
                raw = state['payload']
                physical = encode_persisted_payload(raw)
                values = (state['version'],state['ruleset_id'],self.commit_id,state['context_sha256'],canonical(state['frontier']),physical,digest(physical))
                existing = self._conn.execute('SELECT codec_version,ruleset_id,commit_id,context_sha256,frontier_payload,payload,payload_sha256 FROM domain_states WHERE domain=?',(name,)).fetchone()
                if existing is not None:
                    if (existing[:5] != values[:5] or digest(existing[5]) != existing[6]
                            or decode_persisted_payload(existing[5]) != raw):
                        _fail('domain-conflict')
                if existing is None:
                    self._conn.execute('INSERT INTO domain_states VALUES (?,?,?,?,?,?,?,?)',(name,*values))
                    written += len(physical)
        self.metrics['domain_bytes_written'] += written

    def install_initial_checkpoint(self, snapshot, context_sha256):
        """Install an already reconstructed initial state during offline import."""
        if type(context_sha256) is not str or not _HASH.fullmatch(context_sha256):
            _fail('checkpoint-invalid')
        with self._mutex, self._transaction():
            self._require_open_import()
            _validate_initial_snapshot(snapshot)
            expected_heads = {name:{'count':head.count,'chain_head':head.chain_head}
                              for name,head in self.heads.items()}
            if snapshot['heads'] != expected_heads:
                _fail('checkpoint-invalid')
            raw = canonical(snapshot)
            if len(raw) > MAX_STATE_BYTES:
                _fail('checkpoint-too-large')
            payload = encode_persisted_payload(raw)
            frontier = canonical({name:head.count for name,head in self.heads.items()})
            manifest = canonical({'format':'ag-local-initial-state-v1','context_sha256':context_sha256})
            values = ('initial-'+self.commit_id,self.commit_id,1,context_sha256,frontier,manifest,
                      payload,digest(payload),'versioned-state-and-tail-v1')
            rows = self._conn.execute('SELECT checkpoint_id,commit_id,format_version,context_sha256,frontier_payload,codec_manifest,payload,payload_sha256,validation_policy FROM projection_checkpoints LIMIT 2').fetchall()
            if rows:
                prior = rows[0]
                if (len(rows) != 1 or prior[:6] != values[:6] or prior[8] != values[8]
                        or digest(prior[6]) != prior[7] or decode_persisted_payload(prior[6]) != raw):
                    _fail('checkpoint-conflict')
            if not rows:
                self._conn.execute('INSERT INTO projection_checkpoints VALUES (?,?,?,?,?,?,?,?,?)',values)

    def seal_import(self):
        """Freeze offline import before runtime activation; irreversible in this DB."""
        with self._mutex, self._transaction():
            self._require_open_import()
            self._conn.execute('UPDATE import_state SET sealed=1 WHERE singleton=1')

    def _index_view(self, namespace, kind):
        with self._mutex:
            self._ensure_index_access()
            if type(namespace) is not str or not 1 <= len(namespace) <= 128:
                _fail('index-namespace-invalid')
            row = self._conn.execute('SELECT kind,item_count FROM index_namespaces WHERE namespace=?', (namespace,)).fetchone()
            if row and row[0] != kind:
                _fail('index-kind-conflict')
            return (PersistentMapView if kind == 'map' else PersistentSetView)(self, namespace, row[1] if row else 0, self.commit_id)

    def index_map(self, namespace):
        return self._index_view(namespace, 'map')

    def index_set(self, namespace):
        return self._index_view(namespace, 'set')

    @contextmanager
    def request_index_reads(self):
        """Validate file identity and external writes at the locked request boundaries.

        Index lookups in a single request use one connection and still check
        view lineage on every access. Writes independently validate the store
        before acquiring the SQLite write lock.
        """
        with self._mutex:
            self._ensure()
            previous = self._index_reader
            self._index_reader = threading.get_ident()
            try:
                yield
                self._ensure()
            finally:
                self._index_reader = previous

    def _ensure_index_access(self):
        if self._index_reader != threading.get_ident() or self._closed:
            self._ensure()

    def _check_index_view(self, view):
        self._ensure_index_access()
        if view._store is not self or view._commit_id != self.commit_id:
            _fail('index-stale')

    def _index_get(self, view, key):
        with self._mutex:
            self._check_index_view(view)
            row = self._conn.execute('SELECT value_payload FROM index_entries WHERE namespace=? AND item_key=?', (view.namespace,key)).fetchone()
            return (False,None) if row is None else (True,_index_decode(row[0]))

    def _index_get_many(self, view, keys):
        with self._mutex:
            self._check_index_view(view)
            if type(view) not in (PersistentSetView, PersistentMapView) or not 1 <= len(keys) <= 128:
                _fail('index-cursor-invalid')
            pending = view._changes
            unique = set(keys)
            lookup = unique.difference(pending)
            found = {}
            if lookup:
                params = ','.join('?' for _ in lookup)
                rows = self._conn.execute(
                    f'SELECT item_key,value_payload FROM index_entries WHERE namespace=? AND item_key IN ({params})',
                    (view.namespace, *lookup))
                for key, raw in rows:
                    found[key] = _index_decode(raw)
            for key in unique.intersection(pending):
                _, present, value = pending[key]
                if present:
                    found[key] = value
            if type(view) is PersistentSetView:
                return [key in found for key in keys]
            return [deepcopy(found.get(key)) for key in keys]

    def _index_page(self, view, after_key, limit, reverse=False):
        with self._mutex:
            self._check_index_view(view)
            if (type(view) is not PersistentMapView or (after_key is not None and type(after_key) is not str)
                    or type(limit) is not int or not 1 <= limit <= 128 or type(reverse) is not bool):
                _fail('index-cursor-invalid')
            if len(view._changes) > 128:
                _fail('index-overlay-too-large')
            # Restrict the scan to encoded string keys. Canonical key ordering is
            # stable; callers that need numeric order use fixed-width digit keys.
            lower, upper = '["str",', '["str"-'
            cursor = None if after_key is None else _key(after_key)
            if cursor is not None:
                if reverse:
                    upper = cursor
                else:
                    lower = cursor
            lower_op = '>' if cursor is not None and not reverse else '>='
            direction = 'DESC' if reverse else 'ASC'
            rows = self._conn.execute(
                f'SELECT item_key,value_payload FROM index_entries WHERE namespace=? AND item_key {lower_op} ? AND item_key < ? ORDER BY item_key {direction} LIMIT ?',
                (view.namespace,lower,upper,limit+len(view._changes))).fetchall()
            merged = {key:_index_decode(raw) for key,raw in rows}
            for key,(_,present,value) in view._changes.items():
                if not (key.startswith('["str",') and key < upper
                        and (key > lower if lower_op == '>' else key >= lower)):
                    continue
                if present:
                    merged[key] = deepcopy(value)
                else:
                    merged.pop(key,None)
            result = []
            for encoded in sorted(merged,reverse=reverse)[:limit]:
                decoded = parse(encoded)
                if (type(decoded) is not list or len(decoded) != 2 or decoded[0] != 'str'
                        or type(decoded[1]) is not str or _key(decoded[1]) != encoded):
                    _fail('index-key-invalid')
                result.append((decoded[1],merged[encoded]))
            return result

    def _validate_index_value(self, value):
        _index_encode(value)

    def query_facts(self, stream, *, kind=None, day=None, after_seq=0, limit):
        """Read an indexed, explicitly bounded page of matching facts."""
        with self._mutex:
            self._ensure()
            if stream not in self.heads or type(after_seq) is not int or after_seq < 0 or type(limit) is not int or not 1 <= limit <= 128:
                _fail('cursor-invalid')
            if (kind is None) == (day is None) or (kind is not None and type(kind) is not str) or (day is not None and type(day) is not str):
                _fail('query-invalid')
            column, value = ('kind',kind) if kind is not None else ('logical_day',day)
            rows = self._conn.execute(f'SELECT stream_seq FROM journal_records WHERE stream=? AND {column}=? AND stream_seq>? ORDER BY stream_seq LIMIT ?', (stream,value,after_seq,limit)).fetchall()
            return [(seq, next(self.read_history(self.heads[stream],seq-1,1))) for (seq,) in rows]

    def return_window_draw_count(self, start, end):
        """Recover already committed draws once when adopting an existing return window."""
        if type(start) is not int or type(end) is not int or not 0 <= start < end:
            _fail('query-invalid')
        with self._mutex:
            self._ensure()
            head = self.heads['role']
            matches = self._conn.execute(
                "SELECT stream_seq FROM journal_records WHERE stream='role' AND kind='draw_execute' "
                "AND source_timestamp>=? AND source_timestamp<? ORDER BY stream_seq", (start, end))
            count = 0
            for (seq,) in matches:
                event = next(self.read_history(head, seq - 1, 1))
                count += len(event['request']['rows'])
            return count

    def query_latest_facts(self, stream, *, kinds, limit):
        """Return newest matching facts first, using bounded per-kind index scans."""
        with self._mutex:
            self._ensure()
            if (stream not in self.heads or type(kinds) is not list or not 1 <= len(kinds) <= 32
                    or any(type(kind) is not str or not kind for kind in kinds)
                    or len(set(kinds)) != len(kinds) or type(limit) is not int or not 1 <= limit <= 128):
                _fail('query-invalid')
            sequences = []
            for kind in kinds:
                sequences.extend(row[0] for row in self._conn.execute(
                    'SELECT stream_seq FROM journal_records WHERE stream=? AND kind=? ORDER BY stream_seq DESC LIMIT ?',
                    (stream,kind,limit)))
            sequences.sort(reverse=True)
            return [(seq,next(self.read_history(self.heads[stream],seq-1,1))) for seq in sequences[:limit]]

    def query_mainline_clear_stages(self, stage_ids, start, end, *, observed_at, before_seq):
        """Find clears for a fixed stage set inside one PT activity window.

        This deliberately reads only indexed mainline-clear facts whose
        source timestamps fall inside the requested activity window. It does
        not replay the role ledger, and the first clear for each requested
        stage is enough for condition 401.
        """
        if (type(stage_ids) not in (list, tuple, set, frozenset)
                or not 1 <= len(stage_ids) <= 128
                or any(type(stage) is not int or stage <= 0 for stage in stage_ids)
                or type(start) is not int or type(end) is not int or not 0 <= start < end
                or type(observed_at) is not int or not start <= observed_at < end
                or type(before_seq) is not int or before_seq < 1):
            _fail('query-invalid')
        wanted = set(stage_ids)
        with self._mutex:
            self._ensure()
            version = self._conn.execute(
                "SELECT COALESCE(MAX(stream_seq),0) FROM journal_records "
                "WHERE stream='role' AND kind='chapter_mainline_clear'").fetchone()[0]
            cache_key = (version, start, end, observed_at, before_seq, tuple(sorted(wanted)))
            cached = self._mainline_clear_cache.get(cache_key)
            if cached is not None:
                self._mainline_clear_cache.move_to_end(cache_key)
                return list(cached)
            head = self.heads['role']
            matches = self._conn.execute(
                "SELECT stream_seq FROM journal_records WHERE stream='role' "
                "AND kind='chapter_mainline_clear' AND source_timestamp>=? AND source_timestamp<? "
                "AND source_timestamp<=? AND stream_seq<? ORDER BY stream_seq",
                (start, end, observed_at, before_seq))
            found = set()
            for (seq,) in matches:
                transaction = next(self.read_history(head, seq - 1, 1))
                if (type(transaction) is dict
                        and transaction.get('kind') == 'chapter_mainline_clear'
                        and transaction.get('timestamp') is not None
                        and start <= transaction['timestamp'] < end
                        and transaction.get('target_id') in wanted):
                    found.add(transaction['target_id'])
                    if found == wanted:
                        break
            result = sorted(found)
            self._mainline_clear_cache[cache_key] = tuple(result)
            self._mainline_clear_cache.move_to_end(cache_key)
            while len(self._mainline_clear_cache) > 64:
                self._mainline_clear_cache.popitem(last=False)
            return result

    @contextmanager
    def _transaction(self):
        self._ensure()
        if self.readonly:
            _fail('readonly')
        try:
            self._conn.execute('BEGIN IMMEDIATE')
            self._ensure()
            yield
            self._conn.execute('COMMIT')
        except sqlite3.IntegrityError as exc:
            if self._conn.in_transaction:
                self._conn.execute('ROLLBACK')
            raise StoreError('sqlite-save-constraint-conflict') from exc
        except sqlite3.Error as exc:
            if self._conn.in_transaction:
                self._conn.execute('ROLLBACK')
                raise StoreError('sqlite-save-transaction-failed') from exc
            # COMMIT may have succeeded despite an I/O error; never encourage retry.
            raise StoreError('sqlite-save-transaction-outcome-unknown') from exc
        except BaseException:
            if self._conn.in_transaction:
                self._conn.execute('ROLLBACK')
            raise

    def commit(self,*,expected_revision,fields,appended,domains,receipts=(),effects=None,response_digest=None,indexes=()):
        """Atomically publish a fully prepared business transition.

        Business validation/response preparation is the caller's responsibility.
        This boundary validates lineage and enforces receipt uniqueness.
        """
        with self._mutex:
            self._ensure()
            if expected_revision != self.revision or type(expected_revision) is not int:
                _fail('revision-conflict')
            if expected_revision == 0xFFFFFFFFFFFFFFFF:
                _fail('revision-exhausted')
            if (type(fields) is not dict or type(appended) is not dict or type(domains) is not dict
                    or set(fields) & {*STREAM_FIELDS.values(),'format_version','binding','revision'}
                    or set(appended) - self.heads.keys() or any(type(rows) is not list for rows in appended.values())):
                _fail('candidate-invalid')
            expected_effects = {(stream,i) for stream,rows in appended.items() for i in range(1,len(rows)+1)}
            if effects is None and not expected_effects:
                effects = {}
            if type(effects) is not dict or set(effects) != expected_effects or any(type(v) is not dict for v in effects.values()):
                _fail('effects-invalid')
            if response_digest is not None and (type(response_digest) is not str or not _HASH.fullmatch(response_digest)):
                _fail('response-digest-invalid')
            receipts = tuple(receipts)
            for receipt in receipts:
                if (type(receipt) is not dict or set(receipt) != {'key','family','input_sha256','source','result'}
                        or type(receipt['key']) is not str or not receipt['key']
                        or type(receipt['family']) is not str or not receipt['family']
                        or type(receipt['input_sha256']) is not str or not _HASH.fullmatch(receipt['input_sha256'])
                        or type(receipt['source']) not in (list,tuple) or len(receipt['source']) != 2
                        or tuple(receipt['source']) not in expected_effects):
                    _fail('receipt-invalid')
            indexes = tuple(indexes)
            if len({v.namespace for v in indexes}) != len(indexes):
                _fail('index-duplicate')
            for view in indexes:
                if type(view) not in (PersistentMapView,PersistentSetView):
                    _fail('index-invalid')
                self._check_index_view(view)
            raw_fields = canonical(fields)
            if len(raw_fields) > MAX_STATE_BYTES:
                _fail('state-too-large')
            new_id = secrets.token_hex(16)
            next_revision = expected_revision + 1
            new_heads = dict(self.heads)
            raw_domains = {}
            for name,state in domains.items():
                if (type(name) is not str or not name or type(state) is not dict
                        or set(state) != {'payload','version','ruleset_id','context_sha256','frontier'}
                        or type(state['version']) is not int or state['version'] <= 0
                        or type(state['ruleset_id']) is not str or not state['ruleset_id']
                        or type(state['context_sha256']) is not str or not _HASH.fullmatch(state['context_sha256'])):
                    _fail('domain-invalid')
                raw = state['payload']
                if type(raw) is not bytes or len(raw) > MAX_STATE_BYTES:
                    _fail('domain-invalid')
                raw_domains[name] = (state,encode_persisted_payload(raw))
            added_count = sum(len(rows) for rows in appended.values())
            if not 0 <= added_count <= 128:
                _fail('batch-invalid')
            effect_bytes_written = 0
            with self._transaction():
                current = self._conn.execute('SELECT current_commit_id FROM save_meta WHERE singleton=1').fetchone()[0]
                if current != self.commit_id:
                    _fail('revision-conflict')
                self._conn.execute('UPDATE import_state SET sealed=1 WHERE singleton=1')
                self._conn.execute('INSERT INTO commits VALUES (?,?,?,?,?,?)',
                    (new_id,self.commit_id,revision_text(next_revision),'mutation',digest(raw_fields),response_digest))
                global_seq = self._conn.execute('SELECT COALESCE(MAX(global_seq),0) FROM journal_records').fetchone()[0]
                source_sequences = {}
                for stream,rows in appended.items():
                    head = self.heads[stream]
                    chain = head.chain_head
                    for relative,item in enumerate(rows,1):
                        raw = canonical(item)
                        if not 0 < len(raw) <= MAX_RECORD_BYTES:
                            _fail('record-too-large')
                        global_seq += 1
                        seq = head.count + relative
                        if type(item) is not dict:
                            _fail('record-invalid')
                        effect = encode_persisted_payload(canonical(effects[(stream,relative)]))
                        effect_bytes_written += len(effect)
                        chain = digest(bytes.fromhex(chain) + bytes.fromhex(digest(raw)))
                        self._conn.execute('''INSERT INTO journal_records
                            (global_seq,stream,stream_seq,commit_id,kind,source_timestamp,
                             logical_day,payload_sha256,payload_raw_bytes,hot_payload,effect_payload,effect_sha256)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                            (global_seq,stream,seq,new_id,item.get('kind',stream),item.get('timestamp'),
                             item.get('day'),digest(raw),len(raw),raw,effect,digest(effect)))
                        source_sequences[(stream,relative)] = global_seq
                    self._conn.execute('UPDATE stream_heads SET record_count=?,chain_head=?,commit_id=? WHERE stream=?',
                        (head.count + len(rows),chain,new_id,stream))
                    new_heads[stream] = HistoryHead(self.save_id,new_id,stream,head.count + len(rows),chain)
                for receipt in receipts:
                    source_seq = source_sequences[tuple(receipt['source'])]
                    try:
                        self._conn.execute('INSERT INTO claim_receipts VALUES (?,?,?,?,?,?)',
                            (receipt['key'],receipt['family'],receipt['input_sha256'],source_seq,
                             'mutation',canonical(receipt['result'])))
                    except sqlite3.IntegrityError as exc:
                        raise StoreError('sqlite-save-receipt-conflict') from exc
                self._conn.execute('UPDATE current_fields SET commit_id=?,canonical_payload=?,payload_sha256=? WHERE singleton=1',
                                   (new_id,raw_fields,digest(raw_fields)))
                for name,(state,raw) in raw_domains.items():
                    self._conn.execute('''INSERT INTO domain_states VALUES (?,?,?,?,?,?,?,?)
                        ON CONFLICT(domain) DO UPDATE SET codec_version=excluded.codec_version,
                        ruleset_id=excluded.ruleset_id,commit_id=excluded.commit_id,
                        context_sha256=excluded.context_sha256,frontier_payload=excluded.frontier_payload,
                        payload=excluded.payload,payload_sha256=excluded.payload_sha256''',
                        (name,state['version'],state['ruleset_id'],new_id,state['context_sha256'],
                         canonical(state['frontier']),raw,digest(raw)))
                for view in indexes:
                    self._conn.execute('INSERT INTO index_namespaces VALUES (?,?,0) ON CONFLICT(namespace) DO NOTHING', (view.namespace,view._kind))
                    row = self._conn.execute('SELECT kind,item_count FROM index_namespaces WHERE namespace=?',(view.namespace,)).fetchone()
                    if row != (view._kind,view._count):
                        _fail('index-stale')
                    for key,(original,present,value) in view._changes.items():
                        if present:
                            self._conn.execute('INSERT INTO index_entries VALUES (?,?,?) ON CONFLICT(namespace,item_key) DO UPDATE SET value_payload=excluded.value_payload', (view.namespace,key,_index_encode(value)))
                        elif original:
                            self._conn.execute('DELETE FROM index_entries WHERE namespace=? AND item_key=?',(view.namespace,key))
                    self._conn.execute('UPDATE index_namespaces SET item_count=? WHERE namespace=?',(len(view),view.namespace))
                self._conn.execute('UPDATE save_meta SET current_commit_id=? WHERE singleton=1',(new_id,))
            self._refresh_header()
            self.metrics['records_written'] += added_count
            self.metrics['domain_bytes_written'] += sum(len(raw) for _,raw in raw_domains.values())
            self.metrics['effect_bytes_written'] += effect_bytes_written
            return self.snapshot()

    def compact(self, stream, *, max_records=64, hot_tail=64, wait_for_batch=False, fault=None):
        """Compact one bounded committed prefix; no logical revision changes."""
        with self._mutex:
            self._ensure()
            if stream not in self.heads or type(max_records) is not int or not 1 <= max_records <= 64 or type(hot_tail) is not int or hot_tail < 0:
                _fail('compaction-invalid')
            end = max(0,self.heads[stream].count-hot_tail)
            if end == 0 and wait_for_batch:
                return 0
            if wait_for_batch:
                # A new eligible record is already durable. Accumulate a useful
                # block instead of syncing another SQLite transaction for each click.
                count, size = self._conn.execute('''
                    SELECT COUNT(*), COALESCE(SUM(payload_raw_bytes),0) FROM (
                        SELECT payload_raw_bytes FROM journal_records
                        WHERE stream=? AND stream_seq<=? AND hot_payload IS NOT NULL
                        ORDER BY stream_seq LIMIT ?)''', (stream,end,max_records)).fetchone()
                if count < max_records and size < _TARGET_BLOCK_BYTES:
                    return 0
            with self._transaction():
                current = self._conn.execute('SELECT current_commit_id FROM save_meta WHERE singleton=1').fetchone()[0]
                if current != self.commit_id:
                    _fail('revision-conflict')
                rows = self._conn.execute('SELECT stream_seq,hot_payload,payload_sha256,payload_raw_bytes FROM journal_records WHERE stream=? AND stream_seq<=? AND hot_payload IS NOT NULL ORDER BY stream_seq LIMIT ?', (stream,end,max_records)).fetchall()
                records, sequences = [], []
                block_size = 2  # JSON array brackets
                for seq,raw,raw_hash,size in rows:
                    if len(raw) != size or digest(raw) != raw_hash:
                        _fail('record-invalid')
                    payload = parse(raw)
                    if canonical(payload) != raw:
                        _fail('record-invalid')
                    record = canonical({'stream':stream,'stream_seq':seq,'payload':payload})
                    next_size = block_size + len(record) + (1 if records else 0)
                    if next_size > MAX_RECORD_BYTES:
                        if not records:
                            _fail('block-too-large')
                        break
                    records.append(record)
                    sequences.append(seq)
                    block_size = next_size
                    if block_size >= _TARGET_BLOCK_BYTES:
                        break
                if not records:
                    return 0
                raw = b'[' + b','.join(records) + b']'
                packed = zlib.compress(raw)
                block_id = digest(raw)
                self._conn.execute('INSERT INTO cold_blocks VALUES (?,?,?,?,?,?,?)',(block_id,'zlib-v1',len(records),len(raw),digest(raw),digest(packed),packed))
                if fault:
                    fault('block-inserted')
                for offset,seq in enumerate(sequences):
                    cursor = self._conn.execute('UPDATE journal_records SET hot_payload=NULL,block_id=?,block_offset=? WHERE stream=? AND stream_seq=? AND hot_payload IS NOT NULL',(block_id,offset,stream,seq))
                    if cursor.rowcount != 1:
                        _fail('block-map-invalid')
                if fault:
                    fault('mapped')
                self._conn.execute('UPDATE save_meta SET maintenance_generation=maintenance_generation+1 WHERE singleton=1')
            return len(records)

    def receipt(self,key):
        with self._mutex:
            self._ensure()
            row = self._conn.execute('SELECT family,input_sha256,result_payload FROM claim_receipts WHERE receipt_key=?',(key,)).fetchone()
            return None if row is None else {'family':row[0],'input_sha256':row[1],'result':parse(row[2])}

    def receipts_by_key(self, keys):
        """Read one bounded set of permanent receipts from the same database snapshot."""
        with self._mutex:
            self._ensure()
            if (type(keys) not in (tuple, list) or len(keys) > 128
                    or any(type(key) is not str or not key for key in keys)):
                _fail('receipt-key-invalid')
            if not keys:
                return {}
            params = ','.join('?' for _ in keys)
            rows = self._conn.execute(
                'SELECT receipt_key,family,input_sha256,result_payload FROM claim_receipts '
                f'WHERE receipt_key IN ({params})', keys)
            return {key: {'family': family, 'input_sha256': input_hash, 'result': parse(raw)}
                    for key, family, input_hash, raw in rows}

    def receipt_provenance(self,key):
        """Return immutable receipt origin and its typed source via one key lookup."""
        with self._mutex:
            self._ensure()
            if type(key) is not str or not key:
                _fail('receipt-key-invalid')
            row = self._conn.execute(
                'SELECT c.origin,c.source_seq,j.stream,j.stream_seq FROM claim_receipts c '
                'LEFT JOIN journal_records j ON j.global_seq=c.source_seq WHERE c.receipt_key=?',
                (key,)).fetchone()
            if row is None:
                return None
            origin,source_seq,stream,sequence = row
            if (origin not in ('legacy_state','legacy_seed','mutation')
                    or (source_seq is None and (stream is not None or sequence is not None or origin == 'mutation'))
                    or (source_seq is not None and (type(stream) is not str or not stream
                        or type(sequence) is not int or sequence < 1))):
                _fail('receipt-source-invalid')
            return {'origin':origin,'source':None if source_seq is None else (stream,sequence)}

    def full_verify(self):
        with self._mutex:
            self._ensure()
            if self._conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                _fail('integrity-invalid')
            if self._conn.execute('PRAGMA foreign_key_check').fetchall():
                _fail('reference-invalid')
            for head in self.heads.values():
                chain = digest(('aglocal-stream-v1:' + head.stream).encode('ascii'))
                for offset in range(0,head.count,128):
                    for record in self.read_history(head,offset,min(128,head.count-offset)):
                        chain = digest(bytes.fromhex(chain) + bytes.fromhex(digest(canonical(record))))
                if chain != head.chain_head:
                    _fail('chain-invalid')
            return True

    def backup(self,destination):
        with self._mutex:
            self._ensure()
            target = _path(destination)
            if target.exists():
                _fail('backup-exists')
            fd = os.open(target,os.O_CREAT | os.O_EXCL | os.O_WRONLY,0o600)
            os.close(fd)
            dest = sqlite3.connect(target,isolation_level=None)
            try:
                self._conn.backup(dest)
                if dest.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    _fail('backup-invalid')
            finally:
                dest.close()

    def close(self):
        with self._mutex:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
            if self._lock_fd is not None:
                os.close(self._lock_fd)
                self._lock_fd = None
            if self._reserved:
                with _ACTIVE_LOCK:
                    _ACTIVE.discard(self._key)
                self._reserved = False
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.close()


def import_validated_legacy(path,*,state,original_json,save_id,binding,domains,schema_sql=None,receipts=(),indexes=(),replay_sha256=None):
    """Create a new candidate DB from an already validated logical v7 view.

    Never overwrites a target or changes a source file. Runtime activation and
    semantic replay verification remain separate required steps.
    """
    target = _path(path)
    binding = _binding(binding)
    if (type(state) is not dict or state.get('format_version') != 7
            or state.get('binding') != binding or type(original_json) is not bytes):
        _fail('legacy-invalid')
    if replay_sha256 is not None and (type(replay_sha256) is not str or not _HASH.fullmatch(replay_sha256)):
        _fail('replay-digest-invalid')
    revision = revision_text(state['revision'])
    fd = os.open(target,os.O_WRONLY | os.O_CREAT | os.O_EXCL,0o600)
    os.close(fd)
    conn = sqlite3.connect(target,isolation_level=None)
    try:
        conn.execute('PRAGMA journal_mode=DELETE')
        conn.execute('PRAGMA synchronous=EXTRA')
        conn.execute('PRAGMA foreign_keys=ON')
        # The runtime schema is embedded; a caller-provided prototype is ignored.
        conn.executescript(SCHEMA_SQL)
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('INSERT INTO import_state VALUES (1,0)')
        commit_id = 'import-' + digest(original_json)
        conn.execute('INSERT INTO commits VALUES (?,?,?,?,?,?)',
            (commit_id,None,revision,'legacy_import',digest(canonical(state)),None))
        conn.execute('INSERT INTO save_meta VALUES (1,8,7,?,?,?,?,?,0)',
            (save_id,binding['session_config_sha256'],binding['seed_sha256'],binding['content_config_sha256'],commit_id))
        fields = {key:value for key,value in state.items()
                  if key not in {*STREAM_FIELDS.values(),'format_version','binding','revision'}}
        raw_fields = canonical(fields)
        conn.execute('INSERT INTO current_fields VALUES (1,?,?,?)',(commit_id,raw_fields,digest(raw_fields)))
        global_seq = 0
        for stream in (*STREAM_FIELDS, 'settings', 'login'):
            rows = state[STREAM_FIELDS[stream]] if stream in STREAM_FIELDS else []
            if type(rows) is not list:
                _fail('legacy-invalid')
            chain = digest(('aglocal-stream-v1:' + stream).encode('ascii'))
            conn.execute('INSERT INTO stream_heads VALUES (?,?,?,?)',(stream,len(rows),chain,commit_id))
            for seq,item in enumerate(rows,1):
                global_seq += 1
                raw = canonical(item)
                if not 0 < len(raw) <= MAX_RECORD_BYTES:
                    _fail('record-too-large')
                chain = digest(bytes.fromhex(chain) + bytes.fromhex(digest(raw)))
                conn.execute('''INSERT INTO journal_records
                    (global_seq,stream,stream_seq,commit_id,kind,source_timestamp,logical_day,
                     payload_sha256,payload_raw_bytes,hot_payload) VALUES (?,?,?,?,?,?,?,?,?,?)''',
                    (global_seq,stream,seq,commit_id,item.get('kind',stream),item.get('timestamp'),
                     item.get('day'),digest(raw),len(raw),raw))
            conn.execute('UPDATE stream_heads SET chain_head=? WHERE stream=?',(chain,stream))
        for receipt in receipts:
            source_ref = receipt['source']
            source = None
            if source_ref is not None:
                stream,seq = source_ref
                source = conn.execute('SELECT global_seq FROM journal_records WHERE stream=? AND stream_seq=?',(stream,seq)).fetchone()
                if source is None:
                    _fail('receipt-invalid')
            if receipt['origin'] not in ('legacy_state','legacy_seed'):
                _fail('receipt-invalid')
            conn.execute('INSERT INTO claim_receipts VALUES (?,?,?,?,?,?)',
                (receipt['key'],receipt['family'],receipt['input_sha256'],source[0] if source else None,receipt['origin'],canonical(receipt['result'])))
        for item in indexes:
            namespace,kind,entries = item['namespace'],item['kind'],item['entries']
            if type(namespace) is not str or not 1 <= len(namespace) <= 128 or kind not in ('map','set'):
                _fail('index-invalid')
            conn.execute('INSERT INTO index_namespaces VALUES (?,?,?)',(namespace,kind,len(entries)))
            for key,value in entries:
                if kind == 'set' and value is not True:
                    _fail('index-invalid')
                raw = _index_encode(value)
                conn.execute('INSERT INTO index_entries VALUES (?,?,?)',(namespace,_key(key),raw))
        for name,item in domains.items():
            raw = encode_persisted_payload(item['payload'])
            conn.execute('INSERT INTO domain_states VALUES (?,?,?,?,?,?,?,?)',
                (name,item['version'],item['ruleset_id'],commit_id,item['context_sha256'],
                 canonical(item['frontier']),raw,digest(raw)))
        source_format = parse(original_json).get('format_version')
        conn.execute('INSERT INTO legacy_imports VALUES (?,?,?,?,?,?)',
            (digest(original_json),source_format,commit_id,original_json,digest(canonical(state)),
             replay_sha256 if replay_sha256 is not None else digest(canonical(state))))
        conn.execute('COMMIT')
    except BaseException:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        raise
    finally:
        conn.close()


def _validate_initial_snapshot(snapshot):
    if (type(snapshot) is not dict or set(snapshot) != {'format','domains','fields','indexes','receipts','heads'}
            or snapshot['format'] != 'ag-local-initial-state-v1'
            or type(snapshot['domains']) is not dict or type(snapshot['fields']) is not dict
            or type(snapshot['indexes']) is not dict or type(snapshot['receipts']) is not list
            or type(snapshot['heads']) is not dict):
        _fail('checkpoint-invalid')
    for name,head in snapshot['heads'].items():
        if (type(name) is not str or not name or type(head) is not dict
                or set(head) != {'count','chain_head'} or type(head['count']) is not int or head['count'] < 0
                or type(head['chain_head']) is not str or not _HASH.fullmatch(head['chain_head'])):
            _fail('checkpoint-invalid')


def _verify_fork_checkpoint(store):
    rows = store._conn.execute('SELECT checkpoint_id,commit_id,format_version,context_sha256,frontier_payload,codec_manifest,payload,payload_sha256,validation_policy FROM projection_checkpoints LIMIT 2').fetchall()
    if len(rows) != 1:
        _fail('fork-checkpoints-unsupported')
    checkpoint_id,commit_id,version,context,frontier,manifest,payload,payload_hash,policy = rows[0]
    initial = store._conn.execute("SELECT commit_id FROM commits WHERE parent_commit_id IS NULL AND source_kind='legacy_import'").fetchall()
    if (len(initial) != 1 or commit_id != initial[0][0] or checkpoint_id != 'initial-'+commit_id
            or version != 1 or type(context) is not str or not _HASH.fullmatch(context)
            or policy != 'versioned-state-and-tail-v1' or type(payload) is not bytes
            or len(payload) > MAX_STATE_BYTES + 65536 or digest(payload) != payload_hash):
        _fail('fork-checkpoints-unsupported')
    decoded_payload = decode_persisted_payload(payload)
    snapshot = parse(decoded_payload)
    _validate_initial_snapshot(snapshot)
    if (canonical(snapshot) != decoded_payload or set(snapshot['heads']) != set(store.heads)
            or frontier != canonical({name:head['count'] for name,head in snapshot['heads'].items()})
            or manifest != canonical({'format':'ag-local-initial-state-v1','context_sha256':context})):
        _fail('fork-checkpoints-unsupported')
    try:
        from v5_server.business.h09_confirmed_effects import verify_reconstruction
        result = verify_reconstruction(store)
        if result is False or result is None:
            _fail('fork-reconstruction-invalid')
    except Exception as exc:
        raise StoreError('sqlite-save-fork-reconstruction-invalid') from exc


def fork_verified_save(source_path,target_path,*,binding,source_save_id,target_save_id,baseline_sha256):
    """Create a verified offline promotion copy without changing source data.

    The returned manifest is evidence; the caller must persist it separately and
    must only activate the target after its own deployment verification.
    """
    try:
        parsed_id = uuid.UUID(target_save_id)
        if parsed_id.version != 4 or str(parsed_id) != target_save_id or target_save_id == source_save_id:
            _fail('identity-invalid')
    except (ValueError,TypeError,AttributeError):
        _fail('identity-invalid')
    if type(baseline_sha256) is not str or not _HASH.fullmatch(baseline_sha256):
        _fail('baseline-invalid')
    target = _path(target_path)
    if target.exists():
        _fail('fork-target-exists')
    with SQLiteStateStore(source_path,binding=binding,save_id=source_save_id) as source:
        if os.path.normcase(str(source.path)) == os.path.normcase(str(target)):
            _fail('fork-target-exists')
        # The cooperative owner lock plus SQLite's reserved write lock excludes
        # both managed and non-cooperating writers during verification/copy.
        with source._mutex, source._transaction():
            source._ensure()
            if not source.is_import_sealed():
                _fail('import-unsealed')
            imports = source._conn.execute('SELECT source_sha256,original_json FROM legacy_imports').fetchall()
            if len(imports) != 1 or imports[0][0] != baseline_sha256 or digest(imports[0][1]) != baseline_sha256:
                _fail('baseline-mismatch')
            source.full_verify()
            _verify_fork_checkpoint(source)
            fields = source._conn.execute('SELECT payload_sha256,commit_id FROM current_fields WHERE singleton=1').fetchone()
            if fields is None or fields[1] != source.commit_id:
                _fail('fields-invalid')
            source.snapshot()
            header = {'binding':dict(source.binding),'revision':str(source.revision),'commit_id':source.commit_id,
                      'fields_sha256':fields[0], 'heads':{name:{'count':head.count,'chain_head':head.chain_head}
                                                         for name,head in source.heads.items()}}
            header_sha256 = digest(canonical(header))
            # Create exclusively only after source verification; failed targets
            # remain as evidence and are never silently reused or overwritten.
            try:
                fd = os.open(target,os.O_WRONLY | os.O_CREAT | os.O_EXCL,0o600)
            except FileExistsError:
                _fail('fork-target-exists')
            target_info = os.fstat(fd)
            target_identity = (target_info.st_dev,target_info.st_ino)
            os.close(fd)
            _path(target)
            _check_sidecars(target)
            info = target.stat()
            if (info.st_dev,info.st_ino) != target_identity:
                _fail('external-replace')
            src_copy = _connect(source.path,readonly=True)
            dest = None
            try:
                dest = _connect(target,readonly=False)
                src_copy.backup(dest)
                dest.execute('BEGIN IMMEDIATE')
                changed = dest.execute('UPDATE save_meta SET save_id=? WHERE singleton=1 AND save_id=?',
                                       (target_save_id,source_save_id))
                if changed.rowcount != 1:
                    _fail('identity-invalid')
                dest.execute('COMMIT')
            finally:
                if dest is not None:
                    if dest.in_transaction:
                        dest.execute('ROLLBACK')
                    dest.close()
                src_copy.close()
            _path(target)
            info = target.stat()
            if (info.st_dev,info.st_ino) != target_identity:
                _fail('external-replace')
            with SQLiteStateStore(target,binding=binding,save_id=target_save_id,readonly=True) as copied:
                if not copied.is_import_sealed() or copied.commit_id != source.commit_id or copied.revision != source.revision:
                    _fail('fork-verification-failed')
                copied.full_verify()
                copied.snapshot()
                _verify_fork_checkpoint(copied)
                target_fields = copied._conn.execute('SELECT payload_sha256,commit_id FROM current_fields WHERE singleton=1').fetchone()
                copied_header = {'binding':dict(copied.binding),'revision':str(copied.revision),
                                 'commit_id':copied.commit_id,'fields_sha256':target_fields[0],
                                 'heads':{name:{'count':head.count,'chain_head':head.chain_head}
                                          for name,head in copied.heads.items()}}
                if target_fields[1] != copied.commit_id or digest(canonical(copied_header)) != header_sha256:
                    _fail('fork-verification-failed')
            source._ensure()
            return {'format':'sqlite-verified-fork-v1','source_save_id':source_save_id,
                    'target_save_id':target_save_id,'baseline_sha256':baseline_sha256,
                    'binding':dict(source.binding),'revision':str(source.revision),'commit_id':source.commit_id,
                    'header_sha256':header_sha256}
