// My FPL team (web/src/routes/(app)/my-fpl-team): a team with a transfer plan and chip advice,
// worked out here in the browser by fplPlanner.js. The owner's own team comes from the FPL job
// (fpl_team), and "I've made these transfers" saves a lock for the gameweek to the owner's account.
// Any other signed-in visitor types their team ID (owner's decision 2026-12-13: the planner is free
// for signed-in accounts): the team comes from /fantasy/team, the predictions from /fantasy/points,
// and there is no lock (the next FPL lookup reads what they did).
import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { shortName } from '../../../web/src/lib/club.ts';
import { CHIP_GAIN, CHIP_NAMES, entryOf, FPL_ENTRY_KEY, FPL_POS, FPL_STATUS, kitColours, ourTeam, type Lock, type PredDoc, type TeamDoc } from '../../../web/src/lib/fantasy.ts';
import * as Planner from '../../../web/src/lib/fplPlanner.js';
import type { ChipAdvice, Move, Plan, PlanPlayer, Prep } from '../../../web/src/lib/fplPlanner.js';
import { Scroll } from './FantasyParts.tsx';
import { LocalTime } from './LocalTime.tsx';
import { lockTransfers, setLocks, useOwner, usePoints, type Owner } from './owner.ts';

import { historyFor, learning, rememberPlan, scores } from './review.ts';

type Result = { prep: Prep; plan: Plan; chips: ChipAdvice[]; lock: Lock | null; ft: number };
const ORDER: Record<string, number> = { G: 0, D: 1, M: 2, F: 3 };
const money = (tenths: number) => `£${(tenths / 10).toFixed(1)}m`;
// chip weeks the owner has picked ({ wildcard: 12 }), kept in this browser for the season
const pinKey = (t: TeamDoc) => `mt-chip-weeks:${t.entry}:${t.season}`;
function readPins(t: TeamDoc): Record<string, number> {
	try { return JSON.parse(localStorage.getItem(pinKey(t)) || '{}') || {}; } catch { return {}; }
}

export function MyTeamPage({ email }: { email: string | null }) {
	const owner = useOwner(email);
	const t = owner.team, d = owner.fpl;
	// the owner can also plan any other team by its ID, and come back to their own
	const [other, setOther] = useState(false);
	const note = (text: string) => <div className="stats-card"><div className="stats-note">{text}</div></div>;
	const otherButton = <div className="stats-note"><button type="button" className="show-all" id="mt-other-team" onClick={() => setOther(true)}>Plan a different team ID</button></div>;
	return <div id="myteam-body">
		{!email ? <SignUp />
			: owner.status === 'idle' || owner.status === 'busy' ? note('Loading…')
			: owner.status !== 'ok' ? <Visitor email={email} />
			: other ? <Visitor email={email} onBack={() => setOther(false)} />
			: !t ? <>{note('The team appears after the next FPL update.')}{otherButton}</>
			: !d ? note('No predictions for the coming gameweeks yet.')
			: <>{otherButton}<Team owner={owner} t={t} d={d} canLock /></>}
	</div>;
}

// What a signed-out visitor sees: what the planner does, and a free account to get it
function SignUp() {
	return <div className="stats-card">
		<div className="stats-label">Transfer planner</div>
		<p className="fpl-text">Type your fantasy team ID and get the best transfers for up to ten gameweeks ahead, your line-up and captain,
			and the week to play each chip, from our expected points for every Premier League player.</p>
		<div className="mt-lock"><a role="button" className="mt-btn owner-signin" href="/account?view=signin">Sign up free</a></div>
		<div className="stats-note">Free with an account. Already have one? The same button signs you in.</div>
	</div>;
}

