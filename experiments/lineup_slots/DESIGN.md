# Line-up slots: placing the predicted eleven in the right positions

Registered 2026-12-14, before any result was read. Model change record: `changes/MC-0049.json`.

## Question

The start model picks a team's eleven; they are then placed into its usual formation, slot by
slot, the most likely starter first taking the slot he fits best (chance x role fit, greedy). A
regular who sometimes plays wide can take a central slot and leave a central midfielder the
wide one (Hull, 14 December: Crooks at CM, Gourna-Douath at RM, the other way round from the
last match). Does a better placement put more of the predicted players in the positions they
then start in?

## Arms

The eleven are production's in every arm; only their slots differ.

- `production`: greedy by chance x fit (`_select_lineup`)
- `best_fit`: the placement with the largest total role fit over all eleven (assignment
  problem); chance x fit only breaks ties
- `recent_role`: as `best_fit`, with his last start's role counting as much as all his other
  starts in his window together, so where he played last time weighs most

Role fit is production's (`role_fit` over the roles he started in within his window).

## Endpoint and rule

One run of `compute_player_ratings` on production, read-only, writers stubbed (as
`lineup_accuracy`). Every finished league team-match with 11 recorded starters: the number of
the predicted eleven who started in the role group they were placed in (CB, FB, WB, DM, CM, AM,
W, ST, GK). Exact role reported too.

1. Of `best_fit` and `recent_role`, the higher mean on validation (2023-07-01 to 2024-06-30) is
   chosen.
2. Test, 2024-07-01 onwards: chosen minus production per team-match, paired, 95% interval from a
   UTC-week bootstrap (2,000 draws, seed 20261214). It passes at +0.05 players per team-match or
   more with the interval above zero.

Not changed or judged: who is picked (correct starters stay the same in every arm, reported as a
check).

## Running

    python scripts/environment.py production
    python experiments/lineup_slots/run.py

Cost: none. Read-only, no API; one extract of recorded starters and one model run. A release
changes only how the nightly places its predicted eleven.
