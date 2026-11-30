import { describe, expect, it } from 'vitest';
import { goals, matchState, nameOk, pointsFor, pointsText, roundScore, scoreHeadline, boardOrder, frac, toggle, varietyBonus, xiProblem, xiRoundScore, xiState, xiVerdict, type BoardRow, type BotRow, type BtmMatch, type SquadPlayer, type XiMatch } from './beatTheModel.ts';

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

describe('the leaderboard', () => {
	it('writes a count out of its total with the percentage', () => {
		expect(frac(27, 33)).toBe('27/33 · 82%');
		expect(frac(0, 0)).toBe('–');
	});
	it('gives +1% a team after the first, up to +10%', () => {
		expect(varietyBonus(0)).toBe(0);
		expect(varietyBonus(1)).toBe(0);
		expect(varietyBonus(4)).toBe(3);
		expect(varietyBonus(20)).toBe(10);
	});
});

describe('the bots on the board', () => {
	it('sit among the players by rating, a player first on a tie', () => {
		const p = (name: string, rating: number): BoardRow => [1, name, rating, 0, 0, 0, 0, 0, 0, 0, 0, 0, false];
		const b = (name: string, rating: number): BotRow => [name, '', rating, 0, 0, 0, 0, 0, 0, 0, 0, 0];
		expect(boardOrder([p('Sharp', 70.5), p('Busy', 57.3)], [b('Dee', 65.8), b('Colin', 57.3)]).map((x) => x.row[x.bot ? 0 : 1]))
			.toEqual(['Sharp', 'Dee', 'Busy', 'Colin']);
	});
});
