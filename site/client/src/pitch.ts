import type { Plan, Player } from './plan.ts';

export type Member = {
	estimate?: string; locked?: boolean; order?: number; cover?: string[]; starts?: number; games?: number;
	id: number; name: string; position?: string; age?: number; born?: [number, number] | null; flag?: string | null; ability?: number | null;
	minutes?: number | null; goals?: number | null; assists?: number | null;
	deal?: { expiry?: string; ends?: string; wage?: number }; loan?: string; term?: string;
	future?: (number | null)[]; target?: boolean; retained?: 'Renew' | 'Buy'; from?: string;
};
export type Group = { name: string; members: Member[] };

export const roles: Record<string, string[]> = {
	Goalkeepers: ['GK'], Defenders: ['LB', 'LWB', 'CB', 'RB', 'RWB'],
	Midfielders: ['LM', 'DM', 'CM', 'AM', 'RM'], Forwards: ['LW', 'ST', 'RW']
};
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

export function undoDeal(plan: Plan, id: number): Plan {
	const next = { ...plan };
	const { start, move, expiry, ...rest } = plan[id];
	if (Object.values(rest).some(value => value != null)) next[id] = rest;
	else delete next[id];
	return next;
}

// Season years refer to July starts.
export function pitch(groups: Group[], plan: Plan, current: number, year: number, years: number[], profiles: Player[]) {
	const lines: Record<string, Member[]> = {};
	const unknown: Member[] = [];
	const departures: Departure[] = [];
	const selling: Member[] = [];
	const away: Member[] = [];
	const index = years.indexOf(year);
	const existing = groups.flatMap(g => g.members);
	const ids = new Set(existing.map(p => p.id));
	const offset = year - current;

	function place(member: Member, out = false) {
		const p = { ...member };
		const change = plan[p.id];
		const active = (change?.start ?? current) <= year;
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
		if (offset && !p.target) {
			const loan = !!p.loan && !out;
			const end = p.deal?.expiry?.slice(0, 7);
			const planned = active && change?.move === (loan ? 'Buy' : 'Renew') ? change.expiry : undefined;
			const due = loan ? offset === 1 : end && end >= (year - 1) + '-07' && end < year + '-07';
			// A contract already extended (or a loan made permanent) is no longer expiring.
			if (due && !planned && change?.move !== 'Sell' && change?.move !== 'Release')
				departures.push({ player: { ...p }, loan, end: loan ? undefined : dateLabel(end), planned: dateLabel(planned) });
			if (loan && !planned) return;
			if (planned && (loan || (end && end < year + '-07'))) p.retained = loan ? 'Buy' : 'Renew';
			if (loan || out) { delete p.loan; delete p.term; }
			// Signed permanently: the wage he had, until one is entered.
			if (loan) p.deal = { wage: change.wage ?? p.deal?.wage };
		}
		if (!p.loan && change?.expiry && active)
			p.deal = { ...p.deal, expiry: change.expiry, ends: dateLabel(change.expiry) };
		if (offset && p.deal?.expiry && p.deal.expiry.slice(0, 7) < year + '-07') return;
		if (!p.loan && active && change?.move === 'Sell') { selling.push(p); return; }
		if (offset && !p.target && !p.deal?.expiry) { unknown.push(p); return; }
		if (out && !offset) { away.push(p); return; }
		const line = Object.keys(roles).find(key => roles[key].includes(p.position ?? '')) ?? 'Other positions';
		(lines[line] ??= []).push(p);
	}

	for (const group of groups)
		for (const p of group.members) place(p, group.name === 'Out on loan');
	for (const change of Object.values(plan)) {
		const added = change.added;
		if (!added || ids.has(added.id) || (change.start ?? current) > year || change.move === 'Release') continue;
		const profile = profiles.find(p => p.id === added.id);
		place({ id: added.id, name: added.name, age: added.age, born: profile?.born, flag: profile?.flag, position: change.position ?? added.position ?? undefined,
			ability: profile?.rating, estimate: profile?.estimate, order: profile?.order, locked: profile?.locked,
			cover: profile?.cover, future: profile?.future ?? undefined, target: true, from: added.from,
			deal: { wage: change.wage ?? profile?.contract?.wage ?? undefined } });
	}
	for (const list of [...Object.values(lines), selling, away, unknown]) rankPlayers(list);
	return { lines, away, selling, unknown, departures };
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
