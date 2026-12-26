# League tools

The production page embeds league.js at server startup. Ship the script with production.html. Restarting the server interrupts in-memory work, so schedule a staging deploy outside rehearsals.

## Season setup

1. Back up SQLite before upgrading. Startup creates league_player, league_message and league_reaction and an index if absent. Old pools stay intact. Older pools may have reference averages without weekly details or roster status.
2. Verify the playoff field and roster snapshot week. Review identity and position exceptions, reserve designations and exclusions before approving the pool. Practice squad players are excluded by default. Restore only verified promotions. Verify later roster changes separately. The pool is a snapshot.
3. Under Commissioner → Competition → Availability and research, refresh weekly scores and check sample players with known box scores. Only regular-season rows linked by player ID count. A traded player's prior games use the current pool position. Partial scores include reported fields only. A missing week is excluded. Last three and five use up to that many most recent scored games.
4. Check injury report coverage and week against current team reports. Refresh timestamps show local import time. Unmatched players retain previous designations. Save an explicit flag, clear it manually, or select Use provider to release a manual choice. Availability never blocks selection or changes locked entries.
5. Optional hourly injury checks require BT_INJURY_SEASON set to the four-digit competition year at startup. Leave unset until source freshness is verified. Checks stop when submissions close. No automatic weekly research refresh is scheduled.

## Chat

Use an individual invitation link for participant access. Commissioners connect in the commissioner panel first. General is open to the season's invitees. Only commissioners post announcements, pin or remove messages. Each room supports ten pins. The open chat checks every 15 seconds while visible. New indicators are browser-local. Archived rooms are read-only. Messages are part of database backups. Avoid posting secrets or invitation links.

## Staging checks

Use fictional invitations in separate browser profiles. Check invite isolation, replies, reactions, announcements, moderation and an expired invitation. Compare weekly scores and status labels on desktop and phone, then leave and reopen an unfinished entry. Verify locked receipts remain locked and standings are unchanged. Native pickers may display abbreviations without color.

## New competitions from 2026

The Rules page uses one point value per statistic. Receptions, solo tackles and assists earn 1 each. Sacks and defensive interceptions earn 10 each. Forced fumbles and passes defended earn 8 each. Tackles for loss earn 3, QB hits and recoveries earn 4 each. Thrown interceptions remain −2. Events stack independently. Existing saved scoring configurations and archived rules are preserved.

Travis Hunter uses one roster ID with WR and DB eligibility. A standard offensive selection counts against the WR quota. A defensive selection fills a defensive slot. His scoring includes both sides in either slot. Resolve duplicate identities before publishing a pool.

Use the staging historical preview to inspect forced-fumble coverage from nflverse (def_fumbles_forced). The postseason audit compares available BALLDONTLIE observations (forced_fumbles or fumbles_forced) against nflverse. Never infer a force from a recovery or a fumble lost. Check positive events against gamebooks before relying on the field. The historical preview and audits do not write competition scores.
