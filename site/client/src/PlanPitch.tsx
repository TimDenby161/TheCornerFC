import type { ReactNode } from 'react';

// The Club Planner's pitch (owner's design, 2026-12-29): the whole squad as the club's own shirts, on
// one phone screen with no scroll. Goalkeepers at the top (owner, 2026-12-22), so the team attacks
// down the screen and its right side is on the screen's left (owner, 2026-12-23).

export type Token = {
	id: number; name: string; value: ReactNode; aria: string;
	soon?: boolean;                 // his deal ends this season: a yellow label
	pale?: boolean;                 // beyond the first eleven, or standing in another position
	gone?: boolean;                 // his deal or loan is over: greyed and struck out
	tag?: 'NEW' | 'DEAL' | 'LOAN';
	fixed?: boolean;                // can't be dragged
};
export type Cell = Token | { plus: string } | null;

// A line of the pitch: its right side, its middle and its left side, each a list of positions
export type Side = [string[], string[], string[]];
export const LINES: Side[] = [
	[[], ['GK'], []],
	[['RB', 'RWB'], ['CB'], ['LB', 'LWB']],
	[[], ['CM'], []],
	[['RW', 'RM'], ['AM'], ['LW', 'LM']],
	[[], ['ST'], []],
	[[], ['Other'], []]
];
// where each place stands across the screen, its right side first
const ACROSS = ['RWB', 'RB', 'CB', 'LB', 'LWB', 'RW', 'RM', 'AM', 'LM', 'LW'];
export const PLACES: Record<string, string> = {
	GK: 'Goalkeeper', RB: 'Right-back', RWB: 'Right wing-back', CB: 'Centre-back', LB: 'Left-back', LWB: 'Left wing-back', DM: 'Holding midfield',
	CM: 'Midfield', RM: 'Right midfield', LM: 'Left midfield', AM: 'Attacking midfield', RW: 'Right wing', LW: 'Left wing', ST: 'Striker', Other: 'Other'
};

// One line of the pitch as rows of at most five: the sides keep their columns, the best of each
// place in the first row
export function rowsOf<T>([right, middle, left]: [T[], T[], T[]], across = 5): [(T | null)[], T[], (T | null)[]][] {
	const total = right.length + middle.length + left.length;
	if (!total) return [];
	for (let n = 1; ; n++) {
		const [r, m, l] = [right, middle, left].map(list => Math.ceil(list.length / n));
		if (r + m + l > across && n < total) continue;
		const pad = (list: T[], cols: number, row: number, outside: 'start' | 'end') => {
			const men: (T | null)[] = list.slice(row * cols, (row + 1) * cols);
			// (a side with fewer in this row keeps the wide place filled)
			while (men.length < cols) if (outside === 'start') men.push(null); else men.unshift(null);
			return men;
		};
		return Array.from({ length: n }, (_, row) => [pad(right, r, row, 'start'), middle.slice(row * m, (row + 1) * m), pad([...left], l, row, 'end')]);
	}
}

// "van Dijk", "de Bruyne": the surname, with its particle
export function surname(name: string) {
	const words = name.trim().split(/\s+/);
	if (words.length < 2) return name;
	let i = words.length - 1;
	while (i > 0 && /^(van|von|de|da|di|del|der|den|dos|du|le|la|ter|el|al|mac|st\.?)$/i.test(words[i - 1])) i--;
	return words.slice(i).join(' ');
}
// Two men of one surname each take their initial
export function shortNames(list: { id: number; name: string; short?: string }[]): Map<number, string> {
	const own = new Map(list.map(p => [p.id, p.short ?? surname(p.name)]));
	const seen = new Map<string, number>();
	for (const name of own.values()) seen.set(name, (seen.get(name) ?? 0) + 1);
	return new Map(list.map(p => {
		const name = own.get(p.id)!;
		return [p.id, seen.get(name)! > 1 && name !== p.name ? p.name.trim()[0] + '. ' + name : name];
	}));
}

export const Shirt = () => <svg className="kf" viewBox="0 0 48 42" aria-hidden="true" focusable="false"><use href="#pn-k"/></svg>;

export function PlanPitch({ places, ranked, tap, sign, selected, drag, held, accepts }: {
	places: Record<string, Cell[]>;
	ranked?: Token[];               // one list by ability, in place of the positions
	tap: (id: number) => void; sign: (role: string) => void; selected?: number;
	drag: (id: number) => Record<string, unknown>; held: boolean; accepts: (role: string) => boolean;
}) {
	const men = (roles: string[]) => roles.flatMap(r => places[r] ?? []);
	const lines = ranked
		? [{ line: undefined, rows: Array.from({ length: Math.ceil(ranked.length / 5) }, (_, i) => [[], ranked.slice(i * 5, i * 5 + 5), []] as [Cell[], Cell[], Cell[]]) }]
		: LINES.map(line => ({ line, rows: rowsOf<Cell>([men(line[0]), men(line[1]), men(line[2])]) })).filter(l => l.rows.length || (held && l.line[1][0] !== 'Other'));
	const cell = (c: Cell, key: number) => {
		if (!c) return <i key={'gap' + key}/>;
		if ('plus' in c) return <button type="button" key={c.plus} className="pn-t plus" onClick={() => sign(c.plus)} aria-label={'Sign a player: ' + PLACES[c.plus]}>+<b>{PLACES[c.plus]}</b></button>;
		const long = c.name.length > 14 ? 'xl' : c.name.length > 10 ? 'l' : undefined;
		return <button type="button" key={c.id} className="pn-t pdrag" aria-label={c.aria} aria-pressed={selected === c.id} data-pale={c.pale || undefined} data-gone={c.gone || undefined}
			{...(c.fixed ? {} : drag(c.id))} onClick={() => tap(c.id)}>
			<span className="pn-k"><Shirt/><em data-soon={c.soon || undefined}>{c.value}</em></span>
			{c.tag && <i className="pn-tag" data-tag={c.tag}>{c.tag}</i>}
			<b data-long={long}>{c.name}</b>
		</button>;
	};
	return <div className="pn-pit">
		{lines.map(({ line, rows }, i) => <div className="pn-line" key={i} style={{ flexGrow: Math.max(rows.length, 1) }}>
			{rows.map(([right, middle, left], n) => {
				const cols = right.length + middle.length + left.length;
				return <div className="pn-row" key={n} data-wide={!ranked && cols <= 4 && (right.length || left.length) ? true : undefined}>
					{[...right, ...middle, ...left].map(cell)}
				</div>;
			})}
			{held && line && line[1][0] !== 'Other' && <div className="pn-zones">
				{line.flat().sort((a, b) => ACROSS.indexOf(a) - ACROSS.indexOf(b)).map(role => <span key={role} data-drop={role} data-no={!accepts(role) || undefined}>{PLACES[role]}</span>)}
			</div>}
		</div>)}
	</div>;
}
