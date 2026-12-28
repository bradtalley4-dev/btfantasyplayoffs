import tempfile, unittest, sqlite3
from pathlib import Path
from contextlib import closing
from staging import populate
from lifecycle import LifecycleStore
from browser_test import create_completed, create_invitation
from scheduled_backup import run
from backup import copy_database

class BackupRecovery(unittest.TestCase):
 def test_restore_full_database(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); db=root/'original.db'; populate(db,1)
   s=LifecycleStore(db)
   try:
    token=create_completed(s,'private')['token']; draft=create_invitation(s,'private')['token']
    receipt=s.receipt(token); pending=s.read_draft(draft)
    snapshot=run(db,root/'backups')
    with self.assertRaises(FileExistsError): copy_database(db,snapshot)
    restored=root/'restored.db'; copy_database(snapshot,restored)
    with closing(sqlite3.connect(snapshot)) as a, closing(sqlite3.connect(restored)) as b:
     self.assertEqual(list(a.iterdump()),list(b.iterdump()))
    r=LifecycleStore(restored)
    try:
     self.assertEqual(r.receipt(token),receipt); self.assertEqual(r.read_draft(draft),pending)
     self.assertEqual(r.public('2099'),[])
    finally:r.db.close()
   finally:s.db.close()
 def test_invalid_source(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); source=root/'bad.db'; source.write_text('not sqlite'); dest=root/'copy.db'
   with self.assertRaises(sqlite3.DatabaseError):copy_database(source,dest)
   self.assertFalse(dest.exists())


def test_interrupted_backup(tmp_path, monkeypatch):
    from backup_admin import backup_status
    source = tmp_path / 'source.db'
    folder = tmp_path / 'backups'
    monkeypatch.setenv('BT_BACKUP_DIR', str(folder))
    with closing(sqlite3.connect(source)) as db:
        db.execute('CREATE TABLE sample(x)')
    previous = {run(source, folder, 2) for _ in range(2)}
    status = backup_status(source)

    def interrupt(database, path):
        path.write_bytes(b'partial')
        assert backup_status(database) == status
        raise InterruptedError

    import pytest
    monkeypatch.setattr('scheduled_backup.copy_database', interrupt)
    with pytest.raises(InterruptedError):
        run(source, folder, 2)
    assert set(folder.iterdir()) == previous


def test_orphan_rejected(tmp_path):
    import pytest
    source = tmp_path / 'source.db'
    with closing(sqlite3.connect(source)) as db:
        db.executescript('''
            PRAGMA foreign_keys=OFF;
            CREATE TABLE parent(id INTEGER PRIMARY KEY);
            CREATE TABLE child(id INTEGER REFERENCES parent(id));
            INSERT INTO child VALUES (1);
        ''')
    with pytest.raises(ValueError, match='Foreign key'):
        run(source, tmp_path / 'backups')
    assert not list((tmp_path / 'backups').iterdir())


def test_encrypted_league_recovery(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    from encrypted_backup import restore
    from offsite_backup import upload
    from test_offsite_backup import Fake

    monkeypatch.setenv('BT_BACKUP_KEY', Fernet.generate_key().decode())
    source = tmp_path / 'league.db'
    populate(source, 1)
    store = LifecycleStore(source)
    with closing(store.db):
        token = create_completed(store, 'private')['token']
        draft = create_invitation(store, 'private')['token']
        store.save_draft(draft, {'BUF-O': 'BUF-QB-1'}, {'AFC': 'BUF'}, 0)
        receipt = store.receipt(token)
        pending = store.read_draft(draft)
        expected = list(store.db.iterdump())
        remote = Fake()
        upload(source, remote, 'test')
    encrypted = tmp_path / 'download.enc'
    encrypted.write_bytes(remote.data)
    recovered = tmp_path / 'recovered.db'
    restore(encrypted, recovered)
    with closing(sqlite3.connect(recovered)) as db:
        assert list(db.iterdump()) == expected
    restored = LifecycleStore(recovered)
    with closing(restored.db):
        assert restored.receipt(token) == receipt
        assert restored.read_draft(draft) == pending
        assert restored.public('2099') == []
