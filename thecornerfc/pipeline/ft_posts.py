"""Full-time posts on X: a big club's result the moment it is final, with the chance the site gave
before kick-off (owner's decision 2026-12-08, after reading what gets views on the big football
stats accounts: bare results at full time, top clubs only, little text).

    python -m thecornerfc ft-posts            # post what is due now
    python -m thecornerfc ft-posts --dry-run  # say what would be posted, post nothing

Runs at the end of each production match-day run (.github/workflows/matchday.yml, every 30 minutes
while matches are on). It reads the site's own match rows (site.matches), so the chance in a post is
the one the site showed, rounded the same way (Cards.ShownProbs). Only predictions made before
kick-off (source 'live'). Posts go out at once through Buffer's free plan (BUFFER_API_KEY), text
only. Buffer's own list of the X channel's posts is the record of what went out, so a result is never
posted twice and no table is needed. At most PER_RUN a run and PER_DAY a UK day.

Buffer's free plan allows a few thousand requests per 30 days across the account (shared with the
nightly X and Instagram routines), so a run with something to post makes two lookups (the
organization, then its recent posts, which also give the X channel's id) plus one request a post,
and a run with nothing to post makes none. A refusal from Buffer (a limit reached, a fault) is
logged and nothing more is sent: the match-day run stays green.
"""
import json
import logging
import math
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from .. import config
from ..publish.site_matches import SITE_MATCH_FIELDS

log = logging.getLogger(__name__)
API = "https://api.buffer.com"
UK = ZoneInfo("Europe/London")
# A match is looked at only while it kicked off 1h40 to 2h45 ago: full time (or the end of extra time)
# falls in it, and the runs are 30 minutes apart, so each result is seen in about two runs. That keeps
# the Buffer calls down (cost-checker, 2026-12-08: a 4-hour window could have passed the free plan's
# limit on a busy month).
EARLIEST, LATEST = timedelta(hours=2, minutes=45), timedelta(hours=1, minutes=40)
PER_RUN, PER_DAY = 5, 8
TITLE = "Full Time"
LINK = "Every result: https://thecornerfc.com/record"

# The clubs that draw the views (API-Football's names). Either side being one makes a match a post.
BIG = {"Arsenal", "Chelsea", "Liverpool", "Manchester City", "Manchester United", "Tottenham",
       "Newcastle", "Aston Villa", "Real Madrid", "Barcelona", "Atletico Madrid", "Bayern München",
       "Borussia Dortmund", "Paris Saint Germain", "Inter", "AC Milan", "Juventus", "Napoli"}
SHORT = {"Manchester City": "Man City", "Manchester United": "Man United", "Paris Saint Germain": "PSG",
         "Nottingham Forest": "Nott'm Forest", "Tottenham": "Spurs", "Borussia Dortmund": "Dortmund",
         "Bayern München": "Bayern", "Atletico Madrid": "Atlético", "Wolverhampton Wanderers": "Wolves",
         "Brighton & Hove Albion": "Brighton", "West Ham United": "West Ham", "RB Leipzig": "Leipzig", "Club Brugge KV": "Club Brugge"}
FINAL = ("FT", "AET", "PEN")

DUE = """
select m.data, th.name, ta.name
from site.matches m
join public.teams th on th.team_id = m.home_id
join public.teams ta on ta.team_id = m.away_id
where m.kickoff > %(since)s and m.kickoff <= %(until)s and m.status = any(%(final)s)
  and (th.name = any(%(big)s) or ta.name = any(%(big)s))
order by m.kickoff"""


def shown(p_home, p_draw):
    """The site's whole-number chances: half up, the away side what is left (Cards.ShownProbs)."""
    up = lambda x: int(math.floor(x * 100 + 0.5))
    h, d = up(p_home), up(p_draw)
    return h, d, 100 - h - d


def text_for(row, home_name, away_name):
    """The post's words, or None when the match isn't one to post (no pre-match chance)."""
    m = dict(zip(SITE_MATCH_FIELDS, row))
    if m.get("source") != "live" or m.get("p_home") is None or m.get("p_draw") is None:
        return None
    if m.get("hg") is None or m.get("ag") is None:
        return None
    home, away = SHORT.get(home_name, home_name), SHORT.get(away_name, away_name)
    h, d, a = shown(m["p_home"], m["p_draw"])
    hg, ag = m["hg"], m["ag"]
    score = f"{home} {hg}–{ag} {away}"
    if m["status"] == "AET":
        score += " (aet)"
    winner = "home" if hg > ag else "away" if ag > hg else "draw"
    if m["status"] == "PEN" and m.get("pen_h") is not None and m.get("pen_a") is not None:
        pens_winner = home if m["pen_h"] > m["pen_a"] else away
        score += f"\n{pens_winner} win {max(m['pen_h'], m['pen_a'])}–{min(m['pen_h'], m['pen_a'])} on pens"
    call = max((h, "home"), (d, "draw"), (a, "away"))
    pick = {"home": home, "away": away, "draw": "a draw"}[call[1]]
    mark = "✓" if call[1] == winner else "✗"
    return f"{TITLE}\n\n{score}\nWe had {pick} at {call[0]}% {mark}\n\n{LINK}"


