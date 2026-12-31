// @ts-nocheck
// fplPlanner.js on a synthetic squad and pool (the old site's tests/fpl_planner.test.mjs, carried over)
import { expect, test } from 'vitest';
import * as P from './fplPlanner.js';

const assert = {
	equal: (a: unknown, b: unknown) => expect(a).toBe(b),
	deepEqual: (a: unknown, b: unknown) => expect(a).toEqual(b),
	ok: (a: unknown) => expect(a).toBeTruthy()
};
const GWS = [6, 7, 8, 9, 10, 11, 12, 13];

// players: [id, pos, team, price, xp per gameweek (number, or array by gameweek; 0 = blank), doubles: {gw: true}]
function world(players, { doubles = {} } = {}) {
  const pred = {
    gameweeks: GWS.map((id) => ({ id, first_kickoff: `2026-10-${String(id).padStart(2, "0")}T12:00:00Z` })),
    teams: {}, fields: ["player", "name", "team", "position", "fpl_position", "price", "fpl_status", "fpl_chance", "availability"],
    cell_fields: ["gw", "opponent", "home", "xp"], players: [], cells: [],
  };
  for (const [id, pos, team, price, xp] of players) {
    pred.players.push([id, `P${id}`, team, pos, pos, price, "a", null, null]);
    const cells = [];
    GWS.forEach((gw, i) => {
      const v = Array.isArray(xp) ? xp[i] : xp;
      if (!v) return;
      const n = doubles[id]?.includes(gw) ? 2 : 1;
      for (let j = 0; j < n; j++) cells.push([i, 999, true, v]);
    });
    pred.cells.push(cells);
  }
  return pred;
}
// A legal squad: 2 GK, 5 DEF, 5 MID, 3 FWD over five clubs (three each), 2.0 points a week, £5.0m
const SQUAD = [..."GGDDDDDMMMMMFFF"].map((pos, i) => [i + 1, pos, 100 + (i % 5), 50, 2]);
const team = (over = {}) => ({ next_event: 6, bank: 0, free_transfers: 1, made: [], chips: [],
  squad: SQUAD.map(([id, pos, t, price]) => ({ fpl: id, api: id, name: `P${id}`, pos, team: t, price, sell: price })), ...over });

test("line-up: one keeper, a legal shape, captain doubled, keeper first on the bench", () => {
  const pl = SQUAD.map((p) => [...p]);
  pl[7][4] = 9;                               // a midfielder at 9
  pl[12][4] = 0.5; pl[13][4] = 0.4;           // two weak forwards: only one has to start
  const prep = P.prepare(world(pl), team());
  const lu = P.lineup(prep.ctx, prep.start.squad, 0);
  const pos = (id) => prep.ctx.players.get(id).pos;
  const count = (p) => lu.xi.filter((id) => pos(id) === p).length;
  assert.equal(lu.xi.length, 11);
  assert.equal(count("G"), 1);
  assert.ok(count("D") >= 3 && count("M") >= 2 && count("F") >= 1);
  assert.equal(lu.captain, 8);
  assert.equal(pos(lu.bench[0]), "G");
  assert.ok(lu.bench.includes(14) && lu.bench.includes(13));
  assert.equal(lu.points, 9 * 2 + 10 * 2);                // the captain's 9 twice, ten others at 2: both weak forwards benched
});

test("transfers respect the budget and three players a club", () => {
  const pool = [[50, "M", 100, 90, 6], [51, "M", 100, 50, 6]];   // club 100 already has three
  const prep = P.prepare(world([...SQUAD, ...pool]), team({ bank: 10 }));
  assert.equal(P.apply(prep.ctx, prep.start, [{ out: 8, in: 50 }]), null);        // £9.0m for £5.0m + £1.0m
  assert.equal(P.apply(prep.ctx, prep.start, [{ out: 9, in: 51 }]), null);        // a fourth from club 100
  const ok = P.apply(prep.ctx, prep.start, [{ out: 11, in: 51 }]);                // selling club 100's own midfielder
  assert.ok(ok);
  assert.equal(ok.bank, 10);
});

