# Home advantage that drifts over time, as a feature in A18's trees

**Registered 2026-12-22, before `run.py` was run on any data.** An offline experiment on the
research frame's frozen inputs (`experiments/research_frame`, re-read read-only from production on
2026-12-22, cut 2026-10-12). Nothing live changes whatever it finds. Change MC-0109, from the
research queue's I-018.

## Why this candidate

Home advantage fell sharply when crowds were shut out in 2020/21 and has moved since, by
competition. The base model gives each club a home edge; A18's trees see each side's own recent
residual at home and away (`h_home_res10`, `a_away_res10`), but nothing about how home sides are
doing across a whole competition lately. MC-0021 (`experiments/goals_home_scores`) tried a running
home edge per competition inside the old model and was rejected (−0.00024 on the final period,
interval across zero). It has not been offered to A18's trees, which can use it where it helps and
ignore it where it does not.

## Hypothesis

Adding a running, per-competition home-advantage figure to A18's features lowers the trees' result
log loss on matches they have not been trained on.

## Baseline and candidate

Both are A18's recipe exactly as `experiments/architectures/chosen.json` fixed it, refitted
walk-forward on identical matches by the same code as `experiments/pi_ratings/run.py` (MC-0098).
A18 is the live match model since 2026-12-22, so A18 is the baseline.

| | Features |
|---|---|
| **Baseline: A18** | `chosen.json`'s 44 features |
| **Candidate: A18 + home edge** | the same 44, plus two: the competition's running home residual and its running home goal difference |

Nothing else differs: the same matches, blocks, settings and seed. The trees are not re-tuned.

## The features

In kickoff order, before each match, for its competition (`league_id`):

- `comp_home_res`: an exponentially weighted mean, with half-life *h* days, of the base model's
  margin error on earlier matches of that competition with a 90-minute score: (home goals − away
  goals) − (home expected goals − away expected goals), the expected goals being the research
  frame's reprojection that A18 corrects. It is shrunk towards the same weighted mean over every
  competition with 100 matches' weight (the shrinkage `goals_home_scores` used).
- `comp_home_gd`: the same, for the raw home goal difference.

Missing (left to the trees) before any match has been scored. A match
updates the figures only after it is scored, so no match sees its own result.

**h is chosen before any tree is fitted**: the value in {60, 120, 240, 480, 960} days with the
lowest mean squared error of `comp_home_res` against the next match's margin error over matches
from 2021-07-01 to 2022-06-30 (before the trees' selection window and the final period). The
whole grid is reported.

## Periods

As `pi_ratings` and `gap_ratings`: development 2021-07-01 to 2024-06-30, the trees' selection
window from 2022-07-01; final 2024-07-01 to 2026-10-11, scored once. Walk-forward throughout.

**The final period is spent**: many registered candidates have been scored on it. A pass here is a
strong lead, not proof; the proof would be a prospective test, registered separately.

## Measures

Candidate against baseline on identical matches (the scored final matches):

- **Primary:** mean three-outcome log loss, candidate minus baseline, with a paired bootstrap over
  ISO weeks, at 99% (the period is reused) and 95%. The 95% interval is the one written to the
  register's summary.
- Brier, ranked probability score, accuracy, calibration (`frame.compare`); by season; by
  competition with 300 or more matches; leagues against cups.
- The five goal markets (over 1.5 to 4.5, both teams to score) as a guard.
- Both against production too, for context.

## Pass rule

The baseline must reproduce A18's registered gain over production (−0.0027992) within 0.0002,
or the run is invalid. Then the candidate passes only if all hold (`gap_ratings`' screen):

1. final log loss better, its 99% interval wholly below zero;
2. development better;
3. final Brier better;
4. better in 2024/25 and in 2025/26;
5. no goal market worse by more than 0.0005;
6. at least 60% of competitions with 300 or more final matches no worse.

A pass is a lead for a prospective test, not a release.
