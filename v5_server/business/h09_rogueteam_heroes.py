"""Exact RogueTeam roster/trial references; no ownership grants or storage.

The durable roster may include bench heroes. A battle selects at most three
living roster entries; ModeReport must update those entries only. Trial wire
references use hero_type2 and a standard ID, while the roster stores real IDs.
"""
from copy import deepcopy
from hashlib import sha256
import json

from .h09_rogueteam_trial_rules import TRIAL_STANDARD_TO_HERO

UINT32_MAX = 0xffffffff
RULES_DOCUMENT = {
    'version': 1, 'kind': 'rogueteam-heroes',
    'trials': TRIAL_STANDARD_TO_HERO,
    'roster': 'unique real hero_id; temp_id0 requires actual permanent owned hero; otherwise exact four standard/real pairs; HP0..10000',
    'start': '1..3 legal roster refs; fresh run always starts at full HP10000 independent of supplied HP hint',
    'battle': '1..3 living roster entries, unique real hero; normal ref type1 real ID or trial ref type2 standard ID; owner0 or actual player only; selected ModeReport never overwrites bench HP; explicit run-wide effects remain separate',
    'source': {
        'bundle': 'd39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019',
        'ReserveChangeRogueTeamHeroPosTemplate.lua': '7f89f19a52682019aca42efd85503f803cb3055e4bcab92d1faf2ace44a9652c',
        'ChallengeRogueTeamHeroData.lua': 'a9015440bf29595b97869a4f5f4a977409b0766177e552b4fbc448b52618ad63',
        'ReserveChallengeRogueTeamTemplate.lua': '7390959384645bf9c459284864afd1b044c4c1405a058fd950ab2d3e113c14fa',
        'BattleBaseStageTemplate.lua': '3caa64ce83892c9ed3f0779c4a042f2432bc75f04d3e97fa9831160dd5da38f1',
        'reserve_hero_pos': 'ReserveChangeRogueTeamHeroPosTemplate.lua UpdateServerData proto2; numeric constant2 identifies trial, HeroStandardSystemCfg resolves real ID; ConvertToSendData proto4 numeric constant1 identifies normal',
        'native_roster': 'ChallengeRogueTeamHeroData.lua HeroAddUnlockHero proto5 resolves TempHeroData by temp_id, stores hpPercent; normal branch reads HeroData',
        'team_selection': 'ReserveChallengeRogueTeamTemplate.lua FilterInvalidTeamData proto1 filters missing/dead current-mode heroes; BattleBaseStageTemplate.InitHeroList consumes ReserveTools.GetHeroList',
    },
    'integration': 'pure helper only; actual owner/bid/save/map/node/attempt, exact ModeReport selected team, frame preflight and sole CAS remain mandatory at battle bridge',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def _fail(code):
    raise ValueError('rogue-heroes-' + code)


def _uint(value, maximum=UINT32_MAX, *, positive=False):
    return type(value) is int and int(positive) <= value <= maximum


def _owned(values):
    if (type(values) not in (set, frozenset) or
            any(not _uint(ident, positive=True) for ident in values)):
        _fail('owned-invalid')
    return values


def validate_roster(roster, owned_hero_ids):
    """Validate exact current-mode identities without borrowing another form."""
    owned = _owned(owned_hero_ids)
    if (type(roster) is not list or not 1 <= len(roster) <= len(owned) + len(TRIAL_STANDARD_TO_HERO)):
        _fail('roster-invalid')
    seen = set()
    for row in roster:
        if (type(row) is not dict or set(row) != {'hero_id', 'temp_id', 'hp_ratio'}
                or not _uint(row['hero_id'], positive=True) or not _uint(row['temp_id'])
                or not _uint(row['hp_ratio'], 10000) or row['hero_id'] in seen):
            _fail('roster-invalid')
        hero, trial = row['hero_id'], row['temp_id']
        if (trial == 0 and hero not in owned or trial != 0 and
                TRIAL_STANDARD_TO_HERO.get(trial) != hero):
            _fail('identity-invalid')
        seen.add(hero)


def initial_roster(hero_list, owned_hero_ids):
    """Client HP is a validated hint, never authority over a fresh-run value."""
    validate_roster(hero_list, owned_hero_ids)
    if len(hero_list) > 3:
        _fail('initial-team-invalid')
    result = deepcopy(hero_list)
    for hero in result:
        hero['hp_ratio'] = 10000
    return result


def battle_team(roster, references, owned_hero_ids, player_id):
    """Return exact selected roster rows in wire order, with no bench mutation."""
    validate_roster(roster, owned_hero_ids)
    if (not _uint(player_id, 0xffffffffffffffff, positive=True)
            or type(references) is not list or not 1 <= len(references) <= 3):
        _fail('battle-team-invalid')
    selected, seen = [], set()
    by_id = {hero['hero_id']: hero for hero in roster}
    for ref in references:
        if (type(ref) is not dict or set(ref) - {'hero_id', 'hero_type', 'owner_id'}
                or not _uint(ref.get('hero_id'), positive=True)
                or type(ref.get('hero_type')) is not int or ref['hero_type'] not in (1, 2)
                or not _uint(ref.get('owner_id', 0), 0xffffffffffffffff)
                or ref.get('owner_id', 0) not in (0, player_id)):
            _fail('battle-team-invalid')
        trial = ref['hero_id'] if ref['hero_type'] == 2 else 0
        hero_id = TRIAL_STANDARD_TO_HERO.get(trial) if trial else ref['hero_id']
        row = by_id.get(hero_id)
        if (row is None or row['temp_id'] != trial or row['hp_ratio'] == 0 or hero_id in seen):
            _fail('battle-team-invalid')
        seen.add(hero_id)
        selected.append(deepcopy(row))
    return selected
