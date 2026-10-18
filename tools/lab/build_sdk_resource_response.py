"""Bind the observed current SDK version response to one loopback resource origin."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business.h05_tls_startup_probe import _validate_update_response

SOURCE_SHA256 = '4cd711f941f06c7b4a8c4796625e3e56b16e759939edc6a70493fcbf7d82164b'


def build_response(raw: bytes, port: int) -> bytes:
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('unprivileged integer port required')
    _validate_update_response(raw, SOURCE_SHA256)
    original = json.loads(raw)
    transformed = json.loads(raw)
    transformed['data'][0]['downloadUrl'] = f'http://127.0.0.1:{port}/pc/resources/'
    # No version, resource metadata, installer data, or identity substitutions.
    check = json.loads(json.dumps(transformed))
    check['data'][0]['downloadUrl'] = original['data'][0]['downloadUrl']
    if check != original:
        raise ValueError('unexpected metadata substitution')
    return json.dumps(transformed, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--port', type=int, default=18183)
    args = parser.parse_args()
    private = ROOT / 'qa/h05/tls-startup-20261012-c'
    if not args.source.is_absolute() or not args.output.is_absolute() or '..' in args.output.parts:
        parser.error('absolute plain paths required')
    for path in (args.source, args.output, *args.source.parents, *args.output.parents):
        if path.exists() and (path.is_symlink() or getattr(path.lstat(), 'st_file_attributes', 0) & 0x400):
            parser.error('reparse path refused')
    if not args.output.resolve().is_relative_to(private.resolve(strict=True)) or not args.output.parent.is_dir():
        parser.error('new output must inherit the reviewed private ACL')
    if args.source.stat().st_size > 16384:
        parser.error('source response too large')
    try:
        result = build_response(args.source.read_bytes(), args.port)
        with args.output.open('xb') as stream:
            stream.write(result)
    except (ValueError, OSError):
        print('Resource response binding failed; no listener or client started.')
        return 1
    print(json.dumps({'source_sha256': SOURCE_SHA256, 'output_sha256': hashlib.sha256(result).hexdigest(),
                      'bytes': len(result), 'changed_fields': ['data[0].downloadUrl'],
                      'resource_origin': f'http://127.0.0.1:{args.port}/pc/resources/',
                      'client_started': False, 'upstream_requested': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
