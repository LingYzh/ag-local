"""Bind an already running, verified captcha trial to the isolated client.

Requires real trust ownership for all three certificates. This does not import
certificates or launch a client. Use only after the separate trust approval.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = Path(r'D:\ag-local-lab\data\5.3.1-307-321')
PRIVATE = ROOT / 'qa/h05/tls-captcha-20261014-a'


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def build(trial: Path):
    if not trial.is_absolute() or '..' in trial.parts or not trial.resolve(strict=True).is_relative_to(PRIVATE.resolve(strict=True)):
        raise ValueError('Private captcha trial required')
    for path in (trial, LAB):
        for ancestor in (path, *path.parents):
            if ancestor.is_symlink() or getattr(ancestor.lstat(), 'st_file_attributes', 0) & 0x400:
                raise ValueError('Reparse path refused')
    target = LAB / 'sdk-captcha-probe.json'
    if target.exists():
        raise ValueError('Existing client plan must be separately reviewed and preserved')
    manifest_path = trial / 'binding/phase-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    if manifest['phase'] != 'sdk' or manifest['entry'] != 'v5_server.business.h05_tls_captcha_bridge':
        raise ValueError('Captcha SDK stage required')
    for group in ('modules', 'artifacts'):
        if any(sha(Path(spec['path'])) != spec['sha256'] for spec in manifest[group].values()):
            raise ValueError('Bound stage files drifted')
    if sha(Path(manifest['bootstrap']['path'])) != manifest['bootstrap']['sha256']:
        raise ValueError('Bootstrap drifted')
    ready = None
    for line in (trial / 'service-events.jsonl').read_text(encoding='utf-8').split('\n'):
        if not line:
            continue
        row = json.loads(line)
        if row.get('event') == 'stopped':
            raise ValueError('Selected trial has already stopped')
        if row.get('event') == 'ready':
            ready = row
    if ready is None or ready['manifest_sha256'] != sha(manifest_path) or ready['mode'] != 'tls-captcha-bridge':
        raise ValueError('Pinned live readiness required')
    owners = {}
    pins = {
        'base': ('tls-base-20261012-b', 'client-certificate-trust.ps1',
                 'B3D4A7023FDF454E7261EE4420EF96CB69597D9C', '963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78', 'prod-api-activity.ys4fun.com'),
        'open': ('tls-startup-20261012-c', 'client-startup-certificate-trust.ps1',
                 'ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6', '05d8e56f851b47070f0b6c14f30e78b2843c66f5b9c24951353f8744d6aecdea', 'open.ys4fun.com'),
        'web': ('tls-captcha-20261014-a', 'client-captcha-certificate-trust.ps1',
                'CC0E6B763480A74BC79F3D416EDA361E267BC1F3', '77f2254742c4be082dcb74c8498b83eb06b832131a2a7e423160284cadf12c29', 'webstatic.ys4fun.com'),
    }
    lab_owner = json.loads(Path(r'D:\ag-local-lab\isolation-user-AGLocalLab.json').read_text(encoding='utf-8-sig'))
    for kind, (directory, tool, thumbprint, der_sha, dns) in pins.items():
        path = LAB / directory / 'trust-ownership.json'
        owner = json.loads(path.read_text(encoding='utf-8-sig'))
        if (owner['user_name'] != 'AGLocalLab' or owner['sid'] != lab_owner['sid']
                or owner['store_location'] != 'CurrentUser' or owner['store_name'] != 'Root'
                or owner['thumbprint'] != thumbprint or owner['certificate_sha256'] != der_sha
                or owner['dns_name'] != dns or owner['applied'] is not True
                or owner['certificate_preexisted'] is not False or owner['private_key_imported'] is not False):
            raise ValueError('Actual approved trust ownership required')
        owners[kind] = sha(path)
    artifact = manifest['artifacts']
    plan = {
        'format_version': 1, 'tuple': {'app':307, 'resource':321, 'version':'5.3.1'},
        'address':'127.0.0.1', 'port':manifest['listeners'][0]['port'],
        'instance_id':ready['instance'], 'manifest_sha256':sha(manifest_path),
        'prior_run_id':'4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28',
        'prior_summary_sha256':sha(ROOT / 'docs/refactor/validation/h04-h06/client-observation-04.json'),
        'probe_mode':'tls-captcha-bridge',
        'certificate_thumbprint':pins['base'][2], 'certificate_der_sha256':pins['base'][3],
        'trust_ownership_sha256':owners['base'], 'trust_tool_sha256':sha(ROOT / 'tools/lab' / pins['base'][1]),
        'base_response_sha256':artifact['sdk_base_response']['sha256'],
        'open_certificate_thumbprint':pins['open'][2], 'open_certificate_der_sha256':pins['open'][3],
        'open_trust_ownership_sha256':owners['open'], 'open_trust_tool_sha256':sha(ROOT / 'tools/lab' / pins['open'][1]),
        'update_response_sha256':artifact['sdk_update_response']['sha256'],
        'resource_index_sha256':artifact['sdk_resource_index']['sha256'],
        'web_certificate_thumbprint':pins['web'][2], 'web_certificate_der_sha256':pins['web'][3],
        'web_trust_ownership_sha256':owners['web'], 'web_trust_tool_sha256':sha(ROOT / 'tools/lab' / pins['web'][1]),
        'captcha_response_sha256':artifact['sdk_captcha_response']['sha256'],
        'captcha_page_sha256':artifact['sdk_captcha_page']['sha256'],
    }
    assert len(plan) == 26
    client = http.client.HTTPConnection('127.0.0.1', plan['port'], timeout=5)
    try:
        client.request('GET', '/__ag_local_probe/status', headers={'X-AGLocal-Instance':plan['instance_id']})
        response = client.getresponse()
        raw = response.read(4097)
        if response.status != 200 or len(raw) > 4096:
            raise ValueError('Loopback health failed')
        health = json.loads(raw)
        expected = {'instance':plan['instance_id'], 'manifest_sha256':plan['manifest_sha256'],
            'mode':'tls-captcha-bridge', 'sdk_passed':False, 'business_passed':False,
            'business_acceptance':False, 'hall_passed':False,
            **{name:plan[name] for name in ('web_certificate_thumbprint','web_certificate_der_sha256','captcha_response_sha256','captcha_page_sha256')}}
        if health != expected:
            raise ValueError('Live stage or artifact identity mismatched')
    finally:
        client.close()
    with target.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(plan, indent=2) + '\n')
    return {'plan_written':True, 'fields':len(plan), 'instance_id':plan['instance_id'],
            'manifest_sha256':plan['manifest_sha256']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.trial)))
