"""The lines about a player's private leagues and challenges (T-124) that the results email and the
round email add: their place in each league they share with someone, and how they did against each
rival (someone who took their challenge, or whose challenge they took) in the round just played.

One query each for every recipient of a run together, never one per recipient (cost-checker
2026-12-07): the league places read the leaderboard's rows once.
"""
from .round_email import ordinal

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
    out = {}
    for user in ids:
        lines = [line for line in (rival_line(rnd, rivals.get(user)), league_line(places.get(user))) if line]
        if lines:
            out[user] = lines
    return out
