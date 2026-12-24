# A midfielder's rank can't pass his group's best before matching

Registered 2026-12-24, before the evaluator was run. Model change record: `changes/MC-0118.json`.

## Question

Season ranks are matched so each broad group has the same spread, and above each group's 99th
percentile the gaps are scaled so the group whose best stands furthest clear of his own top 1%
reaches the best rank of all (MC-0108). Midfielders' own top is lower than forwards', so the step
can lift the best midfielder past forwards who were ahead of him. On 2026-12-24 the owner found
Wirtz first in the world and judged it wrong. Can midfielders be held at their own best without
making season ranks less repeatable?

**Seen before registering:** on the saved inputs, this season only, Wirtz is 95.8 (6th) before
matching and 97.0 (2nd) after. No season-to-season figure for the limit had been looked at.

## Arms

| Arm | Highest matched rank a midfielder (DM, CM, AM) can have |
|---|---|
| `now` | the best regular's rank of all, as production (`_match_spreads`) |
| `limit` | the best midfield regular's rank before matching that season, if that is lower |

The gaps above the midfielders' 99th percentile are squeezed in below the limit, as MC-0108 does
for keepers and defenders at 95. Everyone else's rank is the same in both arms.

## Endpoint and rule

`season_model` as on `staging`, on `recent_form`'s saved inputs (production, read-only,
2026-12-14) with production's expected goals and possession adjustment. For each season Y from 2021
to 2025 it runs on seasons up to Y only; both arms map the same unmatched ranks.

Rows: player-seasons (Y, Y+1), Y = 2021 to 2024, 900+ league minutes in each. Primary: Pearson r
between season-Y and season-Y+1 rank, all positions. It passes if `limit` minus `now` has a 95%
interval (bootstrap over players, 2,000 draws, seed 20260927) whose lower end is above -0.005: the
owner asked for the change on how the top reads, so it must do no harm, not show a gain.

Reported, not deciding: midfielders alone; how many ranks move and by how much; the current season's
top 15 in each arm (regular mark 410 minutes, about the share of the season played by then).

## Running

    python experiments/midfield_limit/run.py     # results.json

No database, no API, nothing new stored.

Note, 2026-12-24: first committed as MC-0117 on the owner's machine, before the evaluator ran. The
push was refused because another change had taken that number, so it is MC-0118 and reached GitHub
after the run. Nothing but the number has changed.
