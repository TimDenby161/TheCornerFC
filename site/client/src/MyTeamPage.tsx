// My FPL team (web/src/routes/(app)/my-fpl-team): a team with a transfer plan and chip advice,
// worked out here in the browser by fplPlanner.js. The owner's own team comes from the FPL job
// (fpl_team), and "I've made these transfers" saves a lock for the gameweek to the owner's account.
// Any other signed-in visitor types their team ID (owner's decision 2026-12-13: the planner is free
// for signed-in accounts): the team comes from /fantasy/team, the predictions from /fantasy/points,
// and transfers they say they have made, or chips they have played, are kept in their browser
// (ownPlan.ts) until the deadline shows them. The tabs' contents are in PlannerParts.tsx.
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode, type TouchEvent } from 'react';
import { shortName } from '../../../web/src/lib/club.ts';
import { CHIP_NAMES, codeOf, exampleMove, predRows, entryOf, FPL_ENTRY_KEY, FPL_POS, FPL_STATUS, ourTeam, ownedLabel, type Chip, type Lock, type PredDoc, type TeamDoc } from '../../../web/src/lib/fantasy.ts';
import * as Planner from '../../../web/src/lib/fplPlanner.js';
import type { ChipAdvice, Move, Plan, PlanPlayer, Prep } from '../../../web/src/lib/fplPlanner.js';
import { Sheet, usePhone } from './FantasyParts.tsx';
import { usePointerDrag } from './pointerDrag.ts';
import { loadPicks, pickPoints, restorePick, savePicks, swap, type Pick } from './subs.ts';
import { changeOwnWeek, changeWeek, chipKey, loadUsed, loadWeeks, saveUsed, saveWeeks, setMove, withUsed, type OwnWeeks, type UsedChips } from './ownPlan.ts';
import { Chips, InSheet, money, Moves, nextPts, OutSheet, PastTransfers, PlanList, RecToggle, Shirt, Squad, TeamBar, type Kit } from './PlannerParts.tsx';
import { LocalTime } from './LocalTime.tsx';
import { lockTransfers, setLocks, useOwner, usePoints, type Owner } from './owner.ts';

import { historyFor, learning, rememberPlan, scores } from './review.ts';

// rec: the plan with the suggested transfers; bare: the team with only the transfers set or made
type Result = { prep: Prep; rec: Plan; bare: Plan; chips: ChipAdvice[]; lock: Lock | null; ft: number };
// chip weeks the owner has picked ({ wildcard: 12 }), kept in this browser for the season
const pinKey = (t: TeamDoc) => `mt-chip-weeks:${t.entry}:${t.season}`;
function readPins(t: TeamDoc): Record<string, number> {
	try { return JSON.parse(localStorage.getItem(pinKey(t)) || '{}') || {}; } catch { return {}; }
}

const VIEW_KEY = 'mt-owner-view';
const savedEntry = () => { try { return entryOf(localStorage.getItem(FPL_ENTRY_KEY) ?? ''); } catch { return null; } };

export function MyTeamPage({ email }: { email: string | null }) {
	const owner = useOwner(email);
	const t = owner.team, d = owner.fpl;
	// the owner sees their own team (by the ID kept in this browser) first, with one tap across to
	// TheCorner FC's team; the last choice is kept in this browser
	const [other, setOtherState] = useState(() => { try { return localStorage.getItem(VIEW_KEY) !== 'corner'; } catch { return true; } });
	const setOther = (v: boolean) => { setOtherState(v); try { localStorage.setItem(VIEW_KEY, v ? 'mine' : 'corner'); } catch { /* kept for this visit */ } };
	const [mine, setMine] = useState<string | null>(() => { const id = savedEntry(); return id ? `ID ${id}` : null; });   // my team's name, once it has loaded
	const note = (text: string) => <div className="fn fn-wait"><p>{text}</p></div>;
	const corner = { name: t?.name ?? null, entry: t?.entry ?? null };
	const onView = (v: 'mine' | 'corner') => setOther(v === 'mine');
	return <div id="myteam-body">
		{!email ? <Visitor />
			: owner.status === 'idle' || owner.status === 'busy' ? note('Loading…')
			: owner.status !== 'ok' ? <Visitor />
			: other ? <Visitor onName={setMine} corner={corner} onView={onView} />
			: <><TeamBar mine={mine} corner={corner.name} view="corner" onView={onView} entry={null} next={t && <Deadline t={t} />} />
				{!t ? note('The team appears after the next FPL update.')
					: !d ? note('No predictions for the coming gameweeks yet.')
					: <Team key={t.entry} owner={owner} t={t} d={d} canLock />}</>}
	</div>;
}

const Hook = ({ children }: { children?: ReactNode }) => <div className="fn fn-wait"><p className="fn-big fn-hook">Who to buy.<em>Who to sell.</em></p>{children}</div>;
// Where the points can't be had without an account (the database decides): the way in
const SignUp = () => <Hook><p>The best transfers, captain and chips for your fantasy team, to the end of the season.</p>
	<a role="button" className="fn-btn owner-signin" href="/account?view=signin">Sign up free</a></Hook>;
const Deadline = ({ t }: { t: TeamDoc }) => new Date(t.next_deadline) <= new Date() ? <>Deadline passed: new team soon</>
	: <>Deadline <LocalTime iso={t.next_deadline} show="day" />, <LocalTime iso={t.next_deadline} show="time" /></>;

