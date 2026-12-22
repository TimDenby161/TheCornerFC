"""The round email (T-116, db/migrations/20261130_round_email.sql): before each Premier League round,
one email to every account that asked for it: the round is open in Beat the Model (scores and
line-ups), how the player did in the last round against the model, and their place in the table.

    python -m thecornerfc round-email            # send what is due today
    python -m thecornerfc round-email --dry-run  # say what would be sent, send and write nothing

Runs each morning from .github/workflows/daily-report.yml on main, after the owner's report. A round
is due once its first match is less than three days away. Each account gets one email a round, and
the job sends at most DAILY_CAP a day: Resend's free plan allows 100 a day across all the site's
emails (sign-up and reset emails included), so anything over the cap goes the next morning. The
repository's logs are public, so the job prints counts only, never an address or a name.
"""
import logging
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from .. import config
from . import email_layout as layout

log = logging.getLogger(__name__)
UK = ZoneInfo("Europe/London")
RESEND_EMAILS = "https://api.resend.com/emails"
SENDER = "TheCorner FC <play@thecornerfc.com>"
REPLY_TO = "support@thecornerfc.com"
SITE = "https://thecornerfc.com"
DAILY_CAP = 80          # of Resend's 100 a day, leaving room for sign-up and reset emails
WARN_AT = 500           # past about 600 opted in, the free plan's 3,000 a month runs out (cost-checker)
DUE_WITHIN = timedelta(days=3)

ROUND = r"substring(m.data->>3, '(\d+)\s*$')::integer"

NEXT_ROUND = f"""
select public.btm_season_of(min(m.kickoff)) as season, {ROUND} as round, min(m.kickoff) as first
from site.matches m
where m.league_id = 39 and m.kickoff > now() and {ROUND} is not null
  and (m.status is null or m.status not in ('PST', 'CANC', 'ABD', 'AWD', 'WO'))
group by 2
having count(*) >= 5
order by min(m.kickoff)
limit 1"""

# Each account due this round's email, with what it says: confirmed, not anonymous, opted in, not
# yet sent this round. Last round's figures and the season place are null for a player who hasn't
# played them.
# The season table's places: Beat the Model's one leaderboard (btm_board_rows, by rating), or, before
# db/migrations/20261130_btm_board.sql is applied, the score game's points
BOARD = """named as (
    select b.user_id, rank() over (order by b.rating desc, b.xi_correct desc, b.results desc) as pos
    from public.btm_board_rows(%(season)s::smallint, null) b join public.btm_players p using (user_id))"""
POINTS = """named as (
    select s.user_id, rank() over (order by s.points desc, s.exact desc) as pos
    from public.btm_seasons s join public.btm_players p using (user_id)
    where s.season = %(season)s)"""
RECIPIENTS = """
with {named}
select u.id, u.email, e.token, p.display_name,
       r.points, (select coalesce(sum(b.points), 0) from public.btm_model b
                  where b.season = %(season)s and b.comp = 39 and b.round = %(last)s) as model_points,
       x.margin, x.played,
       n.pos, (select count(*) from named) as players
from public.email_prefs e
join auth.users u on u.id = e.user_id
left join public.btm_players p on p.user_id = e.user_id
left join public.btm_rounds r on r.user_id = e.user_id and r.season = %(season)s and r.comp = 39 and r.round = %(last)s
left join public.btm_xi_rounds x on x.user_id = e.user_id and x.season = %(season)s and x.comp = 39 and x.round = %(last)s
left join named n on n.user_id = e.user_id
where e.weekly and u.email is not null and u.email_confirmed_at is not null
  and not coalesce(u.is_anonymous, false)
  and not exists (select 1 from public.email_sends s
                  where s.user_id = e.user_id and s.season = %(season)s and s.round = %(round)s)
order by e.answered_at
limit %(limit)s"""


def due(next_round, now):
    """The (season, round, first kick-off) to email about, or None: the next round, once its first
    match is less than DUE_WITHIN away."""
    if not next_round:
        return None
    season, rnd, first = next_round
    return (season, rnd, first) if first - now <= DUE_WITHIN else None


def when(first):
    """'Saturday 5 December at 12:30' in UK time."""
    t = first.astimezone(UK)
    return f"{t:%A} {t.day} {t:%B} at {t:%H:%M}"


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


