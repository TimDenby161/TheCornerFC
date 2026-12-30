import { describe, expect, it } from 'vitest';
import { leaguesOf, sections } from './ClubPicker.tsx';

const clubs = [
	{ id: 1, name: 'Wolves', league: 'Premier League', leagueId: 39 }, { id: 2, name: 'Arsenal', league: 'Premier League', leagueId: 39 },
	{ id: 3, name: 'Chelsea', league: 'Premier League', leagueId: 39 }, { id: 4, name: 'Chesterfield', league: 'League Two', leagueId: 42 },
	{ id: 5, name: 'Atlético Madrid', league: 'La Liga', leagueId: 140 }
];
const ids = (list: { id: number }[]) => list.map(c => c.id);

describe('club picker', () => {
	it('puts changed clubs first, last changed first, then the rest of the league from A to Z', () => {
		const { changed, rest } = sections(clubs, [4, 3], 39, '');
		expect(ids(changed)).toEqual([4, 3]);
		expect(ids(rest)).toEqual([2, 1]);
	});
	it('searches every league, accents or not, the strongest first', () => {
		expect(ids(sections(clubs, [], 39, 'premier').rest)).toEqual([1, 2, 3]);
		expect(ids(sections(clubs, [], 39, 'atletico').rest)).toEqual([5]);
		expect(ids(sections(clubs, [4], 39, 'che').changed)).toEqual([4]);
	});
	it('gives the English leagues a button and the others the menu', () => {
		const { main, others } = leaguesOf(clubs);
		expect(ids(main)).toEqual([39, 42]);
		expect(ids(others)).toEqual([140]);
	});
});
