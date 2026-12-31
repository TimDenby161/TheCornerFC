// @ts-nocheck
// My FPL team: transfer plan and chip advice from the fantasy model's expected points
// (fpl_predictions) and the owner's squad (fpl_team). Pure functions, no page code; carried over
// from the old site's assets/fpl-planner.js (fplPlanner.d.ts says what they take and give).
//
// Plan: a beam search over the next HORIZON gameweeks, each judged on the LOOK from it. Each week every kept plan may roll its
// free transfer, or make the best one, two or (with 3+ free) three transfers; a transfer beyond
// the free ones costs HIT points. A squad is scored by its best legal XI (captain doubled) plus a
// little for the bench, later weeks weighted down by DECAY. The constants are judgment, not fitted.
const HORIZON = 38;          // weeks the transfer plan covers: the rest of the season (owner, 2026-12-23)
const LOOK = 10;            // weeks ahead each week's transfers are judged on (a later one weighs under a third)
const DECAY = 0.9;          // weight of each later week: predictions further out assume today's form and fitness
const BENCH_WEIGHT = 0.1;   // bench points count a little: they come on when a starter doesn't play
const FT_VALUE = 1.5;       // a free transfer still banked at the end of the plan
const HIT = 4, MAX_FT = 5, CLUB_LIMIT = 3;
const BEAM = 10, SINGLES = 8, DOUBLES = 6, CANDIDATES = 10, POOL = 60;
const FAR = { beam: 4, singles: 5, doubles: 3 };   // a lighter search from week LOOK on: those weeks are planned again long before they come
const MIN_GAIN = 0.05;
// Owner's rule (2026-10-28): a squad player FPL lists as out (injured, suspended, unavailable,
// left) with no expected points in any week of the plan is sold in the first week, hits and all,
// rather than benched while other transfers come first.
const OUT = new Set(["i", "s", "u", "n"]);
// A chip is advised for a week once its expected gain there reaches this, else held (unless its
// window closes within the predictions). Set above an ordinary week's: a bench is worth ~12 and
// a captain ~7 most weeks, so these want a double gameweek or a standout fixture.
const CHIP_PLAY = { "3xc": 10, bboost: 18, freehit: 12, wildcard: 15 };
const CHIP_ORDER = ["wildcard", "freehit", "bboost", "3xc"];
const EXACT = 3;            // Free Hit weeks searched exactly: the best by the quick answer, and as many by what money no object would gain

// ---- data
// Players keyed by API-Football id (negative FPL id for a squad player we can't match), with
// expected points per week in view (weeks: FPL gameweeks from the next deadline on)
function prepare(pred, team) {
  const start = team.next_event;
  const weeks = pred.gameweeks.map((g, idx) => ({ id: g.id, first_kickoff: g.first_kickoff, idx })).filter((g) => g.id >= start);
  if (!weeks.length || weeks[0].id !== start) return null;
  const H = Math.min(HORIZON, weeks.length);
  const kOf = new Map(weeks.map((g, k) => [g.idx, k]));
  const f = Object.fromEntries(pred.fields.map((k, i) => [k, i]));
  const c = Object.fromEntries(pred.cell_fields.map((k, i) => [k, i]));
  const players = new Map();
  const blank = () => ({ penalty: new Array(weeks.length).fill(0), xp: new Array(weeks.length).fill(0),
    minutes: new Array(weeks.length).fill(0), goals: new Array(weeks.length).fill(0), assists: new Array(weeks.length).fill(0), start: new Array(weeks.length).fill(null), fixtures: weeks.map(() => []) });
  pred.players.forEach((r, i) => {
    if (!r[f.fpl_position] || r[f.price] == null) return;       // FPL doesn't list him: can't be bought
    const p = { id: r[f.player], name: r[f.name], pos: r[f.fpl_position], team: r[f.team], price: r[f.price],
      status: r[f.fpl_status], chance: r[f.fpl_chance], ...blank() };
    for (const cell of pred.cells[i]) {
      const k = kOf.get(cell[c.gw]);
      if (k == null) continue;
      p.xp[k] += cell[c.xp];
      for (const s of ["minutes", "goals", "assists"]) p[s][k] += cell[c[s]] ?? 0;
      // his chance of starting: with two matches that week, at least one of them
      const s = cell[c.p_start];
      if (s != null && cell[c.chance] == null) p.start[k] = p.start[k] == null ? s : 1 - (1 - p.start[k]) * (1 - s);
      p.penalty[k] += cell[c.parts]?.[pred.part_fields?.indexOf("penalty")] ?? 0;
      p.fixtures[k].push({ opponent: cell[c.opponent], home: cell[c.home], ...(cell[c.chance] == null ? {} : { chance: cell[c.chance] }) });
    }
    players.set(p.id, p);
  });
  const squad = [], sell = {};
  for (const s of team.squad) {
    const id = s.api ?? -s.fpl;
    const known = players.get(id);
    const p = { ...(known || { id, pos: s.pos, team: s.team ?? `fpl${s.fpl_team}`, missing: true, ...blank() }),
      name: s.name, fpl: s.fpl, price: s.price, status: s.status, chance: s.chance };
    players.set(id, p);
    squad.push(id);
    sell[id] = s.sell;
  }
  const ctx = { weeks, H, players, pool: { G: [], D: [], M: [], F: [] }, docs: { pred, team } };
  for (const p of players.values()) {
    if (!p.missing) ctx.pool[p.pos].push(p);
    // p.rem[k]: weighted points from week k to the end of the plan; worth() takes the LOOK from it
    p.rem = new Array(H + 1).fill(0);
    for (let k = H - 1; k >= 0; k--) p.rem[k] = p.rem[k + 1] + DECAY ** k * p.xp[k];
  }
  return { ctx, start: { squad, sell, bank: team.bank } };
}

