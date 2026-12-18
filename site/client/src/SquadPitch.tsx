import { useRef, useState, type DragEvent } from 'react';
import { useClubPlan, useTargetProfiles, type Saved } from './useClubPlan.ts';

import { AddPlayer } from './AddPlayer.tsx';
import { pitch, roles, seasonLabel, type Group, type Member } from './pitch.ts';
import type { Player } from './plan.ts';

type Props = { club: number; account?: string; saved?: Saved; groups: Group[]; seasonEnd: number; years: number[] };

function contractSummary(p: Member) {
	const term = p.loan ? 'Parent contract' : 'Contract ends';
	return [p.loan, p.term, term + ' ' + (p.deal?.ends ?? 'unknown'),
		'Est. wage/wk ' + (p.deal?.wage != null ? '£' + p.deal.wage.toLocaleString('en-GB') : 'unknown')].filter(Boolean).join(' · ');
}

function Details({ p }: { p: Member }) {
	return <>
		<strong>{p.name}</strong>
		<span>{p.position ?? 'Position unknown'} · Age {p.age ?? '—'} · Ability {p.ability?.toFixed(1) ?? '—'}</span>
		{p.target && <b>Planned signing{p.from && ' · ' + p.from}</b>}
		{p.loan && <b>{p.loan}{p.term && ' · ' + p.term}</b>}
		<dl>
			<dt>{p.loan ? 'Parent contract' : 'Contract ends'}</dt><dd>{p.deal?.ends ?? '—'}</dd>
			<dt>Est. wage/wk</dt><dd>{p.deal?.wage != null ? '£' + p.deal.wage.toLocaleString('en-GB') : '—'}</dd>
		</dl>
		{p.loan && <small>Full wage estimate. Loan split unknown.</small>}
	</>;
}

