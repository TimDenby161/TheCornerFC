"""The owner's morning email: yesterday's visits, new accounts and paid subscribers, and the way
in: how far the last 7 days' new accounts got (confirmed, played, joined a league, paid), yesterday
in Beat the Model, the week's views of the pages that lead to an account (T-120), and the checkouts
opened yesterday and in the last 7 days, finished or not (T-134); and how the models are doing
(owner, 2026-12-21): the Scores model against the bookmakers by month, the predicted line-ups by
week and the fantasy guesses by gameweek, with a line chart for each in the HTML part; and which
Premier League clubs have been lucky or unlucky this season, goals against expected goals (owner,
2026-12-29).

    python -m thecornerfc report            # read the figures and email them
    python -m thecornerfc report --dry-run  # read them and print the email, send nothing

Runs from .github/workflows/daily-report.yml on main. The repository and its Actions logs are
public, so the figures go only into the email: a real run prints nothing but whether it was sent.
It reads production (one connection, read-only statements), asks Cloudflare's Web Analytics for
yesterday's visits and Stripe for the week's checkout sessions (a read-only key), and sends one
email through Resend. It writes nothing and calls no feed.
"""
import base64
import html as htmllib
import json
import os
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from . import line_chart

UK = ZoneInfo("Europe/London")
CLOUDFLARE_GRAPHQL = "https://api.cloudflare.com/client/v4/graphql"
RESEND_EMAILS = "https://api.resend.com/emails"
STRIPE_CHECKOUTS = "https://api.stripe.com/v1/checkout/sessions"
SENDER = "TheCorner FC <reports@thecornerfc.com>"

# A subscription counts while paid up, with 3 days' grace for a failed renewal: the same test
# as site.subscriber() in db/schema.sql
LIVE = ("b.status IN ('active', 'trialing', 'past_due') "
        "AND (b.current_period_end IS NULL OR b.current_period_end + interval '3 days' > now())")
# Of those, paying and on the free trial (T-134): a trial is a subscriber who hasn't paid yet
PAID = f"({LIVE} AND b.status <> 'trialing')"
TRIAL = f"({LIVE} AND b.status = 'trialing')"

# The owner's own accounts are left out: every address starting timdenby161 (the owner's
# name here, as on GitHub), and the administrator and FPL owner addresses
OWNER = """(lower(u.email) LIKE 'timdenby161%%'
        OR lower(u.email) IN (SELECT a.email FROM public.site_admins a
                              UNION SELECT lower(o.email) FROM public.fpl_team_owners o))"""

ACCOUNTS_SQL = f"""
SELECT count(*) FILTER (WHERE u.created_at >= %(start)s AND u.created_at < %(end)s),
       count(*) FILTER (WHERE u.created_at >= %(start)s AND u.created_at < %(end)s
                          AND u.email_confirmed_at IS NOT NULL),
       count(*),
       count(*) FILTER (WHERE {OWNER})
FROM auth.users u
WHERE NOT ({OWNER}) OR %(count_owner)s
"""

SUBSCRIBERS_SQL = f"""
SELECT count(*) FILTER (WHERE {PAID}),
       count(*) FILTER (WHERE {PAID} AND b.plan = 'monthly'),
       count(*) FILTER (WHERE {PAID} AND b.plan = 'yearly'),
       count(*) FILTER (WHERE {PAID} AND b.cancel_at_period_end),
       count(*) FILTER (WHERE {PAID} AND b.updated_at >= %(start)s AND b.updated_at < %(end)s),
       count(*) FILTER (WHERE {TRIAL}),
       count(*) FILTER (WHERE {TRIAL} AND b.updated_at >= %(start)s AND b.updated_at < %(end)s)
FROM public.subscriptions b
JOIN auth.users u ON u.id = b.user_id
WHERE NOT ({OWNER})
"""

# The owner's own accounts, to leave their test checkouts out (a checkout carries its account's id)
OWNER_IDS_SQL = f"""
SELECT u.id::text
FROM auth.users u
WHERE {OWNER}
"""

# New accounts over the last 7 days to yesterday's end, and the 7 before, the owner's left out
ACCOUNTS_WEEK_SQL = f"""
SELECT count(*) FILTER (WHERE u.created_at >= %(week_start)s AND u.created_at < %(end)s),
       count(*) FILTER (WHERE u.created_at >= %(prev_start)s AND u.created_at < %(week_start)s)
FROM auth.users u
WHERE NOT ({OWNER})
"""

# The way in (T-120): how far the last 7 days' new accounts have got, the owner's left out.
# Played: a score or an XI picked; in a league: a member of one; paying: as SUBSCRIBERS_SQL
FUNNEL_SQL = f"""
SELECT count(*),
       count(*) FILTER (WHERE u.email_confirmed_at IS NOT NULL),
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM public.btm_picks p WHERE p.user_id = u.id)
                           OR EXISTS (SELECT 1 FROM public.btm_xi_picks x WHERE x.user_id = u.id)),
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM public.btm_league_members m WHERE m.user_id = u.id)),
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM public.subscriptions b WHERE b.user_id = u.id AND {TRIAL})),
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM public.subscriptions b WHERE b.user_id = u.id AND {PAID}))
FROM auth.users u
WHERE u.created_at >= %(week_start)s AND u.created_at < %(end)s AND NOT ({OWNER})
"""

# Yesterday in Beat the Model: players whose first score pick it was, players who picked, leagues
# made, and joins by invite (anyone but the league's maker). The owner is left out of every count
PLAY_SQL = f"""
SELECT (SELECT count(*) FROM (SELECT p.user_id FROM public.btm_picks p JOIN auth.users u ON u.id = p.user_id
                              WHERE NOT ({OWNER}) GROUP BY p.user_id
                              HAVING min(p.picked_at) >= %(start)s AND min(p.picked_at) < %(end)s) f),
       (SELECT count(DISTINCT p.user_id) FROM public.btm_picks p JOIN auth.users u ON u.id = p.user_id
        WHERE p.picked_at >= %(start)s AND p.picked_at < %(end)s AND NOT ({OWNER})),
       (SELECT count(*) FROM public.btm_leagues l JOIN auth.users u ON u.id = l.made_by
        WHERE l.made_at >= %(start)s AND l.made_at < %(end)s AND NOT ({OWNER})),
       (SELECT count(*) FROM public.btm_league_members m JOIN public.btm_leagues l ON l.league_id = m.league_id
        JOIN auth.users u ON u.id = m.user_id
        WHERE m.joined_at >= %(start)s AND m.joined_at < %(end)s AND m.user_id IS DISTINCT FROM l.made_by AND NOT ({OWNER}))
"""

# The Club Planner (owner, 2026-12-22: is it used enough to sell?): accounts with a saved plan and
# the plans they hold, and accounts that changed a plan yesterday and over the last 7 days. The
# owner is left out. Since 2026-12-22 only subscribers can save a plan, so a change is a payer's
PLANNER_SQL = f"""
SELECT count(DISTINCT p.user_id) FILTER (WHERE p.plan <> '{{}}'::jsonb),
       count(*) FILTER (WHERE p.plan <> '{{}}'::jsonb),
       count(DISTINCT p.user_id) FILTER (WHERE p.changed_at >= %(start)s AND p.changed_at < %(end)s),
       count(DISTINCT p.user_id) FILTER (WHERE p.changed_at >= %(week_start)s AND p.changed_at < %(end)s)
FROM public.club_plans p JOIN auth.users u ON u.id = p.user_id
WHERE NOT ({OWNER})
"""

