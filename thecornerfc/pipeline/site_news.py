"""The site-news email (T-127, db/migrations/20261207_site_news.sql, owner's decision 2026-12-07): news
of new features and tips, to the accounts that asked for it (an unticked box at sign-up, a switch on
the Account page). Marketing, so never to anyone who didn't ask.

    python -m thecornerfc site-news            # send what is due today
    python -m thecornerfc site-news --dry-run  # say what would be sent, send and write nothing

An issue is a text file in site-news/ named YYYY-MM-DD-short-name.txt, written with the owner and
sent by putting it on main (the date is when it may start going):

    Subject: The subject line
    Headline: The big line at the top
    Button: See it | https://thecornerfc.com/beat-the-model

    A paragraph.

    Another paragraph.

The newest issue dated today or up to 14 days before goes to each account that asked and hasn't had
it, once each. Runs each morning from .github/workflows/daily-report.yml, last, with whatever room
the other emails left under the daily cap and the monthly cap (game_news.MONTH_CAP), so a long list
goes over a few mornings. The logs are public: counts only.
"""
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

from .. import config
from . import email_layout as layout
from .game_news import MONTH_CAP, month_sent
from .round_email import DAILY_CAP, SITE, send, sent_today

log = logging.getLogger(__name__)
ISSUES = Path(__file__).resolve().parents[2] / "site-news"
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-[a-z0-9-]{1,60}$")
GOES_FOR = timedelta(days=14)

# Accounts that ticked the box at sign-up, recorded on first sight (as now: an account can change its
# own sign-up details later)
TOKENS = """
insert into public.email_site_news (user_id, subscribed, changed_at, how)
select u.id, true, now(), 'signup' from auth.users u
where (u.raw_user_meta_data->>'news_email') = 'true'
  and u.email is not null and u.email_confirmed_at is not null and not coalesce(u.is_anonymous, false)
on conflict (user_id) do nothing"""
RECIPIENTS = """
select u.id, u.email, e.token
from public.email_site_news e
join auth.users u on u.id = e.user_id
where e.subscribed and u.email is not null and u.email_confirmed_at is not null
  and not coalesce(u.is_anonymous, false)
  and not exists (select 1 from public.email_site_news_sends s where s.user_id = e.user_id and s.issue = %(issue)s)
order by e.changed_at
limit %(limit)s"""

WHY = "You're getting this because you asked for news from TheCorner FC."


class IssueError(ValueError):
    pass


def parse(text):
    """An issue file as {subject, headline, button: (label, url) or None, paragraphs}."""
    head, _, body = text.replace("\r\n", "\n").strip().partition("\n\n")
    fields = {}
    for line in head.splitlines():
        key, sep, value = line.partition(":")
        if not sep or key.strip().lower() not in ("subject", "headline", "button"):
            raise IssueError(f"not a heading line: {line[:40]!r}")
        fields[key.strip().lower()] = value.strip()
    if not fields.get("subject"):
        raise IssueError("no Subject")
    button = None
    if fields.get("button"):
        label, sep, url = fields["button"].partition("|")
        url = url.strip()
        if not sep or not label.strip() or not (url == SITE or url.startswith(SITE + "/")):
            raise IssueError("Button must be 'label | https://thecornerfc.com/...'")
        button = (label.strip(), url)
    paragraphs = [" ".join(p.split()) for p in body.split("\n\n") if p.strip()]
    if not paragraphs:
        raise IssueError("no paragraphs")
    return {"subject": fields["subject"], "headline": fields.get("headline") or fields["subject"],
            "button": button, "paragraphs": paragraphs}


def due(today, folder=ISSUES):
    """(issue name, issue) for the newest issue dated today or up to GOES_FOR before, or None."""
    best = None
    for path in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        m = NAME.match(path.stem)
        if not m:
            raise IssueError(f"{path.name}: name it YYYY-MM-DD-short-name.txt")
        when = date.fromisoformat(m.group(1))
        if when <= today and today - when <= GOES_FOR and (best is None or path.stem > best.stem):
            best = path
    return (best.stem, parse(best.read_text())) if best else None


