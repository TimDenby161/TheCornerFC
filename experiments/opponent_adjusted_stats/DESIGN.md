# Stats adjusted for the opponent's strength

Registered 2026-12-22, before any result was read. Model change record: `changes/MC-0107.json`.
From the research queue (I-015).

## Question

Ability counts each player's per-90 figures the same whoever they came against. Skill scores
are adjusted for the league they are played in (MC-0031, MC-0032), and defending for possession
(MC-0058 to MC-0063), but not for the opponent in each match: three tackles against the league
leaders count the same as three against the bottom side. Would scaling each match's figures by
how strong the opponent was, against the opposition the player's team usually meets, make Ability
a better guide to how players play next?

## Arms

The production replay (`player_club_strength/run.py`, unchanged, on `club_level_speed`'s
read-only extract of 22 Dec 2026), run once per arm with only the appearance stats changed before
the replay reads them; percentile tables are rebuilt from each arm's stats, as production would.

Opponent strength in a match, known before kickoff: z = (the opponent's club rank before the
match − the mean rank before the match of every opponent the player's team met in the 365 days
before it) / 100, from the extract's fixtures. With fewer than 10 such earlier matches, z = 0
(unadjusted). Measuring against the team's usual opposition, not the whole league, keeps the
league adjustment already in Ability from being counted twice, and lets a cup tie against a club
from a stronger league count as harder. 100 rank points is about one standard deviation of
club ranks.

Each appearance's factor is f = exp(k z), clamped to 0.5 to 2.0:

- Actions achieved against the opponent are multiplied by f: goals, assists, shots on target,
  key passes, tackles, interceptions, blocks, duels won, dribbles won, saves.
- Actions conceded to it are divided by f: goals conceded, times dribbled past.
- Volumes and the rest are unchanged: passes and accurate passes (pass accuracy stays as it
  was), duels, dribbles attempted, fouls, cards, penalties committed, and the opponent-xG terms.

| Arm | k |
|---|---|
| `production` | none |
| `opp_k10` | 0.10 |
| `opp_k25` | 0.25 |
| `opp_k50` | 0.50 |

## Endpoint and rule

As `possession_adjusted` (its evaluator adapted): next-match adjusted provider rating, players
with 30+ minutes; each arm's Ability with the same controls; ridge on 2022-01 to 2023-06,
penalty on 2023-07 to 2024-06, refit on both, scored on 2024-07 onwards; the same rows in every
arm.

1. Of the three new arms, the one with the lowest validation MSE on all rows is chosen. The test
   period is scored once.
2. Primary population: every test row (the adjustment applies to every position).
3. It passes if its test MSE is at least 0.5% lower than production's, with the 95% interval of
   the difference (UTC-week cluster bootstrap, 2,000 draws, seed 20260927) wholly below zero.

Reported, not deciding: the other arms; each position group separately; how far Ability moves;
match results from the predicted XIs' mean Ability difference; the share of appearances adjusted.

Known limits: the provider's match rating is itself built from unadjusted counts, so it may
favour them; a fail here does not prove the adjustment wrong. The test period has been looked at
by earlier player experiments, so it is unseen only partly. A pass is evidence only; a change
to `player_ratings.py` is a new model version and the owner's decision.

## Running

    python scripts/environment.py production
    python experiments/club_level_speed/extract.py   # if its inputs.json.gz isn't there
    python experiments/opponent_adjusted_stats/run.py    # results.json (four replays)
    python experiments/research_record.py MC-0107 experiments/opponent_adjusted_stats/run.py

Cost: none. Read-only, no API calls; a release would change how stats are counted only.