def gql(key, query, variables, post=requests.post):
    r = post(API, json={"query": query, "variables": variables},
             headers={"Authorization": f"Bearer {key}"}, timeout=30)
    r.raise_for_status()
    out = r.json()
    if out.get("errors"):
        raise RuntimeError(f"Buffer: {out['errors'][0].get('message', 'error')}")
    return out["data"]


ORG = "{ account { organizations { id } } }"
CHANNELS = "query($o: OrganizationId!) { channels(input: {organizationId: $o}) { id name displayName service isDisconnected isQueuePaused } }"
# Buffer holds other accounts too (@TheCorner_World): FC's X channel is picked by its handle.
X_HANDLE = os.getenv("BUFFER_X_HANDLE", "TheCorner_FC")
# Every channel's recent posts, newest first: X's give its channel id and what went out already.
RECENT = """query($o: OrganizationId!) { posts(input: {organizationId: $o,
  filter: {status: [scheduled, sent]}, sort: [{field: dueAt, direction: desc}]}, first: 100)
  { edges { node { text dueAt channelId channelService } } } }"""
CREATE = """mutation($i: CreatePostInput!) { createPost(input: $i) {
  ... on PostActionSuccess { post { id } } ... on MutationError { message } } }"""


def run(dry_run=False, now=None, conn=None, post=requests.post):
    now = now or datetime.now(timezone.utc)
    key = (os.getenv("BUFFER_API_KEY") or "").strip()
    if not dry_run:
        if config.ENV != "production":
            print("Full-time posts: only the production run posts; nothing sent")
            return 0
        if not key:
            print("Full-time posts: BUFFER_API_KEY isn't set; nothing sent")
            return 0
    own = conn is None
    if own:
        from .db import connect
        conn = connect()
    try:
        rows = conn.execute(DUE, {"since": now - EARLIEST, "until": now - LATEST, "final": list(FINAL),
                                  "big": sorted(BIG)}).fetchall()
    finally:
        if own:
            conn.close()
    texts = [t for t in (text_for(data if isinstance(data, list) else json.loads(data), hn, an)
                         for data, hn, an in rows) if t]
    if not texts:
        print("Full-time posts: no big club's result in the last few hours")
        return 0
    if dry_run:
        for t in texts:
            print("WOULD POST:\n" + t + "\n")
        return 0

    try:
        return _send(key, texts, now, post)
    except Exception as e:   # a limit reached or a Buffer fault: no post, but the match-day run goes on
        print(f"Full-time posts: Buffer didn't answer ({type(e).__name__}); nothing more sent")
        return 0


def is_x(service):
    return str(service).lower() in ("twitter", "x")


def _plain(text):
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def _send(key, texts, now, post):
    org = gql(key, ORG, {}, post)["account"]["organizations"][0]["id"]
    every = [n["node"] for n in gql(key, RECENT, {"o": org}, post)["posts"]["edges"]]
    xs = [c for c in gql(key, CHANNELS, {"o": org}, post)["channels"]
          if is_x(c["service"]) and not c["isDisconnected"] and not c["isQueuePaused"]
          and _plain(X_HANDLE) in (_plain(c.get("name")), _plain(c.get("displayName")))]
    if len(xs) != 1:
        print(f"Full-time posts: expected one live X channel named {X_HANDLE} in Buffer, found {len(xs)}; nothing sent")
        return 0
    channel = xs[0]["id"]
    recent = [p for p in every if p.get("channelId") == channel]
    day_start = now.astimezone(UK).replace(hour=0, minute=0, second=0, microsecond=0)
    done_today = sum(1 for p in recent if p["text"].startswith(TITLE) and p.get("dueAt")
                     and datetime.fromisoformat(p["dueAt"].replace("Z", "+00:00")) >= day_start)
    already = {p["text"].split("\n")[2] for p in recent if p["text"].startswith(TITLE) and p["text"].count("\n") >= 2}
    sent = 0
    for t in texts:
        if t.split("\n")[2] in already:
            continue
        if sent >= PER_RUN or done_today + sent >= PER_DAY:
            log.info("Full-time posts: cap reached (%d this run, %d today)", sent, done_today + sent)
            break
        r = gql(key, CREATE, {"i": {"text": t, "channelId": channel, "schedulingType": "automatic",
                                    "mode": "shareNow", "assets": []}}, post)["createPost"]
        if "post" not in r:
            print(f"Full-time posts: Buffer refused one: {r.get('message')}")
            continue
        sent += 1
        print("Posted: " + t.split("\n")[2])
    print(f"Full-time posts: {sent} posted, {len(texts) - sent} already out or held by the cap")
    return 0
