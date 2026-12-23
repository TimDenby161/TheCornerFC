// Beat the Model (T-095): what the game page needs to decide about each match of a round
// (site/client/src/BeatTheModelPage.tsx). The database holds the rules
// (db/migrations/20261123_beat_the_model.sql); this only draws them.
import { decodeEntities } from './players.ts';

export type BtmMatch = {
	id: number; kickoff: string; home: number; away: number; status: string | null;
	hg: number | null; ag: number | null;
	pick: [number, number] | null; points: number | null;
	model: string | null; model_points: number | null;
};
export type BtmRound = {
	ok: boolean; error?: string; season?: number; round?: number | null; comp?: number; name?: string | null;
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
	pick: XiPlayer[] | null; formation?: string | null; model: XiPlayer[] | null; started: number[] | null;
	mine: number | null; model_points: number | null;
};
export type XiMatch = {
	id: number; kickoff: string; close: string; home: number; away: number; status: string | null;
	sides?: Record<string, XiSide>;
};
export type XiRound = {
	ok: boolean; error?: string; season?: number; round?: number | null; comp?: number; name?: string | null;
	matches?: XiMatch[]; teams?: Record<string, string>;
};
// [id, name, group: G, D, M or F]
export type SquadPlayer = [number, string, 'G' | 'D' | 'M' | 'F'];
// [position, name, beaten the model by, correct starters, the model's, XIs, is it me]
export type XiRow = [number, string, number, number, number, number, boolean];
export type XiTable = { ok: boolean; error?: string; season?: number; round?: number | null; players?: number; top?: XiRow[]; me?: XiRow | null };

export const GROUPS: Record<SquadPlayer[2], string> = { G: 'Goalkeepers', D: 'Defenders', M: 'Midfielders', F: 'Forwards' };

// Players' names as the database keeps them, some HTML-encoded by API-Football ("O&apos;Shea"):
// decoded before they are shown, as everywhere else on the site
export const squadNames = (ps: SquadPlayer[]): SquadPlayer[] => ps.map(([id, nm, g]) => [id, decodeEntities(nm), g]);
export const xiNames = (xi: XiPlayer[] | null): XiPlayer[] | null => xi && xi.map(([id, nm]) => [id, decodeEntities(nm)]);
export function xiRoundNames(r: XiRound): XiRound {
	if (!r.ok || !r.matches) return r;
	return { ...r, matches: r.matches.map((m) => ({ ...m, sides: m.sides && Object.fromEntries(Object.entries(m.sides)
		.map(([t, s]) => [t, { ...s, pick: xiNames(s.pick), model: xiNames(s.model) }])) })) };
}

// The round with a team's XI just saved put into it, its other team and every other match as they were
export function withXi(r: XiRound, match: number, team: number, pick: XiPlayer[], formation: string | null): XiRound {
	return { ...r, matches: (r.matches || []).map((m) => m.id !== match ? m : { ...m, sides: { ...(m.sides || {}),
		[team]: { ...(m.sides?.[team] || { model: null, started: null, mine: null, model_points: null }), pick, formation } } }) };
}
// How many of a match's two teams the player has picked an XI for
export const xisPicked = (m: XiMatch | undefined): number =>
	m ? [m.home, m.away].filter((t) => m.sides?.[t]?.pick?.length).length : 0;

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
//  score picks, the model's exact, the model's results, teams, is it me, leagues played]
export type BoardRow = [number, string, number, number, number, number, number, number, number, number, number, number, boolean, number?];
export type Board = {
	ok: boolean; error?: string; season?: number; round?: number | null; players?: number;
	top?: BoardRow[]; me?: BoardRow | null;
	// [starters right, XIs, exact, right results, matches, teams, rating (once the database gives it), leagues]
	model?: [number, number, number, number, number, number, number?, number?] | null;
	// [name, line, rating, starters right, XIs, the model's starters, exact, results, matches,
	//  the model's exact, the model's results, teams, leagues]: rated as players are, never numbered
	bots?: BotRow[];
};
export type BotRow = [string, string, number, number, number, number, number, number, number, number, number, number, number?];

