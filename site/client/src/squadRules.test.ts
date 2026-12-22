import { describe, expect, it } from 'vitest';
import { registration, rulesFor, signingFee, spend, wageBill } from './squadRules.ts';

describe('registration', () => {
	it('counts over-21s, and EFL loanees at any age', () => {
		const squad = [{ age: 25 }, { age: 19 }, { age: 20, loan: 'On loan from X' }, { age: 30, loan: 'On loan from Y' }];
		expect(registration(squad, rulesFor(42))).toMatchObject({ listed: 3, loans: 2 });
		expect(registration(squad, rulesFor(39))).toMatchObject({ listed: 2, loans: 2, loansOver: false });
	});
	it('flags a list over the limit', () => {
		expect(registration(Array(23).fill({ age: 25 }), rulesFor(41)).listOver).toBe(true);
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
