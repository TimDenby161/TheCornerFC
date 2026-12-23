// My FPL team (web/src/routes/(app)/my-fpl-team): a team with a transfer plan and chip advice,
// worked out here in the browser by fplPlanner.js. The owner's own team comes from the FPL job
// (fpl_team), and "I've made these transfers" saves a lock for the gameweek to the owner's account.
// Any other signed-in visitor types their team ID (owner's decision 2026-12-13: the planner is free
// for signed-in accounts): the team comes from /fantasy/team, the predictions from /fantasy/points,
// and transfers they say they have made, or chips they have played, are kept in their browser
// (ownPlan.ts) until the deadline shows them. The tabs' contents are in PlannerParts.tsx.
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { shortName } from '../../../web/src/lib/club.ts';
import { CHIP_NAMES, codeOf, predRows, entryOf, FPL_ENTRY_KEY, FPL_POS, FPL_STATUS, ourTeam, ownedLabel, type Chip, type Lock, type PredDoc, type TeamDoc } from '../../../web/src/lib/fantasy.ts';
import * as Planner from '../../../web/src/lib/fplPlanner.js';
import type { ChipAdvice, Move, Plan, PlanPlayer, Prep } from '../../../web/src/lib/fplPlanner.js';
import { Pane, Segments, Sheet, usePhone } from './FantasyParts.tsx';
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
	const note = (text: string) => <div className="stats-card"><div className="stats-note">{text}</div></div>;
	const corner = { name: t?.name ?? null, entry: t?.entry ?? null };
	const onView = (v: 'mine' | 'corner') => setOther(v === 'mine');
	return <div id="myteam-body">
		{!email ? <Visitor />
			: owner.status === 'idle' || owner.status === 'busy' ? note('Loading…')
			: owner.status !== 'ok' ? <Visitor />
			: other ? <Visitor onName={setMine} corner={corner} onView={onView} />
			: <><TeamBar mine={mine} corner={corner.name} view="corner" onView={onView} entry={null} />
				{!t ? note('The team appears after the next FPL update.')
					: !d ? note('No predictions for the coming gameweeks yet.')
					: <Team key={t.entry} owner={owner} t={t} d={d} canLock />}</>}
	</div>;
}

// Where the points can't be had without an account (the database decides): what the planner does, and a free account to get it
function SignUp() {
	return <div className="stats-card">
		<div className="stats-label">Transfer planner</div>
		<p className="fpl-text">Type your fantasy team ID and get the best transfers for every gameweek left, your line-up and captain,
			and the week to play each chip, from our expected points for every Premier League player.</p>
		<div className="mt-lock"><a role="button" className="mt-btn owner-signin" href="/account?view=signin">Sign up free</a></div>
		<div className="stats-note">Free with an account. Already have one? The same button signs you in.</div>
	</div>;
}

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
	const bar = (onChange?: () => void) => <TeamBar mine={team?.name ?? null} corner={corner?.name} view="mine" onView={onView} entry={team ? entry : null}
		same={corner?.entry != null && corner.entry === entry} onChange={onChange} />;
	const save = (e: FormEvent) => {
		e.preventDefault();
		const id = entryOf(typed);
		if (id) void load(id); else setMsg("That isn't a team ID: it's a number, up to 8 digits.");
	};
	const top = onView ? bar() : null;
	if (o.points === 'idle' || o.points === 'busy' || (busy && !team)) return <>{top}<div className="stats-card"><div className="stats-note">Loading…</div></div></>;
	if (o.points === 'no' && o.error === 'Sign in to see this') return <SignUp />;
	if (o.points === 'no') return <div className="stats-card"><div className="stats-note mt-warn" role="alert">{o.error || "Couldn't load the predictions just now."}</div></div>;
	if (!d) return <div className="stats-card"><div className="stats-note">No predictions for the coming gameweeks yet.</div></div>;
	if (!t) return <>{top}<div className="stats-card">
		<h1 className="mt-hook">Who to buy. <em>Who to sell.</em></h1>
		<p className="mt-hook-sub">Your best transfers, captain and chips, planned to the end of the season.</p>
		<TopPicks d={d} />
		<form className="fpl-team-id" id="mt-team-id" onSubmit={save}>
			<label htmlFor="mt-entry">Your fantasy team ID</label>
			<div className="fpl-team-id-row">
				<input id="mt-entry" className="table-search" inputMode="numeric" autoComplete="off" placeholder="e.g. 1234567" value={typed} onChange={(e) => setTyped(e.currentTarget.value)} />
				<button type="submit" className="filter-chip" disabled={busy}>Plan</button>
			</div>
			<div className="stats-note">It's the number after /entry/ in the address of your team's Points page. Kept in this browser only.</div>
		</form>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div></>;
	return <>
		{bar(() => { setTyped(String(entry ?? '')); setMsg(''); setTeam(null); })}
		<Team key={t.entry} owner={o} t={t} d={d} canLock={false} />
	</>;
}

