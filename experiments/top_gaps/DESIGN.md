# The very top keeps its own gaps · 22 December 2026

Registered 2026-12-22, before any result was read. Model change record: `changes/MC-0101.json`.

## Question

The matched spreads (MC-0082, four broad groups since MC-0095) map each group's best regular to
the best regular's rank of all, and MC-0088 holds anyone above his group's best regular there too.
So every group's best shares one number: on 2026-12-22 ten players were on 97.6 (Yamal, Haaland,
Wirtz, Pedri, Vitinha, Kimmich, Cubarsí, Dimarco, Zaïre-Emery, Raya). The owner asked (2026-12-22)
for the very top to keep its own gaps. Can the top end be spread without making the season ranks
less repeatable?

## Arms

`season_model` as the code on `staging` now (four broad groups, MC-0088's ceiling, MC-0081,
MC-0076), on `experiments/recent_form`'s saved inputs (production, read-only, 2026-12-14). For
each season Y from 2021 to 2025, run on seasons up to Y only (norms and club levels as at 1 July
Y+1); season Y's ranks are taken from that run. Complete seasons: regular mark 900.

| Arm | Above each group's 99th-percentile regular |
|---|---|
| `four` | as production: the same quantile of all regulars, and his group's best and anyone above him at the best regular's rank of all |
| `gaps` | `P99 + (r - g99) x (Pmax - P99) / G`, at most `Pmax` |

`r` is his rank before matching, `g99` his group's 99th-percentile regular before matching, `P99`
and `Pmax` all regulars' 99th percentile and best after matching (that season), and `G` the
largest `gmax - g99` of the season's groups (`gmax` a group's best regular). So the group whose
best stands furthest clear of its own top 1% has its best at `Pmax`, and every other group's best
sits below in proportion to how far he stands clear of his. Below a group's 99th percentile both
arms are the same. Groups with under 30 regulars are left alone in both.

## Endpoint and rule

Rows: player-seasons (Y, Y+1), Y = 2021 to 2024, with a rank in both seasons in both arms and 900+
league minutes in each. Primary: Pearson r between season-Y and season-Y+1 rank, all positions
pooled. It passes if `gaps`'s r minus `four`'s has a 95% interval (bootstrap over players, 2,000
draws, seed 20260927) whose lower end is above -0.005. Non-inferiority: the owner asked for the
change on how the top reads, and it moves only about 1% of ranks.

Reported, not deciding: r in each arm among the rows in their group's top 1% in season Y (either
arm); how many regulars share the season's top rank in each arm, by season; for the current
season (2026, all appearances to 2026-12-14, regular mark 900) the top 20 in each arm.

Known limit: the next season's rank is the model's own, and MC-0089 found no tie order that
predicts next season, so the top rows may well show no difference.

## Running

    python experiments/top_gaps/run.py     # results.json

Cost: none. Reads the saved inputs; no database, no API.
