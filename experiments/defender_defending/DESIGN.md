# More weight on defending for centre-backs and full-backs

Registered 2026-12-14, before any result was read. Model change record: `changes/MC-0048.json`.

## Question

A centre-back's stats score is 70% defending skills (ball winning, duels, solidity) and 30%
passing. A full-back's is 32% defending and 68% creating, passing, finishing and dribbling. So
attacking full-backs and centre-backs who pass a lot may rank above better defenders. Would
more weight on defending make their Ability a better guide to how they play next?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), run once per arm with only the CB and FB skill mixes changed (other groups
and keepers as production). The defending skills together get the share below; within each side
(defending / the rest) the skills keep their production proportions. The percentile tables are
rebuilt from each arm's scores, as production would.

| Arm | CB defending | FB defending |
|---|---|---|
| `production` | 70% | 32% |
| `more_defending` | 85% | 50% |
| `mostly_defending` | 100% (no passing) | 70% |

## Endpoint and rule

As `club_level_speed`: next-match adjusted provider rating, players with 30+ minutes; each
arm's Ability with the same controls (no own-club term); ridge on 2022-01 to 2023-06, penalty on
2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows in every arm.

1. Of the two new arms, the one with the lower validation MSE on CB and FB rows is chosen.
2. Primary population: test rows of players whose role group is CB or FB.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; CB and FB separately; how far Ability moves; match
results (home/draw/away) from the predicted XIs' mean Ability difference, test log loss.

A known limit: the provider's match rating is itself built from on-ball actions, so it may
reward attacking full-backs more than good defending does. A fail here says the rating does not
favour the change; it does not prove defending is worth less.

A pass is evidence only. `SKILL_MIX` is the owner's to set; a change to `player_ratings.py` is a
new model version and the owner's decision.

## Running

    python scripts/environment.py production
    python experiments/club_level_speed/extract.py   # if its inputs.json.gz isn't there
    python experiments/defender_defending/run.py     # results.json (three replays)

Cost: none. Read-only, no API calls; a release would change weights only.