test("plan makes a clear upgrade with the free transfer, and takes no hit for a small one", () => {
  const pool = [[60, "M", 200, 50, 6], [61, "F", 201, 50, 2.3]];
  const prep = P.prepare(world([...SQUAD, ...pool]), team());
  const plan = P.plan(prep, { ft: 1 });
  assert.deepEqual(plan.weeks[0].moves.map((m) => m.in), [60]);
  assert.equal(plan.weeks[0].hits, 0);
  assert.ok(plan.weeks.every((w) => w.hits === 0));
  assert.ok(plan.total > plan.hold);
});

test("plan rolls when nothing gains, and free transfers build to at most five", () => {
  const prep = P.prepare(world(SQUAD), team());
  const plan = P.plan(prep, { ft: 4 });
  assert.ok(plan.weeks.every((w) => !w.moves.length));
  assert.deepEqual(plan.weeks.map((w) => w.ft), [4, 5, 5, 5, 5, 5, 5, 5]);
});

test("a locked-in week keeps its transfers; the next week's free transfers follow FPL's rule", () => {
  const pool = [[60, "M", 200, 50, 6], [62, "D", 202, 50, 2.5]];
  const prep = P.prepare(world([...SQUAD, ...pool]), team());
  const plan = P.plan(prep, { ft: 1, first: [{ out: 3, in: 62 }] });
  assert.deepEqual(plan.weeks[0].moves, [{ out: 3, in: 62 }]);
  assert.equal(plan.weeks[1].ft, 1);
  assert.ok(plan.weeks[1].squad.includes(62));
  const none = P.plan(prep, { ft: 1, first: [] });
  assert.equal(none.weeks[0].moves.length, 0);
  assert.equal(none.weeks[1].ft, 2);
});

test("chips: a double gameweek gets Triple Captain and Bench Boost; played and later chips say so", () => {
  const pl = SQUAD.map((p) => [...p]);
  pl[7][4] = 6;                                          // the captain
  const doubles = Object.fromEntries(SQUAD.map(([id]) => [id, [9]]));   // everyone doubles in GW9
  const w = world(pl, { doubles });
  const chips = [{ name: "3xc", start: 1, stop: 19, played: null }, { name: "bboost", start: 1, stop: 19, played: null },
    { name: "wildcard", start: 2, stop: 19, played: 4 }, { name: "wildcard", start: 20, stop: 38, played: null },
    { name: "freehit", start: 20, stop: 38, played: null }];
  const prep = P.prepare(w, team({ chips }));
  const advice = Object.fromEntries(P.chipAdvice(prep, P.plan(prep, { ft: 1 }), chips).map((a) => [a.name, a]));
  assert.equal(advice["3xc"].best.gw, 9);
  assert.equal(advice["3xc"].verdict, "play");
  assert.equal(advice.bboost.options[0].gw, 9);           // its best week too, before one-chip-a-week moves it
  assert.equal(advice.freehit.verdict, "later");
  assert.equal(advice.wildcard.verdict, "later");                  // first one played; the second opens at GW20
  // one chip a gameweek: the two can't both be played in GW9
  const played = Object.values(advice).filter((a) => a.verdict === "play" || a.verdict === "last").map((a) => a.best.gw);
  assert.equal(new Set(played).size, played.length);
});

test("a chip week the owner picks is kept, and no other chip takes it", () => {
  const pl = SQUAD.map((p) => [...p]);
  const doubles = Object.fromEntries(SQUAD.map(([id]) => [id, [9]]));
  const pool = [[60, "M", 200, 50, 6], [61, "F", 201, 50, 6], [62, "D", 202, 45, 5]];
  const chips = [{ name: "wildcard", start: 2, stop: 19, played: null }, { name: "freehit", start: 2, stop: 19, played: null },
    { name: "bboost", start: 1, stop: 19, played: null }];
  const prep = P.prepare(world([...pl, ...pool], { doubles }), team({ chips }));
  const planned = P.plan(prep, { ft: 1, first: [] });
  const gw = prep.ctx.weeks[1].id;
  const advice = Object.fromEntries(P.chipAdvice(prep, planned, chips, { locked: true, fixed: { wildcard: gw } }).map((a) => [a.name, a]));
  assert.equal(advice.wildcard.verdict, "planned");
  assert.equal(advice.wildcard.best.gw, gw);
  assert.equal(advice.wildcard.best.squad.length, 15);
  for (const a of [advice.freehit, advice.bboost]) if (a.verdict !== "hold") assert.ok(a.best.gw !== gw);
  // a picked week outside the chip's options (here the locked first week) is ignored
  const first = P.chipAdvice(prep, planned, chips, { locked: true, fixed: { wildcard: prep.ctx.weeks[0].id } }).find((a) => a.name === "wildcard");
  assert.ok(first.verdict !== "planned");
});

