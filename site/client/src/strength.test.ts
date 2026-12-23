import { describe, expect, it } from 'vitest';
import type { Member } from './pitch.ts';
import { change, eleven, EMPTY, squadStrength } from './strength.ts';

const need = { GK: 1, LB: 1, CB: 2, RB: 1, CM: 3, LW: 1, ST: 1, RW: 1 };
let id = 0;
const man = (position: string, ability: number | null = 60, more: Partial<Member> = {}): Member => ({ id: ++id, name: position + id, position, ability, ...more });
const team = (ability = 60) => ['GK', 'LB', 'CB', 'CB', 'RB', 'DM', 'CM', 'CM', 'LW', 'ST', 'RW'].map(p => man(p, ability));

describe('squadStrength', () => {
	it('scores a squad of equal players at their ability', () => {
		expect(squadStrength([...team(), ...team()], need)).toEqual({ overall: 60, attack: 60, defence: 60, gaps: 0 });
	});
	it('a better striker lifts the attack more than the defence, a better centre-back the reverse', () => {
		const base = [...team(), ...team()];
		const striker = squadStrength([...base, man('ST', 75)], need)!, back = squadStrength([...base, man('CB', 75)], need)!;
		expect(striker.attack - 60).toBeGreaterThan(striker.defence - 60);
		expect(back.defence - 60).toBeGreaterThan(back.attack - 60);
		expect(striker.overall).toBeGreaterThan(60);
	});
	it('losing a player never raises it, even the weakest, and an empty place is counted', () => {
		const weak = man('ST', 50), squad = [...team().filter(p => p.position !== 'ST'), weak];
		const before = squadStrength(squad, need)!, after = squadStrength(squad.filter(p => p !== weak), need)!;
		expect(after.overall).toBeLessThan(before.overall);
		expect([before.gaps, after.gaps]).toEqual([0, 1]);
	});
	it('a signing below the level of an empty place does not lower it', () => {
		const squad = team();
		expect(squadStrength([...squad, man('CB', EMPTY - 10)], need)).toEqual(squadStrength(squad, need));
	});
	it('an unrated player fills his place at the lowest level', () => {
		const squad = team().filter(p => p.position !== 'GK');
		expect(squadStrength([...squad, man('GK', null)], need)).toMatchObject({ gaps: 0, overall: squadStrength(squad, need)!.overall });
	});
	it('says nothing when a rating is hidden or none is known', () => {
		expect(squadStrength([...team(), man('CB', null, { locked: true })], need)).toBeUndefined();
		expect(squadStrength([man('GK', null)], need)).toBeUndefined();
		expect(squadStrength([], need)).toBeUndefined();
	});
});

it('moves a player who covers two positions to make room for one who plays only his', () => {
	const both = man('LB', 70, { cover: ['CB'] }), left = man('LB', 65);
	expect(eleven([both, left], ['LB', 'CB'])).toEqual([left, both]);
});

it('labels the change between two shown scores', () => {
	expect(change(61.2, 60.4)).toEqual({ by: 0.8, label: '+0.8' });
	expect(change(60, 61.2).label).toBe('−1.2');
	expect(change(60, 60).label).toBe('0.0');
});
