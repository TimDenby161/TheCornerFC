# Fantasy points: playing time from the line-up model as well

**Registered 2026-12-23**, with `run.py`, before its results were read. Change record MC-0113.

## The question

The fantasy model and the line-up model each give a player a chance of starting, from different
inputs: fantasy uses his last ten league matches with older ones counting less; the line-up model
(`experiments/lineup_accuracy`) uses his last match, his last 2, 5, 10 and 20, his minutes, an early
substitution, recent injury lists and the days since his last start. Do the two together predict
minutes, and so points, better than fantasy's own?

**What was already seen.** On 2026-12-23, before this registration, an exploration on the same frozen
history measured the current model's points error, split by minutes played, on the test period, and found
that playing time holds most of the error a better model could remove. The line-up model's weights were
chosen in MC-0043, whose test period overlaps this one. No blend of the two had been computed.

## The candidate

logit P(start) = w x logit(line-up chance) + (1 - w) x logit(fantasy chance), chances held within 0.001 to 0.999.
The chance of coming on when not starting, minutes as a starter and as a substitute, and everything
else are unchanged; goals and assists are shared out again by the new minutes. A player on the
fixture's injury list, or not in the team's last 20 league matches, keeps fantasy's own chance.

The base is fantasy v1.2's form (the last whose inputs are frozen for these seasons) fitted on the
training period only. The line-up weights are production's, fitted on the same period.

## Periods

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Train | 2021-07-01 to 2023-06-30 | the base model's parameters |
| Validation | 2023-07-01 to 2024-06-30 | w from 0.25, 0.5, 0.75, 1: lowest squared error of expected minutes |
| Test | 2024-07-01 to the end of the frozen inputs (2026-09) | read once |

## Measures

All paired on the same player-matches, 95% intervals from 2,000 draws of whole rounds, seed 20261223.

- **Primary:** squared error of expected minutes, blend minus base.
- **Also required:** squared error of expected points no worse (its point estimate at or below 0).
- Reported: log loss of P(start) and P(play); mean absolute error of points, over all players and those
  who played an hour. Absolute error is not a criterion: it rewards forecasting the typical score
  rather than the expected one.

**Pass rule:** the primary interval wholly below 0, and points squared error no worse.

## Limits

- League matches only: the live line-up model also sees cups and Europe.
- Stored injury lists have no arrival times, so late team news cannot be tested here. Only live
  rounds can: a live protocol follows from the snapshots both models already store.
- Points are rebuilt from match statistics, without defensive contributions.

## Cost

None: no API calls, no database reads, no new stored rows.
