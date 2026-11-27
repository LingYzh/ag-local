import hashlib
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from tools.deploy import sqlite_activation_journal as journal
from tools.lab import local_service_binding as binding


class ActivationJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        data = self.root / 'data'
        data.mkdir()
        self.targets = [data / binding.MANIFEST_NAME, data / binding.SETTINGS_CONFIG_NAME,
                        data / binding.PLAN_NAME, self.root / 'deployment-catalog-v1.json']
        for index, target in enumerate(self.targets):
            target.write_bytes(f'old-{index}'.encode())
        self.changes = [(target, hashlib.sha256(target.read_bytes()).hexdigest(), f'new-{index}'.encode())
                        for index, target in enumerate(self.targets)]
        self.owner = str(uuid.uuid4())
        self.directory = self.root / 'journal'

    def tearDown(self):
        self.temp.cleanup()

    def test_failure_during_catalog_replace_rolls_back_prior_data(self):
        journal.prepare(self.directory, self.owner, self.changes)
        replace = journal.os.replace
        def fail_catalog(source, target):
            if Path(target) == self.targets[-1]:
                raise OSError('injected catalog failure')
            return replace(source, target)
        with patch.object(journal.os, 'replace', side_effect=fail_catalog):
            with self.assertRaisesRegex(OSError, 'injected catalog failure'):
                journal.apply(self.directory, self.owner, self.targets, verify_installed=lambda: None)
        self.assertEqual([p.read_bytes() for p in self.targets], [f'old-{i}'.encode() for i in range(4)])
        self.assertEqual(journal._validate(self.directory, self.owner, self.targets)['state'], 'rolled-back')

    def test_crash_recovery_rejects_unknown_third_state(self):
        journal.prepare(self.directory, self.owner, self.changes)
        self.targets[0].write_bytes(b'new-0')
        self.targets[1].write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'journal-target-drift'):
            journal.recover(self.directory, self.owner, self.targets)
        self.assertEqual(self.targets[1].read_bytes(), b'foreign')
        self.targets[1].write_bytes(b'old-1')
        journal.recover(self.directory, self.owner, self.targets)
        self.assertEqual([p.read_bytes() for p in self.targets], [f'old-{i}'.encode() for i in range(4)])

    def test_success_and_owner_check(self):
        journal.prepare(self.directory, self.owner, self.changes)
        with self.assertRaisesRegex(ValueError, 'journal-invalid'):
            journal.apply(self.directory, str(uuid.uuid4()), self.targets, verify_installed=lambda: None)
        self.assertEqual(journal.apply(self.directory, self.owner, self.targets, verify_installed=lambda: None)['state'], 'committed')
        self.assertEqual([p.read_bytes() for p in self.targets], [f'new-{i}'.encode() for i in range(4)])
        self.assertEqual(journal.recover(self.directory, self.owner, self.targets)['state'], 'rolled-back')
        self.assertEqual([p.read_bytes() for p in self.targets], [f'old-{i}'.encode() for i in range(4)])

    def test_profile_verification_failure_rolls_back_before_catalog(self):
        journal.prepare(self.directory, self.owner, self.changes)
        def reject():
            self.assertEqual(self.targets[-1].read_bytes(), b'old-3')
            raise ValueError('profile-invalid')
        with self.assertRaisesRegex(ValueError, 'profile-invalid'):
            journal.apply(self.directory, self.owner, self.targets, verify_installed=reject)
        self.assertEqual([p.read_bytes() for p in self.targets], [f'old-{i}'.encode() for i in range(4)])

    def test_guard_loss_leaves_recoverable_journal(self):
        journal.prepare(self.directory, self.owner, self.changes)
        calls = 0
        def guard():
            nonlocal calls
            calls += 1
            if calls > 1: raise ValueError('guard-disconnected')
        with self.assertRaisesRegex(ValueError, 'guard-disconnected'):
            journal.apply(self.directory, self.owner, self.targets, verify_installed=lambda: None, check_guard=guard)
        self.assertEqual(self.targets[0].read_bytes(), b'new-0')
        journal.recover(self.directory, self.owner, self.targets)
        self.assertEqual([p.read_bytes() for p in self.targets], [f'old-{i}'.encode() for i in range(4)])

    def test_refresh_alone_can_keep_settings_bytes(self):
        i = next(i for i, item in enumerate(self.changes) if item[0].name == binding.SETTINGS_CONFIG_NAME)
        target, old_sha, _ = self.changes[i]
        self.changes[i] = (target, old_sha, target.read_bytes())
        with self.assertRaisesRegex(ValueError, 'journal-noop-target'):
            journal.prepare(self.root / 'rejected', self.owner, self.changes)
        journal.prepare(self.directory, self.owner, self.changes, allow_noop_config=True)
        journal.apply(self.directory, self.owner, self.targets, verify_installed=lambda: None)
        self.assertEqual(target.read_bytes(), f'old-{i}'.encode())

    def test_sdk_rotation_rolls_back_with_the_catalog_transaction(self):
        sdk = self.targets[0].parent / binding.SDK_CONFIG_NAME
        sdk.write_bytes(b'old-sdk')
        self.targets.insert(-1, sdk)
        self.changes.insert(-1, (sdk, hashlib.sha256(b'old-sdk').hexdigest(), b'new-sdk'))
        with self.assertRaisesRegex(ValueError, 'journal-target-set-invalid'):
            journal.prepare(self.directory, self.owner, self.changes)
        journal.prepare(self.directory, self.owner, self.changes, rotate_sdk_config=True)

        def reject():
            self.assertEqual(sdk.read_bytes(), b'new-sdk')
            self.assertEqual(self.targets[-1].read_bytes(), b'old-3')
            raise ValueError('candidate-rejected')

        with self.assertRaisesRegex(ValueError, 'candidate-rejected'):
            journal.apply(self.directory, self.owner, self.targets, verify_installed=reject)
        self.assertEqual(sdk.read_bytes(), b'old-sdk')
        self.assertEqual(self.targets[-1].read_bytes(), b'old-3')
