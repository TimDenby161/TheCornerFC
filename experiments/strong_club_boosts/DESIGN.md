# Strong-club boosts in player Ability: stop them stacking

Registered 2026-12-14, before any result was read. Model change record: `changes/MC-0047.json`.

## Question

An outfield player's Ability adds three things that all grow with a strong club and great
stats: the club level itself; the stats multiplier, which doubles from clubs rated 950 to 1080
(`TOP_STATS`); and the elite bonus, one more point per percentile above the 90th
(`ELITE_WEIGHT`). At a top club a player with great stats gets all three, which may push him
too high. Does stopping them stacking make Ability a better guide to how a player plays next?

## Arms

Ability recomputed with each formula from the same replay (`player_club_strength/run.py`,
unchanged, on `club_level_speed`'s read-only extract): each row's stats percentile, window club
level and role group are what production used, so only the formula differs. Keepers are
unchanged in every arm.

- `production`: `final_rank` today (the run checks it reproduces the replay's own Ability)
- `elite_fades`: the elite bonus is scaled by (2 − multiplier), so it is whole at clubs rated
  950 or below and gone at 1080 and above: a player gets one boost or the other, not both
- `multiplier_down_only`: the strong-club multiplier applies only to below-average stats
  (under the 50th percentile, as it was meant to: an average season at a top club should cost
  something), and not to above-average ones

## Endpoint and rule

As `club_level_speed`: next-match adjusted provider rating, players with 30+ minutes; each
arm's Ability with the same controls (no own-club term); ridge on 2022-01 to 2023-06, penalty
on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards, same rows in every arm.

1. Of the two new arms, the one with the lower validation MSE is chosen.
2. Primary population: test rows the chosen arm moves by 1 point or more (the change touches
   only above-average players at clubs over 950, so whole-sample MSE would hide it).
3. It passes if, on those rows, its MSE is at least 0.5% lower than production's with the 95%
   interval (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero, and its
   mean MSE over all test rows is not higher.

Reported, not deciding: the other arm; how far each moves Ability by club band; match results
(home/draw/away) from the predicted XIs' mean Ability difference, test log loss.

A pass is evidence only. A change to `player_ratings.py` is a new model version and the owner's
decision.

## Running

    python scripts/environment.py production
    python experiments/club_level_speed/extract.py   # if its inputs.json.gz isn't there
    python experiments/strong_club_boosts/run.py     # results.json

Cost: none. Read-only, no API calls; a release would change a formula only.
