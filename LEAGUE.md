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

## BALLDONTLIE availability

Under Commissioner → Competition → Availability and research, use **Preview BALLDONTLIE matches** to compare the current feed with the latest available league-wide nflverse weekly roster. Preview works from a fictional season and saves nothing. Check the roster week, report dates, sample matches and Review list. The actual competition includes fewer players.

**Apply BALLDONTLIE injuries** fetches a fresh feed for the current NFL season (March through February) and matches against the actual player pool. Review the saved feed after applying. Use **Last saved injury report** to see the latest successful import, including exceptions. A unique normalized name on the same team is required. A missing suffix on one side and DL/LB differences are allowed and noted. Different explicit suffixes and duplicate candidates require review. Existing reviewed identity links can veto a match. Commissioner flags and manual clears always win. IR-R is a provider code and makes no promise of a return. PUP-R and NFI-R display as PUP and NFI.

Use the search and team filters to inspect the groups. Check outside-pool names for unexpected spelling differences. Confirmed reserve means the roster supports reserve membership only. Older provider details stay unpublished. Temporary reports expire seven days after the provider timestamp. Reserve and suspension reports expire after 30 days. Missing or rejected matches fall back to the existing roster and nflverse information. A failed download or zero accepted matches leaves the saved feed intact. The separate nflverse injury refresh uses import time for temporary flag expiry. Verify its report week before use.

After verifying coverage, set BT_BDL_INJURY_SEASON to the competition year to opt into six-hour checks during open submissions. This uses BT_BDL_API_KEY and is independent of BT_INJURY_SEASON. Leave both unset for manual updates. The saved feed is separate from scoring and entries.

## Reserve and forced-fumble checks

Expand **Reserve code comparison** in the injury preview to see nflverse reserve codes and the corresponding BALLDONTLIE reports across all teams. The roster total includes players without an injury match. Counts describe observed reports and cannot establish official code definitions. Generic RES stays in place when the only supporting report is stale.

On staging, use **Check forced fumbles** on a completed rehearsal that reached Final. This fetches fresh postgame statistics and looks for nflverse regular-season records for the same year, week and matchup. Player comparisons use a unique normalized name within the team. Check these identities manually. A missing weekly file can be retried later. Older rehearsal exports cannot show whether a raw provider field was absent or null. New samples include forced_coverage, and the postseason audit includes the same breakdown. A raw field containing "forc" is only a candidate. Only the two existing scoring aliases participate in scoring. Missing data does not mean zero.

## Staging postgame timing

New staging rehearsals check the nflverse weekly file every 15 minutes after the provider first reports Final or Final/OT, until monitoring stops or its deadline is reached. In Live Game Rehearsal, refresh status to see the first observation of records for both teams, the latest attempt and the last available comparison. First observation is an upper bound on availability, subject to polling, outages and restarts. It does not establish when corrections are final. Previous rehearsals cannot recover that timestamp.

The report compares available scoring fields for unique team and normalized name pairs against the most recent postgame sample. Missing values stay unavailable. The list includes differences involving nonzero values on nflverse rows, including unmatched nflverse players. Review touchdown candidates separately. Results are stored only in the rehearsal database and exported under verification. No score or review record is published.

New roster imports provisionally interpret R01 as IR, R04 as PUP and R48 as IR-R. These are observed associations. Unconfirmed reserve codes remain RES. An incompatible current report goes to review. Commissioner choices take precedence.

## Participant entry rehearsal

On staging, open Commissioner → Competition → Availability and research → Start entry rehearsal. Keep the commissioner tab open. Open Practice Alex and Practice Jordan in separate tabs. Each private link resumes its own draft or locked receipt. The links share one temporary chat and expire after two hours or on server restart. Starting another rehearsal creates a separate pair. Up to five pairs can be active.

The roster comes from the 2025 Week 18 historical preview and uses the 2026 scoring rules. Availability is historical. Try Travis Hunter in either role, verify the other slot disables him, choose 14 standard offensive players (3 QB, 4 RB, 5 WR, 2 TE), 14 defenders, four Power Players and both conference champions. Wait for Draft saved before reloading. Confirm the injury warning and review the receipt after submission. Send a message as Alex and check it as Jordan. No invitations are sent externally and no picks, chat or scores enter the competition database.
