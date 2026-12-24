// The three fantasy pages (FPL, My FPL team, EFL Fantasy), shown to the site owner only: FPL's and
// Fantasy EFL's terms don't allow their data to be republished or used commercially, so it is
// never in a page the server writes. The browser asks for it (/fantasy/data), the database
// answers only the owner, and everything here is worked out from that answer in the browser.
import { decodeEntities } from './players.ts';

export const FPL_ENTRY = 3996593; // the owner's FPL entry
export const FPL_POS: Record<string, string> = { G: 'GK', D: 'DEF', M: 'MID', F: 'FWD' };
export const FPL_STATUS: Record<string, string> = { i: 'Injured', s: 'Suspended', u: 'Unavailable', n: 'Not in squad' };
export const FPL_SHOWN = 30, EFL_SHOWN = 30;
// Where a player's points come from (part_fields in the predictions)
export const FPL_PARTS: Record<string, string> = {
	appearance: 'Minutes', goal: 'Goals', penalty: 'Penalties', assist: 'Assists', fpl_assist: 'FPL assists',
	clean_sheet: 'Clean sheet', goals_conceded: 'Goals conceded', save: 'Saves', penalty_save: 'Penalty saves', card: 'Cards', bonus: 'Bonus',
	dc: 'Defensive contributions'
};
export const EFL_PARTS: Record<string, string> = {
	appearance: 'Minutes', goal: 'Goals', hat_trick: 'Hat-trick', assist: 'Assists', penalty_miss: 'Penalty misses',
	clean_sheet: 'Clean sheet', goals_conceded: 'Goals conceded', save: 'Saves', penalty_save: 'Penalty saves', card: 'Cards',
	tackle: 'Tackles', block: 'Blocks', clearance: 'Clearances', interception: 'Interceptions', key_pass: 'Key passes',
	shot_on_target: 'Shots on target'
};
export const EFL_CLUB_PARTS: Record<string, string> = { win: 'Win', draw: 'Draw', away_win: 'Away win', clean_sheet: 'Clean sheet', goals_2: '2+ goals', goals_4: '4+ goals' };
export const EFL_LEAGUE_SHORT: Record<number, string> = { 40: 'Champ', 41: 'L1', 42: 'L2' };
export const EFL_FORMATIONS = [[2, 2, 2], [2, 3, 1], [3, 2, 1]]; // DEF-MID-FWD behind one goalkeeper
export const CHIP_NAMES: Record<string, string> = { wildcard: 'Wildcard', freehit: 'Free Hit', bboost: 'Bench Boost', '3xc': 'Triple Captain' };
export const CHIP_GAIN: Record<string, string> = {
	wildcard: "over the plan's weeks, against the plan", freehit: 'that week, against the planned squad',
	bboost: 'from the bench', '3xc': 'from the extra captaincy'
};