# The Club Planner's pages viewed over the last 7 days: the club picker and every club's planner
# (/club/<id>/planner), a request of its own so that if Cloudflare refuses the pattern only this
# line is lost
PLANNER_QUERY = """
query ($account: String!, $site: String!, $weekStart: Time!, $end: Time!) {
  viewer {
    accounts(filter: {accountTag: $account}) {
      clubs: rumPageloadEventsAdaptiveGroups(limit: 1, filter: {AND: [
        {datetime_geq: $weekStart}, {datetime_lt: $end}, {siteTag: $site},
        {requestPath_like: "/club/%/planner"}]}) { count }
      picker: rumPageloadEventsAdaptiveGroups(limit: 1, filter: {AND: [
        {datetime_geq: $weekStart}, {datetime_lt: $end}, {siteTag: $site},
        {requestPath: "/club-planner"}]}) { count }
    }
  }
}
"""

# The pages that lead to an account, viewed over the last 7 days (a request of its own, so that if
# Cloudflare refuses it only this line is lost)
# (/account: Beat the Model's "Save my picks" opens it as a page of its own, so its views are the step
# between playing signed out and creating an account, T-132; signing in from elsewhere counts too, and
# so does the Subscribe view, /account?view=subscribe: /subscribe only sends the browser there, so it
# is never counted itself)
WAY_IN_PAGES = {"/beat-the-model": "Beat the Model", "/predicted-lineups": "Predicted line-ups",
                "/account": "Account pages (sign-up, sign-in, Subscribe)", "/fantasy-points": "Fantasy points"}
PAGES_QUERY = """
query ($account: String!, $site: String!, $weekStart: Time!, $end: Time!) {
  viewer {
    accounts(filter: {accountTag: $account}) {
      pages: rumPageloadEventsAdaptiveGroups(limit: 10, filter: {AND: [
        {datetime_geq: $weekStart}, {datetime_lt: $end}, {siteTag: $site},
        {requestPath_in: ["/beat-the-model", "/predicted-lineups", "/account", "/fantasy-points"]}]}) { count dimensions { requestPath } }
    }
  }
}
"""

# The last 7 days and the 7 before, and where the last 7 days' visits came from (one request)
WEEK_QUERY = """
query ($account: String!, $site: String!, $weekStart: Time!, $prevStart: Time!, $end: Time!) {
  viewer {
    accounts(filter: {accountTag: $account}) {
      week: rumPageloadEventsAdaptiveGroups(limit: 1, filter: {AND: [
        {datetime_geq: $weekStart}, {datetime_lt: $end}, {siteTag: $site}]}) { count sum { visits } }
      prev: rumPageloadEventsAdaptiveGroups(limit: 1, filter: {AND: [
        {datetime_geq: $prevStart}, {datetime_lt: $weekStart}, {siteTag: $site}]}) { count sum { visits } }
      refs: rumPageloadEventsAdaptiveGroups(limit: 8, orderBy: [sum_visits_DESC], filter: {AND: [
        {datetime_geq: $weekStart}, {datetime_lt: $end}, {siteTag: $site}]}) { sum { visits } dimensions { refererHost } }
    }
  }
}
"""

# Page views by browser, yesterday, the last 7 days and the 7 before, and the week's most viewed
# pages: headless browsers (our own checks and screenshot routines, and bots that run the page's
# script) are counted by Web Analytics like people, so they are taken out of the figures above. A
# request of its own: if Cloudflare refuses it, only this is lost and the figures stay as they were.
BROWSERS_QUERY = """
query ($account: String!, $site: String!, $start: Time!, $weekStart: Time!, $prevStart: Time!, $end: Time!) {
  viewer {
    accounts(filter: {accountTag: $account}) {
      day: rumPageloadEventsAdaptiveGroups(limit: 25, orderBy: [count_DESC], filter: {AND: [
        {datetime_geq: $start}, {datetime_lt: $end}, {siteTag: $site}]}) { count sum { visits } dimensions { userAgentBrowser } }
      week: rumPageloadEventsAdaptiveGroups(limit: 25, orderBy: [count_DESC], filter: {AND: [
        {datetime_geq: $weekStart}, {datetime_lt: $end}, {siteTag: $site}]}) { count sum { visits } dimensions { userAgentBrowser } }
      prev: rumPageloadEventsAdaptiveGroups(limit: 25, orderBy: [count_DESC], filter: {AND: [
        {datetime_geq: $prevStart}, {datetime_lt: $weekStart}, {siteTag: $site}]}) { count sum { visits } dimensions { userAgentBrowser } }
      paths: rumPageloadEventsAdaptiveGroups(limit: 5, orderBy: [count_DESC], filter: {AND: [
        {datetime_geq: $weekStart}, {datetime_lt: $end}, {siteTag: $site}]}) { count sum { visits } dimensions { requestPath } }
    }
  }
}
"""
NOT_PEOPLE = ("headless", "bot", "crawler", "spider", "lighthouse", "puppeteer", "playwright", "phantom", "selenium")

# Where people came from (?src= on the owner's links, Site/SourceTag.cs), the last 7 days: the
# accounts made (the owner's left out), the deadline-day list's sign-ups and the free trials started
# by those accounts, each by the src the browser arrived with; none is "direct". Read only when
# db/migrations/20261222_xi_email_and_sources.sql is applied. "history" and "live" are the line-up
# record's own tabs, counted by mistake until 2026-12-29.
SOURCE_VISITS_SQL = """
SELECT s.src, sum(s.visits)::bigint FROM public.site_src_visits s
WHERE s.day >= %(week_start)s::date AND s.day < %(end)s::date AND s.src NOT IN ('history', 'live') GROUP BY 1
"""
SOURCE_ACCOUNTS_SQL = f"""
SELECT coalesce(a.src, 'direct'), count(*),
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM public.subscriptions b WHERE b.user_id = u.id
                                      AND b.status IN ('trialing', 'active', 'past_due')))
FROM auth.users u LEFT JOIN public.account_sources a ON a.user_id = u.id
WHERE u.created_at >= %(week_start)s AND u.created_at < %(end)s AND NOT ({OWNER})
GROUP BY 1
"""
SOURCE_LIST_SQL = """
SELECT coalesce(l.src, 'direct'), count(*), count(l.confirmed_at) FROM public.xi_email_list l
WHERE l.created_at >= %(week_start)s AND l.created_at < %(end)s GROUP BY 1
"""
SOURCES = ("x-ad-bd", "x-post", "x-reply", "ig-bio", "ig-reel", "email")

VISITS_QUERY = """
query ($account: String!, $site: String!, $start: Time!, $end: Time!) {
  viewer {
    accounts(filter: {accountTag: $account}) {
      rumPageloadEventsAdaptiveGroups(limit: 1, filter: {AND: [
        {datetime_geq: $start}, {datetime_lt: $end}, {siteTag: $site}]}) {
        count
        sum { visits }
      }
    }
  }
}
"""


