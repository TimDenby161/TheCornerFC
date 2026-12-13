# Line-up accuracy: does a learned chance of starting pick better predicted XIs?

**Registered 2026-12-13**, with `run.py`, before its results were read. Change record MC-0043.

## The question

The owner, 2026-12-13: the predicted line-ups get about 8.7 starters right out of 11 in the live
record; can they be made much more accurate? Today each team's XI is the keeper and ten
outfielders with the most minutes over its last 5 matches with data, placed into its usual
formation by minutes x role fit, less the injury list. Every one of those matches counts the
same, so a player dropped last week still ranks high and a regular back from injury (no minutes
in the last 5) is left out: Chelsea's XI kept Penders in goal on 1 December after Martínez was
back.

**What was already seen.** Before this registration, on 2026-12-13, an exploratory replay on
staging's copy of the data (league matches to 2026-10-11, a simplified copy of the current rule
without formations) compared the current rule with a recency-weighted count of starts and a
logistic model of similar features, over every period here including the test period. It found
the logistic model ahead by about 0.6 correct starters, and that balancing positions by a coarse
G/D/M/F count made it worse. So the test period is not fresh: a pass here is a strong lead, and
the proof is the live line-up record (`evaluate lineups`) after release.

## The candidate

Each player who played or started for the team in its last `START_HISTORY` = 20 matches with
data, has not played for another club since, and is not on the fixture's injury list, gets a
chance of starting: a logistic model over `START_FEATURES` (`player_ratings.start_features`):
started the last match; share of starts in the last 2, 5, 10 and 20; minutes in the last 5 over
450; substitute appearances in the last 5; started the last match but went off before 60
minutes; on the injury list in any of the last 3 matches; days since his last start (capped at
60, over 60). The XI is picked by that chance instead of minutes, either

- **slots**: chance x role fit into the usual formation, as minutes are today, or
- **plain**: the best keeper and the ten best outfielders by chance.

The weights are fitted on the training period only, and the release uses those weights as
fitted.

## Periods

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Train | 2021-07-01 to 2023-06-30 | The weights are fitted here and nowhere else |
| Validation | 2023-07-01 to 2024-06-30 | slots or plain is chosen here (higher mean; a tie goes to slots) |
| Test | 2024-07-01 to 2026-12-12 | Read once: the chosen rule against the current one |

Scored team-matches: finished league matches with exactly 11 recorded starters, where all three
runs give a full predicted XI. The XIs come from production's own routine
(`compute_player_ratings`, writers stubbed), so formations, eligibility and injury lists are as
live, except that historical replay uses the stored injury lists as they stand today.

## Measures

- **Primary:** mean correct starters out of 11, chosen rule against current, on identical
  team-matches in the test period; paired bootstrap over UTC ISO weeks, 2,000 draws, seed
  20261213, 95% interval.
- Secondary: the share of team-matches whose predicted keeper started; the same on validation
  and, in-sample, on train.

**Release criterion:** the chosen rule is ahead on test with a 95% interval above zero. A pass
goes to the owner; nothing is released by a result alone.

## Late team news (released with it, judged live)

The match-day run already refreshes the injury lists of fixtures in its 3-hour window. With this
change it also re-picks a team's XI there when its exclusions have moved since the last rebuild
(`player_ratings.repick_lineups`), from that rebuild's own candidates and chances, so no player
history is read and no API call is added. Its effect is judged by the live line-up record by
hours to kick-off, not by this replay (stored injury lists cannot say when a report arrived).

## Cost

No API-Football calls. The rebuild reads what it reads today. A re-pick reads the excluded list
of the latest snapshot for each team in the window (a few hundred bytes each), and the full
inputs only for a team whose exclusions moved; it writes 11 predicted_lineups rows, one
fixture_team_ratings row and one snapshot per re-pick. Snapshot inputs grow by each candidate's
roles and label and the excluded candidates (about 1-2 KB a snapshot).