def unsubscribe_link(token):
    return f"{SITE}/email/unsubscribe?t={token}&k=news"


def compose(issue, token):
    """Subject, text, HTML and unsubscribe address for one recipient."""
    unsubscribe = unsubscribe_link(token)
    lines = [issue["headline"], "", *(p for para in issue["paragraphs"] for p in (para, ""))]
    if issue["button"]:
        lines += [f"{issue['button'][0]}: {issue['button'][1]}", ""]
    lines += [WHY, f"Stop these emails: {unsubscribe}", "Or switch them off on your Account page."]
    blocks = [layout.paragraph(p) for p in issue["paragraphs"]]
    if issue["button"]:
        blocks.append(layout.button(*issue["button"]))
    html = layout.page(title=issue["subject"], preheader=issue["paragraphs"][0], headline=issue["headline"],
                       blocks=blocks, footer=[WHY, "You can also switch it off on your Account page."],
                       unsubscribe=unsubscribe)
    return issue["subject"], "\n".join(lines), html, unsubscribe


def run(dry_run=False, now=None, conn=None, post=requests.post, folder=ISSUES):
    now = now or datetime.now(timezone.utc)
    hit = due(now.date(), folder)     # a badly written issue stops here, before anything is sent
    if not hit:
        print("Site news: no issue due; nothing sent")
        return 0
    name, issue = hit
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not dry_run:
        if not api_key:
            raise RuntimeError("RESEND_API_KEY must be set to send the site news")
        config.require_db_write("send the site news")
    own = conn is None
    if own:
        from .db import connect
        conn = connect()
    try:
        (ready,) = conn.execute("select to_regclass('public.email_site_news_sends')").fetchone()
        if ready is None:
            print("Site news: db/migrations/20261207_site_news.sql isn't applied; nothing sent")
            return 0
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        room = max(0, min(DAILY_CAP - sent_today(conn, start), MONTH_CAP - month_sent(conn, start.replace(day=1))))
        if not dry_run:
            conn.execute(TOKENS)
            conn.commit()
        rows = conn.execute(RECIPIENTS, {"issue": name, "limit": room}).fetchall()
        if dry_run:
            print(f"Site news {name}: {len(rows)} due today (room for {room}); dry run, nothing sent")
            subject, text, _, _ = compose(issue, "<token>")
            print(subject, text, sep="\n\n")
            return 0
        sent = failed = 0
        for user, email, token in rows:
            subject, text, html, unsubscribe = compose(issue, token)
            try:
                send(email, subject, text, unsubscribe, f"site-news/{name}/{user}", api_key=api_key, html=html, post=post)
            except Exception as exc:     # one refused address doesn't stop the rest
                failed += 1
                log.warning("Site news not sent to one account: %s", type(exc).__name__)
                continue
            try:
                conn.execute("insert into public.email_site_news_sends (user_id, issue) values (%s, %s) on conflict do nothing",
                             [user, name])
                conn.commit()
            except Exception as exc:     # (an account deleted mid-run: the error's detail holds its id)
                conn.rollback()
                log.warning("Site news sent but not logged for one account: %s", type(exc).__name__)
            sent += 1
        (wanted,) = conn.execute("select count(*) from public.email_site_news where subscribed").fetchone()
        print(f"Site news {name}: {sent} sent, {failed} failed, {wanted} accounts asked for it"
              + ("; the rest tomorrow (cap)" if room and len(rows) == room else ""))
        last_day = now.date() - date.fromisoformat(name[:10]) >= GOES_FOR
        if room and len(rows) == room and last_day:     # cost-checker 2026-12-07
            print("Site news: this issue's 14 days are over with accounts still unsent. Reaching everyone "
                  "needs Resend's paid plan (about $20 a month): the owner's decision")
        if failed and not sent:
            raise RuntimeError("Site news: every send failed")
        return sent
    finally:
        if own:
            conn.close()
