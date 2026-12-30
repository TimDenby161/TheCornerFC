import { describe, expect, test } from 'vitest';
import { against, bargain, barParts, bestEleven, exampleMove, hiddenGem, eflBestTeam, eflClubList, eflClubRows, eflList, eflNext, eflSpan, entryOf, fplList, oddWeeks, ourTeam, kitColours, fplSpan, ownedLabel, squadMarks, partLines, predRows, priceLabel, priceStops, statusTag, versus, FPL_PARTS,
	type EflView, type FplView, type PredDoc, type TeamDoc } from './fantasy';

// Three players over two gameweeks: [player, name, team, position, fpl_position, price, fpl_status, fpl_chance, availability]
const FPL: PredDoc = {
	source: 'fpl', model: 'v1.6', gameweeks: [{ id: 8, first_kickoff: '2026-10-17T11:30:00Z' }, { id: 9, first_kickoff: '2026-10-24T11:30:00Z' }],
	teams: { 1: ['Arsenal', 'ARS'], 2: ['Brentford', 'BRE'] },
	fields: ['player', 'name', 'team', 'position', 'fpl_position', 'price', 'fpl_status', 'fpl_chance', 'availability'],
	cell_fields: ['gw', 'opponent', 'home', 'xp', 'minutes', 'goals', 'assists', 'p_clean_sheet', 'parts'],
	part_fields: ['appearance', 'goal', 'clean_sheet', 'card'],
	players: [[10, 'B. O&apos;Hara', 1, 'F', 'M', 95, 'a', null, null], [11, 'K. Stone', 1, 'D', 'D', 45, 'd', 75, null], [12, 'New Boy', 2, 'F', null, null, null, null, 'Missing Fixture']],
	cells: [
		[[0, 2, true, 6, 85, 0.5, 0.3, 0.4, [2, 2.5, 0.4, -0.1]], [1, 2, false, 5, 80, 0.4, 0.2, 0.3, [2, 2, 0.3, -0.1]]],
		[[0, 2, true, 4, 90, 0.05, 0.05, 0.4, [2, 0.3, 1.6, -0.2]]],
		[[0, 1, false, 3, 70, 0.3, 0.1, 0.2, [2, 1.2, 0, -0.001]]]
	]
};
const view = (over: Partial<FplView> = {}): FplView => ({ pos: 'all', q: '', sort: 'xp', mode: 'gw', gw: 0, price: [null, null], mine: false, target: false, ...over });
const none = new Map<number, [boolean, boolean]>();