// Everyone on the board in one ranked list: players, bots and The Model (once it has a rating), by
// rating, each numbered 1, 2, 3 ... (a shared number on a tie: 1, 2, 2, 4). On a tie a player is
// listed before a bot, a bot before The Model.
export type Ranked =
	| { kind: 'player'; rank: number; row: BoardRow }
	| { kind: 'bot'; rank: number; row: BotRow }
	| { kind: 'model'; rank: number; row: NonNullable<Board['model']> };
export function boardRanks(top: BoardRow[], bots: BotRow[], model?: Board['model']): Ranked[] {
	const order = { player: 0, bot: 1, model: 2 } as const;
	const all: (Omit<Ranked, 'rank'> & { rating: number })[] = [
		...top.map((row) => ({ kind: 'player' as const, row, rating: row[2] })),
		...bots.map((row) => ({ kind: 'bot' as const, row, rating: row[2] })),
		...(model && model[6] != null ? [{ kind: 'model' as const, row: model, rating: model[6] }] : []),
	] as (Omit<Ranked, 'rank'> & { rating: number })[];
	all.sort((a, b) => b.rating - a.rating || order[a.kind] - order[b.kind]);
	return all.map((x) => ({ ...x, rank: 1 + all.filter((y) => y.rating > x.rating).length })) as Ranked[];
}

// "27/33 · 82%", or "–" when there is nothing to count
export function frac(n: number, d: number): string {
	return d > 0 ? `${n}/${d} · ${Math.round((100 * n) / d)}%` : `${n}/${d}`;
}

// The variety bonus a player has earned (as btm_rating): +1% a team picked an XI for after the
// first, up to +10%, and +2% a league played after the first, up to +6% (T-136)
export const varietyBonus = (teams: number, leagues = 1) =>
	Math.min(10, Math.max(0, teams - 1)) + Math.min(6, 2 * Math.max(0, leagues - 1));

// ---- The leagues in the game (T-136) ----
// Each with its own rounds; one leaderboard over them all. Kept in the address as ?c=40 (none for
// the Premier League)
export const COMPS: [number, string, number][] = [
	[39, 'Premier League', 38], [40, 'Championship', 46], [41, 'League One', 46], [42, 'League Two', 46],
];
export const compName = (c: number) => COMPS.find((x) => x[0] === c)?.[1] ?? 'Premier League';
export const compRounds = (c: number) => COMPS.find((x) => x[0] === c)?.[2] ?? 38;
export const compOf = (v: string | null): number => {
	const n = Number(v);
	return COMPS.some((x) => x[0] === n) ? n : 39;
};

// ---- Trying it before signing up (T-120) ----
// A signed-out visitor sees the round's fixtures (/btm/preview) and types scores; they are kept in
// the browser only ({fixture id: [home, away]}) until the visitor has an account, when the page
// offers to save them as picks (each one final once saved, as usual).
export type BtmPreview = {
	ok: boolean; error?: string; round?: number | null;
	// chances: the model's win chances as whole percentages [home, draw, away], as the Matches page
	// shows them (never its most likely score, which a player sees only once their pick is saved)
	matches?: { id: number; kickoff: string; home: number; away: number; status: string | null; chances?: [number, number, number] | null }[];
	teams?: Record<string, string>;
};
export type Draft = Record<string, [number, number]>;
export const DRAFT_KEY = 'btm-draft';
// Set when a signed-out visitor presses "Save my picks": once they're signed in, the scores they
// typed are saved as picks straight away instead of waiting for a second press
export const AUTOSAVE_KEY = 'btm-autosave';

// The model's side of a match to try: who it favours and by how much, or a draw as its likeliest
export function favourite(chances: [number, number, number] | null | undefined): { side: 'home' | 'draw' | 'away'; pct: number } | null {
	if (!chances || chances.length !== 3) return null;
	const [h, d, a] = chances;
	if (h >= a && h >= d) return { side: 'home', pct: h };
	if (a > h && a >= d) return { side: 'away', pct: a };
	return { side: 'draw', pct: d };
}

