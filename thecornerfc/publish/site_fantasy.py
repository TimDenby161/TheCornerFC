"""Everything derived from the fantasy games (FPL and Fantasy EFL). Owner-only: what is built here
goes to the database for the owner's sign-in (store_owner_doc), never into a public file or table.
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..models.predictions import UPCOMING_STATUSES
from .site_files import OUT_DIR, _r, _write_json_file, store_owner_doc

# the export's one log, whichever module writes to it
log = logging.getLogger("thecornerfc.publish.export")


FANTASY_RESULTS = Path(__file__).resolve().parent.parent.parent / "experiments" / "fantasy_v1" / "results.json"


def _fantasy_progress(conn, model="fantasy-v1.1"):
    """Accrual of a prospective fantasy test (P8: v1.1): finished fixtures with one of the model's
    snapshots before kickoff."""
    if conn.execute("select to_regclass('public.fantasy_fixture_snapshots')").fetchone()[0] is None:
        return {"state": "not_started"}
    first, rows, fixtures, rounds = conn.execute(
        """select min(s.captured_at), count(*), count(distinct s.fixture_id), count(distinct (f.season, f.round))
                  filter (where f.status_short = 'FT')
           from fantasy_fixture_snapshots s join fixtures f using (fixture_id)
           join model_versions mv using (model_version_id)
           where s.source = 'prospective' and mv.version_name = %s""", [model]).fetchone()
    done = conn.execute(
        """select count(distinct s.fixture_id) from fantasy_fixture_snapshots s join fixtures f using (fixture_id)
           join model_versions mv using (model_version_id)
           where s.source = 'prospective' and mv.version_name = %s and f.status_short = 'FT'""", [model]).fetchone()[0]
    return {"state": "capturing" if first else "waiting", "first_capture": first.isoformat() if first else None,
            "snapshots": rows, "fixtures": fixtures, "finished_fixtures": done, "finished_rounds": rounds}


def export_fantasy(conn, out_dir=OUT_DIR):
    """fpl.json: the fantasy model's validation findings (experiments/fantasy_v1/results.json) and
    the prospective test's progress. Uses no FPL data. Not critical: any problem skips the file."""
    try:
        r = json.loads(FANTASY_RESULTS.read_text(encoding="utf-8"))
        t = r["test"]
        pick = lambda m: {k: m[k] for k in ("n", "mae", "rmse", "pearson", "spearman", "mean_pred", "mean_actual", "bias_pct")}
        names = ("model", "recent5", "ppg", "flat_team_goals", "v1_1")
        seg = lambda name, keys=None: {g: {k: pick(v[k]) for k in ("model", "recent5", "ppg")}
                                       for g, v in t["segments"][name].items() if keys is None or g in keys}
        calib = lambda c: {"ece": c["ece"], "n": c["n"], "mean_p": c["mean_p"], "rate": c["rate"],
                           "bins": [[b["n"], b["mean_p"], b["rate"]] for b in c["bins"]]}
        s = r["success"]
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "test": {"rows": r["rows"]["test"], "train_rows": r["rows"]["train"],
                     "validation_rows": r["rows"]["validation"], "from": "2024-07-01",
                     "rounds": t["round_wins"]["recent5"]["rounds"]},
            "criteria": [
                {"key": "benchmarks", "pass": s["1_beats_ppg_and_recent_on_mae_and_rmse"],
                 "mae_vs_recent": t["vs"]["recent5"]["mae"], "mse_vs_recent": t["vs"]["recent5"]["mse"]},
                {"key": "bias", "pass": s["2_bias_within_limits"], **s["2_detail"]},
                {"key": "calibration", "pass": s["3_calibration"], **s["3_detail"]},
                {"key": "match_model", "pass": s["4_beats_flat_team_goals"], "mae_vs_flat": t["vs"]["flat_team_goals"]["mae"]}],
            "overall": {k: pick(t["overall"][k]) for k in names},
            "top_n": {k: t["top_n"][k] for k in names},
            "round_wins": t["round_wins"]["recent5"],
            "vs_regulars": {k: t["vs_regulars"][k]["mae"] for k in ("recent5", "ppg")},
            "segments": {"regular": seg("regular"), "position": seg("position"),
                         "round_bucket": seg("round_bucket"), "ability_band": seg("ability_band", ("80+", "70-80", "60-70")),
                         "season": seg("season")},
            "minutes": {k: t["minutes"][k] for k in ("mae", "recent5_mae", "rmse", "recent5_rmse", "mean_pred", "mean_actual")},
            "availability_minutes_mae": t["availability_variant_detail"]["minutes_mae"],
            "start_calibration": calib(t["start_calibration"]),
            "clean_sheet_calibration": calib(r["test_team_checks"]["team_clean_sheet"]),
            "validation_clean_sheet_ece": r["validation_team_checks"]["team_clean_sheet"]["ece"],
            "components": {k: {"pred": v["mean_pred"], "actual": v["mean_actual"]} for k, v in t["components"].items()},
            "saves": {"validation_terciles": r["validation_team_checks"]["saves_terciles"],
                      "posthoc_gk_bias": r["posthoc_with_saves"]["position_v1_bias_pct"]["G"]},
            "v1_1_gk_bias": t["segments"]["position"]["G"]["v1_1"]["bias_pct"],
            "coverage_outside_share": r["coverage"]["outside_share"],
            "fpl_rows_available": sum(r["fpl_audit"].values()),
            "prospective": dict(_fantasy_progress(conn), target_rounds=10, target_rows=3000),
        }

        _write_json_file(Path(out_dir) / "fpl.json", payload)
    except Exception:
        conn.rollback()         # a failed query must not leave the export's connection aborted
        log.exception("Fantasy findings export skipped")


