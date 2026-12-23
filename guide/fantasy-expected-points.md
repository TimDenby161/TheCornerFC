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

## Blank and double gameweeks

FPL's fixture list gives every match a gameweek, and a gameweek with two matches for a club has always been
summed. What the list can't show is a match that will probably move: a League Cup final or an FA Cup
semi-final takes a league weekend, so any club still in that cup has its match put off (a **blank**) and played
in a midweek (a **double**). `thecornerfc/fantasy_games/double_gameweeks.py` works those out each night
(owner's request, 2026-12-23), in the way the well-known fixture watchers reason but from our own fixtures and ranks:

- **Who will be in it.** The rest of each cup is played out 4,000 times. A tie's chances come from the stored
  prediction where there is one, else from the two clubs' ranks; a round not drawn yet is drawn at random.
- **Where the match goes.** To a midweek neither club has a match in: usually (three times in four) one before
  the clash when there are 12 days' notice, else the next one after it. The February one is not free to a club in a
  European play-off, which is worked out from the league stage's table. A midweek match counts in the gameweek before it.
- **How it counts.** The match's expected points are split between the gameweeks by those chances, so a match 80%
  likely to move gives a fifth of its points in its own gameweek. Moves under 5% likely are left out. Such a match
  has a `?` in the tables, and the pages list the clubs at 25% or more.
- **FPL's list always wins.** A match FPL has moved is where FPL put it, and nothing is guessed in the last week
  before a clash. A match FPL has taken out without a new gameweek goes to its likeliest midweek.

**Each summer** add the new season's cup weekends and free midweeks to `CALENDAR` (from the FA's, the EFL's and
UEFA's published dates). A season that isn't there gets no guesses.

**Checked against two seasons.** Replayed on 2024/25 and 2025/26 with the cup ties known, it named all ten
league matches that the League Cup finals and FA Cup semi-finals moved, and its likeliest week was the right one for
six. The four it missed: Newcastle v Crystal Palace (2025) went to April, not February; Nottingham Forest v Brentford
(2025) stayed in its gameweek, a few days later; and in 2026 Manchester City's two swapped places (Burnley in April,
Crystal Palace in May). The notice, the 75% and the free midweeks are judgment set with those seasons in view, so this
shows the rule fits them, not how often it will be right.
