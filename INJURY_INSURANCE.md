# Injury Insurance commissioner guide

Open **Commissioner → Competition → Injury Insurance**. The controls require a submitted entry and a game on the season scoreboard for a swap. Check each matchup before game day. When a schedule import supplies a date and time, the site interprets it as Eastern time. The commissioner can set a missing kickoff or correct a future kickoff before the first decision. Verify your browser’s displayed time zone. A postponed game or a reschedule after decisions have been recorded requires commissioner review. The site never silently moves a deadline after a request.

## Wild Card weekend

1. Tell participants to open their private link and go to **Submit entry → Injury Insurance**. A submitted entry qualifies even while other participants are still building theirs. They select the game, current pick and replacement and send a request. A revised website request before kickoff replaces the previous one. They can also text, email or call with both names.
2. Verify that the original player was officially ruled OUT before scheduled kickoff. An official late scratch qualifies even after the inactive list is released. Verify the replacement was active. A questionable designation alone is insufficient. The commissioner certifies these facts. The site does not verify the official inactive list.
3. Choose the game. Website requests appear under **Pending requests**. Check the exact players and request time and approve or decline. If the request came by phone, email or text, choose the participant, find their original selection and record the requested replacement, source and actual receipt time. Keep the original message or call record.
4. The server closes website requests at scheduled kickoff and requires an earlier receipt time for calls, emails and texts. You may process timely requests after kickoff. For a 1 PM kickoff, an official OUT announcement at 12:55 PM and a request at 12:59 PM qualify for later approval. A request at 1 PM is too late. Resolve the queue before beginning later rounds. A conflicting later insurance approval blocks a retroactive swap.
5. The approved replacement becomes the permanent pick in that slot. The system rescores from existing stats, preserves predictions and logs the decision. Participants can refresh their decisions to see the change. No automatic credit applies in this round.

## Divisional round through Super Bowl

After entries close, select the matchup and the injured player. Confirm an injury absence and that the player was eligible at the original deadline or later returned to play. Check official information before approval. No coverage for elimination, healthy scratches, suspension, a prior continuing absence at entry lock, or an injury during the current game. A first-round bye alone does not prevent coverage.

Approve once per injured player per game before kickoff. Affected participants see an in-site reminder on the standings and can use **Submit entry** to select a teammate or accept the default. No email or text is sent. A participant can revise the selection until kickoff. The original player returns the next round. Each later absence needs a new approval.

Offense must stay on the same NFL team and at the same position. Any defender on that NFL team can replace another defender. Players already on the roster or used in another replacement cannot be selected twice.

The base credit is half the regular-season average, rounded to hundredths and floored at zero. Use the player’s own recorded average even for a short season or partial data. Only when no player average exists, use the mean of complete averages from players at that position in the playoff pool with at least four recorded games. If no reliable average exists, refresh research data before trying again. The base amount freezes on approval. Power slots multiply points by 1.25 and correct Super Bowl predictions earn the normal bonus. Individual NFL stats remain unchanged.

## Rehearsal

Use a disposable season with two submitted participants. Check a cross-position defensive swap, an invalid same-team offensive position, a duplicate pick, an approval after kickoff, an automatic credit and a different participant choosing a replacement. Confirm the roster totals agree with the provisional and official standings once the same statistics are available. Run the automated cases with `BT_DEMO=0 python -m pytest -q test_insurance.py`.
