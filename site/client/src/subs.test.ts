import { describe, expect, it } from 'vitest';
import { formationProblem, lineupKey, loadPicks, pickPoints, restorePick, sameSquad, savePicks, swap, type Pick } from './subs.ts';

// 1 G, 4 D, 4 M, 2 F starting; bench: G2, D, M, F
const POS: Record<number, string> = { 1: 'G', 2: 'D', 3: 'D', 4: 'D', 5: 'D', 6: 'M', 7: 'M', 8: 'M', 9: 'M', 10: 'F', 11: 'F', 12: 'G', 13: 'D', 14: 'M', 15: 'F' };
const pos = (id: number) => POS[id];
const xp = (id: number) => id;
const pick: Pick = { xi: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], bench: [12, 13, 14, 15], captain: 11, vice: 10 };

describe('swap', () => {
	it('subs a starter for a bench player in the same places', () => {
		const r = swap(pick, 6, 14, pos, xp);
		expect(r && 'pick' in r && r.pick.xi).toEqual([1, 2, 3, 4, 5, 14, 7, 8, 9, 10, 11]);
		expect(r && 'pick' in r && r.pick.bench).toEqual([12, 13, 6, 15]);
	});
	it('works from either end', () => {
		expect(swap(pick, 14, 6, pos, xp)).toEqual(swap(pick, 6, 14, pos, xp));
	});
	it('keeps FPL formation rules', () => {
		const d = swap({ ...pick, xi: [1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 5].filter((x) => x !== 5).concat(14), bench: [12, 13, 5, 15] }, 2, 15, pos, xp);
		expect(d && 'error' in d && d.error).toMatch(/2 defenders: a team needs at least 3 defenders/);
		const g = swap(pick, 1, 13, pos, xp);
		expect(g && 'error' in g && g.error).toMatch(/goalkeeper/);
		expect(swap(pick, 1, 12, pos, xp)).toMatchObject({ pick: { xi: [12, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] } });
	});
	it('reorders the outfield bench but not the keeper', () => {
		expect(swap(pick, 13, 15, pos, xp)).toMatchObject({ pick: { bench: [12, 15, 14, 13] } });
		expect(swap(pick, 12, 15, pos, xp)).toHaveProperty('error');
	});
	it('does nothing for two starters', () => { expect(swap(pick, 2, 3, pos, xp)).toBeNull(); });
	it('hands the armband on when the captain is benched', () => {
		const r = swap(pick, 11, 15, pos, xp) as { pick: Pick };
		expect(r.pick.captain).toBe(10);
		expect(r.pick.vice).toBe(15);
	});
});

describe('points and squads', () => {
	it('counts the captain twice', () => { expect(pickPoints(pick, xp)).toBe(66 + 11); });
	it('knows the same fifteen', () => {
		expect(sameSquad(pick, (swap(pick, 6, 14, pos, xp) as { pick: Pick }).pick)).toBe(true);
		expect(sameSquad(pick, { ...pick, bench: [12, 13, 14, 16] })).toBe(false);
	});
	it('accepts the usual shapes', () => { expect(formationProblem(pick.xi, pos)).toBe(''); });
});

const memory = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => { m.set(k, v); }, removeItem: (k: string) => { m.delete(k); }, m }; };

describe('kept in this browser', () => {
	const mine = (swap(pick, 6, 14, pos, xp) as { pick: Pick }).pick;
	it('saves and loads by team and season, dropping past weeks and junk', () => {
		const s = memory();
		savePicks(s, 123, 2026, { 16: mine, 17: mine, 18: mine });
		expect(Object.keys(loadPicks(s, 123, 2026, 17))).toEqual(['17', '18']);
		expect(loadPicks(s, 999, 2026, 17)).toEqual({});
		s.setItem(lineupKey(123, 2026), '{"17": {"xi": "nope"}, "18": 5}');
		expect(loadPicks(s, 123, 2026, 17)).toEqual({});
		s.setItem(lineupKey(123, 2026), 'not json');
		expect(loadPicks(s, 123, 2026, 17)).toEqual({});
		savePicks(s, 123, 2026, {});
		expect(s.m.size).toBe(0);
	});
	it('restores the same fifteen as saved', () => {
		expect(restorePick(mine, pick, pos, xp)).toEqual(mine);
	});
	it('drops a saved line-up that breaks the rules', () => {
		const broken: Pick = { ...pick, xi: [12, 2, 3, 4, 5, 6, 7, 8, 9, 10, 1], bench: [11, 13, 14, 15] };
		expect(restorePick(broken, pick, pos, xp)).toBeNull();
	});
	it('after a transfer keeps the subs that still apply', () => {
		// the plan now has 16 for 13 (a defender in, the benched defender sold)
		const POS2: Record<number, string> = { ...POS, 16: 'D' }, pos2 = (id: number) => POS2[id];
		const plan2: Pick = { ...pick, bench: [12, 16, 14, 15] };
		const r = restorePick(mine, plan2, pos2, xp);
		expect(r?.xi).toContain(14);
		expect(r?.bench).toContain(6);
		expect(r?.bench[0]).toBe(12);
	});
	it("the plan's own when nothing saved still applies", () => {
		const sold: Pick = { ...pick, xi: [1, 2, 3, 4, 5, 20, 7, 8, 9, 10, 11], bench: [12, 13, 6, 15] };
		const POS2: Record<number, string> = { ...POS, 20: 'M' }, pos2 = (id: number) => POS2[id];
		// the saved starter 20 has gone and 14 is sold: nothing to lay over the plan
		expect(restorePick(sold, { ...pick, bench: [12, 13, 15, 21] }, (id) => (id === 21 ? 'M' : pos2(id)), xp)).toBeNull();
	});
});
