import os, sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from cryptography.fernet import Fernet, InvalidToken
from encrypted_backup import encrypt, restore

class EncryptedBackupTest(unittest.TestCase):
    def test_roundtrip_and_rejection(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'BT_BACKUP_KEY':Fernet.generate_key().decode()}):
            src,enc,dst,bad=[Path(d)/n for n in ('source.db','backup.enc','restore.db','bad.db')]
            with closing(sqlite3.connect(src)) as db:
                db.execute('create table entries(name text)'); db.execute("insert into entries values ('private participant')"); db.commit()
            encrypt(src,enc)
            self.assertNotIn(b'private participant',enc.read_bytes())
            with self.assertRaises(FileExistsError): encrypt(src,enc)
            restore(enc,dst)
            with closing(sqlite3.connect(dst)) as db: self.assertEqual(db.execute('select name from entries').fetchall(),[('private participant',)])
            with self.assertRaises(FileExistsError): restore(enc,dst)
            with patch.dict(os.environ,{'BT_BACKUP_KEY':Fernet.generate_key().decode()}):
                with self.assertRaises(InvalidToken): restore(enc,bad)
            self.assertFalse(bad.exists())
            enc.write_bytes(enc.read_bytes()[:40])
            with self.assertRaises(InvalidToken): restore(enc,bad)
            self.assertFalse(bad.exists())