describe('FPL predictions', () => {
	const rows = predRows(FPL);
	test('rows: names decoded, FPL position ahead of our own, matches named', () => {
		expect(rows[0].name).toBe("B. O'Hara");
		expect(rows[0].pos).toBe('M');
		expect(rows[2].pos).toBe('F');
		expect(rows[0].cells[1]).toMatchObject({ gw: 1, opponent: 2, home: false, xp: 5 });
		expect(versus(FPL, rows[0].cells.slice(0, 1))).toBe('v Brentford H');
		expect(versus(FPL, [])).toBe('No match (blank)');
	});
	test('one gameweek, or the next few summed', () => {
		expect(fplList(FPL, rows, view(), none).map((r) => [r.p.player, r.xp])).toEqual([[10, 6], [11, 4], [12, 3]]);
		expect(fplSpan(FPL, view({ mode: '5' }))).toEqual([0, 1]);
		const multi = fplList(FPL, rows, view({ mode: '5' }), none);
		expect(multi[0]).toMatchObject({ xp: 11, minutes: 165, price: 9.5 });
		expect(multi[0].value).toBeCloseTo(11 / 9.5);
		expect(fplList(FPL, rows, view({ gw: 1 }), none).map((r) => r.xp)).toEqual([5, 0, 0]);
	});
	test('filters: position, search by player or club, price (a player with no price is left out), marks', () => {
		expect(fplList(FPL, rows, view({ pos: 'M' }), none).map((r) => r.p.player)).toEqual([10]);
		expect(fplList(FPL, rows, view({ q: 'brent' }), none).map((r) => r.p.player)).toEqual([12]);
		expect(fplList(FPL, rows, view({ price: [null, 5] }), none).map((r) => r.p.player)).toEqual([11]);
		expect(fplList(FPL, rows, view({ price: [5, null] }), none).map((r) => r.p.player)).toEqual([10]);
		const marks = new Map<number, [boolean, boolean]>([[11, [true, false]], [12, [false, true]]]);
		expect(fplList(FPL, rows, view({ mine: true }), marks).map((r) => r.p.player)).toEqual([11]);
		expect(fplList(FPL, rows, view({ mine: true, target: true }), marks).map((r) => r.p.player)).toEqual([11, 12]);
		expect(fplList(FPL, rows, view({ sort: 'minutes' }), none).map((r) => r.p.player)).toEqual([11, 10, 12]);
	});
	test('club circle: shirt colour, the number colour when it reads, else white or black', () => {
		expect(kitColours(['ef0107', 'ffffff'])).toEqual({ shirt: '#ea0006', text: '#ffffff' });   // red shirt, white number: just short, so a deeper red
		expect(kitColours(['e41e2c', 'ffffff'])).toEqual({ shirt: '#e41e2c', text: '#ffffff' });   // reads: left alone
		expect(kitColours(['ffffff', 'ffffff'])).toEqual({ shirt: '#ffffff', text: '#111111' });   // white on white can't be read
		expect(kitColours(['FDE100', null])).toEqual({ shirt: '#fde100', text: '#111111' });       // yellow, no number colour
		expect(kitColours(['034694', 'zzz'])).toEqual({ shirt: '#034694', text: '#ffffff' });
		expect([kitColours(null), kitColours(['red', null])]).toEqual([null, null]);
	});
	test('My team: a squad of FPL ids marks our rows, and a typed team ID is checked', () => {
		const withIds = rows.map((p, i) => ({ ...p, fpl_id: [301, 302, null][i] }));
		const s = squadMarks(withIds, [302, 999]);
		expect([s.matched, s.ready]).toEqual([1, true]);
		expect(fplList(FPL, withIds, view({ mine: true }), s.marks).map((r) => r.p.player)).toEqual([11]);
		expect(squadMarks(rows, [302]).ready).toBe(false);          // a document from before FPL's ids
		expect(['3996593', ' 42 ', '0', '123456789', 'abc', ''].map(entryOf)).toEqual([3996593, 42, null, null, null, null]);
	});
	test("planner: a visitor's FPL squad is matched to our players by FPL id", () => {
		const doc = { ...FPL, fields: [...FPL.fields, 'fpl_id'], players: FPL.players.map((r, i) => [...r, [301, 302, null][i]]) };
		const sq = (fpl: number) => ({ fpl, api: null, name: `P${fpl}`, pos: 'M', fpl_team: 4, price: 50, sell: 50 });
		const team = { entry: 1, season: 2026, name: 'X', next_event: 8, next_deadline: '', bank: 0, free_transfers: 1, chips: [], made: [], squad: [sq(302), sq(999)] } as TeamDoc;
		expect(ourTeam(doc, team).squad.map((s) => [s.fpl, s.api, s.team])).toEqual([[302, 11, 1], [999, null, null]]);
		expect(ourTeam(FPL, team).squad.every((s) => s.api === null)).toBe(true);    // a document from before FPL's ids
	});
	test('ownership: on each row from the team doc, sortable, unknown last', () => {
		const owned = { 10: 3.25, 12: 41.6 };
		const list = fplList(FPL, rows, view({ sort: 'owned' }), none, owned);
		expect(list.map((r) => [r.p.player, r.owned])).toEqual([[12, 41.6], [10, 3.25], [11, -1]]);
		expect(fplList(FPL, rows, view(), none).every((r) => r.owned === -1)).toBe(true);
		expect([41.6, 3.25, 0, -1].map(ownedLabel)).toEqual(['42%', '3.3%', '0.0%', '–']);
	});
	test('price stops every £0.1m, and what the slider says', () => {
		const stops = priceStops(rows);
		expect(stops[0]).toBe(4.5);
		expect(stops[stops.length - 1]).toBe(9.5);
		expect(stops.length).toBe(51);
		expect(stops[3]).toBe(4.8);
		expect(priceLabel(stops, 0, 50)).toBe('Any price');
		expect(priceLabel(stops, 0, 15)).toBe('Up to £6.0m');
		expect(priceLabel(stops, 10, 50)).toBe('£5.5m and over');
		expect(priceLabel(stops, 5, 6)).toBe('£5.0m to £5.1m');

	});
	test("a doubt: FPL's status first, then the injury list", () => {
		expect(statusTag(rows[0])).toBeNull();
		expect(statusTag(rows[1])).toEqual({ text: '75%', title: 'FPL status' });
		expect(statusTag({ fpl_status: 'i' })?.text).toBe('Injured');
		expect(statusTag(rows[2])).toEqual({ text: 'Out', title: 'On the injury list' });
	});
	test('where the points come from: parts summed, tiny ones dropped', () => {
		const [r] = fplList(FPL, rows, view({ mode: '5' }), none);
		expect(partLines(FPL, r, FPL_PARTS).map((x) => [x.label, x.figure, +x.value.toFixed(2)])).toEqual([
			['Minutes', '165', 4], ['Goals', '0.90', 4.5], ['Clean sheet', '', 0.7], ['Cards', '', -0.2]]);
		const [, , last] = fplList(FPL, rows, view(), none);
		expect(partLines(FPL, last, FPL_PARTS).map((x) => x.label)).toEqual(['Minutes', 'Goals']);
		expect(partLines(FPL, fplList(FPL, rows, view(), none)[1], FPL_PARTS)[2].figure).toBe('40%');
	});
});

