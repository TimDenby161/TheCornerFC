// One predicted eleven on Predicted line-ups (owner 2026-12-14: Who starts on the pitches, then a
// smaller pitch). Each line of the formation is a row, keeper at the top, so no two boxes can
// overlap. A box is the player's Ability, name and one figure, his chance of
// starting, expected goals or expected assists, whichever XiFigure's switch says: only the likeliest starter in
// each position (owner 2026-12-14: no second player under him). The server draws the names
// (Pages/PredictedLineups.cshtml), with a subscriber's chances of starting; goals and assists come
// from the browser's question to /fantasy/starts (asked once for the page, loadStarts), never from the page.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { rankTier, shortName } from '../../../web/src/lib/club.ts';
import type { XiRow } from '../../../web/src/lib/lineups.ts';
import { fitNames } from './fit.ts';
import { lines, slot, tier } from './pitchRows.ts';
import { loadStarts, type StartRow, type StartsAnswer } from './starts.ts';

export { LINE, lines, slot, tier } from './pitchRows.ts';

export type StartSpot = { pid: number; name: string; role: string; ability: number | null; pct: number | null; goals: number | null; assists: number | null };

// The figure under every name (owner 2026-12-23): one choice for all the page's pitches, each its
// own React part, kept for the visit
export const FIGURES = [['start', 'Start %'], ['goals', 'Goals'], ['assists', 'Assists']] as const;
export type Figure = (typeof FIGURES)[number][0];
const KEY = 'fc.kept:xi-figure';
const kept = (): Figure => {
	try { const k = sessionStorage.getItem(KEY); return FIGURES.find(([f]) => f === k)?.[0] ?? 'start'; } catch { return 'start'; }
};
let figure = kept();
const listeners = new Set<() => void>();
const listen = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const useFigure = () => useSyncExternalStore(listen, () => figure);
function choose(f: Figure) {
	figure = f;
	try { sessionStorage.setItem(KEY, f); } catch { /* kept until the page closes */ }
	for (const l of listeners) l();
}
export function XiFigure() {
	const now = useFigure();
	return <div className="plx-figure-seg" role="group" aria-label="Figure under each player">
		{FIGURES.map(([f, label]) => <button key={f} type="button" aria-pressed={now === f} onClick={() => choose(f)}>{label}</button>)}
	</div>;
}

// What a box shows for the chosen figure: null when there is none for him
export function shown(s: StartSpot, f: Figure): { text: string; title: string } | null {
	if (f === 'start') return s.pct == null ? null : { text: `${s.pct}%`, title: `${s.pct}% to start` };
	const v = s[f];
	return v == null ? null : { text: v.toFixed(2), title: `${v.toFixed(2)} expected ${f}` };
}

const pctOf = (p: number | null | undefined) => (p == null ? null : Math.round(p * 100));

// A predicted eleven's row: his chance of starting (a whole %) comes last for a subscriber, from the
// line-up model that picked him, as a match's line-ups show it
export type PickRow = [...XiRow, (number | null)?];

// The eleven in rows, top to bottom and left to right, each with his chance of starting: the
// line-up model's where the row has it, else the fantasy model's (none for a locked row)
export function startRows(xi: PickRow[], rows: StartRow[]): StartSpot[][] {
	const byPid = new Map<number, StartRow>();
	for (const r of rows) if (r.pid != null && !byPid.has(r.pid)) byPid.set(r.pid, r);
	const spots = xi.map(([pid, name, role, rank, pct]): StartSpot => ({ pid, name, role: role ?? 'CM', ability: rank, pct: pct ?? pctOf(byPid.get(pid)?.start),
		goals: byPid.get(pid)?.goals ?? null, assists: byPid.get(pid)?.assists ?? null }));
	return lines(spots, (s) => s.role);
}

const Ab = ({ v }: { v: number | null }) => <span className={`sp-ab rk-${rankTier(v ?? 0)}`}>{v == null ? '–' : Math.round(v)}</span>;

export function XiStarts({ email, xi, rows = 6 }: { email: string | null; xi: PickRow[]; rows?: number }) {
	const fig = useFigure();
	const [answer, setAnswer] = useState<StartsAnswer | null>(null);
	useEffect(() => { if (email) void loadStarts().then(setAnswer); }, [email]);
	const lines = useMemo(() => startRows(xi, answer?.ok ? answer.rows : []), [xi, answer]);
	const pitch = useRef<HTMLDivElement>(null);
	useLayoutEffect(() => {
		const root = pitch.current;
		if (!root) return;
		fitNames(root);
		const watch = new ResizeObserver(() => fitNames(root));
		watch.observe(root);
		return () => watch.disconnect();
	}, [lines]);
	// no figure to come under any name (signed out): the rows close up (owner 2026-12-23)
	const tight = (!email || !!answer) && !lines.some((l) => l.some((s) => shown(s, fig)));
	return <div ref={pitch} className={`sp-pitch sp-rows-${rows}${tight ? ' sp-tight' : ''}`}>
		{lines.map((line, i) => <div key={i} className={`sp-line sp-slot-${slot(i, lines.length, rows)}`}>
			{line.map((s) => { const v = shown(s, fig); return <div key={s.pid} className="sp-spot">
				<a className="sp-box" href={`/player/${s.pid}`} title={`${s.name} · ${s.role}${s.ability != null ? ` · Ability ${Math.round(s.ability)}` : ''}${v ? ` · ${v.title}` : ''}`}>
					<span className="sp-top"><Ab v={s.ability} /><span className="sp-name">{shortName(s.name)}</span></span>
					{v && <span className={`sp-pct${fig === 'start' ? ` sc-${tier(s.pct!)}` : ''}`}>{v.text}</span>}
				</a>
			</div>; })}
		</div>)}
	</div>;
}
