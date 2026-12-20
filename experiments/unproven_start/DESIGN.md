# Unproven players start from their club's level · 20 December 2026 (MC-0071)

The owner judged two Chesterfield squad players far too high (2026-12-20). C. Cook, with
10 league minutes in four seasons, was 60.8, above Lamptey (54.4) and Dyer (56.6). D. Anisjko,
with 18 minutes, was 63.3, above Duffy (59.1) and Sotiriou (56.4). The owner chose this design
from four options: an unproven player starts below his club's average regular; sitting in the
squad of a club we track without playing counts against him; and a missing birth date reads
as about 21, not as peak age.

## Today

In `season_model`, a player's level starts at `PRIOR_LEVEL` (64.3, the same in every league)
weighted as `PRIOR_MINUTES` (450). A season at a club we track in which he played no minutes
adds no evidence (`have[season] = (None, 0, ...)`), so a youngster who never plays rises
with the age curve alone. `curve()` returns 0, which means peak age, for a player with no
birth date, so such a player sits at about 64.3 whatever his club.

## The change

`season_model(..., unproven_start=True)`. Everything below applies only in that arm.

1. **Unproven evidence.** For a season at a club whose player data we hold (`covered`),
   define `u = final_rank(UNPROVEN_PCT, club level, group)` with `UNPROVEN_PCT = 25`. That is
   the rank a 25th-percentile regular of that club would get.
   - A season with no minutes there takes `u` as evidence, weighted `GAP_CLUB_MINUTES` (450).
     Today such a season adds nothing.
   - A season with minutes `m` there, where `m < GAP_CLUB_MINUTES`, has its evidence blended
     with `u`: `(ev * m + u * (450 - m)) / 450`, weighted 450. A season of 450 minutes or more
     is unchanged.
   - Gap seasons at a club whose player data we don't hold (a lower league) stay as today:
     the club's level at the 50th percentile.
2. **Prior.** For a player with at least one season from step 1, the prior is
   `u - curve(that season)` for his latest such season, in place of `PRIOR_LEVEL`. It keeps
   the weight `PRIOR_MINUTES`. Anyone else keeps 64.3.
3. **No birth date.** The curve reads him as `ASSUMED_AGE = 21` in the latest season rated,
   and a year younger for each season before it, in place of peak age.

Club membership comes from `player_career_teams`, as today. The keepers' rules,
`fixture_player_ranks`, the predicted XIs and the match model are untouched. The XI ratings
read the last-20-appearances rank, not season ranks.

## How it is judged

Written before any result was seen. `python -m experiments.unproven_start.evaluate`, read-only,
on production.

**Replay.** At 1 July of 2022, 2023, 2024 and 2025, the season model is run on the data known
then (as `experiments/keeper_recent`), once as today and once with the change. The
pre-season estimate for the coming season Y is the player's projection for Y.

**Population.** Players with under 450 league minutes in the 13 player-data leagues before
the cutoff, with a projection for Y in both arms, who then played 900 or more minutes in season
Y in those leagues. The outcome is that season's evidence: the stats-and-club rank of season Y,
taken from a final run as today with all the data (`detail`).

**Main measure.** Absolute error of the estimate against the outcome. Paired by player-season,
today minus change, so a positive number means the change is closer. Pass needs all three:
at least 500 player-seasons, a positive mean difference, and a 95% interval above 0. The
interval comes from 2,000 bootstrap resamples by the club he played most for in Y, seed 0.

Only players who went on to play are scored. They tend to be the better ones, so this leans
against the change, which lowers unproven players. The outcome rank also starts from club
level, as the change does. Both are reported as limits.

**Check** (must hold, at the last run with all the data): players with 1,500+ minutes in
the current season and a birth date have a median absolute move of at most 0.5 in their
current season rank.

**Reported, not judged:** how many players move and the mean move; the measure by league;
Chesterfield's Cook, Anisjko, Lamptey, Dyer, Duffy and Sotiriou in both arms; and, at the
last run, the number of players with under 90 current-season minutes ranked above their
latest club's median 600+ minute player, in both arms.

Only summary numbers are saved (`results.json`).

Amended 2026-12-20, before any result: calendar-year leagues (MLS and others) have begun season
Y by 1 July, so the data known then would make Y the last season and leave no projection for Y.
Each replay keeps only seasons before Y (`before_season` from `experiments/keeper_ability`, the
fix MC-0074's evaluator needed for the same reason). The model change itself is written to this
design: `unproven_start` in `season_model`.
