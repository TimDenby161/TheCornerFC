# Players back from international duty start less (I-019, MC-0111)

**Registered 2026-12-22, with `run.py`, before any result was read.** Research queue idea I-019.

## The question

After an international break, a club may rest players who have just played for their country. The
live start model (MC-0043, `player_ratings.start_features`, released weights) does not know about
national-team matches. In a club's league matches that come straight after its players' national
duty, do the predicted elevens hold more of the real starters when the chances of players who have
just played for their country are lowered?

Before registering, only the amount of national-team data was counted (no start rates, no model
output): 46,804 national-team appearances in `national_fixture_players`, with minutes played in
national fixtures from 2023-03-23 (8,468 appearances by 2,219 players in 2023; 7,309 by 2,395 in
2024; 12,670 by 3,776 in 2025; 18,337 by 4,639 in 2026). Player ids are API-Football's, the same
as the club tables.

## Data and periods

One read-only extract of production (`run.py` writes `inputs.json.gz`, gitignored): MC-0106's
extract (`experiments/lineup_dead_rubbers/run.py` `extract`, imported unchanged: finished matches of
the leagues with player data from 2021-01-01, appearances, injury lists), plus every national-team
appearance with minutes above zero (player, kickoff, minutes).

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Validation | 2023-03-23 to 2024-06-30 | Choose the arm |
| Test | 2024-07-01 to 2026-12-22 | Read once: the chosen arm against production |

Validation starts on 2023-03-23 rather than RESEARCH.md's 2022-07-01, because no national-team
appearances are stored before that day.

## Rows

League team-matches with exactly 11 recorded starters and at least one earlier match in the team's
history (MC-0106's rows). Each player who could start is replayed as production does (the team he
last played for, not on that match's injury list, production's start logit from his history).

A team-match is a **target** when at least one of its candidates played for his country (minutes
above zero) after the team's previous recorded match and within the 14 days before kickoff: the
club's first match back from an international window. Every other league team-match is unchanged
in every arm.

## Arms

Each arm adds a shift to the start logit of a candidate with national-team minutes in that window;
others are unchanged. Then the eleven is picked as in MC-0106 (best goalkeeper, then the ten best
outfield logits).

- `any b`: b if he played at all, b in -0.25, -0.5, -1, -2.
- `per90 b`: b x min(national minutes / 90, 3), b in -0.1, -0.25, -0.5.

How far a player travelled is not in the data (no venue locations), so it is not an arm.

The arm is chosen on validation target team-matches by mean correct starters, the first arm in the
order above kept unless another is better by more than 0.005 (MC-0106's tie rule).

## Pass rule

On test target team-matches, the chosen arm ahead of production by **at least 0.05 correct
starters a team-match**, with the **95% interval (bootstrap over ISO weeks, MC-0106's) wholly above
zero**. The summary reports it as a share of the eleven (correct starters / 11).

Also reported, not part of the rule: the difference over all test league team-matches (zero
outside targets), how often production picks players with national minutes against how often they
really start, and how many elevens changed.
