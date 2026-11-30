// Beat the Model (T-095): what the game page needs to decide about each match of a round
// (site/client/src/BeatTheModelPage.tsx). The database holds the rules
// (db/migrations/20261123_beat_the_model.sql); this only draws them.

export type BtmMatch = {
	id: number; kickoff: string; home: number; away: number; status: string | null;
	hg: number | null; ag: number | null;
	pick: [number, number] | null; points: number | null;
	model: string | null; model_points: number | null;
};
export type BtmRound = {
	ok: boolean; error?: string; season?: number; round?: number | null; name?: string | null;
	matches?: BtmMatch[]; teams?: Record<string, string>;
};
// [position, name, points, exact, results, played, is it me]
export type BtmRow = [number, string, number, number, number, number, boolean];
export type BtmTable = {
	ok: boolean; error?: string; season?: number; round?: number | null; players?: number;
	top?: BtmRow[]; me?: BtmRow | null; model?: [number, number, number, number] | null;
};

export const FINISHED = new Set(['FT', 'AET', 'PEN']);
const OFF = new Set(['PST', 'CANC', 'ABD', 'AWD', 'WO']);

// open: can be picked; picked: picked, not kicked off; missed: kicked off unpicked;
// live: under way; done: finished; off: postponed or called off
export type BtmState = 'open' | 'picked' | 'missed' | 'live' | 'done' | 'off';
export function matchState(m: BtmMatch, now: number): BtmState {
	if (m.status && OFF.has(m.status)) return 'off';
	if (m.status && FINISHED.has(m.status)) return 'done';
	if (Date.parse(m.kickoff) > now) return m.pick ? 'picked' : 'open';
	return m.pick ? 'live' : 'missed';
}

// A score box's text as goals, or null: a whole number from 0 to 20
export function goals(text: string): number | null {
	const t = text.trim();
	if (!/^\d{1,2}$/.test(t)) return null;
	const n = Number(t);
	return n <= 20 ? n : null;
}

// What the database would give a pick against a full-time score (btm_points): 3, 1 or 0
export function pointsFor(pick: [number, number], hg: number, ag: number): number {
	if (pick[0] === hg && pick[1] === ag) return 3;
	return Math.sign(pick[0] - pick[1]) === Math.sign(hg - ag) ? 1 : 0;
}

// The round's points so far: yours and the model's, over the matches marked
export function roundScore(ms: BtmMatch[]): { you: number; model: number; marked: number } {
	let you = 0, model = 0, marked = 0;
	for (const m of ms) {
		if (m.model_points == null && m.points == null) continue;
		marked++;
		you += m.points ?? 0;
		model += m.model_points ?? 0;
	}
	return { you, model, marked };
}

// A display name the database will take: 3 to 20 letters, digits, spaces, . _ -, not starting
// or ending with a space
export const NAME_RULE = /^[A-Za-z0-9][A-Za-z0-9 ._-]{1,18}[A-Za-z0-9._-]$/;
export const nameOk = (name: string) => NAME_RULE.test(name.trim());

// The round's one-line verdict over its finished matches, the first thing a player reads
export function scoreHeadline(s: { you: number; model: number }): string {
	const d = s.you - s.model, pts = (n: number) => `${n} ${n === 1 ? 'point' : 'points'}`;
	if (d > 0) return `You're beating the model by ${pts(d)}`;
	if (d < 0) return `The model leads you by ${pts(-d)}`;
	return 'Level with the model';
}

// A match's points as its chip shows them: "+3", "+1", "0"
export const pointsText = (n: number) => (n > 0 ? `+${n}` : '0');

// ---- Line-ups (T-117, db/migrations/20261130_btm_lineups.sql) ----

// [player id, name]
export type XiPlayer = [number, string];
export type XiSide = {
	pick: XiPlayer[] | null; model: XiPlayer[] | null; started: number[] | null;
	mine: number | null; model_points: number | null;
};
export type XiMatch = {
	id: number; kickoff: string; close: string; home: number; away: number; status: string | null;
	sides?: Record<string, XiSide>;
};
export type XiRound = {
	ok: boolean; error?: string; season?: number; round?: number | null; name?: string | null;
	matches?: XiMatch[]; teams?: Record<string, string>;
};
// [id, name, group: G, D, M or F]
export type SquadPlayer = [number, string, 'G' | 'D' | 'M' | 'F'];
// [position, name, beaten the model by, correct starters, the model's, XIs, is it me]
export type XiRow = [number, string, number, number, number, number, boolean];
export type XiTable = { ok: boolean; error?: string; season?: number; round?: number | null; players?: number; top?: XiRow[]; me?: XiRow | null };

