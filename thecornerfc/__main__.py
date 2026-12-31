"""The Corner FC data sync CLI.

    python -m thecornerfc init-db
    python -m thecornerfc status
    python -m thecornerfc sync all
    python -m thecornerfc sync fixtures --leagues 39 40 --seasons 2024 2025
    python -m thecornerfc sync stats --limit 2000
    python -m thecornerfc sync odds
    python -m thecornerfc nightly        # refresh everything that changes (scheduled task)
    python -m thecornerfc rank           # recalculate club rankings from every fixture
    python -m thecornerfc predict        # projected scores / W-D-L for upcoming fixtures
    python -m thecornerfc export         # JSON for the website in .export
    python -m thecornerfc nations        # national team ranking and pages only (.export/nations.json, nations/)
    python -m thecornerfc sync national  # API-Football internationals and their line-ups
    python -m thecornerfc matchday       # pre-kickoff odds/injuries, re-projections, results
    python -m thecornerfc fpl capture    # pre-deadline FPL state (needs FPL_CAPTURE_ENABLED)
    python -m thecornerfc fpl results    # actual FPL points for finished gameweeks
    python -m thecornerfc fpl team       # the owner's FPL team (FPL_TEAM_ENTRY) for My FPL team
    python -m thecornerfc report         # email the owner yesterday's visits, accounts and subscribers
"""
import argparse
import logging
import os
import sys

from .pipeline import usage, health
from .evidence import evaluation
from . import config
from .pipeline.api import ApiFootball, QuotaExhausted

TARGETS = ["leagues", "teams", "fixtures", "standings", "stats", "odds", "players", "injuries",
           "player_minutes", "match_events", "other_players", "player_careers", "retired", "squads", "coaches", "national_coaches", "lineup_coaches", "colors", "cup_lineups"]
DB_WRITE_COMMANDS = {"init-db", "rank", "predict", "player-ratings", "matchday", "nightly", "sync", "fpl", "fantasy", "real-xg"}
API_COMMANDS = {"status", "preflight", "matchday", "nightly", "sync", "real-xg"}


