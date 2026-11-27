"""Pure actual-login counter; the caller owns authentication and persistence.

This module never observes a clock or records a login by itself. The supplied
provider is application data, and award ownership remains with that provider.
"""
from copy import deepcopy
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import math

from v5_server.business.h08_accumulate_sign import _provider

RULES_DOCUMENT = {
    'format': 1, 'day_boundary': 'UTC+08:00/05:00',
    'trigger': 'authenticated-10200', 'increment': 'once-per-observed-day',
    'captured_baseline': 'first-baseline-day-fact-without-increment',
    'unknown_history': 'first-observed-day-increments',
    'receipt_key': ['actual_login', 'logical_day'],
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(',', ':'),
                                ensure_ascii=True).encode('ascii')).hexdigest()

_UINT32_MAX = (1 << 32) - 1
_EPOCH = datetime(1970, 1, 1)
_FIELDS = {'format_version', 'business_version', 'source', 'baseline_login_days',
           'baseline_logical_day', 'last_observed_day', 'login_days'}


def _invalid():
    raise ValueError('actual-login-invalid')


def _uint(value):
    return type(value) is int and 0 <= value <= _UINT32_MAX


def _day(value):
    if type(value) is not str:
        _invalid()
    try:
        result = date.fromisoformat(value)
    except ValueError:
        _invalid()
    if result.isoformat() != value:
        _invalid()
    return result


def logical_day(timestamp):
    """Return the UTC+8 day whose boundary is 05:00 local time."""
    if type(timestamp) is not int or timestamp < 0:
        _invalid()
    try:
        return (_EPOCH + timedelta(seconds=timestamp + 3 * 3600)).date().isoformat()
    except OverflowError:
        _invalid()


def _json_value(value, depth=0):
    if depth > 128:
        _invalid()
    typ = type(value)
    if typ in (type(None), bool, int, str):
        return
    if typ is float and math.isfinite(value):
        return
    if typ is list:
        for child in value:
            _json_value(child, depth + 1)
        return
    if typ is dict and all(type(key) is str for key in value):
        for child in value.values():
            _json_value(child, depth + 1)
        return
    _invalid()


def _checked_provider(provider):
    _json_value(provider)
    result = _provider(provider)
    if type(result['version']) is not int or result['version'] not in (1, 2):
        _invalid()
    return result


def validate(state):
    """Validate the closed, versioned state without mutating the input."""
    if type(state) is not dict or set(state) != _FIELDS:
        _invalid()
    if (type(state['format_version']) is not int or state['format_version'] != 1
            or type(state['business_version']) is not int or state['business_version'] not in (1, 2)
            or state['source'] not in ('captured', 'generated', 'missing_legacy')
            or not _uint(state['baseline_login_days']) or not _uint(state['login_days'])
            or state['login_days'] < state['baseline_login_days']):
        _invalid()
    baseline = state['baseline_logical_day']
    observed = state['last_observed_day']
    if state['source'] == 'captured':
        baseline = _day(baseline)
    elif baseline is not None:
        _invalid()
    if state['source'] == 'missing_legacy' and state['baseline_login_days'] != 0:
        _invalid()
    if observed is None:
        if state['login_days'] != state['baseline_login_days']:
            _invalid()
    else:
        observed = _day(observed)
        if baseline is not None and observed == baseline:
            if state['login_days'] != state['baseline_login_days']:
                _invalid()
        elif (state['login_days'] <= state['baseline_login_days'] or
              (baseline is not None and (observed < baseline or
               state['login_days'] - state['baseline_login_days'] > (observed - baseline).days))):
            _invalid()
    return deepcopy(state)


def initialize(seed_provider, seed_timestamp, generated):
    """Build a baseline from a valid captured provider or explicit absence."""
    if type(generated) is not bool:
        _invalid()
    if seed_timestamp is not None:
        seed_day = logical_day(seed_timestamp)
    else:
        seed_day = None
    if seed_provider is None:
        version, count = 2, 0
        source = 'generated' if generated else 'missing_legacy'
        baseline_day = None
    else:
        provider = _checked_provider(seed_provider)
        version, count = provider['version'], provider['login_days']
        source = 'generated' if generated else 'captured'
        if not generated and seed_day is None:
            _invalid()
        baseline_day = None if generated else seed_day
    return validate({'format_version': 1, 'business_version': version, 'source': source,
                     'baseline_login_days': count, 'baseline_logical_day': baseline_day,
                     'last_observed_day': None, 'login_days': count})


def preview(state, now):
    """Return detached candidate and optional observed fact; perform no writes."""
    result = validate(state)
    day = logical_day(now)
    observed = result['last_observed_day']
    baseline = result['baseline_logical_day']
    if observed is not None and day <= observed:
        return result, None
    if observed is None and baseline is not None and day < baseline:
        return result, None
    baseline_observation = observed is None and baseline == day
    if not baseline_observation and result['login_days'] == _UINT32_MAX:
        _invalid()
    before = result['login_days']
    if not baseline_observation:
        result['login_days'] += 1
    result['last_observed_day'] = day
    fact = {'logical_day': day, 'before': before, 'after': result['login_days'],
            'version': result['business_version']}
    return validate(result), fact


def overlay(state, provider):
    """Return current provider with persisted count and live awards preserved."""
    checked = validate(state)
    if provider is None:
        if checked['source'] == 'captured':
            _invalid()
        result = {'version': checked['business_version'], 'open_sign': False,
                  'login_days': checked['login_days']}
    else:
        result = _checked_provider(provider)
        result['version'] = checked['business_version']
        result['login_days'] = checked['login_days']
    return result


def receipt_key(day):
    """Typed receipt components; the physical encoder belongs to the caller."""
    _day(day)
    return ['actual_login', day]
