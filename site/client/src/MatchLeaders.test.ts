import { expect, test } from 'vitest';
import { leaders } from './MatchLeaders.tsx';

const starter = (id: number) => ({ id, name: String(id), rank: 100 - id });
const sides = [{ team: 10, small: [1, 2, 3, 4].map(starter) }, { team: 20, small: [starter(6)] }];
const doc = {
	model: 'sample', gameweeks: [], teams: {}, fields: ['team', 'player'], cell_fields: ['home', 'opponent', 'goals', 'assists'],
	players: [[10, 1], [10, 2], [10, 3], [10, 4], [10, 5], [20, 6]],
	cells: [
		[[true, 30, 2, 0], [false, 20, 1, 0], [true, 20, 0.1, 0]],
		[[true, 20, 0.8, 0]], [[true, 20, 0.3, 0.6]], [[true, 20, 0.2, 0.1]],
		[[true, 20, 1.2, 0]], [[false, 10, 0, 0.2]]
	]
};

test('ranks three starters by goals plus assists for the correct fixture and venue', () => {
	const top = leaders(doc, sides);
	expect(top?.[0].map((p) => p.player.id)).toEqual([3, 2, 4]);
	expect(top?.[1][0]).toMatchObject({ goals: 0, assists: 0.2 });
});

test('falls back if a side has no valid or unambiguous projections', () => {
	expect(leaders(null, sides)).toBeNull();
	for (const away of [[], [[false, 10, null, 0.2]], [[false, 10, 0.2, 0], [false, 10, 0.3, 0]]]) {
		expect(leaders({ ...doc, cells: [...doc.cells.slice(0, 5), away] }, sides)).toBeNull();
	}
});
