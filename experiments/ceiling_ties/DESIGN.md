# Breaking the ties at the top

Registered 2026-12-21, before any result was read. Model change record: `changes/MC-0089.json`.

## Question

Since MC-0082 each role group's season ranks are mapped onto the spread of all regulars, so every
group's best regular gets the same rank: the best regular's rank of all (and, since MC-0088, any
non-regular above him gets it too). On 2026-12-14's data 17 current-season players shared 97.6,
and the list orders them arbitrarily. The owner asked for the ties at the top to be broken. Which
order of the players at the ceiling, if any, says something about how they rank next?

## Candidate orders

`season_model` on every season from `experiments/recent_form`'s saved inputs (production,
read-only), with MC-0081, MC-0082 and MC-0088 as live, as `experiments/spread_ceiling` runs it.
The rows: every season's players at that season's ceiling (rank equal to the season's highest
regular rank); those with 900+ minutes that season are scored, and the current season's report
includes the non-regulars held there by MC-0088. Each is ordered within his season by:

| Key | Order |
|---|---|
| `raw` | his season rank before the spreads are matched (club strength and stats) |
| `lead` | his rank before matching less his group's second-best regular's (how far ahead of his position) |
| `pool` | the number of regulars in his group that season (best of more is rarer) |

## Endpoint and rule

Outcome: his rank the next season, among the rows whose next season has 900+ minutes. For each key,
Spearman's correlation between the key and that outcome within each season, pooled as the
weighted mean of the seasons' correlations (weight: rows in the season), with a 95% interval from
2,000 bootstrap draws of players (seed 20260927).

1. The key with the highest pooled correlation is chosen.
2. It passes if its interval is wholly above zero.

Reported, not deciding: the other keys; rows per season; the current season's order of the tied
players under each key, with Kimmich's place.

Known limit: about ten players a season reach the ceiling, so the sample is small; a fail does
not prove the order carries nothing. A pass is evidence only; how to show the order (ranks or
places) and any change to `player_ratings.py` is the owner's decision.

## Running

    python experiments/ceiling_ties/run.py     # results.json

Cost: none. Reads the saved inputs; no database, no API.
