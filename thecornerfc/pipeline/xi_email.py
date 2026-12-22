"""The deadline-day email list (db/migrations/20261222_xi_email_and_sources.sql, Site/XiEmail.cs):
addresses left in the box on the home page, Predicted line-ups and Beat the Model, signed in or not.

    python -m thecornerfc xi-email                 # confirmations, then the round's XIs if due
    python -m thecornerfc xi-email --confirm-only  # only the confirmations (the FPL job, 3 times a day)
    python -m thecornerfc xi-email --dry-run       # say what would be sent, send and write nothing

Double opt-in (UK PECR/GDPR): a new address gets one email with a link to a page whose button
confirms it (a mail scanner opening the link confirms nothing), and nothing else until then. An
address not confirmed within UNCONFIRMED_DAYS is deleted. A confirmed address gets, about 24 hours
before each FPL deadline (the round's first kick-off less 90 minutes), two free predicted XIs (the
two matches whose predicted elevens rate highest together) and the round's other matches locked,
with a 7-day free trial link. Every email has an unsubscribe link (/email/unsubscribe?k=xi) and the
one-click headers.

Runs from .github/workflows/daily-report.yml (06:30 UTC) and, for confirmations only, the FPL job
(fpl.yml, 07:00, 13:00 and 19:00 UTC), on main. Shares the other emails' DAILY_CAP of Resend's free
100 a day and the monthly cap (round_email.sent_today and game_news.month_sent count xi_email_sends), and sends at most CONFIRM_CAP
confirmations a day so the box can't be used to send many. The repository's logs are public, so it
prints counts only, never an address.
"""
import html
import logging
import os
from datetime import datetime, timedelta, timezone

import requests

from .. import config
from . import email_layout as layout
from .game_news import MONTH_CAP, month_sent
from .round_email import DAILY_CAP, NEXT_ROUND, SITE, UK, send, sent_today

log = logging.getLogger(__name__)
CONFIRM_CAP = 20
UNCONFIRMED_DAYS = 14
DEADLINE_BEFORE = timedelta(minutes=90)        # FPL's deadline: 90 minutes before the round's first kick-off
SEND_FROM, SEND_UNTIL = timedelta(hours=13), timedelta(hours=37)   # one daily run lands in this window
FREE = 2
WARN_AT = 500
TRIAL = f"{SITE}/account?view=subscribe&src=email"
LINEUPS = f"{SITE}/predicted-lineups?src=email"
XI_ORDER = ["GK", "RB", "RWB", "CB", "LB", "LWB", "DM", "CM", "RM", "LM", "AM", "RW", "LW", "ST"]
WHY = "You're getting this because you asked for the predicted XIs before each FPL deadline on thecornerfc.com."

ROUND = r"substring(m.data->>3, '(\d+)\s*$')::integer"

# The round's matches, biggest first: the two predicted elevens' ratings added together
MATCHES = f"""
select m.fixture_id, m.kickoff, h.name, a.name,
       coalesce(rh.predicted_xi_rating, 0) + coalesce(ra.predicted_xi_rating, 0) as size
from site.matches m
join public.teams h on h.team_id = m.home_id
join public.teams a on a.team_id = m.away_id
left join public.fixture_team_ratings rh on rh.fixture_id = m.fixture_id and rh.team_id = m.home_id
left join public.fixture_team_ratings ra on ra.fixture_id = m.fixture_id and ra.team_id = m.away_id
where m.league_id = 39 and m.kickoff > now() and {ROUND} = %(round)s
  and public.btm_season_of(m.kickoff) = %(season)s
  and (m.status is null or m.status not in ('PST', 'CANC', 'ABD', 'AWD', 'WO'))
order by size desc, m.kickoff, m.fixture_id"""

XIS = """
select pl.fixture_id, pl.team_id = m.home_id as home, p.name, pl.position, pl.player_rank
from public.predicted_lineups pl
join public.players p using (player_id)
join site.matches m on m.fixture_id = pl.fixture_id
where pl.fixture_id = any(%s)"""

PENDING = """
select l.id, l.email, l.token from public.xi_email_list l
where l.confirm_sent_at is null and l.unsubscribed_at is null
order by l.created_at limit %(limit)s"""

RECIPIENTS = """
select l.id, l.email, l.token from public.xi_email_list l
where l.confirmed_at is not null and l.unsubscribed_at is null
  and not exists (select 1 from public.xi_email_sends s where s.list_id = l.id and s.what = %(what)s)
order by l.confirmed_at limit %(limit)s"""

FORGET = f"""
delete from public.xi_email_list
where confirmed_at is null and unsubscribed_at is null
  and created_at < now() - interval '{UNCONFIRMED_DAYS} days'"""


