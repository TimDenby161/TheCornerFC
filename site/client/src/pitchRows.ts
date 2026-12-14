// The smaller pitch's rows, shared by Predicted line-ups (XiStarts.tsx) and a match's line-ups
// (MatchCards.tsx), kept apart so the match cards don't pull in the whole Predicted line-ups part
import { xiSpots } from '../../../web/src/lib/depth.ts';

// start chance colour, as the other pitches: 80%+ green, 60-80 yellow, 40-60 orange, under 40 red
export const tier = (c: number) => (c >= 80 ? 4 : c >= 60 ? 3 : c >= 40 ? 2 : 1);

// The row of each role: keeper, defence, holding midfield, midfield, attacking midfield and wide
// forwards, strikers. The holding and central midfielders share a row when there are three or fewer;
// with a back three the full-backs join the midfield row and the wide midfielders move up a row
// (PredictedLineups.Lines draws the same rows).
export const LINE: Record<string, number> = { GK: 0, CB: 1, LB: 1, RB: 1, LWB: 1, RWB: 1, DM: 2, CM: 3, LM: 3, RM: 3, AM: 4, LW: 4, RW: 4, ST: 5 };
export function lines<T>(xi: T[], role: (t: T) => string): T[][] {
	const placed = xiSpots(xi.map((c) => ({ c, box: { label: role(c) } })));
	const rows: { c: T; x: number }[][] = [[], [], [], [], [], []];
	for (const { c, x } of placed) rows[LINE[role(c.c)] ?? 3].push({ c: c.c, x });
	if (rows[2].length + rows[3].length <= 3) { rows[3].push(...rows[2]); rows[2] = []; }
	// a back three (owner 2026-12-14, Hull's 3-4-2-1): its full-backs and wing-backs move up into the
	// midfield row and the wide midfielders up a row, behind the striker
	if (rows[1].filter((p) => role(p.c) === 'CB').length >= 3 && rows[1].some((p) => role(p.c) !== 'CB')) {
		const wideMid = (p: { c: T }) => role(p.c) === 'LM' || role(p.c) === 'RM';
		rows[4].push(...rows[3].filter(wideMid));
		rows[3] = rows[3].filter((p) => !wideMid(p));
		rows[3].push(...rows[1].filter((p) => role(p.c) !== 'CB'));
		rows[1] = rows[1].filter((p) => role(p.c) === 'CB');
	}
	return rows.filter((r) => r.length).map((r) => r.sort((a, b) => a.x - b.x).map((p) => p.c));
}

// Both pitches of a match share their rows (PredictedLineups.Slot): a side's lines fill them from
// the top, its strikers always the bottom row
export const slot = (line: number, count: number, rows: number) => (line === count - 1 ? rows : Math.min(line + 1, rows));

