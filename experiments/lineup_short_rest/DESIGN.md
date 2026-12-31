# Line-ups on short rest: a better chance of starting (MC-0147)

**Registered 2026-12-31, with `run.py`, before any test result was read.**

## The question

The predicted elevens get fewer starters right when a club played three days ago than when it had
a week: 8.54 of 11 against 9.12 in the live record from 14 to 30 December 2026. The start model
(MC-0043) reads ten things about a player's own last 20 league matches. It doesn't know how long
ago the club played, who else plays his position, how much this club rotates, or who started the
cup or European match in between. Does a model that knows them pick more of the real eleven?

Already tried without help, and not repeated: short rest times "started the last match" (MC-0044),
minutes shifts for clubs with nothing to play for (MC-0110), a new manager's elevens weighted more,
returning internationals, bans. This test differs by using the club's habit, his competitors and
the cup elevens, and models that can combine them freely.

## Candidates

Every candidate is a player production would consider, with production's own rule for the pool.
Forty-nine numbers for each, from matches before this one only (`rest_features` in `run.py`):

- **his own**: production's chance; starts and minutes match by match over the last five; shares over
  5, 10 and 20; in the squad but unused; the same shares without matches on the injury list; how
  long he has been at the club; consecutive starts; load over 7 and 14 days; age; role;
- **his rivals**: his rank among the outfielders and in his role, the places his role has in the
  usual formation, the best rival's chance, how many rivals are likely;
- **his club**: days since its last match in any competition and to its next, the gap before that,
  its changes last time, on average, and in its earlier matches on short rest;
- **cups and Europe**: whether the match before or after is one, and who started those between.

No feature says who is missing for this match, so production's step that shares out a missing man's
place (MC-0142) still follows it, and a match-day re-pick needs no new chances. That step's five
constants are fitted again for each arm, as MC-0132 did, on the training period.

| Arm (simplest first) | What |
|---|---|
| `logistic` | A logistic model of all of them, and each again times how short the rest is |
| `trees_league` | 300 boosted trees of depth 5, without the nine cup and Europe features |
| `trees` | The same with them |

The trees' settings (depth, number, rate) were set by fitting on 2021/22 and looking at 2022/23.

## Periods

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Train | 2021-07-01 to 2023-06-30 | Every arm is fitted here |
| Validation | 2023-07-01 to 2024-06-30 | The arm with the most correct starters; a later one must beat the choice by more than 0.005 |
| Test | 2024-07-01 to 2026-12-13 | Read once: the chosen arm against production's current model |

Scored: league team-matches with exactly 11 recorded starters where every model compared fills an
eleven. Production's own `_pick_lineup` picks each eleven from the chances, so its rules for
strikers and defenders apply to both sides. "Production" is the line-up model as it stands on
staging at registration, MC-0142 and MC-0143 included: the harder of the two baselines, since the
live site didn't have those two yet.

## Measures

- **Primary:** mean correct starters of 11 over all test team-matches, chosen arm less production,
  paired; 95% interval from 2,000 bootstrap draws of whole UTC ISO weeks, seed 20261231.
- **Passes** if that interval is wholly above zero. Nothing is released by a result alone.
- Registered secondaries, not deciding: team-matches with at most 4.5 days since the club's last
  match in any competition (4 or fewer days' rest); log loss of starting over available candidates;
  the keeper right; each English division; the share of elevens with 6 or fewer right; matches from
  20 December to 6 January; and both sides without MC-0142's step, where
  production's is the chance of starting the live site used at registration.
- Reported: how many starters each model's own chances expect of its eleven. Where the chances are
  calibrated, that is about as many as this information can get right.

## What was already seen

- The test period has been used by earlier line-up tests (MC-0043 onwards), so it is not fresh.
- The live record of 14 to 30 December 2026 prompted this test, and a private look at that
  period's misses was read before this registration, after the features were written; it changed none
  of them. Those matches are not in the test, which ends on 13 December.
- Exploration for this test read only matches before 2024-07. Fitted on 2021/22 and scored on 2022/23
  with a simpler pick, the trees had 9.04 starters right against the released chance's 8.91 (8.93
  against 8.78 on short rest) and the logistic 8.99. 2023/24 was read for simple shares of starters kept, and no arm was scored on it.

## Limits

Stored injury lists don't say when a report arrived. Cup and European elevens are held for about
two in three such matches of these clubs, without minutes. The next match's date is the one it was
played on. League matches only.

## Cost

No API calls. One small read-only extract (cup elevens, formations, birth dates, bans); the rest comes
from extracts already saved. A release would read the last 30 days' cup elevens each night, a few
thousand rows, and add a few minutes to the nightly rebuild.

## Running

    python scripts/environment.py production
    python experiments/lineup_short_rest/run.py extract
    python experiments/lineup_short_rest/run.py
    python experiments/research_record.py MC-0147 experiments/lineup_short_rest/run.py
