# What a player is like

`thecornerfc/publish/site_traits.py` scores each player on the qualities that matter in his position, shown as **What he's like** on his page to subscribers. It describes him. The ranks, line-ups and predictions don't read it.

**The comparison.** His last 20 league appearances within 540 days (at least 900 minutes) against everyone who plays his position in his league with the same. Full-backs and wing-backs are one group. Where a league has fewer than 20 of a kind, defensive and central midfielders are put together, and so are attacking midfielders and wingers. Scores run from 0 to 100 (the share of the others below him). The page gives them as 1 to 99 with his place, strongest first, and says him in a sentence from his best two and his worst (`PlayerQualities.Say`). Tackling, interceptions and blocks are shown as often, sometimes or rarely, because the best defenders often do least of them. They are within a league: an 80 in League Two isn't an 80 in the Premier League. Skill scores (`guide/player-ranks.md`) are the ones adjusted across leagues.

**Which are traits.** A quality is worth stating if it follows the player. Measured on seasons of 900+ minutes in the 13 leagues, 2020/21 to December 2026, each set against his position and league that season: the correlation with the same player's next season in the same position (range over the outfield positions the quality is shown for).

| Quality | From | Repeats |
|---|---|---|
| Involvement | passes per 90 | 0.63 to 0.78 |
| Keeping the ball | share of passes and dribbles not lost | 0.59 to 0.71 |
| Tackling | tackles per 90 | 0.57 to 0.66 |
| Dribbling | dribbles won per 90 | 0.65 to 0.71 |
| Creating chances | key passes per 90 | 0.45 to 0.70 |
| Defensive work | tackles, interceptions, blocks per 90 | 0.62 to 0.65 |
| Discipline | fouls per 90 | 0.50 to 0.60 |
| Reading the game | interceptions per 90 | 0.45 to 0.59 |
| Duels | share won | 0.43 to 0.63 |
| Hard to get past | times dribbled past per 90 | 0.48 to 0.49 |
| Goal threat | expected goals per 90 (his share of his side's, by shots on target) | 0.41 to 0.60 |
| Blocking | blocks per 90 | 0.35 |
| Attack or defence | attacking share of his actions | 0.54 to 0.79 |
| Lasting the match | starts of 85+ minutes | 0.29 to 0.48, much less after a move |
| Finishing | goals above expected goals | 0.10 to 0.35 |
| Shot stopping | save % | 0.14 |
| Goals prevented | expected goals faced less goals let in | 0.00 |
| Distribution (keepers) | pass completion | 0.56 |

Finishing and lasting the match aren't shown, because they repeat too little. Shot stopping and goals prevented repeat little too, and are shown for keepers with a note saying so. Penalties conceded (-0.02 to 0.04) and red cards (0.00 to 0.10) don't repeat, so there is no "errors" score.

**Lately.** His last 8 league appearances against up to 20 before them, per 90, over his own spread from match to match. A change of 2 standard errors is mentioned as possibly chance and 3 as clear. With each player's matches shuffled, 4% of comparisons pass 2 (7% in the real order) and 0.1 to 0.2% pass 3 (0.4% in the real order). His side's shots on target while he was on are given beside a change in his own chances.

**Not in the feed**, so not scored: pace, distance run, crosses, where a shot was taken from, errors leading to goals. Penalties are counts, not a quality (below).

**Penalties.** `thecornerfc/publish/site_penalties.py` counts the penalties each taker scored and each keeper let in, from `fixture_events`, and the ones each keeper saved, from his match stats (`fixture_players.penalties_saved`), for everyone's page. The feed's events leave out most penalties that weren't scored, so a taker's misses aren't shown, and a keeper's "Saved 2 of 9" counts scored and saved ones, not those off target. The keeper is the one in goal at that minute. Shoot-outs are left out. Events have been kept since 2026-10-30; `python -m thecornerfc sync match_events` (the Match events workflow) fetches older matches. A player shows none until at least 98% of the matches in every league season he played in have their events.

**Cost.** No new query or API call: it reuses the export's appearance rows. About 210 bytes a player, for about 4,800 players.
