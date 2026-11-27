"""Closed, versioned replay-state graph codec. No pickle or input-driven imports.

A store-backed view is a namespace reference, not a copy of its contents. A caller
that encodes a view with pending mutations must commit that view and the encoded
state atomically, and decode only against that committed store.
"""
from datetime import date
from hashlib import sha256
from importlib import import_module
from functools import lru_cache
import json
import math
from copy import deepcopy

from v5_server.business.h09_state_schema import (
    CONTRACTS, SCHEMA_VERSION, CONTRACTS_V1, V1_FINGERPRINT,
    CONTRACTS_V2, V2_FINGERPRINT, CONTRACTS_V3, V3_FINGERPRINT,
    CONTRACTS_V4, V4_FINGERPRINT, CONTRACTS_V5, V5_FINGERPRINT,
    CONTRACTS_V6, V6_FINGERPRINT, CONTRACTS_V7, V7_FINGERPRINT,
    CONTRACTS_V8, V8_FINGERPRINT,
    CONTRACTS_V9, V9_FINGERPRINT,
    CONTRACTS_V10, V10_FINGERPRINT,
    CONTRACTS_V11, V11_FINGERPRINT,
    CONTRACTS_V12, V12_FINGERPRINT,
    CONTRACTS_V13, V13_FINGERPRINT, CONTRACTS_V14, V14_FINGERPRINT, CONTRACTS_V15, V15_FINGERPRINT,
    CONTRACTS_V16, V16_FINGERPRINT, CONTRACTS_V17, V17_FINGERPRINT, CONTRACTS_V18, V18_FINGERPRINT,
    CONTRACTS_V19, V19_FINGERPRINT, CONTRACTS_V20, V20_FINGERPRINT, CONTRACTS_V21, V21_FINGERPRINT,
    CONTRACTS_V22, V22_FINGERPRINT,
    CONTRACTS_V23, V23_FINGERPRINT,
    CONTRACTS_V27, V27_FINGERPRINT, CONTRACTS_V26, V26_FINGERPRINT,
    CONTRACTS_V25, V25_FINGERPRINT, CONTRACTS_V24, V24_FINGERPRINT,
)
from v5_server.network.codec import Codec

MAX_BYTES = 64 * 1024 * 1024
MAX_NODES = 1_000_000
MAX_DEPTH = 128
_EDGE_SCALARS = frozenset((type(None), bool, int, float, str, date))
_TREE_SCALARS = frozenset((type(None), bool, int, str))


@lru_cache(maxsize=1)
def _classes():
    # These names come exclusively from the checked-in schema, never the input.
    result = {}
    for symbol in CONTRACTS:
        module, name = symbol.rsplit('.', 1)
        result[symbol] = getattr(import_module(module), name)
    return result


@lru_cache(maxsize=1)
def schema_fingerprint():
    # The closed contract is assembled once when h09_state_schema is imported.
    data = json.dumps([SCHEMA_VERSION, CONTRACTS], sort_keys=True, separators=(',', ':')).encode('ascii')
    return sha256(data).hexdigest()


def compatible_schema_context(value):
    """Only current and reviewed closed historical readers are admitted."""
    return type(value) is str and value in (
        schema_fingerprint(), V27_FINGERPRINT, V26_FINGERPRINT, V25_FINGERPRINT, V24_FINGERPRINT, V23_FINGERPRINT, V22_FINGERPRINT, V21_FINGERPRINT, V20_FINGERPRINT, V19_FINGERPRINT, V18_FINGERPRINT, V17_FINGERPRINT, V16_FINGERPRINT, V15_FINGERPRINT, V14_FINGERPRINT, V13_FINGERPRINT, V12_FINGERPRINT, V11_FINGERPRINT, V10_FINGERPRINT, V9_FINGERPRINT, V8_FINGERPRINT, V7_FINGERPRINT, V6_FINGERPRINT, V5_FINGERPRINT,
        V4_FINGERPRINT, V3_FINGERPRINT, V2_FINGERPRINT, V1_FINGERPRINT,
    )


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate-json-key')
        result[key] = value
    return result


def _type_name(obj):
    return type(obj).__name__