// The coming gameweek's three highest expected scores: what the plan is made of, before a team is typed
function TopPicks({ d }: { d: PredDoc }) {
	const gw = d.gameweeks[0];
	const top = useMemo(() => predRows(d).map((p) => ({ p, xp: p.cells.filter((c) => c.gw === 0).reduce((s, c) => s + c.xp, 0) }))
		.sort((a, b) => b.xp - a.xp).slice(0, 3), [d]);
	if (!gw || !top.length) return null;
	return <div className="mt-top" id="mt-top"><div className="stats-label">Most points expected, GW{gw.id}</div>
		<ol>{top.map(({ p, xp }) => <li key={p.player}><Shirt d={d} team={p.team} code={codeOf(d, p.team)} />
			<span>{shortName(p.name)}</span><b>{xp.toFixed(1)}</b></li>)}</ol></div>;
}

type Tab = 'team' | 'moves' | 'plan' | 'chips' | 'squad';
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
	// the suggested transfers shown, or only the team's own: off at first on a visitor's own team (owner,
	// 2026-12-23), on for TheCorner FC's, which follows them; the choice is kept in this browser
	const recKey = `mt-rec:${canLock ? 'corner' : 'mine'}`;
	const [rec, setRecState] = useState(() => { const v = store()?.getItem(recKey); return v == null ? canLock : v === '1'; });
	const setRec = (v: boolean) => { setRecState(v); try { store()?.setItem(recKey, v ? '1' : '0'); } catch { /* kept for this visit */ } };
	const [past, setPast] = useState(false);                    // Transfers: past ones, not the gameweek's
	const [show, setShow] = useState<'pts' | 'price'>('pts');   // what a player's token shows under his name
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
	const waiting = r === null ? <div className="stats-card"><div className="stats-note">Planning…</div></div>
		: !r ? <div className="stats-card"><div className="stats-note">Couldn't plan: the predictions don't cover the next gameweek yet.</div></div> : null;
	if (phone) return <div className="mt-m mt-preview" aria-busy={working}>{waiting ?? planned(r as Result)}</div>;
	return <>
		<div className="stats-card mt-head">
			<div className="mt-title"><b>GW{t.next_event}</b>{' '}
				<span>Deadline <LocalTime iso={t.next_deadline} show="day" />, <LocalTime iso={t.next_deadline} show="time" />{passed ? ' · passed: the page catches up after the deadline' : ''}</span></div>
		</div>
		<div aria-busy={working}>{waiting ?? planned(r as Result)}</div>
	</>;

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
		const value = (p: PlanPlayer) => show === 'price' ? <>{money(p.price)}</> : <>{fix(p, k)} <strong>{p.xp[k].toFixed(1)}</strong></>;
		const card = (p: PlanPlayer) => {
			const role = p.id === lu.captain ? 'Captain' : p.id === lu.vice ? 'Vice-captain' : null;
			const cls = `mt-player pdrag${lit ? (lit.has(p.id) ? ' mt-can' : p.id === +dragging! ? '' : ' mt-cant') : ''}${over === `p:${p.id}` ? ' mt-over' : ''}`;
			return <div key={p.id} className={cls} title={p.name} data-drop={`p:${p.id}`} role="button" tabIndex={0}
				aria-label={`${p.name}${role ? `, ${role.toLowerCase()}` : ''}: ${p.xp[k].toFixed(1)} expected points`}
				{...dragProps(String(p.id))}
				onClick={() => openPlayer(p.id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPlayer(p.id); } }}>
				<Shirt d={d} team={p.team} code={code(p.team)} />
				{inNow.has(p.id) && <span className="mt-new" title="Transferred in this week">IN</span>}
				{role && <b className={role === 'Captain' ? 'mt-c' : 'mt-c v'} title={role}>{role[0]}</b>}
				<span className="mt-nm">{nm(p)}</span>
				<small>{value(p)}</small>{doubt(p)}
			</div>;
		};
		const pitch = <div className="mt-pitch"
			onTouchStart={(e) => { dragged.current = false; touch.current = e.touches.length === 1 ? e.touches[0] : null; }}
			onTouchCancel={() => { touch.current = null; }}
			onTouchEnd={(e) => {
				const start = touch.current, end = e.changedTouches[0];
				touch.current = null;
				if (!start || dragged.current) return;
				const dx = end.clientX - start.clientX;
				if (Math.abs(dx) > 45 && Math.abs(dx) > 1.5 * Math.abs(end.clientY - start.clientY)) step(dx < 0 ? 1 : -1);
			}}>
			<svg className="mt-lines" viewBox="0 0 600 400" preserveAspectRatio="none" aria-hidden="true">
				<rect x="12" y="6" width="576" height="388" />
				<path d="M12 200H588M168 6V76H432V6M236 6V32H364V6M168 394V324H432V394M236 394V368H364V394" />
				<circle cx="300" cy="200" r="54" />
			</svg>
			{toggle}
			{['G', 'D', 'M', 'F'].map((pos) => <div key={pos} className="mt-row">{lu.xi.map(P).filter((p) => p.pos === pos).map(card)}</div>)}
		</div>;
		const bench = <div className="mt-row mt-bench">{lu.bench.map(P).map(card)}</div>;
		const penaltyNotes = lu.bench.map(P).filter(p => p.penalty[k] >= 0.15).map(p =>
			<div key={p.id} className="stats-note mt-warn">Check {nm(p)} on the bench. Penalties already contribute {p.penalty[k].toFixed(2)} of his {p.xp[k].toFixed(2)} expected points.</div>);
		const ownNote = mineUp && <div className="stats-note mt-own"><span>Your line-up for GW{week.gw}, saved on this device (the best: {week.lineup.points.toFixed(1)} xPts).</span>{' '}
			<button type="button" className="show-all" onClick={() => setPick(null)}>Use the best</button></div>;
		const noteLine = note && <div className="stats-note mt-warn mt-note" role="status">{note}</div>;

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
		const movesPane = <>
			<div className="mt-which" role="group" aria-label="Transfers shown">
				<button type="button" aria-pressed={!past} onClick={() => setPast(false)}>GW{week.gw}</button>
				<button type="button" id="mt-past" aria-pressed={past} onClick={() => setPast(true)}>Past transfers</button></div>
			{past ? <PastTransfers entry={t.entry} gw={t.next_event} coming={coming} /> : transfers}
		</>;
		const isOwn = (gw: number) => !!own[gw] || (gw === t.next_event && !!r.lock);
		const foot = <div className="stats-note">
			Expected points are {d.model}'s, as on Fantasy points. The plan searches the next {H} gameweeks for the transfers that add the most:
			each week it rolls the free transfer or makes one, two or three moves, and a move beyond the free ones costs 4 points.
			A player listed as out with no expected points in any of those weeks is sold in the first week, even at a cost.
			A squad is scored by its best line-up with the captain doubled, plus a little for the bench; each later week counts 10% less than the one before,
			and a free transfer still banked at the end is worth 1.5 points. Selling prices keep half of any rise, as the game does.
			Later weeks are a sketch: each week the plan is worked out again with the latest predictions.
			Squad, bank, free transfers and chips come from your team's page in the game{canLock ? ' (updated at 07:00, 13:00 and 19:00 UTC)' : ', read again after an hour'}. A guide, not advice.</div>;
		const plan = <PlanList h={h} plan={r.rec} own={isOwn} foot={foot} onPick={(gw) => { setRec(true); setPast(false); selectGW(gw); if (phone) setTab('moves'); }} />;
		const chipsEl = <Chips h={h} chips={chips} advice={r.chips} marked={(c) => used[chipKey(c)] != null && t.chips.find((x) => chipKey(x) === chipKey(c))?.played == null}
			next={t.next_event} pins={pins} onPin={pin} onUse={useChip} squadOf={chipSquad} swapsOf={chipSwaps} />;
		const squad = <Squad h={h} starts={lu.xi} phone={phone} onOpen={openPlayer} />;
		const openId = sheet?.kind === 'player' && week.squad.includes(sheet.id) ? sheet.id : null;
		const sheetEl = sheet?.kind === 'out' ? <OutSheet h={h} onPick={(id) => setSheet({ kind: 'in', id })} onClose={() => setSheet(null)} />
			: sheet?.kind === 'in' && week.squad.includes(sheet.id) ? <InSheet key={sheet.id} h={h} out={sheet.id} onPick={(inn) => bring(sheet.id, inn)} onClose={() => setSheet(null)} />
			: openId != null && <PlayerSheet h={h} fixed={fixed} line={!canLock} p={P(openId)} weeks={weeks.map((w) => w.gw)} lu={lu} sell={before(k).sell[openId]}
				move={week.moves.find((m) => m.in === openId)} swaps={swapsFor(openId)}
				onSwap={(o) => { if (trySwap(openId, o)) setSheet(null); }} onOut={() => setSheet({ kind: 'in', id: openId })} onBack={(m) => change(week.moves.filter((x) => x !== m))}
				onRole={(role) => setPick({ ...lu, ...(role === 'captain' ? { captain: openId, vice: lu.vice === openId ? lu.captain : lu.vice } : { vice: openId, captain: lu.captain === openId ? lu.vice : lu.captain }) })}
				onClose={() => setSheet(null)} />;

		if (phone) {
			const tabs: [Tab, string][] = [['team', 'Team'], ['moves', week.moves.length ? `Transfers ${week.moves.length}` : 'Transfers'], ['plan', 'Plan'], ['chips', 'Chips'], ['squad', 'Squad']];
			return <>
				<div className="mt-m-bar">
					<button type="button" className="mt-m-step" aria-label="Previous gameweek" disabled={!k} onClick={() => step(-1)}>‹</button>
					<button type="button" className="mt-m-gw" onClick={() => selectGW(weeks[0].gw)} disabled={!k} title={k ? `Back to GW${weeks[0].gw}` : undefined}>
						<b>GW{week.gw}</b>
						<small>{k ? `Back to GW${weeks[0].gw}` : <><LocalTime iso={t.next_deadline} show="day" /> <LocalTime iso={t.next_deadline} show="time" /></>}</small></button>
					<button type="button" className="mt-m-step" aria-label="Next gameweek" disabled={k === H - 1} onClick={() => step(1)}>›</button>
					<div className="mt-m-stats" aria-live="polite">
						<span><b>{points.toFixed(1)}</b><small>{week.hits ? `incl −${week.hits}` : 'xPts'}</small></span>
						<span><b>{money(week.bank)}</b><small>bank</small></span>
						<span><b>{week.ft}</b><small>free</small></span>
					</div>
				</div>
				<Segments label="Planner" tabs={tabs} value={tab} onChange={setTab} />
				<Pane name="team" on={tab === 'team'} className="mt-m-team">
					{noteLine || ownNote || (passed && k === 0 ? <div className="stats-note mt-warn">Deadline passed: the page catches up after it.</div> : null)}
					{pitch}
					<div className="mt-m-benchbar"><span className="stats-label">Bench</span>
						<button type="button" className="mt-m-show" onClick={() => setShow(show === 'pts' ? 'price' : 'pts')} aria-label={`Show ${show === 'pts' ? 'prices' : 'expected points'}`}>
							<span aria-pressed={show === 'pts'}>xPts</span><span aria-pressed={show === 'price'}>£</span></button></div>
					{bench}
				</Pane>
				<Pane name="moves" on={tab === 'moves'} className="mt-m-scroll">
					{noteLine}
					{movesPane}
				</Pane>
				<Pane name="plan" on={tab === 'plan'} className="mt-m-scroll">{plan}</Pane>
				<Pane name="chips" on={tab === 'chips'} className="mt-m-scroll">{chipsEl}</Pane>
				<Pane name="squad" on={tab === 'squad'} className="mt-m-scroll">{squad}</Pane>
				{sheetEl}
			</>;
		}
		return <>
			<div className="stats-card mt-preview">
				<div className="mt-weeks" role="group" aria-label="Choose gameweek">
					<button type="button" aria-label="Previous gameweek" disabled={!k} onClick={() => step(-1)}>‹</button>
					<b className="mt-week-now">GW{week.gw}</b>
					<button type="button" aria-label="Next gameweek" disabled={k === H - 1} onClick={() => step(1)}>›</button>
					<button type="button" className="mt-week-back" hidden={!k} onClick={() => selectGW(weeks[0].gw)}>Back to GW{weeks[0].gw}</button>
				</div>
				<div className="mt-summary" aria-live="polite">
					<b>GW{week.gw} · {points.toFixed(1)} xPts{week.hits > 0 && ` after −${week.hits}`}</b>
					<span>{week.ft} free · {week.moves.length} {made ? 'made' : 'planned'} · {money(week.bank)} left</span>
				</div>
				{pitch}
				<div className="stats-label mt-sub">Bench, in order</div>
				{bench}
				{noteLine}
				{ownNote}
				{penaltyNotes}
				<div className="stats-note">UPPERCASE home · lowercase away · xPts = expected points</div>
			</div>
			<div className="stats-card">{movesPane}</div>
			{/* the plan */}
			<div className="stats-card">{plan}</div>
			{/* chips */}
			<div className="stats-card">{chipsEl}</div>
			{/* squad by week */}
			<div className="stats-card">{squad}</div>
			{sheetEl}
		</>;
	}
}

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
