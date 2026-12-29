"""Are players who break out rated too low? See DESIGN.md. Written before any result was read.

    python experiments/breakouts/run.py    # results.json

../rising_players/run.py reads its figures from here."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import gzip
import hashlib
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
from thecornerfc.models import player_ratings as pr  # noqa: E402

INPUTS = ROOT.parent / 'club_level_speed/inputs.json.gz'
day = lambda y, m: datetime(y, m, 1, tzinfo=timezone.utc)
DEV = [day(2022, 7), day(2023, 1), day(2023, 7)]
TEST = [day(2024, 7), day(2025, 1), day(2025, 7), day(2026, 1)]
NORM_END, AHEAD, SEEN = day(2022, 7), timedelta(days=350), timedelta(days=120)
MIN_NOW, MIN_NEXT, BREAKOUT = 600, 900, 5.
ARMS = (1500, 1000, 750, 500, 250)
SEED, DRAWS = 20261229, 2000
NS = len(pr.STATS) - 3


def load():
    encoded = gzip.decompress(INPUTS.read_bytes()); data = json.loads(encoded)
    fx = {f[0]: f for f in data['fixtures']}; when = {k: datetime.fromisoformat(f[1]) for k, f in fx.items()}
    side = defaultdict(int); on = 8 + pr.STATS[3:].index('shots_on')
    for a in data['apps']:
        side[a[0], a[1]] += a[on] or 0
    rows = []
    for a in data['apps']:
        f = fx[a[0]]; home = a[1] == f[4]
        opp, own = (f[12], f[13]) if home else (f[13], f[12])          # 12 is the away side's xG, 13 the home side's
        n = a[on] or 0
        pxg = pr.XG_SCALE * own * n / side[a[0], a[1]] if own is not None and side[a[0], a[1]] else pr.GOALS_PER_SHOT_ON * n
        rows.append(tuple(a[:8]) + (f[3], f[2], 'FT') + tuple(a[8:8 + NS]) + (pxg, opp))
    rows = [tuple(r) for r in pr.possession_adjusted(rows)]
    rows.sort(key=lambda r: when[r[0]])
    level = {}
    for k, f in fx.items():
        level[k, f[4]], level[k, f[5]] = f[9], f[11]
    return data, fx, when, rows, level, hashlib.sha256(encoded).hexdigest()


def blank():
    return {'sums': dict.fromkeys(pr.SUMS, 0.), 'roles': Counter(), 'broad': Counter(), 'club': 0., 'club_mins': 0.}


def add(e, r, level):
    pr._add_season(e, r); lt = level.get((r[0], r[1]))
    if lt is not None:
        e['club'] += lt * r[3]; e['club_mins'] += r[3]


def norms(rows):
    """pr._norms, with a stat the early data lacks (a centre-back's side's xG against) given no say."""
    seasons, got = defaultdict(blank), defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r[9] in pr.REFERENCE:
            pr._add_season(seasons[r[2], r[8]], r)
    for e in seasons.values():
        if e['sums']['minutes'] >= 900 and pr.season_group(e) in pr.WEIGHTS:
            for k, v in pr.metrics(e['sums']).items():
                if v is not None:
                    got[pr.season_group(e)][k].append(v)
    return {g: {k: (float(np.mean(d[k])), float(np.std(d[k])) or 1.) if k in d else (0., np.inf) for k in pr.WEIGHTS[g]} for g, d in got.items()}


class World:
    """The data, with percentiles, averages and the age curve from before NORM_END."""

    def __init__(self):
        self.data, self.fx, self.when, self.rows, self.level, self.sha = load()
        self.born = {p[0]: datetime.fromisoformat(p[2][:10]).replace(tzinfo=timezone.utc) for p in self.data['players'] if p[2]}
        self.name = {p[0]: p[1] for p in self.data['players']}; self.team = dict(self.data['teams'])
        self.by = defaultdict(list)
        for r in self.rows:
            self.by[r[2]].append(r)
        old = [r for r in self.rows if self.when[r[0]] < NORM_END]
        self.norms = norms(old); ref, seasons = defaultdict(list), defaultdict(blank)
        for r in old:
            add(seasons[r[2], r[8]], r, self.level)
        for (_, _), e in seasons.items():
            if e['sums']['minutes'] >= 900 and pr.season_group(e) in self.norms:
                g = pr.season_group(e); ref[g].append(self.score(e, g))
        self.ref = {g: sorted(v) for g, v in ref.items()}
        change, ages = [], []                                         # what a year does to the same player, by age
        for (p, s), e in seasons.items():
            n = seasons.get((p, s + 1))
            if n and p in self.born and min(e['sums']['minutes'], n['sums']['minutes']) >= 900:
                a, b = self.evidence(e), self.evidence(n)
                if a and b:
                    change.append(b[0] - a[0]); ages.append(s + 1 - self.born[p].year)
        self.slope = np.polyfit(ages, change, 1)

    def score(self, e, g):
        m = e['sums']['minutes']
        return (pr._stat_score(e['sums'], g, self.norms) * m + pr.MINUTES_PRIOR * pr.SHRINK_MINUTES) / (m + pr.SHRINK_MINUTES)

    def evidence(self, e):
        """(production's rank for the season, stats percentile, club level, position), outfield only."""
        g = pr.season_group(e)
        if g not in self.norms or g == 'GK' or not e['club_mins']:
            return None
        club = e['club'] / e['club_mins']; pct = pr.stretched_pct(self.score(e, g), self.ref[g])
        return pr.final_rank(pct, club, g), pct, club, g

    def curve(self, age):
        """Points above or below his peak at an age; flat outside 17 to 36."""
        a = np.clip(age, 17, 36); b, c = self.slope; peak = np.clip(-c / b if b < 0 else 27, 22, 31)
        return b * (a ** 2 - peak ** 2) / 2 + c * (a - peak)

    def at(self, cut, future=True):
        """Every eligible player's figures at a date."""
        out = []
        for p, apps in self.by.items():
            past = [r for r in apps if self.when[r[0]] < cut]
            if not past or self.when[past[-1][0]] < cut - SEEN or p not in self.born:
                continue
            seasons = defaultdict(blank)
            for r in past:
                add(seasons[r[8]], r, self.level)
            now = past[-1][8]; m = seasons[now]['sums']['minutes']
            if m < MIN_NOW:
                continue
            ev = {s: v for s, e in seasons.items() for v in [self.evidence(e)] if v}
            if now not in ev:
                continue
            age = (cut - self.born[p]).days / 365.25; c = self.curve(age); w0 = pr.PRIOR_MINUTES
            w = {s: seasons[s]['sums']['minutes'] * pr.LEVEL_DECAY ** (now - s) for s in ev}
            part = {s: w[s] * (ev[s][0] - self.curve(age - (now - s))) for s in ev}; start = w0 * pr.PRIOR_LEVEL['OUT']
            before = (start + sum(v for s, v in part.items() if s != now)) / (w0 + sum(v for s, v in w.items() if s != now)) + c
            base = (start + sum(part.values())) / (w0 + sum(w.values())) + c
            row = {'player': p, 'cut': cut, 'age': age, 'minutes': m, 'evidence': ev[now][0], 'pct': ev[now][1], 'club': ev[now][2], 'group': ev[now][3],
                   'league': past[-1][9], 'team': past[-1][1], 'before': before, 'base': base, 'gap': ev[now][0] - before, 'entry': seasons[now],
                   'past_minutes': sum(seasons[s]['sums']['minutes'] for s in ev if s != now), 'season': now,
                   'last_pct': ev[now - 1][1] if now - 1 in ev and seasons[now - 1]['sums']['minutes'] >= 450 else None,
                   'last_club': ev[now - 1][2] if now - 1 in ev else None, 'clubs': {r[1] for r in past}}
            row['ability'] = ability(row, 1500)
            if future:
                row['next'] = [r for r in apps if cut <= self.when[r[0]] < cut + AHEAD]
                e = blank()
                for r in row['next']:
                    add(e, r, self.level)
                v = self.evidence(e) if e['sums']['minutes'] >= MIN_NEXT else None; row['target'] = v[0] if v else None
            out.append(row)
        return out


def ability(r, k):
    return r['base'] + (r['evidence'] - r['base']) * r['minutes'] / (r['minutes'] + k)


def spread(values, who):
    """Mean and 95% interval, resampling players."""
    values = np.asarray(values, float)
    if len(values) < 30:
        return {'n': len(values)}
    ids, at = np.unique(who, return_inverse=True); s, n = np.bincount(at, values), np.bincount(at); rng = np.random.default_rng(SEED)
    d = [s[i].sum() / n[i].sum() for _ in range(DRAWS) for i in [rng.integers(0, len(ids), len(ids))]]
    return {'n': len(values), 'mean': float(values.mean()), 'ci95': np.quantile(d, [.025, .975]).tolist()}


def main():
    w = World(); keep = lambda cuts: [r for c in cuts for r in w.at(c) if r['target'] is not None]
    dev, test = keep(DEV), keep(TEST); hot = lambda rows: [r for r in rows if r['gap'] >= BREAKOUT]
    err = lambda rows, k: np.array([(r['target'] - ability(r, k)) ** 2 for r in rows])
    dev_mse = {k: float(err(hot(dev), k).mean()) for k in ARMS}; pick = min(ARMS[1:], key=dev_mse.get); h = hot(test); who = [r['player'] for r in h]
    old, new = err(h, 1500), err(h, pick); d = spread(new - old, who); under = lambda rows: spread([r['target'] - r['ability'] for r in rows], [r['player'] for r in rows])
    up = lambda r: r['last_club'] is not None and r['club'] >= r['last_club'] + 40
    looks = {'everyone': test, 'not breakouts': [r for r in test if r['gap'] < BREAKOUT], 'breakouts': h, 'gap 10+': [r for r in h if r['gap'] >= 10],
             'breakouts, 21 or under': [r for r in h if r['age'] < 22], 'breakouts, 22 to 25': [r for r in h if 22 <= r['age'] < 26],
             'breakouts, 26 or over': [r for r in h if r['age'] >= 26], 'breakouts, new to a higher level': [r for r in h if up(r)],
             'breakouts, attackers (ST, W, AM)': [r for r in h if r['group'] in ('ST', 'W', 'AM')],
             'breakouts, attackers new to a higher level': [r for r in h if up(r) and r['group'] in ('ST', 'W', 'AM')]}
    res = {'generated_at': datetime.now(timezone.utc).isoformat(), 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'input_sha256': w.sha,
           'model_source_sha256': hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(), 'age_slope': w.slope.tolist(),
           'development_mse': dev_mse, 'development_breakouts': len(hot(dev)), 'chosen_k': pick, 'test_mse': {k: float(err(h, k).mean()) for k in ARMS},
           'finished_above_ability_by': {k: under(v) for k, v in looks.items()},
           'summary': {'metric': 'mse', 'evaluation': 'backtest', 'unseen': 'partly',
                       'label': f'Breakout players (5+ points above their past), 2024-07 onwards: next 350 days\' rank evidence, squared error, this season kept by minutes / (minutes + {pick}) against 1,500',
                       'n': len(h), 'baseline': float(old.mean()), 'after': float(new.mean()), 'delta': float(new.mean() - old.mean()), 'interval': d['ci95'],
                       'passes': bool(d['ci95'][1] < 0 and new.mean() <= .995 * old.mean())}}
    (ROOT / 'results.json').write_text(json.dumps(res, indent=1, allow_nan=False) + '\n'); print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
