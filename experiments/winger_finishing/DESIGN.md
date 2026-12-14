# Less weight on finishing for wingers

Registered 2026-12-14, before any result was read. Model change record: `changes/MC-0053.json`.

## Question

A winger's stats score is 47% finishing (goals and shots on target), 30% creating, 11%
dribbling, 6% passing and 6% duels. Goals swing from season to season, so a winger with a hot
finishing run may rank too high and a creator too low. Would less weight on finishing make
winger Ability a better guide to how they play next?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), run once per arm with only the winger skill mix changed; the percentile
tables are rebuilt from each arm's scores. The other skills keep their production proportions.

| Arm | Finishing | Creating | Dribbling | Passing | Duels |
|---|---|---|---|---|---|
| `production` | 47% | 30% | 11% | 6% | 6% |
| `less_finishing` | 35% | 37% | 14% | 7% | 7% |
| `much_less_finishing` | 25% | 42% | 16% | 8% | 8% |

## Endpoint and rule

As `defender_defending` (its evaluator adapted, rule unchanged): next-match adjusted provider
rating, players with 30+ minutes; each arm's Ability with the same controls; ridge on 2022-01 to
2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards.

1. Of the two new arms, the one with the lower validation MSE on winger rows is chosen.
2. Primary population: test rows of players whose role group is W.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; how far Ability moves; match results from the predicted
XIs' mean Ability difference.

Known limit: the provider's match rating rewards goals and shots heavily, which favours
finishing weight; a fail here does not prove finishing is weighted right.

## Running

    python experiments/winger_finishing/run.py     # results.json (three replays)

Cost: none. Reads the saved read-only extract; no database, no API.
