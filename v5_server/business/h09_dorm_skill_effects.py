"""Native character skill activation and exact coefficients; no state writer."""
from hashlib import sha256
import json

from v5_server.business.h09_backhome_skill_rules import RULES_DOCUMENT as DATA, RULES_SHA256 as DATA_SHA256

SKILL_LEVELS = (40, 70)
RULES_DOCUMENT = {
    'version': 1, 'catalog_rules_sha256': DATA_SHA256,
    'DormDataTemplate.lua': '5f464511b05aad9d677b1e56561c5a4a4914191d70e8896919ef6cabe10742b9',
    'DormSkillData.lua': 'dab638041ba21a1927285c58079cf6693b9540c242ebb764e13473ce9578df20',
    'CanteenTools.lua': '8f07b8a33de3f57fe93f0126ae7671613927ba8d2fb51698c6018bec9ef3322c',
    'skill_levels': list(SKILL_LEVELS),
    'level': 'selected exact permanent form level; missing or locked form has no active skill, never borrows another form level',
    'scope': 'current backhome templates, not all permanent owns; no room leaves room-type condition open as in native code',
    'recovery': 'base_percent*(100+self_type5+all_active_type6); numerator per6000000 seconds; no float or early rounding',
    'entrust_cost': 'base-floor(base*min(100,sum(selected active type10))/100); no completion-time recovery',
    'type6': '132 has no current hero/NPC/furniture producer; never invent a holder',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('dorm-skill-' + code)


def _uint(value):
    return type(value) is int and 0 <= value <= 0xffffffff


def owned_level(own, form):
    """Only the exact selected form supplies a character level."""
    if type(form) is not int or form not in DATA['heroes'] or type(own) is not dict:
        _fail('identity-invalid')
    rows = own.get('hero_info_list')
    if type(rows) is not list:
        _fail('own-invalid')
    matches = [row for row in rows if type(row) is dict
        and type(row.get('hero_base_info')) is dict and row['hero_base_info'].get('id') == form]
    if len(matches) > 1:
        _fail('own-duplicate')
    if not matches:
        return 0
    row = matches[0]
    if type(row.get('unlock')) is not int or row['unlock'] not in (0, 1):
        _fail('own-invalid')
    if row['unlock'] == 0:
        return 0
    level = row['hero_base_info'].get('level')
    if not _uint(level) or level == 0:
        _fail('level-invalid')
    return level


def active_skills(form, level, *, room_type=None, job_type=None):
    if (type(form) is not int or form not in DATA['heroes'] or not _uint(level)
            or room_type is not None and (type(room_type) is not int or room_type not in (1, 2, 3, 4))
            or job_type is not None and (type(job_type) is not int or job_type not in (1, 2, 3))):
        _fail('context-invalid')
    configured = DATA['heroes'][form]
    if type(configured) is not list or len(configured) > len(SKILL_LEVELS):
        _fail('catalog-invalid')
    result = []
    for threshold, ident in zip(SKILL_LEVELS, configured):
        if level < threshold:
            continue
        skill = DATA['skills'].get(ident)
        if type(skill) is not dict:
            _fail('catalog-invalid')
        condition = skill['condition']
        if condition in ({}, '', []):
            enabled = True
        elif condition == [3]:
            enabled = True  # Character fallback in CheckSkillIsOpen.
        elif type(condition) is list and len(condition) == 2 and condition[0] == 1:
            enabled = job_type == condition[1]
        elif type(condition) is list and len(condition) == 2 and condition[0] == 2:
            enabled = room_type is None or room_type == condition[1]
        else:
            _fail('condition-unknown')
        if enabled:
            result.append(ident)
    return tuple(result)


def _records(records):
    if type(records) is not list or len(records) > 512:
        _fail('records-invalid')
    seen = set()
    for record in records:
        if (type(record) not in (list, tuple) or len(record) != 2
                or any(type(value) is not int for value in record)
                or tuple(record) in seen or record[0] not in DATA['heroes']
                or record[1] not in DATA['heroes'][record[0]]):
            _fail('records-invalid')
        seen.add(tuple(record))
        yield record[0], DATA['skills'][record[1]]


def character_bonus(records, kind, target):
    if type(kind) is not int or kind not in (5, 6, 8, 9, 10) or type(target) is not int:
        _fail('bonus-invalid')
    result = 0
    for form, skill in _records(records):
        if skill['type'] == kind and (kind == 6 or form == target):
            params = skill['param']
            if type(params) is not list or len(params) != 1 or not _uint(params[0]):
                _fail('params-invalid')
            result += params[0]
    return result


def recovery_numerator(base_percent, self_bonus, global_bonus):
    if any(not _uint(value) for value in (base_percent, self_bonus, global_bonus)):
        _fail('rate-invalid')
    return base_percent * (100 + self_bonus + global_bonus)


def dispatch_cost(base, selected, records):
    if (not _uint(base) or type(selected) is not list or not 1 <= len(selected) <= 3
            or any(type(form) is not int or form not in DATA['heroes'] for form in selected)
            or len(set(selected)) != len(selected)):
        _fail('dispatch-invalid')
    reduction = min(100, sum(character_bonus(records, 10, form) for form in selected))
    return base - base * reduction // 100
