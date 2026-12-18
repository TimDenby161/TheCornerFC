import type { Plan, Player } from './plan.ts';

export type Member = {
	id: number; name: string; position?: string; age?: number; ability?: number | null;
	deal?: { expiry?: string; ends?: string; wage?: number }; loan?: string; term?: string;
	future?: (number | null)[]; target?: boolean; from?: string;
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

// Season years refer to July starts. Only the parent club can retain a returning loanee.
export function pitch(groups: Group[], plan: Plan, current: number, year: number, years: number[], profiles: Player[]) {
	const lines: Record<string, Member[]> = {};
	const unknown: Member[] = [];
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
		if (offset) {
			if (p.loan && !out) return;
			if (out) { delete p.loan; delete p.term; }
			if (p.age != null) p.age += offset;
			p.ability = p.future?.[index];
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
		place({ id: added.id, name: added.name, age: added.age, position: change.position ?? added.position ?? undefined,
			ability: profile?.rating, future: profile?.future ?? undefined, target: true, from: added.from,
			deal: { wage: change.wage ?? undefined } });
	}
	for (const line of Object.values(lines))
		line.sort((a, b) => (a.position ?? '').localeCompare(b.position ?? ''));
	return { lines, away, selling, unknown };
}
