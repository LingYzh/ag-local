"""Bounded intent-time random tape for RogueTeam; replay never samples.

Tokens bind the exact ordered candidate domain, not just its length. The outer
intent must additionally bind save/revision/before-state and immutable rules.
"""
from hashlib import sha256
import json
from random import SystemRandom

MAX_DRAWS = 4096
MAX_CANDIDATES = 512
MAX_RANGE = 1 << 53


def _fail(code):
    raise ValueError('rogue-random-' + code)


def _int(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _population(values):
    if (type(values) not in (list, tuple) or not 1 <= len(values) <= MAX_CANDIDATES
            or any(not _int(value, 0, 0xffffffff) for value in values)):
        _fail('population-invalid')
    return list(values)


class Tape:
    def __init__(self, *, rng=None, tokens=None):
        if rng is not None and tokens is not None:
            _fail('mode-invalid')
        self._replay = tokens is not None
        self._rng = None if self._replay else (rng if rng is not None else SystemRandom())
        if self._replay:
            if type(tokens) is not list or len(tokens) > MAX_DRAWS:
                _fail('tape-invalid')
            for row in tokens:
                if (type(row) is not list or len(row) != 3
                        or type(row[0]) is not str or len(row[0]) != 64
                        or any(ch not in '0123456789abcdef' for ch in row[0])
                        or not _int(row[1], 1, MAX_RANGE)
                        or not _int(row[2], 0, row[1] - 1)):
                    _fail('tape-invalid')
        self._tokens = [list(row) for row in tokens] if self._replay else []
        self._position = 0

    @property
    def tokens(self):
        return [list(row) for row in self._tokens]

    def _draw(self, domain, limit):
        if self._position >= MAX_DRAWS or not _int(limit, 1, MAX_RANGE):
            _fail('draw-bound')
        digest = sha256(json.dumps(domain, ensure_ascii=True,
            separators=(',', ':'), allow_nan=False).encode('ascii')).hexdigest()
        if self._replay:
            if self._position >= len(self._tokens):
                _fail('tape-exhausted')
            row = self._tokens[self._position]
            if row[0] != digest or row[1] != limit:
                _fail('domain-mismatch')
            index = row[2]
        else:
            index = self._rng.randrange(limit)
            if not _int(index, 0, limit - 1):
                _fail('sampler-invalid')
            self._tokens.append([digest, limit, index])
        self._position += 1
        return index

    def choice(self, values):
        population = _population(values)
        return population[self._draw(['choice', population], len(population))]

    def weighted_choice(self, values, weights):
        """Integer-weighted draw binding both ordered values and exact weights."""
        population = _population(values)
        if (type(weights) not in (list, tuple) or len(weights) != len(population)
                or len(set(population)) != len(population)
                or any(not _int(weight, 0, 0x7fffffff) for weight in weights)
                or not 1 <= sum(weights) <= MAX_RANGE):
            _fail('weights-invalid')
        slot = self._draw(['weighted-choice', population, list(weights)], sum(weights))
        for value, weight in zip(population, weights):
            if slot < weight:
                return value
            slot -= weight
        _fail('weights-invalid')

    def sample(self, values, count):
        if type(values) not in (list, tuple):
            _fail('population-invalid')
        if not values:
            if type(count) is int and count == 0:
                return []
            _fail('sample-invalid')
        population = _population(values)
        if (len(set(population)) != len(population)
                or not _int(count, 0, len(population))):
            _fail('sample-invalid')
        output = []
        for _ in range(count):
            index = self._draw(['sample', population], len(population))
            output.append(population.pop(index))
        return output

    def randrange(self, limit):
        if not _int(limit, 1, MAX_RANGE):
            _fail('range-invalid')
        return self._draw(['range', limit], limit)

    def randint(self, low, high):
        if (not _int(low, -0x7fffffff, 0x7fffffff)
                or not _int(high, low, 0x7fffffff)):
            _fail('range-invalid')
        return low + self._draw(['integer', low, high], high - low + 1)

    def random(self):
        return self._draw(['unit53'], MAX_RANGE) / MAX_RANGE

    def finish(self):
        if self._replay and self._position != len(self._tokens):
            _fail('unused-tokens')
