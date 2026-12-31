// Squad registration rules for the Club Planner, by league (API-Football ids), as each competition
// published them for 2026/27 (the EFL's: Regulations 44.9 and 55.4). An under-21 was born on or after
// 1 January, 21 years before the season starts (2026/27: 2005 or later).
export type Rules = {
	name: string;
	listMax?: number;          // players 21 or over on the squad list
	loansCount?: boolean;      // under-21 loanees go on the list too (Championship only)
	keepersFree?: boolean;     // goalkeepers don't go on the list (Leagues One and Two)
	loansMax?: number;         // loanees at once (Premier League: two from other English clubs)
	loansNote: string;
};

const fifa = 'FIFA allows six international loans in, of players over 21 who were not trained at the club.';

export const RULES: Record<number, Rules> = {
	39: { name: 'Premier League', listMax: 25, loansMax: 2,
		loansNote: 'Up to 17 of the 25 may be non-homegrown. Two loans from other English clubs at once. ' + fifa },
	40: { name: 'Championship', listMax: 25, loansCount: true, loansMax: 5,
		loansNote: 'Loanees must be on the list at any age. Five loanees at most in a matchday squad.' },
	41: { name: 'League One', listMax: 22, keepersFree: true, loansMax: 5,
		loansNote: 'At least 8 of the 22 homegrown. Five loanees at most in a matchday squad.' },
	42: { name: 'League Two', listMax: 22, keepersFree: true, loansMax: 5,
		loansNote: 'At least 8 of the 22 homegrown. Five loanees at most in a matchday squad.' },
};

// "+ 4 age unknown", beside the count
export const ageUnknown = ({ unknown }: { unknown: number }) => unknown ? `+ ${unknown} age unknown` : '';

// "4 keepers and 5 under-21s not counted"
export function notListed({ keepers, young }: { keepers: number; young: number }) {
	const parts = [keepers && `${keepers} keeper${keepers === 1 ? '' : 's'}`, young && `${young} under-21${young === 1 ? '' : 's'}`].filter(Boolean);
	return parts.length ? parts.join(' and ') + ' not counted' : '';
}

export const rulesFor = (league?: number | null): Rules =>
	(league != null && RULES[league]) || { name: 'This league', loansMax: 6, loansNote: fifa };

type Counted = { age?: number; born?: [number, number] | null; loan?: string; position?: string };

// By birth year where the site has it (players of 23 or under), else by age, which is a year out for
// some players between January and July. `born` is the earliest and latest year possible: they differ
// for a player known only by the age on his club's squad list. Undefined where it can't be told.
function under21(p: Counted, season: number): boolean | undefined {
	if (!p.born) return p.age == null ? undefined : p.age <= 21;
	const [earliest, latest] = p.born, cutoff = season - 21;
	return earliest >= cutoff ? true : latest < cutoff ? false : undefined;
}

// Who fills the squad list and how many loanees, for one season's squad; and who needn't be on it:
// goalkeepers where the league leaves them off, then under-21s (a young goalkeeper counts once).
// `unknown`: players who may or may not need a place, as their age isn't known. They are in neither
// count, so a list is over only when the players known to be on it are too many.
export function registration(squad: Counted[], rules: Rules, season: number) {
	const loans = squad.filter(p => p.loan).length;
	const keepers = rules.keepersFree ? squad.filter(p => p.position === 'GK').length : 0;
	const rest = squad.filter(p => !(rules.keepersFree && p.position === 'GK') && !(rules.loansCount && p.loan));
	const young = rest.filter(p => under21(p, season)).length;
	const unknown = rest.filter(p => under21(p, season) === undefined).length;
	const listed = squad.length - keepers - young - unknown;
	return { listed, keepers, young, unknown, loans, listOver: rules.listMax != null && listed > rules.listMax, loansOver: rules.loansMax != null && loans > rules.loansMax };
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

// What signing a player in a window would take (windows.ts: 2027 is that summer, 2026.5 the January
// before it). Free once his contract has ended or with no club; otherwise a fee. No transfer values are published for most
// players, so the fee is a rough guess: half of what is left of his contract at his reported wage.
export const FEE_SHARE = 0.5;
export type Fee = { free: true; from?: undefined } | { free: false; estimate?: number; freeFrom?: number; unknown?: boolean };
export function signingFee(p: { team?: number | null; contract?: { expiry: string; wage: number; club: number } | null }, at: number): Fee {
	if (p.team == null) return { free: true };
	const deal = p.contract?.club === p.team ? p.contract : undefined;
	if (!deal) return { free: false, unknown: true };
	const [y, m] = deal.expiry.split('-').map(Number);
	const joins = Math.floor(at) * 12 + (at % 1 ? 13 : 7);
	if (y * 12 + m < joins) return { free: true };
	const monthsLeft = y * 12 + m - joins + 1;
	const freeFrom = m >= 7 ? y + 0.5 : y;   // the first window he can join for nothing
	return { free: false, estimate: roundFee(FEE_SHARE * deal.wage * 52 * monthsLeft / 12), freeFrom };
}
function roundFee(n: number) {
	const step = n >= 1e7 ? 1e6 : n >= 1e6 ? 1e5 : n >= 1e5 ? 1e4 : 5e3;
	return Math.max(step, Math.round(n / step) * step);
}
export const feeLabel = (fee: Fee, money: (n: number) => string, windowLabel: (at: number) => string) =>
	fee.free ? 'Free' : fee.unknown ? 'A fee: we don’t know his deal'
		: `About ${money(fee.estimate!)}, or free in ${windowLabel(fee.freeFrom!)}`;

// A season's spending on signings: the fee guesses added up, with how many were guesses or unknown.
export function spend(fees: Fee[]) {
	const paid = fees.filter((f): f is Extract<Fee, { free: false }> => !f.free);
	return { total: paid.reduce((a, f) => a + (f.estimate ?? 0), 0), signings: fees.length,
		free: fees.length - paid.length, unknown: paid.filter(f => f.unknown).length };
}
