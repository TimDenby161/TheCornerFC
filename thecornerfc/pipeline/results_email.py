"""The results email (T-123, db/migrations/20261207_results_email.sql, owner's decision 2026-12-07): once
every Premier League match of a round is finished, one email to each account that played that round
in Beat the Model, with their own results against the model and their place in the table.

    python -m thecornerfc results-email            # send what is due today
    python -m thecornerfc results-email --dry-run  # say what would be sent, send and write nothing

A service message about the player's own game, not marketing: it carries their figures and a link
to the table, never an invitation to play the next round (that is the opt-in round email's job).
Players who asked for the round email are left out: it already tells them how the last round went,
so nobody gets two emails a round and Resend's free plan lasts as long as it did (cost-checker,
2026-12-07). Every email has a one-click unsubscribe, its own token in email_results.

Runs each morning from .github/workflows/daily-report.yml after the round email, sharing its daily
cap. A round is due once all its matches are finished and the last kicked off more than 8 hours ago
(the match-day runs have scored it), for 5 days after. The logs are public: counts only.
"""
import logging
import os
from datetime import datetime, timedelta, timezone

import requests

from .. import config
from . import email_layout as layout
from .game_lines import lines_for
from .round_email import BOARD, DAILY_CAP, ROUND, SITE, WARN_AT, ordinal, plural, send, sent_today

log = logging.getLogger(__name__)
SCORED_AFTER = timedelta(hours=8)
DUE_FOR = timedelta(days=5)

# The most recent Premier League round that is all played (postponed and cancelled matches aside;
# a match with no status yet is not played)
LAST_ROUND = f"""
select public.btm_season_of(min(m.kickoff)) as season, {ROUND} as round, max(m.kickoff) as last
from site.matches m
where m.league_id = 39 and m.kickoff > %(now)s - interval '30 days' and m.kickoff <= %(now)s + interval '30 days'
  and {ROUND} is not null
  and (m.status is null or m.status not in ('PST', 'CANC', 'ABD', 'AWD', 'WO'))
group by 2
having count(*) >= 5 and bool_and(coalesce(m.status, '') in ('FT', 'AET', 'PEN'))
order by max(m.kickoff) desc
limit 1"""

# Who played the round, less those who asked for the round email
PLAYED = """played as (
    select user_id from public.btm_rounds where season = %(season)s and comp = 39 and round = %(round)s and played > 0
    union
    select user_id from public.btm_xi_rounds where season = %(season)s and comp = 39 and round = %(round)s and played > 0)"""
TOKENS = f"""
with {PLAYED}
insert into public.email_results (user_id)
select p.user_id from played p join auth.users u on u.id = p.user_id
where u.email is not null and u.email_confirmed_at is not null and not coalesce(u.is_anonymous, false)
  and not exists (select 1 from public.email_prefs e where e.user_id = p.user_id and e.weekly)
on conflict (user_id) do nothing"""
RECIPIENTS = f"""
with {BOARD}, {PLAYED}
select u.id, u.email, er.token, bp.display_name,
       r.points, r.exact, r.results, r.played, r.model_exact, r.model_results,
       x.correct, x.model, x.played,
       n.pos, (select count(*) from named) as players
from played p
join public.email_results er on er.user_id = p.user_id and not er.off
join auth.users u on u.id = p.user_id
left join public.btm_players bp on bp.user_id = p.user_id
left join public.btm_rounds r on r.user_id = p.user_id and r.season = %(season)s and r.comp = 39 and r.round = %(round)s
left join public.btm_xi_rounds x on x.user_id = p.user_id and x.season = %(season)s and x.comp = 39 and x.round = %(round)s
left join named n on n.user_id = p.user_id
where u.email is not null and u.email_confirmed_at is not null and not coalesce(u.is_anonymous, false)
  and not exists (select 1 from public.email_prefs e where e.user_id = p.user_id and e.weekly)
  and not exists (select 1 from public.email_results_sends s
                  where s.user_id = p.user_id and s.season = %(season)s and s.round = %(round)s)
order by p.user_id
limit %(limit)s"""

WHY = "This is a summary of your own results in Beat the Model, sent after each round you play."


def due(last_round, now):
    """The (season, round) to email about, or None: the last round all played, once the match-day
    runs have scored it and for DUE_FOR after."""
    if not last_round:
        return None
    season, rnd, last = last_round
    return (season, rnd) if SCORED_AFTER <= now - last <= DUE_FOR else None


def figures(row):
    """The player's round as (scorecard rows, verdict, sentences)."""
    (_id, _email, _token, _name, points, exact, results, played, model_exact, model_results,
     xi_correct, xi_model, xi_played, _pos, _players) = row
    card, lines, verdict = [], [], None
    if played:
        model_points = 2 * model_exact + model_results      # 3 for exact, 1 for the result: results include exact
        card += [("Points", points, model_points),
                 (f"Exact scores (of {played})", exact, model_exact),
                 (f"Right results (of {played})", results, model_results)]
        lines.append(f"Scores: you {plural(points, 'point')} from {played} match{'' if played == 1 else 'es'} you picked, "
                     f"the model {model_points} on the same matches.")
        verdict = ("You beat the model." if points > model_points else
                   "Level with the model." if points == model_points else "The model beat you this time.")
    if xi_played:
        card.append((f"Correct starters ({plural(xi_played, 'XI')})", f"{xi_correct}/{11 * xi_played}", f"{xi_model}/{11 * xi_played}"))
        lines.append(f"Line-ups: {xi_correct} of {11 * xi_played} starters right, the model {xi_model}.")
        if verdict is None:
            verdict = ("You beat the model." if xi_correct > xi_model else
                       "Level with the model." if xi_correct == xi_model else "The model beat you this time.")
    return card, verdict, lines