PREDICTION_GWS = 38                     # gameweeks ahead: the rest of the season (owner, 2026-12-23)
PUBLISHED_FANTASY_PARAMS = Path(__file__).resolve().parent.parent / "fantasy_games" / "fantasy_params_v1_7.json"   # the FPL tab shows v1.7
FPL_POSITIONS = {"GKP": "G", "DEF": "D", "MID": "M", "FWD": "F"}
# v1.5's figures behind the goal / penalty / FPL assist lines of the breakdown
# The chance of starting and of playing 60 minutes or more, last in each cell: Who starts reads them
START_CELLS = ("p_start", "p60")
PENALTY_CELLS = ("exp_np_goals", "exp_pen_goals", "exp_pen_misses", "exp_fpl_pen_assists", "exp_fpl_other_assists")


def _fpl_state(conn):
    """From the latest FPL capture: ({api player: (position letter, price tenths, status, chance, FPL id)},
    {(api home, api away): gameweek}, captured_at). Empty without a capture."""
    cap = conn.execute("""select capture_id, season, fixtures, captured_at from fpl_captures
                          order by captured_at desc, capture_id desc limit 1""").fetchone()
    if not cap:
        return {}, {}, None
    capture_id, season, fixtures, captured = cap
    players = {}
    for api, pos, price, status, chance, fpl_id in conn.execute(
            """select m.api_id, s.position, s.price_tenths, s.status, s.chance_next_round, s.fpl_player_id
               from fpl_player_states s join fpl_id_map_current m
                 on m.kind = 'player' and m.season = %s and m.fpl_id = s.fpl_player_id
               where s.capture_id = %s and m.api_id is not null order by s.fpl_player_id""", [season, capture_id]):
        players.setdefault(api, (FPL_POSITIONS.get(pos), price, status, chance, fpl_id))
    teams = dict(conn.execute("""select fpl_id, api_id from fpl_id_map_current
                                 where kind = 'team' and season = %s and api_id is not null""", [season]).fetchall())
    gws = {(teams[f["fpl_team_h"]], teams[f["fpl_team_a"]]): f["event_id"] for f in fixtures
           if f.get("event_id") and f.get("fpl_team_h") in teams and f.get("fpl_team_a") in teams}
    return players, gws, captured


def _round_number(name):
    try:
        return int(str(name).rsplit("-", 1)[-1])
    except ValueError:
        return None


def _placings(gw, move):
    """[(gameweek, chance)] a match counts in: its own, or that and the ones it may move to."""
    if not move:
        return [(gw, 1.0)] if gw is not None else []
    off, to = move
    stays = 1 - off
    return [*([(gw, stays)] if gw is not None and stays > 0.005 else []), *sorted(to.items())]


HEX = re.compile(r"[0-9a-fA-F]{6}")


def _kits(conn, team_ids):
    """{team: [shirt, number]}: each club's home kit colours (hex, no #) from team_colors, for the
    club circle beside each player. A bad shirt colour leaves the club out, a bad number colour is None."""
    ok = lambda v: v.lower() if isinstance(v, str) and HEX.fullmatch(v) else None
    return {t: [ok(s), ok(n)] for t, s, n in conn.execute(
        "select team_id, shirt, number from team_colors where team_id = any(%s)", [team_ids]) if ok(s)}


