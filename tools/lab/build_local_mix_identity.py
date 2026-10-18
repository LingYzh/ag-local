"""Create the single reviewed synthetic Mix identity without replacing it."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v5_server.business import local_mix_identity as mix
from v5_server.business import local_sdk_cache_seed as sdk

SEED = Path(r'D:\ag-local-lab\data\5.3.1-307-321\local-sdk-cache-seed.json')
SEED_SHA256 = 'cdb21a6e8d27f1de4849db5b7667a953329855106410a3c06674e93d03ac614d'
OUTPUT = ROOT / 'qa/h05/local-token-login-20261014-a/local-mix-identity-v2.json'


def plain(path: Path, *, missing_leaf: bool = False) -> None:
    for part in (path, *path.parents):
        if missing_leaf and part == path and not part.exists():
            continue
        attributes = part.lstat()
        if part.is_symlink() or getattr(attributes, 'st_file_attributes', 0) & 0x400:
            raise ValueError('reparse-path')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generate', action='store_true')
    args = parser.parse_args()
    if not sys.flags.isolated:
        parser.error('run with Python -I')
    try:
        plain(SEED)
        before = SEED.stat()
        with SEED.open('rb') as stream:
            raw = stream.read(sdk.MAX_SEED_BYTES + 1)
        after = SEED.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError('seed-changed')
        if len(raw) > sdk.MAX_SEED_BYTES or hashlib.sha256(raw).hexdigest() != SEED_SHA256:
            raise ValueError('seed-binding')
        seed = sdk.parse_seed(raw)
        plain(OUTPUT, missing_leaf=True)
        if not args.generate:
            print(json.dumps({'preview': True, 'seed_binding_verified': True,
                              'artifact_created': False, 'client_started': False}))
            return 0
        identity = mix.make_identity(seed, SEED_SHA256)
        encoded = mix.serialize_identity(identity)
        if mix.parse_identity(encoded, expected_sdk_seed_id=seed.seed_id,
                              expected_sdk_seed_sha256=SEED_SHA256) != identity:
            raise ValueError('identity-round-trip')
        with OUTPUT.open('xb') as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if OUTPUT.read_bytes() != encoded:
            raise ValueError('identity-write')
        print(json.dumps({'artifact_created': True, 'bytes': len(encoded),
                          'sha256': hashlib.sha256(encoded).hexdigest(),
                          'sdk_seed_sha256': SEED_SHA256, 'client_started': False}))
        return 0
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        print('Local Mix identity creation failed; no existing artifact was replaced.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
