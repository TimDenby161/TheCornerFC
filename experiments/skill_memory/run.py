"""Last 20 appearances or a longer, fading memory, for each skill score. See DESIGN.md. Written
before any result was read; never edited after. Reads .cache/recent_form_inputs.pickle."""
import bisect
import hashlib
import json
import pickle
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.models.positions import group as role_group  # noqa: E402

DEV = [datetime(y, m, 1, tzinfo=timezone.utc) for y, m in ((2022, 7), (2023, 1), (2023, 7), (2024, 1))]
TEST = [datetime(y, m, 1, tzinfo=timezone.utc) for y, m in ((2024, 7), (2025, 1), (2025, 7), (2026, 1))]
MINUTES, SEED, DRAWS = 900, 20260927, 400
OUT = ("CB", "FB", "WB", "DM", "CM", "AM", "W", "ST")
BACK = ("CB", "FB", "WB", "DM", "CM")
FIELDS = pr.SUMS + ("starts", "full")
AT = {k: i for i, k in enumerate(FIELDS)}


def lost(s):
    tries = s["passes"] + s["dribbles"]
    gone = tries - s["passes_accurate"] - s["dribbles_won"]
    return -gone / tries if tries >= 100 and gone >= 0 else None


def forward(s):
    front, back = s["shots_on"] + s["key_passes"] + s["dribbles"], s["tackles"] + s["interceptions"] + s["blocks"]
    return front / (front + back) if front + back > 0 else None


per90 = lambda k, sign=1: lambda s: sign * s[k] * 90 / s["minutes"]
NEW = {"threat": (per90("pxg"), ("CM", "AM", "W", "ST")), "security": (lost, OUT), "tackling": (per90("tackles"), BACK),
       "reading": (per90("interceptions"), BACK), "blocking": (per90("blocks"), BACK[:4]),
       "hard_to_pass": (per90("dribbled_past", -1), BACK[:4]), "discipline": (per90("fouls_committed", -1), BACK),
       "lasts": (lambda s: s["full"] / s["starts"] if s["starts"] else None, OUT), "forward": (forward, OUT)}


def players():
    with open(ROOT / ".cache/recent_form_inputs.pickle", "rb") as fh:
        data = pickle.load(fh)
    when = {f[0]: f[1] for f in data["fixtures"]}
    rows = sorted((r for r in data["appearances"] if r[0] in when and r[10] in ("FT", "AET", "PEN")), key=lambda r: when[r[0]])
    env = data.get("environment")
    del data
    rows = pr.player_xg(pr.possession_adjusted(rows))
    out = defaultdict(lambda: ([], [], []))
    for r in rows:
        if not r[3]:
            continue
        s = pr._row_stats({"stats": r[11:], "minutes": r[3], "opp_xg": r[-1]})
        s["starts"], s["full"] = int(bool(r[4])), int(bool(r[4]) and r[3] >= 85)
        dates, stats, roles = out[r[2]]
        dates.append(when[r[0]]); stats.append([s.get(k) or 0 for k in FIELDS]); roles.append((r[6], r[5]))
    return {p: (d, np.array(s, float), roles) for p, (d, s, roles) in out.items()}, env


def rows_at(people, day):
    out = []
    for p, (dates, stats, roles) in people.items():
        i = bisect.bisect_left(dates, day)
        lo = max(i - 20, bisect.bisect_left(dates, day - timedelta(days=540)))
        hi = min(i + 20, bisect.bisect_left(dates, day + timedelta(days=365)))
        if stats[lo:i, 0].sum() < MINUTES or stats[i:hi, 0].sum() < MINUTES:
            continue
        started = Counter(r for r, _ in roles[lo:i] if r)
        g = role_group(started.most_common(1)[0][0]) if started else role_group(None, roles[i - 1][1])
        far = max(i - 100, bisect.bisect_left(dates, day - timedelta(days=1100)))
        w = .5 ** (np.arange(i - far)[::-1] / 30)
        out.append((p, g, *(dict(zip(FIELDS, v)) for v in (stats[lo:i].sum(0), w @ stats[far:i], stats[i:hi].sum(0)))))
    return out


