# The finishing score over more than the last 20 games

Registered 2026-12-24, before the evaluator was run. Model change record: `changes/MC-0116.json`.

## Question

The finishing score players are listed by (`skill_scores`) reads the last 20 league appearances
within 540 days. On 2026-12-24 the owner found Raphinha, Schick, Malen and Osimhen its top four,
Haaland 8th, Messi 19th and Kane 24th. Does a longer window say better who scores next?

**Seen before registering:** the current order of the list under several longer windows (Kane, Mbappé
and Haaland rise). No forecast accuracy, for any window, had been looked at. The eye test
therefore decides nothing here.

## Arms

Every arm is production's finishing figure (`player_xg`, `FINISHING_K` 141, unchanged): expected
goals per 90 plus the part of his goals above them that repeats, standardised, then pulled towards
-0.5 with 900 minutes' weight. Only the appearances it reads change.

| Arm | Appearances |
|---|---|
| `last20` (production) | last 20 within 540 days |
| `last40` | last 40 within 900 days |
| `last60` | last 60 within 1,100 days |
| `half20` | last 100 within 1,100 days, weight halving every 20 appearances |
| `half30` | the same, halving every 30 |

Every arm is standardised with `last20`'s mean and spread at that date. League offsets and the
level pull are left out of every arm.

## Rows and target

At each cut-off, players whose usual role over their last 20 is striker, winger or attacking
midfielder, with 900+ minutes in those 20 and 900+ minutes in their next 20 league appearances
(within 365 days). Target: goals per 90 in those next appearances. The same rows in every arm.

- Development: 2022-01-01, 2022-07-01, 2023-01-01, 2023-07-01, 2024-01-01.
- Test: 2024-07-01, 2025-01-01, 2025-07-01, 2026-01-01.

## Rule

1. The new arm with the highest mean Spearman correlation (score against target, worked out within
   each cut-off, averaged) on development is chosen.
2. It passes if on the test cut-offs its mean Spearman is above `last20`'s with the 95% interval
   of the difference (bootstrap over players, 1,000 draws, seed 20260927) wholly above zero, **and**
   the 20 players it puts top at each cut-off go on to score at least as many goals per 90, on
   average, as `last20`'s top 20.

Reported, not deciding: every arm on both periods; strikers alone.

Known limits: the target holds penalties, as the score does; players who lost their place or left
these leagues have no target.

## Scope and cost

The list's score only: no rank, line-up or prediction reads it. Reads the saved read-only
production extract (`club_level_speed/inputs.json.gz`, 2026-12-22). No database, no API.

    python experiments/finishing_window/run.py     # results.json
