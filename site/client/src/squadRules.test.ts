import { describe, expect, it } from 'vitest';
import { registration, rulesFor, wageBill } from './squadRules.ts';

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
