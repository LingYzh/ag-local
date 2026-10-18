"""Verify actual pinned stage tampering is rejected before business readiness.

Only copies are modified. The selected manifest must belong to an already
stopped local trial. No client is launched and no source file is overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import uuid


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check(manifest_path: Path, manifest_digest: str, output: Path):
    raw = manifest_path.read_bytes()
    if sha(raw) != manifest_digest:
        raise ValueError('Selected manifest hash mismatch')
    manifest = json.loads(raw)
    if manifest['phase'] != 'sdk' or manifest['entry'] != 'v5_server.business.h05_tls_captcha_bridge':
        raise ValueError('Only the declared captcha SDK trial is supported')
    listener = manifest['listeners']
    if len(listener) != 1 or listener[0]['address'] != '127.0.0.1':
        raise ValueError('Expected a single loopback SDK listener')
    port = listener[0]['port']
    def assert_closed():
        with socket.socket() as released:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                released.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            released.bind(('127.0.0.1', port))
    assert_closed()
    if (not output.is_absolute() or output.exists() or '..' in output.parts
            or output.parent.resolve(strict=True) != Path(manifest['cwd']).resolve(strict=True)):
        raise ValueError('New output must inherit the private trial cwd ACL')
    for ancestor in (output.parent, *output.parent.parents):
        if ancestor.is_symlink() or getattr(ancestor.lstat(), 'st_file_attributes', 0) & 0x400:
            raise ValueError('Reparse output refused')
    output.mkdir()
    # Paths remain private; public records retain role, source digest, result.
    selections = [('entry', 'modules', manifest['entry']),
                  ('dependency', 'modules', 'v5_server.business.h05_tls_resources_probe'),
                  ('page', 'artifacts', 'sdk_captcha_page'),
                  ('captcha-response', 'artifacts', 'sdk_captcha_response'),
                  ('web-key', 'artifacts', 'web_tls_private_key_pem'),
                  ('configuration', 'artifacts', 'sdk_probe_config')]
    records = []
    for label, section, name in selections:
        changed = json.loads(raw)
        original = Path(manifest[section][name]['path']).read_bytes()
        if sha(original) != manifest[section][name]['sha256']:
            raise ValueError('Actual stage source drifted before negative check')
        replacement = output / (label + '.tampered')
        replacement.write_bytes(original + b'\n# synthetic binding drift\n')
        changed[section][name]['path'] = str(replacement.resolve())
        target = output / (label + '-manifest.json')
        changed_raw = json.dumps(changed).encode('utf-8')
        target.write_bytes(changed_raw)
        instance = str(uuid.uuid4())
        result = subprocess.run([manifest['runtime']['executable']['path'], '-I', '-S', '-B',
            manifest['bootstrap']['path'], '--manifest', str(target),
            '--manifest-sha256', sha(changed_raw), '--instance-id', instance],
            input=json.dumps({'command': 'shutdown', 'instance': instance}) + '\n',
            env=manifest['environment'], cwd=manifest['cwd'],
            capture_output=True, text=True, encoding='utf-8', timeout=30)
        error = json.loads(result.stderr)
        if result.returncode != 1 or result.stdout or error.get('code') != 'FILE_HASH_MISMATCH':
            raise RuntimeError('Tampered stage did not fail before readiness')
        assert_closed()
        records.append({'case': label + '-content-binding', 'passed': True,
                        'source_sha256': sha(original), 'exit_code': result.returncode,
                        'code': error['code'], 'ready_emitted': False,
                        'listener_closed_by_exclusive_bind': True})
    report = {'format_version': 1, 'manifest_sha256': manifest_digest,
              'checker_sha256': sha(Path(__file__).read_bytes()),
              'bootstrap_sha256': manifest['bootstrap']['sha256'],
              'module_sha256': {name: spec['sha256'] for name, spec in manifest['modules'].items()},
              'runtime_file_count': len(manifest['runtime']['files']),
              'synthetic_only': True, 'original_files_modified': False,
              'client_started': False, 'sdk_passed': False, 'hall_passed': False,
              'cases': records, 'passed': True}
    (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.manifest, args.manifest_sha256, args.output)))
