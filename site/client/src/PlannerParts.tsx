// The transfer planner's parts (MyTeamPage.tsx): which team is shown, a week's transfers, the plan by
// gameweek, the chips, the squad's figures, and the list a new player is picked from
import { useEffect, useState, type ReactNode } from 'react';
import { OddWeeks } from './OddWeeks.tsx';
import { CHIP_GAIN, CHIP_NAMES, FPL_POS, kitColours, ownedLabel, type Chip, type PredDoc } from '../../../web/src/lib/fantasy.ts';
import * as Planner from '../../../web/src/lib/fplPlanner.js';
import type { ChipAdvice, Ctx, Move, Plan, PlanPlayer, PlanWeek } from '../../../web/src/lib/fplPlanner.js';
import { Sheet } from './FantasyParts.tsx';

export const money = (tenths: number) => `£${(tenths / 10).toFixed(1)}m`;
const ORDER: Record<string, number> = { G: 0, D: 1, M: 2, F: 3 };
const AHEAD = 5;   // the gameweeks a "next 5" covers

// What every part needs to write a player: worked out once by the page for the week shown
export type Kit = {
	d: PredDoc; ctx: Ctx; k: number; week: PlanWeek; P: (id: number) => PlanPlayer; nm: (p: PlanPlayer) => string;
	code: (id: number | string) => string; fix: (p: PlanPlayer, k: number) => string; tag: (p: PlanPlayer) => string; owned: (id: number) => number;
};
export const nextPts = (p: PlanPlayer, k: number, n = AHEAD) => p.xp.slice(k, k + n).reduce((a, x) => a + x, 0);
const spanLabel = (ctx: Ctx, k: number) => `Next ${Math.min(AHEAD, ctx.weeks.length - k)}`;

export function Shirt({ d, team, code }: { d: PredDoc; team: number | string; code: string }) {
	const kit = kitColours(d.kits?.[team]);
	return <svg viewBox="0 0 48 40" className="mt-shirt" aria-label={d.teams[team]?.[0] || 'Club'} role="img">
		<path d="M16 2Q24 7 32 2L42 6L47 17L38 21L36 17V38H12V17L10 21L1 17L6 6Z"
			fill={kit?.shirt || '#eef3fa'} stroke="white" strokeWidth="1.4" strokeLinejoin="round" />
		<path d="M16 2Q24 15 32 2M3 14L11 18M45 14L37 18" fill="none" stroke={kit?.text || '#142238'} strokeWidth="2" />
		<text x="24" y="27" textAnchor="middle" fill={kit?.text || '#142238'}>{code}</text>
	</svg>;
}
const Doubt = ({ h, p }: { h: Kit; p: PlanPlayer }) => h.tag(p) ? <>{' '}<span className="bet-tag warn">{h.tag(p)}</span></> : null;

// ---- which team is on screen: always named, and for the owner one tap from the other
export function TeamBar({ mine, corner, view, onView, entry, same, onChange }: {
	mine: string | null; corner?: string | null; view: 'mine' | 'corner'; onView?: (v: 'mine' | 'corner') => void;
	entry: number | null; same?: boolean; onChange?: () => void;
}) {
	const change = onChange && <button type="button" className="show-all" id="mt-change-team" onClick={onChange}>{same ? 'Enter my ID' : 'Change'}</button>;
	return <div className="mt-who">
		{onView
			? <div className="mt-who-switch" role="group" aria-label="Team shown">
				<button type="button" id="mt-other-team" aria-pressed={view === 'mine'} onClick={() => onView('mine')}><small>My team</small><b>{mine || 'Enter your team ID'}</b></button>
				<button type="button" id="mt-own-team" aria-pressed={view === 'corner'} onClick={() => onView('corner')}><small>TheCorner FC's team</small><b>{corner || 'TheCorner FC'}</b></button>
			</div>
			: <div className="mt-who-line"><b>{mine || 'Your team'}</b></div>}
		{view === 'mine' && entry != null && <div className="mt-who-id">{same
			? <span className="mt-warn" role="status">ID {entry} is TheCorner FC's team, not yours.</span>
			: <span>Team ID {entry}</span>}{change}</div>}
	</div>;
}

