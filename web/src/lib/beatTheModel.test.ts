import { describe, expect, it } from 'vitest';
import { favourite, remindAsk, remindMoment, REMIND_TEXT, shareScore, shareText, shareVerdict, xPostUrl, challengeText, challengeUrl, draftOf, draftToSave, inviteCode, inviteText, inviteUrl, leagueNameOk, goals, matchState, nameOk, pointsFor, pointsText, roundScore, scoreHeadline, boardRanks, frac, toggle, varietyBonus, COMPS, compName, compOf, compRounds, xiProblem, xiRoundScore, xiState, xiVerdict, withXi, xisPicked, squadNames, tableIfPicks, xiRoundNames, type StandRow, type BoardRow, type BotRow, type Ranked, type BtmMatch, type SquadPlayer, type XiMatch } from './beatTheModel.ts';

const at = Date.parse('2026-11-28T15:00:00Z');
const match = (o: Partial<BtmMatch>): BtmMatch => ({
	id: 1, kickoff: '2026-11-28T15:00:00Z', home: 40, away: 50, status: 'NS', hg: null, ag: null,
	pick: null, points: null, model: null, model_points: null, ...o
});

describe('matchState', () => {
	it('is open before kick-off until picked', () => {
		expect(matchState(match({}), at - 1)).toBe('open');
		expect(matchState(match({ pick: [2, 1] }), at - 1)).toBe('picked');
	});
	it('closes at kick-off', () => {
		expect(matchState(match({ status: '1H' }), at + 1)).toBe('missed');
		expect(matchState(match({ status: '1H', pick: [1, 1] }), at + 1)).toBe('live');
	});
	it('knows finished and called-off matches whatever the clock says', () => {
		expect(matchState(match({ status: 'FT', pick: [1, 0] }), at - 1)).toBe('done');
		expect(matchState(match({ status: 'PST' }), at + 1)).toBe('off');
	});
});

describe('goals', () => {
	it('takes whole numbers from 0 to 20 only', () => {
		expect(goals(' 2 ')).toBe(2);
		expect(goals('0')).toBe(0);
		for (const bad of ['', '-1', '1.5', '21', 'two', '100']) expect(goals(bad)).toBeNull();
	});
});

describe('pointsFor', () => {
	it('gives 3 for the exact score, 1 for the result, 0 otherwise', () => {
		expect(pointsFor([2, 1], 2, 1)).toBe(3);
		expect(pointsFor([2, 1], 3, 0)).toBe(1);
		expect(pointsFor([1, 1], 0, 0)).toBe(1);
		expect(pointsFor([1, 1], 1, 0)).toBe(0);
	});
});

describe('roundScore', () => {
	it('adds up only the marked matches', () => {
		expect(roundScore([match({ points: 3, model_points: 1 }), match({ points: 0, model_points: 1 }), match({})]))
			.toEqual({ you: 3, model: 2, marked: 2 });
	});
});

describe('nameOk', () => {
	it('matches the database rule', () => {
		expect(nameOk('Tim D')).toBe(true);
		expect(nameOk('ab')).toBe(false);
		expect(nameOk('a'.repeat(21))).toBe(false);
		expect(nameOk('bad<name>')).toBe(false);
	});
});

describe('scoreHeadline', () => {
	it('says who is ahead and by how much', () => {
		expect(scoreHeadline({ you: 6, model: 3 })).toBe("You're beating the model by 3 points");
		expect(scoreHeadline({ you: 2, model: 3 })).toBe('The model leads you by 1 point');
		expect(scoreHeadline({ you: 4, model: 4 })).toBe('Level with the model');
	});
});

describe('pointsText', () => {
	it('signs points won and leaves none as 0', () => {
		expect(pointsText(3)).toBe('+3');
		expect(pointsText(1)).toBe('+1');
		expect(pointsText(0)).toBe('0');
	});
});

