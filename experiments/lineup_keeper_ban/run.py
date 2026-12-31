"""Line-up keepers after a ban (DESIGN.md): the evaluator, written and committed before its results were
read. experiments/lineup_red_card/run.py's replay, read for keepers only.

    python scripts/environment.py production
    python experiments/lineup_keeper_ban/run.py
"""
import importlib.util
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("lineup_red_card_run", HERE.parent / "lineup_red_card" / "run.py")
red = importlib.util.module_from_spec(spec)
spec.loader.exec_module(red)
base, config, db = red.base, red.config, red.db
UTC = timezone.utc
ARM = "keepers_only"
NAMES = ("production", "cover_ban", ARM)


def chances(rec, fitted):
    """{arm: {player: chance}}"""
    old, cover = base.chances(rec, None, fitted), base.chances(rec, "cover_ban", fitted)
    keepers = [c for c in rec[1] if c[1] == "GK"]
    h = base.HISTORIES["keepers"]
    new = base.shifted([base.logit(c[2][h]) for c in keepers], fitted["keeper"])
    return {"production": old, "cover_ban": cover, ARM: {**cover, **dict(zip((c[0] for c in keepers), new))}}


def compare(rows, new, old):
    """rows: [(kickoff, players, sheet, {arm: chances})]"""
    return base.bootstrap([(k, sum(base.loss({p: ch[new][p] for p in ps}, s)) - sum(base.loss({p: ch[old][p] for p in ps}, s)), len(ps))
                           for k, ps, s, ch in rows])


def main():
    conn = db.connect()
    conn.read_only = True
    environment = conn.execute("select site.environment()").fetchone()[0]
    if environment != "production":
        raise SystemExit(f"reads production, not {environment}")
    for k, p, words in conn.execute(
            """select f.kickoff, i.player_id, concat(i.reason, i.type) from injuries i
               join fixtures f using (fixture_id) where f.kickoff >= %s""", [datetime(2020, 7, 1, tzinfo=UTC)]):
        if "card" in words.lower() or "suspen" in words.lower():
            base.BANS.add((k, p))
    red.RED.update(conn.execute("""select f.kickoff, fp.player_id from fixture_players fp join fixtures f using (fixture_id)
                               where (fp.red_cards > 0 or fp.yellow_cards > 1) and f.kickoff >= %s""",
                            [datetime(2020, 7, 1, tzinfo=UTC)]).fetchall())
    red.KEEPERS.update(r[0] for r in conn.execute(
        "select player_id from fixture_players where position = 'G' and minutes > 0 group by player_id having count(*) > 0"))
    sheets, about = defaultdict(set), {}
    for p, f, t, k in conn.execute(
            """select fp.player_id, f.fixture_id, fp.team_id, f.kickoff from fixture_players fp join fixtures f using (fixture_id)
               where fp.started and f.status_short = any(%s) and f.league_id = any(%s) and f.kickoff >= %s""",
            [list(config.FINISHED_STATUSES), list(config.MATCH_PLAYER_LEAGUES), base.TRAIN0]):
        sheets[(f, t)].add(p)
        about[f] = k
    conn.rollback()
    data = {"before": [], "test": []}
    missed = defaultdict(list)            # team -> [(kickoff, fixture)] in order, to find the first match after a ban
    for f, t, xi in base.replay(conn):
        k, sheet = about.get(f), sheets.get((f, t))
        rec = k and base.RECORDS.get((k, frozenset(p for p, _ in xi)))
        if rec and sheet and len(sheet) == 11:
            data["before" if k < base.TEST0 else "test"].append((k, t, rec, sheet))
            missed[t].append(k)
    conn.close()

    fitted = json.loads((HERE.parent / "lineup_cover" / "results.json").read_text())["fitted"]
    out = {"environment": environment, "extracted_at": datetime.now(UTC).isoformat(), "code": "experiments/lineup_keeper_ban/run.py",
           "team_matches": {k: len(v) for k, v in data.items()}}
    everyone, right = [], []
    for period, sides in data.items():
        rows, back = [], []
        for k, t, rec, sheet in sides:
            ch = chances(rec, fitted)
            keepers = [c for c in rec[1] if c[1] == "GK"]
            if any(abs(c[2][base.HISTORIES["keepers"]] - c[2][base.HISTORIES["ban"]]) > 0.01 for c in keepers):
                rows.append((k, [c[0] for c in keepers], sheet, ch))
            last = [x for x in missed[t] if x < k][-1:]
            back.extend(([ch[a][c[0]] for a in NAMES], c[0] in sheet) for c in keepers if last and (last[0], c[0]) in base.BANS)
            if period == "test":
                everyone.append((k, list(ch["production"]), sheet, ch))
                new, old = (len(base.eleven(rec, ch[a]) & sheet) for a in (ARM, "production"))
                right.append((k, new - old, 1, old, new))
        out[period] = {
            "team_matches_touched": len(rows),
            "log_loss": {a: sum(x for _, ps, s, ch in rows for x in base.loss({p: ch[a][p] for p in ps}, s)) / sum(len(r[1]) for r in rows) for a in NAMES},
            "against_cover_ban": compare(rows, ARM, "cover_ban"), "against_production": compare(rows, ARM, "production"),
            "predicted_keeper_started": {a: sum(max(ps, key=lambda p: ch[a][p]) in s for _, ps, s, ch in rows) / len(rows) for a in NAMES},
            "first_match_after_a_ban": {"n": len(back), **{a: sum(b[0][i] for b in back) / len(back) for i, a in enumerate(NAMES)},
                                        "started": sum(b[1] for b in back) / len(back)}}
    out["everyone_against_production"] = compare(everyone, ARM, "production")
    out["correct_starters"] = {"production": sum(r[3] for r in right) / len(right), ARM: sum(r[4] for r in right) / len(right),
                               **base.bootstrap([r[:3] for r in right])}
    b, t = out["before"], out["test"]
    out["rules"] = {
        "1_before_below_cover_ban": b["against_cover_ban"]["ci95"][1] < 0, "1_before_no_higher_than_production": b["against_production"]["mean"] <= 0,
        "2_test_no_higher_than_cover_ban": t["against_cover_ban"]["mean"] <= 0, "2_test_no_higher_than_production": t["against_production"]["mean"] <= 0,
        "3_everyone_below_production": out["everyone_against_production"]["ci95"][1] < 0, "3_starters_no_lower": out["correct_starters"]["mean"] >= 0}
    out["passes"] = all(out["rules"].values())
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
