"""A goalkeeper change as a feature in A18's trees (DESIGN.md, MC-0103).

Builds, for each side of every fixture and from matches strictly before it, whether the keeper who
started the club's last recorded match is its usual keeper, the quality gap between them and the
expected keeper's experience; then refits A18's trees walk-forward twice on identical matches: with
A18's 44 features (the baseline) and with the six keeper features added (the candidate). Scored on
the development selection window and once on the final period. A ceiling arm, using the keeper who
actually started, is scored on the final period for context only. Writes results.json with the
register's summary.

Offline: reads experiments/research_frame/inputs.json.gz and experiments/club_level_speed/
inputs.json.gz only, and A18's recipe and measures from experiments/architectures and
experiments/gap_ratings (imported, not changed).

    python experiments/keeper_change_a18/run.py
"""
import bisect
import gzip
import hashlib
import importlib.util
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "research_frame"))
import features  # noqa: E402
import frame  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


arch = _load("architectures_run", ROOT / "experiments" / "architectures" / "run.py")
gapr = _load("gap_ratings_run", ROOT / "experiments" / "gap_ratings" / "run.py")

HERE = Path(__file__).parent
OUT = HERE / "results.json"
PLAYERS = ROOT / "experiments" / "club_level_speed" / "inputs.json.gz"

USUAL_WINDOW = 10
MIN_STARTS = 3
PSEUDO = 10.0
STARTS_CAP = 100
MU_BEFORE = "2021-07-01"
SELECTION_START = "2022-07-01"
LEVEL = 0.99
A18_FINAL = -0.0027992457882088906          # experiments/architectures/results.json, gb
REPRODUCE_WITHIN = 0.0002
NAMES = ["h_gk_changed", "a_gk_changed", "h_gk_gap", "a_gk_gap", "h_gk_starts", "a_gk_starts"]


def when(text):
    t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def keeper_starts(doc):
    """{team: [(kickoff, fixture_id, keeper)]}, {keeper: (kickoffs, cumulative rating sums,
    cumulative rated counts)}, {(fixture_id, team): keeper}, mu: the mean keeper rating before
    MU_BEFORE. Apps rows: fixture_id, team_id, player_id, minutes, started, position, role, rating."""
    kickoff = {f[0]: when(f[1]) for f in doc["fixtures"]}
    by_team, by_keeper, actual = defaultdict(list), defaultdict(list), {}
    cut, early = when(MU_BEFORE), []
    for a in doc["apps"]:
        if a[5] != "G" or not a[4] or a[0] not in kickoff:
            continue
        k = kickoff[a[0]]
        by_team[a[1]].append((k, a[0], a[2]))
        by_keeper[a[2]].append((k, a[7]))
        actual[(a[0], a[1])] = a[2]
        if a[7] is not None and k < cut:
            early.append(a[7])
    for v in by_team.values():
        v.sort()
    prefix = {}
    for keeper, starts in by_keeper.items():
        starts.sort(key=lambda s: s[0])
        times, sums, counts, s, c = [], [0.0], [0], 0.0, 0
        for k, r in starts:
            times.append(k)
            if r is not None:
                s, c = s + r, c + 1
            sums.append(s)
            counts.append(c)
        prefix[keeper] = (times, sums, counts)
    return by_team, prefix, actual, float(np.mean(early))


def quality(prefix, keeper, k, mu):
    times, sums, counts = prefix[keeper]
    j = bisect.bisect_left(times, k)
    return (sums[j] + PSEUDO * mu) / (counts[j] + PSEUDO), j


