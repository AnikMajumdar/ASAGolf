# ASA Golf: Validation of the 2025 Data Against Official Sources

Date: 2026-12-18. The comparison used the data stored in Neon, read-only.

## Sources

Clippd pages cannot validate the stored data, because they are its source. No official scorecard or results document for these two events was saved locally. The official UC Davis Athletics site (not Clippd) has round-by-round recaps for both events, linked from the 2024-25 schedule. I used the two final-round recaps, which were written by UC Davis Athletics:

| Event | Official source | SHA-256 (first 16) |
|---|---|---|
| 2025 Big West Championship (Clippd 234273) | https://ucdavisaggies.com/news/2025/4/15/womens-golf-karimanal-finishes-third-at-big-west-championships-aggies-finish-second-overall.aspx | `8b50b18fe4438d78` |
| 2025 Dr. Donnis Thompson Invitational (Clippd 232994) | https://ucdavisaggies.com/news/2025/3/26/womens-golf-karimanal-finishes-ninth-to-lead-the-aggies-at-the-dr-donnis-thompson-invitational.aspx | `b9db20792a19b2ca` |

Both were fetched on 2026-12-18 and are kept outside the repository. A recap gives the course par and yardage, the team's score and place, each round's team score, every UC Davis player's round scores and place, and narrative details such as which holes were birdied.

The recaps are an official secondary source and may themselves have been compiled from the live scoring. They are not an official scorecard.

## Results

| Check | Big West | Thompson |
|---|---|---|
| Course par | 72 = 72 | 72 = 72 |
| Course yardage | 6,315 = 6,315 | **5,993 stored vs 6,013 in recap** |
| UC Davis team finish | 2 = 2 | T11 = T11 |
| UC Davis team score to par | +17 = +17 | +16 = +16 |
| UC Davis team round scores to par | +6, +10, +1 match | +4, +5, +7 match |
| Player round totals (15 per event) | 15 of 15 match | **14 of 15 match** |
| Hole strokes sum to round totals | 15 of 15 | 15 of 15 |
| Birdies named in the recap narrative | 13 of 13 on the stated holes | 7 of 7 on the stated holes |
| Order of those birdies vs stored play order | matches (all started on hole 1) | matches (shotgun starts on holes 8 and 10) |
| Individual finishing places (not stored) | 4 of 5 match Clippd | 5 of 5 match Clippd |

Further checks against the narrative:
- Karimanal's round 3 at the Thompson Invitational is described as "four bogeys in her first seven holes". The stored round started on hole 8, and holes 8–14 contain exactly four bogeys. Assuming a start on hole 1 would have got this wrong. This independently confirms the starting-hole and play-order handling.
- Every recap round described as "even par", "+1", "−1" and so on matches the stored round total.

## Discrepancies

1. **Abby Leighton, Thompson round 2.** Stored 76; the recap lists 69-78-74. The recap's own total, +3, is only consistent with 76 (69 + 76 + 74 = 219 = +3; 69 + 78 + 74 = 221 = +5). The recap line is internally inconsistent, so the stored value is kept. No change.
2. **Royal Ka'anapali yardage.** The stored 18 hole yardages add up to 5,993; the recap says 6,013. A 20-yard difference could be a different tee combination or a typo. It cannot be resolved without the course's tournament scorecard. Par (72) agrees. Not changed; flagged.
   - **Search for an authoritative source (2026-12-18):** the official 2024-25 schedule links only Clippd live scoring for this event, and its official recaps link no results document. No authoritative tournament document is available from the approved sources. Clippd's hole yardages are the tournament's own scoring data, but they disagree with the recap. The coverage audit is in `docs/data-sources.md`.
   - **Status:** unresolved, kept as stored (5,993, the sum of the hole yardages) and flagged.
   - **Primary source (project manager, 2026-12-18):** the host school's official tournament scorecard. The host is the University of Hawaiʻi at Mānoa (the saved Clippd tournament record gives host type "SCHOOL", host "University of Hawaii at Manoa").
   - The discrepancy stays flagged until that scorecard, or another source the PM approves, confirms the tournament set-up. The stored value (5,993) is not changed by inference. If the scorecard confirms 6,013, the hole yardages themselves must be corrected from it, not just the total.
   - 2026-12-20: the PM does not have the scorecard, so the value stays 5,993 and flagged.
3. **Lauren Calderon's Big West place.** The recap says 24th and Clippd's leaderboard has T23. Individual places are not stored, so no stored data is affected.

No stored value was changed because of this validation.

## Still Missing

- **Hole-by-hole check:** an official hole-by-hole scorecard (or a result document with hole scores) from the tournament host. That would allow a full check of all 540 stored UC Davis hole scores and the 108 stored hole pars and yardages. The narratives confirm 20 specific hole scores and the play order.
- **Course set-up:** each course's official scorecard for the tees used, to settle the Royal Ka'anapali yardage.
- **Independent hole check:** none of this was taken from Clippd. Clippd's hole-statistics pages are rendered only in the browser, and collection is paused under its Terms of Service.

## Statistical Methods Review

A review of the analytics engine, made before building the API, found and fixed these issues (details in `docs/analytics.md`):

1. **Intervals from 2 clusters:** these used t on 1 df and were meaningless, for example a team "vs field" interval of −52 to +47 strokes. Intervals now need at least 3 independent clusters; with fewer, the estimate is reported as `insufficient` with no interval. Bounded metrics, such as the finish percentile, are clipped to their range with a warning.
2. **Start vs finish:** the comparison was confounded with hole difficulty.
   - **Big West:** every round started on hole 1, so the "final three minus first three" figure (−0.067 per hole) was entirely holes 16–18 against holes 1–3.
   - **Thompson:** hole averages alone account for −0.133 of its −0.289.
   - **Fix:** a new within-hole estimate compares the same hole played early and late, with hole and player fixed effects removed, and a CR1 interval by player. It is only identified by holes played in both positions. In 2024-25 only holes 8 and 9 at the Thompson Invitational qualify (30 scores): −0.75 strokes per hole, 95% CI −1.61 to +0.11. The data cannot yet show whether UC Davis plays its first or last holes better.
3. **Score vs field:** the baseline included UC Davis's own team; it now uses the other schools only. It remains a proxy, because only each team's best scores count. A true field scoring average per round would be a tournament-level aggregate with no player records. It is proposed as a future column and needs approval for the schema change.
4. **Repeated observations:**
   - Clustering by player handles repeated rounds and holes from one player. It does not handle conditions shared by all players in the same round. With 5 players and 6 tournament rounds, two-way clustering or mixed models would not be reliable yet.
   - A player's own averages treat rounds as independent, and the results now warn when those rounds share tournaments.
5. **Team result identity:** team results are now updated in place on their natural key, so their ids are stable. The API identifies them only by (tournament, school, team label).

Still valid:
- each UC Davis team round equals the best 4 lineup scores (97 of 97 rounds);
- the hole sums;
- paired within-round comparisons;
- cluster-robust intervals with t on k − 1 df once there are 3 or more clusters.

Small samples remain the main limitation. Nearly every interval is wide, and none of the 2024-25 comparisons supports a confident coaching conclusion yet.
