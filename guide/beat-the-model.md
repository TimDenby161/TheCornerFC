# Beat the Model (free with an account) and Fantasy points

Both pages are shells that the browser fills. Playing Beat the Model needs a free account; Fantasy
points did too (owner's decisions of 2026-11-23) until it was opened to everyone on 2026-12-23.

## Beat the Model (`/beat-the-model`)

Four leagues since T-136 (owner, 2026-12-10): the Premier League (39), the Championship (40),
League One (41) and League Two (42), each with its own rounds, chosen with a switch on the page
(`?c=40`; none for the Premier League). The three count from 12 December 2026 (nothing earlier is filled in). Every round table and the frozen model rows carry `comp`,
the league, in their key (`20261210_btm_efl.sql`); the season tables add every league together,
so there is one leaderboard for the season. Nobody has to play every match, team or league: the
rating is accuracy, with a small bonus for breadth (below). The round, results and season emails
and the rivals' head-to-heads still count Premier League rounds only (`comp = 39`).

Players predict the score of every Premier League match of a round before kick-off: 3 points for
the exact score, 1 for the right result. The model plays too, with its most likely score (the
`likely` field of the match row). Once a player has picked a match they see the model's score for
it, so a pick is final once saved; everyone sees it at kick-off. One table, by season and by
round, under a display name the player chooses (never their email). Private leagues for groups of
friends: see [Private leagues](#private-leagues-t-121).

| Part | Where |
|---|---|
| Tables and functions | `db/migrations/20261123_beat_the_model.sql` |
| Scoring | `public.btm_score()`, called by every match-day run (`thecornerfc/pipeline/beat_the_model.py`) |
| Site endpoints | `site/TheCornerFC.Web/Site/BeatTheModel.cs`: `/btm/round`, `/btm/pick`, `/btm/name`, `/btm/table` |
| Page | `site/client/src/BeatTheModelPage.tsx`, logic in `web/src/lib/beatTheModel.ts` |

- **The tables.** `btm_players` (display names, unique whatever the case), `btm_picks` (one row
  a player and match), `btm_model` (the model's score, frozen at the first match-day run after
  kick-off), `btm_rounds` and `btm_seasons` (each player's totals). Row level security is on
  and the public key reaches none of them; players reach only the four functions, as themselves.
- **Scoring adds, never rebuilds.** Each run freezes the model's score of matches that have
  kicked off, marks the picks of finished ones (a partial index finds the unmarked) and adds them
  to the round and season totals. A rerun, or two runs at once, adds nothing twice.
- **A season** is named by the year it starts (August 2026 to May 2027 is 2026); **a round** is
  the number at the end of the match's round label. Picks open two weeks before kick-off.
- **Leaving the site** removes a player's rows (`ON DELETE CASCADE` on the account).
- **Cost.** About 150 bytes a pick, 380 picks a player a season: about 57 MB a season at 1,000
  players. No API-Football calls: the results are already stored.

## The table if your picks come true (T-135)

On Scores, once a player has a pick for a match not yet played, the Premier League table is shown with
their picks for the round in view added as results, re-sorted (points, goal difference, goals), each
club's move marked. The table comes from `/btm/standings`: the League page's own kept copy of
`site_league` (one copy for both, asked about every 10 minutes at most), sent as numbers only; the
sums are done in the browser (`tableIfPicks` in `web/src/lib/beatTheModel.ts`).

## Line-ups (T-117, owner's decisions 2026-11-30)

The page has five tabs: **Scores**, **Line-ups** (`?game=xi`), **Leaderboard** (`?game=table`, the one table below, by season or round), **Leagues** (`?game=leagues`) and **Rules** (`?game=rules`; their own tab since 2026-12-22, owner: not inside the leaderboard). On Line-ups: predict the starting XI of as many of the round's
teams as you like, 11 players from the club's squad, one of them a goalkeeper. An XI can be changed
until picks close, **90 minutes before kick-off** (before the clubs name their teams), when everyone
sees the model's XI. Each XI scores 1 point per correct starter; the table ranks players by
**starters beaten the model by** (their correct starters minus the model's, over the same XIs).

| Part | Where |
|---|---|
| Tables and functions | `db/migrations/20261130_btm_lineups.sql` |
| Scoring | `public.btm_xi_score()`, after `btm_score()` in every match-day run (`beat_the_model.score_lineups_safely`) |
| Site endpoints | `Site/BeatTheModel.cs`: `/btm/xi/round`, `/btm/xi/squad`, `/btm/xi/pick`, `/btm/xi/table` |
| Page | `site/client/src/BeatTheModelPage.tsx` (`XiRoundCard`), the picker in `site/client/src/XiPicker.tsx`, logic in `web/src/lib/beatTheModel.ts` and `web/src/lib/xiPicker.ts` |
| Formation | `db/migrations/20261210_btm_xi_formation.sql` (T-135, owner's decision 2026-12-10) |

- **The model's XI** is frozen at the first match-day run after the close: its last prospective
  capture before the close (`lineup_prediction_snapshots`), else the current predicted XI. Between
  the close and the freeze the page shows it as it stands.
- **The XI that started** is the latest official line-up's starters (`official_lineup_snapshots`),
  else the match's player rows. A team is scored once its match is finished and 11 starters are known.
- **Scoring adds, never rebuilds**, and never rewrites a pick: a pick's points are worked out when
  read. Each team is marked and its picks added in one statement, so a rerun adds nothing twice.
- **The squad list** (`btm_xi_squad`) is public and holds no ranks; the site keeps one copy per club
  for 30 minutes, so the database is asked about once per club per half hour.
- **The picker** (T-135): a pitch in a formation, the club's usual one first (the most used in its
  last ten line-ups this season, from the club's own file as the club page keeps it, sent with the
  squad), changeable from a list. On a wide screen the squad sits under its pitch: players are
  dragged onto places, between places (they swap) and off the pitch, or tapped then placed. On a
  phone (owner, 2026-12-10: no room for both) only the pitch shows, sized to fit the screen, and a
  tapped place opens a list sliding up from the foot of the screen: that position's players first,
  each marked with where he stands if already on the pitch (picking him swaps the two), and the
  player there can be taken off. Lock in needs every place filled with a goalkeeper in goal and
  only there.
- **Both teams at once** (owner, 2026-12-23): a match's "Do the line-ups" opens a pitch for each of its
  two teams, side by side on every screen, in all four leagues; each is locked in on its own and stays
  open. It is on the Line-ups tab and under each match on Scores (`XiTeams`, `ScoreXis`), where a phone
  shows the pitches in the match's place, reached with "Lock in and do the line-ups". Scores asks for
  `/btm/xi/round` once, when the first match's line-ups are opened. An opened match stays drawn while
  hidden, so a half-picked XI isn't lost.
- **The formation is saved with the XI** (`btm_xi_picks.formation`, '4-2-3-1': lines from the back,
  ten outfield players), and the 11 ids in the places' order: the keeper, then each line from the
  back, left to right. After picks close the player's XI is drawn on a pitch in that shape, ringed
  green where each started. Scoring ignores the places. An XI saved without a formation is placed
  by squad position.
- **Cost.** About 200 bytes a pick; 15 MB a season at 100 players who pick every XI, 150 MB at
  1,000. No API-Football calls: the line-ups are already captured.

## The leaderboard (owner's decisions 2026-11-30)

One table for both games, on the **Leaderboard** tab: the most accurate guesser, not the busiest
(`db/migrations/20261130_btm_board.sql`, `btm_board` / `btm_board_rows`, `/btm/board`).

- **Shown**, for the season or a round, for each player and the model on the same picks: correct
  starters out of 11 a XI (27/33 for three), exact scores and right results out of the matches picked.
- **The rating** (out of 100) is the mean of three accuracies: starters (correct / 11 a XI), results
  and exact scores (each / picks). Each is pulled toward everyone's average while there are few picks,
  as if the player also had 3 average XIs and 10 average score picks, so one lucky guess can't top
  it; a part never played counts as average. The average is the players' figures blended with the model's in the same season or round, the model counting as 10 XIs and 50 score picks (`btm_board_avg`, `20261130_btm_rating_prior.sql`): it decides the average while few have played, and fades as players pick more. Then a variety bonus: +1% a different team picked an
  XI for, after the first, up to +10%, and +2% a league played after the first, up to +6% (T-136:
  "accuracy over a greater number of leagues and teams will get a higher score"). More picks only make the accuracy more the player's own.
- The Model's row at the top is rated the same way, from everything it played, and takes no place.
- **No rude names** (owner, 2026-12-21, `20261221_btm_rude_names.sql`): `btm_name_rude()` refuses a player's or private league's name holding a rude word, letter swaps (0 for o, 5 for s) undone; short words inside ordinary ones (Arsenal, Essex) count only as a whole word. Names already in use that failed were removed: the player's picks stay, and the page asks for a new name.
- Ties split by correct starters, then right results. The round email's "Season so far" place uses
  the same ranking.
- `btm_rounds` / `btm_seasons` carry the model's exact scores and results on each player's own
  matches, and `btm_xi_rounds` / `btm_xi_seasons` the teams picked, added as they are scored.

### The bots (owner's decision 2026-11-30)

Three characters on the leaderboard, each tagged "bot" with a line saying what it does, so nobody
takes them for people (`db/migrations/20261130_btm_bots.sql`). They play every match and XI by a
fixed rule using only what was known before kick-off, are rated by the same formula
(`btm_rating`), sit among the players in rating order and take no place; their names are reserved.

| Bot | Scores | XIs |
|---|---|---|
| Coin Flip Colin | 1-0, 1-1 or 0-1, fixed by the match's id | 11 of the club's current squad, fixed by the match's id |
| Home Banker Hal | 1-0 to the home side | the team's XI in its previous finished match |
| Draw Merchant Dee | 1-1 | the 11 who started most in the year before kick-off |

Six more (`20261130_btm_more_bots.sql`, owner 2026-11-30), labelled the same way:

| Bot | Scores | XIs |
|---|---|---|
| Form Frank | the side with more points from its last five, 2-1 (1-1 if level) | the 11 who started most in those five |
| Big Six Barry | Arsenal, Chelsea, Liverpool, City, United or Spurs 2-0 against anyone else (1-1 otherwise) | the 11 who started most in the last ten |
| Goal-Fest Gary | 2-2 | the XI from two games ago |
| Away Day Ali | 1-0 to the away side | the 11 with the most minutes in the year before kick-off |
| Youth Yasmin | 2-1 to the home side | the 11 youngest in the club's current squad |
| Veteran Vic | 0-0 | the 11 oldest in the club's current squad |

`btm_bot_score()` runs after the players' scoring in every match-day run
(`beat_the_model.score_bots_safely`); the first run scores the season so far.

## The round card (T-130)

Once a player has a scored pick in the round shown, the Scores tab offers their round as a picture
to share (`site/client/src/RoundCard.tsx`, words in `web/src/lib/beatTheModel.ts`): their points
against the model's on the matches they picked, as the results email counts them, "so far" until
every pick is scored. It is drawn on a canvas in the browser in pitch green, with nothing asked of
the server but the player's challenge code (asked once a visit, shared with the challenge card),
so it costs nothing. The phone's share sheet sends the picture where it can take files; otherwise
the picture can be saved, and WhatsApp and X get the words with the challenge link, so a friend who
plays from it becomes the player's rival.

## Private leagues (T-121)

A player makes a league on the **Leagues** tab and shares its invite link,
`/beat-the-model?join=CODE` (by WhatsApp or the phone's share sheet). Anyone with the link sees the
league's name and size and the round to try; joining needs an account. A league's table is the
leaderboard's rating for its members only, so both rank the same way; members with no picks yet are
listed last (`db/migrations/20261204_btm_leagues.sql`).

| Part | Where |
|---|---|
| Tables and functions | `btm_leagues`, `btm_league_members`; `btm_league_create`, `_join`, `_leave`, `_peek`, `btm_leagues_mine`, `btm_league_table` |
| Site endpoints | `Site/BeatTheModel.cs`: `/btm/leagues`, `/btm/league?id=`, `/btm/league/peek?invite=` (the only one without an account), `/btm/league/create`, `/join`, `/leave` |
| Page | `BeatTheModelPage.tsx` (`Leagues`, `Invite`), share text built in `web/src/lib/beatTheModel.ts` |

- **The invite code** is 10 random capital letters and numbers. The site refuses any other shape
  before asking the database. The query parameter is `invite`, not `code`: `?code=` is taken by the
  Google sign-in's return.
- **Limits**: 20 leagues a player, 500 members a league, names of 3 to 30 characters. Join and leave
  lock the league's row, so the limits hold under calls at once. The last member out removes the league; a
  league stays if its maker deletes their account.
- **Cost.** About 100 bytes a league and 60 a membership. A league's table costs about one opening of
  the leaderboard.

## Challenges (T-124)

The "Challenge your mates" card shares the player's picks with a link carrying their own code,
`/beat-the-model?vs=CODE` (`btm_challenge_code`, made on first use). Whoever opens it sees who sent
it (`btm_challenge_peek`, the only call without an account); the code is kept in the browser
(`btm-vs`) through signing up, and their first saved pick takes the challenge
(`btm_challenge_take`): the two become rivals (`btm_rivals`), once a pair either way round, never
oneself, 50 taken at most. Rivals see each other's round points in the emails after each round, and
the sender gets the news email (`guide/accounts.md`). Site endpoints: `/btm/challenge/code`,
`/btm/challenge/peek?vs=`, `/btm/challenge/take`. Cost: about 60 bytes a code and a rival pair.

## The round email (T-116)

An email before each Premier League round to the accounts that asked: the round is open, last
round's scores and line-ups against the model, and their place in the table. Opt-in only (an
unticked box at sign-up, a question on this page until answered, a switch on the Account page),
with a one-click unsubscribe. See [accounts.md](accounts.md).

Once a player not getting it saves a pick (a score or an XI), the page offers it again under the
round: "Picks saved. Want a reminder next round?" (`Remind` in `BeatTheModelPage.tsx`, the rule in
`remindAsk`, `web/src/lib/beatTheModel.ts`). "Not now" keeps it away until the next round (the
round is kept in this browser, `btm-remind-round`); nothing is stored on the server until they say
yes.

## The results email (T-123)

Once a round is all played, each player of it who doesn't get the round email is sent their own
results: points, exact scores and right results against the model on the same matches, correct
starters against the model's, and their season place. A service message about their own game, so
it needs no opt-in, and it never invites them to play the next round. See [accounts.md](accounts.md).

## Fantasy points (`/fantasy-points`)

Every Premier League player's expected fantasy points for every round left this season (10 until 2026-12-23), with price,
position and injury news, without the FPL name or logo. The data is the `fpl_predictions`
document the export writes (`fpl_owner_docs`).

- **Team** (owner's design, 2026-12-29): the round's best eleven in its clubs' shirts (`bestEleven`,
  `web/src/lib/fantasy.ts`): any cost, a legal formation, three a club at most, the captain twice.
  It is exact, not a search that stops early. Under it, the captain, a hidden gem (the best player under 5% of teams have) and a
  bargain (the eleven's most points for the price), with where the points come from as one bar in five colours.
- **List**: everyone, for one round or several added up; a tap opens a player's parts and weeks.
  Price and order (points, minutes, goals, assists, most owned) are behind one button.
- **The shirts** are written into the page by `Site/FantasyShirts.cs`: no fantasy figure is.
- **Transfer planner** (`/transfer-planner`): before a team, an example move (`exampleMove`: a fit player
  many teams have, and who'd beat him by most at his price). With one: a tile a gameweek, the week's moves, the
  eleven and the bench; Transfers, Chips and Results behind the tabs. It opens with the best moves shown; a switch shows the team as it is.
- Styles for both: `Assets/fantasy.css`. Checks: `node web/scripts/fantasy-check.mjs`.
- **Asked for by the browser, never written into a page** (`site/client/src/FantasyPointsPage.tsx`).
- **One copy on the server.** `/fantasy/points` (`site/TheCornerFC.Web/Site/FantasyPoints.cs`)
  checks each visitor with `fantasy_points_stamp()` (about 100 bytes: with their own token when
  signed in, one answer kept a minute for everyone signed out; `Site/FantasyDoor.cs`) and
  keeps the document (about 1.5 MB, 0.2 MB gzipped), gzipped once, until the stamp says the nightly export has
  changed it; then `fantasy_points_doc()` is asked once. Database egress stays under 0.1 GB a
  month whatever the number of visitors.
- **Who may read it** is decided by the database: everyone, signed in or not (owner's decision
  2026-12-23, `db/migrations/20261223_fantasy_points_signed_out.sql`; signed-in accounts only
  before it). Where that migration isn't applied yet, a signed-out visitor is asked to sign in.
- **Team lookups** (`/fantasy/squad`, `/fantasy/team`, `/fantasy/transfers`, for My team and the
  Transfer planner) are open the same way: 10 each visitor in ten minutes, and 120 for all
  signed-out visitors together, so the site isn't a free way into FPL.
