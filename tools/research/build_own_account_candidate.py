"""Build an independent typed H07 candidate from a recovered private snapshot.

Writes only into an already protected private directory. Does not launch or
activate a service, alter credentials, grant items, or replay captured headers.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.research.build_minimal_hall_candidate import load_assets, BUNDLE, TUPLE
from tools.research.current_config_tables import plain, read_constant_return


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(name, root):
    found = []
    for manifest_path in sorted(root.glob('current-assets-*/manifest.json')):
        manifest = json.loads(manifest_path.read_bytes())
        if manifest.get('source_sha256') != BUNDLE or manifest.get('lua_executed') is not False:
            continue
        for row in manifest['assets']:
            if row.get('found') and row.get('name') == name:
                path = manifest_path.parent / (name + '.bytes')
                if digest(path) != row['sha256']:
                    raise ValueError('configuration-hash-mismatch')
                found.append((row['sha256'], plain(read_constant_return(name, path.read_bytes()))))
    if not found or len({x[0] for x in found}) != 1:
        raise ValueError('configuration-missing-or-conflicting')
    return found[0][1]


def build(snapshot, *, snapshot_sha256, session_config_sha256, asset_root):
    after = snapshot['after_observed_updates']
    if (after['completeness'] != 'observed_updates_recovered' or after['unresolved']
            or after['pending_transactions']):
        raise ValueError('snapshot-updates-incomplete')
    records = [{key: deepcopy(record[key]) for key in ('command', 'message', 'values')}
               for record in snapshot['before_claim']['records']]
    records.append({key: deepcopy(snapshot['initial_marker'][key]) for key in ('command', 'message', 'values')})
    by_command = {record['command']: record['values'] for record in records}
    state = after['state']
    for command, field, bucket in ((17009, 'material_list', 'materials'),
                                   (15009, 'currency_list', 'currencies'),
                                   (53001, 'achievement_list', 'achievements')):
        # Keep the original ordering; replace by ID without adding rewards twice.
        indexed = {str(key): value for key, value in state[bucket].items()}
        by_command[command][field] = [deepcopy(indexed[str(item['id'])]) for item in by_command[command][field]]
    for command, bucket in ((11013, 'daily_sign'), (11015, 'weekly_sign'), (34023, 'monthly_card')):
        by_command[command].clear()
        by_command[command].update(deepcopy(state[bucket]))
    # A standalone local account has no official friends or chat participants.
    if 19029 in by_command:
        by_command[19029]['brief_friend_list'] = []

    tables, _ = load_assets(asset_root, version=4)
    heroes, skins = tables['HeroCfg.lua'], tables['SkinCfg.lua']
    scenes = table('HomeSceneSettingCfg.lua', asset_root)
    music = table('MusicRecordCfg.lua', asset_root)
    allowed_skins = {}
    current_skins = {}
    for hero in by_command[14009]['hero_info_list']:
        base = hero['hero_base_info']
        hero_id = base['id']
        if str(hero_id) not in heroes:
            raise ValueError('unknown-current-hero')
        skin_ids = {hero_id, *(skin['skin_id'] for skin in hero.get('unlocked_skin', []))}
        for skin_id in skin_ids:
            if skins.get(str(skin_id), {}).get('hero') != hero_id:
                raise ValueError('skin-hero-configuration-mismatch')
        for field in ('using_skin', 'battle_using_skin'):
            if base[field] not in skin_ids | {0}:
                raise ValueError('selected-skin-not-owned')
        allowed_skins[str(hero_id)] = sorted(skin_ids)
        current_skins[hero_id] = base['using_skin'] or hero_id
    profile = by_command[32009]
    allowed_scenes = {6000, 6100, profile['poster_background_id'],
                      *(item['id'] for item in profile.get('poster_background_list', []))}
    if any(str(scene_id) not in scenes for scene_id in allowed_scenes):
        raise ValueError('unknown-current-scene')
    allowed_bgm = {4, by_command[12029]['id'],
                   *(scenes[str(scene_id)]['default_music'] for scene_id in allowed_scenes
                     if scenes[str(scene_id)]['default_music'] != 0)}
    if any(str(music_id) not in music for music_id in allowed_bgm):
        raise ValueError('unknown-current-music')
    capture_hash = snapshot['source']['capture_sha256']
    content = {
        'format_version': 5, 'tuple': TUPLE, 'bundle_sha256': BUNDLE,
        'clock': {'timezone_offset_minutes': 480, 'daily_refresh_hour': 5},
        'starter': {'hero_id': profile['poster_girl'], 'skin_id': current_skins[profile['poster_girl']],
                    'scene_id': profile['poster_background_id']},
        'allowed_hero_skins': allowed_skins, 'allowed_scenes': sorted(allowed_scenes),
        'allowed_bgm': sorted(allowed_bgm), 'source_capture_sha256': capture_hash,
    }
    seed = {'format_version': 5, 'tuple': TUPLE, 'origin': 'own-account-capture',
            'session_config_sha256': session_config_sha256, 'capture_sha256': capture_hash,
            'snapshot_sha256': snapshot_sha256, 'records': records}
    plan = {'format_version': 5, 'tuple': TUPLE, 'plan_id': '531-own-account-hall-v1',
            'trigger': {'phase': 'initialization', 'command': 10200, 'message': 'p10_pb.cs_10200'},
            'items': [{'command': row['command'], 'message': row['message'],
                       'provider': 'clock' if row['command'] in (10503, 10201) else 'snapshot'} for row in records]}
    return content, seed, plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True, type=Path)
    parser.add_argument('--snapshot-sha256', required=True)
    parser.add_argument('--session-config', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    if digest(args.snapshot) != args.snapshot_sha256:
        raise ValueError('snapshot-hash-mismatch')
    if args.output_dir.exists() or not args.snapshot.parent.samefile(args.output_dir.parent):
        raise ValueError('new-private-sibling-directory-required')
    values = build(json.loads(args.snapshot.read_bytes()), snapshot_sha256=args.snapshot_sha256,
                   session_config_sha256=digest(args.session_config), asset_root=ROOT / 'qa/h07')
    args.output_dir.mkdir()
    names = ('h07-content-config-v5.json', 'local-hall-seed-v5.json', 'h07-login-plan-v5.json')
    for name, value in zip(names, values, strict=True):
        with (args.output_dir / name).open('x', encoding='ascii') as stream:
            json.dump(value, stream, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
            stream.write('\n')
    print(json.dumps({'candidate_written': True, 'notification_count': len(values[2]['items']),
                      'runtime_activated': False}))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(json.dumps({'candidate_written': False, 'error_type': type(error).__name__}), file=sys.stderr)
        raise SystemExit(1)