describe('EFL Fantasy', () => {
	// ten players of one division over two gameweeks (a match names its gameweek by number)
	const pos = ['G', 'D', 'D', 'D', 'M', 'M', 'M', 'F', 'F', 'F'];
	const EFL: PredDoc = {
		model: 'efl v1', gameweeks: [{ id: 11, first_kickoff: '2026-10-08T18:45:00Z', start: '2026-10-08', end: '2026-10-14', started: true }, { id: 12, first_kickoff: '2026-10-17T14:00:00Z', start: '2026-10-15', end: '2026-10-21' }],
		teams: { 1: ['Leeds', 'LEE', 40], 2: ['Hull', 'HUL', 40], 3: ['Derby', 'DER', 40], 4: ['Luton', 'LUT', 41], 5: ['Stoke', 'STK', 40], 6: ['Burnley', 'BUR', 40] },
		leagues: { 40: 'Championship', 41: 'League One' },
		fields: ['player', 'name', 'team', 'position', 'corrected', 'availability'], cell_fields: ['gw', 'opponent', 'home', 'xp', 'minutes', 'goals', 'assists', 'parts'], part_fields: ['appearance'],
		// three from club 1 lead: only two may be picked
		players: pos.map((p, i) => [100 + i, `P${i}`, i === 0 ? 2 : i === 1 || i === 4 || i === 7 ? 1 : 2 + (i % 5), p, false, null]),
		cells: pos.map((_, i) => [[12, 2, true, 10 - i * 0.5, 90, 0.2, 0.1, [2]], [11, 3, false, 1, 90, 0.1, 0.1, [2]]]),
		clubs: { 1: [[12, 2, true, 4, 0.5, 0.3, [2.5, 0.8]]], 2: [[12, 1, false, 2, 0.2, 0.2, [1, 0.5]]], 4: [[12, 3, true, 5, 0.6, 0.4, [3, 1]]] },
		club_fields: ['gw', 'opponent', 'home', 'xp', 'p_win', 'p_clean_sheet', 'parts'], club_part_fields: ['win', 'clean_sheet']
	};
	const rows = predRows(EFL), clubs = eflClubRows(EFL);
	const v: EflView = { pos: 'all', league: 'all', club: 'all', q: '', sort: 'xp', mode: 'gw', gw: 1 };
	test('opens on the next gameweek to start', () => {
		expect(eflNext(EFL.gameweeks, Date.parse('2026-10-09T00:00:00Z'))).toBe(1);
		expect(eflNext(EFL.gameweeks, Date.parse('2026-12-01T00:00:00Z'))).toBe(0);
		expect(eflSpan(EFL, v, 1)).toEqual([12]);
		expect(eflSpan(EFL, { ...v, mode: '3' }, 1)).toEqual([12]);
	});
	test('suggested team: seven in a legal shape, two a club at most, captain counted twice, two clubs', () => {
		const best = eflBestTeam(rows, clubs, 12)!;
		expect(best.xi.length).toBe(7);
		expect(best.xi.filter((r) => r.p.position === 'G').length).toBe(1);
		const per = new Map<number, number>();
		for (const r of best.xi) per.set(r.p.team, (per.get(r.p.team) || 0) + 1);
		expect(Math.max(...per.values())).toBeLessThanOrEqual(2);
		expect(best.total).toBeCloseTo(best.xi.reduce((a, r) => a + r.xp, 0) + best.xi[0].xp);
		expect(best.clubs.map((r) => r.c.team)).toEqual([4, 1]);
		expect(eflBestTeam(rows, clubs, 99)).toBeNull();
	});
	test('lists: a division, a position, and each player with his division', () => {
		expect(rows[0].league).toBe(40);
		expect(eflList(EFL, rows, { ...v, pos: 'G' }, [12]).map((r) => r.p.player)).toEqual([100]);
		expect(eflList(EFL, rows, { ...v, league: '41' }, [12]).every((r) => r.p.league === 41)).toBe(true);
		expect(eflList(EFL, rows, v, [11, 12])[0].xp).toBe(11);
	});
	test('lists: one club', () => {
		expect(eflList(EFL, rows, { ...v, club: '1' }, [12]).map((r) => r.p.player)).toEqual([101, 104, 107]);
		expect(eflClubList(EFL, clubs, { ...v, club: '4' }, [12]).map((r) => r.c.team)).toEqual([4]);
	});
});

