# Production access plan

**Access policy:** keep each season private, including after reveal. Participants use their existing personal link without a shared password. A forwarded link gives the holder the same access. Anyone needing stronger identity assurance should require an additional verified sign-in before issuing real invitations.

## Configuration and rollback

The default `BT_ACCESS=private` keeps Basic authentication. For an isolated production trial set `BT_MODE=production`, `BT_DEMO=0` and `BT_ACCESS=invitation` with a fresh random ASCII `BT_ADMIN` of at least 32 characters. The production disk and verified database remain required. Invitation mode bypasses Basic authentication even if the staging secret is present. Keep a distinct private login secret available for rollback. Use HTTPS. Never place credentials in query strings.

Open the root address to sign in as commissioner. Participants open the original #invite link after each reload. Participants can read their season's revealed results, including its dashboard after archival. The multi-season History page is commissioner-only. To roll back, restrict incoming traffic, restore private mode with a separate strong BT_STAGING_SECRET, restart and confirm the Basic challenge before reopening.

## Default private boundary

In private mode the Docker entry point requires both secrets. The HTTP handler applies Basic authentication before serving the page and competition APIs. Several reads, including the catalog, dashboard, standings and public roster routes, rely on this outer gate. Reveal currently makes submitted rosters visible to site viewers. Keep the gate until the checks below pass. Do not remove BT_STAGING_SECRET to launch.

## Proposed permissions

| Visitor | Allowed access |
|---|---|
| No credential | Minimal invitation instructions, sign-in form, static assets and minimal health status |
| Current invite, before reveal | Own identity, own draft and receipt, same-season rules, player research, pool, schedule and chat. Submit once while open. |
| Current invite, after reveal | Same-season standings and submitted rosters in addition to the above. Draft and submission locks remain in force. |
| Commissioner | Separate credential for invitations, season setup, moderation, backups, publication and corrections. Preserve existing reveal and archive constraints. |

No anonymous season directory or archive. An invitation for another year grants no access to this season. A participant with a valid invitation can follow the league after reveal even if they missed submission. Show that policy before invitations go out.

## Design and operating requirements

1. Leave staging and default private startup unchanged. Add an explicit production-only invitation mode, reject invalid configuration, require the production database checks and a unique commissioner credential. Disable all practice, rehearsal and browser-test actions in production.
2. Authorize requests centrally before reading league data. Allow only the anonymous routes above by default. Resolve the current invitation digest on every request. Derive the season from that identity and check all path and body identifiers. Scope the catalog to the authorized season. Require commissioner authorization on every admin route. Apply reveal checks to dashboard, public rosters, standings, previews, exports and archive views. Return generic failures without confirming names or season existence.
3. Serve over HTTPS. Read the private link from the URL fragment, remove it from the address bar with history replacement and keep the token in page memory. Tell participants to retain the original message and reopen it after refresh. Keep credentials out of query strings, logs, analytics, persistent browser storage and error reports. Retain no-store, no-referrer and framing protections. Clear private views on sign-out and revalidate on browser back navigation.
4. Load league data only after authorization. Provide a separate commissioner sign-in with an in-memory credential and explicit sign-out. Keep admin and participant identities separate. Rate-limit failed authentication and chat, test behind the hosting proxy, and verify that teammates sharing a network can still submit.
5. Follow [invitation recovery](COMMISSIONER_INVITATIONS.md) for forwarded links. After a database rollback, reconcile revoked links before reopening access. Use [storage recovery](PRODUCTION_STORAGE.md) for the restore drill.

## Acceptance checks before inviting anyone

Use disposable data, two participants in one season, a third in another season, and a separate commissioner browser. Check API responses as well as page visibility.

- [ ] Anonymous, malformed and replaced credentials expose no league data. Check every read route including season lists, updates, research, scoreboard and archived results. New routes fail closed.
- [ ] Opening a private link needs no shared login. Confirm mobile resume, refresh instructions, back navigation, logout and absence of secrets in request URLs and logs.
- [ ] Participants cannot see one another's drafts or receipts, access another season, post announcements, fetch backups or perform admin actions. Verify chat membership again after link replacement.
- [ ] A replaced link stops working in an already open tab on its next request. The replacement preserves drafts or the locked receipt. Repeating submission cannot alter it.
- [ ] Deadline and closure block submissions without revealing picks. Reveal exposes only submitted entries to authorized season viewers. Verify preview, archive and direct API responses.
- [ ] Verify production rejects practice routes and missing secrets. Recheck staging Basic authentication and rehearsal behavior. Validate storage persistence and actual off-site restore before release.

If a check fails, keep private access enabled. If a problem appears after launch, restrict traffic, preserve the database, rotate affected credentials and verify access again before reopening.
