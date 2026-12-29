# Seeing a breakout early, in Ability itself

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0136.json`.

## Question

From five games into a season, can Ability be put closer to how good a player turns out to be, by
learning which early signs last, without making anyone else's worse?

## Method

Ability is rebuilt at past dates by `../breakouts/run.py` (its limits apply; on 22 December 2026 the
rebuilt figure and the live one correlate at 0.946 over 4,530 players).

- **Rows:** outfield players with 270+ minutes this season, seen in the last 120 days, with 900+
  minutes over the next 350 days, on the first of every other month.
- **Target:** production's rank evidence over those 350 days.
- **Dates:** development September 2022 to July 2023; test August 2024 to December 2025.
- **Each date's average is taken out of every figure and target,** so lifting everybody earns nothing.
- **Arms,** each adding a correction to Ability, fitted on development only:
  - `simple`: ridge on how far this season is above or below his past, the same for under-22s and for
    players new to a higher level, his last eight games against his season, and age;
  - `full`: ridge on those and eleven stats per 90 for his position, share of games started, minutes,
    club, position;
  - `trees`: small boosted trees on the same as `full`.
- The arm with the lowest development error is tested (dates held out in blocks of about four
  months); `simple` is kept if within 0.2% of the best.

## Rule

Passes only if, on the test dates: squared error over all rows is at least 1% below production's with
the 95% interval (players resampled, 2,000 draws) wholly below zero; it is also below, interval clear
of zero, on breakouts (5+ points above their past); and it is still below over all rows when each is
weighted by how unlikely he was to get 900 minutes (so it isn't only learning who survives).
Reported, not deciding: players who aren't breakouts, by age, and early finds: of the 50 players a
date with under 900 minutes put furthest above their past, how many end 10+ above it.

Known limits: the test dates overlap those read in MC-0134 and MC-0135, which suggested the under-22
and higher-level terms. Rows for one player overlap; the interval resamples players.

A pass is evidence for the rebuilt figure. The live formula needs its own check before release.

Cost: none. No database, no API.
