import { useRef, useState, type DragEvent } from 'react';
import { useClubPlan, type Saved } from './useClubPlan.ts';

type Member = {
	id: number; name: string; position?: string; age?: number; ability?: number;
	deal?: { expiry: string; ends: string; wage: number }; loan?: string; term?: string;
};
type Group = { name: string; members: Member[] };
type Props = { club: number; account?: string; saved?: Saved; groups: Group[]; seasonEnd: number };

function contractSummary(p: Member) {
	const term = p.loan ? 'Parent contract' : 'Contract ends';
	return [p.loan, p.term, term + ' ' + (p.deal?.ends ?? 'unknown'),
		'Est. wage/wk ' + (p.deal ? '£' + p.deal.wage.toLocaleString('en-GB') : 'unknown')].filter(Boolean).join(' · ');
}

function Details({ p }: { p: Member }) {
	return <>
		<strong>{p.name}</strong>
		<span>{p.position ?? 'Position unknown'} · Age {p.age ?? '—'} · Ability {p.ability?.toFixed(1) ?? '—'}</span>
		{p.loan && <b>{p.loan}{p.term && ' · ' + p.term}</b>}
		<dl>
			<dt>{p.loan ? 'Parent contract' : 'Contract ends'}</dt><dd>{p.deal?.ends ?? '—'}</dd>
			<dt>Est. wage/wk</dt><dd>{p.deal ? '£' + p.deal.wage.toLocaleString('en-GB') : '—'}</dd>
		</dl>
		{p.loan && <small>Full wage estimate. Loan split unknown.</small>}
	</>;
}

export function SquadPitch({ club, account, saved, groups, seasonEnd }: Props) {
	const { plan, save, status, retry } = useClubPlan(club, account, saved);
	const dialog = useRef<HTMLDialogElement>(null);
	const [selected, select] = useState<Member>();
	const [preview, show] = useState<Member>();
	const [drag, dragging] = useState<Member>();
	const [over, highlight] = useState(false);
	const byGroup = (name: string) => groups.find(g => g.name === name)?.members ?? [];
	const listed = (p: Member) => !p.loan && plan[p.id]?.move === 'Sell';
	const away = byGroup('Out on loan');
	const selling = groups.flatMap(g => g.members.filter(listed));
	function move(p: Member) {
		if (p.loan) return;
		save({ ...plan, [p.id]: { ...plan[p.id], move: listed(p) ? 'Keep' : 'Sell' } });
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
			draggable={!p.loan} onDragStart={e => {
				e.dataTransfer.setData('text/plain', p.name);
				e.dataTransfer.effectAllowed = 'move';
				dragging(p);
			}} onDragEnd={() => { dragging(undefined); highlight(false); }}
			onMouseEnter={() => show(p)} onFocus={() => show(p)}
			onClick={() => { select(p); dialog.current?.showModal(); }}>
			<span><strong>{p.name.length > 15 ? p.name.split(' ').at(-1) : p.name}</strong><small>{p.position ?? '—'} · {p.age ?? '—'}{p.loan && !away.includes(p) && <b>Loan</b>}</small></span>
			<em>{p.ability?.toFixed(1) ?? '—'}</em>
		</button>;
	}
	function line(name: string, title = name) {
		const members = byGroup(name).filter(p => !listed(p));
		if (!members.length && name === 'Other positions') return null;
		return <section className="sp-line"><h3>{title} <span>{members.length}</span></h3>{members.map(card)}</section>;
	}
	return <div className="sp">
		<div className="sp-key">
			<span data-term="soon">Ends by Jun {seasonEnd}</span><span data-term="later">Beyond Jun {seasonEnd}</span>
			<span>Unknown</span><b>Loan in</b>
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
		<dialog className="sp-dialog" ref={dialog} onClose={() => select(undefined)}>
			{selected && <>
				<div className="sp-info"><Details p={selected}/></div>
				{!selected.loan && <button className="cp-switch" onClick={() => move(selected)}>{listed(selected) ? 'Return to pitch' : 'Move to Sell'}</button>}
				{selected.id > 0 && <a className="team-link" href={'/player/' + selected.id}>Profile</a>}
				<button onClick={() => dialog.current?.close()}>Close</button>
			</>}
		</dialog>
	</div>;
}
