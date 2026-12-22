# Late-season stakes from each league's real places (I-016, MC-0112)

**Registered 2026-12-22, before `run.py` was run.** Idea I-016 from the research queue, following
MC-0105 (`experiments/late_season_stakes`), which used the top and bottom three of every table as a
stand-in for each league's places, failed its rule and showed a hint in the last eight rounds.

## Question

Do MC-0105's stakes features, with each league season's real places in place of the top-and-bottom
three, make A18's result chances better?

## The places (data checked before registering; no result looked at)

`extract.py` reads the stored standings (`standings.description`, the feed's label for each table
position) read-only from production into `inputs.json.gz` (gitignored): 8,845 rows, 430 league
seasons, 97 to 122 tables a season, almost all with descriptions. Per league season, from its
largest group:

- **Top zone** = the leading positions whose description is set and does not mention relegation:
  titles, promotion, promotion play-offs, European and continental places, a championship round or
  play-off qualification. Reaching any of them is what is at stake.
- **Bottom zone** = the trailing positions whose description mentions relegation (relegation and
  relegation play-offs), except "relegation round" (a split, not a drop).
- A league season with stored places but no relegation place (MLS, the A-League and others) has
  **no bottom zone**: every side is safe. A league season with no stored places falls back to
  MC-0105's proxy of three.

The descriptions are the season's fixed rules, so using them before each match sees no result.
Coverage on the league regular-season matches the features reach: real top zone 97% (85,167 of
87,653), real bottom zone or no relegation 99% (86,447), proxy for the rest.

## What is run

`run.py` is MC-0105's `run.py` copied unchanged except the zones (`places()` and the two lines in
`stakes()` that read them) and the report's labels and input digests. Everything else is the same:
A18 replayed (must reproduce its registered final gain over the base model within 0.0002, or the
run is invalid), the same eight `st_*` features, nothing tuned (minimum table ten teams, last eight
rounds = both sides with at most eight matches left), development 2022-07 to 2024-06, final
2024-07-01 to 2026-10-11 scored once on matches finished in 90 minutes, identical rows.

## Metric and pass rule (MC-0105's)

Mean paired result log loss, candidate minus A18, 95% bootstrap interval clustered by ISO week, on
every final-period match. **Passes only if all hold:** the baseline reproduces A18; the final 95%
interval lies wholly below zero; development is better; and the last-eight-rounds matches are
better on average. Reported alongside: the segments, Brier, RPS, seasons, competitions and the
goal markets.

## What it is not

The final period has been looked at by earlier experiments, including MC-0105's segments
(`unseen: partly`). A pass is a lead for the owner, not a release.