// A player's weighted points over the weeks a transfer in week k is judged on (orders the candidates)
const reach = (ctx, k) => Math.min(k + LOOK, ctx.H);
const worth = (ctx, p, k) => p.rem[k] - p.rem[reach(ctx, k)];

// ---- who might not start
// Of these players, the ones less likely to start than RISK, the dearest first: a doubt over a star
// matters more than one over a cheap substitute. RISK is judgment, not fitted
const RISK = 0.7;
const atRisk = (ctx, ids, k) => ids.map((id) => ctx.players.get(id)).filter((p) => p.start[k] != null && p.start[k] < RISK)
  .sort((a, b) => b.price - a.price || a.start[k] - b.start[k]).map((p) => p.id);

// ---- scoring
// Best legal XI (1 GK, 3+ DEF, 2+ MID, 1+ FWD): the top keeper, the minimum of each outfield
// line, then the best of the rest. Bench: second keeper first, then outfield by points.
function lineup(ctx, squad, k) {
  const by = { G: [], D: [], M: [], F: [] };
  for (const id of squad) { const p = ctx.players.get(id); by[p.pos].push(p); }
  for (const pos in by) by[pos].sort((a, b) => b.xp[k] - a.xp[k]);
  const xi = [by.G[0], ...by.D.slice(0, 3), ...by.M.slice(0, 2), by.F[0]].filter(Boolean);
  const rest = [...by.D.slice(3), ...by.M.slice(2), ...by.F.slice(1)].sort((a, b) => b.xp[k] - a.xp[k]);
  const need = 11 - xi.length;
  xi.push(...rest.slice(0, need));
  const bench = [by.G[1], ...rest.slice(need)].filter(Boolean);
  const order = [...xi].sort((a, b) => b.xp[k] - a.xp[k]);
  const sum = (ps) => ps.reduce((a, p) => a + p.xp[k], 0);
  const outfieldBench = bench.filter((p) => p.pos !== "G");
  return { xi: xi.map((p) => p.id), bench: bench.map((p) => p.id), captain: order[0]?.id, vice: order[1]?.id,
    points: sum(xi) + (order[0]?.xp[k] || 0), captainPts: order[0]?.xp[k] || 0,
    benchPts: sum(bench), score: sum(xi) + (order[0]?.xp[k] || 0) + BENCH_WEIGHT * sum(outfieldBench) };
}
// lineup().score without the names: what the search asks for tens of thousands of times
const SHAPE = { G: 2, D: 5, M: 5, F: 3 };
const LINES = { G: 0, D: 1, M: 2, F: 3 }, LEAST = [1, 3, 2, 1];
function score(ctx, squad, k) {
  const by = [[], [], [], []], rest = [];
  for (const id of squad) {
    const p = ctx.players.get(id), a = by[LINES[p.pos]], x = p.xp[k];
    let i = a.length;
    while (i && a[i - 1] < x) { a[i] = a[i - 1]; i--; }
    a[i] = x;
  }
  let sum = 0, top = -Infinity, need = 11;
  by.forEach((a, line) => a.forEach((x, i) => {
    if (i < LEAST[line]) { sum += x; need--; if (x > top) top = x; } else if (line) rest.push(x);
  }));
  rest.sort((a, b) => b - a);
  let bench = 0;
  rest.forEach((x, i) => { if (i < need) { sum += x; if (x > top) top = x; } else bench += x; });
  return sum + (top > -Infinity ? top : 0) + BENCH_WEIGHT * bench;
}
const weighted = (ctx, squad, k0, k1, base = 0) => {
  let v = 0;
  for (let k = k0; k < k1; k++) v += DECAY ** (k - base) * score(ctx, squad, k);
  return v;
};