def unsubscribe_link(token):
    return f"{SITE}/email/unsubscribe?t={token}&k=results"


def season_line(row):
    name, pos, players = row[3], row[13], row[14]
    if pos is not None:
        return f"Season so far: {ordinal(pos)} of {players}."
    return "Choose a name on the game page to appear in the table." if not name else None


def compose(row, season, rnd, extra=()):
    """Subject, text, HTML and unsubscribe address for one recipient row; extra: the lines about their
    leagues and challenges (game_lines.py)."""
    token, name = row[2], row[3]
    card, verdict, lines = figures(row)
    season_text = season_line(row)
    unsubscribe = unsubscribe_link(token)
    table = f"{SITE}/beat-the-model?game=table"
    subject = f"Your round {rnd} results in Beat the Model"
    text = "\n".join([f"Hi {name or 'there'},", "", f"Round {rnd} of the Premier League is finished. How you did:", "",
                      *lines, *([verdict] if verdict else []), *([season_text] if season_text else []), *extra, "",
                      f"The table: {table}", "", WHY, f"Stop these emails: {unsubscribe}"])
    blocks = [layout.paragraph(f"Hi {name or 'there'},"),
              layout.paragraph(f"Round {rnd} of the Premier League is finished. Here's how you did against the model."),
              layout.scorecard(card, verdict)]
    if season_text:
        blocks.append(layout.paragraph(season_text))
    blocks += [layout.paragraph(line) for line in extra]
    blocks.append(layout.button("See the table", table))
    html = layout.page(title=subject, preheader=f"Round {rnd}: {verdict or 'your results'}",
                       headline=f"Round {rnd}: how you did", blocks=blocks, footer=[WHY], unsubscribe=unsubscribe)
    return subject, text, html, unsubscribe


def run(dry_run=False, now=None, conn=None, post=requests.post):
    now = now or datetime.now(timezone.utc)
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not dry_run:
        if not api_key:
            raise RuntimeError("RESEND_API_KEY must be set to send the results email")
        config.require_db_write("send the results email")
    own = conn is None
    if own:
        from .db import connect
        conn = connect()
    try:
        (ready,) = conn.execute("select to_regclass('public.email_results_sends')").fetchone()
        if ready is None:
            print("Results email: db/migrations/20261207_results_email.sql isn't applied; nothing sent")
            return 0
        hit = due(conn.execute(LAST_ROUND, {"now": now}).fetchone(), now)
        if not hit:
            print("Results email: no round finished in the last five days; nothing sent")
            return 0
        season, rnd = hit
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        room = max(0, DAILY_CAP - sent_today(conn, start))
        params = {"season": season, "round": rnd, "limit": room}
        if not dry_run:
            conn.execute(TOKENS, params)
            conn.commit()
        rows = conn.execute(RECIPIENTS, params).fetchall()
        if dry_run:
            print(f"Results email for round {rnd}: {len(rows)} due today (room for {room}); dry run, nothing sent")
            if rows:
                subject, text, _, _ = compose(rows[0], season, rnd)
                shown = text.replace(str(rows[0][2]), "<token>")
                if rows[0][3]:
                    shown = shown.replace(rows[0][3], "<name>")
                print(subject, shown, sep="\n\n")
            return 0
        extras = lines_for(conn, [row[0] for row in rows], season, rnd, now)
        sent = failed = 0
        for row in rows:
            subject, text, html, unsubscribe = compose(row, season, rnd, extras.get(str(row[0]), []))
            try:
                send(row[1], subject, text, unsubscribe, f"results-email/{season}-{rnd}/{row[0]}", api_key=api_key,
                     html=html, post=post)
            except Exception as exc:     # one refused address doesn't stop the rest
                failed += 1
                log.warning("Results email not sent to one account: %s", type(exc).__name__)
                continue
            try:
                # the run's time: the league news told is what happened up to it (game_lines.news_sql)
                conn.execute("insert into public.email_results_sends (user_id, season, round, sent_at) values (%s, %s, %s, %s) "
                             "on conflict do nothing", [row[0], season, rnd, now])
                conn.commit()
            except Exception as exc:     # (an account deleted mid-run: the error's detail holds its id)
                conn.rollback()
                log.warning("Results email sent but not logged for one account: %s", type(exc).__name__)
            sent += 1
        # The early sign of outgrowing Resend's free plan: the day's rows are capped at the room left,
        # so a full day is the signal, not the count alone (cost-checker 2026-12-07)
        (opted,) = conn.execute("select count(*) from public.email_prefs where weekly").fetchone()
        if opted + len(rows) >= WARN_AT or (room and len(rows) == room):
            print(f"Results email: the daily cap was reached or {opted} accounts get the round email. Past about 600 "
                  "people in all, Resend's free plan runs out (about $20 a month): the owner's decision")
        print(f"Results email for round {rnd}: {sent} sent, {failed} failed"
              + ("; the rest tomorrow (daily cap)" if len(rows) == room and room else ""))
        if failed and not sent:
            raise RuntimeError("Results email: every send failed")
        return sent
    finally:
        if own:
            conn.close()