test("a squad player with no prediction counts as zero and can be sold", () => {
  const t = team();
  t.squad[12] = { ...t.squad[12], api: null, fpl: 999 };
  const prep = P.prepare(world([...SQUAD, [70, "F", 203, 50, 3]]), t);
  assert.ok(prep.ctx.players.get(-999).missing);
  const plan = P.plan(prep, { ft: 1 });
  assert.deepEqual(plan.weeks[0].moves, [{ out: -999, in: 70 }]);
});

test("players out for the whole plan are all sold in the first week, hits and all", () => {
  // two injured starters at zero; the bench covers them well enough that splitting the sales would score more
  const pred = world([...SQUAD.map((p) => (p[0] === 8 || p[0] === 13 ? [p[0], p[1], p[2], p[3], 0] : p)),
    [60, "M", 200, 50, 3], [61, "F", 201, 50, 3]]);
  pred.players.forEach((r) => { if (r[0] === 8 || r[0] === 13) r[6] = "i"; });
  const t = team();
  t.squad.forEach((s) => { if (s.api === 8 || s.api === 13) s.status = "i"; });
  const prep = P.prepare(pred, t);
  const plan = P.plan(prep, { ft: 1 });
  assert.deepEqual(plan.weeks[0].moves.map((m) => m.out).sort((a, b) => a - b), [8, 13]);
  assert.equal(plan.weeks[0].hits, 4);
  // a doubtful player, or one back within the plan, is left to the search
  const back = world([...SQUAD.map((p) => (p[0] === 8 ? [p[0], p[1], p[2], p[3], [0, 0, 2, 2, 2, 2, 2, 2]] : p))]);
  const t2 = team(); t2.squad[7].status = "i";
  assert.equal(P.plan(P.prepare(back, t2), { ft: 1 }).weeks[0].hits, 0);
  // locked-in transfers are kept as they are
  assert.deepEqual(P.plan(prep, { ft: 1, first: [] }).weeks[0].moves, []);
});

// Free Hit: every legal squad tried, for the most points the best XI of each can score in week k
function bruteFreeHit(ctx, budget, k) {
  const by = { G: [], D: [], M: [], F: [] };
  for (const p of ctx.players.values()) if (!p.missing) by[p.pos].push(p);
  const choose = (list, n, from = 0) => (n === 0 ? [[]] : list.slice(from).flatMap((p, i) => choose(list, n - 1, from + i + 1).map((r) => [p, ...r])));
  const sets = ["G", "D", "M", "F"].map((pos) => choose(by[pos], { G: 2, D: 5, M: 5, F: 3 }[pos]));
  let best = -Infinity;
  for (const g of sets[0]) for (const d of sets[1]) for (const m of sets[2]) for (const f of sets[3]) {
    const sq = [...g, ...d, ...m, ...f];
    if (sq.reduce((a, p) => a + p.price, 0) > budget) continue;
    const clubs = new Map();
    for (const p of sq) clubs.set(p.team, (clubs.get(p.team) || 0) + 1);
    if ([...clubs.values()].some((n) => n > 3)) continue;
    best = Math.max(best, P.lineup(ctx, sq.map((p) => p.id), k).points);
  }
  return best;
}
function rng(seed) {
  let s = seed;
  return () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
}

