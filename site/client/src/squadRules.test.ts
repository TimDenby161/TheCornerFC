import { describe, expect, it } from 'vitest';
import { ageUnknown, notListed, registration, rulesFor, signingFee, spend, wageBill } from './squadRules.ts';

describe('registration', () => {
	const squad = [{ age: 25 }, { age: 19 }, { age: 20, loan: 'On loan from X' }, { age: 30, loan: 'On loan from Y' }];
	it('counts players over 21, and in the Championship a loanee of any age', () => {
		expect(registration(squad, rulesFor(42), 2026)).toMatchObject({ listed: 2, young: 2, loans: 2 });
		expect(registration(squad, rulesFor(40), 2026)).toMatchObject({ listed: 3, young: 1, loans: 2 });
		expect(registration(squad, rulesFor(39), 2026)).toMatchObject({ listed: 2, loans: 2, loansOver: false });
	});
	it('leaves goalkeepers off in Leagues One and Two only, a young one counted once', () => {
		const keepers = [{ age: 30, position: 'GK' }, { age: 19, position: 'GK' }, { age: 27, position: 'CB' }, { position: 'ST' }];
		expect(registration(keepers, rulesFor(42), 2026)).toMatchObject({ listed: 1, keepers: 2, young: 0, unknown: 1 });
		expect(registration(keepers, rulesFor(40), 2026)).toMatchObject({ listed: 2, keepers: 0, young: 1, unknown: 1 });
	});
	it('says who is left off', () => {
		expect(notListed({ keepers: 4, young: 1 })).toBe('4 keepers and 1 under-21 not counted');
		expect(notListed({ keepers: 0, young: 0 })).toBe('');
	});
	it('goes by birth year, not age, once the new year has begun', () => {
		// January 2027: both are 22, but only the one born in 2005 is an under-21 for 2026/27
		const both = [{ age: 22, born: [2005, 2005] as [number, number] }, { age: 22, born: [2004, 2004] as [number, number] }];
		expect(registration(both, rulesFor(42), 2026)).toMatchObject({ listed: 1, young: 1 });
		expect(registration(both, rulesFor(42), 2027)).toMatchObject({ listed: 2, young: 0 });
	});
	it('counts a player of unknown age apart, never as over the limit', () => {
		const squad = [...Array(22).fill({ age: 25 }), {}, { position: 'GK' }, { loan: 'On loan from X' }];
		const reg = registration(squad, rulesFor(42), 2026);
		expect(reg).toMatchObject({ listed: 22, keepers: 1, young: 0, unknown: 2, listOver: false });
		expect(ageUnknown(reg)).toBe('+ 2 age unknown');
		expect(ageUnknown({ unknown: 0 })).toBe('');
		// the Championship lists a loanee whatever his age
		expect(registration([{ loan: 'On loan from X' }], rulesFor(40), 2026)).toMatchObject({ listed: 1, unknown: 0 });
	});
	it('settles a squad-list age where both years it allows agree', () => {
		const of = (years: [number, number], season = 2026) => registration([{ born: years }], rulesFor(42), season);
		expect(of([2005, 2006])).toMatchObject({ young: 1, unknown: 0 });
		expect(of([2003, 2004])).toMatchObject({ listed: 1, unknown: 0 });
		expect(of([2004, 2005])).toMatchObject({ listed: 0, young: 0, unknown: 1 });
		expect(of([2004, 2005], 2027)).toMatchObject({ listed: 1, unknown: 0 });
	});
	it('flags a list over the limit', () => {
		expect(registration(Array(23).fill({ age: 25 }), rulesFor(41), 2026).listOver).toBe(true);
	});
});

describe('wageBill', () => {
	it('halves loan wages and guesses unknowns at the median', () => {
		const bill = wageBill([{ wage: 1000 }, { wage: 3000 }, { wage: 2000, loan: 'x' }, {}]);
		expect(bill.weekly).toBe(1000 + 3000 + 1000 + 1000);
		expect(bill.guessed).toBe(2);
	});
});

describe('signingFee', () => {
	const whitworth = { team: 61, contract: { club: 61, expiry: '2029-06', wage: 3100 } };
	it('is free once the contract has ended', () => {
		expect(signingFee(whitworth, 2029)).toEqual({ free: true });
		expect(signingFee({ team: null }, 2027)).toEqual({ free: true });
	});
	it('guesses a fee from what is left of the contract', () => {
		expect(signingFee(whitworth, 2027)).toEqual({ free: false, estimate: 160000, freeFrom: 2029 });
		expect(signingFee(whitworth, 2028)).toMatchObject({ estimate: 80000 });
	});
	it('charges for the extra months in January, and is free in the window after his deal ends', () => {
		const ending = { team: 61, contract: { club: 61, expiry: '2027-06', wage: 3100 } };
		expect(signingFee(ending, 2026.5)).toEqual({ free: false, estimate: 40000, freeFrom: 2027 });
		expect(signingFee(ending, 2027)).toEqual({ free: true });
		expect(signingFee({ team: 61, contract: { ...ending.contract, expiry: '2027-12' } }, 2027)).toMatchObject({ freeFrom: 2027.5 });
		expect(signingFee({ team: 61, contract: { ...ending.contract, expiry: '2026-12' } }, 2026.5)).toEqual({ free: true });
	});
	it('says when the contract is unknown or with another club', () => {
		expect(signingFee({ team: 61 }, 2027)).toEqual({ free: false, unknown: true });
		expect(signingFee({ team: 5, contract: whitworth.contract }, 2027)).toMatchObject({ unknown: true });
	});
});

describe('spend', () => {
	it('adds the fees and counts the free and unknown', () => {
		expect(spend([{ free: true }, { free: false, estimate: 160000, freeFrom: 2029 }, { free: false, unknown: true }]))
			.toEqual({ total: 160000, signings: 3, free: 1, unknown: 1 });
	});
});
