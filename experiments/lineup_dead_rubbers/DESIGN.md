# Rotation when a club has nothing to play for (I-013, MC-0106)

**Registered 2026-12-22, with `run.py`, before any result was read.** Research queue idea I-013.

## The question

Late in a league season, a club that can neither reach the top places nor be caught by the bottom
ones may rest regulars and give young players a start. The start model (MC-0043,
`player_ratings.start_features`, released weights) does not know the table or a player's age. In
those matches, do the predicted elevens hold more of the real starters if young players' chances
are raised and older players' lowered?

Nothing was looked at before this registration.

## Stakes: MC-0105's construction, reused unchanged

`stakes()` from `experiments/late_season_stakes/run.py` (imported, not copied): the league table
before each regular-season match (rounds starting "Regular Season", 3/1/0 points, matches at the
same kickoff not seeing each other), with the **top three and bottom three of every table standing
in for each league's real places** (a registered proxy: real promotion, European and relegation
places are not in the data). A side is **settled** when it can no longer reach third's current
points and cannot be caught by the side third from bottom. A match is **late** when both sides
have at most eight league matches left, this one included. League-seasons with fewer than ten
teams get nothing.

## Data and periods

One read-only extract of production (`run.py` writes `inputs.json.gz`, gitignored): every finished
match of the leagues with player data (`config.MATCH_PLAYER_LEAGUES`) from 2021-01-01, with round,
season and score (for the tables); their appearances (minutes, started, position) and injury lists
(for the start model); players' birth dates.

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Validation | 2022-07-01 to 2024-06-30 | Choose the arm |
| Test | 2024-07-01 to 2026-12-22 | Read once: the chosen arm against production |

## Rows

League team-matches with exactly 11 recorded starters and at least one earlier match in the team's
history (as `experiments/lineup_new_manager`). **Target rows**: the match is late and this team is
settled. Every arm equals production outside the target rows.

## Arms

Pool, exclusions (the match's injury list, players last seen at another club) and pick (best keeper,
best ten outfielders by chance) are production's, replayed as in `experiments/lineup_new_manager`.
On target rows only, each candidate's start logit is shifted:

    z' = z + dy * [age < 22] + do * [age >= 30]       (age at kickoff; no birth date: no shift)

with dy in {0, 0.5, 1, 2} and do in {0, -0.5, -1}, (0, 0) excluded: eleven arms. A shift common to
every player cannot change who is picked, so only age-dependent shifts are tested.

## Endpoint and rule

Metric `accuracy`: the share of the predicted eleven who started (correct starters / 11), mean over
team-matches, paired against production on the same rows; 95% interval from a bootstrap over UTC
ISO weeks, 2,000 draws, seed 20261222.

- **Choice:** on validation target rows, arms in order of size (|dy| + |do|, then dy, then |do|); a
  later arm replaces the choice only if its mean is higher by more than 0.005 starters.
  Production is not a choice: the chosen arm is always read once on test.
- **Pass:** on test target rows, the chosen arm ahead of production by at least 0.05 correct
  starters a team-match, with the 95% interval wholly above zero. Anything less fails.
- Reported, not deciding: validation for every arm; the test difference over all league
  team-matches (zero outside target rows); production's accuracy on target rows, other late rows
  and earlier rows; the share of real starters under 22 on target and other late rows; how many
  test elevens the chosen arm changed.

## What it is not

The zones are a proxy, so a fail does not rule out stakes measured with real places. A pass is a
lead for the owner, not a release: a release would add the table and players' ages to the nightly
line-up build.

## Cost

None. No API calls; one read-only extract of production. A release would read tables already in
the database.

## Running

    python scripts/environment.py production
    python experiments/lineup_dead_rubbers/run.py
    python experiments/research_record.py MC-0106 experiments/lineup_dead_rubbers/run.py