test("a Free Hit squad is the week's best squad: every legal squad tried on small random pools", () => {
  for (let seed = 1; seed <= 25; seed++) {
    const r = rng(seed);
    // the squad and a few others, in few clubs so that three a club binds; points and prices at random
    const extra = [..."GDDMMFF"].map((pos, i) => [80 + i, pos, 100 + Math.floor(r() * 5), 40 + Math.floor(r() * 70), 0]);
    const players = [...SQUAD, ...extra].map(([id, pos, t]) => [id, pos, t, 40 + Math.floor(r() * 70),
      GWS.map(() => Math.round(r() * 80) / 10)]);
    const prep = P.prepare(world(players), team());
    const budget = 600 + Math.floor(r() * 400);
    for (const k of [0, 3]) {
      const squad = P.freeHitSquad(prep.ctx, budget, k);
      const want = bruteFreeHit(prep.ctx, budget, k);
      if (want === -Infinity) { assert.equal(squad, null); continue; }
      assert.equal(squad.length, 15);
      assert.ok(squad.reduce((a, id) => a + prep.ctx.players.get(id).price, 0) <= budget);
      expect(P.lineup(prep.ctx, squad, k).points).toBeCloseTo(want, 9);
    }
  }
});

test("the Free Hit advice holds the week's best squad, not one a few transfers from the plan's", () => {
  // the planned squad is all £5.0m players at 2 points; a striker and the defender facing him at 6
  // each, and stars elsewhere that only selling several at once can pay for
  const r = rng(7);
  const pool = [[60, "F", 200, 120, 9], [61, "M", 201, 125, 10], [62, "M", 202, 110, 8], [63, "D", 200, 70, 6],
    [64, "F", 203, 75, 6], [65, "D", 203, 40, 1], [66, "G", 204, 45, 5], [67, "D", 205, 60, 5], [68, "M", 206, 65, 6]];
  const players = [...SQUAD.map(([id, pos, t, price]) => [id, pos, t, price, 1 + Math.round(r() * 10) / 10]), ...pool];
  const chips = [{ name: "freehit", start: 1, stop: 19, played: null }];
  const prep = P.prepare(world(players), team({ chips, bank: 30 }));
  const planned = P.plan(prep, { ft: 1, first: [] });
  const fh = P.chipAdvice(prep, planned, chips).find((a) => a.name === "freehit");
  const opt = fh.options.find((o) => o.k === 0);
  const w = planned.weeks[0], budget = w.bank + w.squad.reduce((a, id) => a + w.sell[id], 0);
  expect(P.lineup(prep.ctx, opt.squad, 0).points).toBeCloseTo(bruteFreeHit(prep.ctx, budget, 0), 9);
  expect(opt.gain).toBeCloseTo(P.lineup(prep.ctx, opt.squad, 0).points - w.lineup.points, 9);
});

test('uses every forecast week, retains penalty context and rejects a missing opening week', () => {
  const pred = world(SQUAD);
  pred.gameweeks.push({ id: 14 }, { id: 15 }, { id: 16 });
  pred.part_fields = ['goal', 'penalty'];
  pred.cell_fields.push('parts');
  pred.cells[0][0].push([0, 0.37]);
  const prep = P.prepare(pred, team());
  expect(prep.ctx.players.get(1).penalty[0]).toBe(0.37);
  expect(P.plan(prep, { ft: 1 }).weeks.map(w => w.gw)).toEqual([...GWS, 14, 15, 16]);
  expect(P.prepare(pred, team({ next_event: 5 }))).toBeNull();
});

test('a learned margin can turn a marginal move into a roll without inventing a points hit', () => {
  const prep = P.prepare(world([...SQUAD, [66, 'M', 202, 50, 2.08]]), team());
  const free = P.plan(prep, { ft: 5 });
  expect(free.weeks[0].moves.length).toBe(1);
  const careful = P.plan(prep, { ft: 5, caution: 1.5 });
  expect(careful.weeks[0].moves).toEqual([]);
  expect(careful.total).toBe(careful.hold);
});

test("weeks the visitor sets are kept, the rest planned around them; a move the squad can't make is left out", () => {
  const pool = [[60, "M", 200, 50, 6], [62, "D", 202, 50, 2.5], [63, "D", 203, 50, 1]];
  const prep = P.prepare(world([...SQUAD, ...pool]), team());
  const plan = P.plan(prep, { ft: 1, own: { 0: [{ out: 3, in: 63 }], 2: [{ out: 4, in: 62 }, { out: 99, in: 60 }] } });
  assert.deepEqual(plan.weeks[0].moves, [{ out: 3, in: 63 }]);
  assert.deepEqual(plan.weeks[1].moves.map((m) => m.in), [60]);
  assert.deepEqual(plan.weeks[2].moves, [{ out: 4, in: 62 }]);
  assert.ok(plan.weeks[2].squad.includes(63) && plan.weeks[2].squad.includes(62));
  assert.deepEqual(P.plan(prep, { ft: 1, own: { 0: [] } }).weeks[0].moves, []);
});

