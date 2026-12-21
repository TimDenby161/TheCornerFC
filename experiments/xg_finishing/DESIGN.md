# Finishing from expected goals

Registered 2026-12-21, before any result was read. Model change record: `changes/MC-0084.json`.

## Question

Finishing is 54% goals per 90 and 46% shots on target per 90. Goals swing with luck, and neither
part says how good the chances were. The owner asked for finishing to count how far a player
beats his expected goals, measured rather than set by hand. Would finishing built from expected
goals, plus only the part of beating them that repeats, make Ability a better guide to how
attackers play next?

## Expected goals for a player

The feed has no player xG and no shot locations, only each side's xG in a match (from mid-2022)
and each player's shots on target. The extract used here has no total shots per player, so a
player's xG in a match is his side's xG split by his share of its shots on target:

    pxg = c x side's xG x his shots on target / side's shots on target

and, in a match without the side's xG, `R x his shots on target`. `c` makes goals equal xG, and
`R` is goals per shot on target, both over every appearance before 2023-07-01 (training
period only). Penalties can't be taken out (the feed's penalty counts are mostly empty), so
they stay in both goals and xG.

How much of beating xG is skill is measured, not chosen: over player-seasons before 2023-07-01
in matches with xG and 10+ shots on target, the spread of (goals - pxg) / shots on target
beyond what chance alone would give (method of moments, binomial noise at the pooled rate p).
`K = p(1 - p) / true variance` is the number of shots on target after which half of a
player's over-performance counts (clamped to 10..1000; 1000 if no spread beyond chance).

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), run once per arm with only the finishing skill's recipe changed in every
position that uses it; the percentile tables are rebuilt from each arm's scores.

| Arm | Finishing recipe |
|---|---|
| `production` | goals per 90 .5439, shots on target per 90 .4561 |
| `xg_only` | pxg per 90 |
| `xg_plus_skill` | (pxg + (goals - pxg) x n / (n + K)) per 90, n = shots on target in the window |

## Endpoint and rule

As `winger_finishing` (its evaluator adapted, rule unchanged): next-match adjusted provider
rating, players with 30+ minutes; each arm's Ability with the same controls; ridge on 2022-01 to
2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows
in every arm.

1. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
2. Primary population: test rows of players whose role group is ST, W or AM (finishing 35% or
   more of their rank).
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; each group separately; c, R and K; how far Ability moves;
match results from the predicted XIs' mean Ability difference; each arm's latest Ability for a
few named attackers (Haaland, Kane, Mbappé, Salah, Lamine Yamal), as the owner's eye test.

Known limits: the provider's match rating rewards goals and shots heavily, which favours the
production recipe; xG split by shots on target can't see who had the better chances inside a
side; penalties stay in. A fail here does not prove xG is the wrong basis. A pass is evidence
only; a change to `player_ratings.py` is a new model version and the owner's decision.

## Running

    python experiments/xg_finishing/run.py     # results.json (three replays)

Cost: none. Reads the saved read-only extract (2026-12-14, production); no database, no API.
A release would add nothing either: the side's xG and shots on target are already stored.
