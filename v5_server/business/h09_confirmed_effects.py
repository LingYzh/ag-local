"""Offline confirmed-effect reconstruction; never executes business rules.

Normal commits build deltas from already loaded DTOs and bounded overlays.
Capture and verification intentionally audit the full database offline.
"""
from copy import deepcopy
from hashlib import sha256
import json

from v5_server.business.h09_history import PersistentMapView, PersistentSetView, _key
from v5_server.business.h09_sqlite_store import (
    StoreError, canonical, parse, _index_encode, _index_decode, decode_persisted_payload,
)

INITIAL = 'ag-local-initial-state-v1'
DELTA = 'ag-local-delta-v1'
ANCHOR = 'ag-local-effect-v1'
REFERENCE = 'ag-local-effect-ref-v1'
MAX_DEPTH = 128
MAX_OPS = 1000000


def _fail():
    raise ValueError('confirmed-effect-invalid')


def _hash(value):
    return sha256(canonical(value)).hexdigest()


def _json(raw):
    if type(raw) is not bytes:
        _fail()
    try:
        value = json.loads(raw)
        # Canonical bytes have a single representation, so duplicate keys,
        # non-finite numbers and alternate encodings cannot pass this check.
        if canonical(value) == raw:
            return value
    except (ValueError, RecursionError, StoreError):
        pass
    # Preserve the store's specific malformed-input errors on the cold path.
    canonical(parse(raw))
    _fail()


def _heads(heads):
    result = {}
    for stream, head in heads.items():
        if type(head) is dict:
            if set(head) != {'count', 'chain_head'}:
                _fail()
            count, chain = head['count'], head['chain_head']
        else:
            count, chain = head.count, head.chain_head
        if (type(stream) is not str or not stream or type(count) is not int or count < 0
                or not _is_hash(chain)):
            _fail()
        result[stream] = {'count': count, 'chain_head': chain}
    return result


def _is_hash(value):
    return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _domain(value):
    if type(value) is not dict or set(value) != {'version','ruleset_id','context_sha256','frontier','payload'}:
        _fail()
    if (type(value['version']) is not int or value['version'] < 1 or
            type(value['ruleset_id']) is not str or not value['ruleset_id'] or
            not _is_hash(value['context_sha256']) or type(value['frontier']) is not dict):
        _fail()
    return {**{k:deepcopy(value[k]) for k in ('version','ruleset_id','context_sha256','frontier')},
            'payload': _json(value['payload']) if type(value['payload']) is bytes else deepcopy(value['payload'])}


def _diff(old, new, *, canonical_sorted_keys=False):
    if type(canonical_sorted_keys) is not bool: _fail()
    result = []
    path = []

    def walk(a,b):
        if len(path) > MAX_DEPTH or len(result) > MAX_OPS:
            _fail()
        if type(a) is dict and type(b) is dict:
            if canonical_sorted_keys:
                # Canonical JSON preserves sorted string-key order after parsing.
                for key in a:
                    if key not in b:
                        path.append(key)
                        result.append({'op':'remove','path':path.copy()})
                        path.pop()
                for key in b:
                    if key not in a:
                        path.append(key)
                        result.append({'op':'set','path':path.copy(),'value':b[key]})
                        path.pop()
                for key in a:
                    if key in b:
                        path.append(key)
                        walk(a[key],b[key])
                        path.pop()
            elif a.keys() == b.keys() and all(type(key) is str for key in a):
                common_keys = sorted(a)
                for key in common_keys:
                    path.append(key)
                    walk(a[key],b[key])
                    path.pop()
            else:
                for key in sorted(a.keys() - b.keys()):
                    path.append(key)
                    result.append({'op':'remove','path':path.copy()})
                    path.pop()
                for key in sorted(b.keys() - a.keys()):
                    path.append(key)
                    result.append({'op':'set','path':path.copy(),'value':b[key]})
                    path.pop()
                for key in sorted(a.keys() & b.keys()):
                    path.append(key)
                    walk(a[key],b[key])
                    path.pop()
        elif type(a) is list and type(b) is list:
            for index in range(min(len(a),len(b))):
                path.append(index)
                walk(a[index],b[index])
                path.pop()
            if len(a) != len(b):
                common=min(len(a),len(b))
                result.append({'op':'splice','path':path.copy(),'start':common,'delete':len(a)-common,'items':b[common:]})
        else:
            if type(a) is type(b):
                if type(a) in (str, int, bool, type(None)):
                    if a == b:
                        return
                elif canonical(a) == canonical(b):
                    # Keep signed zero and the existing canonical float rules.
                    return
            result.append({'op':'set','path':path.copy(),'value':b})
    walk(old,new)
    del walk
    if len(result) > MAX_OPS: _fail()
    return result