describe('line-ups', () => {
	const xm = (o: Partial<XiMatch>): XiMatch => ({ id: 1, kickoff: '2026-11-28T15:00:00Z', close: '2026-11-28T13:30:00Z', home: 40, away: 50, status: 'NS', ...o });
	const squad: SquadPlayer[] = [[1, 'K1', 'G'], [2, 'K2', 'G'], ...Array.from({ length: 12 }, (_, i): SquadPlayer => [10 + i, `P${i}`, 'D'])];
	it('closes 90 minutes before kick-off', () => {
		expect(xiState(xm({}), Date.parse('2026-11-28T13:29:59Z'))).toBe('open');
		expect(xiState(xm({}), Date.parse('2026-11-28T13:30:00Z'))).toBe('closed');
		expect(xiState(xm({ status: 'FT' }), at)).toBe('done');
		expect(xiState(xm({ status: 'PST' }), at)).toBe('off');
	});
	it('needs 11 with one goalkeeper', () => {
		const ten = [1, ...Array.from({ length: 9 }, (_, i) => 10 + i)];
		expect(xiProblem(ten, squad)).toBe('Pick 1 more');
		expect(xiProblem([...ten, 19], squad)).toBe('');
		expect(xiProblem([2, ...ten], squad)).toBe('Pick only one goalkeeper');
		expect(xiProblem(Array.from({ length: 11 }, (_, i) => 10 + i), squad)).toBe('Pick a goalkeeper');
	});
	it('toggles a player and stops at 11', () => {
		const full = Array.from({ length: 11 }, (_, i) => i);
		expect(toggle([1, 2], 2)).toEqual([1]);
		expect(toggle([1], 2)).toEqual([1, 2]);
		expect(toggle(full, 99)).toEqual(full);
	});
	it('reads a scored XI and a round against the model', () => {
		expect(xiVerdict(8, 7)).toBe('You 8 · Model 7: +1');
		expect(xiVerdict(6, 6)).toBe('You 6 · Model 6: level');
		expect(xiVerdict(5, 7)).toBe('You 5 · Model 7: -2');
		const side = (mine: number | null, model: number | null) => ({ pick: null, model: null, started: null, mine, model_points: model });
		expect(xiRoundScore([xm({ sides: { 40: side(8, 7), 50: side(null, 9) } }), xm({ sides: { 40: side(6, 8) } })]))
			.toEqual({ you: 14, model: 15, xis: 2 });
	});
});

describe('both line-ups of a match', () => {
	const m = (id: number): XiMatch => ({ id, kickoff: '2026-12-26T15:00:00Z', close: '2026-12-26T13:30:00Z', home: 66, away: 63, status: 'NS' });
	it("puts a saved XI in its own team and leaves the other team's alone", () => {
		const one = withXi({ ok: true, matches: [m(1), m(2)] }, 1, 66, [[7, 'A']], '4-3-3');
		expect(xisPicked(one.matches![0])).toBe(1);
		expect(xisPicked(one.matches![1])).toBe(0);
		const both = withXi(one, 1, 63, [[8, 'B']], '4-4-2');
		expect(both.matches![0].sides!['66']).toMatchObject({ pick: [[7, 'A']], formation: '4-3-3' });
		expect(both.matches![0].sides!['63']).toMatchObject({ pick: [[8, 'B']], formation: '4-4-2' });
		expect(xisPicked(both.matches![0])).toBe(2);
		expect(xisPicked(undefined)).toBe(0);
	});
});

describe('the leaderboard', () => {
	it('writes a count out of its total with the percentage', () => {
		expect(frac(27, 33)).toBe('27/33 · 82%');
		expect(frac(0, 0)).toBe('0/0');
	});
	it('gives +1% a team after the first, up to +10%', () => {
		expect(varietyBonus(0)).toBe(0);
		expect(varietyBonus(1)).toBe(0);
		expect(varietyBonus(4)).toBe(3);
		expect(varietyBonus(20)).toBe(10);
	});
	it('gives +2% a league after the first, up to +6%, on top', () => {
		expect(varietyBonus(1, 1)).toBe(0);
		expect(varietyBonus(1, 2)).toBe(2);
		expect(varietyBonus(4, 4)).toBe(9);
		expect(varietyBonus(30, 4)).toBe(16);
		expect(varietyBonus(30, 9)).toBe(16);
	});
});