// ---- transfers
function clubsOf(ctx, squad) {
  const m = new Map();
  for (const id of squad) { const t = ctx.players.get(id).team; m.set(t, (m.get(t) || 0) + 1); }
  return m;
}
// moves [{out, in}] -> the new state, or null if over budget or over a club's limit
function apply(ctx, st, moves) {
  let bank = st.bank;
  const squad = [...st.squad], sell = { ...st.sell };
  for (const m of moves) {
    const i = squad.indexOf(m.out);
    if (i < 0 || squad.includes(m.in)) return null;
    const inP = ctx.players.get(m.in);
    if (!inP || inP.pos !== ctx.players.get(m.out).pos) return null;
    bank += sell[m.out] - inP.price;
    delete sell[m.out];
    squad[i] = m.in;
    sell[m.in] = inP.price;
  }
  if (bank < 0) return null;
  for (const n of clubsOf(ctx, squad).values()) if (n > CLUB_LIMIT) return null;
  return { squad, sell, bank };
}
// The visitor's own moves for a week as far as the squad allows: all of them, or without those the
// squad already has (made in FPL since) or can't make (the squad or prices have changed)
function applicable(ctx, st, moves) {
  if (!moves.length || apply(ctx, st, moves)) return moves;
  const kept = [];
  for (const m of moves) if (apply(ctx, st, [...kept, m])) kept.push(m);
  return kept;
}
// What a chip played in week k adds to the squad's points there
function chipPoints(ctx, squad, k, chip) {
  if (chip !== "3xc" && chip !== "bboost") return 0;
  const l = lineup(ctx, squad, k);
  return chip === "3xc" ? l.captainPts : l.benchPts;
}
// The best single, double and (optionally) triple transfers by obj(squad), candidates ordered by quick(player)
function bestMoves(ctx, st, obj, quick, { singles = SINGLES, doubles = DOUBLES, triples = false } = {}) {
  const base = obj(st.squad);
  const inSquad = new Set(st.squad);
  const clubs = clubsOf(ctx, st.squad);
  const cands = {};
  for (const pos in ctx.pool) cands[pos] = ctx.pool[pos].filter((p) => !inSquad.has(p.id)).sort((a, b) => quick(b) - quick(a)).slice(0, POOL);
  const tryMoves = (moves, list) => {
    const next = apply(ctx, st, moves);
    if (!next) return;
    const gain = obj(next.squad) - base;
    if (gain > MIN_GAIN) list.push({ moves, gain, state: next });
  };
  const one = [];
  for (const out of st.squad) {
    const o = ctx.players.get(out), budget = st.bank + st.sell[out];
    let n = 0;
    for (const c of cands[o.pos]) {
      if (c.price > budget || (c.team !== o.team && (clubs.get(c.team) || 0) >= CLUB_LIMIT)) continue;
      tryMoves([{ out, in: c.id }], one);
      if (++n >= CANDIDATES) break;
    }
  }
  one.sort((a, b) => b.gain - a.gain);
  const two = [];
  if (doubles) {
    const top = one.slice(0, 12);
    for (let i = 0; i < top.length; i++) for (let j = i + 1; j < top.length; j++) {
      const [a, b] = [top[i].moves[0], top[j].moves[0]];
      if (a.out !== b.out && a.in !== b.in) tryMoves([a, b], two);
    }
    // two sold to fund two bought: pairs ranked by quick first, the best few scored exactly
    const funded = [];
    for (let i = 0; i < st.squad.length; i++) for (let j = i + 1; j < st.squad.length; j++) {
      const [o1, o2] = [ctx.players.get(st.squad[i]), ctx.players.get(st.squad[j])];
      const budget = st.bank + st.sell[o1.id] + st.sell[o2.id];
      let best = null;
      for (const c1 of cands[o1.pos].slice(0, 8)) for (const c2 of cands[o2.pos].slice(0, 8)) {
        if (c1 === c2 || c1.price + c2.price > budget) continue;
        const est = quick(c1) + quick(c2) - quick(o1) - quick(o2);
        if (!best || est > best.est) best = { est, moves: [{ out: o1.id, in: c1.id }, { out: o2.id, in: c2.id }] };
      }
      if (best && best.est > 0) funded.push(best);
    }
    funded.sort((a, b) => b.est - a.est).slice(0, 15).forEach((f) => tryMoves(f.moves, two));
  }
  const seen = new Set();
  const uniq = (list) => list.sort((a, b) => b.gain - a.gain).filter((m) => {
    const key = m.moves.map((x) => `${x.out}>${x.in}`).sort().join();
    return !seen.has(key) && seen.add(key);
  });
  const res = { singles: uniq(one).slice(0, singles), doubles: uniq(two).slice(0, doubles), triples: [] };
  if (triples) {
    for (const d of res.doubles.slice(0, 3)) {
      const sold = new Set(d.moves.map((m) => m.out));
      const more = bestMoves(ctx, d.state, obj, quick, { singles: 3, doubles: 0 }).singles
        .find((s) => !sold.has(s.moves[0].in) && !d.moves.some((m) => m.in === s.moves[0].out));
      if (more) tryMoves([...d.moves, ...more.moves], res.triples);
    }
    res.triples = uniq(res.triples).slice(0, 3);
  }
  return res;
}