def _apply_patch(value, ops):
    if type(ops) is not list or len(ops) > MAX_OPS: _fail()
    value = deepcopy(value)
    for op in ops:
        if type(op) is not dict or op.get('op') not in ('set','remove','splice'): _fail()
        shape = {'set':{'op','path','value'},'remove':{'op','path'},'splice':{'op','path','start','delete','items'}}
        if set(op) != shape[op['op']]: _fail()
        path = op['path']
        if type(path) is not list or len(path) > MAX_DEPTH: _fail()
        if op['op'] == 'splice':
            target=value
            for key in path:
                if type(target) is dict and type(key) is str and key in target: target=target[key]
                elif type(target) is list and type(key) is int and 0 <= key < len(target): target=target[key]
                else: _fail()
            start,delete,items=op['start'],op['delete'],op['items']
            if (type(target) is not list or type(start) is not int or type(delete) is not int
                    or type(items) is not list or start < 0 or delete < 0 or start+delete > len(target)): _fail()
            target[start:start+delete]=deepcopy(items)
            continue
        if not path:
            if op['op'] != 'set': _fail()
            value = deepcopy(op['value']); continue
        target = value
        for key in path[:-1]:
            if type(target) is dict and type(key) is str and key in target: target = target[key]
            elif type(target) is list and type(key) is int and 0 <= key < len(target): target = target[key]
            else: _fail()
        key = path[-1]
        if type(target) is dict and type(key) is str:
            if op['op'] == 'remove':
                if key not in target: _fail()
                del target[key]
            else: target[key] = deepcopy(op['value'])
        elif type(target) is list and type(key) is int and 0 <= key < len(target) and op['op'] == 'set':
            target[key] = deepcopy(op['value'])
        else: _fail()
    return value


def _valid_index_key(encoded):
    if type(encoded) is not str: _fail()
    doc = parse(encoded.encode('ascii'))
    if type(doc) is not list or len(doc) != 2 or doc[0] not in ('str','int','bool') or type(doc[1]).__name__ != doc[0] or _key(doc[1]) != encoded:
        _fail()


def _index_value(doc):
    raw = canonical(doc)
    value = _index_decode(raw)
    if _index_encode(value) != raw: _fail()
    return doc


def _receipt(row):
    if type(row) is not dict or set(row) != {'key','family','input_sha256','source','origin','result'}: _fail()
    if (type(row['key']) is not str or not row['key'] or type(row['family']) is not str or not row['family']
            or not _is_hash(row['input_sha256']) or row['origin'] not in ('legacy_state','legacy_seed','mutation')): _fail()
    src = row['source']
    if src is not None and (type(src) is not list or len(src) != 2 or type(src[0]) is not str or type(src[1]) is not int or src[1] < 1): _fail()
    canonical(row['result'])
    return row


