import { Fragment, useRef, useState, type DragEvent, type MouseEvent, type ReactNode } from 'react';
import { PhonePitch, PhoneStrip, usePhone, type Chip, type Token } from './PhonePitch.tsx';
import { usePointerDrag } from './pointerDrag.ts';
import { useClubPlan, useTargetProfiles, type Saved } from './useClubPlan.ts';

import { AddPlayer } from './AddPlayer.tsx';
import { byRole, rankPlayers, pitch, retain, undoDeal, roles, seasonLabel, type Group, type Member } from './pitch.ts';
import type { Plan, Player } from './plan.ts';
import { DEFAULT_FORMATION, formationsFor, linesOf, slotsOf } from '../../../web/src/lib/xiPicker.ts';
import { FEE_SHARE, LOAN_SHARE, ageUnknown, notListed, registration, rulesFor, signingFee, spend, wageBill } from './squadRules.ts';
import { change as changeOf, COVER_SHARE, EMPTY, squadStrength } from './strength.ts';

type Props = { club: number; account?: string; saved?: Saved; groups: Group[]; seasonEnd: number; years: number[]; formation?: string | null; league?: number | null; canPlan?: boolean; offer?: { text: string; go: string; href: string } | null };

function contractSummary(p: Member) {
	const term = p.loan ? 'Parent contract' : 'Contract ends';
	return [p.loan, p.term, term + ' ' + (p.deal?.ends ?? 'unknown'),
		'Est. wage/wk ' + (p.deal?.wage != null ? '£' + p.deal.wage.toLocaleString('en-GB') : 'unknown')].filter(Boolean).join(' · ');
}

// The pitch shows one central midfield group. Cards keep the listed DM or CM.
const columns = [['LB', 'LWB', 'CB', 'RB', 'RWB'], ['CM'], ['LW', 'LM', 'AM', 'RM', 'RW'], ['ST']];
const shown = (role?: string) => role === 'DM' ? 'CM' : role;

// How many of each pitch position a formation starts. With a back three, the wide players of the
// next line are wing-backs; in a line of three behind a lone striker (4-2-3-1) they are wingers,
// as clubs list them.
export function needs(formation: string): Record<string, number> {
	const lines = linesOf(formation) ?? linesOf(DEFAULT_FORMATION)!;
	const out: Record<string, number> = {};
	const behindStriker = lines.length > 3 && lines.at(-1) === 1 && lines.at(-2) === 3;
	const firstOfThree = 1 + lines.slice(0, -2).reduce((a, b) => a + b, 0);
	slotsOf(formation).forEach((slot, i) => {
		const backThree = lines[0] === 3 && lines.length > 2 && i > 3 && i <= 3 + lines[1];
		const wingers = behindStriker && i >= firstOfThree && i < firstOfThree + 3;
		const role = backThree && slot.role === 'LM' ? 'LWB' : backThree && slot.role === 'RM' ? 'RWB'
			: wingers && slot.role === 'LM' ? 'LW' : wingers && slot.role === 'RM' ? 'RW' : shown(slot.role)!;
		out[role] = (out[role] ?? 0) + 1;
	});
	return out;
}
const formationKey = (club: number) => 'sp-formation-' + club;
function storedFormation(club: number) {
	try { return localStorage.getItem(formationKey(club)); } catch { return null; }
}

function score(p: Member) {
	if (p.locked) return 'Locked';
	return (p.ability?.toFixed(1) ?? '—');
}