// ---- what the database sends
export type Gameweek = { id: number; first_kickoff: string; started?: boolean; start?: string; end?: string };
// Players and their matches come as rows of values, named by `fields` and `cell_fields`
export type PredDoc = {
	source?: string; model: string; gameweeks: Gameweek[]; teams: Record<string, [string, string, number?]>;
	// each club's home kit: [shirt, number] colours, hex without # (the club circle beside each player)
	kits?: Record<string, [string, string | null]>;
	// FPL ownership %, by player (the Own column on Fantasy points)
	owned?: Record<string, number>;
	// matches a cup tie would likely push out of their gameweek (gw null: already out, not placed yet), and where
	// each would land, by chance. Their cells already carry the points by those chances (double_gameweeks.py)
	moves?: { home: number; away: number; gw: number | null; chance: number; to: [number, number][] }[];
	fields: string[]; cell_fields: string[]; part_fields?: string[]; players: unknown[][]; cells: unknown[][][];
	// EFL Fantasy only: the divisions' names, and each club's own points by match
	leagues?: Record<string, string>; clubs?: Record<string, unknown[][]>; club_fields?: string[]; club_part_fields?: string[];
};
export type Chip = { name: string; start: number; stop: number; played: number | null };
export type RecordRow = [id: number, name: string, position: string | null, xp: number, minutes: number | null, actual: number | null, played: number | null];
export type RecordWeek = { gw: number; captured: string; final: boolean; rows: RecordRow[] };
export type TeamDoc = {
	record?: { model: string; weeks: RecordWeek[] };
	entry: number; season: number | string; name: string; next_event: number; next_deadline: string; bank: number; free_transfers: number;
	overall_points?: number | null; overall_rank?: number | null; chips: Chip[];
	// % of FPL managers who own each player, by our player id (refreshed with the team, three times a day)
	owned?: Record<string, number>;
	made: { out_name: string; in_name: string }[];
	squad: { fpl: number; api: number | null; name: string; pos: string; team?: number | null; fpl_team?: number; price: number; sell: number; status?: string | null; chance?: number | null }[];
};
export type LockMove = { out: number; in: number; out_name?: string; in_name?: string; sell?: number; buy?: number };
export type Lock = { season?: number | string; event_id: number; transfers: LockMove[]; locked_at: string };
export type OwnerAnswer =
	| { ok: true; docs?: { fpl_predictions?: PredDoc | null; fpl_team?: TeamDoc | null; efl_predictions?: PredDoc | null }; locks?: Lock[]; marks?: [number, boolean, boolean][] }
	| { ok: false; error?: string };

// ---- one player, and one of his matches
export type Cell = {
	gw: number; opponent: number; home: boolean; xp: number; minutes: number; goals: number; assists: number; parts: number[];
	p_clean_sheet?: number; np_goals?: number; pen_goals?: number; pen_misses?: number; fpl_pen_assists?: number; fpl_other_assists?: number;
	chance?: number;   // only for a match that may be played in another gameweek: how likely it is played in this one
	[k: string]: unknown;
};
export type FantasyPlayer = {
	player: number; name: string; team: number; position: string; pos: string; fpl_position?: string | null; price?: number | null;
	fpl_status?: string | null; fpl_chance?: number | null; availability?: string | null; corrected?: boolean; league?: number; cells: Cell[];
	fpl_id?: number | null;   // FPL's own id, for My team (from the export of 2026-12-13 on)
};
const named = <T>(fields: string[], r: unknown[]) => Object.fromEntries(fields.map((k, j) => [k, r[j]])) as T;

export function predRows(d: PredDoc): FantasyPlayer[] {
	return d.players.map((r, i) => {
		const p = named<FantasyPlayer>(d.fields, r);
		p.name = decodeEntities(String(p.name ?? ''));
		p.pos = p.fpl_position || p.position;
		p.league = d.teams[p.team]?.[2];
		p.cells = (d.cells[i] || []).map((c) => named<Cell>(d.cell_fields, c));
		return p;
	});
}
export const teamOf = (d: PredDoc, id: number | string) => d.teams[id]?.[0] || `Club ${id}`;
export const codeOf = (d: PredDoc, id: number | string) => d.teams[id]?.[1] || teamOf(d, id).slice(0, 3).toUpperCase();
// Home games in capitals, away in lower case
export const oppCode = (d: PredDoc, c: { opponent: number; home: boolean }) => (c.home ? codeOf(d, c.opponent) : codeOf(d, c.opponent).toLowerCase());
export const versus = (d: PredDoc, cells: { opponent: number; home: boolean; chance?: number }[]) =>
	cells.length ? cells.map((c) => `v ${teamOf(d, c.opponent)} ${c.home ? 'H' : 'A'}${c.chance == null ? '' : ` (${Math.round(100 * c.chance)}%)`}`).join(' · ') : 'No match (blank)';