describe('the board ranks everyone', () => {
	const p = (name: string, rating: number): BoardRow => [1, name, rating, 0, 0, 0, 0, 0, 0, 0, 0, 0, false];
	const b = (name: string, rating: number): BotRow => [name, '', rating, 0, 0, 0, 0, 0, 0, 0, 0, 0];
	const name = (x: Ranked) => (x.kind === 'model' ? 'The Model' : x.kind === 'bot' ? x.row[0] : x.row[1]);
	it('numbers players, bots and The Model by rating, sharing a number on a tie', () => {
		const ranked = boardRanks([p('Pat', 40.9)], [b('Frank', 49.0), b('Hal', 42.6), b('Barry', 42.6)], [0, 0, 0, 0, 0, 0, 47.8]);
		expect(ranked.map((x) => `${x.rank} ${name(x)}`)).toEqual(['1 Frank', '2 The Model', '3 Hal', '3 Barry', '5 Pat']);
	});
	it('puts a player before a bot on a tie', () => {
		expect(boardRanks([p('Pat', 42.6)], [b('Hal', 42.6)]).map(name)).toEqual(['Pat', 'Hal']);
	});
	it('leaves The Model out until it has a rating', () => {
		expect(boardRanks([p('Pat', 40)], [], [0, 0, 0, 0, 0, 0]).map(name)).toEqual(['Pat']);
	});
});

describe('draftOf', () => {
	it('keeps fixture ids with two scores of 0 to 20', () => {
		expect(draftOf('{"5":[2,1],"6":[0,0]}')).toEqual({ '5': [2, 1], '6': [0, 0] });
	});
	it('drops anything else, and survives a damaged value', () => {
		expect(draftOf('{"5":[2],"x":[1,1],"7":[21,0],"8":[1.5,1],"9":["1",1],"10":[-1,0]}')).toEqual({});
		for (const bad of [null, '', 'not json', '[1,2]', '3', 'null']) expect(draftOf(bad)).toEqual({});
	});
});

describe('draftToSave', () => {
	it('offers only matches of the round still open and not picked', () => {
		const ms = [match({ id: 5 }), match({ id: 6, pick: [1, 1] }), match({ id: 7, kickoff: '2026-11-28T12:00:00Z' }), match({ id: 8 })];
		const got = draftToSave({ '5': [2, 1], '6': [0, 0], '7': [1, 0], '99': [3, 3] }, ms, at - 1);
		expect(got.map((x) => [x.m.id, x.pick])).toEqual([[5, [2, 1]]]);
	});
});

describe('leagues', () => {
	it('takes an invite code of 10 letters and numbers, whatever the case or spaces', () => {
		expect(inviteCode(' w7z9sibvuz ')).toBe('W7Z9SIBVUZ');
		for (const bad of [null, '', 'W7Z9SIBVU', 'W7Z9SIBVUZZ', 'W7Z9-IBVUZ']) expect(inviteCode(bad)).toBeNull();
	});
	it('links to the game with the invite', () => {
		expect(inviteUrl('https://thecornerfc.com', 'W7Z9SIBVUZ')).toBe('https://thecornerfc.com/beat-the-model?join=W7Z9SIBVUZ');
	});
	it('takes the league names the database takes', () => {
		for (const ok of ["Dave's Mates", 'The Lads', 'Office 5-a-side', 'Abc']) expect(leagueNameOk(ok)).toBe(true);
		for (const bad of ['ab', ' ', '-Lads', 'x'.repeat(31), 'Lads <3']) expect(leagueNameOk(bad)).toBe(false);
	});
	it('writes the invite and the challenge', () => {
		expect(inviteText('The Lads')).toContain('"The Lads"');
		const t = challengeText(14, [{ home: 'Aston Villa', away: 'Crystal Palace', pick: [2, 1] }]);
		expect(t.split('\n')).toEqual(['My Round 14 picks on Beat the Model:', 'Aston Villa 2-1 Crystal Palace', 'Can you beat me and the model?']);
	});
});

