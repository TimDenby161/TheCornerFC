// One predicted eleven on Predicted line-ups (owner 2026-12-14: Who starts on the pitches, then a
// smaller pitch). Each line of the formation is a row, keeper at the top, so no two boxes can
// overlap. A box is the player's Ability, name and chance of starting; under it, where that is
// below 100%, the club's likeliest other player to start in that position (owner: never a player
// from another position), his Ability and his share of the chance the starter doesn't start. The server draws the
// names (Pages/PredictedLineups.cshtml); the chances come from the browser's question to /fantasy/starts (asked once
// for the page, loadStarts), never from the page.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { rankTier, shortName } from '../../../web/src/lib/club.ts';
import { xiSpots } from '../../../web/src/lib/depth.ts';
import { GROUP_OF } from '../../../web/src/lib/playerFilters.ts';
import type { XiRow } from '../../../web/src/lib/lineups.ts';
import { fitNames } from './fit.ts';
import { loadStarts, type StartRow, type StartsAnswer } from './starts.ts';

// A squad player as the page gives him: [Ability, main position, positions he has started in for
// a quarter of his minutes over 12 months]
export type SquadEntry = [number | null, string | null, string[] | null];

// How well a squad player fits a position: 2 it is his main position or one he has started in over
// 12 months, 1 the same position on the other side (a right-back at left-back, one winger for
// another: the same group), 0 not at all
export function fit(role: string, p: SquadEntry | undefined): number {
	if (!p) return 0;
	const [, main, played] = p;
	const roles = [main, ...(played ?? [])].filter((r): r is string => !!r);
	if (roles.includes(role)) return 2;
	const group = GROUP_OF[role];
	return group && roles.some((r) => GROUP_OF[r] === group) ? 1 : 0;
}

// pid null: 'Other', the rest of the position when no one else in the squad plays it
export type Alt = { pid: number | null; name: string; pct: number; ability: number | null };
export type StartSpot = { pid: number; name: string; role: string; ability: number | null; pct: number | null; alt: Alt | null };

const pctOf = (p: number | null | undefined) => (p == null ? null : Math.round(p * 100));
// start chance colour, as the other pitches: 80%+ green, 60-80 yellow, 40-60 orange, under 40 red
export const tier = (c: number) => (c >= 80 ? 4 : c >= 60 ? 3 : c >= 40 ? 2 : 1);

// The eleven in rows, top to bottom and left to right, each with his chance and, under 100%, the
// club's likeliest player out of the eleven to start in his position: one who plays it, else the
// same position on the other side, else a starter who also plays it; a player may stand in for more
// than one position he plays,
// and his figure is his share of the starter's missing chance; where no one else plays it the rest
// is 'Other'. squad: the club's players by id.
export function startRows(xi: XiRow[], team: number, rows: StartRow[], squad: Record<string, SquadEntry> = {}): StartSpot[][] {
	const byPid = new Map<number, StartRow>();
	for (const r of rows) if (r.pid != null && !byPid.has(r.pid)) byPid.set(r.pid, r);
	const inXi = new Set(xi.map(([id]) => id));
	const bench = [...byPid.values()].filter((r) => r.teamId === team && !inXi.has(r.pid!) && (pctOf(r.start) ?? 0) >= 1)
		.sort((a, b) => b.start! - a.start!);
	const spots = xi.map(([pid, name, role, rank]): StartSpot => ({ pid, name, role: role ?? 'CM', ability: rank, pct: pctOf(byPid.get(pid)?.start), alt: null }));
	// the eleven too: a starter who also plays another position can stand in there (owner
	// 2026-12-14), but only after the bench, or a starter would win every position he plays
	const others = [...byPid.values()].filter((r) => r.teamId === team && inXi.has(r.pid!) && (pctOf(r.start) ?? 0) >= 1)
		.sort((a, b) => b.start! - a.start!);
	for (const s of spots.filter((s) => s.pct != null && s.pct < 100)) {
		// the players who could start here, the closest group first: the bench who play it, the bench
		// from the other side, starters who play it, starters from the other side
		const rest = 100 - s.pct!;
		const of = (from: StartRow[], want: number) => from.filter((b) => b.pid !== s.pid && fit(s.role, squad[b.pid!]) === want);
		const pool = [of(bench, 2), of(bench, 1), of(others, 2), of(others, 1)].find((g) => g.length) ?? [];
		// the starter's missing chance is shared among them by their chances of starting; the
		// likeliest is shown with his share, so with three or more involved the two shown come to
		// less than 100% (owner 2026-12-14). No one: 'Other' with the whole of it
		const total = pool.reduce((t, b) => t + b.start!, 0);
		const r = pool[0];
		s.alt = r ? { pid: r.pid!, name: r.name, pct: Math.max(1, Math.round(rest * r.start! / total)), ability: squad[r.pid!]?.[0] ?? null }
			: { pid: null, name: 'Other', pct: rest, ability: null };
	}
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

export function XiStarts({ email, team, xi, squad, rows = 6 }: { email: string | null; team: number; xi: XiRow[]; squad?: Record<string, SquadEntry> | null; rows?: number }) {
	const [answer, setAnswer] = useState<StartsAnswer | null>(null);
	useEffect(() => { if (email) void loadStarts().then(setAnswer); }, [email]);
	const lines = useMemo(() => startRows(xi, team, answer?.ok ? answer.rows : [], squad ?? {}), [xi, team, answer, squad]);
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
				{s.alt && (s.alt.pid != null
					? <a className="sp-alt" href={`/player/${s.alt.pid}`} title={`${s.alt.name}${s.alt.ability != null ? ` · Ability ${Math.round(s.alt.ability)}` : ''} · likeliest to start here if ${s.name} doesn't (${s.alt.pct}%)`}>
						<Ab v={s.alt.ability} /><span className="sp-name">{shortName(s.alt.name)}</span><span className="sp-pct">{s.alt.pct}%</span></a>
					: <span className="sp-alt sp-other" title={`No one else in the squad plays here: the chance ${s.name} doesn't start (${s.alt.pct}%)`}>
						<span className="sp-name">Other</span><span className="sp-pct">{s.alt.pct}%</span></span>)}
			</div>)}
		</div>)}
	</div>;
}
