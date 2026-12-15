# Club-tied defenders with possession-adjusted defending

Registered 2026-12-15, before any result was read. Model change record: `changes/MC-0061.json`.

## Question

Two changes each helped defenders' Ability a little on 2026-12-15, under the 0.5% bar:
possession-adjusted defensive counts (`possession_adjusted`, MC-0058: 0.08%) and a smaller stats
part for defenders so club level carries more (`club_tied`, MC-0060, `club_tied_40`: 0.17%, and
match results better). They change different things (the stats going in, and how much the stats
count), so would the two together do better than either, and than production?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract). Both new arms use `club_tied_40`'s `POSITION_STATS` (CB .40, FB .40, WB .45,
DM .60, CM .70, forwards unchanged) and `possession_adjusted`'s scaling of the appearance stats,
by the same code (copied unchanged):

| Arm | Stats scaled |
|---|---|
| `production` | none, production `POSITION_STATS` |
| `club40_padj_defending` | tackles, interceptions, blocks, times dribbled past |
| `club40_padj_all` | those, and passes and accurate passes |

## Endpoint and rule

Unchanged from the three before: next-match adjusted provider rating, players with 30+ minutes;
ridge on 2022-01 to 2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07
onwards.

1. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
2. Primary population: test rows of players whose role group is CB, FB, WB or DM.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; each group; how far Ability moves; match
results; named centre-backs' latest Ability.

Known limit: the same test data has now been read by three experiments on this question, so a
result here is less independent than the first. A pass is evidence only; a change to
`player_ratings.py` is the owner's decision.

## Running

    python experiments/club_tied_padj/run.py    # results.json (three replays)

Cost: none. Reads the saved extract; no database, no API.
