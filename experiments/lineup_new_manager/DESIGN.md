# Line-ups after a manager change: does the new manager's own XIs predict better?

**Registered 2026-12-22**, with `run.py`, before any result was read. Change record MC-0100.
Research queue idea I-006.

## The question

The start model (MC-0043, `player_ratings.start_features`) scores each player from his starts and
minutes in the team's last 20 league matches with data, whoever picked those teams. After a
manager change, the XIs from before the change say less about who starts. Do the predicted XIs
in a new manager's first ten matches hold more of the real starters if the start features are
worked out from his own matches only?

Nothing was looked at before this registration except how often the data is filled (below).

## The data, and why the periods differ from the brief

The only manager per match in the database is the coach on each line-up
(`fixture_formations.coach_id`). On production on 2026-12-22 it is filled for 31% of league
line-ups in 2024/25 and 99% from 2025/26; before July 2024 it is empty. `coach_careers` is empty.
So settings cannot be chosen before 2024-07-01, as `experiments/RESEARCH.md` asks. Instead:

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Validation | 2024-07-01 to 2025-06-30 | Choose K (below) |
| Test | 2025-07-01 to 2026-12-22 | Read once: the chosen K against production |

League appearances from 2023-07-01 are read so every team has its 20-match history.

The coach on a match's own line-up stands for the manager known before kickoff (a release would
read the current manager and his start date from `team_coaches`). A caretaker named only on the
day counts as a manager here: a small advantage to the idea, noted.

## Rows

League team-matches with exactly 11 recorded starters, a known coach, and at least one earlier
match in the team's history (as `lineup_rotation`). A team-match is **in a manager-change window**
when the coach is known, the team's last `r` matches (r from 0 to 9) were under the same coach,
and the match before those had a different known coach: it is the new manager's match number
r + 1, from 1 to 10.

## Arms

The pool, the exclusions (the match's injury list) and the pick (best keeper, best ten
outfielders by chance, released weights `START_INTERCEPT`, `START_WEIGHTS`) are production's, as
replayed in `experiments/lineup_rotation`. Only the history the features are computed from
changes, and only inside a window:

- **production**: the last 20 matches, as released.
- **K = 1, 3, 5**: once the new manager has had at least K matches (r ≥ K), the features use only
  his r matches; before that, as production. Players from the old regime stay candidates (they
  played in the last 20) but their starts under him are what count.

Outside a window every arm is production, so nothing else can move.

## Endpoint and rule

Metric `accuracy`: the share of the predicted eleven who started (correct starters / 11), mean
over window team-matches. Paired per team-match against production on the same rows; 95%
interval from a bootstrap over UTC ISO weeks, 2,000 draws, seed 20261222.

- **Choice:** on validation windows, the K with the highest mean (ties within 0.005 starters
  go to the larger K, the smaller change). Production is not a choice: the chosen K is always
  read once on test.
- **Pass:** on test windows, the chosen K ahead of production by at least 0.05 correct starters a
  team-match (0.05/11 in share) with the 95% interval wholly above zero. Anything less fails and
  is ruled out.
- Reported, not deciding: validation for every K; test by match number under the new manager
  (2–4, 5–10); how many window team-matches each K actually changed.

A pass goes to the owner. A release would read `team_coaches` (current manager, start date) in
the nightly line-up build and cut the history at his start, with a test that it matches this
file on fixed inputs.

## Cost

None. No API calls; one read-only extract of production (league appearances, injury lists, the
coach on each line-up). A release adds one small read of `team_coaches`, already in the database.

## Running

    python scripts/environment.py production
    python experiments/lineup_new_manager/run.py
    python experiments/research_record.py MC-0100 experiments/lineup_new_manager/run.py
