# A defending score built from single traits

Registered 2026-12-29, before any test result was read. Model change record: `changes/MC-0128.json`.

## Question

MC-0125 found six defending traits that are the player's own. What is each worth, and does a score
weighted that way say more about a defender than production's defending does? Nothing in production
changes with this test.

## Three judges

No one outcome settles who defends well, so three that are not built from his own counts:

1. **Chances.** His side's expected goals against, less what the clubs' levels and home advantage
   say, against the average of the defenders in his position who started; within a club's own season.
2. **Moves.** The level of the club he plays for 180 to 400 days later, if he moved, given the level he left.
3. **Minutes.** His share of his club's minutes over the 200 days after 1 July, given his share before
   and the club's level.

## The two scores

- **New.** The six traits as MC-0125 set them (strength pulled by height, `../strength_height`). A
  trait's weight is its t value added over the three judges in one regression each, none below zero,
  on outcomes before 2024-07 only.
- **Production.** The player's own counts in `ball_winning`, `duels` and `solidity` in the shares of
  `SKILL_MIX`: last 20 games, possession-adjusted. The team's xG against (15% of solidity) is left out.

Both are against the average of his position in his league, for players with 600+ minutes.

## Rule

On outcomes from 2024-07: each score's partial correlation with each judge x root n, added over the
three, over root 3. **Centre-backs decide.** It passes if the new score's figure is above zero and
above production's, both 95% intervals (clubs resampled, 1,000 draws) clear of zero. Full-backs and
each judge are reported.

Known limits: development scores were read while writing this, and an exploratory look at moves used
cut-offs whose outcomes ran into 2025, so the test is partly seen. Chances depend on eleven players,
so one position's part is small. Better clubs and coaches may buy a style, not quality.

## Open data

`open_data.py` also matches the 2017/18 Wyscout events, used only to check what strength measures:
Pappalardo et al., "A public data set of spatio-temporal match events in soccer competitions",
Scientific Data 6:236 (2019), doi.org/10.6084/m9.figshare.c.4415000, CC BY 4.0. For centre-backs our
2022 strength agrees 0.63 with the share of air duels they won in 2017/18 (226 players) and 0.47 with
ground duels; full-backs 0.69 and 0.51 (134).

    python experiments/defending_score/open_data.py    # after the raw files are in open_data/
    python experiments/defending_score/run.py          # results.json, under a minute

Cost: none. No database, no API.
