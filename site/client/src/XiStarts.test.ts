import { describe, expect, it } from 'vitest';
import { fit, lines, slot, startRows, type SquadEntry } from './XiStarts.tsx';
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
		const rows = startRows(xi, 42, []);
		expect(rows[0].map((s) => s.name)).toEqual(['Raya']);
		expect(flat(rows).map((s) => s.pid).sort((a, b) => a - b)).toEqual(xi.map(([id]) => id));
		expect(rows.map((r) => r.length)).toEqual([1, 4, 2, 3, 1]);
		expect(flat(rows).every((s) => s.pct == null && s.alt == null)).toBe(true);
	});
	it('gives each starter his chance and Ability, and no stand-in at 100%', () => {
		const rows = startRows(xi, 42, [row(1, 'Raya', 0.998), row(9, 'Saka', 0.55)]);
		expect(spot(rows, 9)).toMatchObject({ pct: 55, ability: 80 });
		expect(spot(rows, 1)).toMatchObject({ pct: 100, alt: null });
	});
});

describe('Who stands in for a position', () => {
	const squad: Record<string, SquadEntry> = {
		20: [77, 'RW', null], 21: [74, 'LW', ['RW']], 22: [76, 'RB', ['LB']], 23: [82, 'CB', null], 24: [70, 'LB', null], 25: [72, 'CM', null]
	};
	it('a player who plays the position fits best, the other side next, any other position not at all', () => {
		expect(fit('RW', squad[20])).toBe(2);
		expect(fit('RW', squad[21])).toBe(2);
		expect(fit('LW', squad[20])).toBe(1);
		expect(fit('LB', squad[23])).toBe(0);
		expect(fit('LB', undefined)).toBe(0);
	});
	it('takes the likeliest player who plays the position, with his Ability and his share of the rest', () => {
		const rows = startRows(xi, 42, [row(9, 'Saka', 0.55), row(20, 'Madueke', 0.4), row(21, 'Nwaneri', 0.3)], squad);
		expect(spot(rows, 9).alt).toEqual({ pid: 20, name: 'Madueke', pct: 26, ability: 77 });      // 45 x 40/70
	});
	it('gives one player the whole of the rest, and shares it among several by their chances', () => {
		expect(spot(startRows(xi, 42, [row(5, 'Calafiori', 0.92), row(24, 'Hincapié', 0.22)], squad), 5).alt?.pct).toBe(8);
		const sq: Record<string, SquadEntry> = { 24: [70, 'LB', null], 26: [69, 'LB', null] };
		const two = startRows(xi, 42, [row(5, 'Calafiori', 0.62), row(26, 'Lewis-Skelly', 0.3), row(24, 'Hincapié', 0.22)], sq);
		expect(spot(two, 5).alt).toMatchObject({ name: 'Lewis-Skelly', pct: 22 });      // 38 x 30/52
	});
	it('never a centre-back at left-back, however likely he is to start', () => {
		const rows = startRows(xi, 42, [row(5, 'Calafiori', 0.62), row(23, 'Saliba2', 0.9), row(24, 'Lewis-Skelly', 0.07)], squad);
		expect(spot(rows, 5).alt?.name).toBe('Lewis-Skelly');
		expect(startRows(xi, 42, [row(5, 'Calafiori', 0.62), row(23, 'Saliba2', 0.9)], squad).flat().find((s) => s.pid === 5)!.alt).toEqual({ pid: null, name: 'Other', pct: 38, ability: null });
	});
	it('falls back to the same position on the other side', () => {
		const rows = startRows(xi, 42, [row(2, 'White', 0.7), row(24, 'Lewis-Skelly', 0.3)], { 24: [70, 'LB', null] });
		expect(spot(rows, 2).alt?.name).toBe('Lewis-Skelly');
	});
	it('lets one bench player stand in for every position he plays', () => {
		const rows = startRows(xi, 42, [row(9, 'Saka', 0.9), row(11, 'Martinelli', 0.5), row(21, 'Nwaneri', 0.4)], squad);
		expect(spot(rows, 11).alt?.name).toBe('Nwaneri');
		expect(spot(rows, 9).alt?.name).toBe('Nwaneri');
		expect(spot(rows, 9).alt?.pct).toBe(10);      // the only one: all of the rest
	});
	it('every position under 100% has someone under it, Other where no one else plays it', () => {
		const rows = startRows(xi, 42, xi.map(([id, name]) => row(id, name, 0.7)), squad);
		for (const s of flat(rows)) expect(s.alt).not.toBeNull();
		expect(spot(rows, 1).alt).toMatchObject({ name: 'Other', pct: 30 });
	});
	it('takes a starter who also plays the position when no one on the bench does, the bench first', () => {
		const sq: Record<string, SquadEntry> = { 10: [80, 'ST', ['LW']], 21: [74, 'LW', null] };
		const both = [row(11, 'Martinelli', 0.7), row(10, 'Gyökeres', 0.75)];
		expect(spot(startRows(xi, 42, both, sq), 11).alt).toEqual({ pid: 10, name: 'Gyökeres', pct: 30, ability: 80 });
		expect(spot(startRows(xi, 42, [...both, row(21, 'Nwaneri', 0.2)], sq), 11).alt?.name).toBe('Nwaneri');
		expect(spot(startRows(xi, 42, both, sq), 10).alt?.name).toBe('Other');      // never himself
	});
	it('leaves out other clubs\' players and locked rows', () => {
		const rows = startRows(xi, 42, [row(9, 'Saka', 0.5), row(20, 'Elsewhere', 0.9, 99), row(21, 'Locked', null)], squad);
		expect(spot(rows, 9).alt?.name).toBe('Other');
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