GAMES = [("Scores:", "predict every match, 3 points for the exact score and 1 for the right result."),
         ("Line-ups:", "predict the starting XI of any team you like, 1 point for each correct starter. "
                       "Line-up picks close 90 minutes before kick-off, when you'll see the model's XI.")]
WHY = "You're getting this because you asked for the round email on TheCorner FC."


def last_round(row, rnd):
    """How the player did in the round before: the sentences, and the scorecard's rows and verdict
    (none when they didn't play it)."""
    _id, _email, _token, _name, points, model_points, margin, xis, _pos, _players = row
    last = rnd - 1
    lines, card, verdict = [], [], None
    if last < 1:
        return lines, card, verdict
    if points is None and xis is None:
        lines.append(f"You didn't play round {last}. The model scored {plural(model_points, 'point')}.")
        return lines, card, verdict
    if points is not None:
        verdict = ("you beat the model" if points > model_points else
                   "level with the model" if points == model_points else "the model beat you")
        lines.append(f"Round {last} scores: you {plural(points, 'point')}, the model {model_points}: {verdict}.")
        card.append((f"Round {last} scores (points)", points, model_points))
        verdict = verdict[0].upper() + verdict[1:] + "."
    if xis:
        lines.append(f"Round {last} line-ups: {plural(xis, 'XI')}, "
                     + (f"{plural(margin, 'starter')} better than the model." if margin > 0 else
                        "level with the model." if margin == 0 else
                        f"{plural(-margin, 'starter')} behind the model."))
    return lines, card, verdict


def season_line(row):
    name, pos, players = row[3], row[8], row[9]
    if pos is not None:
        return f"Season so far: {ordinal(pos)} of {players}."
    return "Choose a name on the game page to appear in the table." if not name else None


def compose(row, season, rnd, first, extra=()):
    """The email's subject, text and unsubscribe address for one recipient row; extra: the lines about
    their leagues and challenges (game_lines.py)."""
    token, name = row[2], row[3]
    lines = [f"Hi {name or 'there'},", "",
             f"Round {rnd} of the Premier League starts {when(first)} (UK time), and your picks are open in Beat the Model:",
             *(f"- {lead} {rest}" for lead, rest in GAMES), ""]
    lines += last_round(row, rnd)[0]
    if (s := season_line(row)):
        lines.append(s)
    lines += extra
    unsubscribe = f"{SITE}/email/unsubscribe?t={token}"
    lines += ["", f"Play: {SITE}/beat-the-model", "", WHY,
              f"Stop these emails: {unsubscribe}",
              "Or switch them off on your Account page."]
    return f"Round {rnd} is open: can you beat the model?", "\n".join(lines), unsubscribe


def compose_html(row, season, rnd, first, extra=()):
    """The same email in the shared design (email_layout.py)."""
    token, name = row[2], row[3]
    lines, card, verdict = last_round(row, rnd)
    blocks = [layout.paragraph(f"Hi {name or 'there'},"),
              layout.paragraph(f"Round {rnd} of the Premier League starts {when(first)} (UK time), "
                               "and your picks are open in Beat the Model."),
              layout.bullets([(lead, rest[0].upper() + rest[1:]) for lead, rest in GAMES]),
              layout.button("Make your picks", f"{SITE}/beat-the-model")]
    if card:   # the scorecard says the scores line; the rest (line-ups) as sentences
        blocks.append(layout.scorecard(card, verdict))
        lines = lines[1:]
    blocks += [layout.paragraph(line) for line in lines]
    if (s := season_line(row)):
        blocks.append(layout.paragraph(s))
    blocks += [layout.paragraph(line) for line in extra]
    return layout.page(title=f"Round {rnd} is open", preheader=f"Round {rnd} starts {when(first)}. Can you beat the model?",
                       headline=f"Round {rnd} is open: can you beat the model?", blocks=blocks,
                       footer=[WHY, "You can also switch it off on your Account page."],
                       unsubscribe=f"{SITE}/email/unsubscribe?t={token}")


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def one_click(unsubscribe):
    """The address mail apps post to for one-click unsubscribe (Site/RoundEmail.cs /email/stop): the
    link in the text opens a page with a button instead, so a scanner opening links changes nothing."""
    return unsubscribe.replace("/email/unsubscribe?", "/email/stop?")


