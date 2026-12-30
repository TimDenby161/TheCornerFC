import { describe, expect, it } from 'vitest';
import { rowsOf, shortNames, surname } from './PlanPitch.tsx';

const list = (name: string, n: number) => Array.from({ length: n }, (_, i) => name + (i + 1));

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