def _guard_command(args):
    if args.command in API_COMMANDS:
        config.require_api_access(args.command)
    if args.command in DB_WRITE_COMMANDS:
        config.require_db_write(args.command)
    if args.command == "fpl":
        config.require_fpl_access(f"fpl {args.action}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="thecornerfc")
    sub = parser.add_subparsers(dest="command", required=True)

    evaluation.add_parser(sub)
    sub.add_parser("health", help="Show recorded dataset and pipeline health (no API calls)")
    sub.add_parser("usage", help="Report persistent API usage without network access")
    sub.add_parser("changes", help="Check the model change register (experiments/changes) and the research queue (experiments/ideas.json); no database")
    preflight = sub.add_parser("preflight", help="Check manual backfill budget against live daily quota")
    preflight.add_argument("--leagues", type=int, nargs="+", required=True)
    preflight.add_argument("--seasons", type=int, nargs="+", required=True)
    sub.add_parser("init-db", help="Create tables in the database")
    sub.add_parser("status", help="Show API-Football account quota")
    nightly = sub.add_parser("nightly", help="Refresh current seasons, new stats and odds")
    nightly.add_argument("--leagues", type=int, nargs="+", default=list(config.LEAGUES))

    sub.add_parser("rank", help="Recalculate club rankings from every finished fixture")
    sub.add_parser("predict", help="Project scores and W/D/L chances for upcoming fixtures")
    sub.add_parser("real-xg", help="Fetch players' expected goals from shot positions (PitchAPI), for the Finishing score")
    sub.add_parser("export", help="Write JSON for the website to .export")
    sub.add_parser("nations", help="Rebuild the national team ranking (.export/nations.json) only")
    sub.add_parser("player-ratings", help="Recalculate player ranks and team XI ratings (backdated)")
    sub.add_parser("matchday", help="Pre-kickoff odds and injuries, re-projections, recent results")
    repick = sub.add_parser("repick", help="Re-pick every upcoming predicted XI whose exclusions changed (no API, no player history)")
    repick.add_argument("--every", action="store_true", help="Re-pick every upcoming XI, changed or not (after a change to the rule)")
    repick.add_argument("--fpl", action="store_true", help="Premier League fixtures of the next 8 days only (after an FPL capture)")
    suppress = sub.add_parser("suppress", help="Remove a person on request and keep them out (guide/retention.md)")
    who = suppress.add_mutually_exclusive_group(required=True)
    who.add_argument("--player", type=int, help="API-Football player id")
    who.add_argument("--coach", type=int, help="API-Football coach id")
    suppress.add_argument("--apply", action="store_true", help="Delete and add to suppressed.json (without it: count only)")
    report = sub.add_parser("report", help="Email the owner yesterday's visits, new accounts and paid subscribers")
    report.add_argument("--dry-run", action="store_true", help="Print the email instead of sending it")
    round_email = sub.add_parser("round-email", help="Email the accounts that asked when a Premier League round is about to start")
    round_email.add_argument("--dry-run", action="store_true", help="Say what would be sent, send and write nothing")
    results_email = sub.add_parser("results-email", help="Email each Beat the Model player their results once a Premier League round is finished")
    results_email.add_argument("--dry-run", action="store_true", help="Say what would be sent, send and write nothing")
    xi_email = sub.add_parser("xi-email", help="Email the deadline-day list: confirmations, and two free predicted XIs before each FPL deadline")
    xi_email.add_argument("--dry-run", action="store_true", help="Say what would be sent, send and write nothing")
    xi_email.add_argument("--confirm-only", action="store_true", help="Send only the confirmation emails")
    season_email = sub.add_parser("season-email", help="Email each Beat the Model player their season once the Premier League season is over")
    season_email.add_argument("--dry-run", action="store_true", help="Say what would be sent, send and write nothing")
    site_news = sub.add_parser("site-news", help="Email the newest site-news issue to the accounts that asked for it")
    site_news.add_argument("--dry-run", action="store_true", help="Say what would be sent, send and write nothing")
    ft_posts = sub.add_parser("ft-posts", help="Post big clubs' results on X through Buffer at full time, with the site's pre-match chance")
    ft_posts.add_argument("--dry-run", action="store_true", help="Say what would be posted, post nothing")
    game_news = sub.add_parser("game-news", help="Email Beat the Model players who joined their leagues or took their challenges")
    game_news.add_argument("--dry-run", action="store_true", help="Say what would be sent, send and write nothing")
    sub.add_parser("fantasy", help="Snapshot fantasy v1.1 expected points for upcoming Premier League fixtures")

    fpl = sub.add_parser("fpl", help="Fantasy Premier League evidence (off unless FPL_CAPTURE_ENABLED)")
    fpl.add_argument("action", choices=["capture", "results", "team"])
    fpl.add_argument("--events", type=int, nargs="+", help="results: re-fetch these gameweeks")

    sync = sub.add_parser("sync", help="Pull data from API-Football")
    sync.add_argument("target", choices=TARGETS + ["all", "national"])
    sync.add_argument("--leagues", type=int, nargs="+",
                      help="Default: config.LEAGUES (national: config.NATIONAL_TEAM_LEAGUES)")
    sync.add_argument("--seasons", type=int, nargs="+",
                      help="Default: config.DEFAULT_SEASONS (national: each competition's current season)")
    sync.add_argument("--limit", type=int, help="Max fixtures to fetch stats for this run")
    sync.add_argument("--teams", type=int, nargs="+",
                      help="coaches / national_coaches: fetch just these teams, due or not")

    args = parser.parse_args(argv)
    if args.command == "sync" and args.target != "national":
        args.leagues = args.leagues or list(config.LEAGUES)
        args.seasons = args.seasons or config.DEFAULT_SEASONS
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.environ["API_PROCESS_LABEL"] = args.command + (
        f" {args.target}" if args.command == "sync" else f" {args.action}" if args.command == "fpl" else "")
    _guard_command(args)

    if args.command == "evaluate":
        return evaluation.run(evaluation.prepare(args))

    if args.command == "changes":
        from .evidence import model_changes
        try:
            changes = model_changes.load()
        except ValueError as exc:
            print(exc)
            return 1
        doc = model_changes.document(model_changes.from_files(changes), environment=None, generated_at=None)
        for change in doc["changes"]:
            print(f"{change['id']}  {change['stage']:32s} {change['title']}")
        print(f"{len(changes)} changes, all recordable")
        from .evidence import ideas
        try:
            queue = ideas.queued(ideas.load(known_changes={c["id"] for c in changes}))
        except ValueError as exc:
            print(exc)
            return 1
        for idea in queue:
            print(f"{idea['rank']:>3}. {idea['id']}  {idea['model']:8s} {idea['title']}")
        print(f"{len(queue)} ideas queued")
        return 0

    if args.command == "usage":
        usage.publish()
        return 0

    if args.command == "health":
        return health.publish()

    if args.command == "report":
        from .pipeline import owner_report
        owner_report.run(dry_run=args.dry_run)
        return 0

    if args.command == "round-email":
        from .pipeline import round_email
        round_email.run(dry_run=args.dry_run)
        return 0

    if args.command == "xi-email":
        from .pipeline import xi_email
        xi_email.run(dry_run=args.dry_run, confirm_only=args.confirm_only)
        return 0

    if args.command == "ft-posts":
        from .pipeline import ft_posts
        return ft_posts.run(dry_run=args.dry_run)

    if args.command == "results-email":
        from .pipeline import results_email
        results_email.run(dry_run=args.dry_run)
        return 0

    if args.command == "season-email":
        from .pipeline import season_email
        season_email.run(dry_run=args.dry_run)
        return 0

    if args.command == "site-news":
        from .pipeline import site_news
        site_news.run(dry_run=args.dry_run)
        return 0

    if args.command == "game-news":
        from .pipeline import game_news
        game_news.run(dry_run=args.dry_run)
        return 0

    usage.prune()
    with health.pipeline(os.environ["API_PROCESS_LABEL"]) as run:
        result = _execute(args)
        run['exit_code'] = result or 0
        return result


def _execute(args):
    if args.command == "preflight":
        minimum = len(set(args.leagues)) * (1 + 3 * len(set(args.seasons)))
        print(f"Backfill minimum: {minimum} calls for leagues/teams/fixtures/standings; "
              "stats, odds pagination and retries are additional and unknown.")
        if config.API_RUN_BUDGET <= minimum + 1:
            raise RuntimeError("Set API_RUN_BUDGET above the minimum plus one preflight call")
        api = ApiFootball()
        try:
            api.get("status")
            if api.daily_remaining is None:
                raise QuotaExhausted("No daily quota header available; cannot verify backfill budget")
            with usage.connect() as ledger:
                used = ledger.execute("SELECT count(*) FROM api_calls WHERE run_id=?", (usage.run_id(),)).fetchone()[0]
            available = api.daily_remaining - api.daily_reserve
            if config.API_RUN_BUDGET - used > available:
                raise QuotaExhausted(f"Remaining run budget exceeds {available} calls available after reserve")
            print(f"Backfill cap: {config.API_RUN_BUDGET} attempts including preflight; available: {available}")
        finally:
            usage.publish()
        return 0

    if args.command == "status":
        info = ApiFootball().get("status")
        print(f"Account: {info['account']['email']}  Plan: {info['subscription']['plan']} "
              f"(ends {info['subscription']['end']})")
        print(f"Requests today: {info['requests']['current']} / {info['requests']['limit_day']}")
        return 0

    from .publish import export
    from .pipeline import ingest, matchday
    from .models import player_ratings, predictions, ranking
    from .pipeline.db import connect, init_schema

    with connect() as conn:
        if args.command == "init-db":
            config.confirm_destructive("init-db")
            init_schema(conn)
            print("Schema created.")
            return 0
        if args.command == "rank":
            ranking.update_rankings(conn)
            return 0
        if args.command == "player-ratings":
            player_ratings.compute_player_ratings(conn)
            return 0
        if args.command == "repick":
            # what the match-day run does for the next 3 hours, for every upcoming fixture: an
            # absence that has changed shows without the whole nightly (player_ratings.repick_lineups)
            # --every: the next 8 days only, a few minutes' work (the whole season's fixtures ran past
            # the match-day job's 25 minutes on 2026-12-15); the nightly re-picks the rest
            # --fpl: after each FPL capture (nightly and FPL update workflows), so a ban or injury
            # FPL has just flagged leaves the XI at once, as it leaves the fantasy %; the nightly's
            # own pick ran before that capture (T-147, Colwill and João Gomes 2026-12-22)
            ids = [r[0] for r in conn.execute(
                "select fixture_id from fixtures where status_short in ('NS', 'TBD') and kickoff > now()"
                + (" and kickoff < now() + interval '8 days'" if args.every or args.fpl else "")
                + (f" and league_id = {player_ratings.FPL_LEAGUE}" if args.fpl else ""))]
            print(f"Predicted XIs re-picked: {player_ratings.repick_lineups(conn, ids, args.every)} teams")
            return 0
        if args.command == "predict":
            predictions.update_predictions(conn)
            from .models import national_predictions
            national_predictions.update_safely(conn)
            return 0
        if args.command == "real-xg":
            from .pipeline import real_xg
            if not config.PITCHAPI_KEY:
                print("PITCHAPI_KEY is not set: no shots fetched")
                return 0
            real_xg.sync(conn, real_xg.PitchApi(config.PITCHAPI_KEY))
            return 0
        if args.command == "export":
            export.export_site_data(conn)
            return 0
        if args.command == "nations":
            export.export_nations(conn)
            export.write_manifest(conn=conn, only=["nations.json"])
            export.mirror_site_docs(conn, only=["nations.json", "nations/*.json", export.MANIFEST])
            return 0
        if args.command == "suppress":
            from .privacy import suppression
            kind, person = ("player", args.player) if args.player is not None else ("coach", args.coach)
            if args.apply:
                config.require_db_write("suppress")
                config.confirm_destructive("suppress --apply")
            for table, count, what in suppression.remove(conn, kind, person, apply=args.apply):
                print(f"{table}: {count} row(s) {what}")
            print("Done: now run the export." if args.apply else "Nothing changed. Add --apply to delete and add to suppressed.json.")
            return 0
        if args.command == "fantasy":
            from .fantasy_games import fantasy_gameweek, fantasy_snapshots
            fantasy_snapshots.capture(conn)
            fantasy_gameweek.capture(conn)
            return 0
        if args.command == "fpl":
            from .fantasy_games import fpl
            client = fpl.FplClient()
            if args.action == "capture":
                fpl.capture(client, conn)
            elif args.action == "team":
                from .fantasy_games import fpl_team
                fpl_team.export_team(client, conn, config.FPL_TEAM_ENTRY)
            else:
                fpl.capture_results(client, conn, args.events)
            logging.info("FPL requests this run: %d", client.calls_made)
            return 0

        api = ApiFootball()
        try:
            if args.command == "matchday":
                matchday.run_matchday(api, conn)
                export.export_injuries(conn)
                export.write_manifest(conn=conn, only=["injuries.json"])
                export.mirror_site_docs(conn, only=["injuries.json", export.MANIFEST])
                return 0
            if args.command == "nightly":
                failures = ingest.sync_nightly(api, conn, args.leagues)
                logging.info("Nightly sync finished with %d failed step(s)", failures)
                from .privacy import retention
                retention.run(conn)
                return 1 if failures else 0

            if args.target == "national":
                ingest.sync_national_fixtures(api, conn, args.leagues, args.seasons)
                ingest.sync_national_lineups(api, conn)
                ingest.sync_national_coaches(api, conn)
                return 0
            targets = TARGETS if args.target == "all" else [args.target]
            for target in targets:
                logging.info("=== Syncing %s", target)
                if target == "leagues":
                    ingest.sync_leagues(api, conn, args.leagues)
                elif target == "teams":
                    ingest.sync_teams(api, conn, args.leagues, args.seasons)
                elif target == "fixtures":
                    ingest.sync_fixtures(api, conn, args.leagues, args.seasons)
                elif target == "standings":
                    ingest.sync_standings(api, conn, args.leagues, args.seasons)
                elif target == "stats":
                    ingest.sync_fixture_stats(api, conn, args.leagues, args.seasons, limit=args.limit)
                elif target == "player_minutes":
                    ingest.sync_fixture_players(
                        api, conn, [l for l in args.leagues if l in config.MATCH_PLAYER_LEAGUES])
                elif target == "match_events":
                    ingest.sync_match_events(api, conn, config.MATCH_PLAYER_LEAGUES)
                elif target == "other_players":
                    ingest.sync_other_players(api, conn, config.OTHER_PLAYER_LEAGUES)
                elif target in ("players", "injuries"):
                    leagues = [l for l in args.leagues if l in config.PLAYER_LEAGUES] or args.leagues
                    fn = ingest.sync_players if target == "players" else ingest.sync_injuries
                    fn(api, conn, leagues, args.seasons)
                elif target == "player_careers":
                    ingest.sync_player_careers(api, conn)
                elif target == "retired":
                    ingest.check_retired(api, conn)
                elif target == "squads":
                    ingest.sync_squads(api, conn)
                elif target == "coaches":
                    ingest.sync_coaches(api, conn, args.teams)
                elif target == "national_coaches":
                    ingest.sync_national_coaches(api, conn, args.teams)
                elif target == "lineup_coaches":
                    ingest.sync_lineup_coaches(api, conn)
                elif target == "colors":
                    ingest.sync_team_colors(api, conn)
                elif target == "cup_lineups":
                    ingest.sync_cup_lineups(api, conn)
                elif target == "odds":
                    ingest.sync_odds(api, conn, ingest.active_seasons(conn, args.leagues))
        except QuotaExhausted as exc:
            conn.rollback()
            logging.warning("Stopping: %s. Re-run later to resume.", exc)
            return 2
        finally:
            usage.publish()
            logging.info("API calls this run: %d, daily quota left: %s",
                         api.calls_made, api.daily_remaining)
    return 0


if __name__ == "__main__":
    sys.exit(main())