def keeper_features(data, by_team, prefix, actual, mu, use_actual):
    """The six features over the frame's fixtures; with use_actual the expected keeper is the one
    who actually started the fixture where recorded."""
    n = data.n
    f = {name: np.full(n, np.nan) for name in NAMES}
    times = {t: [s[0] for s in v] for t, v in by_team.items()}
    for i in range(n):
        k = when(data.kickoff[i])
        for side, team in (("h", data.home[i]), ("a", data.away[i])):
            starts = by_team.get(team)
            if not starts:
                continue
            j = bisect.bisect_left(times[team], k)
            if j < MIN_STARTS:
                continue
            recent = starts[max(0, j - USUAL_WINDOW):j]
            counts = Counter(s[2] for s in recent)
            top = max(counts.values())
            usual = next(s[2] for s in reversed(recent) if counts[s[2]] == top)
            expected = recent[-1][2]
            if use_actual:
                expected = actual.get((data.fixture_id[i], team), expected)
            qu, _ = quality(prefix, usual, k, mu)
            qe, ne = quality(prefix, expected, k, mu)
            f[f"{side}_gk_changed"][i] = float(expected != usual)
            f[f"{side}_gk_gap"][i] = qu - qe
            f[f"{side}_gk_starts"][i] = float(min(ne, STARTS_CAP))
    return f


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    t0 = time.time()
    chosen = json.loads(arch.CHOSEN.read_text())
    data = frame.Data()
    rep, hx, ax, base = arch.baseline(data)
    frame_digest, players_digest = digest(frame.INPUTS), digest(PLAYERS)
    report = {"generated_at": None, "code_sha256": digest(__file__),
              "input_sha256": hashlib.sha256((frame_digest + players_digest).encode()).hexdigest(),
              "inputs": {"research_frame": frame_digest, "club_level_speed": players_digest},
              "frame_sha256": digest(frame.__file__), "features_sha256": digest(features.__file__),
              "architectures_sha256": digest(arch.__file__), "gap_ratings_sha256": digest(gapr.__file__),
              "chosen_sha256": digest(arch.CHOSEN), "level": LEVEL}

    with gzip.open(PLAYERS, "rt", encoding="utf-8") as fh:
        players = json.load(fh)
    by_team, prefix, actual, mu = keeper_starts(players)
    report["keeper_rating_mu"] = mu

    feats = features.build(data, rep, hx, ax)
    kf = keeper_features(data, by_team, prefix, actual, mu, use_actual=False)
    ceiling = keeper_features(data, by_team, prefix, actual, mu, use_actual=True)
    feats.update(kf)

    lam, mu_dc = arch.DC(data, **chosen["dc"]["setting"]).run(frame.BURN_IN_END, frame.FINAL_END)
    feats["dc_margin"], feats["dc_total"] = lam - mu_dc - (hx - ax), lam + mu_dc - (hx + ax)
    base_names = chosen["gb"]["features"]
    params, shrink = chosen["gb"]["params"], chosen["gb"]["shrink"]
    usable = data.scored & ~np.isnan(hx)

    def trees(fs, names, blocks, end, train_rows, rows):
        dm, dt = arch.gb_fit_predict(data, fs, names, hx, ax, blocks, end, params, train_rows)
        gh, ga = arch.gb_apply(hx, ax, dm, dt, shrink)
        return gh, ga, gapr.probabilities(gh, ga, rows)

    rows = data.final
    known = ~np.isnan(kf["h_gk_changed"]) & ~np.isnan(kf["a_gk_changed"])
    changed = (kf["h_gk_changed"] == 1) | (kf["a_gk_changed"] == 1)
    report["coverage"] = {"final": int(rows.sum()), "both_known": int((rows & known).sum()),
                          "either_changed": int((rows & changed).sum()),
                          "either_side_known": int((rows & (~np.isnan(kf["h_gk_changed"]) | ~np.isnan(kf["a_gk_changed"]))).sum())}
    print("coverage", report["coverage"], flush=True)

    select = data.development & (data.day >= SELECTION_START)
    dev = {label: trees(feats, names, arch.GB_BLOCKS_DEV, frame.DEVELOPMENT_END, usable & data.development, select)
           for label, names in (("a18", base_names), ("a18_gk", base_names + NAMES))}
    d_dev = gapr.diff(data, select, dev["a18"][2], dev["a18_gk"][2])
    report["development"] = {"n": int(select.sum()), "log_loss": frame.paired_interval(d_dev, data.week[select], 0.95)}
    print("development", report["development"], flush=True)

    fin = {label: trees(feats, names, arch.GB_BLOCKS_FINAL, frame.FINAL_END, usable, rows)
           for label, names in (("a18", base_names), ("a18_gk", base_names + NAMES))}
    p_a18, p_gk = fin["a18"][2], fin["a18_gk"][2]

    reproduced = frame.compare(data, rows, base[rows], p_a18[rows], 0.95)["log_loss"][0]
    valid = abs(reproduced - A18_FINAL) <= REPRODUCE_WITHIN
    report["reproduction"] = {"a18_vs_production": reproduced, "registered": A18_FINAL, "valid": valid}
    print("reproduction", report["reproduction"], flush=True)

    primary = frame.compare(data, rows, p_a18[rows], p_gk[rows], LEVEL)
    d_fin = gapr.diff(data, rows, p_a18, p_gk)
    primary["log_loss_95"] = frame.paired_interval(d_fin, data.week[rows], 0.95)
    goals = gapr.goal_markets(data, rows, fin["a18"][:2], fin["a18_gk"][:2])
    primary["goal_markets"] = goals
    primary["either_keeper_changed"] = gapr.segment(data, rows, changed, p_a18, p_gk)
    primary["both_known"] = gapr.segment(data, rows, known, p_a18, p_gk)
    primary["leagues"] = gapr.segment(data, rows, data.is_league, p_a18, p_gk)
    primary["cups"] = gapr.segment(data, rows, ~data.is_league, p_a18, p_gk)
    report["final"] = primary
    verdict = gapr.verdict(primary, report["development"]["log_loss"][0], goals)
    if not valid:
        verdict["label"] = "invalid: the baseline did not reproduce A18"
    report["verdict"] = verdict

    # the ceiling: the keeper who actually started, known about an hour before kickoff; decides nothing
    cfeats = dict(feats)
    cfeats.update(ceiling)
    c = trees(cfeats, base_names + NAMES, arch.GB_BLOCKS_FINAL, frame.FINAL_END, usable, rows)
    d_c = gapr.diff(data, rows, p_a18, c[2])
    report["ceiling_actual_keeper"] = {
        "log_loss_95": frame.paired_interval(d_c, data.week[rows], 0.95),
        "either_keeper_changed": gapr.segment(data, rows,
                                              (ceiling["h_gk_changed"] == 1) | (ceiling["a_gk_changed"] == 1), p_a18, c[2])}
    print("ceiling", report["ceiling_actual_keeper"], flush=True)

    report["vs_production"] = {
        "a18": frame.compare(data, rows, base[rows], p_a18[rows], 0.95),
        "a18_gk": frame.compare(data, rows, base[rows], p_gk[rows], 0.95)}

    baseline_ll = float(frame.log_loss(p_a18[rows], data.result[rows]).mean())
    after_ll = baseline_ll + float(d_fin.mean())
    mean, lo, hi = primary["log_loss_95"]
    report["summary"] = {
        "metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
        "label": "A18 + goalkeeper-change features (last match's keeper against the usual one) against A18, "
                 "final 2024-07-01 to 2026-10-11, identical matches, trees as A18; verdict: " + verdict["label"],
        "n": int(rows.sum()), "baseline": baseline_ll, "after": after_ll, "delta": after_ll - baseline_ll,
        "interval": [lo, hi], "passes": bool(valid and verdict["label"] == "passes the screen")}
    report["seconds"] = time.time() - t0
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, indent=1, default=float) + "\n")
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
