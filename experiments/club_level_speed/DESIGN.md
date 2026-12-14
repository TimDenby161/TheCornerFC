# Club level in player Ability: long-term or current

Registered 2026-12-14, before any result was read. Model change record: `changes/MC-0046.json`.

## Question

A player's Ability starts from the strength of the clubs he played for in his last 20
appearances. Today that strength is each club's long-term (LT) rating at the time, which moves
slowly. A club that has improved quickly (a promoted side doing well) is held near its old
level, and so are its players. Would the club's current rating, or a 50/50 blend of current and
long-term, make Ability a better guide to how a player plays next?

## Arms

The same chronological replay as `player_club_strength/run.py` (reused unchanged, so every
input is only what was known before each kick-off), run three times. The only difference is the
club level stored with each appearance (`team_rank_history`):

- `long_term`: `lt_before` (production today)
- `current`: `rank_before`
- `blend`: the mean of the two

Ability is the production formula (`player_ratings.final_rank`) on the replayed window.

## Endpoint

Primary: the player's adjusted provider rating in his next match (the same target as
`player_club_strength`), for players who play 30 minutes or more. Each arm's Ability is added to
the same controls, none of which carries his own club's strength: opponent's current rating,
home, age, age², minutes share, log window minutes, position and league. Ridge fitted on
2022-01-01 to 2023-06-30, penalty chosen on 2023-07-01 to 2024-06-30, refitted on both, scored
on 2024-07-01 onwards. All arms score exactly the same rows (the replay asserts it).

## Decision rule

1. Between `current` and `blend`, the one with the lower validation MSE is chosen; the other is
   reported only.
2. The chosen arm passes if, on the test rows, its MSE is lower than `long_term`'s by at least
   0.25% and the 95% interval of the paired difference (UTC-week cluster bootstrap, 2,000 draws,
   seed 20260927) lies wholly below zero.

0.25% is smaller than `player_club_strength`'s 1% bar because only the club term moves, and it
moves only for clubs whose current and long-term ratings differ; a gain smaller than that
would not reorder players enough to matter.

Reported, not deciding: the same paired difference for both arms; by player clusters; in three
subgroups by the player's club at that match (current above long-term by 40 or more, below by
40 or more, within 40); and match results (home/draw/away) from the two predicted XIs' mean
Ability difference, log loss on the same test period.

A pass is evidence only. Any change to `player_ratings.py` is a new model version and the
owner's decision.

## Running

    python scripts/environment.py production
    python experiments/club_level_speed/extract.py   # one read-only extract, inputs.json.gz (gitignored)
    python experiments/club_level_speed/run.py       # results.json

Cost: none. Read-only, one extract, no API calls. A release would change only a formula input
the nightly job already reads.