describe('the reminder after a pick', () => {
	const no = { asked: true, weekly: false };
	it('asks a player who said no, once a pick is saved', () => {
		expect(remindAsk(no, true, 15, null)).toBe(true);
		expect(remindAsk(no, false, 15, null)).toBe(false);
	});
	it('never asks one already getting the email, or one still shown the first question', () => {
		expect(remindAsk({ asked: true, weekly: true }, true, 15, null)).toBe(false);
		expect(remindAsk({ asked: false, weekly: false }, true, 15, null)).toBe(false);
		expect(remindAsk(null, true, 15, null)).toBe(false);
	});
	it('stays quiet for the rest of a round once turned down, and asks again the next', () => {
		expect(remindAsk(no, true, 15, '15')).toBe(false);
		expect(remindAsk(no, true, 16, '15')).toBe(true);
		expect(remindAsk(no, true, null, null)).toBe(false);
	});
});

describe('challengeUrl (T-124)', () => {
	it('carries the sender\'s code, or is the plain page without one', () => {
		expect(challengeUrl('https://thecornerfc.com', 'QWERTY1234')).toBe('https://thecornerfc.com/beat-the-model?vs=QWERTY1234');
		expect(challengeUrl('https://thecornerfc.com', null)).toBe('https://thecornerfc.com/beat-the-model');
	});
});

describe('the moments the round email is offered (T-129)', () => {
	it('after a pick, after joining or making a league, and on the table', () => {
		expect(remindMoment('scores', true, false)).toBe('pick');
		expect(remindMoment('xi', true, false)).toBe('pick');
		expect(remindMoment('leagues', false, true)).toBe('league');
		expect(remindMoment('table', false, false)).toBe('table');
	});
	it('not before a pick, nor on Leagues without a league joined or made', () => {
		expect(remindMoment('scores', false, true)).toBeNull();
		expect(remindMoment('leagues', true, false)).toBeNull();
	});
	it('each says one email a round and how to stop', () => {
		for (const f of Object.values(REMIND_TEXT)) expect(f(15)[1]).toMatch(/One email a round, unsubscribe in one click\.$/);
		expect(REMIND_TEXT.pick(15)[1]).toContain('before round 16');
	});
});

describe('the round card (T-130)', () => {
	const m = (pick: [number, number] | null, points: number | null, model: number | null) =>
		({ id: 1, kickoff: '', home: 1, away: 2, status: null, hg: null, ag: null, pick, points, model: null, model_points: model }) as BtmMatch;
	it('counts the model on the matches the player picked only', () => {
		const s = shareScore([m([1, 0], 3, 1), m([2, 2], 0, 3), m(null, null, 3), m([0, 1], null, null)]);
		expect(s).toEqual({ you: 3, model: 4, marked: 2, picked: 3, done: false });
		expect(shareScore([m([1, 0], 1, 0)]).done).toBe(true);
		expect(shareScore([m(null, null, 3)]).picked).toBe(0);
	});
	it('says who won in the first person', () => {
		expect(shareVerdict({ you: 9, model: 6 })).toBe('I beat the model by 3 points');
		expect(shareVerdict({ you: 5, model: 6 })).toBe('The model beat me by 1 point');
		expect(shareVerdict({ you: 6, model: 6 })).toBe('I drew with the model');
		expect(shareVerdict({ you: 4, model: 6, done: false })).toBe('The model leads me by 2 points');
		expect(shareVerdict({ you: 7, model: 6, done: false })).toBe("I'm beating the model by 1 point");
	});
	it('the share text says so far until every pick is scored', () => {
		expect(shareText(15, { you: 9, model: 6, marked: 10, picked: 10, done: true })).toBe('Round 15 on Beat the Model: me 9, the model 6. Can you beat us both?');
		expect(shareText(15, { you: 4, model: 3, marked: 4, picked: 10, done: false })).toContain('after 4 of my 10 picks');
	});
	it('the X post link carries the text and the challenge link', () => {
		expect(xPostUrl('a b', 'https://thecornerfc.com/beat-the-model?vs=AB')).toBe('https://x.com/intent/tweet?text=a%20b&url=https%3A%2F%2Fthecornerfc.com%2Fbeat-the-model%3Fvs%3DAB');
	});
});