def recipes(rows):
    """{skill: (figure of a sums dict, positions)}: a recipe of several stats is standardised on the
    last-20 figures of the outfield rows."""
    ms = [pr.metrics(r[2]) for r in rows if r[1] in pr.SKILL_MIX]
    norm = {}
    for k in {k for rec in pr.SKILLS.values() for k in rec}:
        v = np.array([m[k] for m in ms if m[k] is not None], float)
        if len(v):
            norm[k] = (v.mean(), v.std() or 1)

    def mixed(recipe):
        def f(s):
            m = pr.metrics(s)
            known = [(k, w) for k, w in recipe.items() if m[k] is not None and k in norm]      # as skill_scores
            return sum(w * (m[k] - norm[k][0]) / norm[k][1] for k, w in known) if known else None
        return f
    out = {k: (mixed(rec), tuple(g for g in pr.SKILL_MIX if pr.SKILL_MIX[g].get(k, 0) > 0)) for k, rec in pr.SKILLS.items()}
    out.update({k: ((lambda f: lambda s: f(pr.metrics(s)))(f), ("GK",)) for k, f in pr.KEEPER_SKILLS.items()})
    return {**out, **NEW}


def table(rows):
    out = {}
    for skill, (f, groups) in recipes(rows).items():
        got = [(r[0], f(r[2]), f(r[3]), f(r[4]), r[2]["minutes"], r[3]["minutes"]) for r in rows if r[1] in groups]
        a = np.array([g for g in got if None not in g], float)
        if len(a) < 50:
            continue
        z = (a[:, 1:3] - a[:, 1].mean()) / a[:, 1].std()
        m = a[:, 4:6]
        out[skill] = (a[:, 0].astype(int), (z * m + pr.MINUTES_PRIOR * pr.SHRINK_MINUTES) / (m + pr.SHRINK_MINUTES), a[:, 3])
    return out


def rho(a, b):
    return np.corrcoef(rankdata(a), rankdata(b))[0, 1]


def score(tables, skill):
    return [float(np.mean([rho(t[skill][1][:, i], t[skill][2]) for t in tables if skill in t])) for i in (0, 1)]


def interval(tables, skill):
    ids = np.unique(np.concatenate([t[skill][0] for t in tables]))
    at = [np.searchsorted(ids, t[skill][0]) for t in tables]
    rng, d = np.random.default_rng(SEED), []
    for _ in range(DRAWS):
        times = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))
        one = []
        for t, i in zip(tables, at):
            k = np.repeat(np.arange(len(i)), times[i])
            x, y = t[skill][1][k], rankdata(t[skill][2][k])
            one.append(np.corrcoef(rankdata(x[:, 1]), y)[0, 1] - np.corrcoef(rankdata(x[:, 0]), y)[0, 1])
        d.append(np.mean(one))
    return np.quantile(d, [.025, .975]).tolist()


def main():
    people, env = players()
    print("loaded", len(people), flush=True)
    dev, test = [table(rows_at(people, d)) for d in DEV], [table(rows_at(people, d)) for d in TEST]
    print("tables built", flush=True)
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "environment": env,
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "model_source_sha256": hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(), "skills": {}}
    for skill in test[0]:
        d, t, ci = score(dev, skill), score(test, skill), interval(test, skill)
        out["skills"][skill] = {"rows": sum(len(x[skill][0]) for x in test), "development": d, "test": t, "delta": t[1] - t[0],
                                "ci95": ci, "passes": bool(d[1] > d[0] and ci[0] > 0)}
        print(f"{skill:16} dev {d[0]:.3f} {d[1]:.3f}  test {t[0]:.3f} {t[1]:.3f}  ci {ci[0]:+.3f} {ci[1]:+.3f}  {out['skills'][skill]['passes']}", flush=True)
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
