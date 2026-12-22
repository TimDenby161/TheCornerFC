# Late-season matches with nothing at stake (I-010, MC-0105)

**Registered 2026-12-22, before `run.py` was run.** Idea I-010 from the research queue.

## Question

In the last rounds of a league season, a side that can no longer go up, go down or qualify may play
below its rank. A18 (the live match model since 2026-12-22) does not know the league table. Do
features built from the table as it stood before each match make A18's result chances better?

## The stakes features (built before any result was seen)

From each league's **regular-season** matches (`round` starting "Regular Season"; play-off,
split and cup rounds get none), in kickoff order, with matches at the same kickoff time not seeing
each other. Points are 3/1/0 from the full-time score; deductions are not in the data.

- **Season length** per team: a league-season with a later season of the same league in the frame
  is complete and uses its own largest per-team count; the last season of a league uses the
  previous season's (the fixture list, not results, says how long a season is).
- **Zones: a registered proxy.** Each league's real promotion, play-off, European and relegation
  places are not in the data and change by league and year. The top three and the bottom three of
  every table stand in for them. League-seasons with fewer than ten teams get no features.
- For each side: `reach_top` = (points of the team in 3rd − own points) / (3 × own matches left),
  above 1 when the side cannot reach 3rd's current points; `safe` = (own points − points of the
  team 3rd from bottom) / (3 × that team's matches left), above 1 when it cannot be caught;
  `settled` = both above 1. Plus the share of the season left and the settled difference: eight
  features (`st_*`), NaN outside league regular seasons.

## What is run

- **Baseline: A18 replayed** exactly as `experiments/pi_ratings/run.py` and
  `experiments/gap_ratings/run.py` do (A18's recipe from `architectures/chosen.json`, trees trained
  walking forward in half-season blocks). It must reproduce A18's registered final gain over the
  base model to within 0.0002, or the run is invalid.
- **Candidate:** the same trees with the eight stakes features added. Nothing is tuned: the zone
  (3), the minimum table (10 teams) and "the last eight rounds" (both sides with at most eight
  matches left) are fixed here.
- **Development:** both fitted walk-forward on 2022-07 to 2024-06 and compared there.
- **Final, scored once:** 2024-07-01 to 2026-10-11, matches finished in 90 minutes, identical rows.

## Metric and pass rule

Mean paired result log loss, candidate minus A18, 95% bootstrap interval clustered by ISO week
(`frame.paired_interval`), on every final-period match. **Passes only if all hold:** the baseline
reproduces A18; the final 95% interval lies wholly below zero; development is better; and the
last-eight-rounds matches are better on average. Reported alongside: the last eight rounds with a
settled side, the rest of the league season, cups and other rounds, Brier, RPS, seasons,
competitions and the goal markets.

## What it is not

The final period has been looked at by earlier experiments and A18's recipe was chosen with it in
view (`unseen: partly`). The zones are a proxy, so a fail does not rule out stakes measured with
real places. A pass is a lead for the owner, not a release.
