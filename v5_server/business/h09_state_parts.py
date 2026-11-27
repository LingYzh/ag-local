"""Explicit, fail-closed partitioning for the existing typed checkpoint graph.

Each role or task root remains an independent identity boundary, as in the
original two-checkpoint format.  Within a root, no identity may cross parts.
"""
import json
import marshal
from copy import copy
from datetime import date
from hashlib import sha256
from itertools import chain, groupby
from math import copysign
from operator import itemgetter

from v5_server.business.h09_state_codec import (
    StateCodec, _check_root, _classes, _members, _no_duplicates, _check_fields, CONTRACTS, MAX_DEPTH,
    MAX_NODES,
)

ROLE_FIELDS = ('own', 'balances', 'sources', 'prior_time', 'row_rewards', 'pictures',
               'task_projector', 'resource_projector', 'shop_projector', 'mail_projector',
               'passport_projector', 'guide_seen')
TASK_FIELDS = ('projector', 'balances', 'sources')
FIXED = tuple('role.' + x for x in ROLE_FIELDS) + tuple('task.' + x for x in TASK_FIELDS)
TASK_OWNERS = ('role.task_projector', 'task.projector')
TASK_COMPONENTS = ('tasks', '_growth_values', '_growth_own', '_growth_seed_own')
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_GEAR_PARTS = 10000
_SCALAR_TYPES = frozenset((type(None), bool, int, float, str))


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


def _gear_owners(key):
    digest = sha256(_key_bytes(key)).hexdigest()
    return tuple(owner + '.gear.' + digest for owner in ('role', *TASK_OWNERS))


EQUIPMENT_OWNERS = _gear_owners(13009)


def _manifest_fits(header, names):
    # All domain names are generated locally. A name, its digest and its
    # optional order reference together fit in 320 ASCII bytes.
    if (len(names) + 1) * 320 < MAX_MANIFEST_BYTES:
        return True
    probe = dict(header, parts=dict.fromkeys(names, '0' * 64))
    return len(json.dumps(probe, separators=(',', ':'))) <= MAX_MANIFEST_BYTES


_EQUIPMENT_PAGE_SIZE = 64
_MAX_EQUIPMENT_UID = 0xffffffff
_MAX_EQUIPMENT_PAGES = 1024


def _equipment_page_name(owner, number):
    return f'{owner}.page.{number}'


def _inventory_provider(pair):
    from .h07_equipment import Projector
    from .h07_gear_rpc import _GrantedProvider
    if type(pair) is not tuple or len(pair) != 2:
        return None
    key, projector = pair
    if (type(key) is int and key == 13009 and (type(projector) is Projector
            or type(projector) is _GrantedProvider and projector._command == key)):
        return projector._provider
    return None


def _with_equipment_rows(pair, provider, rows):
    key, original = pair
    shell = copy(original)
    shell._provider = {**provider, 'equip_list': rows}
    return key, shell


