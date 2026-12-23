// The Club Planner's squad scores: attack, defence and overall for one season's squad, worked out
// from its players' ability, so next season's squad can be set against this one's.
import type { Member } from './pitch.ts';

// How much each position attacks and defends: the same weights as Depth.SquadWeights, which score
// the expected squad on a club's Predicted XI page.
const WEIGHTS: Record<string, [attack: number, defence: number]> = {
	GK: [0, 1], CB: [0.1, 1], LB: [0.3, 0.8], RB: [0.3, 0.8], LWB: [0.4, 0.6], RWB: [0.4, 0.6],
	CM: [0.5, 0.6], LM: [0.8, 0.3], RM: [0.8, 0.3], AM: [1, 0.2], LW: [1, 0.15], RW: [1, 0.15], ST: [1, 0.1]
};
// Who else can fill a place when a club lists its players a little differently from the formation
const NEAR: Record<string, string[]> = {
	LB: ['LWB'], LWB: ['LB', 'LM'], RB: ['RWB'], RWB: ['RB', 'RM'],
	LM: ['LW'], LW: ['LM'], RM: ['RW'], RW: ['RM'], AM: ['CM'], CM: ['AM']
};
// The best eleven counts four-fifths, the next eleven one-fifth: about how the minutes fall.
export const COVER_SHARE = 0.2;
// An empty place counts as a player of this ability, and nobody counts as less. Leaving it out of
// the average would raise the score whenever a weaker player left; and a signing can't lower it.
export const EMPTY = 45;

export type Strength = { overall: number; attack: number; defence: number; gaps: number };

const listed = (role?: string) => role === 'DM' ? 'CM' : role ?? '';
const value = (p?: Member) => Math.max(EMPTY, p?.ability ?? EMPTY);

// The best eleven for the formation's places: best player first, each into his own position if it is
// free, else one he can cover, moving others between the places they can play to make room.
export function eleven(squad: Member[], places: string[]): (Member | undefined)[] {
	const picked: (Member | undefined)[] = places.map(() => undefined);
	const plays = (p: Member, place: string) => [p.position, ...(p.cover ?? [])].map(listed)
		.some(role => role === place || NEAR[place]?.includes(role));
	const own = (p: Member, place: string) => listed(p.position) === place;
	function seat(p: Member, tried: Set<number>): boolean {
		const open = places.map((_, i) => i).filter(i => plays(p, places[i]))
			.sort((a, b) => Number(own(p, places[b])) - Number(own(p, places[a])));
		for (const i of open) if (!picked[i] && !tried.has(i)) { picked[i] = p; return true; }
		for (const i of open) {
			if (tried.has(i)) continue;
			tried.add(i);
			if (seat(picked[i]!, tried)) { picked[i] = p; return true; }
		}
		return false;
	}
	for (const p of [...squad].sort((a, b) => value(b) - value(a) || a.id - b.id)) seat(p, new Set());
	return picked;
}

// Nothing when any rating is hidden from this visitor, or there is nobody to rate
export function squadStrength(squad: Member[], need: Record<string, number>): Strength | undefined {
	if (squad.some(p => p.locked) || !squad.some(p => p.ability != null)) return;
	const places = Object.entries(need).flatMap(([role, n]) => Array<string>(n).fill(role));
	const first = eleven(squad, places);
	const next = eleven(squad.filter(p => !first.includes(p)), places);
	const sums = { overall: [0, 0], attack: [0, 0], defence: [0, 0] };
	places.forEach((place, i) => {
		const rating = value(first[i]) * (1 - COVER_SHARE) + value(next[i]) * COVER_SHARE;
		const [attack, defence] = WEIGHTS[place] ?? [0.5, 0.5];
		for (const [key, weight] of [['overall', 1], ['attack', attack], ['defence', defence]] as const) {
			sums[key][0] += rating * weight;
			sums[key][1] += weight;
		}
	});
	const mean = ([total, weight]: number[]) => Math.round(total / weight * 10) / 10;
	return { overall: mean(sums.overall), attack: mean(sums.attack), defence: mean(sums.defence), gaps: first.filter(p => !p).length };
}

// "+0.8", "−1.2" or "0.0", between the scores as shown
export function change(now: number, before: number) {
	const by = Math.round((now - before) * 10) / 10;
	return { by, label: (by > 0 ? '+' : by < 0 ? '−' : '') + Math.abs(by).toFixed(1) };
}
