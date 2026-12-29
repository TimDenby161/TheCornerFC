# Early form in Ability, for breakouts only

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0138.json`.

## Question

MC-0137 brought the live Ability 11% closer for breakouts and put it 2% further off for everyone
else. Does giving early form's part to breakouts alone keep the gain without the harm?

## Method

As MC-0137 (`../live_breakouts/run.py`: live formula replayed, rows, target, two ridge fits C and N,
early form's part N - C). The part is multiplied by a gate on how far this season is above his past:

- `step`: 1 from 5 points above, else 0;
- `ramp`: 0 up to 2.5 points above, rising evenly to 1 at 7.5, so nobody jumps on crossing a line.

The gate with the lower squared error on the development dates (fits made with a block of about four
months held out) is tested. `ramp` is kept if within 0.2% of `step`.

**Two tests.** Forward: fitted September 2022 to July 2023, scored August 2024 to December 2025.
Backward: fitted on the later dates, scored on the earlier ones. The idea of a gate came from the
forward dates, so the backward test is the cleaner of the two.

## Rule

Passes only if, in both tests, live + gate x (N - C) has squared error below live's with the 95%
interval (players resampled, 2,000 draws) wholly below zero, over all rows and over breakouts; it is at
least 1% below over all rows in the forward test; and players under 5 points above their past are no
more than 0.5% worse in either. Reported, not deciding: by age, under 900 minutes, attackers.

Known limits: some players are in both periods. Each date's average is taken out.

Cost: none. No database, no API.
