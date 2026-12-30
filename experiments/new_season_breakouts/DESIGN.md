# Breakouts in the first weeks of a new season

Registered 2026-12-30, before any result was read. Model change record: `changes/MC-0140.json`.

## Question

The early form move (MC-0139) lasts through the summer, ends at a player's first match of the new
season and starts again once he has 270 minutes in it. Is it better to keep last season's move until then?

## Method

The live formula replayed as in `../live_breakouts`, on 15 and 25 August and 5 and 15 September of
2023, 2024 and 2025. At each date the live code (`player_ratings.early_form` and `apply_early_form`,
its limits included) is run twice: as it is, and with a player's new season left out of early form
while he has under 270 league minutes in it. Two arms:

- `whole`: last season's move in full until 270 minutes;
- `fade`: the same, times 1 - minutes / 270.

The 120-day rule stays: a player's last match of last season must be within 120 days, so a held move
ends around 20 September at the latest.

**Players:** outfield, rated, with 1 to 269 minutes in the new season, and 900+ minutes in the 350 days
after the date. **Target:** production's rank evidence over those 350 days, less each date's average.

The arm with the lower squared error in 2023 is tested (`whole` if within 0.2%). 2023 decides nothing
else: the move's weights were fitted on results up to July 2024, so it isn't clean.

## Rule

Passes only if, over 2024 and 2025 together, squared error is below the live code's with the 95%
interval (players resampled, 2,000 draws) wholly below zero, both over all these players and over
those the change moves; and each of the two years alone is lower over those it moves. Reported, not
deciding: 21 or under, moved up, moved down, by date.

Known limits: the players are few, and some are in both years. Those who go on to play under 900
minutes aren't scored.

Cost: none. No database, no API.
