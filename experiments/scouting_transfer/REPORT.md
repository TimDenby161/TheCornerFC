# Which measures persist after a change of club?

The 14 December 2026 local league cache yielded 1,036 outfield players with a qualifying change of club since 1 July 2024. Among the actions tested, pass completion and successful dribbles per 90 had the strongest associations between spells. Goals and assists had weaker associations. These are descriptive correlations, not estimates of talent or accuracy.

| Measure | Players with both measures | Pearson correlation after centring by role |
|---|---:|---:|
| Pass completion | 1,036 | 0.638 |
| Successful dribbles per 90 | 956 | 0.637 |
| Key passes per 90 | 1,013 | 0.528 |
| Pass attempts per 90 | 1,036 | 0.509 |
| Tackles per 90 | 1,035 | 0.488 |
| Duel win percentage | 1,033 | 0.446 |
| Shots on target per 90 | 900 | 0.363 |
| Interceptions per 90 | 999 | 0.322 |
| Goals per 90 | 554 | 0.217 |
| Assists per 90 | 972 | 0.203 |

Run `python experiments/scouting_transfer/run.py .cache` against a trusted local pipeline cache. The script reads recorded appearances and fixture dates offline. Use the same cache snapshot to reproduce the figures.

For each player we took the first qualifying switch between consecutive observed clubs, up to 365 days apart, with the same main starting role group and at least 900 minutes on each side. We used up to 20 appearances within 540 days on either side of the first new-club match. The two windows cannot overlap. We subtracted the group mean on each side before calculating the pooled correlation. Completion needs 100 passes and duel win rate needs 50 duels in both spells.

A switch can be a loan or a gap in coverage. Players who did not earn enough minutes at their new club are absent. For each measure we excluded windows with no recorded values for that field. This can exclude players with no goals when the feed records blanks, so the goal estimate in particular needs caution. Other blank event entries count as zero. Tactics, opposition, selection and the data provider can all affect the results.

This test examines actions rather than the multi-season Ability estimate. The separate [club strength experiment](../player_club_strength/REPORT.md) found no clear predictive case for replacing the club adjustment. Keep the two views separate so scouts can judge the team context alongside the actions.