def unsubscribe_link(token):
    return f"{SITE}/email/unsubscribe?t={token}&k=xi"


def confirm_link(token):
    return f"{SITE}/email/xi?t={token}"


def due(next_round, now):
    """(season, round, deadline) when the next round's FPL deadline is SEND_FROM to SEND_UNTIL away."""
    if not next_round or next_round[2] is None:
        return None
    season, rnd, first = next_round
    deadline = first - DEADLINE_BEFORE
    return (season, rnd, deadline) if SEND_FROM < deadline - now <= SEND_UNTIL else None


def when(t):
    local = t.astimezone(UK)
    return f"{local:%A} {local.day} {local:%B} at {local:%H:%M}".replace(" at 00:00", "")


def eleven(rows):
    """'Raya; White, Saliba, Gabriel, Timber; ...': the XI by line, goalkeeper first."""
    order = {p: i for i, p in enumerate(XI_ORDER)}
    lines, last = [], None
    for name, position, _rank in sorted(rows, key=lambda r: (order.get(r[1], 99), -(r[2] or 0), r[0] or "")):
        line = "G" if position == "GK" else "D" if position in XI_ORDER[1:6] else "M" if position in XI_ORDER[6:11] else "F"
        if line != last:
            lines.append([])
            last = line
        lines[-1].append(html.unescape(name or ""))
    return "; ".join(", ".join(group) for group in lines)


def round_xis(conn, season, rnd):
    """([(home, away, kickoff, home XI, away XI)] for the FREE biggest matches with both elevens,
    [(home, away, kickoff)] for the rest)."""
    matches = conn.execute(MATCHES, {"season": season, "round": rnd}).fetchall()
    if not matches:
        return [], []
    sides = {}
    for fixture, home, name, position, rank in conn.execute(XIS, [[m[0] for m in matches]]).fetchall():
        sides.setdefault((fixture, bool(home)), []).append((name, position, rank))
    free, locked = [], []
    for fixture, kickoff, home, away, _size in matches:
        h, a = sides.get((fixture, True), []), sides.get((fixture, False), [])
        if len(free) < FREE and len(h) == 11 and len(a) == 11:
            free.append((html.unescape(home), html.unescape(away), kickoff, eleven(h), eleven(a)))
        else:
            locked.append((html.unescape(home), html.unescape(away), kickoff))
    return free, locked


def compose_confirm(token):
    link = confirm_link(token)
    unsubscribe = unsubscribe_link(token)
    subject = "Confirm: predicted XIs before each FPL deadline"
    lines = ["Someone (we hope you) asked TheCorner FC to email this address two free predicted XIs "
             "about 24 hours before each FPL deadline.", "",
             f"Confirm here: {link}", "",
             "If it wasn't you, ignore this email: nothing more is sent unless the link is used."]
    page = layout.page(title=subject, preheader="One click and the predicted XIs come before each FPL deadline.",
                       headline="Confirm your email", blocks=[
                           layout.paragraph("Someone (we hope you) asked TheCorner FC to email this address two free "
                                            "predicted XIs about 24 hours before each FPL deadline."),
                           layout.button("Yes, email me the XIs", link),
                           layout.note("If it wasn't you, ignore this email: nothing more is sent unless the button is pressed.")],
                       footer=["You're getting this one email because this address was entered on thecornerfc.com."],
                       unsubscribe=unsubscribe)
    return subject, "\n".join(lines), page, unsubscribe


def compose_round(token, rnd, deadline, free, locked):
    unsubscribe = unsubscribe_link(token)
    subject = f"Round {rnd} predicted XIs: " + " and ".join(f"{h} v {a}" for h, a, *_ in free)
    lines = [f"The FPL deadline for round {rnd} is {when(deadline)} (UK time). "
             "Here are our predicted line-ups for the round's two biggest games:", ""]
    blocks = [layout.paragraph(f"The FPL deadline for round {rnd} is {when(deadline)} (UK time). "
                               "Here are our predicted line-ups for the round's two biggest games.")]
    for home, away, kickoff, hxi, axi in free:
        lines += [f"{home} v {away}, {when(kickoff)}", f"- {home}: {hxi}", f"- {away}: {axi}", ""]
        blocks += [layout.paragraph(f"{home} v {away}, {when(kickoff)}"), layout.bullets([(home, hxi), (away, axi)])]
    if locked:
        rest = ", ".join(f"{h} v {a}" for h, a, _ in locked)
        lines += [f"Locked: {rest}.", f"Every predicted XI, 7 days free: {TRIAL}", ""]
        blocks += [layout.note(f"Locked: {rest}."), layout.button("See every XI: 7 days free", TRIAL)]
    else:
        blocks.append(layout.button("See the predicted line-ups", LINEUPS))
        lines += [f"See the predicted line-ups: {LINEUPS}", ""]
    lines += [WHY, f"Stop these emails: {unsubscribe}"]
    page = layout.page(title=subject, preheader=f"Round {rnd} deadline {when(deadline)}: two free predicted XIs.",
                       headline=f"Round {rnd}: the predicted XIs", blocks=blocks, footer=[WHY], unsubscribe=unsubscribe)
    return subject, "\n".join(lines), page, unsubscribe


