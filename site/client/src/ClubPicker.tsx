import { useMemo, useState } from 'react';
import { useKept } from './FantasyParts.tsx';
import { guestPlans } from './useClubPlan.ts';

export type PickClub = { id: number; name: string; brief?: string | null; league: string; leagueId: number; kit?: string[] };

// A club's flat shirt, as the server draws it (Site/Shirts.cs, whose outline and patterns these are)
type Parts = { outline: string; patterns: Record<string, string> };
function Shirt({ kit = ['56605a', 'ffffff'], parts }: { kit?: string[]; parts?: Parts }) {
	const [fill, trim, pattern, patternFill] = kit;
	return !parts ? null : <svg className="kf" viewBox="0 0 48 42" aria-hidden="true" focusable="false">
		<path d={parts.outline} fill={'#' + fill}/>
		{pattern && <path d={parts.patterns[pattern]} fill={'#' + patternFill}/>}
		<path d={'M16 2.5Q24 14 32 2.5' + (pattern === 'sleeves' ? '' : 'M2.6 14.2L11.6 18.2M45.4 14.2L36.4 18.2')} fill="none" stroke={'#' + trim} strokeWidth="3"/>
		<path d={parts.outline} fill="none" stroke="#0d1410" strokeOpacity=".42" strokeWidth="1.5" strokeLinejoin="round"/>
	</svg>;
}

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
// A search looks through every league and keeps the order given, the strongest club first.
export function sections(clubs: PickClub[], saved: number[], league: number, query: string) {
	const q = normalise(query);
	const found = q ? clubs.filter(c => normalise([c.name, c.brief, c.league].join(' ')).includes(q)) : clubs;
	return {
		changed: found.filter(c => saved.includes(c.id)).sort((a, b) => saved.indexOf(a.id) - saved.indexOf(b.id)),
		rest: q ? found.filter(c => !saved.includes(c.id))
			: found.filter(c => !saved.includes(c.id) && c.leagueId === league).sort((a, b) => a.name.localeCompare(b.name))
	};
}

export function ClubPicker({ clubs, shirt, saved: onAccount, account, preferred }: { shirt?: Parts; account?: string; preferred?: number; saved: number[]; clubs: PickClub[] }) {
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
	const searching = !!query.trim();
	const other = others.find(l => l.id === league);
	const list = (title: string, shown: PickClub[], withLeague: boolean, quiet?: boolean) => shown.length > 0 && <section aria-label={title}>
		<h3 className={quiet ? 'sr-only' : undefined}>{title}</h3>
		<div className="pk-gr">{shown.map(c => <a key={c.id} onClick={e => {
			if (!account || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
			e.preventDefault();
			void choose(c.id);
		}} href={`/club/${c.id}/planner`}>
			<Shirt kit={c.kit} parts={shirt}/><span data-long={(c.brief ?? c.name).length > 14 || undefined}>{c.brief ?? c.name}{withLeague && <small>{c.league}</small>}</span>
		</a>)}</div>
	</section>;
	const name = clubs.find(c => c.leagueId === league)?.league ?? '';
	return <>
		{error && <p role="alert">Couldn’t save your club. Try again.</p>}
		<input type="search" placeholder="Find any club" aria-label="Find any club" value={query} onChange={e => search(e.target.value)} />
		{!searching && <div className="pk-lg" role="group" aria-label="League">
			{main.map(l => <button type="button" key={l.id} aria-pressed={l.id === league} onClick={() => setLeague(l.id)}>{l.name}</button>)}
			{others.length > 0 && <span data-on={!!other || undefined}><b aria-hidden="true">More</b><select aria-label="More leagues"
				value={other ? league : ''} onChange={e => setLeague(Number(e.target.value))}>
				<option value="" disabled>More leagues</option>
				{others.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}
			</select></span>}
		</div>}
		<div className="pk-all">
			{list('Your plans', changed, true)}
			{list(searching ? 'Clubs' : name, rest, searching, !searching && !changed.length && !other)}
			{!changed.length && !rest.length && <p>No club by that name.</p>}
			{account && preferred && <p className="pk-mine">{clubs.find(c => c.id === preferred)?.name} opens first when you’re signed in. <button type="button" disabled={busy} onClick={() => choose(null)}>Open my last plan instead</button></p>}
		</div>
	</>;
}
