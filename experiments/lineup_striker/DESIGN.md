# Line-up striker: only a striker is predicted at striker

Registered 2026-12-24, before any result was read. Model change record: `changes/MC-0115.json`.

## Question

The start model picks the eleven likeliest starters, then places them into the usual formation.
When a club's strikers are out, the eleven can hold none, and a winger or attacking midfielder
(role fit 0.6 to striker) fills the slot without ever having started there. MC-0066's swap only
acts below a fit of 0.3. Does asking for a real striker put more predicted players where they
start, without getting fewer starters right?

A **striker** has a start at ST in his window, or his last recorded start was at ST, or has no
recorded starting role and is listed as a forward.

## Arms

All act only on an eleven whose striker slots hold someone who isn't a striker.

- `production`: as now (after `_swap_misfits`)
- `swap_slot`: if the eleven hold enough strikers, place them again with strikers first in the
  striker slots. If not, the likeliest unpicked strikers with a chance of starting of 5% or more
  come in for the non-strikers in those slots (least likely first)
- `swap_least`: the same, but the player who makes way is the non-striker outfielder whose
  removal leaves the highest total of chance and role fit once the rest are placed again

With no striker available, production's eleven stay.

## Endpoint and rule

One run of `compute_player_ratings` on production, read-only, writers stubbed. Every finished
league team-match with 11 recorded starters where an arm changes the eleven or its places.

- Right place: predicted players who started in the role group they were placed in.
- Right starters: predicted players who started.

1. On validation (2023-07-01 to 2024-06-30), the arm with the higher mean right place is chosen,
   from those with right starters no lower than production's if there are any.
2. Test, 2024-07-01 onwards, over the team-matches the chosen arm changes, against production,
   paired: it passes if right place is higher with the 95% UTC-week bootstrap interval (2,000
   draws, seed 20261224) above zero, **and** mean right starters is no lower.

Also reported, not judged: how often the player at ST started at ST, and how many upcoming
elevens would change.

## Running

    python scripts/environment.py production
    python experiments/lineup_striker/run.py

Cost: none. Read-only, no API. A release changes only how the nightly and the match-day re-pick
choose and place an eleven.
