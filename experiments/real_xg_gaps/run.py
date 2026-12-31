"""The club rank with PitchAPI's xG in the matches the feed has none for, against production. See
DESIGN.md. Written before any result was read."""
import copy
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent
sys.path[:0] = [str(ROOT), str(ROOT.parent / "shots_proxy")]
import fetch  # noqa: E402  (puts the repository and research_frame on the path)
import frame  # noqa: E402
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("shots_proxy_run", ROOT.parent / "shots_proxy/run.py")
proxy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(proxy)
from thecornerfc.models import ranking  # noqa: E402

TEST_FROM = "2025-09-01"
LIVE = dict(goals_weight=ranking.SHOTS_GOALS_WEIGHT, k=ranking.K_FACTOR_SHOTS)
MOVE = dict(pull=ranking.MOVER_PULL, boost=ranking.NEW_CLUB_BOOST, tau=ranking.NEW_CLUB_MATCHES)


def side_xg(shots, teams):
    """{our team: xG} from a match's shots, or None when it has none with a value."""
    out, seen = dict.fromkeys(teams.values(), 0.0), 0
    for period in (shots or {}).get("periods") or []:
        if period.get("period") == "PenaltyShootout":
            continue
        for shot in period.get("shots") or []:
            team = teams.get(shot.get("team_id"))
            if team is None or shot.get("expected_goals") is None or shot.get("event_type") == "OwnGoal" or shot.get("is_own_goal"):
                continue
            out[team] += shot["expected_goals"]
            seen += 1
    return out if seen else None


def arms(data, con):
    """Production's inputs, and copies with the gaps filled and with every held match replaced."""
    filled, replaced = copy.copy(data), copy.copy(data)
    for d in (filled, replaced):
        d.home_xg, d.away_xg = data.home_xg.copy(), data.away_xg.copy()
    gap = np.isnan(data.home_xg) | np.isnan(data.away_xg)
    was_filled, both, digest = np.zeros(data.n, bool), [], hashlib.sha256()
    for fixture, (match, teams) in sorted(fetch.pairs(con, data).items()):
        body = fetch.held(con, f"/matches/{match}/shots")
        xg = side_xg(body, teams)
        if xg is None:
            continue
        i = data.index[fixture]
        h, a = xg[int(data.home[i])], xg[int(data.away[i])]
        digest.update(f"{fixture},{h:.4f},{a:.4f};".encode())
        replaced.home_xg[i], replaced.away_xg[i] = h, a
        if gap[i]:
            filled.home_xg[i], filled.away_xg[i] = h, a
            was_filled[i] = True
        else:
            both.append((data.home_xg[i] - data.away_xg[i], h - a))
    return filled, replaced, was_filled, np.array(both), digest.hexdigest()


def touched(data, was_filled):
    """Rows where either club had a gap filled in an earlier match."""
    seen, out = set(), np.zeros(data.n, bool)
    for i in range(data.n):
        out[i] = data.home[i] in seen or data.away[i] in seen
        if was_filled[i]:
            seen |= {data.home[i], data.away[i]}
    return out


def main():
    data, con = frame.Data(), fetch.store()
    left = len(fetch.wanted(con, data))
    if left:
        raise SystemExit(f"{left} matches still to fetch: run fetch.py first")
    filled, replaced, was_filled, both, xg_sha = arms(data, con)
    beta = np.array(ranking.SHOTS_XG)
    predicted = {name: proxy.predict(d, beta, LIVE, MOVE) for name, d in (("production", data), ("filled", filled), ("replaced", replaced))}
    every = (data.status == "FT") & ~np.isnan(data.ft_home) & ~np.isnan(data.ft_away) & ~np.isnan(data.pred["home_xg"]) \
        & ~np.isnan(data.pred["p_home"]) & (data.day >= TEST_FROM)
    rows = every & touched(data, was_filled)

    def compare(arm, where):
        d = frame.log_loss(predicted[arm][2][where], data.result[where]) - frame.log_loss(predicted["production"][2][where], data.result[where])
        mean, lo, hi = frame.paired_interval(d, data.week[where], 0.95)
        return {"n": int(where.sum()), "delta": float(mean), "interval": [float(lo), float(hi)]}

    def markets(arm, where):
        events = frame.goal_events(data, where)
        loss = {a: frame.binary_log_loss(frame.goal_markets(predicted[a][0][where], predicted[a][1][where]), events).mean(axis=0)
                for a in (arm, "production")}
        return dict(zip(frame.GOAL_MARKETS, map(float, loss[arm] - loss["production"])))

    main_ = compare("filled", rows)
    result = {"filled": {**main_, "every_match": compare("filled", every), "goal_markets": markets("filled", rows)},
              "replaced": {**compare("replaced", rows), "every_match": compare("replaced", every), "goal_markets": markets("replaced", rows)}}
    names = {}
    for league in np.unique(data.league[rows]):
        where = rows & (data.league == league)
        if where.sum() >= 50:
            names[f"{data.leagues[league]['country']}: {data.leagues[league]['name']}"] = compare("filled", where)
    passes = main_["delta"] < 0 and main_["interval"][1] < 0 and result["filled"]["every_match"]["delta"] <= 0 \
        and all(v <= 0.0005 for v in result["filled"]["goal_markets"].values())
    baseline = float(frame.log_loss(predicted["production"][2][rows], data.result[rows]).mean())
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "environment": "production",
           "input_sha256": hashlib.sha256(frame.INPUTS.read_bytes() + xg_sha.encode()).hexdigest(),
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "gaps_filled": int(was_filled.sum()), "matches_from_test_start": int(every.sum()),
           "both_sources": {"n": len(both), "correlation": float(np.corrcoef(both.T)[0, 1]), "mean_gap": float(np.abs(both[:, 0] - both[:, 1]).mean())},
           "arms": result, "competitions": names,
           "summary": {"metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
                       "label": f"Match results, matches from September 2025 where a club had a gap filled ({main_['n']:,}): "
                                "PitchAPI's xG where the feed has none, against production", "n": main_["n"], "baseline": baseline,
                       "after": baseline + main_["delta"], "delta": main_["delta"], "interval": main_["interval"], "passes": bool(passes)}}
    (ROOT / "results.json").write_text(json.dumps(out, indent=1, allow_nan=False) + "\n")
    print(json.dumps(out["summary"], indent=1))


if __name__ == "__main__":
    main()
