# Line-up defenders: a midfielder isn't predicted at full-back

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0126.json`.

## Question

The start model picks the eleven likeliest starters, then places them into the usual formation.
When a club's full-backs share the starts, the eleven can hold none for one side, and a midfielder
fills it: Merino, who has only started in midfield, was Arsenal's right-back while White, a
right-back, was next in line. MC-0066's swap acts only below a fit of 0.3 (a defensive midfielder
at full-back is 0.4) and MC-0117 covers the striker only. Does asking for a player who plays there
put more predicted players where they start, without getting fewer starters right?

A player **plays** a slot if, from his starting roles in his window and his last start (or his
listed position, with no starts recorded):

- centre-back and full-back slots: he has started anywhere in defence (CB, full-back, wing-back)
- wing-back slots: the same, or as a winger or wide midfielder
- striker slots: MC-0117's rule, as now
- other slots (arm `all_20` only): one of his roles fits the slot at 0.5 or more, whichever side

## Arms

All act only on an eleven with someone in a slot he doesn't play. The eleven are first placed again
with that counted against them. While any such slot is left, one of the two likeliest unpicked
players who play it, with at least the arm's chance of starting, comes in for the outfielder whose
removal leaves the fewest such slots, then the most chance and role fit. If the number of such
slots doesn't fall, production's eleven stay.

- `production`: as now
- `defence_05`: defensive slots, a chance of 5% or more
- `defence_20`: defensive slots, a chance of 20% or more
- `all_20`: every outfield slot, a chance of 20% or more

## Endpoint and rule

As `experiments/lineup_striker`. One run of `compute_player_ratings` on production, read-only,
writers stubbed. Every finished league team-match with 11 recorded starters where an arm changes
the eleven or its places.

- Right place: predicted players who started in the role group they were placed in.
- Right starters: predicted players who started.

1. On validation (2023-07-01 to 2024-06-30), the arm with the higher mean right place is chosen,
   from those with right starters no lower than production's if there are any.
2. Test, 2024-07-01 onwards, over the team-matches the chosen arm changes, against production,
   paired: it passes if right place is higher with the 95% UTC-week bootstrap interval (2,000
   draws, seed 20261229) above zero, **and** mean right starters is no lower.

Also reported, not judged: every arm on test, and how many upcoming elevens would change.

## Running

    python scripts/environment.py production
    python experiments/lineup_defenders/run.py

Cost: none. Read-only, no API. A release changes only how the nightly and the match-day re-pick
choose and place an eleven.
