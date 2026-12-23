import { useState } from 'react';
import type { RecordRow, RecordWeek, TeamDoc } from '../../../web/src/lib/fantasy.ts';
import { OwnerGate, Pane, Scroll, Segments } from './FantasyParts.tsx';
import { useOwner } from './owner.ts';
import { benchmark, benchAlternative, difference, historyFor, hourMiss, learning, scores, type Advice } from './review.ts';

const signed = (n: number) => (n > 0 ? '+' : '') + n.toFixed(2);
const error = (r: RecordRow) => r[5] == null ? null : r[5] - r[3];

export function FantasyRecord({ email }: { email: string | null }) {
	const owner = useOwner(email);
	const team = owner.team;
	return <div id="fantasy-record">
		{owner.status !== 'ok' ? <div className="stats-card"><OwnerGate owner={owner} signedIn={!!email}
			label="Fantasy record" why="it includes private gameweek results and team recommendations" /></div>
			: !team?.record?.weeks.length ? <p>No saved forecasts to review yet. Check after the next team update.</p>
			: <RecordView team={team} record={team.record} />}
	</div>;
}

function RecordView({ team, record }: { team: TeamDoc; record: NonNullable<TeamDoc['record']> }) {
	const [gw, select] = useState(record.weeks[0].gw);
	const [history] = useState(() => historyFor(team));
	const results = scores(record.weeks);
	const feedback = learning(history, results);
	const week = record.weeks.find(w => w.gw === gw)!;
	const advice = history.find(a => a.gw === gw);
	// a phone shows one part at a time (the segments); a wider screen all of them
	const [tab, setTab] = useState<'summary' | 'moves' | 'players'>('summary');
	const tools = <div className="fr-tools"><label>Gameweek <select value={gw} onChange={e => select(Number(e.target.value))}>
		{record.weeks.map(w => <option key={w.gw} value={w.gw}>GW{w.gw} · {w.final ? 'Final' : 'Pending'}</option>)}
	</select></label><a className="team-link" href="/transfer-planner">Transfer planner</a></div>;
	return <>
		<div className="fr-top">{tools}
			<Segments label="Fantasy record" value={tab} onChange={setTab} tabs={[['summary', 'Forecasts'], ['moves', 'Transfers'], ['players', 'Players']] as const} /></div>
		<Pane name="summary" on={tab === 'summary'} className="fr-pane">
		<section className="stats-card">
			{tools}
			<p className="stats-note">{record.model} · Last forecast before the deadline, saved {new Date(week.captured).toLocaleString('en-GB')}. Up to 12 gameweeks shown.</p>
			{!week.final && <p role="status">Waiting for final scores. Missing results stay blank.</p>}
			<Summary weeks={record.weeks} selected={gw} />
		</section>
		</Pane>
		<Pane name="moves" on={tab === 'moves'} className="fr-pane">
		<section className="stats-card">
			<h2 className="stats-label">Transfers &amp; bench · GW{gw}</h2>
			{advice ? <Review advice={advice} week={week} results={results} /> :
				<p>No saved recommendation for this week. Open the default plan before the deadline to record future advice on this device.</p>}
			<p className="stats-note">Three-week transfer review · {feedback.weeks} complete sets of moves · {signed(feedback.net)} points after hits.
				{feedback.caution ? ' The planner now needs an extra ' + feedback.caution.toFixed(2) + ' points per optional transfer.' :
					' No extra margin. It takes at least three sets, losses in a majority and an overall loss to raise the threshold.'}</p>
		</section>
		</Pane>
		<Pane name="players" on={tab === 'players'} className="fr-pane fr-players">
		<Players key={gw} week={week} />
		</Pane>
	</>;
}

function Summary({ weeks, selected }: { weeks: RecordWeek[]; selected: number }) {
	const comparison = benchmark(weeks);
	const hours = weeks.map(hourMiss).filter(h => h != null);
	const players = hours.reduce((s, h) => s + h.n, 0);
	const over = (k: 'model' | 'same') => (hours.reduce((s, h) => s + h[k] * h.n, 0) / players).toFixed(2);
	const week = weeks.find(w => w.gw === selected);
	return <>
		{players > 0 && <p><strong>Average miss for players who played an hour</strong><br/>
			Model {over('model')} pts · Same score for everyone {over('same')} pts, over {players} player scores. Lower is better.</p>}
		{comparison ? <p>Against repeating last week’s score, on the {comparison.n} with both: model {comparison.model.toFixed(2)} pts, repeating {comparison.repeat.toFixed(2)} pts.</p>
			: <p className="stats-note">The comparison with repeating last week’s score needs two consecutive weeks of final scores.</p>}
		<Scroll><table className="calib-table"><thead><tr><th>Week</th><th>Played 60+</th><th>Avg miss</th><th>Same for all</th><th>Miss, everyone</th><th>Bias, everyone</th><th>Top 11 avg</th></tr></thead>
		<tbody>{weeks.map(w => {
			const rows = w.final ? w.rows.filter(r => r[5] != null) : [];
			const n = rows.length;
			const hour = hourMiss(w);
			const top = [...rows].sort((a, b) => b[3] - a[3]).slice(0, 11);
			return <tr key={w.gw} className={selected === w.gw ? 'fr-selected' : ''}>
				<td>GW{w.gw}</td><td>{hour?.n ?? '—'}</td>
				<td>{hour?.model.toFixed(2) ?? '—'}</td><td>{hour?.same.toFixed(2) ?? '—'}</td>
				<td>{n ? (rows.reduce((s, r) => s + Math.abs(error(r)!), 0) / n).toFixed(2) : '—'}</td>
				<td>{n ? signed(rows.reduce((s, r) => s + error(r)!, 0) / n) : '—'}</td>
				<td>{n ? (top.reduce((s, r) => s + r[5]!, 0) / top.length).toFixed(2) : '—'}</td>
			</tr>;
		})}</tbody></table></Scroll>
		{week?.final && <p className="stats-note">GW{week.gw}: {week.rows.filter(r => r[5] != null).length} of {week.rows.length} forecasts have a final score.</p>}
		<p className="stats-note">Average miss counts errors in either direction. Same for all gives each player that week’s average, worked out afterwards. Everyone includes players who never came on, whose noughts pull the miss down. Positive bias means players scored more than forecast. Top 11 shows actual points per player for the highest forecasts, regardless of formation.</p></>;
}

