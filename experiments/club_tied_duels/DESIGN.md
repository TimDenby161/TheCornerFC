# Club-tied defenders, possession-adjusted, less weight on duels

Registered 2026-12-15, before any result was read. Model change record: `changes/MC-0062.json`.

## Question

`club40_padj_defending` (MC-0061) put Gabriel 8th and Saliba 10th among Premier League
defenders when the real model was run on production's data, read-only (2026-12-15); without
it they were outside the top 15. A centre-back's stats score gives duels won (all duels, as a
share: the data has no aerial duels) 23.5%, its largest single part; Arsenal's centre-backs win
84% and 71% of theirs against 98-100% for the others near the top. With duels at 10% and the
difference moved to solidity (times dribbled past and the team's xG conceded), the same run put
Gabriel 3rd and Saliba 7th, and the owner chose it. Does it keep Ability as good a guide to how
defenders play next as production, or better?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract).

| Arm | Change |
|---|---|
| `production` | none |
| `club40_padj_duels10` | `club_tied_40`'s `POSITION_STATS` (CB .40, FB .40, WB .45, DM .60, CM .70), `possession_adjusted`'s scaling of tackles, interceptions, blocks and times dribbled past, and the CB skill mix duels .10, solidity .3691 (passing .2963, ball winning .2346 unchanged) |

## Endpoint and rule

As the four before: next-match adjusted provider rating, players with 30+ minutes; ridge on
2022-01 to 2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards.
Primary population: test rows of players whose role group is CB, FB, WB or DM. It passes if, on
those rows, its MSE is at least 0.5% lower than production's with the 95% interval (UTC-week
cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its mean MSE over all test
rows is not higher. Reported: each group, Ability moves, match results.

Known limit: chosen by the owner on where known players land, and the test data has been read
by four experiments on this question, so the result is not independent. It is a check that the
change does not make Ability a worse guide; the release is the owner's decision.

## Running

    python experiments/club_tied_duels/run.py    # results.json (two replays)

Cost: none. Reads the saved extract; no database, no API.
