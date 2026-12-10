"""The season email (T-126, owner's decision 2026-12-07): once the Premier League's last round is all
played, one email to each account that played Beat the Model that season, with their season against
the model: points on the same picks, the rounds they beat it in, their best round, correct starters,
their final place, their final place in each league and their record against each rival.

    python -m thecornerfc season-email            # send what is due today
    python -m thecornerfc season-email --dry-run  # say what would be sent, send and write nothing

A service message about the player's own season, like the results email: nothing in it asks anyone
to play next season. It goes to everyone who played (round email or not) and stops with the results
email's switch (email_results, &k=results). Each send is logged in email_results_sends as round 0,
the season's row, so it shares the daily cap and the news email's monthly cap with no new table.

Runs each morning from .github/workflows/daily-report.yml after the results email. Due from 32 hours
after the last round's last kick-off (the results email for that round goes the morning before) for
10 days, so a big list goes out over a few mornings under the daily cap. The logs are public:
counts only.
"""
import logging
import os
from datetime import datetime, timedelta, timezone

import requests

from .. import config
from . import email_layout as layout
from .game_lines import season_lines
from .game_news import MONTH_CAP, month_sent
from .results_email import LAST_ROUND, unsubscribe_link
from .round_email import BOARD, DAILY_CAP, SITE, ordinal, plural, send, sent_today

log = logging.getLogger(__name__)
FINAL_ROUND = 38
DUE_AFTER = timedelta(hours=32)
DUE_FOR = timedelta(days=10)
SEASON_ROW = 0          # email_results_sends.round for the season email

PLAYED = """played as (
    select user_id from public.btm_rounds where season = %(season)s and comp = 39 and played > 0
    union
    select user_id from public.btm_xi_rounds where season = %(season)s and comp = 39 and played > 0)"""
TOKENS = f"""
with {PLAYED}
insert into public.email_results (user_id)
select p.user_id from played p join auth.users u on u.id = p.user_id
where u.email is not null and u.email_confirmed_at is not null and not coalesce(u.is_anonymous, false)
on conflict (user_id) do nothing"""
# [id, email, token, name, rounds, points, the model's points, rounds beaten, best, best round, XIs,
#  correct starters, the model's, final place, players in the table]
RECIPIENTS = f"""
with {BOARD}, {PLAYED}
select u.id, u.email, er.token, bp.display_name,
       s.rounds, s.points, s.model_points, s.beaten, s.best, s.best_round,
       x.xis, x.correct, x.model,
       n.pos, (select count(*) from named) as players
from played p
join public.email_results er on er.user_id = p.user_id and not er.off
join auth.users u on u.id = p.user_id
left join public.btm_players bp on bp.user_id = p.user_id
left join lateral (
    select count(*) as rounds, sum(r.points) as points,
           sum(2 * r.model_exact + r.model_results) as model_points,
           count(*) filter (where r.points > 2 * r.model_exact + r.model_results) as beaten,
           max(r.points) as best,
           (array_agg(r.round order by r.points desc, r.round desc))[1] as best_round
    from public.btm_rounds r
    where r.user_id = p.user_id and r.season = %(season)s and r.comp = 39 and r.played > 0) s on true
left join lateral (
    select sum(x.played) as xis, sum(x.correct) as correct, sum(x.model) as model
    from public.btm_xi_rounds x
    where x.user_id = p.user_id and x.season = %(season)s and x.comp = 39 and x.played > 0) x on true
left join named n on n.user_id = p.user_id
where u.email is not null and u.email_confirmed_at is not null and not coalesce(u.is_anonymous, false)
  and not exists (select 1 from public.email_results_sends e
                  where e.user_id = p.user_id and e.season = %(season)s and e.round = 0)
  -- one email a morning each: not the day their last results email went
  and not exists (select 1 from public.email_results_sends e
                  where e.user_id = p.user_id and e.round <> 0 and e.sent_at >= %(start)s)
order by p.user_id
limit %(limit)s"""

WHY = "This is a summary of your own season in Beat the Model, sent once when the season ends."


def due(last_round, now):
    """The season to email about, or None: once its final round is all played, from DUE_AFTER after
    its last kick-off, for DUE_FOR."""
    if not last_round:
        return None
    season, rnd, last = last_round
    return season if rnd == FINAL_ROUND and DUE_AFTER <= now - last <= DUE_AFTER + DUE_FOR else None


def season_name(season):
    return f"{season}/{(season + 1) % 100:02d}"


