import { it, expect } from 'vitest';
import { byRole, rankPlayers, pitch, type Group } from './pitch.ts';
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

it('orders positions by ability, shares a versatile player and sells him only once', () => {
	const group = [{ name: 'Defenders', members: [
		{ id: 1, name: 'One', position: 'LB', ability: 54, cover: ['RB', 'LB'] },
		{ id: 2, name: 'Two', position: 'RB', ability: 61 },
		{ id: 3, name: 'Three', position: 'LB', ability: 63 }
	] }];
	const { lines } = pitch(group, {}, 2026, 2026, [], []);
	expect(byRole(lines, false).LB.map(p => p.id)).toEqual([3, 1]);
	expect(byRole(lines, true).RB.map(p => p.id)).toEqual([2, 1]);
	expect(byRole(lines, true).LB).toHaveLength(2);
	const next = pitch(group, { 1: { move: 'Sell' } }, 2026, 2026, [], []);
	expect(next.selling).toHaveLength(1);
	expect(Object.values(byRole(next.lines, true)).flat()).toHaveLength(2);
});

it('preserves the supplied ranking when ability is hidden', () => {
	expect(rankPlayers([{ id: 1, name: 'A', locked: true, order: 23 }, { id: 2, name: 'B', locked: true, order: 4 }])[0].id).toBe(2);
});

it('moves a player to a planned position and keeps the listed role as cover', () => {
	const { lines } = view(2026, { 1: { position: 'RB' } });
	expect(byRole(lines, false).RB[0].id).toBe(1);
	expect(byRole(lines, false).GK).toHaveLength(3);
	expect(lines.Defenders[0].cover).toEqual(['GK']);
	expect(byRole(lines, true).GK).toHaveLength(4);
	expect(groups[0].members[0].cover).toBeUndefined();
});
