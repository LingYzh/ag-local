"""Prepare a private offline account snapshot; never activate a runtime save."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.evidence.extract_official_password_sample import (
    EXPECTED_INPUTS, check_acl, hash_file, parse_expected_manifest, require,
)
from tools.evidence.decode_own_account_capture import decode_capture
from tools.evidence.own_account_snapshot import build_snapshot

SAMPLER_HASH = '76012ad6df014a6a467da79d76d1df19b92b52f8e2af21b7369b4220526840a6'
SCHEMA_HASH = '917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0'
POWERSHELL = r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-directory', required=True, type=Path)
    parser.add_argument('--capture-sha256', required=True)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--snapshot-version', choices=('1', '2'), default='1')
    args = parser.parse_args()
    run = args.run_directory.resolve(strict=True)
    private_output = run / ('own-account-snapshot-v' + args.snapshot_version + '.json')
    require(not private_output.exists() and not args.report.exists(), 'new_outputs_required')
    require(not args.report.resolve().is_relative_to(run), 'report_must_be_outside_private_run')
    capture_path = run / 'own-account-hall.pcapng'
    metadata_raw = (run / 'capture.json').read_bytes()
    require(len(metadata_raw) < 65536, 'capture_metadata_bound')
    capture = json.loads(metadata_raw.decode('utf-8-sig'))
    require(capture.get('purpose') == 'own-account-hall', 'explicit_own_account_purpose_required')
    for name in ('client_started', 'normal_official_profile', 'hall_observation_requested', 'raw_log_private'):
        require(capture.get(name) is True, 'capture_scope_invalid')
    require(capture.get('network_or_trust_changes') is False, 'capture_network_scope_invalid')
    sampler = run / 'sampler-source.ps1'
    require(hash_file(sampler) == capture.get('source_sha256') == SAMPLER_HASH, 'sampler_source_binding')
    expected = parse_expected_manifest(sampler.read_text(encoding='utf-8-sig'))
    require(expected == capture.get('source_inputs'), 'capture_client_binding')
    protected_inputs = []
    for name, (role,) in EXPECTED_INPUTS.items():
        for client in (Path(r'D:\AetherGazerStarter\AetherGazer'), Path(r'D:\ag-local-lab\clients\5.3.1-307-321')):
            require(hash_file(client / name) == expected[name], 'current_client_binding')
        protected_inputs.append({'role': role, 'sha256': expected[name]})

    # A fresh local ACL check is required before creating an account-bearing file.
    checker = ROOT / 'tools/evidence/check_official_sample_acl.ps1'
    with tempfile.TemporaryDirectory(prefix='ag-own-account-acl-') as temporary:
        receipt = Path(temporary) / 'acl.json'
        child_environment = dict(os.environ)
        # Do not inherit PowerShell 7's module search path into Windows PS 5.1.
        for name in list(child_environment):
            if name.lower() == 'psmodulepath':
                del child_environment[name]
        result = subprocess.run([POWERSHELL, '-NoProfile', '-EP', 'Bypass', '-File',
                                 str(checker), '-RunDirectory', str(run), '-Output', str(receipt)],
                                capture_output=True, timeout=30, check=False, env=child_environment)
        require(result.returncode == 0, 'private_acl_check_failed')
        acl = check_acl(receipt, hash_file(checker))
    decoded = decode_capture(capture_path, ROOT / 'v5_server/artifacts/app307-resource321-static/schema.json',
                             capture_sha256=args.capture_sha256, schema_sha256=SCHEMA_HASH)
    snapshot = build_snapshot(decoded['rows'], capture_sha256=args.capture_sha256, schema_sha256=SCHEMA_HASH)
    snapshot['runtime_imported'] = False
    snapshot['scope'] = 'offline-business-state-candidate; not a runtime save or complete account export'
    snapshot['capture_metadata_sha256'] = hashlib.sha256(metadata_raw).hexdigest()
    source_files = ('tools/evidence/prepare_own_account_snapshot.py',
                    'tools/evidence/decode_own_account_capture.py', 'tools/evidence/own_account_snapshot.py',
                    'tools/evidence/analyze_official_startup.py', 'tools/evidence/current_schema_match.py',
                    'v5_server/network/codec.py')
    snapshot['execution_sources_sha256'] = {name: hash_file(ROOT / name) for name in source_files}
    require((run / 'capture.json').read_bytes() == metadata_raw, 'capture_metadata_changed')
    with private_output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(snapshot, stream, ensure_ascii=True, sort_keys=True)
        stream.write('\n')
    report = {
        'format_version': 1, 'status': 'offline_snapshot_prepared',
        'capture_sha256': args.capture_sha256, 'schema_sha256': SCHEMA_HASH,
        'private_snapshot_sha256': hash_file(private_output),
        'capture_metadata_sha256': snapshot['capture_metadata_sha256'],
        'player_log_sha256': hash_file(run / 'Player.log'),
        'sampler_source_sha256': SAMPLER_HASH, 'protected_inputs': protected_inputs,
        'private_acl': acl, 'execution_sources_sha256': snapshot['execution_sources_sha256'],
        'runtime_imported': False, 'official_credentials_used_for_local_auth': False,
        'hall_passed': False,
        'initial_business_records_before_marker': len(snapshot['before_claim']['records']),
        'applied_update_count': len(snapshot['after_observed_updates']['applied_updates']),
        'unresolved_reasons': dict(Counter(item['reason'] for item in snapshot['after_observed_updates']['unresolved'])),
        'state_completeness': snapshot['after_observed_updates']['completeness'],
    }
    with args.report.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(report, stream, ensure_ascii=True, indent=2)
        stream.write('\n')
    print(json.dumps({'private_snapshot_written': True, 'runtime_imported': False, 'hall_passed': False}))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Never leak payloads, account identifiers or filesystem contents in errors.
        print(json.dumps({'status': 'snapshot_preparation_failed', 'error_type': type(error).__name__}), file=sys.stderr)
        raise SystemExit(1)
