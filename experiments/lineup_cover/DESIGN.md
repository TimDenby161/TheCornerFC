# Line-up cover: when a regular is out, who takes his place, and is a ban a demotion?

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0132.json`.

## Question

The start model gives each player a chance of starting from his own recent starts only. Two gaps,
both raised by the owner on 2026-12-29 from the round's predicted line-ups:

- **Nobody inherits a missing player's place.** With eight regulars out, Hull's available players'
  chances added up to 8.1 starters, not 11: a centre-back was in the eleven at 26%, a striker at 20%.
- **A match missed through a ban counts as being dropped.** Kelleher, Brentford's keeper, served a
  one-match ban and was free to play again at 70%, with his stand-in at 49%.

What was already seen: this round's stored chances for the 20 Premier League clubs (no results).

## Candidates

`p` is the released chance. All acts on the club's available candidates, keeper and outfield apart.

- **History**: `none` (as now); `ban`: the matches a player missed while on the injury list for a
  card or suspension are taken out of his history before his features are worked out; `any`: the
  same for every match missed while on the list, whatever the reason.
- **total**: the chances are shifted, equally in log-odds, until they add up to the training
  period's average number of starters who were candidates (outfield, and keeper).
- **cover**: outfield log-odds become a + b x logit(p) + c x V, then the shift. V is what he
  inherits: each missing outfielder's own chance, shared among the available in proportion to
  p(1 - p) x how well their starting roles fit his (`role_fit`). a, b and c are fitted on training.

Arms: `ban`, `any` (history alone), `total`, `cover`, `cover_ban`, `cover_any`.

The eleven is then picked and placed by production's own `_pick_lineup` from the new chances.

## Endpoint and rule

One read-only run of `compute_player_ratings` on production, writers stubbed, recording what each
finished league team-match with 11 recorded starters was picked from.

| Period | Kickoff (UTC) | Used for |
|---|---|---|
| Train | 2021-07-01 to 2023-06-30 | a, b, c and the totals |
| Validation | 2023-07-01 to 2024-06-30 | The arm with the lowest log loss of starting is chosen |
| Test | 2024-07-01 onwards | Read once: the chosen arm against production |

**Passes** if on test the log loss of starting, over every available candidate, is lower with the
95% UTC-week bootstrap interval (2,000 draws, seed 20261229) wholly below zero, **and** the mean
correct starters out of 11 is no lower.

Reported, not judged: every arm's log loss on test; correct starters where two or more expected
starters are missing; players just back from a ban (predicted against actual share starting);
calibration; the Premier League alone.

Limits: stored injury lists don't say when a report arrived; league matches only.

## Running

    python scripts/environment.py production
    python experiments/lineup_cover/run.py

Cost: none. Read-only, no API. A release adds a few seconds to the nightly and no stored rows.
