from pathlib import Path
import sqlite3
import pytest
import initialize_production as startup


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(startup, 'ROOT', tmp_path)
    monkeypatch.setattr(Path, 'is_mount', lambda path: path == tmp_path)
    return dict(BT_MODE='production', BT_ACCESS='private', BT_ADMIN='a'*32,
                BT_STAGING_SECRET='b'*32, BT_DB=str(tmp_path/'competition.db'),
                BT_BACKUP_DIR=str(tmp_path/'backups'))


def test_first_start_and_restart(env):
    db = Path(env['BT_DB'])
    with pytest.raises(ValueError, match='explicitly'):
        startup.prepare(env)
    assert not db.exists()
    assert 'Initialized' in startup.prepare(env, initialize_new=True)
    before = db.read_bytes()
    assert 'existing' in startup.prepare(env, initialize_new=True)
    assert 'existing' in startup.prepare(env)
    assert db.read_bytes() == before
    db.unlink()
    with pytest.raises(ValueError, match='contains data'):
        startup.prepare(env, initialize_new=True)
    assert not db.exists()


@pytest.mark.parametrize('change', [dict(BT_MODE='staging'), dict(BT_ACCESS='invitation'),
    dict(BT_ADMIN=''), dict(BT_STAGING_SECRET='a'*32), dict(BT_DB='/tmp/demo'),
    dict(BT_BACKUP_DIR='/tmp')])
def test_config(env, change, tmp_path):
    with pytest.raises(ValueError):
        startup.prepare({**env, **change}, initialize_new=True)
    assert not list(tmp_path.iterdir())


def test_mount(env, monkeypatch):
    monkeypatch.setattr(Path, 'is_mount', lambda path: False)
    with pytest.raises(ValueError, match='mount'):
        startup.prepare(env, initialize_new=True)


@pytest.mark.parametrize('name', ['backups', 'competition.db-wal', 'competition.db-journal'])
def test_disk_not_empty(env, tmp_path, name):
    (tmp_path/name).mkdir()
    with pytest.raises(ValueError, match='contains data'):
        startup.prepare(env, initialize_new=True)


def test_corruption(env):
    db = Path(env['BT_DB'])
    db.write_bytes(b'broken database')
    with pytest.raises(sqlite3.DatabaseError):
        startup.prepare(env, initialize_new=True)
    assert db.read_bytes() == b'broken database'


def test_bind_mount(env, tmp_path, monkeypatch):
    from unittest.mock import mock_open
    monkeypatch.setattr(Path, 'is_mount', lambda path: False)
    record = f'52 33 8:1 /vol {tmp_path} rw - ext4 /dev/test rw\n'
    monkeypatch.setattr('production_storage.open', mock_open(read_data=record.encode()), raising=False)
    assert 'Initialized' in startup.prepare(env, initialize_new=True)
    assert 'existing' in startup.prepare(env)


def test_mount_must_match_exactly(env, tmp_path, monkeypatch):
    from unittest.mock import mock_open
    monkeypatch.setattr(Path, 'is_mount', lambda path: False)
    records = f'52 33 8:1 {tmp_path} {tmp_path}/sub rw - ext4 /dev/test rw\n'
    monkeypatch.setattr('production_storage.open', mock_open(read_data=records.encode()), raising=False)
    with pytest.raises(ValueError, match='not a mount'):
        startup.prepare(env, initialize_new=True)
    assert not list(tmp_path.iterdir())


def test_no_mount_list(env, tmp_path, monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(Path, 'is_mount', lambda path: False)
    monkeypatch.setattr('production_storage.open', Mock(side_effect=PermissionError), raising=False)
    with pytest.raises(ValueError, match='unavailable'):
        startup.prepare(env, initialize_new=True)
    assert not list(tmp_path.iterdir())
