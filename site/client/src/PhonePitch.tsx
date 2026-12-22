import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';

// The Club Planner on a phone (owner, 2026-12-22: "I need to see the whole squad in one page and be
// able to drag people around. I don't want to have to scroll"): the whole squad as small tokens on
// one pitch that fills the screen, sized to fit it, with a strip of drop targets (Sell, Out on loan…)
// under it. Shared by the squad pitch (SquadPitch.tsx) and the subscriber's plan (ClubPlanner.tsx).

export const PHONE = '(max-width: 640px)';
export function usePhone() {
	const query = () => typeof matchMedia === 'function' && matchMedia(PHONE).matches;
	const [phone, setPhone] = useState(query);
	useEffect(() => {
		if (typeof matchMedia !== 'function') return;
		const list = matchMedia(PHONE);
		const change = () => setPhone(list.matches);
		list.addEventListener('change', change);
		return () => list.removeEventListener('change', change);
	}, []);
	return phone;
}

export type Token = {
	id: number; name: string; value: ReactNode; aria: string;
	term?: 'soon' | 'later' | 'unknown'; badge?: string; depth?: boolean; cover?: boolean; fixed?: boolean;
};
// Top of the screen to the bottom: strikers, the attacking line, central midfield, the defence and
// the goalkeepers, each line left to right as on the pitch.
export type Band = string[];

const GAP = 4;          // between tokens
const LABEL = 15;       // a position's label over its tokens
const BAND_GAP = 5;     // between lines, at the least
const PAD = 8;          // the pitch's own padding, each side
const MIN_W = 50, MAX_W = 96, MAX_H = 46, COMFY_W = 66, COMFY_H = 38;

type Placed = { role: string; cols: number; rows: number };
type Layout = { w: number; h: number; bands: Placed[][] };

// Each position gets columns of the line's width (at least one), more going to whichever position
// is tallest, so every line is as short as it can be; then tokens shrink until the lines fit.
export function layout(width: number, height: number, bands: { role: string; count: number }[][]): Layout {
	const inner = width - 2 * PAD, tall = height - 2 * PAD;
	// Fewest columns first (the widest tokens, names in full), while the tokens stay a good height
	const first = Math.max(4, ...bands.map(b => b.length));
	const most = Math.max(first, Math.floor((inner + GAP - GAP * (first - 1)) / (MIN_W + GAP)));
	let best: (Layout & { score: number }) | undefined;
	for (let across = first; across <= most; across++) {
		const placed = bands.map(groups => {
			const out = groups.map(g => ({ role: g.role, cols: 1, rows: Math.max(1, g.count) }));
			const count = (role: string) => groups.find(g => g.role === role)!.count;
			for (let used = out.length; used < across; used++) {
				const growable = out.filter(o => o.cols < count(o.role) && o.rows > 1);
				if (!growable.length) break;
				const top = growable.reduce((a, b) => b.rows > a.rows ? b : a);
				top.cols++;
				top.rows = Math.ceil(count(top.role) / top.cols);
			}
			return out;
		});
		const lines = placed.length;
		const rows = placed.reduce((a, b) => a + Math.max(...b.map(g => g.rows)), 0);
		const free = tall - lines * LABEL - (lines - 1) * BAND_GAP - (rows - lines) * GAP;
		const h = Math.min(MAX_H, Math.floor(free / Math.max(rows, 1)));
		const widest = Math.max(...placed.map(b => b.reduce((a, g) => a + g.cols, 0)), 1);
		const groupsMost = Math.max(...placed.map(b => b.length), 1);
		const w = Math.min(MAX_W, Math.floor((inner - (widest - 1) * GAP - (groupsMost - 1) * GAP) / widest));
		// the best balance of width (names in full) and height (a good finger target), fewer columns on a tie
		const score = Math.min(1, w / COMFY_W, h / COMFY_H);
		if (!best || score > best.score) best = { w, h, bands: placed, score };
	}
	return best!;
}

// "Kane", "Van Dijk", "De Bruyne": the surname, with its particle
export function surname(name: string) {
	const words = name.trim().split(/\s+/);
	if (words.length < 2) return name;
	let i = words.length - 1;
	while (i > 0 && /^(van|von|de|da|di|del|der|den|dos|du|le|la|ter|el|al|mac|st\.?)$/i.test(words[i - 1])) i--;
	return words.slice(i).join(' ');
}

