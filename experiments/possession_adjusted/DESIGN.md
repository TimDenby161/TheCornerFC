# Possession-adjusted defending

Registered 2026-12-15, before any result was read. Model change record: `changes/MC-0058.json`.

## Question

Ability counts a defender's tackles, interceptions, blocks and times dribbled past per 90
minutes. A defender whose team has the ball most of the time has fewer chances to tackle, and to
be dribbled past, than one whose team defends a lot, so per-90 volumes reward the side, not the
player. On 2026-12-15 Arsenal's centre-backs' stats sat at the 61st (Saliba) and 42nd (Gabriel)
percentiles, Maguire's at the 86th (ball-winning 28 and 29 against 58), and Maguire's Ability
(87.4) was above both (86.1, 84.2). Would scaling each match's defensive counts by how much of
the ball the opponent had (the usual "possession-adjusted" figures) make defenders' Ability a
better guide to how they play next?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract), run once per arm with only the appearance stats changed before the replay
reads them; the percentile tables are rebuilt from each arm's stats, as production would.

Possession is each side's share of the match's passes (the sum of its players' passes in the
extract), a standard stand-in where possession itself isn't stored. A match where either side's
passes are missing or zero is left unadjusted.

| Arm | Change to each appearance |
|---|---|
| `production` | none |
| `padj_defending` | tackles, interceptions, blocks and times dribbled past x 0.5 / opponent's share |
| `padj_all` | as `padj_defending`, and passes and accurate passes x 0.5 / own share (pass accuracy unchanged) |

Each factor is clamped to 0.5 to 2.0.

## Endpoint and rule

As `defender_defending` (its evaluator adapted, rule unchanged): next-match adjusted provider
rating, players with 30+ minutes; each arm's Ability with the same controls; ridge on 2022-01 to
2023-06, penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows
in every arm.

1. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
2. Primary population: test rows of players whose role group is CB, FB, WB or DM.
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; each group separately; how far Ability moves; match
results from the predicted XIs' mean Ability difference; each arm's latest Ability for a few
named centre-backs (Maguire, Saliba, Gabriel, van Dijk, Guéhi, Konsa), as the owner's eye test.

Known limit: the provider's match rating is itself built from on-ball counts that are not
possession-adjusted, so it may favour the unadjusted volumes. A fail here does not prove the
adjustment is wrong. A pass is evidence only; a change to `player_ratings.py` is a new model
version and the owner's decision.

## Running

    python scripts/environment.py production
    python experiments/club_level_speed/extract.py   # if its inputs.json.gz isn't there
    python experiments/possession_adjusted/run.py    # results.json (three replays)

Cost: none. Read-only, no API calls; a release would change how stats are counted only.
