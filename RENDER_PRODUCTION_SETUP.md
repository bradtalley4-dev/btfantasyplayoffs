# Separate Render production service

Preparation only. Verify pricing and obtain approval before provisioning. Leave staging on its own service and branch.

1. Create a single Docker web service using the reviewed release from a dedicated production branch. Disable automatic deployment. Use the repository Dockerfile, default command and health path `/healthz`. Confirm the release contains the invitation controls from `2de1557`.
2. Attach a persistent disk at `/var/data`. Start with 1 GB if available and monitor free space. Keep production secrets independent of staging. Set these nonsecret values.

```dotenv
BT_MODE=production
BT_ACCESS=private
BT_DEMO=0
BT_DB=/var/data/competition.db
BT_BACKUP_DIR=/var/data/backups
BT_BACKUP_INTERVAL=3600
BT_BACKUP_KEEP=168
```

3. Set independent random ASCII secrets in Render for BT_ADMIN and BT_STAGING_SECRET, at least 32 characters each. Keep the initial login private. Configure [encrypted independent storage](OFFSITE_BACKUPS.md) and keep a separate recovery key.
4. For a genuinely new disk only, temporarily set **Docker Command** to `python initialize_production.py --initialize-new`. Leave Pre-Deploy Command empty. This runs at runtime with the disk mounted. The script checks private production settings and the mount, requires an empty disk except for lost+found before creation, and verifies any existing database without overwriting it. A persistent marker prevents creation after a partial attempt or database loss on the same disk. If initialization fails, inspect logs and preserve the disk. Never remove the marker to retry.
5. Once healthy, clear Docker Command and redeploy the same revision immediately. Leaving the override in place could initialize a replacement blank disk. Confirm the normal startup succeeds before creating a season. For recovery always restore offline with the override cleared.
6. Check health, the anonymous login challenge, commissioner access, restart persistence, two local snapshots and a real encrypted restore. Use isolated trial data for [access acceptance checks](PRODUCTION_ACCESS.md). After approval, switch BT_ACCESS to invitation on the production service alone. Verify HTTPS, private link replacement, season isolation and absence of rehearsal tools before distributing links. Roll back to private mode if any check fails.
