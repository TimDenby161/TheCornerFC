"""Line-up availability (DESIGN.md): the evaluator, written and committed before its results were read.

1. Read-only extracts: league and cup fixtures, injury lists, who played and started, and FPL's
   flagged players in every capture (with the gameweek of each PL fixture).
2. One run of player_ratings.compute_player_ratings on the read-only connection, writers stubbed
   (as experiments/lineup_slots). _pick_lineup is wrapped: production's answer is returned
   unchanged and, for each finished league team-match, the eleven is also picked per arm.
3. Correct starters per arm, paired differences with a UTC-week bootstrap.

    python scripts/environment.py production
    python experiments/lineup_availability/run.py
"""
import inspect
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from thecornerfc import config  # noqa: E402
from thecornerfc.evidence import lineup_snapshots  # noqa: E402
from thecornerfc.fantasy_games import fantasy as fm  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
PL = 39
SEED, DRAWS = 20261215, 2000
FPL_MIN_AHEAD, FPL_MAX_AHEAD = timedelta(hours=48), timedelta(days=7)
VALIDATION = (datetime(2023, 7, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC))
TEST_START = datetime(2024, 7, 1, tzinfo=UTC)
ARMS = ("final", "blind", "carry", "fpl", "fpl_carry", "final_fpl")

LEAGUE = {}                # fixture -> league
PREVIOUS = {}              # (fixture, team) -> the team's previous fixture
LISTS = defaultdict(set)   # (fixture, team) -> players listed "Missing Fixture"
PLAYED = defaultdict(set)  # (fixture, team) -> players with minutes
CAPTURES = []              # [(captured_at, season, event, {(api home, api away): event}, {api player: state})]
PICKS = {}                 # (fixture, team) -> {arm: set(eleven)}
_original = pr._pick_lineup


def carry(fid, team):
    prev = PREVIOUS.get((fid, team))
    return LISTS[(prev, team)] - PLAYED[(prev, team)] if prev else set()


def fpl(kickoff, home, away):
    """(players at no chance, {player: chance} for doubtful) from the latest capture 48 h to 7 days
    before kickoff, or None when there is none."""
    for captured, season, next_event, events, states in reversed(CAPTURES):
        if captured <= kickoff - FPL_MIN_AHEAD:
            if captured < kickoff - FPL_MAX_AHEAD:
                return None
            event = events.get((home, away))
            out, scale = set(), {}
            for p, state in states.items():
                a = fm.fpl_availability(state, kickoff, next_event, event)
                if a == 0:
                    out.add(p)
                elif a < 1:
                    scale[p] = a
            return out, scale
    return None


def _wrapped(weight, out, raw_score, kickoff, formation, roles_of, start_model, last_role_of=None):
    got = _original(weight, out, raw_score, kickoff, formation, roles_of, start_model, last_role_of)
    caller = sys._getframe(1)
    if caller.f_code.co_name != "compute_player_ratings":
        return got
    v = caller.f_locals
    fid, team, home, away, upcoming = v["fid"], v["team"], v["home"], v["away"], v["upcoming"]
    if upcoming or fid not in LEAGUE:
        return got
    pick = lambda w, o: {x[0] for x in _original(w, o, raw_score, kickoff, formation, roles_of,
                                                 start_model, last_role_of)[2]}
    arms = {"final": {x[0] for x in got[2]}, "blind": pick(weight, set()), "carry": pick(weight, carry(fid, team))}
    if LEAGUE[fid] == PL and (f := fpl(kickoff, home, away)) is not None:
        fout, scale = f
        scaled = Counter({p: c * scale.get(p, 1) for p, c in weight.items()})
        arms["fpl"] = pick(scaled, fout)
        arms["fpl_carry"] = pick(scaled, fout | carry(fid, team))
        arms["final_fpl"] = pick(scaled, set(out) | fout)
        arms["_fpl_zero"] = fout
    PICKS[(fid, team)] = arms
    return got


def replay(conn):
    names = inspect.signature(pr._write)
    saved = (pr._write, lineup_snapshots.capture_predictions, pr._pick_lineup)
    pr._write = lambda *a, **k: names.bind(*a, **k)
    lineup_snapshots.capture_predictions = lambda *a, **k: None
    pr._pick_lineup = _wrapped
    try:
        pr.compute_player_ratings(conn)
    finally:
        pr._write, lineup_snapshots.capture_predictions, pr._pick_lineup = saved
        conn.rollback()


def week(k):
    return tuple(k.astimezone(UTC).isocalendar()[:2])


