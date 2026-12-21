# No rank above the best regular's

Registered 2026-12-21, before any result was read. Model change record: `changes/MC-0087.json`.

## Question

Since MC-0082 each role group's season ranks are mapped onto the spread of every regular's
(900+ minutes that season): a group's best regular gets the best regular's rank of all, and a
rank beyond the group's regulars is moved "the same distance beyond" (`spread_rank`). On
2026-12-21 that put Kimmich (785 league minutes, so not a regular, his rank carried mostly from
earlier seasons) at 98.6, a point above the nine players tied at the ceiling (97.6), each the
best regular of a position, and first on the list. Should a rank above the group's best regular
be held at the ceiling instead of going past it?

## Arms

`season_model` on every season from `experiments/recent_form`'s saved inputs (production,
read-only), with MC-0081's exact-role percentiles and MC-0082's matched spreads, as
`experiments/match_spreads` runs it.

| Arm | A rank above the group's best regular |
|---|---|
| `production` | the ceiling plus how far it is above him (`spread_rank` as it is) |
| `ceiling` | the ceiling (the best regular's rank of all that season) |

Ranks below the group's lowest regular are unchanged in both.

## Endpoint and rule

Rows: player-seasons that `production` puts above that season's ceiling, whose next season has
900+ minutes. Endpoint: the mean absolute difference between that season's rank and the next
season's rank (how well the rank given says where he stands next).

It passes if `ceiling`'s mean absolute difference is lower than `production`'s and at least 20
rows decide it; with fewer, it is reported as not decided.

Reported, not deciding: how many current-season players each arm puts above the ceiling; the
current season's top 25 in each arm; Kimmich's rank and place; how far ranks moved; the season-to-
season correlation of regulars (which neither arm should change: a regular is never above his
group's best).

Known limit: few seasons reach past the ceiling, so the rule may not decide. A pass is evidence
only; a change to `player_ratings.py` is a new model version and the owner's decision.

## Running

    python experiments/spread_ceiling/run.py     # results.json

Cost: none. Reads the saved inputs; no database, no API.