def yesterday(now=None):
    """Yesterday as a UK day: its date and its start and end in UTC."""
    now = now or datetime.now(timezone.utc)
    day = now.astimezone(UK).date() - timedelta(days=1)
    start = datetime.combine(day, time(0), UK)
    end = datetime.combine(day + timedelta(days=1), time(0), UK)
    return day, start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def database_figures(conn, start, end):
    params = {"start": start, "end": end}
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        _, _, _, mine = conn.execute(ACCOUNTS_SQL, {**params, "count_owner": True}).fetchone()
        new, confirmed, accounts, _ = conn.execute(ACCOUNTS_SQL, {**params, "count_owner": False}).fetchone()
        paid, monthly, yearly, cancelling, changed, trials, trials_changed = conn.execute(SUBSCRIBERS_SQL, params).fetchone()
        week, prev = conn.execute(ACCOUNTS_WEEK_SQL, {"end": end, "week_start": end - timedelta(days=7),
                                                      "prev_start": end - timedelta(days=14)}).fetchone()
        funnel = conn.execute(FUNNEL_SQL, {"end": end, "week_start": end - timedelta(days=7)}).fetchone()
        play = conn.execute(PLAY_SQL, params).fetchone()
        planner = conn.execute(PLANNER_SQL, {**params, "week_start": end - timedelta(days=7)}).fetchone()
    return {"new_accounts": new, "new_confirmed": confirmed, "accounts": accounts, "yours": mine,
            "paid": paid, "monthly": monthly, "yearly": yearly, "cancelling": cancelling,
            "paid_changed": changed, "trials": trials, "trials_changed": trials_changed, "week_accounts": week, "prev_accounts": prev,
            "funnel": tuple(funnel), "play": tuple(play), "planner": tuple(planner)}


def source_figures(conn, end):
    """{src: [visits, accounts, list sign-ups, of them confirmed, trials]} for the last 7 days to `end`, or
    None before the migration is applied. Read-only."""
    params = {"end": end, "week_start": end - timedelta(days=7)}
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        (ready,) = conn.execute("SELECT to_regclass('public.account_sources') IS NOT NULL").fetchone()
        if not ready:
            return None
        out = defaultdict(lambda: [0, 0, 0, 0, 0])
        for src, n in conn.execute(SOURCE_VISITS_SQL, params).fetchall():
            out[src][0] += n
        for src, n, trials in conn.execute(SOURCE_ACCOUNTS_SQL, params).fetchall():
            out[src][1] += n
            out[src][4] += trials
        for src, n, confirmed in conn.execute(SOURCE_LIST_SQL, params).fetchall():
            out[src][2] += n
            out[src][3] += confirmed
    return dict(out)


def browser_views(start, end, *, token, account, site, post=requests.post):
    """Page views and visits by headless browsers and bots, {"day": (views, visits), "week": ...,
    "prev": ...}, the week's browsers [(name, views)] and most viewed pages [(path, views)]; None
    when Cloudflare can't be read or refuses the query."""
    if not (token and account and site):
        return None
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"account": account, "site": site, "start": iso(start), "end": iso(end),
                 "weekStart": iso(end - timedelta(days=7)), "prevStart": iso(end - timedelta(days=14))}
    try:
        response = post(CLOUDFLARE_GRAPHQL, json={"query": BROWSERS_QUERY, "variables": variables},
                        headers={"Authorization": f"Bearer {token}"}, timeout=30)
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            return None
        a = body["data"]["viewer"]["accounts"][0]
        robot = lambda r: any(w in (r["dimensions"].get("userAgentBrowser") or "").lower() for w in NOT_PEOPLE)
        out = {k: (sum(r["count"] for r in a[k] if robot(r)), sum(r["sum"]["visits"] for r in a[k] if robot(r)))
               for k in ("day", "week", "prev")}
        out["browsers"] = [(r["dimensions"].get("userAgentBrowser") or "unknown", r["count"]) for r in a["week"][:6]]
        out["paths"] = [(r["dimensions"].get("requestPath") or "/", r["count"]) for r in a["paths"]]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None
    return out


def without_robots(web, week, bots):
    """The visits and page views with headless browsers' and bots' taken out (as far as they're known)."""
    if not bots:
        return web, week
    if web is not None:
        web = {**web, "visits": max(0, web["visits"] - bots["day"][1]), "page_views": max(0, web["page_views"] - bots["day"][0])}
    if week is not None:
        week = {**week, "visits": max(0, week["visits"] - bots["week"][1]), "page_views": max(0, week["page_views"] - bots["week"][0]),
                "prev_visits": max(0, week["prev_visits"] - bots["prev"][1]),
                "prev_page_views": max(0, week["prev_page_views"] - bots["prev"][0])}
    return web, week


def _robot_lines(bots):
    if not bots:
        return []
    views, _ = bots["week"]
    lines = [f"Headless browsers and bots (our own checks, screenshot routines, crawlers): {views:,} page views"
             f" in the last 7 days, yesterday {bots['day'][0]:,}, all left out of the figures above"]
    if bots["browsers"]:
        lines.append("Page views by browser (last 7 days): " + ", ".join(f"{b} {n:,}" for b, n in bots["browsers"]))
    if bots["paths"]:
        lines.append("Most viewed pages (last 7 days): " + ", ".join(f"{p} {n:,}" for p, n in bots["paths"]))
    return lines


def _source_lines(sources, week):
    """Where people came from: a row per src, the owner's link labels first and direct last."""
    if sources is None:
        return []
    tagged = sum(v[0] for k, v in sources.items() if k != "direct")
    rows = {k: list(v) for k, v in sources.items()}
    if week is not None:
        rows.setdefault("direct", [0, 0, 0, 0, 0])[0] = max(0, week["visits"] - tagged)
    names = [*SOURCES, *sorted(k for k in rows if k not in SOURCES and k != "direct"), "direct"]
    lines = ["Where people came from (last 7 days)",
             "src: visits / new accounts / email sign-ups (confirmed) / free trials"]
    for name in names:
        v, accounts, listed, confirmed, trials = rows.get(name, [0, 0, 0, 0, 0])
        lines.append(f"{name}: {v:,} / {accounts:,} / {listed:,} ({confirmed:,}) / {trials:,}")
    lines.append("Visits by src count a browser's first tagged landing; direct is every other visit"
                 + (" (Cloudflare's week, less the tagged)." if week is not None else " (unknown: Cloudflare couldn't be read)."))
    return lines


def owner_ids(conn):
    """The owner's own account ids, read-only."""
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        return {row[0] for row in conn.execute(OWNER_IDS_SQL, {}).fetchall()}


def checkouts(start, end, *, key, owners, get=requests.get):
    """The Stripe checkouts opened yesterday and in the last 7 days to `end`, the owner's left out:
    {"day": (opened, finished), "week": (opened, finished, left, open)}. Finished: the trial or the
    payment started; left: the visitor went away and the session expired; open: not yet either.
    None when Stripe can't be read, or no key was given."""
    if not key:
        return None
    week_start = end - timedelta(days=7)
    params = {"created[gte]": int(week_start.timestamp()), "created[lt]": int(end.timestamp()), "limit": 100}
    sessions = []
    try:
        for _ in range(20):  # 2,000 checkouts a week at most: far more than will ever be opened
            response = get(STRIPE_CHECKOUTS, params=params, headers={"Authorization": f"Bearer {key}"}, timeout=30)
            response.raise_for_status()
            body = response.json()
            sessions += body["data"]
            if not body.get("has_more") or not body["data"]:
                break
            params = {**params, "starting_after": body["data"][-1]["id"]}
        rows = [(s["created"], s["status"]) for s in sessions if s.get("client_reference_id") not in owners]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None
    day = [status for created, status in rows if created >= start.timestamp()]
    week = [status for _, status in rows]
    return {"day": (len(day), day.count("complete")),
            "week": (len(week), week.count("complete"), week.count("expired"), week.count("open"))}