def _split_equipment(owner, pair, external_ids):
    """Return independent rows grouped by UID, and keep the original wire order."""
    provider = _inventory_provider(pair)
    if type(provider) is not dict or type(provider.get('equip_list')) is not list:
        return None
    rows = provider['equip_list']
    reserved = (id(pair[1]), id(provider), id(rows))
    if not external_ids.isdisjoint(reserved):
        return None
    order = []
    seen = set()
    pages = {}
    for row in rows:
        uid = row.get('equip_id') if type(row) is dict else None
        if type(uid) is not int or not 1 <= uid <= _MAX_EQUIPMENT_UID or uid in seen:
            return None
        seen.add(uid)
        order.append(uid)
        pages.setdefault(uid // _EQUIPMENT_PAGE_SIZE, []).append(row)
        if len(pages) > _MAX_EQUIPMENT_PAGES:
            return None
    parts = {owner: _with_equipment_rows(pair, provider, []), owner + '.order': order}
    for number, entries in pages.items():
        parts[_equipment_page_name(owner, number)] = sorted(entries, key=itemgetter('equip_id'))
    return parts, sorted(pages), reserved


def _equipment_part_names(owner, numbers):
    if (type(numbers) is not list or len(numbers) > _MAX_EQUIPMENT_PAGES or
            any(type(n) is not int or not 0 <= n <= _MAX_EQUIPMENT_UID // _EQUIPMENT_PAGE_SIZE for n in numbers)
            or numbers != sorted(set(numbers))):
        raise ValueError('checkpoint-equipment-pages-invalid')
    return {owner + '.order', *(_equipment_page_name(owner, n) for n in numbers)}


def _restore_equipment(owner, numbers, decoded):
    pair = decoded[owner]
    provider = _inventory_provider(pair)
    if type(provider) is not dict or provider.get('equip_list') != []:
        raise ValueError('checkpoint-equipment-shell-invalid')
    order = decoded[owner + '.order']
    if type(order) is not list or any(type(uid) is not int for uid in order):
        raise ValueError('checkpoint-equipment-order-invalid')
    by_uid = {}
    for number in numbers:
        page = decoded[_equipment_page_name(owner, number)]
        if type(page) is not list or not 1 <= len(page) <= _EQUIPMENT_PAGE_SIZE:
            raise ValueError('checkpoint-equipment-page-invalid')
        previous = 0
        for row in page:
            uid = row.get('equip_id') if type(row) is dict else None
            if (type(uid) is not int or not 1 <= uid <= _MAX_EQUIPMENT_UID or
                    uid // _EQUIPMENT_PAGE_SIZE != number or uid <= previous):
                raise ValueError('checkpoint-equipment-page-invalid')
            by_uid[uid] = row
            previous = uid
    if len(order) != len(by_uid) or set(order) != by_uid.keys():
        raise ValueError('checkpoint-equipment-order-invalid')
    decoded[owner] = _with_equipment_rows(pair, provider, [by_uid[uid] for uid in order])


def _task_components(name, owner):
    """Detach the task owner's shell without copying or modifying its provider trees."""
    from .h07_task_rewards import TaskProjector
    if type(owner) is not TaskProjector:
        return None
    _check_fields(owner, CONTRACTS['v5_server.business.h07_task_rewards.TaskProjector'])
    if len(owner._gear_projectors) > MAX_GEAR_PARTS:
        return None
    shell = copy(owner)
    result = {name: shell}
    for field in TASK_COMPONENTS:
        result[name + '.' + field] = getattr(owner, field)
        setattr(shell, field, {} if field in ('tasks', '_growth_values') else None)
    shell._gear_projectors = {}
    order = []
    for key, projector in owner._gear_projectors.items():
        try:
            key_hash = sha256(_key_bytes(key)).hexdigest()
        except ValueError:
            # Earlier nested maps used the wider key set of the graph codec.
            return None
        part = name + '.gear.' + key_hash
        result[part] = (key, projector)
        order.append(part)
    return result, order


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
        return chain.from_iterable(value.items())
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
        self._borrowed_trees = {}
        self._borrowed_shapes = {}
        self._alias_layouts = {}
        self._role_copy_bytes = {}
        walked = set()
        def collect(value, depth):
            if depth > MAX_DEPTH:
                raise ValueError('checkpoint-depth-limit')
            if type(value) in _SCALAR_TYPES:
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
        try:
            for value in codec._externals.values():
                collect(value, 0)
        finally:
            del collect

    def memoize_role_copies(self, role, hashes, memo):
        """Detach two validated role partitions from their last published content."""
        for field in ('own', 'pictures'):
            value = role[field]
            if type(value) not in (dict, list) or id(value) in memo:
                continue
            digest = hashes['role.' + field]
            cached = self._role_copy_bytes.get(field)
            if cached is None or cached[0] != digest:
                cached = digest, self._pack_private_containers(value)
                self._role_copy_bytes[field] = cached
            if cached[1] is not None:
                # Only bytes produced in this process from a confirmed
                # partition are decoded. Each consumer gets its own graph.
                memo[id(value)] = marshal.loads(cached[1], allow_code=False)

    def _pack_private_containers(self, root):
        # Partition validation excludes mutable aliases into other role
        # fields. External seeds and typed objects require the regular copier.
        pending, seen = [root], set()
        while pending:
            value = pending.pop()
            typ = type(value)
            if typ in _SCALAR_TYPES:
                continue
            ident = id(value)
            if ident in seen:
                continue
            if ident in self._external_descendants or ident in self._external_roots:
                return None
            seen.add(ident)
            if typ is list:
                pending.extend(value)
            elif typ is dict and all(type(key) in (str, int) for key in value):
                pending.extend(value.values())
            else:
                return None
        return marshal.dumps(root, 4, allow_code=False)

    def bind_borrowed_trees(self, borrowed, *, warm=False):
        """Retain shape indexes only for immutable roots carried into this checkpoint."""
        self._borrowed_shapes = {ident: shape for ident, shape in self._borrowed_shapes.items()
                                 if ident in borrowed}
        self._borrowed_trees = {ident: value for ident, value in borrowed.items()
                                if type(value) in (list, dict)}
        if warm:
            for ident, value in self._borrowed_trees.items():
                self._borrowed_shape(ident, value)

    def _borrowed_shape(self, ident, value):
        # A subsequent purchase can replace a published inventory before a
        # partition check ever reads it. Walk only the roots that are used.
        if ident not in self._borrowed_shapes:
            self._borrowed_shapes[ident] = self._tree_shape(value)
        return self._borrowed_shapes[ident]

    def _tree_shape(self, root):
        # Restrict this shortcut to acyclic built-in provider containers. All
        # other representations take the normal codec-aware traversal.
        heights, active = {}, set()

        def height(value):
            ident = id(value)
            if type(value) in _SCALAR_TYPES or ident in self._external_roots or value is self.codec._codec:
                return 0
            if (type(value) not in (list, dict) or ident in self._external_descendants
                    or ident in active or len(active) >= MAX_DEPTH):
                raise ValueError
            if ident not in heights:
                if len(heights) >= MAX_NODES:
                    raise ValueError
                active.add(ident)
                depth = 0
                for child in _children(value, self._classes):
                    child_depth = 1 if type(child) in _SCALAR_TYPES else 1 + height(child)
                    if child_depth > depth:
                        depth = child_depth
                heights[ident] = depth
                active.remove(ident)
            return heights[ident]

        try:
            depth = height(root)
        except ValueError:
            return None
        finally:
            del height
        return frozenset(heights), depth

    def _check_aliases(self, root, pieces, borrowed=None, *, reserved_ids=(), detached_owner=None,
                       equipment_trees=None):
        # Keep only the most recent role and task layouts. Equipment pages and
        # unbound checkpoints still use the ordinary graph traversal.
        layout = ('role' if 'role.own' in pieces else 'task' if 'task.projector' in pieces else None)
        if borrowed and layout:
            try:
                self._walk_parts(root, pieces, borrowed, reserved_ids, detached_owner, layout, equipment_trees)
                return
            except ValueError:
                # Overlap inside a single part is legal. The original traversal
                # resolves it and preserves the original depth/error ordering.
                pass
        self._walk_parts(root, pieces, borrowed, reserved_ids, detached_owner, None, equipment_trees)

    def _walk_parts(self, root, pieces, borrowed, reserved_ids, detached_owner, layout, equipment_trees):
        occupied = {id(root), *reserved_ids}
        if 'gear_projectors' in root:
            occupied.add(id(root['gear_projectors']))
        reserved = len(occupied)
        deferred = {}

        def visit(value, depth):
            nonlocal complete_tree
            if depth > MAX_DEPTH:
                raise ValueError('checkpoint-depth-limit')
            typ = type(value)
            if typ in _SCALAR_TYPES or value is self.codec._codec or (typ in (tuple, frozenset) and _value_tuple(value)):
                return
            ident = id(value)
            if ident in self._external_roots and self._external_roots[ident] is value:
                complete_tree = False
                return
            if ident in self._external_descendants:
                raise ValueError('checkpoint-part-external-descendant-alias')
            if ident in walked:
                complete_tree = False
                return
            shape = self._borrowed_shape(ident, value) if borrowed and ident in borrowed else None
            if shape is not None:
                nodes, height = shape
                if depth + height <= MAX_DEPTH:
                    complete_tree = False
                    if layout and len(nodes) >= 256:
                        deferred[name, id(nodes)] = nodes
                        return
                    walked.update(nodes)
                    return
            walked.add(ident)
            if ident in occupied:
                raise ValueError('checkpoint-part-cross-alias')
            if len(walked) > MAX_NODES:
                raise ValueError('checkpoint-node-limit')
            # Store-backed references have an explicit namespace codec and no
            # serializable child identities; RewardRows follows the same rule.
            if type(value).__module__ in ('v5_server.business.h09_history', 'v5_server.business.h09_runtime_state'):
                return
            for child in _children(value, self._classes):
                if depth == MAX_DEPTH:
                    raise ValueError('checkpoint-depth-limit')
                if type(child) not in _SCALAR_TYPES:
                    visit(child, depth + 1)
        try:
            for name, value in pieces.items():
                # The synthetic (key, projector) pair is owned by this part.
                walked = set()
                complete_tree = True
                detached = detached_owner and name.startswith(detached_owner + '.')
                visit(value, 1 if detached else 0)
                if not occupied.isdisjoint(walked):
                    raise ValueError('checkpoint-part-cross-alias')
                occupied.update(walked)
                if len(occupied) - reserved > MAX_NODES:
                    raise ValueError('checkpoint-node-limit')
                if equipment_trees is not None and complete_tree and name in EQUIPMENT_OWNERS:
                    equipment_trees[name] = value, len(walked)
        finally:
            del visit
        if deferred:
            self._check_deferred(layout, deferred, occupied, reserved)

    def _check_deferred(self, layout, deferred, occupied, reserved):
        previous = self._alias_layouts.get(layout)
        if previous and previous[0].keys() == deferred.keys():
            # The cached mapping holds the node sets alive, so their IDs
            # cannot be recycled while the layout is being compared.
            combined = previous[1]
        else:
            combined = set()
            # Traversal visits each part once, so its entries are contiguous.
            for _, entries in groupby(deferred.items(), key=lambda entry: entry[0][0]):
                group = set()
                for _, nodes in entries:
                    group.update(nodes)
                    if len(group) > MAX_NODES:
                        raise ValueError('checkpoint-node-limit')
                if not combined.isdisjoint(group):
                    raise ValueError('checkpoint-part-cross-alias')
                combined.update(group)
                if len(combined) > MAX_NODES:
                    raise ValueError('checkpoint-node-limit')
        if not occupied.isdisjoint(combined):
            raise ValueError('checkpoint-part-cross-alias')
        if len(occupied) - reserved + len(combined) > MAX_NODES:
            raise ValueError('checkpoint-node-limit')
        self._alias_layouts[layout] = deferred, combined

    def _partition(self, role, task):
        _check_root(role)
        _check_root(task)
        role_parts = {'role.' + field: role[field] for field in ROLE_FIELDS}
        for key, value in role['gear_projectors'].items():
            name = _gear_name(key)
            if name in role_parts:
                raise ValueError('checkpoint-part-key-duplicate')
            role_parts[name] = (key, value)
        task_parts = {'task.' + field: task[field] for field in TASK_FIELDS}
        return role_parts, task_parts

    def _checked_task_parts(self, root, parts, owner_name, borrowed, equipment_trees):
        owner = parts[owner_name]
        gear = getattr(owner, '_gear_projectors', None)
        split = None
        if (id(owner) not in self._external_descendants and id(gear) not in self._external_descendants
                and id(owner) not in self._external_roots and id(gear) not in self._external_roots):
            split = _task_components(owner_name, owner)
        if split is not None:
            components, order = split
            expanded = {**parts, **components}
            # A legacy graph may share a mutable child between task fields.
            # Retain the entire owner as one part when splitting would lose it.
            try:
                self._check_aliases(root, expanded, borrowed,
                                    reserved_ids=(id(owner), id(owner._gear_projectors)),
                                    detached_owner=owner_name, equipment_trees=equipment_trees)
            except ValueError as error:
                # The synthetic shell and gear envelopes add graph nodes.
                # An old owner near a bound may still fit its original form.
                if error.args not in (('checkpoint-part-cross-alias',), ('checkpoint-node-limit',),
                                      ('checkpoint-depth-limit',)):
                    raise
            else:
                return expanded, order
        self._check_aliases(root, parts, borrowed, equipment_trees=equipment_trees)
        return parts, None

    def same_encoding(self, before, after):
        """Compare the codec's values and reference topology without packing either graph."""
        from v5_server.business.h09_history import PersistentMapView, PersistentSetView
        from v5_server.business.h09_runtime_state import RewardRows

        forward, reverse = {}, {}
        shared = []

        def same(left, right):
            typ = type(left)
            if typ is not type(right):
                return False
            if typ in _SCALAR_TYPES:
                return left == right and (typ is not float or left != 0.0
                                          or copysign(1, left) == copysign(1, right))
            old, new = id(left), id(right)
            if (left is self.codec._codec or right is self.codec._codec
                    or old in self._external_roots or new in self._external_roots):
                return left is right
            if old in forward or new in reverse:
                return forward.get(old) == new and reverse.get(new) == old
            forward[old], reverse[new] = new, old
            if left is right:
                # These objects were already validated at publication. A
                # different branch may still alias one of their descendants.
                shared.append(left)
                return True
            if typ is dict:
                if len(left) != len(right):
                    return False
                for (key, value), (other_key, other_value) in zip(left.items(), right.items()):
                    # Provider field names are plain strings, with no serialized identity.
                    if type(key) is str and type(other_key) is str:
                        if key != other_key:
                            return False
                    elif not same(key, other_key):
                        return False
                    typ_value = type(value)
                    if typ_value is int or typ_value is str:
                        if type(other_value) is not typ_value or value != other_value:
                            return False
                    elif not same(value, other_value):
                        return False
                return True
            if typ in (list, tuple, set, frozenset):
                if len(left) != len(right):
                    return False
                for a, b in zip(left, right):
                    if a is b and (type(a) is int or type(a) is str):
                        continue
                    if not same(a, b):
                        return False
                return True
            if typ in self._classes:
                # Object fields are packed in name order. Their member dict
                # is not itself a node in the serialized graph.
                fields, other = _members(left), _members(right)
                return fields.keys() == other.keys() and all(same(value, other[name]) for name, value in fields.items())
            if typ in (PersistentMapView, PersistentSetView):
                return left.namespace == right.namespace
            if typ is RewardRows:
                return left.namespace == right.namespace and len(left) == len(right)
            return typ is date and left == right

        try:
            equal = same(before, after)
        finally:
            del same
        if not equal:
            return False
        remapped = {old for old, new in forward.items() if old != new}
        remapped.update(new for new, old in reverse.items() if old != new)
        if not remapped:
            return True
        seen = set()
        while shared:
            value = shared.pop()
            ident = id(value)
            if ident in remapped:
                return False
            shape = self._borrowed_shape(ident, value) if ident in self._borrowed_trees else None
            if shape is not None:
                if not remapped.isdisjoint(shape[0]):
                    return False
                continue
            if ident not in seen and ident not in self._external_roots:
                seen.add(ident)
                shared.extend(child for child in _children(value, self._classes) if type(child) not in _SCALAR_TYPES)
        return True

    def _page_inventories(self, pieces, old, manifest, *, hashes, layout, borrowed, reused, equipment_trees):
        """Match the live and prior physical layouts before encoding dirty pieces."""
        page_layout = {}
        page_parts = {}
        unchanged_pages = {}
        for name in EQUIPMENT_OWNERS:
            if name not in pieces or layout is not None and name + '.order' not in layout:
                continue
            was_paged = hashes is not None and name + '.order' in hashes
            if name in old and name in hashes and self.same_encoding(old[name], pieces[name]):
                if was_paged:
                    prefix = name + '.page.'
                    numbers = sorted(int(key[len(prefix):]) for key in hashes if key.startswith(prefix))
                    page_layout[name] = numbers
                    unchanged_pages[name] = _equipment_part_names(name, numbers)
                else:
                    reused.add(name)
                continue
            split = _split_equipment(name, pieces[name], self._external_descendants)
            if split is None:
                continue
            chunks, numbers, reserved = split
            # If every mutable node in this owner was visited exactly once,
            # regrouping the same rows cannot put an alias on two pages. Rows
            # are shallower in pages; only the order and page lists add nodes.
            tree = equipment_trees.get(name)
            if tree is None or tree[0] is not pieces[name] or tree[1] + len(numbers) + 1 > MAX_NODES:
                try:
                    self._check_aliases({}, chunks, borrowed, reserved_ids=reserved)
                except ValueError as error:
                    if error.args not in (('checkpoint-part-cross-alias',), ('checkpoint-node-limit',)):
                        raise
                    continue
            page_parts.update(chunks)
            page_layout[name] = numbers
        if page_layout:
            proposed = dict(manifest, version=3, equipment_pages=page_layout)
            names = (pieces.keys() | page_parts.keys()).union(*unchanged_pages.values())
            if _manifest_fits(proposed, names):
                pieces.update(page_parts)
                manifest = proposed
                reused.update(unchanged_pages)
            else:
                page_layout = {}
                unchanged_pages = {}
        for name in EQUIPMENT_OWNERS:
            if name not in old or name in unchanged_pages:
                continue
            was_paged = name + '.order' in hashes
            if was_paged and name in page_layout:
                chunks, _, _ = _split_equipment(name, old[name], self._external_descendants)
                old.update(chunks)
                # Each split creates a new page list. Identical published rows
                # in identical order also preserve all aliases inside that page.
                for number in page_layout[name]:
                    page = _equipment_page_name(name, number)
                    previous = chunks.get(page)
                    rows = pieces[page]
                    if (page in hashes and previous is not None and len(previous) == len(rows)
                            and all(left is right for left, right in zip(previous, rows))):
                        reused.add(page)
            elif was_paged != (name in page_layout):
                old.pop(name)
        current = {key: hashes[key] for keys in unchanged_pages.values() for key in keys}
        return manifest, current

    def encode_updates(self, role, task, *, baseline=None, hashes=None, layout=None):
        role_parts, task_parts = self._partition(role, task)
        gear_order = list(role_parts)[len(ROLE_FIELDS):]
        if len(gear_order) > MAX_GEAR_PARTS:
            raise ValueError('checkpoint-parts-names-invalid')
        borrowed = self._borrowed_trees if baseline is not None else None
        old_parts = self._partition(*baseline) if baseline is not None else ({}, {})
        reused = set()
        equipment_trees = {}
        checked = equipment_trees if baseline is not None else None
        def layout_for(root, parts, previous, name):
            # Leave a readable v1 owner alone on unrelated writes. Normalize
            # that owner when business first changes it, in the same commit.
            if baseline is not None and name in hashes and name + '.tasks' not in hashes:
                if self.same_encoding(previous[name], parts[name]):
                    reused.add(name)
            if name in reused or (layout is not None and name + '.tasks' not in layout):
                self._check_aliases(root, parts, borrowed, equipment_trees=checked)
                return parts, None
            return self._checked_task_parts(root, parts, name, borrowed, checked)
        role_parts, role_order = layout_for(role, role_parts, old_parts[0], TASK_OWNERS[0])
        task_parts, task_order = layout_for(task, task_parts, old_parts[1], TASK_OWNERS[1])
        orders = {name: order for name, order in zip(TASK_OWNERS, (role_order, task_order)) if order is not None}
        if orders and not _manifest_fits({'version': 2, 'gear_order': gear_order, 'task_gear_order': orders},
                                         role_parts.keys() | task_parts.keys()):
            role_parts, task_parts = self._partition(role, task)
            self._check_aliases(role, role_parts, borrowed)
            self._check_aliases(task, task_parts, borrowed)
            orders = {}
        old = {}
        if baseline is not None:
            for parts, name in zip(old_parts, TASK_OWNERS):
                # A layout change must never reuse a whole-owner hash for a
                # shell or vice versa.
                was_split = name + '.tasks' in hashes
                if was_split:
                    components, _ = _task_components(name, parts[name])
                    parts.update(components)
                if was_split != (name in orders):
                    del parts[name]
                old.update(parts)
        pieces = {**role_parts, **task_parts}
        manifest = {'version': 1, 'gear_order': gear_order}
        if orders:
            manifest.update(version=2, task_gear_order=orders)
        manifest, current = self._page_inventories(pieces, old, manifest, hashes=hashes,
            layout=layout, borrowed=borrowed, reused=reused, equipment_trees=equipment_trees)
        encoded = {}
        for name, value in pieces.items():
            if name in reused or (name in old and name in hashes and self.same_encoding(old[name], value)):
                current[name] = hashes[name]
                continue
            raw = self.codec.encode(value, validate_root=False)
            current[name] = sha256(raw).hexdigest()
            if baseline is None or current[name] != hashes.get(name):
                encoded[name] = raw
        manifest['parts'] = current
        raw_manifest = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode('ascii')
        if len(raw_manifest) > MAX_MANIFEST_BYTES:
            raise ValueError('checkpoint-parts-manifest-invalid')
        return raw_manifest, encoded, current

    def encode(self, role, task, *, layout=None):
        manifest, parts, _hashes = self.encode_updates(role, task, layout=layout)
        return manifest, parts

    def decode(self, manifest, loader):
        if type(manifest) is not bytes or len(manifest) > MAX_MANIFEST_BYTES or not callable(loader):
            raise ValueError('checkpoint-parts-manifest-invalid')
        try:
            doc = json.loads(manifest, object_pairs_hook=_no_duplicates,
                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError('checkpoint-nonfinite')))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
            raise ValueError('checkpoint-parts-manifest-invalid') from exc
        if type(doc) is not dict or type(doc.get('version')) is not int or doc['version'] not in (1, 2, 3):
            raise ValueError('checkpoint-parts-manifest-invalid')
        keys = {'version', 'parts', 'gear_order'}
        orders = {}
        if doc['version'] == 2 or doc['version'] == 3 and 'task_gear_order' in doc:
            keys.add('task_gear_order')
            orders = doc.get('task_gear_order')
            if type(orders) is not dict or not orders or not orders.keys() <= set(TASK_OWNERS):
                raise ValueError('checkpoint-parts-manifest-invalid')
        page_layout = {}
        if doc['version'] == 3:
            keys.add('equipment_pages')
            page_layout = doc.get('equipment_pages')
            if type(page_layout) is not dict or not page_layout or not page_layout.keys() <= set(EQUIPMENT_OWNERS):
                raise ValueError('checkpoint-equipment-pages-invalid')
        if set(doc) != keys or type(doc['parts']) is not dict:
            raise ValueError('checkpoint-parts-manifest-invalid')
        entries = doc['parts']
        names = set(entries)
        nested = set()
        for owner, order in orders.items():
            prefix = owner + '.gear.'
            if (type(order) is not list or len(order) > MAX_GEAR_PARTS or
                    any(type(n) is not str or not n.startswith(prefix) or len(n) != len(prefix) + 64
                        or any(c not in '0123456789abcdef' for c in n[len(prefix):]) for n in order)
                    or len(set(order)) != len(order)):
                raise ValueError('checkpoint-parts-gear-order-invalid')
            nested.update(order)
            nested.update(owner + '.' + field for field in TASK_COMPONENTS)
        for name, numbers in page_layout.items():
            if name not in names or not name.startswith('role.gear.') and name not in nested:
                raise ValueError('checkpoint-equipment-owner-invalid')
            nested.update(_equipment_part_names(name, numbers))
        if not nested <= names:
            raise ValueError('checkpoint-parts-names-invalid')
        gear = names - set(FIXED) - nested
        if not set(FIXED) <= names or len(gear) > MAX_GEAR_PARTS or any(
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
        from .h07_task_rewards import TaskProjector
        for name, numbers in page_layout.items():
            _restore_equipment(name, numbers, decoded)
        for name, order in orders.items():
            owner = decoded[name]
            if (type(owner) is not TaskProjector or owner._gear_projectors != {} or owner.tasks != {}
                    or owner._growth_values != {} or owner._growth_own is not None or owner._growth_seed_own is not None):
                raise ValueError('checkpoint-task-shell-invalid')
            owner = copy(owner)
            decoded[name] = owner
            owner._gear_projectors = {}
            for field in TASK_COMPONENTS:
                setattr(owner, field, decoded[name + '.' + field])
            for n in order:
                pair = decoded[n]
                if (type(pair) is not tuple or len(pair) != 2
                        or n != name + '.gear.' + sha256(_key_bytes(pair[0])).hexdigest()
                        or pair[0] in owner._gear_projectors):
                    raise ValueError('checkpoint-part-key-invalid')
                owner._gear_projectors[pair[0]] = pair[1]
            _check_fields(owner, CONTRACTS['v5_server.business.h07_task_rewards.TaskProjector'])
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
