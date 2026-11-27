"""Immutable committed history plus a small, detached candidate tail.

The backing reader owns pagination. A normal snapshot/deepcopy never loads
committed history; explicit iteration is reserved for migration and audits.
"""
from __future__ import annotations

from collections.abc import MutableSequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class HistoryHead:
    save_id: str
    commit_id: str
    stream: str
    count: int
    chain_head: str


class HistoryView(MutableSequence):
    def __init__(self, head: HistoryHead, reader: Callable, *, tail=()):
        self.head = head
        self._reader = reader
        self._tail = list(tail)

    def __len__(self):
        return self.head.count + len(self._tail)

    @property
    def token(self):
        return (self.head.save_id, self.head.commit_id, self.head.stream,
                self.head.count, self.head.chain_head)

    @property
    def pending(self):
        return deepcopy(self._tail)

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(len(self))
            if step != 1:
                return [self[index] for index in range(start, stop, step)]
            committed_stop = min(stop, self.head.count)
            rows = ([] if start >= committed_stop else
                    list(self._reader(self.head, start, committed_stop - start)))
            if stop > self.head.count:
                rows.extend(deepcopy(self._tail[max(0, start - self.head.count):stop - self.head.count]))
            return rows
        if type(key) is not int:
            raise TypeError('history index must be an integer or slice')
        index = key + len(self) if key < 0 else key
        if not 0 <= index < len(self):
            raise IndexError('history index out of range')
        if index >= self.head.count:
            return deepcopy(self._tail[index - self.head.count])
        return next(iter(self._reader(self.head, index, 1)))

    def __setitem__(self, key, value):
        raise TypeError('committed history is append-only')

    def __delitem__(self, key):
        raise TypeError('committed history is permanent')

    def insert(self, index, value):
        if index != len(self):
            raise TypeError('history only supports append')
        self._tail.append(deepcopy(value))

    def append(self, value):
        self._tail.append(deepcopy(value))

    def extend(self, values):
        self._tail.extend(deepcopy(list(values)))

    def __deepcopy__(self, memo):
        result = type(self)(self.head, self._reader)
        memo[id(self)] = result
        result._tail = deepcopy(self._tail, memo)
        return result

    def __iter__(self):
        for offset in range(0, self.head.count, 128):
            yield from self._reader(self.head, offset, min(128, self.head.count - offset))
        yield from deepcopy(self._tail)

    def iter_pending(self, after_count=None):
        start = self.head.count if after_count is None else after_count
        if type(start) is not int or not self.head.count <= start <= len(self):
            raise ValueError('history prefix does not cover committed records')
        yield from deepcopy(self._tail[start - self.head.count:])

    def __eq__(self, other):
        if isinstance(other, HistoryView) and self.token == other.token:
            return self._tail == other._tail
        if isinstance(other, (list, HistoryView)):
            return len(self) == len(other) and all(a == b for a, b in zip(self, other, strict=True))
        return NotImplemented


def is_history(value):
    return type(value) is list or isinstance(value, HistoryView)


def history_rows(value, *, kinds=None):
    """Explicit compatibility iterator; callers should prefer domain indexes."""
    if not is_history(value):
        raise ValueError('history is not a supported sequence')
    for row in value:
        if kinds is None or row.get('kind') in kinds:
            yield row


"""Revision-bound, keyed persistent collections with detached write overlays."""
from copy import deepcopy
import json


def _key(value):
    # Explicit tags preserve Python/JSON distinctions (notably bool versus int).
    if type(value) not in (str, int, bool):
        raise TypeError('index keys must be str, int, or bool')
    return json.dumps([type(value).__name__, value], ensure_ascii=True, separators=(',', ':'))


class PersistentMapView:
    def __init__(self, store, namespace, count, commit_id):
        self._store, self.namespace, self._count, self._commit_id = store, namespace, count, commit_id
        self._changes = {}

    @property
    def token(self):
        return (self._store.save_id, self._commit_id, self.namespace, self._kind)

    @property
    def kind(self):
        return self._kind

    @property
    def count(self):
        return len(self)

    @property
    def pending(self):
        return deepcopy(self._changes)

    _kind = 'map'

    def get_many(self, keys):
        # Bounded indexed lookups; do not enumerate the permanent collection.
        keys = list(keys)
        if len(keys) > 128:
            raise ValueError('at most 128 index keys per call')
        return [self.get(key) for key in keys]

    def page(self, *, after_key=None, limit, reverse=False):
        """Return a bounded page of string keys, including this candidate overlay."""
        return self._store._index_page(self,after_key,limit,reverse)

    def _check(self):
        self._store._check_index_view(self)

    def __deepcopy__(self, memo):
        result = type(self)(self._store, self.namespace, self._count, self._commit_id)
        memo[id(self)] = result
        result._changes = deepcopy(self._changes, memo)
        return result

    def copy(self):
        return deepcopy(self)

    def __iter__(self):
        raise TypeError('persistent indexes do not support iteration')

    def __len__(self):
        self._check()
        return self._count + sum(int(present) - int(original) for original, present, _ in self._changes.values())

    def __contains__(self, key):
        encoded = _key(key)
        self._check()
        if encoded in self._changes:
            return self._changes[encoded][1]
        return self._store._index_get(self, encoded)[0]

    def __getitem__(self, key):
        encoded = _key(key)
        self._check()
        if encoded in self._changes:
            _, present, value = self._changes[encoded]
        else:
            present, value = self._store._index_get(self, encoded)
        if not present:
            raise KeyError(key)
        return deepcopy(value)

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __setitem__(self, key, value):
        encoded = _key(key)
        self._check()
        self._store._validate_index_value(value)
        original = self._changes[encoded][0] if encoded in self._changes else self._store._index_get(self, encoded)[0]
        self._changes[encoded] = (original, True, deepcopy(value))

    def __delitem__(self, key):
        encoded = _key(key)
        if key not in self:
            raise KeyError(key)
        original = self._changes[encoded][0] if encoded in self._changes else True
        self._changes[encoded] = (original, False, None)


class PersistentSetView(PersistentMapView):
    _kind = 'set'
    def page(self, *, after_key=None, limit, reverse=False):
        raise TypeError('page is available only on persistent maps')

    def get_many(self, keys):
        keys = list(keys)
        if len(keys) > 128:
            raise ValueError('at most 128 index keys per call')
        return [key in self for key in keys]

    def add(self, key):
        super().__setitem__(key, True)

    def update(self, values):
        for value in values:
            self.add(value)

    def discard(self, key):
        if key in self:
            super().__delitem__(key)

    def __setitem__(self, key, value):
        raise TypeError('use add on a persistent set')

    def __getitem__(self, key):
        raise TypeError('persistent sets have no values')
