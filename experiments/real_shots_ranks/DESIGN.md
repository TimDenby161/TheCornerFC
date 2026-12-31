# Real shot positions in the player ranks

Registered 2026-12-31 as MC-0153, before any result was read. The owner, 2026-12-31: use PitchAPI's
data in the models, not only for the Finishing score.

**Question.** The rank guesses a player's xG from his side's, by his share of its shots on target.
PitchAPI has the xG of each of his own shots, for last season and this. Does Ability built on them
tell better who scores next?

**The arm, `real_shots`.** `no_penalties` (MC-0152), and in a match PitchAPI has, each player's own
non-penalty xG in place of his share (0 for a player it lists no shot for). Its xG is multiplied by one figure so that it equals goals, fitted on
matches before 2025-10-01.

**Rows and fit.** As MC-0152, scored on matches from 2025-10-01: by then his last 20 matches hold
real figures. The fit still ends at 2024-06, before any of them.

**Pass rule.** MC-0152's three parts, against production; and a lower error than `no_penalties` on
the same rows, so that the shots and not the penalties earn it.

Limits: 13 leagues, about 15 months, so a small gain may not show. A pass is evidence; the change
would be a new model version and the owner's decision.

    python experiments/no_penalties/extract.py shots    # each player's shots, from the answers kept
    python experiments/real_shots_ranks/run.py
