# Fantasy v1.7: API-Football's injury lists as an availability factor

Written 2026-12-14, before the factors were fitted and before any v1.7 output exists. The owner
asked for the fix the same day ("fix the Questionable flag").

## Why

- Since v1.1, API-Football's list types enter the start and sub logistics as fitted terms:
  "Missing Fixture" −13.2 and "Questionable" −6.7 on P(start), −12.2 and −11.2 on P(sub). They
  were fitted on 2021–24 lists that are re-saved after the match. `fantasy_v1/DESIGN.md` called
  that variant timing-unverified, and `fantasy_v1_6/DESIGN.md` noted that the rows' timestamps
  are all after kickoff.
- P12, unblinded 2026-12-14 (kickoff view, 10 rounds; its results file stays out of the
  repository because its buckets are FPL-derived): players listed only by API-Football as Questionable played 70% of the time (n = 90)
  against the model's mean P(play) of 0.2%. Listed only as Missing Fixture, 48% (n = 27) against
  0.0%.
- Scored against FPL's points for GW9–14, 50 player-gameweeks where v1.6 gave about 0 minutes
  and the player played 45+ were 41 Questionable and 7 Missing Fixture.

## Method (v1.7 = v1.6 with one change)

- API-Football's list types no longer enter the logistics (their two terms are 0, the other
  coefficients unchanged).
- Each player gets an API factor `a_api` that multiplies P(start), P(play), P(60+) and expected
  minutes, the way v1.6's FPL factor does, and the two multiply:
  - Questionable: `q`
  - Missing Fixture from API-Football: `m`
  - a manual absence (`thecornerfc/models/availability.py`, source `manual`): 0, as before
  - not listed: 1
- FPL's factor is v1.6's, unchanged: P12 found its rules well calibrated.

## Fitting q and m (rule fixed here, before the fit is run)

`fit.py`, read-only, on P12's evidence: the fantasy-v1.6 rows of P12's kickoff view (latest
prospective snapshot before kickoff), finished Premier League fixtures, players listed by
API-Football and **not** by FPL, so the API factor is seen alone.

- Each row's unlisted P(start) is recovered from the stored P(start) by taking the list term
  back out of the logit (`gk_start_beta` for keepers, `start_beta` otherwise). Rows whose stored
  P(start) rounds to 0 can't be recovered: they are left out and counted.
- `q` = started / sum of unlisted P(start) over the Questionable rows, capped at 1; `m` the same
  over the Missing Fixture rows. If either has fewer than 20 usable rows, it is 0.75 (q) or
  0.5 (m), the judgment values, and `fit.py` says so.
- The fit, its counts and the played-based ratio beside it are written to `fit.json`; the
  parameter file is `thecornerfc/fantasy_games/fantasy_params_v1_7.json`.

## Validation (P20, `experiments/prospective/PROTOCOLS.md`)

Prospective, from the first v1.7 capture: v1.7 against v1.6 on the same player-fixtures, with
P12's timing rules (kickoff view primary, deadline view secondary).
- **Primary:** mean paired log loss of P(play), all players; 95% round-cluster bootstrap.
  Supported if the interval's upper end is below 0.
- **Secondary:** the same on API-listed players; P(start); expected minutes against 90 × played;
  expected points against FPL's points for the gameweek (players with an FPL id and one fixture
  in it); calibration of the Questionable, Missing Fixture and both-sources buckets.
- **Target:** 6 Premier League rounds and 300 API-listed player rows. Evaluator:
  `experiments/prospective/fantasy_p20.py`, blinded until then.

## Cost

No API-Football calls and no new table. Each run snapshots one more fantasy version: about a sixth
more rows in `fantasy_fixture_snapshots` (sized in `fit.json`'s note when the fit is run).

## Limits

- `q` and `m` come from 10 rounds, mostly from the latest snapshot before kickoff. Lists made
  earlier in the day may mean something different.
- One factor per list type: a Questionable regular and a Questionable squad player are scaled
  alike.