// Any other signed-in visitor: their team by the ID they type (kept in this browser, shared with
// Fantasy points' My team), planned from the points every signed-in account gets. onBack: the
// owner's way back to their own team.
function Visitor({ email, onBack }: { email: string; onBack?: () => void }) {
	const o = usePoints(email), d = o.fpl;
	const [entry, setEntry] = useState<number | null>(() => { try { return entryOf(localStorage.getItem(FPL_ENTRY_KEY) ?? ''); } catch { return null; } });
	const [team, setTeam] = useState<TeamDoc | null>(null);
	const [typed, setTyped] = useState(''), [msg, setMsg] = useState(''), [busy, setBusy] = useState(false);
	const load = async (id: number) => {
		setBusy(true); setMsg('');
		try {
			const r = await fetch(`/fantasy/team?entry=${id}`);
			const a = await r.json() as { ok: boolean; error?: string; team?: TeamDoc };
			if (!a.ok || !a.team) { setMsg(a.error || "Couldn't find that team."); setTeam(null); return; }
			setTeam(a.team); setEntry(id);
			try { localStorage.setItem(FPL_ENTRY_KEY, String(id)); } catch { /* private mode: kept for this visit */ }
		} catch { setMsg("Couldn't reach the site just now. Try again in a minute."); }
		finally { setBusy(false); }
	};
	useEffect(() => { if (entry) void load(entry); }, []); // eslint-disable-line react-hooks/exhaustive-deps
	const t = useMemo(() => (team && d ? ourTeam(d, team) : null), [team, d]);
	const back = onBack ? <div className="stats-note"><button type="button" className="show-all" id="mt-own-team" onClick={onBack}>Back to my team</button></div> : null;
	const save = (e: FormEvent) => {
		e.preventDefault();
		const id = entryOf(typed);
		if (id) void load(id); else setMsg("That isn't a team ID: it's a number, up to 8 digits.");
	};
	if (o.points === 'idle' || o.points === 'busy' || (busy && !team)) return <div className="stats-card"><div className="stats-note">Loading…</div></div>;
	if (o.points === 'no') return <div className="stats-card"><div className="stats-note mt-warn" role="alert">{o.error || "Couldn't load the predictions just now."}</div></div>;
	if (!d) return <div className="stats-card"><div className="stats-note">No predictions for the coming gameweeks yet.</div></div>;
	if (!t) return <div className="stats-card">
		<div className="stats-label">Transfer planner</div>
		<form className="fpl-team-id" id="mt-team-id" onSubmit={save}>
			<label htmlFor="mt-entry">Your fantasy team ID</label>
			<div className="fpl-team-id-row">
				<input id="mt-entry" className="table-search" inputMode="numeric" autoComplete="off" placeholder="e.g. 1234567" value={typed} onChange={(e) => setTyped(e.currentTarget.value)} />
				<button type="submit" className="filter-chip" disabled={busy}>Plan</button>
			</div>
			<div className="stats-note">It's the number after /entry/ in the address of your team's Points page. Kept in this browser only.</div>
		</form>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
		{back}
	</div>;
	return <>
		<div className="stats-note">Team ID {entry}{' '}<button type="button" className="show-all" id="mt-change-team" onClick={() => { setTyped(String(entry ?? '')); setMsg(''); setTeam(null); }}>Change team ID</button></div>
		{back}
		<Team owner={o} t={t} d={d} canLock={false} />
	</>;
}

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
	function pin(name: string, gw: number | null) {
		const next = { ...pins };
		if (gw == null) delete next[name]; else next[name] = gw;
		setPins(next);
		try { localStorage.setItem(pinKey(t), JSON.stringify(next)); } catch { /* kept for this visit only */ }
	}
	const lock = locks.get(t.next_event) || null, ftWanted = ftPicked ?? ftFpl;
	// The search takes a moment: "Planning…" is drawn first
	useEffect(() => {
		setR(null);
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
				const plan = Planner.plan(prep, { ft: ftWanted, first, caution: feedback?.caution });
				if (canLock && !lock && ftWanted === ftFpl) setRecorded(rememberPlan(t, prep, plan.weeks[0]));
				setR({ prep, plan, chips: Planner.chipAdvice(prep, plan, t.chips, { locked: !!lock, fixed: pins }), lock, ft: ftWanted });
			} catch (err) { console.error(err); setR(false); }
		}, 20);
		return () => clearTimeout(timer);
	}, [t, d, lock, ftWanted, pins, canLock, ftFpl, feedback]);

	const passed = new Date(t.next_deadline) <= new Date();
	const ftNow = r ? r.ft : ftWanted;
	const code = (id: number | string) => d.teams[id]?.[1] || '';

	async function lockIn(undo: boolean) {
		if (!r || busy) return;
		const res0 = r, P = (id: number) => res0.prep.ctx.players.get(id) as PlanPlayer;
		const transfers = res0.plan.weeks[0].moves.map((m) => ({ out: m.out, in: m.in, out_name: P(m.out).name, in_name: P(m.in).name, sell: res0.prep.start.sell[m.out], buy: P(m.in).price }));
		setBusy(true); setMsg('');
		const res = await lockTransfers({ undo, season: t.season, event: t.next_event, transfers: undo ? undefined : transfers });
		setBusy(false);
		if (!res) { setMsg("Couldn't reach the database: nothing was saved."); return; }
		if (!res.ok) { setMsg(res.error || "Couldn't save that just now."); return; }
		const others = owner.locks.filter((x) => !(x.season === t.season && x.event_id === t.next_event));
		setLocks(undo ? others : [...others, { season: t.season, event_id: t.next_event, transfers, locked_at: res.locked_at || new Date().toISOString() }]);
	}

	return <>
		<div className="stats-card mt-head">
			<div className="mt-title"><b>{t.name}</b>{' '}
				<span>GW{t.next_event} deadline <LocalTime iso={t.next_deadline} show="day" />, <LocalTime iso={t.next_deadline} show="time" />{passed ? ' · passed: the page catches up after the deadline' : ''}</span></div>
			<div className="mt-stats">
				<div><span className="stats-label">Bank</span><b>{money(t.bank)}</b></div>
				<div><label className="stats-label" htmlFor="mt-ft" title="Worked out from your season so far. If the game shows a different number, change it here.">Free transfers</label>
					<select id="mt-ft" className="mt-select" value={ftNow} onChange={(e) => { const n = +e.currentTarget.value; setFtPicked(n === ftFpl ? null : n); }}>
						{[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}</select></div>
				<div><span className="stats-label">Points</span><b>{t.overall_points ?? '–'}</b></div>
				<div><span className="stats-label">Overall rank</span><b>{t.overall_rank ? t.overall_rank.toLocaleString('en-GB') : '–'}</b></div>
			</div>
		</div>
		{r === null ? <div className="stats-card"><div className="stats-note">Planning…</div></div>
			: !r ? <div className="stats-card"><div className="stats-note">Couldn't plan: the predictions don't cover the next gameweek yet.</div></div>
			: planned(r)}
	</>;

	function planned(r: Result) {
		const P = (id: number) => r.prep.ctx.players.get(id) as PlanPlayer;
		const nm = (p: PlanPlayer) => (p.fpl ? p.name : shortName(p.name));
		const fix = (p: PlanPlayer, k: number) => (p.fixtures[k].length ? p.fixtures[k].map((x) => (x.home ? code(x.opponent) : code(x.opponent).toLowerCase())).join(' ') : '–');
		const tag = (p: PlanPlayer) => (p.status && p.status !== 'a' ? (p.status === 'd' ? `${p.chance ?? 50}%` : FPL_STATUS[p.status] || 'Doubtful') : p.missing ? 'No prediction' : '');
		const before = (k: number) => (k === 0 ? r.prep.start : r.plan.weeks[k - 1]);
		const gainOf = (m: Move, k: number) => Planner.moveGain(r.prep, before(k), m, k);
		// a chip's squad against the planned one: who goes, who comes
		const chipSwaps = (a: ChipAdvice): [number, number][] => {
			const best = a.best;
			if (!best?.squad || a.verdict === 'hold') return [];
			const from = before(best.k).squad, out = from.filter((id) => !best.squad!.includes(id)), inn = best.squad.filter((id) => !from.includes(id));
			return out.map((id, i) => [id, inn[i]]);
		};
		// a Wildcard or Free Hit squad in full: its line-up for the chip's week, then the bench
		const chipSquad = (a: ChipAdvice) => {
			const b = a.best;
			if (!b?.squad || a.verdict === 'hold' || (a.name !== 'wildcard' && a.name !== 'freehit')) return null;
			const sq = b.squad, l = Planner.lineup(r.prep.ctx, sq, b.k), cost = sq.reduce((v, id) => v + P(id).price, 0);
			const nextWeeks = a.name === 'wildcard' ? r.prep.ctx.weeks.slice(b.k, b.k + 4).map((g, j) => `GW${g.id} ${Planner.lineup(r.prep.ctx, sq, b.k + j).points.toFixed(1)}`).join(' · ') : '';
			const row = (p: PlanPlayer) => <div key={p.id} className="mt-player"><span className="mt-nm">{nm(p)}{p.id === l.captain ? <>{' '}<b className="mt-c" title="Captain">C</b></> : p.id === l.vice ? <>{' '}<b className="mt-c v" title="Vice-captain">V</b></> : null}</span>
				<small>{code(p.team)} · {money(p.price)} · {fix(p, b.k)} · {p.xp[b.k].toFixed(1)}</small>{doubt(p)}</div>;
			return <details className="mt-details" open={a.verdict === 'planned'}><summary>The GW{b.gw} {CHIP_NAMES[a.name]} squad · {l.points.toFixed(1)} expected points</summary>
				<div className="mt-pitch">{['G', 'D', 'M', 'F'].map((pos) => <div key={pos} className="mt-row">{l.xi.map(P).filter((p) => p.pos === pos).map(row)}</div>)}</div>
				<div className="stats-label mt-sub">Bench, in order</div>
				<div className="mt-row mt-bench">{l.bench.map(P).map(row)}</div>
				<div className="stats-note">Squad cost {money(cost)}, at today's prices.{nextWeeks && <> Expected points if kept: {nextWeeks}.</>}</div>
			</details>;
		};
		const doubt = (p: PlanPlayer) => tag(p) && <>{' '}<span className="bet-tag warn">{tag(p)}</span></>;
		const { weeks } = r.plan, H = weeks.length, ctx = r.prep.ctx;
		const k = Math.max(0, weeks.findIndex((w) => w.gw === selectedGW));
		const week = weeks[k], lu = week.lineup, locked = k === 0 && r.lock;
		function step(delta: number) {
			const target = weeks[k + delta];
			if (target) selectGW(target.gw);
		}
		const card = (p: PlanPlayer) => {
			const kit = kitColours(d.kits?.[p.team]);
			const role = p.id === lu.captain ? 'Captain' : p.id === lu.vice ? 'Vice-captain' : null;
			return <div key={p.id} className="mt-player" title={p.name}>
				<svg viewBox="0 0 48 40" className="mt-shirt" aria-label={d.teams[p.team]?.[0] || 'Club'} role="img">
					<path d="M16 2Q24 7 32 2L42 6L47 17L38 21L36 17V38H12V17L10 21L1 17L6 6Z"
						fill={kit?.shirt || '#eef3fa'} stroke="white" strokeWidth="1.4" strokeLinejoin="round" />
					<path d="M16 2Q24 15 32 2M3 14L11 18M45 14L37 18" fill="none" stroke={kit?.text || '#142238'} strokeWidth="2" />
					<text x="24" y="27" textAnchor="middle" fill={kit?.text || '#142238'}>{code(p.team)}</text>
				</svg>
				{role && <b className={role === 'Captain' ? 'mt-c' : 'mt-c v'} title={role}>{role[0]}</b>}
				<span className="mt-nm">{nm(p)}</span>
				<small>{fix(p, k)} <strong>{p.xp[k].toFixed(1)}</strong></small>{doubt(p)}
			</div>;
		};
		return <>
			<div className="stats-card mt-preview">
				<div className="mt-weeks" role="group" aria-label="Choose gameweek">
					<button type="button" aria-label="Previous gameweek" disabled={!k} onClick={() => step(-1)}>‹</button>
					<div className="mt-week-grid">{weeks.map((w) => <button type="button" key={w.gw} aria-pressed={w === week} onClick={() => selectGW(w.gw)}>GW{w.gw}</button>)}</div>
					<button type="button" aria-label="Next gameweek" disabled={k === H - 1} onClick={() => step(1)}>›</button>
				</div>
				<div className="mt-summary" aria-live="polite">
					<b>GW{week.gw} · {lu.points.toFixed(1)} xPts</b>
					<span>{week.ft} free · {week.moves.length} planned · {money(week.bank)} left</span>
				</div>
				<div className="mt-pitch"
					onTouchStart={(e) => { touch.current = e.touches.length === 1 ? e.touches[0] : null; }}
					onTouchCancel={() => { touch.current = null; }}
					onTouchEnd={(e) => {
						const start = touch.current, end = e.changedTouches[0];
						touch.current = null;
						if (!start) return;
						const dx = end.clientX - start.clientX;
						if (Math.abs(dx) > 45 && Math.abs(dx) > 1.5 * Math.abs(end.clientY - start.clientY)) step(dx < 0 ? 1 : -1);
					}}>
					<svg className="mt-lines" viewBox="0 0 600 400" preserveAspectRatio="none" aria-hidden="true">
						<rect x="12" y="6" width="576" height="388" />
						<path d="M12 200H588M168 6V76H432V6M236 6V32H364V6M168 394V324H432V394M236 394V368H364V394" />
						<circle cx="300" cy="200" r="54" />
					</svg>
					{['G', 'D', 'M', 'F'].map((pos) => <div key={pos} className="mt-row">{lu.xi.map(P).filter((p) => p.pos === pos).map(card)}</div>)}
				</div>
				<div className="stats-label mt-sub">Bench, in order</div>
				<div className="mt-row mt-bench">{lu.bench.map(P).map(card)}</div>
				{lu.bench.map(P).filter(p => p.penalty[k] >= 0.15).map(p =>
					<div key={p.id} className="stats-note mt-warn">Check {nm(p)} on the bench. Penalties already contribute {p.penalty[k].toFixed(2)} of his {p.xp[k].toFixed(2)} expected points.</div>)}
				<div className="stats-note">UPPERCASE home · lowercase away · xPts = expected points</div>
			</div>

			<div className="stats-card">
				<div className="stats-label">GW{week.gw} transfers{locked ? ' · locked in' : ''}</div>
				{canLock && !k && <p className="stats-note">
					<a className="team-link" href="/fantasy-record">Review past decisions</a>
					{recorded && ' · Default advice saved on this device.'}
					{!!feedback?.caution && ' Recent losses add a ' + feedback.caution.toFixed(2) + ' point margin per optional transfer.'}
				</p>}
				{k === 0 && t.made.length > 0 && <div className="stats-note">Already made in FPL: {t.made.map((m) => `${m.out_name} → ${m.in_name}`).join(', ')}.</div>}
				{week.moves.length ? week.moves.map((m) => {
					const o = P(m.out), i = P(m.in), gain = gainOf(m, k);
					return <div key={m.out} className="mt-move"><span><span className="mt-nm">{nm(o)}</span> <small>{FPL_POS[o.pos]} · sell {money(before(k).sell[m.out])} · {o.xp[k].toFixed(1)} xPts</small></span>
						<span className="mt-arrow" aria-label="for">→</span>
						<span><span className="mt-nm">{nm(i)}</span> <small>{code(i.team)} · {money(i.price)} · {i.xp[k].toFixed(1)} xPts</small>{doubt(i)}</span>
						{gain != null && <b className="mt-gain" title="Expected points gained over the plan's weeks, this transfer alone">{gain >= 0 ? '+' : '−'}{Math.abs(gain).toFixed(1)}</b>}</div>;
				}) : <p className="fpl-text">{locked ? 'No more transfers this week.' : 'No transfers planned.'}</p>}
				{week.hits > 0 && <div className="stats-note mt-warn">−{week.hits} points for transfers · {week.points.toFixed(1)} expected points after the hit</div>}
				{k === 0 && <>
				{r.lock
					? <div className="mt-locked"><span>✓ Locked in <LocalTime iso={r.lock.locked_at} show="day" />, <LocalTime iso={r.lock.locked_at} show="time" /></span>
						{!passed && <button type="button" className="filter-chip" id="mt-unlock" disabled={busy} onClick={() => lockIn(true)}>Undo</button>}</div>
					: canLock && !passed && <>
						<div className="mt-lock">
							<button type="button" className="mt-btn" id="mt-lock" disabled={busy} onClick={() => lockIn(false)}>{week.moves.length ? "I've made these transfers" : 'Lock in: no transfers'}</button></div>
						<div className="stats-note">Made different ones? Lock in anyway: the next FPL update (07:00, 13:00 and 19:00 UTC) reads what you actually did.</div>
					</>}
				{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
				</>}
			</div>

			{/* the plan */}
			<div className="stats-card">
				<div className="stats-label">Plan · next {H} gameweeks</div>
				<Scroll><table className="calib-table mt-plan">
					<thead><tr><th>GW</th><th title="Free transfers that week">Free</th><th>Transfers</th><th>Hit</th><th>Captain</th><th>Pts</th></tr></thead>
					<tbody>
						{r.plan.weeks.map((w, k) => <tr key={w.gw} className={w === week ? 'mt-selected' : undefined}><td>GW{w.gw}{k === 0 && r.lock ? ' ✓' : ''}</td><td>{w.ft}</td>
							<td className="mt-plan-moves">{w.moves.length ? w.moves.map((m, j) => <Fragment key={m.out}>{j > 0 && <br />}{nm(P(m.out))} → {nm(P(m.in))}</Fragment>) : <span className="dim-text">Roll</span>}</td>
							<td>{w.hits ? `−${w.hits}` : ''}</td><td>{nm(P(w.lineup.captain))}</td><td><b>{w.points.toFixed(1)}</b></td></tr>)}
					</tbody></table></Scroll>
				<div className="stats-note">{r.plan.total.toFixed(1)} expected points over GW{r.plan.weeks[0].gw}–{r.plan.weeks[H - 1].gw},
					{' '}{(r.plan.total - r.plan.hold).toFixed(1)} more than making no transfers. Later weeks are a sketch: each week the plan is worked out again with the latest predictions.</div>
			</div>

			{/* chips */}
			<div className="stats-card">
				<div className="stats-label">Chips</div>
				{r.chips.map((a) => {
					const b = a.best, gainText = CHIP_GAIN[a.name];
					if (a.played != null && !a.options)
						return <div key={a.name} className="mt-chip"><div><b>{CHIP_NAMES[a.name]}</b><span className="fpl-badge">PLAYED GW{a.played}</span></div></div>;
					if (a.options && a.verdict === 'later' && a.window)
						return <div key={a.name} className="mt-chip"><div><b>{CHIP_NAMES[a.name]}</b><span className="fpl-badge">FROM GW{a.window[0]}</span></div>
							<div className="stats-note">Can be played GW{a.window[0]}–{a.window[1]}: after the gameweeks predicted so far.</div></div>;
					if (!a.options || !a.window) return null;
					const others = a.options.filter((o) => o !== b).slice(0, 4).map((o) => `GW${o.gw} +${o.gain.toFixed(1)}`).join(' · ');
					const swaps = chipSwaps(a);
					return <div key={a.name} className="mt-chip">
						<div><b>{CHIP_NAMES[a.name]}</b>{a.verdict === 'planned' && b ? <span className="fpl-badge pass">PLANNED GW{b.gw}</span> : a.verdict === 'play' && b ? <span className="fpl-badge pass">PLAY GW{b.gw}</span> : a.verdict === 'last' && b ? <span className="fpl-badge pass">LAST CHANCE: GW{b.gw}</span> : <span className="fpl-badge">HOLD</span>}</div>
						<div className="stats-note">
							{a.verdict === 'planned' && b ? <>Your pick: +{b.gain.toFixed(1)} expected points {gainText}.</>
								: a.verdict === 'play' && b ? <>+{b.gain.toFixed(1)} expected points {gainText}.</>
								: a.verdict === 'last' && b ? <>+{b.gain.toFixed(1)} expected points {gainText}: its window closes after GW{a.window[1]}, so play it in its best week left.</>
								: b ? <>Best week so far is GW{b.gw} at +{b.gain.toFixed(1)} {gainText}; it's worth playing from about +{Planner.CHIP_PLAY[a.name]}, usually a double gameweek. Play by GW{a.window[1]}.</>
								: <>No week left for it in the predictions. Play by GW{a.window[1]}.</>}
							{others && <>{' '}Other weeks: {others}.</>}</div>
						<div className="mt-lock"><label className="stats-label" htmlFor={`mt-pin-${a.name}`}>Play in</label>{' '}
							<select id={`mt-pin-${a.name}`} className="mt-select" value={pins[a.name] ?? ''} onChange={(e) => pin(a.name, e.currentTarget.value ? +e.currentTarget.value : null)}>
								<option value="">Best week</option>
								{[...a.options].sort((x, y) => x.gw - y.gw).map((o) => <option key={o.gw} value={o.gw}>GW{o.gw} (+{o.gain.toFixed(1)})</option>)}
								{pins[a.name] != null && !a.options.some((o) => o.gw === pins[a.name]) && <option value={pins[a.name]}>GW{pins[a.name]} (not open)</option>}
							</select></div>
						{chipSquad(a)}
						{swaps.length > 0 && <details className="mt-details"><summary>The {CHIP_NAMES[a.name]} squad's changes</summary>
							{swaps.map(([out, inn]) => <div key={out} className="mt-move"><span className="mt-nm">{nm(P(out))}</span><span className="mt-arrow">→</span><span className="mt-nm">{nm(P(inn))}</span></div>)}
						</details>}
					</div>;
				})}
				<div className="stats-note">Predictions reach GW{ctx.weeks[ctx.weeks.length - 1].id}, so the advice moves as later gameweeks come into view, and double gameweeks only show once FPL schedules them. One chip a gameweek.</div>
			</div>

			{/* squad by week */}
			<div className="stats-card">
				<div className="stats-label">Your squad · expected points</div>
				<Scroll><table className="calib-table mt-squad">
					<thead><tr><th>Player</th><th>Pos</th><th>Price</th>{ctx.weeks.slice(0, H).map((g) => <th key={g.id}>GW{g.id}</th>)}</tr></thead>
					<tbody>
						{[...r.prep.start.squad].map(P).sort((x, y) => ORDER[x.pos] - ORDER[y.pos] || y.xp[0] - x.xp[0]).map((p) =>
							<tr key={p.id}><td className="mt-nm-cell"><span className="mt-nm">{nm(p)}</span>{doubt(p)}</td><td>{FPL_POS[p.pos]}</td>
								<td title={`Selling price ${money(r.prep.start.sell[p.id])}`}>{money(p.price)}</td>
								{ctx.weeks.slice(0, H).map((g, k) => <td key={g.id} className={`fpl-gw${p.fixtures[k].length > 1 ? ' double' : ''}`}>{p.fixtures[k].length ? p.xp[k].toFixed(1) : '–'}<span>{fix(p, k)}</span></td>)}</tr>)}
					</tbody></table></Scroll>
			</div>

			<div className="stats-note mt-foot">
				Expected points are {d.model}'s, as on Fantasy points. The plan searches the next {H} gameweeks for the transfers that add the most:
				each week it rolls the free transfer or makes one, two or three moves, and a move beyond the free ones costs 4 points.
				A player listed as out with no expected points in any of those weeks is sold in the first week, even at a cost.
				A squad is scored by its best line-up with the captain doubled, plus a little for the bench; each later week counts 10% less than the one before,
				and a free transfer still banked at the end is worth 1.5 points. Selling prices keep half of any rise, as the game does.
				Squad, bank, free transfers and chips come from your team's page in the game{canLock ? ' (updated at 07:00, 13:00 and 19:00 UTC)' : ', read again after an hour'}. A guide, not advice.</div>
		</>;
	}
}