def figures(row):
    """The scorecard's rows, its verdict, and the sentences, for one recipient row."""
    (_id, _email, _token, _name, rounds, points, model_points, beaten, best, best_round,
     xis, correct, model, pos, players) = row
    card, lines, verdict = [], [], None
    if rounds:
        card.append((f"Points ({plural(rounds, 'round')})", points, model_points))
        verdict = ("Over the season, you beat the model." if points > model_points else
                   "Over the season, level with the model." if points == model_points else
                   "Over the season, the model beat you.")
        lines.append(f"Scores: {plural(points, 'point')} from {plural(rounds, 'round')}, the model {model_points} on the same picks.")
        lines.append(f"You beat the model in {beaten} of your {plural(rounds, 'round')}. "
                     f"Your best round: {plural(best, 'point')} in round {best_round}.")
    if xis:
        card.append((f"Correct starters ({plural(xis, 'XI')})", f"{correct}/{11 * xis}", f"{model}/{11 * xis}"))
        lines.append(f"Line-ups: {correct} of {11 * xis} starters right, the model {model}.")
        if verdict is None:
            verdict = ("Over the season, you beat the model." if correct > model else
                       "Over the season, level with the model." if correct == model else
                       "Over the season, the model beat you.")
    if pos is not None:
        lines.append(f"Final place: {ordinal(pos)} of {players}.")
    return card, verdict, lines


def compose(row, season, extra=()):
    """Subject, text, HTML and unsubscribe address for one recipient row; extra: the rival and league
    lines (game_lines.season_lines)."""
    token, name = row[2], row[3]
    card, verdict, lines = figures(row)
    unsubscribe = unsubscribe_link(token)
    table = f"{SITE}/beat-the-model?game=table"
    label = season_name(season)
    subject = f"Your {label} season in Beat the Model"
    # the scorecard says the scores and line-ups totals; the text says them in words
    said = [line for line in lines if not line.startswith(("Scores:", "Line-ups:"))]
    text = "\n".join([f"Hi {name or 'there'},", "", f"The {label} Premier League season is over. Your season against the model:", "",
                      *lines, *([verdict] if verdict else []), *extra, "",
                      f"The final table: {table}", "", WHY, f"Stop these emails: {unsubscribe}"])
    blocks = [layout.paragraph(f"Hi {name or 'there'},"),
              layout.paragraph(f"The {label} Premier League season is over. Here's your season against the model."),
              layout.scorecard(card, verdict),
              *(layout.paragraph(line) for line in [*said, *extra]),
              layout.button("See the final table", table)]
    html = layout.page(title=subject, preheader=verdict or f"Your {label} season", headline=f"Your {label} season",
                       blocks=blocks, footer=[WHY], unsubscribe=unsubscribe)
    return subject, text, html, unsubscribe


def run(dry_run=False, now=None, conn=None, post=requests.post):
    now = now or datetime.now(timezone.utc)
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not dry_run:
        if not api_key:
            raise RuntimeError("RESEND_API_KEY must be set to send the season email")
        config.require_db_write("send the season email")
    own = conn is None
    if own:
        from .db import connect
        conn = connect()
    try:
        (ready,) = conn.execute("select to_regclass('public.email_news_sends')").fetchone()
        if ready is None:     # the monthly count needs the news email's log
            print("Season email: db/migrations/20261207_btm_challenges.sql isn't applied; nothing sent")
            return 0
        season = due(conn.execute(LAST_ROUND, {"now": now}).fetchone(), now)
        if season is None:
            print("Season email: no season just finished; nothing sent")
            return 0
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month = month_sent(conn, start.replace(day=1))
        room = max(0, min(DAILY_CAP - sent_today(conn, start), MONTH_CAP - month))
        params = {"season": season, "limit": room, "start": start}
        if not dry_run:
            conn.execute(TOKENS, params)
            conn.commit()
        rows = conn.execute(RECIPIENTS, params).fetchall()
        if dry_run:
            print(f"Season email for {season_name(season)}: {len(rows)} due today (room for {room}); dry run, nothing sent")
            return 0
        extras = season_lines(conn, [row[0] for row in rows], season)
        sent = failed = 0
        for row in rows:
            subject, text, html, unsubscribe = compose(row, season, extras.get(str(row[0]), []))
            try:
                send(row[1], subject, text, unsubscribe, f"season-email/{season}/{row[0]}", api_key=api_key,
                     html=html, post=post)
            except Exception as exc:     # one refused address doesn't stop the rest
                failed += 1
                log.warning("Season email not sent to one account: %s", type(exc).__name__)
                continue
            try:
                conn.execute("insert into public.email_results_sends (user_id, season, round) values (%s, %s, %s) "
                             "on conflict do nothing", [row[0], season, SEASON_ROW])
                conn.commit()
            except Exception as exc:     # (an account deleted mid-run: the error's detail holds its id)
                conn.rollback()
                log.warning("Season email sent but not logged for one account: %s", type(exc).__name__)
            sent += 1
        print(f"Season email for {season_name(season)}: {sent} sent, {failed} failed"
              + ("; the rest tomorrow (cap)" if len(rows) == room and room else ""))
        if room and len(rows) == room:     # cost-checker 2026-12-07: the cap is the signal, not the count
            print("Season email: the daily cap was reached. Past about 600 players, 10 mornings may not reach "
                  "everyone and Resend's free plan runs short (about $20 a month): the owner's decision")
        if failed and not sent:
            raise RuntimeError("Season email: every send failed")
        return sent
    finally:
        if own:
            conn.close()
