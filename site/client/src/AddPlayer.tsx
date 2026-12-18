import { useEffect, useState } from 'react';
import { ability } from './Signings.tsx';
import type { Player } from './plan.ts';

export function AddPlayer({ rows, add, years, index, expanded, club, position }: { club?: number; position?: string; expanded?: boolean; years: number[]; index: number; rows: { id: number }[]; add: (player: Player) => void }) {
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
					setResults(suggest ? list.slice(0, 5) : list);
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
	const content = <>
		<input aria-label="Player name" placeholder="Search by surname" maxLength={80} value={name} onChange={e => setName(e.target.value)} />
		{!query && results.length > 0 && <small>Suggested {position} signings · ages 16–25</small>}
		{results.map(p => <button key={p.id} disabled={rows.some(r => r.id === p.id)} onClick={() => choose(p)}>
			{p.name} · {p.position ?? 'Other'} · {p.from ?? 'Unattached'}<small>{ability(p, years, index)}</small>
		</button>)}
		{message && <small>{message}</small>}
		{query && <button onClick={() => choose({ id: -Date.now(), name: query })}>Add “{query}” manually</button>}
	</>;
	return expanded ? <div className="cp-add">{content}</div> :
		<details className="cp-add"><summary>Add a target or missing player</summary>{content}</details>;
}
