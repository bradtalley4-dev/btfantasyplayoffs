# Commissioner statistical review

Live estimates are provisional. After a game is reported or final, refresh its live records and run postgame reconciliation once nflverse publishes the weekly file. Either feed can be incomplete. Automated refresh and publication settings are unchanged.

## Review before publication

1. Open Statistics review. High priority includes touchdown signals, retained values, missing nonzero evidence and unmatched scoring records. The displayed point difference is live minus independent, using the competition's positional weights. Bonus amounts require a successful Super Bowl prediction.
2. A category warning means at least two related fields were populated across the game and the named field was absent throughout. Explicit zero counts as populated. Sparse event fields such as returns and interceptions are excluded from this heuristic. A missing whole group can escape detection. Inspect the coverage of both teams.
3. Open grouped player checks. Verify the NFL gamebook before accepting either source or entering a correction. Record a coverage review with a reason. This acknowledges the game warning only. Unresolved player corrections still block publication. A changed warning set requires renewed review.
4. Verify each touchdown against the scoring summary and play description. If two reports describe one play, enter the verified total in one category and dismiss the extra report. Confirm both categories only for independently verified plays.
5. For an unmatched player, verify the identity before approving a mapping. Postseason audit suggestions use unique unmatched surnames within a game and team. This is weak evidence. Check both IDs, full names and team histories. Approval is a separate permanent registry write affecting future seasons. Refresh after approval.
6. Preview publication again, review absent players and any remaining warnings, and record the reason for final publication. Confirming a correction for an already published record can immediately change official scoring. Preview-only decisions stay separate until publication.

## Historical investigations still requiring primary evidence

These are observations from the 2023–2025 audit exports. They are not official scoring rulings.

| Game | Observation | Check in the NFL gamebook |
| --- | --- | --- |
| 2023 Wild Card, Cleveland at Houston | Blake Cashman had 6 vs 4 solo tackles and 1 vs 0 tackles for loss. All 22 TFL discrepancies that season also had solo tackle differences. | Compare individual defense, special teams, miscellaneous tackles and play descriptions. |
| 2023 Divisional, Houston at Baltimore | Steven Sims had a punt return TD signal and a fumble TD signal. nflverse lists one special teams TD and zero defensive TDs. | Count distinct scoring plays. |
| 2024 Wild Card, Minnesota at Rams | Jared Verse had a recovery in both feeds and a fumble TD signal against zero nflverse defensive TDs. | Check the return and scoring summary separately from recovery credit. |
| 2025 Wild Card, Houston at Pittsburgh | Sheldon Rankins had the same recovery and touchdown disagreement. | Verify who scored and how the return was classified. |
| 2025 Wild Card, Houston at Pittsburgh | Leki Fotu had a provider sack, tackle for loss and solo tackle with no matched reference record. | Check participation, player ID, individual defense and sack attribution. |

The historical files are final snapshots. They cannot establish live latency, live accuracy or the cause of a discrepancy. Do not subtract tackles automatically or assume missing quarterback hits are zero.

## Storage

ReviewStore creates review_coverage if absent. One JSON payload per season and game stores current diagnostics and acknowledgments. Acknowledgments are also logged in audit. Existing scoring and archived records require no conversion. Older databases have no coverage warnings until a live refresh. The historical audit itself performs no competition writes.
