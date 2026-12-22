# A goalkeeper change as a feature in A18's trees

**Registered 2026-12-22, before `run.py` was run on any data.** An offline experiment on two frozen
read-only extracts of production taken on 2026-12-22: the research frame
(`experiments/research_frame/inputs.json.gz`, cut 2026-10-12) and the player appearances
(`experiments/club_level_speed/inputs.json.gz`). Nothing live changes whatever it finds. Change
MC-0103, from the research queue's I-014.

## Why this candidate

A first-choice goalkeeper missing may change goals conceded more than most single absences. A18's
44 features see the club rank, recent results against the base model, shot and xG averages, rest,
manager and the count of missing players (`home_missing`, `away_missing`), but nothing about who
keeps goal. Related, and named so this is not a repeat:

- **MC-0001** left the goalkeeper line out of the base model's line-up term because it made
  predictions worse.
- **MC-0006** chose a goalkeeper weight of zero on validation, and found that even the actual
  XI in place of the predicted one adds only 0.0005 log loss: the ceiling for any line-up input
  is small.
- **MC-0039** found the model's error does not move with the number of line-up changes.

Those were linear terms in the base model. This asks whether A18's trees, which can find an
interaction (a change of keeper mattering only when the stand-in is much weaker), get anything
from it. The prior is weak.

## What is known before kickoff

The starting XI is published about an hour before kickoff; A18's predictions are made nightly and
on match days, mostly before that. So the **candidate uses only what is known days before**: the
keeper who started the club's last recorded match. A second arm using the keeper who actually
started (known about an hour before) is reported as a **ceiling only**, on the final period, and is
not part of the pass rule.

## Features (each side, from matches that kicked off strictly before the fixture)

From the player appearances (league matches of the player leagues, 2020 onwards): each club's
recorded goalkeeper starts in kickoff order, and each keeper's API-Football match rating in every
start. The player rank at each date is not in the extracts (only today's rank, which would leak),
so a keeper's quality is the stand-in below, and the design says so.

- **Usual keeper U**: the most frequent starter in the club's last 10 recorded keeper starts (a
  tie goes to the one who started most recently).
- **Expected keeper E**: the keeper who started the club's last recorded match.
- **Quality q(k)**: keeper k's mean match rating over all his starts before the fixture (any club),
  shrunk towards the mean keeper rating of starts before 2021-07-01 with 10 pseudo-starts:
  q = (sum + 10·mu) / (n + 10). Starts without a rating are skipped.
- `gk_changed` = 1 if E ≠ U, else 0.
- `gk_gap` = q(U) − q(E) (positive: the expected keeper is weaker than the usual one).
- `gk_starts` = E's starts before the fixture, capped at 100.

All three are missing (NaN, which the trees handle) for a side with fewer than 3 recorded keeper
starts before the fixture. Six features in all: `h_` and `a_` of each.

**Ceiling arm**: the same features with E replaced by the keeper who actually started the fixture,
where recorded (otherwise E).

## Baseline and candidate

Both are A18's recipe exactly as `experiments/architectures/chosen.json` fixed it, refitted
walk-forward on identical matches by the same code as `experiments/gap_ratings/run.py` and
`experiments/pi_ratings/run.py`. A18 is the live match model since 2026-12-22, so A18 is the
baseline.

| | Features |
|---|---|
| **Baseline: A18** | `chosen.json`'s 44 features |
| **Candidate: A18 + keeper** | the same 44, plus the six above |

Nothing else differs: the same matches, blocks, settings and seed. The trees are not re-tuned.
Nothing in the features is tuned (10 pseudo-starts and the windows are fixed here).

## Periods

As the research frame, `gap_ratings` and `pi_ratings`: development 2021-07-01 to 2024-06-30, the
trees' selection window from 2022-07-01; final 2024-07-01 to 2026-10-11, scored once. Walk-forward
throughout.

**The final period is spent**: many registered candidates have been scored on it. Nothing about
keepers in A18 has been looked at in any period before this registration, but a pass here is a
lead, not proof; the proof would be a prospective test, registered separately.

## Measures

Candidate against baseline on identical matches (the scored final matches):

- **Primary:** mean three-outcome log loss, candidate minus baseline, with a paired bootstrap over
  ISO weeks (2,000 draws, seed 20261012), at 99% and 95%. The 95% interval is the one written to
  the register's summary.
- Brier, ranked probability score, accuracy, calibration (`frame.compare`); by season; by
  competition with 300 or more matches; leagues against cups.
- The five goal markets as a guard.
- The matches where either side's expected keeper is not its usual one, separately.
- Coverage: the share of final matches with the features known for both sides.
- The ceiling arm against A18, and both against production, for context.

**Reproduction check.** The baseline must reproduce A18's registered final result against
production (−0.00280, `experiments/architectures/results.json`) within 0.0002. If it does not, the
run is reported as invalid, `passes` is false and nothing is concluded.

## Pass rule

Fixed here, the same screen as `gap_ratings` and `pi_ratings`. The candidate **passes** when the
run is valid and all of:

1. final log loss better, its 99% interval below zero;
2. development selection-window log loss better (mean below zero);
3. final Brier better;
4. better in 2024/25 and in 2025/26;
5. no goal market worse by more than 0.0005;
6. at least 60% of competitions with 300 or more final matches no worse.

If 1 holds and another fails, it is **a real gain that misses the screen** (`passes` false).
Otherwise **no gain shown**. A pass is put to the owner; it is not a release. The ceiling arm
decides nothing.

## Cost

Offline only: the frozen extracts, no database read, no API-Football call. Taken live, the features
need only stored line-ups and match ratings, which the nightly job already holds.

## Running it

```bash
python experiments/keeper_change_a18/run.py      # needs numpy, scipy, scikit-learn and the two frozen extracts
python experiments/research_record.py MC-0103 experiments/keeper_change_a18/run.py
```
