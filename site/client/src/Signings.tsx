import { useEffect, useState } from 'react';
import { positions, type Player, type Row } from './plan.ts';

export function ability(player: Player, years: number[], index: number) {
	const now = player.locked ? 'Locked' : (player.estimate ? '≈' : '') + (player.rating?.toFixed(1) ?? '—');
	return years[index] ? 'Now ' + now + ' → ' + years[index] + ' ' + (player.future?.[index]?.toFixed(1) ?? '—') : 'Now ' + now;
}

// Prefer replacing a departing player, then cover the thinnest part of a typical squad.
export function need(active: Row[], rows: Row[]) {
	const depth = (pos: string) => active.filter(p => p.position === pos).length;
	const desired: Record<string, number> = { GK: 2, CB: 4, ST: 2, CM: 3, RB: 2, LB: 2, DM: 2, AM: 1, LW: 1, RW: 1 };
	const gap = (pos: string) => (desired[pos] ?? 1) - depth(pos);
	const departures = rows.filter(p => !active.includes(p) && p.position !== 'Other' && gap(p.position) > 0);
	return departures[0]?.position ?? Object.keys(desired).sort((a, b) => gap(b) - gap(a))[0];
}

export function Signings({ club, rows, active, years, index, add }: {
	club: number; rows: Row[]; active: Row[]; years: number[]; index: number; add: (p: Player) => void;
}) {
	const [choice, choose] = useState('');
	const position = choice || need(active, rows);
	const [players, setPlayers] = useState<Player[]>();
	const [failed, fail] = useState(false);
	useEffect(() => {
		const controller = new AbortController();
		setPlayers(undefined);
		fail(false);
		fetch('/club-planner?handler=Suggestions&club=' + club + '&position=' + position + '&season=' + Math.max(0, index), { signal: controller.signal })
			.then(r => { if (!r.ok) throw Error(); return r.json(); })
			.then(list => { if (!controller.signal.aborted) setPlayers(list); })
			.catch(() => { if (!controller.signal.aborted) fail(true); });
		return () => controller.abort();
	}, [club, position, index]);
	const options = players?.filter(p => !rows.some(r => r.id === p.id)).slice(0, 3);
	return <section className="cp-suggestions">
		<div className="cp-bar"><strong>Suggested signings</strong>
			<select aria-label="Suggested position" value={choice} onChange={e => choose(e.target.value)}>
				<option value="">Squad need · {need(active, rows)}</option>
				{positions.slice(0, -1).map(p => <option key={p}>{p}</option>)}
			</select>
			<span>{active.filter(p => p.position === position).length} planned at {position}</span>
		</div>
		<small>Players aged 16–25 who play {position}, from clubs up to ten places above yours or lower.
			Ranked by projected ability where available. Fees and availability are unknown.</small>
		<div className="cp-options">
			{failed ? <small>Suggestions unavailable. Try player search below.</small> : !options ? <small>Finding players…</small>
				: !options.length ? <small>No matches. Try another position.</small>
				: options.map(p => <button key={p.id} onClick={() => add({ ...p, position })}>
					+ {p.name} · {p.age}<small>{p.from} · {p.position}</small><small>{ability(p, years, index)}</small>
				</button>)}
		</div>
	</section>;
}