// The suggested transfers on or off, on the pitch and over the week's transfers
export const RecToggle = ({ on, onChange }: { on: boolean; onChange: (v: boolean) => void }) =>
	<button type="button" className="mt-rec" role="switch" aria-checked={on} title={on ? 'Showing the recommended transfers' : 'Showing your team without recommended transfers'} onClick={() => onChange(!on)}><i aria-hidden="true" />Recommended</button>;

// ---- a week's transfers
function Side({ h, id, out, sell }: { h: Kit; id: number; out?: boolean; sell?: number }) {
	const p = h.P(id);
	return <div className={`mt-side${out ? ' out' : ''}`}>
		<span className="mt-dir">{out ? 'Out' : 'In'}</span>
		<Shirt d={h.d} team={p.team} code={h.code(p.team)} />
		<span className="mt-side-who"><b>{h.nm(p)}</b><Doubt h={h} p={p} /><small>{FPL_POS[p.pos]} · {money(out && sell != null ? sell : p.price)} · {h.fix(p, h.k)}</small></span>
		<span className="mt-side-pts"><b>{p.xp[h.k].toFixed(1)}</b><small>xPts</small></span>
	</div>;
}
export function Moves({ h, gainOf, sell, points, ft, own, made, fixed, toggle, onChange, onRemove, onAdd, onReset, children }: {
	h: Kit; gainOf: (m: Move) => number | null; sell: Record<number, number>; points: number; ft: ReactNode; own: boolean; made: boolean; fixed: boolean; toggle: ReactNode;
	onChange: (out: number) => void; onRemove: (m: Move) => void; onAdd: () => void; onReset?: () => void; children?: ReactNode;
}) {
	const w = h.week, n = w.moves.length, free = w.chip === 'wildcard' || w.chip === 'freehit';
	return <>
		<div className="mt-sum">
			<div>{ft}</div>
			<div><small>Transfers</small><b>{n}</b></div>
			<div className={w.hits ? 'bad' : undefined}><small>Points cost</small><b>{w.hits ? `−${w.hits}` : 0}</b></div>
			<div><small>In the bank</small><b>{money(w.bank)}</b></div>
			<div><small>GW{w.gw} xPts</small><b>{points.toFixed(1)}</b></div>
		</div>
		<div className="mt-moves-head"><span className="stats-label">{made ? 'Made in' : own ? 'Your' : 'Recommended'} GW{w.gw}{made ? '' : ' transfers'}{free ? ` · ${CHIP_NAMES[w.chip!]}` : ''}</span>{toggle}</div>
		{n ? w.moves.map((m) => {
			const gain = gainOf(m);
			return <div key={m.out} className="mt-swap">
				<Side h={h} id={m.out} out sell={sell[m.out]} />
				<Side h={h} id={m.in} />
				<div className="mt-swap-foot">
					{gain != null && <span title="Expected points gained over the plan's weeks, this transfer alone, up to ten"><b className={gain >= 0 ? 'mt-gain' : 'mt-warn'}>{gain >= 0 ? '+' : '−'}{Math.abs(gain).toFixed(1)}</b> over {Math.max(1, Math.min(Planner.LOOK, h.ctx.H - h.k))} gameweeks</span>}
					{!fixed && <><button type="button" className="filter-chip" onClick={() => onChange(m.out)} aria-label={`Change ${h.nm(h.P(m.in))} for someone else`}>Change</button>
					<button type="button" className="filter-chip" onClick={() => onRemove(m)} aria-label={`Keep ${h.nm(h.P(m.out))}`}>Remove</button></>}
				</div>
			</div>;
		}) : <p className="mt-none">{own ? 'No transfers this week.' : 'Nothing worth a transfer: save it for next week.'}</p>}
		{!fixed && <>
		<button type="button" className="mt-add" id="mt-add" onClick={onAdd}>+ Add a transfer</button>
		{onReset && <button type="button" className="show-all" id="mt-reset" onClick={onReset}>Clear my changes</button>}</>}
		{children}
	</>;
}

