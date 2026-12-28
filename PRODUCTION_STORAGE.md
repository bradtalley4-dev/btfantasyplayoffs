# Production storage (not activated)
Keep staging on the existing free service. For production, provision a paid service with a persistent disk mounted at /var/data. Keep the existing staging and admin secrets configured initially; production remains behind the staging login until public access is explicitly designed and tested. Set BT_MODE=production, BT_DB=/var/data/competition.db, BT_BACKUP_DIR=/var/data/backups, BT_BACKUP_INTERVAL=3600, BT_BACKUP_KEEP=168. Do not set BT_DEMO=1.

Before serving traffic, use a maintenance shell with the application stopped to initialize a genuinely new database: `python production_storage.py initialize /var/data/competition.db`. This refuses to overwrite any file. Alternatively restore a verified real competition backup to that path offline. Never use the fictional staging backup for production. Run `python production_storage.py verify /var/data/competition.db` before starting. The application refuses startup if the mount or database is missing, the schema is incomplete, integrity or foreign key checks fail, or fictional data is detected. Actual Render mount and initial provisioning workflow still need validation; do not activate production mode yet.

For recovery, stop all database writers, preserve the existing database and any SQLite sidecar files separately, verify a candidate backup, restore to a new file using the SQLite backup utility, verify it, then install it at the expected path before restarting. Keep independent encrypted copies outside Render. Local hourly backups share the primary disk and are not independent. Monitor disk space; 168 snapshots is a count limit, not a capacity guarantee.

## Launch checks

- On an isolated service with the intended disk type, confirm the mount survives a restart. Run two scheduled backups and confirm new timestamps, free space and permission to create hard links in the backup directory. The worker publishes a checked database via a hard link. An interrupted run may leave a private `.bt-pending-*` directory. Never use it as a recovery point.
- Check the newest completed snapshot by restoring it. The dashboard counts matching filenames, including older snapshots created before atomic publication. A recent timestamp alone cannot prove recovery.
- Follow [offsite setup](OFFSITE_BACKUPS.md). Verify the actual private bucket by downloading and restoring a fresh encrypted object with the separately stored key. Record the object name, snapshot time, restore duration and result privately. Repeat after storage or key changes. Retain keys for all retained backups.
- Check worker failures and backup age after each round. With hourly local and daily offsite schedules, losing the whole disk can cost up to a day of changes even when daily uploads succeed. Failed jobs can extend that window.

## Offline recovery drill

Use a private directory with a new destination for each attempt. For a local snapshot run `python backup.py snapshot.db candidate.db`. For a downloaded encrypted object supply BT_BACKUP_KEY privately and run `python encrypted_backup.py restore snapshot.enc candidate.db`. Run `python production_storage.py verify candidate.db` for production data. Fictional rehearsal data intentionally fails this last check.

Before reopening access, compare the restored season, entry count, receipts, drafts, roster visibility, published scores and corrections against independent records. Reconcile activity since the snapshot, especially revoked or replaced links that a rollback could reactivate. Keep the original database and its sidecars together away from the replacement. If validation fails, keep writers stopped and try an earlier verified copy. Never share a database, invitation URL or key in screenshots or chat.
