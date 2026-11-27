"""Read the current client inventory through a read-only SQLite snapshot."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.deploy.save_archive import parse,pinned,require


def inventory_rows(providers):
    from v5_server.business.h08_mail_catalog import ITEM_NAMES,DISPLAY_ITEMS
    from tools.deploy.save_inventory_catalog import HERO_NAMES,ITEM_NAMES as PUBLIC_ITEM_NAMES
    from v5_server.business.h08_item_grant_rules import ITEM_RULES
    from v5_server.business.h07_archive_texts import ARCHIVE_HERO_IDS
    from v5_server.business.h07_character_growth import _weapon_level
    categories={row['id']:row['category_name'] for row in DISPLAY_ITEMS}
    items=[]
    def add(item_id,num,category,*,expires=0,key=None,name=None):
        require(type(item_id) is int and item_id>0 and type(num) is int and 0<=num<=2**53-1,'inventory-value-invalid')
        if not num:return
        expiry=(datetime.fromtimestamp(expires,timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M') if expires else None)
        items.append({'key':key or f'{category}:{item_id}:{expires}','id':item_id,
            'name':name or PUBLIC_ITEM_NAMES.get(item_id,ITEM_NAMES.get(item_id,f'物品 {item_id}')),'quantity':num,
            'category':categories.get(item_id,category),'expiresLabel':expiry})
    for command,field,category in ((15009,'currency_list','货币'),(17009,'material_list','材料')):
        for row in providers.get(command,{}).get(field,[]):
            if ITEM_RULES.get(row['id'],{}).get('type')!=3:
                add(row['id'],row['num'],category,expires=row.get('time_valid',0))
    for command,field,item_field,category in ((13009,'equip_list','prefab_id','刻印'),(46011,'servant_list','id','钥从')):
        totals=Counter(row[item_field] for row in providers.get(command,{}).get(field,[]))
        for item_id,num in sorted(totals.items()):add(item_id,num,category)
    own=providers.get(14009,{})
    fragment_ids={rule['hero_id']:item_id for item_id,rule in ITEM_RULES.items() if rule.get('type')==3 and 'hero_id' in rule}
    for row in own.get('piece_list',[]):
        item_id=fragment_ids.get(row['id'])
        if item_id:add(item_id,row['num'],'角色碎片')
    for row in providers.get(58001,{}).get('furnitures',[]):
        add(row['furniture_id'],row['num']-row.get('give_num',0),'家具')
    archive_by_hero={hero:archive for archive,heroes in ARCHIVE_HERO_IDS.items() for hero in heroes}
    archives={row['archive_id']:row for row in own.get('archives',[])}
    heroes=[]
    for row in own.get('hero_info_list',[]):
        base=row['hero_base_info']
        if base.get('star',0)<=0:continue
        hero_id=base['id'];star=base['star']
        heroes.append({'id':hero_id,'name':HERO_NAMES.get(hero_id,f'角色 {hero_id}'),
            'level':base['level'],'rarity':f'{star//100}★' if star%100==0 else str(star),
            'favor':archives.get(archive_by_hero.get(hero_id),{}).get('exp',0),
            'weaponLevel':_weapon_level(base['weapon']['exp'])})
    # A namespace-qualified key preserves equal numeric IDs belonging to
    # different providers. Exact wire identities remain separate by expiry.
    require(len({row['key'] for row in items})==len(items),'inventory-duplicate-identity')
    return sorted(items,key=lambda row:(row['category'],row['id'],row['key'])),sorted(heroes,key=lambda row:row['id'])


def read_inventory(profile_path,profile_sha):
    from v5_server.business.h07_initialization import load_initialization_plan
    profile=parse(pinned({'path':str(profile_path),'sha256':profile_sha}))
    require(profile.get('format_version')==4 and profile.get('store_kind')=='sqlite-events-v1','sqlite-profile-required')
    approved=parse(pinned(profile['approved_manifest']))
    artifacts=approved['artifacts']
    deployment=parse(pinned(profile['deployment_instance']))
    config_raw=pinned(artifacts['settings_store_config']);config=parse(config_raw)
    binding={key:artifacts[role]['sha256'] for key,role in (
        ('session_config_sha256','local_session_config'),('seed_sha256','seed'),('content_config_sha256','content_config'))}
    require(config.get('path')==profile['store_path'] and config.get('binding')==binding
            and config.get('save_id')==deployment['installation_id'],'binding-invalid')
    plan=load_initialization_plan(pinned(artifacts['schema'],limit=32*1024*1024),pinned(artifacts['content_config']),
        pinned(artifacts['seed']),pinned(artifacts['login_plan']),session_config_sha256=binding['session_config_sha256'])
    try:
        for role,method in (('navigation_catalog',plan.configure_navigation),('progression_catalog',plan.configure_progression)):
            method(pinned(artifacts[role]),artifacts[role]['sha256'])
        plan.configure_settings(config_raw,readonly=True)
        backend=plan._settings_store.backend
        require(backend.readonly,'inventory-readonly-required')
        backend._conn.execute('BEGIN')
        try:
            backend._ensure()
            plan._sqlite_runtime.reload()
            plan._sqlite_runtime.discard_candidates()
            now=int(time.time())
            values=plan._provider_values(now)
            providers={}
            # Initialization can contain several wire chunks per provider.
            # Inventory uses every chunk rather than silently keeping the last.
            for (command,_provider,_message),value in zip(plan._items,values,strict=True):
                if command not in providers:providers[command]=value
                elif command in (15009,17009,13009,46011):
                    field={15009:'currency_list',17009:'material_list',13009:'equip_list',46011:'servant_list'}[command]
                    providers[command][field].extend(value.get(field,[]))
            items,heroes=inventory_rows(providers)
            draw=plan._sqlite_runtime.role_state['gear_projectors'].get(16015)
            pending=getattr(draw,'_draw_pending',None) if draw is not None else None
            result={'saveId':config['save_id'],'revision':backend.revision,'commitId':backend.commit_id,
                'items':items,'heroes':heroes,'pendingDrawRecovery':pending is not None,
                'pendingDrawPool':pending.get('pool') if pending else None,
                'pendingDrawCount':pending.get('count') if pending else None,
                'readAt':datetime.now(timezone.utc).isoformat()}
            backend._ensure()
            return result
        finally:backend._conn.execute('ROLLBACK')
    finally:plan.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',required=True);parser.add_argument('--profile-sha',required=True)
    args=parser.parse_args()
    try:print(json.dumps(read_inventory(args.profile,args.profile_sha),ensure_ascii=True,separators=(',',':')))
    except Exception:
        print(json.dumps({'error':'save-inventory-unavailable'}),file=sys.stderr)
        raise SystemExit(1)
