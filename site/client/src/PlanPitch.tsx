import type { CSSProperties, ReactNode } from 'react';

// The Club Planner's pitch: every position is a box
// with all its options; a tap sets them side by side, skill by skill (owner, 2026-12-31:
// every shirt at once was too much to take in; it is still a choice in the menu). One phone screen, no scroll. Goalkeepers at the top (owner, 2026-12-22), so the team attacks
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

// On a phone, the same eight lists for every club, whatever its formation (owner, 2026-12-31): both
// kinds of full-back together, and everyone who plays wide in one. Each list is its positions, the
// first standing for it, and "Other" shows only when somebody's position isn't known.
export const LISTS: [string[][], string[][]] = [
	[['GK'], ['RB', 'RWB'], ['CB'], ['LB', 'LWB']],
	[['CM'], ['AM'], ['RW', 'LW', 'RM', 'LM'], ['ST'], ['Other']]
];
export const listOf = (role?: string) => LISTS.flat().find(list => list.includes(role ?? ''));
export const listName = (list: string[], many = true) => list[0] === 'RW' ? (many ? 'Wingers' : 'Winger') : (many ? MANY : PLACES)[list[0]];

// Which position of a list a man takes when he is dropped on it, or signed for it: his own side, then
// one he already plays, then one the formation is short of
export function placeIn(list: string[], need: Record<string, number>, count: (role: string) => number = () => 0, man?: { position?: string | null; cover?: string[] }) {
	const side = /^[LR]/.exec(man?.position ?? '')?.[0];
	const asked = list.filter(r => need[r]), pool = asked.length ? asked : list.slice(0, list.length > 2 ? 2 : 1);
	const best = (roles: string[]) => roles.length ? [...roles].sort((a, b) => (count(a) - (need[a] ?? 0)) - (count(b) - (need[b] ?? 0)))[0] : undefined;
	return best(pool.filter(r => side && r[0] === side)) ?? best(pool.filter(r => man?.cover?.includes(r))) ?? best(list.filter(r => man?.cover?.includes(r))) ?? best(pool)!;
}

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

// How many options stand side by side in a position's box: as many as its share of the pitch holds
export const across = (share: number) => share > 0.75 ? 3 : share >= 0.45 ? 2 : 1;

// "’30" for a deal to 2030, where a box is narrow
export const brief = (value: ReactNode) => typeof value === 'string' && /^20\d\d$/.test(value) ? '’' + value.slice(2) : value;

// Every position as a box with all its options, best first and all one size (owner, 2026-12-31), then
// who could fill in from another position
export function ElevenPitch({ spots, need, also, open, held, accepts, ...hands }: Hands & {
	spots: Record<string, Spot>; need: Record<string, number>; also: (role: string) => string[]; open: (role: string) => void; held: boolean; accepts: (role: string) => boolean;
}) {
	const used = (role: string) => !!need[role] || !!spots[role];
	const box = (role: string, share: number) => {
		const s = spots[role] ?? { start: [], cover: [], gone: [], open: need[role] ?? 0 };
		const men = [...s.start, ...s.cover], wide = across(share), tight = share / wide < 0.3, others = also(role), named = others.slice(0, wide === 1 ? 1 : wide * 2 - 1);
		return { rows: Math.ceil((men.length + s.open) / wide), others: others.length > 0, node: <section className="pn-box" data-tight={tight || undefined} key={role} aria-label={MANY[role]}>
			<button type="button" className="pn-more" data-few={men.length <= (need[role] ?? 0) || undefined} onClick={() => open(role)}
				aria-label={`${MANY[role]}: ${men.length} on the books. Compare them`}><b>{role === 'AM' ? 'Attacking mid' : PLACES[role]}</b><i>{men.length}</i></button>
			<div className="pn-opts" style={{ gridTemplateColumns: `repeat(${wide}, minmax(0, 1fr))` }}>
				{men.map((c, i) => <button type="button" key={c.id} className="pn-o pdrag" aria-label={c.aria} aria-pressed={hands.selected === c.id} data-first={i < s.start.length || undefined}
					{...hands.drag(c.id)} onClick={() => hands.tap(c.id)}>
					<Shirt/><b data-long={c.name.length > (tight ? 8 : 12) ? 'xl' : c.name.length > (tight ? 7 : 9) ? 'l' : undefined}>{c.name}</b>{c.tag && <u data-tag={c.tag}>{c.tag}</u>}<em data-soon={c.soon || undefined} data-wide={typeof c.value === 'string' && c.value.length > 3 && !/^20/.test(c.value) || undefined}>{brief(c.value)}</em>
				</button>)}
				{Array.from({ length: s.open }, (_, i) => <button type="button" key={'open' + i} className="pn-o plus" onClick={() => hands.sign(role)} aria-label={'Sign a player: ' + PLACES[role]}>+ Sign</button>)}
			</div>
			{named.length > 0 && <p className="pn-also">or {named.join(', ')}{others.length > named.length && ` +${others.length - named.length}`}</p>}
		</section> };
	};
	return <div className="pn-pit pn-xi">
		{LINES.filter(line => line.flat().some(used)).map(line => {
			const sides = line.map(side => side.filter(used)).map(mine => ({ mine, wide: mine.length && Math.max(1, ...mine.map(role => need[role] ?? 0)) })).filter(s => s.mine.length);
			const all = sides.reduce((n, s) => n + s.wide, 0);
			const columns = sides.map(({ mine, wide }) => ({ wide, boxes: mine.map(role => box(role, wide / all)) }));
			// (a line is as tall as its deepest position)
			const tall = Math.max(...columns.map(c => c.boxes.reduce((h, x) => h + 26 + 23 * x.rows + (x.others ? 13 : 0), 0)));
			return <div className="pn-line" key={line[1][0]} style={{ flexGrow: tall }}>
				<div className="pn-spots">{columns.map((c, i) => <div className="pn-side" key={i} style={{ flexGrow: c.wide }}>{c.boxes.map(x => x.node)}</div>)}</div>
				{held && line[1][0] !== 'Other' && <Zones line={line} accepts={accepts}/>}
			</div>;
		})}
	</div>;
}

