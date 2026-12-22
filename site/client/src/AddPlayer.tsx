import { useEffect, useState } from 'react';
import { ability } from './Signings.tsx';
import type { Player } from './plan.ts';
import { feeLabel, signingFee } from './squadRules.ts';
import { seasonLabel } from './pitch.ts';

const money = (n: number) => n >= 1e6 ? '£' + +(n / 1e6).toFixed(1) + 'm' : '£' + Math.round(n / 1000) + 'k';

// season: the July the signing would join, for whether he comes free or for a fee
export function AddPlayer({ rows, add, years, index, expanded, club, position, season }: { club?: number; position?: string; expanded?: boolean; years: number[]; index: number; rows: { id: number }[]; add: (player: Player) => void; season?: number }) {
	const [freeOnly, setFreeOnly] = useState(season != null);
	const [name, setName] = useState('');
	const [results, setResults] = useState<Player[]>([]);
	const [message, setMessage] = useState('');
	const query = name.trim();
	useEffect(() => {
		setResults([]);
		setMessage('');
		const suggest = !query && club && position;
		if (!suggest && query.length < 2) return;
		const url = suggest
			? '/club-planner?handler=Suggestions&club=' + club + '&position=' + encodeURIComponent(position) + '&season=' + Math.max(index, 0)
			: '/club-planner?handler=Search&q=' + encodeURIComponent(query);
		const controller = new AbortController();
		const timer = setTimeout(async () => {
			try {
				const r = await fetch(url, { signal: controller.signal });
				if (!r.ok) throw Error();
				const list: Player[] = await r.json();
				if (!controller.signal.aborted) {
					setResults(list);
					if (!list.length) setMessage('No matches. You can add the name manually.');
				}
			} catch {
				if (!controller.signal.aborted) setMessage('Search unavailable. You can still add a name.');
			}
		}, 300);
		return () => { clearTimeout(timer); controller.abort(); };
	}, [query, club, position, index]);
	function choose(p: Player) {
		add(p);
		setName('');
	}
	const fee = (p: Player) => season == null ? undefined : signingFee(p, season);
	const shown = results.filter(p => !freeOnly || fee(p)?.free).slice(0, query ? undefined : 5);
	const hidden = results.length - results.filter(p => !freeOnly || fee(p)?.free).length;
	const content = <>
		<input enterKeyHint="search" autoComplete="off" aria-label="Player name" placeholder="Search by surname" maxLength={80} value={name} onChange={e => setName(e.target.value)} />
		{season != null && <label className="cp-free"><input type="checkbox" checked={freeOnly} onChange={e => setFreeOnly(e.target.checked)} />
			Free signings only · contract ended by June {season}</label>}
		{!query && shown.length > 0 && <small>Suggested {position} signings · ages 16–25</small>}
		{shown.map(p => {
			const f = fee(p);
			return <button key={p.id} disabled={rows.some(r => r.id === p.id)} onClick={() => choose(p)}>
				{p.name} · {p.position ?? 'Other'} · {p.from ?? 'Unattached'}<small>{ability(p, years, index)}</small>
				{f && <small className="cp-fee" data-free={f.free || undefined}
					title={f.free || f.unknown ? undefined : 'Rough guess: half his wages for the rest of his contract'}>{feeLabel(f, money, seasonLabel)}</small>}
			</button>;
		})}
		{freeOnly && hidden > 0 && <small>{hidden} more would need a fee. <button type="button" className="cp-link" onClick={() => setFreeOnly(false)}>Show them</button></small>}
		{message && <small>{message}</small>}
		{query && <button onClick={() => choose({ id: -Date.now(), name: query })}>Add “{query}” manually</button>}
	</>;
	return expanded ? <div className="cp-add">{content}</div> :
		<details className="cp-add"><summary>Add a target or missing player</summary>{content}</details>;
}
