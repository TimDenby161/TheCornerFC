# A red card moves a club's rank less (MC-0146)

The owner's request, 31 December 2026: a club that loses with ten men is not a worse club, so its
rank should fall less, and the side with eleven should rise less.

## Size of the effect (measured before registration, matches before 2024-07 only)

What each match did against production's own pre-match expected difference, towards the side with
eleven men. 1,836 matches from 2021-07 to 2024-06 with one red, shown to a starter, whose minutes
are known:

| Measure | At a red with no time left | Extra for a whole match a man down |
|---|---|---|
| Goals | 0.45 (se 0.05) | 1.01 (se 0.13) |
| xG (573 matches) | 0.20 (0.07) | 1.24 (0.17) |
| The rank's own result (goals and xG blended) | 0.25 (0.03) | 1.03 (0.08) |

The first column is not the card's doing: sides that are losing get sent off more. The second is,
about one goal a match. A red leaves 25 minutes on average, so about 0.3 goals, or roughly 3 rank
points for a match with xG.

## The arms

`d` is net minutes a man down / 90 (reds on both sides cancel). `result` and `K` are ranking.py's.

| Arm | Change |
|---|---|
| `step` | K x (1 - d), never below 0 |
| `shift` | result moved 1.0 x d goals towards the side with ten |
| `both` | the two together |
| `shift_all` | result moved 1.5 x d, the slope if everything seen after a red is put down to it |

- Minutes left: 90 less a sent-off starter's minutes; a substitute is taken to have come on at 65;
  25 where the feed has no minutes for him.
- Team red counts include second yellows (they agree with the players' in 99.8% of team-matches).
- The home edge learns from the same result, so it gets the same change. The attack and defence
  split learns from total goals and is left alone.

## The test

- Rows: every scored match among the next 5 of either club after a match with more reds on one side.
- Measure: win, draw, loss log loss, the arm against production, both replayed by the same code
  (production's `ranking.run` and `side_ratings`), on the same rows, everything else as stored.
- Chosen on 2022-07-01 to 2024-06-30: the arm with the lowest log loss on those rows.
- Scored once on 2024-07-01 to 2026-12-30. That period has been used by earlier experiments, never
  for red cards, hence `unseen: partly`.

**Passes only if** the chosen arm also beats production on those rows in the choosing period, its
95% interval on the test rows (bootstrap by week) is wholly below zero, and log loss over all test
matches is no higher than production's.

Also reported, with no say in the verdict: the next match alone, reds with a known minute, reds in
the first half, and each season.
