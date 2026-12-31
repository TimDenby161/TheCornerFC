import { describe, it, expect } from 'vitest';
import { byRole, rankPlayers, pitch, retain, stay, traffic, undoDeal, type Group } from './pitch.ts';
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

it('lists only the previous season’s expiries and incoming loans, regardless of parent contract', () => {
	expect(view(2026).departures).toEqual([]);
	expect(view(2027).departures).toMatchObject([
		{ player: { id: 1 }, loan: false, end: 'Jun 2027' },
		{ player: { id: 3 }, loan: true }
	]);
	expect(view(2028).departures.map(d => d.player.id)).toEqual([2]);
	expect(view(2028, { 2: { move: 'Sell', start: 2027 } }).departures).toEqual([]);
});

it('keeps new deals in the projected squad only and undoes them independently', () => {
	const original: Plan = { 1: { position: 'RB' } };
	const [own, loan] = view(2027, original).departures;
	const renewed = retain(original, own, 2027, 2029);
	const signed = retain(renewed, loan, 2027, 2029);
	expect(view(2026, signed)).toEqual(view(2026, original));
	// Extended and signed players leave the expiring list; the × on their card undoes them.
	expect(view(2027, signed).departures).toEqual([]);
	expect(view(2027, renewed).departures.map(d => d.player.id)).toEqual([3]);
	for (const year of [2027, 2028]) {
		const players = Object.values(view(year, signed).lines).flat();
		expect(players.find(p => p.id === 1)).toMatchObject({ position: 'RB', retained: 'Renew', deal: { expiry: '2029-06' } });
		const bought = players.filter(p => p.id === 3);
		expect(bought).toMatchObject([{ retained: 'Buy', deal: { expiry: '2029-06' } }]);
		expect(bought[0].loan).toBeUndefined();
	}
	expect(undoDeal(signed, 3)).toEqual(renewed);
	expect(undoDeal(renewed, 1)).toEqual(original);
});

it('strikes out whoever has gone, and lends a player for the season it is planned in', () => {
	expect(view(2026).gone).toEqual([]);
	expect(view(2027).gone.map(p => p.id).sort()).toEqual([1, 3]);
	expect(view(2028).gone.map(p => p.id).sort()).toEqual([1, 2, 3]);
	const lent: Plan = { 2: { move: 'Loan out', start: 2027 } };
	expect(view(2026, lent).away.map(p => p.id)).toEqual([5]);
	expect(view(2027, lent).away).toMatchObject([{ id: 2, lent: true }]);
	expect(view(2028, lent).away).toEqual([]);
	expect(view(2027, { 1: { move: 'Release' } }).gone.map(p => p.id)).toEqual([3]);
});

it('keeps a new deal when he is then sold or lent, and gives back only the move', () => {
	const plan: Plan = { 2: { move: 'Sell', start: 2029, expiry: '2031-06', wage: 9000 } };
	expect(view(2028, plan).lines.Goalkeepers).toMatchObject([{ id: 2, renewed: true, deal: { expiry: '2031-06' } }]);
	expect(view(2029, plan).selling).toMatchObject([{ id: 2, deal: { wage: 9000 } }]);
	expect(stay(plan, 2)).toEqual({ 2: { move: 'Renew', start: 2029, expiry: '2031-06', wage: 9000 } });
});

describe('a window at a time', () => {
	const step = (at: number, plan: Plan = {}, today = false) => pitch(groups, plan, 2026, at, [2027, 2028], [], { first: 2026.5, today });
	const ids = (list: { id: number }[]) => list.map(p => p.id).sort();
	const plan: Plan = { 2: { move: 'Sell', start: 2026.5 }, 6: { start: 2026.5, move: 'Buy', position: 'GK', added: { name: 'Target', id: 6 } } };

	it('leaves today’s squad alone and makes January’s moves in January', () => {
		expect(ids(step(2026, plan, true).lines.Goalkeepers)).toEqual([1, 2, 3, 4]);
		expect(ids(step(2026.5, plan).lines.Goalkeepers)).toEqual([1, 3, 4, 6]);
		// a plan saved before there were windows sells him at the next one
		expect(ids(step(2026.5, { 2: { move: 'Sell', start: 2026 } }).selling)).toEqual([2]);
	});
	it('keeps loans, summer deals and unknown deals through January, and ages nobody', () => {
		const january = step(2026.5);
		expect(january.gone).toEqual([]);
		expect(january.unknown).toEqual([]);
		expect(january.away).toHaveLength(1);
		expect(january.lines.Goalkeepers.find(p => p.id === 2)).toMatchObject({ age: 21, ability: 60 });
	});
	it('ends in January a deal that runs to December, but not a borrowed player’s', () => {
		const men: Group[] = [{ name: 'Defenders', members: [{ id: 7, name: 'Winter', position: 'CB', deal: { expiry: '2026-12' } },
			{ id: 8, name: 'Lent', position: 'CB', loan: 'On loan from City', deal: { expiry: '2026-12' } }] }];
		const january = pitch(men, {}, 2026, 2026.5, [2027], [], { first: 2026.5 });
		expect(january.departures).toMatchObject([{ player: { id: 7 }, end: 'Dec 2026' }]);
		expect(january.lines.Defenders.map(p => p.id)).toEqual([8]);
	});
	it('lends him out until the summer, then has him back', () => {
		const lent: Plan = { 2: { move: 'Loan out', start: 2026.5 } };
		expect(ids(step(2026.5, lent).away)).toEqual([2, 5]);
		expect(ids(step(2027, lent).lines.Goalkeepers)).toEqual([2]);
		const year: Plan = { 2: { move: 'Loan out', start: 2027 } };
		expect(ids(step(2027.5, year).away)).toEqual([2]);
	});
	it('says who came and who went, and why', () => {
		const january = traffic(step(2026, plan, true), step(2026.5, plan));
		expect(january.arrivals.map(p => p.id)).toEqual([6]);
		expect(january.exits.map(e => [e.player.id, e.why])).toEqual([[2, 'sold']]);
		const summer = traffic(step(2026.5), step(2027));
		expect(summer.arrivals.map(p => p.id)).toEqual([5]);   // back from his loan
		expect(summer.exits.map(e => [e.player.id, e.why]).sort()).toEqual([[1, 'ended'], [3, 'ended']]);
	});
});