// What the browser kept, read back: anything that isn't a fixture id with two scores of 0 to 20 is
// dropped, so a damaged or old value never reaches the server
export function draftOf(text: string | null): Draft {
	let raw: unknown;
	try { raw = JSON.parse(text || '{}'); } catch { return {}; }
	if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
	const out: Draft = {};
	for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
		if (!/^\d{1,10}$/.test(k) || !Array.isArray(v) || v.length !== 2) continue;
		const [h, a] = v;
		if (Number.isInteger(h) && Number.isInteger(a) && h >= 0 && h <= 20 && a >= 0 && a <= 20) out[k] = [h, a];
	}
	return out;
}

// The kept scores that can still become picks in this round: the match is in it, not kicked off,
// and not already picked
export function draftToSave(draft: Draft, ms: BtmMatch[], now: number): { m: BtmMatch; pick: [number, number] }[] {
	return ms.filter((m) => draft[String(m.id)] && matchState(m, now) === 'open').map((m) => ({ m, pick: draft[String(m.id)] }));
}

// ---- Private leagues (T-121) ----
// [id, name, invite code, members, made by me]
export type LeagueRef = [number, string, string, number, boolean];
// as a BoardRow, but the position and rating are null for a member with no picks yet
export type LeagueRow = [number | null, string, number | null, number, number, number, number, number, number, number, number, number, boolean, number?];
export type LeagueTable = {
	ok: boolean; error?: string; season?: number; round?: number | null; league?: number; name?: string; code?: string;
	mine?: boolean; members?: number; top?: LeagueRow[];
};
export const JOIN_KEY = 'btm-join';

// An invite code as the site takes it: 10 capital letters and numbers, or null
export function inviteCode(text: string | null | undefined): string | null {
	const t = (text || '').trim().toUpperCase();
	return /^[A-Z0-9]{10}$/.test(t) ? t : null;
}
export const inviteUrl = (origin: string, code: string) => `${origin}/beat-the-model?join=${encodeURIComponent(code)}`;
export const leagueNameOk = (name: string) => /^[A-Za-z0-9][A-Za-z0-9 .'&!?_-]{1,28}[A-Za-z0-9.'!?_-]$/.test(name.trim());

// The message a player shares: an invite to a league, or their picks for the round as a challenge
export function inviteText(league: string): string {
	return `Join my league "${league}" on Beat the Model: predict the scores and see who beats the model.`;
}
// A challenge link carries the sender's own code (T-124): a friend who opens it and saves a pick
// becomes their rival. Kept in this browser until then, so it survives signing up.
export const VS_KEY = 'btm-vs';
export const challengeUrl = (origin: string, code: string | null) =>
	code ? `${origin}/beat-the-model?vs=${encodeURIComponent(code)}` : `${origin}/beat-the-model`;
export function challengeText(round: number | null, picks: { home: string; away: string; pick: [number, number] }[]): string {
	const lines = picks.slice(0, 10).map((p) => `${p.home} ${p.pick[0]}-${p.pick[1]} ${p.away}`);
	return [`My ${round ? `Round ${round} ` : ''}picks on Beat the Model:`, ...lines, 'Can you beat me and the model?'].join('\n');
}

// ---- The round card (T-130): the player's round against the model, to share ----
// On the matches the player picked only, as the results email counts it: marked = picked and scored
export type ShareScore = { you: number; model: number; marked: number; picked: number; done: boolean };
export function shareScore(ms: BtmMatch[]): ShareScore {
	let you = 0, model = 0, marked = 0, picked = 0;
	for (const m of ms) {
		if (!m.pick) continue;
		picked++;
		if (m.points == null) continue;
		marked++;
		you += m.points;
		model += m.model_points ?? 0;
	}
	return { you, model, marked, picked, done: picked > 0 && marked === picked };
}
const pts = (n: number) => `${n} ${n === 1 ? 'point' : 'points'}`;
export function shareVerdict(s: { you: number; model: number; done?: boolean }): string {
	const d = s.you - s.model;
	if (s.done === false) return d > 0 ? `I'm beating the model by ${pts(d)}` : d < 0 ? `The model leads me by ${pts(-d)}` : "I'm level with the model";
	return d > 0 ? `I beat the model by ${pts(d)}` : d < 0 ? `The model beat me by ${pts(-d)}` : 'I drew with the model';
}
export function shareText(round: number | null, s: ShareScore): string {
	const r = round ? `Round ${round}` : 'This round';
	const sofar = s.done ? '' : ` after ${s.marked} of my ${s.picked} picks`;
	return `${r} on Beat the Model: me ${s.you}, the model ${s.model}${sofar}. Can you beat us both?`;
}
export const xPostUrl = (text: string, url: string) =>
	`https://x.com/intent/tweet?text=${encodeURIComponent(text)}&url=${encodeURIComponent(url)}`;