def _send_all(conn, rows, what, compose, api_key, post):
    sent = failed = 0
    for list_id, email, token in rows:
        subject, text, page, unsubscribe = compose(token)
        try:
            send(email, subject, text, unsubscribe, f"xi-email/{what}/{list_id}", api_key=api_key, html=page, post=post)
        except Exception as exc:     # one refused address doesn't stop the rest
            failed += 1
            log.warning("Deadline-day email not sent to one address: %s", type(exc).__name__)
            continue
        try:
            conn.execute("insert into public.xi_email_sends (list_id, what) values (%s, %s) on conflict do nothing",
                         [list_id, what])
            if what == "confirm":
                conn.execute("update public.xi_email_list set confirm_sent_at = now() where id = %s", [list_id])
            conn.commit()
        except Exception as exc:     # (an address deleted mid-run)
            conn.rollback()
            log.warning("Deadline-day email sent but not logged for one address: %s", type(exc).__name__)
        sent += 1
    return sent, failed


def run(dry_run=False, confirm_only=False, now=None, conn=None, post=requests.post):
    now = now or datetime.now(timezone.utc)
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not dry_run:
        if not api_key:
            raise RuntimeError("RESEND_API_KEY must be set to send the deadline-day emails")
        config.require_db_write("send the deadline-day emails")
    own = conn is None
    if own:
        from .db import connect
        conn = connect()
    try:
        (ready,) = conn.execute("select to_regclass('public.xi_email_list')").fetchone()
        if ready is None:
            print("Deadline-day email: db/migrations/20261222_xi_email_and_sources.sql isn't applied; nothing sent")
            return 0
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if not dry_run:
            forgotten = conn.execute(FORGET).rowcount
            conn.commit()
            if forgotten:
                print(f"Deadline-day email: {forgotten} unconfirmed addresses deleted after {UNCONFIRMED_DAYS} days")
        room = max(0, min(DAILY_CAP - sent_today(conn, start), MONTH_CAP - month_sent(conn, start.replace(day=1))))
        (confirms_today,) = conn.execute("select count(*) from public.xi_email_sends where what = 'confirm' and sent_at >= %s",
                                         [start]).fetchone()
        pending = conn.execute(PENDING, {"limit": max(0, min(room, CONFIRM_CAP - confirms_today))}).fetchall()
        if dry_run:
            print(f"Deadline-day email: {len(pending)} confirmations due (room for {room}); dry run, nothing sent")
        else:
            sent, failed = _send_all(conn, pending, "confirm", compose_confirm, api_key, post)
            if sent or failed:
                print(f"Deadline-day email: {sent} confirmations sent, {failed} failed")
            room = max(0, room - sent)
        if confirm_only:
            return 0
        hit = due(conn.execute(NEXT_ROUND).fetchone(), now)
        if not hit:
            print("Deadline-day email: no FPL deadline 13 to 37 hours away; no XIs sent")
            return 0
        season, rnd, deadline = hit
        free, locked = round_xis(conn, season, rnd)
        if len(free) < FREE:
            print(f"Deadline-day email: round {rnd} has fewer than {FREE} matches with both predicted XIs; none sent")
            return 0
        (wanted,) = conn.execute("select count(*) from public.xi_email_list where confirmed_at is not null "
                                 "and unsubscribed_at is null").fetchone()
        if wanted >= WARN_AT:
            print(f"Deadline-day email: {wanted} addresses confirmed. Past about 600 with the other emails, Resend's "
                  "free plan runs out (about $20 a month): the owner's decision")
        what = f"{season}-{rnd}"
        rows = conn.execute(RECIPIENTS, {"what": what, "limit": room}).fetchall()
        if dry_run:
            print(f"Deadline-day email for round {rnd}: {len(rows)} due (room for {room}); dry run, nothing sent")
            subject, text, _, _ = compose_round("<token>", rnd, deadline, free, locked)
            print(subject, text, sep="\n\n")
            return 0
        sent, failed = _send_all(conn, rows, what, lambda t: compose_round(t, rnd, deadline, free, locked), api_key, post)
        print(f"Deadline-day email for round {rnd}: {sent} sent, {failed} failed, {wanted} addresses confirmed"
              + ("; the deadline will pass before the rest (cap)" if room and len(rows) == room else ""))
        return 0
    finally:
        if own:
            conn.close()