test('blank and double gameweeks: confirmed from the matches, likely from the moves', () => {
	const doc = {
		model: 'm', gameweeks: [{ id: 30, first_kickoff: '' }, { id: 32, first_kickoff: '' }, { id: 33, first_kickoff: '' }], teams: {},
		fields: ['player', 'team'], cell_fields: ['gw', 'opponent', 'home', 'xp', 'chance'],
		players: [[1, 10], [2, 10], [3, 20], [4, 30]],
		// 10 v 20 in GW30 is 80% likely to move to GW32; 30 has two matches in GW32 and none in GW33
		cells: [[[0, 20, true, 1, 0.2], [1, 40, true, 5], [1, 20, true, 4, 0.8], [2, 50, true, 5]], [[0, 20, true, 1, 0.2], [1, 40, true, 5], [2, 50, true, 5]],
			[[0, 10, false, 1, 0.2], [1, 50, true, 5], [1, 10, false, 4, 0.8], [2, 40, true, 5]], [[0, 50, true, 5], [1, 40, true, 5], [1, 60, true, 5]]],
		moves: [{ home: 10, away: 20, gw: 30, chance: 0.8, to: [[32, 0.8]] as [number, number][] }]
	};
	expect(oddWeeks(doc)).toEqual([
		{ gw: 30, blanks: [[10, 0.8], [20, 0.8]], doubles: [] },
		{ gw: 32, blanks: [], doubles: [[30, 1], [10, 0.8], [20, 0.8]] },
		{ gw: 33, blanks: [[30, 1]], doubles: [] }
	]);
	expect(versus({ ...doc, teams: { 20: ['Fulham', 'FUL'] } }, [{ opponent: 20, home: true, chance: 0.8 }])).toBe('v Fulham H (80%)');
});

