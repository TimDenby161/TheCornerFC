# Out-of-position penalty: is it too harsh?

Registered 2026-12-14, before any result was read. Model change record: `changes/MC-0051.json`.

## Question

A player's rank in each outfield position (`player_position_ranks`, shown as the position chips
on his page and used by the position filters) loses up to `FAMILIARITY_PENALTY` = 10 points,
times 2 x (1 - how well his usual position fits it), at most 1.4 times (so up to 14), in a
position he rarely starts in; none once it is 40% of his recent starting minutes. A central
midfielder is 12 points down as a winger before his stats are scored as a winger's. The owner
thinks this is too harsh. When players do start out of position, do they play as badly as the
penalty says?

## Arms

`FAMILIARITY_PENALTY` = 10 (production), 6, 3, 0. Everything else as committed.

## How it is judged (`run.py`)

- **Cut-offs:** the 1st of October to March of each season, as `recent_form` (its loader and
  stat norms unchanged): `season_model` is given only what was known before the cut-off and
  fills `position_ranks` once per arm.
- **Population, "away":** players with 450+ minutes that season before the cut-off who, after
  it, start 450+ minutes in an outfield position whose rank the penalty touches (production's
  differs from no penalty's); the one with most minutes if several.
- **Target:** how he played there: the same model's season evidence from only those starts
  after the cut-off (stat score as that position, club level), with no playing-time markdown
  (no club games given), so it measures quality, not how much he played.
- **Calibration, "home":** players with no such position but 450+ starting minutes after the
  cut-off in a position the penalty doesn't touch, scored the same way. Their mean error at
  production (rank minus target) is the level shift the target's missing markdown causes; it
  is taken off every "away" error, the same for every arm.
- **Metric:** mean absolute error, rank in that position at the cut-off against the target,
  over away player-cut-offs. Mean error reported too.
- **Development:** 2022/23 and 2023/24 (12 cut-offs). The arm with the lowest MAE is chosen; if
  none beats production by **0.25** points, production is kept and the test is not read.
- **Test:** 2024/25 and 2025/26. **Pass:** MAE lower by at least **0.5** points with the 95%
  interval of the gain (resampling players, 2,000 times) above zero.

## Known limits

- Players chosen to play out of position may be the ones who suit it: the test can only say how
  those who did play there played, which is also who the chips matter for most.
- The target is built by the same model (counted stats scored as that position), not results.
- A pass would be a model release through `/model-experiment`, with its own version.

## Cost

None: reads `.cache/recent_form_inputs.pickle` (recent_form/extract.py, production, read-only,
2026-12-14), run offline. No API call, no database read or write.