def capture_initial(store):
    """Read the entire committed materialization; offline import/audit only."""
    store._ensure()
    db = store._conn
    domains = {}
    for name,version,rules,context,frontier,payload,payload_hash in db.execute(
            'SELECT domain,codec_version,ruleset_id,context_sha256,frontier_payload,payload,payload_sha256 FROM domain_states ORDER BY domain'):
        if sha256(payload).hexdigest() != payload_hash: _fail()
        domains[name] = _domain({'version':version,'ruleset_id':rules,'context_sha256':context,'frontier':parse(frontier),'payload':decode_persisted_payload(payload)})
    raw, fields_hash = db.execute('SELECT canonical_payload,payload_sha256 FROM current_fields WHERE singleton=1').fetchone()
    if sha256(raw).hexdigest() != fields_hash: _fail()
    fields = _json(raw)
    if type(fields) is not dict: _fail()
    indexes = {}
    for name,kind,count in db.execute('SELECT namespace,kind,item_count FROM index_namespaces ORDER BY namespace'):
        if kind not in ('map','set'): _fail()
        entries = []
        for key, payload in db.execute('SELECT item_key,value_payload FROM index_entries WHERE namespace=? ORDER BY item_key',(name,)):
            _valid_index_key(key); doc = parse(payload); _index_value(doc); entries.append([key,doc])
        if len(entries) != count: _fail()
        indexes[name] = {'kind':kind,'entries':entries}
    receipts = []
    for key,family,ih,origin,raw,source_seq,stream,seq in db.execute('''SELECT c.receipt_key,c.family,c.input_sha256,c.origin,c.result_payload,c.source_seq,j.stream,j.stream_seq
            FROM claim_receipts c LEFT JOIN journal_records j ON j.global_seq=c.source_seq ORDER BY c.receipt_key'''):
        if source_seq is not None and (stream is None or seq is None): _fail()
        source = None if source_seq is None else [stream,seq]
        row={'key':key,'family':family,'input_sha256':ih,'source':source,'origin':origin,'result':parse(raw)}
        receipts.append(_receipt(row))
    return {'format':INITIAL,'domains':domains,'fields':fields,
            'indexes':indexes,'receipts':receipts,'heads':_heads(store.heads)}


class _DomainDocumentCache:
    """Validated parsed documents, reusable only with their exact source bytes."""
    __slots__ = ('_entries',)

    def __init__(self):
        self._entries = {}

    def lookup(self, name, raw):
        entry = self._entries.get(name)
        if type(entry) is tuple and len(entry) == 2 and entry[0] is raw:
            return True, entry[1]
        return False, None

    def store(self, name, raw, document):
        if type(name) is not str or type(raw) is not bytes:
            _fail()
        self._entries[name] = (raw, document)

    def update(self, other):
        if type(other) is not _DomainDocumentCache:
            _fail()
        self._entries.update(other._entries)


def build_delta(previous_domains, previous_fields, prepared, old_heads, *,
                previous_domain_cache=None, next_domain_cache=None):
    if type(previous_domains) is not dict or type(previous_fields) is not dict or type(prepared) is not dict: _fail()
    if (previous_domain_cache is not None and type(previous_domain_cache) is not _DomainDocumentCache
            or next_domain_cache is not None and type(next_domain_cache) is not _DomainDocumentCache): _fail()
    if not {'domains','fields','indexes','receipts','appended'} <= set(prepared): _fail()
    old_heads = _heads(old_heads); new_heads = deepcopy(old_heads)
    appended = prepared['appended']
    if type(appended) is not dict or set(appended) - set(old_heads): _fail()
    for stream,rows in appended.items():
        if type(rows) is not list: _fail()
        head = new_heads[stream]
        for row in rows:
            if type(row) is not dict: _fail()
            head['chain_head'] = sha256(bytes.fromhex(head['chain_head']) + sha256(canonical(row)).digest()).hexdigest()
            head['count'] += 1
    domains = {}
    for name,new in prepared['domains'].items():
        if type(name) is not str or not name: _fail()
        new_raw = new.get('payload') if type(new) is dict else None
        new = _domain(new)
        old_raw = previous_domains.get(name)
        old = None
        if old_raw is not None:
            found, cached = (previous_domain_cache.lookup(name, old_raw)
                             if previous_domain_cache is not None else (False, None))
            if found:
                # Only reuse a parse that was validated for this exact immutable
                # bytes object. Equal bytes from another source still take the
                # canonical parser below.
                old = cached
            else:
                old = _json(old_raw)
                if previous_domain_cache is not None:
                    previous_domain_cache.store(name, old_raw, old)
        new_payload = new.pop('payload')
        if next_domain_cache is not None and type(new_raw) is bytes:
            next_domain_cache.store(name, new_raw, new_payload)
        # The new bytes were checked above; cached old bytes were checked when
        # their exact object was first read, otherwise they were checked here.
        domains[name] = {'base':None if old_raw is None else sha256(old_raw).hexdigest(),
                         'new':sha256(new_raw).hexdigest() if type(new_raw) is bytes else _hash(new_payload),
                         'meta':new,'patch':_diff(
                             old,new_payload,
                             canonical_sorted_keys=type(old_raw) is bytes and type(new_raw) is bytes,
                         )}
    fields = prepared['fields']
    if type(fields) is not dict: _fail()
    index_changes = {}
    for view in prepared['indexes']:
        if type(view) not in (PersistentMapView,PersistentSetView) or view.namespace in index_changes: _fail()
        changes = []
        for key,(original,present,value) in sorted(view._changes.items()):
            _valid_index_key(key)
            if type(original) is not bool or type(present) is not bool: _fail()
            encoded = parse(_index_encode(value)) if present else None
            changes.append({'key':key,'before':original,'present':present,'value':encoded})
        index_changes[view.namespace] = {'kind':view._kind,'changes':changes}
    receipts=[]
    for row in prepared['receipts']:
        if type(row) is not dict or set(row) != {'key','family','input_sha256','source','result'}: _fail()
        source=row['source']
        if type(source) not in (list,tuple) or len(source)!=2 or source[0] not in appended or type(source[1]) is not int or not 1<=source[1]<=len(appended[source[0]]): _fail()
        item={'key':row['key'],'family':row['family'],'input_sha256':row['input_sha256'],
              'source':[source[0],old_heads[source[0]]['count']+source[1]],'origin':'mutation','result':deepcopy(row['result'])}
        receipts.append(_receipt(item))
    return {'format':DELTA,'base_heads':old_heads,'heads':new_heads,'domains':domains,
            'fields':{'base':_hash(previous_fields),'new':_hash(fields),'patch':_diff(previous_fields,fields)},
            'indexes':index_changes,'receipts':receipts}


