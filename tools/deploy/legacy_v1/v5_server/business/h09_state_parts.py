"""Explicit, fail-closed partitioning for the existing typed checkpoint graph.

Each role or task root remains an independent identity boundary, as in the
original two-checkpoint format.  Within a root, no identity may cross parts.
"""
import json
from hashlib import sha256

from v5_server.business.h09_state_codec import (
    StateCodec, _check_root, _classes, _members, _no_duplicates, MAX_DEPTH,
    MAX_NODES,
)

ROLE_FIELDS = ('own', 'balances', 'sources', 'prior_time', 'row_rewards', 'pictures',
               'task_projector', 'resource_projector', 'shop_projector', 'mail_projector',
               'passport_projector', 'guide_seen')
TASK_FIELDS = ('projector', 'balances', 'sources')
FIXED = tuple('role.' + x for x in ROLE_FIELDS) + tuple('task.' + x for x in TASK_FIELDS)


def _key(value):
    if type(value) is int:
        return ['int', value]
    if type(value) is str:
        return ['str', value]
    if type(value) is tuple:
        return ['tuple', [_key(x) for x in value]]
    raise ValueError('checkpoint-part-key-invalid')


def _key_bytes(value):
    return json.dumps(_key(value), ensure_ascii=True, separators=(',', ':')).encode('ascii')


def _gear_name(key):
    return 'role.gear.' + sha256(_key_bytes(key)).hexdigest()


def _value_tuple(value):
    # Immutable tuple/frozenset keys have value semantics, like scalar keys.
    # Mutable descendants remain subject to cross-part identity checks.
    if type(value) in (type(None), bool, int, float, str, bytes):
        return True
    if type(value) in (tuple, frozenset):
        return all(_value_tuple(x) for x in value)
    return False


def _children(value, classes):
    typ = type(value)
    if typ is dict:
        return (child for pair in value.items() for child in pair)
    if typ in (list, tuple, set, frozenset):
        return iter(value)
    if typ in classes:
        return iter(_members(value).values())
    return ()


