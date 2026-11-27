"""Read-only verification of the old profile through its own pinned interpreter."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from tools.lab import local_service_binding as binding


def validate_catalog(value, installation_id):
    if type(value) is not dict or type(value.get('format_version')) is not int:
        raise ValueError('promotion-catalog-invalid')
    fields = {'format_version', 'active_id', 'entries'}
    if value['format_version'] == 2:
        fields |= {'setup_complete', 'client_directory', 'data_parent'}
        if (type(value.get('setup_complete')) is not bool
                or any(value.get(key) is not None and type(value.get(key)) is not str
                       for key in ('client_directory', 'data_parent'))):
            raise ValueError('promotion-catalog-invalid')
    elif value['format_version'] != 1:
        raise ValueError('promotion-catalog-invalid')
    if (set(value) != fields or value.get('active_id') != installation_id
            or type(value.get('entries')) is not list or not 1 <= len(value['entries']) <= 100):
        raise ValueError('promotion-catalog-invalid')
    ids = set()
    for row in value['entries']:
        if (type(row) is not dict or set(row) != {'id', 'name', 'runtimePath', 'runtimeSha256'}
                or not binding._valid_uuid(row.get('id')) or row['id'] in ids
                or type(row.get('name')) is not str or not 1 <= len(row['name']) <= 60 or row['name'] != row['name'].strip()
                or type(row.get('runtimePath')) is not str or not binding._is_sha(row.get('runtimeSha256'))):
            raise ValueError('promotion-catalog-invalid')
        ids.add(row['id'])
    if installation_id not in ids:
        raise ValueError('promotion-catalog-invalid')
    return value


def _pinned(spec, limit):
    if (type(spec) is not dict or set(spec) != {'path', 'sha256'}
            or type(spec['path']) is not str or not binding._is_sha(spec['sha256'])):
        raise ValueError('promotion-source-pin-invalid')
    path = binding._check_path_text(spec['path'])
    binding._check_regular_file(path, limit)
    raw = binding._stable_read(path, limit)
    if hashlib.sha256(raw).hexdigest() != spec['sha256']:
        raise ValueError('promotion-source-pin-drift')
    return path, raw


def verify_old_profile(profile_path, profile_sha, *, check_owner=False, static_only=False, expected_version=3):
    """Validate exact profile 3 and return only a fixed success marker.

    This does not start listeners or modify source data. The source loader runs
    under the interpreter bound by both the profile and approved manifest.
    """
    path, raw = _pinned({'path': str(profile_path), 'sha256': profile_sha}, 128 * 1024)
    profile = binding._strict_json(raw, 128 * 1024, 'promotion-source-profile-invalid')
    if expected_version not in (3, 4) or type(profile) is not dict or profile.get('format_version') != expected_version:
        raise ValueError('promotion-source-profile-invalid')
    deployment_path, deployment_raw = _pinned(profile['deployment_instance'], 128 * 1024)
    deployment = binding._strict_json(deployment_raw, 128 * 1024, 'promotion-source-deployment-invalid')
    if (type(deployment) is not dict or deployment.get('format_version') != 2
            or deployment.get('strategy') != 'current-user-lightweight'):
        raise ValueError('promotion-source-deployment-invalid')
    app = binding._check_path_text(deployment['application_root'], must_exist='directory')
    control = binding._check_path_text(deployment['control_root'], must_exist='directory')
    if path != control / 'profile.json' or deployment_path != control / 'deployment.json':
        raise ValueError('promotion-source-layout-invalid')
    _, approved_raw = _pinned(profile['approved_manifest'], 16 * 1024 * 1024)
    approved = binding._strict_json(approved_raw, 16 * 1024 * 1024, 'promotion-source-approved-invalid')
    if type(approved) is not dict or approved.get('runtime', {}).get('executable') != profile.get('python'):
        raise ValueError('promotion-source-python-binding')
    interpreter, _ = _pinned(profile['python'], 512 * 1024 * 1024)
    relative = 'tools/lab/run_local_service.py'
    launch = profile.get('launch_files')
    if type(launch) is not dict or relative not in launch:
        raise ValueError('promotion-source-loader-invalid')
    _pinned({'path': str(app / relative), 'sha256': launch[relative]}, 2 * 1024 * 1024)
    if static_only:
        if check_owner:
            raise ValueError('promotion-source-arguments-invalid')
        return {'verified': True, 'profile_sha256': profile_sha}
    code = ("import sys;sys.path.insert(0,sys.argv[1]);"
            "from tools.lab import run_local_service as s;"
            "p,a,t,h=s.load_profile(sys.argv[2]);"
            "assert h==sys.argv[3] and p['format_version']==int(sys.argv[4]);"
            + ("from tools.lab import current_user_runtime as r;"
               "d=r.verified_inputs(p['deployment_instance']['path'],p['deployment_instance']['sha256']);"
               "r.check_state(d);" if check_owner else "")
            + "print('verified')")
    result = subprocess.run([str(interpreter), '-I', '-S', '-B', '-X', 'utf8', '-c', code,
                             str(app), str(path), profile_sha, str(expected_version)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90,
                            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
                            check=False)
    if result.returncode != 0 or result.stdout.strip() != b'verified' or result.stderr:
        raise ValueError('promotion-source-loader-rejected')
    return {'verified': True, 'profile_sha256': profile_sha}
