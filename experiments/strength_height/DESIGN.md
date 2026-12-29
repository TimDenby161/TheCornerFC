# Strength with a defender's height

Registered 2026-12-29, before any test result was read. Model change record: `changes/MC-0127.json`.

**Question.** Strength (MC-0125) is the share of physical duels won: all duels less tackles,
take-ons, fouls and times dribbled past. A player with few duels is pulled to his position's average.
Is he better pulled to the average for his position **and height**?

**Data.** Heights from Wikidata (CC0), matched to our players by date of birth and name
(`../defending_score/open_data.py`; the files stay out of the repository). Only players with a height.

**Rows.** Centre-backs and full-backs with 200+ minutes before a cut-off and 900+ in their next 20
league games. Development cut-offs 2022-07 to 2024-01 (the averages and the pull are fitted there,
each arm its own); test cut-offs 2024-07 to 2026-01.

**Rule.** Binomial deviance per player on the physical duels won over those next 20 games. Height
passes if it is at least 2% lower with the 95% interval (players resampled, 1,000 draws) below zero.
Reported: each position, players with under 60 contested duels, and the rest.

Known limits: development scores were read first. Players with a Wikidata height are better known
than the average player.

    python experiments/strength_height/run.py    # results.json, under a minute

Cost: none. No database, no API.
