# Less weight on passing for midfielders

Registered 2026-12-21, before any result was read. Model change record: `changes/MC-0085.json`.

## Question

On 2026-12-21 the highest rank in production was Kimmich's, 98.6 as a defensive midfielder,
and Bayern and Barcelona midfielders and defenders crowded the top 30 (Pavlović 97.6 with duels
at 41). A DM's rank is 33% passing and a CM's 30%, and passing is 68% passes per 90, which
mostly says how much of the ball his side has. Scaling passes by possession was tested on
2026-12-15 (MC-0058, arm `padj_all`) and left DMs unchanged (+0.01%). The other way to ask it:
is passing simply weighted too heavily in midfield? Would less weight on passing make DM and CM
Ability a better guide to how they play next?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), run once per arm with only the DM and CM skill mixes changed; the other
skills keep their production proportions; the percentile tables are rebuilt from each arm's
scores.

| Arm | DM passing | CM passing |
|---|---|---|
| `production` | 32.5% | 29.7% |
| `less_passing` | two thirds: 21.7% | 19.8% |
| `much_less_passing` | one third: 10.8% | 9.9% |

## Endpoint and rule

As `winger_finishing` (its evaluator adapted, rule unchanged): next-match adjusted provider
rating, players with 30+ minutes; each arm's Ability with the same controls; ridge on 2022-01 to
2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows
in every arm.

1. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
2. Primary population: test rows of players whose role group is DM or CM.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; each group separately; how far Ability moves; match
results from the predicted XIs' mean Ability difference; each arm's latest Ability for a few
named midfielders (Kimmich, Pavlović, Rodri, Rice, Caicedo, Vitinha, Pedri), as the owner's eye
test.

Known limit: the provider's match rating counts passes heavily, which favours the production
weight; a fail here does not prove passing is weighted right. A pass is evidence only; a change
to `player_ratings.py` is a new model version and the owner's decision.

## Running

    python experiments/midfield_passing/run.py     # results.json (three replays)

Cost: none. Reads the saved read-only extract (2026-12-14, production); no database, no API.
