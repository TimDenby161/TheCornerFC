# Early form in the live Ability

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0137.json`.

## Question

MC-0136 put a rebuilt Ability closer to what players do next. Part of that may have been faults of
the rebuild. Does early form still help the live formula?

## Method

- **Live figure:** `player_ratings.season_model` itself, with production's settings, replayed at past
  dates on production's data as known then (read-only): current-season rank, as the site shows it.
  Not replayed: hand-set caps. Averages and spreads of each stat use all dates, for every arm alike.
- **Rows, target, dates, early-form features:** as MC-0136 (`../early_breakouts/run.py`), for players
  with a live figure. Each date's average is taken out.
- **Two fits on development dates only,** both ridge: C knows the live figure and its square, position,
  club level and age; N knows the same and the early form (this season against his past, the same for
  under-22s and for a step up in level, last eight games, eleven stats, starts, minutes).
- **The change tested is live + (N - C):** early form's part alone. What C corrects is not claimed.

## Rule

Passes only if live + (N - C) has squared error at least 1% below live's on the test dates, with the
95% interval (players resampled, 2,000 draws) wholly below zero, for all rows; is below with the
interval clear of zero on breakouts and with rows weighted for who keeps playing; and N is below C,
interval clear of zero. Reported, not deciding: by age, under 900 minutes, attackers, and early finds.

Known limits: the test dates were read in MC-0134 to MC-0136 and the features come from there, so
only the live figure is new here.

Cost: none. Reads the database once, no API.
