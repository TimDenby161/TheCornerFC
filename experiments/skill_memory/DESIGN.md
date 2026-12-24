# How far back each skill score should look

Registered 2026-12-24, before the evaluator was run. Model change record: `changes/MC-0121.json`.

## Question

MC-0116 found the finishing score orders attackers better when it reads their last 100 league
appearances, each counting half as much 30 appearances later, instead of the last 20. Every other
skill score still reads the last 20, and nine more qualities (`guide/player-qualities.md`) are to
be scored the same way across all leagues so players can be listed by them. Which of them are
better guides to what a player does next with the longer memory?

**Seen before registering:** finishing's result (MC-0116) and the live top 12 of the nine existing
lists. No result for any other skill's memory had been looked at.

## Skills

Existing recipes (`SKILLS`, `KEEPER_SKILLS`), for the positions that use them, and the new ones:

| New skill | From | Positions |
|---|---|---|
| Goal threat | expected goals per 90 | CM, AM, W, ST |
| Keeping the ball | share of passes and dribbles not lost | outfield |
| Tackling | tackles per 90 | CB, FB, WB, DM, CM |
| Reading the game | interceptions per 90 | CB, FB, WB, DM, CM |
| Blocking | blocks per 90 | CB, FB, WB, DM |
| Hard to get past | times dribbled past per 90, fewer is better | CB, FB, WB, DM |
| Discipline | fouls per 90, fewer is better | CB, FB, WB, DM, CM |
| Lasting the match | share of starts of 85+ minutes | outfield |
| Attack-minded | attacking share of his actions | outfield |

## Comparison

`last20` (last 20 league appearances within 540 days) against `memory` (last 100 within 1,100 days,
weight 0.5 ^ (appearances since / 30)). Each arm's figure is pulled towards the average of the
others by minutes as production does (900 minutes at -0.5 standard deviations). Rows: at each
cut-off, players with 900+ minutes in their last 20 and in their next 20 league appearances (within
365 days). Target: the same figure over those next appearances. The same rows in both arms.
Inputs: `recent_form`'s saved production extract, with possession-adjusted defending as the model has it.

- Development: 2022-07-01, 2023-01-01, 2023-07-01, 2024-01-01.
- Test: 2024-07-01, 2025-01-01, 2025-07-01, 2026-01-01.

## Rule, for each skill on its own

A skill takes the longer memory if its mean within-cut-off Spearman correlation with the target is
higher on development **and**, on test, higher with the 95% interval of the difference (bootstrap
over players, 400 draws, seed 20260927) wholly above zero. Otherwise it reads the last 20. With
about 19 skills, one passing by chance is unlikely (each needs both periods) but possible.

Reported, not deciding: each skill's correlation (how much it repeats at all, an honest limit on
what its list can say).

Known limits: clubs and leagues are not allowed for in either arm, so part of what repeats is the
side he plays for.

    python experiments/skill_memory/run.py     # results.json

The lists' scores only: no rank reads them. No database, no API.

Amendment, 2026-12-24, before any result: the first run stopped with an error and printed no figure,
because no match before mid-2022 has expected goals. A recipe now leaves out a stat that is missing,
as `skill_scores` does, and a skill is skipped at a date with under 50 players (goals prevented in
July 2022).
