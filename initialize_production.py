"""Explicit first deployment on a new, private production disk."""
import argparse
import os
import sys
from pathlib import Path

from production_storage import initialize, verify

ROOT = Path('/var/data')


def prepare(env, *, initialize_new=False):
    if env.get('BT_MODE') != 'production' or env.get('BT_ACCESS') != 'private':
        raise ValueError('Private production mode required')
    keys = [env.get(name, '') for name in ('BT_ADMIN', 'BT_STAGING_SECRET')]
    if keys[0] == keys[1] or any(len(k) < 32 or not k.isascii() or k.strip() != k for k in keys):
        raise ValueError('Use separate production credentials of at least 32 ASCII characters')
    db = ROOT / 'competition.db'
    backups = ROOT / 'backups'
    if env.get('BT_DB') != str(db) or env.get('BT_BACKUP_DIR') != str(backups):
        raise ValueError('Check production database and backup paths')
    if ROOT.is_symlink() or not ROOT.is_mount():
        raise ValueError('Expected persistent mount /var/data is absent')
    if backups.is_symlink() or (backups.exists() and not backups.is_dir()):
        raise ValueError('Unsafe backup path')
    if db.exists() or db.is_symlink():
        verify(db)
        return 'Verified existing production database'
    if not initialize_new:
        raise ValueError('Missing production database. Restore it or explicitly initialize a new disk.')
    if any(p.name != 'lost+found' for p in ROOT.iterdir()):
        raise ValueError('Disk contains data. Inspect the disk and restore offline.')
    # Claim the disk before any SQLite writes. Never retry a partial initialization.
    (ROOT / '.bt-initialized').touch(mode=0o600, exist_ok=False)
    initialize(db)
    return 'Initialized and verified new production database'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--initialize-new', action='store_true')
    args = parser.parse_args()
    print(prepare(os.environ, initialize_new=args.initialize_new), flush=True)
    os.execv(sys.executable, [sys.executable, 'start_staging.py'])