// The phone's eight lists, one player a line and every line the same height in both columns, so the
// squad is always on one screen. A drop on a list is `list:` and its first position.
export function ListPitch({ spots, need, open, held, accepts, ...hands }: Hands & {
	spots: Record<string, Spot>; need: Record<string, number>; open: (role: string) => void; held: boolean; accepts: (role: string) => boolean;
}) {
	const columns = LISTS.map(lists => lists.filter(l => l[0] !== 'Other' || spots.Other).map(list => {
		const s = spots[list[0]] ?? { start: [], cover: [], gone: [], open: 0 }, men = [...s.start, ...s.cover];
		return { list, s, men, lines: Math.max(1, men.length + s.open) };
	}));
	const tall = columns.map(c => c.reduce((n, l) => n + l.lines + 1, 0)), most = Math.max(...tall);
	return <div className="pn-pit pn-ls" style={{ '--lines': most } as CSSProperties}>
		{columns.map((column, i) => <div className="pn-col" key={i}>
			{column.map(({ list, s, men, lines }) => {
				const name = listName(list), short = men.length <= list.reduce((n, r) => n + (need[r] ?? 0), 0);
				return <section className="pn-l" key={list[0]} aria-label={name} style={{ flexGrow: lines + 1 }}>
					<button type="button" className="pn-more" data-few={(short && list[0] !== 'Other') || undefined} onClick={() => open(list[0])}
						aria-label={`${name}: ${men.length} on the books. Compare them`}><b>{name}</b><i>{men.length}</i></button>
					{men.map((c, n) => <button type="button" key={c.id} className="pn-o pdrag" aria-label={c.aria} aria-pressed={hands.selected === c.id} data-first={n < s.start.length || undefined}
						{...hands.drag(c.id)} onClick={() => hands.tap(c.id)}>
						<b data-long={c.name.length > 15 ? 'xl' : c.name.length > 12 ? 'l' : undefined}>{c.name}</b>{c.tag && <u data-tag={c.tag}>{c.tag}</u>}<em data-soon={c.soon || undefined}>{c.value}</em>
					</button>)}
					{Array.from({ length: s.open }, (_, n) => <button type="button" key={'open' + n} className="pn-o plus" onClick={() => hands.sign(list[0])} aria-label={'Sign a player: ' + listName(list, false)}>+ Sign</button>)}
					{!men.length && !s.open && <p className="pn-none">Nobody</p>}
					{held && list[0] !== 'Other' && <div className="pn-zones"><span data-drop={'list:' + list[0]} data-no={!accepts('list:' + list[0]) || undefined}>{name}</span></div>}
				</section>;
			})}
			{tall[i] < most && <div aria-hidden="true" style={{ flex: `${most - tall[i]} 1 0` }}/>}
		</div>)}
	</div>;
}

