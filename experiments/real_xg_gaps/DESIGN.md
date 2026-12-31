# Real xG where the feed has none

Registered 2026-12-31 as MC-0154, before any result was read and before the matches below were
fetched. The owner, 2026-12-31: use PitchAPI's data in the models.

**Question.** xG is the most valuable input the club rank has, and 46% of matches since July 2025
have none: the rank moves on an estimate from shot counts, or on goals alone. PitchAPI has shots with
xG for many of those competitions (`fetch.py`, `LEAGUES`), for this season and the last one or two.
Does the rank predict results better with those gaps filled?

**The arm, `filled`.** A match without the feed's xG and with PitchAPI's takes PitchAPI's (each
side's shots added up, shoot-outs and own goals left out), at production's own weights for a match
with xG (30% goals, K 10). Nothing is fitted. Every other match is as in production.

**Compared.** The replay of `shots_proxy` with the live settings (MC-0028: movers 0.5, new clubs 0.5
over 40 matches, shots at 0.5 and K 10), both arms through the same code. Only the rank term of each
stored projection is swapped, so this leaves out what the xG would add to the goal averages.

**Rows.** Matches from 2025-09-01 decided in 90 minutes, with a stored projection, where either club
had already had a gap filled. All other matches barely move.

**Pass rule, all three:**
1. result log loss on those rows is lower, with the 95% interval (whole weeks resampled) wholly
   below zero;
2. it is no worse over every match from 2025-09-01;
3. no goal market is worse by more than 0.0005 on those rows.

Reported, not deciding: `replaced` (PitchAPI's xG in every match it has, the feed's elsewhere), each
competition, and how close the two sources are where both have a match.

    python experiments/real_xg_gaps/fetch.py    # one request a match, kept in .cache/pitchapi; run again to go on
    python experiments/real_xg_gaps/run.py      # refuses until everything is fetched
