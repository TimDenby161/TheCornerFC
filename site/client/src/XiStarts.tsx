// One predicted eleven on Predicted line-ups (owner 2026-12-14: Who starts on the pitches, then a
// smaller pitch). Each line of the formation is a row, keeper at the top, so no two boxes can
// overlap. A box is the player's Ability, name and chance of starting: only the likeliest starter in
// each position (owner 2026-12-14: no second player under him). The server draws the names
// (Pages/PredictedLineups.cshtml); the chances come from the browser's question to /fantasy/starts
// (asked once for the page, loadStarts), never from the page.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { rankTier, shortName } from '../../../web/src/lib/club.ts';
import { xiSpots } from '../../../web/src/lib/depth.ts';
import type { XiRow } from '../../../web/src/lib/lineups.ts';
import { fitNames } from './fit.ts';
import { loadStarts, type StartRow, type StartsAnswer } from './starts.ts';

export type StartSpot = { pid: number; name: string; role: string; ability: number | null; pct: number | null };

const pctOf = (p: number | null | undefined) => (p == null ? null : Math.round(p * 100));
// start chance colour, as the other pitches: 80%+ green, 60-80 yellow, 40-60 orange, under 40 red
export const tier = (c: number) => (c >= 80 ? 4 : c >= 60 ? 3 : c >= 40 ? 2 : 1);

// The eleven in rows, top to bottom and left to right, each with his chance of starting (none for
// another club's player or a locked row)
export function startRows(xi: XiRow[], rows: StartRow[]): StartSpot[][] {
	const byPid = new Map<number, StartRow>();
	for (const r of rows) if (r.pid != null && !byPid.has(r.pid)) byPid.set(r.pid, r);
	const spots = xi.map(([pid, name, role, rank]): StartSpot => ({ pid, name, role: role ?? 'CM', ability: rank, pct: pctOf(byPid.get(pid)?.start) }));
	return lines(spots, (s) => s.role);
}

// The row of each role: keeper, defence, holding midfield, midfield, attacking midfield and wide
// forwards, strikers. The holding and central midfielders share a row when there are three or fewer;
// with a back three the full-backs join the midfield row and the wide midfielders move up a row
// (PredictedLineups.Lines draws the same rows).
export const LINE: Record<string, number> = { GK: 0, CB: 1, LB: 1, RB: 1, LWB: 1, RWB: 1, DM: 2, CM: 3, LM: 3, RM: 3, AM: 4, LW: 4, RW: 4, ST: 5 };
export function lines<T>(xi: T[], role: (t: T) => string): T[][] {
	const placed = xiSpots(xi.map((c) => ({ c, box: { label: role(c) } })));
	const rows: { c: T; x: number }[][] = [[], [], [], [], [], []];
	for (const { c, x } of placed) rows[LINE[role(c.c)] ?? 3].push({ c: c.c, x });
	if (rows[2].length + rows[3].length <= 3) { rows[3].push(...rows[2]); rows[2] = []; }
	// a back three (owner 2026-12-14, Hull's 3-4-2-1): its full-backs and wing-backs move up into the
	// midfield row and the wide midfielders up a row, behind the striker
	if (rows[1].filter((p) => role(p.c) === 'CB').length >= 3 && rows[1].some((p) => role(p.c) !== 'CB')) {
		const wideMid = (p: { c: T }) => role(p.c) === 'LM' || role(p.c) === 'RM';
		rows[4].push(...rows[3].filter(wideMid));
		rows[3] = rows[3].filter((p) => !wideMid(p));
		rows[3].push(...rows[1].filter((p) => role(p.c) !== 'CB'));
		rows[1] = rows[1].filter((p) => role(p.c) === 'CB');
	}
	return rows.filter((r) => r.length).map((r) => r.sort((a, b) => a.x - b.x).map((p) => p.c));
}

// Both pitches of a match share their rows (PredictedLineups.Slot): a side's lines fill them from
// the top, its strikers always the bottom row
export const slot = (line: number, count: number, rows: number) => (line === count - 1 ? rows : Math.min(line + 1, rows));

const Ab = ({ v }: { v: number | null }) => <span className={`sp-ab rk-${rankTier(v ?? 0)}`}>{v == null ? '–' : Math.round(v)}</span>;

export function XiStarts({ email, xi, rows = 6 }: { email: string | null; xi: XiRow[]; rows?: number }) {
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
	return <div ref={pitch} className={`sp-pitch sp-rows-${rows}`}>
		{lines.map((line, i) => <div key={i} className={`sp-line sp-slot-${slot(i, lines.length, rows)}`}>
			{line.map((s) => <div key={s.pid} className="sp-spot">
				<a className="sp-box" href={`/player/${s.pid}`} title={`${s.name} · ${s.role}${s.ability != null ? ` · Ability ${Math.round(s.ability)}` : ''}${s.pct != null ? ` · ${s.pct}% to start` : ''}`}>
					<span className="sp-top"><Ab v={s.ability} /><span className="sp-name">{shortName(s.name)}</span></span>
					{s.pct != null && <span className={`sp-pct sc-${tier(s.pct)}`}>{s.pct}%</span>}
				</a>
			</div>)}
		</div>)}
	</div>;
}
