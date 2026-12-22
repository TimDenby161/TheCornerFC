# Pi-ratings as an extra feature for A18's trees

**Registered 2026-12-22, before `run.py` was run on any data.** An offline experiment on the
research frame's frozen inputs (`experiments/research_frame`, re-read read-only from production on
2026-12-22, cut 2026-10-12). Nothing live changes whatever it finds. Change MC-0098, from the
research queue's I-005.

## Why this candidate

Pi-ratings (Constantinou and Fenton 2013, Journal of Quantitative Analysis in Sports 9(1), 37–50)
give each side a home rating and an away rating in goal-difference units, updated after every
match by a dampened error, so a heavy win counts for less than its margin. They were among the
strongest features in the 2017 Soccer Prediction Challenge (Berrar, Lopes and Dubitzky 2019,
Machine Learning 108, 97–126; Hubáček, Šourek and Železný 2019, the same issue), which used
gradient-boosted trees on rating features, the shape A18 already has. A18 sees the club rank
(which already uses xG), its recent results and shot averages, but no rating that keeps a side's
home and away strength apart and dampens big margins. Our rank already uses xG, so any gain may be
small.

## Hypothesis

Adding pi-rating features to A18's features lowers the trees' result log loss on matches they
have not been trained on.

## Baseline and candidate

Both are A18's recipe exactly as `experiments/architectures/chosen.json` fixed it, refitted
walk-forward on identical matches by the same code as `experiments/gap_ratings/run.py` (the
hierarchical Poisson model's margin and total among the features, trees retrained every
half-season on every scored match before the block, shrink 1.0). A18 is the live match model
since 2026-12-22, so A18 is the baseline.

| | Features |
|---|---|
| **Baseline: A18** | `chosen.json`'s 44 features |
| **Candidate: A18 + pi** | the same 44, plus three: the home side's home pi-rating, the away side's away pi-rating, and the pi-rating's predicted goal difference |

Nothing else differs: the same matches, blocks, settings and seed. The trees are not re-tuned.

## Pi-ratings

Each side has a home rating R_H and an away rating R_A, both starting at 0. With c = 3, a rating
r expects a goal difference g(r) = sign(r)(10^(|r|/c) − 1). For home side i against away side j
the predicted goal difference is ĝ = g(R_H,i) − g(R_A,j). After the match, with observed 90-minute
goal difference d, e = |d − ĝ| and ψ = c·log10(1 + e):

    ψ_i = ψ if d > ĝ else −ψ          ψ_j = −ψ_i
    R_H,i += λ ψ_i        R_A,i += γ λ ψ_i
    R_A,j += λ ψ_j        R_H,j += γ λ ψ_j

Every competition counts. A match without a 90-minute score updates nothing. Features are the
ratings **before** each match, used once both sides have had at least 3 updates (otherwise missing,
which the trees handle).

**λ and γ are chosen before any tree is fitted**: the values with the lowest mean squared error of
ĝ against d over matches from 2021-07-01 to 2022-06-30 (before the trees' selection window and the
final period). Grid: λ in {0.02, 0.035, 0.05, 0.07, 0.1}, γ in {0.3, 0.5, 0.7, 0.9}. The whole
grid is reported.

## Periods

As the research frame and `gap_ratings`: development 2021-07-01 to 2024-06-30, the trees'
selection window from 2022-07-01; final 2024-07-01 to 2026-10-11, scored once. Walk-forward
throughout.

**The final period is spent**: many registered candidates have been scored on it. Nothing about
pi-ratings has been looked at in any period before this registration, but a pass here is a strong
lead, not proof; the proof would be a prospective test, registered separately.

## Measures

Candidate against baseline on identical matches (the scored final matches):

- **Primary:** mean three-outcome log loss, candidate minus baseline, with a paired bootstrap over
  ISO weeks (2,000 draws, seed 20261012), at 99% (the period is reused) and 95%. The 95% interval
  is the one written to the register's summary.
- Brier, ranked probability score, accuracy, calibration (`frame.compare`); by season; by
  competition with 300 or more matches; leagues against cups.
- The five goal markets (over 1.5 to 4.5, both teams to score) as a guard.
- Both against production too, for context.

**Reproduction check.** The baseline must reproduce A18's registered final result against
production (−0.00280, `experiments/architectures/results.json`) within 0.0002 (the inputs were
re-read today from the same cut). If it does not, the run is reported as invalid, `passes` is false
and nothing is concluded.

## Pass rule

Fixed here, the same screen as `gap_ratings`. The candidate **passes** when the run is valid and
all of:

1. final log loss better, its 99% interval below zero;
2. development selection-window log loss better (mean below zero);
3. final Brier better;
4. better in 2024/25 and in 2025/26;
5. no goal market worse by more than 0.0005;
6. at least 60% of competitions with 300 or more final matches no worse.

If 1 holds and another fails, it is **a real gain that misses the screen** (`passes` false).
Otherwise **no gain shown**. A pass is put to the owner; it is not a release.

## Cost

Offline only: the frozen inputs, no database read, no API-Football call. Taken live, the ratings
need only stored scores and one pass over the fixtures.

## Running it

```bash
python experiments/pi_ratings/run.py      # needs numpy, scipy, scikit-learn and the frozen inputs
python experiments/research_record.py MC-0098 experiments/pi_ratings/run.py
```
