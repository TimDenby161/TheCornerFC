"""The club pages, the league pages (tables, fixtures, projections) and the national teams' pages.
"""
import json
import logging
import re
import shutil
from bisect import bisect_left
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .. import config
from ..models.predictions import UPCOMING_STATUSES
from ..pipeline.cache import WEEK, cached_rows, rank_history
from . import tables as league_tables
from .site_files import OUT_DIR, PAID_PREFIX, _paid_rows, _r, _write_json_file

# the export's one log, whichever module writes to it
log = logging.getLogger("thecornerfc.publish.export")


# API-derived values that the site puts into markup: kit colours go into a style attribute, so
# only a plain hex colour passes
HEX_COLOR = re.compile(r"[0-9a-fA-F]{6}")


def _hex_color(v):
    """A six-digit hex colour without the '#', lower-cased, or None."""
    return v.lower() if isinstance(v, str) and HEX_COLOR.fullmatch(v) else None


def _kit_colors(shirt, number):
    """[shirt, number] when the shirt colour is valid (a bad number colour becomes None), else None."""
    shirt = _hex_color(shirt)
    return [shirt, _hex_color(number)] if shirt else None


def team_kits(conn, teams):
    """{team (as text): [shirt, number]} (_kit_colors) for the given teams, from team_colors: the
    colours of a club's chip on the Clubs and Managers pages. Teams without a good shirt colour
    are left out."""
    return {str(t): k for t, sh, nu in conn.execute("select team_id, shirt, number from team_colors")
            if t in teams and (k := _kit_colors(sh, nu))}


def _xi_lines(vals):
    """[GK, DEF, MID, FWD] average ranks rounded, or None when no line has anyone."""
    vals = [_r(v, 1) for v in vals]
    return vals if any(v is not None for v in vals) else None


def export_nations(conn, out_dir=OUT_DIR):
    """data/nations.json, the national team ranking, and data/nations/, the national team pages
    (nations.py), each nation with its baseline, attack and defence (nation_sides.py). Not critical:
    if it fails (no copy of the public results and no download), the last published files are kept."""
    from ..models import nation_sides, nations
    try:
        matches = nations.load(conn)
        payload = nation_sides.add_sides(nations.build(matches), matches)
        team_ids = nations.export_team_pages(conn, out_dir)
        for row in payload["nations"]:
            row["team_id"] = team_ids.get(row["name"])
        _write_json_file(Path(out_dir) / "nations.json", payload)
        log.info("Nations: %d ranked, latest match %s", len(payload["nations"]), payload["latest_match"])
    except Exception:
        log.exception("Nations export failed; keeping the last published nations.json and nations/")
        conn.rollback()
        old, new = OUT_DIR / "nations.json", Path(out_dir) / "nations.json"
        if old.exists() and old.resolve() != new.resolve():
            shutil.copy2(old, new)
            if (OUT_DIR / "nations").is_dir():
                shutil.copytree(OUT_DIR / "nations", Path(out_dir) / "nations", dirs_exist_ok=True)


CLUB_ACTIVE_DAYS = 400
# The xG the club pages and league tables show: the site's own estimate from shot counts, for
# every match with them (API-Football's xG goes into the model but isn't published). A
# least-squares fit over two years of team matches with both (35,664 of them, September 2026),
# xG = 0.12 per shot inside the box + 0.002 per shot outside it + 0.101 per shot on target
# - 0.022 per blocked shot + 0.026. R^2 0.62, typical error 0.4 goals a team a match.
XG_FROM_SHOTS = (0.12, 0.002, 0.101, -0.022, 0.026)


def _xg_from_shots(inside, outside, on_target, blocked):
    a, b, c, d, e = XG_FROM_SHOTS
    return max(0.0, a * inside + b * outside + c * on_target + d * (blocked or 0) + e)

# Finished matches at a neutral ground: in a city where neither club played its league home games
# that season (2+ of them) and not at either's league ground by name (the API's venue names and
# cities vary: Bayern's league games are at "Fußball Arena München", its cup games at "Allianz
# Arena"; BayArena's city is sometimes "Bayer Leverkusen"). Wembley, the Stade de France and La
# Cartuja host finals in their clubs' own cities, so they're neutral unless they're the home
# club's league ground (Betis at La Cartuja while their stadium is rebuilt).
NEUTRAL_SQL = """
    with hv as (
        select f.home_team_id t, f.season, lower(trim(split_part(f.venue_city, ',', 1))) c, f.venue_name n
        from fixtures f join leagues l using (league_id) where l.type = 'League'),
    hc as (select t, season, c from hv where c is not null group by 1, 2, 3 having count(*) >= 2),
    hn as (select t, season, n from hv where n is not null group by 1, 2, 3 having count(*) >= 2)
    select f.fixture_id from fixtures f
    where f.venue_city is not null and f.status_short = any(%s)
      and exists (select 1 from hc where hc.t = f.home_team_id and hc.season = f.season)
      and not exists (select 1 from hn where hn.t = f.home_team_id and hn.season = f.season and hn.n = f.venue_name)
      and (f.venue_name ~* '^(wembley|stade de france|estadio de la cartuja)'
           or (not exists (select 1 from hn where hn.t = f.away_team_id and hn.season = f.season and hn.n = f.venue_name)
               and not exists (select 1 from hc where hc.t in (f.home_team_id, f.away_team_id) and hc.season = f.season
                               and hc.c = lower(trim(split_part(f.venue_city, ',', 1))))))"""


def _club_loans(conn, players, names):
    """Show a recent loan only while the receiving squad and the site's player list agree.
    A later transfer (including a return), or conflicting reports for the latest day, ends it.
    A transfer date is not evidence of a contract end date or a wage split.
    """
    rows = conn.execute("""
        with moves as (
            select distinct player_id, transfer_date, transfer_type, team_out, team_in,
                   max(transfer_date) over (partition by player_id) as latest
            from transfer_observations
            where transfer_date > current_date - interval '1 year' and transfer_date <= current_date
        ), last_moves as (
            select *, count(*) over (partition by player_id) as reports
            from moves where transfer_date = latest
        )
        select m.player_id, m.team_out, m.team_in, m.transfer_date
        from last_moves m
        join team_squads s on s.player_id = m.player_id and s.team_id = m.team_in
        where m.reports = 1 and m.transfer_type = 'Loan' and m.team_out <> m.team_in
          and s.fetched_at::date >= m.transfer_date
        order by m.player_id""")
    loans = defaultdict(list)
    for pid, parent, host, date in rows:
        player = players.get(pid)
        if not player or player["team"] != host or not names.get(parent) or not names.get(host):
            continue
        entry = {"player": pid, "parent": parent, "host": host, "since": date.isoformat(),
                 "parentName": names[parent], "hostName": names[host]}
        loans[host].append(entry)
        loans[parent].append({**entry, "name": player["name"], "position": player["position"], "age": player["age"]})
    return loans


