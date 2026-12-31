# Line-up keepers after a ban

Registered 2026-12-29, before any result was read. Model change record: `changes/MC-0145.json`.

## Question

MC-0132's change (`cover_ban`) passed but gives a keeper back from a ban less than production does.
MC-0144 found no better reading of a red card over all the players it touches; its results also showed,
unjudged, that in 58 first matches after a keeper's ban since 2024-07 69% started, against 54% given by
production, 48% by `cover_ban` and 70% by its arm `keepers`. Does using that arm for keepers only hold up?

**What was already seen:** those 58 cases, and MC-0144's log losses over all touched players. The
keepers' own figures before 2024-07 have not been looked at, so they are the main evidence.

## Arm

`keepers_only`: `cover_ban` as it stands for outfield players, with its fitted numbers unchanged. For
keepers, MC-0144's `keepers` reading: a match missed through a ban is left out; a match he started and was
sent off in counts as a full match; a match the club's keeper missed through a ban, having started the last
he was free for, is left out of the other keepers' histories. The club's keepers' chances then add up to
the same total as now.

## Endpoint and rule

Rows: every available keeper in team-matches where the arm moves one of their own chances by more than
0.01 from `cover_ban`'s. Log loss of starting, 95% UTC-week bootstrap, 2,000 draws, seed 20261229.

It **passes** if:

1. 2021-07 to 2024-06: below `cover_ban`, interval wholly below zero, and no higher than production;
2. 2024-07 onwards: no higher than either, as a point estimate;
3. over every available candidate, 2024-07 onwards: below production, interval wholly below zero, and mean
   correct starters no lower.

The keeper total was set on 2021-07 to 2023-06, one number for every club, and is the same in both arms.

Reported, not judged: how often the predicted keeper started; the first match after a keeper's ban,
average chance against the share who started, by period.

A pass releases MC-0132's change with this in it.

## Running

    python scripts/environment.py production
    python experiments/lineup_keeper_ban/run.py

Cost: none. Read-only, no API.
