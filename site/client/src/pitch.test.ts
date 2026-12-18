import { it, expect } from 'vitest';
import { pitch, type Group } from './pitch.ts';
import type { Plan } from './plan.ts';

const groups: Group[] = [
	{ name: 'Goalkeepers', members: [
		{ id: 1, name: 'First', position: 'GK', deal: { expiry: '2027-06' } },
		{ id: 2, name: 'Second', position: 'GK', age: 21, ability: 60, future: [62, 63], deal: { expiry: '2028-06-30' } },
		{ id: 3, name: 'Borrowed', position: 'GK', loan: 'On loan from City', deal: { expiry: '2029-06' } },
		{ id: 4, name: 'Unknown', position: 'GK' }
	] },
	{ name: 'Out on loan', members: [{ id: 5, name: 'Away', position: 'CB', loan: 'On loan at Town', deal: { expiry: '2029-06' } }] }
];
const view = (year: number, plan: Plan = {}) => pitch(groups, plan, 2026, year, [2027, 2028], []);

it('projects from July, distinguishes unknowns and returns outgoing loans', () => {
	expect(view(2026).lines.Goalkeepers).toHaveLength(4);
	expect(view(2026).away).toHaveLength(1);
	const next = view(2027);
	expect(next.lines.Goalkeepers).toMatchObject([{ id: 2, age: 22, ability: 62 }]);
	expect(next.unknown.map(p => p.id)).toEqual([4]);
	expect(next.lines.Defenders[0].loan).toBeUndefined();
	expect(view(2028).lines.Goalkeepers).toBeUndefined();
	expect(view(2028, { 1: { expiry: '2028-07', move: 'Renew' } }).lines.Goalkeepers[0].id).toBe(1);
});
it('schedules sales and additions and preserves the current season', () => {
	const plan: Plan = { 2: { move: 'Sell', start: 2027 }, 6: { start: 2027, move: 'Buy', position: 'GK', added: { name: 'Target', id: 6 } } };
	expect(view(2026, plan).selling).toHaveLength(0);
	expect(view(2026, plan).lines.Goalkeepers).toHaveLength(4);
	expect(view(2027, plan).selling[0].id).toBe(2);
	expect(view(2027, plan).lines.Goalkeepers).toMatchObject([{ id: 6, target: true }]);
	expect(view(2028, plan).lines.Goalkeepers[0].id).toBe(6);
});