def visits(start, end, *, token, account, site, post=requests.post):
    """Yesterday's Web Analytics figures, or None when Cloudflare can't be read."""
    if not (token and account and site):
        return None
    variables = {"account": account, "site": site,
                 "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": end.strftime("%Y-%m-%dT%H:%M:%SZ")}
    try:
        response = post(CLOUDFLARE_GRAPHQL, json={"query": VISITS_QUERY, "variables": variables},
                        headers={"Authorization": f"Bearer {token}"}, timeout=30)
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            return None
        groups = body["data"]["viewer"]["accounts"][0]["rumPageloadEventsAdaptiveGroups"]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None
    if not groups:
        return {"visits": 0, "page_views": 0}
    return {"visits": groups[0]["sum"]["visits"], "page_views": groups[0]["count"]}


def week_visits(end, *, token, account, site, post=requests.post):
    """The last 7 days' visits and page views to `end`, the 7 days before, and the last 7 days'
    visits by the site they came from; None when Cloudflare can't be read."""
    if not (token and account and site):
        return None
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"account": account, "site": site, "end": iso(end),
                 "weekStart": iso(end - timedelta(days=7)), "prevStart": iso(end - timedelta(days=14))}
    try:
        response = post(CLOUDFLARE_GRAPHQL, json={"query": WEEK_QUERY, "variables": variables},
                        headers={"Authorization": f"Bearer {token}"}, timeout=30)
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            return None
        a = body["data"]["viewer"]["accounts"][0]
        total = lambda g: (g[0]["sum"]["visits"], g[0]["count"]) if g else (0, 0)
        (wv, wp), (pv, pp) = total(a["week"]), total(a["prev"])
        refs = [((r["dimensions"].get("refererHost") or "").removeprefix("www."), r["sum"]["visits"])
                for r in a["refs"] if r["sum"]["visits"]]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None
    return {"visits": wv, "page_views": wp, "prev_visits": pv, "prev_page_views": pp, "refs": refs}


def page_views(end, *, token, account, site, post=requests.post):
    """The last 7 days' views of the pages that lead to an account, {path: views}; None when
    Cloudflare can't be read."""
    if not (token and account and site):
        return None
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"account": account, "site": site, "end": iso(end), "weekStart": iso(end - timedelta(days=7))}
    try:
        response = post(CLOUDFLARE_GRAPHQL, json={"query": PAGES_QUERY, "variables": variables},
                        headers={"Authorization": f"Bearer {token}"}, timeout=30)
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            return None
        rows = body["data"]["viewer"]["accounts"][0]["pages"]
        views = {path: 0 for path in WAY_IN_PAGES}
        for r in rows:
            path = (r["dimensions"].get("requestPath") or "").rstrip("/") or "/"
            if path in views:
                views[path] += r["count"]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None
    return views


def planner_views(end, *, token, account, site, post=requests.post):
    """The last 7 days' views of the Club Planner: {"clubs": n, "picker": n}; None when Cloudflare
    can't be read."""
    if not (token and account and site):
        return None
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"account": account, "site": site, "end": iso(end), "weekStart": iso(end - timedelta(days=7))}
    try:
        response = post(CLOUDFLARE_GRAPHQL, json={"query": PLANNER_QUERY, "variables": variables},
                        headers={"Authorization": f"Bearer {token}"}, timeout=30)
        response.raise_for_status()
        body = response.json()
        if body.get("errors"):
            return None
        a = body["data"]["viewer"]["accounts"][0]
        return {k: sum(r["count"] for r in a[k]) for k in ("clubs", "picker")}
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None


def _planner_lines(figures, views):
    """The Club Planner: is it used? Page views, then saved plans."""
    lines = ["Club Planner"]
    if views is None:
        lines.append("Pages viewed (last 7 days): Cloudflare couldn't be read this morning.")
    else:
        lines.append(f"Pages viewed (last 7 days): club planners {views['clubs']:,}, choose a club {views['picker']:,}")
    if "planner" in figures:
        accounts, plans, day, week = figures["planner"]
        lines.append(f"Accounts with a saved plan: {accounts:,} ({_plural(plans, 'plan')});"
                     f" changed a plan yesterday {day:,}, in the last 7 days {week:,}")
        lines.append("Saving a plan is for subscribers since 22 December; the squad view stays free.")
    return lines


def _way_in_lines(figures, pages, carts=None, stripe=True):
    """The way in (T-120): where the last 7 days' new accounts got to, yesterday in Beat the Model,
    the week's views of the pages that lead to an account, and the checkouts opened (T-134)."""
    lines = ["The way in"]
    if "funnel" in figures:
        new, confirmed, played, league, trial, paying = figures["funnel"]
        lines.append(f"Last 7 days' new accounts: {new:,} > confirmed email {confirmed:,} > made a pick {played:,}"
                     f" > in a league {league:,} > on a free trial {trial:,} > paying {paying:,}")
    if "play" in figures:
        first, pickers, made, joins = figures["play"]
        lines.append(f"Beat the Model yesterday: {_plural(pickers, 'player')} picked ({first:,} for the first time),"
                     f" {_plural(made, 'league')} made, {_plural(joins, 'join')} by invite")
    if pages is None:
        lines.append("Pages viewed (last 7 days): Cloudflare couldn't be read this morning.")
    else:
        lines.append("Pages viewed (last 7 days): " + ", ".join(f"{name} {pages.get(path, 0):,}" for path, name in WAY_IN_PAGES.items()))
    if carts is None:
        lines.append("Checkouts: " + ("Stripe couldn't be read this morning." if stripe
                                      else "not counted yet (the report has no Stripe key)."))
    else:
        opened, finished = carts["day"]
        w_opened, w_finished, w_left, w_open = carts["week"]
        lines.append(f"Checkouts opened yesterday: {opened:,} ({finished:,} finished)")
        lines.append(f"Checkouts in the last 7 days: {w_opened:,} opened > {w_finished:,} finished (trial or payment started),"
                     f" {w_left:,} left without finishing, {w_open:,} still open")
    return lines


def _change(now, before):
    if not before:
        return "none the week before" if not now else "from none the week before"
    pct = round((now - before) * 100 / before)
    return f"{'up' if pct > 0 else 'down' if pct < 0 else 'level'}{f' {abs(pct)}%' if pct else ''} on the week before ({before:,})"