test("a chip already played: a Wildcard's transfers are free, a Free Hit's squad goes back", () => {
  const pool = [[60, "M", 200, 50, 6], [62, "D", 202, 50, 5], [64, "F", 203, 50, 5]];
  const prep = P.prepare(world([...SQUAD, ...pool]), team());
  const own = { 0: [{ out: 8, in: 60 }, { out: 3, in: 62 }, { out: 13, in: 64 }] };
  assert.equal(P.plan(prep, { ft: 1, own }).weeks[0].hits, 8);
  const wc = P.plan(prep, { ft: 1, own, chip: "wildcard" });
  assert.equal(wc.weeks[0].hits, 0);
  assert.equal(wc.weeks[1].ft, 1);
  assert.ok(wc.weeks[1].squad.includes(64));
  const fh = P.plan(prep, { ft: 1, own: { ...own, 1: [] }, chip: "freehit" });
  assert.equal(fh.weeks[0].hits, 0);
  assert.ok(fh.weeks[0].squad.includes(60));
  assert.deepEqual(fh.weeks[1].squad, prep.start.squad);
  const none = P.plan(prep, { ft: 1, first: [] }), tc = P.plan(prep, { ft: 1, first: [], chip: "3xc" });
  expect(tc.weeks[0].points - none.weeks[0].points).toBeCloseTo(none.weeks[0].lineup.captainPts, 9);
  expect(tc.total - tc.hold).toBeCloseTo(none.total - none.hold, 9);
});

test("the quick score is the line-up's, whatever the squad", () => {
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const prep = P.prepare(world(SQUAD.map(([id, pos, t, price]) => [id, pos, t, price, GWS.map(() => (rnd() < 0.15 ? 0 : 9 * rnd() - 0.5))])), team());
  for (let k = 0; k < GWS.length; k++) expect(P.score(prep.ctx, prep.start.squad, k)).toBeCloseTo(P.lineup(prep.ctx, prep.start.squad, k).score, 9);
});

test("a whole season is planned, and a double gameweek near its end gets the chips", () => {
  const weeks = 22, xp = (v) => Array.from({ length: weeks }, (_, i) => (i === 15 ? v * 2 : v));
  const pred = world([]);
  pred.gameweeks = Array.from({ length: weeks }, (_, i) => ({ id: 17 + i, first_kickoff: "2027-01-01T12:00:00Z" }));
  for (const [id, pos, t, price] of SQUAD) { pred.players.push([id, `P${id}`, t, pos, pos, price, "a", null, null]); pred.cells.push(xp(3).map((v, i) => [i, 999, true, v])); }
  const prep = P.prepare(pred, team({ next_event: 17 }));
  const plan = P.plan(prep, { ft: 1 });
  assert.equal(plan.weeks.length, weeks);
  assert.equal(plan.weeks.at(-1).gw, 38);
  const [bench] = P.chipAdvice(prep, plan, [{ name: "bboost", start: 17, stop: 38, played: null }]).filter((c) => c.name === "bboost");
  assert.equal(bench.best.gw, 32);
  assert.equal(bench.verdict, "play");
});

test("who might not start: those under the line, the dearest first, then the least likely; two matches count as either", () => {
  const pred = world(SQUAD, { doubles: { 3: [6] } });
  pred.cell_fields = [...pred.cell_fields, "p_start"];
  const chance = { 1: 0.95, 3: 0.5, 4: 0.6, 5: 0.2 };
  pred.players.forEach((r, i) => { pred.cells[i] = pred.cells[i].map((c) => [...c, chance[r[0]] ?? 0.9]); });
  const { ctx } = P.prepare(pred, team());
  ctx.players.get(4).price = 90;
  assert.equal(ctx.players.get(3).start[0], 0.75);                 // 1 - 0.5 x 0.5
  assert.deepEqual(P.atRisk(ctx, [1, 3, 5, 4, 6], 0), [4, 5]);
  assert.deepEqual(P.atRisk(P.prepare(world(SQUAD), team()).ctx, [1, 3, 4], 0), []);   // no chances sent: nobody named
});
