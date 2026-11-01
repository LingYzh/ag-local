"""Read-only replay of the frozen 307/321 seizure map and FlowCanvas proof.

This is a pinned case study, not a generic FlowCanvas importer.
See docs/refactor/client-resource-research-method.md for reuse boundaries.
"""
import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

import UnityPy
import UnityPy.config
UnityPy.config.FALLBACK_UNITY_VERSION = '2022.3.62f3c1 (1623fc0bbb97)'

CLIENT_ROOT = Path(r'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Windows')
INDEX_PATH = CLIENT_ROOT / 'AssetHash_Info.bytes'
OUT_ROOT = Path(__file__).resolve().parent
EXPECTED_INDEX_SHA256 = '35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda'
TARGETS = {
    'combattle/map/seize.ys': '9851b701ba60193e2570d6c476d068a5',
    'combattle/flowscript/battleflow.ys': 'e75529313b6d5861613ed56cf992ea6c',
    'combattle/flowscript/matrix.ys': '297f958117aaf863c596a5ead6be0991',
}
INTERESTING_ENTITY_IDS = {0, 10, 19, 20, 21, 22, 23, 24, 25, 27, 34, 35, 36}
FIELD_KEYS = {
    'TRIGGER_ID', 'TRIGGER_ACTIVE_TIMES', 'TRIGGER_ENABLE', 'TRIGGER_DISABLE',
    'EnemyCount', '\u9608\u503c', '\u89e6\u53d11ID', '\u89e6\u53d12ID',
    '\u89e6\u53d13ID', '\u6ce2\u6570\u91cf', '\u8bbe\u7f6e\u6218\u6597\u6570\u636e',
    '\u6fc0\u6d3b\u8fc7', '\u65f6\u95f4(\u6beb\u79d2)', '\u8bb0\u5f55TipsID\uff08\u4e0a\u4e00\u4e2a',
}

class TokenReader:
    """Read the scalar/array/map subset used by this FlowCanvas binary stream."""
    def __init__(self, data):
        self.data = data
        self.pos = 0
    def take(self, count):
        if count < 0 or self.pos + count > len(self.data):
            raise ValueError('truncated flow binary at offset %d' % self.pos)
        result = self.data[self.pos:self.pos + count]
        self.pos += count
        return result
    def integer(self, count, signed=False):
        return int.from_bytes(self.take(count), 'big', signed=signed)
    def value(self, depth=0):
        if depth > 80:
            raise ValueError('flow binary nesting limit')
        token = self.integer(1)
        if token <= 0x7f:
            return token
        if token >= 0xe0:
            return token - 256
        if 0xa0 <= token <= 0xbf:
            return self.take(token & 31).decode('utf-8', 'replace')
        if 0x90 <= token <= 0x9f:
            return [self.value(depth + 1) for _ in range(token & 15)]
        if 0x80 <= token <= 0x8f:
            return {self.value(depth + 1): self.value(depth + 1) for _ in range(token & 15)}
        if token == 0xc0: return None
        if token == 0xc2: return False
        if token == 0xc3: return True
        if token == 0xca: return struct.unpack('>f', self.take(4))[0]
        if token == 0xcb: return struct.unpack('>d', self.take(8))[0]
        if token == 0xcc: return self.integer(1)
        if token == 0xcd: return self.integer(2)
        if token == 0xce: return self.integer(4)
        if token == 0xcf: return self.integer(8)
        if token == 0xd0: return self.integer(1, True)
        if token == 0xd1: return self.integer(2, True)
        if token == 0xd2: return self.integer(4, True)
        if token == 0xd3: return self.integer(8, True)
        if token == 0xc4: return self.take(self.integer(1))
        if token == 0xc5: return self.take(self.integer(2))
        if token == 0xc6: return self.take(self.integer(4))
        if token == 0xd9: return self.take(self.integer(1)).decode('utf-8', 'replace')
        if token == 0xda: return self.take(self.integer(2)).decode('utf-8', 'replace')
        if token == 0xdb: return self.take(self.integer(4)).decode('utf-8', 'replace')
        if token == 0xdc: return [self.value(depth + 1) for _ in range(self.integer(2))]
        if token == 0xdd: return [self.value(depth + 1) for _ in range(self.integer(4))]
        if token == 0xde: return {self.value(depth + 1): self.value(depth + 1) for _ in range(self.integer(2))}
        if token == 0xdf: return {self.value(depth + 1): self.value(depth + 1) for _ in range(self.integer(4))}
        raise ValueError('unsupported FlowCanvas token 0x%02x at %d' % (token, self.pos - 1))