def _plural(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def compose(day, figures, web, week=None, pages=None, carts=None, stripe=True, models=None, planner=None,
            sources=None, bots=None, luck=()):
    """luck: luck_figures' rows, None when they couldn't be read, () to leave the part out."""
    web, week = without_robots(web, week, bots)
    when = f"{day:%A} {day.day} {day:%B %Y}"
    visits_short = "visits unknown" if web is None else _plural(web["visits"], "visit")
    subject = (f"TheCorner FC, {day.day} {day:%b}: {visits_short}, "
               f"{_plural(figures['new_accounts'], 'new account')}, {figures['paid']:,} paid")
    if web is None:
        web_lines = ["Visits: Cloudflare couldn't be read this morning."]
    else:
        web_lines = [f"Visits: {web['visits']:,} (people arriving from outside the site)",
                     f"Page views: {web['page_views']:,}"]
    lines = [
        f"Yesterday, {when} (UK time)",
        "",
        *web_lines,
        "",
        f"New accounts: {figures['new_accounts']:,} ({figures['new_confirmed']:,} confirmed their email)",
        f"All accounts: {figures['accounts']:,} (your own {figures['yours']:,} left out)",
        "",
        f"Paid subscribers now: {figures['paid']:,} ({figures['monthly']:,} monthly, {figures['yearly']:,} yearly)",
        f"Of those, set to cancel at the period end: {figures['cancelling']:,}",
        f"Subscriptions started, renewed or changed yesterday: {figures['paid_changed']:,}",
        f"On a free trial now: {figures.get('trials', 0):,} (started or changed yesterday: {figures.get('trials_changed', 0):,});"
        " each pays when its 7 days are up unless cancelled",
        "",
        *_week_lines(figures, week),
        "",
        *(_robot_lines(bots) + [""] if bots else []),
        *(_source_lines(sources, week) + [""] if sources is not None else []),
        *_way_in_lines(figures, pages, carts, stripe),
        "",
        *(_planner_lines(figures, planner) + [""] if "planner" in figures or planner is not None else []),
        *(model_lines(models) + [""] if models is not None else []),
        *(luck_lines(luck) + [""] if luck != () else []),
        "Visits and page views are Cloudflare Web Analytics' figures (sampled), headless browsers'",
        "and bots' left out when Cloudflare says which they are. Your own visits count too. Your own accounts are left out of the account and subscriber figures.",
    ]
    return subject, "\n".join(lines) + "\n"


def _week_lines(figures, week):
    lines = ["The last 7 days, against the 7 before"]
    if week is None:
        lines.append("Visits: Cloudflare couldn't be read this morning.")
    else:
        lines.append(f"Visits: {week['visits']:,}, {_change(week['visits'], week['prev_visits'])}")
        lines.append(f"Page views: {week['page_views']:,}, {_change(week['page_views'], week['prev_page_views'])}")
    if "week_accounts" in figures:
        lines.append(f"New accounts: {figures['week_accounts']:,}, {_change(figures['week_accounts'], figures['prev_accounts'])}")
    if week and week["refs"]:
        named = [f"{host or 'direct or unknown'} {n:,}" for host, n in week["refs"]]
        lines += ["", "Where the last 7 days' visits came from: " + ", ".join(named)]
    return lines


# ---------------------------------------------------------------------------------------------
# How the models are doing (owner, 2026-12-21): the Scores model against the bookmakers by month,
# the line-ups by week, and the fantasy guesses by gameweek, each with a chart and whether it is
# getting better. Read from what production already holds: the Stats tab's and the Line-up
# record's documents in site.docs (two rows the nightly export writes) and the owner's fantasy
# record (fantasy_record.record, the query the FPL job runs). Nothing new is stored or fetched.

PREMIER_LEAGUE = 39
LINEUP_WEEKS = 12        # weeks of line-ups in the chart
TREND_WEEKS = 4          # the last 4 weeks against the 4 before


def model_figures(conn):
    """{"scores": [...], "lineups": {...}, "fantasy": {...}}, each None when it can't be read."""
    out = {"scores": None, "lineups": None, "fantasy": None}
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        docs = {key: body for key, body in conn.execute(
            "select key, body from site.docs where key = any(%s)", [["stats", "lineups"]]).fetchall()}
    docs = {k: json.loads(v) if isinstance(v, (str, bytes)) else v for k, v in docs.items()}
    if docs.get("stats"):
        out["scores"] = score_months(docs["stats"])
    if docs.get("lineups"):
        out["lineups"] = lineup_weeks(docs["lineups"])
    try:
        from ..fantasy_games.fantasy_record import record
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            (season,) = conn.execute("select max(season) from fantasy_prediction_snapshots").fetchone()
            if season is not None:
                out["fantasy"] = fantasy_weeks(record(conn, season))
    except Exception:   # the fantasy part is lost, not the email; the logs are public, so no detail
        out["fantasy"] = None
    return out


def score_months(stats):
    """[(month "2026-11", matches, our log loss, bookmakers', our right %, bookmakers' right %)]
    for every month with bookmakers' prices, oldest first, from the Stats tab's monthly rows."""
    cols = stats.get("month_columns") or []
    rows = (stats.get("monthly") or {}).get("all") or []
    out = []
    for r in rows:
        m = dict(zip(cols, r))
        if m.get("market_n") and m.get("model_ll") is not None and m.get("market_ll") is not None:
            out.append((m["month"], m["market_n"], m["model_ll"], m["market_ll"],
                        m["model_correct"], m["market_correct"]))
    return out


def lineup_weeks(doc, weeks=LINEUP_WEEKS):
    """{"all": [(Monday, team line-ups, average right of 11)], "pl": the same for the Premier
    League} for the last `weeks` weeks with any, club line-ups only (national teams left out),
    and the whole record's averages ("all_avg", "pl_avg", "all_n", "pl_n")."""
    fields = doc.get("fields") or []
    at = {f: i for i, f in enumerate(fields)}
    national = {k for k, v in (doc.get("leagues") or {}).items() if (v or {}).get("country") == "World"}
    by_week = {"all": defaultdict(list), "pl": defaultdict(list)}
    for r in doc.get("rows") or []:
        league = r[at["league"]]
        if str(league) in national:
            continue
        day = datetime.fromisoformat(r[at["kickoff"]]).date()
        monday = day - timedelta(days=day.weekday())
        by_week["all"][monday].append(r[at["correct"]])
        if league == PREMIER_LEAGUE:
            by_week["pl"][monday].append(r[at["correct"]])
    out = {}
    for key, wk in by_week.items():
        everything = [x for xs in wk.values() for x in xs]
        out[f"{key}_n"] = len(everything)
        out[f"{key}_avg"] = sum(everything) / len(everything) if everything else None
        out[key] = [(m, len(xs), sum(xs) / len(xs)) for m, xs in sorted(wk.items())][-weeks:]
    return out


def fantasy_weeks(rec):
    """From the owner's fantasy record: {"model", "weeks": [(gameweek, players who played, average
    miss in points for players we expected to play, our top 10's points we said, they scored)],
    oldest first, final gameweeks only; "last": (gameweek, [(name, position, said, scored)]) for
    the latest final gameweek's top 10 picks}."""
    weeks, last = [], None
    for w in sorted(rec.get("weeks") or [], key=lambda w: w["gw"]):
        if not w.get("final"):
            continue
        rows = [r for r in w["rows"] if r[5] is not None]       # [id, name, pos, xp, mins, actual, played]
        if not rows:
            continue
        expected = [r for r in rows if r[3] >= 2]
        if not expected:
            continue
        miss = sum(abs(r[3] - r[5]) for r in expected) / len(expected) if expected else None
        top = sorted(rows, key=lambda r: -r[3])[:10]
        weeks.append((w["gw"], sum(1 for r in rows if r[6]), miss,
                      sum(r[3] for r in top), sum(r[5] for r in top)))
        last = (w["gw"], [(r[1], r[2], r[3], r[5]) for r in top])
    return {"model": rec.get("model"), "weeks": weeks, "last": last}


def _better(now, before, lower_is_better, unit=""):
    """'getting better (x, was y)' or worse or level, in plain words."""
    if now is None or before is None:
        return ""
    diff = now - before
    if abs(diff) < 1e-9:
        return "level with before"
    good = diff < 0 if lower_is_better else diff > 0
    return f"{'getting better' if good else 'getting worse'} ({_fmt(now)}{unit}, was {_fmt(before)}{unit})"


def _fmt(x):
    return f"{x:.4f}" if abs(x) < 0.1 else f"{x:.2f}"


def _pooled(weeks):
    """The average right of 11 over (Monday, line-ups, average) weeks, each line-up counting once."""
    n = sum(w[1] for w in weeks)
    return sum(w[1] * w[2] for w in weeks) / n if n else None


def model_parts(models):
    """Each model's part: [(key, headline lines, detail lines)]. The text email gives both; the
    HTML gives the headline and then the chart for `key` in place of the detail."""
    parts = []
    scores = (models or {}).get("scores")
    if scores:
        month, n, ours, books, right, books_right = scores[-1]
        gap = ours - books
        head = [f"Scores model, {_month(month)} so far ({n:,} matches with prices): "
                f"{'behind' if gap > 0 else 'ahead of'} the bookmakers by {abs(gap):.4f} log loss; "
                f"right result {right:.1%} against their {books_right:.1%}"]
        if len(scores) > 1:
            before = scores[-2][2] - scores[-2][3]
            head.append("Against the bookmakers: " + (
                f"closer than {_month(scores[-2][0])} ({gap:+.4f}, was {before:+.4f})" if gap < before else
                f"further away than {_month(scores[-2][0])} ({gap:+.4f}, was {before:+.4f})" if gap > before else
                f"the same as {_month(scores[-2][0])}"))
        parts.append(("scores", head, ["  every month (gap: lower is closer; minus means ahead): " + ", ".join(
            f"{_month(m, short=True)} {o - b:+.4f}" for m, _, o, b, _, _ in scores)]))
    else:
        parts.append((None, ["Scores model: no months with bookmakers' prices could be read."], []))
    lineups = (models or {}).get("lineups")
    if lineups and lineups["all"]:
        for key, name in (("pl", "Premier League"), ("all", "All clubs")):
            weeks = lineups[key]
            if not weeks:
                continue
            recent, before = weeks[-TREND_WEEKS:], weeks[-2 * TREND_WEEKS:-TREND_WEEKS]
            parts.append((f"lineups_{key}",
                          [f"Line-ups, {name}: {_pooled(recent):.2f} of 11 right over the last {len(recent)} weeks, "
                           + (_better(_pooled(recent), _pooled(before), False) or "too new to compare")
                           + f"; whole record {lineups[f'{key}_avg']:.2f} over {lineups[f'{key}_n']:,} team line-ups"],
                          ["  by week: " + ", ".join(f"{m.day} {m:%b} {a:.2f} ({n})" for m, n, a in weeks)]))
    else:
        parts.append((None, ["Line-ups: the record could not be read."], []))
    fantasy = (models or {}).get("fantasy")
    if fantasy and fantasy["weeks"]:
        weeks = fantasy["weeks"]
        gw, played, miss, said, scored = weeks[-1]
        last_gw, picks = fantasy["last"]
        parts.append(("fantasy",
                      [f"Fantasy, gameweek {gw}: players we expected to play missed by {miss:.2f} points on average"
                       + (f", {_better(miss, weeks[-2][2], True)}" if len(weeks) > 1 and miss is not None else "")
                       + f"; our top 10 picks: we said {said:.1f} points, they scored {scored}"],
                      ["  by gameweek (average miss, lower is better): "
                       + ", ".join(f"GW{w[0]} {w[2]:.2f}" for w in weeks if w[2] is not None),
                       f"  our top 10 for gameweek {last_gw} (said > scored): "
                       + ", ".join(f"{name} {xp:.1f} > {pts}" for name, _, xp, pts in picks)]))
    else:
        parts.append((None, ["Fantasy: no gameweek scored yet (scores come once FPL marks a gameweek final)."], []))
    return parts


def model_lines(models):
    """The text email's part on the models: each one's latest figure, its trend and its rows."""
    return ["How the models are doing"] + [line for _, head, detail in model_parts(models) for line in head + detail]


# ---------------------------------------------------------------------------------------------
# Lucky or unlucky (owner, 2026-12-29, after Hull): each Premier League club's goals this season
# against its expected goals, conceded and scored, so a run that the chances don't support shows
# before it ends. The xG is the site's own estimate from shots (site_clubs.XG_FROM_SHOTS), added up
# in the database: 20 short rows come back.

LUCK_TITLE = "Lucky or unlucky this season (Premier League)"
LUCK_NAMED = 3           # clubs named at each end
LUCK_MIN_GAMES = 5       # fewer than this says nothing yet
_SHOT_XG = ("greatest(0, %s::float8 * {0}.shots_inside_box + %s::float8 * {0}.shots_outside_box"
            " + %s::float8 * {0}.shots_on_goal + %s::float8 * coalesce({0}.blocked_shots, 0) + %s::float8)")
_SHOTS_KNOWN = ("{0}.shots_inside_box is not null and {0}.shots_outside_box is not null"
                " and {0}.shots_on_goal is not null")
LUCK_SQL = f"""
    select t.name, count(*),
           sum(case when f.home_team_id = s.team_id then f.away_goals else f.home_goals end),
           sum({_SHOT_XG.format('o')}),
           sum(case when f.home_team_id = s.team_id then f.home_goals else f.away_goals end),
           sum({_SHOT_XG.format('s')})
    from fixtures f
    join fixture_team_stats s on s.fixture_id = f.fixture_id
    join fixture_team_stats o on o.fixture_id = f.fixture_id and o.team_id <> s.team_id
    join teams t on t.team_id = s.team_id
    where f.league_id = %s
      and f.season = (select max(season) from league_seasons where league_id = %s and is_current)
      and f.status_short = any(%s) and f.home_goals is not null and f.away_goals is not null
      and {_SHOTS_KNOWN.format('s')} and {_SHOTS_KNOWN.format('o')}
    group by t.team_id, t.name"""


def luck_figures(conn):
    """[(club, games, conceded, xG conceded, scored, xG scored)], the luckiest defence first."""
    from .. import config
    from ..publish.site_clubs import XG_FROM_SHOTS
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute(LUCK_SQL, [*XG_FROM_SHOTS, *XG_FROM_SHOTS, PREMIER_LEAGUE, PREMIER_LEAGUE,
                                       list(config.FINISHED_STATUSES)]).fetchall()
    rows = [(name, int(n), int(ga), float(xga), int(gf), float(xgf)) for name, n, ga, xga, gf, xgf in rows]
    return sorted((r for r in rows if r[1] >= LUCK_MIN_GAMES), key=lambda r: (r[2] - r[3], r[0]))


def luck_parts(luck):
    """(headline lines, a line for each club), the luckiest defence first."""
    if luck is None:
        return ["The clubs' goals and xG couldn't be read this morning."], []
    if not luck:
        return [f"No club has played {LUCK_MIN_GAMES} games with shot counts yet."], []
    said = lambda rows, goals, xg: ", ".join(f"{r[0]} ({r[goals]} from {r[xg]:.1f} xG)" for r in rows)
    lucky = lambda rows, sign, goals, xg: [r for r in rows if sign * (r[goals] - r[xg]) > 0][:LUCK_NAMED]
    attack = sorted(luck, key=lambda r: (r[5] - r[4], r[0]))
    head = [f"{name}: {said(rows, goals, xg)}" for name, rows, goals, xg in (
        ("Lucky at the back, likely to concede more", lucky(luck, -1, 2, 3), 2, 3),
        ("Unlucky at the back, likely to concede fewer", lucky(luck[::-1], 1, 2, 3), 2, 3),
        ("Lucky in front of goal, likely to score fewer", lucky(attack, 1, 4, 5), 4, 5),
        ("Unlucky in front of goal, likely to score more", lucky(attack[::-1], -1, 4, 5), 4, 5)) if rows]
    return head, [f"  {name} ({n} games): conceded {ga}, xG {xga:.1f} ({ga - xga:+.1f}); "
                  f"scored {gf}, xG {xgf:.1f} ({gf - xgf:+.1f})" for name, n, ga, xga, gf, xgf in luck]


def luck_lines(luck):
    head, detail = luck_parts(luck)
    return [LUCK_TITLE, *head, *detail]


def luck_html(luck):
    """The part as HTML: the headlines, then every club in a table, the luckiest defence first."""
    head, _ = luck_parts(luck)
    out = f'<h3 style="margin:18px 0 6px">{htmllib.escape(LUCK_TITLE)}</h3>'
    out += "".join(f'<div style="margin-top:6px">{htmllib.escape(h)}</div>' for h in head)
    if not luck:
        return out
    cell = lambda x, style="": f'<td style="padding:2px 8px 2px 0;font-size:12px;text-align:right;{style}">{x}</td>'
    gap = lambda x, good: cell(f"{x:+.1f}", f"color:{GOOD if good else BAD}")
    rows = "".join(f'<tr><td style="padding:2px 8px 2px 0;font-size:12px">{htmllib.escape(name)}</td>'
                   f'{cell(ga)}{cell(f"{xga:.1f}")}{gap(ga - xga, ga <= xga)}'
                   f'{cell(gf)}{cell(f"{xgf:.1f}")}{gap(gf - xgf, gf >= xgf)}</tr>'
                   for name, _, ga, xga, gf, xgf in luck)
    heads = "".join(f'<td style="padding-right:8px;font-size:11px;color:#888;text-align:right">{h}</td>'
                    for h in ("Conceded", "xG", "Gap", "Scored", "xG", "Gap"))
    return (out + '<table cellpadding="0" cellspacing="0" style="border-collapse:collapse;margin-top:8px">'
            f'<tr><td style="font-size:11px;color:#888">Club</td>{heads}</tr>{rows}</table>'
            f'<p style="margin:4px 0;{SMALL}">Green = luck has helped, red = it has hurt. xG is our estimate from shots. '
            'Good or bad keeping and finishing can be a small part of a gap.</p>')


def _month(m, short=False):
    d = date(int(m[:4]), int(m[5:7]), 1)
    return f"{d:%b}" if short else f"{d:%B %Y}"


# The HTML email: the same lines, with a line chart under each model: a PNG attached inline
# (cid:, line_chart.py), the axis ends and figures in HTML round it (Gmail shows no SVG)
GOOD, BAD, GREY = "#1f8a4c", "#c0392b", "#8a8f98"
SMALL = "font-size:12px;color:#666"


def _line_chart(title, images, cid, values, labels, texts, *, fmt, ref=None, ref_text="", colours=None, note=""):
    """A chart's HTML: the title, the y axis's top and bottom beside the image, the first and last
    label under it, and each point's figures in a small table. The PNG goes into `images` as
    (cid, bytes)."""
    low, high = line_chart.axis(values, ref)
    images.append((cid, line_chart.line_png(values, low=low, high=high, ref=ref, colours=colours)))
    figures = "".join(f'<tr><td style="padding:1px 10px 1px 0;white-space:nowrap;{SMALL}">{htmllib.escape(l)}</td>'
                      f'<td style="padding:1px 0;font-size:12px;white-space:nowrap">{htmllib.escape(t)}</td></tr>'
                      for l, t in zip(labels, texts))
    return (f'<p style="margin:14px 0 4px;font-weight:bold">{htmllib.escape(title)}</p>'
            '<table cellpadding="0" cellspacing="0" style="border-collapse:collapse">'
            f'<tr><td style="vertical-align:top;padding-right:6px;text-align:right;{SMALL}">{format(high, fmt)}</td>'
            f'<td rowspan="2"><img src="cid:{cid}" width="520" height="150" alt="{htmllib.escape(title)}" '
            'style="display:block;width:100%;max-width:520px;height:auto;border:0"></td></tr>'
            f'<tr><td style="vertical-align:bottom;padding-right:6px;text-align:right;{SMALL}">{format(low, fmt)}</td></tr>'
            f'<tr><td></td><td><table width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td style="{SMALL}">{htmllib.escape(labels[0])}</td>'
            f'<td style="{SMALL};text-align:right">{htmllib.escape(labels[-1])}</td></tr></table></td></tr></table>'
            + (f'<p style="margin:4px 0;{SMALL}">- - - {htmllib.escape(ref_text)}</p>' if ref_text else "")
            + (f'<p style="margin:4px 0;{SMALL}">{htmllib.escape(note)}</p>' if note else "")
            + f'<table cellpadding="0" cellspacing="0" style="border-collapse:collapse;margin-top:4px">{figures}</table>')


def model_charts(models, images=None):
    """{part key: chart HTML}, keyed as model_parts names them; each chart's PNG is added to
    `images` as (cid, bytes) for the email to attach inline."""
    images = [] if images is None else images
    parts = {}
    scores = (models or {}).get("scores")
    if scores:
        gaps = [o - b for _, _, o, b, _, _ in scores]
        parts["scores"] = _line_chart(
            "Scores model against the bookmakers, by month", images, "scores",
            gaps, [_month(m) for m, *_ in scores],
            [f"{'behind' if g > 0 else 'ahead'} {abs(g):.4f}  |  us {r:.1%}, them {br:.1%}"
             for (m, _, _, _, r, br), g in zip(scores, gaps)],
            fmt="+.4f", ref=0.0, ref_text="level with the bookmakers",
            colours=[BAD if g > 0 else GOOD for g in gaps],
            note="Line = how far behind the bookmakers (log loss). Lower is better; under the dashed line is ahead.")
    lineups = (models or {}).get("lineups")
    if lineups:
        for key, name in (("pl", "Premier League"), ("all", "All clubs")):
            weeks = lineups[key]
            if weeks:
                avg = lineups[f"{key}_avg"]
                parts[f"lineups_{key}"] = _line_chart(
                    f"Predicted line-ups, {name}: starters right, by week", images, f"lineups_{key}",
                    [a for _, _, a in weeks], [f"w/c {m.day} {m:%b}" for m, _, _ in weeks],
                    [f"{a:.2f} of 11  ({n})" for _, n, a in weeks],
                    fmt=".2f", ref=avg, ref_text=f"the whole record's {avg:.2f}",
                    colours=[GOOD if a >= avg else GREY for _, _, a in weeks],
                    note="Higher is better. Green = above the whole record. (n) = team line-ups.")
    fantasy = (models or {}).get("fantasy")
    if fantasy and fantasy["weeks"]:
        weeks = [w for w in fantasy["weeks"] if w[2] is not None]
        if weeks:
            parts["fantasy"] = _line_chart(
                "Fantasy guesses: average miss per player, by gameweek", images, "fantasy",
                [w[2] for w in weeks], [f"GW{w[0]}" for w in weeks],
                [f"miss {miss:.2f}  |  top 10: said {said:.1f}, scored {scored}" for _, _, miss, said, scored in weeks],
                fmt=".2f", note="Players we expected to play (2+ points). Lower is better.")
        last_gw, picks = fantasy["last"]
        cells = "".join(f'<tr><td style="padding:2px 10px 2px 0;font-size:12px">{htmllib.escape(n)}</td>'
                        f'<td style="padding:2px 10px 2px 0;font-size:12px;color:#666">{htmllib.escape(p or "")}</td>'
                        f'<td style="padding:2px 10px 2px 0;font-size:12px">{xp:.1f}</td>'
                        f'<td style="padding:2px 0;font-size:12px;color:{GOOD if pts >= xp else BAD}">{pts}</td></tr>'
                        for n, p, xp, pts in picks)
        parts["fantasy"] = parts.get("fantasy", "") + (f'<p style="margin:14px 0 4px;font-weight:bold">Our top 10 for gameweek {last_gw}</p>'
                     '<table cellpadding="0" cellspacing="0" style="border-collapse:collapse">'
                     '<tr><td style="font-size:11px;color:#888">Player</td><td></td>'
                     '<td style="padding-right:10px;font-size:11px;color:#888">We said</td><td style="font-size:11px;color:#888">Scored</td></tr>'
                     f'{cells}</table>')
    return parts


def compose_html(text, models, images=None, luck=()):
    """The email as HTML: the text's lines, with the models' part as each model's headline and
    its chart (the charts stand in for the text's rows of figures). The charts' PNGs are added to
    `images` as (cid, bytes)."""
    body, skipping = [], False
    charts = model_charts(models, images) if models is not None else {}
    for line in text.rstrip("\n").split("\n"):
        if line == "How the models are doing":
            body.append('<h3 style="margin:18px 0 6px">How the models are doing</h3>')
            for key, head, _ in model_parts(models):
                body += [f'<div style="margin-top:10px">{htmllib.escape(h)}</div>' for h in head]
                body.append(charts.get(key, ""))
            skipping = True
        elif line == LUCK_TITLE:
            body.append(luck_html(luck))
            skipping = True
        elif skipping:
            skipping = bool(line)        # the models' part, and the luck part, end at its blank line
            if not skipping:
                body.append('<div style="height:8px"></div>')
        elif line in ("The way in", "The last 7 days, against the 7 before", "Where people came from (last 7 days)"):
            body.append(f'<h3 style="margin:18px 0 6px">{htmllib.escape(line)}</h3>')
        elif not line:
            body.append('<div style="height:8px"></div>')
        else:
            body.append(f'<div>{htmllib.escape(line)}</div>')
    return ('<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'
            '<div style="font-family:-apple-system,Segoe UI,Arial,sans-serif;font-size:14px;line-height:1.45;'
            f'color:#222;max-width:640px">{"".join(body)}</div></body></html>')


def send(subject, text, *, api_key, to, html=None, images=(), post=requests.post):
    message = {"from": SENDER, "to": [to], "subject": subject, "text": text}
    if html:
        message["html"] = html
    if html and images:      # inline: the HTML shows each as <img src="cid:...">
        message["attachments"] = [{"filename": f"{cid}.png", "content": base64.b64encode(png).decode(),
                                   "content_type": "image/png", "content_id": cid} for cid, png in images]
    response = post(RESEND_EMAILS, json=message, headers={"Authorization": f"Bearer {api_key}"}, timeout=30)
    if response.status_code >= 300:
        raise RuntimeError(f"Resend refused the email (HTTP {response.status_code})")


def run(dry_run=False):
    from .db import connect

    to = (os.getenv("REPORT_TO") or "").strip()
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not dry_run and not (to and api_key):
        raise RuntimeError("REPORT_TO and RESEND_API_KEY must be set to send the report")
    day, start, end = yesterday()
    conn = connect()
    try:
        figures = database_figures(conn, start, end)
        owners = owner_ids(conn)
        try:
            sources = source_figures(conn, end)
        except Exception:   # this table is lost, not the email
            conn.rollback()
            sources = None
        try:
            models = model_figures(conn)
        except Exception:   # the models' part is lost, not the email (the logs are public: no detail)
            conn.rollback()
            models = {"scores": None, "lineups": None, "fantasy": None}
        try:
            luck = luck_figures(conn)
        except Exception:   # this part is lost, not the email
            conn.rollback()
            luck = None
    finally:
        conn.close()
    web = visits(start, end, token=(os.getenv("CLOUDFLARE_ANALYTICS_TOKEN") or "").strip(),
                 account=(os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip(),
                 site=(os.getenv("CLOUDFLARE_SITE_TAG") or "").strip())
    week = week_visits(end, token=(os.getenv("CLOUDFLARE_ANALYTICS_TOKEN") or "").strip(),
                       account=(os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip(),
                       site=(os.getenv("CLOUDFLARE_SITE_TAG") or "").strip())
    pages = page_views(end, token=(os.getenv("CLOUDFLARE_ANALYTICS_TOKEN") or "").strip(),
                       account=(os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip(),
                       site=(os.getenv("CLOUDFLARE_SITE_TAG") or "").strip())
    planner = planner_views(end, token=(os.getenv("CLOUDFLARE_ANALYTICS_TOKEN") or "").strip(),
                            account=(os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip(),
                            site=(os.getenv("CLOUDFLARE_SITE_TAG") or "").strip())
    bots = browser_views(start, end, token=(os.getenv("CLOUDFLARE_ANALYTICS_TOKEN") or "").strip(),
                         account=(os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip(),
                         site=(os.getenv("CLOUDFLARE_SITE_TAG") or "").strip())
    stripe_key = (os.getenv("STRIPE_REPORT_KEY") or "").strip()
    carts = checkouts(start, end, key=stripe_key, owners=owners)
    subject, text = compose(day, figures, web, week, pages, carts, stripe=bool(stripe_key), models=models,
                            planner=planner, sources=sources, bots=bots, luck=luck)
    images = []
    html = compose_html(text, models, images, luck)
    if dry_run:
        print(subject, text, sep="\n\n")
        return
    send(subject, text, api_key=api_key, to=to, html=html, images=images)
    # Nothing else: the logs are public
    print("Report sent" + ("" if web else " (without visits: Cloudflare couldn't be read)")
          + ("" if week else " (without the week's visits: Cloudflare couldn't be read)")
          + ("" if pages else " (without the page views: Cloudflare couldn't be read)")
          + ("" if carts or not stripe_key else " (without the checkouts: Stripe couldn't be read)"))
