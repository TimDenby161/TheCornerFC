import { useState } from 'react';
import { Crest } from './Crest.tsx';

function normalise(text: string) {
	return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
}

export function ClubPicker({ clubs, saved, account, preferred }: { account?: string; preferred?: number; saved: number[]; clubs: { id: number; name: string; league: string }[] }) {
	const [query, search] = useState('');
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState(false);
	async function choose(club: number | null) {
		if (busy) return;
		setBusy(true);
		setError(false);
		try {
			const result = await fetch('/club-planner/preference', {
				method: 'POST', headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ account, club })
			});
			if (!result.ok || result.redirected) throw Error();
			location.assign(club ? '/club/' + club + '/planner' : '/club-planner');
		} catch {
			setBusy(false);
			setError(true);
		}
	}
	const matches = clubs.filter(c => normalise(c.name + ' ' + c.league).includes(normalise(query)));
	matches.sort((a,b) => (saved.indexOf(a.id) + 1 || Infinity) - (saved.indexOf(b.id) + 1 || Infinity));
	return <div className="cp">
		{account && <p>My club · <strong>{clubs.find(c => c.id === preferred)?.name ?? 'Last edited club'}</strong>
			{preferred && <button disabled={busy} onClick={() => choose(null)}>Use last edited club</button>}
			<br/>Choose a club to always open its planner when signed in.</p>}
		{error && <p role="alert">Couldn’t save your club. Try again.</p>}
		<input type="search" placeholder="Search clubs or leagues" aria-label="Search clubs or leagues"
			value={query} onChange={e => search(e.target.value)} />
		{!matches.length && <p>No matching clubs.</p>}
		<div className="cp-clubs">{matches.map(c => <a key={c.id} onClick={e => {
			if (!account || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
			e.preventDefault();
			void choose(c.id);
		}} href={`/club/${c.id}/planner`}>
			<Crest id={c.id} name={c.name} /><span>{c.name}<small>{saved.includes(c.id) && 'Saved plan · '}{c.league}</small></span>
		</a>)}</div>
	</div>;
}
