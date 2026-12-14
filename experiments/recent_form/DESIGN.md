# Recent form: should a player's recent matches count more in his Ability?

**Registered 2026-12-14, before `run.py` was run on any cut-off's scores and before any model
file was changed.** An offline backtest (MC-0045). Production formulas, stored ranks and the
database stay as they are, and nothing is deployed whatever it finds.

## Why

The owner asked whether a player's rank on the line-ups goes up when he is playing well right
now. It does only slowly. His Ability is his current-season rank (`season_model`, steps 4 and 5):
his level on the age curve, pulled towards this season's evidence by
`minutes / (minutes + DEVIATION_MINUTES)`. Every appearance in the season counts the same
inside that evidence, so a good last month moves him no more than a good first month. The owner
asked to test giving recent matches more weight.

## The change tested

Within the current season only, each appearance's stats and minutes are weighted
`0.5 ^ (days before the rating date / H)`, then rescaled per player so his season minutes are
unchanged. The season's evidence (stat score, club level, role) leans towards recent matches,
and the pull towards it, `minutes / (minutes + 1500)`, is the same as now. Earlier seasons,
stat norms (unweighted, as known at the date), the age curve and the level are untouched.

Arms: base (no weighting) and H = 30, 60, 120, 240 days.

## How it is judged (`run.py`)

- **Cut-offs:** the 1st of October, November, December, January, February and March of each
  season. Everything given to `season_model` is as known before the cut-off: appearances,
  each club's matches played, its LT ALGO so far, careers to that season. Season totals from
  leagues without per-match data are left out for that season and later (they hold the whole
  season); the same for every arm.
- **Prediction:** the player's current-season rank at the cut-off (his Ability), from each arm.
- **Target:** his evidence for the rest of that season, from the cut-off on: the same model's
  season evidence (stat score as a percentile against the same norms, club level, share of his
  club's matches), given earlier seasons in full and this season from the cut-off only.
- **Population:** players with 450+ minutes in the season before the cut-off and 900+ after it,
  in the per-match leagues. Every arm is scored on the same rows.
- **Metric:** mean absolute error, Ability against target, in rank points, over player-cut-offs.
  RMSE, mean error and outfield/keeper splits are reported with no threshold.
- **Development:** 2021/22, 2022/23, 2023/24 (18 cut-offs). The half-life with the lowest MAE
  is chosen. If none beats base by at least **0.05** points, base is kept and the test period is
  not read.
- **Test:** 2024/25 and 2025/26 (12 cut-offs), the chosen half-life against base only.
  **Pass:** MAE lower by at least **0.10** points, with the 95% interval of the gain (resampling
  players, all their cut-offs together, 2,000 times) above zero.

## Known limits

- The target is built by the same model, so it scores what the model calls good play, not
  results. That is the number shown, so it is the right thing to forecast.
- A club's average LT ALGO per season (`team_level`) and the norms are as of the cut-off;
  player careers and birth dates are as they are now. These are the same for every arm.
- A pass here would still be a model release through `/model-experiment`, with its own version.

## Amendments

- **2026-12-14, before any score was read.** The first run stopped with a division by zero:
  at the early cut-offs (2021/22) a stat has no 900+ minute seasons yet, so it has no norm
  "as known at the cut-off". Such a stat now takes its norm from all the data (`norms_at` in
  `run.py`), the same for every arm. Nothing else changed.
- **2026-12-14, amendment 2, still before any score was read.** The second run stopped in the
  age curve: as of a 2021/22 cut-off there are too few back-to-back seasons to fit it (the data
  begins in 2020/21), so the model cannot be run then. Development is 2022/23 and 2023/24
  (12 cut-offs); the test period, the arms and the bars are unchanged.

## Cost

None: one read-only extract from production (`extract.py`, 2026-12-14, 1,003,046
appearances), run offline. No API call, no database write, no new rows.