// ---- blank and double gameweeks: the clubs without a match, or with two, in each gameweek ahead, by
// chance (1: FPL's own list has it). Clubs under `least` are left out, and weeks with none left.
export type OddWeek = { gw: number; blanks: [number, number][]; doubles: [number, number][] };
export function oddWeeks(d: PredDoc, least = 0.1): OddWeek[] {
	const extra = new Map<string, number>(), off = new Map<string, number>(), sure = new Map<string, number>();
	const add = (m: Map<string, number>, gw: number, team: number, p: number) => m.set(`${gw}|${team}`, (m.get(`${gw}|${team}`) ?? 0) + p);
	for (const m of d.moves ?? []) for (const team of [m.home, m.away]) {
		if (m.gw != null) add(off, m.gw, team, m.chance);
		for (const [gw, p] of m.to) add(extra, gw, team, p);
	}
	const f = d.fields.indexOf('team'), [g, o, h, c] = ['gw', 'opponent', 'home', 'chance'].map((k) => d.cell_fields.indexOf(k));
	const seen = new Set<string>(), teams = new Set<number>();
	d.players.forEach((p, i) => { teams.add(p[f] as number); for (const x of d.cells[i] ?? []) {
		if (c >= 0 && x[c] != null) continue;                    // a likely match: counted above
		const gw = d.gameweeks[x[g] as number].id, k = `${gw}|${p[f]}|${x[o]}|${x[h]}`;
		if (!seen.has(k)) { seen.add(k); add(sure, gw, p[f] as number, 1); }
	} });
	const top = (list: [number, number][]) => list.filter((x) => x[1] >= least).sort((a, b) => b[1] - a[1] || a[0] - b[0]);
	return d.gameweeks.map(({ id }) => {
		const at = (m: Map<string, number>, t: number) => m.get(`${id}|${t}`) ?? 0, all = [...teams];
		return { gw: id,
			blanks: top(all.map((t) => [t, at(sure, t) ? 0 : at(off, t) || 1])),
			doubles: top(all.map((t) => [t, at(sure, t) > 1 ? 1 : at(sure, t) ? Math.min(1, at(extra, t)) : 0])) };
	}).filter((w) => w.blanks.length || w.doubles.length);
}

