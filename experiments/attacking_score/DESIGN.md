# An attacking score built from single traits

Registered 2026-12-29, before any test result was read. Model change record: `changes/MC-0131.json`.
The same test as `defending_score` (MC-0128), for strikers, wingers with attacking midfielders, and
central midfielders. Nothing in production changes with it.

**Judges**, none built from his own counts:

1. **Chances.** His side's expected goals, less what the clubs' levels and home advantage say, against
   the average of those who played in his position; within a club's own season.
2. **Moves.** The level of the club he plays for 180 to 400 days later, if he moved, given the level he left.
3. **Minutes.** His share of his club's minutes over the 200 days after 1 July, given his share before
   and the club's level.

**The two scores.**

- **New.** The seven traits that passed MC-0130, as it set them. A trait's weight is its t value added
  over the judges in one regression each, none below zero, on outcomes before 2024-07 only.
- **Production.** `player_ratings.WEIGHTS` for ST, W and CM on the player's own stats over his last 20
  games, expected goals and finishing as production works them out. Tackles, interceptions and blocks
  are not possession-adjusted here (a small part, central midfielders only).

Both are against the average of his position in his league, for players with 600+ minutes. Club level,
the larger part of the live Ability, is in neither: it is a control.

**Rule.** On outcomes from 2024-07: each score's partial correlation with each judge x root n, added
over the three judges, then over the three positions (each over root 3). It passes if the new score's
figure is above zero and above production's, both 95% intervals (clubs resampled, 1,000 draws) clear
of zero. Reported, not deciding: each position and judge, and the two scores added equally. If only
the two together beat production, that is a lead for a new test, not a pass.

Known limits: development scores were read while writing this. MC-0130 read the same test period for
whether traits repeat, not for these judges. Better clubs may buy a style, not quality.

    python experiments/attacking_score/run.py    # results.json, under a minute

Cost: none. No database, no API.
