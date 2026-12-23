// What a visitor tells the transfer planner about their own team (MyTeamPage.tsx): the transfers they
// have made or want in a gameweek, and the chips they have played. The game shows neither to anyone
// else until the deadline, so they are kept in this browser, by team and season, and laid over what
// the game gives.
import type { Chip } from '../../../web/src/lib/fantasy.ts';
import type { Move } from '../../../web/src/lib/fplPlanner.js';

/** made: the visitor says these are done, not just a plan */
export type OwnWeek = { moves: Move[]; made?: boolean };
export type OwnWeeks = Record<number, OwnWeek>;
/** a chip's window (its name and first gameweek) and the gameweek it was played */
export type UsedChips = Record<string, number>;
type Store = { getItem(k: string): string | null; setItem(k: string, v: string): void; removeItem(k: string): void };
type Id = number | string;

export const movesKey = (entry: Id, season: Id) => `mt-moves:v1:${entry}:${season}`;
export const usedKey = (entry: Id, season: Id) => `mt-chips-used:v1:${entry}:${season}`;

const read = (store: Store | null, key: string): Record<string, unknown> => {
	try { const v = JSON.parse(store?.getItem(key) || '{}'); return v && typeof v === 'object' ? v : {}; } catch { return {}; }
};
const write = (store: Store | null, key: string, v: object) => {
	try { if (Object.keys(v).length) store?.setItem(key, JSON.stringify(v)); else store?.removeItem(key); } catch { /* private mode: kept for this visit */ }
};
const isMove = (m: unknown): m is Move => !!m && Number.isFinite((m as Move).out) && Number.isFinite((m as Move).in);

/** The weeks set by hand from gameweek `from` on (earlier ones are over) */
export function loadWeeks(store: Store | null, entry: Id, season: Id, from: number): OwnWeeks {
	const out: OwnWeeks = {};
	for (const [gw, w] of Object.entries(read(store, movesKey(entry, season)))) {
		const x = w as OwnWeek | null;
		if (+gw >= from && Array.isArray(x?.moves) && x.moves.every(isMove)) out[+gw] = { moves: x.moves, ...(x.made ? { made: true } : {}) };
	}
	return out;
}
export const saveWeeks = (store: Store | null, entry: Id, season: Id, w: OwnWeeks) => write(store, movesKey(entry, season), w);

export function loadUsed(store: Store | null, entry: Id, season: Id): UsedChips {
	return Object.fromEntries(Object.entries(read(store, usedKey(entry, season))).filter(([, gw]) => Number.isFinite(gw))) as UsedChips;
}
export const saveUsed = (store: Store | null, entry: Id, season: Id, u: UsedChips) => write(store, usedKey(entry, season), u);

export const chipKey = (c: { name: string; start: number }) => `${c.name}:${c.start}`;
/** The season's chips with the ones marked here; what the game says was played always wins */
export const withUsed = (chips: Chip[], used: UsedChips): Chip[] =>
	chips.map((c) => (c.played == null && used[chipKey(c)] != null ? { ...c, played: used[chipKey(c)] } : c));

/** A week's transfers once `out` makes way for `inn`. A player bought that week and swapped again is
 * one transfer from the player first sold; one sold and bought back is none. */
export function setMove(moves: Move[], out: number, inn: number): Move[] {
	const from = moves.find((m) => m.in === out)?.out ?? out;
	let rest = moves.filter((m) => m.out !== from), first = inn;
	const sold = rest.find((m) => m.out === inn);
	if (sold) { rest = rest.filter((m) => m !== sold); first = sold.in; }
	if (first === from) return rest;
	const at = moves.findIndex((m) => m.out === from);
	return at < 0 || sold ? [...rest, { out: from, in: first }] : [...rest.slice(0, at), { out: from, in: first }, ...rest.slice(at)];
}

/** The weeks after a change to one: every week before it is fixed as it was on screen, so the squad
 * that was changed is the squad that stays */
export function changeWeek(own: OwnWeeks, shown: { gw: number; moves: Move[] }[], gw: number, moves: Move[]): OwnWeeks {
	const next = { ...own };
	for (const w of shown) if (w.gw < gw && !next[w.gw]) next[w.gw] = { moves: w.moves };
	next[gw] = { ...next[gw], moves };
	return next;
}

/** The same on the team without the suggestions: only that week changes, and one emptied again is as if never set */
export function changeOwnWeek(own: OwnWeeks, gw: number, moves: Move[]): OwnWeeks {
	const next = { ...own };
	if (moves.length || next[gw]?.made) next[gw] = { ...next[gw], moves }; else delete next[gw];
	return next;
}
