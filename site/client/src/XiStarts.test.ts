import { describe, expect, it } from 'vitest';
import { lines, shown, slot, startRows, type PickRow } from './XiStarts.tsx';
import type { StartRow } from './starts.ts';
import type { XiRow } from '../../../web/src/lib/lineups.ts';

const row = (pid: number, name: string, start: number | null, teamId = 42): StartRow =>
	({ name, team: 'Arsenal', short: 'ARS', opponent: 'Leeds', home: true, position: 'M', start, sixty: start, minutes: 80, points: 5, news: null, pid, teamId });

// a 4-3-3
const xi: XiRow[] = [[1, 'Raya', 'GK', 80], [2, 'White', 'RB', 80], [3, 'Saliba', 'CB', 80], [4, 'Gabriel', 'CB', 80], [5, 'Calafiori', 'LB', 80],
	[6, 'Rice', 'CM', 80], [7, 'Zubimendi', 'DM', 80], [8, 'Ødegaard', 'AM', 80], [9, 'Saka', 'RW', 80], [10, 'Gyökeres', 'ST', 80], [11, 'Martinelli', 'LW', 80]];
const flat = (rows: ReturnType<typeof startRows>) => rows.flat();
const spot = (rows: ReturnType<typeof startRows>, pid: number) => flat(rows).find((s) => s.pid === pid)!;

describe('The smaller pitch', () => {
	it('puts the eleven in rows, keeper first, every player once', () => {
		const rows = startRows(xi, []);
		expect(rows[0].map((s) => s.name)).toEqual(['Raya']);
		expect(flat(rows).map((s) => s.pid).sort((a, b) => a - b)).toEqual(xi.map(([id]) => id));
		expect(rows.map((r) => r.length)).toEqual([1, 4, 2, 3, 1]);
		expect(flat(rows).every((s) => s.pct == null)).toBe(true);
	});
	it('gives each starter his chance and Ability, and no one else', () => {
		const rows = startRows(xi, [row(1, 'Raya', 0.998), row(9, 'Saka', 0.55), row(20, 'Madueke', 0.4)]);
		expect(spot(rows, 9)).toMatchObject({ pct: 55, ability: 80 });
		expect(spot(rows, 1)).toMatchObject({ pct: 100 });
		expect(flat(rows)).toHaveLength(11);
	});
	it('shows the chosen figure: chance of starting, goals or assists', () => {
		const saka = spot(startRows(xi, [{ ...row(9, 'Saka', 0.55), goals: 0.314, assists: 0 }]), 9);
		expect(shown(saka, 'start')?.text).toBe('55%');
		expect(shown(saka, 'goals')).toEqual({ text: '0.31', title: '0.31 expected goals' });
		expect(shown(saka, 'assists')?.text).toBe('0.00');
		expect(shown(spot(startRows(xi, []), 9), 'goals')).toBeNull();
	});
	it('shows the chance of the model that picked him before the fantasy model\'s', () => {
		const picked: PickRow[] = xi.map(([pid, name, role, rank]) => [pid, name, role, rank, pid === 9 ? 88 : null]);
		const rows = startRows(picked, [row(9, 'Saka', 0.55), row(1, 'Raya', 0.9)]);
		expect(spot(rows, 9).pct).toBe(88);
		expect(spot(rows, 1).pct).toBe(90);
	});
	it('leaves out locked rows', () => {
		expect(spot(startRows(xi, [row(9, 'Saka', null)]), 9).pct).toBeNull();
	});
});

describe('slot', () => {
	it('fills the rows from the top with the strikers always on the bottom row', () => {
		expect([0, 1, 2, 3].map((i) => slot(i, 4, 5))).toEqual([1, 2, 3, 5]);
		expect([0, 1, 2, 3, 4].map((i) => slot(i, 5, 5))).toEqual([1, 2, 3, 4, 5]);
	});
});

describe('lines', () => {
	it('draws Hull\'s 3-4-2-1: wing-backs in midfield, the wide midfielders behind the striker', () => {
		const roles = ['GK', 'LWB', 'CB', 'CB', 'CB', 'RWB', 'LM', 'CM', 'CM', 'RM', 'ST'];
		expect(lines(roles, (r) => r)).toEqual([['GK'], ['CB', 'CB', 'CB'], ['RWB', 'CM', 'CM', 'LWB'], ['RM', 'LM'], ['ST']]);
	});
	it('keeps a 4-3-3 with its wingers behind the striker', () => {
		const roles = ['GK', 'RB', 'CB', 'CB', 'LB', 'DM', 'CM', 'CM', 'RW', 'ST', 'LW'];
		expect(lines(roles, (r) => r).map((l) => l.length)).toEqual([1, 4, 3, 2, 1]);
	});
	it('keeps a 4-2-3-1 as it was', () => {
		const roles = ['GK', 'RB', 'CB', 'CB', 'LB', 'CM', 'CM', 'RW', 'AM', 'LW', 'ST'];
		expect(lines(roles, (r) => r).map((l) => l.length)).toEqual([1, 4, 2, 3, 1]);
	});
});
