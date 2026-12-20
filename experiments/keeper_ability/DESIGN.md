# Keepers rated on ability, with a small penalty for being dropped when fit · 20 December 2026 (MC-0074)

The owner's design (2026-12-20), after MC-0070's 20% and MC-0073's 5% markdowns: a keeper's
rating is his ability, from his club's level and his stats, and whether he is the first choice
is a small, separate signal. A keeper missing because he is injured is still the first choice;
one who is fit and on the bench has been dropped, and sits close behind, not far behind.

## The change (keepers only)

1. **No selection markdowns in his evidence or rank.** Keepers' season evidence takes no
   season-share markdown (`season_model(..., keeper_share_markdown=False)`), and the backup rule
   goes.
2. **First choice when fit.** f = starts / (starts + times on the bench) over his league season
   totals (`player_seasons`, any league and club) for the current season and the one before.
   Matches he was not in the squad for (injured, ill, away) count neither way. With no starts
   and no bench appearances in those seasons, there is no penalty.
3. **A small, capped penalty.** His current rank and projections lose
   P x min(1, max(0, (0.8 - f) / 0.8)) points (`dropped_penalty`): nothing for a keeper who
   starts at least 80% of the matches he is fit for, the full P for one who never does. P is
   chosen by the data from 0, 1, 2 and 3 (the owner's cap).

Outfield players, `fixture_player_ranks`, the predicted XIs and the match model are untouched;
the keeper line's weight in the match margin is 0.

## How it is judged

Written before any result. `python -m experiments.keeper_ability.evaluate`, read-only, on
production, with the replay of `experiments/keeper_recent` (the season model on the data known
at a cutoff).

**Estimates.** At 1 July of 2022, 2023, 2024 and 2025 (season Y), each keeper's pre-season
estimate is his projection for Y: today's model (live, with the season-share markdown and the
backup rule) against the change at each P.

**Outcome.** His evidence for season Y (club level and stats, before the keeper shift, which
is then applied) from a final run with all the data, for keepers who played at least 900
league minutes and at least 80% of their club's league minutes in Y, so no markdown touches it.

**Choosing P.** On 2022 and 2023, the P with the lowest mean absolute error.

**Main measure, on 2024 and 2025.** Absolute error, paired by keeper-season, today minus the
change at the chosen P (positive: the change is closer). Pass: at least 200 keeper-seasons and
the 95% interval's lower end (2,000 bootstrap resamples by club, seed 0) above -0.25, so the
change is at least as accurate as today within a quarter of a point. A lower end above 0 is
reported as an improvement.

**Checks.** Outfield season ranks identical at the last cutoff; keeper line weight 0.

**Reported, not judged:** the error at each P on 2022-23; the mean gap between each club's
top two keepers at the last cutoff in both arms; Chesterfield's Boot and Hemming in both arms
at the last cutoff, with f.

Only summary numbers are saved (`results.json`).

Amended 2026-12-20, before any result: the first production run scored nothing and stopped,
because calendar-year leagues have begun season Y by 1 July, which made Y the current season for
every keeper. Each replay now uses only seasons before Y.
