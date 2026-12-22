# Rest days as a feature in A18's trees (I-009, MC-0097)

**Registered 2026-12-22, before `run.py` was run.** Idea I-009 from the research queue.

## Question

A18 (the base model with its boosted trees, MC-0018) became the live match model on 2026-12-22.
Its trees do not know how long each side has rested since its last match. Does adding that make
its result chances better on matches it has not been trained on?

MC-0041 (`experiments/after_europe`) asked a narrower question: a league match in the week after a
European one. This asks about rest in general, for every match, as features the trees can use.

## The features (fixed here, nothing tuned)

For each fixture, in kickoff order, from every finished fixture in the extract (all competitions
the database holds, leagues, cups and Europe):

- `rest_home`, `rest_away`: days (kickoff to kickoff, in hours / 24) since the side's previous
  finished fixture, capped at 14. Missing (left to the trees) when the side has no earlier fixture
  in the extract or the last one was more than 60 days before.
- `rest_diff`: `rest_home - rest_away` (missing when either is).

The cap and the 60-day limit are set here and not searched: past 14 days a side counts as fully
rested, and a gap over 60 days is a season break, not rest. A competition the database does not
hold makes rest look longer than it was; the cap limits that.

## What is run

- **Baseline: A18 replayed.** Exactly as `experiments/sharper_ends/run.py` (and
  `a18_on_release`): the released club rank replayed by the research frame, then A18's recipe
  (`architectures/chosen.json`, `gb`) trained walking forward in half-season blocks on the base
  model's errors.
- **Candidate: the same, with the three rest features appended** to A18's feature list. The tree
  settings, blocks, shrink and rows are identical. Nothing else changes.
- **Scored once on the final period**: 2024-07-01 to the frame's cut (2026-10-11), matches finished
  in 90 minutes, the same rows for both. The development blocks (2022-07 to 2024-06) are reported
  as well.
- **Metric.** Mean paired result log loss, candidate minus baseline, with a 95% bootstrap interval
  clustered by ISO week (`frame.compare`). Brier, RPS, seasons, competitions, leagues against cups,
  every match with a 90-minute score, and matches where either side had four days or fewer are
  reported alongside.

## Pass rule

Passes only if the 95% interval of the log-loss difference on the final period's matches finished
in 90 minutes lies wholly below zero. Nothing is chosen or tuned after this file is committed.

## What it is not

The final period has been looked at by earlier experiments and A18's recipe was chosen with it in
view, so this is `unseen: partly`. The rest features have no setting fitted to any result. A pass is
a lead for the owner, not a release.
