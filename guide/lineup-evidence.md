# Lineup prediction and availability evidence

Apply `db/migrations/20260926_lineup_snapshots.sql` after the model registry migration
before running this code. It adds `lineup_prediction_snapshots` and
`official_lineup_snapshots`; current predicted lineups, player ratings, injuries and
historical outputs remain in their existing tables. No historical capture times are
invented or populated retrospectively.

`compute_player_ratings` now captures one immutable fixture/team prediction state
for every upcoming team it processes, including empty selections. Since MC-0043
(`start-model-lineup`) the selection orders candidates by a logistic chance of starting
(`player_ratings.start_features`, `experiments/lineup_accuracy`), with score eligibility,
one goalkeeper and up to ten outfield players, placed into the usual formation for their
roles. Active manual absences exclude players through the same backend availability merge
as API reports. The match-day run re-picks a team's XI when its exclusions change in its
3-hour window (`player_ratings.repick_lineups`): it reads the latest snapshot's
`selection_inputs` (no player history), writes `predicted_lineups`, the predicted line
ratings in `fixture_team_ratings` and a new snapshot whose inputs carry `repicked_from`.

Each snapshot stores its lineup registry version, actual capture time, known kickoff
(`effective_at`), DB insertion time, seconds to kickoff, selected players with binary
`predicted_starter`, role/line, rating at prediction and availability state.
`start_probability` is each starter's chance of starting from the model (null in
snapshots of the earlier `formation-minutes-lineup` version). The `selection_inputs`
object retains the rule, the score-eligible candidates (raw score to 4 places, position,
minutes, start probability, roles, label, final rating and binary selection): the
predicted XI and the likeliest others, up to 2 keepers and 16 outfielders
(`player_ratings.LISTED`), with the rest counted in `low_chance_candidates`, so the
snapshots stay about their earlier size; the excluded players' same data
(`excluded_candidates`, chance 5% or more, for a re-pick), unscored candidates and
excluded IDs. Snapshots of the earlier version list every candidate with their recent
minutes. Together with the resolved
availability and preserved selected output, these allow the selection to be audited
without relying on today's mutable injury lists or player ratings. They do not claim
to archive every upstream player-rating training row.

`availability.py` is the shared merge used by upcoming lineup selection and both
club/player availability exports:

- API reports apply only to their fixture/team. As before, every listed player,
  including doubtful players, is excluded by the lineup algorithm.
- Since MC-0064 the line-up model also excludes, for upcoming fixtures only, Premier League players
  FPL gives no chance and other sides' previous-match Missing Fixture players until the match's
  own list is out (`player_ratings.known_absences`); they are in `excluded_players`, not in the
  `availability` evidence, which stays the API and manual merge.
- Manual entries in `thecornerfc/models/absences.json` add exclusions. Optional `from` and
  `until` dates are inclusive and evaluated against fixture kickoff, not just today's
  date. Without `from`, an entry applies from observation onward; without `until`, it
  lasts until removed. Manual entries are never applied to historical replay.
- API or manual suspension reasons resolve to `suspended`. Past red cards alone are
  no longer displayed as confirmed upcoming bans: there is no reliable served-ban
  ledger here. Add an explicit dated manual suspension when confirmed externally.
- Overlapping API/manual entries retain both sources; manual entries do not assert
  fitness or cancel API reports. No evidence resolves to `not_reported`, not a claim
  that the player is fit. Historical API lists and prior snapshots are unchanged.

The snapshot's immutable `availability` object retains the exact resolved exclusions
and their source evidence: type/reason, manual dates/name, source, observation time,
and API row update time. Removing a manual entry later affects only future captures.
Current API injury upserts may retain older entries until upstream ingestion is
changed; row update times remain visible rather than asserting that every report is
fresh. The separate match-model missing-strength calculation retains its current
API-based calculation; this change unifies **lineup selection and availability display**,
not the match model's calibrated injury-margin inputs.

Official XI evidence is captured whenever existing fixture ingestion receives a
non-empty `startXI`, including stats/player/cup/coaches fetches and matchday result
refreshes. Snapshots retain provider source, actual observation time, kickoff,
formation, starters and substitutes, positions, grids and derived roles. Corrections
append new states; identical refetches keep the first observation. Empty/missing
lineups do not invent an official empty XI. No extra API calls or new polling schedule
are introduced, so the first official observation may be after kickoff. Such an
observation is valid comparison evidence, not proof the XI was known pre-match.

Both tables block UPDATE, DELETE and TRUNCATE through database triggers and use
INSERT/DO NOTHING for duplicate content. Lineup prediction snapshots are written in
the same transaction as the current player/lineup rebuild. They are `prospective`
only if captured and inserted before kickoff; a late insertion is labelled
`late_observation`. The historical lineup replay is not falsely saved as prospective.
Content changes (including availability, candidate input, rating, model version or
kickoff changes) append rows; observation timestamp changes alone do not.

Example measurement query (one row per predicted starter):

```sql
SELECT s.fixture_id, s.team_id, s.captured_at,
       s.seconds_to_kickoff / 3600 AS hours_to_kickoff,
       s.model_version_id, p->>'player' AS player,
       p->>'role' AS predicted_role, p->>'player_rating' AS rating
FROM lineup_prediction_snapshots s
CROSS JOIN LATERAL jsonb_array_elements(s.players) p
WHERE s.source='prospective';
```

When comparing with official XIs, choose an explicit observation policy (for example,
latest official observation per fixture/team) and retain its `captured_at` and source.
Do not silently substitute future official corrections into an as-known-at-time study.

On Matches, a predicted starter outside the Premier League gets his starting percentage
from the latest prospective snapshot for that team, fixture and kickoff. The database
returns this field to entitled visitors before kickoff. It stays blank without matching
evidence. The Premier League uses the same Fantasy feed as Predicted line-ups.
