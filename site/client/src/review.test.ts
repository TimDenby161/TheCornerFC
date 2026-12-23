import { it, expect } from 'vitest';
import { benchmark, benchAlternative, difference, hourMiss, learning, scores, type Advice } from './review.ts';

const move = { out: 1, in: 2 };
const advice = (gw: number): Advice => ({ gw, at: '', moves: [move], hits: 0, sold: [], xi: [], bench: [] });
const results = new Map([1, 2, 3, 4, 5].map(gw => [gw, new Map([[1, 5], [2, 2]])]));

it('waits for complete outcomes, includes hits and requires repeated losses', () => {
	expect(difference(results, 4, move, 3)).toBeNull();
	expect(difference(results, 3, move, 3)).toBe(-9);
	expect(learning([1, 2, 4].map(advice), results).caution).toBe(0);
	expect(learning([advice(1), advice(2), { ...advice(3), hits: 4 }], results)).toEqual({ weeks: 3, net: -31, caution: 1.5 });
	expect(learning([1, 2, 3].map(gw => ({ ...advice(gw), moves: [{ out: 2, in: 1 }] })), results).caution).toBe(0);
});

it('distinguishes zero scores from missing results and ignores provisional weeks', () => {
	const points = scores([{ gw: 1, captured: '', final: true, rows: [[1, 'A', 'M', 4, 90, 0, 0], [2, 'B', 'M', 3, 70, 2, 60]] },
		{ gw: 2, captured: '', final: false, rows: [] }]);
	expect(difference(points, 1, move, 1)).toBe(2);
	expect(points.has(2)).toBe(false);
	expect(difference(points, 1, { out: 1, in: 3 }, 1)).toBeNull();
});

it('does not replace a required defender with a midfielder', () => {
	const mid = { id: 1, pos: 'M' as const, xp: 3, pen: 0.3 };
	const a = advice(1);
	a.xi = [{ ...mid, id: 2, pos: 'D' }, { ...mid, id: 3 }];
	const points = new Map([[1, new Map([[1, 9], [2, 0], [3, 4]])]]);
	expect(benchAlternative(a, mid, points)?.gain).toBe(5);
});

it('compares only final consecutive player scores on the same sample', () => {
	const prior = { gw: 1, final: true, captured: '', rows: [[1, 'A', 'M', 1, 90, 0, 0]] } satisfies import('../../../web/src/lib/fantasy.ts').RecordWeek;
	const next = { ...prior, gw: 2, rows: [[1, 'A', 'M', 4, 90, 5, 90], [2, 'B', 'M', 2, 90, 9, 90]] } satisfies import('../../../web/src/lib/fantasy.ts').RecordWeek;
	expect(benchmark([prior, next])).toEqual({ n: 1, model: 1, repeat: 5 });
	expect(benchmark([prior, { ...next, final: false }])).toBeNull();
	expect(benchmark([prior, { ...next, gw: 3 }])).toBeNull();
});

it('scores the miss only on players who played an hour, beside one score for all of them', () => {
	const week = { gw: 1, final: true, captured: '', rows: [[1, 'A', 'M', 4, 90, 6, 90], [2, 'B', 'M', 3, 70, 2, 60],
		[3, 'C', 'M', 5, 70, 1, 59], [4, 'D', 'M', 5, 70, 0, 0], [5, 'E', 'M', 5, 70, null, null]] } satisfies import('../../../web/src/lib/fantasy.ts').RecordWeek;
	expect(hourMiss(week)).toEqual({ n: 2, model: 1.5, same: 2 });
	expect(hourMiss({ ...week, final: false })).toBeNull();
	expect(benchmark([week, { ...week, gw: 2 }])).toEqual({ n: 2, model: 1.5, repeat: 0 });
});