def apply_delta(snapshot, delta):
    if type(snapshot) is not dict or set(snapshot) != {'format','domains','fields','indexes','receipts','heads'} or snapshot['format'] != INITIAL: _fail()
    if type(delta) is not dict or set(delta) != {'format','base_heads','heads','domains','fields','indexes','receipts'} or delta['format'] != DELTA: _fail()
    result=deepcopy(snapshot)
    if _heads(result['heads']) != _heads(delta['base_heads']): _fail()
    new_heads=_heads(delta['heads'])
    if set(new_heads)!=set(result['heads']) or any(new_heads[k]['count'] < result['heads'][k]['count'] for k in new_heads): _fail()
    if type(delta['domains']) is not dict: _fail()
    for name,change in delta['domains'].items():
        if type(name) is not str or not name or type(change) is not dict or set(change) != {'base','new','meta','patch'}: _fail()
        old=result['domains'].get(name); old_payload=None if old is None else _domain(old)['payload']
        if change['base'] != (None if old is None else _hash(old_payload)) or not _is_hash(change['new']): _fail()
        value=_apply_patch(old_payload,change['patch'])
        if _hash(value)!=change['new']: _fail()
        if type(change['meta']) is not dict or set(change['meta']) != {'version','ruleset_id','context_sha256','frontier'}: _fail()
        result['domains'][name]=_domain({**change['meta'],'payload':value})
    fields=delta['fields']
    if type(fields) is not dict or set(fields) != {'base','new','patch'} or fields['base'] != _hash(result['fields']) or not _is_hash(fields['new']): _fail()
    result['fields']=_apply_patch(result['fields'],fields['patch'])
    if type(result['fields']) is not dict or _hash(result['fields']) != fields['new']: _fail()
    if type(delta['indexes']) is not dict: _fail()
    for namespace,update in delta['indexes'].items():
        if type(namespace) is not str or not namespace or type(update) is not dict or set(update) != {'kind','changes'} or update['kind'] not in ('map','set') or type(update['changes']) is not list: _fail()
        index=result['indexes'].setdefault(namespace,{'kind':update['kind'],'entries':[]})
        if index['kind'] != update['kind']: _fail()
        entries=dict(index['entries']); seen=set()
        for change in update['changes']:
            if type(change) is not dict or set(change) != {'key','before','present','value'}: _fail()
            key=change['key'];_valid_index_key(key)
            if key in seen or type(change['before']) is not bool or type(change['present']) is not bool or (key in entries) != change['before']: _fail()
            seen.add(key)
            if change['present']: entries[key]=_index_value(change['value'])
            else:
                if change['value'] is not None: _fail()
                entries.pop(key,None)
        index['entries']=[[k,entries[k]] for k in sorted(entries)]
    if type(delta['receipts']) is not list: _fail()
    keys={row['key'] for row in result['receipts']}
    for row in delta['receipts']:
        _receipt(row)
        if row['origin'] != 'mutation' or row['key'] in keys or row['source'] is None: _fail()
        stream,seq = row['source']
        if stream not in new_heads or not result['heads'][stream]['count'] < seq <= new_heads[stream]['count']: _fail()
        keys.add(row['key']);result['receipts'].append(deepcopy(row))
    result['receipts'].sort(key=lambda r:r['key']);result['heads']=new_heads
    return result


