# A 5% keeper markdown for the manager's current choice · 20 December 2026 (MC-0073)

MC-0070 scales a keeper's current rank by the squad markdown at his share of his club's last
five league matches: up to 20% (`SQUAD_MARKDOWN`), the figure the old backup rule used. The
owner judged that too much (2026-12-20): at Chesterfield, Boot (no recent minutes) fell from
about 62.8 before the markdown to 49.2, against Hemming's 61.0, where the two should be close.
The owner chose 5%.

## The change

A keeper markdown of its own, `GK_SQUAD_MARKDOWN = 0.05`, used by `squad_scale`: the current
season's recent-share scaling and the backup rule (a keeper with no minutes this season). A
keeper with none of the last five matches' minutes loses 5% of his rank before the five-point
keeper shift, not 20%; at 80% of them or more, nothing, as now. Past seasons' evidence keeps
the season-share markdown (`SQUAD_MARKDOWN` in `keeper_rank`) and outfield players are
unchanged.

## How it is judged

Written before any result. `python -m experiments.keeper_cut.evaluate`, read-only, on
production, with MC-0070's replay (`experiments/keeper_recent/evaluate.py`: every Monday from
2024-07-01, the season model on the data known then, the same population of club-matches).
The season model's run is the same for both arms; only the final scaling differs: 20% (MC-0070,
live) against 5%.

**Main measure.** Whether the higher-rated keeper started, paired by club-match, 5% minus 20%.
Non-inferiority: the 5% setting passes if the 95% interval's lower end (2,000 club-level
bootstrap resamples, seed 0) is above -0.01, so it keeps at least two thirds of MC-0070's gain of
0.031. At least 1,000 club-matches.

**Checks.** Keepers with a recent share of 0.8 or more are identical in both arms, and the keeper
line's weight in the match margin is 0.

**Reported, not judged.** The mean gap between each club's higher- and lower-rated keepers in
both arms, and Chesterfield's Boot and Hemming in both arms at the last cutoff.

Only summary numbers are saved (`results.json`).
