"""The lines about a player's private leagues and challenges (T-124) that the results email and the
round email add: their place in each league they share with someone, and how they did against each
rival (someone who took their challenge, or whose challenge they took) in the round just played.
Then (T-125) who won the round in each of their leagues, and their milestones: beating the model
rounds running, and their best round yet.

One query each for every recipient of a run together, never one per recipient (cost-checker
2026-12-07): the league places read the leaderboard's rows once.
"""
from .round_email import ordinal, plural

# Each recipient's place in each of their leagues with at least two players with picks: the league
# table's order (db/migrations/20261204_btm_leagues.sql), among members on the board
LEAGUES = """
with mine as (
    select m.user_id, m.league_id from public.btm_league_members m where m.user_id = any(%s::uuid[])),
board as (
    select b.user_id, b.rating, b.xi_correct, b.results from public.btm_board_rows(%s::smallint, null) b),
ranked as (
    select m.league_id, m.user_id,
           rank() over (partition by m.league_id order by b.rating desc, b.xi_correct desc, b.results desc) as pos,
           count(*) over (partition by m.league_id) as players
    from public.btm_league_members m join board b on b.user_id = m.user_id
    where m.league_id in (select league_id from mine))
select r.user_id, l.name, r.pos, r.players
from ranked r
join mine on mine.league_id = r.league_id and mine.user_id = r.user_id
join public.btm_leagues l on l.league_id = r.league_id
where r.players > 1
order by r.user_id, l.name"""

# Each recipient's rivals who played the same round's scores, with a name in the table
RIVALS = """
with pairs as (
    select r.challenger as me, r.taker as them from public.btm_rivals r where r.challenger = any(%s::uuid[])
    union
    select r.taker, r.challenger from public.btm_rivals r where r.taker = any(%s::uuid[]))
select p.me, bp.display_name, mine.points, theirs.points
from pairs p
join public.btm_players bp on bp.user_id = p.them and bp.display_name is not null
join public.btm_rounds mine on mine.user_id = p.me and mine.season = %s and mine.round = %s and mine.played > 0
join public.btm_rounds theirs on theirs.user_id = p.them and theirs.season = %s and theirs.round = %s and theirs.played > 0
order by p.me, bp.display_name"""


# The top scorer(s) of the round in each recipient's leagues, among members who played its scores
WINNERS = """
with mine as (
    select m.user_id, m.league_id from public.btm_league_members m where m.user_id = any(%s::uuid[])),
scored as (
    select m.league_id, m.user_id, r.points, p.display_name,
           rank() over (partition by m.league_id order by r.points desc) as pos,
           count(*) over (partition by m.league_id) as players
    from public.btm_league_members m
    join public.btm_rounds r on r.user_id = m.user_id and r.season = %s and r.round = %s and r.played > 0
    left join public.btm_players p on p.user_id = m.user_id
    where m.league_id in (select league_id from mine))
select mine.user_id, l.name, s.user_id, s.display_name, s.points
from scored s
join mine on mine.league_id = s.league_id
join public.btm_leagues l on l.league_id = s.league_id
where s.pos = 1 and s.players > 1
order by mine.user_id, l.name, s.display_name"""

# Each recipient's score rounds this season up to the round: for the milestones
HISTORY = """
select r.user_id, r.round, r.points, 2 * r.model_exact + r.model_results
from public.btm_rounds r
where r.user_id = any(%s::uuid[]) and r.season = %s and r.round <= %s and r.played > 0
order by r.user_id, r.round"""
STREAK_FROM = 2     # "beaten the model N rounds running" from 2
BEST_AFTER = 3      # "your best round yet" once 3 rounds came before


def winners_line(user, rnd, leagues):
    """{league: [(winner id, name, points)]} as one sentence for the recipient user."""
    if not leagues:
        return None
    parts = []
    for name, top in leagues.items():
        points = top[0][2]
        if not points:      # nobody scored: no winner to name
            continue
        pts = plural(points, "point")
        if any(w == user for w, _, _ in top):
            others = len(top) - 1
            parts.append(f"you won {name} with {pts}" if not others else
                         f"you shared the top spot in {name} with {pts}")
        else:
            who = " and ".join(n or "a new player" for _, n, _ in top)
            parts.append(f"{who} won {name} with {pts}")
    if not parts:
        return None
    text = "; ".join(parts)
    return f"Round {rnd} in your leagues: {text[0].upper()}{text[1:]}."


def milestones(rnd, rounds):
    """[(round, points, the model's points)], oldest first, as milestone sentences for round rnd."""
    if not rounds or rounds[-1][0] != rnd:
        return []
    out = []
    streak = 0
    for i in range(len(rounds) - 1, -1, -1):
        r, points, model = rounds[i]
        if points <= model or (i < len(rounds) - 1 and rounds[i + 1][0] != r + 1):
            break
        streak += 1
    if streak >= STREAK_FROM:
        out.append(f"Milestone: you've beaten the model {streak} rounds running.")
    before = [points for _, points, _ in rounds[:-1]]
    if len(before) >= BEST_AFTER and rounds[-1][1] > max(before):
        out.append(f"Milestone: {plural(rounds[-1][1], 'point')} is your best round yet.")
    return out