def bootstrap(diffs):
    if not diffs:
        return None
    weeks = defaultdict(list)
    for k, d in diffs:
        weeks[week(k)].append(d)
    groups = list(weeks.values())
    rng = random.Random(SEED)
    draws = []
    for _ in range(DRAWS):
        pick = [groups[rng.randrange(len(groups))] for _ in groups]
        draws.append(sum(sum(g) for g in pick) / sum(len(g) for g in pick))
    draws.sort()
    return {"mean": sum(d for _, d in diffs) / len(diffs), "n": len(diffs),
            "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]], "weeks": len(groups)}


def main():
    conn = db.connect()
    conn.read_only = True
    environment = conn.execute("select site.environment()").fetchone()[0]
    fixtures = conn.execute(
        """select fixture_id, kickoff, league_id, home_team_id, away_team_id from fixtures
           where status_short = any(%s) and (league_id = any(%s) or kickoff >= %s) order by kickoff, fixture_id""",
        [list(config.FINISHED_STATUSES), config.MATCH_PLAYER_LEAGUES, config.CUP_LINEUPS_FROM]).fetchall()
    kickoff_of = {}
    last = {}
    for fid, k, lg, h, a in fixtures:
        kickoff_of[fid] = k
        if lg in config.MATCH_PLAYER_LEAGUES:
            LEAGUE[fid] = lg
        for t in (h, a):
            if t in last:
                PREVIOUS[(fid, t)] = last[t]
            last[t] = fid
    for fid, team, player in conn.execute(
            "select fixture_id, team_id, player_id from injuries where type = 'Missing Fixture'"):
        LISTS[(fid, team)].add(player)
    starters = defaultdict(set)
    for fid, team, player, started in conn.execute(
            "select fixture_id, team_id, player_id, coalesce(started, false) from fixture_players where minutes > 0"):
        PLAYED[(fid, team)].add(player)
        if started:
            starters[(fid, team)].add(player)
    teams = defaultdict(dict)
    for season, fpl_id, api in conn.execute(
            "select season, fpl_id, api_id from fpl_id_map_current where kind = 'team' and api_id is not null"):
        teams[season][fpl_id] = api
    states = defaultdict(dict)
    for cid, api, status, chance, news in conn.execute(
            """select s.capture_id, m.api_id, s.status, s.chance_next_round, s.news from fpl_player_states s
               join fpl_captures c using (capture_id)
               join fpl_id_map_current m on m.kind = 'player' and m.season = c.season and m.fpl_id = s.fpl_player_id
               where s.status <> 'a' and m.api_id is not null order by s.fpl_player_id"""):
        states[cid].setdefault(api, (status, chance, news))
    for cid, captured, season, event, fx in conn.execute(
            "select capture_id, captured_at, season, event_id, fixtures from fpl_captures order by captured_at, capture_id"):
        tm = teams.get(season, {})
        events = {(tm[f['fpl_team_h']], tm[f['fpl_team_a']]): f['event_id'] for f in fx or []
                  if f.get('event_id') and f.get('fpl_team_h') in tm and f.get('fpl_team_a') in tm}
        CAPTURES.append((captured, season, event, events, states.get(cid, {})))
    conn.rollback()
    replay(conn)

    rows = []                  # (kickoff, league, {arm: correct starters}, {arm: FPL-zero starters picked})
    for (fid, team), arms in PICKS.items():
        sheet = starters.get((fid, team))
        if not sheet or len(sheet) != 11:
            continue
        zero = arms.get("_fpl_zero", set())
        rows.append((kickoff_of[fid], LEAGUE[fid],
                     {a: len(arms[a] & sheet) for a in ARMS if a in arms},
                     {a: len(arms[a] & zero) for a in ARMS if a in arms}))

    def paired(rr, a, b):
        return bootstrap([(r[0], r[2][a] - r[2][b]) for r in rr if a in r[2] and b in r[2]])

    pl_fpl = [r for r in rows if r[1] == PL and "fpl" in r[2]]
    other_test = [r for r in rows if r[1] != PL and r[0] >= TEST_START]
    other_val = [r for r in rows if r[1] != PL and VALIDATION[0] <= r[0] < VALIDATION[1]]
    pl_test = [r for r in rows if r[1] == PL and r[0] >= TEST_START]
    out = {"environment": environment, "extracted_at": datetime.now(UTC).isoformat(),
           "code": "experiments/lineup_availability/run.py", "fpl_captures": len(CAPTURES),
           "team_matches_scored": len(rows),
           "means": {name: {"n": len(rr), **{a: sum(r[2][a] for r in rr) / len(rr) for a in ARMS
                                              if rr and all(a in r[2] for r in rr)}}
                     for name, rr in (("pl_with_fpl", pl_fpl), ("other_test", other_test),
                                      ("other_validation", other_val), ("pl_test", pl_test))},
           "A_fpl_vs_blind_pl": paired(pl_fpl, "fpl", "blind"),
           "B_carry_vs_blind_other_test": paired(other_test, "carry", "blind"),
           "B_carry_vs_blind_other_validation": paired(other_val, "carry", "blind"),
           "check_fpl_carry_vs_fpl_pl": paired(pl_fpl, "fpl_carry", "fpl"),
           "check_final_fpl_vs_final_pl": paired(pl_fpl, "final_fpl", "final"),
           "check_carry_vs_blind_pl_test": paired(pl_test, "carry", "blind"),
           "check_final_vs_blind_pl_fpl": paired(pl_fpl, "final", "blind"),
           "fpl_zero_starters_picked_pl": {a: sum(r[3][a] for r in pl_fpl) for a in ARMS}}
    a, b, c = out["A_fpl_vs_blind_pl"], out["B_carry_vs_blind_other_test"], out["check_final_fpl_vs_final_pl"]
    out["A_passes"] = bool(a and a["mean"] > 0 and a["ci95"][0] > 0)
    out["B_passes"] = bool(b and b["mean"] > 0 and b["ci95"][0] > 0)
    out["final_fpl_not_worse"] = bool(c and c["ci95"][0] > -0.05)
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
