# Defenders tied more to their club

Registered 2026-12-15, before any result was read. Model change record: `changes/MC-0060.json`.

## Question

The owner (2026-12-15): "defenders need to be stronger linked to teams - if a team has a strong
defence and they play regularly and do well they need a higher rating. Same with most positions
but especially defenders." `team_defence` (MC-0059) gave the team's xG conceded more of the
stats score and moved Ability by a quarter of a point: the stats score is too small a part of
Ability. Ability is club level (minutes-weighted, so a regular carries his club's level) plus
the stats part times a position factor (`POSITION_STATS`: 1.0 for forwards, 0.85 for midfielders,
0.7 for defenders). On 2026-12-15 Arsenal's level put Saliba and Gabriel about 5.6 points above
Maguire, and his stats part (+12) more than undid it. Would a smaller stats part for defenders,
so that club level carries more of their Ability, make it a better guide to how they play next?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), run once per arm with only `POSITION_STATS` changed (forwards unchanged).

| Arm | CB | FB | WB | DM | CM |
|---|---|---|---|---|---|
| `production` | .70 | .70 | .70 | .85 | .85 |
| `club_tied_40` | .40 | .40 | .45 | .60 | .70 |
| `club_tied_20` | .20 | .20 | .25 | .45 | .55 |

## Endpoint and rule

As `defender_defending`, `possession_adjusted` and `team_defence` (rule unchanged):
next-match adjusted provider rating, players with 30+ minutes; each arm's Ability with the same
controls; ridge on 2022-01 to 2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on
2024-07 onwards.

1. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
2. Primary population: test rows of players whose role group is CB, FB, WB or DM.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; each group (and CM) separately; how far Ability moves;
match results from the predicted XIs' mean Ability difference; each arm's latest Ability for
named centre-backs (Maguire, Saliba, Gabriel, van Dijk, Guéhi, Konsa).

Known limit: the provider's match rating is mostly the player's own actions, so it may favour
the stats part over club level. A fail does not prove club level is worth less; a pass is
evidence only. A change to `player_ratings.py` is a new model version and the owner's decision.

## Running

    python experiments/club_tied/run.py    # results.json (three replays)

Cost: none. Reads the saved extract; no database, no API.
