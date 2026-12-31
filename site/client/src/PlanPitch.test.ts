import { describe, expect, it } from 'vitest';
import { across, brief, JUDGED, LINES, listOf, LISTS, PLACES, placeIn, rowsOf, SKILLS, spotOf, type Token, shortNames, surname } from './PlanPitch.tsx';

const list = (name: string, n: number) => Array.from({ length: n }, (_, i) => name + (i + 1));

const man = (id: number, gone?: boolean): Token => ({ id, name: 'P' + id, value: '', aria: '', gone });
describe('one position', () => {
	it('puts who starts, covers and has gone apart, and counts the empty places', () => {
		const s = spotOf([man(1, true), man(2), man(3), man(4)], 2, id => id === 2);
		expect([s.start, s.cover, s.gone].map(l => l.map(t => t.id))).toEqual([[3, 4], [2], [1]]);
		expect(spotOf([man(1)], 2).open).toBe(1);
	});
	it('stands more options side by side the wider the place', () => {
		expect([1, 0.5, 1 / 3, 0.25].map(across)).toEqual([3, 2, 1, 1]);
	});
	it('shortens a year and nothing else', () => {
		expect(['2030', '£2000', 'Loan', 83].map(brief)).toEqual(['’30', '£2000', 'Loan', 83]);
	});
	it('has named skills to judge every position on', () => {
		for (const role of LINES.flat(2).filter(r => r !== 'Other')) {
			expect(JUDGED[role].length).toBeGreaterThan(2);
			for (const key of JUDGED[role]) expect(SKILLS[key]).toBeTruthy();
		}
	});
});

describe('the phone’s lists', () => {
	it('has every position in one list and no more', () => {
		expect(LISTS.flat(2).sort()).toEqual(Object.keys(PLACES).filter(r => r !== 'DM').sort());
		expect(listOf('LM')![0]).toBe('RW');
		expect(listOf('LWB')![0]).toBe('LB');
	});
	it('gives a man his own side, then a place he plays, then the one that is short', () => {
		const wide = listOf('RW')!;
		expect(placeIn(wide, { RW: 1, LW: 1 }, () => 0, { position: 'LB' })).toBe('LW');
		expect(placeIn(wide, { RM: 1, LM: 1 }, () => 0, { position: 'RB' })).toBe('RM');
		expect(placeIn(wide, { RW: 1, LW: 1 }, () => 0, { position: 'ST', cover: ['LW'] })).toBe('LW');
		expect(placeIn(wide, { RW: 1, LW: 1 }, r => r === 'RW' ? 3 : 0, { position: 'ST' })).toBe('LW');
		expect(placeIn(listOf('RB')!, { RWB: 1 })).toBe('RWB');
		expect(placeIn(listOf('LB')!, {})).toBe('LB');
	});
});

describe('the plan’s pitch', () => {
	it('keeps a surname with its particle', () => {
		expect(surname('Virgil van Dijk')).toBe('van Dijk');
		expect(surname('de Ligt')).toBe('de Ligt');
		expect(surname('Harry Kane')).toBe('Kane');
		expect(surname('Casemiro')).toBe('Casemiro');
	});
	it('gives two men of one surname their initials', () => {
		const names = shortNames([{ id: 1, name: 'Ben White' }, { id: 2, name: 'Joe White' }, { id: 3, name: 'Gabriel Magalhães', short: 'Gabriel' }]);
		expect([...names.values()]).toEqual(['B. White', 'J. White', 'Gabriel']);
	});
	it('stands a line in rows of five, the best of each place first and the sides in their columns', () => {
		expect(rowsOf([list('R', 2), list('C', 6), list('L', 2)])).toEqual([
			[['R1'], ['C1', 'C2', 'C3'], ['L1']], [['R2'], ['C4', 'C5', 'C6'], ['L2']]
		]);
		expect(rowsOf([list('R', 2), list('C', 2), list('L', 1)])).toHaveLength(1);
		expect(rowsOf([list('R', 2), list('C', 4), list('L', 1)])[1]).toEqual([['R2'], ['C3', 'C4'], [null]]);
		expect(rowsOf([[], [], []])).toEqual([]);
	});
	it('loses nobody and never stands more than five across, whatever the squad', () => {
		for (let r = 0; r < 7; r++) for (let c = 0; c < 12; c++) for (let l = 0; l < 7; l++) {
			const rows = rowsOf([list('R', r), list('C', c), list('L', l)]);
			expect(rows.flat(2).filter(Boolean)).toHaveLength(r + c + l);
			for (const row of rows) expect(row.flat().length).toBeLessThanOrEqual(5);
		}
	});
});
