import { useEffect, useState } from 'react';
import type { Player } from './plan.ts';
import { feeLabel, signingFee } from './squadRules.ts';
import { windowLabel } from './windows.ts';

// "Ability 80.0, 2029: 84.5"
export function ability(player: Player, years: number[], index: number) {
	const now = player.locked ? 'Ability: subscribers' : 'Ability ' + (player.rating?.toFixed(1) ?? 'not known');
	return years[index] && player.future?.[index] != null ? now + ', ' + years[index] + ': ' + player.future[index]!.toFixed(1) : now;
}
const money = (n: number) => n >= 1e6 ? '£' + +(n / 1e6).toFixed(1) + 'm' : '£' + Math.round(n / 1000) + 'k';

// window: when the signing would join, for whether he comes free or for a fee
export function AddPlayer({ rows, add, years, index, club, position, window }: { club?: number; position?: string; years: number[]; index: number; rows: { id: number }[]; add: (player: Player) => void; window?: number }) {
	const [freeOnly, setFreeOnly] = useState(window != null && window % 1 === 0);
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
					if (!list.length) setMessage('No matches. You can add the name yourself.');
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
	const fee = (p: Player) => window == null ? undefined : signingFee(p, window);
	const shown = results.filter(p => !freeOnly || fee(p)?.free).slice(0, query ? undefined : 5);
	const hidden = results.length - results.filter(p => !freeOnly || fee(p)?.free).length;
	return <div className="pn-add">
		<input enterKeyHint="search" autoComplete="off" aria-label="Player name" placeholder="Search for a player" maxLength={80} value={name} onChange={e => setName(e.target.value)} />
		{window != null && <label className="pn-free"><input type="checkbox" checked={freeOnly} onChange={e => setFreeOnly(e.target.checked)} />
			Only players who’d be free in {windowLabel(window)}</label>}
		{!query && shown.length > 0 && <small>Players we’d look at, aged 16 to 25</small>}
		{shown.map(p => {
			const f = fee(p);
			return <button type="button" key={p.id} disabled={rows.some(r => r.id === p.id)} onClick={() => choose(p)}>
				<b>{p.name}</b><small>{[p.position ?? 'Other', p.age, p.from ?? 'no club'].filter(Boolean).join(', ')}</small><small>{ability(p, years, index)}</small>
				{f && <small className="pn-fee" data-free={f.free || undefined}
					title={f.free || f.unknown ? undefined : 'Rough guess: half his wages for the rest of his contract'}>{feeLabel(f, money, windowLabel)}</small>}
			</button>;
		})}
		{freeOnly && hidden > 0 && <small>{hidden} more would need a fee. <button type="button" className="pn-link" onClick={() => setFreeOnly(false)}>Show them</button></small>}
		{message && <small>{message}</small>}
		{query && <button type="button" onClick={() => choose({ id: -Date.now(), name: query })}>Add “{query}” yourself</button>}
	</div>;
}
