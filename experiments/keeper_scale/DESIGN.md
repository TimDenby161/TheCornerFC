# Goalkeeper Ability scale · 17 December 2026

The owner asked to lower goalkeeper ratings by five points after seeing the current
cross-position gap. This is a descriptive calibration on known data. It makes no
claim about accuracy against future results.

Compare the next scheduled league XI of each club in the 13 player leagues with
complete current season ratings. Compare every keeper to the same team's mean
outfield rating, then restrict to keepers and teammates with at least 900 minutes
and at most 180 minutes between them. Give each team one vote. Test subtracting
five after rating and rounding, with a floor of zero. Require at least 100 matched
teams, a smaller absolute mean gap, unchanged keeper ordering and unchanged
outfield scores. Show the league breakdown and the effect on the top ten overall.

Replay the latest prospective prediction of every scheduled league fixture in the
next 14 days with complete lines using the same inputs, changing only goalkeeper
ratings. Require at least 20 replays and no prediction change, including when
only one goalkeeper moves. Keep selection and availability fixed. The separate
Hemming availability correction is outside this comparison.

Run with the read-only profile using
`python -m experiments.keeper_scale.evaluate`. Only summary numbers are saved.