def verify_reconstruction(store):
    """Audit a checkpoint + every confirmed effect against current SQL state.

    This deliberately scans history/indexes and is not a runtime startup path.
    """
    store._ensure()
    db=store._conn
    checkpoints=db.execute('''SELECT commit_id,format_version,context_sha256,frontier_payload,codec_manifest,
                                      payload,payload_sha256,validation_policy FROM projection_checkpoints''').fetchall()
    if len(checkpoints)!=1: _fail()
    initial_commit,version,context,frontier,manifest,raw,raw_hash,policy=checkpoints[0]
    from v5_server.business.h09_state_codec import compatible_schema_context
    if (version!=1 or not compatible_schema_context(context) or policy!='versioned-state-and-tail-v1'
            or _json(manifest)!={'format':INITIAL,'context_sha256':context}
            or sha256(raw).hexdigest()!=raw_hash): _fail()
    snapshot=_json(decode_persisted_payload(raw))
    if type(snapshot) is not dict or set(snapshot)!={'format','domains','fields','indexes','receipts','heads'} or snapshot['format']!=INITIAL: _fail()
    base_heads=_heads(snapshot['heads'])
    if parse(frontier)!={name:head['count'] for name,head in base_heads.items()}: _fail()
    lineage=[]; current=store.commit_id; visited=set()
    while current!=initial_commit:
        if current in visited: _fail()
        visited.add(current)
        row=db.execute('SELECT parent_commit_id,source_kind FROM commits WHERE commit_id=?',(current,)).fetchone()
        if row is None or row[1]!='mutation' or row[0] is None: _fail()
        lineage.append(current);current=row[0]
    if db.execute('SELECT source_kind FROM commits WHERE commit_id=?',(initial_commit,)).fetchone()!=('legacy_import',): _fail()
    lineage.reverse()
    # No facts can be silently omitted from the initial frontier.
    for stream,head in base_heads.items():
        count=db.execute('SELECT COUNT(*) FROM journal_records WHERE stream=? AND commit_id=?',(stream,initial_commit)).fetchone()[0]
        if count!=head['count']: _fail()
    for commit_id in lineage:
        rows=db.execute('''SELECT stream,stream_seq,effect_payload,effect_sha256,payload_sha256
                           FROM journal_records WHERE commit_id=? ORDER BY global_seq''',(commit_id,)).fetchall()
        if not rows: _fail()
        anchor=(rows[0][0],rows[0][1]); delta=None
        computed=deepcopy(base_heads)
        for i,(stream,seq,effect,effect_hash,payload_hash) in enumerate(rows):
            if stream not in computed or seq!=computed[stream]['count']+1 or effect is None or sha256(effect).hexdigest()!=effect_hash: _fail()
            envelope=_json(decode_persisted_payload(effect))
            if i==0:
                if type(envelope) is not dict or set(envelope)!={'format','delta'} or envelope['format']!=ANCHOR: _fail()
                delta=envelope['delta']
            elif envelope != {'format':REFERENCE,'anchor':list(anchor)}: _fail()
            record=next(store.read_history(store.heads[stream],seq-1,1))
            if sha256(canonical(record)).hexdigest()!=payload_hash: _fail()
            computed[stream]['count']+=1
            computed[stream]['chain_head']=sha256(bytes.fromhex(computed[stream]['chain_head'])+bytes.fromhex(payload_hash)).hexdigest()
        snapshot=apply_delta(snapshot,delta)
        if _heads(snapshot['heads'])!=computed: _fail()
        base_heads=computed
    if base_heads!=_heads(store.heads): _fail()
    # Full audit checks the initial prefix, cold blocks, and SQL consistency.
    store.full_verify()
    if canonical(snapshot)!=canonical(capture_initial(store)): _fail()
    return {'commits':len(lineage),'heads':base_heads,'snapshot':snapshot}
