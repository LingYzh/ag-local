"""Pure Tower reward bridge; qualification and UID allocation belong to callers."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_tower_data as data
from . import h08_item_grants as grants
from . import h08_item_grant_rules as rules
from .h07_hero_fragment_exchange import HERO_FRAGMENT_RULES

RULES_DOCUMENT = {
    'version': 1, 'catalog_sha256': data.DATA_SHA256,
    'item_rules_sha256': rules.RULES_SHA256,
    'hero_item': 1139, 'hero_stage': 4010060,
    'duplicate': {'fragment': 11139, 'num': 30},
    'duplicate_source': {'path': 'qa/upstream-20261109/v5_server/inventory_service.py',
        'sha256': '2d56f94aece0ec949bc076d8f7765aaffc827d47fb7ae7bf46f32480bb0fc4b5',
        'function': 'InventoryService._grant_single_hero; unlock_star>=300 gives30'},
    'first_hero': 'original first_hero_acquisition: true own/archive/default portrait',
    'instances': 'caller supplied exact equipment/servant UIDs via original grant engine',
    'economy': 'only exact stage rewards; no draw rebate/account EXP/stamina/randomness',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':')).encode('ascii')).hexdigest()


def _rewards(stage_id):
    row = data.get_stage(stage_id)
    if row is None:
        raise ValueError('tower-grant-stage-invalid')
    return row['rewards']


def instance_counts(stage_id):
    rows = [r for r in _rewards(stage_id) if r['id'] != 1139]
    return {'equipment': grants.equipment_reward_count(rows),
            'servant': grants.servant_reward_count(rows)}


def grant_stage(own, values, stage_id, timestamp, *, equipment_uids=(), servant_uids=()):
    """Return detached original grants for one catalog stage, without storage."""
    rewards = _rewards(stage_id)
    # Validate the original timestamp/owner/instance inputs, including zero counts.
    if type(own) is not dict or type(values) is not dict:
        raise ValueError('tower-grant-state-invalid')
    candidate, providers = deepcopy(own), deepcopy(values)
    notes, updates = [], {}
    actual, presentation = [], []
    for row in rewards:
        if row['id'] != 1139:
            actual.append(deepcopy(row))
            presentation.append(deepcopy(row))
            continue
        if stage_id != 4010060 or row != {'id': 1139, 'num': 1}:
            raise ValueError('tower-grant-hero-catalog-drift')
        heroes = candidate.get('hero_info_list')
        if type(heroes) is not list:
            raise ValueError('tower-grant-hero-state-invalid')
        matches = [r for r in heroes if type(r) is dict
            and type(r.get('hero_base_info')) is dict and r['hero_base_info'].get('id') == 1139]
        if len(matches) > 1 or matches and (type(matches[0].get('unlock')) is not int or matches[0]['unlock'] not in (0, 1)):
            raise ValueError('tower-grant-hero-state-invalid')
        if matches and matches[0]['unlock'] == 1:
            if HERO_FRAGMENT_RULES[1139][2] != 11139:
                raise ValueError('tower-grant-fragment-catalog-drift')
            actual.append({'id': 11139, 'num': 30})
            presentation.append({'id': 11139, 'num': 30})
        else:
            from .h08_hero_choice import first_hero_acquisition
            acquired = first_hero_acquisition(candidate, providers, 1139, timestamp)
            candidate = acquired.own
            providers.update(acquired.provider_updates)
            updates.update(acquired.provider_updates)
            notes.extend(acquired.notifications)
            hero = next(r for r in candidate['hero_info_list'] if r['hero_base_info']['id'] == 1139)
            notes.extend([(14007, 'p14_pb.sc_14007', {'hero': deepcopy(hero)}),
                (17023, 'p17_pb.sc_17023', {'normal_items': [{'id': 1139, 'num': 1}]})])
            presentation.append(deepcopy(row))
    granted = grants.grant_rewards(candidate, providers, actual, timestamp,
        equipment_uids=equipment_uids, servant_uids=servant_uids)
    updates.update(granted.provider_updates)
    return {'own': granted.own, 'provider_updates': updates,
        'wallet_rewards': granted.wallet_rewards, 'wallet_sources': granted.wallet_sources,
        'notifications': [*notes, *granted.notifications],
        'configured_rewards': deepcopy(rewards),
        'reward_list': presentation}
