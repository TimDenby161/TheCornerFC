# Line-up rotation: do busy weeks and position help the chance of starting?

**Registered 2026-12-14**, with `run.py`, before any data was read for it. Change record
MC-0044. Follows MC-0043 (`experiments/lineup_accuracy`).

## The question

The owner, 2026-12-13/14: will the predicted XI "take into account how often teams rotate their
squads in cups or in busy weeks? and which positions they usually rotate?", then "do 1 and 3":
(1) busy weeks, (3) rotation by position. The start model (MC-0043) scores each player from his
own recent starts and minutes, but doesn't know that his team played two days ago or plays
again in three, and weighs recent starts the same for a keeper as for a winger.

Unlike MC-0043, **nothing was looked at before this registration**: no exploratory replay of
these features in any period.

## Candidates

All are logistic models of the chance of starting, fitted on the training period only, with
the XI picked as released (best keeper and best ten outfielders by chance). A feature that is
the same for every player of a team can't change the order within it, so busy weeks enter as
interactions with the player's own recent starting.

- **base**: the released model's 10 features (`player_ratings.START_FEATURES`), refitted here on
  the same rows (it must reproduce the released weights to within rounding: checked).
- **A, busy weeks**: base plus `started_last` multiplied by each of
  - `short_rest`: the team's previous match (any competition) kicked off less than 4 days before;
  - `busy_next`: its next match (any competition) kicks off less than 4 days after;
  - `cup_near`: a cup or European match of the team within 4 days either side.
- **B, position**: base plus `started_last` and `starts_last5` multiplied by each of
  is-keeper, is-defender and is-forward (midfielders the reference): six features. A player's
  position is the one he is most often listed at (G, D, M, F) in the team's last 20 matches with
  data.
- **C, both**: base plus A's three and B's six.

A team's calendar is every finished fixture of it in the database since 2020-07-01 (leagues,
cups, Europe); live, upcoming fixtures count too. In replay the next match's date is the date it
was played, which may differ from the schedule known beforehand: a small advantage to A and C,
noted.

## Evaluation

A light replay of the released rule on its own candidate pool, built as production builds it:
everyone who played or started for the team in its last 20 league matches with data, still at
the club, not on the fixture's injury list (production also requires a stat score, which drops
very few; that applies to every candidate alike). Scored: league team-matches with exactly 11
recorded starters.

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Train | 2021-07-01 to 2023-06-30 | Every candidate is fitted here |
| Validation | 2023-07-01 to 2024-06-30 | One of base, A, B, C is chosen: the highest mean correct starters; within 0.005 of a simpler one, the simpler (base < A < B < C) |
| Test | 2024-07-01 to 2026-12-13 | Read once: the chosen candidate against base |

- **Primary:** mean correct starters out of 11, chosen against base, on identical team-matches,
  paired bootstrap over UTC ISO weeks, 2,000 draws, seed 20261214, 95% interval.
- Descriptive, test period: the same split into busy team-matches (short rest or busy next)
  and the rest; correct picks by line (keeper, defence, midfield, attack).

**Release criterion:** a chosen candidate other than base, ahead on test by at least 0.05
starters a team-match with the 95% interval above zero. Anything less is "not shown" and nothing
changes. A pass goes to the owner; a release then moves the same features into
`player_ratings.py` with a test that they equal this file's on fixed inputs.

## Cost

No API calls. One read-only extract (appearances with position, injury lists, team calendars).
A release would add a calendar of kickoffs per team to the nightly rebuild (in memory) and three
to nine numbers per candidate to the lineup snapshots' chances (no new fields).
