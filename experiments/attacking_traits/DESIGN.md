# Attacking, one trait at a time

Registered 2026-12-29, before any test result was read. Model change record: `changes/MC-0130.json`.
The same test as `defending_traits` (MC-0125), for strikers, wingers with attacking midfielders, and
central midfielders. Nothing in production changes.

| Trait | Measure | Chance to do it |
|---|---|---|
| `shooting` | shots on target | his side's share of the ball |
| `creating` | key passes | the same |
| `dribbling` | dribbles won | the same |
| `wins_fouls` | fouls won | the same |
| `works_back` | tackles and interceptions | the same (less ball, more to do) |
| `finishing` | goals, of shots on target | those shots |
| `beats_man` | dribbles won, of those tried | those tried |
| `keeps_ball` | passes completed, of those tried | those tried |
| `strength` | physical duels won, of those contested (MC-0125's) | those duels |

How far a count moves with the ball and the gap in club level is measured on matches before 2024-07.
Last 100 league appearances within 1,100 days, fading, pulled to the position's average; against the
average of his position in his league.

**Rows.** 900+ minutes in his last 20 league appearances and in his next 20. Development cut-offs
2022-07 to 2024-01 set the fading and the pull; test cut-offs 2024-07 to 2026-01.

**Rule.** A trait passes if, on the test: among players who changed club the rank correlation of
before with after is at least 0.30 with the 95% interval above 0.20; and the deviance of what he does
in his next 20 games is lower than from his last 20 games as production counts them (per 90, or the
plain share, lightly pulled), interval below zero. Players resampled, 500 and 1,000 draws. The
registered summary averages the second comparison over the nine traits, each as a share of production's.

Known limits: development scores were read first. Goals and shots include penalties. Production's own
finishing uses expected goals; here it is the plain share. The feed gives shots on target, not all
shots. A trait that repeats need not make a better player (MC-0128).

    python experiments/attacking_traits/run.py    # results.json, under a minute

Cost: none. No database, no API.
