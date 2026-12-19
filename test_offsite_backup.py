import io, os, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from offsite_backup import upload
from encrypted_backup import restore
class Fake:
    def put_object(self,**kw): self.data=kw['Body']; self.key=kw['Key']
    def get_object(self,**kw): return {'Body':io.BytesIO(self.data)}
class OffsiteTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ,{'BT_BACKUP_KEY':Fernet.generate_key().decode()}):
            p=Path(t)/'source.db'; db=sqlite3.connect(p); db.execute('create table sample(x)'); db.execute('insert into sample values (42)'); db.commit(); db.close()
            c=Fake(); key=upload(p,c,'test',milestone='deadline'); self.assertIn('/deadline/',key); self.assertNotIn(b'SQLite format',c.data)
            enc=Path(t)/'remote.enc'; enc.write_bytes(c.data); dest=Path(t)/'restored.db'; restore(enc,dest); db=sqlite3.connect(dest); self.assertEqual(db.execute('select x from sample').fetchone(),(42,)); db.close()
            c.get_object=lambda **kw:{'Body':io.BytesIO(b'bad')}
            with self.assertRaisesRegex(ValueError,'readback'): upload(p,c,'test')
