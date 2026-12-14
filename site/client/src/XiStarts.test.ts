import { describe, expect, it } from 'vitest';
import { withFigures } from './XiStarts.tsx';
import type { StartRow } from './WhoStartsPage.tsx';
import type { XiRow } from '../../../web/src/lib/lineups.ts';

const row = (pid: number, name: string, start: number | null, teamId = 42, points = 5): StartRow =>
	({ name, team: 'Arsenal', short: 'ARS', opponent: 'Leeds', home: true, position: 'M', start, sixty: start, minutes: 80, points, news: null, pid, teamId });

describe('An eleven with Who starts on it', () => {
	const xi: XiRow[] = [[1, 'Raya', 'GK', 80], [2, 'Saka', 'RW', 85]];
	it('puts each starter\'s chance, minutes and points on him, and leaves a player without figures bare', () => {
		const { starters } = withFigures(xi, 42, [row(2, 'Saka', 0.93, 42, 6.5)]);
		expect(starters[1]).toMatchObject({ id: 2, label: 'RW', chance: 93, sixty: 93, mins: 80, pts: 6.5 });
		expect(starters[0]).toMatchObject({ id: 1, chance: null, mins: null, pts: null });
	});
	it('takes a player\'s first game in a round with two', () => {
		expect(withFigures(xi, 42, [row(2, 'Saka', 0.9, 42, 7), row(2, 'Saka', 0.5, 42, 3)]).starters[1].pts).toBe(7);
	});
	it('lists the club\'s other players likeliest to start, not the eleven, other clubs or locked rows', () => {
		const rows = [row(2, 'Saka', 0.95), row(3, 'Trossard', 0.4), row(4, 'Nwaneri', 0.6), row(5, 'Rare', 0.1),
			row(6, 'Elsewhere', 0.7, 99), row(7, 'Locked', null), row(8, 'A', 0.3), row(9, 'B', 0.3), row(10, 'C', 0.3)];
		expect(withFigures(xi, 42, rows).could.map((r) => r.name)).toEqual(['Nwaneri', 'Trossard', 'A', 'B']);
	});
});
