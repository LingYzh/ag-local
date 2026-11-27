"""Select Osiris' independent repeated60201 seed without replacing Ash's view."""
from copy import deepcopy
from hashlib import sha256
import json

from . import h09_osiris_data as data

ACTIVITY_ID = data.CONTRACT['activity_id']
SEED_KEY = -71
RULES_DOCUMENT = {
    'version': 1,
    'activity_id': ACTIVITY_ID,
    'seed_key': SEED_KEY,
    'data_sha256': data.DATA_SHA256,
    'provider': 60201,
    'selection': 'only activity323801; missing stays None; duplicate own rows rejected',
    'shape': {'required': ['activity_id', 'point'], 'repeated_default': {'reward_list': []}},
    'stage_provider': 'present68171 may omit empty repeated pass_stages/pass_chapters; fill only these known defaults, keep absent provider None',
    'point': 'strict uint32, at most18; the reducer checks against unique normal clears',
    'rewards': 'unique known18 reward IDs; canonical ascending copy',
    'isolation': 'do not read, merge, mutate, or overwrite any other activity60201',
    'scope': 'finite authenticated seed records only; no history, clocks, SQL, or grants',
}
RULES_SHA256 = sha256(json.dumps(RULES_DOCUMENT, sort_keys=True,
    separators=(',', ':'), ensure_ascii=True).encode('ascii')).hexdigest()


def validate_provider(provider):
    if provider is None:
        return None
    if (type(provider) is not dict
            or not {'activity_id', 'point'} <= set(provider)
            or not set(provider) <= {'activity_id', 'point', 'reward_list'}
            or type(provider['activity_id']) is not int
            or provider['activity_id'] != ACTIVITY_ID
            or type(provider['point']) is not int or not 0 <= provider['point'] <= 18
            or type(provider.get('reward_list', [])) is not list
            or len(provider.get('reward_list', [])) > len(data.POINT_REWARDS)):
        raise ValueError('osiris-seed-point-provider-invalid')
    rewards = provider.get('reward_list', [])
    if (any(type(ident) is not int or ident not in data.POINT_REWARDS for ident in rewards)
            or len(set(rewards)) != len(rewards)):
        raise ValueError('osiris-seed-point-rewards-invalid')
    return {'activity_id': ACTIVITY_ID, 'point': provider['point'],
            'reward_list': sorted(rewards)}


def normalize_stage_provider(provider):
    if provider is None:
        return None
    if (type(provider) is not dict
            or not set(provider) <= {'pass_stages', 'pass_chapters'}
            or type(provider.get('pass_stages', [])) is not list
            or type(provider.get('pass_chapters', [])) is not list):
        raise ValueError('osiris-seed-stage-provider-invalid')
    return {'pass_stages': deepcopy(provider.get('pass_stages', [])),
            'pass_chapters': deepcopy(provider.get('pass_chapters', []))}


def select_seed_provider(records):
    if type(records) is not list:
        raise ValueError('osiris-seed-records-invalid')
    selected = None
    for record in records:
        if (type(record) is not dict or type(record.get('command')) is not int
                or record['command'] != 60201):
            continue
        provider = record.get('values')
        if type(provider) is not dict:
            raise ValueError('osiris-seed-point-provider-invalid')
        if provider.get('activity_id') != ACTIVITY_ID:
            continue
        if selected is not None:
            raise ValueError('osiris-seed-point-provider-duplicate')
        selected = validate_provider(provider)
    return selected


def metadata(records):
    return {'version': 1, 'point_provider': select_seed_provider(records)}


def read_metadata(values):
    if type(values) is not dict:
        raise ValueError('osiris-seed-values-invalid')
    document = values.get(SEED_KEY)
    if (type(document) is not dict or set(document) != {'version', 'point_provider'}
            or type(document['version']) is not int or document['version'] != 1):
        raise ValueError('osiris-seed-metadata-invalid')
    return deepcopy(validate_provider(document['point_provider']))