// ---- the plan, a gameweek a line
export function PlanList({ h, plan, own, onPick, foot }: { h: Kit; plan: Plan; own: (gw: number) => boolean; onPick: (gw: number) => void; foot: ReactNode }) {
	const H = plan.weeks.length, most = Math.max(...plan.weeks.map((w) => w.points)), hits = plan.weeks.reduce((a, w) => a + w.hits, 0), gain = plan.total - plan.hold;
	return <>
		<div className="mt-sum">
			<div><small>GW{plan.weeks[0].gw}–{plan.weeks[H - 1].gw}</small><b>{plan.total.toFixed(0)} xPts</b></div>
			<div><small>Against no transfers</small><b className={gain >= 0 ? 'mt-gain' : 'mt-warn'}>{gain >= 0 ? '+' : '−'}{Math.abs(gain).toFixed(1)}</b></div>
			<div className={hits ? 'bad' : undefined}><small>Points cost</small><b>{hits ? `−${hits}` : 0}</b></div>
		</div>
		<div className="mt-plan">
			{plan.weeks.map((w) => <button key={w.gw} type="button" className={`mt-wk${w.gw === h.week.gw ? ' on' : ''}`} aria-label={`GW${w.gw}: ${w.moves.length} transfers, ${w.points.toFixed(1)} expected points`} onClick={() => onPick(w.gw)}>
				<span className="mt-wk-gw"><b>GW{w.gw}</b><small className="mt-wk-ft">{w.ft} free</small></span>
				<span className="mt-wk-main">
					{w.moves.length ? w.moves.map((m) => <span key={m.out} className="mt-wk-move"><span>{h.nm(h.P(m.out))}</span><i aria-label="for">→</i><b>{h.nm(h.P(m.in))}</b></span>)
						: <span className="mt-wk-roll">{w.ft < Planner.MAX_FT ? 'Save the transfer' : 'No transfer'}</span>}
					<small><b className="mt-c">C</b> {h.nm(h.P(w.lineup.captain))}{w.chip && <> · {CHIP_NAMES[w.chip]}</>}{own(w.gw) && <> · <em>your pick</em></>}</small>
				</span>
				<span className="mt-wk-pts"><b>{w.points.toFixed(1)}</b>{w.hits > 0 && <small className="mt-warn">−{w.hits} hit</small>}
					<svg viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true"><rect width="100" height="4" className="bg" /><rect width={Math.max(0, 100 * w.points / most)} height="4" /></svg></span>
			</button>)}
		</div>
		<details className="mt-details"><summary>How the plan works</summary>{foot}</details>
	</>;
}

