# Passing adjusted for possession, on today's ranks

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0124.json`.

## Question

Passes per 90 are about a fifth of a centre-back's stats score. A side that has the ball most of
the time gives its players more passes to make: since 2023/24 the median regular centre-back at a
club rated 1050 or more is at the 93rd percentile for passing, at a club under 950 the 51st.
Defending is already adjusted for possession (MC-0062). Would adjusting passes too make Ability a
better guide to how players play next?

Not new: possession-adjusted passing was one arm of MC-0058 (0.08% better on defenders with
defending adjusted at the same time, under the bar; defensive midfielders no better) and of
MC-0061. Since then defending was adjusted, defenders' and midfielders' stats part was cut, duels
were cut for centre-backs and finishing moved to xG. This asks what passing alone adds now, and
tries a half adjustment.

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s saved
read-only extract), one per arm. Every arm has production's own possession-adjusted defending and
expected goals (`player_ratings.possession_adjusted`, `player_xg`).

| Arm | Passes and accurate passes in each match |
|---|---|
| `production` | as they are |
| `passing_half` | x (0.5 / his side's share of the match's passes) ^ 0.5 |
| `passing_full` | x 0.5 / his side's share of the match's passes |

The factor 0.5 / share is clamped to 0.5 to 2.0 first. Pass accuracy is unchanged. A match without
both sides' passes is left as it is. Percentile tables are rebuilt from each arm's stats.

## Endpoint and rule

As `possession_adjusted` (its helpers unchanged): next-match adjusted provider rating, players with
30+ minutes; each arm's Ability with the same controls; ridge on 2022-01 to 2023-06, penalty on
2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows in every arm.

1. Primary rows: CB, FB, WB, DM and CM, the positions whose stats lean on passing.
2. Of the two new arms, the one with the lower validation MSE on the primary rows is chosen.
3. It passes if, on the test primary rows, its MSE is at least 0.5% lower than production's with
   the 95% interval (UTC-week cluster bootstrap, 2,000 draws) wholly below zero, and its mean MSE
   over all test rows is not higher.

A gain under 0.5% is a fail. If its interval is wholly below zero, no primary position's interval
is wholly above zero, and all rows are not worse, it is put to the owner as small but real.

Reported, not deciding: the other arm; each position; how far Ability moves by club level; match
results from the predicted XIs' mean Ability difference.

Known limits: the feed's match rating is built from counts that are not possession-adjusted, so it
may favour raw passes. The test period has been read by earlier tests of this question. The replay
leaves out matched spreads and the age curve.

## Running

    python experiments/passing_possession/run.py    # results.json (three replays, two at a time)

Cost: none. Reads the saved extract; no database, no API.
