// The points table on Fantasy points (/fantasy-points, FantasyPointsPage.tsx): each Premier League
// player's predicted points by round, for any signed-in account (the owner's FPL page joined it 2026-12-13)
import { Fragment, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { entryOf, FPL_ENTRY_KEY, FPL_PARTS, FPL_POS, FPL_SHOWN, fplList, squadMarks, fplSpan, oppCode, ownedLabel, partLines, predRows, priceLabel, priceStops, signed, statusTag, teamOf, versus,
	type FplView, type Gameweek, type ListRow, type SortKey } from '../../../web/src/lib/fantasy.ts';
import { stopIndex } from '../../../web/src/lib/playerFilters.ts';
import { day, FantasyWho, Scroll, Sheet, useFrozenColumns, usePhone } from './FantasyParts.tsx';
import { OddWeeks } from './OddWeeks.tsx';
import { askKnown, type Owner } from './owner.ts';

const METRICS = ['xp', 'minutes', 'goals', 'assists'] as const;
type Metric = typeof METRICS[number];
const labels = { xp: 'Points', minutes: 'Minutes', goals: 'Goals', assists: 'Assists' };
// Without FPL's name (owner's decision 2026-11-23). about: how the points are worked out, which a
// phone opens in a sheet (a wider screen has it in a card under the list)
export function Predictions({ owner, about }: { owner: Owner; about?: ReactNode }) {
	const phone = usePhone();
	const [sheet, setSheet] = useState<'price' | 'about' | null>(null);
	const d = owner.fpl;
	const [v, setV] = useState<FplView>({ pos: 'all', q: '', sort: 'xp', mode: 'gw', gw: 0, price: [null, null], mine: false, target: false });
	const [all, setAll] = useState(false), [open, setOpen] = useState<number | null>(null);
	const change = (c: Partial<FplView>, keepAll = false) => { setV((x) => ({ ...x, ...c })); if (!keepAll) setAll(false); };
	const players = useMemo(() => (d ? predRows(d) : []), [d]);
	const gws = d?.gameweeks ?? [];
	const one = v.mode === 'gw';
	const [selected, setSelected] = useState<Metric>('xp');
	const metric = one ? 'xp' : selected;
	const decimals = metric === 'xp' ? 1 : metric === 'minutes' ? 0 : 2;
	const span = d ? fplSpan(d, v) : [];
	// ownership, copied into the points document from the FPL job's team doc (owner's decision 2026-12-13)
	// (none yet, as where the FPL job hasn't run: no column)
	const owned = d?.owned && Object.keys(d.owned).length ? d.owned : undefined;
	// My team: the visitor's squad, by the team ID they typed (kept in this browser), asked of /fantasy/squad
	const [entry, setEntry] = useState<number | null>(() => { try { return entryOf(localStorage.getItem(FPL_ENTRY_KEY) ?? ''); } catch { return null; } });
	const [squad, setSquad] = useState<{ name: string; ids: number[] } | null>(null);
	const [asking, setAsking] = useState(false), [typed, setTyped] = useState(''), [teamMsg, setTeamMsg] = useState(''), [busy, setBusy] = useState(false);
	const mine = useMemo(() => (squad ? squadMarks(players, squad.ids) : null), [players, squad]);
	const loadSquad = async (id: number) => {
		setBusy(true); setTeamMsg('');
		try {
			const r = await fetch(`/fantasy/squad?entry=${id}`);
			const a = await r.json() as { ok: boolean; error?: string; name?: string; players?: number[] };
			if (!a.ok) { setTeamMsg(a.error || "Couldn't find that team."); setAsking(true); return; }
			setSquad({ name: a.name || '', ids: a.players || [] });
			setEntry(id); setAsking(false);
			try { localStorage.setItem(FPL_ENTRY_KEY, String(id)); } catch { /* private mode: kept for this visit */ }
			change({ mine: true });
		} catch { setTeamMsg("Couldn't reach the site just now. Try again in a minute."); }
		finally { setBusy(false); }
	};
	const myTeam = () => {
		if (v.mine) return change({ mine: false });
		if (squad) return change({ mine: true });
		// the owner's page knows the owner's own team
		const known = entry;
		if (known) return void loadSquad(known);
		setTyped(''); setTeamMsg(''); setAsking(true);
	};
	const saveId = (e: FormEvent) => {
		e.preventDefault();
		const id = entryOf(typed);
		if (id) void loadSquad(id); else setTeamMsg("That isn't a team ID: it's a number, up to 8 digits.");
	};
	const rows = useMemo(() => (d ? fplList(d, players, v, mine?.marks ?? { get: () => undefined }, owned) : []), [d, players, v, mine, owned]);
	const sorts: [SortKey, string, string][] = one
		? [['xp', 'Pts', ''], ['minutes', 'Mins', ''], ['goals', 'G', 'Expected goals'], ['assists', 'A', 'Expected assists']]
		: [[metric, 'Total', `Total expected ${labels[metric].toLowerCase()}`]];
	// over several rounds the expected minutes stand beside the total, whatever it counts
	if (!one && metric !== 'minutes') sorts.push(['minutes', 'Mins', 'Expected minutes over these rounds']);
	if (owned) sorts.splice(1, 0, ['owned', 'Own', '% of FPL managers who own him']);
	const list = all ? rows : rows.slice(0, FPL_SHOWN);
	const cols = 2 + sorts.length + (one ? 0 : span.length);
	const ids = list.map((r) => r.p.player).join();
	useEffect(() => { void askKnown(list.map((r) => r.p.player)); }, [ids]); // eslint-disable-line react-hooks/exhaustive-deps
	const frozen = useFrozenColumns();
	// the public page doesn't use the game's name (owner, 2026-11-23)
	const plain = (t: ReturnType<typeof statusTag>) => (t ? { ...t, title: 'Injury news' } : t);

	const gwLabel = (g: Gameweek) => (d?.source === 'fpl' ? `GW${g.id}` : `Round ${g.id}`);
	const setMode = (mode: string) => {
		const enteringMulti = one && mode !== 'gw';
		const sort = enteringMulti && v.sort !== 'owned' && v.sort !== 'minutes' ? selected : v.sort;
		change({ mode, sort });
	};
	const step = (by: number) => change({ gw: Math.max(0, Math.min(v.gw + by, gws.length - 1)) }, true);

	// the price slider: one handle, the most to pay (the least is always the cheapest player);
	// − and + beside it move it £0.1m a press, and at the top end it is open
	const stops = useMemo(() => priceStops(players), [players]);
	const top = stops.length - 1;
	const b = stopIndex(stops, v.price[1], 1);
	const at = (i: number) => Math.round((i / (top || 1)) * 100);
	const setMax = (hi: number) => change({ price: [null, hi >= top ? null : stops[Math.max(0, hi)]] });

	const search = <input type="search" className="table-search fpl-search" id="fpl-q" placeholder="Search players or clubs" aria-label="Search players or clubs"
		value={v.q} onChange={(e) => change({ q: e.currentTarget.value })} />;
	const priceBlock = top >= 1 && <div className="fpl-price" id="fpl-price">
			<div className="age-head"><span>Price</span><span className="rng-val">{priceLabel(stops, 0, b)}</span></div>
			<div className="fpl-price-row">
				<button type="button" className="filter-chip fpl-price-step" aria-label="Maximum price: £0.1m less" disabled={b === 0} onClick={() => setMax(b - 1)}>−</button>
				<div className="age-slider"><div className="age-track"><div className={`age-fill sx-0 sr-${100 - at(b)}`}></div></div>
					<input type="range" min="0" max={top} step="1" value={b} aria-label="Maximum price" onChange={(e) => setMax(+e.currentTarget.value)} /></div>
				<button type="button" className="filter-chip fpl-price-step" aria-label="Maximum price: £0.1m more" disabled={b === top} onClick={() => setMax(b + 1)}>+</button></div>
		</div>;
	if (!d || !d.players.length)
		return <div className="stats-card" id="fpl-next"><div className="stats-label">Predictions</div><div className="stats-note">No upcoming Premier League gameweeks yet.</div></div>;
	return <div className="stats-card" id="fpl-next">
		<div className="stats-label">Predicted {labels[metric].toLowerCase()}</div>
		<div className="fpl-filters">
			{[['gw', 'Gameweek'], ['2', 'Next 2'], ['5', 'Next 5'], ['10', 'Next 10'], ['38', 'Season']].map(([k, label]) =>
				<button key={k} type="button" className="filter-chip" aria-pressed={v.mode === k} onClick={() => setMode(k)}>{label}</button>)}
			{one
				? <span className="fpl-pager"><button type="button" className="filter-chip" aria-label="Previous gameweek" disabled={v.gw === 0} onClick={() => step(-1)}>◀</button>
					<span className="fpl-span">{gwLabel(gws[v.gw])}<span className="fpl-gw-day"> · {day(gws[v.gw].first_kickoff)}</span></span>
					<button type="button" className="filter-chip" aria-label="Next gameweek" disabled={v.gw === gws.length - 1} onClick={() => step(1)}>▶</button></span>
				: <span className="fpl-span">{gwLabel(gws[0])}–{gwLabel(gws[span.length - 1]).replace(/^\D+/, '')}</span>}
		</div>
		{!one && <div className="fpl-filters" role="group" aria-label="Expected totals">
			{METRICS.map((key) => <button key={key} type="button" className="filter-chip" aria-pressed={metric === key}
				onClick={() => { setSelected(key); change({ sort: key }, true); }}>{labels[key]}</button>)}
		</div>}
		<div className="fpl-filters">
			{[['all', 'All'], ['G', 'GK'], ['D', 'DEF'], ['M', 'MID'], ['F', 'FWD']].map(([k, label]) =>
				<button key={k} type="button" className="filter-chip" aria-pressed={v.pos === k} onClick={() => change({ pos: k })}>{label}</button>)}
			<button type="button" className="filter-chip" id="fpl-myteam" aria-pressed={v.mine} disabled={busy} onClick={myTeam}>{busy ? 'Finding…' : 'My team'}</button>
			{!phone && search}
		</div>
		{phone && <div className="fpl-filters fpl-m-find">
			{search}
			{top >= 1 && <button type="button" className="filter-chip fpl-m-btn" aria-pressed={v.price[1] != null} onClick={() => setSheet('price')}>{v.price[1] != null ? `≤ £${v.price[1].toFixed(1)}m` : 'Price'}</button>}
			{about && <button type="button" className="filter-chip fpl-m-btn" aria-label="How the points are worked out" onClick={() => setSheet('about')}>?</button>}
		</div>}
		{asking && <form className="fpl-team-id" id="fpl-team-id" onSubmit={saveId}>
			<label htmlFor="fpl-entry">Your fantasy team ID</label>
			<div className="fpl-team-id-row">
				<input id="fpl-entry" className="table-search" inputMode="numeric" autoComplete="off" placeholder="e.g. 1234567" value={typed} onChange={(e) => setTyped(e.currentTarget.value)} />
				<button type="submit" className="filter-chip" disabled={busy}>Show</button>
				<button type="button" className="filter-chip" onClick={() => { setAsking(false); setTeamMsg(''); }}>Cancel</button>
			</div>
			<div className="stats-note">It's the number after /entry/ in the address of your team's Points page. Kept in this browser only.</div>
		</form>}
		{teamMsg && <div className="stats-note mt-warn" role="alert">{teamMsg}</div>}
		{v.mine && squad && mine && <div className="stats-note fpl-team-line" id="fpl-team-line">
			{!mine.ready ? 'Your players will show after tonight\'s update.' : `${squad.name || 'Your team'}: ${mine.matched} of ${squad.ids.length} players shown.`}
			{' '}<button type="button" className="show-all" onClick={() => { setTyped(String(entry ?? '')); setTeamMsg(''); setAsking(true); }}>Change team ID</button>
		</div>}
		{!phone && priceBlock}
		{!one && v.mode !== '2' && <OddWeeks d={d} upTo={gws[span.length - 1].id} />}
		<div id="fpl-list">
			<Scroll>
				<table key={String(one)} className={`calib-table fpl-table${one ? '' : ' multi'}`} ref={frozen}>
					<thead><tr><th>#</th><th>Player</th>
						{sorts.map(([k, label, title]) =>
							<th key={k} title={title || undefined} className={k === 'owned' ? 'fpl-own' : undefined}><button type="button" className={`fpl-sort${v.sort === k ? ' on' : ''}`} aria-pressed={v.sort === k} aria-label={title || undefined} onClick={() => change({ sort: k }, true)}>{label}</button></th>)}
						{!one && span.map((i) => <th key={i} title={day(gws[i].first_kickoff)}>{gwLabel(gws[i])}</th>)}
					</tr></thead>
					<tbody>
						{list.length ? list.map((r, i) => <Fragment key={r.p.player}>{playerRows(r, i)}</Fragment>) : <tr><td colSpan={cols}>No players match.</td></tr>}
					</tbody>
				</table>
			</Scroll>
			{!one && <div className="stats-note fpl-swipe">Swipe the table sideways for later rounds.</div>}
			{rows.length > FPL_SHOWN && <button type="button" className="show-all" id="fpl-more" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${rows.length}`}</button>}
		</div>
		{sheet === 'price' && priceBlock && <Sheet label="Price" onClose={() => setSheet(null)}>{priceBlock}
			<button type="button" className="mt-btn fx-sheet-done" onClick={() => setSheet(null)}>Show {rows.length} players</button></Sheet>}
		{sheet === 'about' && <Sheet label="How the points are worked out" onClose={() => setSheet(null)}>{about}</Sheet>}
	</div>;

	function playerRows(r: ListRow, i: number) {
		const pd = d!;
		return <>
			<tr className={pd.part_fields ? 'fpl-openable' : undefined} onClick={pd.part_fields ? (e) => {
				if (!(e.target as HTMLElement).closest('a, button, input')) setOpen(open === r.p.player ? null : r.p.player);
			} : undefined}><td>{i + 1}</td>
				<FantasyWho owner={owner} id={r.p.player} name={r.p.name} team={r.p.team} teamName={teamOf(pd, r.p.team)} kit={pd.kits?.[r.p.team]} tag={plain(statusTag(r.p))}
					line={one ? versus(pd, r.cells) : teamOf(pd, r.p.team)}
					meta={<span className="fpl-meta"><span title={FPL_POS[r.p.pos]}>{r.p.pos}{!r.p.fpl_position && <span title="Our own position">*</span>}</span>{r.price > 0 ? ` · £${r.price.toFixed(1)}` : ''}</span>} />
				<td>{pd.part_fields
					? <button type="button" className="fpl-pts" aria-expanded={open === r.p.player} title="Where the points come from" onClick={() => setOpen(open === r.p.player ? null : r.p.player)}><b>{r[metric].toFixed(decimals)}</b></button>
					: <b>{r[metric].toFixed(decimals)}</b>}</td>
				{owned && <td className="fpl-own">{ownedLabel(r.owned)}</td>}
				{one
					? <><td>{r.minutes}</td><td>{r.goals.toFixed(2)}</td><td>{r.assists.toFixed(2)}</td></>
					: <>{metric !== 'minutes' && <td>{Math.round(r.minutes)}</td>}{span.map((g) => {
							const cs = r.cells.filter((c) => c.gw === g);
							return cs.length
								? <td key={g} className={`fpl-gw${cs.length > 1 ? ' double' : ''}`} title={cs.some((c) => c.chance != null) ? versus(pd, cs) : undefined}>{cs.reduce((x, c) => x + c[metric], 0).toFixed(decimals)}<span>{cs.map((c) => oppCode(pd, c) + (c.chance == null ? '' : '?')).join(' ')}</span></td>
								: <td key={g} className="fpl-gw dim-text">–</td>;
						})}</>}
			</tr>
			{open === r.p.player && pd.part_fields && <tr className="fpl-break"><td className="fpl-parts-cell" colSpan={cols}><div className="fpl-parts">
				{partLines(pd, r, FPL_PARTS).map((x) => <div key={x.label} className="fpl-part"><span>{x.label.replace('FPL assists', 'Other assists')}</span><span>{x.figure}</span><b className={x.value < 0 ? 'neg' : undefined}>{signed(x.value)}</b></div>)}
			</div></td></tr>}
		</>;
	}
}
