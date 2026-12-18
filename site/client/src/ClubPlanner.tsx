import { displayExpiry } from './contracts.ts';
import { Signings, ability } from './Signings.tsx';
import { useClubPlan, type Saved } from './useClubPlan.ts';
import { useEffect, useRef, useState } from 'react';
import { moves, positions, projection, squad, type Change, type Plan, type Player, type Row } from './plan.ts';

const money = (amount: number) => '£' + amount.toLocaleString('en-GB');
function AddPlayer({ rows, add, years, index }: { years: number[]; index: number; rows: Row[]; add: (player: Player) => void }) {
	const [name, setName] = useState('');
	const [results, setResults] = useState<Player[]>([]);
	const [message, setMessage] = useState('');
	const query = name.trim();
	useEffect(() => {
		setResults([]);
		setMessage('');
		if (query.length < 2) return;
		const controller = new AbortController();
		const timer = setTimeout(async () => {
			try {
				const r = await fetch('/club-planner?handler=Search&q=' + encodeURIComponent(query), { signal: controller.signal });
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
	}, [query]);
	function choose(p: Player) {
		add(p);
		setName('');
	}
	return <details className="cp-add">
		<summary>Add a target or missing player</summary>
		<input aria-label="Player name" placeholder="Search by surname" maxLength={80} value={name} onChange={e => setName(e.target.value)} />
		{results.map(p => <button key={p.id} disabled={rows.some(r => r.id === p.id)} onClick={() => choose(p)}>
			{p.name} · {p.position ?? 'Other'} · {p.from ?? 'Unattached'}<small>{ability(p, years, index)}</small>
		</button>)}
		{message && <small>{message}</small>}
		{query && <button onClick={() => choose({ id: -Date.now(), name: query })}>Add “{query}” manually</button>}
	</details>;
}

function Editor({ row, save, cancel, remove, years }: {
	years: number[];
	row: Row; save: (change: Change) => void; cancel: () => void; remove: () => void;
}) {
	const dialog = useRef<HTMLDialogElement>(null);
	useEffect(() => { dialog.current?.showModal(); }, []);
	return <dialog ref={dialog} onCancel={cancel} aria-label={'Plan for ' + row.name}>
		<form onSubmit={event => {
			event.preventDefault();
			const data = new FormData(event.currentTarget);
			const wage = data.get('wage') ? Number(data.get('wage')) : null;
			const expiry = String(data.get('expiry'));
			save({
				move: data.get('move') as Change['move'], position: String(data.get('position')),
				noWage: wage === null && !!row.report,
				wage: wage === (row.report?.wage ?? null) ? undefined : wage,
				expiry: expiry === (row.report?.expiry ?? '') ? undefined : expiry
			});
		}}>
			<h3>{row.name}</h3>
			{row.rating != null ? <div className="cp-years">
				<span>Now<b>{row.rating.toFixed(1)}</b></span>
				{years.map((year, i) => <span key={year}>{year}<b>{row.future?.[i]?.toFixed(1) ?? '—'}</b></span>)}
			</div> : <small>Ability unavailable for this player.</small>}
			{row.loanFrom ? <small>On loan from {row.loanFrom} · {row.loanTerm && row.loanTerm + ' · '}wage split unknown</small>
				: row.extra && row.from && <small>From {row.from}</small>}
			<label>Plan<select name="move" defaultValue={row.move}>{moves.filter(m => !row.loanFrom || m !== 'Sell').map(m => <option key={m}>{m}</option>)}</select></label>
			<label>Position<select name="position" defaultValue={row.position}>{positions.map(p => <option key={p}>{p}</option>)}</select></label>
			{row.parentDeal && <small>Parent contract ends {displayExpiry(row.parentDeal.expiry)} · <a href={row.parentDeal.source} target="_blank" rel="noreferrer">{row.parentDeal.label} estimate {money(row.parentDeal.wage)}/wk</a></small>}
			<label>{row.loanFrom ? 'Planned deal ends' : 'Contract ends'}<input name="expiry" type={row.expiry.length === 7 ? 'month' : 'date'} defaultValue={row.expiry} /></label>
			<label>{row.loanFrom ? "Club’s weekly share (£)" : "Weekly wage (£)"}<input name="wage" type="number" min="0" max="99999999" placeholder="Unknown" defaultValue={row.wage ?? ''} /></label>
			{row.report && <small><a href={row.report.source} target="_blank" rel="noreferrer">{row.report.label} estimate</a>
				{' · '}{money(row.report.wage)}/wk · ends {displayExpiry(row.report.expiry)} · 2026/27</small>}
			<div className="cp-bar">
				<button className="cp-primary">Save</button>
				<button type="button" onClick={cancel}>Cancel</button>
				<button type="button" onClick={remove}>{row.extra ? 'Remove' : 'Restore player'}</button>
			</div>
		</form>
	</dialog>;
}

export function ClubPlanner({ club, players, years = [], account, saved, targets = [] }: {
	club: number; players: Player[]; years?: number[]; account?: string; saved?: Saved; targets?: Player[];
}) {
	const { plan, save, status, retry } = useClubPlan(club, account, saved);
	const [profiles, setProfiles] = useState(targets);
	const [guestIds] = useState(() => account ? [] : Object.values(plan)
		.flatMap(c => c.added && c.added.id > 0 ? [c.added.id] : []));
	useEffect(() => {
		if (!guestIds.length) return;
		const controller = new AbortController();
		fetch('/club-planner?handler=Targets&ids=' + guestIds.join(','), { signal: controller.signal })
			.then(r => r.ok ? r.json() : [])
			.then(list => { if (!controller.signal.aborted) setProfiles(old => [...old, ...list]); })
			.catch(() => { /* Keep the stored player names when ratings are unavailable. */ });
		return () => controller.abort();
	}, [guestIds]);
	const [index, selectYear] = useState(Math.min(2, years.length - 1));
	const [editing, edit] = useState<Row>();
	const [byPosition, group] = useState(false);
	const [over, hover] = useState('');
	const [query, search] = useState('');
	const rows = squad(players, club, plan, profiles);
	const { active, known, weekly } = projection(rows);
	const visible = rows.filter(p => p.name.toLowerCase().includes(query.toLowerCase().trim()));
	const dragging = useRef<number | null>(null);

	function commit(next: Plan) {
		save(next);
		edit(undefined);
	}
	function add(p: Player) {
		setProfiles(old => [...old.filter(t => t.id !== p.id), p]);
		edit(squad([], club, { [p.id]: { added: p, move: 'Buy' } })[0]);
	}
	function update(id: number, change: Change) {
		commit({ ...plan, [id]: { ...plan[id], ...change } });
	}
	function canDrop(label: string) {
		return dragging.current !== null && !(label === 'Sell' && rows.find(p => p.id === dragging.current)?.loanFrom);
	}
	function endDrag() {
		dragging.current = null;
		hover('');
	}

	return <div className="cp">
		<div className="cp-stats" aria-live="polite">
			<div>Listed squad<strong>{players.length}</strong></div>
			<div>Planned squad<strong>{active.length}</strong></div>
			<div>Weekly wages · {known}/{active.length} known<strong>{known ? money(weekly) : '—'}</strong></div>
		</div>
		<small>Keep, Renew and Buy count towards the planned squad. Loan out assumes full wage cover.
			Only entered wages and available estimates count.</small>
		<details><summary>Squad and contract coverage</summary>
			<p>The current squad can include loanees and omit players out on loan. Check ownership before planning.
				Add missing players and choose Keep to include them.</p>
			<p>2026/27 contract dates and estimated weekly wages come from Capology, Salary Sport and club reports (18 December 2026). Incoming loans only count towards wages if you enter a share.
				Open a player for the source. A target’s figures refer to their existing deal until you edit them. A dash means unknown.
				Dates don’t automatically remove players.</p>
		</details>
		<div className="cp-bar" role="status">
			{!account ? (status === 'failed' ? 'Could not save in this browser.' : 'Guest plan · saved in this browser only.')
				: status === 'saving' ? 'Saving changes…'
				: status === 'failed' ? <>Changes not saved. <button onClick={retry}>Retry saving</button></>
				: status === 'expired' ? 'Account changed. Sign back in before continuing.'
				: status === 'conflict' ? 'Changes not saved. Reload to see the latest plan before editing.'
				: 'Saved to your account · one plan per club'}
			{!account && <a href="/account?view=signin">Sign in for account plans</a>}
		</div>
		{years.length > 0 && <div className="cp-bar">
			<label>Compare ability in <select value={index} onChange={e => selectYear(Number(e.target.value))}>
				{years.map((year, i) => <option key={year} value={i}>{year}</option>)}
			</select></label>
			<small>Projections use typical development by age and position. Open a player for all seasons. A dash means unavailable.</small>
		</div>}
		<Signings club={club} rows={rows} active={active} years={years} index={index} add={add} />
		<AddPlayer rows={rows} years={years} index={index} add={add} />
		<div className="cp-bar">
			<button aria-pressed={!byPosition} onClick={() => group(false)}>By decision</button>
			<button aria-pressed={byPosition} onClick={() => group(true)}>By position</button>
			<input type="search" placeholder="Filter players" aria-label="Filter players" value={query} onChange={e => search(e.target.value)} />
			<button disabled={!Object.keys(plan).length} onClick={() => {
				if (confirm('Clear all changes and additions for this club?')) { commit({}); search(''); }
			}}>Reset plan</button>
		</div>
		<small>Drag between groups or select a player to edit.</small>
		{!players.length && <p>No squad listed for this club.</p>}
		{query && !visible.length && <p>No players match this filter.</p>}
		<div className="cp-board">{(byPosition ? positions : moves).map(label => {
			const list = visible.filter(p => (byPosition ? p.position : p.move) === label)
				.sort((a, b) => (a.expiry || '9999').localeCompare(b.expiry || '9999') || a.name.localeCompare(b.name));
			return <section key={label} className={over === label ? 'cp-over' : ''}
				onDragOver={e => {
					if (!canDrop(label)) return;
					e.preventDefault();
					hover(label);
				}}
				onDrop={e => {
					e.preventDefault();
					if (dragging.current !== null && canDrop(label)) update(dragging.current, byPosition ? { position: label } : { move: label as Change['move'] });
					endDrag();
				}}>
				<h3>{label} <span>{list.length}</span></h3>
				{!list.length && <small>Drop here</small>}
				{list.map(p => <button key={p.id} draggable onClick={() => edit(p)}
					onDragStart={e => {
						dragging.current = p.id;
						e.dataTransfer.setData('text/plain', String(p.id));
						e.dataTransfer.effectAllowed = 'move';
					}} onDragEnd={endDrag}>
					<b>{byPosition ? p.move : p.position}</b>
					<span>{p.name}{p.age ? ' · ' + p.age : ''}
						{p.loanFrom && <small>On loan from {p.loanFrom}</small>}
						<small>{ability(p, years, index)}</small>
						<small>Ends {displayExpiry(p.expiry)}
							{' · '}{p.wage == null ? '—' : (plan[p.id]?.wage == null ? 'Est. ' : '') + money(p.wage)}/wk</small>
					</span>
				</button>)}
			</section>;
		})}</div>
		{editing && <Editor years={years} row={editing} cancel={() => edit(undefined)} remove={() => {
			const next = { ...plan };
			delete next[editing.id];
			commit(next);
		}} save={change => {
			if (editing.extra && !plan[editing.id]?.added) {
				const { id, name, position, team, from, age } = editing;
				change.added = { id, name, position, team, from, age };
			}
			search('');
			update(editing.id, change);
		}} />}
	</div>;
}