const money = (n: number) => n >= 1e6 ? '£' + +(n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + 'm' : n >= 1000 ? '£' + Math.round(n / 1000) + 'k' : '£' + n;

const wage = (p: Member) => p.deal?.wage == null ? '£—'
	: p.deal.wage >= 1000 ? '£' + +(p.deal.wage / 1000).toFixed(1) + 'k' : '£' + p.deal.wage;

// This season so far, all his clubs. Projected seasons have none.
function season(p: Member) {
	if (p.minutes == null) return;
	return { minutes: p.minutes.toLocaleString('en-GB'), goals: p.goals ?? 0, assists: p.assists ?? 0 };
}

function starts(p: Member) {
	return p.starts != null && p.games ? p.starts + '/' + p.games + ' recent league starts' : undefined;
}

// The phone pitch's lines, strikers first (PhonePitch.tsx). It is drawn with the goalkeepers at the
// top, attacking down the screen, so a team's right side is on the screen's left.
const PHONE_BANDS = [['ST'], ['RW', 'RM', 'AM', 'LM', 'LW'], ['CM'], ['RWB', 'RB', 'CB', 'LB', 'LWB'], ['GK', 'Other']];
type Shown = 'ability' | 'wage' | 'contract' | 'age';
const monthYear = (expiry?: string) => {
	if (!expiry) return '—';
	const [y, m] = expiry.split('-').map(Number);
	return m ? new Date(y, m - 1, 1).toLocaleDateString('en-GB', { month: 'short' }) + ' ' + String(y).slice(2) : String(y);
};
const lock = <svg className="spm-lock" aria-label="Locked" width="9" height="10" viewBox="0 0 12 13" fill="currentColor"><path d="M2 5V4a4 4 0 0 1 8 0v1h1v8H1V5zm2 0h4V4a2 2 0 0 0-4 0z"/></svg>;

const flag = (p: Member) => p.flag && <img className="flag" src={`https://flagcdn.com/w40/${p.flag}.png`} alt="" loading="lazy" />;

function Details({ p }: { p: Member }) {
	return <>
		<strong>{p.name} {flag(p)}</strong>
		<span>{p.position ?? 'Position unknown'} · Age {p.age ?? '—'} · Ability {score(p)}</span>
		{p.cover?.length ? <span>Also plays {p.cover.join(' · ')}</span> : null}
		{starts(p) && <span>{starts(p)}</span>}
		{season(p) && <span>This season: {season(p)!.minutes} min · {season(p)!.goals} goals · {season(p)!.assists} assists</span>}
		{p.estimate && <small>{p.estimate}</small>}
		{p.target && <b>Planned signing{p.from && ' · ' + p.from}</b>}
		{p.loan && <b>{p.loan}{p.term && ' · ' + p.term}</b>}
		<dl>
			<dt>{p.loan ? 'Parent contract' : 'Contract ends'}</dt><dd>{p.deal?.ends ?? '—'}</dd>
			<dt>Est. wage/wk</dt><dd>{p.deal?.wage != null ? '£' + p.deal.wage.toLocaleString('en-GB') : '—'}</dd>
		</dl>
		{p.loan && <small>Full wage estimate. Loan split unknown.</small>}
	</>;
}

// A tap on the backdrop, outside the dialog's box, closes it, as on a phone sheet.
function closeOutside(e: MouseEvent<HTMLDialogElement>) {
	if (e.target !== e.currentTarget) return;
	const box = e.currentTarget.getBoundingClientRect();
	if (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom) e.currentTarget.close();
}
// The × of a phone bottom sheet (hidden on wider screens, where each dialog keeps its Close button).
const Shut = ({ to }: { to: { current: HTMLDialogElement | null } }) =>
	<button type="button" className="sp-close" aria-label="Close" onClick={() => to.current?.close()}>×</button>;

// Planning is for subscribers (owner, 2026-12-22): without canPlan the current season shows as it is,
// and any move, signing, extension or later season opens the offer instead
export function SquadPitch({ club, account, saved, groups, seasonEnd: firstEnd, years, formation: usual, league, canPlan = true, offer: way }: Props) {
	const [formation, setFormationState] = useState(() => {
		const kept = storedFormation(club);
		return linesOf(kept) ? kept! : linesOf(usual) ? usual! : DEFAULT_FORMATION;
	});
	function setFormation(f: string) {
		setFormationState(f);
		try { if (f === usual) localStorage.removeItem(formationKey(club)); else localStorage.setItem(formationKey(club), f); } catch { /* private mode */ }
	}
	const need = needs(formation);
	const planner = useClubPlan(club, canPlan ? account : undefined, canPlan ? saved : undefined);
	const offerDialog = useRef<HTMLDialogElement>(null);
	const offer = () => { dialog.current?.close(); offerDialog.current?.showModal(); };
	const plan: Plan = canPlan ? planner.plan : {};
	const save: (next: Plan) => void = canPlan ? planner.save : offer;
	const { status, retry } = planner;
	const dialog = useRef<HTMLDialogElement>(null);
	const [selected, select] = useState<Member>();
	const [preview, show] = useState<Member>();
	const [drag, dragging] = useState<Member>();
	const [over, highlight] = useState<string>();
	const current = firstEnd - 1;
	const [year, setYear] = useState(current);
	const seasonEnd = year + 1;
	const [profiles, setProfiles] = useTargetProfiles(plan);
	const { lines, selling, away, unknown, departures } = pitch(groups, plan, current, year, years, profiles);
	const [view, setView] = useState('position');
	const phone = usePhone();
	const [shownValue, setShownValue] = useState<Shown>('ability');
	const [list, setList] = useState<'sell' | 'away'>();
	const listDialog = useRef<HTMLDialogElement>(null);
	const menuDialog = useRef<HTMLDialogElement>(null);
	function showList(which: 'sell' | 'away') {
		setList(which);
		listDialog.current?.showModal();
	}
	const positions: Record<string, Member[]> = {};
	for (const [role, list] of Object.entries(byRole(lines, view === 'cover'))) {
		const group = positions[shown(role)!] ??= [];
		for (const p of list) if (!group.some(g => g.id === p.id)) group.push(p);
	}
	for (const list of Object.values(positions)) rankPlayers(list);
	const ranked = rankPlayers(Object.values(lines).flat());
	const rules = rulesFor(league);
	const onBooks = Object.values(lines).flat();
	const reg = registration(onBooks, rules, year);
	// The squad's scores, against the season before; this season's against the squad before the plan
	const strength = squadStrength(onBooks, need);
	const hiddenRatings = onBooks.some(p => p.locked);
	const beforePlan = year === current;
	const planned = Object.keys(plan).length > 0;
	const earlier = strength && (!beforePlan || planned)
		? squadStrength(Object.values(pitch(groups, beforePlan ? {} : plan, current, beforePlan ? current : year - 1, years, profiles).lines).flat(), need) : undefined;
	const versus = beforePlan ? 'before your moves' : seasonLabel(year - 1);
	const scores = strength && ([['Overall', 'overall'], ['Attack', 'attack'], ['Defence', 'defence']] as const).map(([name, key]) =>
		({ name, value: strength[key].toFixed(1), move: earlier && changeOf(strength[key], earlier[key]) }));
	const gaps = strength?.gaps ? `${strength.gaps} of the XI empty` : '';
	const scoreNote = `Worked out from the players' ability: the best XI for a ${formation} counts ${100 - COVER_SHARE * 100}%, the next XI ${COVER_SHARE * 100}%. Attack and Defence weight each position by how much it attacks or defends. An empty place counts as ${EMPTY}.`;
	const moved = (move?: { by: number; label: string }) => move && <i data-move={move.by > 0 ? 'up' : move.by < 0 ? 'down' : undefined}>{move.label}</i>;
	const bill = wageBill(onBooks.map(p => ({ wage: p.deal?.wage, loan: p.loan })));
	// Signings joining this season: planned buys, and loanees signed permanently (a fee to the
	// parent club while his contract there runs).
	const listedNow = groups.flatMap(g => g.members);
	const fees = Object.entries(plan).flatMap(([id, change]) => {
		if (change.move !== 'Buy' || (change.start ?? current) !== year) return [];
		if (change.added) {
			const profile = profiles.find(p => p.id === change.added!.id);
			return [signingFee(profile ?? { team: change.added.team }, year)];
		}
		const loanee = listedNow.find(p => p.id === Number(id) && p.loan);
		const deal = loanee?.deal;
		return loanee ? [signingFee({ team: 0, contract: deal?.expiry && deal.wage != null ? { club: 0, expiry: deal.expiry, wage: deal.wage } : null }, year)] : [];
	});
	const spent = spend(fees);
	const listed = (p: Member) => selling.some(row => row.id === p.id);
	const addDialog = useRef<HTMLDialogElement>(null);
	const dealsDialog = useRef<HTMLDialogElement>(null);
	const finalEnd = current + 3;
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
		if (p.retained) {
			save(undoDeal(plan, p.id));
		} else if (p.target) {
			const next = { ...plan };
			delete next[p.id];
			save(next);
		} else save({ ...plan, [p.id]: { ...plan[p.id], start: year, move: listed(p) ? 'Keep' : 'Sell' } });
		show(undefined);
		dialog.current?.close();
	}
	const isAway = (p: Member) => away.some(a => a.id === p.id);
	function reposition(p: Member, role: string) {
		const change = { ...plan[p.id], position: shown(p.position) === role ? p.position : role };
		if (listed(p)) Object.assign(change, { start: year, move: 'Keep' });
		save({ ...plan, [p.id]: change });
		show(undefined);
	}
	// 'sell' and 'pitch' switch a sale on and off. Any other key is a position on the pitch.
	function accepts(p: Member, key: string) {
		if (key === 'sell') return !p.loan && !p.retained && !p.target && !listed(p);
		if (key === 'pitch') return listed(p);
		return !isAway(p) && (listed(p) || shown(p.position) !== key);
	}
	function zone(key: string) {
		const enabled = drag && accepts(drag, key);
		return {
			'data-drop': enabled ? (over === key ? 'over' : 'ready') : undefined,
			onDragOver(e: DragEvent) {
				if (!enabled) return;
				e.preventDefault();
				e.stopPropagation();
				highlight(key);
			},
			onDragLeave(e: DragEvent) {
				if (enabled && !e.currentTarget.contains(e.relatedTarget as Node | null)) highlight(old => old === key ? undefined : old);
			},
			onDrop(e: DragEvent) {
				if (!enabled) return;
				e.preventDefault();
				e.stopPropagation();
				if (key === 'sell' || key === 'pitch') move(drag);
				else reposition(drag, key);
				dragging(undefined);
				highlight(undefined);
			}
		};
	}
	function card(p: Member, role?: string) {
		const secondary = role && role !== 'Other' && role !== shown(p.position);
		const expires = p.deal?.expiry;
		const stats = season(p);
		// A loan in runs to the end of this season, whatever the parent contract says.
		const loanIn = p.loan && !isAway(p);
		const state = loanIn ? 'soon' : !expires ? 'unknown' : expires.slice(0, 7) <= seasonEnd + '-06' ? 'soon' : 'later';
		const removable = !!(p.target || p.retained) && !isAway(p);
		const button = <button type="button" key={p.id} className="sp-card" data-term={state} data-cover={secondary || undefined}
			title={[p.name, p.position, ...(p.cover ?? []), starts(p), p.estimate, contractSummary(p), stats && `This season ${stats.minutes} min, ${stats.goals} goals, ${stats.assists} assists`].filter(Boolean).join(' · ')}
			aria-label={[p.name, p.position, 'Age ' + (p.age ?? 'unknown'), ...(p.cover ?? []), starts(p), 'Ability ' + score(p), p.estimate, contractSummary(p), stats && `This season ${stats.minutes} minutes, ${stats.goals} goals, ${stats.assists} assists`].filter(Boolean).join(', ')}
			draggable={!isAway(p)} onDragStart={e => {
				e.dataTransfer.setData('text/plain', p.name);
				e.dataTransfer.effectAllowed = 'move';
				// Changing the layout inside dragstart can cancel the drag in Chrome.
				setTimeout(() => dragging(p));
			}} onDragEnd={() => { setTimeout(() => dragging(undefined)); highlight(undefined); }}
			onMouseEnter={() => show(p)} onFocus={() => show(p)}
			onClick={() => { select(p); dialog.current?.showModal(); }}>
			<span><strong>{p.name.length > 15 ? p.name.split(' ').at(-1) : p.name} {flag(p)}</strong><small>{secondary ? '↳ ' : ''}{p.position ?? '—'}{!secondary && !!p.cover?.length && '+'} · {p.age ?? '—'}
					{p.position === 'GK' && !p.loan && p.starts != null && <span className="sp-starts">{p.starts}/{p.games} starts</span>}
					</small></span>
			{/* Badges sit under the ability, so every card keeps one height. */}
			<span className="sp-score"><em>{p.locked ? <svg aria-label="Locked" width="12" height="13" viewBox="0 0 12 13" fill="currentColor"><path d="M2 5V4a4 4 0 0 1 8 0v1h1v8H1V5zm2 0h4V4a2 2 0 0 0-4 0z"/></svg> : score(p)}</em>
				{(p.target || p.retained) && <b className="sp-buy" title={p.retained === 'Renew' ? 'Contract extended' : undefined}>{p.retained === 'Renew' ? 'Ext' : 'Buy'}</b>}
				{p.loan && !away.includes(p) && <b>Loan</b>}</span>
			<small className="sp-stats">{wage(p)}/wk{stats && <span className="sp-played"> · {stats.minutes}′ · {stats.goals}G&nbsp;{stats.assists}A</span>}</small>
		</button>;
		if (!removable) return button;
		const what = p.retained === 'Renew' ? 'Undo extension' : 'Remove signing';
		return <div className="sp-wrap" key={p.id}>{button}
			<button type="button" className="sp-x" aria-label={what + ' · ' + p.name} title={what} onClick={() => move(p)}>×</button>
		</div>;
	}
	function column(keys: string[]) {
		return <div className="sp-column" key={keys.join()}>{keys.map(role => {
			const list = positions[role] ?? [];
			const open = drag && role !== 'Other' && view !== 'ability';
			const starters = need[role] ?? 0;
			if (!list.length && !open && !starters) return null;
			const unused = role !== 'Other' && !starters;
			return <section key={role} className="sp-line" data-unused={unused || undefined}
				title={unused ? `Not in a ${formation}` : role === 'Other' ? undefined : `${starters} in a ${formation}, ${list.length} in the squad`}
				{...(role === 'Other' ? {} : zone(role))}>
				<h3>{role} <span>{list.length}</span>{!!starters && <small className="sp-need" data-short={list.length < starters || undefined}>XI {starters}</small>}</h3>
				{list.map(p => card(p, role))}
				{!list.length && <small className="sp-empty"><span className="sp-drop">Drop here</span><span className="sp-tap">No one yet · tap a player to move him here</span></small>}
			</section>;
		})}</div>;
	}
	// The phone: the whole squad on one screen (PhonePitch.tsx). Every token can be dragged by finger
	// to another position or onto Sell; a tap opens the player's sheet.
	const everyone = [...Object.values(lines).flat(), ...selling, ...away];
	const find = (id: string) => everyone.find(p => String(p.id) === id);
	const finger = usePointerDrag({
		canDrag: id => { const p = find(id); return !!p && !isAway(p); },
		onDrop(id, target) {
			const p = find(id);
			if (!p || !accepts(p, target)) return;
			if (target === 'sell') move(p);
			else reposition(p, target);
		}
	});
	const held = finger.dragging ? find(finger.dragging) : undefined;
	function open(p: Member) {
		listDialog.current?.close();
		select(p);
		dialog.current?.showModal();
	}
	function token(p: Member, role?: string, depth?: boolean): Token {
		const loanIn = p.loan && !isAway(p);
		const expires = p.deal?.expiry;
		const term = loanIn ? 'soon' : !expires ? 'unknown' : expires.slice(0, 7) <= seasonEnd + '-06' ? 'soon' : 'later';
		const value = shownValue === 'wage' ? wage(p) : shownValue === 'age' ? p.age ?? '—'
			: shownValue === 'contract' ? (loanIn ? 'Loan' : monthYear(expires))
			: p.locked ? lock : score(p);
		return {
			id: p.id, name: p.name, value, term, depth, cover: !!role && role !== 'Other' && role !== shown(p.position),
			badge: p.retained === 'Renew' ? 'Ext' : p.target || p.retained ? 'Buy' : loanIn ? 'L' : undefined,
			fixed: isAway(p),
			aria: [p.name, p.position, 'Age ' + (p.age ?? 'unknown'), 'Ability ' + score(p), contractSummary(p)].filter(Boolean).join(', ')
		};
	}
	function phoneView(sheets: ReactNode) {
		const groups: Record<string, Token[]> = {};
		if (view === 'ability') groups.All = ranked.map(p => token(p));
		else for (const [role, list] of Object.entries(positions)) groups[role] = list.map((p, i) => token(p, role, i >= (need[role] ?? 0)));
		const chips: Chip[] = [
			{ key: 'sell', label: 'Sell', count: selling.length, drop: true, accept: !!held && accepts(held, 'sell'), tone: 'sell', tap: () => showList('sell') },
			{ key: 'away', label: 'Out on loan', count: away.length, tone: 'away', tap: () => showList('away') },
			...departures.length ? [{ key: 'deals', label: 'Expiring', count: departures.length, tone: 'note' as const, tap: () => dealsDialog.current?.showModal() }] : [],
			...unknown.length ? [{ key: 'unknown', label: 'Unknown', count: unknown.length, tone: 'note' as const, tap: () => unknownDialog.current?.showModal() }] : []
		];
		const saving = !canPlan ? <a href="/account?view=subscribe">Planning: subscribers</a> : status === 'saving' ? 'Saving…'
			: status === 'failed' ? <>Unsaved {account && <button onClick={retry}>Retry</button>}</>
			: status === 'conflict' ? 'Unsaved · reload' : status === 'expired' ? 'Unsaved · sign in' : account ? 'Saved' : 'On this device';
		const shownList = list === 'sell' ? selling : list === 'away' ? away : [];
		return <div className="sp spm" data-dragging={held ? true : undefined}>
			<div className="spm-bar">
				<div role="group" aria-label="Season">{[current, current + 1, current + 2].map(y =>
					<button key={y} aria-pressed={year === y} aria-label={seasonLabel(y) + (!canPlan && y !== current ? ', for subscribers' : '')}
						onClick={() => { if (!canPlan && y !== current) { offer(); return; } setYear(y); }}>{String(y).slice(2)}/{String(y + 1).slice(2)}{!canPlan && y !== current && lock}</button>)}</div>
				<select aria-label="Shown on each player" value={shownValue} onChange={e => setShownValue(e.target.value as Shown)}>
					<option value="ability">Ability</option>
					<option value="wage">Wage</option>
					<option value="contract">Contract</option>
					<option value="age">Age</option>
				</select>
				<button className="spm-more" aria-label="Squad settings" onClick={() => menuDialog.current?.showModal()}>⋯</button>
			</div>
			<div className="spm-sum" role="status" data-alert={(canPlan && status !== 'ready') || undefined}>
				<span><b>{onBooks.length}</b> players</span>
				<span data-over={reg.listOver || undefined}>{rules.listMax != null ? <>List <b>{reg.listed}/{rules.listMax}</b>{reg.unknown > 0 && <small title={ageUnknown(reg)}> +{reg.unknown}?</small>}</> : <>Loans <b>{reg.loans}</b></>}</span>
				<span><b>~{money(bill.weekly)}</b>/wk</span>
				{canPlan && <span className="spm-save">{saving}</span>}
			</div>
			{scores ? <div className="spm-sum sp-scores" role="group" aria-label={`Squad scores for ${seasonLabel(year)}${earlier ? ', change from ' + versus : ''}`}>
				{scores.map(s => <span key={s.name} title={s.name}>{s.name === 'Overall' ? s.name : s.name.slice(0, 3)} <b>{s.value}</b>{moved(s.move)}</span>)}
				{gaps && <span className="spm-save" data-over title={gaps}><b>{strength!.gaps} empty</b></span>}
			</div> : hiddenRatings && <div className="spm-sum"><a href="/account?view=subscribe">Squad scores: subscribers</a></div>}
			<PhonePitch bands={view === 'ability' ? [['All']] : PHONE_BANDS} groups={groups} need={view === 'ability' ? {} : need}
				label={role => role === 'All' ? 'By ability' : role} tap={id => { const p = find(String(id)); if (p) open(p); }}
				drag={id => finger.dragProps(String(id))} dragging={!!held} accepts={role => !!held && role !== 'All' && role !== 'Other' && accepts(held, role)} />
			<PhoneStrip chips={chips} dragging={!!held} />
			<dialog ref={listDialog} className="sp-dialog spm-list" aria-labelledby="spm-list-heading" onClick={closeOutside}>
				<Shut to={listDialog}/>
				<h3 id="spm-list-heading">{list === 'sell' ? 'Sell' : 'Out on loan'} · {shownList.length}</h3>
				{!shownList.length && <p>{list === 'sell' ? 'No one yet. Drag a player onto Sell, or tap one and choose Move to Sell.' : 'No one out on loan.'}</p>}
				{shownList.map(p => <button key={p.id} className="spm-row" onClick={() => open(p)}>
					<strong>{p.name} {flag(p)}</strong>
					<small>{p.position ?? '—'} · Age {p.age ?? '—'} · {p.locked ? 'Locked' : 'Ability ' + score(p)} · {wage(p)}/wk{list === 'away' && p.loan && ' · ' + p.loan.replace('On loan at ', 'at ')}</small>
				</button>)}
			</dialog>
			<dialog ref={menuDialog} className="sp-dialog spm-menu" aria-labelledby="spm-menu-heading" onClick={closeOutside}>
				<Shut to={menuDialog}/>
				<h3 id="spm-menu-heading">Squad · {seasonLabel(year)}</h3>
				<label>Formation
					<select value={formation} onChange={e => setFormation(e.target.value)}>
						{formationsFor(usual).map(f => <option key={f} value={f}>{f}{f === usual ? ' (usual)' : ''}</option>)}
					</select>
				</label>
				<label>Show
					<select value={view} onChange={e => setView(e.target.value)}>
						<option value="position">By position</option>
						<option value="cover">All positions (cover)</option>
						<option value="ability">By ability</option>
					</select>
				</label>
				<div className="spm-buttons">
					<button className="sp-new" onClick={() => {
						menuDialog.current?.close();
						if (!canPlan) { offer(); return; }
						setPosition(selling.at(-1)?.position ?? '');
						setAdding(true);
						addDialog.current?.showModal();
					}}>+ Sign a player</button>
					{departures.length > 0 && <button onClick={() => { menuDialog.current?.close(); dealsDialog.current?.showModal(); }}>Expiring contracts &amp; loans ({departures.length})</button>}
					{unknown.length > 0 && <button onClick={() => { menuDialog.current?.close(); unknownDialog.current?.showModal(); }}>Unknown contracts ({unknown.length})</button>}
				</div>
				<dl className="spm-facts">
					{scores?.map(s => <Fragment key={s.name}><dt>{s.name}</dt><dd className="sp-scores">{s.value}{moved(s.move)}</dd></Fragment>)}
					{gaps && <><dt>Best XI</dt><dd data-over>{gaps}</dd></>}
					<dt>Players</dt><dd>{onBooks.length}</dd>
					{rules.listMax != null && <><dt>{rules.name} squad list{notListed(reg) && <small>{notListed(reg)}</small>}</dt><dd data-over={reg.listOver || undefined}>{reg.listed}/{rules.listMax} {ageUnknown(reg)}</dd></>}
					<dt>Loans in</dt><dd data-over={reg.loansOver || undefined}>{reg.loans}{rules.loansMax != null && '/' + rules.loansMax}</dd>
					<dt>Wage bill</dt><dd>~{money(bill.weekly)}/wk · {money(bill.yearly)} a year{bill.guessed > 0 && ` · ${bill.guessed} guessed`}</dd>
					{spent.signings > 0 && <><dt>Signings</dt><dd>{spent.total ? '~' + money(spent.total) : '£0'} · {spent.free}/{spent.signings} free</dd></>}
				</dl>
				{scores && <p className="spm-help">{earlier && `Score changes are from ${versus}. `}{scoreNote}</p>}
				<div className="spm-key">
					<span data-term="soon">Ends or loan ends by Jun {seasonEnd}</span><span data-term="later">Beyond Jun {seasonEnd}</span><span>Unknown</span>
					<span className="spm-depth">Paler: beyond the {formation} XI</span>
					{year !== current && <span className="spm-plain">Projected · July {year}</span>}
				</div>
				<p className="spm-help">{usual ? `Usually plays ${usual}. ` : ''}Hold a player, then drag him to another position or onto Sell. Tap him for details.</p>
				<div className="spm-links">
					<a className="team-link" href={'/club/' + club + '/planner?list=true'}>Contracts list</a>
					<a className="team-link" href="/club-planner?change=true">Change club</a>
				</div>
				<div className="sp-actions"><button onClick={() => menuDialog.current?.close()}>Done</button></div>
			</dialog>
			{sheets}
		</div>;
	}
	const sheets = <>
		<dialog ref={offerDialog} className="sp-dialog" aria-labelledby="sp-offer-heading" onClick={closeOutside}>
			<Shut to={offerDialog}/>
			<h3 id="sp-offer-heading">Planning is for subscribers</h3>
			<p>Subscribers plan signings, sales and new contracts, see the squad two seasons ahead with each player's projected ability, and see every player's rating. The current squad, contracts and wages stay free.</p>
			{way && way.go !== 'What subscribers get' && <p><b>{way.text}</b></p>}
			<div className="sp-actions">
				<a className="cp-switch" href={way?.href ?? '/account?view=subscribe'} onClick={() => offerDialog.current?.close()}>{way?.go ?? 'What subscribers get'}</a>
				<button className="sp-shut" onClick={() => offerDialog.current?.close()}>Close</button>
			</div>
		</dialog>
		<dialog ref={addDialog} className="sp-dialog sp-search" aria-label="Add player" onClose={() => setAdding(false)} onClick={closeOutside}>
			<Shut to={addDialog}/>
			<button className="sp-shut" onClick={() => addDialog.current?.close()}>Close</button>
			<h3>Sign for {seasonLabel(year)}</h3>
			<label>Position on pitch
				<select value={position} onChange={e => setPosition(e.target.value)}>
					<option value="">Player’s position</option>
					{Object.entries(roles).map(([name, list]) => <optgroup label={name} key={name}>
						{list.map(role => <option key={role}>{role}</option>)}
					</optgroup>)}
				</select>
			</label>
			{adding && <AddPlayer expanded club={club} position={position} rows={roster} years={years} index={years.indexOf(year)} season={year} add={add}/>}
		</dialog>
		<dialog ref={dealsDialog} className="sp-dialog sp-deals" aria-labelledby="sp-deals-heading" onClick={closeOutside}>
			<Shut to={dealsDialog}/>
			<h3 id="sp-deals-heading">Expiring contracts &amp; loans · {seasonLabel(year - 1)}</h3>
			<p>Keep players for {seasonLabel(year)}. New deals run to June {finalEnd} in your plan.</p>
			{departures.map(departure => {
				const { player: p, loan, end, planned } = departure;
				const action = planned ? 'Undo' : loan ? 'Sign permanently' : 'Extend contract';
				return <div className="sp-deal" key={p.id}>
					<div><strong>{p.name}</strong> · {p.position ?? '—'}
						<small>{loan ? p.loan : 'Contract ended ' + end}</small>
						{planned && <small role="status">{loan ? 'Signed' : 'Extended'} to {planned}</small>}
					</div>
					<button aria-label={action + ' · ' + p.name} onClick={() => {
						save(planned ? undoDeal(plan, p.id) : retain(plan, departure, year, finalEnd));
						show(undefined);
					}}>{action}</button>
				</div>;
			})}
			<div className="sp-actions"><button onClick={() => dealsDialog.current?.close()}>Done</button></div>
		</dialog>
		<dialog ref={unknownDialog} className="sp-dialog" aria-label="Unknown contracts" onClick={closeOutside}>
			<Shut to={unknownDialog}/>
			<h3>Contract dates unavailable</h3>
			<p>These players are left out of the projection for {seasonLabel(year)}.</p>
			{unknown.map(p => <p key={p.id}>{p.position} · {p.name}</p>)}
			<button className="sp-shut" onClick={() => unknownDialog.current?.close()}>Close</button>
		</dialog>
		<dialog className="sp-dialog" ref={dialog} onClose={() => select(undefined)} onClick={closeOutside}>
			{selected && <>
				<Shut to={dialog}/>
				<div className="sp-info"><Details p={selected}/></div>
				{!isAway(selected) && <label className="sp-move">Position
					<select value={listed(selected) ? '' : selected.position ?? ''} onChange={e => {
						reposition(selected, e.target.value);
						dialog.current?.close();
					}}>
						{(listed(selected) || !selected.position) && <option value="" disabled>{listed(selected) ? 'Selling · choose to keep' : 'Choose position'}</option>}
						{Object.entries(roles).map(([name, list]) => <optgroup label={name} key={name}>
							{list.map(role => <option key={role}>{role}</option>)}
						</optgroup>)}
					</select>
				</label>}
				<div className="sp-actions">
					{!selected.loan && <button className="cp-switch" onClick={() => move(selected)}>{selected.retained === 'Renew' ? 'Undo extension' : selected.retained || selected.target ? 'Remove signing' : listed(selected) ? 'Return to pitch' : 'Move to Sell'}</button>}
					{selected.id > 0 && <a className="team-link" href={'/player/' + selected.id}>Profile</a>}
					<button className="sp-shut" onClick={() => dialog.current?.close()}>Close</button>
				</div>
			</>}
		</dialog>
	</>;
	if (phone) return phoneView(sheets);
	return <div className="sp">
		<div className="sp-tools">
			<label className="sp-formation">Formation
				<select value={formation} onChange={e => { setFormation(e.target.value); show(undefined); }}>
					{formationsFor(usual).map(f => <option key={f} value={f}>{f}{f === usual ? ' (usual)' : ''}</option>)}
				</select>
			</label>
			<div role="group" aria-label="Season">{[current, current + 1, current + 2].map(y =>
				<button key={y} aria-pressed={year === y} title={!canPlan && y !== current ? 'For subscribers' : undefined}
					onClick={() => { if (!canPlan && y !== current) { offer(); return; } setYear(y); show(undefined); }}>{seasonLabel(y)}{!canPlan && y !== current && ' 🔒'}</button>)}</div>
			<select aria-label="Squad view" value={view} onChange={e => { setView(e.target.value); show(undefined); }}>
				<option value="position">By position</option>
				<option value="cover">All positions</option>
				<option value="ability">By ability</option>
			</select>
			{departures.length > 0 && <button onClick={() => dealsDialog.current?.showModal()}>
				Expiring contracts &amp; loans ({departures.length})
			</button>}
			{unknown.length > 0 && <button onClick={() => unknownDialog.current?.showModal()}>Unknown contracts ({unknown.length})</button>}
			<button className="sp-new" onClick={() => {
				if (!canPlan) { offer(); return; }
				setPosition(selling.at(-1)?.position ?? '');
				setAdding(true);
				addDialog.current?.showModal();
			}}>+ Add player</button>
		</div>
		<div className="sp-season" aria-label={'Squad for ' + seasonLabel(year)}>
			{rules.listMax != null && <span data-over={reg.listOver || undefined}
				title={`The ${rules.name} squad list leaves out under-21s (born in ${year - 21} or later)${rules.keepersFree ? ' and goalkeepers' : ''}${rules.loansCount ? ', but not under-21 loanees' : ''}.${reg.unknown ? ` ${reg.unknown} more may need a place: we don't have their ages.` : ''} ${rules.loansNote}`}>
				Squad list <b>{reg.listed}/{rules.listMax}</b> {ageUnknown(reg)}{notListed(reg) && <small> · {notListed(reg)}</small>}</span>}
			<span data-over={reg.loansOver || undefined} title={rules.loansNote}>Loans <b>{reg.loans}{rules.loansMax != null && '/' + rules.loansMax}</b></span>
			<span title={`Weekly wages of the squad on the pitch. Loanees at ${LOAN_SHARE * 100}% of their wage; ${bill.guessed} of ${bill.total} wages guessed (loan shares and unknown wages at the squad median). Extended contracts keep their last wage.`}>
				Wage bill <b>~{money(bill.weekly)}/wk</b> · {money(bill.yearly)} a year{bill.guessed > 0 && <small> · {bill.guessed} guessed</small>}</span>
			{spent.signings > 0 && <span data-over={spent.total > 0 || undefined}
				title={`Fees for this season's ${spent.signings} signing${spent.signings === 1 ? '' : 's'}: ${spent.free} free. A fee is a rough guess, ${FEE_SHARE * 100}% of his wages for the rest of his contract${spent.unknown ? `; ${spent.unknown} unknown (no contract found)` : ''}.`}>
				Signings <b>{spent.total ? '~' + money(spent.total) : '£0'}</b> · {spent.free}/{spent.signings} free{spent.unknown > 0 && <small> · {spent.unknown} fee unknown</small>}</span>}
		</div>
		{scores ? <div className="sp-season sp-scores" role="group" aria-label={'Squad scores for ' + seasonLabel(year)} title={scoreNote}>
			{scores.map(s => <span key={s.name}>{s.name} <b>{s.value}</b>{moved(s.move)}</span>)}
			{earlier && <small>change from {versus}</small>}
			{gaps && <span data-over><b>{gaps}</b></span>}
		</div> : hiddenRatings && <div className="sp-season"><a href="/account?view=subscribe">Squad scores: subscribers</a></div>}
		<div className="sp-key">
			<span data-term="soon">Ends or loan ends by Jun {seasonEnd}</span><span data-term="later">Beyond Jun {seasonEnd}</span>
			<span>Unknown</span>{year === current ? <b>Loan in</b> : <strong>Projected · July {year}</strong>}
			<small>+ Cover</small>
			<div role="status" data-alert={(canPlan && status !== "ready") || undefined}>{!canPlan ? <a href="/account?view=subscribe">Planning: subscribers</a> : status === 'saving' ? 'Saving…' : status === 'failed' ? <>Unsaved {account && <button onClick={retry}>Retry</button>}</>
				: status === 'conflict' ? 'Unsaved · reload to update' : status === 'expired' ? 'Unsaved · sign in again'
				: account ? 'Account plan' : 'Saved on this device'}</div>
		</div>
		<div className="sp-board">
			<div className="sp-field" data-view={view} {...zone('pitch')}>
				<svg viewBox="0 0 1000 700" preserveAspectRatio="none" aria-hidden="true">
					<path d="M1 1H999V699H1Z M500 1V699 M1 142H160V558H1 M1 255H55V445H1 M160 270Q240 350 160 430 M999 142H840V558H999 M999 255H945V445H999 M840 270Q760 350 840 430"/>
					<circle cx="500" cy="350" r="94"/><circle cx="500" cy="350" r="4"/>
				</svg>
				{view === 'ability' ? <div className="sp-ranked">{ranked.map(p => card(p))}</div> : <>
					<div className="sp-first">{column(['GK', 'Other'])}</div>
					{columns.map(column)}
				</>}
			</div>
			<aside className="sp-side">
				<div className="sp-info">{preview ? <Details p={preview}/> : <>
					<strong>Squad guide</strong>
					<span>Position · Age <em>Ability</em></span>
					{usual ? `Usually plays ${usual}. ` : ''}XI shows how many each position starts in a {formation}. Drag a player onto a position to move him. All positions shows cover from recent starts and your plan. ↳ marks a second position.
					<small>Lock = subscriber rating · — unavailable</small>
				</>}</div>
				<section className="sp-sell" {...zone('sell')}>
					<h3>Sell <span>{selling.length}</span></h3>
					{selling.map(p => card(p))}
					{!selling.length && <small>Drag a player here, or tap one and choose Move to Sell</small>}
				</section>
				<section><h3>Out on loan <span>{away.length}</span></h3>
					{away.map(p => <div key={p.id}>{card(p)}<small>{p.loan?.replace('On loan at ', '')}</small></div>)}
				</section>
			</aside>
		</div>
		{sheets}
	</div>;
}
