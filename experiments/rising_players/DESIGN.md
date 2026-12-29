# Spotting players before they move up

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0135.json`.

## Question

Which players at smaller clubs will be playing for a clearly stronger one within a year? Can a score
built for that find them better than Ability, club, age, position, league and minutes do?

## Method

Uses `../breakouts/run.py`'s figures at each past date, from nothing later than that date.

- **Rows:** outfield players of 27 or under, 600+ minutes this season, seen in the last 120 days,
  at a club rated under 1,000.
- **Moved up (the target):** within 350 days he plays 450+ minutes for one club that was rated 40+
  points above his at the date, and that he had not played for before. Players who leave the 13
  leagues count as not moved up.
- **Baseline:** logistic regression on Ability, club level, age and its square, position, league and
  minutes.
- **New:** the same and his form: this season's stats percentile and how far it is above his past,
  last season's percentile, how far his club level has risen, his share of club minutes, eleven
  stats per 90 against his position, and percentile with age. Logistic, or gradient-boosted trees,
  whichever has the lower log loss on development (each date held out in turn; the penalty likewise).
- **Dates:** as in `../breakouts`. Models are fitted on development only.

## Rule

Passes if, on the test dates, log loss is below the baseline's with the 95% interval (players
resampled, 2,000 draws) wholly below zero, and its 50 likeliest a date hold at least as many who
moved up as the baseline's 50. Reported, not deciding: the same count for lists sorted by Ability, by
stats percentile and by goals and assists, and whether stated chances match what happened.

Known limits: a move is what a club decided, not proof he was good enough; fees, contracts and
injuries are not in the data.

`run.py list` prints today's players, fitted on every date with a finished year. It decides nothing
and is not committed.

Cost: none. No database, no API.
