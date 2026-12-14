# Fantasy v1.8: players back from injury, judged on live rounds

Written 2026-12-14, before the offsets were refitted and before any v1.8 output exists. The owner
asked for it the same day ("register the prospective test of the learned adjustment as v1.8").

## Why

MC-0056 (`experiments/fantasy_return_ramp/REPORT.md`) found v1.7's minutes model too harsh on
players in their first three matches after an injury absence. On 2024-26, 51%, 72% and 72% of them
played against v1.7's 25%, 46% and 58%. Fitted logit offsets (A) improved P(play) log loss by 0.142
(95% −0.193 to −0.086) but failed the registered rule on expected-minutes MAE, a check that suits a
median, not the mean the model forecasts. Its test has been read, so only rounds not yet played can
settle it.

## Method (v1.8 = v1.7 with one change)

- **Who is returning.** For a player and an upcoming Premier League fixture f, take his team's
  finished league matches within the minutes model's window, latest first: m1, m2, ... Let j be the
  first with an API-Football list entry for him. If that entry is "Missing Fixture" and he didn't
  play in m_j, and the same holds for m_(j+1), then k = j + h − 1, where h is f's place among the
  team's upcoming league fixtures in the run (1 = next). Otherwise, or if k > 3, he isn't returning.
  For h = 1 this is MC-0056's cohort rule exactly.
- **The change.** A returning player not listed by API-Football for f gets offsets added to his
  start and sub logits: one pair for each of k = 1, 2, 3. Everything else, including v1.7's API and
  FPL factors, is unchanged.
- **The offsets.** MC-0056's fit (`fit_offset` in `experiments/fantasy_return_ramp/run.py`, not
  edited), rerun on every cohort row from 2021-07 to the end of the frozen inputs (2026-09): train,
  validation and test together, since the judge is now prospective. `fit.py` writes
  `fantasy_params_v1_8.json` and `fit.json`.

## Shown where

Nowhere at first: v1.8 is captured beside the other versions, and the site keeps v1.7. Showing
v1.8 is the owner's decision after P21.

## Validation (P21, `experiments/prospective/PROTOCOLS.md`)

v1.8 against v1.7 on the same player-fixtures, P12's timing rules (kickoff view primary).
- **Cohort:** rows v1.8's inputs mark as returning (`returning`, k = 1 to 3).
- **Primary:** mean paired log loss of P(play) on the cohort, 95% round-cluster bootstrap.
- **Pass:** the interval's upper end below 0 **and** the cohort's squared error of expected minutes
  (against actual minutes) no worse at the point estimate.
- **Secondary:** P(start) log loss; mean expected minutes against actual (bias) by k; squared error
  of expected points against FPL points; all rows.
- **Target:** 8 Premier League rounds and 150 cohort rows. Evaluator `fantasy_p21.py`.

## Cost

No API-Football calls. One more fantasy version in `fantasy_fixture_snapshots` (about 300 rows,
2 MB a week) and one small read of the injury lists for the last window's league fixtures per run.

## Limits

- k counts upcoming fixtures as if he isn't listed for them; lists arrive only on match days.
- A player still injured now (FPL's date ahead) gets k from his API listing, not from FPL's
  return date: his first match back may be counted as k = 2 or 3, a smaller boost than k = 1.
- One offset pair per k for every position.
