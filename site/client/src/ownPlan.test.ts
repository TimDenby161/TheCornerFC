import { expect, test } from 'vitest';
import { changeOwnWeek, changeWeek, loadUsed, loadWeeks, saveUsed, saveWeeks, setMove, withUsed } from './ownPlan.ts';

const store = () => { const m = new Map<string, string>(); return { m, getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => { m.set(k, v); }, removeItem: (k: string) => { m.delete(k); } }; };

test('a transfer added, changed, swapped again and taken back', () => {
	const one = setMove([], 1, 10);
	expect(one).toEqual([{ out: 1, in: 10 }]);
	expect(setMove(one, 1, 11)).toEqual([{ out: 1, in: 11 }]);
	expect(setMove(one, 10, 11)).toEqual([{ out: 1, in: 11 }]);     // the one just bought makes way: still one transfer
	expect(setMove(one, 10, 1)).toEqual([]);                        // bought back
	const two = setMove(one, 2, 20);
	expect(setMove(two, 1, 12)).toEqual([{ out: 1, in: 12 }, { out: 2, in: 20 }]);
	expect(setMove(two, 3, 1)).toEqual([{ out: 2, in: 20 }, { out: 3, in: 10 }]);   // 1 stays after all, 3 goes
});

test('changing a later week fixes the weeks before it as shown', () => {
	const shown = [{ gw: 8, moves: [{ out: 1, in: 10 }] }, { gw: 9, moves: [] }, { gw: 10, moves: [{ out: 2, in: 20 }] }];
	const own = changeWeek({ 8: { moves: [], made: true } }, shown, 10, [{ out: 3, in: 30 }]);
	expect(own).toEqual({ 8: { moves: [], made: true }, 9: { moves: [] }, 10: { moves: [{ out: 3, in: 30 }] } });
	expect(changeWeek(own, shown, 8, [{ out: 1, in: 11 }])[8]).toEqual({ moves: [{ out: 1, in: 11 }], made: true });
});

test('kept by team, past weeks and broken values dropped', () => {
	const s = store();
	saveWeeks(s, 42, 2026, { 7: { moves: [] }, 8: { moves: [{ out: 1, in: 2 }], made: true } });
	expect(loadWeeks(s, 42, 2026, 8)).toEqual({ 8: { moves: [{ out: 1, in: 2 }], made: true } });
	expect(loadWeeks(s, 43, 2026, 8)).toEqual({});
	saveWeeks(s, 42, 2026, {});
	expect(s.m.size).toBe(0);
	s.setItem('mt-moves:v1:42:2026', '{"8":{"moves":[null]},"9":null}');
	expect(loadWeeks(s, 42, 2026, 8)).toEqual({});
});

test('a chip marked used here counts; what the game says wins', () => {
	const s = store();
	saveUsed(s, 42, 2026, { 'wildcard:2': 5, 'bboost:1': 6 });
	const chips = [{ name: 'wildcard', start: 2, stop: 19, played: 4 }, { name: 'wildcard', start: 20, stop: 38, played: null }, { name: 'bboost', start: 1, stop: 19, played: null }];
	expect(withUsed(chips, loadUsed(s, 42, 2026)).map((c) => c.played)).toEqual([4, null, 6]);
});

test('without the suggestions only the week changed is set', () => {
	expect(changeOwnWeek({}, 10, [{ out: 3, in: 30 }])).toEqual({ 10: { moves: [{ out: 3, in: 30 }] } });
	expect(changeOwnWeek({ 10: { moves: [{ out: 3, in: 30 }] } }, 10, [])).toEqual({});
	expect(changeOwnWeek({ 10: { moves: [], made: true } }, 10, [])).toEqual({ 10: { moves: [], made: true } });
});
