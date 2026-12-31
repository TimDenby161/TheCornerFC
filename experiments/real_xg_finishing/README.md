# Finishing from real shot positions (MC-0149)

The Finishing score guessed a player's expected goals from his side's, by his share of its shots on
target. PitchAPI gives the expected goals of each shot. This compares the two, with last season
counted at 0.7 and 700 minutes of the position's average added, on matches later than those read.

Real expected goals were better at all three cut-offs, most at the start of a season (`results.json`).
Goals above them add nothing measurable; a small part (half after 40 expected goals) is kept because it
costs nothing and is what the score says it is.

Limits: the comparison was written while looking at the data, not before; the league factors and
position averages were fitted on all of it; and the cut-offs share players. It is a check that the
change isn't worse, not proof of its size. The score is shown on the site only: no rank, line-up,
match chance or bet reads it.
