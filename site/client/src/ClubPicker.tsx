import { useMemo, useState } from 'react';
import { Crest } from './Crest.tsx';
import { useKept } from './FantasyParts.tsx';
import { guestPlans } from './useClubPlan.ts';

export type PickClub = { id: number; name: string; league: string; leagueId: number };

function normalise(text: string) {
	return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
}

// The English leagues are a button each; every other league is in the menu beside them
export const MAIN = [39, 40, 41, 42];
export function leaguesOf(clubs: PickClub[]) {
	const names = new Map(clubs.map(c => [c.leagueId, c.league]));
	return {
		main: MAIN.filter(id => names.has(id)).map(id => ({ id, name: names.get(id)! })),
		others: [...names].filter(([id]) => !MAIN.includes(id)).map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name))
	};
}

// The clubs with a saved plan first (last changed first), then the rest of one league from A to Z.
// A search looks through every league.
export function sections(clubs: PickClub[], saved: number[], league: number, query: string) {
	const q = normalise(query);
	const found = q ? clubs.filter(c => normalise(c.name + ' ' + c.league).includes(q)) : clubs;
	return {
		changed: found.filter(c => saved.includes(c.id)).sort((a, b) => saved.indexOf(a.id) - saved.indexOf(b.id)),
		rest: found.filter(c => !saved.includes(c.id) && (q || c.leagueId === league)).sort((a, b) => a.name.localeCompare(b.name))
	};
}

export function ClubPicker({ clubs, saved: onAccount, account, preferred }: { account?: string; preferred?: number; saved: number[]; clubs: PickClub[] }) {
	const [query, search] = useState('');
	const [saved] = useState(() => account ? onAccount : guestPlans());
	const { main, others } = useMemo(() => leaguesOf(clubs), [clubs]);
	const [picked, setLeague] = useKept<number | null>('clubpicker.league', null);
	const league = clubs.some(c => c.leagueId === picked) ? picked! : main[0]?.id ?? others[0]?.id;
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
	const { changed, rest } = sections(clubs, saved, league, query);
	const list = (title: string, shown: PickClub[], withLeague: boolean) => shown.length > 0 && <section aria-label={title}>
		<h3>{title} <span>{shown.length}</span></h3>
		<div className="cp-clubs">{shown.map(c => <a key={c.id} onClick={e => {
			if (!account || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
			e.preventDefault();
			void choose(c.id);
		}} href={`/club/${c.id}/planner`}>
			<Crest id={c.id} name={c.name} /><span>{c.name}{withLeague && <small>{c.league}</small>}</span>
		</a>)}</div>
	</section>;
	const name = clubs.find(c => c.leagueId === league)?.league ?? '';
	return <div className="cp cp-pick">
		{error && <p role="alert">Couldn’t save your club. Try again.</p>}
		<input type="search" placeholder="Search clubs or leagues" aria-label="Search clubs or leagues"
			value={query} onChange={e => search(e.target.value)} />
		{!query.trim() && <div className="cp-leagues" role="group" aria-label="League">
			{main.map(l => <button key={l.id} aria-pressed={l.id === league} onClick={() => setLeague(l.id)}>{l.name}</button>)}
			{others.length > 0 && <select aria-label="Other leagues" data-on={others.some(l => l.id === league) || undefined}
				value={others.some(l => l.id === league) ? league : ''} onChange={e => setLeague(Number(e.target.value))}>
				<option value="" disabled>Other leagues</option>
				{others.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}
			</select>}
		</div>}
		{list('Changed', changed, true)}
		{list(query.trim() ? 'Clubs' : changed.some(c => c.leagueId === league) ? name + ' · not changed' : name, rest, !!query.trim())}
		{!changed.length && !rest.length && <p>No matching clubs.</p>}
		{account && <p className="cp-mine">My club · <strong>{clubs.find(c => c.id === preferred)?.name ?? 'Last edited club'}</strong>{' '}
			{preferred && <button disabled={busy} onClick={() => choose(null)}>Use last edited club</button>}
			<br/>The club you choose opens first when you’re signed in.</p>}
	</div>;
}
