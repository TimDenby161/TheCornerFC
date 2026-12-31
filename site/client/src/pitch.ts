import type { Plan, Player } from './plan.ts';
import { happens } from './windows.ts';

export type Member = {
	estimate?: string; locked?: boolean; order?: number; cover?: string[]; starts?: number; games?: number;
	id: number; name: string; short?: string; position?: string; age?: number; born?: [number, number] | null; flag?: string | null; ability?: number | null;
	minutes?: number | null; goals?: number | null; assists?: number | null;
	deal?: { expiry?: string; ends?: string; wage?: number }; loan?: string; term?: string;
	future?: (number | null)[]; target?: boolean; retained?: 'Renew' | 'Buy'; from?: string;
	renewed?: boolean;   // a new deal in the plan
	skills?: Record<string, number> | null;   // 0 to 100, for subscribers
	lent?: boolean;      // the plan sends him out on loan this season
};
export type Group = { name: string; members: Member[] };

export const roles: Record<string, string[]> = {
	Goalkeepers: ['GK'], Defenders: ['LB', 'LWB', 'CB', 'RB', 'RWB'],
	Midfielders: ['LM', 'DM', 'CM', 'AM', 'RM'], Forwards: ['LW', 'ST', 'RW']
};
// Who comes and who goes between two steps. A player whose deal we don't know isn't called gone.
type Squad = ReturnType<typeof pitch>;
export function traffic(before: Squad, after: Squad) {
	const men = (s: Squad) => Object.values(s.lines).flat();
	const had = new Set([...men(before), ...before.unknown].map(p => p.id)), has = new Set([...men(after), ...after.unknown].map(p => p.id));
	const left = [...after.selling.map(player => ({ player, why: 'sold' as const })), ...after.away.map(player => ({ player, why: 'lent' as const })), ...after.gone.map(player => ({ player, why: 'ended' as const }))];
	return { arrivals: men(after).filter(p => !had.has(p.id)), exits: left.filter(({ player }) => had.has(player.id) && !has.has(player.id)) };
}

export const seasonLabel = (year: number) => year + '/' + String(year + 1).slice(-2);

function dateLabel(value?: string) {
	if (!value) return;
	return new Date(value.slice(0, 7) + '-01T00:00:00').toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });
}

export type Departure = { player: Member; loan: boolean; end?: string; planned?: string };

export function retain(plan: Plan, departure: Departure, year: number, finalEnd: number): Plan {
	const id = departure.player.id;
	return { ...plan, [id]: { ...plan[id], start: year, move: departure.loan ? 'Buy' : 'Renew', expiry: finalEnd + '-06' } };
}

// A move called off (kept after all, or not lent out): a new deal in the plan stays
export function stay(plan: Plan, id: number): Plan {
	const { move, start, ...rest } = plan[id] ?? {};
	return { ...plan, [id]: { ...rest, start, move: rest.expiry ? 'Renew' : 'Keep' } };
}

export function undoDeal(plan: Plan, id: number): Plan {
	const next = { ...plan };
	const { start, move, expiry, ...rest } = plan[id];
	if (Object.values(rest).some(value => value != null)) next[id] = rest;
	else delete next[id];
	return next;
}

