import tempfile, unittest, sqlite3
from pathlib import Path
from unittest.mock import patch
from production_storage import initialize, verify, configure
from staging import populate
class ProductionStorageTests(unittest.TestCase):
    def test_missing_and_initialize(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db'
            with self.assertRaises(ValueError): verify(p)
            self.assertFalse(p.exists())
            initialize(p); verify(p)
            with self.assertRaises(FileExistsError): initialize(p)
    def test_bad_schema_and_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db'; sqlite3.connect(p).close()
            with self.assertRaises(ValueError): verify(p)
            p.write_bytes(b'not sqlite')
            with self.assertRaises(sqlite3.DatabaseError): verify(p)
    def test_fictional(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db'; populate(p,1)
            with self.assertRaisesRegex(ValueError,'Fictional'): verify(p)
    def test_missing_mount(self):
        with patch('pathlib.Path.is_mount',return_value=False):
            with self.assertRaisesRegex(ValueError,'mount'): configure({})