def _members(obj):
    if hasattr(obj, '__dict__'):
        return vars(obj)
    return {name: getattr(obj, name) for name in getattr(type(obj), '__slots__', ()) if hasattr(obj, name)}


def _check_fields(obj, contract):
    if (type(obj).__module__ == 'v5_server.business.h09_tower_projector'
            and type(obj).__name__ == 'Projector'
            and '_provider_updates' in _members(obj)):
        raise ValueError('checkpoint-unpublished-secondary-provider')
    fields, required = contract
    actual = _members(obj)
    if set(actual) - fields.keys() or set(required) - actual.keys():
        raise ValueError('checkpoint-object-fields-invalid')
    builtins = {'dict': dict, 'list': list, 'tuple': tuple, 'set': set,
                'frozenset': frozenset, 'int': int, 'bool': bool, 'str': str,
                'date': date, 'NoneType': type(None), 'Codec': Codec}
    for symbol, cls in _classes().items():
        if cls.__name__ != 'Projector':
            builtins[cls.__name__] = cls
    if any('Persistent' in kind for kinds in fields.values() for kind in kinds):
        from v5_server.business.h09_history import PersistentMapView, PersistentSetView
        builtins.update(PersistentMapView=PersistentMapView, PersistentSetView=PersistentSetView)
    for field, value in actual.items():
        if not any(type(value) is builtins.get(kind) for kind in fields[field]):
            raise ValueError('checkpoint-object-field-type-invalid: ' + field)


def _check_root(value):
    if type(value) is not dict:
        raise ValueError('checkpoint-root-invalid')
    role = {'own', 'balances', 'sources', 'prior_time', 'row_rewards', 'pictures',
            'task_projector', 'resource_projector', 'shop_projector', 'mail_projector',
            'passport_projector', 'guide_seen', 'gear_projectors'}
    task = {'projector', 'balances', 'sources'}
    if set(value) == role:
        expected = {'own': ('dict',), 'balances': ('dict',), 'sources': ('dict',),
                    'prior_time': ('int',), 'row_rewards': ('list', 'RewardRows'),
                    'pictures': ('dict',), 'task_projector': ('TaskProjector','NoneType'),
                    'resource_projector': ('ResourceProjector','NoneType'), 'shop_projector': ('ShopProjector','NoneType'),
                    'mail_projector': ('MailProjector','NoneType'), 'passport_projector': ('PassportProjector','NoneType'),
                    'guide_seen': ('set','NoneType'), 'gear_projectors': ('dict',)}
    elif set(value) == task:
        expected = {'projector': ('TaskProjector',), 'balances': ('dict',), 'sources': ('dict',)}
    else:
        raise ValueError('checkpoint-root-fields-invalid')
    for key, allowed in expected.items():
        if _type_name(value[key]) not in allowed:
            raise ValueError('checkpoint-root-field-type-invalid: ' + key)


def _canonical_seed_tree(obj, incoming=None):
    """Validate a trusted seed tree and retain descendant identities for alias checks."""
    seen, descendants = set(), []
    def check(value, root=False):
        if type(value) in (str, int, bool, type(None)):
            return
        if type(value) not in (dict, list):
            raise ValueError('not-a-seed-tree')
        ident = id(value)
        if ident in seen or (not root and incoming is not None and incoming.get(ident, 0) > 1):
            raise ValueError('shared-seed-descendant')
        seen.add(ident)
        if not root:
            descendants.append(ident)
        if type(value) is dict:
            if any(type(key) is not str for key in value):
                raise ValueError('not-a-seed-tree')
            for child in value.values():
                check(child)
        else:
            for child in value:
                check(child)
    try:
        check(obj, True)
    finally:
        del check
    return (json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(',', ':'),
                       allow_nan=False).encode('ascii'), tuple(descendants))


def _canonical_seed_candidate(obj, incoming):
    """Encode a candidate after validating aliases against the counted graph."""
    def check(value, root=False):
        if type(value) in _TREE_SCALARS:
            return
        if type(value) not in (dict, list):
            raise ValueError('not-a-seed-tree')
        if not root and incoming.get(id(value), 0) > 1:
            raise ValueError('shared-seed-descendant')
        if type(value) is dict:
            if any(type(key) is not str for key in value):
                raise ValueError('not-a-seed-tree')
            for child in value.values():
                check(child)
        else:
            for child in value:
                check(child)

    try:
        check(obj, True)
    finally:
        del check
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(',', ':'),
                      allow_nan=False).encode('ascii')