// The squad once the window at `at` has closed (windows.ts: 2027 is that summer, 2026.5 the January
// before it), or today's, with no move made yet. `first` is the next window a move can happen in.
export function pitch(groups: Group[], plan: Plan, current: number, at: number, years: number[], profiles: Player[], { first = current, today = false } = {}) {
	const year = Math.floor(at), january = at > year;
	const later = at > current;
	// deals that end before this month are over; those that end from `since` end at this step
	const cutoff = january ? year + 1 + '-01' : year + '-07', since = january ? year + '-07' : year + '-01';
	const lines: Record<string, Member[]> = {};
	const unknown: Member[] = [];
	const departures: Departure[] = [];
	const selling: Member[] = [];
	const away: Member[] = [];
	// whose contract or loan has ended by this season, with no new deal planned
	const gone: Member[] = [];
	const index = years.indexOf(year);
	const existing = groups.flatMap(g => g.members);
	const ids = new Set(existing.map(p => p.id));
	const offset = year - current;

	function place(member: Member, out = false) {
		const p = { ...member };
		const change = plan[p.id];
		const active = (change?.start ?? current) <= at;
		const moving = !today && !!change && happens(change, current, first) <= at;
		const leaving = change?.move === 'Sell' || change?.move === 'Release';
		// A planned position replaces the listed one in every season. The listed role stays as cover.
		if (change?.position && !p.target && change.position !== p.position && change.position !== 'Other') {
			const listed = p.position;
			p.position = change.position;
			p.cover = [...new Set([...(p.cover ?? []), ...(listed ? [listed] : [])])].filter(r => r !== p.position);
		}
		if (offset) {
			if (p.age != null) p.age += offset;
			delete p.starts;
			delete p.minutes; delete p.goals; delete p.assists;
			const projected = p.future?.[index];
			if (projected != null) {
				p.ability = projected;
				delete p.estimate;
			} else if (p.ability != null) {
				p.estimate = 'No projection available. Current ability carried forward';
			}
		}
		// (a player borrowed for the season stays to its end, whatever his deal with his own club)
		const borrowed = !!p.loan && !out && !offset;
		if (later && !p.target && !borrowed) {
			const loan = !!p.loan && !out;
			const end = p.deal?.expiry?.slice(0, 7);
			// (a new deal counts from the day the old one ends, whatever is planned for him after it)
			const planned = loan ? (active && change?.move === 'Buy' ? change.expiry : undefined)
				: active || (end && end < cutoff) ? change?.expiry : undefined;
			const due = loan ? offset === 1 && !january : end && end >= since && end < cutoff;
			// A contract already extended (or a loan made permanent) is no longer expiring.
			if (due && !planned && !leaving)
				departures.push({ player: { ...p }, loan, end: loan ? undefined : dateLabel(end), planned: dateLabel(planned) });
			if (loan && !planned) { gone.push(p); return; }
			if (planned && !(leaving && moving) && (loan || (end && end < cutoff))) p.retained = loan ? 'Buy' : 'Renew';
			if (offset && (loan || out)) { delete p.loan; delete p.term; }
			// Signed permanently: the wage he had, until one is entered.
			if (loan) p.deal = { wage: change.wage ?? p.deal?.wage };
		}
		const over = () => later && !borrowed && !!p.deal?.expiry && p.deal.expiry.slice(0, 7) < cutoff;
		if (!p.loan && change?.expiry && (active || over())) {
			p.deal = { ...p.deal, expiry: change.expiry, ends: dateLabel(change.expiry) };
			if (!(leaving && moving) && !p.target) p.renewed = true;
		}
		if (!p.loan && active && change?.noWage) p.deal = { ...p.deal, wage: undefined };
		else if (!p.loan && active && change?.wage != null) p.deal = { ...p.deal, wage: change.wage };
		if (over()) { if (!(leaving && moving)) gone.push(p); return; }
		if (!p.loan && moving && leaving) { selling.push(p); return; }
		// (out on loan to the end of the season it is planned in, then back)
		if (!p.loan && moving && change?.move === 'Loan out' && Math.floor(happens(change, current, first)) === year) { away.push({ ...p, lent: true }); return; }
		if (offset && !p.target && !p.deal?.expiry) { unknown.push(p); return; }
		if (out && !offset) { away.push(p); return; }
		const line = Object.keys(roles).find(key => roles[key].includes(p.position ?? '')) ?? 'Other positions';
		(lines[line] ??= []).push(p);
	}

	for (const group of groups)
		for (const p of group.members) place(p, group.name === 'Out on loan');
	for (const change of Object.values(plan)) {
		const added = change.added;
		if (!added || ids.has(added.id) || today || happens(change, current, first) > at || change.move === 'Release') continue;
		const profile = profiles.find(p => p.id === added.id);
		place({ id: added.id, name: added.name, age: added.age, born: profile?.born, flag: profile?.flag, position: change.position ?? added.position ?? undefined,
			ability: profile?.rating, estimate: profile?.estimate, order: profile?.order, locked: profile?.locked,
			cover: profile?.cover, skills: profile?.skills, future: profile?.future ?? undefined, target: true, from: added.from,
			deal: { wage: change.wage ?? profile?.contract?.wage ?? undefined } });
	}
	for (const list of [...Object.values(lines), selling, away, unknown, gone]) rankPlayers(list);
	return { lines, away, selling, unknown, departures, gone };
}

// The public export keeps the subscriber's order even when some numbers are hidden.
export function rankPlayers(list: Member[]) {
	const hidden = list.some(p => p.locked);
	return list.sort((a, b) => (hidden ? (a.order ?? Infinity) - (b.order ?? Infinity) : 0)
		|| (b.ability ?? -1) - (a.ability ?? -1) || a.name.localeCompare(b.name));
}

export function byRole(lines: Record<string, Member[]>, cover: boolean) {
	const result: Record<string, Member[]> = {};
	for (const p of Object.values(lines).flat()) {
		const primary = p.position && Object.values(roles).flat().includes(p.position) ? p.position : 'Other';
		for (const role of new Set([primary, ...(cover ? p.cover ?? [] : [])]))
			(result[role] ??= []).push(p);
	}
	for (const list of Object.values(result)) rankPlayers(list);
	return result;
}
