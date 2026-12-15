# Line-up availability: knowing who is out before the match's injury list

Registered 2026-12-15, before any result was read. Model change record: `changes/MC-0064.json`.

## Question

The line-up model learns who is out only from API-Football's injury list for the match itself,
which appears a day or two before kickoff, and from our manual absences. Until then a player
who missed the last match injured, or is banned, is treated as fit: on 2026-12-15 Fulham's
predicted XI held King and then Larsson, Sunderland's Le Fée, all at 0% on FPL. The owner
(2026-12-15): use everything we have, FPL's flags in the Premier League and the injuries API
elsewhere. Does that put more of the real starters in the predicted XI?

## Arms

One run of `compute_player_ratings` on production, read-only, writers stubbed (as
`lineup_slots`). `_pick_lineup` is wrapped: production's answer is returned unchanged and, for
each finished league team-match, the eleven is also picked with each arm's exclusions and
weights, from the same candidates and chances.

- `final`: production as it is (the match's own injury list, as finally published)
- `blind`: no exclusions: the match's own list not yet out (what the site shows in the days before)
- `carry`: `blind` less everyone on the team's previous match's list as "Missing Fixture" who
  didn't play in it
- `fpl` (Premier League): `blind` less everyone FPL gave no chance (status injured, suspended,
  unavailable or not in squad, or a return date after kickoff, as `fantasy.fpl_availability`)
  in its latest capture at least 48 hours before kickoff and at most 7 days; a doubtful
  player's chance of starting is multiplied by FPL's chance of playing (that gameweek only)
- `fpl_carry` (Premier League): `fpl` and `carry` together
- `final_fpl` (Premier League): `final` with `fpl`'s exclusions and weights added (the match-day view)

## Endpoint and rule

Correct starters: of the predicted eleven, how many started. Paired per team-match, 95%
interval from a UTC-week bootstrap (2,000 draws, seed 20261215).

- **A, FPL (Premier League):** `fpl` minus `blind`, every PL team-match with a qualifying FPL
  capture (from 2026-09-29). Passes at a mean above 0 with the interval above zero.
- **B, carried injuries (other leagues):** `carry` minus `blind`, non-PL team-matches from
  2024-07-01. Passes at a mean above 0 with the interval above zero. 2023-07 to 2024-06 reported.
- **Checks, reported, not deciding:** `fpl_carry` minus `fpl` (whether carrying adds to FPL in
  the PL); `final_fpl` minus `final` (whether FPL's flags still help once the list is out:
  released only if the interval's lower end is above -0.05); `carry` minus `blind` in the PL;
  how many predicted starters FPL had at no chance, per arm.

A release follows the arms that pass: FPL's flags for Premier League sides, the previous
match's list for other leagues until the match's own list is out.

## Running

    python scripts/environment.py production
    python experiments/lineup_availability/run.py

Cost: none. Read-only, no API; four small extracts (fixtures, injury lists, starters, FPL's
flagged players per capture) and one model run. A release adds one small read of the latest
FPL capture's flagged players to the nightly and match-day runs.