// Any other visitor, signed in or not (owner's decision 2026-12-23): their team by the ID they type (kept in this browser, shared with
// Fantasy points' My team), planned from the points every signed-in account gets. onView: the
// owner's switch across to TheCorner FC's team (corner).
function Visitor({ onName, corner, onView }: { onName?: (name: string) => void; corner?: { name: string | null; entry: number | null }; onView?: (v: 'mine' | 'corner') => void }) {
	const o = usePoints(), d = o.fpl;
	const [entry, setEntry] = useState<number | null>(savedEntry);
	const [team, setTeam] = useState<TeamDoc | null>(null);
	const [typed, setTyped] = useState(''), [msg, setMsg] = useState(''), [busy, setBusy] = useState(false);
	const load = async (id: number) => {
		setBusy(true); setMsg('');
		try {
			const r = await fetch(`/fantasy/team?entry=${id}`);
			const a = await r.json() as { ok: boolean; error?: string; team?: TeamDoc };
			if (!a.ok || !a.team) { setMsg(a.error || "Couldn't find that team."); setTeam(null); return; }
			setTeam(a.team); setEntry(id); onName?.(a.team.name);
			try { localStorage.setItem(FPL_ENTRY_KEY, String(id)); } catch { /* private mode: kept for this visit */ }
		} catch { setMsg("Couldn't reach the site just now. Try again in a minute."); }
		finally { setBusy(false); }
	};
	useEffect(() => { if (entry) void load(entry); }, []); // eslint-disable-line react-hooks/exhaustive-deps
	const t = useMemo(() => (team && d ? ourTeam(d, team) : null), [team, d]);
	const bar = (onChange?: () => void) => <TeamBar mine={team?.name ?? null} corner={corner?.name} view="mine" onView={onView} entry={team ? entry : null} next={t && <Deadline t={t} />}
		same={corner?.entry != null && corner.entry === entry} onChange={onChange} />;
	const save = (e: FormEvent) => {
		e.preventDefault();
		const id = entryOf(typed);
		if (id) void load(id); else setMsg("That isn't a team ID: it's a number, up to 8 digits.");
	};
	const top = onView ? bar() : null;
	if (o.points === 'idle' || o.points === 'busy' || (busy && !team)) return <>{top}<Hook><p>Loading…</p></Hook></>;
	if (o.points === 'no' && o.error === 'Sign in to see this') return <SignUp />;
	if (o.points === 'no') return <Hook><p role="alert">{o.error || "Couldn't load the predictions just now."}</p></Hook>;
	if (!d) return <Hook><p>No predictions for the coming gameweeks yet.</p></Hook>;
	if (!t) return <>{top}<div className="fn fn-open">
		<p className="fn-big fn-hook">Who to buy.<em>Who to sell.</em></p>
		<ExampleCard d={d} />
		<form className="fn-ask" id="mt-team-id" onSubmit={save}>
			<label htmlFor="mt-entry">Who might not start, and who to buy instead</label>
			<input id="mt-entry" inputMode="numeric" autoComplete="off" placeholder="Your fantasy team ID" value={typed} onChange={(e) => setTyped(e.currentTarget.value)} />
			<button type="submit" className="fn-btn" disabled={busy}>{busy ? 'Finding your team…' : 'Show my best moves'}</button>
			{msg ? <p className="fn-warn" role="alert">{msg}</p> : <p>The number in the address of your team's Points page. It stays on this device. Free.</p>}
		</form>
	</div></>;
	return <>
		{bar(() => { setTyped(String(entry ?? '')); setMsg(''); setTeam(null); })}
		<Team key={t.entry} owner={o} t={t} d={d} canLock={false} />
	</>;
}

// Sell him, buy him, and what it adds: a move of the plan's, or the example before a team is typed
type Man = { name: string; team: number | string; price: number };
function SwapCard({ d, out, inn, gain, weeks }: { d: PredDoc; out: Man; inn: Man; gain: number | null; weeks: number }) {
	const side = (p: Man, sell: boolean) => <span className={`fn-side ${sell ? 'o' : 'i'}`}><em>{sell ? 'Sell' : 'Buy'}</em><Shirt d={d} team={p.team} code={codeOf(d, p.team)} /><b>{p.name}</b><span>{money(p.price)}</span></span>;
	return <span className="fn-swap">{side(out, true)}<span className="fn-arw">{gain == null ? '→' : `${gain >= 0 ? '+' : '−'}${Math.abs(gain).toFixed(1)}`}<small>in {weeks} weeks</small></span>{side(inn, false)}</span>;
}
function ExampleCard({ d }: { d: PredDoc }) {
	const m = useMemo(() => exampleMove(d, predRows(d)), [d]);
	if (!m) return null;
	const man = (r: typeof m.out): Man => ({ name: shortName(r.p.name), team: r.p.team, price: r.p.price ?? 0 });
	return <div className="fn-crd" id="mt-example"><SwapCard d={d} out={man(m.out)} inn={man(m.in)} gain={m.gain} weeks={m.weeks} /><p>An example. Every number is expected points</p></div>;
}

type Tab = 'team' | 'moves' | 'chips' | 'results';
type Open = { kind: 'player' | 'in'; id: number } | { kind: 'out' } | null;
// canLock: TheCorner FC's team, whose transfers are saved to the owner's account; else in this browser
function Team({ owner, t, d, canLock }: { owner: Owner; t: TeamDoc; d: PredDoc; canLock: boolean }) {
	const feedback = useMemo(() => canLock && t.record?.model === d.model
		? learning(historyFor(t), scores(t.record.weeks)) : null, [canLock, t, d]);
	const [recorded, setRecorded] = useState(false);
	const [selectedGW, selectGW] = useState<number | null>(null);
	const touch = useRef<{ clientX: number; clientY: number } | null>(null);
	const locks = useMemo(() => new Map(owner.locks.filter((x) => x.season === t.season).map((x) => [x.event_id, x])), [owner.locks, t]);
	// free transfers: FPL's count less any already made there, unless changed here
	const [ftPicked, setFtPicked] = useState<number | null>(null);
	const [busy, setBusy] = useState(false), [msg, setMsg] = useState('');
	const ftFpl = Math.max(t.free_transfers - t.made.length, 0);
	// null: planning; false: couldn't
	const [r, setR] = useState<Result | null | false>(null);
	const [pins, setPins] = useState<Record<string, number>>(() => readPins(t));
	// the visitor's own line-ups (dragged or picked in a player's sheet), by gameweek, kept in this
	// browser for the team (subs.ts); laid over each week's plan only while they still fit it
	const store = () => { try { return localStorage; } catch { return null; } };
	const [picks, setPicks] = useState<Record<number, Pick>>(() => loadPicks(store(), t.entry, t.season, t.next_event));
	useEffect(() => { setPicks(loadPicks(store(), t.entry, t.season, t.next_event)); }, [t.entry, t.season, t.next_event]);
	const [sheet, setSheet] = useState<Open>(null);             // a player's sheet, or picking who goes out or comes in
	const openPlayer = (id: number) => setSheet({ kind: 'player', id });
	// the visitor's own transfers by gameweek, and the chips they say they have played (ownPlan.ts)
	const [own, setOwnState] = useState<OwnWeeks>(() => loadWeeks(store(), t.entry, t.season, t.next_event));
	const setOwn = (w: OwnWeeks) => { setOwnState(w); saveWeeks(store(), t.entry, t.season, w); };
	const [used, setUsedState] = useState<UsedChips>(() => loadUsed(store(), t.entry, t.season));
	const setUsed = (u: UsedChips) => { setUsedState(u); saveUsed(store(), t.entry, t.season, u); };
	const chips = useMemo(() => withUsed(t.chips, used), [t.chips, used]);
	const chipNow = chips.find((c) => c.played === t.next_event)?.name ?? null;
	const [note, setNote] = useState('');                       // why a swap can't be made
	const [tab, setTab] = useState<Tab>('team');
	// the best moves shown, or only the team's own: shown at first, as the page promises them (owner's
	// design, 2026-12-29); the choice is kept in this browser
	const recKey = `mt-rec:${canLock ? 'corner' : 'mine'}`;
	const [rec, setRecState] = useState(() => { const v = store()?.getItem(recKey); return v !== '0'; });
	const setRec = (v: boolean) => { setRecState(v); try { store()?.setItem(recKey, v ? '1' : '0'); } catch { /* kept for this visit */ } };
	const phone = usePhone();
	const dropRef = useRef<(id: string, target: string) => void>(() => {});
	const canDragRef = useRef<(id: string) => boolean>(() => false);
	const { dragProps, dragging, over } = usePointerDrag({ onDrop: (id, target) => dropRef.current(id, target), canDrag: (id) => canDragRef.current(id) });
	const dragged = useRef(false);
	if (dragging) dragged.current = true;
	useEffect(() => { if (!note) return; const n = setTimeout(() => setNote(''), 3200); return () => clearTimeout(n); }, [note]);
	function pin(name: string, gw: number | null) {
		const next = { ...pins };
		if (gw == null) delete next[name]; else next[name] = gw;
		setPins(next);
		try { localStorage.setItem(pinKey(t), JSON.stringify(next)); } catch { /* kept for this visit only */ }
	}
	const lock = locks.get(t.next_event) || null, ftWanted = ftPicked ?? ftFpl;
	// The search takes a moment: "Planning…" is drawn first, then the last plan stays up while a change is worked in
	const [working, setWorking] = useState(false);
	useEffect(() => {
		setWorking(true);
		const timer = setTimeout(() => {
			try {
				const prep = Planner.prepare(d, t);
				if (!prep) { setR(false); return; }
				let first: Move[] | null = null;
				if (lock) {
					// once FPL shows transfers for the week, its squad already has them: the lock only marks the week done
					first = t.made.length ? [] : lock.transfers.map((m) => ({ out: m.out, in: m.in }));
					if (first.length && !Planner.apply(prep.ctx, prep.start, first)) first = [];
				}
				// transfers set here since the lock come before it
				const weeks = Object.fromEntries(prep.ctx.weeks.flatMap((w, k) => (own[w.id] && (!canLock || !k) ? [[k, own[w.id].moves]] : []))) as Record<number, Move[]>;
				if (weeks[0]) first = null;
				const plan = Planner.plan(prep, { ft: ftWanted, first, caution: feedback?.caution, own: weeks, chip: chipNow });
				// the same weeks, and nothing in the others
				const bare = Planner.plan(prep, { ft: ftWanted, first, chip: chipNow, own: Object.fromEntries(prep.ctx.weeks.map((_, k) => [k, weeks[k] ?? []])) });
				if (canLock && !lock && !Object.keys(weeks).length && !chipNow && ftWanted === ftFpl) setRecorded(rememberPlan(t, prep, plan.weeks[0]));
				setR({ prep, rec: plan, bare, chips: Planner.chipAdvice(prep, plan, chips, { locked: !!lock || !!own[t.next_event]?.made, fixed: pins }), lock, ft: ftWanted });
			} catch (err) { console.error(err); setR(false); }
			setWorking(false);
		}, 20);
		return () => clearTimeout(timer);
	}, [t, d, lock, ftWanted, pins, canLock, ftFpl, feedback, own, chips, chipNow]);

	const passed = new Date(t.next_deadline) <= new Date();
	const ftNow = r ? r.ft : ftWanted;
	const code = (id: number | string) => d.teams[id]?.[1] || '';

	const shown = (x: Result) => (rec ? x.rec : x.bare);
	// "I've made these transfers": the owner's to their account, anyone else's in this browser
	async function lockIn(undo: boolean) {
		if (!r || busy) return;
		if (!canLock) {
			const next = { ...own };
			if (undo) delete next[t.next_event]; else next[t.next_event] = { moves: shown(r).weeks[0].moves, made: true };
			setOwn(next);
			return;
		}
		const res0 = r, P = (id: number) => res0.prep.ctx.players.get(id) as PlanPlayer;
		const transfers = shown(res0).weeks[0].moves.map((m) => ({ out: m.out, in: m.in, out_name: P(m.out).name, in_name: P(m.in).name, sell: res0.prep.start.sell[m.out], buy: P(m.in).price }));
		setBusy(true); setMsg('');
		const res = await lockTransfers({ undo, season: t.season, event: t.next_event, transfers: undo ? undefined : transfers });
		setBusy(false);
		if (!res) { setMsg("Couldn't reach the database: nothing was saved."); return; }
		if (!res.ok) { setMsg(res.error || "Couldn't save that just now."); return; }
		const others = owner.locks.filter((x) => !(x.season === t.season && x.event_id === t.next_event));
		if (own[t.next_event]) { const next = { ...own }; delete next[t.next_event]; setOwn(next); }
		setLocks(undo ? others : [...others, { season: t.season, event_id: t.next_event, transfers, locked_at: res.locked_at || new Date().toISOString() }]);
	}

	const ftSelect = <label htmlFor="mt-ft" title="Worked out from your season so far. If the game shows a different number, change it here."><small>Free transfers</small>
		<select id="mt-ft" className="mt-select" value={ftNow} onChange={(e) => { const n = +e.currentTarget.value; setFtPicked(n === ftFpl ? null : n); }}>
			{[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>;
	return !r ? <div className="fn fn-wait"><p>{r === null ? 'Working out your best moves…' : "Couldn't plan: the predictions don't cover the next gameweek yet."}</p></div> : planned(r);

	function planned(r: Result) {
		const P = (id: number) => r.prep.ctx.players.get(id) as PlanPlayer;
		const nm = (p: PlanPlayer) => (p.fpl ? p.name : shortName(p.name));
		const fix = (p: PlanPlayer, k: number) => (p.fixtures[k].length ? p.fixtures[k].map((x) => `${x.home ? code(x.opponent) : code(x.opponent).toLowerCase()}${x.chance == null ? '' : '?'}`).join(' ') : '–');
		const tag = (p: PlanPlayer) => (p.status && p.status !== 'a' ? (p.status === 'd' ? `${p.chance ?? 50}%` : FPL_STATUS[p.status] || 'Doubtful') : p.missing ? 'No prediction' : '');
		const { weeks } = shown(r);
		const before = (k: number) => weeks[k].start;
		const gainOf = (m: Move, k: number) => Planner.moveGain(r.prep, before(k), m, k);
		// a chip's squad against the planned one: who goes, who comes
		const chipSwaps = (a: ChipAdvice): Move[] => {
			const best = a.best;
			if (!best?.squad || a.verdict === 'hold') return [];
			const from = r.rec.weeks[Math.min(best.k, r.rec.weeks.length - 1)].start.squad, inn = best.squad.filter((id) => !from.includes(id));
			return from.filter((id) => !best.squad!.includes(id)).flatMap((id) => {
				const at = inn.findIndex((x) => P(x).pos === P(id).pos);
				return at < 0 ? [] : [{ out: id, in: inn.splice(at, 1)[0] }];
			});
		};
		// a Wildcard or Free Hit squad in full: its line-up for the chip's week, then the bench
		const chipSquad = (a: ChipAdvice) => {
			const b = a.best;
			if (!b?.squad || a.verdict === 'hold' || (a.name !== 'wildcard' && a.name !== 'freehit')) return null;
			const sq = b.squad, l = Planner.lineup(r.prep.ctx, sq, b.k), cost = sq.reduce((v, id) => v + P(id).price, 0);
			const nextWeeks = a.name === 'wildcard' ? r.prep.ctx.weeks.slice(b.k, b.k + 4).map((g, j) => `GW${g.id} ${Planner.lineup(r.prep.ctx, sq, b.k + j).points.toFixed(1)}`).join(' · ') : '';
			const row = (p: PlanPlayer) => <div key={p.id} className="mt-player"><span className="mt-nm">{nm(p)}{p.id === l.captain ? <>{' '}<b className="mt-c" title="Captain">C</b></> : p.id === l.vice ? <>{' '}<b className="mt-c v" title="Vice-captain">V</b></> : null}</span>
				<small>{code(p.team)} · {money(p.price)} · {fix(p, b.k)} · {p.xp[b.k].toFixed(1)}</small>{doubt(p)}</div>;
			return <details className="mt-details" open={a.verdict === 'planned' && !phone}><summary>The GW{b.gw} {CHIP_NAMES[a.name]} squad · {l.points.toFixed(1)} expected points</summary>
				<div className="mt-pitch">{['G', 'D', 'M', 'F'].map((pos) => <div key={pos} className="mt-row">{l.xi.map(P).filter((p) => p.pos === pos).map(row)}</div>)}</div>
				<div className="stats-label mt-sub">Bench, in order</div>
				<div className="mt-row mt-bench">{l.bench.map(P).map(row)}</div>
				<div className="stats-note">Squad cost {money(cost)}, at today's prices.{nextWeeks && <> Expected points if kept: {nextWeeks}.</>}</div>
			</details>;
		};
		const doubt = (p: PlanPlayer) => tag(p) && <>{' '}<span className="bet-tag warn">{tag(p)}</span></>;
		const H = weeks.length, ctx = r.prep.ctx, owned = d.owned ?? t.owned;
		const k = Math.max(0, weeks.findIndex((w) => w.gw === selectedGW));
		const week = weeks[k], made = k === 0 && (r.lock ? !own[week.gw] : !!own[week.gw]?.made);
		const h: Kit = { d, ctx, k, week, P, nm, code, fix, tag, owned: (id) => owned?.[id] ?? -1 };
		// the week's line-up: the plan's, or the visitor's own while it has the same fifteen
		const xpOf = (id: number) => P(id).xp[k];
		const planPick: Pick = { xi: week.lineup.xi, bench: week.lineup.bench, captain: week.lineup.captain, vice: week.lineup.vice };
		const posOf = (id: number) => P(id).pos;
		const mineUp = !canLock && picks[week.gw] ? restorePick(picks[week.gw], planPick, posOf, xpOf) : null;
		const lu = mineUp ?? planPick;
		// with the chip played that week, less any points the transfers cost
		const points = pickPoints(lu, xpOf) + (week.chip === '3xc' ? xpOf(lu.captain) : week.chip === 'bboost' ? lu.bench.reduce((a, id) => a + xpOf(id), 0) : 0) - week.hits;
		// TheCorner FC's team follows the plan: only what was done in the coming week is told to it, until it is saved
		const fixed = canLock && (k > 0 || made);
		// a change to this week's transfers: kept in this browser, and the weeks after planned again from it
		const change = (moves: Move[]) => { setSheet(null); setOwn(rec ? changeWeek(own, weeks, week.gw, moves) : changeOwnWeek(own, week.gw, moves)); };
		const toggle = <RecToggle on={rec} onChange={(v) => { setSheet(null); setRec(v); }} />;
		const bring = (out: number, inn: number) => {
			const moves = setMove(week.moves, out, inn);
			if (moves.length && !Planner.apply(ctx, before(k), moves)) { setSheet(null); setNote("That transfer doesn't fit the money or the three-a-club limit."); return; }
			change(moves);
		};
		const useChip = (c: Chip, gw: number | null, swaps?: Move[]) => {
			const next = { ...used };
			if (gw == null) delete next[chipKey(c)]; else next[chipKey(c)] = gw;
			setUsed(next);
			if (pins[c.name] != null) pin(c.name, null);
			if (swaps) setOwn({ ...own, [t.next_event]: { moves: swaps, made: true } });
		};
		const inNow = new Set(week.moves.map((m) => m.in));
		const setPick = (p: Pick | null) => setPicks((x) => {
			const n = { ...x };
			if (p) n[week.gw] = p; else delete n[week.gw];
			for (const gw of Object.keys(n)) if (+gw < t.next_event) delete n[+gw];
			savePicks(store(), t.entry, t.season, n);
			return n;
		});
		const trySwap = (a: number, b: number) => {
			const res = swap(lu, a, b, posOf, xpOf);
			if (!res) return false;
			if ('error' in res) { setNote(res.error); return false; }
			setNote(''); setPick(res.pick);
			return true;
		};
		// who a player can swap with, for his sheet and to light the places he can be dropped
		const swapsFor = (id: number) => [...lu.xi, ...lu.bench].filter((o) => { const s = swap(lu, id, o, posOf, xpOf); return !!s && 'pick' in s; });
		const lit = dragging ? new Set(swapsFor(+dragging)) : null;
		dropRef.current = (id, target) => { if (target.startsWith('p:')) trySwap(+id, +target.slice(2)); };
		canDragRef.current = () => !canLock;
		function step(delta: number) {
			const target = weeks[k + delta];
			if (target) selectGW(target.gw);
		}
		// who might not start, by our chance of it, of the fifteen owned before this week's moves (the best line-up
		// leaves most of them out already). The coming week only: later ones are too far off to say
		const risks = k === 0 ? Planner.atRisk(ctx, before(0).squad, 0) : [];
		// nobody under the line: the least certain of them, so the week's one doubt is still named
		const least = k === 0 && !risks.length ? before(0).squad.map(P).filter((p) => p.start[0] != null).sort((a, b) => a.start[0]! - b.start[0]!)[0] : undefined;
		const pct = (p: PlanPlayer) => `${Math.round(100 * (p.start[k] ?? 0))}%`;
		const card = (p: PlanPlayer, onBench = false) => {
			const risky = risks.includes(p.id);
			const role = p.id === lu.captain ? 'Captain' : p.id === lu.vice ? 'Vice-captain' : null;
			const cls = `fn-pl pdrag${lit ? (lit.has(p.id) ? ' can' : p.id === +dragging! ? '' : ' cant') : ''}${over === `p:${p.id}` ? ' over' : ''}${inNow.has(p.id) ? ' new' : ''}`;
			return <div key={p.id} className={cls} title={p.name} data-drop={`p:${p.id}`} role="button" tabIndex={0}
				aria-label={`${p.name}${role ? `, ${role.toLowerCase()}` : ''}${inNow.has(p.id) ? ', new this week' : ''}: ${p.xp[k].toFixed(1)} expected points${risky ? `, ${pct(p)} to start` : ''}`}
				{...dragProps(String(p.id))}
				onClick={() => openPlayer(p.id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPlayer(p.id); } }}>
				{!onBench && <Shirt d={d} team={p.team} code={code(p.team)} />}
				<b>{nm(p)}</b>
				<span className="fn-big">{p.xp[k].toFixed(1)}</span>
				{role && <em className={role === 'Captain' ? undefined : 'v'}>{role[0]}</em>}
				{risky ? <span className="fn-doubt">{pct(p)}</span> : tag(p) && <span className="fn-doubt">{tag(p)}</span>}
			</div>;
		};
		// a swipe across the team: the week before or after
		const swipe = {
			onTouchStart: (e: TouchEvent) => { dragged.current = false; touch.current = e.touches.length === 1 ? e.touches[0] : null; },
			onTouchCancel: () => { touch.current = null; },
			onTouchEnd: (e: TouchEvent) => {
				const start = touch.current, end = e.changedTouches[0];
				touch.current = null;
				if (!start || dragged.current) return;
				const dx = end.clientX - start.clientX;
				if (Math.abs(dx) > 45 && Math.abs(dx) > 1.5 * Math.abs(end.clientY - start.clientY)) step(dx < 0 ? 1 : -1);
			}
		};
		const pitch = <div className="fn-pit">
			{note && <p className="fn-toast" role="status">{note}</p>}
			{['F', 'M', 'D', 'G'].map((pos) => <div key={pos} className="fn-row">{lu.xi.map(P).filter((p) => p.pos === pos).map((p) => card(p))}</div>)}
		</div>;
		const bench = <div className="fn-bench"><b>Bench</b>{lu.bench.map(P).map((p) => card(p, true))}</div>;
		// what the plan is worth over changing nothing, or that the line-up is the visitor's own
		const moved = r.rec.weeks.filter((w) => w.moves.length), count = moved.reduce((a, w) => a + w.moves.length, 0), more = r.rec.total - r.rec.hold;
		const sum = <div className="fn-sum">
			{mineUp ? <span className="mt-own">Your own line-up, saved on this device{' '}<button type="button" className="fn-link" onClick={() => setPick(null)}>Use the best</button></span>
				: <span>{!rec ? 'Your team as it is' : !count ? 'Your team is best left alone' : <>{count} {count === 1 ? 'move' : 'moves'} by GW{moved[moved.length - 1].gw}: <b>+{Math.round(more)} points</b></>}</span>}
			{toggle}</div>;
		// who to worry about before the deadline: a tap opens him, to transfer out or bench
		const named = risks.length ? risks.slice(0, 3).map(P) : least ? [least] : [];
		const risk = k === 0 && !passed && named.length > 0 && <div className={`fn-risk${risks.length ? '' : ' ok'}`} id="mt-risk">
			<span>{risks.length ? 'Might not start' : 'Least sure to start'}</span>{named.map((p) => <button key={p.id} type="button" aria-label={`${p.name}: ${pct(p)} to start. See your options`} onClick={() => (week.squad.includes(p.id) ? openPlayer(p.id) : setTab('moves'))}>{nm(p)} <b>{pct(p)}</b></button>)}{risks.length > 3 && <span>+{risks.length - 3}</span>}</div>;
		// the week's moves: one in full, more as a line each
		const ahead = Math.max(1, Math.min(Planner.LOOK, r.prep.ctx.H - k));
		const man = (p: PlanPlayer, price = p.price): Man => ({ name: nm(p), team: p.team, price });
		const swaps = week.moves.length === 1 ? <button type="button" className="fn-mv" aria-label={`GW${week.gw}: sell ${nm(P(week.moves[0].out))}, buy ${nm(P(week.moves[0].in))}. See the transfers`} onClick={() => setTab('moves')}>
				<SwapCard d={d} out={man(P(week.moves[0].out), before(k).sell[week.moves[0].out])} inn={man(P(week.moves[0].in))} gain={gainOf(week.moves[0], k)} weeks={ahead} /></button>
			: week.moves.length ? <button type="button" className="fn-mv" onClick={() => setTab('moves')}>{week.moves.slice(0, week.moves.length > 3 ? 2 : 3).map((m) => <span key={m.out} className="fn-mvl"><Shirt d={d} team={P(m.out).team} code="" /><s>{nm(P(m.out))}</s><i>→</i><Shirt d={d} team={P(m.in).team} code="" /><b>{nm(P(m.in))}</b></span>)}
				{week.moves.length > 3 && <span className="fn-mvl">and {week.moves.length - 2} more ›</span>}</button>
			: rec ? <p className="fn-mv fn-keep">{week.ft < Planner.MAX_FT ? 'No move this week: save the transfer' : 'No move this week'}</p> : null;

		const planOwn = Object.entries(own).some(([, w]) => !w.made);
		const transfers = <Moves h={h} gainOf={(m) => gainOf(m, k)} sell={before(k).sell} points={points} own={!rec || !!own[week.gw] || made} made={made} fixed={fixed} toggle={toggle} ft={k === 0 ? ftSelect : <><small>Free transfers</small><b>{week.ft}</b></>}
			onChange={(out) => setSheet({ kind: 'in', id: week.moves.find((m) => m.out === out)!.in })} onRemove={(m) => change(week.moves.filter((x) => x !== m))} onAdd={() => setSheet({ kind: 'out' })}
			onReset={planOwn && !fixed ? () => setOwn(Object.fromEntries(Object.entries(own).filter(([, w]) => w.made))) : undefined}>
			{k === 0 && t.made.length > 0 && <div className="stats-note">Already made in the game: {t.made.map((m) => `${m.out_name} → ${m.in_name}`).join(', ')}.</div>}
			{k === 0 && <>
				{made
					? <div className="mt-locked"><span>✓ {week.moves.length ? 'Made' : 'No transfers'}{r.lock && <> <LocalTime iso={r.lock.locked_at} show="day" />, <LocalTime iso={r.lock.locked_at} show="time" /></>}</span>
						{!passed && <button type="button" className="filter-chip" id="mt-unlock" disabled={busy} onClick={() => lockIn(true)}>Undo</button>}</div>
					: !passed && <div className="mt-lock"><button type="button" className="mt-btn" id="mt-lock" disabled={busy || working} onClick={() => lockIn(false)}>{week.moves.length ? "I've made these transfers" : "I'm making none"}</button></div>}
				{!made && !passed && rec && <button type="button" className="show-all" id="mt-different" onClick={() => { setRec(false); setOwn(Object.fromEntries(Object.entries(own).filter(([gw]) => +gw !== t.next_event))); setSheet({ kind: 'out' }); }}>I did something different</button>}
				<div className="stats-note">{made ? (canLock ? 'Saved to your account. Undo to change it.' : 'Made different ones? Change, remove or add them above.') : rec ? '' : 'Add what you did in the game, then tap the button.'}{!canLock && ' Kept in this browser.'}</div>
				{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
			</>}
			{canLock && !k && <p className="stats-note">
				<a className="team-link" href="/fantasy-record">Review past decisions</a>
				{recorded && ' · Default advice saved on this device.'}
				{!!feedback?.caution && ' Recent losses add a ' + feedback.caution.toFixed(2) + ' point margin per optional transfer.'}
			</p>}
		</Moves>;
		// the coming week's, once made: judged on expected points until it starts, then on the game's
		const coming = made && week.moves.length ? week.moves.map((m) => ({ out: nm(P(m.out)), in: nm(P(m.in)), outPts: P(m.out).xp[0], inPts: P(m.in).xp[0] })) : null;
		const isOwn = (gw: number) => !!own[gw] || (gw === t.next_event && !!r.lock);
		const foot = <div className="stats-note">
			Expected points are {d.model}'s, as on Fantasy points. The plan searches the next {H} gameweeks for the transfers that add the most:
			each week it rolls the free transfer or makes one, two or three moves, and a move beyond the free ones costs 4 points.
			A player listed as out with no expected points in any of those weeks is sold in the first week, even at a cost.
			A squad is scored by its best line-up with the captain doubled, plus a little for the bench; each later week counts 10% less than the one before,
			and a free transfer still banked at the end is worth 1.5 points. Selling prices keep half of any rise, as the game does.
			Later weeks are a sketch: each week the plan is worked out again with the latest predictions.
			Squad, bank, free transfers and chips come from your team's page in the game{canLock ? ' (updated at 07:00, 13:00 and 19:00 UTC)' : ', read again after an hour'}. A guide, not advice.</div>;
		const plan = <PlanList h={h} plan={r.rec} own={isOwn} foot={foot} onPick={(gw) => { setRec(true); selectGW(gw); }} />;
		const chipsEl = <Chips h={h} chips={chips} advice={r.chips} marked={(c) => used[chipKey(c)] != null && t.chips.find((x) => chipKey(x) === chipKey(c))?.played == null}
			next={t.next_event} pins={pins} onPin={pin} onUse={useChip} squadOf={chipSquad} swapsOf={chipSwaps} />;
		const squad = <Squad h={h} starts={lu.xi} onOpen={openPlayer} />;
		const openId = sheet?.kind === 'player' && week.squad.includes(sheet.id) ? sheet.id : null;
		const sheetEl = sheet?.kind === 'out' ? <OutSheet h={h} onPick={(id) => setSheet({ kind: 'in', id })} onClose={() => setSheet(null)} />
			: sheet?.kind === 'in' && week.squad.includes(sheet.id) ? <InSheet key={sheet.id} h={h} out={sheet.id} onPick={(inn) => bring(sheet.id, inn)} onClose={() => setSheet(null)} />
			: openId != null && <PlayerSheet h={h} fixed={fixed} line={!canLock} p={P(openId)} weeks={weeks.map((w) => w.gw)} lu={lu} sell={before(k).sell[openId]}
				move={week.moves.find((m) => m.in === openId)} swaps={swapsFor(openId)}
				onSwap={(o) => { if (trySwap(openId, o)) setSheet(null); }} onOut={() => setSheet({ kind: 'in', id: openId })} onBack={(m) => change(week.moves.filter((x) => x !== m))}
				onRole={(role) => setPick({ ...lu, ...(role === 'captain' ? { captain: openId, vice: lu.vice === openId ? lu.captain : lu.vice } : { vice: openId, captain: lu.captain === openId ? lu.vice : lu.captain }) })}
				onClose={() => setSheet(null)} />;

		// a phone: one part at a time, by the tabs at its foot; wider: the team, and the other three beside it
		const on: Tab = phone || tab !== 'team' ? tab : 'moves';
		const tabs: [Tab, string][] = [['team', 'My team'], ['moves', week.moves.length ? `Transfers ${week.moves.length}` : 'Transfers'], ['chips', 'Chips'], ['results', 'Results']];
		const pane = (name: Tab, body: ReactNode) => <div className="fn-pane" role="tabpanel" data-pane={name} hidden={on !== name}>{on === name && body}</div>;
		return <div className="fn fn-plan" data-tab={on} aria-busy={working}>
			<div className="fn-wks" role="group" aria-label="Choose gameweek">{weeks.map((w, i) => <button key={w.gw} type="button" ref={i === k ? inView : undefined} aria-pressed={i === k} aria-label={`Gameweek ${w.gw}: ${Math.round(i === k ? points : w.points)} points`} onClick={() => selectGW(w.gw)}>
				GW{w.gw}<b className="fn-big">{Math.round(i === k ? points : w.points)}</b></button>)}</div>
			<section className="fn-stage" data-pane="team" {...swipe} aria-label={`Your team for gameweek ${week.gw}`}>{sum}{risk}{swaps}{pitch}{bench}</section>
			<section className="fn-panes">
				{pane('moves', <>{note && <p className="fn-warn" role="status">{note}</p>}{transfers}
					<h2 className="stats-label mt-sub">Every week</h2>{plan}
					<details className="mt-details" id="mt-squad"><summary>Your squad's figures and fixtures</summary>{squad}</details></>)}
				{pane('chips', chipsEl)}
				{pane('results', <PastTransfers entry={t.entry} gw={t.next_event} coming={coming} />)}
			</section>
			<nav className="fn-tabs" role="tablist" aria-label="Planner">{tabs.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={on === key} onClick={() => setTab(key)}>{label}</button>)}</nav>
			{sheetEl}
		</div>;
	}
}
// the chosen week's tile, brought into its strip's view without moving the page
const inView = (el: HTMLButtonElement | null) => {
	const strip = el?.parentElement;
	if (!el || !strip) return;
	const left = el.offsetLeft - strip.offsetLeft;
	if (left < strip.scrollLeft || left + el.offsetWidth > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = left - 8;
};

// A player's sheet (tapped on the pitch, bench or squad list): his next gameweeks and figures, a
// transfer, the armband, and who he can swap with (the same as dragging him onto them)
// fixed: no transfers here; line: the line-up can be changed
function PlayerSheet({ h, fixed, line, p, weeks, lu, sell, move, swaps, onSwap, onOut, onBack, onRole, onClose }: {
	h: Kit; fixed: boolean; line: boolean; p: PlanPlayer; weeks: number[]; lu: Pick; sell: number | undefined; move: Move | undefined; swaps: number[];
	onSwap: (other: number) => void; onOut: () => void; onBack: (m: Move) => void; onRole: (role: 'captain' | 'vice') => void; onClose: () => void;
}) {
	const { k, P, nm, fix, code } = h, tag = h.tag(p), starts = lu.xi.includes(p.id);
	const ahead = weeks.map((gw, j) => ({ gw, j })).slice(k, k + 5);
	return <Sheet label={p.name} onClose={onClose} head={<>
		<b>{p.name}</b>
		<small>{code(p.team)} · {FPL_POS[p.pos]} · {money(p.price)}{sell != null && sell !== p.price ? ` (sells ${money(sell)})` : ''}{tag ? ' · ' : ''}{tag && <span className="bet-tag warn">{tag}</span>}</small></>}>
		<div className="mt-sh-weeks">
			{ahead.map(({ gw, j }) => <div key={gw} className={j === k ? 'on' : undefined}><span>GW{gw}</span><b>{p.fixtures[j]?.length ? p.xp[j].toFixed(1) : '–'}</b><small>{fix(p, j)}</small></div>)}
		</div>
		<div className="mt-sum">
			<div><small>To start</small><b>{p.start[k] == null ? '–' : `${Math.round(100 * p.start[k]!)}%`}</b></div>
			<div><small>Minutes</small><b>{p.missing ? '–' : Math.round(p.minutes[k])}</b></div>
			<div><small>Owned</small><b>{ownedLabel(h.owned(p.id))}</b></div>
			<div><small>Goals</small><b>{p.goals[k].toFixed(2)}</b></div>
			<div><small>Assists</small><b>{p.assists[k].toFixed(2)}</b></div>
			<div><small>Next {ahead.length}</small><b>{nextPts(p, k).toFixed(1)}</b></div>
		</div>
		{p.penalty[k] >= 0.15 && <div className="stats-note">Penalties: {p.penalty[k].toFixed(2)} of his {p.xp[k].toFixed(2)} expected points.</div>}
		{!fixed && <div className="mt-sh-roles">
			<button type="button" className="mt-btn" id="mt-out" onClick={onOut}>{move ? 'Pick someone else' : 'Transfer out'}</button>
			{move && <button type="button" className="filter-chip" onClick={() => onBack(move)}>Keep {nm(P(move.out))} instead</button>}
		</div>}
		{line && <>
		{starts && <div className="mt-sh-roles">
			<button type="button" className="filter-chip" disabled={lu.captain === p.id} aria-pressed={lu.captain === p.id} onClick={() => onRole('captain')}>{lu.captain === p.id ? 'Captain' : 'Make captain'}</button>
			<button type="button" className="filter-chip" disabled={lu.vice === p.id} aria-pressed={lu.vice === p.id} onClick={() => onRole('vice')}>{lu.vice === p.id ? 'Vice-captain' : 'Make vice-captain'}</button>
		</div>}
		<div className="stats-label">{starts ? 'Bench him for' : lu.bench.includes(p.id) && swaps.some((o) => lu.bench.includes(o)) && !swaps.some((o) => lu.xi.includes(o)) ? 'Reorder the bench' : 'Bring him on for'}</div>
		{swaps.length ? <div className="mt-sh-swaps">{swaps.map((o) => <button key={o} type="button" className="filter-chip" onClick={() => onSwap(o)}>
			{lu.bench.includes(o) && lu.bench.includes(p.id) ? 'Swap with ' : ''}{nm(P(o))} <small>{FPL_POS[P(o).pos]} · {P(o).xp[k].toFixed(1)}</small></button>)}</div>
			: <div className="stats-note">No swap keeps a legal team.</div>}
		<div className="stats-note">Or hold him a moment and drag him onto a player.</div>
		</>}
	</Sheet>;
}
