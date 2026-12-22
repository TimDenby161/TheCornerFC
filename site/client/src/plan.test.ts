import { ability, need } from './Signings.tsx';
import { expect, it } from 'vitest';
import { projection, squad } from './plan.ts';

const capology = (club: number, expiry: string, wage: number) => ({ club, expiry, wage, label: 'Capology', source: 'https://www.capology.com/' });
const saka = { id: 1460, name: 'Saka', position: 'RW', contract: capology(42, '2030-06-30', 195000) };
const target = { id: 1100, name: 'Haaland', team: 50, position: 'ST', contract: capology(50, '2034-06-30', 525000) };

it('only uses an estimate for the reported club and allows overrides', () => {
	expect(squad([saka], 42, {})[0].expiry).toBe('2030-06-30');
	expect(squad([saka], 50, {})[0].wage).toBeUndefined();
	expect(squad([saka], 42, { 1460: { position: 'LW', noWage: true, expiry: '' } })[0])
		.toMatchObject({ position: 'LW', wage: null, expiry: '' });
});

it('counts incoming players once and excludes departures and unknown wages', () => {
	const plan = { 1100: { added: target, move: 'Buy' }, 1460: { move: 'Loan out' } } as const;
	const rows = squad([saka, { id: 5, name: 'Unpriced' }], 42, plan);
	expect(projection(rows)).toMatchObject({ weekly: 525000, known: 1 });
	expect(projection(rows).active).toHaveLength(2);
	const after = squad([target], 42, plan);
	expect(after).toHaveLength(1);
	expect(after[0]).toMatchObject({ move: 'Keep', extra: false });
	expect(after[0].wage).toBeUndefined();
});

it('refreshes a saved target and compares the selected season without inventing missing ratings', () => {
	const [row] = squad([], 42, { 1100: { added: target, move: 'Buy' } },
		[{ ...target, rating: 91, future: [92, null, 94.5] }]);
	expect(ability(row, [2027, 2028, 2029], 2)).toBe('Now 91.0 → 2029 94.5');
	expect(ability(row, [2027, 2028, 2029], 1)).toBe('Now 91.0 → 2028 —');
});

it('recommends replacing a departing player when short in that role', () => {
	const rows = squad([saka], 42, { 1460: { move: 'Sell' } });
	expect(need(projection(rows).active, rows)).toBe('RW');
});

it('keeps wage shares unknown when the current club is borrowing a player', () => {
	const [row] = squad([{ ...saka, loanFrom: 'Parent' }], 42, {});
	expect(row.wage).toBeUndefined();
	expect(row.expiry).toBe('');
	expect(projection([row]).known).toBe(0);
});

it('uses reported months for Chesterfield deals and excludes the full parent wage from its budget', () => {
	const rows = squad([{ id: 18090, name: 'Boot', contract: { ...capology(1345, '2027-06', 1200), label: 'Salary Sport' } },
		{ id: 365660, name: 'Dyer', loanFrom: 'Chelsea', loanParent: 49, contract: capology(49, '2030-06', 8000) }], 1345, {});
	expect(rows[0]).toMatchObject({ expiry: '2027-06', wage: 1200 });
	expect(rows[1].parentDeal).toMatchObject({ expiry: '2030-06', wage: 8000 });
	expect(projection(rows).weekly).toBe(1200);
});

it('keeps borrowed players in the squad even with a stale sale decision', () => {
	const [row] = squad([{ ...saka, loanFrom: 'Parent' }], 42, { 1460: { move: 'Sell' } });
	expect(row.move).toBe('Keep');
});
