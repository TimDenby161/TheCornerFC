// The transfer planner's own line-up (MyTeamPage.tsx): the plan picks each week's best XI, and a
// player dragged (or chosen in his sheet) from the pitch to the bench, or back, swaps with the one
// he is dropped on, as FPL's own substitutions do. FPL's rules hold: one goalkeeper, at least three
// defenders, two midfielders and one forward, and the second goalkeeper keeps the first bench place.
export type Pick = { xi: number[]; bench: number[]; captain: number; vice: number };
type Pos = (id: number) => string;
type Xp = (id: number) => number;

const NEED: [string, number, string][] = [['D', 3, 'defender'], ['M', 2, 'midfielder'], ['F', 1, 'forward']];
const many = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** Why an XI breaks FPL's formation rules, or '' when it keeps them */
export function formationProblem(xi: number[], pos: Pos): string {
	const n: Record<string, number> = { G: 0, D: 0, M: 0, F: 0 };
	for (const id of xi) n[pos(id)] = (n[pos(id)] || 0) + 1;
	if (n.G !== 1) return 'A goalkeeper only swaps with the other goalkeeper.';
	for (const [k, least, word] of NEED)
		if (n[k] < least) return `That leaves ${many(n[k], word)}: a team needs at least ${many(least, word)}.`;
	return '';
}

/** The line-up after a and b swap places, or why they can't. Two starters: nothing to do (null). */
export function swap(p: Pick, a: number, b: number, pos: Pos, xp: Xp): { pick: Pick } | { error: string } | null {
	if (a === b) return null;
	const ax = p.xi.indexOf(a), bx = p.xi.indexOf(b), ab = p.bench.indexOf(a), bb = p.bench.indexOf(b);
	if (ax >= 0 && bx >= 0) return null;
	if (ab >= 0 && bb >= 0) {
		if (pos(a) === 'G' || pos(b) === 'G') return { error: 'The second goalkeeper keeps the first place on the bench.' };
		const bench = [...p.bench];
		bench[ab] = b; bench[bb] = a;
		return { pick: { ...p, bench } };
	}
	const [out, inn] = ax >= 0 ? [a, b] : [b, a];
	const xi = p.xi.map((id) => (id === out ? inn : id)), bench = p.bench.map((id) => (id === inn ? out : id));
	if (!xi.includes(inn) || !bench.includes(out)) return null;
	const why = formationProblem(xi, pos);
	if (why) return { error: why };
	// the armband goes with the XI: a captain benched hands it to the vice, and the best other starter becomes vice
	let { captain, vice } = p;
	const best = (not: number) => [...xi].filter((id) => id !== not).sort((x, y) => xp(y) - xp(x))[0];
	if (captain === out) { captain = vice !== out && xi.includes(vice) ? vice : best(-1); vice = best(captain); }
	else if (vice === out) vice = best(captain);
	return { pick: { xi, bench, captain, vice } };
}

/** Points for a line-up: the XI's, with the captain's counted twice */
export const pickPoints = (p: Pick, xp: Xp) => p.xi.reduce((a, id) => a + xp(id), 0) + xp(p.captain);

/** The same fifteen players (a plan that has changed its squad leaves an old pick behind) */
export const sameSquad = (a: Pick, b: Pick) => [...a.xi, ...a.bench].sort((x, y) => x - y).join() === [...b.xi, ...b.bench].sort((x, y) => x - y).join();

// ---- kept in this browser: a team's own line-ups by gameweek, so a reload (or the plan worked out
// again) keeps them. Nothing is sent anywhere. Weeks before the next deadline are dropped.
export const lineupKey = (entry: number | string, season: number | string) => `mt-lineup:v1:${entry}:${season}`;
type Store = { getItem(k: string): string | null; setItem(k: string, v: string): void; removeItem(k: string): void };
const isPick = (p: unknown): p is Pick => !!p && typeof p === 'object' && Array.isArray((p as Pick).xi) && Array.isArray((p as Pick).bench)
	&& (p as Pick).xi.every(Number.isFinite) && (p as Pick).bench.every(Number.isFinite) && Number.isFinite((p as Pick).captain) && Number.isFinite((p as Pick).vice);

export function loadPicks(store: Store | null, entry: number | string, season: number | string, from: number): Record<number, Pick> {
	try {
		const all = JSON.parse(store?.getItem(lineupKey(entry, season)) || '{}') as Record<string, unknown>;
		const out: Record<number, Pick> = {};
		for (const [gw, p] of Object.entries(all)) if (+gw >= from && isPick(p)) out[+gw] = p;
		return out;
	} catch { return {}; }
}
export function savePicks(store: Store | null, entry: number | string, season: number | string, picks: Record<number, Pick>) {
	try {
		if (Object.keys(picks).length) store?.setItem(lineupKey(entry, season), JSON.stringify(picks));
		else store?.removeItem(lineupKey(entry, season));
	} catch { /* private mode or full: kept for this visit only */ }
}

/** A saved line-up laid over the plan's for the week, or null for the plan's own. The same fifteen:
 * the saved one as it is, if it keeps FPL's rules. A squad the plan has changed since: the saved
 * starters still in it are brought on where a legal swap allows, the bench keeps its saved order and
 * the armband stays where it can. Never a broken team: anything that doesn't fit is the plan's. */
export function restorePick(saved: Pick, plan: Pick, pos: Pos, xp: Xp): Pick | null {
	const legal = (p: Pick) => !formationProblem(p.xi, pos) && p.xi.length === 11 && p.xi.includes(p.captain) && p.xi.includes(p.vice) && p.captain !== p.vice
		&& p.bench.every((id, i) => pos(id) !== 'G' || i === 0);
	if (sameSquad(saved, plan)) return legal(saved) ? saved : null;
	const want = new Set(saved.xi);
	let p: Pick = plan;
	for (const b of plan.bench.filter((id) => want.has(id))) {
		for (const a of p.xi.filter((id) => !want.has(id))) {
			const r = swap(p, a, b, pos, xp);
			if (r && 'pick' in r) { p = r.pick; break; }
		}
	}
	const order = (id: number) => { const i = saved.bench.indexOf(id); return i < 0 ? 99 : i; };
	const bench = [...p.bench].sort((x, y) => (pos(x) === 'G' ? -1 : pos(y) === 'G' ? 1 : order(x) - order(y)));
	p = { ...p, bench };
	if (p.xi.includes(saved.captain)) p = { ...p, captain: saved.captain, vice: p.vice === saved.captain ? plan.captain : p.vice };
	if (p.xi.includes(saved.vice) && saved.vice !== p.captain) p = { ...p, vice: saved.vice };
	if (p.vice === p.captain) p = { ...p, vice: [...p.xi].filter((id) => id !== p.captain).sort((x, y) => xp(y) - xp(x))[0] };
	const same = p.xi.join() === plan.xi.join() && p.bench.join() === plan.bench.join() && p.captain === plan.captain && p.vice === plan.vice;
	return !same && legal(p) ? p : null;
}