// ---- The reminder after a pick (T-123) ----
// The round email's answer, as /email/prefs gives it
export type EmailPrefs = { asked?: boolean; weekly?: boolean };
export const REMIND_KEY = 'btm-remind-round';

// Whether to offer the round email to a player who has just saved a pick: not already getting it,
// past the first-time question (which shows on its own until answered), and not turned down this
// round (the round of the last "Not now", kept in this browser)
export function remindAsk(prefs: EmailPrefs | null, picked: boolean, round: number | null, declined: string | null): boolean {
	if (!prefs || !picked || round === null) return false;
	if (prefs.weekly || prefs.asked === false) return false;
	return declined !== String(round);
}

// The moments the round email is offered (T-129): a pick just saved (Scores or Line-ups), a league
// just joined or made (Leagues), or the table, where the results email sends a player after a round.
// One "Not now" covers them all for the round, so a player is asked at most once a round.
export type RemindMoment = 'pick' | 'league' | 'table';
export function remindMoment(game: string, picked: boolean, leagueJoined: boolean): RemindMoment | null {
	if ((game === 'scores' || game === 'xi') && picked) return 'pick';
	if (game === 'leagues' && leagueJoined) return 'league';
	if (game === 'table') return 'table';
	return null;
}
export const REMIND_TEXT: Record<RemindMoment, (round: number | null) => [string, string]> = {
	pick: (n) => ['Picks saved. Want a reminder next round?',
		`${n ? `We'll email you before round ${n + 1}` : "We'll email you before the next round"} with how you did in this one against the model. One email a round, unsubscribe in one click.`],
	league: () => ['Your league in your inbox?',
		"We'll email you before each round with who won the last one in your leagues and where you stand. One email a round, unsubscribe in one click."],
	table: () => ['Want this before each round?',
		"We'll email you before each round with your score against the model, your place and your leagues. One email a round, unsubscribe in one click."],
};

// ---- The table if your picks come true ----
// The league table now (/btm/standings: [team, played, won, drawn, lost, for, against, points]),
// with each of the player's picks in the round shown added as if it were the result. Finished
// matches are already in the table; postponed ones are left out.
export type StandRow = [number, number, number, number, number, number, number, number];
export type PickedRow = { team: number; played: number; won: number; drawn: number; lost: number; gf: number; ga: number; pts: number; rank: number; was: number; added: boolean };
export function tableIfPicks(rows: StandRow[], ms: BtmMatch[]): { rows: PickedRow[]; used: number } {
	const by = new Map<number, PickedRow>();
	rows.forEach(([team, played, won, drawn, lost, gf, ga, pts], i) =>
		by.set(team, { team, played, won, drawn, lost, gf, ga, pts, rank: 0, was: i + 1, added: false }));
	let used = 0;
	for (const m of ms) {
		if (!m.pick || (m.status && (FINISHED.has(m.status) || OFF.has(m.status)))) continue;
		const h = by.get(m.home), a = by.get(m.away);
		if (!h || !a) continue;
		const [hg, ag] = m.pick;
		used++;
		for (const [t, f, g] of [[h, hg, ag], [a, ag, hg]] as [PickedRow, number, number][]) {
			t.played++; t.gf += f; t.ga += g; t.added = true;
			if (f > g) { t.won++; t.pts += 3; } else if (f === g) { t.drawn++; t.pts += 1; } else t.lost++;
		}
	}
	// points, then goal difference, then goals scored; the table's own order after that
	const out = [...by.values()].sort((x, y) => y.pts - x.pts || (y.gf - y.ga) - (x.gf - x.ga) || y.gf - x.gf || x.was - y.was);
	out.forEach((r, i) => { r.rank = i + 1; });
	return { rows: out, used };
}
