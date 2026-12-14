import { describe, expect, it } from 'vitest';
import { startRows } from './XiStarts.tsx';
import type { StartRow } from './WhoStartsPage.tsx';
import type { XiRow } from '../../../web/src/lib/lineups.ts';

const row = (pid: number, name: string, position: string, start: number | null, teamId = 42): StartRow =>
	({ name, team: 'Arsenal', short: 'ARS', opponent: 'Leeds', home: true, position, start, sixty: start, minutes: 80, points: 5, news: null, pid, teamId });

// a 4-3-3
const xi: XiRow[] = [[1, 'Raya', 'GK', 80], [2, 'White', 'RB', 80], [3, 'Saliba', 'CB', 80], [4, 'Gabriel', 'CB', 80], [5, 'Calafiori', 'LB', 80],
	[6, 'Rice', 'CM', 80], [7, 'Zubimendi', 'DM', 80], [8, 'Ødegaard', 'AM', 80], [9, 'Saka', 'RW', 80], [10, 'Gyökeres', 'ST', 80], [11, 'Martinelli', 'LW', 80]];
const flat = (rows: ReturnType<typeof startRows>) => rows.flat();

describe('The smaller pitch', () => {
	it('puts the eleven in rows, keeper first, every player once', () => {
		const rows = startRows(xi, 42, []);
		expect(rows[0].map((s) => s.name)).toEqual(['Raya']);
		expect(flat(rows).map((s) => s.pid).sort((a, b) => a - b)).toEqual(xi.map(([id]) => id));
		expect(rows.map((r) => r.length)).toEqual([1, 4, 2, 3, 1]);
		expect(flat(rows).every((s) => s.pct == null && s.alt == null)).toBe(true);
	});
	it('gives each starter his chance, and under 100% the likeliest player out of the eleven for his position', () => {
		const rows = [row(9, 'Saka', 'M', 0.55), row(1, 'Raya', 'G', 0.998), row(20, 'Madueke', 'M', 0.4), row(21, 'Kepa', 'G', 0.02),
			row(22, 'Nwaneri', 'M', 0.3), row(23, 'Elsewhere', 'M', 0.9, 99), row(24, 'Locked', 'M', null)];
		const spots = flat(startRows(xi, 42, rows));
		const saka = spots.find((s) => s.pid === 9)!, raya = spots.find((s) => s.pid === 1)!;
		expect(saka.pct).toBe(55);
		expect(saka.alt).toEqual({ pid: 20, name: 'Madueke', pct: 40, ability: null });
		expect(raya.pct).toBe(100);
		expect(raya.alt).toBeNull();
	});
	it('lets the least certain starter choose first, and no one stands in twice', () => {
		const rows = [row(9, 'Saka', 'M', 0.9), row(11, 'Martinelli', 'M', 0.5), row(20, 'Madueke', 'M', 0.4)];
		const spots = flat(startRows(xi, 42, rows));
		expect(spots.find((s) => s.pid === 11)!.alt?.name).toBe('Madueke');
		expect(spots.find((s) => s.pid === 9)!.alt).toBeNull();
	});
	it('carries each starter\'s Ability, and a stand-in\'s from the squad', () => {
		const spots = flat(startRows(xi, 42, [row(9, 'Saka', 'M', 0.55), row(20, 'Madueke', 'M', 0.4)], { 20: 77.6 }));
		const saka = spots.find((s) => s.pid === 9)!;
		expect(saka.ability).toBe(80);
		expect(saka.alt?.ability).toBe(77.6);
	});
	it('falls back to the next closest position', () => {
		const spots = flat(startRows(xi, 42, [row(10, 'Gyökeres', 'F', 0.7), row(30, 'Havertz', 'M', 0.35)]));
		expect(spots.find((s) => s.pid === 10)!.alt?.name).toBe('Havertz');
	});
});
