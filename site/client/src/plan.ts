import { contract, type Contract } from './contracts.ts';

export const moves = ['Keep', 'Renew', 'Buy', 'Sell', 'Loan out', 'Release'] as const;
export const positions = ['GK', 'RB', 'RWB', 'CB', 'LB', 'LWB', 'DM', 'CM', 'RM', 'LM', 'AM', 'RW', 'LW', 'ST', 'Other'];
export type Player = { estimate?: string; locked?: boolean; order?: number; cover?: string[]; id: number; name: string; position?: string | null; age?: number; born?: [number, number] | null; flag?: string | null; team?: number | null; from?: string; loanFrom?: string | null; loanParent?: number | null; loanTerm?: string | null; rating?: number | null; future?: (number | null)[] | null; contract?: Contract | null };
export type Change = { start?: number; move?: typeof moves[number]; position?: string; wage?: number | null; noWage?: boolean; expiry?: string; added?: Player };
export type Plan = Record<number, Change>;

export function squad(players: Player[], club: number, plan: Plan, targets: Player[] = []) {
	const ids = new Set(players.map(p => p.id));
	const added = Object.values(plan).flatMap(c => c.added && !ids.has(c.added.id) ? [targets.find(t => t.id === c.added?.id) ?? c.added] : []);
	return [...players, ...added].map(p => {
		const extra = !ids.has(p.id);
		const change = plan[p.id] ?? {};
		const report = p.loanFrom ? undefined : contract(p.contract, extra ? p.team ?? null : club);
		const position = change.position ?? p.position;
		return {
			...p, extra, report,
			parentDeal: p.loanParent ? contract(p.contract, p.loanParent) : undefined,
			position: position && positions.includes(position) ? position : 'Other',
			move: ((!extra && change.added && change.move === 'Buy') || (p.loanFrom && change.move === 'Sell')) ? 'Keep' as const : change.move ?? 'Keep',
			wage: change.noWage ? null : change.wage ?? report?.wage,
			expiry: change.expiry ?? report?.expiry ?? ''
		};
	});
}
export type Row = ReturnType<typeof squad>[number];

export function projection(rows: Row[]) {
	const active = rows.filter(p => ['Keep', 'Renew', 'Buy'].includes(p.move));
	const paid = active.filter(p => p.wage != null);
	return { active, known: paid.length, weekly: paid.reduce((sum, p) => sum + (p.wage ?? 0), 0) };
}
