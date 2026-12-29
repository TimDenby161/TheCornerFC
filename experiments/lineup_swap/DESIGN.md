# Line-up swap: when someone who fits a slot comes in, who makes way?

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0133.json`.

## Question

The start model picks the eleven likeliest starters, then places them into the usual formation. If
one is left in a slot he hardly fits (below 0.3), MC-0066's rule (`_swap_misfits`) brings in the
likeliest unpicked player who fits it, and always drops the man standing there. He is only the one
left over: with João Pedro a doubt, Chelsea's spare defender stood at striker, so Welbeck (51%) came in
for Acheampong (92%) while Lacroix (76%) stayed. Ipswich lost Matusiwa (86%) for Greaves (48%) with
Lukić (67%) kept. Does dropping the least needed player instead get more starters right?

What was already seen: those two elevens and the round's stored chances (no results). `least`
leaves Chelsea's eleven as it is and `chance` puts Acheampong in holding midfield, which is why there are three.

## Arms

- `production`: as now.
- `least`: the same newcomer for the same slot. Each outfielder in turn makes way, the eleven are
  placed again by best fit, and the one kept has the most chance and role fit in total, among
  placings with the fewest players below 0.3 in their slot. Repeated while anyone is below 0.3 and
  a swap leaves fewer such players.
- `some_fit`: the same, with fit counted at 0.3 of its weight.
- `chance`: the same, but the one kept has the most chance; fit (a thousandth of its weight) only
  breaks ties.

The striker and defender rules (MC-0117, MC-0129) then act as now.

## Endpoint and rule

One read-only run of `compute_player_ratings` on production, writers stubbed. Every finished league
team-match from 2023-07-01 with 11 recorded starters where the arm changes the eleven or its places.
The arm is
chosen on 2023-07 to 2024-06, by the most extra right starters in total; test is 2024-07 onwards.

- Right starters: predicted players who started.
- Right place: predicted players who started in the role group they were placed in.

**Passes** if, on test, the chosen arm's mean right starters is higher with the 95% UTC-week bootstrap interval (2,000 draws,
seed 20261229) wholly above zero, **and** mean right place is no lower.

## Running

    python scripts/environment.py production
    python experiments/lineup_swap/run.py

Cost: none. Read-only, no API. A release changes only how an eleven is chosen and placed.
