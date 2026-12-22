# Matched spreads in four broad groups · 22 December 2026 (MC-0094)

Registered 2026-12-22, before any result was read. Model change record: `changes/MC-0094.json`.

## Question

MC-0082 maps each season's ranks in each of nine role groups (GK, CB, FB, WB, DM, CM, AM, W, ST)
onto the spread of all regulars that season, so every group has the same share at 90+, 80+ and so
on. Inside a club this can turn players' order round: on 2026-12-14's data Gibbs-White (AM, 86.8
before matching) is mapped to 79.6 and McAtee (CM, 80.9) to 82.1, because attacking midfielders as
a group rank higher than central midfielders. The owner asked (2026-12-22) to match in four
broad groups instead: GK; D (CB, FB, WB); M (DM, CM, AM); F (W, ST). Within a broad group nobody
changes places, and the four still have the same shares in each band.

Does matching in four groups keep the ranks as repeatable from one season to the next as nine?

## Arms

`season_model` as production (MC-0081 exact-role percentiles, MC-0076 squad absence, matched
spreads with MC-0088's ceiling), on `experiments/recent_form`'s saved inputs (production,
read-only, 2026-12-14). For each season Y from 2021 to 2025, the model is run on the appearances
of seasons up to Y only (stat norms and club levels as known at 1 July Y+1), and season Y's ranks
are taken from that run. Complete seasons, so the regular mark is 900 in both arms.

| Arm | Groups the spreads are matched in |
|---|---|
| `nine` | the nine role groups (production) |
| `four` | GK; D = CB, FB, WB; M = DM, CM, AM; F = W, ST |

## Endpoint and rule

Rows: player-seasons (Y, Y+1), Y = 2021 to 2024, where he has a rank for both seasons in both
arms and 900+ league minutes in each. Endpoint: Pearson r between his season-Y rank and his
season-Y+1 rank, all positions pooled (the repeat r the project has used for every rank change).

It passes if `four`'s r minus `nine`'s r has a 95% interval (bootstrap over players, 2,000
draws, seed 20260927) whose lower end is above -0.005: four groups are no less repeatable than
nine, to within half a hundredth. The owner asked for the change on how it reads, not to predict
better, so the rule is non-inferiority.

Reported, not deciding: r in each arm, by pair of seasons and by role group; among season 2025's
regulars the share at 90+ and 80+ in each broad and each role group; how often two regulars of
the same club and season swap order against the ranks before matching (`off`, also run).

Known limit: the next season's rank is the model's own, not an outside truth, and both arms use
the same evidence, so this measures stability, not accuracy.

## Amendment, 2026-12-22

The first run stopped with an error before producing any result: with the 2020 season alone the
model has no season pairs to fit its age curve. The seasons now start at 2021 (pairs 2021-22 to
2024-25). Nothing else changed.

## Running

    python experiments/broad_spreads/run.py     # results.json

Cost: none. Reads the saved inputs; no database, no API.
