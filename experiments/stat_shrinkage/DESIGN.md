# Per-stat shrinkage for players with few minutes

Registered 2026-12-22, before any result was read. Model change record: `changes/MC-0102.json`.
Idea I-011 in `ideas.json`.

## Question

A player's rank is built from per-90 figures over his last 20 appearances, each turned into a
z-score against his position's regulars. Production then pulls the whole score towards one prior
by minutes (`SHRINK_MINUTES` 900). But stats differ in how much a few hundred minutes say: passes
per 90 settle quickly, goals and blocks per 90 do not. Would pulling each stat towards its
position's mean by its own measured reliability make Ability a better guide to how players with
few minutes play next?

Not a repeat: MC-0071 moved the starting point of players with little evidence to their club's
level, and MC-0079 rated squad players with no minutes from the prior. Neither weighs stats one by
one.

## The shrinkage

For position `g` and metric `k` (every metric in `WEIGHTS[g]`), each metric value is replaced by

    mean_gk + (value - mean_gk) x minutes / (minutes + s x M0_gk)

where `mean_gk` is production's own norm (regulars before 2022-01-01), `minutes` the window's
minutes, and `M0_gk` the minutes after which half of a player's difference from the mean counts.
Everything else (z-scores, production's whole-score shrinkage, percentile tables rebuilt from each
arm's scores, club strength) is production's replay, unchanged.

`M0_gk` is measured, not chosen: player-seasons before 2022-01-01 in the reference leagues with
900+ minutes, each split into alternate appearances (two halves of 300+ minutes each). True
spread = covariance of the two halves' values; noise per minute `c = mean((x1 - x2)^2) /
mean(1/h1 + 1/h2)`; `M0 = c / true spread`, clamped to 0..20,000 (20,000 where the halves share
no spread).

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), patched in memory only:

| Arm | s |
|---|---|
| `production` | none (no per-stat shrinkage) |
| `eb_half` | 0.5 |
| `eb_one` | 1 |
| `eb_two` | 2 |

## Endpoint and rule

As `xg_finishing` (its evaluator's helpers, rule shape unchanged): next-match adjusted provider
rating, players with 30+ minutes; each arm's Ability with the same controls; ridge on 2022-01 to
2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows
in every arm.

1. Primary rows: rows whose player had under 900 minutes in his window.
2. Of the three new arms, the one with the lowest validation MSE on the primary rows is chosen.
3. It passes if, on the test primary rows, its MSE is at least 0.5% lower than production's with
   the 95% interval (UTC-week cluster bootstrap, 2,000 draws, as `possession_adjusted`) wholly
   below zero, and its mean MSE over all test rows is not higher.

Reported, not deciding: the other arms; all rows; each position; the measured `M0`; how far
Ability moves; match results from the predicted XIs' mean Ability difference.
