# Are players who break out rated too low?

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0134.json`.

## Question

Ability mixes this season with a player's earlier ones. Someone far better than his past is held
back by it. Is that right (most hot seasons cool), or are breakouts still underrated a year on?

## Method

`run.py` rebuilds Ability's season formula at past dates from `../club_level_speed/inputs.json.gz`
(13 leagues, 2020 on), with nothing later than each date: a season's evidence is production's
stats percentile and club level (`final_rank`); his level is the minutes-weighted average of all his
seasons less an age curve, halving per year apart, with 64.3 weighted as 450 minutes; Ability is
level + curve + (evidence - level - curve) x minutes / (minutes + K), K = 1,500 in production.
Left out: a centre-back's
side's expected goals against, which the data lacks before 2022. Not rebuilt: leagues without match data, the squad markdown, season spreads and hand-set caps. So
this is close to the live figure, not equal to it.

- **Rows:** outfield players with 600+ minutes this season, seen in the last 120 days, and 900+
  minutes over the next 350 days.
- **Breakout:** this season's evidence is 5+ points above what his earlier seasons and age say.
- **Target:** the same evidence figure over the next 350 days (his play, and the clubs he plays for).
- **Arms:** K for breakouts only: 1500 (production), 1000, 750, 500, 250.
- **Dates:** development 1 July 2022, 1 January and 1 July 2023; test 1 July 2024, 1 January and
  1 July 2025, 1 January 2026. Percentiles, averages and the age curve come from before July 2022.

## Rule

The arm with the lowest squared error on development breakouts is tested. It passes if, on test
breakouts, its squared error is at least 0.5% below production's with the 95% interval (players
resampled, 2,000 draws) wholly below zero. Reported, not deciding: how far breakouts finish above or
below their Ability, by age, position and for those new to a higher level.

Known limits: players who lose their place or leave the 13 leagues have no target. The target holds
club level, so a move up raises it.

Cost: none. No database, no API.
