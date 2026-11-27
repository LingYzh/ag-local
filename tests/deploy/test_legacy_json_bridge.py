from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tools.deploy import legacy_json_bridge as bridge


class LegacyReaderTests(unittest.TestCase):
    def test_published_reader_closure_is_complete(self):
        manifest=bridge.verify_reader()
        self.assertEqual(manifest['source_ruleset'],bridge.LEGACY_RULESET)
        self.assertEqual(manifest['state_schema_version'],1)
        self.assertEqual(len(manifest['files']),164)

    def test_code_drift_and_unlisted_bytecode_are_rejected_before_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve()/'reader';shutil.copytree(bridge.READER,root)
            source=root/'v5_server/business/h07_role_transactions.py'
            original=source.read_bytes();source.write_bytes(original+b'\n# drift\n')
            with patch.object(bridge,'READER',root),patch.object(bridge.subprocess,'run') as child:
                with self.assertRaisesRegex(ValueError,'legacy-reader-file-pin'):bridge.verify_reader()
                child.assert_not_called()
                source.write_bytes(original)
                (root/'unlisted.pyc').write_bytes(b'not approved code')
                with self.assertRaisesRegex(ValueError,'legacy-reader-file-closure'):bridge.verify_reader()
                child.assert_not_called()

    def test_worker_refuses_a_process_with_current_business_already_imported(self):
        import v5_server.business.h09_state_schema
        with self.assertRaisesRegex(ValueError,'legacy-reader-module-contamination'):
            bridge.worker('unused-profile','unused-target',None,None)


if __name__=='__main__':unittest.main()
