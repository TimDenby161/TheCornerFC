"""The owner's morning email: yesterday's visits, new accounts and paid subscribers, and the way
in: how far the last 7 days' new accounts got (confirmed, played, joined a league, paid), yesterday
in Beat the Model, the week's views of the pages that lead to an account (T-120), and the checkouts
opened yesterday and in the last 7 days, finished or not (T-134).

    python -m thecornerfc report            # read the figures and email them
    python -m thecornerfc report --dry-run  # read them and print the email, send nothing

Runs from .github/workflows/daily-report.yml on main. The repository and its Actions logs are
public, so the figures go only into the email: a real run prints nothing but whether it was sent.
It reads production (one connection, read-only statements), asks Cloudflare's Web Analytics for
yesterday's visits and Stripe for the week's checkout sessions (a read-only key), and sends one
email through Resend. It writes nothing and calls no feed.
"""
import os
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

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
    return {"new_accounts": new, "new_confirmed": confirmed, "accounts": accounts, "yours": mine,
            "paid": paid, "monthly": monthly, "yearly": yearly, "cancelling": cancelling,
            "paid_changed": changed, "trials": trials, "trials_changed": trials_changed, "week_accounts": week, "prev_accounts": prev,
            "funnel": tuple(funnel), "play": tuple(play)}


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


def compose(day, figures, web, week=None, pages=None, carts=None, stripe=True):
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
        *_way_in_lines(figures, pages, carts, stripe),
        "",
        "Visits and page views are Cloudflare Web Analytics' figures (sampled). Your own visits",
        "count too. Your own accounts are left out of the account and subscriber figures.",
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


def send(subject, text, *, api_key, to, post=requests.post):
    response = post(RESEND_EMAILS, json={"from": SENDER, "to": [to], "subject": subject, "text": text},
                    headers={"Authorization": f"Bearer {api_key}"}, timeout=30)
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
    stripe_key = (os.getenv("STRIPE_REPORT_KEY") or "").strip()
    carts = checkouts(start, end, key=stripe_key, owners=owners)
    subject, text = compose(day, figures, web, week, pages, carts, stripe=bool(stripe_key))
    if dry_run:
        print(subject, text, sep="\n\n")
        return
    send(subject, text, api_key=api_key, to=to)
    # Nothing else: the logs are public
    print("Report sent" + ("" if web else " (without visits: Cloudflare couldn't be read)")
          + ("" if week else " (without the week's visits: Cloudflare couldn't be read)")
          + ("" if pages else " (without the page views: Cloudflare couldn't be read)")
          + ("" if carts or not stripe_key else " (without the checkouts: Stripe couldn't be read)"))