// ---- chips: every window of the season, used or not, then the advice for the one that's open
export function Chips({ h, chips, advice, marked, next, pins, onPin, onUse, squadOf, swapsOf }: {
	h: Kit; chips: Chip[]; advice: ChipAdvice[]; marked: (c: Chip) => boolean; next: number; pins: Record<string, number>;
	onPin: (name: string, gw: number | null) => void; onUse: (c: Chip, gw: number | null, swaps?: Move[]) => void;
	squadOf: (a: ChipAdvice) => ReactNode; swapsOf: (a: ChipAdvice) => Move[];
}) {
	const isOpen = (c: Chip) => c.played == null && c.start <= next && c.stop >= next;
	const ready = advice.filter((a) => chips.some((c) => c.name === a.name && isOpen(c)));
	const spent = chips.filter((c) => c.played != null || c.stop < next).sort((x, y) => (y.played ?? 0) - (x.played ?? 0));
	// chips that open in a later gameweek: their windows, and the advice where the predictions reach
	const later = advice.map((a) => ({ a, mine: chips.filter((c) => c.name === a.name && c.played == null && c.start > next) })).filter((x) => x.mine.length);
	const opens = later.length ? Math.min(...later.flatMap((x) => x.mine.map((c) => c.start))) : null;
	const card = (a: ChipAdvice, mine: Chip[]) => {
			const b = a.best;
			const open = mine.find((c) => c.played == null && c.start <= next && c.stop >= next);
			const swaps = swapsOf(a), good = a.verdict === 'planned' || a.verdict === 'play' || a.verdict === 'last';
			return <div key={a.name} className={`mt-chip${mine.every((c) => c.played != null || c.stop < next) ? ' spent' : ''}`} data-chip={a.name}>
				<div className="mt-chip-head"><b>{CHIP_NAMES[a.name]}</b>
					{a.options?.length ? <span className={`fpl-badge${good ? ' pass' : ''}`}>{a.verdict === 'planned' && b ? `PLANNED GW${b.gw}` : a.verdict === 'play' && b ? `PLAY GW${b.gw}` : a.verdict === 'last' && b ? `LAST CHANCE: GW${b.gw}` : 'HOLD'}</span> : null}</div>
				<div className="mt-windows">{mine.map((c) => {
					const state = c.played != null ? 'used' : c.stop < next ? 'gone' : c.start > next ? 'later' : 'open';
					return <div key={c.start} className={`mt-window ${state}`}><small>GW{c.start}–{c.stop}</small>
						<b>{state === 'used' ? `✓ Used GW${c.played}` : state === 'gone' ? 'Not used' : state === 'later' ? `From GW${c.start}` : 'Available'}</b>
						{marked(c) && <button type="button" className="show-all" onClick={() => onUse(c, null)} aria-label={`${CHIP_NAMES[a.name]} not used after all`}>Undo</button>}</div>;
				})}</div>
				{a.options && a.options.length > 0 && a.window && <>
					<p className="mt-chip-why">{b
						? <><b>GW{b.gw}: +{b.gain.toFixed(1)}</b> expected points {CHIP_GAIN[a.name]}.{a.verdict === 'hold' && ` Worth playing from about +${Planner.CHIP_PLAY[a.name]}, usually a double gameweek.`}{a.verdict === 'last' && ` It closes after GW${a.window[1]}.`}</>
						: 'No week left for it in the predictions.'}</p>
					<div className="mt-chip-act">
						<label><small>Play in</small><select id={`mt-pin-${a.name}`} className="mt-select wide" value={pins[a.name] ?? ''} onChange={(e) => onPin(a.name, e.currentTarget.value ? +e.currentTarget.value : null)}>
							<option value="">Best week</option>
							{[...a.options].sort((x, y) => x.gw - y.gw).map((o) => <option key={o.gw} value={o.gw}>GW{o.gw} (+{o.gain.toFixed(1)})</option>)}
							{pins[a.name] != null && !a.options.some((o) => o.gw === pins[a.name]) && <option value={pins[a.name]}>GW{pins[a.name]} (not open)</option>}
						</select></label>
						{open && <label><small>Already used it?</small><select id={`mt-used-${a.name}`} className="mt-select wide" value="" onChange={(e) => { if (e.currentTarget.value) onUse(open, +e.currentTarget.value); }}>
							<option value="">Not yet</option>
							{Array.from({ length: next - open.start + 1 }, (_, i) => next - i).map((gw) => <option key={gw} value={gw}>Used in GW{gw}</option>)}
						</select></label>}
					</div>
					{squadOf(a)}
					{swaps.length > 0 && <details className="mt-details"><summary>Its {swaps.length} changes to your squad</summary>
						{swaps.map((m) => <div key={m.out} className="mt-move"><span>{h.nm(h.P(m.out))}</span><span className="mt-arrow">→</span><b>{h.nm(h.P(m.in))}</b></div>)}
						{open && b?.gw === next && <button type="button" className="filter-chip" onClick={() => onUse(open, next, swaps)}>I've played it with this squad</button>}
					</details>}
				</>}
			</div>;
		};
	return <>
		<div className="mt-moves-head"><span className="stats-label">Ready to play · {ready.length}</span></div>
		{ready.map((a) => card(a, chips.filter((c) => c.name === a.name && isOpen(c))))}
		{!ready.length && <p className="mt-none">No chips to play now{opens ? `: the next ones open in GW${opens}` : ''}.</p>}
		<OddWeeks d={h.d} />
		{later.length > 0 && <details className="mt-details" id="mt-chips-later"><summary>From GW{opens}: {later.length} more</summary>
			{later.map(({ a, mine }) => (ready.includes(a) ? <div key={a.name} className="mt-chip spent"><div className="mt-chip-head"><b>{CHIP_NAMES[a.name]}</b><small>GW{mine[0].start}–{mine[0].stop}</small></div></div> : card(a, mine)))}</details>}
		{spent.length > 0 && <details className="mt-details" id="mt-chips-used"><summary>Used: {spent.length}</summary>
			{spent.map((c) => <div key={c.name + c.start} className="mt-used-row"><b>{CHIP_NAMES[c.name]}</b><span>{c.played != null ? `✓ Used GW${c.played}` : 'Not used in time'}</span>
				{marked(c) && <button type="button" className="show-all" onClick={() => onUse(c, null)} aria-label={`${CHIP_NAMES[c.name]} not used after all`}>Undo</button>}</div>)}</details>}
		<div className="stats-note">One chip a gameweek. A chip you've just played shows here on its own after the deadline; until then mark it yourself. Likely blank and double gameweeks count by how likely they are.</div>
	</>;
}

// ---- the squad's figures for the week shown: minutes, ownership and points, or the fixtures ahead
export function Squad({ h, starts, phone, onOpen }: { h: Kit; starts: number[]; phone: boolean; onOpen: (id: number) => void }) {
	const [view, setView] = useState<'stats' | 'weeks'>('stats');
	const { k, ctx, week } = h, rows = [...week.squad].map(h.P).sort((x, y) => ORDER[x.pos] - ORDER[y.pos] || y.xp[k] - x.xp[k]);
	const ahead = ctx.weeks.slice(k, k + AHEAD).map((g, i) => ({ gw: g.id, j: k + i })), stats = !phone || view === 'stats', weeks = !phone || view === 'weeks';
	const inn = new Set(week.moves.map((m) => m.in));
	const heat = (x: number) => (x >= 6 ? ' h3' : x >= 4.5 ? ' h2' : x >= 3 ? ' h1' : '');
	return <>
		<div className="mt-moves-head"><span className="stats-label">Squad for GW{week.gw} · {money(rows.reduce((a, p) => a + p.price, 0))}</span>
			{phone && <span className="mt-m-show" role="group" aria-label="Figures shown">
				<button type="button" aria-pressed={view === 'stats'} onClick={() => setView('stats')}>Stats</button><button type="button" aria-pressed={view === 'weeks'} onClick={() => setView('weeks')}>Fixtures</button></span>}</div>
		<table className={`mt-squad ${phone ? view : 'both'}`}>
			<thead><tr><th>Player</th>
				{stats && <><th title="Expected minutes">Mins</th><th title="Owned by, of all managers">Own</th>{phone && <th>GW{week.gw}</th>}<th title={`Expected points, ${spanLabel(ctx, k).toLowerCase()} gameweeks`}>{spanLabel(ctx, k)}</th></>}
				{weeks && ahead.map((g) => <th key={g.gw} className="wk">GW{g.gw}</th>)}</tr></thead>
			<tbody>{rows.map((p, i) => <tr key={p.id} className={`${i && rows[i - 1].pos !== p.pos ? 'line' : ''}${starts.includes(p.id) ? '' : ' sub'}`} onClick={() => onOpen(p.id)}>
				<td><div className="mt-sq-who"><Shirt d={h.d} team={p.team} code={h.code(p.team)} /><span><button type="button" onClick={(e) => { e.stopPropagation(); onOpen(p.id); }}>{h.nm(p)}</button><Doubt h={h} p={p} />{inn.has(p.id) && <>{' '}<span className="mt-new">IN</span></>}
					<small>{FPL_POS[p.pos]} · {money(p.price)}{starts.includes(p.id) ? '' : ' · bench'}</small></span></div></td>
				{stats && <><td>{p.missing || !p.fixtures[k].length ? '–' : Math.round(p.minutes[k])}</td><td>{ownedLabel(h.owned(p.id))}</td>
					{phone && <td><b>{p.fixtures[k].length ? p.xp[k].toFixed(1) : '–'}</b><small>{h.fix(p, k)}</small></td>}<td><b>{nextPts(p, k).toFixed(1)}</b></td></>}
				{weeks && ahead.map((g) => <td key={g.gw} className="wk"><span className={`mt-heat${heat(p.xp[g.j])}`}><b>{p.fixtures[g.j].length ? p.xp[g.j].toFixed(1) : '–'}</b><small>{h.fix(p, g.j)}</small></span></td>)}
			</tr>)}</tbody>
		</table>
		<div className="stats-note">UPPERCASE home · lowercase away · Mins = expected minutes · Own = managers who have him</div>
	</>;
}

// ---- past transfers and how they turned out (/fantasy/transfers, FplHistory.cs)
type Past = { gw: number; cost: number; chip: string | null; live: boolean; swaps: { out_name: string; in_name: string; out: number; in: number; out_all: number; in_all: number; weeks: number; kept: boolean }[] };
const plus = (n: number, places = 0) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n).toFixed(places)}`;
const tone = (n: number) => (n > 0 ? 'mt-gain' : n < 0 ? 'mt-loss' : undefined);
export function PastTransfers({ entry, gw, coming }: { entry: number; gw: number; coming: { out: string; in: string; outPts: number; inPts: number }[] | null }) {
	const [weeks, setWeeks] = useState<Past[] | null>(null), [error, setError] = useState('');
	useEffect(() => {
		let on = true;
		fetch(`/fantasy/transfers?entry=${entry}`).then((r) => r.json()).then((a: { ok: boolean; error?: string; weeks?: Past[] }) => {
			if (on) { if (a.ok && a.weeks) setWeeks(a.weeks); else setError(a.error || "Couldn't load past transfers just now."); }
		}).catch(() => { if (on) setError("Couldn't load past transfers just now."); });
		return () => { on = false; };
	}, [entry]);
	const all = (weeks ?? []).flatMap((w) => w.swaps), hits = (weeks ?? []).reduce((a, w) => a + w.cost, 0);
	const first = all.reduce((a, s) => a + s.in - s.out, 0) - hits, since = all.reduce((a, s) => a + s.in_all - s.out_all, 0) - hits, good = all.filter((s) => s.in_all > s.out_all).length;
	return <>
		{coming && <div className="mt-past-wk"><div className="mt-past-head"><b>GW{gw}</b><span>Not started: expected points</span></div>
			{coming.map((m) => <div key={m.in} className="mt-past-row"><span><small>{m.out}</small><b>{m.in}</b></span><span><b className={tone(m.inPts - m.outPts)}>{plus(m.inPts - m.outPts, 1)}</b><small>{m.inPts.toFixed(1)} v {m.outPts.toFixed(1)}</small></span><span /></div>)}</div>}
		{error ? <p className="mt-none" role="alert">{error}</p> : !weeks ? <p className="mt-none">Loading…</p> : !weeks.length ? <p className="mt-none">No transfers in a gameweek played so far.</p> : <>
			<div className="mt-sum" id="mt-past-sum">
				<div><small>Paid off</small><b>{good} of {all.length}</b></div>
				<div><small>In their first week</small><b className={tone(first)}>{plus(first)}</b></div>
				<div><small>While kept</small><b className={tone(since)}>{plus(since)}</b></div>
				<div className={hits ? 'bad' : undefined}><small>Points cost</small><b>{hits ? `−${hits}` : 0}</b></div>
			</div>
			{weeks.map((w) => { const net = w.swaps.reduce((a, s) => a + s.in - s.out, 0) - w.cost; return <div key={w.gw} className="mt-past-wk">
				<div className="mt-past-head"><b>GW{w.gw}</b><span>{[w.live && 'being played', w.chip && CHIP_NAMES[w.chip], w.cost > 0 && `−${w.cost} for transfers`].filter(Boolean).join(' · ')}</span><b className={tone(net)}>{plus(net)}</b></div>
				{w.swaps.map((s) => <div key={s.in_name + s.out_name} className="mt-past-row"><span><small>{s.out_name}</small><b>{s.in_name}</b></span>
					<span><b className={tone(s.in - s.out)}>{plus(s.in - s.out)}</b><small>{s.in} v {s.out}</small></span>
					<span>{s.weeks > 1 && <><b className={tone(s.in_all - s.out_all)}>{plus(s.in_all - s.out_all)}</b><small>{s.kept ? 'since' : 'over'} {s.weeks} GWs</small></>}</span></div>)}
			</div>; })}
			<div className="stats-note">Points the new player scored less those of the one he replaced: that week, then for as long as he was kept. Captaincy and the bench aren't counted.</div></>}
	</>;
}

// ---- who goes out (Add a transfer), then who comes in
export function OutSheet({ h, onPick, onClose }: { h: Kit; onPick: (id: number) => void; onClose: () => void }) {
	const rows = [...h.week.squad].map(h.P).sort((x, y) => ORDER[x.pos] - ORDER[y.pos] || nextPts(x, h.k) - nextPts(y, h.k));
	return <Sheet label="Who goes out?" onClose={onClose}>
		<div className="mt-pick-list">{rows.map((p) => <PickRow key={p.id} h={h} p={p} price={h.week.sell[p.id] ?? p.price} onClick={() => onPick(p.id)} />)}</div>
	</Sheet>;
}
function PickRow({ h, p, price, why, onClick }: { h: Kit; p: PlanPlayer; price: number; why?: string; onClick: () => void }) {
	const { k } = h, own = h.owned(p.id);
	return <button type="button" className="mt-pick" disabled={!!why} onClick={onClick}>
		<Shirt d={h.d} team={p.team} code={h.code(p.team)} />
		<span className="mt-pick-who"><span><b>{h.nm(p)}</b><Doubt h={h} p={p} /></span><small>{why || <>{FPL_POS[p.pos]} · {money(price)}{own >= 0 && ` · ${ownedLabel(own)} own`} · {Math.round(p.minutes[k])} mins</>}</small></span>
		<span className="mt-side-pts"><b>{p.xp[k].toFixed(1)}</b><small>{h.fix(p, k)}</small></span>
		<span className="mt-side-pts"><b>{nextPts(p, k).toFixed(1)}</b><small>{spanLabel(h.ctx, k)}</small></span>
	</button>;
}
type Sort = 'next' | 'gw' | 'own' | 'price';
export function InSheet({ h, out, onPick, onClose }: { h: Kit; out: number; onPick: (id: number) => void; onClose: () => void }) {
	const [q, setQ] = useState(''), [sort, setSort] = useState<Sort>('next');
	const { k, week, ctx } = h, o = h.P(out), have = new Set(week.squad), budget = week.bank + (week.sell[out] ?? o.price);
	const clubs = new Map<number | string, number>();
	for (const id of week.squad) if (id !== out) clubs.set(h.P(id).team, (clubs.get(h.P(id).team) || 0) + 1);
	const why = (p: PlanPlayer) => (p.price > budget ? `${money(p.price)}: ${money(p.price - budget)} too much` : (clubs.get(p.team) || 0) >= 3 ? `Already three from ${h.d.teams[p.team]?.[0] || 'his club'}` : '');
	const by: Record<Sort, (p: PlanPlayer) => number> = { next: (p) => nextPts(p, k), gw: (p) => p.xp[k], own: (p) => h.owned(p.id), price: (p) => p.price };
	const find = q.trim().toLowerCase();
	// a search finds anyone, and says why he can't come; without one, only those who can
	const rows = ctx.pool[o.pos].filter((p) => !have.has(p.id) && (find ? p.name.toLowerCase().includes(find) || (h.d.teams[p.team]?.[0] || '').toLowerCase().includes(find) : !why(p)))
		.sort((x, y) => by[sort](y) - by[sort](x)).slice(0, 40);
	return <Sheet label={`Replace ${o.name}`} onClose={onClose} head={<><span>Replace {h.nm(o)}</span><small>GW{week.gw} · {FPL_POS[o.pos]} · up to {money(budget)}</small></>}>
		<input id="mt-find" className="table-search" type="search" placeholder="Player or club" aria-label="Find a player or club" value={q} onChange={(e) => setQ(e.currentTarget.value)} />
		<div className="mt-sorts" role="group" aria-label="Sort by">{([['next', spanLabel(ctx, k)], ['gw', `GW${week.gw}`], ['own', 'Owned'], ['price', 'Price']] as [Sort, string][]).map(([key, text]) =>
			<button key={key} type="button" className="filter-chip" aria-pressed={sort === key} onClick={() => setSort(key)}>{text}</button>)}</div>
		<div className="mt-pick-list" id="mt-in-list">{rows.map((p) => <PickRow key={p.id} h={h} p={p} price={p.price} why={why(p)} onClick={() => onPick(p.id)} />)}
			{!rows.length && <p className="mt-none">{find ? 'Nobody by that name in this position.' : 'Nobody fits the money left. Search to see who is close.'}</p>}</div>
	</Sheet>;
}