export function SquadPitch({ club, account, saved, groups, seasonEnd: firstEnd, years }: Props) {
	const { plan, save, status, retry } = useClubPlan(club, account, saved);
	const dialog = useRef<HTMLDialogElement>(null);
	const [selected, select] = useState<Member>();
	const [preview, show] = useState<Member>();
	const [drag, dragging] = useState<Member>();
	const [over, highlight] = useState(false);
	const current = firstEnd - 1;
	const [year, setYear] = useState(current);
	const seasonEnd = year + 1;
	const [profiles, setProfiles] = useTargetProfiles(plan);
	const { lines, selling, away, unknown } = pitch(groups, plan, current, year, years, profiles);
	const listed = (p: Member) => selling.some(row => row.id === p.id);
	const addDialog = useRef<HTMLDialogElement>(null);
	const unknownDialog = useRef<HTMLDialogElement>(null);
	const [position, setPosition] = useState('');
	const [adding, setAdding] = useState(false);
	const roster = [...groups.flatMap(g => g.members), ...Object.values(plan).flatMap(c => c.added ? [c.added] : [])];
	function add(player: Player) {
		const { id, name, age, team, from } = player;
		const role = position || player.position || 'Other';
		setProfiles(old => [...old.filter(p => p.id !== id), player]);
		save({ ...plan, [id]: { move: 'Buy', position: role, start: year, added: { id, name, age, team, from, position: player.position } } });
		addDialog.current?.close();
		show(undefined);
	}
	function move(p: Member) {
		if (p.loan) return;
		if (p.target) {
			const next = { ...plan };
			delete next[p.id];
			save(next);
		} else save({ ...plan, [p.id]: { ...plan[p.id], start: year, move: listed(p) ? 'Keep' : 'Sell' } });
		show(undefined);
		dialog.current?.close();
	}
	function zone(sell: boolean) {
		const enabled = drag && listed(drag) !== sell;
		return {
			'data-drop': enabled ? (over ? 'over' : 'ready') : undefined,
			onDragOver(e: DragEvent) {
				if (!enabled) return;
				e.preventDefault();
				highlight(true);
			},
			onDragLeave(e: DragEvent) {
				if (enabled && !e.currentTarget.contains(e.relatedTarget as Node | null)) highlight(false);
			},
			onDrop(e: DragEvent) {
				if (!enabled) return;
				e.preventDefault();
				move(drag);
				dragging(undefined);
				highlight(false);
			}
		};
	}
	function card(p: Member) {
		const expires = p.deal?.expiry;
		const state = !expires ? 'unknown' : expires.slice(0, 7) <= seasonEnd + '-06' ? 'soon' : 'later';
		return <button type="button" key={p.id} className="sp-card" data-term={state} title={contractSummary(p)}
			aria-label={[p.name, p.position, 'Age ' + (p.age ?? 'unknown'), 'Ability ' + (p.ability?.toFixed(1) ?? 'unavailable'), contractSummary(p)].filter(Boolean).join(', ')}
			draggable={!p.loan && !p.target} onDragStart={e => {
				e.dataTransfer.setData('text/plain', p.name);
				e.dataTransfer.effectAllowed = 'move';
				dragging(p);
			}} onDragEnd={() => { dragging(undefined); highlight(false); }}
			onMouseEnter={() => show(p)} onFocus={() => show(p)}
			onClick={() => { select(p); dialog.current?.showModal(); }}>
			<span><strong>{p.name.length > 15 ? p.name.split(' ').at(-1) : p.name}</strong><small>{p.position ?? '—'} · {p.age ?? '—'}{p.target && <b className="sp-buy">Buy</b>}{p.loan && !away.includes(p) && <b>Loan</b>}</small></span>
			<em>{p.ability?.toFixed(1) ?? '—'}</em>
		</button>;
	}
	function line(name: string, title = name) {
		const members = lines[name] ?? [];
		if (!members.length && name === 'Other positions') return null;
		return <section className="sp-line"><h3>{title} <span>{members.length}</span></h3>{members.map(card)}</section>;
	}
	return <div className="sp">
		<div className="sp-tools">
			<div role="group" aria-label="Season">{[current, current + 1, current + 2].map(y =>
				<button key={y} aria-pressed={year === y} onClick={() => { setYear(y); show(undefined); }}>{seasonLabel(y)}</button>)}</div>
			{unknown.length > 0 && <button onClick={() => unknownDialog.current?.showModal()}>Unknown contracts ({unknown.length})</button>}
			<button className="sp-new" onClick={() => {
				setPosition(selling.at(-1)?.position ?? '');
				setAdding(true);
				addDialog.current?.showModal();
			}}>+ Add player</button>
		</div>
		<div className="sp-key">
			<span data-term="soon">Ends by Jun {seasonEnd}</span><span data-term="later">Beyond Jun {seasonEnd}</span>
			<span>Unknown</span>{year === current ? <b>Loan in</b> : <strong>Projected · July {year}</strong>}
			<div role="status" data-alert={status !== "ready" || undefined}>{status === 'saving' ? 'Saving…' : status === 'failed' ? <>Unsaved {account && <button onClick={retry}>Retry</button>}</>
				: status === 'conflict' ? 'Unsaved · reload to update' : status === 'expired' ? 'Unsaved · sign in again'
				: account ? 'Account plan' : 'Saved on this device'}</div>
		</div>
		<div className="sp-board">
			<div className="sp-field" {...zone(false)}>
				<svg viewBox="0 0 1000 700" preserveAspectRatio="none" aria-hidden="true">
					<path d="M1 1H999V699H1Z M500 1V699 M1 142H160V558H1 M1 255H55V445H1 M160 270Q240 350 160 430 M999 142H840V558H999 M999 255H945V445H999 M840 270Q760 350 840 430"/>
					<circle cx="500" cy="350" r="94"/><circle cx="500" cy="350" r="4"/>
				</svg>
				<div className="sp-first">{line('Goalkeepers', 'Keepers')}{line('Other positions', 'Unassigned')}</div>
				{line('Defenders', 'Defence')}{line('Midfielders', 'Midfield')}{line('Forwards', 'Attack')}
			</div>
			<aside className="sp-side">
				<div className="sp-info">{preview ? <Details p={preview}/> : <>
					<strong>Squad guide</strong>
					<span>Position · Age <em>Ability</em></span>
					Hover for contracts and estimated wages. Select a player for more options.
					<small>— means unavailable</small>
				</>}</div>
				<section className="sp-sell" {...zone(true)}>
					<h3>Sell <span>{selling.length}</span></h3>
					{selling.map(card)}
					{!selling.length && <small>Drag here or select a player to sell</small>}
				</section>
				<section><h3>Out on loan <span>{away.length}</span></h3>
					{away.map(p => <div key={p.id}>{card(p)}<small>{p.loan?.replace('On loan at ', '')}</small></div>)}
				</section>
			</aside>
		</div>
		<dialog ref={addDialog} className="sp-dialog sp-search" aria-label="Add player" onClose={() => setAdding(false)}>
			<button onClick={() => addDialog.current?.close()}>Close</button>
			<h3>Sign for {seasonLabel(year)}</h3>
			<label>Position on pitch
				<select value={position} onChange={e => setPosition(e.target.value)}>
					<option value="">Player’s position</option>
					{Object.entries(roles).map(([name, list]) => <optgroup label={name} key={name}>
						{list.map(role => <option key={role}>{role}</option>)}
					</optgroup>)}
				</select>
			</label>
			{adding && <AddPlayer expanded club={club} position={position} rows={roster} years={years} index={years.indexOf(year)} add={add}/>}
		</dialog>
		<dialog ref={unknownDialog} className="sp-dialog" aria-label="Unknown contracts">
			<h3>Contract dates unavailable</h3>
			<p>These players are left out of the projection for {seasonLabel(year)}.</p>
			{unknown.map(p => <p key={p.id}>{p.position} · {p.name}</p>)}
			<button onClick={() => unknownDialog.current?.close()}>Close</button>
		</dialog>
		<dialog className="sp-dialog" ref={dialog} onClose={() => select(undefined)}>
			{selected && <>
				<div className="sp-info"><Details p={selected}/></div>
				{!selected.loan && <button className="cp-switch" onClick={() => move(selected)}>{selected.target ? 'Remove signing' : listed(selected) ? 'Return to pitch' : 'Move to Sell'}</button>}
				{selected.id > 0 && <a className="team-link" href={'/player/' + selected.id}>Profile</a>}
				<button onClick={() => dialog.current?.close()}>Close</button>
			</>}
		</dialog>
	</div>;
}
