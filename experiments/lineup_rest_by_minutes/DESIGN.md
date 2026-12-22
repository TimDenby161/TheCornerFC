# Rotation by recent minutes for clubs with nothing to play for (I-017, MC-0110)

**Registered 2026-12-22, with `run.py`, before any result was read.** Research queue idea I-017.

## The question

MC-0106 found that production's predicted elevens hold fewer real starters for clubs with nothing
to play for late in a league season (8.71 against 8.90 in other late matches), but raising young
players' chances did not recover any of it. A club resting players may rest those who have played
the most lately rather than the oldest. In those matches, do the predicted elevens hold more of
the real starters if players with many minutes in the previous three weeks have their chances
lowered?

Nothing about this question was looked at before this registration. MC-0106's own result (age
shift, no gain) is the only earlier reading of these rows.

## What the start model already does

Production's start model (MC-0043, `player_ratings.start_features`, released weights) already
uses a player's minutes over the team's last five matches, with a large positive weight: in every
match, more recent minutes mean a likelier start (continuity). MC-0044 (`experiments/lineup_rotation`)
added busy-week features (a short rest or a busy next match, times started last) for every match
and found no help. Neither lowers a heavily used player's chance where the club has nothing at
stake, which is the shift tested here.

## Reused unchanged from MC-0106

`experiments/lineup_dead_rubbers/run.py` is imported, not copied (its sha256 is written into
results.json): the read-only extract (`extract`), MC-0105's stakes and the settled flags
(`stake_flags`, top three and bottom three as the zones, last eight rounds), production's start
model replay and candidate pool (`build`), and the week bootstrap (`bootstrap`). Rows, periods,
seed, the tie margin, the choice order and the pass rule are MC-0106's.

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Validation | 2022-07-01 to 2024-06-30 | Choose the arm |
| Test | 2024-07-01 to 2026-12-22 | Read once: the chosen arm against production |

**Target rows**: league team-matches with exactly 11 recorded starters and some history, in a late
match (both sides at most eight league matches left) for a settled team. Every arm equals
production outside the target rows.

## Recent load

`L` = the player's minutes in every match of the extract (any competition held for the leagues
with player data, any team) that kicked off in the 21 days before this kickoff, divided by 90.
Matches outside those leagues (national teams, other cups) are not in the extract, so `L` counts
what is held only.

## Arms

On target rows only, each candidate's start logit is shifted:

- linear: `z' = z + b * min(L, 4)` with b in {-0.1, -0.25, -0.5, -1};
- heavy: `z' = z + c * [L >= 3]` with c in {-0.5, -1, -2}.

Seven arms, in that order (smallest shift first, linear before heavy). A shift common to every
player cannot change who is picked; `L` differs between players, so each arm can.

## Endpoint and rule (MC-0106's)

Metric `accuracy`: the share of the predicted eleven who started (correct starters / 11), mean over
team-matches, paired against production on the same rows; 95% interval from a bootstrap over UTC
ISO weeks, 2,000 draws, seed 20261222.

- **Choice:** on validation target rows, arms in the order above; a later arm replaces the choice
  only if its mean is higher by more than 0.005 starters. The chosen arm is always read once on
  test.
- **Pass:** on test target rows, the chosen arm ahead of production by at least 0.05 correct
  starters a team-match, with the 95% interval wholly above zero. Anything less fails.
- Reported, not deciding: validation for every arm; the test difference over all league
  team-matches; mean `L` of real starters and of predicted starters on target rows; how many
  test elevens the chosen arm changed.

## What it is not

The zones are a proxy, so a fail does not rule out stakes measured with real places. A pass is a
lead for the owner, not a release: a release would add the table and three weeks of minutes to the
nightly line-up build.

## Cost

None. No API calls; one read-only extract of production. A release would read tables already in
the database.

## Running

    python scripts/environment.py production
    python experiments/lineup_rest_by_minutes/run.py
    python experiments/research_record.py MC-0110 experiments/lineup_rest_by_minutes/run.py