export const GROUPS: Record<SquadPlayer[2], string> = { G: 'Goalkeepers', D: 'Defenders', M: 'Midfielders', F: 'Forwards' };

// open: picks can be made or changed; closed: picks closed, not finished; done: finished; off: called off
export type XiState = 'open' | 'closed' | 'done' | 'off';
export function xiState(m: XiMatch, now: number): XiState {
	if (m.status && OFF.has(m.status)) return 'off';
	if (m.status && FINISHED.has(m.status)) return 'done';
	return Date.parse(m.close) > now ? 'open' : 'closed';
}

// What's wrong with a selection before it can be saved, or '' when it's a full XI: 11 players,
// exactly one goalkeeper
export function xiProblem(ids: number[], squad: SquadPlayer[]): string {
	const keepers = ids.filter((id) => squad.find((p) => p[0] === id)?.[2] === 'G').length;
	if (ids.length < 11) return `Pick ${11 - ids.length} more`;
	if (ids.length > 11) return 'Pick no more than 11';
	if (keepers !== 1) return keepers === 0 ? 'Pick a goalkeeper' : 'Pick only one goalkeeper';
	return '';
}

// Add or remove a player from a selection, never past 11
export function toggle(ids: number[], id: number): number[] {
	if (ids.includes(id)) return ids.filter((x) => x !== id);
	return ids.length >= 11 ? ids : [...ids, id];
}

// A scored XI against the model's: "You 8 · Model 7: +1"
export function xiVerdict(mine: number, model: number): string {
	const d = mine - model;
	return `You ${mine} · Model ${model}: ${d > 0 ? `+${d}` : d === 0 ? 'level' : `${d}`}`;
}

// The round's line-ups so far, over the XIs scored: correct starters, the model's, and the margin
export function xiRoundScore(ms: XiMatch[]): { you: number; model: number; xis: number } {
	let you = 0, model = 0, xis = 0;
	for (const m of ms)
		for (const s of Object.values(m.sides || {}))
			if (s.mine != null && s.model_points != null) { you += s.mine; model += s.model_points; xis++; }
	return { you, model, xis };
}

// ---- The leaderboard (db/migrations/20261130_btm_board.sql): the most accurate guesser ----

// [position, name, rating, starters right, XIs, the model's starters on them, exact, right results,
//  score picks, the model's exact, the model's results, teams, is it me]
export type BoardRow = [number, string, number, number, number, number, number, number, number, number, number, number, boolean];
export type Board = {
	ok: boolean; error?: string; season?: number; round?: number | null; players?: number;
	top?: BoardRow[]; me?: BoardRow | null;
	// [starters right, XIs, exact, right results, matches, teams, rating (once the database gives it)]
	model?: [number, number, number, number, number, number, number?] | null;
	// [name, line, rating, starters right, XIs, the model's starters, exact, results, matches,
	//  the model's exact, the model's results, teams]: rated as players are, never numbered
	bots?: BotRow[];
};
export type BotRow = [string, string, number, number, number, number, number, number, number, number, number, number];

// The players and the bots in one list, by rating (a bot sits among the players, unnumbered)
export function boardOrder(top: BoardRow[], bots: BotRow[]): ({ bot: false; row: BoardRow } | { bot: true; row: BotRow })[] {
	const all = [...top.map((row) => ({ bot: false as const, row, rating: row[2] })), ...bots.map((row) => ({ bot: true as const, row, rating: row[2] }))];
	return all.sort((a, b) => b.rating - a.rating || Number(a.bot) - Number(b.bot)).map(({ bot, row }) => (bot ? { bot, row: row as BotRow } : { bot, row: row as BoardRow }));
}

// "27/33 · 82%", or "–" when there is nothing to count
export function frac(n: number, d: number): string {
	return d > 0 ? `${n}/${d} · ${Math.round((100 * n) / d)}%` : '–';
}

// The variety bonus a player has earned: +1% a team after the first, up to +10%
export const varietyBonus = (teams: number) => Math.min(10, Math.max(0, teams - 1));
