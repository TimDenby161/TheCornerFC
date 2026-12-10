"""The figures for the Instagram and X posts (owner's decision 2026-12-10: the posts may show what
is behind the paywall, and the fantasy points without FPL's name, logo or prices). The posts are
made by a scheduled cloud run that reads the site signed out, so what it can't see there is left
here for it in one private row, social_docs, which it reads with a secret word (social_doc(), db/
migrations/20261210_social_docs.sql). Never a file in .export and never site.docs.

The document:
  players   [name, club, age, nationality]: every player in any list below, once
  lists     {spec: [[player's place in players, figure], ...]}, ten each, best first. A spec is
            the parts that make the list, joined by "+" in this order: a position (ST), an age
            (u21, u18, o35), a projected season (2031 for 2031/32), a league (lg39). "" is the
            world's top ten. A projected season's lists are the world's only (no league), to keep
            the row small. A list with fewer than ten players isn't there.
  matches   {fixture: {...}}: each upcoming match of SOCIAL_LEAGUES and SOCIAL_CUPS in the next
            MATCH_DAYS days, with the model's chances, likely score and both predicted XIs
  fantasy   the next Premier League rounds' expected points, top tens by position: no prices
"""
import html
import logging
import math
from datetime import datetime, timedelta, timezone

from .site_files import store_social_doc

log = logging.getLogger("thecornerfc.publish.export")

SOCIAL_LEAGUES = (39, 40, 41, 42, 140, 135, 78, 61, 179)   # PL, Championship, L1, L2, LaLiga, Serie A, Bundesliga, Ligue 1, Scottish Prem
SOCIAL_CUPS = (2, 3, 848, 45, 48)                          # UCL, UEL, UECL, FA Cup, EFL Cup
POSITIONS = ("GK", "CB", "RB", "LB", "DM", "CM", "AM", "RW", "LW", "ST")
# under 21 = 20 or younger; under 18 = 17 or younger; over 35 = 35 or older
AGES = {"u21": (None, 20), "u18": (None, 17), "o35": (35, None)}
TOP, MATCH_DAYS, FANTASY_ROUNDS = 10, 8, 5
UPCOMING = ("NS", "TBD")
FANTASY_POSITIONS = {"G": "GK", "D": "DEF", "M": "MID", "F": "FWD"}
XI_ORDER = ["GK", "RB", "RWB", "CB", "LB", "LWB", "DM", "CM", "RM", "LM", "AM", "RW", "LW", "ST"]


def _whole(x):
    return None if x is None else math.floor(x + 0.5)


def player_lists(rows, future_seasons, groups, teams):
    """{"players", "lists"} from site_player_rows' rows (the export's order). groups: role ->
    position group (models.positions.GROUPS). A list is sorted as the Players page sorts it: by
    the projected season when one is asked for, else by the rank as the position when one is,
    else by Ability; ties keep the export's order."""
    def figure(r, pos, season):
        if season is not None:
            i = future_seasons.index(season)
            return r["future"][i] if r["future"] and i < len(r["future"]) else None
        if pos is not None:
            return (r["pos_ranks"] or {}).get(groups.get(pos)) if pos in (r["plays"] or ()) else None
        return r["seasons"][0] if r["seasons"] else None

    def fits(r, age, league):
        if league is not None and r["league_id"] != league:
            return False
        if age is not None:
            lo, hi = AGES[age]
            if r["age"] is None or (lo is not None and r["age"] < lo) or (hi is not None and r["age"] > hi):
                return False
        return True

    players, place, lists = [], {}, {}
    for pos in (None, *POSITIONS):
        for season in (None, *future_seasons):
            ranked = sorted(((v, r["ord"], r) for r in rows if (v := figure(r, pos, season)) is not None),
                            key=lambda x: (-x[0], x[1]))
            for age in (None, *AGES):
                for league in (None, *(SOCIAL_LEAGUES if season is None else ())):
                    top = []
                    for v, _, r in ranked:
                        if fits(r, age, league):
                            top.append((r, v))
                            if len(top) == TOP:
                                break
                    if len(top) < TOP:
                        continue
                    spec = "+".join(str(x) for x in (pos, age, season, f"lg{league}" if league else None) if x)
                    out = []
                    for r, v in top:
                        pid = r["player_id"]
                        if pid not in place:
                            place[pid] = len(players)
                            players.append([html.unescape(r["data"][1] or ""), teams.get(r["team_id"]) if r["team_id"] else None,
                                            r["age"], r["nationality"]])
                        out.append([place[pid], _whole(v)])
                    lists[spec] = out
    return {"players": players, "lists": lists}


