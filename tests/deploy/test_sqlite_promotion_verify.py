import tempfile
import unittest
import uuid
from pathlib import Path

from tools.deploy.sqlite_promotion_verify import verify_pair
from v5_server.business.h09_confirmed_effects import capture_initial
from v5_server.business.h09_sqlite_store import SQLiteStateStore, canonical, digest, fork_verified_save, import_validated_legacy
from v5_server.business.h09_state_codec import schema_fingerprint


class PromotionVerificationTests(unittest.TestCase):
    def test_fork_identity_reconstruction_and_baseline_are_verified(self):
        binding = {'session_config_sha256': '1' * 64, 'seed_sha256': '2' * 64, 'content_config_sha256': '3' * 64}
        state = {'format_version': 7, 'binding': binding, 'revision': 2, 'skins': {}, 'role_transactions': [],
                 'daily_sign_claims': [], 'seven_day_sign_claims': [], 'monthly_card_claims': []}
        original = canonical(state)
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'source.sqlite3', Path(directory) / 'target.sqlite3'
            import_validated_legacy(source, state=state, original_json=original, save_id='qa', binding=binding, domains={})
            with SQLiteStateStore(source, binding=binding, save_id='qa') as store:
                store.install_initial_checkpoint(capture_initial(store), schema_fingerprint())
                store.seal_import()
            target_id = str(uuid.uuid4())
            lineage = fork_verified_save(source, target, binding=binding, source_save_id='qa',
                                         target_save_id=target_id, baseline_sha256=digest(original))
            with SQLiteStateStore(source, binding=binding, save_id='qa', readonly=True) as src, \
                    SQLiteStateStore(target, binding=binding, save_id=target_id, readonly=True) as dst:
                verified = verify_pair(src, dst, lineage)
                self.assertEqual(verified['revision'], '2')
                self.assertEqual(verified['commit_id'], lineage['commit_id'])
                for key, bad in [('header_sha256', '0' * 64), ('baseline_sha256', '0' * 64),
                                 ('source_save_id', 'wrong'), ('commit_id', 'wrong')]:
                    with self.subTest(key=key), self.assertRaises(ValueError):
                        verify_pair(src, dst, dict(lineage, **{key: bad}))