class StateParts:
    """Encode as manifest bytes and {domain name: payload bytes}; loader(name) -> bytes."""
    def __init__(self, codec):
        if type(codec) is not StateCodec:
            raise ValueError('checkpoint-part-codec-invalid')
        self.codec = codec
        self._classes = frozenset(_classes().values())
        self._external_roots = {id(v): v for v in codec._externals.values()}
        # Seed roots are trusted external identities. Descendants referenced
        # outside such a root cannot be represented as externals and fail closed.
        self._external_descendants = set()
        walked = set()
        def collect(value, depth):
            if depth > MAX_DEPTH:
                raise ValueError('checkpoint-depth-limit')
            if type(value) in (type(None), bool, int, float, str):
                return
            ident = id(value)
            if ident in walked:
                return
            walked.add(ident)
            if len(walked) > MAX_NODES:
                raise ValueError('checkpoint-node-limit')
            self._external_descendants.add(ident)
            for child in _children(value, self._classes):
                collect(child, depth + 1)
        for value in codec._externals.values():
            collect(value, 0)

    def _check_aliases(self, root, pieces):
        owners = {id(root): '<root>'}
        if 'gear_projectors' in root:
            owners[id(root['gear_projectors'])] = '<gear-container>'
        walked = set()
        def visit(value, owner, depth):
            if depth > MAX_DEPTH:
                raise ValueError('checkpoint-depth-limit')
            if type(value) in (type(None), bool, int, float, str) or value is self.codec._codec or (type(value) in (tuple, frozenset) and _value_tuple(value)):
                return
            ident = id(value)
            if ident in self._external_roots and self._external_roots[ident] is value:
                return
            if ident in self._external_descendants:
                raise ValueError('checkpoint-part-external-descendant-alias')
            previous = owners.setdefault(ident, owner)
            if previous != owner:
                raise ValueError('checkpoint-part-cross-alias')
            if ident in walked:
                return
            walked.add(ident)
            if len(walked) > MAX_NODES:
                raise ValueError('checkpoint-node-limit')
            # Store-backed references have an explicit namespace codec and no
            # serializable child identities; RewardRows follows the same rule.
            if type(value).__module__ in ('v5_server.business.h09_history', 'v5_server.business.h09_runtime_state'):
                return
            for child in _children(value, self._classes):
                visit(child, owner, depth + 1)
        for name, value in pieces.items():
            # The synthetic (key, projector) pair is owned by this part.
            visit(value, name, 0)

    def encode(self, role, task):
        _check_root(role)
        _check_root(task)
        role_parts = {'role.' + field: role[field] for field in ROLE_FIELDS}
        for key, value in role['gear_projectors'].items():
            name = _gear_name(key)
            if name in role_parts:
                raise ValueError('checkpoint-part-key-duplicate')
            role_parts[name] = (key, value)
        task_parts = {'task.' + field: task[field] for field in TASK_FIELDS}
        self._check_aliases(role, role_parts)
        self._check_aliases(task, task_parts)
        parts = {name: self.codec.encode(value, validate_root=False)
                 for name, value in {**role_parts, **task_parts}.items()}
        manifest = {'version': 1, 'gear_order': [_gear_name(k) for k in role['gear_projectors']],
                    'parts': {name: sha256(raw).hexdigest()
                              for name, raw in sorted(parts.items())}}
        return json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode('ascii'), parts

    def decode(self, manifest, loader):
        if type(manifest) is not bytes or len(manifest) > 1048576 or not callable(loader):
            raise ValueError('checkpoint-parts-manifest-invalid')
        try:
            doc = json.loads(manifest, object_pairs_hook=_no_duplicates,
                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError('checkpoint-nonfinite')))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
            raise ValueError('checkpoint-parts-manifest-invalid') from exc
        if type(doc) is not dict or set(doc) != {'version', 'parts', 'gear_order'} or type(doc['version']) is not int or doc['version'] != 1 or type(doc['parts']) is not dict:
            raise ValueError('checkpoint-parts-manifest-invalid')
        entries = doc['parts']
        names = set(entries)
        gear = names - set(FIXED)
        if not set(FIXED) <= names or len(gear) > 10000 or any(
            type(n) is not str or not n.startswith('role.gear.') or len(n) != 74 or
            any(c not in '0123456789abcdef' for c in n[10:]) for n in gear):
            raise ValueError('checkpoint-parts-names-invalid')
        if (type(doc['gear_order']) is not list or any(type(n) is not str for n in doc['gear_order'])
                or len(doc['gear_order']) != len(gear) or set(doc['gear_order']) != gear):
            raise ValueError('checkpoint-parts-gear-order-invalid')
        if any(type(v) is not str or len(v) != 64 or any(c not in '0123456789abcdef' for c in v) for v in entries.values()):
            raise ValueError('checkpoint-parts-digest-invalid')
        decoded = {}
        for name in sorted(names):
            raw = loader(name)
            if type(raw) is not bytes or sha256(raw).hexdigest() != entries[name]:
                raise ValueError('checkpoint-part-digest-mismatch')
            decoded[name] = self.codec.decode(raw, validate_root=False)
        role = {field: decoded['role.' + field] for field in ROLE_FIELDS}
        role['gear_projectors'] = {}
        for name in doc['gear_order']:
            pair = decoded[name]
            if type(pair) is not tuple or len(pair) != 2 or _gear_name(pair[0]) != name or pair[0] in role['gear_projectors']:
                raise ValueError('checkpoint-part-key-invalid')
            role['gear_projectors'][pair[0]] = pair[1]
        task = {field: decoded['task.' + field] for field in TASK_FIELDS}
        _check_root(role)
        _check_root(task)
        self._check_aliases(role, {**{'role.' + x: role[x] for x in ROLE_FIELDS},
                                   **{_gear_name(k): (k, v) for k, v in role['gear_projectors'].items()}})
        self._check_aliases(task, {'task.' + x: task[x] for x in TASK_FIELDS})
        return role, task
