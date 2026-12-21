# A regular's minutes in proportion to the season played

Registered 2026-12-21, before any result was read. Model change record: `changes/MC-0091.json`.

## Question

The matched spreads (MC-0082) map each role group's season ranks onto the spread of all regulars,
a regular being 900+ minutes that season. In December that is most of the season so far, so many
of the best players aren't regulars yet. On 2026-12-14's data the best wing-back regular was
D. Muñoz (80.3 before matching), and eight wing-backs just under 900 minutes ranked above him
(Dimarco 89.3, Führich, Mittelstädt, Diouf ...) were all held at the ceiling, 97.6 (MC-0088),
level with Yamal. Would a regular mark in proportion to the season played (900 x the share of
the season's league fixtures played) give December ranks closer to where players end the season?

## Arms

`season_model` with MC-0081's exact-role percentiles, MC-0082's matched spreads and MC-0088's
ceiling, on `experiments/recent_form`'s saved inputs (production, read-only), as of 21 December
in each of the seasons 2021 to 2025: the appearances before the cut-off, stat norms as known then
(`recent_form.norms_at`), club levels as known then.

| Arm | Regular, for the season at the cut-off |
|---|---|
| `production` | 900+ minutes that season |
| `scaled` | 900 x s minutes, s = that season's league fixtures played before the cut-off / all its league fixtures (player-data leagues) |

Earlier seasons keep 900 in both.

## Endpoint and rule

Target: each player's rank for that season from the whole season (`season_model` on every
appearance up to the season's end, as production: the season is complete, so both arms agree).
Rows: players with a rank at the cut-off in both arms and 900+ minutes over the whole season.
Endpoint: mean absolute difference between his December rank and his end-of-season rank.

It passes if `scaled`'s mean absolute difference is lower than `production`'s with the 95%
interval of the paired difference (bootstrap over players, 2,000 draws, seed 20260927) wholly
below zero.

Reported, not deciding: each season; each role group (wing-backs above all); the rows whose
production December rank is at the ceiling; how many players share the ceiling in December in
each arm; s for each season.

Known limit: the end-of-season rank is the model's own, not an outside truth; the scaled mark
counts more December players as regulars, which also moves where the ceiling is.

## Running

    python experiments/regular_mark/run.py     # results.json

Cost: none. Reads the saved inputs; no database, no API.
