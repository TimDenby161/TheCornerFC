# A18's trees refitted with recent matches weighted more (I-020, MC-0104)

**Registered 2026-12-22, before `run.py` was run.** Idea I-020 from the research queue.

## Question

A18 (the base model with its boosted trees, MC-0018) is the live match model since 2026-12-22. Its
trees learn the base model's errors from every earlier match with equal weight. Football changes
(rules, styles, scoring), so matches from several seasons ago may describe today's errors less
well. Does weighting each training match by its age make A18's result chances better on matches it
has not been trained on?

Six extra-feature tests on A18 failed the same day (MC-0097, MC-0098, MC-0103, MC-0105, MC-0109,
MC-0112). This changes how the trees are fitted, not what they see.

## What is run

- **Baseline: A18 replayed** exactly as `experiments/pi_ratings/run.py` does (`architectures`
  baseline replay, A18's 44 features and the Dixon-Coles pair, `architectures/chosen.json`'s tree
  settings and shrink, walk-forward half-year blocks). Its gain over the base model on the final
  period must reproduce the registered A18 figure (-0.0027992) within 0.0002, or the run is invalid.
- **Candidates: the same trees, same features, same blocks and rows, with a sample weight** on each
  training match of `0.5 ** (age / H)`, where age is the days from the match to the start of the
  block being predicted. Three arms: H = 365, 730 and 1460 days.
- **Choice, on development only.** Each arm and A18 are fitted on the development blocks
  (2022-07 to 2024-06). The arm with the lowest mean development log loss is chosen. The choice is
  made by the code before the final period is fitted, and is the only setting chosen.
- **Final period, scored once**: 2024-07-01 to the frame's cut (2026-10-11), identical matches for
  both, the chosen arm against A18.

## Metric and pass rule

Mean paired result log loss, chosen arm minus A18, on the final period (`frame.compare`, clustered
by ISO week). The pass rule is `gap_ratings`' screen (`gap_ratings/run.py` `verdict`), as used by
MC-0098, and the reproduction check above. All must hold:

- final log loss better with its 99% interval below zero;
- development better (the chosen arm's development mean below zero);
- final Brier better;
- better in 2024/25 and in 2025/26;
- no goal market worse by more than 0.0005;
- at least 60% of competitions with 300+ matches no worse;
- the baseline reproduces A18.

The register's summary interval is the 95% week-clustered interval of the same difference.

## What it is not

The final period was looked at by earlier experiments and A18's recipe was chosen with it in view,
so this is `unseen: partly`. A pass is a lead for the owner, not a release.
