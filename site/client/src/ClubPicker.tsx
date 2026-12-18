import { useState } from 'react';
import { Crest } from './Crest.tsx';

function normalise(text: string) {
	return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
}

export function ClubPicker({ clubs, saved }: { saved: number[]; clubs: { id: number; name: string; league: string }[] }) {
	const [query, search] = useState('');
	const matches = clubs.filter(c => normalise(c.name + ' ' + c.league).includes(normalise(query)));
	matches.sort((a,b) => (saved.indexOf(a.id) + 1 || Infinity) - (saved.indexOf(b.id) + 1 || Infinity));
	return <div className="cp">
		<input type="search" placeholder="Search clubs or leagues" aria-label="Search clubs or leagues"
			value={query} onChange={e => search(e.target.value)} />
		{!matches.length && <p>No matching clubs.</p>}
		<div className="cp-clubs">{matches.map(c => <a key={c.id} href={`/club/${c.id}/planner`}>
			<Crest id={c.id} name={c.name} /><span>{c.name}<small>{saved.includes(c.id) && 'Saved plan · '}{c.league}</small></span>
		</a>)}</div>
	</div>;
}