def _encode_document(root, nodes):
    raw = json.dumps({'version': SCHEMA_VERSION, 'schema': schema_fingerprint(), 'root': root, 'nodes': nodes},
                     ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')
    if len(raw) > MAX_BYTES:
        raise ValueError('checkpoint-bytes-limit')
    return raw


def _private_json_tree(root, externals):
    """Prove a complete partition can use the existing single json-tree node."""
    seen = set()
    pending = [(root, 0)]
    count = 1
    while pending:
        value, depth = pending.pop()
        ident = id(value)
        if ident in seen or ident in externals:
            return False
        seen.add(ident)
        if depth == MAX_DEPTH and value:
            return False
        count += len(value)
        if count > MAX_NODES:
            return False
        if type(value) is dict:
            if any(type(key) is not str for key in value):
                return False
            children = value.values()
        else:
            children = value
        for child in children:
            typ = type(child)
            if typ in _TREE_SCALARS:
                continue
            if typ is list or typ is dict:
                pending.append((child, depth + 1))
            elif typ is not float or not math.isfinite(child):
                return False
    return True


def encode_state(value, *, codec, store=None, validate_root=True, externals=None, _seed_cache=None):
    if type(codec) is not Codec:
        raise ValueError('checkpoint-codec-invalid')
    if validate_root:
        _check_root(value)
    external_map = {id(obj): (name, obj) for name, obj in (externals or {}).items()}
    if not validate_root and type(value) in (dict, list) and _private_json_tree(value, external_map):
        return _encode_document({'ref': 0}, [{'type': 'json-tree', 'value': value}])
    classes = _classes()
    reverse = {cls: name for name, cls in classes.items()}
    nodes, memo, active = [], {}, set()
    # An external copy is legal only where no descendant has an alias elsewhere.
    # Count incoming graph edges once; the candidate root itself may be shared.
    incoming, walked = {}, set()
    tree_memo = {}
    def count_edges(obj, depth=0):
        if depth > MAX_DEPTH:
            raise ValueError('checkpoint-depth-limit')
        typ = type(obj)
        if typ in _EDGE_SCALARS or obj is codec:
            return
        ident = id(obj)
        incoming[ident] = incoming.get(ident, 0) + 1
        if ident in walked:
            return
        walked.add(ident)
        if len(walked) > MAX_NODES:
            raise ValueError('checkpoint-node-limit')
        if typ is dict:
            if depth == MAX_DEPTH and obj:
                raise ValueError('checkpoint-depth-limit')
            flat = True
            for key, item in obj.items():
                if type(key) is not str:
                    flat = False
                    if type(key) not in _EDGE_SCALARS:
                        count_edges(key, depth + 1)
                if type(item) not in _TREE_SCALARS:
                    flat = False
                    if type(item) not in _EDGE_SCALARS:
                        count_edges(item, depth + 1)
            if flat:
                # Plain string fields with scalar values have no descendant aliases.
                tree_memo[ident] = True, int(bool(obj)), len(obj) + 1
            return
        elif typ in (list, tuple, set, frozenset):
            children = obj
        elif typ in reverse:
            children = _members(obj).values()
        else:
            return
        for child in children:
            if depth == MAX_DEPTH:
                raise ValueError('checkpoint-depth-limit')
            if type(child) not in _EDGE_SCALARS:
                count_edges(child, depth + 1)
    try:
        count_edges(value)
    finally:
        # A recursive local function otherwise keeps its captured graph until cyclic GC.
        del count_edges

    # Compute eligibility once per container. A tree may have an aliased root,
    # but none of its descendant containers may have another incoming edge.
    tree_active = set()
    def tree_info(obj, depth=0):
        if depth > MAX_DEPTH:
            raise ValueError('checkpoint-depth-limit')
        typ = type(obj)
        if typ in _TREE_SCALARS:
            return True, 0, 1
        if typ is float:
            return math.isfinite(obj), 0, 1
        if typ not in (dict, list):
            return False, 0, 1
        ident = id(obj)
        if ident in tree_active:
            return False, 0, 1
        if ident in tree_memo:
            return tree_memo[ident]
        tree_active.add(ident)
        try:
            eligible = typ is list or all(type(key) is str for key in obj)
            max_depth, count = 0, 1
            children = obj.values() if typ is dict else obj
            for child in children:
                if depth == MAX_DEPTH:
                    raise ValueError('checkpoint-depth-limit')
                if type(child) in _TREE_SCALARS:
                    count += 1
                    if max_depth == 0:
                        max_depth = 1
                    continue
                child_ok, child_depth, child_count = tree_info(child, depth + 1)
                if type(child) in (dict, list) and (incoming.get(id(child), 0) != 1 or id(child) in external_map):
                    child_ok = False
                eligible = eligible and child_ok
                max_depth = max(max_depth, 1 + child_depth)
                count += child_count
            result = eligible, max_depth, count
            tree_memo[ident] = result
            return result
        finally:
            tree_active.remove(ident)

    def canonical_json(obj):
        return _canonical_seed_tree(obj, incoming)[0]

    seed_by_root_keys = {}
    for name, seed in (externals or {}).items():
        try:
            if _seed_cache is None:
                content = canonical_json(seed)
                content_hash = sha256(content).digest()
                root_keys = frozenset(seed) if type(seed) is dict else None
                descendants = ()
            else:
                entry = _seed_cache.get(name)
                if entry is None:
                    continue
                content_hash, content, descendants, root_keys = entry
            if root_keys is not None:
                seed_by_root_keys.setdefault(root_keys, []).append((name, content_hash, content, descendants))
        except (ValueError, RecursionError):
            continue

    compact_nodes = 0

    def pack(obj, depth, provider_children=False, match_seed=False):
        nonlocal compact_nodes
        if depth > MAX_DEPTH:
            raise ValueError('checkpoint-depth-limit')
        typ = type(obj)
        if typ in (type(None), bool, int, str):
            return obj
        if typ is float:
            if not math.isfinite(obj):
                raise ValueError('checkpoint-nonfinite')
            return obj
        if obj is codec:
            return {'external': 'codec'}
        external = external_map.get(id(obj))
        if external is not None and external[1] is obj:
            return {'external': external[0]}
        ident = id(obj)
        if ident in active:
            raise ValueError('checkpoint-cycle')
        if ident in memo:
            return {'ref': memo[ident]}
        if len(nodes) >= MAX_NODES:
            raise ValueError('checkpoint-node-limit')
        idx = len(nodes)
        memo[ident] = idx
        nodes.append(None)
        active.add(ident)
        try:
            seed_name = None
            if match_seed and typ is dict and seed_by_root_keys:
                root_keys = frozenset(obj) if all(type(key) is str for key in obj) else None
                candidates = seed_by_root_keys.get(root_keys, ()) if root_keys is not None else ()
                if candidates:
                    try:
                        content = _canonical_seed_candidate(obj, incoming)
                        content_hash = sha256(content).digest()
                        seed_name = next(
                            (name for name, seed_hash, raw, descendants in candidates
                             if seed_hash == content_hash and raw == content
                             and not any(incoming.get(ident, 0) > 1 for ident in descendants)),
                            None,
                        )
                    except (ValueError, RecursionError):
                        pass
            tree = (tree_info(obj, depth)
                    if seed_name is None and typ in (dict, list) and not provider_children
                    else None)
            if seed_name is not None:
                node = {'type': 'seed-copy', 'external': seed_name}
            elif tree is not None and tree[0]:
                _, tree_depth, tree_count = tree
                if depth + tree_depth > MAX_DEPTH:
                    raise ValueError('checkpoint-depth-limit')
                compact_nodes += tree_count - 1
                if compact_nodes + len(nodes) > MAX_NODES:
                    raise ValueError('checkpoint-node-limit')
                node = {'type': 'json-tree', 'value': obj}
            elif typ in (list, tuple, set, frozenset):
                node = {'type': typ.__name__, 'items': [pack(v, depth + 1) for v in obj]}
            elif typ is dict:
                node = {'type': 'dict', 'items': [[pack(k, depth + 1), pack(v, depth + 1, match_seed=provider_children)] for k, v in obj.items()]}
            elif typ is date:
                node = {'type': 'date', 'value': obj.isoformat()}
            elif typ in reverse:
                name = reverse[typ]
                _check_fields(obj, CONTRACTS[name])
                node = {'type': 'object', 'class': name,
                        'fields': {key: pack(val, depth + 1, provider_children=((name.endswith('.TaskProjector') and key == '_growth_values') or (name.endswith('.MailProjector') and key == '_values'))) for key, val in sorted(_members(obj).items())}}
            elif typ.__module__ == 'v5_server.business.h09_runtime_state' and typ.__name__ == 'RewardRows':
                from v5_server.business.h09_runtime_state import RewardRows
                if typ is not RewardRows or store is None or obj.namespace != 'role.rewards':
                    raise ValueError('checkpoint-reward-resolver-required')
                node = {'type': 'rewards', 'namespace': obj.namespace, 'count': len(obj)}
            elif typ.__module__ == 'v5_server.business.h09_history' and typ.__name__ in ('PersistentMapView', 'PersistentSetView'):
                if store is None or type(obj.namespace) is not str:
                    raise ValueError('checkpoint-index-resolver-required')
                node = {'type': 'index', 'kind': 'map' if typ.__name__ == 'PersistentMapView' else 'set', 'namespace': obj.namespace}
            else:
                raise ValueError('checkpoint-unsupported-type: ' + typ.__module__ + '.' + typ.__name__)
            nodes[idx] = node
            return {'ref': idx}
        finally:
            active.remove(ident)

    try:
        root = pack(value, 0)
    finally:
        del pack, tree_info
    if compact_nodes + len(nodes) > MAX_NODES:
        raise ValueError('checkpoint-node-limit')
    return _encode_document(root, nodes)


def decode_state(raw, *, codec, store=None, validate_root=True, externals=None):
    if type(codec) is not Codec or type(raw) is not bytes or len(raw) > MAX_BYTES:
        raise ValueError('checkpoint-input-invalid')
    try:
        doc = json.loads(raw, object_pairs_hook=_no_duplicates,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError('checkpoint-nonfinite')))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('checkpoint-json-invalid') from exc
    if (type(doc) is not dict or set(doc) != {'version', 'schema', 'root', 'nodes'}
            or type(doc['version']) is not int
            or (doc['version'], doc['schema']) not in (
                (SCHEMA_VERSION, schema_fingerprint()),
                (27, V27_FINGERPRINT), (26, V26_FINGERPRINT), (25, V25_FINGERPRINT), (24, V24_FINGERPRINT), (23, V23_FINGERPRINT), (22, V22_FINGERPRINT),
                (21, V21_FINGERPRINT), (20, V20_FINGERPRINT),
                (19, V19_FINGERPRINT), (18, V18_FINGERPRINT), (17, V17_FINGERPRINT), (16, V16_FINGERPRINT), (15, V15_FINGERPRINT),
                (14, V14_FINGERPRINT),
                (13, V13_FINGERPRINT),
                (12, V12_FINGERPRINT),
                (11, V11_FINGERPRINT),
                (10, V10_FINGERPRINT),
                (9, V9_FINGERPRINT),
                (8, V8_FINGERPRINT),
                (7, V7_FINGERPRINT),
                (6, V6_FINGERPRINT),
                (5, V5_FINGERPRINT),
                (4, V4_FINGERPRINT),
                (3, V3_FINGERPRINT),
                (2, V2_FINGERPRINT),
                (1, V1_FINGERPRINT),
            )
            or type(doc['nodes']) is not list
            or len(doc['nodes']) > MAX_NODES):
        raise ValueError('checkpoint-header-invalid')
    classes = _classes()
    contracts = {
        1: CONTRACTS_V1,
        2: CONTRACTS_V2,
        3: CONTRACTS_V3,
        4: CONTRACTS_V4,
        5: CONTRACTS_V5,
        6: CONTRACTS_V6,
        7: CONTRACTS_V7,
        8: CONTRACTS_V8,
        9: CONTRACTS_V9,
        10: CONTRACTS_V10,
        11: CONTRACTS_V11,
        12: CONTRACTS_V12,
        14: CONTRACTS_V14,
        23: CONTRACTS_V23,
        27: CONTRACTS_V27, 26: CONTRACTS_V26,
        25: CONTRACTS_V25,
        24: CONTRACTS_V24,
        22: CONTRACTS_V22,
        21: CONTRACTS_V21, 20: CONTRACTS_V20, 19: CONTRACTS_V19, 18: CONTRACTS_V18, 17: CONTRACTS_V17, 16: CONTRACTS_V16, 15: CONTRACTS_V15,
        13: CONTRACTS_V13,
        SCHEMA_VERSION: CONTRACTS,
    }[doc['version']]
    nodes = doc['nodes']
    memo, active = {}, set()
    total_nodes = len(nodes)

    def validate_tree(root, depth):
        nonlocal total_nodes
        if type(root) not in (dict, list):
            raise ValueError('checkpoint-json-tree-invalid')
        pending = [(root, depth)]
        # The root is already counted in the graph node count.
        total_nodes -= 1
        while pending:
            obj, level = pending.pop()
            if level > MAX_DEPTH:
                raise ValueError('checkpoint-depth-limit')
            total_nodes += 1
            if total_nodes > MAX_NODES:
                raise ValueError('checkpoint-node-limit')
            typ = type(obj)
            if typ is dict:
                if any(type(key) is not str for key in obj):
                    raise ValueError('checkpoint-json-tree-invalid')
                pending.extend((value, level + 1) for value in obj.values())
            elif typ is list:
                pending.extend((value, level + 1) for value in obj)
            elif typ is float:
                if not math.isfinite(obj):
                    raise ValueError('checkpoint-nonfinite')
            elif typ not in (type(None), bool, int, str):
                raise ValueError('checkpoint-json-tree-invalid')
        return root

    def unpack(value, depth, provider_children=False, match_seed=False):
        if depth > MAX_DEPTH:
            raise ValueError('checkpoint-depth-limit')
        typ = type(value)
        if typ in (type(None), bool, int, str):
            return value
        if typ is float:
            if not math.isfinite(value):
                raise ValueError('checkpoint-nonfinite')
            return value
        if typ is not dict:
            raise ValueError('checkpoint-value-invalid')
        if value == {'external': 'codec'}:
            return codec
        if set(value) == {'external'} and type(value['external']) is str and value['external'] in (externals or {}):
            return externals[value['external']]
        if set(value) != {'ref'} or type(value['ref']) is not int or not 0 <= value['ref'] < len(nodes):
            raise ValueError('checkpoint-reference-invalid')
        idx = value['ref']
        if idx in active:
            raise ValueError('checkpoint-cycle')
        if idx in memo:
            return memo[idx]
        active.add(idx)
        try:
            node = nodes[idx]
            if type(node) is not dict or type(node.get('type')) is not str:
                raise ValueError('checkpoint-node-invalid')
            kind = node['type']
            if kind == 'json-tree' and set(node) == {'type', 'value'}:
                result = validate_tree(node['value'], depth)
            elif kind in ('list', 'tuple', 'set', 'frozenset') and set(node) == {'type', 'items'} and type(node['items']) is list:
                items = [unpack(v, depth + 1) for v in node['items']]
                try:
                    result = {'list': list, 'tuple': tuple, 'set': set, 'frozenset': frozenset}[kind](items)
                except TypeError as exc:
                    raise ValueError('checkpoint-container-invalid') from exc
                if kind in ('set', 'frozenset') and len(result) != len(items):
                    raise ValueError('checkpoint-duplicate-set-item')
            elif kind == 'dict' and set(node) == {'type', 'items'} and type(node['items']) is list:
                result = {}
                for pair in node['items']:
                    if type(pair) is not list or len(pair) != 2:
                        raise ValueError('checkpoint-dict-item-invalid')
                    key = unpack(pair[0], depth + 1)
                    item = unpack(pair[1], depth + 1, match_seed=provider_children)
                    try:
                        if key in result:
                            raise ValueError('checkpoint-duplicate-dict-key')
                        result[key] = item
                    except TypeError as exc:
                        raise ValueError('checkpoint-dict-key-invalid') from exc
            elif kind == 'date' and set(node) == {'type', 'value'} and type(node['value']) is str:
                try:
                    result = date.fromisoformat(node['value'])
                    if result.isoformat() != node['value']:
                        raise ValueError('checkpoint-date-invalid')
                except ValueError as exc:
                    raise ValueError('checkpoint-date-invalid') from exc
            elif kind == 'object' and set(node) == {'type', 'class', 'fields'} and type(node['class']) is str and node['class'] in classes and node['class'] in contracts and type(node['fields']) is dict:
                allowed, required = contracts[node['class']]
                if set(node['fields']) - allowed.keys() or set(required) - node['fields'].keys():
                    raise ValueError('checkpoint-object-fields-invalid')
                result = classes[node['class']].__new__(classes[node['class']])
                for key, item in node['fields'].items():
                    scope = ((node['class'].endswith('.TaskProjector') and key == '_growth_values') or (node['class'].endswith('.MailProjector') and key == '_values'))
                    object.__setattr__(result, key, unpack(item, depth + 1, provider_children=scope))
                _check_fields(result, contracts[node['class']])
            elif kind == 'seed-copy' and match_seed and set(node) == {'type', 'external'} and type(node['external']) is str and node['external'] in (externals or {}):
                result = deepcopy(externals[node['external']])
            elif kind == 'rewards' and set(node) == {'type', 'namespace', 'count'} and node['namespace'] == 'role.rewards' and type(node['count']) is int and node['count'] >= 0 and store is not None:
                from v5_server.business.h09_runtime_state import RewardRows
                result = RewardRows.from_store(store, node['count'], namespace=node['namespace'])
            elif kind == 'index' and set(node) == {'type', 'kind', 'namespace'} and node['kind'] in ('map', 'set') and type(node['namespace']) is str and store is not None:
                result = (store.index_map if node['kind'] == 'map' else store.index_set)(node['namespace'])
            else:
                raise ValueError('checkpoint-node-invalid')
            memo[idx] = result
            return result
        finally:
            active.remove(idx)

    try:
        result = unpack(doc['root'], 0)
    except RecursionError as exc:
        raise ValueError('checkpoint-depth-limit') from exc
    finally:
        del unpack
    if len(memo) != len(nodes):
        raise ValueError('checkpoint-unreachable-node')
    if validate_root:
        _check_root(result)
    return result