describe('player names', () => {
	it("decodes API-Football's HTML-encoded names in a squad and in both XIs", () => {
		expect(squadNames([[1, 'O&apos;Shea', 'D'], [2, 'Saka', 'F']])).toEqual([[1, "O'Shea", 'D'], [2, 'Saka', 'F']]);
		const r = xiRoundNames({ ok: true, matches: [{ id: 1, kickoff: '', close: '', home: 40, away: 50, status: 'NS',
			sides: { 40: { pick: [[1, 'N&apos;Golo']], model: [[2, 'D&#39;Arcy']], started: null, mine: null, model_points: null } } }] });
		expect(r.matches?.[0].sides?.['40'].pick).toEqual([[1, "N'Golo"]]);
		expect(r.matches?.[0].sides?.['40'].model).toEqual([[2, "D'Arcy"]]);
	});
});

describe('tableIfPicks', () => {
	const rows: StandRow[] = [[1, 10, 7, 1, 2, 20, 10, 22], [2, 10, 7, 0, 3, 18, 12, 21], [3, 10, 2, 2, 6, 8, 16, 8]];
	it('adds the picks of unplayed matches and re-sorts, keeping where each was', () => {
		const t = tableIfPicks(rows, [match({ id: 1, home: 2, away: 1, pick: [2, 0] }), match({ id: 2, home: 3, away: 9, pick: [1, 0] })]);
		expect(t.used).toBe(1);   // club 9 isn't in the table
		expect(t.rows.map((r) => [r.team, r.pts, r.rank, r.was])).toEqual([[2, 24, 1, 2], [1, 22, 2, 1], [3, 8, 3, 3]]);
		expect(t.rows[0]).toMatchObject({ played: 11, won: 8, gf: 20, ga: 12, added: true });
	});
	it('leaves out finished and postponed matches and matches without a pick', () => {
		const t = tableIfPicks(rows, [match({ home: 2, away: 1, pick: [2, 0], status: 'FT' }), match({ home: 2, away: 1, pick: [2, 0], status: 'PST' }), match({ home: 2, away: 1 })]);
		expect(t.used).toBe(0);
		expect(t.rows.map((r) => r.team)).toEqual([1, 2, 3]);
	});
	it('draws give a point each', () => {
		const t = tableIfPicks(rows, [match({ home: 1, away: 3, pick: [1, 1] })]);
		expect(t.rows.find((r) => r.team === 3)).toMatchObject({ pts: 9, drawn: 3 });
	});
});

describe('the leagues in the game', () => {
	it('are the Premier League and the three EFL leagues, the Premier League by default', () => {
		expect(COMPS.map((c) => c[0])).toEqual([39, 40, 41, 42]);
		expect(compOf(null)).toBe(39);
		expect(compOf('41')).toBe(41);
		expect(compOf('61')).toBe(39);
		expect(compName(40)).toBe('Championship');
		expect(compRounds(39)).toBe(38);
		expect(compRounds(42)).toBe(46);
	});
});

describe('favourite', () => {
	it('names the side the model favours, or the draw when that is likeliest', () => {
		expect(favourite([42, 26, 32])).toEqual({ side: 'home', pct: 42 });
		expect(favourite([18, 22, 60])).toEqual({ side: 'away', pct: 60 });
		expect(favourite([30, 40, 30])).toEqual({ side: 'draw', pct: 40 });
		expect(favourite(null)).toBeNull();
	});
});
