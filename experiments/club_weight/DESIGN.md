# How much a player's club counts in his rank

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0123.json`.

## Question

An outfield player's Ability is his club's level (100 x club / 1200) plus his stats part. The owner
(2026-12-29) looked at the live list: 32 of the world's top 50 play for four clubs. Does the club
count for too much? Would Ability be a better guide to how players play next with the club's part
smaller, or larger?

Not a repeat: MC-0046 changed which club level is used, MC-0047 how boosts stack at strong clubs,
and MC-0060 to MC-0062 the size of defenders' and midfielders' stats part. None changed the size of
the club's part itself, for every outfield position, in both directions, and none looked at
players who changed clubs, where club and player can be told apart.

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s saved
read-only extract), run once. Each arm recomputes Ability from the same percentile, club level and
role group, with the club's part 100 x (900 + w x (club - 900)) / 1200. Keepers are unchanged.

| Arm | w |
|---|---|
| `production` | 1 |
| `club_50` | 0.5 |
| `club_75` | 0.75 |
| `club_125` | 1.25 |

## Endpoint and rule

As `stat_shrinkage` (its helpers unchanged): next-match adjusted provider rating, players with 30+
minutes; each arm's Ability with the same controls; ridge on 2022-01 to 2023-06, penalty on
2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows in every arm.

1. Primary rows: every outfield player.
2. Of the three new arms, the one with the lowest validation MSE on the primary rows is chosen.
3. It passes if, on the test primary rows, its MSE is at least 0.5% lower than production's with
   the 95% interval (UTC-week cluster bootstrap, 2,000 draws) wholly below zero.

## The second look: players who changed clubs

The primary endpoint can favour the club: a player's match rating is helped by good team-mates. So
the arms are also compared on outfield players' first five appearances after changing clubs, fitted
on such rows only, with the new club's current and long-term level added to the controls. There
Ability still rests mostly on the old club, so an oversized club part shows as a worse guide.

Also measured there: the club's part and the stats part entered separately. Their coefficients'
ratio is the weight the club's part should have against the stats part (production is 1), with a
95% interval from the same week bootstrap.

This cannot turn a fail into a pass. If it disagrees with the primary result, both are put to the
owner as they are.

Reported, not deciding: the other arms; each position; rows at clubs of 1000 and above; the same
ratio on all rows; match results from the predicted XIs' mean Ability difference.

Known limits: the replay leaves out later steps of the live rank (possession adjustment, finishing
from xG, matched spreads, the age curve). The test period has been read by earlier player tests.

## Running

    python experiments/club_weight/run.py    # results.json (one replay)

Cost: none. Reads the saved extract; no database, no API.
