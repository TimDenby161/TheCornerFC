# Line-up red cards: a sending-off isn't a substitution

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0144.json`.

## Question

MC-0132 passed: missing players' places are shared out, and matches missed through a ban are left out
of a player's history (its arm `cover_ban`). A check on the round's fixtures before release showed it
putting Brentford's Kelleher at 53%, down from 70%. With his ban taken out, his last match is the one he
was sent off in after 31 minutes, which the start model reads as an early substitution and few minutes;
and his stand-in keeps the credit for starting in his place. Does reading the red card properly make the
chances better for the players it touches, and is the whole then safe to release?

What was already seen: MC-0132's results, which include the test period as a whole and its 4,036
players just back from a ban, and this round's stored chances. No arm below has been scored.

## Arms

All are `cover_ban` of `experiments/lineup_cover/run.py`, with a, b and c fitted again on training, and:

- `full`: a match he started and was sent off in counts as a full 90 minutes.
- `drop`: that match is left out of his history.
- `keepers`: `full`, and a match a club's keeper missed through a ban, having started the last match he
  was free for, is left out of the club's other keepers' histories too.

Sent off: a red card, or two yellows, in the match statistics.

## Endpoint and rule

**Touched** players: available candidates whose own chance any arm moves by more than 0.01 from
`cover_ban`'s. Data, periods and scoring are MC-0132's (train 2021-07 to 2023-06, validation 2023-07 to
2024-06, test 2024-07 onwards; 95% UTC-week bootstrap, 2,000 draws, seed 20261229).

The arm with the lowest log loss over validation's touched players is chosen. It **passes** if, on test:

1. over the touched players its log loss is below `cover_ban`'s, interval wholly below zero;
2. over the touched players its log loss is no higher than production's;
3. over every available candidate its log loss is below production's, interval wholly below zero;
4. mean correct starters are no lower than production's.

A pass releases MC-0132's change with this in it; `cover_ban` alone is not released.

Reported, not judged: keepers in the first match after a ban, and all players in the first match after
one (average chance against the share who started); every arm on test.

## Running

    python scripts/environment.py production
    python experiments/lineup_red_card/run.py

Cost: none. Read-only, no API.
