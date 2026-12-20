# Not playing for your club counts against you · 20 December 2026 (MC-0076)

This follows MC-0071, which did not pass (`experiments/unproven_start`). The owner judged two
Chesterfield squad players far too high (2026-12-20). C. Cook, with 10 league minutes in four
seasons, was 60.8, above Lamptey (54.4) and Dyer (56.7). D. Anisjko, with 18 minutes and no
birth date, was 63.3, above Duffy (59.1) and Sotiriou (56.5).

MC-0071 failed in two ways. It set an unproven player's evidence to a fixed 25th-percentile
regular of his club, which sat above where the age curve had put young players. It also
turned that rank into a peak-age prior by subtracting the curve, which lifted a 20-year-old's
peak. So it raised Cook (60.8 to 61.8) and Lamptey (54.4 to 60.1). Its one part that helped
was reading a missing birth date as 21 (Anisjko 63.3 to 58.0). The owner chose this
follow-up on 2026-12-20.

## The change

`season_model(..., squad_absence=True)`. Everything below applies only in that arm.

1. **Absent seasons.** A season counts as absent when he was at a club whose player data we
   hold and played under `GAP_CLUB_MINUTES` (450) minutes there. That is either a season with
   evidence but few minutes, or a gap season at a covered club (`player_career_teams`) with no
   minutes. His share `s` of the club's league minutes that season is his minutes over 90 × the
   club's league matches, and 0 for a gap season.
2. **Evidence against himself.** For each absent season y, first work out his level as today,
   `L0(y)`. Then add evidence `e = (L0(y) + curve(y)) * f(s)`, where `f(s) = min(1, 1 -
   SQUAD_MARKDOWN + SQUAD_MARKDOWN * s / OUT_FULL_SHARE)`. That is 0.8 with no minutes and 1
   at a 70% share, the markdown the model already gives rotation players. It is weighted
   `450 - minutes` and combined with that season's own evidence, if it has any. The level is
   then worked out again with this evidence counted, decayed by `LEVEL_DECAY` like any other
   season, so seasons without playing add up.
3. **No birth date.** The curve reads him as `ASSUMED_AGE` (21) in the latest season rated, as
   in MC-0071.

Outfield players only: keepers are rated on ability, not selection (MC-0074), so their
seasons are never absent. Unchanged: `PRIOR_LEVEL` and its weight, every season of 450 or more minutes at a club, gap
seasons at clubs without player data, `fixture_player_ranks`, the predicted XIs and the match
model.

## How it is judged

Written before any result was seen. It is MC-0071's evaluator as amended (calendar-year
leagues: each replay keeps only seasons before Y), with the arm switched to `squad_absence`.
`python -m experiments.squad_absence.evaluate`, read-only, on production.

**Replay.** At 1 July of 2022, 2023, 2024 and 2025, on the data known then and only seasons
before Y, the season model runs once as today and once with the change. The pre-season
estimate for season Y is the player's projection for Y.

**Population.** Players with under 450 league minutes in the 13 player-data leagues before
the cutoff, with a projection for Y in both arms, who then played 900 or more minutes in Y.
The outcome is that season's evidence (stats and club) from a final run as today with all
the data.

**Main measure.** Absolute error against the outcome, paired, today minus change. Pass needs
all three: at least 500 player-seasons, a positive mean, and a 95% interval above 0. The
interval comes from 2,000 bootstrap resamples by the club he played most for in Y, seed 0.

As in MC-0071, only players who went on to play are scored, which leans against a change
that lowers unproven players.

**Check** (must hold, at the last run with all the data): players with 1,500+ minutes in the
current season and a birth date have a median absolute move of at most 0.5 in their current
season rank.

**Reported, not judged:** how many players move and the mean move; the measure by league;
Chesterfield's Cook, Anisjko, Lamptey, Dyer, Duffy and Sotiriou in both arms; and, at the
last run, players with under 90 current-season minutes ranked above their latest club's
median 600+ minute player, in both arms.

Only summary numbers are saved (`results.json`).