// ---- plan
// Squad players out for the whole plan (OUT): FPL lists them as out and they have no expected points in any week
function outForPlan(ctx, squad) {
  return squad.filter((id) => {
    const p = ctx.players.get(id);
    return OUT.has(p.status) && p.xp.slice(0, LOOK).reduce((a, x) => a + x, 0) < MIN_GAIN;
  });
}
// The best few ways to sell every one of `out` at once: a small beam over them, a player at a
// time, each tried in every order (the first buy can leave too little money for the next)
function replaceAll(ctx, st, out, obj, quick) {
  const orders = out.length > 3 ? [out] : out.reduce((acc, id) => acc.flatMap((o) => [...o.keys(), o.length].map((i) => [...o.slice(0, i), id, ...o.slice(i)])), [[]]);
  const found = new Map();
  for (const order of orders) {
    let paths = [{ moves: [], state: st }];
    for (const id of order) {
      const pos = ctx.players.get(id).pos, grown = [];
      for (const path of paths) {
        const have = new Set(path.state.squad);
        const cands = ctx.pool[pos].filter((p) => !have.has(p.id)).sort((a, b) => quick(b) - quick(a));
        let n = 0;
        for (const c of cands) {
          const next = apply(ctx, path.state, [{ out: id, in: c.id }]);
          if (!next) continue;
          grown.push({ moves: [...path.moves, { out: id, in: c.id }], state: next, v: obj(next.squad) });
          if (++n >= CANDIDATES) break;
        }
      }
      paths = grown.sort((a, b) => b.v - a.v).slice(0, 5);
    }
    for (const p of paths) {
      const key = p.moves.map((m) => `${m.out}>${m.in}`).sort().join();
      if (!found.has(key)) found.set(key, p);
    }
  }
  return [...found.values()].sort((a, b) => b.v - a.v).slice(0, 5);
}
// ft: free transfers for the first week (after any already made in FPL). first: moves fixed for
// the first week (the transfers locked in; [] = locked with none), or null to plan it too.
// own: { k: moves } weeks the visitor has set themselves, kept as they are where the squad allows.
// chip: the chip already played for the first week. A Wildcard or Free Hit makes its transfers free
// and keeps the banked ones, and a Free Hit's squad goes back after the week.
function plan(prep, { ft, first = null, caution = 0, own = {}, chip = null } = {}) {
  const { ctx, start } = prep;
  const H = ctx.H;
  const key = (s) => [...s.squad].sort((a, b) => a - b).join() + `|${s.ft}`;
  const freeChip = chip === "wildcard" || chip === "freehit";
  const out = first || own[0] ? [] : outForPlan(ctx, start.squad);
  let beam = [{ ...start, ft, steps: [], acc: 0 }];
  for (let k = 0; k < H; k++) {
    const oneWeek = k === 0 && chip === "freehit";       // its squad only plays this week
    const obj = (sq) => weighted(ctx, sq, k, oneWeek ? 1 : reach(ctx, k));
    const quick = (p) => (oneWeek ? p.xp[0] : worth(ctx, p, k));
    const next = new Map();
    for (const s of beam) {
      const forced = k === 0 && out.length ? replaceAll(ctx, s, out, obj, quick) : [];
      const options = k === 0 && first ? [{ moves: first }]
        : own[k] ? [{ moves: applicable(ctx, s, own[k]) }]
        : forced.length ? forced
        : (({ singles, doubles, triples }) => [{ moves: [] }, ...singles, ...doubles, ...triples])(
          bestMoves(ctx, s, obj, quick, k < LOOK ? { triples: s.ft >= 3 } : FAR));
      for (const opt of options) {
        const st = opt.moves.length ? opt.state || apply(ctx, s, opt.moves) : s;
        if (!st) continue;
        const n = opt.moves.length;
        const free = k === 0 && freeChip, back = k === 0 && chip === "freehit" ? s : st;
        const hits = free ? 0 : Math.max(0, n - s.ft) * HIT;
        const ftNext = free ? s.ft : Math.min(MAX_FT, Math.max(s.ft - n, 0) + 1);
        // A learned margin affects ranking only. Never count it as an actual points hit.
        const margin = forced.length || (k === 0 && first) || own[k] ? 0 : caution * n;
        const acc = s.acc + DECAY ** k * (score(ctx, st.squad, k) - margin) - hits;
        const cand = { squad: back.squad, sell: back.sell, bank: back.bank, ft: ftNext, acc,
          steps: [...s.steps, { moves: opt.moves, hits, ft: s.ft }],
          est: acc + weighted(ctx, back.squad, k + 1, reach(ctx, k)) + FT_VALUE * ftNext };
        // after a Free Hit every option goes back to one squad: the best week's is kept
        const kk = key(cand);
        if (!next.has(kk) || next.get(kk).est < cand.est) next.set(kk, cand);
      }
    }
    beam = [...next.values()].sort((a, b) => b.est - a.est).slice(0, k < LOOK ? BEAM : FAR.beam);
  }
  const best = beam.reduce((a, b) => (b.acc + FT_VALUE * b.ft > a.acc + FT_VALUE * a.ft ? b : a));
  // replay the chosen steps to report each week's squad, bank and line-up
  let st = { ...start };
  const weeks = best.steps.map((step, k) => {
    const was = st;
    if (step.moves.length) st = apply(ctx, st, step.moves);
    const lu = lineup(ctx, st.squad, k), now = st, played = k === 0 ? chip : null;
    if (played === "freehit") st = was;
    return { k, gw: ctx.weeks[k].id, moves: step.moves, hits: step.hits, ft: step.ft, squad: now.squad, sell: now.sell,
      bank: now.bank, lineup: lu, chip: played, start: was, points: lu.points + chipPoints(ctx, now.squad, k, played) - step.hits };
  });
  const hold = ctx.weeks.slice(0, H).reduce((a, _, k) => a + lineup(ctx, start.squad, k).points + chipPoints(ctx, start.squad, k, k === 0 ? chip : null), 0);
  return { weeks, total: weeks.reduce((a, w) => a + w.points, 0), hold };
}

// Each move's own gain over the LOOK weeks from it, holding the rest of the squad (for display)
function moveGain(prep, st, move, k) {
  const { ctx } = prep;
  const next = apply(ctx, st, [move]);
  if (!next) return null;
  let v = 0;
  for (let j = k; j < reach(ctx, k); j++) v += lineup(ctx, next.squad, j).points - lineup(ctx, st.squad, j).points;
  return v;
}

