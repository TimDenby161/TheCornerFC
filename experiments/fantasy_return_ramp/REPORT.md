# Fantasy: easing a player back in after an injury: report

Run 2026-12-14 from `run.py` as registered in `DESIGN.md` (MC-0056); numbers from `results.json`.

## Result: fails its registered rule; the other model's ramp is clearly worse

- **Cohort:** 1,076 train, 706 validation, 1,670 test player-fixtures (first three matches after
  an injury listing of two or more matches ends).
- **Chosen on validation:** A, the fitted offsets (P(play) log loss 0.505 against base 0.695 and
  B 0.908). Offsets (start, sub): k = 1 +1.00, +1.28; k = 2 +0.97, +1.08; k = 3 +0.55, +0.48.
  All positive: the base is too harsh on returning players, not too lenient.
- **Test, A minus base:** P(play) log loss −0.142 (95% −0.193 to −0.086, 81 rounds); P(start) log
  loss 0.469 against 0.509. Expected-minutes MAE 23.23 against 22.43: worse, so the registered rule
  (interval below 0 **and** MAE no worse) is **not met**. Nothing changes.
- **B, the fixed 47% / 78% / 90% ramp:** +0.183 (0.149 to 0.215): clearly worse.

| Test, match back | n | played | started | base P(play) | A P(play) | B P(play) | minutes: actual / base / A |
|---|---:|---:|---:|---:|---:|---:|---|
| 1 | 633 | 51% | 22% | 25% | 50% | 12% | 23.4 / 12.1 / 24.9 |
| 2 | 540 | 72% | 42% | 46% | 67% | 36% | 39.7 / 27.5 / 40.9 |
| 3 | 497 | 72% | 46% | 58% | 68% | 52% | 42.1 / 36.3 / 43.8 |

Diagnostic, k = 4 to 6 (test): played 74%, 72%, 73% against base 62%, 66%, 68%: the base stays
low for several matches.

## Reading it

- The minutes model's look-back (matches since he last played, the last two starts, the decayed
  start rate) was fitted on every absence, most of them players dropped or out of favour. A player
  back from injury is more often a regular, so it under-rates him for about six matches. A ramp on
  top makes that worse, which is why B fails.
- A gets the averages right (expected minutes 24.9 against 23.4 actual at k = 1; the base 12.1)
  but loses on MAE. Minutes are mostly 0 or 90, and MAE is smallest for a forecast near the median,
  not the mean, so it rewards the base's low numbers. Squared error or bias would have suited a
  mean forecast; this was not registered and the test has now been read, so it can't be applied
  here.

## What would settle it

A new registration judged on data not yet seen: A's offsets (or a refit "returning from injury"
term in the logistics) as a fantasy version, prospective, with P(play) log loss primary and
expected-minutes bias or squared error, not MAE, as the minutes check.
