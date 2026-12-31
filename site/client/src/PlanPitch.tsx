import type { ReactNode } from 'react';

// The Club Planner's pitch: the first eleven in the club's own shirts, with how much cover each place
// has, and a tap opens one position with everyone who plays there (owner, 2026-12-31: the whole squad
// at once was too much to take in; it is still a choice in the menu). One phone screen, no scroll. Goalkeepers at the top (owner, 2026-12-22), so the team attacks
// down the screen and its right side is on the screen's left (owner, 2026-12-23).

export type Token = {
	id: number; name: string; value: ReactNode; aria: string;
	soon?: boolean;                 // his deal ends this season: a yellow label
	pale?: boolean;                 // beyond the first eleven, or standing in another position
	gone?: boolean;                 // his deal or loan is over: greyed and struck out
	tag?: 'NEW' | 'DEAL' | 'LOAN';
	fixed?: boolean;                // can't be dragged
	note?: string;                  // under his name where there is room: his age and deal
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

export const MANY: Record<string, string> = {
	GK: 'Goalkeepers', RB: 'Right-backs', RWB: 'Right wing-backs', CB: 'Centre-backs', LB: 'Left-backs', LWB: 'Left wing-backs', CM: 'Midfielders',
	RM: 'Right midfielders', LM: 'Left midfielders', AM: 'Attacking midfielders', RW: 'Right wingers', LW: 'Left wingers', ST: 'Strikers', Other: 'Other players'
};

// One position: who starts in the formation, who covers and who has gone. A man standing in from
// another position, or whose deal we don't know, starts only when nobody else can.
export type Spot = { start: Token[]; cover: Token[]; gone: Token[]; open: number };
export function spotOf(men: Token[], need: number, doubtful: (id: number) => boolean = () => false): Spot {
	const here = men.filter(t => !t.gone), order = [...here.filter(t => !doubtful(t.id)), ...here.filter(t => doubtful(t.id))];
	return { start: order.slice(0, need), cover: order.slice(need), gone: men.filter(t => t.gone), open: Math.max(0, need - order.length) };
}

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

type Hands = { tap: (id: number) => void; sign: (role: string) => void; selected?: number; drag: (id: number) => Record<string, unknown> };

function Man({ c, selected, drag, tap }: { c: Token } & Omit<Hands, 'sign'>) {
	const long = c.name.length > 14 ? 'xl' : c.name.length > 10 ? 'l' : undefined;
	return <button type="button" className="pn-t pdrag" aria-label={c.aria} aria-pressed={selected === c.id} data-pale={c.pale || undefined} data-gone={c.gone || undefined}
		{...(c.fixed ? {} : drag(c.id))} onClick={() => tap(c.id)}>
		<span className="pn-k"><Shirt/><em data-soon={c.soon || undefined}>{c.value}</em></span>
		{c.tag && <i className="pn-tag" data-tag={c.tag}>{c.tag}</i>}
		<b data-long={long}>{c.name}</b>
		{c.note && <small>{c.note}</small>}
	</button>;
}

const Zones = ({ line, accepts }: { line: Side; accepts: (role: string) => boolean }) => <div className="pn-zones">
	{line.flat().sort((a, b) => ACROSS.indexOf(a) - ACROSS.indexOf(b)).map(role => <span key={role} data-drop={role} data-no={!accepts(role) || undefined}>{PLACES[role]}</span>)}
</div>;

// The first eleven, a place at a time
export function ElevenPitch({ spots, need, open, held, accepts, ...hands }: Hands & {
	spots: Record<string, Spot>; need: Record<string, number>; open: (role: string) => void; held: boolean; accepts: (role: string) => boolean;
}) {
	const used = (role: string) => !!need[role] || !!spots[role];
	const spot = (role: string) => {
		const s = spots[role] ?? { start: [], cover: [], gone: [], open: need[role] ?? 0 };
		const more = s.cover.length;
		return <div className="pn-spot" key={role} data-spare={!need[role] || undefined}>
			{!!need[role] && <div className="pn-first">
				{s.start.map(c => <Man key={c.id} c={c} {...hands}/>)}
				{Array.from({ length: s.open }, (_, i) => <button type="button" key={'open' + i} className="pn-t plus" onClick={() => hands.sign(role)} aria-label={'Sign a player: ' + PLACES[role]}>+<b>Sign</b></button>)}
			</div>}
			<button type="button" className="pn-more" data-none={!!need[role] && !more || undefined} onClick={() => open(role)}
				aria-label={`${MANY[role]}: ${s.start.length + more} in the squad${need[role] && !more ? ', no cover' : ''}`}><b>{role === 'AM' ? 'Attacking mid' : PLACES[role]}</b><small>{need[role] ? '+' + more : more}</small></button>
		</div>;
	};
	return <div className="pn-pit pn-xi">
		{LINES.filter(line => line.flat().some(used)).map(line => <div className="pn-line" key={line[1][0]} data-spare={!line.flat().some(role => need[role]) || undefined}>
			<div className="pn-spots">{line.map((side, i) => {
				const mine = side.filter(used);
				return mine.length > 0 && <div className="pn-side" key={i} style={{ flexGrow: Math.max(1, ...mine.map(role => need[role] ?? 0)) }}>{mine.map(spot)}</div>;
			})}</div>
			{held && line[1][0] !== 'Other' && <Zones line={line} accepts={accepts}/>}
		</div>)}
	</div>;
}

// Everyone in one position, larger: who starts, who covers, who has gone by then
export function PositionPitch({ role, spot, back, held, accepts, ...hands }: Hands & {
	role: string; spot: Spot; back: () => void; held: boolean; accepts: (role: string) => boolean;
}) {
	const row = (title: string, men: Token[], open = 0) => men.length + open > 0 && <section key={title}>
		<h3>{title}</h3>
		<div className="pn-men">
			{men.map(c => <Man key={c.id} c={c} {...hands}/>)}
			{Array.from({ length: open }, (_, i) => <button type="button" key={'open' + i} className="pn-t plus" onClick={() => hands.sign(role)}>+<b>Sign a player</b></button>)}
		</div>
	</section>;
	return <div className="pn-pit pn-one">
		<div className="pn-one-h">
			<button type="button" onClick={back}>‹ Pitch</button>
			<h2>{MANY[role]}</h2>
			{role === 'Other' ? <span/> : <button type="button" onClick={() => hands.sign(role)}>+ Sign</button>}
		</div>
		<div className="pn-one-b">
			{row('First choice', spot.start, spot.open)}
			{row(spot.start.length + spot.open ? 'Cover' : 'In the squad', spot.cover)}
			{row('Gone by then', spot.gone)}
		</div>
		{held && <div className="pn-all">{LINES.filter(line => line[1][0] !== 'Other').map(line => <div className="pn-line" key={line[1][0]}><Zones line={line} accepts={accepts}/></div>)}</div>}
	</div>;
}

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
		return <Man key={c.id} c={{ ...c, note: undefined }} selected={selected} drag={drag} tap={tap}/>;
	};
	return <div className="pn-pit">
		{lines.map(({ line, rows }, i) => <div className="pn-line" key={i} style={{ flexGrow: Math.max(rows.length, 1) }}>
			{rows.map(([right, middle, left], n) => {
				const cols = right.length + middle.length + left.length;
				return <div className="pn-row" key={n} data-wide={!ranked && cols <= 4 && (right.length || left.length) ? true : undefined}>
					{[...right, ...middle, ...left].map(cell)}
				</div>;
			})}
			{held && line && line[1][0] !== 'Other' && <Zones line={line} accepts={accepts}/>}
		</div>)}
	</div>;
}
