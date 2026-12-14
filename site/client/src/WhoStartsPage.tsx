// Who starts (owner 2026-12-13), the every-player list on Predicted line-ups since 2026-12-14: every
// Premier League player's chance of starting the next round, of playing an hour or more, and his
// expected minutes and points. The same answer fills the pitches above it (XiStarts.tsx). The server answers
// /fantasy/starts with every player in order; a free account gets the figures for the top three
// only (the rest locked, never reordered or dropped), a subscriber all of them.
import { useEffect, useMemo, useState } from 'react';

export type StartRow = {
	name: string; team: string; short: string; opponent: string; home: boolean; position: string;
	start: number | null; sixty: number | null; minutes: number | null; points: number | null; news: string | null;
	pid?: number | null; teamId?: number | null;
};
export type StartsAnswer = { ok: boolean; error?: string; round: number | null; kickoff: string | null; entitled: boolean; total: number; rows: StartRow[] };

export const POSITIONS: [string, string][] = [['', 'All'], ['G', 'Goalkeepers'], ['D', 'Defenders'], ['M', 'Midfielders'], ['F', 'Forwards']];
// below this chance of starting a player counts as a doubt
export const DOUBT = 0.75;

const FAILED: StartsAnswer = { ok: false, error: "Couldn't load the figures just now.", round: null, kickoff: null, entitled: false, total: 0, rows: [] };
// One question a page: the pitches and the list share it
let asked: Promise<StartsAnswer> | null = null;
export function loadStarts(): Promise<StartsAnswer> {
	asked ??= fetch('/fantasy/starts', { credentials: 'same-origin' }).then((r) => r.json() as Promise<StartsAnswer>).catch(() => FAILED);
	return asked;
}

export const pct = (p: number | null) => (p == null ? '' : `${Math.round(p * 100)}%`);
export const verdict = (p: number | null) => (p == null ? '' : p >= 0.85 ? 'Likely' : p >= DOUBT ? 'Probably' : p >= 0.4 ? 'Rotation risk' : 'Unlikely');

// The rows to show: the position and search narrow it; "doubts only" keeps the players with a
// figure under DOUBT (locked rows have none, so they stay only without it)
export function shown(rows: StartRow[], pos: string, doubts: boolean, search: string): StartRow[] {
	const q = search.trim().toLowerCase();
	return rows.filter((r) => (!pos || r.position === pos)
		&& (!doubts || (r.start != null && r.start < DOUBT))
		&& (!q || r.name.toLowerCase().includes(q) || r.team.toLowerCase().includes(q)));
}

export function WhoStartsPage({ email }: { email: string | null }) {
	const [answer, setAnswer] = useState<StartsAnswer | 'busy' | null>(email ? 'busy' : null);
	const [pos, setPos] = useState('');
	const [doubts, setDoubts] = useState(false);
	const [search, setSearch] = useState('');
	useEffect(() => {
		if (!email) return;
		void loadStarts().then(setAnswer);
	}, [email]);
	const rows = useMemo(() => (answer && answer !== 'busy' && answer.ok ? shown(answer.rows, pos, doubts, search) : []), [answer, pos, doubts, search]);

	if (!email) return <div className="stats-card"><div className="stats-label">Every player</div>
		<div className="mt-lock"><a role="button" className="mt-btn owner-signin" href="/account?view=signup">Create a free account</a></div>
	</div>;
	if (answer === 'busy' || answer === null) return <div className="stats-card"><div className="stats-label">Every player</div><div className="stats-note">Loading…</div></div>;
	if (!answer.ok) return <div className="stats-card"><div className="stats-label">Every player</div>
		<div className="stats-note mt-warn" role="alert">{answer.error || "Couldn't load the figures just now."}</div></div>;

	return <>
		<div className="stats-card">
			<div className="stats-label">Every player{answer.round ? ` · round ${answer.round}` : ''}</div>
			{!answer.entitled && <div className="stats-note">Free accounts see the top three. <a href="/account?view=subscribe">Subscribe</a> to see all {answer.total} players' chances, minutes and points.</div>}
			<div className="fpl-filters">
				{POSITIONS.map(([key, label]) => <button key={key || 'all'} type="button" className="filter-chip" aria-pressed={pos === key} onClick={() => setPos(key)}>{label}</button>)}
				<button type="button" className="filter-chip" aria-pressed={doubts} onClick={() => setDoubts(!doubts)}>Doubts only</button>
				<label className="table-search"><span className="u-sub">Find a player or club</span>
					<input type="search" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
			</div>
			<div className="ws-scroll">
				<table className="calib-table">
					<thead><tr><th>Player</th><th>Club</th><th>Against</th><th>Starts</th><th>Plays 60+</th><th>Exp. minutes</th><th>Exp. points</th><th>Verdict</th></tr></thead>
					<tbody>
						{rows.map((r, i) => r.start == null
							? <tr key={i} className="ws-locked"><td>{r.name}</td><td>{r.short || r.team}</td><td>{r.opponent}{r.home ? ' (h)' : ''}</td>
								<td colSpan={5}><span aria-hidden="true">🔒</span> Subscribers</td></tr>
							: <tr key={i}><td>{r.name}</td><td>{r.short || r.team}</td><td>{r.opponent}{r.home ? ' (h)' : ''}</td>
								<td><b>{pct(r.start)}</b></td><td>{pct(r.sixty)}</td><td>{r.minutes ?? ''}</td>
								<td>{r.points == null ? '' : r.points.toFixed(1)}</td><td>{verdict(r.start)}</td></tr>)}
					</tbody>
				</table>
			</div>
			{rows.length === 0 && <div className="stats-note">No players match.</div>}
		</div>
		<div className="stats-card">
			<div className="stats-label">How the chances are worked out</div>
			<div className="stats-note">Each player's chance of starting comes from how often he has started recently, his role in the side and the latest injury and suspension news. Expected minutes and points follow from it and from our match predictions. Updated every night.</div>
			<div className="stats-note">The Corner FC is not affiliated with the Premier League or any fantasy football game.</div>
		</div>
	</>;
}
