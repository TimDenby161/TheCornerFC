# Fantasy expected points (v1.1, evidence only)

`thecornerfc/fantasy_games/fantasy.py` gives each Premier League player's expected FPL points per fixture from:
- expected minutes (P(start), P(sub), minutes as starter and as sub)
- the match model's team goals, shared out by shots on target and key passes (not by overall rank)
- clean sheets and goals conceded from the same Poisson rates
- goalkeeper saves

Bonus, cards, own goals and penalties are not modelled. The backtest and its limits are in
`experiments/fantasy_v1/REPORT.md`. It could not be compared with official FPL expected points or
price, because no FPL data is captured.

The parameters are frozen in `thecornerfc/fantasy_games/fantasy_params.json`. After predictions,
`fantasy_snapshots.capture_safely` stores every component for every player in upcoming fixtures in
`fantasy_fixture_snapshots`. The nightly run covers the next 8 days; the match-day run covers kickoffs
within 3 hours. Each row also stores the timed availability and the recent-average and PPG
benchmark values used by protocol P8 (`experiments/prospective/`).

- It is keyed by API-Football ids, so it needs no FPL data.
- It is append-only, and a repeated identical state is not stored again.
- A capture failure is logged and never fails the run. Nothing reads the table.
- `python -m thecornerfc fantasy` captures by hand.

Apply `db/migrations/20260927_fantasy_fixture_snapshots.sql` after the model-registry migration.
Until then the capture logs a warning and skips.

**v1.7 (2026-12-14), shown on the FPL tab and Fantasy EFL.** API-Football's injury lists no longer
enter the start and sub logistics, where terms fitted on lists re-saved after the match cut a listed
player to about 0. They are an availability factor like FPL's status instead: Questionable 0.955,
Missing Fixture 0.5, our own manual absences 0 (`fantasy_params_v1_7.json`,
`experiments/fantasy_v1_7/`). P12 had found Questionable-only players played 70% of the time. P20
(`experiments/prospective/PROTOCOLS.md`) judges v1.7 against v1.6 on later rounds.

**v1.8 (2026-12-14), captured only.** In a player's first three league matches after an injury
absence (two or more matches on API-Football's list as missing, and not listed for this one),
fitted offsets lift his start and sub chances (`fantasy_params_v1_8.json`, `experiments/fantasy_v1_8/`).
The look-back features alone under-rate players back from injury (MC-0056). The site keeps v1.7
until P21 (`experiments/prospective/PROTOCOLS.md`) has judged v1.8 on later rounds.

