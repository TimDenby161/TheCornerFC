// The Beat the Model line-up picker (T-135, site/client/src/XiPicker.tsx): an XI on a pitch in a
// formation, each player dragged (or tapped) into a place. An XI is saved as 11 ids in the order of
// the formation's places (the keeper, then each line from the back, left to right) with the
// formation beside it (db/migrations/20261210_btm_xi_formation.sql). Scoring ignores the places: a
// point a correct starter, wherever he stands.

export type Group = 'G' | 'D' | 'M' | 'F';
// a place on the pitch: x across (0 left, 100 right) and y down (0 their goal, 100 ours), in %
export type Slot = { x: number; y: number; role: string; group: Group };
export type Placed = (number | null)[];   // a player id (or nothing) in each of the 11 places

// the shapes offered, the club's usual one added when it isn't here
export const FORMATIONS = ['4-3-3', '4-2-3-1', '4-4-2', '4-1-4-1', '4-4-1-1', '4-3-1-2', '4-1-2-1-2', '4-5-1',
	'3-5-2', '3-4-3', '3-4-2-1', '3-4-1-2', '5-3-2', '5-4-1', '5-2-3'];
export const DEFAULT_FORMATION = '4-3-3';

// a formation's lines from the back ("4-2-3-1" -> [4, 2, 3, 1]): two to five lines of 1 to 6, ten
// outfield players in all, as the database checks it; null when it isn't one
export function linesOf(f: string | null | undefined): number[] | null {
	if (!f || !/^[1-6](-[1-6]){1,4}$/.test(f)) return null;
	const ls = f.split('-').map(Number);
	return ls.reduce((a, b) => a + b, 0) === 10 ? ls : null;
}
export const formationsFor = (usual: string | null | undefined): string[] =>
	usual && linesOf(usual) && !FORMATIONS.includes(usual) ? [usual, ...FORMATIONS] : FORMATIONS;

// across the pitch, by how many stand in a line
const XS: Record<number, number[]> = { 1: [50], 2: [32, 68], 3: [20, 50, 80], 4: [12, 37, 63, 88], 5: [9, 29, 50, 71, 91], 6: [8, 25, 42, 58, 75, 92] };
const wide = (k: number, mid: string[], l: string, r: string) => k <= 2 ? Array(k).fill(mid[0]) : [l, ...Array(k - 2).fill(mid[0]), r];

function roles(lines: number[], i: number): string[] {
	const k = lines[i], last = lines.length - 1;
	if (i === 0) return k >= 5 ? ['LWB', ...Array(k - 2).fill('CB'), 'RWB'] : k === 4 ? ['LB', 'CB', 'CB', 'RB'] : Array(k).fill('CB');
	if (i === last) return k === 3 ? ['LW', 'ST', 'RW'] : k >= 4 ? wide(k, ['ST'], 'LW', 'RW') : Array(k).fill('ST');
	// midfield: one line is plain midfield; with several, the deepest is holding and the highest attacking
	if (last === 2) return k >= 4 ? wide(k, ['CM'], 'LM', 'RM') : Array(k).fill('CM');
	if (i === 1 && k <= 2) return Array(k).fill('DM');
	if (i === last - 1) return k <= 2 ? Array(k).fill('AM') : wide(k, ['AM'], 'LM', 'RM');
	return k >= 4 ? wide(k, ['CM'], 'LM', 'RM') : Array(k).fill('CM');
}

// The 11 places of a formation, the keeper first, then each line from the back, left to right
export function slotsOf(f: string): Slot[] {
	const lines = linesOf(f) ?? linesOf(DEFAULT_FORMATION)!;
	const out: Slot[] = [{ x: 50, y: 91, role: 'GK', group: 'G' }];
	const top = 13, bottom = 72, step = lines.length > 1 ? (bottom - top) / (lines.length - 1) : 0;
	lines.forEach((k, i) => {
		const rs = roles(lines, i);
		const group: Group = i === 0 ? 'D' : i === lines.length - 1 ? 'F' : 'M';
		XS[k].forEach((x, j) => out.push({ x, y: Math.round(bottom - i * step), role: rs[j], group }));
	});
	return out;
}

// Players into a formation's places by group: each to the first free place of their own group, then
// the rest to the free outfield places nearest their group. Used for an XI saved without a formation
// (by squad position) and on changing formation (by the group of the place each stood in).
const NEAR: Record<Group, Group[]> = { G: ['G'], D: ['D', 'M', 'F'], M: ['M', 'D', 'F'], F: ['F', 'M', 'D'] };
export function arrange(players: { id: number; group: Group }[], f: string): Placed {
	const slots = slotsOf(f);
	const out: Placed = Array(11).fill(null);
	const left: { id: number; group: Group }[] = [];
	for (const p of players) {
		const i = slots.findIndex((s, k) => out[k] === null && s.group === p.group);
		if (i >= 0) out[i] = p.id; else left.push(p);
	}
	for (const p of left) {
		for (const g of NEAR[p.group]) {
			const i = slots.findIndex((s, k) => out[k] === null && s.group === g);
			if (i >= 0) { out[i] = p.id; break; }
		}
	}
	return out;
}

// A saved XI on the pitch: as saved when it has its formation, else placed by squad position
export function placeSaved(ids: number[], formation: string | null, squadGroup: (id: number) => Group, shown: string): Placed {
	if (formation && formation === shown && ids.length === 11) return [...ids];
	return arrange(ids.map((id) => ({ id, group: squadGroup(id) })), shown);
}

// Changing formation keeps everyone, each in a place of the same kind where there is one
export function reshape(placed: Placed, from: string, to: string): Placed {
	const slots = slotsOf(from);
	return arrange(placed.flatMap((id, i) => (id === null ? [] : [{ id, group: slots[i].group }])), to);
}

// A drop: a player from the squad into a place (whoever stood there goes back to the squad), or from
// one place to another (the two swap)
export function drop(placed: Placed, id: number, to: number): Placed {
	const out = [...placed];
	const from = out.indexOf(id);
	if (from === to) return out;
	if (from >= 0) out[from] = out[to];
	out[to] = id;
	return out;
}
export const lift = (placed: Placed, id: number): Placed => placed.map((x) => (x === id ? null : x));

// What's wrong before it can be locked in, or '': every place filled and a goalkeeper in goal, and
// only there
export function placedProblem(placed: Placed, squadGroup: (id: number) => Group): string {
	const empty = placed.filter((x) => x === null).length;
	if (empty) return `Place ${empty} more`;
	if (squadGroup(placed[0]!) !== 'G') return 'Put a goalkeeper in goal';
	if (placed.slice(1).some((id) => squadGroup(id!) === 'G')) return 'Only one goalkeeper';
	return '';
}

// A short name for a small place on the pitch: the surname ("Virgil van Dijk" -> "van Dijk",
// "M. Salah" -> "Salah")
export function shortName(name: string): string {
	const parts = name.trim().split(/\s+/);
	if (parts.length <= 1) return name.trim();
	const lower = parts.findIndex((p, i) => i > 0 && /^(van|von|de|da|di|del|der|dos|le|la|el|al|ten|ter|mac)$/i.test(p));
	return lower > 0 ? parts.slice(lower).join(' ') : parts[parts.length - 1];
}