def export_clubs(conn, out_dir=OUT_DIR, positions=None, squad=None):
    """One small file per active club for its club page: .export/clubs/<team_id>.json.

    history: every match since 2020 as [date, rank after, opponent, home (1, 0 away, 2 neutral), goals for, against,
    competition, formation (null where the line-up isn't known), attack and defence after,
    starting XI average rank by line [GK, DEF, MID, FWD] (null outside the line-up leagues)]; plus
    the current manager and the home kit colours. starts: this season's matches with a
    line-up (games), each player's starts by position in them, each match's starters (xi) and
    competition (xi_league) and formation (xi_formation), and per player his starts, substitute appearances and minutes in
    them over the last 12 months (mins, out of mins_matches). positions: its current players'
    starting minutes by position over the last 12 months, wherever they played
    ({player: [[role, minutes], ...]}, from export_player_seasons).
    Loaded only when the page opens.
    """
    now = datetime.now(timezone.utc)
    active = {r[0] for r in conn.execute(
        """select team_id from team_rankings where last_match >= %s
           union select home_team_id from fixtures where status_short in ('NS','TBD') and kickoff > now()
           union select away_team_id from fixtures where status_short in ('NS','TBD') and kickoff > now()""",
        [now - timedelta(days=CLUB_ACTIVE_DAYS)])}
    formations = {(f, t): fm for f, t, fm in cached_rows(conn, "formations", f"""
            select {WEEK.format('f.kickoff')} as part, ff.fixture_id, ff.team_id, ff.formation
            from fixture_formations ff join fixtures f using (fixture_id) where ff.formation is not null""",
            order_by="fixture_id, team_id")}
    coaches = {t: {"id": c, "name": n, "since": s.isoformat() if s else None}
               for t, c, n, s in conn.execute("select team_id, coach_id, name, since from team_coaches")}
    colors = {t: _kit_colors(s, n) for t, s, n in conn.execute("select team_id, shirt, number from team_colors")}
    xi_lines = {(f, t): _xi_lines(rest) for f, t, *rest in cached_rows(conn, "xi_lines", f"""
            select {WEEK.format('f.kickoff')} as part, r.fixture_id, r.team_id,
                   r.actual_gk::float8, r.actual_def::float8, r.actual_mid::float8, r.actual_fwd::float8
            from fixture_team_ratings r join fixtures f using (fixture_id) where r.actual_xi_rating is not null""",
            order_by="fixture_id, team_id")}
    neutral = {f for (f,) in conn.execute(NEUTRAL_SQL, [list(config.FINISHED_STATUSES)])}
    # this season (the club's latest season with a line-up): matches with a line-up, and starts by
    # position per player, league (fixture_players.role) and cup (fixture_lineups) alike
    current = """with cur as (
            select ff.team_id, max(f.season) s from fixture_formations ff join fixtures f using (fixture_id)
            where f.status_short = any(%(fin)s) and ff.formation is not null and ff.team_id = any(%(teams)s) group by 1)"""
    args = {"fin": list(config.FINISHED_STATUSES), "teams": list(active)}
    starts = {t: {"games": n, "players": {}} for t, n in conn.execute(current + """
            select ff.team_id, count(*) from fixture_formations ff join fixtures f using (fixture_id)
            join cur on cur.team_id = ff.team_id and cur.s = f.season
            where f.status_short = any(%(fin)s) and ff.formation is not null group by 1""", args)}
    for team, player, role, n in conn.execute(current + """
            select fp.team_id, fp.player_id, fp.role, count(*) from (select fixture_id, team_id, player_id, role from fixture_players where started and role is not null
                  union all select fixture_id, team_id, player_id, role from fixture_lineups where role is not null) fp join fixtures f using (fixture_id)
            join cur on cur.team_id = fp.team_id and cur.s = f.season
            join fixture_formations ff on ff.fixture_id = fp.fixture_id and ff.team_id = fp.team_id
            where ff.formation is not null and f.status_short = any(%(fin)s)
            group by 1, 2, 3""", args):
        if team in starts:
            starts[team]["players"].setdefault(str(player), {})[role] = n
    # the same starts match by match (oldest first): [[player, role, player, role, ...], ...], so the
    # club page can see who has started in a position since an injured player last did
    xis, xi_league, xi_formation = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    for team, fid, league, formation, player, role in conn.execute(current + """
            select fp.team_id, fp.fixture_id, f.league_id, ff.formation, fp.player_id, fp.role from (select fixture_id, team_id, player_id, role from fixture_players where started and role is not null
                  union all select fixture_id, team_id, player_id, role from fixture_lineups where role is not null) fp join fixtures f using (fixture_id)
            join cur on cur.team_id = fp.team_id and cur.s = f.season
            join fixture_formations ff on ff.fixture_id = fp.fixture_id and ff.team_id = fp.team_id
            where ff.formation is not null and f.status_short = any(%(fin)s)
            order by f.kickoff, fp.fixture_id, fp.player_id""", args):
        xis[team].setdefault(fid, []).extend([player, role])
        xi_league[team][fid] = league
        xi_formation[team][fid] = formation
    for team, by_fixture in xis.items():
        if team in starts:
            starts[team]["xi"] = list(by_fixture.values())
            starts[team]["xi_league"] = list(xi_league[team].values())   # each match's competition
            starts[team]["xi_formation"] = list(xi_formation[team].values())   # and formation
    # minutes over the last 12 months (league matches with player data): the club's matches, and
    # per player [starts, minutes in them, substitute appearances, minutes in those], for the
    # club page's expected minutes (how long a starter usually lasts, who comes off the bench)
    for team, matches in conn.execute(
            """select fp.team_id, count(distinct fp.fixture_id) from fixture_players fp join fixtures f using (fixture_id)
               where fp.team_id = any(%s) and f.kickoff > now() - interval '365 days' group by 1""", [list(active)]):
        if team in starts:
            starts[team]["mins_matches"] = matches
    for team, player, n_start, m_start, n_sub, m_sub in conn.execute(
            """select fp.team_id, fp.player_id, count(*) filter (where fp.started),
                      coalesce(sum(fp.minutes) filter (where fp.started), 0),
                      count(*) filter (where not fp.started), coalesce(sum(fp.minutes) filter (where not fp.started), 0)
               from fixture_players fp join fixtures f using (fixture_id)
               where fp.team_id = any(%s) and f.kickoff > now() - interval '365 days' group by 1, 2""", [list(active)]):
        if team in starts:
            starts[team].setdefault("mins", {})[str(player)] = [n_start, m_start, n_sub, m_sub]
    # the site's estimate from shots, for every match with shot counts: {(fixture, team): xG}
    shot_xg = {(f, t): _xg_from_shots(i, o, on, bl) for f, t, i, o, on, bl in cached_rows(conn, "shot_counts", f"""
            select {WEEK.format('f.kickoff')} as part, s.fixture_id, s.team_id, s.shots_inside_box,
                   s.shots_outside_box, s.shots_on_goal, s.blocked_shots
            from fixture_team_stats s join fixtures f using (fixture_id)
            where s.shots_inside_box is not null
              and s.shots_outside_box is not null and s.shots_on_goal is not null""",
            order_by="fixture_id, team_id")}

    def xg_pair(fid, team, opp):
        """(xG for, xG against, estimated: always 1) for the club in this match, from shots."""
        ef, ea = shot_xg.get((fid, team)), shot_xg.get((fid, opp))
        return (_r(ef, 2), _r(ea, 2), 1) if ef is not None and ea is not None else (None, None, 0)
    history = {}
    rank_rows = rank_history(conn)
    export_managers(conn, out_dir, rank_rows, now)
    club_rows = sorted((r for r in rank_rows if r[1] in active), key=lambda r: (r[1], r[2]))
    for fid, team, _, kickoff, is_home, opp, rank_before, rank_after, _, hg, ag, league, att, dfn, *_ in club_rows:
        rows = history.setdefault(team, {"start": round(rank_before), "matches": []})["matches"]
        gf, ga = (hg, ag) if is_home else (ag, hg)
        rows.append([kickoff.date().isoformat(), round(rank_after, 1), opp, 2 if fid in neutral else 1 if is_home else 0,
                     gf, ga, league,
                     formations.get((fid, team)), _r(att, 1), _r(dfn, 1), xi_lines.get((fid, team)),
                     *xg_pair(fid, team, opp)])
    club_dir = out_dir / "clubs"
    club_dir.mkdir(parents=True, exist_ok=True)
    for old in club_dir.glob("*.json"):
        if int(old.stem) not in active:
            old.unlink()
    names = dict(conn.execute("select team_id, name from teams"))
    loans = _club_loans(conn, squad, names) if squad else {}
    for team in active:
        h = history.get(team, {"start": None, "matches": []})
        opponents = {m[2] for m in h["matches"]}
        payload = {"id": team, "start": h["start"],
                   "fields": ["date", "rank", "opponent", "home", "gf", "ga", "league", "formation",
                              "attack", "defence", "xi_lines", "xgf", "xga", "xg_est"],
                   "matches": h["matches"], "coach": coaches.get(team),
                   "colors": colors.get(team), "starts": starts.get(team),
                   "positions": (positions or {}).get(team, {}),
                   "loans": loans.get(team, []),
                   "teams": {o: names.get(o) for o in opponents}}
        (club_dir / f"{team}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    log.info("Exported %d club pages", len(active))



# Manager rankings (.export/managers.json, the Managers page): each current manager by his
# career, every spell (at every club we rate) scored by how strong the club was while he ran it
# plus part of how far he moved it, and, as a second sort, by how far his current club's Current
# Strength has moved since he took over, less how far the rest of its league moved.
MANAGER_MIN_MATCHES = 20     # minimum for a spell to count towards the career rating
MANAGER_BURN_IN = 38         # a club's first rated matches, while its rating settles from its
                             # league's starting level: a spell is measured from after them
MANAGER_SMOOTH = 10          # each end is the club's average strength over this many matches
MANAGER_ACTIVE_DAYS = 150    # the club has played within this (a summer break is ~90 days)
MANAGER_MIN_PEERS = 3        # league clubs needed to measure the league's own drift
MANAGER_LIFT_WEIGHT = 1.0    # a spell's score: the club's average strength + this x its league-adjusted move,
                             # scaled by the club's room below the top (_lift_share; owner, 2026-12-21)
MANAGER_TOP_LEVEL = 1150     # about the strongest clubs: a move there counts for nothing, as a club at the top
                             # can only stay there or fall (regression to the mean)
MANAGER_ROOM = 400           # a club this far below the top or more has its whole move counted (League Two ~750)
MANAGER_GAP = 3              # matches under someone else inside one manager's spell still his (a ban, a caretaker)
MANAGER_HALF_LIFE = 4.0      # years: a spell that ended this long ago counts half as much as one running now
MANAGER_PULL = 60            # rated matches' worth of the average manager in every rating, so a short
                             # career is pulled towards the average and a long one hardly (owner, 2026-12-21)
MANAGER_NATION_WEIGHT = 4    # a national team plays ~10 matches a year to a club's ~45: each counts as
                             # this many club matches in how much of his career we have seen
MANAGER_IDLE_LOSS = 0.10     # a manager out of work loses this share of his rating a year (owner, 2026-12-21)
MANAGER_IDLE_GRACE = 1.0     # years out of work before he starts losing it: a manager between jobs (owner, 2026-12-21)
MANAGER_IDLE_YEARS = 3       # out of work longer than this: off the list
MANAGER_NATION_ACTIVE_DAYS = 365   # a national team plays a few times a year, so it is active for longer
MANAGER_NATION_FROM = date(2020, 1, 1)   # national spells are rated from here, as the club ratings start in 2020
MANAGER_TOP = 10             # national ratings are moved onto the club scale: the top 10 of each level
MANAGER_FIELDS = ["coach", "name", "team", "league", "since", "from", "matches", "w", "d", "l",
                  "start", "now", "change", "league_change", "adjusted",
                  "rating", "level", "rated_matches", "spells", "status", "last", "nation"]
# nation: his nationality as API-Football names it ("England"), None where we don't have it
# status: "club", "national" (a national team's head coach) or "free" (out of work: team is his
# last rated job, last the day of its last match, his rating less MANAGER_IDLE_LOSS a year after
# his first MANAGER_IDLE_GRACE years out)
# each of "spells": [team, club name, from, to (None: still there), matches, level, lift, score],
# newest first; level, lift and score None for a spell we can't rate (a club outside the data or a
# spell before 2020); a spell too short to rate has its lift but no level or score


def _strength_move(rows, i):
    """(strength before match i, strength now, the move) for one club's rank rows, oldest first:
    the average of its strength after each of the MANAGER_SMOOTH matches before match i, and
    after each of its latest MANAGER_SMOOTH. One match moves a rating by up to ~30 points, so a
    single match at either end would say more about that match than about the club."""
    # In a new job compare equal windows, never counting the predecessor's games as his.
    window = min(MANAGER_SMOOTH, len(rows) - i)
    if not window:
        return rows[-1][2], rows[-1][2], 0.0
    before = [r[2] for r in rows[max(0, i - window):i]] or [rows[i][1]]
    latest = [r[2] for r in rows[-window:]]
    start, now = sum(before) / len(before), sum(latest) / len(latest)
    return start, now, now - start


def _expected_drift(peers, level):
    """What a club starting at `level` would have moved over the same dates, from its league's
    other clubs' (start, move) pairs: a straight line fitted through them, read at that level
    (kept inside the peers' range), or None with under MANAGER_MIN_PEERS of them. Not the plain
    average: ratings regress to the mean, so the strongest clubs drift down and promoted ones up,
    and a top club measured against the whole league's average would be blamed for it (Arsenal
    from 2021 held its level as the clubs around it fell, and read -33)."""
    if len(peers) < MANAGER_MIN_PEERS:
        return None
    mx = sum(s for s, _ in peers) / len(peers)
    my = sum(m for _, m in peers) / len(peers)
    var = sum((s - mx) ** 2 for s, _ in peers)
    if not var:
        return my
    slope = sum((s - mx) * (m - my) for s, m in peers) / var
    level = min(max(level, min(s for s, _ in peers)), max(s for s, _ in peers))
    return my + slope * (level - mx)


def manager_table(rank_rows, coaches, league_ids, now, lineups=(), careers=(), team_names=None,
                  national=frozenset(), coach_names=None):
    """The Managers page's rows (MANAGER_FIELDS), best career rating first.

    national: the team ids in rank_rows that are national teams (national_manager_rows: their
    ratings on the club scale, no burn-in, no league). coach_names: {coach: name} for managers
    not in a job now, who are listed from their past spells (status "free").

    lineups: (team, kickoff, coach) for every line-up that names its manager. careers: (coach,
    team, start: date, end: date | None, club name) for every job API-Football lists for a coach
    (coach_careers). team_names: {team: name}. Both feed the career figures (manager_careers);
    without them a manager's career is his current spell.

    rank_rows: rank_history() rows. coaches: {team: (coach id, name, since: date)}, each club's
    current manager and the day he took over (team_coaches, whose start dates the coach sync
    already checks against the line-ups). league_ids: the competitions that are leagues.

    Show current jobs from appointment, including a first job with no career score yet.
    The career minimum still applies only to manager_careers. A job that began inside the
    club's first MANAGER_BURN_IN rated matches is measured from the match after them (`from`),
    as its career spell is. The page shows the direct change at the current club; the league
    change (the move expected at the club's starting level, _expected_drift) is in its hover."""
    by_team = defaultdict(list)       # team -> [(kickoff, before, after, is_home, hg, ag, league)]
    for r in rank_rows:
        by_team[r[1]].append((r[3], r[6], r[7], r[4], r[9], r[10], r[11]))
    for rows in by_team.values():
        rows.sort(key=lambda x: x[0])
    kicks = {t: [r[0] for r in rows] for t, rows in by_team.items()}
    recent = now - timedelta(days=MANAGER_ACTIVE_DAYS)
    nation_recent = now - timedelta(days=MANAGER_NATION_ACTIVE_DAYS)
    league_now, members = {}, defaultdict(list)
    for team, rows in by_team.items():
        league = next((r[6] for r in reversed(rows) if r[6] in league_ids), None)
        if league is not None and rows[-1][0] >= recent:
            league_now[team] = league
            members[league].append(team)

    def league_change(team, frm, level):
        moves = []
        for peer in members.get(league_now.get(team), []):
            i = bisect_left(kicks[peer], frm)
            if peer != team and MANAGER_BURN_IN <= i < len(kicks[peer]):
                start, _, move = _strength_move(by_team[peer], i)
                moves.append((start, move))
        return _expected_drift(moves, level)

    # (an id of 0 is the feed's blank, not a manager)
    lineups = [l for l in lineups if l[2]]
    careers = [c for c in careers if c[0]]
    coaches, lineups, careers, coach_names = _merge_coach_ids(coaches, lineups, careers, coach_names or {})
    # A stale national appointment can survive under another id after a club move.
    # Keep the newest dated job after merging ids, independent of database row order.
    latest_job = {}
    for team, (coach, _, since) in coaches.items():
        if coach and since:
            latest_job[coach] = max(latest_job.get(coach, (since, team)), (since, team))
    coaches = {t: job for t, job in coaches.items() if job[0] in latest_job and latest_job[job[0]][1] == t}
    # A month-only appointment can include the outgoing manager's final games.
    # Only move the start when the new manager is confirmed in a later line-up.
    named = defaultdict(list)
    for team, kickoff, coach in lineups:
        if team in coaches and kickoff.date() >= coaches[team][2]:
            named[team].append((kickoff.date(), coach))
    for team, games in named.items():
        coach, name, since = coaches[team]
        first = min((day for day, c in games if c == coach), default=None)
        if first and any(day < first and c != coach for day, c in games):
            coaches[team] = coach, name, first
    career = manager_careers(by_team, kicks, coaches, league_ids, now, lineups, careers, team_names or {}, national)
    def current_row(team, coach, name, since, i, rating, level, rated, spells):
        rows = by_team[team]
        spell = rows[i:]
        # A spell that began while the club's rating was still settling from its league's starting
        # level is measured from the first match after the burn-in, as its career spell is: the
        # starting level is a guess, not the club (Arteta read 1150 -> 1075 from Arsenal's seed).
        a = max(i, 0 if team in national else MANAGER_BURN_IN)
        if a >= len(rows):
            a = i                     # the club has not settled yet: the move from his first match
        start, strength, change = _strength_move(rows, a)
        drift = league_change(team, rows[a][0], start) if spell else None
        adjusted = change - (drift or 0)
        # Club +/- is his current spell's line in his career, the very figure Career +/- adds up,
        # so a manager who has run one club reads the same in both (owner, 2026-12-22: Arteta
        # read -29 here and +39 on his career). The league's move is then whatever lies between
        # the raw change and that figure, so the hover still adds up.
        here = [s for s in spells if s[0] == team and s[6] is not None]
        if spell and here:
            adjusted = max(here, key=lambda s: (s[3] or "9999", s[2]))[6]
            # (None stays None when no league club was there to compare and the two agree)
            drift = None if drift is None and abs(change - adjusted) < 0.05 else change - adjusted
        frm = rows[a][0].date().isoformat() if a > i else None
        return [coach, name, team, league_now.get(team), since, frm, len(spell), *_record(spell),
                round(start, 1), round(strength, 1), round(change, 1), _r(drift, 1),
                round(adjusted, 1), rating, level, rated, spells,
                "national" if team in national else "club", None]

    out = []
    for team, (coach, name, since) in coaches.items():
        rows = by_team.get(team)
        if not rows or not name or rows[-1][0] < (nation_recent if team in national else recent):
            continue
        i = bisect_left(kicks[team], datetime(since.year, since.month, since.day, tzinfo=timezone.utc))
        out.append(current_row(team, coach, name, since.isoformat(), i, *career.get(coach, (None, None, 0, []))))
    # out of work: listed on his past spells, losing MANAGER_IDLE_LOSS of his rating a year once he
    # has been out MANAGER_IDLE_GRACE years
    in_job = {c for c, _, _ in coaches.values()}
    for coach, (rating, level, rated, spells) in career.items():
        name = (coach_names or {}).get(coach)
        if coach in in_job or rating is None or not name:
            continue
        ended = [s for s in spells if s[4] and s[3]]
        if not ended:
            continue
        last = max(ended, key=lambda s: s[3])
        if any(s[4] is None and s[3] is None and s[2] > last[3] for s in spells):
            continue                  # a newer job at a club we don't rate, by the API: not out of work
        team_rows = by_team.get(last[0])
        if team_rows and team_rows[-1][0].date().isoformat() == last[3] \
                and team_rows[-1][0] >= (nation_recent if last[0] in national else recent):
            # his team's latest match was his, and it still plays: in the job, though the coach
            # sync hasn't listed him (a national team it doesn't check)
            out.append(current_row(last[0], coach, name, last[2], len(team_rows) - last[4],
                                   rating, level, rated, spells))
            continue
        years = (now.date() - date.fromisoformat(last[3])).days / 365.25
        if years > MANAGER_IDLE_YEARS:
            continue
        idle = round(rating * (1 - MANAGER_IDLE_LOSS) ** max(0.0, years - MANAGER_IDLE_GRACE), 1)
        out.append([coach, name, last[0], None, None, None, 0, 0, 0, 0, None, None, None, None, None,
                    idle, level, rated, spells, "free", last[3]])
    rating, adjusted = MANAGER_FIELDS.index("rating"), MANAGER_FIELDS.index("adjusted")
    out.sort(key=lambda m: (m[rating] is None, -(m[rating] or 0), -(m[adjusted] or 0), m[1]))
    return [m + [None] for m in out]      # nation: filled in by export_managers


def _person(name):
    """(surname, first initial) of a manager's name, so "J. Klopp" and "Jürgen Klopp" match."""
    parts = (name or "").lower().replace(".", " ").split()
    return (parts[-1], parts[0][0]) if len(parts) > 1 else None


def _merge_coach_ids(coaches, lineups, careers, coach_names):
    """One id per manager. API-Football sometimes holds a manager twice (Klopp: one id on his
    line-ups, another for the jobs it lists), which would split his career in two. Two ids are
    the same manager when their names match (_person) and both turn up at the same club, by a
    line-up, a listed job or a current job. The id kept is the one in a current job, else the one
    on the most line-ups, else the lowest. Returns (coaches, lineups, careers, coach_names) with
    every id replaced by the kept one."""
    names = {c: n for c, n in coach_names.items() if c}
    for coach, name, _ in coaches.values():
        if coach is not None and name:
            names[coach] = name
    teams, on_lineups = defaultdict(set), defaultdict(int)
    for team, _, coach in lineups:
        teams[coach].add(team)
        on_lineups[coach] += 1
    for coach, team, *_ in careers:
        teams[coach].add(team)
    for team, (coach, _, _) in coaches.items():
        teams[coach].add(team)
    in_job = {c for c, _, _ in coaches.values()}
    by_person = defaultdict(list)
    for coach, name in names.items():
        if _person(name):
            by_person[_person(name)].append(coach)
    alias = {}
    for ids in by_person.values():
        if len(ids) < 2:
            continue
        groups = []                     # ids joined by a shared club, transitively
        for c in sorted(i for i in ids if i):
            joined = [g for g in groups if any(teams[c] & teams[o] for o in g)]
            merged = {c}.union(*joined) if joined else {c}
            groups = [g for g in groups if g not in joined] + [merged]
        for g in groups:
            if len(g) > 1:
                keep = min(g, key=lambda c: (c not in in_job, -on_lineups[c], c))
                alias.update({c: keep for c in g if c != keep})
    if not alias:
        return coaches, lineups, careers, coach_names
    log.info("Managers: %d coach ids merged into the same manager's other id", len(alias))
    a = lambda c: alias.get(c, c)
    coaches = {t: (a(c), n, s) for t, (c, n, s) in coaches.items()}
    lineups = [(t, k, a(c)) for t, k, c in lineups]
    careers = [(a(c), *rest) for c, *rest in careers]
    merged_names = {}
    for c, n in coach_names.items():
        merged_names.setdefault(a(c), n)
    return coaches, lineups, careers, merged_names


def _record(spell):
    """(won, drawn, lost) over a spell's rows, from the club's side."""
    w = d = l = 0
    for _, _, _, home, hg, ag, _ in spell:
        if hg is None or ag is None:
            continue
        gf, ga = (hg, ag) if home else (ag, hg)
        w, d, l = w + (gf > ga), d + (gf == ga), l + (gf < ga)
    return w, d, l


def _lift_share(level):
    """How much of a spell's move counts at a club of this average strength: all of it
    MANAGER_ROOM or more below MANAGER_TOP_LEVEL, none at the top. Strong clubs drift down and weak
    ones up (regression to the mean), so holding City near the top is worth more than its fall
    says, and lifting a League Two club counts in full."""
    return min(1.0, max(0.0, (MANAGER_TOP_LEVEL - level) / MANAGER_ROOM))


def manager_careers(by_team, kicks, coaches, league_ids, now, lineups, careers, team_names, national=frozenset()):
    """{coach: (rating, level, rated matches, spells)} for every manager the data names (each
    club's current one, and every one on a line-up or in a listed career), his whole career as
    far as the data shows it. See MANAGER_FIELDS for a spell's shape. National teams (national)
    have no burn-in: their ratings go back long before the matches given.

    Who ran each rated match of a club: its current manager from the day he took over; before
    that, the manager its line-up names; else the manager named on the line-ups either side, if
    the same (line-ups are what happened: the API also lists assistants, and some managers twice
    under two ids); else the API's career listing that covers the date (the latest start, if
    several, and a job it lists with no end stops when that coach's next job starts, as the API
    leaves old managers listed). A spell is a run of one manager's matches at one club; up to
    MANAGER_GAP matches under someone else between two of his runs (a touchline ban, a caretaker
    while he was ill) count as his.

    A spell is rated from its matches after the club's first MANAGER_BURN_IN (its rating still
    settling), if at least MANAGER_MIN_MATCHES remain: level, the club's average strength over
    them; lift (Career +/-), its move across them (each end MANAGER_SMOOTH matches, as
    _strength_move) less what the other clubs in its league that started at its level moved over
    the same dates (_expected_drift); score, level + MANAGER_LIFT_WEIGHT x (the move less the
    league's average move) x _lift_share(level): a move counts in full at a club with room to
    rise, and less the nearer the club is to the top, where it can only hold or fall. A club's
    level is the main thing: a good job at a top club beats a good job at a small one. The rating
    is the scores' average, each spell weighted by its rated matches and halved for every
    MANAGER_HALF_LIFE years since it ended. A rating above the average manager's is then pulled
    towards it as if MANAGER_PULL rated matches of his were added (a national match counting
    MANAGER_NATION_WEIGHT): one good season shouldn't top the list. One below it is left alone, as
    pulling it up would reward a short bad career. The average is every rated manager's, weighted
    by his rated matches. Jobs the API lists that match no rated spell are listed with no figures."""
    current = {c: (t, s) for t, (c, _, s) in coaches.items() if c is not None and s is not None}
    named = {}
    for team, kickoff, coach in lineups:
        named[(team, kickoff)] = coach
    far = date(9999, 12, 31)
    jobs = defaultdict(list)            # coach -> [(start, end, team, club name)], by start
    for coach, team, start, end, club_name in careers:
        if coach is not None and start is not None:
            jobs[coach].append((start, end, team, club_name))
    listed = defaultdict(list)          # team -> [(start, end, coach)], open ends closed
    for coach, js in jobs.items():
        js.sort(key=lambda j: j[0])
        for n, (start, end, team, _) in enumerate(js):
            nxt = next((s for s, _, t, _ in js[n + 1:] if t != team and s > start), None)
            stop = end or (nxt - timedelta(days=1) if nxt else far)
            listed[team].append((start, stop, coach))
    in_charge = {t: (c, s) for c, (t, s) in current.items()}

    spells = defaultdict(list)          # coach -> [(team, i, j)] rows i..j of the club, inclusive
    for team, rows in by_team.items():
        seq = [named.get((team, k)) for k in kicks[team]]
        prev, nxt, p = [None] * len(seq), [None] * len(seq), None
        for i, s in enumerate(seq):
            p = s or p
            prev[i] = p
        p = None
        for i in range(len(seq) - 1, -1, -1):
            p = seq[i] or p
            nxt[i] = p
        boss = in_charge.get(team)
        who = []
        for i, k in enumerate(kicks[team]):
            day = k.date()
            if boss and day >= boss[1]:
                w = boss[0]
            elif seq[i] is not None:
                w = seq[i]
            elif prev[i] is not None and prev[i] == nxt[i]:
                w = prev[i]               # between two of his line-ups: the line-ups beat any listing
            else:
                cover = [(s, c) for s, e, c in listed.get(team, ()) if s <= day <= e]
                w = max(cover)[1] if cover else None
            who.append(w)
        runs = []                       # [coach, first, last]
        for i, w in enumerate(who):
            if runs and runs[-1][0] == w:
                runs[-1][2] = i
            else:
                runs.append([w, i, i])
        for n in range(1, len(runs) - 1):  # a caretaker or a touchline ban between two of his runs
            a, b, c = runs[n - 1], runs[n], runs[n + 1]
            if a[0] is not None and a[0] == c[0] and b[2] - b[1] < MANAGER_GAP:
                for i in range(b[1], b[2] + 1):
                    who[i] = a[0]
                b[0] = a[0]
        i = 0
        while i < len(who):
            j = i
            while j + 1 < len(who) and who[j + 1] == who[i]:
                j += 1
            if who[i] is not None:
                spells[who[i]].append((team, i, j))
            i = j + 1

    # the league each club played in, by match, for the league drift of a past spell
    def league_of(team, i, j):
        counts = defaultdict(int)
        for r in by_team[team][i:j + 1]:
            if r[6] in league_ids:
                counts[r[6]] += 1
        return max(counts, key=lambda l: (counts[l], l)) if counts else None

    played = defaultdict(set)           # league -> clubs with a match in it
    for team, rows in by_team.items():
        for r in rows:
            if r[6] in league_ids:
                played[r[6]].add(team)

    def peer_drift(team, league, t0, t1, level):
        moves = []
        for peer in played.get(league, ()):
            if peer == team:
                continue
            i0, i1 = bisect_left(kicks[peer], t0), bisect_left(kicks[peer], t1 + timedelta(seconds=1))
            if i0 < MANAGER_BURN_IN or i1 <= i0:
                continue
            prow = by_team[peer]
            if not any(r[6] == league for r in prow[i0:i1]):
                continue
            before = [r[2] for r in prow[i0 - MANAGER_SMOOTH:i0]]
            after = [r[2] for r in prow[max(i0, i1 - MANAGER_SMOOTH):i1]]
            start = sum(before) / len(before)
            moves.append((start, sum(after) / len(after) - start))
        if len(moves) < MANAGER_MIN_PEERS:
            return 0.0, 0.0
        # (the league's average move, for the score, as the owner tuned the rating on it;
        # the move expected at this club's level, for the +/- shown)
        return sum(m for _, m in moves) / len(moves), _expected_drift(moves, level)

    out, seen = {}, {}
    for coach in set(spells) | set(jobs):
        listing, total, weight, lv, rated, evidence = [], 0.0, 0.0, 0.0, 0, 0
        for team, i, j in spells.get(coach, ()):
            rows = by_team[team]
            a = max(i, 0 if team in national else MANAGER_BURN_IN)
            frm, to = rows[i][0].date().isoformat(), rows[j][0].date().isoformat()
            if j == len(rows) - 1 and current.get(coach, (None,))[0] == team:
                to = None
            name = team_names.get(team)
            short = j - a + 1 < MANAGER_MIN_MATCHES
            if short:
                a = i                             # a short spell: its +/- over every match, burn-in or not
            level = sum(r[2] for r in rows[a:j + 1]) / (j - a + 1)
            before = [r[2] for r in rows[max(0, a - MANAGER_SMOOTH):a]] or [rows[a][1]]
            after = [r[2] for r in rows[max(a, j + 1 - MANAGER_SMOOTH):j + 1]]
            move = sum(after) / len(after) - sum(before) / len(before)
            league = league_of(team, a, j)
            mean_drift, matched_drift = (peer_drift(team, league, rows[a][0], rows[j][0], sum(before) / len(before))
                                         if league is not None else (0.0, 0.0))
            lift = move - matched_drift           # the Career +/- shown: against clubs that started where his did
            if short:                             # shown, but too short to count towards his rating
                listing.append([team, name, frm, to, j - i + 1, None, round(lift, 1), None])
                continue
            score = level + MANAGER_LIFT_WEIGHT * (move - mean_drift) * _lift_share(level)
            n = j - a + 1
            years = max(0.0, (now - rows[j][0]).days / 365.25)
            w = n * 0.5 ** (years / MANAGER_HALF_LIFE)
            total, weight, lv, rated = total + w * score, weight + w, lv + w * level, rated + n
            evidence += n * (MANAGER_NATION_WEIGHT if team in national else 1)
            listing.append([team, name, frm, to, j - i + 1, round(level, 1), round(lift, 1), round(score, 1)])
        # a job the API lists: dates a spell from the day it began (before our data, often), or,
        # matching no spell (a club we don't rate, or before 2020), is listed with no figures
        for start, end, team, club_name in jobs.get(coach, ()):
            stop = end or far
            hit = [s for s in listing if s[0] == team and date.fromisoformat(s[2]) <= stop
                   and (s[3] is None or date.fromisoformat(s[3]) >= start)]
            if hit:
                first = min(hit, key=lambda s: s[2])
                first[2] = min(first[2], start.isoformat())
            elif not (team == current.get(coach, (None,))[0] and end is None):
                listing.append([team, club_name or team_names.get(team), start.isoformat(),
                                end.isoformat() if end else None, None, None, None, None])
        listing.sort(key=lambda s: (s[3] or "9999", s[2]), reverse=True)
        if weight:
            out[coach] = (total / weight, round(lv / weight, 1), rated, listing)
            seen[coach] = evidence
        else:
            out[coach] = (None, None, 0, listing)
    rated_total = sum(out[c][2] for c in seen)
    average = sum(out[c][0] * out[c][2] for c in seen) / rated_total if rated_total else 0.0
    for coach, evidence in seen.items():
        raw, level, rated, listing = out[coach]
        if raw > average:
            raw = (raw * evidence + average * MANAGER_PULL) / (evidence + MANAGER_PULL)
        out[coach] = (round(raw, 1), level, rated, listing)
    return out


def national_manager_rows(matches, history, api_ids, lineups, rank_rows, now):
    """National teams as manager_table reads clubs: (rank rows, line-ups, the shift).

    matches, history: nations.load() and nations.replay(matches), the Nations tab's own ratings.
    api_ids: {dataset name: API-Football team id}, the national teams we have fixtures for.
    lineups: (team, kickoff, coach) from national_fixture_formations.

    A national rating is on the same 100-points-a-goal scale as a club's but from another
    starting point, so each is moved by one shift: the average of the top MANAGER_TOP clubs'
    current strength (clubs that played in the last year) less that of the top MANAGER_TOP
    national teams (on api_ids). The best nations then sit level with the best clubs. Matches
    from MANAGER_NATION_FROM; each kickoff is the day (the results dataset has no times), and a
    line-up's day is matched to its team's match within a day either side."""
    year_ago = now - timedelta(days=365)
    latest = {}
    for r in rank_rows:
        if r[3] >= year_ago and (r[1] not in latest or r[3] > latest[r[1]][0]):
            latest[r[1]] = (r[3], r[7])
    nation_now = sorted((h[-1] for n, h in history.items() if n in api_ids), reverse=True)[:MANAGER_TOP]
    club_now = sorted((v for _, v in latest.values()), reverse=True)[:MANAGER_TOP]
    if not nation_now or not club_now:
        return [], [], None
    shift = sum(club_now) / len(club_now) - sum(nation_now) / len(nation_now)
    from ..models import nations
    idx, rows, days = defaultdict(int), [], defaultdict(set)
    frm = MANAGER_NATION_FROM.isoformat()
    for m in matches:
        if nations.tier(m.tournament) is None:
            continue
        for side, home, gf, ga in ((m.home, True, m.home_goals, m.away_goals), (m.away, False, m.away_goals, m.home_goals)):
            idx[side] += 1
            team = api_ids.get(side)
            if team is None or m.day < frm:
                continue
            before, after = history[side][idx[side] - 1] + shift, history[side][idx[side]] + shift
            day = date.fromisoformat(m.day)
            kick = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
            days[team].add(day)
            # (fixture, team, match no, kickoff, is_home, opp, before, after, lt, home goals, away goals, league)
            rows.append((None, team, idx[side], kick, True, None, before, after, None, gf, ga, None,
                         None, None, None, None, None))
    out_lineups = []
    for team, kickoff, coach in lineups:
        d = kickoff.date()
        hit = next((x for x in (d, d - timedelta(days=1), d + timedelta(days=1)) if x in days.get(team, ())), None)
        if hit:
            out_lineups.append((team, datetime(hit.year, hit.month, hit.day, tzinfo=timezone.utc), coach))
    return rows, out_lineups, shift


def _national_inputs(conn, rank_rows, now, hidden):
    """(rows, line-ups, {coach: name}, {team: name}): national_manager_rows from the database and
    the Nations tab's ratings, the national line-ups' manager names and the rated national teams'
    names. Empty when the results can't be had: managers then go without their national spells."""
    from ..models import nations
    if not conn.execute("select to_regclass('public.national_fixtures')").fetchone()[0]:
        return [], [], {}, {}
    try:
        matches = nations.load(conn)
    except Exception:
        log.warning("Managers: no international results, so no national spells", exc_info=True)
        conn.rollback()
        return [], [], {}, {}
    history = nations.replay(matches)
    api_ids, lineups, names, team_names = {}, [], {}, {}
    for team, name in conn.execute("""select home_team_id, home_name from national_fixtures
                                      union select away_team_id, away_name from national_fixtures"""):
        api_ids[nations.api_name(name)] = team
        team_names[team] = name
    for team, kickoff, coach, coach_name in conn.execute(
            """select ff.team_id, f.kickoff, ff.coach_id, ff.coach_name from national_fixture_formations ff
               join national_fixtures f using (fixture_id) where ff.coach_id is not null and f.kickoff is not null"""):
        if coach in hidden:
            continue
        lineups.append((team, kickoff, coach))
        if coach_name:
            names[coach] = coach_name
    rows, lineups, shift = national_manager_rows(matches, history, api_ids, lineups, rank_rows, now)
    log.info("Managers: %d national teams, nation ratings moved %s to the club scale",
             len({r[1] for r in rows}), None if shift is None else round(shift))
    rated = {r[1] for r in rows}
    return rows, lineups, names, {t: n for t, n in team_names.items() if t in rated}


def export_managers(conn, out_dir, rank_rows, now):
    """.export/managers.json (manager_table), from the club ratings the club pages already read,
    the line-ups' managers and four small tables. Not critical: if it fails, the last published file is kept."""
    from ..privacy import suppression
    try:
        hidden = suppression.load()["coaches"]
        coaches = {t: (c, n, s) for t, c, n, s in conn.execute(
            "select team_id, coach_id, name, since from team_coaches where coach_id is not null")
            if c not in hidden}
        league_ids = {lid for (lid,) in conn.execute("select league_id from leagues where type = 'League'")}
        lineups = [(t, k, c) for t, k, c in conn.execute(
            """select ff.team_id, f.kickoff, ff.coach_id from fixture_formations ff join fixtures f using (fixture_id)
               where ff.coach_id is not null""") if c not in hidden]
        careers, coach_names = [], {}
        if conn.execute("select to_regclass('public.coach_careers')").fetchone()[0]:   # (until its migration is applied)
            for c, t, s, e, n, cn in conn.execute(
                    "select coach_id, team_id, start, \"end\", team_name, coach_name from coach_careers"):
                if c not in hidden:
                    careers.append((c, t, s, e, n))
                    if cn:
                        coach_names[c] = cn
        team_names = dict(conn.execute("select team_id, name from teams"))
        nat_rows, nat_lineups, nat_names, nat_teams = _national_inputs(conn, rank_rows, now, hidden)
        coach_names = {**nat_names, **coach_names}
        team_names.update(nat_teams)
        national = set(nat_teams)
        rows = manager_table(list(rank_rows) + nat_rows, coaches, league_ids, now, lineups + nat_lineups, careers,
                             team_names, national, coach_names)
        # his nationality, by id, else by name (a manager held under two ids keeps one of them)
        nats, by_name = {}, {}
        if conn.execute("select to_regclass('public.coach_nationalities')").fetchone()[0]:   # (until its migration is applied)
            nats = dict(conn.execute("select coach_id, nationality from coach_nationalities"))
            names = {**coach_names, **{c: n for c, n, _ in coaches.values()}}
            by_name = {names[c]: n for c, n in nats.items() if names.get(c)}
        nation = MANAGER_FIELDS.index("nation")
        for r in rows:
            r[nation] = nats.get(r[0]) or by_name.get(r[1])
        # each listed team's kit, [shirt, number] (_kit_colors), for its chip on the page
        spells = MANAGER_FIELDS.index("spells")
        teams = {r[2] for r in rows} | {s[0] for r in rows for s in r[spells]}
        kits = team_kits(conn, teams)
        payload = {"generated_at": now.isoformat(), "min_matches": MANAGER_MIN_MATCHES,
                   "fields": MANAGER_FIELDS, "managers": rows, "kits": kits}
        (Path(out_dir) / "managers.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        log.info("Exported %d managers", len(rows))
    except Exception:
        log.exception("Managers export failed; keeping the last published managers.json")
        conn.rollback()
        old, new = OUT_DIR / "managers.json", Path(out_dir) / "managers.json"
        if old.exists() and old.resolve() != new.resolve():
            shutil.copy2(old, new)

XG_RECENT = 5   # league games behind the tables' xG and xG conceded per 90
FREE_DAYS = 7                # how far ahead the model's chances are free (the owner's line, 2026-10-04)
NEXT_ROUND_DAYS = 4          # a league with nothing within FREE_DAYS: its next round (a Friday to Monday)
                             # from its next kick-off is free too (owner, 2026-11-25; site_matches the same)
LEAGUE_FIXTURE_FIELDS = ["id", "kickoff", "round", "home", "away", "status", "hg", "ag", "pen_h", "pen_a",
                         "home_xg", "away_xg", "p_home", "p_draw", "p_away"]


def cut_league_fixtures(fixtures, now):
    """A league's fixtures (LEAGUE_FIXTURE_FIELDS rows) as its free file carries them: no
    projected goals, and the chances only for kick-offs within FREE_DAYS of now, or, when the
    league has nothing that soon (an international break), within NEXT_ROUND_DAYS of its next
    kick-off: its next round."""
    at = LEAGUE_FIXTURE_FIELDS.index
    goals, chances = (at("home_xg"), at("away_xg")), (at("p_home"), at("p_draw"), at("p_away"))
    limit = (now + timedelta(days=FREE_DAYS)).isoformat()
    upcoming = [f[at("kickoff")] for f in fixtures if f[at("kickoff")] > now.isoformat()]
    if upcoming and min(upcoming) > limit:
        limit = (datetime.fromisoformat(min(upcoming)) + timedelta(days=NEXT_ROUND_DAYS)).isoformat()
    out = []
    for f in fixtures:
        hide = set(goals) | (set(chances) if f[at("kickoff")] > limit else set())
        out.append([None if i in hide else v for i, v in enumerate(f)])
    return out


def headline_projection(table, fixtures):
    """A league's projected final table as its free file carries it: [[group, place, club,
    matches left, points]], each club's points so far plus the points the model expects from its
    remaining fixtures (3 x its chance of winning + its chance of a draw), level clubs by goal
    difference so far plus projected goals. The full version (wins, draws, losses, and each
    club's chance of finishing in every place) is played out by the page from the paid file.
    table: tables.FIELDS rows; fixtures: LEAGUE_FIXTURE_FIELDS rows, whole."""
    at = LEAGUE_FIXTURE_FIELDS.index
    extra = defaultdict(lambda: [0, 0.0, 0.0])            # club: matches left, expected points, expected goal difference
    for f in fixtures:
        ph, pd, pa, hx, ax = (f[at(k)] for k in ("p_home", "p_draw", "p_away", "home_xg", "away_xg"))
        if ph is None or pd is None or pa is None or hx is None or ax is None:
            continue
        for team, win, diff in ((f[at("home")], ph, hx - ax), (f[at("away")], pa, ax - hx)):
            e = extra[team]
            e[0] += 1
            e[1] += 3 * win + pd
            e[2] += diff
    if not extra:
        return []
    groups = defaultdict(list)
    for row in table:
        r = dict(zip(league_tables.FIELDS, row))
        left, pts, gd = extra.get(r["team"], (0, 0.0, 0.0))
        groups[r["group"]].append((-(r["points"] + pts), -(r["gd"] + gd), r["rank"], r["team"], left))
    return [[group, i + 1, team, left, round(-pts)]
            for group, rows in groups.items() for i, (pts, _, _, team, left) in enumerate(sorted(rows))]


def export_leagues(conn, out_dir=OUT_DIR):
    """One file per competition for its league page: .export/leagues/<league_id>.json.

    The current season's table (every group, worked out from the results: tables.py) and all its fixtures, the
    upcoming ones with the model's projected goals and home / draw / away chances (for the page's
    projected table), and each club's recent xG for and against (for the table): the site's
    estimate from shots (XG_FROM_SHOTS), not API-Football's xG. Loaded only when
    the page opens.
    """
    seasons = {lid: (season, start) for lid, season, start in conn.execute(
        """select distinct on (league_id) league_id, season, start_date from league_seasons
           where is_current order by league_id, season desc""")}
    # API-Football's standings give the groups and what each place leads to; the figures and
    # the order are worked out from the results (tables.py)
    standing, feed = defaultdict(list), defaultdict(list)
    for (lid, group, team, rank, pts, desc, pl, w, d, l, gf, ga) in conn.execute(
            """select league_id, group_name, team_id, rank, points, description,
                      played, win, draw, lose, goals_for, goals_against
               from standings where (league_id, season) in (select league_id, max(season) from league_seasons
                                                             where is_current group by league_id)
               order by league_id, group_name, rank"""):
        standing[lid].append((group, team, rank, desc))
        feed[lid].append((group, team, pl, w, d, l, gf, ga, pts))
    results = defaultdict(list)
    for lid, kickoff, rnd, home, away, hg, ag in conn.execute(
            """select f.league_id, f.kickoff, f.round, f.home_team_id, f.away_team_id,
                      coalesce(f.ft_home, f.home_goals), coalesce(f.ft_away, f.away_goals)
               from fixtures f
               where f.status_short = any(%s) and f.home_goals is not null and f.away_goals is not null
                 and (f.league_id, f.season) in (select league_id, max(season) from league_seasons
                                                 where is_current group by league_id)""",
            [list(config.FINISHED_STATUSES)]):
        results[lid].append((kickoff, rnd, home, away, hg, ag))
    cups = {lid for lid, in conn.execute("select league_id from leagues where type <> 'League'")}
    names = dict(conn.execute("select team_id, name from teams"))
    tables = {}
    for lid, rows in standing.items():
        season = seasons[lid][0] if lid in seasons else None
        tables[lid] = league_tables.league_table(rows, results[lid], league_tables.adjustments(lid, season), names,
                                                 league_tables.ORDER.get(lid), lid in cups)
        differ = league_tables.differences(tables[lid], feed[lid])
        if differ:
            log.warning("League %s: the table from results differs from API-Football's for %d club(s), e.g. %s "
                        "(a deduction or an annulled club goes in table_adjustments.json)", lid, len(differ), differ[0])
    fixtures = defaultdict(list)
    for fid, lid, kickoff, rnd, home, away, status, hg, ag, ph, pa_, xh, xa, p1, px, p2 in conn.execute(
            """select f.fixture_id, f.league_id, f.kickoff, f.round, f.home_team_id, f.away_team_id, f.status_short,
                      f.home_goals, f.away_goals, f.pen_home, f.pen_away,
                      p.home_xg::float8, p.away_xg::float8, p.p_home::float8, p.p_draw::float8, p.p_away::float8
               from fixtures f
               left join fixture_predictions p on p.fixture_id = f.fixture_id and f.status_short = any(%s)
               where (f.league_id, f.season) in (select league_id, max(season) from league_seasons
                                                 where is_current group by league_id)
               order by f.kickoff, f.fixture_id""", [list(UPCOMING_STATUSES)]):
        fixtures[lid].append([fid, kickoff.isoformat(), rnd, home, away, status, hg, ag, ph, pa_,
                              _r(xh), _r(xa), _r(p1, 3), _r(px, 3), _r(p2, 3)])
    # each club's estimated xG and xG conceded per 90 over its last XG_RECENT league games with
    # shot counts for both sides (a match that went to extra time counts as 120 minutes)
    xg_sql = ("greatest(0, %s::float8 * {0}.shots_inside_box + %s::float8 * {0}.shots_outside_box + %s::float8 * {0}.shots_on_goal"
              " + %s::float8 * coalesce({0}.blocked_shots, 0) + %s::float8)")
    counted = "{0}.shots_inside_box is not null and {0}.shots_outside_box is not null and {0}.shots_on_goal is not null"
    recent_xg = defaultdict(dict)
    for lid, team, xg, xga, n in conn.execute(
            f"""with games as (
                 select f.league_id, s.team_id, f.kickoff,
                        {xg_sql.format('s')} * 90 / case when f.status_short in ('AET', 'PEN') then 120 else 90 end as xg,
                        {xg_sql.format('o')} * 90 / case when f.status_short in ('AET', 'PEN') then 120 else 90 end as xga
                 from fixtures f
                 join fixture_team_stats s on s.fixture_id = f.fixture_id
                 join fixture_team_stats o on o.fixture_id = f.fixture_id and o.team_id <> s.team_id
                 where f.status_short = any(%s) and {counted.format('s')} and {counted.format('o')}
                   and (f.league_id, f.season) in (select league_id, max(season) from league_seasons
                                                   where is_current group by league_id)),
               ranked as (select *, row_number() over (partition by league_id, team_id order by kickoff desc) as n
                          from games)
               select league_id, team_id, avg(xg)::float8, avg(xga)::float8, count(*)
               from ranked where n <= %s group by 1, 2""",
            [*XG_FROM_SHOTS, *XG_FROM_SHOTS, list(config.FINISHED_STATUSES), XG_RECENT]):
        recent_xg[lid][team] = [_r(xg), _r(xga), n]
    league_dir = out_dir / "leagues"
    league_dir.mkdir(parents=True, exist_ok=True)
    for old in league_dir.glob("*.json"):
        if int(old.stem) not in seasons:
            old.unlink()
    paid = _paid_rows(conn, "site_league")
    now = datetime.now(timezone.utc)
    paid_dir = out_dir / f"{PAID_PREFIX}leagues"
    if paid:
        paid_dir.mkdir(parents=True, exist_ok=True)
    for old in paid_dir.glob("*.json") if paid_dir.is_dir() else ():
        if not paid or int(old.stem) not in seasons:
            old.unlink()
    for lid, (season, start) in seasons.items():
        table = tables.get(lid, [])
        teams = {r[2] for r in table} | {t for f in fixtures[lid] for t in (f[3], f[4])}
        payload = {"id": lid, "season": season, "start": start.isoformat() if start else None,
                   "table_fields": league_tables.FIELDS,
                   "table": table,
                   "fixture_fields": LEAGUE_FIXTURE_FIELDS,
                   "fixtures": fixtures[lid],
                   "recent_xg_fields": ["xg90", "xga90", "games"],
                   "recent_xg": recent_xg[lid],
                   "teams": {t: names.get(t) for t in teams}}
        if paid:
            # the whole file is the paid row; the one anyone can ask for is cut down
            (paid_dir / f"{lid}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            payload = {**payload, "fixtures": cut_league_fixtures(fixtures[lid], now), "cut": True,
                       "projected_fields": ["group", "place", "team", "left", "points"],
                       "projected": headline_projection(table, fixtures[lid])}
        (league_dir / f"{lid}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    log.info("Exported %d league pages%s", len(seasons), " (cut down, with a paid row each)" if paid else "")
