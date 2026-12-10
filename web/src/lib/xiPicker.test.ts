import { describe, expect, it } from 'vitest';
import { arrange, drop, formationsFor, lift, linesOf, placedProblem, placeSaved, reshape, shortName, slotsOf, type Group } from './xiPicker.ts';

const groups: Record<number, Group> = { 1: 'G', 2: 'D', 3: 'D', 4: 'D', 5: 'D', 6: 'M', 7: 'M', 8: 'M', 9: 'F', 10: 'F', 11: 'F', 12: 'G', 13: 'M' };
const g = (id: number) => groups[id] ?? 'M';
const ELEVEN = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];

describe('formations', () => {
	it('takes two to five lines making ten, as the database does', () => {
		expect(linesOf('4-2-3-1')).toEqual([4, 2, 3, 1]);
		for (const bad of ['4-4-3', '10', '4-4-2 ', '0-5-5', '1-1-1-1-1-5', '', null]) expect(linesOf(bad)).toBeNull();
	});
	it('offers the club\'s usual shape first when it isn\'t a usual one', () => {
		expect(formationsFor('3-3-3-1')[0]).toBe('3-3-3-1');
		expect(formationsFor('4-4-2')).not.toContain('3-3-3-1');
		expect(formationsFor('nonsense')[0]).toBe('4-3-3');
	});
	it('gives 11 places, the keeper first, each line from the back', () => {
		const s = slotsOf('4-2-3-1');
		expect(s.map((x) => x.role)).toEqual(['GK', 'LB', 'CB', 'CB', 'RB', 'DM', 'DM', 'LM', 'AM', 'RM', 'ST']);
		expect(s.map((x) => x.group).join('')).toBe('GDDDDMMMMMF');
		expect(slotsOf('3-5-2').map((x) => x.role)).toEqual(['GK', 'CB', 'CB', 'CB', 'LM', 'CM', 'CM', 'CM', 'RM', 'ST', 'ST']);
		expect(slotsOf('5-3-2').slice(1, 6).map((x) => x.role)).toEqual(['LWB', 'CB', 'CB', 'CB', 'RWB']);
		expect(slotsOf('4-3-3').slice(-3).map((x) => x.role)).toEqual(['LW', 'ST', 'RW']);
		// the back line nearest our goal, the front line nearest theirs
		expect(s[1].y).toBeGreaterThan(s[10].y);
	});
});

describe('placing', () => {
	it('places an XI saved without a formation by position group', () => {
		const p = placeSaved(ELEVEN, null, g, '4-3-3');
		expect(p).toEqual(ELEVEN);
		const p2 = placeSaved(ELEVEN, null, g, '3-5-2');   // four defenders for three places: one moves up
		expect(p2[0]).toBe(1);
		expect(p2.slice(1, 4)).toEqual([2, 3, 4]);
		expect(p2).toContain(5);
		expect(p2.filter((x) => x === null)).toEqual([]);
	});
	it('keeps an XI saved with the formation shown as it was', () => {
		const order = [1, 5, 4, 3, 2, 8, 7, 6, 11, 10, 9];
		expect(placeSaved(order, '4-3-3', g, '4-3-3')).toEqual(order);
	});
	it('keeps everyone on changing formation, each in a place of the same kind where there is one', () => {
		const p = reshape(ELEVEN, '4-3-3', '4-4-2');
		expect(p.filter((x) => x !== null).sort((a, b) => a! - b!)).toEqual(ELEVEN);
		expect(p.slice(1, 5)).toEqual([2, 3, 4, 5]);
		expect(p.slice(-2)).toEqual([9, 10]);   // the third forward drops into midfield
		expect(p.slice(5, 9)).toContain(11);
	});
	it('swaps two places, and sends a replaced player back to the squad', () => {
		expect(drop(ELEVEN, 9, 1).slice(0, 2)).toEqual([1, 9]);
		expect(drop(ELEVEN, 9, 1)[8]).toBe(2);
		const p = drop(ELEVEN, 13, 6);
		expect(p[6]).toBe(13);
		expect(p).not.toContain(7);
		expect(lift(ELEVEN, 6)[5]).toBeNull();
	});
	it('fills places in order from an empty pitch', () => {
		expect(arrange([{ id: 9, group: 'F' }], '4-4-2')[9]).toBe(9);
	});
});

describe('placedProblem', () => {
	it('wants every place filled, a keeper in goal and no other keeper', () => {
		expect(placedProblem([...ELEVEN.slice(0, 9), null, null], g)).toBe('Place 2 more');
		expect(placedProblem([2, 1, 3, 4, 5, 6, 7, 8, 9, 10, 11], g)).toBe('Put a goalkeeper in goal');
		expect(placedProblem([1, 12, 3, 4, 5, 6, 7, 8, 9, 10, 11], g)).toBe('Only one goalkeeper');
		expect(placedProblem(ELEVEN, g)).toBe('');
	});
});

describe('shortName', () => {
	it('keeps the surname, with its particle', () => {
		expect(shortName('Virgil van Dijk')).toBe('van Dijk');
		expect(shortName('M. Salah')).toBe('Salah');
		expect(shortName('Alisson')).toBe('Alisson');
		expect(shortName("Dara O'Shea")).toBe("O'Shea");
		expect(shortName('Alexis Mac Allister')).toBe('Mac Allister');
	});
});
