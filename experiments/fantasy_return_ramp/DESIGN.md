# Fantasy: easing a player back in after an injury

Written 2026-12-14, before any result. The owner asked for it the same day ("test Kiwi's injury
return ramp as an experiment"). Another public FPL model brings a player back over three or four
gameweeks after his return date: a regular's chance of appearing goes about 47%, 78%, 90% of
normal in his first three matches back. The fantasy model has no such ramp. Its minutes logistics
already look back: matches since he last played (log), whether he started the last two, and his
decayed start rate. The question is whether that is right for players coming back from injury, or
whether they need more (or less).

## Data

The fantasy v1 backtest's frozen inputs (`.cache/fantasy_v1_inputs.json.gz`, extracted
2026-09-27: Premier League 2020-09 to 2026-09, API-Football's injury lists, which are re-saved
after each match) replayed with `experiments/fantasy_v1/run.py`'s `replay()`. No database read, no
API call.

## The cohort (fixed here)

For a player-fixture f, take his team's earlier league matches, latest first: m1, m2, ...

- k is the smallest j ≥ 1 with him listed "Missing Fixture" for m_j and not playing in it, if he
  was also listed "Missing Fixture" for m_(j+1) and didn't play in it (an injury absence of at
  least two listed matches), and he is listed for none of m_1 ... m_(j-1) nor for f itself.
- The cohort is k = 1, 2, 3: his first, second and third match after his injury listing ended.
  k = 4 to 6 are reported as a diagnostic only. "Questionable" never starts an absence.
- Not being listed for f is how FPL's "back from this date" shows in these lists. Lists are saved
  after the match, so this cohort holds players the club still counted as injured only if the list
  says so. The live setting is the same: FPL turns the player available, and some still don't play.

## Candidates (the model is v1.7's minutes part)

- **Base:** v1.7: `fantasy_params_v1_7.json`'s start and sub logistics with the list terms at 0.
  The cohort isn't listed for f, so no API factor applies.
- **A, fitted ramp:** an offset added to the start logit and another to the sub logit for each of
  k = 1, 2, 3 (six numbers), fitted by maximum likelihood on the training cohort with everything
  else held fixed. Either sign is allowed: the base may already be too harsh.
- **B, the other model's ramp as it stands:** P(start), P(play), P(60+) and expected minutes times
  0.47, 0.78 and 0.90 for k = 1, 2, 3. Not fitted.

## Splits and the decision

- Train 2021-07 to 2023-07 (A's fit), validation 2023-07 to 2024-07 (the choice), test 2024-07 to
  2026-09 (read once, for the chosen candidate only), the backtest's own splits.
- **Choice:** the lowest mean log loss of P(play) on the validation cohort among base, A and B. If
  that is the base, the test is still read for A and B as a diagnostic, and nothing changes.
- **Primary (test):** chosen minus base, mean paired log loss of P(play) on the cohort; 95%
  bootstrap over rounds (season, round), 2,000 draws, seed 20261214.
- **Pass:** the interval's upper end below 0 **and** the cohort's expected-minutes MAE (against
  actual minutes) no worse at the point estimate. Every other row is unchanged by construction.
- **Secondary:** P(start) log loss; per k: n, observed play and start rates, each candidate's mean
  P(play); the same for k = 4 to 6.

`run.py` writes `results.json`; `REPORT.md` is written from it.

## Limits

- One match ahead only. The live model predicts later gameweeks with today's features, so a
  ramp there would be keyed to fixtures after FPL's return date; that mapping is a separate step.
- The lists' post-match saving means the start of an absence is certain but its end is as the club
  reported it.