# Each recipient's record over a season against each named rival: rounds both played, won, drawn
# and lost on score points (T-126, the season email)
RIVALS_SEASON = """
with pairs as (
    select r.challenger as me, r.taker as them from public.btm_rivals r where r.challenger = any(%s::uuid[])
    union
    select r.taker, r.challenger from public.btm_rivals r where r.taker = any(%s::uuid[]))
select p.me, bp.display_name,
       count(*) filter (where mine.points > theirs.points),
       count(*) filter (where mine.points = theirs.points),
       count(*) filter (where mine.points < theirs.points)
from pairs p
join public.btm_players bp on bp.user_id = p.them and bp.display_name is not null
join public.btm_rounds mine on mine.user_id = p.me and mine.season = %s and mine.played > 0
join public.btm_rounds theirs on theirs.user_id = p.them and theirs.season = mine.season
     and theirs.round = mine.round and theirs.played > 0
group by p.me, bp.display_name
order by p.me, bp.display_name"""


def season_rival_line(records):
    """[(name, won, drawn, lost)] as one sentence."""
    if not records:
        return None
    parts = [f"{name}: won {w}, drew {d}, lost {l}" for name, w, d, l in records]
    return "Against your rivals this season (rounds you both played): " + "; ".join(parts) + "."


def season_lines(conn, user_ids, season):
    """{user id: [sentences]} for the season email: their record against each rival, then their final
    place in each league."""
    ids = [str(u) for u in user_ids]
    if not ids:
        return {}
    places, records = {}, {}
    (leagues_ready,) = conn.execute("select to_regclass('public.btm_league_members')").fetchone()
    if leagues_ready:
        for user, name, pos, n in conn.execute(LEAGUES, [ids, season]).fetchall():
            places.setdefault(str(user), []).append((name, pos, n))
    (rivals_ready,) = conn.execute("select to_regclass('public.btm_rivals')").fetchone()
    if rivals_ready:
        for user, name, w, d, l in conn.execute(RIVALS_SEASON, [ids, ids, season]).fetchall():
            records.setdefault(str(user), []).append((name, w, d, l))
    out = {}
    for user in ids:
        lines = [line for line in (season_rival_line(records.get(user)), league_line(places.get(user))) if line]
        if lines:
            out[user] = lines
    return out


def league_line(places):
    """[(league, place, players)] as one sentence."""
    if not places:
        return None
    return "Your leagues: " + ", ".join(f"{name} {ordinal(pos)} of {n}" for name, pos, n in places) + "."


def rival_line(rnd, rivals):
    """[(name, your points, their points)] as one sentence."""
    if not rivals:
        return None
    parts = [f"you beat {name} {mine}-{theirs}" if mine > theirs else
             f"level with {name} {mine}-{theirs}" if mine == theirs else
             f"{name} beat you {theirs}-{mine}" for name, mine, theirs in rivals]
    return f"Your challenges in round {rnd}: " + ", ".join(parts) + "."


def lines_for(conn, user_ids, season, rnd):
    """{user id: [sentences]} for the recipients: their leagues this season and their rivals in round
    rnd. Empty before db/migrations/20261207_btm_challenges.sql (leagues need 20261204_btm_leagues.sql)."""
    ids = [str(u) for u in user_ids]
    if not ids:
        return {}
    places, rivals = {}, {}
    (leagues_ready,) = conn.execute("select to_regclass('public.btm_league_members')").fetchone()
    if leagues_ready:
        for user, name, pos, n in conn.execute(LEAGUES, [ids, season]).fetchall():
            places.setdefault(str(user), []).append((name, pos, n))
    (rivals_ready,) = conn.execute("select to_regclass('public.btm_rivals')").fetchone()
    if rivals_ready and rnd and rnd >= 1:
        for user, name, mine, theirs in conn.execute(RIVALS, [ids, ids, season, rnd, season, rnd]).fetchall():
            rivals.setdefault(str(user), []).append((name, mine, theirs))
    won, history = {}, {}
    if leagues_ready and rnd and rnd >= 1:
        for user, league, winner, name, points in conn.execute(WINNERS, [ids, season, rnd]).fetchall():
            won.setdefault(str(user), {}).setdefault(league, []).append((str(winner), name, points))
    if rnd and rnd >= 1:
        for user, r, points, model in conn.execute(HISTORY, [ids, season, rnd]).fetchall():
            history.setdefault(str(user), []).append((r, points, model))
    out = {}
    for user in ids:
        lines = [line for line in (rival_line(rnd, rivals.get(user)), winners_line(user, rnd, won.get(user)),
                                   *milestones(rnd, history.get(user)), league_line(places.get(user))) if line]
        if lines:
            out[user] = lines
    return out
