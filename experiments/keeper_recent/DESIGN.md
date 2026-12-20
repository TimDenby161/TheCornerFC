# Keepers rated on the manager's current choice · 20 December 2026 (MC-0070)

The owner asked for keeper ratings to count the manager's current choice over the
club's last five league matches (2026-12-20). The case that prompted it was Chesterfield:
Hemming has started the last five league matches, Boot none, yet Boot ranks higher.

## Today

A keeper's season evidence is scaled down by up to 20% when he played under 80% of his
club's league minutes that season (`GK_FULL_SHARE`, `SQUAD_MARKDOWN`). A keeper with no
minutes at all this season, at a club that has played five league matches, and not on an
injury list, has his current rank scaled down by 20% (the backup rule). Both look at the whole
season, so a keeper who started the first ten matches and has since lost his place is still
treated as the first choice, and the one who replaced him as the reserve.

## The change

Keepers only, current season only, at a club that has played at least five league matches
this season, for a keeper not on an upcoming fixture's injury list:

- **Recent share.** His minutes in his club's last five completed league matches this season
  (the 13 leagues with player data), divided by 450, capped at 1 (`RECENT_KEEPER_MATCHES`).
- **Evidence.** His current season's evidence takes no share markdown: the share now acts on
  the rank as a whole (below), so it isn't counted twice.
- **Rank.** His current rank and projections are scaled by the squad markdown at his recent
  share: the rank before the five-point keeper shift, times
  min(1, 0.8 + 0.2 x recent share / 0.8), then shifted and rounded as now (`squad_scale`).
  At a recent share of 0 that is today's backup discount; at 0.8 or more it is nothing.

Everything else is unchanged: past seasons, outfield players, keepers at a club with fewer
than five league matches this season, and injured keepers (who keep today's rules). The
match-by-match ranks (`fixture_player_ranks`), the predicted XIs and the match model don't
read season ranks, and the keeper line's weight in the match margin is 0, so no forecast can
move.

## How it is judged

Written before any result was seen. `python -m experiments.keeper_recent.evaluate`, read-only,
on production.

**Replay.** Every Monday 00:00 UTC from 2024-07-01 to the last Monday before the run, the
season model is run on the data known then (appearances, club levels, games played, career
clubs and other-league seasons before that season), once as today and once with the change,
with every player (a keepers-only run can't fit the age curves).

**Population.** Each club's completed league matches in the 13 leagues in the week after a
cutoff. A club's keepers are the players who appeared as its keeper in its last 20 league
matches before the cutoff and whose latest appearance was for it, less anyone on that match's
injury list. A club-match counts when it has at least two such keepers with a current rank in
both arms and its starting keeper is one of them.

**Main measure.** Whether the higher-rated keeper started (a tie at the top scores 1 / the
number tied when the starter is among them). Paired by club-match, new minus today. Pass:
at least 1,000 club-matches, a mean difference above 0, and the 95% interval (2,000 club-level
bootstrap resamples, seed 0) above 0.

This measure is close to circular: recent starts predict the next start. That is the owner's
point (the rating should agree with the manager's current choice), and it is reported as
such: it shows how often the change puts the right keeper first, not that keepers became
better rated in any wider sense.

**Checks** (all must hold, at the last cutoff with every player):

1. Outfield season ranks identical in both arms.
2. Keepers with a recent share and a season share of 0.8 or more move by at most 0.05.
3. The keeper line's weight in the match margin (`XI_LINE_WEIGHTS[0]`) is 0.

Amended 2026-12-20, before any result: the keepers-only replay and its check (4) were dropped
when a timing run on staging, which scored nothing, showed the age curves can't be fitted
without outfield players.

**Reported, not judged:** the number of keepers whose rank moves and the mean move, the
measure by league, and Chesterfield's Boot and Hemming in both arms.

Only summary numbers are saved (`results.json`). Inputs are cached outside the repository.