def match_previews(conn, matches, fields, teams, competitions, now):
    """{fixture: {...}} for each upcoming match of SOCIAL_LEAGUES and SOCIAL_CUPS within MATCH_DAYS
    days: from the export's match rows (fields: their order) and predicted_lineups."""
    at = {f: i for i, f in enumerate(fields)}
    until = now + timedelta(days=MATCH_DAYS)
    keep = {}
    for m in matches:
        if m[at["intl"]] or m[at["league"]] not in (*SOCIAL_LEAGUES, *SOCIAL_CUPS) or m[at["status"]] not in UPCOMING:
            continue
        kickoff = datetime.fromisoformat(m[at["kickoff"]])
        if not now <= kickoff <= until:
            continue
        keep[m[at["id"]]] = {
            "kickoff": m[at["kickoff"]], "league": m[at["league"]],
            "competition": (competitions.get(m[at["league"]]) or {}).get("name"),
            "home": teams.get(m[at["home"]]), "away": teams.get(m[at["away"]]),
            "home_id": m[at["home"]], "away_id": m[at["away"]],
            "p": [m[at["p_home"]], m[at["p_draw"]], m[at["p_away"]]],
            "xg": [m[at["home_xg"]], m[at["away_xg"]]], "likely": m[at["likely"]],
            "home_xi": [], "away_xi": [],
        }
    if keep:
        rows = conn.execute(
            """select pl.fixture_id, pl.team_id, p.name, pl.position, pl.player_rank
               from predicted_lineups pl join players p using (player_id)
               where pl.fixture_id = any(%s)""", [list(keep)]).fetchall()
        order = {p: i for i, p in enumerate(XI_ORDER)}
        for fid, team, name, position, rank in sorted(
                rows, key=lambda x: (x[0], x[1], order.get(x[3], 99), -(x[4] or 0), x[2] or "")):
            m = keep[fid]
            side = "home_xi" if team == m["home_id"] else "away_xi" if team == m["away_id"] else None
            if side:
                m[side].append([html.unescape(name or ""), position, _whole(None if rank is None else float(rank))])
    return {str(f): m for f, m in keep.items()}


def fantasy_lists(payload):
    """The next Premier League round's and the next FANTASY_ROUNDS rounds' top tens by expected
    points, overall and by position, from fpl_predictions (site_fantasy.fantasy_prediction_payload).
    Name, club and position only: no price, and nothing that says FPL."""
    if not payload or not payload.get("players"):
        return None
    f = {name: i for i, name in enumerate(payload["fields"])}
    c = {name: i for i, name in enumerate(payload["cell_fields"])}
    teams = payload.get("teams") or {}
    entries = []
    for p, cells in zip(payload["players"], payload["cells"]):
        pos = FANTASY_POSITIONS.get(p[f["fpl_position"]] or p[f["position"]])
        club = (teams.get(str(p[f["team"]])) or [None])[0]
        next_one = sum(x[c["xp"]] or 0 for x in cells if x[c["gw"]] == 0)
        next_five = sum(x[c["xp"]] or 0 for x in cells if x[c["gw"]] < FANTASY_ROUNDS)
        entries.append((html.unescape(p[f["name"]] or ""), club, pos, next_one, next_five))
    out = {"rounds": [g["id"] for g in payload["gameweeks"][:FANTASY_ROUNDS]], "lists": {}}
    for key, at in (("next", 3), ("next5", 4)):
        for pos in (None, *FANTASY_POSITIONS.values()):
            top = sorted((e for e in entries if pos is None or e[2] == pos), key=lambda e: -e[at])[:TOP]
            if len(top) == TOP:
                out["lists"][key + (f"+{pos}" if pos else "")] = [[e[0], e[1], e[2], round(e[at], 1)] for e in top]
    return out


def export_social(conn, *, player_rows, future_seasons, groups, teams, matches, match_fields,
                  competitions, fantasy=None, now=None):
    """Build the document and store it (store_social_doc). Not critical: a failure skips it."""
    now = now or datetime.now(timezone.utc)
    try:
        doc = {"generated_at": now.isoformat(),
               **player_lists(player_rows or [], list(future_seasons or []), groups, teams),
               "matches": match_previews(conn, matches, match_fields, teams, competitions, now),
               "fantasy": fantasy_lists(fantasy)}
        store_social_doc(conn, doc)
        log.info("Social doc: %d lists, %d matches", len(doc["lists"]), len(doc["matches"]))
    except Exception:
        conn.rollback()
        log.exception("Social doc skipped")