// What to judge each position on (the names and scores of the players table: Players.cs)
export const SKILLS: Record<string, string> = {
	finishing: 'Finishing', threat: 'Goal threat', creating: 'Creating', dribbling: 'Dribbling', passing: 'Involvement', security: 'Keeping the ball', ball_winning: 'Ball-winning',
	solidity: 'Solidity', tackling: 'Tackling', reading: 'Reading the game', blocking: 'Blocking', duels: 'Duels', hard_to_pass: 'Hard to get past', shot_stopping: 'Shot-stopping', goals_prevented: 'Goals prevented', distribution: 'Distribution'
};
const BACK = ['duels', 'ball_winning', 'hard_to_pass', 'creating', 'dribbling', 'solidity', 'tackling', 'reading', 'passing', 'security'], WIDE = ['creating', 'dribbling', 'finishing', 'threat', 'passing', 'duels', 'security', 'ball_winning'];
export const JUDGED: Record<string, string[]> = {
	GK: ['shot_stopping', 'goals_prevented', 'distribution'], CB: ['duels', 'ball_winning', 'solidity', 'hard_to_pass', 'tackling', 'reading', 'blocking', 'passing', 'security'],
	RB: BACK, LB: BACK, RWB: BACK, LWB: BACK, CM: ['passing', 'creating', 'ball_winning', 'duels', 'dribbling', 'security', 'tackling', 'reading', 'finishing'],
	AM: WIDE, RW: WIDE, LW: WIDE, RM: WIDE, LM: WIDE, ST: ['finishing', 'threat', 'creating', 'dribbling', 'duels', 'passing', 'security'], Other: []
};
export type Column = { man: Token; group: 'First choice' | 'Cover' | 'Also plays here' | 'Gone by then'; age?: number; deal: string; soon?: boolean; wage: string; ability: ReactNode; score?: number; skills?: Record<string, number> | null };
const tone = (n: number) => n >= 80 ? 'top' : n >= 60 ? 'good' : n >= 40 ? undefined : 'low';

// Everyone in one position side by side, skill by skill
export function PositionPitch({ role, named, columns, open, back, held, accepts, lock, ...hands }: Hands & {
	role: string; named?: string[];   // the phone's list it stands for, if that is what was opened
	columns: Column[]; open: number; back: () => void; held: boolean; accepts: (role: string) => boolean; lock?: ReactNode;
}) {
	const many = named ? listName(named) : MANY[role], one = named ? listName(named, false) : PLACES[role];
	const here = columns.filter(c => c.group === 'First choice' || c.group === 'Cover'), others = columns.filter(c => c.group === 'Also plays here').length;
	// (a skill nobody here has a score in says nothing; a visitor sees what a subscriber would)
	const skills = (JUDGED[role] ?? []).filter((key, i) => lock ? i < 6 : columns.some(c => c.skills?.[key] != null));
	const start = (i: number) => i > 0 && columns[i].group !== columns[i - 1].group || undefined;
	const row = (name: string, cell: (c: Column) => ReactNode, score?: (c: Column) => number | undefined) => {
		const best = score && here.length > 1 ? Math.max(...here.map(c => score(c) ?? -1)) : undefined;
		return <tr key={name}><th scope="row">{name}</th>{columns.map((c, i) => {
			const n = score?.(c);
			return <td key={c.man.id} data-start={start(i)} data-gone={c.man.gone || undefined}><span data-tone={n != null ? tone(n) : undefined} data-best={n != null && n === best && here.includes(c) || undefined}>{cell(c)}</span></td>;
		})}</tr>;
	};
	return <div className="pn-pit pn-one">
		<div className="pn-one-h">
			<button type="button" onClick={back}>‹ {named ? 'Squad' : 'Pitch'}</button>
			<h2>{here.length} {(here.length === 1 ? one : many).toLowerCase()}{others > 0 && <small>{others} more can play there</small>}</h2>
			{role === 'Other' ? <span/> : <button type="button" onClick={() => hands.sign(role)}>+ Sign</button>}
		</div>
		<div className="pn-one-b" tabIndex={0} role="region" aria-label={'Compare ' + many.toLowerCase()}>
			{columns.length > 0 && <table className="pn-cmp" style={{ minWidth: 100 + 51 * columns.length }}>
				<thead>
					<tr><td/>{columns.map((c, i) => <td key={c.man.id} data-start={start(i)} className="pn-grp">{(!i || start(i)) && <span>{c.group === 'Also plays here' ? 'Also here' : c.group === 'Gone by then' ? 'Gone' : c.group}</span>}</td>)}</tr>
					<tr><td/>{columns.map((c, i) => <th scope="col" key={c.man.id} data-start={start(i)}><Man c={{ ...c.man, note: undefined }} {...hands}/></th>)}</tr>
				</thead>
				<tbody>
					{row('Ability', c => c.ability, c => c.score)}
					{row('Age', c => c.age ?? '–')}
					{row('Deal ends', c => <em data-soon={c.soon || undefined}>{c.deal}</em>)}
					{row('Wage a week', c => c.wage)}
					{skills.map(key => row(SKILLS[key], c => c.skills?.[key] ?? (lock || '–'), c => c.skills?.[key]))}
				</tbody>
			</table>}
			{open > 0 && <button type="button" className="pn-need" onClick={() => hands.sign(role)}>{open === 1 ? 'One place is empty' : open + ' places are empty'}: sign a player</button>}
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
