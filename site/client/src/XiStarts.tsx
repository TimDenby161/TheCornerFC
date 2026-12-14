// One predicted eleven on Predicted line-ups (owner 2026-12-14: Who starts on the pitches, then a
// smaller pitch). Each line of the formation is a row, keeper at the top, so no two boxes can
// overlap. A box is the player's Ability, name and chance of starting: only the likeliest starter in
// each position (owner 2026-12-14: no second player under him). The server draws the names
// (Pages/PredictedLineups.cshtml); the chances come from the browser's question to /fantasy/starts
// (asked once for the page, loadStarts), never from the page.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { rankTier, shortName } from '../../../web/src/lib/club.ts';
import type { XiRow } from '../../../web/src/lib/lineups.ts';
import { fitNames } from './fit.ts';
import { lines, slot, tier } from './pitchRows.ts';
import { loadStarts, type StartRow, type StartsAnswer } from './starts.ts';

export { LINE, lines, slot, tier } from './pitchRows.ts';

export type StartSpot = { pid: number; name: string; role: string; ability: number | null; pct: number | null };

const pctOf = (p: number | null | undefined) => (p == null ? null : Math.round(p * 100));

// The eleven in rows, top to bottom and left to right, each with his chance of starting (none for
// another club's player or a locked row)
export function startRows(xi: XiRow[], rows: StartRow[]): StartSpot[][] {
	const byPid = new Map<number, StartRow>();
	for (const r of rows) if (r.pid != null && !byPid.has(r.pid)) byPid.set(r.pid, r);
	const spots = xi.map(([pid, name, role, rank]): StartSpot => ({ pid, name, role: role ?? 'CM', ability: rank, pct: pctOf(byPid.get(pid)?.start) }));
	return lines(spots, (s) => s.role);
}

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
