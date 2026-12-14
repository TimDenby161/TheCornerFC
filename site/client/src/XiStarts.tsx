// One predicted eleven on Predicted line-ups (owner 2026-12-14: Who starts on the pitches, then a
// smaller pitch). Each line of the formation is a row, keeper at the top, so no two boxes can
// overlap. A box is the player's Ability, name and chance of starting; under it, where that is
// below 100%, the club's likeliest other player for the position, his Ability and chance. The server draws the
// names (Pages/PredictedLineups.cshtml); the chances come from the browser's question to /fantasy/starts (asked once
// for the page, loadStarts), never from the page.
import { useEffect, useMemo, useState } from 'react';
import { rankTier, shortName } from '../../../web/src/lib/club.ts';
import { xiSpots } from '../../../web/src/lib/depth.ts';
import type { XiRow } from '../../../web/src/lib/lineups.ts';
import { loadStarts, type StartRow, type StartsAnswer } from './WhoStartsPage.tsx';

// The fantasy list's position letters that can stand in at each role, the closest first
export const COVER: Record<string, string[]> = {
	GK: ['G'], CB: ['D'], LB: ['D'], RB: ['D'], LWB: ['D', 'M'], RWB: ['D', 'M'],
	DM: ['M', 'D'], CM: ['M'], LM: ['M', 'F'], RM: ['M', 'F'], AM: ['M', 'F'], LW: ['M', 'F'], RW: ['M', 'F'], ST: ['F', 'M']
};

export type Alt = { pid: number; name: string; pct: number; ability: number | null };
export type StartSpot = { pid: number; name: string; role: string; ability: number | null; pct: number | null; alt: Alt | null };

const pctOf = (p: number | null | undefined) => (p == null ? null : Math.round(p * 100));
// start chance colour, as the other pitches: 80%+ green, 60-80 yellow, 40-60 orange, under 40 red
export const tier = (c: number) => (c >= 80 ? 4 : c >= 60 ? 3 : c >= 40 ? 2 : 1);

// The eleven in rows, top to bottom and left to right, each with his chance and, under 100%, the
// club's likeliest player out of the eleven for his position. The least certain starters choose
// first, and no one stands in for two positions. squad: the club's players' Ability by id.
export function startRows(xi: XiRow[], team: number, rows: StartRow[], squad: Record<string, number> = {}): StartSpot[][] {
	const byPid = new Map<number, StartRow>();
	for (const r of rows) if (r.pid != null && !byPid.has(r.pid)) byPid.set(r.pid, r);
	const inXi = new Set(xi.map(([id]) => id));
	const bench = [...byPid.values()].filter((r) => r.teamId === team && !inXi.has(r.pid!) && (pctOf(r.start) ?? 0) >= 1)
		.sort((a, b) => b.start! - a.start!);
	const spots = xi.map(([pid, name, role, rank]): StartSpot => ({ pid, name, role: role ?? 'CM', ability: rank, pct: pctOf(byPid.get(pid)?.start), alt: null }));
	const used = new Set<number>();
	for (const s of [...spots].filter((s) => s.pct != null && s.pct < 100).sort((a, b) => a.pct! - b.pct!)) {
		for (const letter of COVER[s.role] ?? ['M']) {
			const r = bench.find((b) => b.position === letter && !used.has(b.pid!));
			if (r) { used.add(r.pid!); s.alt = { pid: r.pid!, name: r.name, pct: pctOf(r.start)!, ability: squad[r.pid!] ?? null }; break; }
		}
	}
	return lines(spots, (s) => s.role);
}

// The row of each role: keeper, defence, holding midfield, midfield, attacking midfield and wide
// forwards, strikers. The holding and central midfielders share a row when there are three or fewer.
export const LINE: Record<string, number> = { GK: 0, CB: 1, LB: 1, RB: 1, LWB: 1, RWB: 1, DM: 2, CM: 3, LM: 3, RM: 3, AM: 4, LW: 4, RW: 4, ST: 5 };
export function lines<T>(xi: T[], role: (t: T) => string): T[][] {
	const placed = xiSpots(xi.map((c) => ({ c, box: { label: role(c) } })));
	const rows: { c: T; x: number }[][] = [[], [], [], [], [], []];
	for (const { c, x } of placed) rows[LINE[role(c.c)] ?? 3].push({ c: c.c, x });
	if (rows[2].length + rows[3].length <= 3) { rows[3].push(...rows[2]); rows[2] = []; }
	return rows.filter((r) => r.length).map((r) => r.sort((a, b) => a.x - b.x).map((p) => p.c));
}

const Ab = ({ v }: { v: number | null }) => <span className={`sp-ab rk-${rankTier(v ?? 0)}`}>{v == null ? '–' : Math.round(v)}</span>;

export function XiStarts({ email, team, xi, squad }: { email: string | null; team: number; xi: XiRow[]; squad?: Record<string, number> | null }) {
	const [answer, setAnswer] = useState<StartsAnswer | null>(null);
	useEffect(() => { if (email) void loadStarts().then(setAnswer); }, [email]);
	const lines = useMemo(() => startRows(xi, team, answer?.ok ? answer.rows : [], squad ?? {}), [xi, team, answer, squad]);
	return <div className="sp-pitch">
		{lines.map((line, i) => <div key={i} className="sp-line">
			{line.map((s) => <div key={s.pid} className="sp-spot">
				<a className="sp-box" href={`/player/${s.pid}`} title={`${s.name} · ${s.role}${s.ability != null ? ` · Ability ${Math.round(s.ability)}` : ''}${s.pct != null ? ` · ${s.pct}% to start` : ''}`}>
					<span className="sp-top"><Ab v={s.ability} /><span className="sp-name">{shortName(s.name)}</span></span>
					{s.pct != null && <span className={`sp-pct sc-${tier(s.pct)}`}>{s.pct}%</span>}
				</a>
				{s.alt && <a className="sp-alt" href={`/player/${s.alt.pid}`} title={`${s.alt.name}${s.alt.ability != null ? ` · Ability ${Math.round(s.alt.ability)}` : ''} · ${s.alt.pct}% to start`}>
					<Ab v={s.alt.ability} /><span className="sp-name">{shortName(s.alt.name)}</span><span className="sp-pct">{s.alt.pct}%</span></a>}
			</div>)}
		</div>)}
	</div>;
}