def read_token_stream(data):
    reader = TokenReader(data)
    values = []
    while reader.pos < len(data):
        values.append(reader.value())
        if len(values) > 100000:
            raise ValueError('flow token count limit')
    if reader.pos != len(data):
        raise ValueError('flow binary was not consumed exactly')
    return values

def locate_edge_block(values):
    candidates = []
    for index, count in enumerate(values):
        if type(count) is not int or count < 0:
            continue
        remaining = len(values) - index - 1
        has_trailer = remaining == count * 6 + 1 and values[-1] is None
        if remaining != count * 6 and not has_trailer:
            continue
        start = index + 1
        records = [values[pos:pos + 6] for pos in range(start, start + count * 6, 6)]
        if all(len(row) == 6 and type(row[0]) is int and type(row[3]) is bool
               and isinstance(row[4], str) and isinstance(row[5], str) for row in records):
            candidates.append((index, count))
    if len(candidates) != 1:
        raise ValueError('expected unique FlowCanvas edge section, got %r' % candidates)
    return candidates[0]

def node_starts(values, end):
    found = []
    for index in range(8, end - 3):
        pos = values[index]
        if (isinstance(pos, list) and len(pos) == 2 and all(type(x) is float for x in pos)
                and (values[index + 1] is None or isinstance(values[index + 1], str))
                and isinstance(values[index + 2], str) and type(values[index + 3]) is bool):
            found.append(index)
    return found

def safe_map_value(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list) and all(isinstance(x, (str, int, float, bool)) or x is None for x in value) and len(value) <= 32:
        return value
    if isinstance(value, dict):
        return {'type': 'dict', 'keys': sorted(str(key) for key in value)[:32]}
    return {'type': type(value).__name__}

def graph_record(bundle_label, obj):
    tree = obj.read_typetree()
    graph = json.loads(tree['_serializedGraph'])
    values = read_token_stream(bytes(tree.get('_serializedBinGraph') or []))
    edge_index, edge_count = locate_edge_block(values)
    nodes = graph.get('nodes', [])
    starts = node_starts(values, edge_index)
    if len(nodes) != values[6] or len(starts) != len(nodes):
        raise ValueError('%s: binary/JSON node mismatch' % tree.get('m_Name'))
    node_records = []
    for ordinal, node in enumerate(nodes):
        first = starts[ordinal]
        last = starts[ordinal + 1] if ordinal + 1 < len(starts) else edge_index
        extras = {key: safe_map_value(value) for key, value in node.items()
                  if key in ('nodeName', 'value', '_tag')}
        node_records.append({
            'ordinal': ordinal,
            'node_id': node.get('$id'),
            'type': node.get('$type'),
            'caption': values[first + 2],
            'inputs': node.get('_inputPortValues', {}),
            'extras': extras,
            'serialized_payload': values[first + 4:last],
        })
    edges = []
    cursor = edge_index + 1
    for _ in range(edge_count):
        code, source_ordinal, target_ordinal, flag, source_port, target_port = values[cursor:cursor + 6]
        cursor += 6
        def endpoint(ordinal):
            if type(ordinal) is not int or not 0 <= ordinal < len(nodes):
                return {'ordinal': ordinal, 'node_id': None, 'type': None}
            item = nodes[ordinal]
            return {'ordinal': ordinal, 'node_id': item.get('$id'), 'type': item.get('$type')}
        edges.append({'connection_code': code, 'from': endpoint(source_ordinal),
                      'to': endpoint(target_ordinal), 'flag': flag,
                      'from_port': source_port, 'to_port': target_port})
    return {'name': tree.get('m_Name'), 'bundle': bundle_label, 'path_id': int(obj.path_id),
            'version': graph.get('version'), 'node_count': len(nodes),
            'edge_count': edge_count, 'node_records': node_records, 'edges': edges}

def index_rows():
    raw = INDEX_PATH.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != EXPECTED_INDEX_SHA256 or len(raw) != 7341633:
        raise ValueError('current 321 index fingerprint mismatch')
    doc = json.loads(raw)
    if doc.get('buildCode') != 321 or len(doc.get('assetHashList', [])) != 65494:
        raise ValueError('unexpected asset index build/row count')
    parsed = {}
    for row in doc['assetHashList']:
        parts = row.split('|')
        if len(parts) != 3:
            continue
        logical, asset_hash, size = parts
        if logical in TARGETS:
            parsed[logical] = {'logical_path': logical, 'hash': asset_hash, 'size': int(size)}
    for logical, asset_hash in TARGETS.items():
        if logical not in parsed or parsed[logical]['hash'] != asset_hash:
            raise ValueError('missing or changed current-index address: ' + logical)
    return {'path': str(INDEX_PATH), 'sha256': digest, 'bytes': len(raw),
            'build_code': doc['buildCode'], 'row_count': len(doc['assetHashList']),
            'target_rows': [parsed[key] for key in TARGETS]}

