"""The news email (T-124, db/migrations/20261207_btm_challenges.sql, owner's decision 2026-12-07): the
news of a Beat the Model player's own games: someone joined one of their private leagues, or someone
took their challenge.

    python -m thecornerfc game-news            # send what is due today
    python -m thecornerfc game-news --dry-run  # say what would be sent, send and write nothing

Folded into the round and results emails (T-129, owner's decision 2026-12-07: nobody gets more than one
email a round): they tell the news since the player's last email (game_lines.news_sql). This email goes
on its own only when news has waited HOLD with no email to tell it (an international break, or a
player who neither plays nor gets the round email), so a player gets it at most once a week.

A service message about the player's own leagues and challenges, never an invitation to play. Its
unsubscribe is the results email's (email_results: one switch for the emails about your games).

Runs each morning from .github/workflows/daily-report.yml after the round and results emails, with
whatever room they left under the daily cap, and never past MONTH_CAP emails to players in a calendar
month, so Resend's free 3,000 a month holds with room for sign-up and reset emails (cost-checker
2026-12-07). The logs are public: counts only.
"""
import logging
import os
from datetime import datetime, timedelta, timezone

import requests

from .. import config
from . import email_layout as layout
from .game_lines import NEWS_FOR, news_sql, sentence
from .results_email import unsubscribe_link
from .round_email import DAILY_CAP, SITE, send, sent_today

log = logging.getLogger(__name__)
MONTH_CAP = 2300        # of Resend's 3,000 a month: the rest for sign-up, reset and the owner's emails
HOLD = timedelta(days=7)    # news waits this long for a round or results email to tell it

# The players something happened to in the last NEWS_FOR, confirmed and not anonymous
CANDIDATES = """
select u.id from auth.users u
where u.email is not null and u.email_confirmed_at is not null and not coalesce(u.is_anonymous, false)
  and (u.id in (select m.user_id from public.btm_league_members m
                join public.btm_league_members j on j.league_id = m.league_id and j.user_id <> m.user_id
                where j.joined_at > %(now)s - %(news_for)s and j.joined_at > m.joined_at)
       or u.id in (select r.challenger from public.btm_rivals r where r.taken_at > %(now)s - %(news_for)s))"""
TOKENS = f"""
insert into public.email_results (user_id)
{CANDIDATES}
on conflict (user_id) do nothing"""
# The untold news of each player whose oldest untold news has waited HOLD: [user, email, token, their
# name, kind, league, who], oldest first
EVENTS = news_sql(CANDIDATES) + """
select e.user_id, u.email, er.token, me.display_name, e.kind, e.about, e.who
from events e
join auth.users u on u.id = e.user_id
join public.email_results er on er.user_id = e.user_id and not er.off
left join public.btm_players me on me.user_id = e.user_id
where e.user_id in (select user_id from events group by user_id having min(at) <= %(now)s - %(hold)s)
order by e.user_id, e.at"""
MONTH_SENT = """
select (select count(*) from public.email_sends where sent_at >= %(start)s)
     + (select count(*) from public.email_results_sends where sent_at >= %(start)s)
     + (select count(*) from public.email_news_sends where sent_at >= %(start)s)"""



def month_sent(conn, start):
    """Emails the jobs sent to players since start (the month's first day): the round, results,
    season, news, site-news and deadline-day list emails, which share MONTH_CAP."""
    (n,) = conn.execute(MONTH_SENT, {"start": start}).fetchone()
    for table in ("email_site_news_sends", "xi_email_sends"):
        (ready,) = conn.execute(f"select to_regclass('public.{table}')").fetchone()
        if ready:
            (m,) = conn.execute(f"select count(*) from public.{table} where sent_at >= %(start)s",
                                {"start": start}).fetchone()
            n += m
    return n


WHY = "This is news about your own games in Beat the Model: your private leagues and your challenges."


def subject_of(events):
    if len(events) == 1:
        kind, about, who = events[0]
        return (f"{who or 'A new player'} joined {about}" if kind == "league" else
                f"{who or 'A friend'} took your challenge")
    return "News from your Beat the Model games"


def compose(name, token, events):
    """Subject, text, HTML and unsubscribe address for one player's [(kind, league, who)]."""
    unsubscribe = unsubscribe_link(token)
    subject = subject_of(events)
    said = [sentence(*e) for e in events]
    leagues = f"{SITE}/beat-the-model?game=leagues"
    text = "\n".join([f"Hi {name or 'there'},", "", *said, "", f"Your leagues: {leagues}", "", WHY,
                      f"Stop these emails: {unsubscribe}"])
    blocks = [layout.paragraph(f"Hi {name or 'there'},"), *(layout.paragraph(s) for s in said),
              layout.button("See your leagues", leagues)]
    html = layout.page(title=subject, preheader=said[0], headline=subject, blocks=blocks, footer=[WHY],
                       unsubscribe=unsubscribe)
    return subject, text, html, unsubscribe


def group(rows):
    """[(user, email, token, name, [(kind, league, who)])] from the event rows, a player's in order."""
    out = {}
    for user, email, token, name, kind, about, who in rows:
        out.setdefault(user, (user, email, token, name, []))[4].append((kind, about, who))
    return list(out.values())


def run(dry_run=False, now=None, conn=None, post=requests.post):
    now = now or datetime.now(timezone.utc)
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not dry_run:
        if not api_key:
            raise RuntimeError("RESEND_API_KEY must be set to send the news email")
        config.require_db_write("send the news email")
    own = conn is None
    if own:
        from .db import connect
        conn = connect()
    try:
        (ready,) = conn.execute("select to_regclass('public.email_news_sends')").fetchone()
        if ready is None:
            print("News email: db/migrations/20261207_btm_challenges.sql isn't applied; nothing sent")
            return 0
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month = month_sent(conn, start.replace(day=1))
        room = max(0, min(DAILY_CAP - sent_today(conn, start), MONTH_CAP - month))
        if not dry_run:
            conn.execute(TOKENS, {"now": now, "news_for": NEWS_FOR})
            conn.commit()
        players = group(conn.execute(EVENTS, {"now": now, "news_for": NEWS_FOR, "hold": HOLD}).fetchall())
        held = max(0, len(players) - room)
        players = players[:room]
        if held:
            print(f"News email: {held} held back by the cap ({month} emails to players this month, "
                  f"{MONTH_CAP} at most): the rest tomorrow")
        if dry_run:
            print(f"News email: {len(players)} due today (room for {room}); dry run, nothing sent")
            return 0
        sent = failed = 0
        for user, email, token, name, events in players:
            subject, text, html, unsubscribe = compose(name, token, events)
            try:
                send(email, subject, text, unsubscribe, f"game-news/{user}/{now:%Y-%m-%d}", api_key=api_key,
                     html=html, post=post)
            except Exception as exc:     # one refused address doesn't stop the rest
                failed += 1
                log.warning("News email not sent to one account: %s", type(exc).__name__)
                continue
            try:
                # the run's time, so the next one looks back to exactly here
                conn.execute("insert into public.email_news_sends (user_id, sent_at) values (%s, %s) on conflict do nothing",
                             [user, now])
                conn.commit()
            except Exception as exc:     # (an account deleted mid-run: the error's detail holds its id)
                conn.rollback()
                log.warning("News email sent but not logged for one account: %s", type(exc).__name__)
            sent += 1
        print(f"News email: {sent} sent, {failed} failed")
        if failed and not sent:
            raise RuntimeError("News email: every send failed")
        return sent
    finally:
        if own:
            conn.close()
