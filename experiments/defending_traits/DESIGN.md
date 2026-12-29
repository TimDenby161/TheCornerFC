# Defending, one trait at a time

Registered 2026-12-29, before any test result was read. Model change record: `changes/MC-0125.json`.

## Question

Production scores defending in one step from per-90 counts over the last 20 league games. Can each
part of defending be measured on its own, well enough that it is the player's and not his team's?
Traits that hold up are the parts a defending score can later be built from. This test changes
nothing in production.

## Traits (centre-backs; full-backs and wing-backs together)

| Trait | Measure | Chance to do it |
|---|---|---|
| `strength` | physical duels won, of those contested: all duels less tackles, take-ons, fouls and times dribbled past | the duels |
| `one_on_one` | tackles, of tackles and times dribbled past | those |
| `tackling` | tackles | the opponent's share of the ball |
| `reading` | interceptions | the opponent's share of the ball |
| `blocking` | blocks | the opponent's shots |
| `not_beaten` | times dribbled past (fewer is better) | the opponent's share of the ball |
| `clean` | fouls committed (fewer is better) | the opponent's share of the ball |
| `with_without` | chances his side gives up with him against without him: ridge over all players on expected goals against, less what club levels and home advantage say | minutes |

- How much a count moves with the ball, the shots and the gap in club level is measured (Poisson,
  within a player's own half-seasons), on matches before 2024-07, not assumed to be one for one.
- Memory: his last 100 league appearances within 1,100 days, fading; pulled to his position's average.
- Each figure is taken against the average of his position in his league.

## Rows and rule

A row is a centre-back or full-back at a cut-off with 900+ minutes in his last 20 league
appearances (540 days) and 900+ in his next 20 (365 days).

- Development: cut-offs 2022-07, 2023-01, 2023-07, 2024-01. Fading and pull are chosen here by
  repeat rate, then fixed. Development scores were read while writing this.
- Test: 2024-07, 2025-01, 2025-07, 2026-01.

A trait passes if both hold on the test:

1. **It is his.** Among players who changed club, the rank correlation of the figure before with
   the figure after is at least 0.30, with the 95% interval (players resampled, 1,000 draws) above 0.20.
2. **It beats today's figure** (the five counted traits only): Poisson deviance on the count over
   his next 20 games is lower than from production's figure (last 20, per 90, possession-adjusted
   in full), interval wholly below zero. Both know the minutes and how the games went.

The registered summary is the second comparison averaged over the five counted traits.

Known limits: a prototype looked at how similar measures repeat over the whole period, so the test
is partly seen. The last development cut-offs' next games overlap the first test cut-off's memory
window. A repeatable figure is not proof of a useful one: whether a defending score built from these
predicts better is a later test. Players who move are only those who go on playing. Strength is
what is left of duels, so it includes aerial and shoulder duels the feed does not separate.

## Running

    python experiments/defending_traits/run.py dev    # development only
    python experiments/defending_traits/run.py        # results.json (about a minute)

Cost: none. Reads saved read-only extracts (`extract.py` made the second); no API.