type DragProps = (id: number) => Record<string, unknown>;

export function PhonePitch({ bands, groups, need, always = [], label, tap, drag, accepts, dragging, empty }: {
	bands: Band[]; groups: Record<string, Token[]>; need: Record<string, number>; always?: string[]; label?: (role: string) => string;
	tap: (id: number) => void; drag: DragProps; accepts: (role: string) => boolean; dragging: boolean; empty?: ReactNode;
}) {
	const box = useRef<HTMLDivElement>(null);
	const [size, setSize] = useState<{ w: number; h: number }>();
	useLayoutEffect(() => {
		const el = box.current;
		if (!el) return;
		const measure = () => setSize(old => {
			const w = el.clientWidth, h = el.clientHeight;
			return old && old.w === w && old.h === h ? old : { w, h };
		});
		measure();
		const watch = new ResizeObserver(measure);
		watch.observe(el);
		return () => watch.disconnect();
	}, []);
	const shown = bands.map(roles => roles.filter(r => groups[r]?.length || need[r] || always.includes(r)))
		.filter(roles => roles.length);
	const fit = size && layout(size.w, size.h, shown.map(roles => roles.map(role => ({ role, count: groups[role]?.length ?? 0 }))));
	const vars = fit ? { '--tw': fit.w + 'px', '--th': fit.h + 'px' } as Record<string, string> : undefined;
	return <div className="spm-pitch" ref={box} style={vars} data-small={fit && fit.h < 36 || undefined}>
		<svg viewBox="0 0 100 150" preserveAspectRatio="none" aria-hidden="true">
			<path d="M2 2H98V148H2Z M2 75H98 M22 2V24H78V2 M36 2V9H64V2 M22 148V126H78V148 M36 148V141H64V148"/>
			<circle cx="50" cy="75" r="11"/>
		</svg>
		{fit && !shown.length && empty}
		{fit && shown.map((roles, b) => <div className="spm-line" key={roles.join()}>
			{roles.map(role => {
				const list = groups[role] ?? [];
				const place = fit.bands[b].find(g => g.role === role)!;
				const xi = need[role] ?? 0;
				const ok = dragging && accepts(role);
				return <section key={role} className="spm-pos" data-drop={role} data-accept={ok || undefined}
					data-unused={!xi && !!Object.keys(need).length && role !== 'Other' || undefined}
					style={{ '--cols': place.cols } as Record<string, number>}>
					<h3>{label ? label(role) : role}<span>{list.length}</span>
						{!!xi && <small data-short={list.length < xi || undefined}>XI {xi}</small>}</h3>
					<div className="spm-toks">
						{list.map(t => <button type="button" key={t.id} className="spm-tok pdrag" data-term={t.term ?? 'unknown'}
							data-depth={t.depth || undefined} data-cover={t.cover || undefined} aria-label={t.aria}
							{...(t.fixed ? {} : drag(t.id))} onClick={() => tap(t.id)}>
							<b>{surname(t.name)}</b>
							<span>{t.value}{t.badge && <i>{t.badge}</i>}</span>
						</button>)}
						{!list.length && <span className="spm-none">{dragging ? 'Drop' : '—'}</span>}
					</div>
				</section>;
			})}
		</div>)}
	</div>;
}

export type Chip = { key: string; label: string; count: number; tap: () => void; accept?: boolean; drop?: boolean; tone?: 'sell' | 'away' | 'note' };

// Under the pitch: where players go that aren't in the squad (Sell, Out on loan…), each a drop
// target with its count, and a tap opens the list
export function PhoneStrip({ chips, dragging }: { chips: Chip[]; dragging: boolean }) {
	return <div className="spm-strip">
		{chips.map(c => <button type="button" key={c.key} className="spm-chip" data-tone={c.tone}
			data-drop={c.drop ? c.key : undefined} data-accept={dragging && c.accept || undefined} onClick={c.tap}>
			{c.label}<b>{c.count}</b>
		</button>)}
	</div>;
}
