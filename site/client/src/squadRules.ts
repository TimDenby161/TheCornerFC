// Squad registration rules for the Club Planner, by league (API-Football ids), as each competition
// published them for 2025/26 and 2026/27. Under-21s here are judged by age alone: the leagues go by
// birth date (born on or after 1 January, 21 years before the season starts), which a player's age
// can only approximate.
export type Rules = {
	name: string;
	listMax?: number;          // players 21 or over on the squad list
	loansCount?: boolean;      // loanees go on the list whatever their age (EFL)
	loansMax?: number;         // loanees at once (Premier League: two from other English clubs)
	loansNote: string;
};

const fifa = 'FIFA allows six international loans in, of players over 21 who were not trained at the club.';

export const RULES: Record<number, Rules> = {
	39: { name: 'Premier League', listMax: 25, loansMax: 2,
		loansNote: 'Up to 17 of the 25 may be non-homegrown. Two loans from other English clubs at once. ' + fifa },
	40: { name: 'Championship', listMax: 25, loansCount: true, loansMax: 5,
		loansNote: 'Loanees must be on the list at any age. Five loanees at most in a matchday squad.' },
	41: { name: 'League One', listMax: 22, loansCount: true, loansMax: 5,
		loansNote: 'At least 8 of the 22 homegrown. Loanees must be on the list at any age. Five loanees at most in a matchday squad.' },
	42: { name: 'League Two', listMax: 22, loansCount: true, loansMax: 5,
		loansNote: 'At least 8 of the 22 homegrown. Loanees must be on the list at any age. Five loanees at most in a matchday squad.' },
};

export const rulesFor = (league?: number | null): Rules =>
	(league != null && RULES[league]) || { name: 'This league', loansMax: 6, loansNote: fifa };

type Counted = { age?: number; loan?: string; position?: string };

// Who fills the squad list and how many loanees, for one season's squad.
export function registration(squad: Counted[], rules: Rules) {
	const loans = squad.filter(p => p.loan).length;
	const listed = squad.filter(p => (p.age == null || p.age > 21) || (rules.loansCount && p.loan)).length;
	return { listed, loans, listOver: rules.listMax != null && listed > rules.listMax, loansOver: rules.loansMax != null && loans > rules.loansMax };
}

type Paid = { wage?: number; loan?: string };

// The squad's weekly wage bill. A loanee's club pays an unknown share of his wage: half is assumed.
// Anyone without a wage is guessed at the squad's median.
export const LOAN_SHARE = 0.5;
export function wageBill(squad: Paid[]) {
	const known = squad.filter(p => p.wage != null).map(p => p.wage! * (p.loan ? LOAN_SHARE : 1));
	const sorted = [...known].sort((a, b) => a - b);
	const median = sorted.length ? sorted[Math.floor(sorted.length / 2)] : 0;
	const guessed = squad.length - known.length + squad.filter(p => p.wage != null && p.loan).length;
	const weekly = known.reduce((a, b) => a + b, 0) + (squad.length - known.length) * median;
	return { weekly: Math.round(weekly), yearly: Math.round(weekly * 52), guessed, total: squad.length };
}