def load_bundle(logical, row):
    asset_hash = row['hash']
    path = CLIENT_ROOT / asset_hash[0] / asset_hash[1] / (asset_hash + '.ys')
    raw = path.read_bytes()
    if len(raw) != row['size']:
        raise ValueError('catalog/bundle size mismatch for ' + logical)
    offset = raw.find(b'UnityFS', 0, 64)
    if offset < 0 or any(raw[:offset]):
        raise ValueError('unsupported bundle prefix for ' + logical)
    env = UnityPy.load(raw[offset:])
    return path, raw, offset, env

def map_vars(entry):
    blackboard = entry.get('blackboard')
    if isinstance(blackboard, str):
        try:
            blackboard = json.loads(blackboard)
        except Exception:
            blackboard = {}
    variables = blackboard.get('_variables', {}) if isinstance(blackboard, dict) else {}
    result = {}
    if isinstance(variables, dict):
        for key, item in variables.items():
            name = item.get('_name', key) if isinstance(item, dict) else key
            value = item.get('_value') if isinstance(item, dict) else item
            result[str(name)] = value
    return result

def extract_map(map_bundle, map_path, map_raw, offset):
    target_path = 'Assets/ComBattle/ABResources/Map/Seize/3070120_Trigger.asset'
    if target_path not in map_bundle.container:
        raise ValueError('target map container missing')
    container_value = map_bundle.container[target_path]
    obj = container_value[0] if isinstance(container_value, tuple) else container_value
    tree = obj.read_typetree()
    entities = []
    all_entries = tree.get('entityDatas', [])
    names_by_id = {entry.get('id'): entry.get('name') for entry in all_entries}
    for entry in all_entries:
        entity_id = entry.get('id')
        if entity_id not in INTERESTING_ENTITY_IDS:
            continue
        variables = map_vars(entry)
        fields = {key: safe_map_value(value) for key, value in variables.items() if key in FIELD_KEYS}
        trigger_enable = fields.get('TRIGGER_ENABLE', [])
        target_ids = trigger_enable if isinstance(trigger_enable, list) else []
        entities.append({'id': entity_id, 'name': entry.get('name'), 'prefab': entry.get('prefab'),
                         'fields': fields, 'flow_scripts': entry.get('flowScript', []),
                         'enable_target_ids': target_ids,
                         'enable_targets': [{'id': target_id, 'name': names_by_id.get(target_id)} for target_id in target_ids]})
    blackboard_path = 'Assets/ComBattle/ABResources/Map/Seize/3070120_Trigger_mapBlackboard.bytes'
    if blackboard_path not in map_bundle.container:
        raise ValueError('target map blackboard container missing')
    blackboard_ref = map_bundle.container[blackboard_path]
    blackboard_obj = blackboard_ref[0] if isinstance(blackboard_ref, tuple) else blackboard_ref
    return {'bundle_path': str(map_path), 'bundle_sha256': hashlib.sha256(map_raw).hexdigest(),
            'bundle_bytes': len(map_raw), 'unityfs_prefix_bytes': offset,
            'map_object_path': target_path, 'map_path_id': int(obj.path_id),
            'map_blackboard_path': blackboard_path, 'map_blackboard_type': blackboard_obj.type.name,
            'map_blackboard_path_id': int(blackboard_obj.path_id),
            'entity_data_count': len(tree.get('entityDatas', [])), 'selected_entities': entities}

def extract_same_bundle_seize_maps(map_bundle):
    prefix = 'Assets/ComBattle/ABResources/Map/Seize/'
    paths = sorted(path for path in map_bundle.container
                   if path.startswith(prefix) and path.endswith('_Trigger.asset'))
    if len(paths) != 26:
        raise ValueError('unexpected same-bundle seizure map count: %d' % len(paths))
    maps = []
    for path in paths:
        ref = map_bundle.container[path]
        obj = ref[0] if isinstance(ref, tuple) else ref
        tree = obj.read_typetree()
        hits = []
        for entry in tree.get('entityDatas', []):
            for script in entry.get('flowScript', []):
                if not isinstance(script, dict):
                    continue
                script_path = script.get('scriptPath')
                if script_path == 'FlowScript/Matrix/SeizureStage.asset':
                    hits.append({'entity_id': entry.get('id'), 'entity_name': entry.get('name'),
                                 'script_path': script_path, 'enable_raw': script.get('enable')})
        maps.append({'map_asset': path.rsplit('/', 1)[-1],
                     'path_id': int(obj.path_id), 'entity_count': len(tree.get('entityDatas', [])),
                     'seizure_stage_triggers': hits})
    return {'scope': 'only _Trigger.asset entries in the already-loaded combattle/map/seize.ys bundle',
            'scanned_map_count': len(maps),
            'maps_with_shared_seizure_stage_script': sum(bool(m['seizure_stage_triggers']) for m in maps),
            'all_maps_reference_same_script_path': all(
                len(m['seizure_stage_triggers']) == 1 and
                m['seizure_stage_triggers'][0]['script_path'] == 'FlowScript/Matrix/SeizureStage.asset'
                for m in maps),
            'maps': maps}