class StateCodec:
    """Trusted external dependencies are supplied by the application, not DTOs."""
    def __init__(self, *, externals, store=None):
        if type(externals) is not dict or type(externals.get('protocol_codec')) is not Codec:
            raise ValueError('checkpoint-externals-invalid')
        self._codec = externals['protocol_codec']
        self._store = store
        self._externals = {}
        self._seed_cache = {}
        for name, obj in externals.items():
            if name != 'protocol_codec':
                self.register_external(name, obj)

    def register_external(self, name, obj):
        if type(name) is not str or not name.startswith('seed:') or len(name) > 256 or name in self._externals:
            raise ValueError('checkpoint-external-name-invalid')
        if type(obj) not in (dict, list, tuple, set, frozenset):
            raise ValueError('checkpoint-external-object-invalid')
        if any(existing is obj for existing in self._externals.values()):
            raise ValueError('checkpoint-external-duplicate')
        self._externals[name] = obj
        # Externals are immutable application-owned seed trees; their identity
        # and content are the same contract already required for decoding.
        try:
            content, descendants = _canonical_seed_tree(obj)
            root_keys = frozenset(obj) if type(obj) is dict else None
            self._seed_cache[name] = (sha256(content).digest(), content, descendants, root_keys)
        except (ValueError, RecursionError):
            self._seed_cache[name] = None

    @property
    def manifest_sha256(self):
        return schema_fingerprint()

    def encode(self, value, *, validate_root=True):
        return encode_state(value, codec=self._codec, store=self._store, externals=self._externals, validate_root=validate_root, _seed_cache=self._seed_cache)

    def decode(self, raw, *, validate_root=True):
        return decode_state(raw, codec=self._codec, store=self._store, externals=self._externals, validate_root=validate_root)


