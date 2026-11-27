"""Crash-recoverable file transaction for an externally locked promotion.

The caller must hold all lifecycle and catalog locks for the entire operation.
Only immutable control files and catalog bytes belong here, never SQLite files.
"""
import hashlib
import json
import os
from pathlib import Path
import uuid

from tools.lab import local_service_binding as binding

MAX_BYTES = 32 * 1024 * 1024


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _serialize(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode('ascii')


def _persist(path, value):
    temporary = binding._write_temp(path, _serialize(value), 'journal')
    os.replace(temporary, path)


def _replace_owned(target, raw, label):
    temporary = binding._write_temp(target, raw, label)
    try:
        os.replace(temporary, target)
    finally:
        if temporary.exists() and binding._read_hash(temporary, MAX_BYTES) == _hash(raw):
            temporary.unlink()


def prepare(directory, owner, changes, *, allow_noop_config=False, rotate_sdk_config=False):
    """Persist the complete intent and old/new bytes before any target write.

    changes is a sequence of (absolute Path, expected old SHA256, new bytes).
    The directory must not already exist; it is preserved for recovery.
    """
    if str(uuid.UUID(owner)) != owner or type(changes) is not list or not changes:
        raise ValueError('journal-arguments-invalid')
    names = [item[0].name for item in changes if type(item) is tuple and len(item) == 3 and isinstance(item[0], Path)]
    required = {binding.PLAN_NAME, binding.MANIFEST_NAME, binding.SETTINGS_CONFIG_NAME, 'deployment-catalog-v1.json'}
    if rotate_sdk_config:
        required.add(binding.SDK_CONFIG_NAME)
    if len(names) != len(required) or set(names) != required or names[-1] != 'deployment-catalog-v1.json':
        raise ValueError('journal-target-set-invalid')
    if len({os.path.normcase(str(item[0].parent)) for item in changes[:-1]}) != 1:
        raise ValueError('journal-target-set-invalid')
    directory = Path(directory)
    binding._check_path_text(str(directory.parent), must_exist='directory')
    directory.mkdir(exist_ok=False)
    rows = []
    seen = set()
    for number, (target, expected, new_raw) in enumerate(changes):
        if not isinstance(target, Path) or not binding._is_sha(expected) or type(new_raw) is not bytes or len(new_raw) > MAX_BYTES:
            raise ValueError('journal-arguments-invalid')
        target = binding._check_path_text(str(target), must_exist='file')
        folded = os.path.normcase(str(target))
        if folded in seen or target.suffix.lower() in ('.sqlite3', '.db'):
            raise ValueError('journal-target-invalid')
        seen.add(folded)
        old_raw = binding._stable_read(target, MAX_BYTES)
        if _hash(old_raw) != expected:
            raise ValueError('journal-cas-mismatch')
        if expected == _hash(new_raw) and not (allow_noop_config and target.name == binding.SETTINGS_CONFIG_NAME):
            raise ValueError('journal-noop-target')
        old_name, new_name = f'{number}.before', f'{number}.after'
        binding._write_exclusive(directory / old_name, old_raw)
        binding._write_exclusive(directory / new_name, new_raw)
        rows.append({'target': str(target), 'old_sha256': expected, 'new_sha256': _hash(new_raw),
                     'old_file': old_name, 'new_file': new_name})
    journal = {'version': 1, 'owner': owner, 'state': 'prepared', 'rows': rows}
    binding._write_exclusive(directory / 'journal.json', _serialize(journal))
    return journal


def _validate(directory, owner, expected_targets):
    directory = binding._check_path_text(str(directory), must_exist='directory')
    journal = binding._strict_json(binding._stable_read(directory / 'journal.json', MAX_BYTES), MAX_BYTES, 'journal-invalid')
    if (type(journal) is not dict or set(journal) != {'version', 'owner', 'state', 'rows'}
            or journal['version'] != 1 or journal['owner'] != owner
            or journal['state'] not in ('prepared', 'committed', 'rolled-back')
            or type(journal['rows']) is not list or len(journal['rows']) != len(expected_targets)):
        raise ValueError('journal-invalid')
    for number, (row, expected) in enumerate(zip(journal['rows'], expected_targets)):
        if (type(row) is not dict or set(row) != {'target', 'old_sha256', 'new_sha256', 'old_file', 'new_file'}
                or row['target'] != str(expected) or row['old_file'] != f'{number}.before'
                or row['new_file'] != f'{number}.after' or not binding._is_sha(row['old_sha256'])
                or not binding._is_sha(row['new_sha256'])):
            raise ValueError('journal-invalid')
        for key, digest_key in (('old_file', 'old_sha256'), ('new_file', 'new_sha256')):
            if binding._read_hash(directory / row[key], MAX_BYTES) != row[digest_key]:
                raise ValueError('journal-backup-drift')
    return journal


def recover(directory, owner, expected_targets, *, check_guard=lambda: None):
    """Restore only this transaction's writes; reject unknown target contents."""
    directory = Path(directory)
    journal = _validate(directory, owner, expected_targets)
    for row in reversed(journal['rows']):
        check_guard()
        target = Path(row['target'])
        current = binding._read_hash(target, MAX_BYTES)
        if current == row['old_sha256']:
            continue
        if current != row['new_sha256']:
            raise ValueError('journal-target-drift')
        old_raw = binding._stable_read(directory / row['old_file'], MAX_BYTES)
        _replace_owned(target, old_raw, 'recover')
        if binding._read_hash(target, MAX_BYTES) != row['old_sha256']:
            raise ValueError('journal-rollback-failed')
    journal['state'] = 'rolled-back'
    _persist(directory / 'journal.json', journal)
    return journal


def apply(directory, owner, expected_targets, *, verify_installed, check_guard=lambda: None):
    if not callable(verify_installed):
        raise ValueError('journal-validator-required')
    directory = Path(directory)
    journal = _validate(directory, owner, expected_targets)
    if journal['state'] != 'prepared':
        raise ValueError('journal-state-invalid')
    try:
        for index, row in enumerate(journal['rows']):
            check_guard()
            if index == len(journal['rows']) - 1:
                # DATA is staged but catalog still points to the old profile.
                # The caller validates the newly installed profile under locks.
                verify_installed()
            target = Path(row['target'])
            if binding._read_hash(target, MAX_BYTES) != row['old_sha256']:
                raise ValueError('journal-cas-mismatch')
            if row['old_sha256'] == row['new_sha256']:
                if target.name != binding.SETTINGS_CONFIG_NAME:
                    raise ValueError('journal-noop-target')
                continue
            new_raw = binding._stable_read(directory / row['new_file'], MAX_BYTES)
            _replace_owned(target, new_raw, 'promote')
            if binding._read_hash(target, MAX_BYTES) != row['new_sha256']:
                raise ValueError('journal-write-failed')
        check_guard()
        journal['state'] = 'committed'
        _persist(directory / 'journal.json', journal)
        return journal
    except BaseException:
        recover(directory, owner, expected_targets, check_guard=check_guard)
        raise