// ---- chips
function climb(ctx, st, obj, quick) {
  for (let i = 0; i < 30; i++) {
    const m = bestMoves(ctx, st, obj, quick, { singles: 1, doubles: 1 });
    const pick = [...m.singles, ...m.doubles].sort((a, b) => b.gain - a.gain)[0];
    if (!pick) break;
    st = pick.state;
  }
  return st;
}
// The best squad for one week only, as a Free Hit picks it: the most expected points from the XI
// (captain doubled) within the budget (the squad's selling value plus the bank) and three a club,
// with the cheapest bench that fits, then the bench upgraded with what money is left. An exact
// branch-and-bound search, not a climb from the current squad, so two players who share a match
// (a striker and the defender facing him) stay only if each earns his place on his own.
// The bound: for each position, the most any c of its players from the i-th on can give for any
// money left, one of them doubled or none. Clubs enter it as a points charge per player of a
// crowded club, earned back as 3 x the charge: any charge keeps it a true upper bound, and charges
// tuned to the week (subgradient steps) bring it close to the best squad, so the search is short.
// floor: points already reached (the climb's squad): only a squad beating it is returned, else null.
const FORMATIONS = [[3, 4, 3], [3, 5, 2], [4, 3, 3], [4, 4, 2], [4, 5, 1], [5, 2, 3], [5, 3, 2], [5, 4, 1]];
const SQUAD_N = { G: 2, D: 5, M: 5, F: 3 }, XI_N = { G: 1, D: 5, M: 5, F: 3 };
const QUICK_NODES = 2e4;    // nodes a formation gets in a short search, if no XI could be made legal
const FH_NODES = 3e5;       // and in the full one: a cap so the page can't hang; past it the best found stands
const CHARGE_STEPS = 25;    // subgradient steps tuning the club charges
const NEG = -1e9;
function freeHitSquad(ctx, budget, k, floor = -Infinity) {
  const xp = (p) => p.xp[k], cost = (p) => Math.round(p.price);
  const B = Math.floor(budget + 1e-9), W = B + 1;
  let mu = new Map();                                     // club -> points charged per player
  const val = (p) => xp(p) - (mu.get(p.team) || 0);
  const muSum = () => [...mu.values()].reduce((a, v) => a + v, 0);
  // a player is dropped when cheaper-or-equal, better-or-equal players of his position span
  // enough clubs that one of them can always take his place (4 squad-mates, 5 full clubs, + 1)
  const keep = (list, need) => list.filter((p) => {
    const clubs = new Set();
    for (const q of list) {
      if (q === p || xp(q) < xp(p) || q.price > p.price) continue;
      if (xp(q) === xp(p) && q.price === p.price && q.id > p.id) continue;
      clubs.add(q.team);
      if (clubs.size >= need) return false;
    }
    return true;
  });
  const byXp = (a, b) => xp(b) - xp(a) || a.price - b.price || a.id - b.id;
  const POS = ["G", "D", "M", "F"], pick = {}, cheap = {};
  for (const pos of POS) {
    pick[pos] = keep(ctx.pool[pos].filter((p) => xp(p) > 0), SQUAD_N[pos] + 5).sort(byXp);
    cheap[pos] = [...ctx.pool[pos]].sort((a, b) => a.price - b.price || xp(b) - xp(a));
  }
  if (!pick.G.length || cheap.G.length < 2) return null;
  const cheapest = (pos, n) => (cheap[pos].length < n ? Infinity : cheap[pos].slice(0, n).reduce((a, p) => a + cost(p), 0));
  const formations = FORMATIONS.map(([d, m, f]) => {
    const need = { G: 1, D: 5 - d, M: 5 - m, F: 3 - f };
    return { cnt: { G: 1, D: d, M: m, F: f }, need, cap: B - POS.reduce((a, pos) => a + cheapest(pos, need[pos]), 0) };
  }).filter((fm) => fm.cap > 0);

  // per position, t[i][(c*2 + h)*W + b]: the most charged points from c of its players from the
  // i-th on costing at most b, h = 1 with one of them doubled (his points uncharged the second time)
  const table = (items, cmax) => {
    const at = (c, h, b) => (c * 2 + h) * W + b;
    const t = new Array(items.length + 1);
    t[items.length] = new Float64Array((cmax + 1) * 2 * W).fill(NEG).fill(0, 0, W);
    let low = Infinity;                                   // the cheapest of the items so far
    for (let i = items.length - 1; i >= 0; i--) {
      const prev = t[i + 1], cur = Float64Array.from(prev), p = items[i], pr = cost(p), v = val(p), x = xp(p);
      low = Math.min(low, pr);
      for (let c = 1; c <= cmax; c++) for (let b = pr + (c - 1) * low; b <= B; b++) {
        const a0 = prev[at(c - 1, 0, b - pr)], a1 = prev[at(c - 1, 1, b - pr)];
        if (a0 + v > cur[at(c, 0, b)]) cur[at(c, 0, b)] = a0 + v;
        const v1 = Math.max(a1 + v, a0 + v + x);
        if (v1 > cur[at(c, 1, b)]) cur[at(c, 1, b)] = v1;
      }
      t[i] = cur;
    }
    return { t, at, items };
  };
  const tables = (lists = pick) => Object.fromEntries(POS.map((pos) => [pos, table(lists[pos], XI_N[pos])]));
  // a table's c players as [h][b] rows, and two rows joined: the best split of the money
  const row = (tb, c) => [0, 1].map((h) => tb.t[0].subarray(tb.at(c, h, 0), tb.at(c, h, 0) + W));
  const first = (r) => { let i = 0; while (i < W && r[i] <= NEG / 2) i++; return i; };   // the least it can cost
  const joinRows = (A, C) => [0, 1].map((h) => {
    const out = new Float64Array(W).fill(NEG);
    for (const h1 of h ? [0, 1] : [0]) {
      const a = A[h1], nx = C[h - h1], lo = first(nx);
      let last = NEG;
      for (let b1 = first(a); b1 + lo <= B; b1++) {
        const v = a[b1];
        if (v <= last) continue;                    // the same points for more money adds nothing
        last = v;
        for (let b = b1 + lo; b <= B; b++) if (v + nx[b - b1] > out[b]) out[b] = v + nx[b - b1];
      }
    }
    return out;
  });
  // the players behind a whole-XI value, clubs aside: each position's share of the money, then its players
  const traceXI = (T, fm) => {
    const suf = [null, null, null, null];
    suf[3] = row(T.F, fm.cnt.F);
    for (let L = 2; L >= 0; L--) suf[L] = joinRows(row(T[POS[L]], fm.cnt[POS[L]]), suf[L + 1]);
    let h = 1, b = fm.cap;
    const total = suf[0][1][b], out = [];
    if (total < NEG / 2) return null;
    for (let L = 0; L < 4; L++) {
      const tb = T[POS[L]], c = fm.cnt[POS[L]], r = row(tb, c);
      let h1 = h, b1 = b;
      if (L < 3) {
        const target = suf[L][h][b], nx = suf[L + 1];
        search: for (const hh of h ? [0, 1] : [0]) for (let bb = 0; bb <= b; bb++)
          if (Math.abs(r[hh][bb] + nx[h - hh][b - bb] - target) < 1e-7) { h1 = hh; b1 = bb; break search; }
      }
      let cc = c, hc = h1, bc = b1;
      for (let i = 0; cc > 0 && i < tb.items.length; i++) {
        const here = tb.t[i][tb.at(cc, hc, bc)], next = tb.t[i + 1][tb.at(cc, hc, bc)];
        if (Math.abs(here - next) < 1e-7) continue;
        const p = tb.items[i], pr = cost(p);
        if (hc && Math.abs(here - (tb.t[i + 1][tb.at(cc - 1, 0, bc - pr)] + val(p) + xp(p))) < 1e-7) hc = 0;
        out.push(p); cc--; bc -= pr;
      }
      h -= h1; b -= b1;
    }
    return { total: total + 3 * muSum(), players: out };
  };

  let best = null, bestPts = Math.max(floor, NEG / 2), bestFm = null;
  let capped = false;                                    // a search stopped at its node cap   // a branch that can't be afforded bounds at NEG
  const chosen = [], clubs = new Map();
  let charge = 0;                                         // 3 x each club's charge, less one charge per player chosen
  const add = (p, d) => { clubs.set(p.team, (clubs.get(p.team) || 0) + d); charge -= d * (mu.get(p.team) || 0); };
  // the cheapest bench around a full XI, three a club, within the money it leaves (a small search over
  // the price-ordered lists: the cheapest of each position can clash on clubs); null if none fits
  const benchFor = (need) => {
    const inXi = new Set(chosen.map((p) => p.id)), n = new Map(clubs), slots = [], picked = [];
    for (const pos of POS) for (let i = 0; i < need[pos]; i++) slots.push(pos);
    // after slot s, the slots left cost at least their positions' cheapest prices
    const after = new Array(slots.length + 1).fill(0);
    for (let s = slots.length - 1; s >= 0; s--) {
      const pos = slots[s], r = slots.slice(0, s).filter((x) => x === pos).length;
      after[s] = after[s + 1] + (cheap[pos][r] ? cost(cheap[pos][r]) : Infinity);
    }
    let bench = null, least = B - chosen.reduce((a, p) => a + cost(p), 0) + 1;   // what the XI leaves, and a bit
    const fill = (s, from, spent) => {
      if (s === slots.length) { bench = [...picked]; least = spent; return; }
      const list = cheap[slots[s]];
      for (let i = s && slots[s - 1] === slots[s] ? from : 0; i < list.length; i++) {
        const p = list[i];
        if (spent + cost(p) + after[s + 1] >= least) break;   // in price order: none after it is cheaper
        if (inXi.has(p.id) || (n.get(p.team) || 0) >= CLUB_LIMIT) continue;
        picked.push(p); n.set(p.team, (n.get(p.team) || 0) + 1);
        fill(s + 1, i + 1, spent + cost(p));
        picked.pop(); n.set(p.team, n.get(p.team) - 1);
      }
    };
    fill(0, 0, 0);
    return bench;
  };
  // a clubs-aside XI made legal: the weakest player of a club over the limit makes way for the
  // best one his money buys elsewhere; kept if it beats the best squad so far
  const tryXI = (players, fm) => {
    const xi = [...players];
    for (let guard = 0; guard < 11; guard++) {
      const n = new Map();
      for (const p of xi) n.set(p.team, (n.get(p.team) || 0) + 1);
      const over = [...n].find(([, v]) => v > CLUB_LIMIT);
      if (!over) break;
      const out = xi.filter((p) => p.team === over[0]).sort((a, b) => xp(a) - xp(b))[0];
      const room = fm.cap - xi.reduce((a, p) => a + cost(p), 0) + cost(out), have = new Set(xi.map((p) => p.id));
      const inn = pick[out.pos].find((p) => !have.has(p.id) && cost(p) <= room && (n.get(p.team) || 0) < CLUB_LIMIT);
      if (!inn) return;
      xi[xi.indexOf(out)] = inn;
    }
    const pts = xi.reduce((a, p) => a + xp(p), 0) + Math.max(...xi.map(xp));
    if (pts <= bestPts) return;
    chosen.length = 0; chosen.push(...xi); clubs.clear();
    for (const p of xi) clubs.set(p.team, (clubs.get(p.team) || 0) + 1);
    const bench = benchFor(fm.need);
    if (bench && chosen.concat(bench).reduce((a, p) => a + cost(p), 0) <= B) { best = { xi, bench }; bestPts = pts; bestFm = fm; }
    chosen.length = 0; clubs.clear();
  };
  // the search over the players in `pick`, each formation stopped after `per` nodes
  const search = (per) => {
    const T = tables();
    for (const fm of formations) {
      const { cnt, need, cap } = fm;
      const RF = row(T.F, cnt.F), RMF = joinRows(row(T.M, cnt.M), RF);
      const levels = [{ tb: T.D, c: cnt.D, next: RMF }, { tb: T.M, c: cnt.M, next: RF }, { tb: T.F, c: cnt.F, next: null }];
      // the most the rest of a branch can add: level lv from its i-th player on, then the levels after it
      const bound = (lv, i, c, rem, sum, top) => {
        const { tb, next } = lv, a = tb.t[i];
        let v0 = NEG, v1 = NEG;
        if (!next) { v0 = a[tb.at(c, 0, rem)]; v1 = a[tb.at(c, 1, rem)]; }
        else {
          const o0 = tb.at(c, 0, 0), o1 = tb.at(c, 1, 0);
          for (let b1 = 0; b1 <= rem; b1++) {
            const r = rem - b1;
            v0 = Math.max(v0, a[o0 + b1] + next[0][r]);
            v1 = Math.max(v1, a[o1 + b1] + next[0][r], a[o0 + b1] + next[1][r]);
          }
        }
        return sum + charge + Math.max(top + v0, v1);
      };
      let nodes = 0;
      const go = (L, i, left, rem, sum, top) => {
        if (++nodes > per) { capped = true; return; }
        if (!left) {
          if (L < 2) return go(L + 1, 0, levels[L + 1].c, rem, sum, top);
          const pts = sum + top;
          if (pts <= bestPts) return;
          const bench = benchFor(need);
          if (!bench || chosen.concat(bench).reduce((a, p) => a + cost(p), 0) > B) return;
          best = { xi: [...chosen], bench }; bestPts = pts; bestFm = fm;
          return;
        }
        const lv = levels[L], items = lv.tb.items;
        if (items.length - i < left || bound(lv, i, left, rem, sum, top) <= bestPts) return;
        const p = items[i], pr = cost(p);
        if (pr <= rem && (clubs.get(p.team) || 0) < CLUB_LIMIT) {
          chosen.push(p); add(p, 1);
          go(L, i + 1, left - 1, rem - pr, sum + xp(p), Math.max(top, xp(p)));
          chosen.pop(); add(p, -1);
        }
        go(L, i + 1, left, rem, sum, top);
      };
      for (const g of pick.G) {
        if (cost(g) > cap) continue;
        charge = 3 * muSum();
        chosen.push(g); add(g, 1);
        go(0, 0, cnt.D, cap - cost(g), xp(g), xp(g));
        chosen.pop(); add(g, -1);
      }
    }
  };

  // a player stays only if the best squad around him, at the charges, could beat the best squad found
  const ruleOut = () => {
    const T = tables(), ub = new Map(), extra = 3 * muSum();
    for (const fm of formations) {
      for (const q of POS) {
        const rest = POS.map((pos) => row(T[pos], fm.cnt[pos] - (pos === q ? 1 : 0))).reduce(joinRows);
        for (const p of pick[q]) {
          const rem = fm.cap - cost(p);
          if (rem < 0) continue;
          const v = extra - (mu.get(p.team) || 0) + Math.max(xp(p) + rest[1][rem], 2 * xp(p) + rest[0][rem]);
          if (!(ub.get(p.id) >= v)) ub.set(p.id, v);
        }
      }
    }
    for (const pos of POS) pick[pos] = pick[pos].filter((p) => ub.get(p.id) > bestPts);
  };
  // 1. a strong squad to beat: each formation's best XI, clubs aside, made legal
  {
    const T = tables();
    for (const fm of formations) { const r = traceXI(T, fm); if (r) tryXI(r.players, fm); }
  }
  // 2. tune the club charges on that squad's formation over `lists` (any charges keep the bound
  // true; the players they are tuned over only decide how tight it gets): each step raises the
  // charge on a club the clubs-aside XI takes more than three from and lowers it on one it takes
  // fewer from
  const tune = (lists) => {
    const fm0 = bestFm;
    let keepMu = new Map(mu), low = traceXI(tables(lists), fm0), scale = 0.5;
    if (low) tryXI(low.players, fm0);
    for (let s = 0; low && s < CHARGE_STEPS && low.total - bestPts > 0.01; s++) {
      const n = new Map();
      for (const p of low.players) n.set(p.team, (n.get(p.team) || 0) + 1);
      const g = new Map([...new Set([...n.keys(), ...keepMu.keys()])].map((t) => [t, (n.get(t) || 0) - CLUB_LIMIT])
        .filter(([t, v]) => v > 0 || (keepMu.get(t) || 0) > 0));
      const norm = [...g.values()].reduce((a, v) => a + v * v, 0);
      if (!norm) break;                                   // the clubs-aside XI keeps the club limit: the bound is met
      const step = scale * (low.total - bestPts) / norm;
      mu = new Map(keepMu);
      for (const [t, v] of g) mu.set(t, Math.max(0, (mu.get(t) || 0) + step * v));
      const r = traceXI(tables(lists), fm0);
      if (r) tryXI(r.players, fm0);
      if (r && r.total < low.total - 1e-6) { low = r; keepMu = mu; } else scale /= 2;   // overshot: a smaller step
    }
    mu = keepMu;
  };
  if (!bestFm) search(QUICK_NODES);
  if (bestFm) {
    // first over a short list of likely picks, which is quick; then rule out over every player
    tune(Object.fromEntries(POS.map((pos) => {
      const l = pick[pos], by = (f) => [...l].sort((a, b) => f(b) - f(a));
      const ids = new Set([...l.slice(0, 20), ...by((p) => xp(p) / p.price).slice(0, 20), ...by((p) => -p.price).slice(0, 5)]);
      return [pos, l.filter((p) => ids.has(p))];
    })));
    ruleOut();
  }
  // 3. the full search over those left; if it runs out of nodes, the charges are tuned again over
  // every player left, which is slower but tighter, and it searches once more
  capped = false;
  if (pick.G.length) search(FH_NODES);
  if (capped && bestFm) {
    tune(pick); ruleOut();
    capped = false;
    if (pick.G.length) search(FH_NODES);
  }
  if (!best) return null;
  // money left over buys the best bench it can: it only plays if a starter doesn't
  const squad = [...best.xi, ...best.bench];
  let left = B - squad.reduce((a, p) => a + cost(p), 0);
  const n = new Map();
  for (const p of squad) n.set(p.team, (n.get(p.team) || 0) + 1);
  for (const b of [...best.bench].sort((a, c) => (a.pos === "G") - (c.pos === "G"))) {
    const have = new Set(squad.map((p) => p.id));
    const up = ctx.pool[b.pos].filter((p) => !have.has(p.id) && xp(p) > xp(b) && cost(p) - cost(b) <= left
      && (p.team === b.team || (n.get(p.team) || 0) < CLUB_LIMIT)).sort(byXp)[0];
    if (!up) continue;
    squad[squad.indexOf(b)] = up; left -= cost(up) - cost(b);
    n.set(b.team, n.get(b.team) - 1); n.set(up.team, (n.get(up.team) || 0) + 1);
  }
  return squad.map((p) => p.id);
}