def main():
    global CLIENT_ROOT, INDEX_PATH, OUT_ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client-root', type=Path, required=True,
                        help='Frozen StreamingAssets/Windows directory (read only)')
    parser.add_argument('--output', type=Path, required=True,
                        help='New output directory below repository qa/')
    args = parser.parse_args()
    CLIENT_ROOT = args.client_root.resolve(strict=True)
    INDEX_PATH = CLIENT_ROOT / 'AssetHash_Info.bytes'
    output = args.output.absolute()
    for path in (output, *output.parents):
        if path.is_symlink() or (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400):
            raise ValueError('reparse output path')
    OUT_ROOT = output.resolve()
    qa = Path(__file__).resolve().parents[2] / 'qa'
    if qa not in OUT_ROOT.parents or OUT_ROOT.exists():
        raise ValueError('output must be a new directory below repository qa/')
    OUT_ROOT.mkdir(parents=True, exist_ok=False)
    index_info = index_rows()
    map_path, map_raw, map_offset, map_bundle = load_bundle('combattle/map/seize.ys', index_info['target_rows'][0])
    map_info = extract_map(map_bundle, map_path, map_raw, map_offset)
    same_bundle_maps = extract_same_bundle_seize_maps(map_bundle)
    flow_by_bundle = {
        'battleflow': index_info['target_rows'][1],
        'matrix': index_info['target_rows'][2],
    }
    flow_reports = []
    for bundle_label, row in flow_by_bundle.items():
        logical = row['logical_path']
        path, raw, offset, env = load_bundle(logical, row)
        source = {'logical_path': logical, 'bundle_path': str(path), 'hash': row['hash'],
                  'catalog_size': row['size'], 'bundle_sha256': hashlib.sha256(raw).hexdigest(),
                  'bundle_bytes': len(raw), 'unityfs_prefix_bytes': offset}
        wanted = {'SeizeSet', 'SeizeSetRender', 'SeizeGet', 'SeizeGetRender', 'SeizureStage'}
        for obj in env.objects:
            if obj.type.name != 'MonoBehaviour':
                continue
            try:
                name = obj.read_typetree().get('m_Name')
            except Exception:
                continue
            if name not in wanted:
                continue
            container_paths = []
            for container_path, container_ref in env.container.items():
                container_obj = container_ref[0] if isinstance(container_ref, tuple) else container_ref
                if container_obj.path_id == obj.path_id:
                    container_paths.append(container_path)
            flow_reports.append({'source': source, 'container_paths': sorted(container_paths),
                                 'graph': graph_record(bundle_label, obj)})
    required = {'SeizeSet', 'SeizeSetRender', 'SeizeGet', 'SeizeGetRender', 'SeizureStage'}
    if {x['graph']['name'] for x in flow_reports} != required:
        raise ValueError('missing referenced FlowCanvas graph')

    result = {
        'format_version': 1,
        'method': {'client_started': False, 'upstream_executed': False, 'network_used': False,
                   'unity_version_fallback': '2022.3.62f3c1 (1623fc0bbb97)',
                   'binary_graph_note': 'FlowCanvas token stream decoded statically; full byte stream consumed; node and edge counts cross-checked against serializedGraph JSON.'},
        'asset_index': index_info,
        'map': map_info,
        'same_bundle_seize_maps': same_bundle_maps,
        'flow_graphs': flow_reports,
    }
    out = OUT_ROOT / 'static-flow-evidence.json'
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'output': str(out), 'index_sha256': index_info['sha256'],
                      'map_entities': len(map_info['selected_entities']),
                      'same_bundle_seize_maps': same_bundle_maps['scanned_map_count'],
                      'maps_using_shared_graph': same_bundle_maps['maps_with_shared_seizure_stage_script'],
                      'graphs': [{'name': x['graph']['name'], 'nodes': x['graph']['node_count'],
                                  'edges': x['graph']['edge_count']} for x in flow_reports]}, ensure_ascii=True))




if __name__ == '__main__':
    main()