def send(to, subject, text, unsubscribe, key, *, api_key, html=None, post=requests.post):
    """One email through Resend: the HTML design with the same words as plain text beside it."""
    body = {"from": SENDER, "to": [to], "reply_to": REPLY_TO, "subject": subject, "text": text,
            "headers": {"List-Unsubscribe": f"<{one_click(unsubscribe)}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}}
    if html:
        body["html"] = html
    response = post(RESEND_EMAILS, json=body, headers={"Authorization": f"Bearer {api_key}", "Idempotency-Key": key}, timeout=30)
    if response.status_code >= 300:
        raise RuntimeError(f"Resend refused the email (HTTP {response.status_code})")


def sent_today(conn, start):
    """Emails the jobs sent to players since start: the round email's, the results and season
    emails', the news email's (game_news.py), the site news's (site_news.py) and the deadline-day
    list's (xi_email.py), which share DAILY_CAP."""
    (n,) = conn.execute("select count(*) from public.email_sends where sent_at >= %s", [start]).fetchone()
    for table in ("email_results_sends", "email_news_sends", "email_site_news_sends", "xi_email_sends"):
        (ready,) = conn.execute(f"select to_regclass('public.{table}')").fetchone()
        if ready:
            (m,) = conn.execute(f"select count(*) from public.{table} where sent_at >= %s", [start]).fetchone()
            n += m
    return n


def run(dry_run=False, now=None, conn=None, post=requests.post):
    now = now or datetime.now(timezone.utc)
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not dry_run:
        if not api_key:
            raise RuntimeError("RESEND_API_KEY must be set to send the round email")
        config.require_db_write("send the round email")
    own = conn is None
    if own:
        from .db import connect
        conn = connect()
    try:
        (ready,) = conn.execute("select to_regclass('public.email_sends')").fetchone()
        if ready is None:
            print("Round email: db/migrations/20261130_round_email.sql isn't applied; nothing sent")
            return 0
        hit = due(conn.execute(NEXT_ROUND).fetchone(), now)
        if not hit:
            print("Round email: no round starts in the next three days; nothing sent")
            return 0
        season, rnd, first = hit
        (opted,) = conn.execute("select count(*) from public.email_prefs where weekly").fetchone()
        if opted >= WARN_AT:
            print(f"Round email: {opted} accounts opted in. Past about 600, Resend's free plan runs out "
                  "(about $20 a month, or send every two weeks): the owner's decision")
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        room = max(0, DAILY_CAP - sent_today(conn, start))
        (board,) = conn.execute("select to_regprocedure('public.btm_board_rows(smallint,integer)')").fetchone()
        rows = conn.execute(RECIPIENTS.format(named=BOARD if board else POINTS),
                            {"season": season, "round": rnd, "last": rnd - 1, "limit": room}).fetchall()
        if dry_run:
            print(f"Round email for round {rnd}: {len(rows)} due today (room for {room}); dry run, nothing sent")
            if rows:
                subject, text, _ = compose(rows[0], season, rnd, first)
                shown = text.replace(str(rows[0][2]), "<token>")
                if rows[0][3]:
                    shown = shown.replace(rows[0][3], "<name>")
                print(subject, shown, sep="\n\n")
            return 0
        from .game_lines import lines_for     # (game_lines imports from here)
        extras = lines_for(conn, [row[0] for row in rows], season, rnd - 1, now)
        sent = failed = 0
        for row in rows:
            extra = extras.get(str(row[0]), [])
            subject, text, unsubscribe = compose(row, season, rnd, first, extra)
            try:
                send(row[1], subject, text, unsubscribe, f"round-email/{season}-{rnd}/{row[0]}", api_key=api_key,
                     html=compose_html(row, season, rnd, first, extra), post=post)
            except Exception as exc:     # one refused address doesn't stop the rest
                failed += 1
                log.warning("Round email not sent to one account: %s", type(exc).__name__)
                continue
            try:
                # the run's time: the league news told is what happened up to it (game_lines.news_sql)
                conn.execute("insert into public.email_sends (user_id, season, round, sent_at) values (%s, %s, %s, %s) "
                             "on conflict do nothing", [row[0], season, rnd, now])
                conn.commit()
            except Exception as exc:     # (an account deleted mid-run: the error's detail holds its id)
                conn.rollback()
                log.warning("Round email sent but not logged for one account: %s", type(exc).__name__)
            sent += 1
        print(f"Round email for round {rnd}: {sent} sent, {failed} failed, {opted} opted in"
              + ("; the rest tomorrow (daily cap)" if len(rows) == room and room else ""))
        if failed and not sent:
            raise RuntimeError("Round email: every send failed")
        return sent
    finally:
        if own:
            conn.close()