function Review({ advice: a, week, results }: { advice: Advice; week: RecordWeek; results: ReturnType<typeof scores> }) {
	const name = (id: number) => week.rows.find(r => r[0] === id)?.[1] ?? 'Player ' + id;
	const picks = [...a.sold, ...a.bench, ...a.xi];
	const xp = (id: number) => picks.find(p => p.id === id)?.xp.toFixed(2) ?? '—';
	return <>
		<p className="stats-note">Default plan seen {new Date(a.at).toLocaleString('en-GB')}. Its forecasts may differ from the deadline snapshot.</p>
		{!a.moves.length && <p>Hold the squad.</p>}
		{a.moves.map(m => {
			const now = difference(results, a.gw, m, 1), later = difference(results, a.gw, m, 3);
			return <p key={m.out}><strong>{name(m.out)} ({xp(m.out)}) → {name(m.in)} ({xp(m.in)})</strong><br/>
				{now == null ? 'Result pending or missing' : signed(now) + ' this week'} · {later == null ? 'Three-week result incomplete' : signed(later) + ' over three weeks'}</p>;
		})}
		<p className="stats-note">Player points if held, before {a.hits} points in hits. No captain multipliers, chips or automatic substitutions.</p>
		<h3>Bench alternatives</h3>
		{a.bench.map(p => {
			const swap = benchAlternative(a, p, results);
			return <p key={p.id}><strong>{name(p.id)}</strong> · {p.xp.toFixed(2)} expected · {p.pen.toFixed(2)} from penalties
				{swap && <> · {signed(swap.gain)} points if started over {name(swap.starter.id)}</>}</p>;
		})}
		<p className="stats-note">Each comparison uses the lowest-scoring starter who could legally make way. Check swaps individually.</p>
	</>;
}

function Players({ week }: { week: RecordWeek }) {
	const [search, setSearch] = useState('');
	const [pair, compare] = useState<RecordRow[]>([]);
	const [order, sort] = useState(week.final ? 'miss' : 'xp');
	const rows = week.rows.filter(r => r[1].toLowerCase().includes(search.trim().toLowerCase()));
	const rank = (r: RecordRow) => order === 'xp' ? r[3] : r[5] == null ? -Infinity :
		order === 'over' ? -error(r)! : order === 'under' ? error(r)! : Math.abs(error(r)!);
	rows.sort((a, b) => rank(b) - rank(a));
	const [a, b] = pair;
	return <section className="stats-card"><h2 className="stats-label">Player forecasts · GW{week.gw}</h2>
		<p>Choose two names to compare a swap. The gap is actual points minus expected points.</p>
		<div className="fr-tools"><input className="table-search" type="search" aria-label="Find player" placeholder="Find player" value={search} onChange={e => setSearch(e.target.value)} />
			<select aria-label="Sort players" value={order} onChange={e => sort(e.target.value)}>
				<option value="xp">Highest forecast</option>
				{week.final && <><option value="miss">Biggest miss</option><option value="under">Underestimated</option><option value="over">Overestimated</option></>}
			</select></div>
		{a && <p role="status"><strong>{a[1]} → {b?.[1] ?? 'Choose replacement'}</strong>
			{b && <> · {signed(b[3] - a[3])} expected · {a[5] == null || b[5] == null ? 'Actual unavailable' : signed(b[5] - a[5]) + ' actual'}</>}
			{' '}<button className="filter-chip" onClick={() => compare([])}>Clear</button></p>}
		{!rows.length && <p>No matching players.</p>}
		<Scroll><table className="calib-table"><thead><tr><th>Player</th><th>Pos</th><th>xPts</th><th>Actual</th><th>Gap</th><th>Exp min</th><th>Min</th></tr></thead>
			<tbody>{rows.map(r => <tr key={r[0]}><td><button aria-pressed={pair.includes(r)}
				onClick={() => compare(pair.includes(r) ? pair.filter(x => x !== r) : [...pair.slice(-1), r])}>{r[1]}</button></td>
				<td>{r[2]}</td><td>{r[3].toFixed(2)}</td><td>{r[5] ?? '—'}</td><td>{r[5] == null ? '—' : signed(error(r)!)}</td>
				<td>{r[4] ?? '—'}</td><td>{r[6] ?? '—'}</td></tr>)}</tbody></table></Scroll>
	</section>;
}
