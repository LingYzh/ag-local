"""Generate the GM stackable-mail allowlist from frozen client bytecode.

This reads literal configuration only; it never executes Lua or reads saves.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.research.current_config_tables import plain, read_constant_return

SOURCES = {
    'ItemCfg.lua': ('qa/h07/current-assets-20261016-d/ItemCfg.lua.bytes', 'dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09'),
    'ItemConst.lua': ('qa/h07/current-affection-gift-callsite-20261018-a/ItemConst.lua.bytes', '449c5aab363719bcca904d5495e74657825aad29ee1d8a77ffb7ed242cf05240'),
    'ItemAction.lua': ('qa/h07/current-affection-gift-callsite-20261018-a/ItemAction.lua.bytes', '7118f99de45e513b7e8039511b13320508697fa48d39d33caa340e961ce815d5'),
    'MaterialData.lua': ('qa/h07/current-assets-20261017-s-item-setters/MaterialData.lua.bytes', 'b10467ac22af68e80a359693be5d7a1b8953ce4760ccdc838bfb283e432e58c3'),
    'CurrencyAction.lua': ('qa/h07/current-stamina-contract-20261020-a/CurrencyAction.lua.bytes', '9a9ba02dde2a52f750b04e36b7587fe51980355c9e2361fe1c7c67ca80edf9fe'),
    'CurrencyData.lua': ('qa/h07/current-stamina-contract-20261020-a/CurrencyData.lua.bytes', '8f184a2807af04907d7b122770b591141ff05ef4c612a35f0082e02d191364cb'),
}
CATEGORIES = {
    'currency': '\u8d27\u5e01', 'ticket': '\u7968\u5238',
    'growth_material': '\u517b\u6210\u6750\u6599',
    'equipment_material': '\u523b\u5370\u6750\u6599',
    'module_material': '\u540c\u8c03\u6750\u6599',
    'consumable': '\u6d88\u8017\u9053\u5177',
    'affection_gift': '\u4ea4\u5fc3\u793c\u7269',
    'memento': '\u7eaa\u5ff5\u7269', 'event_material': '\u6d3b\u52a8\u6750\u6599',
    'gift_pack': '\u672a\u5f00\u5c01\u793c\u5305',
}
# These are progression/provider-owned counters, not independent wallet assets.
DERIVED_CURRENCIES = frozenset({4, 8, 9, 12, 13, 14, 22, 23, 34, 35, 40, 46, 53, 61, 76, 77, 80})
NAME_OVERRIDES = {30: '\u79fb\u8f6c\u4e4b\u82b1\uff08iOS\uff09',
                  31: '\u79fb\u8f6c\u4e4b\u82b1\uff08\u975eiOS\uff09',
                  32: '\u79fb\u8f6c\u4e4b\u82b1\uff08\u514d\u8d39\uff09'}


def exclusion(item):
    typ, sub, item_id = item['type'], item['sub_type'], item['id']
    if typ not in (1, 4, 5, 6, 10):
        return 'owned-instance-or-separate-asset-provider'
    if item.get('time'):
        return 'expiry-rule-requires-time-valid'
    if typ == 1 and sub in (1701, 1702):
        return 'expiring-ticket-instance-or-template'
    if typ == 1 and item_id in DERIVED_CURRENCIES:
        return 'derived-progression-or-shared-provider-counter'
    if typ == 4 and sub in (403, 404):
        return 'expiring-consumable-instance-or-template'
    if typ == 5 and sub == 513:
        return 'random-box-requires-instance-rand-item-state'
    if typ == 5 and sub == 517:
        return 'immediate-use-hero-selection'
    if typ == 6 and item_id == 40310:
        return 'display-only-placeholder'
    if typ == 6 and sub in (628, 629):
        return 'parameter-template-or-scene-unlock-asset'
    return None


def category(item):
    typ, sub, item_id = item['type'], item['sub_type'], item['id']
    if typ == 1:
        return 'ticket' if sub == 1401 or item_id in (6, 24, 57) else 'currency'
    if typ == 5:
        return 'gift_pack'
    if typ == 10:
        return 'affection_gift'
    if typ == 4:
        return 'memento' if sub in (405, 406, 408) else 'consumable'
    if sub == 617:
        return 'module_material'
    if sub == 625:
        return 'memento'
    if sub == 0 or sub == 624:
        return 'event_material'
    if sub in (606, 607, 608, 610, 615, 623):
        return 'equipment_material'
    return 'growth_material'


def build():
    source_hashes = {}
    for name, (path, expected) in SOURCES.items():
        digest = sha256((ROOT / path).read_bytes()).hexdigest()
        if expected is not None and digest != expected:
            raise ValueError('frozen-source-hash-mismatch: ' + name)
        source_hashes[name] = digest
    cfg = plain(read_constant_return('ItemCfg.lua', (ROOT / SOURCES['ItemCfg.lua'][0]).read_bytes()))
    items = [value for key, value in cfg.items()
             if key.isdigit() and type(value) is dict and 'type' in value]
    rows, excluded = [], []
    for item in sorted(items, key=lambda row: row['id']):
        reason = exclusion(item)
        if reason:
            excluded.append({'id': item['id'], 'name': item['name'], 'type': item['type'],
                             'sub_type': item['sub_type'], 'reason': reason})
            continue
        key = category(item)
        rows.append({'id': item['id'], 'name': NAME_OVERRIDES.get(item['id'], item['name']),
                     'category': key, 'category_name': CATEGORIES[key],
                     'type': item['type'], 'sub_type': item['sub_type'],
                     'provider': 15009 if item['type'] == 1 else 17009})
    document = {'format': 1, 'source_hashes': source_hashes, 'categories': CATEGORIES,
                'grant_policy': 'non-expiring normal_items stacks only; unopened boxes are not used or expanded',
                'excluded_derived_currency_ids': sorted(DERIVED_CURRENCIES), 'items': rows}
    canonical = json.dumps(document, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    digest = sha256(canonical.encode('ascii')).hexdigest()
    module = ('"""Generated frozen GM mail stacks. Rebuild with tools/research/build_gm_mail_catalog.py."""\n'
              'from __future__ import annotations\n\nimport json\n\n'
              'CATALOG_SHA256 = ' + repr(digest) + '\n'
              'CATALOG_DOCUMENT = json.loads(r\'\'\'' + canonical + '\'\'\')\n'
              'ITEM_CONFIG_SHA256 = CATALOG_DOCUMENT["source_hashes"]["ItemCfg.lua"]\n'
              'ITEM_ROWS = tuple(CATALOG_DOCUMENT["items"])\n'
              'PROVIDER_BY_ITEM = {row["id"]: row["provider"] for row in ITEM_ROWS}\n'
              'ITEM_NAMES = {row["id"]: row["name"] for row in ITEM_ROWS}\n'
              'DISPLAY_ITEMS = tuple({key: row[key] for key in ("id", "name", "category", "category_name")} for row in ITEM_ROWS)\n')
    audit = {'format': 1, 'catalog_sha256': digest, 'source_hashes': source_hashes,
             'total_items': len(items), 'accepted_count': len(rows),
             'accepted_by_category': dict(Counter(r['category'] for r in rows)),
             'accepted_by_type': dict(Counter(r['type'] for r in rows)),
             'excluded_by_reason': dict(Counter(r['reason'] for r in excluded)), 'excluded': excluded}
    return module, audit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    module, audit = build()
    destination = ROOT / 'v5_server/business/h08_mail_catalog.py'
    if args.check:
        if destination.read_text(encoding='utf-8') != module:
            raise SystemExit('generated-catalog-mismatch')
    else:
        destination.write_text(module, encoding='utf-8', newline='\n')
        target = ROOT / 'qa/h08-mail-catalog-20261025/catalog-audit.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in audit.items() if key != 'excluded'}, ensure_ascii=True))


if __name__ == '__main__':
    main()
