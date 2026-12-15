# Defenders tied more to their team's defence

Registered 2026-12-15, before any result was read. Model change record: `changes/MC-0059.json`.

## Question

The owner (2026-12-15): "defenders need to be stronger linked to teams - if a team has a strong
defence and they play regularly and do well they need a higher rating. Same with most positions
but especially defenders." A centre-back's stats score gives his team's xG conceded while he
was on the pitch (`team_xga`, per 90, matches with xG) 3.5% of its weight; a full-back's 2.3%,
a wing-back's 1.1%, a defensive midfielder's 1.8%, a central midfielder's none. Being a regular
already counts through the minutes-weighted club level. Would a much larger team-defence share
make their Ability a better guide to how they play next?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), run once per arm with only the outfield weights changed: every other stat's
weight is scaled by (1 - s) and `team_xga` gets weight -s on top of its scaled production
weight, so each group's weights keep the same total size. Percentile tables rebuilt from each
arm's scores. Keepers unchanged (goals conceded is already a quarter of theirs).

| Arm | CB | FB | WB | DM | CM |
|---|---|---|---|---|---|
| `production` | 0 | 0 | 0 | 0 | 0 |
| `team_defence_30` | .30 | .25 | .15 | .15 | .10 |
| `team_defence_50` | .50 | .40 | .25 | .25 | .15 |

## Endpoint and rule

As `defender_defending` and `possession_adjusted` (rule unchanged): next-match adjusted
provider rating, players with 30+ minutes; each arm's Ability with the same controls; ridge on
2022-01 to 2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards.

1. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
2. Primary population: test rows of players whose role group is CB, FB, WB or DM.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; each group (and CM) separately; how far Ability moves;
match results from the predicted XIs' mean Ability difference; each arm's latest Ability for
named centre-backs (Maguire, Saliba, Gabriel, van Dijk, Guéhi, Konsa).

Known limit: the provider's match rating is itself mostly the player's own actions, so it may
not reward a team term. A fail does not prove team defence is worth less; a pass is evidence
only. A change to `player_ratings.py` is a new model version and the owner's decision.

## Running

    python experiments/team_defence/run.py    # results.json (three replays)

Cost: none. Reads the saved extract; no database, no API.
