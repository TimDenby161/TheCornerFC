// One predicted eleven on Predicted line-ups (owner 2026-12-14: Who starts on the pitches). The
// server draws the eleven bare; this redraws it with each player's chance of starting, expected
// minutes and fantasy points from /fantasy/starts (asked once for the page, loadStarts), and under
// it the club's other players with a real chance of starting. The figures come from the browser's
// question only, never from the page.
import { useEffect, useMemo, useState } from 'react';
import { spots, type Starter, type XiRow } from '../../../web/src/lib/lineups.ts';
import { XiPitch } from './XiPitch.tsx';
import { loadStarts, pct, type StartRow, type StartsAnswer } from './WhoStartsPage.tsx';

// a player left out of the eleven is listed under it from this chance of starting
export const COULD_START = 0.25;
export const COULD_SHOW = 4;

// The eleven with each player's figures where the answer has them (a player with two games in the
// round: his first, the better for points), and the club's players out of it who could start
export function withFigures(xi: XiRow[], team: number, rows: StartRow[]): { starters: Starter[]; could: StartRow[] } {
	const byPid = new Map<number, StartRow>();
	for (const r of rows) if (r.pid != null && !byPid.has(r.pid)) byPid.set(r.pid, r);
	const starters = xi.map(([id, name, role, rank]): Starter => {
		const r = byPid.get(id);
		return { id, name, label: role ?? '', rank,
			chance: r?.start != null ? r.start * 100 : null, sixty: r?.sixty != null ? r.sixty * 100 : null,
			mins: r?.minutes ?? null, pts: r?.points ?? null };
	});
	const inXi = new Set(xi.map(([id]) => id));
	const seen = new Set<number>();
	const could = rows
		.filter((r) => r.teamId === team && r.pid != null && !inXi.has(r.pid) && r.start != null && r.start >= COULD_START)
		.filter((r) => !seen.has(r.pid!) && !!seen.add(r.pid!))
		.sort((a, b) => b.start! - a.start!)
		.slice(0, COULD_SHOW);
	return { starters, could };
}

export function XiStarts({ email, team, xi }: { email: string | null; team: number; xi: XiRow[] }) {
	const [answer, setAnswer] = useState<StartsAnswer | null>(null);
	useEffect(() => { if (email) void loadStarts().then(setAnswer); }, [email]);
	const { starters, could } = useMemo(() => withFigures(xi, team, answer?.ok ? answer.rows : []), [xi, team, answer]);
	return <>
		<div className="club-section pp-section"><XiPitch spots={spots(starters)} /></div>
		{could.length > 0 && <p className="plx-could"><span className="plx-could-head">Could also start</span>
			{could.map((r) => <a key={r.pid!} href={`/player/${r.pid}`}>{r.name} <b>{pct(r.start)}</b></a>)}</p>}
	</>;
}
