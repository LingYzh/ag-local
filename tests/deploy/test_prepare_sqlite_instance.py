import tempfile
import unittest
from pathlib import Path

from tools.deploy.prepare_sqlite_instance import _copy


class SQLitePreparationTests(unittest.TestCase):
    def test_copy_rejects_sqlite_header_under_any_suffix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root/'artifact.bin'
            source.write_bytes(b'SQLite format 3\x00' + b'fixture')
            with self.assertRaisesRegex(ValueError, 'sqlite-byte-copy-forbidden'):
                _copy(source, root/'copy.bin')
            self.assertFalse((root/'copy.bin').exists())


if __name__ == '__main__':
    unittest.main()
