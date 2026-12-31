# Penalties out of a forward's finishing

Registered 2026-12-31 as MC-0152, before any result was read. Idea I-003.

**Question.** The rank counts a scored penalty as any other goal and shot on target, and shares out
xG that includes it, so a side's penalty taker reads as a better finisher than an equal forward who
doesn't take them. The scored penalties of every season are now in `fixture_events`. Is Ability a
better guide to who scores next from open play with them taken out?

**The arm, `no_penalties`.** Only `xg_fin` changes. A player's goals and shots on target lose his
scored penalties; his side's xG loses 0.79 for each it scored; the rest is production's recipe
(share of shots on target, K 141). `c` (goals = xG) and `R` (goals per shot on target) are fitted
again without penalties, on matches before 2023-07-01. The feed leaves out most missed penalties, so
their xG stays in.

**Rows and fit.** The replay and evaluator of `xg_finishing` (MC-0084), unchanged: players with 30+
minutes in their next match, the same controls and rows in both arms, ridge on 2022-01 to 2023-06,
its penalty chosen on 2023-07 to 2024-06, refitted on both, scored on 2024-07 onwards.

**Endpoint.** His non-penalty goals in that match (mean squared error), on ST, W and AM rows. The
provider's rating, the endpoint of earlier tests, rewards penalty goals, so it can't decide this one.

**Pass rule, all three:**
1. the error is lower, with the 95% interval (whole weeks resampled, 2,000 draws) wholly below zero;
2. match results from the predicted XIs' mean Ability gap are no worse (mean log loss);
3. the error on the provider's rating over all rows is not more than 0.1% higher.

Limits: the test period has been scored by earlier player tests, so it is partly seen. Goals are
rare, so the difference will be small whatever it is worth.

    python experiments/no_penalties/extract.py production    # penalties, read-only
    python experiments/no_penalties/run.py
