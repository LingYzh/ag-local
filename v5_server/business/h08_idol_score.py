"""Bounded sample-derived stage-101 score arithmetic and local style policy."""
from __future__ import annotations

import hashlib
import json

ROUND_COUNT = 9
COEFFICIENT = 20
RULESET = 'stage101-type1-score-v1'
RULES_DOCUMENT = {'version':1,'round_count':ROUND_COUNT,'coefficient':COEFFICIENT,
    'formula':'base=floor(sum(current)*20/100); pec=current[style-1]; sum=base+pec; skill=sum-(floor(sum(original)*20/100)+original[style-1])',
    'effect_whitelist':'type1 object1 condition0 empty-param probability100 valid100 finite-positive-duration nonnegative-trigger axis1-5 integral-delta no-overlap-same-axis',
    'rng':'sha256 domain-separated counter with rejection sampling over configured integer weights; local policy, not official',
    'rounding':'only integral effect deltas; nonnegative total attribute sum uses integer floor',
    'limits':{'attributes':[0,1000000],'effect_count':64,'rounds':9,'weight_each':[0,10000]}}
RULES_SHA256 = hashlib.sha256(json.dumps(RULES_DOCUMENT,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _attributes(values):
    if type(values) is not list or len(values) != 5 or not all(_integer(v, 0, 1_000_000) for v in values):
        raise ValueError('attributes')
    return tuple(values)


def validate_effects(attributes, effects):
    attrs = _attributes(attributes)
    if type(effects) is not list or len(effects) > 64:
        raise ValueError('effects')
    windows = []
    ids = set()
    for effect in effects:
        required = {'id', 'effect_type', 'unique', 'object', 'condition', 'con_param', 'round', 'trigger_time', 'probability', 'valid_probability'}
        if type(effect) is not dict or set(effect) != required:
            raise ValueError('effect-shape')
        if not _integer(effect['id'], 1, 0xffffffffffffffff) or effect['id'] in ids:
            raise ValueError('effect-id')
        ids.add(effect['id'])
        if any(type(effect[k]) is not int for k in ('effect_type','object','condition','round','trigger_time','probability','valid_probability')):
            raise ValueError('effect-type')
        if (effect['effect_type'] != 1 or effect['object'] != 1 or effect['condition'] != 0
                or effect['con_param'] not in ('', []) or effect['probability'] != 100 or effect['valid_probability'] != 100
                or not _integer(effect['round'], 1, 1000) or not _integer(effect['trigger_time'], 0, 1000)):
            raise ValueError('effect-unsupported')
        unique = effect['unique']
        if (type(unique) is not list or len(unique) != 2 or not _integer(unique[0], 1, 5)
                or not _integer(unique[1], -100, 1000)):
            raise ValueError('effect-unique')
        axis, percent = unique
        numerator = attrs[axis-1] * percent
        if numerator % 100:
            raise ValueError('fractional-effect')
        delta = numerator // 100
        if attrs[axis-1] + delta < 0:
            raise ValueError('negative-attribute')
        first, last = effect['trigger_time']+1, effect['trigger_time']+effect['round']
        if any(axis == old_axis and max(first, old_first) <= min(last, old_last)
               for old_axis, old_first, old_last, _ in windows):
            raise ValueError('overlapping-effect')
        windows.append((axis, first, last, delta))
    return tuple(windows)


def score_round(attributes, effects, round_index, style):
    attrs = _attributes(attributes)
    windows = validate_effects(attributes, effects)
    if not _integer(round_index, 1, ROUND_COUNT) or not _integer(style, 1, 5):
        raise ValueError('round-style')
    current = list(attrs)
    for axis, first, last, delta in windows:
        if first <= round_index <= last:
            current[axis-1] += delta
    pec = current[style-1]
    total = sum(current)*COEFFICIENT//100 + pec
    base_total = sum(attrs)*COEFFICIENT//100 + attrs[style-1]
    return {'peculiarity_score':pec, 'skill_score':total-base_total, 'sum_score':total}


def styles(seed, weights, *, domain, rounds=ROUND_COUNT):
    """Local compatible weighted policy, not official RNG or skill selection."""
    if type(seed) is not bytes or len(seed) != 32 or domain not in ('attacker','defender'):
        raise ValueError('rng-seed')
    if (type(weights) is not list or len(weights) != 5 or
            any(not _integer(v, 0, 10000) for v in weights) or not sum(weights) or
            not _integer(rounds, 1, ROUND_COUNT)):
        raise ValueError('weights')
    output = []
    total = sum(weights)
    threshold = (1 << 256) - ((1 << 256) % total)
    counter = 0
    while len(output) < rounds:
        block = hashlib.sha256(b'aglocal-idol-stage101-v1\x00'+domain.encode()+b'\x00'+seed+counter.to_bytes(8,'big')).digest()
        counter += 1
        number = int.from_bytes(block,'big')
        if number >= threshold:
            continue
        pick = number % total
        for style, weight in enumerate(weights, 1):
            if pick < weight:
                output.append(style)
                break
            pick -= weight
    return output