def _owned(conn):
    """{player: FPL ownership %} from the fpl_team doc the FPL job writes just before the export,
    for the Own column on Fantasy points (owner's decision 2026-12-13). {} when there is none."""
    row = conn.execute("select doc->'owned' from fpl_owner_docs where name = 'fpl_team'").fetchone()
    got = row[0] if row else None
    return {str(k): v for k, v in got.items() if isinstance(v, (int, float))} if isinstance(got, dict) else {}


def fantasy_prediction_payload(fixtures, teams_out, doc, fpl_players, names, team_info, *, source, captured=None, kits=None,
                               owned=None, moves=None):
    """fpl_predictions.json from fantasy_snapshots.build output. fixtures: {fixture: (gameweek,
    home, away, kickoff)}; fpl_players: fpl_state()'s players. Points are rescored with the FPL
    position where one is known, since FPL scores by its own position.
    moves: double_gameweeks.likely_moves(): a match likely to leave its gameweek counts there, and in
    the gameweek it would land in, by the chance of each; such a cell ends with that chance."""
    from ..fantasy_games import fantasy as fm
    from ..fantasy_games.fantasy_gameweek import rescored
    params = doc["params"]
    moves = moves or {}
    places = {f: _placings(v[0], moves.get(f)) for f, v in fixtures.items()}
    gws = sorted({g for g, *_ in fixtures.values() if g is not None})
    index = {g: i for i, g in enumerate(gws)}
    first = {g: min(k for gg, _, _, k in fixtures.values() if gg == g) for g in gws}
    parts = [*fm.COMPONENT_POINTS, *(fm.EXTRA_POINTS if "bonus_beta" in params else ())]   # v1.1 has no extras
    pens = "penalties" in params          # v1.5: penalties after goals, FPL-only assists after assists
    if pens:
        parts.insert(parts.index("goal_points") + 1, "penalty_points")
        parts.insert(parts.index("assist_points") + 1, "fpl_assist_points")
    players, cells = {}, {}
    for fid, team, _, preds, inputs in teams_out:
        _, home, away, _ = fixtures[fid]
        for p in preds:
            pid = p["player_id"]
            fpl = fpl_players.get(pid)
            if source == "fpl" and fpl_players and not fpl:
                continue     # not in FPL at his club: left it, though our match history still has him
            p = rescored(p, fpl and fpl[0], doc)
            if pid not in players:
                players[pid] = [pid, names.get(pid, str(pid)), team, p["position"], fpl[0] if fpl else None,
                                fpl[1] if fpl else None, fpl[2] if fpl else None, fpl[3] if fpl else None,
                                inputs["availability"].get(str(pid)),
                                fpl[4] if fpl and len(fpl) > 4 else None]   # FPL's own id: My team matches a visitor's squad by it
            for gw, chance in places[fid]:
                if gw not in index:
                    continue
                cells.setdefault(pid, []).append([index[gw], away if team == home else home, team == home,
                                                  _r(p["expected_points"] * chance), round(p["exp_minutes"] * chance),
                                                  _r(p["exp_goals"] * chance), _r(p["exp_assists"] * chance),
                                                  _r(p["p_clean_sheet"]), [_r(p[k] * chance) for k in parts],
                                                  *([_r(p[k] * chance) for k in PENALTY_CELLS] if pens else []),
                                                  *[_r(p[k]) for k in START_CELLS],
                                                  *([round(chance, 2)] if chance < 1 else [])])
    players = {pid: v for pid, v in players.items() if pid in cells}
    order = sorted(players, key=lambda pid: -sum(c[3] for c in cells[pid]))
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "model": doc["version_name"], "source": source,
            "fpl_captured_at": captured.isoformat() if captured else None,
            "gameweeks": [{"id": g, "first_kickoff": first[g].isoformat()} for g in gws],
            "teams": {str(t): v for t, v in team_info.items()},
            "kits": {str(t): v for t, v in (kits or {}).items()},
            "owned": {str(k): v for k, v in (owned or {}).items()},
            "fields": ["player", "name", "team", "position", "fpl_position", "price", "fpl_status", "fpl_chance", "availability",
                       "fpl_id"],
            "cell_fields": ["gw", "opponent", "home", "xp", "minutes", "goals", "assists", "p_clean_sheet", "parts",
                            *([k.removeprefix("exp_") for k in PENALTY_CELLS] if pens else []), *START_CELLS, "chance"],
            "moves": [{"home": fixtures[f][1], "away": fixtures[f][2], "gw": fixtures[f][0], "chance": round(p, 2),
                       "to": [[g, round(q, 2)] for g, q in sorted(to.items())]}
                      for f, (p, to) in sorted(moves.items(), key=lambda m: (fixtures[m[0]][0] or 0, -m[1][0], m[0]))],
            "part_fields": [k.removesuffix("_points") for k in parts],
            "players": [players[pid] for pid in order], "cells": [sorted(cells[pid]) for pid in order]}


