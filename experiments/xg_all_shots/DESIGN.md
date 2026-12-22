# Finishing from expected goals, counting all shots

Registered 2026-12-22, before any result was read. Model change record: `changes/MC-0096.json`.
Idea I-001 in `experiments/ideas.json`.

## Question

Production (MC-0086) gives a player his side's xG split by his share of its shots on target. A
player who shoots often and misses the target gets too little xG, and one who hits the target
from distance too much. The feed holds each player's total shots (`fixture_players.shots`, filled
on 37 to 43% of appearances in every season, zero or empty otherwise). Does splitting the side's
xG by total shots make Ability a better guide to how attackers play next?

## Expected goals for a player

Each appearance's total shots are `max(shots, shots on target)` (empty counts as none), from
`experiments/player_extras`' read-only extract, joined on (fixture, team, player); an appearance
missing from it keeps its shots on target.

- **Production**: `player_ratings.player_xg` itself, unchanged (`XG_SCALE` 0.9534,
  `GOALS_PER_SHOT_ON` 0.3134), on the same rows.
- **All shots**: `c x side's xG x his total shots / side's total shots`; without the side's xG,
  `R x his total shots`. `c` makes goals equal xG and `R` is goals per shot, both over
  appearances before 2023-07-01 only.

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), once per arm, with only the player's xG and finishing's count changed; the
percentile tables are rebuilt from each arm's scores.

| Arm | xG split by | Goals above xG counted by n / (n + K) |
|---|---|---|
| `production` | shots on target (production's `player_xg`) | n shots on target, K 141 (production) |
| `all_shots` | total shots | n shots on target, K 141 (only the split changes) |
| `all_shots_counted` | total shots | n total shots, K measured as `xg_finishing` measured it, with total shots, on player-seasons before 2023-07-01 in matches with xG and 25+ shots |

## Endpoint and rule

Unchanged from `xg_finishing` (MC-0084): next-match adjusted provider rating, players with 30+
minutes; each arm's Ability with the same controls; ridge on 2022-01 to 2023-06, penalty on
2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows in every arm.

1. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
2. Primary population: test rows of players whose role group is ST, W or AM.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; each group; c, R and K; how far Ability moves; match
results from the predicted XIs' mean Ability difference; the named attackers' latest Ability.

Known limits: total shots are empty on most appearances, where the split falls back towards
shots on target; the provider's rating rewards shots, which may favour either arm; the test
period has been scored by earlier player experiments, so it is partly seen. A pass is evidence
only; a change to `player_ratings.py` is a new model version and the owner's decision.

## Running

    python experiments/xg_all_shots/run.py     # results.json (three replays)

Cost: none. Reads two saved read-only extracts (2026-12-22, production); no database, no API.
A release would add nothing: total shots are already stored.
