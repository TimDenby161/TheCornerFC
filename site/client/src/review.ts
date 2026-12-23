import type { RecordRow, RecordWeek, TeamDoc } from '../../../web/src/lib/fantasy.ts';
import type { PlanWeek, Prep, Move, Pos } from '../../../web/src/lib/fplPlanner.js';

type Pick = { id: number; pos: Pos; xp: number; pen: number };
export type Advice = { gw: number; at: string; moves: Move[]; hits: number; xi: Pick[]; bench: Pick[]; sold: Pick[] };
const key = (team: TeamDoc) => 'mt-review-v1:' + team.entry + ':' + team.season;

export function historyFor(team: TeamDoc): Advice[] {
	try {
		const data = JSON.parse(localStorage.getItem(key(team)) ?? '[]');
		return Array.isArray(data) ? data.filter(a => a && [a.xi, a.bench, a.sold, a.moves].every(Array.isArray)) : [];
	} catch { return []; }
}

// Save the recommendation, never the subsequent lock or a manually changed transfer budget.
export function rememberPlan(team: TeamDoc, prep: Prep, week: PlanWeek) {
	if (week.gw !== team.next_event || !(Date.now() < Date.parse(team.next_deadline))) return false;
	const pick = (id: number): Pick => {
		const p = prep.ctx.players.get(id)!;
		return { id, pos: p.pos, xp: p.xp[0], pen: p.penalty[0] };
	};
	const past = historyFor(team);
	if (team.made.length && past.some(a => a.gw === week.gw)) return true;
	const advice: Advice = { gw: week.gw, at: new Date().toISOString(), moves: week.moves, hits: week.hits,
		xi: week.lineup.xi.map(pick), bench: week.lineup.bench.map(pick), sold: week.moves.map(m => pick(m.out)) };
	try {
		localStorage.setItem(key(team), JSON.stringify([...past.filter(a => a.gw !== week.gw), advice].slice(-12)));
		return true;
	} catch { return false; }
}

export function scores(weeks: RecordWeek[]) {
	return new Map(weeks.filter(w => w.final).map(w => [w.gw, new Map(w.rows.map(r => [r[0], r[5]]))]));
}
type Results = ReturnType<typeof scores>;

// A missing player or a skipped week makes the comparison incomplete. Zero is a valid result.
export function difference(results: Results, gw: number, move: Move, span: number) {
	let total = 0;
	for (let k = gw; k < gw + span; k++) {
		const sold = results.get(k)?.get(move.out), bought = results.get(k)?.get(move.in);
		if (sold == null || bought == null) return null;
		total += bought - sold;
	}
	return total;
}

export function learning(history: Advice[], results: Results) {
	let losses = 0, weeks = 0, net = 0, moves = 0;
	for (const a of history) {
		if (!a.moves.length) continue;
		const gains = a.moves.map(m => difference(results, a.gw, m, 3));
		if (gains.some(g => g == null)) continue;
		const change = gains.reduce<number>((sum, g) => sum + g!, -a.hits);
		weeks++;
		if (change < 0) losses++;
		net += change;
		moves += gains.length;
	}
	// Require repeated losses and shrink the observed cost towards zero. A planning
	// preference only, never a change to a player's forecast or the displayed hits.
	const caution = weeks >= 3 && losses > weeks / 2 ? Math.min(1.5, Math.max(0, -net / (moves + 6))) : 0;
	return { weeks, net, caution };
}

// Compare one legal swap at a time, leaving captaincy and automatic subs out.
export function benchAlternative(a: Advice, sub: Pick, results: Results) {
	const min = { G: 1, D: 3, M: 2, F: 1 };
	const legal = a.xi.filter(p => p.pos === sub.pos || (sub.pos !== 'G' && p.pos !== 'G'
		&& a.xi.filter(s => s.pos === p.pos).length > min[p.pos]));
	const points = results.get(a.gw);
	const played = legal.filter(p => points?.get(p.id) != null);
	const starter = played.sort((p, q) => points!.get(p.id)! - points!.get(q.id)!)[0];
	if (!starter || points?.get(sub.id) == null) return;
	return { starter, gain: points.get(sub.id)! - points.get(starter.id)! };
}

// Whoever played an hour: a fair pool, as players who never came on are mostly easy noughts.
const HOUR = 60;
const playedHour = (r: RecordRow) => r[5] != null && (r[6] ?? 0) >= HOUR;

// One final gameweek's average miss over players who played an hour, beside giving each of them the
// same score: that week's average, known only afterwards, so a slightly generous yardstick.
export function hourMiss(week: RecordWeek) {
	const rows = week.final ? week.rows.filter(playedHour) : [];
	const n = rows.length;
	if (!n) return null;
	const average = rows.reduce((s, r) => s + r[5]!, 0) / n;
	const miss = (guess: (r: RecordRow) => number) => rows.reduce((s, r) => s + Math.abs(r[5]! - guess(r)), 0) / n;
	return { n, model: miss(r => r[3]), same: miss(() => average) };
}

// Compare identical player-weeks only, for players who played an hour. A retrospective yardstick
// using corrected final scores.
export function benchmark(weeks: RecordWeek[]) {
	const points = scores(weeks);
	let n = 0, model = 0, repeat = 0;
	for (const w of weeks) {
		const previous = points.get(w.gw - 1);
		if (!w.final || !previous) continue;
		for (const r of w.rows.filter(playedHour)) {
			const last = previous.get(r[0]);
			if (last == null) continue;
			n++;
			model += Math.abs(r[5]! - r[3]);
			repeat += Math.abs(r[5]! - last);
		}
	}
	return n ? { n, model: model / n, repeat: repeat / n } : null;
}