def _likely_moves(conn, double_gameweeks, season, fixtures, now):
    """double_gameweeks.load() for the matches to come. Not critical: without it every match counts
    in the gameweek FPL gives it."""
    try:
        starts = {}
        for gw, _, _, kickoff in fixtures.values():
            if gw is not None:
                starts[gw] = min(starts.get(gw, kickoff.date()), kickoff.date())
        return double_gameweeks.load(conn, season, {f: (gw, h, a, k.date()) for f, (gw, h, a, k) in fixtures.items()},
                                     starts, now)
    except Exception:
        conn.rollback()
        log.exception("Likely double gameweeks skipped")
        return {}


def export_fantasy_predictions(conn, doc=None):
    """fpl_predictions: every player's expected points for the rest of the season's gameweeks, with
    the matches likely to move between them (double_gameweeks.py)
    (FPL's gameweeks once FPL is captured, else API-Football rounds), with FPL position and price.
    Same code as the fantasy snapshots, with v1.7's frozen parameters (the version the site shows)
    unless doc is given. Owner only (store_owner_doc). Returns the document (None when skipped), for
    the social doc's fantasy lists. Not critical: a failure skips it."""
    try:
        from ..fantasy_games import double_gameweeks, fantasy_snapshots
        now = datetime.now(timezone.utc)
        fpl_players, fpl_gws, captured = _fpl_state(conn)
        upcoming = conn.execute(
            """select fixture_id, round, home_team_id, away_team_id, kickoff, season from fixtures
               where league_id = %s and status_short = any(%s) and kickoff > %s order by kickoff""",
            [fantasy_snapshots.PL, list(UPCOMING_STATUSES), now]).fetchall()
        source = "fpl" if fpl_gws else "rounds"
        fixtures = {}
        for fid, name, home, away, kickoff, _ in upcoming:
            gw = fpl_gws.get((home, away)) if fpl_gws else _round_number(name)
            fixtures[fid] = (gw, home, away, kickoff)
        keep = sorted({g for g, *_ in fixtures.values() if g is not None})[:PREDICTION_GWS]
        moves = _likely_moves(conn, double_gameweeks, upcoming[0][5], fixtures, now) if fpl_gws and keep else {}
        # FPL has no gameweek for it and we can't guess one: a blank until rescheduled
        fixtures = {f: v for f, v in fixtures.items() if v[0] in keep or (v[0] is None and f in moves)}
        moves = {f: m for f, m in moves.items() if f in fixtures}
        if not fixtures:
            return
        horizon = max(v[3] for v in fixtures.values()) - now + timedelta(days=1)
        doc, teams_out = fantasy_snapshots.build(conn, list(fixtures), now=now, horizon=horizon,
                                                 doc=doc or fantasy_snapshots.load_params(PUBLISHED_FANTASY_PARAMS))
        pids = sorted({p["player_id"] for *_, preds, _ in teams_out for p in preds})
        names = dict(conn.execute("select player_id, name from players where player_id = any(%s)", [pids]).fetchall())
        team_ids = sorted({t for v in fixtures.values() for t in v[1:3]})
        team_info = {t: [n, c] for t, n, c in conn.execute(
            "select team_id, name, code from teams where team_id = any(%s)", [team_ids])}
        payload = fantasy_prediction_payload(fixtures, teams_out, doc, fpl_players, names, team_info,
                                             source=source, captured=captured, kits=_kits(conn, team_ids),
                                             owned=_owned(conn), moves=moves)
        store_owner_doc(conn, "fpl_predictions", payload)
        return payload
    except Exception:
        conn.rollback()
        log.exception("Fantasy predictions export skipped")


def export_efl_fantasy(conn, out_dir=OUT_DIR):
    """efl_predictions: expected Fantasy EFL points for Championship, League One and League Two
    players and clubs (efl_fantasy.py). Owner only (store_owner_doc): nothing is written to out_dir.
    Not critical: a failure skips it."""
    try:
        from ..fantasy_games import efl_fantasy
        doc = efl_fantasy.payload(conn)
        if doc:
            store_owner_doc(conn, "efl_predictions", doc)
    except Exception:
        conn.rollback()
        log.exception("EFL fantasy export skipped")
