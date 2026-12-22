# Sharper chances at the ends (I-004, MC-0099)

**Registered 2026-12-22, before `run.py` was run.** Idea I-004 from the research queue.

## Question

A18 (the base model with its boosted trees, MC-0018) became the live match model on 2026-12-22.
Are its home, draw and away chances too cautious near 0% and 100%? The change is one number: each
of the three chances is raised to a power `a` and the three are scaled back to sum to one. `a`
above 1 sharpens (favourites up, outsiders down); below 1 flattens.

MC-0007 and MC-0009 asked a similar question of the old base model (sharpening the margin-to-
result step) and were rejected. A18's trees move the projected goals, so its chances may be
calibrated differently. This asks the question of A18's own output, after the trees.

## What is run

- **Baseline: A18 replayed.** Exactly `experiments/a18_on_release/run.py`: the released club rank
  replayed by the research frame, then A18's recipe (`architectures/chosen.json`, `gb`) trained
  walking forward in half-season blocks on the base model's errors.
- **Choosing `a`: development only.** A18's walk-forward predictions for 2022-07-01 to 2024-06-30
  (`GB_BLOCKS_DEV`, trees trained on development matches before each block), matches finished in
  90 minutes. `a` is the value on a grid from 0.80 to 1.30 in steps of 0.005 with the lowest mean
  log loss there. Nothing after 2024-06-30 is used to choose it.
- **Scoring: once, on the final period.** A18's walk-forward predictions from 2024-07-01 to the
  frame's cut (2026-10-11), `GB_BLOCKS_FINAL` exactly as `a18_on_release`, matches finished in 90
  minutes (`frame.final`). Candidate: those chances raised to `a` and re-normalised. Same rows.
- **Metric.** Mean paired result log loss, candidate minus A18, with a 95% bootstrap interval
  clustered by ISO week (`frame.paired_interval`). Brier, RPS, seasons, competitions, and every
  match with a 90-minute score (cup ties after extra time as their 90-minute result) are reported
  alongside. The goal markets are not touched by this change.

## Pass rule

Passes only if the 95% interval of the log-loss difference on the final period lies wholly below
zero. Nothing else is chosen or tuned after this file is committed.

## What it is not

The final period has been looked at by earlier experiments and A18's recipe was chosen with it in
view, so this is `unseen: partly`. `a` itself is fitted on development only. A pass is a lead for
the owner, not a release.