// ---- the club circle: the club's shirt colour, its code in the shirt number's colour, or white or
// black or white when that colour is missing or too like the shirt.
// The same rule as the site's other chips (KitsDoc.Readable): a near miss (3 to 4.5:1, white on bright red)
// keeps its colours, the darker one deepened until the initials read
const luminance = (hex: string) => {
	const c = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
	return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
const contrast = (a: string, b: string) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const shade = (hex: string, keep: number) => keep === 100 ? hex
	: [0, 2, 4].map((i) => Math.floor(parseInt(hex.slice(i, i + 2), 16) * keep / 100).toString(16).padStart(2, '0')).join('');
export function kitColours(kit: [string, string | null] | null | undefined): { shirt: string; text: string } | null {
	const hex = /^[0-9a-f]{6}$/i;
	if (!kit || !hex.test(kit[0])) return null;
	const shirt = kit[0].toLowerCase(), num = kit[1] && hex.test(kit[1]) ? kit[1].toLowerCase() : null;
	if (num && contrast(shirt, num) >= 3)
		for (let keep = 100; keep >= 70; keep -= 2) {
			const [s, t] = luminance(shirt) < luminance(num) ? [shade(shirt, keep), num] : [shirt, shade(num, keep)];
			if (contrast(s, t) >= 4.5) return { shirt: `#${s}`, text: `#${t}` };
		}
	const text = ['ffffff', '111111', '000000'].find((c) => contrast(shirt, c) >= 4.5) ?? '000000';
	return { shirt: `#${shirt}`, text: `#${text}` };
}

// ---- the price slider: every £0.1m (FPL's own step) from the cheapest player to the dearest
export function priceStops(rows: FantasyPlayer[]): number[] {
	const prices = rows.map((p) => p.price).filter((v): v is number => v != null);   // in tenths
	if (!prices.length) return [];
	const lo = Math.min(...prices), hi = Math.max(...prices);
	return Array.from({ length: hi - lo + 1 }, (_, i) => (lo + i) / 10);
}
export function priceLabel(stops: number[], a: number, b: number): string {
	const n = stops.length - 1, m = (v: number) => `£${v.toFixed(1)}m`;
	return a === 0 && b === n ? 'Any price' : a === 0 ? `Up to ${m(stops[b])}` : b === n ? `${m(stops[a])} and over` : `${m(stops[a])} to ${m(stops[b])}`;
}

// ---- the list
export type ListRow = { p: FantasyPlayer; cells: Cell[]; xp: number; minutes: number; goals: number; assists: number; price: number; value: number; owned: number };
export type SortKey = 'xp' | 'minutes' | 'goals' | 'assists' | 'value' | 'owned';
export type FplView = {
	pos: string; q: string; sort: SortKey; mode: string; gw: number;
	price: [number | null, number | null]; mine: boolean; target: boolean;
};
export type Marks = { get(id: number): [boolean, boolean] | undefined };
// the gameweeks a view covers: one (mode "gw"), or the next 2, 5, 10 or all to come. A player's matches name
// their gameweek by its place in the list.
export const fplSpan = (d: PredDoc, v: FplView) =>
	v.mode === 'gw' ? [v.gw] : d.gameweeks.slice(0, Math.min(+v.mode, d.gameweeks.length)).map((_, i) => i);
const summed = (p: FantasyPlayer, cells: Cell[], owned?: Record<string, number>): ListRow => {
	const sum = (k: 'xp' | 'minutes' | 'goals' | 'assists') => cells.reduce((a, c) => a + c[k], 0);
	const xp = sum('xp'), price = p.price == null ? null : p.price / 10;
	return { p, cells, xp, minutes: sum('minutes'), goals: sum('goals'), assists: sum('assists'), price: price ?? -1, value: price ? xp / price : -1, owned: owned?.[p.player] ?? -1 };
};
// owned: FPL ownership by player (the owner's team doc), for the Own column and its sort
export function fplList(d: PredDoc, rows: FantasyPlayer[], v: FplView, marks: Marks, owned?: Record<string, number>): ListRow[] {
	const span = fplSpan(d, v), q = v.q.trim().toLowerCase(), [lo, hi] = v.price;
	return rows.map((p) => summed(p, p.cells.filter((c) => span.includes(c.gw)), owned))
		.filter((r) => (v.pos === 'all' || r.p.pos === v.pos)
			&& ((lo == null && hi == null) || (r.price > 0 && (lo == null || r.price >= lo) && (hi == null || r.price <= hi)))
			// both boxes on: either
			&& ((!v.mine && !v.target) || (v.mine && !!marks.get(r.p.player)?.[0]) || (v.target && !!marks.get(r.p.player)?.[1]))
			&& (!q || r.p.name.toLowerCase().includes(q) || teamOf(d, r.p.team).toLowerCase().includes(q)))
		.sort((a, b) => b[v.sort] - a[v.sort] || b.xp - a.xp);
}
// My team: a visitor's squad (FPL's player ids, from /fantasy/squad) as marks on the table's rows.
// matched: how many of the squad are in the table; ready: whether the document carries FPL's ids
// yet (it does from the first export after 2026-12-13)
export const FPL_ENTRY_KEY = 'fpl-entry';
export function squadMarks(rows: FantasyPlayer[], fplIds: number[]): { marks: Marks; matched: number; ready: boolean } {
	const want = new Set(fplIds), ours = new Set(rows.filter((p) => p.fpl_id != null && want.has(p.fpl_id)).map((p) => p.player));
	return { marks: { get: (id) => (ours.has(id) ? [true, false] : undefined) }, matched: ours.size, ready: rows.some((p) => p.fpl_id != null) };
}
// The transfer planner's team for any visitor (/fantasy/team, FplTeam.cs) comes with FPL's player ids
// only: each is matched to our player by the fpl_id the points document carries, as the FPL job's
// team doc does for the owner. One we can't match keeps api null (the planner shows it, no prediction).
export function ourTeam(d: PredDoc, team: TeamDoc): TeamDoc {
	const f = Object.fromEntries(d.fields.map((k, i) => [k, i]));
	const byFpl = new Map<number, unknown[]>();
	if (f.fpl_id != null) for (const r of d.players) if (r[f.fpl_id] != null) byFpl.set(r[f.fpl_id] as number, r);
	return { ...team, squad: team.squad.map((s) => {
		const r = byFpl.get(s.fpl);
		return { ...s, api: r ? (r[f.player] as number) : null, team: r ? (r[f.team] as number) : null };
	}) };
}
// A team ID as typed: digits only, 1 to 99,999,999 (FplSquad.cs MaxEntry), else null
export const entryOf = (typed: string) => (/^\d{1,8}$/.test(typed.trim()) && +typed.trim() > 0 ? +typed.trim() : null);
// A doubt over him: FPL's status first, the club's injury list otherwise
export function statusTag(p: { fpl_status?: string | null; fpl_chance?: number | null; availability?: string | null }): { text: string; title: string } | null {
	if (p.fpl_status && p.fpl_status !== 'a')
		return { text: p.fpl_status === 'd' ? `${Math.round(Number(p.fpl_chance ?? 50)) || 0}%` : FPL_STATUS[p.fpl_status] || 'Doubtful', title: 'FPL status' };
	if (p.availability) return { text: p.availability === 'Missing Fixture' ? 'Out' : 'Doubtful', title: 'On the injury list' };
	return null;
}
// Where a row's points come from, summed over the matches shown: one line a part with its main
// figure (minutes, clean sheet chance, expected goals or assists) and its points
export type PartLine = { label: string; figure: string; value: number };
export function partLines(d: PredDoc, r: ListRow, labels: Record<string, string>, splitPens = true): PartLine[] {
	const one = r.cells.length === 1 ? r.cells[0] : null;
	const sum = (k: string) => r.cells.reduce((a, c) => a + (Number(c[k]) || 0), 0);
	// v1.5 splits goals into open play and penalties (scored · missed), and adds the assists only FPL gives
	const pens = splitPens && r.cells[0] ? 'pen_goals' in r.cells[0] : false;
	const stat: Record<string, string> = {
		appearance: String(r.minutes), goal: (pens ? sum('np_goals') : r.goals).toFixed(2), assist: r.assists.toFixed(2),
		penalty: pens ? `${sum('pen_goals').toFixed(2)} · ${sum('pen_misses').toFixed(2)} missed` : '',
		fpl_assist: pens ? (sum('fpl_pen_assists') + sum('fpl_other_assists')).toFixed(2) : '',
		clean_sheet: one ? `${Math.round((one.p_clean_sheet ?? 0) * 100)}%` : ''
	};
	const names = pens ? { ...labels, goal: 'Goals (open play)' } : labels;
	return (d.part_fields || []).map((k, j) => ({ label: names[k] || k, figure: stat[k] ?? '', value: r.cells.reduce((a, c) => a + (c.parts?.[j] || 0), 0) }))
		.filter((x) => Math.abs(x.value) >= 0.005);
}
// An ownership figure as the Own column shows it: whole numbers from 10%, a decimal below, – unknown
export const ownedLabel = (pct: number) => (pct < 0 ? '–' : pct >= 10 ? `${Math.round(pct)}%` : `${pct.toFixed(1)}%`);
export const signed = (v: number, places = 2) => `${v < 0 ? '−' : ''}${Math.abs(v).toFixed(places)}`;

// ---- EFL Fantasy
export type ClubCell = { gw: number; opponent: number; home: boolean; xp: number; p_win: number; p_clean_sheet: number; parts: number[] };
export type ClubRow = { team: number; league?: number; cells: ClubCell[] };
export const eflClubRows = (d: PredDoc): ClubRow[] =>
	Object.entries(d.clubs || {}).map(([team, cs]) => ({ team: +team, league: d.teams[team]?.[2], cells: cs.map((c) => named<ClubCell>(d.club_fields || [], c)) }));
// The page opens on the next gameweek to start: one already under way (a match has kicked off, at
// the export or since) is a step back on the pager
export const eflNext = (gws: Gameweek[], now: number) => Math.max(0, gws.findIndex((g) => !g.started && Date.parse(g.first_kickoff) > now));
// The best 7 + 2 for one gameweek: for each formation, players by expected points with at most two
// from a club; the captain's points count twice. Greedy, so close to the best rather than exact.
export type BestTeam = { xi: { p: FantasyPlayer; xp: number }[]; total: number; formation: string; clubs: { c: ClubRow; xp: number }[] };
export function eflBestTeam(rows: FantasyPlayer[], clubs: ClubRow[], gw: number): BestTeam | null {
	const pts = (cells: { gw: number; xp: number }[]) => cells.filter((c) => c.gw === gw).reduce((a, c) => a + c.xp, 0);
	const pool = rows.map((p) => ({ p, xp: pts(p.cells) })).filter((r) => r.xp > 0).sort((a, b) => b.xp - a.xp);
	let best: BestTeam | null = null;
	for (const [nd, nm, nf] of EFL_FORMATIONS) {
		const need: Record<string, number> = { G: 1, D: nd, M: nm, F: nf }, per: Record<number, number> = {}, xi: BestTeam['xi'] = [];
		for (const r of pool) {
			if (!need[r.p.position] || (per[r.p.team] || 0) >= 2) continue;
			need[r.p.position]--; per[r.p.team] = (per[r.p.team] || 0) + 1; xi.push(r);
			if (xi.length === 7) break;
		}
		if (xi.length < 7) continue;
		const total = xi.reduce((a, r) => a + r.xp, 0) + xi[0].xp;
		if (!best || total > best.total) best = { xi, total, formation: `1-${nd}-${nm}-${nf}`, clubs: [] };
	}
	if (best) best.clubs = clubs.map((c) => ({ c, xp: pts(c.cells) })).filter((r) => r.xp > 0).sort((a, b) => b.xp - a.xp).slice(0, 2);
	return best;
}
// club: 'all' or a team id, for the two lists (the suggested team keeps every club of the division)
export type EflView = { pos: string; league: string; club: string; q: string; sort: SortKey; mode: string; gw: number };
// the gameweeks a view covers, by their numbers (an EFL match names its gameweek by number)
export function eflSpan(d: PredDoc, v: EflView, next: number): number[] {
	const gws = d.gameweeks;
	return v.mode === 'gw' ? [gws[v.gw].id] : gws.slice(next, next + Math.min(+v.mode, gws.length - next)).map((g) => g.id);
}
const inLeague = (v: EflView, lg: number | undefined) => v.league === 'all' || String(lg) === v.league;
const inClub = (v: EflView, team: number) => v.club === 'all' || String(team) === v.club;
export function eflList(d: PredDoc, rows: FantasyPlayer[], v: EflView, span: number[]): ListRow[] {
	const q = v.q.trim().toLowerCase();
	return rows.filter((p) => inLeague(v, p.league) && inClub(v, p.team) && (v.pos === 'all' || p.position === v.pos)
			&& (!q || p.name.toLowerCase().includes(q) || teamOf(d, p.team).toLowerCase().includes(q)))
		.map((p) => summed(p, p.cells.filter((c) => span.includes(c.gw))))
		.sort((a, b) => b[v.sort] - a[v.sort] || b.xp - a.xp);
}
export function eflClubList(d: PredDoc, clubs: ClubRow[], v: EflView, span: number[]): { c: ClubRow; cells: ClubCell[]; xp: number }[] {
	const q = v.q.trim().toLowerCase();
	return clubs.filter((c) => inLeague(v, c.league) && inClub(v, c.team) && (!q || teamOf(d, c.team).toLowerCase().includes(q)))
		.map((c) => { const cells = c.cells.filter((x) => span.includes(x.gw)); return { c, cells, xp: cells.reduce((a, x) => a + x.xp, 0) }; })
		.filter((r) => r.cells.length).sort((a, b) => b.xp - a.xp);
}
export const eflSuggested = (rows: FantasyPlayer[], clubs: ClubRow[], v: EflView, gw: number) =>
	eflBestTeam(rows.filter((p) => inLeague(v, p.league)), clubs.filter((c) => inLeague(v, c.league)), gw);