// Free Hit squads already found, by predictions and team document, then week, budget and planned
// squad: picking a chip's week or the free transfers plans again, and the same week needn't be searched again
const FREE_HIT_MEMO = new WeakMap();
function freeHitMemo(ctx) {
  const { pred, team } = ctx.docs || {};
  if (!pred || !team) return null;
  if (!FREE_HIT_MEMO.has(pred)) FREE_HIT_MEMO.set(pred, new WeakMap());
  const byTeam = FREE_HIT_MEMO.get(pred);
  if (!byTeam.has(team)) byTeam.set(team, new Map());
  return byTeam.get(team);
}

// chips: fpl_team.json's chips. For each chip still to play, its expected gain in each week in
// view with the planned squad, the week to play it, and whether to play it or hold it.
// locked: the first week's transfers are done, so a Wildcard or Free Hit can't be played in it
// fixed: { chip: gw } weeks the owner has picked; such a chip keeps its week ("planned") and comes
// first, so no other chip takes it
function chipAdvice(prep, planned, chips, { locked = false, fixed = {} } = {}) {
  const { ctx } = prep;
  const W = ctx.weeks.length, first = ctx.weeks[0].id, last = ctx.weeks[Math.min(W, LOOK) - 1].id;
  const at = (k) => planned.weeks[Math.min(k, planned.weeks.length - 1)];
  const squadAt = (k) => at(k).squad;
  const gains = {
    "3xc": (k) => lineup(ctx, squadAt(k), k).captainPts,
    bboost: (k) => lineup(ctx, squadAt(k), k).benchPts,
    freehit: (k, exact) => {
      const w = at(k);
      const budget = w.bank + w.squad.reduce((a, id) => a + w.sell[id], 0);
      const quickly = () => climb(ctx, { squad: w.squad, sell: w.sell, bank: w.bank }, (sq) => lineup(ctx, sq, k).points, (p) => p.xp[k]).squad;
      if (!exact) { const squad = quickly(); return { gain: lineup(ctx, squad, k).points - lineup(ctx, w.squad, k).points, squad }; }
      const memo = freeHitMemo(ctx), key = `${k}|${budget}|${[...w.squad].sort((a, b) => a - b)}`;
      let squad = memo?.get(key);
      if (!squad) {
        // the climb gives a floor quickly; the exact search then finds the week's best squad above it
        const climbed = quickly();
        squad = freeHitSquad(ctx, budget, k, lineup(ctx, climbed, k).points + 1e-9) || climbed;
        memo?.set(key, squad);
      }
      return { gain: lineup(ctx, squad, k).points - lineup(ctx, w.squad, k).points, squad };
    },
    // against the plan over the same weeks, hits included: a wildcard squad then kept as it is
    wildcard: (k) => {
      const end = Math.min(k + LOOK, W);
      const w = at(k).start;
      const obj = (sq) => weighted(ctx, sq, k, end, k);
      const quick = (p) => { let v = 0; for (let j = k; j < end; j++) v += DECAY ** (j - k) * p.xp[j]; return v; };
      const best = climb(ctx, { squad: w.squad, sell: w.sell, bank: w.bank }, obj, quick);
      let kept = 0;
      for (let j = k; j < end; j++) kept += DECAY ** (j - k) * lineup(ctx, squadAt(j), j).score;
      kept -= planned.weeks.slice(k, end).reduce((a, x) => a + x.hits, 0);
      return { gain: obj(best.squad) - kept, squad: best.squad };
    },
  };
  const out = [];
  for (const name of CHIP_ORDER) {
    const windows = chips.filter((c) => c.name === name && c.stop >= first).sort((a, b) => a.start - b.start);
    const c = windows.find((w) => w.played == null);
    if (!c) { const p = windows.find((w) => w.played != null); out.push({ name, played: p?.played ?? null, window: p ? [p.start, p.stop] : null }); continue; }
    const options = [];
    for (let k = 0; k < W; k++) {
      const id = ctx.weeks[k].id;
      if (id < c.start || id > c.stop || (locked && k === 0 && (name === "wildcard" || name === "freehit"))) continue;
      const g = gains[name](k);
      if (g == null) continue;
      const r = typeof g === "number" ? { gain: g } : g;
      options.push({ k, gw: id, ...r });
    }
    options.sort((a, b) => b.gain - a.gain);
    if (name === "freehit") {
      const ceiling = (k) => {
        const by = { G: [], D: [], M: [], F: [] };
        for (const pos in by) by[pos] = [...ctx.pool[pos]].sort((a, b) => b.xp[k] - a.xp[k]).slice(0, SHAPE[pos]).map((p) => p.id);
        return score(ctx, Object.values(by).flat(), k) - score(ctx, squadAt(k), k);
      };
      const open = new Set(options.map((o) => ({ k: o.k, v: ceiling(o.k) })).sort((a, b) => b.v - a.v).slice(0, EXACT).map((x) => x.k));
      options.forEach((o, i) => { if (i < EXACT || open.has(o.k) || o.gw === fixed[name]) Object.assign(o, gains.freehit(o.k, true)); });
      options.sort((a, b) => b.gain - a.gain);
    }
    out.push({ name, window: [c.start, c.stop], options, closes: c.stop <= last });
  }
  // one chip a gameweek: the bigger gain keeps the week, the other takes its next best
  const taken = new Set(chips.map((c) => c.played).filter((gw) => gw != null));
  for (const a of out) {
    const o = a.options?.find((o) => o.gw === fixed[a.name]);
    if (!o || taken.has(o.gw)) continue;
    a.best = o; a.verdict = "planned"; taken.add(o.gw);
  }
  for (const a of out.filter((a) => a.options?.length && a.verdict !== "planned").sort((x, y) => y.options[0].gain / CHIP_PLAY[y.name] - x.options[0].gain / CHIP_PLAY[x.name])) {
    const pick = a.options.find((o) => !taken.has(o.gw));
    if (!pick) { a.verdict = "hold"; continue; }
    a.best = pick;
    a.verdict = pick.gain >= CHIP_PLAY[a.name] ? "play" : a.closes ? "last" : "hold";
    if (a.verdict !== "hold") taken.add(pick.gw);
  }
  for (const a of out) if (a.options && !a.options.length) a.verdict = "later";
  return out;
}
export { atRisk, RISK, score, HORIZON, LOOK, DECAY, HIT, MAX_FT, CHIP_PLAY, prepare, lineup, apply, bestMoves, plan, moveGain, freeHitSquad, chipAdvice };
