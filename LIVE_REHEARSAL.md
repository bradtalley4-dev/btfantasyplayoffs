# Thursday game rehearsal

On staging, open Commissioner → System & diagnostics → Live Game Rehearsal. Enter the NFL season and regular-season week, choose Find games, select the matchup and confirm Start monitoring. Start on game day within 24 hours of kickoff. Check that the correct matchup shows as running. A pregame check can return no players. The browser can then close.

One server worker checks the weekly schedule and player statistics every five minutes. It stops 12 hours after first observing Final or Final/OT, or 48 hours after Start, whichever comes first. Stop monitoring ends collection early and keeps the data. Changing season in the competition dashboard does not change the monitored game.

Return to the same panel on Friday and download JSON. A running report contains the samples saved so far. Download again after completion for the entire postgame period. Starting a sixth session expires the oldest of the previous five reports.

## Operations

The staging service must stay awake, have a configured BALLDONTLIE key and have a writable persistent disk. There is no client heartbeat, external wake-up service or automatic game selection. Each check normally needs at least two API requests plus pagination and retries. Other diagnostics share the account quota. Failed checks are recorded and the next interval retries. Restarting the app resumes an active session from the separate SQLite file at BT_DB with .rehearsal.db appended. Missed intervals cannot be reconstructed. The recorder leaves existing competition automation settings alone and never publishes statistics.

## Reading a report

Samples are in chronological order. The at field is the UTC Unix time at the start of each check. An error can affect the schedule or statistics independently. The game field holds the returned status and scoreboard when available. Records indicates the player count for that check.

For each nonempty snapshot, remove disappeared IDs and apply player_updates by ID, replacing each changed player's full record. The first nonempty sample establishes the baseline. Empty samples and failed statistics checks do not erase it. Changes list player ID, field, old value and new value. Numeric strings preserve precision and null indicates unavailable. Missing counts include fields that may be inapplicable. Touchdown signals are candidates for review. Neither the samples nor the collection timestamps establish exact play times or official scoring accuracy.