describe('Fantasy points: the best eleven, the points bar and the example move', () => {
	// two players a position a club, for five clubs; club 1's are the best, but only three may play
	const spec: [number, number, string, number, number, number][] = [];   // player, team, position, points, price, owned
	for (let t = 1; t <= 5; t++) [...'GDDDMMMMFF'].forEach((pos, i) => spec.push([t * 100 + i, t, pos, +(12 - 2 * t - i / 10).toFixed(2), 50 + i, t === 5 ? 2 : 20]));
	const doc: PredDoc = {
		model: 'm', gameweeks: [{ id: 8, first_kickoff: '' }, { id: 9, first_kickoff: '' }], teams: { 1: ['Arsenal', 'ARS'], 2: ['Fulham', 'FUL'] },
		fields: ['player', 'name', 'team', 'position', 'price', 'fpl_status'], cell_fields: ['gw', 'opponent', 'home', 'xp', 'minutes', 'goals', 'assists', 'parts'],
		part_fields: ['appearance', 'goal', 'penalty', 'card'], owned: Object.fromEntries(spec.map((s) => [s[0], s[5]])),
		players: spec.map((s) => [s[0], `A. Man${s[0]}`, s[1], s[2], s[4], 'a']), cells: spec.map((s) => [0, 1].map((g) => [g, 2, g === 0, s[3], 90, 0, 0, [2, 1, 0.5, -0.4]]))
	};
	const rows = predRows(doc);
	test('eleven: legal, three a club at most, the captain twice, and no better one', () => {
		const e = bestEleven(doc, rows, 0, doc.owned)!;
		const count = (f: (r: typeof e.xi[number]) => boolean) => e.xi.filter(f).length;
		expect(e.xi).toHaveLength(11);
		expect([1, 2, 3, 4, 5].map((t) => count((r) => r.p.team === t))).toEqual([3, 3, 3, 2, 0]);
		expect(count((r) => r.p.pos === 'G')).toBe(1);
		expect(count((r) => r.p.pos === 'D')).toBeGreaterThanOrEqual(3);
		expect(e.captain.xp).toBe(Math.max(...e.xi.map((r) => r.xp)));
		expect(e.total).toBeCloseTo(e.xi.reduce((a, r) => a + r.xp, 0) + e.captain.xp);
		// (club by club the most it could be: 3 + 3 + 3 + 2 of their best points, the best twice)
		expect(e.total).toBeLessThanOrEqual(3 * 10 + 3 * 8 + 3 * 6 + 2 * 4 + 10);
		expect(bestEleven(doc, rows.slice(0, 9), 0)).toBeNull();
	});
	test('a gem few teams have, and the best value in the eleven', () => {
		const e = bestEleven(doc, rows, 0, doc.owned)!, gem = hiddenGem(doc, rows, 0, doc.owned)!;
		expect(gem.p.team).toBe(5);
		expect(hiddenGem(doc, rows, 0)).toBeNull();
		const b = bargain(e, gem)!;
		expect(b).not.toBe(e.captain);
		expect(e.xi.filter((r) => r !== e.captain).every((r) => r.value <= b.value)).toBe(true);
	});
	test('the bar: every part, goals with penalties, the small ones left out', () => {
		expect(barParts(doc, rows[0].cells).map((x) => [x.key, +x.value.toFixed(2)])).toEqual([['play', 4], ['goals', 3], ['rest', -0.8]]);
		expect(against(doc, rows[0].cells)).toBe('Fulham at home, Fulham away');
		expect(against(doc, [])).toBe('No match');
	});
	test('the example: same position, no dearer, another club, the biggest gain', () => {
		const m = exampleMove(doc, rows)!;
		expect(m.out.p.pos).toBe(m.in.p.pos);
		expect(m.in.price).toBeLessThanOrEqual(m.out.price);
		expect([m.out.p.team, m.in.p.team, m.weeks]).toEqual([4, 1, 2]);
		expect(m.gain).toBeGreaterThan(10);
	});
});
