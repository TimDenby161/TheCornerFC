import { Fragment, useEffect, useRef, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { AddPlayer } from './AddPlayer.tsx';
import { ElevenPitch, listOf, ListPitch, LISTS, placeIn, PLACES, PlanPitch, PositionPitch, shortNames, spotOf, type Cell, type Column, type Spot, type Token } from './PlanPitch.tsx';
import { byRole, rankPlayers, pitch, retain, stay, traffic, undoDeal, roles, seasonLabel, type Group, type Member } from './pitch.ts';
import type { Plan, Player } from './plan.ts';
import { usePointerDrag } from './pointerDrag.ts';
import { FEE_SHARE, LOAN_SHARE, ageUnknown, notListed, registration, rulesFor, signingFee, spend, wageBill } from './squadRules.ts';
import { change as changeOf, COVER_SHARE, EMPTY, squadStrength } from './strength.ts';
import { useClubPlan, useTargetProfiles, type Saved } from './useClubPlan.ts';
import { flow, happens, needsWindow, steps, windowBrief, windowLabel, type Step } from './windows.ts';
import { DEFAULT_FORMATION, formationsFor, linesOf, slotsOf } from '../../../web/src/lib/xiPicker.ts';

type Offer = { text: string; go: string; href: string };
type Props = { club: number; name?: string; account?: string; saved?: Saved; groups: Group[]; seasonEnd: number; years: number[]; formation?: string | null; league?: number | null; canPlan?: boolean; offer?: Offer | null };

// The pitch shows one central midfield group. A player's card keeps the listed DM or CM.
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
// A phone has the eight lists where a computer has the pitch: the width planner.css changes at
const PHONE = '(max-width: 640px)';
const usePhone = () => useSyncExternalStore(tell => { const m = matchMedia(PHONE); m.addEventListener('change', tell); return () => m.removeEventListener('change', tell); }, () => matchMedia(PHONE).matches, () => false);
const formationKey = (club: number) => 'sp-formation-' + club;
function storedFormation(club: number) {
	try { return localStorage.getItem(formationKey(club)); } catch { return null; }
}

const money = (n: number) => n >= 1e6 ? '£' + +(n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + 'm' : n >= 1000 ? '£' + +(n / 1000).toFixed(n >= 1e4 ? 0 : 1) + 'k' : '£' + n;
const wage = (p: Member) => p.deal?.wage == null ? '£–' : money(p.deal.wage);
const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`;
const SEASONS = 5;
type Shown = 'ability' | 'contract' | 'wages' | 'age';
const SHOWN: [Shown, string][] = [['ability', 'Ability'], ['contract', 'Contract'], ['wages', 'Wages'], ['age', 'Age']];
type Panel = { id: number } | { ask: string } | undefined;

const Lock = () => <svg className="pn-lock" role="img" aria-label="For subscribers" viewBox="0 0 12 13" fill="currentColor"><path d="M2 5V4a4 4 0 0 1 8 0v1h1v8H1V5zm2 0h4V4a2 2 0 0 0-4 0z"/></svg>;
const flag = (p: Member) => p.flag && <img className="flag" src={`https://flagcdn.com/w40/${p.flag}.png`} alt="" loading="lazy" />;

// A tap on the backdrop, outside the dialog's box, closes it, as on a phone sheet.
function closeOutside(e: MouseEvent<HTMLDialogElement>) {
	if (e.target !== e.currentTarget) return;
	const box = e.currentTarget.getBoundingClientRect();
	if (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom) e.currentTarget.close();
}
function Sheet({ to, title, onClose, children }: { to: { current: HTMLDialogElement | null }; title: ReactNode; onClose?: () => void; children: ReactNode }) {
	return <dialog ref={to} className="pn-sheet" aria-label={typeof title === 'string' ? title : undefined} onClick={closeOutside} onClose={onClose}>
		<div className="pn-sheet-h"><h3>{title}</h3><button type="button" className="pn-x" aria-label="Close" onClick={() => to.current?.close()}>×</button></div>
		{children}
	</dialog>;
}

// Planning is for subscribers (owner, 2026-12-22). A visitor without it sees the squad, its deals and
// wages, and who is left after each transfer window of the next five seasons (owner, 2026-12-29;
// January and summer apart, 2026-12-31); selling, signing, new
// deals and loans open the offer instead.
export function SquadPitch({ club, name = 'your club', account, saved, groups, seasonEnd: firstEnd, years, formation: usual, league, canPlan = true, offer: way }: Props) {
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
	const plan: Plan = canPlan ? planner.plan : {};
	const { status, retry } = planner;
	const [panel, setPanel] = useState<Panel>();
	const [shownValue, setShownValue] = useState<Shown>(() => groups.some(g => g.members.some(p => p.locked)) ? 'contract' : 'ability');
	const [view, setView] = useState('eleven');
	const [role, setRole] = useState<string>();   // the position opened from the pitch
	const byList = usePhone() && view === 'eleven';
	const current = firstEnd - 1;
	const [windows] = useState(() => steps(new Date(), current, SEASONS));
	const [stepNo, setStepNo] = useState(0);
	const step = windows[stepNo], today = !!step.today, first = windows[1].at;
	// a move made on today's squad is for the next window
	const when = today ? first : step.at;
	const year = Math.floor(step.at);
	// the window shown is kept in sight in its row
	const strip = useRef<HTMLDivElement>(null);
	useEffect(() => {
		const row = strip.current, on = row?.children[stepNo] as HTMLElement | undefined;
		if (row && on) row.scrollLeft = on.offsetLeft - row.offsetLeft - (row.clientWidth - on.offsetWidth) / 2;
	}, [stepNo]);
	const showWhen = () => { if (today) setStepNo(1); };
	const seasonEnd = year + 1;
	const [profiles, setProfiles] = useTargetProfiles(plan);
	const [list, setList] = useState<'sell' | 'away'>('sell');
	const [position, setPosition] = useState('');
	const [adding, setAdding] = useState(false);
	const listSheet = useRef<HTMLDialogElement>(null), menuSheet = useRef<HTMLDialogElement>(null), addSheet = useRef<HTMLDialogElement>(null),
		dealsSheet = useRef<HTMLDialogElement>(null), dealSheet = useRef<HTMLDialogElement>(null), moreSheet = useRef<HTMLDialogElement>(null);
	const sheets = [listSheet, menuSheet, addSheet, dealsSheet, dealSheet, moreSheet];
	// the ⋯ button stands in the club's bar, which the server draws
	const [bar, setBar] = useState<HTMLElement | null>(null);
	useEffect(() => setBar(document.getElementById('pn-more')), []);

	const at = (s: Step, p = plan) => pitch(groups, p, current, s.at, years, profiles, { first, today: s.today });
	const squads = windows.map(s => at(s));
	const moves = squads.map((s, i) => i ? traffic(squads[i - 1], s) : { arrivals: [], exits: [] });
	const { lines, selling, away, unknown, departures, gone } = squads[stepNo];
	const { arrivals, exits } = moves[stepNo];
	const onBooks = Object.values(lines).flat();
	const everyone = [...onBooks, ...selling, ...away, ...unknown, ...gone];
	const find = (id?: number) => everyone.find(p => p.id === id);
	const selected = panel && 'id' in panel ? find(panel.id) : undefined;
	const names = shortNames(everyone);

	const trial = !!way && way.go !== 'What subscribers get';
	const goText = trial ? `Plan ${name}: 7 days free` : 'What subscribers get';
	const goHref = way?.href ?? '/account?view=subscribe';
	function ask(what: string) {
		for (const s of sheets) s.current?.close();
		setPanel({ ask: what });
	}
	// every change goes through here: without a subscription it opens the offer
	function save(next: () => Plan, what: string) {
		if (!canPlan) { ask(what); return; }
		planner.save(next());
	}
	const isAway = (p: Member) => away.some(a => a.id === p.id);
	const listed = (p: Member) => selling.some(row => row.id === p.id);
	const isGone = (p: Member) => gone.some(row => row.id === p.id);
	// a sale or a loan planned for a window after the one shown
	const leaves = (p: Member) => {
		const change = plan[p.id];
		return !p.target && change && !change.added && needsWindow(change) && (today || happens(change, current, first) > step.at) ? happens(change, current, first) : undefined;
	};

	function sell(p: Member) {
		save(() => {
			if (!p.target) return listed(p) ? stay(plan, p.id) : { ...plan, [p.id]: { ...plan[p.id], start: when, move: 'Sell' } };
			const next = { ...plan };
			delete next[p.id];
			return next;
		}, 'Sell a player');
		if (canPlan) showWhen();
	}
	function lend(p: Member) {
		save(() => p.lent ? stay(plan, p.id) : { ...plan, [p.id]: { ...plan[p.id], start: when, move: 'Loan out' } }, 'Send him out on loan');
		if (canPlan) showWhen();
	}
	// a player borrowed this season, signed for good from next
	function keepLoan(p: Member) {
		const from = Math.max(Math.ceil(step.at), current + 1);
		save(() => p.retained ? undoDeal(plan, p.id) : retain(plan, { player: p, loan: true }, from, from + 3), 'Sign him for good');
	}
	function reposition(p: Member, role: string) {
		save(() => {
			const base = listed(p) || p.lent ? stay(plan, p.id)[p.id] : plan[p.id];
			return { ...plan, [p.id]: { ...base, position: shown(p.position) === role ? p.position : role } };
		}, 'Move a player');
		if (canPlan) setRole(open => open && role);
	}
	const count = (role: string) => onBooks.filter(p => shown(p.position) === role).length;
	function openSign(asked?: string) {
		const list = byList && asked ? listOf(asked) : undefined, role = list && list.length > 1 ? placeIn(list, need, count) : asked;
		if (!canPlan) { ask('Sign any player'); return; }
		setPosition(role ?? selling.at(-1)?.position ?? '');
		setAdding(true);
		menuSheet.current?.close();
		addSheet.current?.showModal();
	}
	function add(player: Player) {
		const { id, name, age, team, from } = player;
		setProfiles(old => [...old.filter(p => p.id !== id), player]);
		save(() => ({ ...plan, [id]: { move: 'Buy', position: position || player.position || 'Other', start: when, added: { id, name, age, team, from, position: player.position } } }), 'Sign any player');
		addSheet.current?.close();
		showWhen();
		setPanel({ id });
	}
	function openList(which: 'sell' | 'away') { setList(which); listSheet.current?.showModal(); }

	// Dragging: onto a position, onto Sell or onto On loan
	function accepts(p: Member, key: string) {
		if (key === 'sell') return !p.loan && !p.target;
		if (key === 'loan') return !p.loan && !p.target;
		if (key.startsWith('list:')) return !listOf(key.slice(5))!.includes(shown(p.position) ?? '');
		return shown(p.position) !== key;
	}
	const finger = usePointerDrag({
		canDrag: id => { const p = find(Number(id)); return !!p && !isAway(p) && !isGone(p); },
		onDrop(id, target) {
			const p = find(Number(id));
			if (!p || !accepts(p, target)) return;
			if (target === 'sell') sell(p);
			else if (target === 'loan') lend(p);
			else reposition(p, target.startsWith('list:') ? placeIn(listOf(target.slice(5))!, need, count, p) : target);
		}
	});
	const held = finger.dragging ? find(Number(finger.dragging)) : undefined;

	// The squad's list, wages and scores
	const rules = rulesFor(league);
	const reg = registration(onBooks, rules, year);
	const bill = wageBill(onBooks.map(p => ({ wage: p.deal?.wage, loan: p.loan })));
	const strength = squadStrength(onBooks, need);
	// (each window's scores against the squad before it)
	const earlier = strength && !today ? squadStrength(Object.values(squads[stepNo - 1].lines).flat(), need) : undefined;
	const versus = stepNo > 1 ? windowLabel(windows[stepNo - 1].at) : 'today';
	const scores = strength && ([['Overall', 'overall'], ['Attack', 'attack'], ['Defence', 'defence']] as const).map(([name, key]) =>
		({ name, value: strength[key].toFixed(1), move: earlier && changeOf(strength[key], earlier[key]) }));
	const moved = (move?: { by: number; label: string }) => move && <i data-move={move.by > 0 ? 'up' : move.by < 0 ? 'down' : undefined}>{move.label}</i>;
	// Signings joining in this window: planned buys, and loanees signed permanently (a fee to the
	// parent club while his contract there runs).
	const listedNow = groups.flatMap(g => g.members);
	const fees = Object.entries(plan).flatMap(([id, change]) => {
		if (today || change.move !== 'Buy' || (change.added ? happens(change, current, first) : change.start) !== step.at) return [];
		if (change.added) return [signingFee(profiles.find(p => p.id === change.added!.id) ?? { team: change.added.team }, step.at)];
		const loanee = listedNow.find(p => p.id === Number(id) && p.loan);
		const deal = loanee?.deal;
		return loanee ? [signingFee({ team: 0, contract: deal?.expiry && deal.wage != null ? { club: 0, expiry: deal.expiry, wage: deal.wage } : null }, step.at)] : [];
	});
	const spent = spend(fees);

	// ---- The pitch
	const ends = (p: Member) => p.loan && !isAway(p) ? 'Loan' : p.deal?.expiry?.slice(0, 4) ?? '?';
	const ability = (p: Member) => p.locked || (!canPlan && year !== current) ? <Lock/> : p.ability != null ? Math.round(p.ability) : '–';
	const sayAbility = (p: Member) => p.locked || (!canPlan && year !== current) ? 'Ability for subscribers' : 'Ability ' + (p.ability != null ? Math.round(p.ability) : 'unknown');
	function token(p: Member, pale?: boolean): Token {
		const out = isGone(p);
		const soon = !out && (p.loan ? true : !!p.deal?.expiry && p.deal.expiry.slice(0, 7) <= seasonEnd + '-06');
		return {
			id: p.id, name: names.get(p.id)!, gone: out, soon: soon && shownValue === 'contract', pale: pale || unknown.includes(p), fixed: out,
			value: shownValue === 'ability' ? ability(p) : shownValue === 'wages' ? wage(p) : shownValue === 'age' ? p.age ?? '?' : ends(p),
			tag: p.target || p.retained === 'Buy' ? 'NEW' : p.renewed || p.retained ? 'DEAL' : undefined,
			note: [p.age, out ? undefined : p.loan ? 'on loan' : p.deal?.expiry && 'to ' + p.deal.expiry.slice(0, 4)].filter(Boolean).join(', '),
			aria: [p.name, PLACES[p.position ?? ''] ?? p.position, p.age && 'Age ' + p.age, sayAbility(p), dealLine(p)].filter(Boolean).join(', ')
		};
	}
	function dealLine(p: Member) {
		const pay = p.deal?.wage != null ? `, ${money(p.deal.wage)} a week` : '';
		if (isGone(p)) return p.loan ? 'His loan is over' : `Deal ended ${p.deal?.ends ?? ''}`.trim();
		if (listed(p)) return `Sold in ${windowLabel(happens(plan[p.id], current, first))}${pay && ', was on' + pay.slice(1)}`;
		if (p.lent) return `Out on loan to the end of ${seasonLabel(year)}`;
		if (p.loan) return p.loan + (p.term ? ', ' + p.term : '');
		return p.deal?.expiry ? `Deal to ${p.deal.expiry.slice(0, 4)}${pay}` : p.target ? (p.from ? 'From ' + p.from : 'New signing') + pay : 'We don’t know when his deal ends' + pay;
	}
	const places: Record<string, Cell[]> = {};
	for (const [role, men] of Object.entries(byRole({ all: [...onBooks, ...gone, ...unknown] }, view === 'cover'))) {
		const group = places[shown(role)!] ??= [];
		for (const p of men) if (!group.some(g => g && 'id' in g && g.id === p.id)) group.push(token(p));
	}
	const byId = new Map(everyone.map(p => [p.id, p]));
	const spots: Record<string, Spot> = {};
	for (const [role, cells] of Object.entries(places)) {
		const men = rankPlayers((cells as Token[]).map(t => byId.get(t.id)!));
		let starters = need[role] ?? 0;
		places[role] = men.map(p => {
			const here = !isGone(p) && !unknown.includes(p);
			return token(p, here ? starters-- <= 0 || (role !== 'Other' && shown(p.position) !== role) : false);
		});
		spots[role] = spotOf(men.map(p => token(p)), need[role] ?? 0, id => unknown.some(p => p.id === id));
	}
	for (const role of Object.keys(need)) if (!places[role]?.length) places[role] = [{ plus: role }];

	// ---- The panel under the pitch (beside it on a computer)
	const button = (text: ReactNode, onClick: () => void, extra: Record<string, unknown> = {}) => <button type="button" onClick={onClick} {...extra}>{!canPlan && <Lock/>}{text}</button>;
	function openDeal() { if (!canPlan) { ask('Give him a new deal'); return; } dealSheet.current?.showModal(); }
	function card(p: Member) {
		const out = isGone(p);
		return <div className="pn-card">
			<div className="pn-who"><b>{p.name} {flag(p)}</b>{[PLACES[p.position ?? ''] ?? 'Position unknown', p.age].filter(Boolean).join(', ')}. {leaves(p) ? `Your plan: ${plan[p.id].move === 'Loan out' ? 'on loan from' : 'sold in'} ${windowLabel(leaves(p)!)}` : dealLine(p)}</div>
			<div className="pn-ab"><b className="mz-big">{ability(p)}</b>Ability</div>
			<button type="button" className="pn-x" aria-label="Close" onClick={() => setPanel(undefined)}>×</button>
			<div className="pn-go">
				{leaves(p) ? button('Keep him', () => planner.save(stay(plan, p.id)))
					: listed(p) ? button('Keep him', () => sell(p))
					: p.lent ? button('Bring him back', () => lend(p))
					: isAway(p) ? null
					: p.loan || p.retained === 'Buy' ? <>{button(p.retained ? 'Don’t sign him' : 'Sign him', () => keepLoan(p), p.retained ? {} : { className: 'g' })}{out && button('Replace him', () => openSign(p.position))}</>
					: p.target ? <>{button('Deal', openDeal)}{button('Don’t sign him', () => { sell(p); setPanel(undefined); })}</>
					: out ? <>{button('New deal', openDeal, { className: 'g' })}{button('Replace him', () => openSign(p.position))}</>
					: <>{button('New deal', openDeal)}{button('Sell', () => sell(p))}{button('Loan out', () => lend(p))}</>}
				<button type="button" onClick={() => moreSheet.current?.showModal()}>More</button>
			</div>
		</div>;
	}
	const over = reg.listOver || reg.loansOver;
	// whoever could leave for nothing next: sell him in this window, give him a new deal or lose him
	const nextSummer = year + 1;
	const ending = onBooks.filter(p => !p.loan && p.deal?.expiry && p.deal.expiry.slice(0, 7) <= nextSummer + '-06');
	const facts: [ReactNode, string, boolean?, (() => void)?][] = shownValue === 'ability' && scores
		? scores.map(s => [<>{s.value}{moved(s.move)}</>, s.name])
		: today || shownValue === 'wages' ? [[onBooks.length, 'players'],
			rules.listMax != null ? [`${reg.listed} of ${rules.listMax}`, reg.unknown ? `squad places, ${reg.unknown} unsure` : 'squad places', over] : [reg.loans, reg.loans === 1 ? 'loan in' : 'loans in', over],
			[money(bill.weekly), 'wages a week']]
		: [[onBooks.length, 'players'], [flow(arrivals.length, exits.length) || 'None', 'in and out', false, () => dealsSheet.current?.showModal()],
			[ending.length, `end by June ${String(nextSummer).slice(2)}`, false, () => dealsSheet.current?.showModal()]];
	const bottom = <div className="pn-bt">
		{held || !panel || ('id' in panel && !selected) ? <>
			<div className={'pn-fa' + (shownValue === 'ability' && scores ? ' sp-scores' : '')}>{facts.map(([value, label, bad, tap]) => tap
				? <button type="button" key={label} onClick={tap}><b className="mz-big" data-over={bad || undefined}>{value}</b><u>{label}</u></button>
				: <span key={label}><b className="mz-big" data-over={bad || undefined}>{value}</b>{label}</span>)}</div>
			<div className="pn-go">
				{canPlan || year === current ? <>
					<button type="button" data-drop={held ? 'sell' : undefined} data-ready={held && accepts(held, 'sell') ? true : undefined} onClick={() => openList('sell')}>Sell{selling.length > 0 && ' ' + selling.length}</button>
					<button type="button" data-drop={held ? 'loan' : undefined} data-ready={held && accepts(held, 'loan') ? true : undefined} onClick={() => openList('away')}>On loan{away.length > 0 && ' ' + away.length}</button>
					<button type="button" className="g" onClick={() => openSign()}>+ Sign</button>
				</> : <a className="g" href={goHref}>{trial ? 'Keep them or replace them: 7 days free' : 'Keep them or replace them'}</a>}
			</div>
		</> : 'ask' in panel ? <div className="pn-card">
			<div className="pn-who"><b>{panel.ask}</b>Subscribers sign, sell and give new deals, then see the team they’d have.</div><span/>
			<button type="button" className="pn-x" aria-label="Close" onClick={() => setPanel(undefined)}>×</button>
			<div className="pn-go"><a className="g" href={goHref}>{goText}</a></div>
		</div> : card(selected!)}
	</div>;

	// ---- What opens over the pitch
	const saving = !canPlan ? '' : status === 'saving' ? 'Saving…' : status === 'failed' ? 'Not saved' : status === 'conflict' ? 'Not saved: reload the page'
		: status === 'expired' ? 'Not saved: sign in again' : account ? 'Saved to your account' : 'Saved on this device';
	const rows = list === 'sell' ? selling : away;
	const dealEnds = Array.from({ length: 6 }, (_, i) => Math.max(year, current) + 1 + i);
	const more = selected && <Sheet to={moreSheet} title={selected.name}>
		<dl className="pn-dl">
			<dt>Ability</dt><dd>{selected.locked ? <a href={goHref}>Subscribers</a> : selected.ability?.toFixed(1) ?? '–'}</dd>
			{canPlan && !selected.locked && selected.future?.some(v => v != null) && <><dt>What we expect</dt><dd>{years.map((y, i) => selected.future?.[i] != null && <span key={y}>{y}: {selected.future[i]!.toFixed(1)}</span>)}</dd></>}
			<dt>{selected.loan ? 'Deal with his own club' : 'Deal ends'}</dt><dd>{selected.deal?.ends ?? 'Not known'}</dd>
			<dt>Wage a week, our best guess</dt><dd>{selected.deal?.wage != null ? '£' + selected.deal.wage.toLocaleString('en-GB') : 'Not known'}</dd>
			{selected.cover?.length ? <><dt>Also plays</dt><dd>{selected.cover.map(r => PLACES[r] ?? r).join(', ')}</dd></> : null}
			{selected.starts != null && !!selected.games && <><dt>Started</dt><dd>{selected.starts} of the last {selected.games} league games</dd></>}
			{selected.minutes != null && <><dt>This season</dt><dd>{selected.minutes.toLocaleString('en-GB')} minutes, {plural(selected.goals ?? 0, 'goal')}, {plural(selected.assists ?? 0, 'assist')}</dd></>}
		</dl>
		{selected.estimate && <p className="pn-note">{selected.estimate}.</p>}
		{selected.loan && <p className="pn-note">The full wage: we don’t know how the clubs share it.</p>}
		{!isAway(selected) && !isGone(selected) && <label className="pn-f">Position
			<select value={selected.position ?? ''} onChange={e => { reposition(selected, e.target.value); moreSheet.current?.close(); }}>
				{!selected.position && <option value="" disabled>Choose</option>}
				{Object.entries(roles).map(([name, list]) => <optgroup label={name} key={name}>{list.map(role => <option key={role} value={role}>{PLACES[role]}</option>)}</optgroup>)}
			</select>
		</label>}
		{selected.id > 0 && <a className="pn-wide" href={'/player/' + selected.id}>See his page</a>}
	</Sheet>;
	const deal = selected && <Sheet to={dealSheet} title={(selected.target ? 'His deal: ' : 'New deal: ') + selected.name}>
		<form key={selected.id + '.' + step.at + today} onSubmit={e => {
			e.preventDefault();
			const data = new FormData(e.currentTarget), pay = String(data.get('wage') ?? '').trim();
			const kept = plan[selected.id];
			save(() => ({ ...plan, [selected.id]: { ...kept, move: selected.target ? 'Buy' : 'Renew', start: kept?.start ?? step.at, expiry: data.get('expiry') + '-06',
				wage: pay && Number(pay) !== selected.deal?.wage ? Number(pay) : pay ? kept?.wage : undefined, noWage: undefined } }), 'Give him a new deal');
			dealSheet.current?.close();
		}}>
			<label className="pn-f">Deal ends
				<select name="expiry" defaultValue={String(year + 3)}>{dealEnds.map(y => <option key={y} value={y}>June {y}</option>)}</select>
			</label>
			<label className="pn-f">Wage a week (£)
				<input name="wage" type="number" inputMode="numeric" min="0" max="99999999" placeholder="Not known" defaultValue={selected.deal?.wage ?? ''}/>
			</label>
			<button className="pn-wide g">{selected.target ? 'Save his deal' : 'Give him the deal'}</button>
			{selected.renewed && <button type="button" className="pn-wide" onClick={() => { planner.save(undoDeal(plan, selected.id)); dealSheet.current?.close(); }}>Undo his new deal</button>}
		</form>
	</Sheet>;
	// one player in the window's list: his name opens his card
	const line = (p: Member, about: string, act?: [string, () => void]) => <div className="pn-deal" key={p.id}>
		<button type="button" className="pn-name" onClick={() => { dealsSheet.current?.close(); setPanel({ id: p.id }); }}><b>{p.name}</b><small>{[PLACES[p.position ?? ''], p.age, about].filter(Boolean).join(', ')}</small></button>
		{act && button(act[0], act[1], { 'aria-label': act[0] + ': ' + p.name })}
	</div>;
	const sheetsShown = <>
		<Sheet to={listSheet} title={list === 'sell' ? 'Sell' : 'Out on loan'}>
			{!rows.length && <p>{list === 'sell' ? 'Nobody yet. Tap a player and choose Sell, or drag him onto Sell. His wages go and his place opens up.' : 'Nobody out on loan.'}</p>}
			{rows.map(p => <button type="button" key={p.id} className="pn-man" onClick={() => { listSheet.current?.close(); setPanel({ id: p.id }); }}>
				<b>{p.name} {flag(p)}</b><small>{[PLACES[p.position ?? ''], p.age, p.loan?.replace('On loan at', 'At') ?? (p.lent ? 'Your plan' : undefined)].filter(Boolean).join(', ')}</small>
			</button>)}
			{!canPlan && list === 'sell' && <a className="pn-wide g" href={goHref}>{goText}</a>}
		</Sheet>
		<Sheet to={addSheet} title={`Sign in ${windowLabel(when)}`} onClose={() => setAdding(false)}>
			<label className="pn-f">Position
				<select value={position} onChange={e => setPosition(e.target.value)}>
					<option value="">His own</option>
					{Object.entries(roles).map(([name, list]) => <optgroup label={name} key={name}>{list.map(role => <option key={role} value={role}>{PLACES[role]}</option>)}</optgroup>)}
				</select>
			</label>
			{adding && <AddPlayer key={when} club={club} position={position} years={years} index={years.indexOf(Math.floor(when))} window={when} add={add}
				rows={[...listedNow, ...Object.values(plan).flatMap(c => c.added ? [c.added] : [])]}/>}
		</Sheet>
		<Sheet to={dealsSheet} title={windowLabel(step.at)[0].toUpperCase() + windowLabel(step.at).slice(1)}>
			<h4>Coming in</h4>
			{!arrivals.length && <p className="pn-note">Nobody yet.</p>}
			{arrivals.map(p => line(p, p.target ? (p.from ? 'From ' + p.from : 'New signing') : 'Back from his loan', p.target ? ['Undo', () => sell(p)] : undefined))}
			<button type="button" className="pn-wide g" onClick={() => { dealsSheet.current?.close(); openSign(); }}>{!canPlan && <Lock/>}+ Sign a player</button>
			<h4>Going out</h4>
			{!exits.length && <p className="pn-note">Nobody yet.</p>}
			{exits.map(({ player: p, why }) => {
				const departure = departures.find(d => d.player.id === p.id);
				return line(p, why === 'sold' ? 'Sold' : why === 'lent' ? 'Out on loan' : p.loan ?? `Deal ends ${departure?.end ?? p.deal?.ends ?? ''}`,
					why === 'sold' ? ['Keep him', () => sell(p)] : why === 'lent' ? ['Keep him', () => lend(p)]
						: departure && [p.loan ? 'Sign him' : 'New deal', () => save(() => retain(plan, departure, step.at, year + 3), 'Give him a new deal')]);
			})}
			<h4>Deals that end by {windowLabel(nextSummer)}</h4>
			<p className="pn-note">{ending.length ? (step.at % 1 ? 'The last window to sell them for a fee. From 1 January they can agree a free move that summer with a club abroad.' : 'Into the last year of their deals: sell, or give a new deal.') : 'Nobody’s.'}</p>
			{ending.map(p => line(p, `Deal to ${p.deal!.ends ?? p.deal!.expiry}`, ['Sell', () => sell(p)]))}
			{canPlan && departures.length > 0 && <p className="pn-note">A new deal here runs to June {year + 3}. Tap a name to choose his years and wage.</p>}
		</Sheet>
		<Sheet to={menuSheet} title={`${name}, ${today ? 'now' : 'after ' + windowLabel(step.at)}`}>
			<label className="pn-f">Formation
				<select value={formation} onChange={e => setFormation(e.target.value)}>
					{formationsFor(usual).map(f => <option key={f} value={f}>{f}{f === usual ? ' (their usual)' : ''}</option>)}
				</select>
			</label>
			<label className="pn-f">Show the squad
				<select value={view} onChange={e => { setView(e.target.value); setRole(undefined); }}>
					<option value="eleven">Options in each position</option>
					<option value="position">Every shirt at once</option>
					<option value="cover">Everywhere each man can play</option>
					<option value="ability">Best player first</option>
				</select>
			</label>
			<dl className="pn-dl">
				{scores?.map(s => <Fragment key={s.name}><dt>{s.name}</dt><dd>{s.value}{moved(s.move)}</dd></Fragment>)}
				{!scores && onBooks.some(p => p.locked) && <><dt>Squad scores</dt><dd><a href={goHref}>Subscribers</a></dd></>}
				{!!strength?.gaps && <><dt>Best eleven</dt><dd data-over>{strength.gaps} empty</dd></>}
				{rules.listMax != null && <><dt>{rules.name} squad places{notListed(reg) && <small>{notListed(reg)}</small>}</dt><dd data-over={reg.listOver || undefined}>{reg.listed} of {rules.listMax} {ageUnknown(reg)}</dd></>}
				<dt>Loans in</dt><dd data-over={reg.loansOver || undefined}>{reg.loans}{rules.loansMax != null && ' of ' + rules.loansMax}</dd>
				<dt>Wages, our best guess</dt><dd>{money(bill.weekly)} a week, {money(bill.yearly)} a year</dd>
				{unknown.length > 0 && <><dt>Deal not known, not counted</dt><dd>{unknown.length}</dd></>}
				{spent.signings > 0 && <><dt>Signings</dt><dd>{spent.total ? 'about ' + money(spent.total) : '£0'}, {spent.free} of {spent.signings} free{spent.unknown > 0 && `, ${spent.unknown} not known`}</dd></>}
				{saving && <><dt>Your plan</dt><dd>{saving}</dd></>}
			</dl>
			<a className="pn-wide" href={'/club/' + club + '/planner?list=true'}>Contracts and wages as a list</a>
			{canPlan && Object.keys(plan).length > 0 && <button type="button" className="pn-wide" onClick={() => {
				if (confirm('Clear every move, deal and signing for this club?')) { planner.save({}); setPanel(undefined); menuSheet.current?.close(); }
			}}>Start again</button>}
			<details><summary>How it works</summary>
				<p>Each {byList ? 'list' : 'box'} is a position with all your options, best first. The brighter ones start in a {formation}. The number is how many you have: yellow means nobody spare. {byList ? 'Wing-backs are with the full-backs, and everyone who plays wide is a winger.' : '“or” names men from other positions who can fill in.'} Tap a place to compare them skill by skill. Skills are scored 0 to 100 on how he plays now; the best of the group is ringed. To move a player, drag him (on a phone, hold him first) to another position, onto Sell or onto On loan.</p>
				<p>The buttons along the top are the transfer windows, January and August: each shows how many players you’d still have once it has closed, with your plan. A move made on today’s squad is for the next window. A yellow year is a deal or loan that ends by the next summer. Struck-out players are gone by then.</p>
				{scores && <p>The scores come from each player’s Ability: the best eleven counts {100 - COVER_SHARE * 100}%, the next eleven {COVER_SHARE * 100}%. An empty place counts as {EMPTY}. {earlier && `Changes are from ${versus}.`}</p>}
				<p>{rules.loansNote} Wages: a loan counts at {LOAN_SHARE * 100}%, and a wage we don’t know at the squad’s middle one{bill.guessed > 0 && ` (${bill.guessed} of ${bill.total})`}. A fee is a rough guess: {FEE_SHARE * 100}% of his wages for the rest of his deal.</p>
			</details>
		</Sheet>
		{more}{deal}
	</>;

	// a phone's list is one ranking of everyone in its positions, starting as many as the formation has there
	const lists: Record<string, Spot> = {};
	if (byList) for (const list of LISTS.flat()) {
		const men = rankPlayers(list.flatMap(r => spots[r] ? [...spots[r].start, ...spots[r].cover, ...spots[r].gone] : []).map(t => byId.get(t.id)!));
		const wanted = list.reduce((n, r) => n + (need[r] ?? 0), 0);
		if (men.length || wanted) lists[list[0]] = spotOf(men.map(p => token(p)), wanted, id => unknown.some(p => p.id === id));
	}
	const opened = role && byList ? listOf(role) : undefined, openRole = opened?.[0] ?? role;
	const areas = byList ? lists : spots, rolesOf = (role: string) => byList ? listOf(role) ?? [role] : [role];
	const alsoPlay = (role: string) => rankPlayers(onBooks.filter(p => !rolesOf(role).includes(shown(p.position) ?? '') && p.cover?.some(r => rolesOf(role).includes(shown(r)!))));
	// everyone in one position, then those of other positions who can play there, then whoever has gone
	function columnsOf(role: string): Column[] {
		const s = areas[role] ?? { start: [], cover: [], gone: [] };
		const column = (group: Column['group']) => (man: Token): Column => {
			const p = byId.get(man.id)!;
			return { man: { ...man, value: ends(p) === 'Loan' ? 'Loan' : ability(p), soon: undefined }, group, age: p.age, deal: ends(p), soon: man.gone || p.loan || (p.deal?.expiry ?? '9') <= seasonEnd + '-06' && !!p.deal?.expiry ? true : undefined,
				wage: wage(p), ability: ability(p), score: p.locked || (!canPlan && year !== current) || p.ability == null ? undefined : Math.round(p.ability), skills: p.skills };
		};
		return [...s.start.map(column('First choice')), ...s.cover.map(column('Cover')), ...alsoPlay(role).map(p => ({ ...column('Also plays here')(token(p)), man: { ...token(p), value: p.position, soon: undefined } })), ...s.gone.map(column('Gone by then'))];
	}
	const roleOf = (id: number) => Object.keys(areas).find(r => [...areas[r].start, ...areas[r].cover].some(t => t.id === id));
	const hands = { selected: selected?.id, tap: (id: number) => setPanel(selected?.id === id ? undefined : { id }), sign: openSign,
		drag: (id: number) => finger.dragProps(String(id)), held: !!held, accepts: (key: string) => !!held && accepts(held, key) };

	return <div className="pn" data-dragging={held ? true : undefined}>
		{bar && createPortal(<button type="button" aria-label="More: formation, squad places, contracts" onClick={() => menuSheet.current?.showModal()}>⋯</button>, bar)}
		<div className="pn-top">
			<span aria-hidden="true">Squad in</span>
			<div className="pn-sn" ref={strip} role="group" aria-label="Your squad after each transfer window">{windows.map((s, i) => {
				const signed = Object.values(squads[i].lines).flat().length;
				return <button type="button" key={i} aria-pressed={stepNo === i} aria-label={`${s.today ? 'Now' : 'After ' + windowLabel(s.at)}: ${signed} players`}
					onClick={() => { setStepNo(i); if (panel && 'ask' in panel) setPanel(undefined); }}>{s.today ? 'Now' : windowBrief(s.at)}<small>{signed} players</small></button>;
			})}</div>
			<span aria-hidden="true">Show</span>
			<div className="pn-vw" role="group" aria-label="Shown beside each player">{SHOWN.map(([key, label]) => <button type="button" key={key} aria-pressed={shownValue === key} onClick={() => setShownValue(key)}>{label}</button>)}</div>
		</div>
		{openRole && view !== 'ability' ? <PositionPitch key={openRole} role={openRole} named={opened} columns={columnsOf(openRole)} open={(areas[openRole] ?? { open: byList ? 0 : need[openRole] ?? 0 }).open} lock={!canPlan && <Lock/>} back={() => { setRole(undefined); setPanel(undefined); }} {...hands}/>
			: byList ? <ListPitch spots={lists} need={need} open={r => { setRole(r); setPanel(undefined); }} {...hands} tap={id => { setRole(roleOf(id)); setPanel({ id }); }}/>
			: view === 'eleven' ? <ElevenPitch spots={spots} need={need} also={r => alsoPlay(r).map(p => names.get(p.id)!)} open={r => { setRole(r); setPanel(undefined); }} {...hands} tap={id => { setRole(roleOf(id)); setPanel({ id }); }}/>
			: <PlanPitch places={places} ranked={view === 'ability' ? rankPlayers([...onBooks]).map(p => token(p)) : undefined} {...hands}/>}
		{canPlan && status !== 'ready' && <p className="pn-save" role="status" data-bad={status !== 'saving' || undefined}>{saving}{status === 'failed' && account && <button type="button" onClick={retry}>Try again</button>}</p>}
		{bottom}
		{sheetsShown}
	</div>;
}
