// The Fantasy points page (/fantasy-points, T-104; owner's design, 2026-12-29): the round's best eleven
// on the stadium pitch, the captain, a hidden gem and a bargain a tap away, and the whole list behind
// Team | List. For anyone since 2026-12-23, with My team (the visitor's own squad by their team ID) and
// ownership, without the game's name (owner's decisions 2026-11-23, 2026-12-13).
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { against, BAR_PARTS, bargain, barParts, bestEleven, codeOf, entryOf, FPL_ENTRY_KEY, FPL_PARTS, FPL_SHOWN, fplList, fplSpan, hiddenGem, oppCode, ownedLabel, partLines, predRows,
	priceLabel, priceStops, signed, squadMarks, statusTag, teamOf, type FplView, type ListRow, type PredDoc, type SortKey } from '../../../web/src/lib/fantasy.ts';
import { shortName } from '../../../web/src/lib/club.ts';
import { pageHref } from '../../../web/src/lib/menu.ts';
import { stopIndex } from '../../../web/src/lib/playerFilters.ts';
import { day, Sheet, usePhone } from './FantasyParts.tsx';
import { OddWeeks } from './OddWeeks.tsx';
import { askKnown, usePoints, type Owner } from './owner.ts';
import { Shirt } from './PlannerParts.tsx';

// how the points are worked out, under the list
const about = <>
	<p>Each player's points are our model's prediction for his position under the usual fantasy scoring: minutes, goals, assists,
		clean sheets, goals conceded, saves, penalties, cards, bonus and defensive contributions. Goals come from our match predictions, shared out by each
		player's shots and chances; minutes from how often he starts and how long he plays; injured and suspended players count as out until they are due back,
		and doubtful ones at their chance of playing. Prices, positions and injury news are updated every night.
		In a player's weeks, capitals are home games and lower case away, and a ? marks a match a cup tie may move: its points count in both rounds by how likely each is. Further ahead assumes today's form and fitness: a guide, not a pick list.</p>
	<p>The best eleven costs whatever it costs: a legal formation, three players a club at most, the captain's points counted twice. A hidden gem is the best player under 5% of teams have.</p>
	<p>The Corner FC is not affiliated with the Premier League or any fantasy football game.</p>
</>;

export function FantasyPointsPage({ email }: { email: string | null }) {
	const owner = usePoints(), d = owner.fpl;
	const wait = (children: ReactNode) => <div className="fn fn-wait"><p className="fn-big fn-hook">Every player.<em>Every point.</em></p>{children}</div>;
	return <div id="points-body">
		{owner.points === 'idle' || owner.points === 'busy' ? wait(<p>Loading…</p>)
			: owner.points !== 'ok' ? wait(!email ? <a role="button" className="fn-btn owner-signin" href="/account?view=signup">Create a free account</a>
				: <p role="alert">{owner.error || "Couldn't load the points just now."}</p>)
			: !d || !d.players.length ? wait(<p>No Premier League rounds to come yet.</p>)
			: <Points owner={owner} d={d} />}
	</div>;
}

// A player's points as one bar in five colours, as long as his share of `of`
const Bar = ({ d, r, of }: { d: PredDoc; r: ListRow; of: number }) =>
	<span className="fn-bar" style={{ width: `${Math.max(4, Math.min(100, 100 * r.xp / (of || 1)))}%` }} aria-hidden="true">
		{barParts(d, r.cells).filter((x) => x.value > 0).map((x) => <i key={x.key} className={`fn-c-${x.key}`} style={{ flexGrow: x.value }} />)}</span>;

const METRICS: [SortKey, string][] = [['xp', 'Points'], ['minutes', 'Minutes'], ['goals', 'Goals'], ['assists', 'Assists'], ['owned', 'Most owned']];
type Counted = 'xp' | 'minutes' | 'goals' | 'assists';
const PLACES: Record<Counted, number> = { xp: 1, minutes: 0, goals: 2, assists: 2 };

function Points({ owner, d }: { owner: Owner; d: PredDoc }) {
	const phone = usePhone();
	const [list, setList] = useState(false);
	const [v, setV] = useState<FplView>({ pos: 'all', q: '', sort: 'xp', mode: 'gw', gw: 0, price: [null, null], mine: false, target: false });
	const [all, setAll] = useState(false), [open, setOpen] = useState<number | null>(null), [sheet, setSheet] = useState(false);
	const change = (c: Partial<FplView>) => { setV((x) => ({ ...x, ...c })); setAll(false); };
	const players = useMemo(() => predRows(d), [d]);
	const gws = d.gameweeks, one = v.mode === 'gw', span = fplSpan(d, v);
	// ownership, copied into the points document from the FPL job's team doc (owner's decision 2026-12-13)
	const owned = d.owned && Object.keys(d.owned).length ? d.owned : undefined;

	// ---- the round's best eleven, and the player picked out of it
	const eleven = useMemo(() => bestEleven(d, players, v.gw, owned), [d, players, v.gw, owned]);
	const gem = useMemo(() => hiddenGem(d, players, v.gw, owned), [d, players, v.gw, owned]);
	const cheap = useMemo(() => (eleven ? bargain(eleven, gem) : null), [eleven, gem]);
	const [picked, setPicked] = useState<number | null>(null);
	const step = (by: number) => { setPicked(null); setV((x) => ({ ...x, gw: Math.max(0, Math.min(x.gw + by, gws.length - 1)) })); };
	const who = eleven && ([...eleven.xi, ...(gem ? [gem] : [])].find((r) => r.p.player === picked) ?? eleven.captain);

	// ---- the list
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
		if (entry) return void loadSquad(entry);
		setTyped(''); setTeamMsg(''); setAsking(true);
	};
	const saveId = (e: FormEvent) => {
		e.preventDefault();
		const id = entryOf(typed);
		if (id) void loadSquad(id); else setTeamMsg("That isn't a team ID: it's a number, up to 8 digits.");
	};
	const rows = useMemo(() => fplList(d, players, v, mine?.marks ?? { get: () => undefined }, owned), [d, players, v, mine, owned]);
	const metric: Counted = v.sort === 'minutes' || v.sort === 'goals' || v.sort === 'assists' ? v.sort : 'xp';
	const shown = all ? rows : rows.slice(0, FPL_SHOWN), most = Math.max(...rows.slice(0, 200).map((r) => r.xp), 0);
	const ids = [...new Set([...shown, ...(eleven?.xi ?? []), ...(gem ? [gem] : [])].map((r) => r.p.player))].join();
	useEffect(() => { void askKnown(ids.split(',').filter(Boolean).map(Number)); }, [ids]);

	// the price slider: one handle, the most to pay; − and + move it £0.1m a press, and at the top end it is open
	const stops = useMemo(() => priceStops(players), [players]);
	const top = stops.length - 1, b = stopIndex(stops, v.price[1], 1), at = (i: number) => Math.round((i / (top || 1)) * 100);
	const setMax = (hi: number) => change({ price: [null, hi >= top ? null : stops[Math.max(0, hi)]] });

	const gwName = (i: number) => (d.source === 'fpl' ? `GW${gws[i].id}` : `Round ${gws[i].id}`);
	const far = phone && list && !one;   // the list on screen covers several weeks: the bar says which
	const sorted = METRICS.find(([k]) => k === v.sort)![1];
	const named = (r: ListRow) => owner.known.get(r.p.player) ? <a href={pageHref('player', r.p.player)}>{shortName(r.p.name)}</a> : <>{shortName(r.p.name)}</>;
	const doubt = (r: ListRow) => { const t = statusTag(r.p); return t && <>{' '}<span className="fn-doubt" title="Injury news">{t.text}</span></>; };
	const shirt = (r: ListRow) => <Shirt d={d} team={r.p.team} code={codeOf(d, r.p.team)} />;

	return <div className="fn fn-points" data-view={list ? 'list' : 'team'}>
		<div className="fn-top">
			<button type="button" className="fn-rnd" aria-label="Previous gameweek" disabled={far || v.gw === 0} onClick={() => step(-1)}>‹</button>
			<h2 className="fn-big">{far ? `${gwName(0)}–${gws[span.length - 1].id}` : `Gameweek ${gws[v.gw].id}`}
				<small>{far ? 'All these weeks added up' : list && phone ? day(gws[v.gw].first_kickoff) : eleven ? `Best eleven: ${Math.round(eleven.total)} points` : 'No best eleven yet'}</small></h2>
			<button type="button" className="fn-rnd" aria-label="Next gameweek" disabled={far || v.gw === gws.length - 1} onClick={() => step(1)}>›</button>
			<div className="fn-seg" role="group" aria-label="View">
				<button type="button" aria-pressed={!list} onClick={() => setList(false)}>Team</button><button type="button" id="fpl-aslist" aria-pressed={list} onClick={() => setList(true)}>List</button></div>
		</div>

		<section className="fn-stage" id="fpl-eleven" aria-label="Best eleven">
			<div className="fn-pit">
				{eleven && ['F', 'M', 'D', 'G'].map((pos) => <div key={pos} className="fn-row">{eleven.xi.filter((r) => r.p.pos === pos).map((r) =>
					<button key={r.p.player} type="button" className="fn-pl" aria-pressed={r === who || r.p.player === who?.p.player} onClick={() => setPicked(r.p.player)}
						aria-label={`${r.p.name}, ${teamOf(d, r.p.team)}${r === eleven.captain ? ', captain' : ''}: ${r.xp.toFixed(1)} points`}>
						{shirt(r)}<b>{shortName(r.p.name)}</b><span className="fn-big">{r.xp.toFixed(1)}</span>{r === eleven.captain && <em>C</em>}</button>)}</div>)}
			</div>
			{eleven && who && <div className="fn-foot">
				<div className="fn-tags" role="group" aria-label="Our picks">{([['Captain', eleven.captain], ['Hidden gem', gem], ['Bargain', cheap]] as [string, ListRow | null][]).map(([label, r]) => r &&
					<button key={label} type="button" aria-pressed={r.p.player === who.p.player} onClick={() => setPicked(r.p.player)}>{label}</button>)}</div>
				<div className="fn-who" aria-live="polite">
					<div className="fn-who-h">{shirt(who)}
						<span><b>{named(who)}{doubt(who)}</b><small>{against(d, who.cells)}{who.price > 0 && ` · £${who.price.toFixed(1)}m`}<br />
							{who.p.player === eleven.captain.p.player ? 'Captain him: his points count twice' : who.p.player === gem?.p.player ? `Only ${ownedLabel(who.owned)} of teams have him`
								: who.p.player === cheap?.p.player ? `Just £${who.price.toFixed(1)}m` : who.owned >= 0 ? `${ownedLabel(who.owned)} of teams have him` : teamOf(d, who.p.team)}</small></span>
						<span className="fn-big fn-pts">{who.xp.toFixed(1)}</span></div>
					<Bar d={d} r={who} of={who.xp} />
					<div className="fn-key">{barParts(d, who.cells).map((x) => <span key={x.key}><i className={`fn-c-${x.key}`} />{x.label} <b>{signed(x.value, 1)}</b></span>)}</div>
				</div>
			</div>}
		</section>

		<section className="fn-list" id="fpl-next" aria-label="Every player">
			<div className="fn-chips" role="group" aria-label="Weeks">{[['gw', gwName(v.gw)], ['2', 'Next 2'], ['5', 'Next 5'], ['10', 'Next 10'], ['38', 'Season']].map(([k, label]) =>
				<button key={k} type="button" aria-pressed={v.mode === k} onClick={() => change({ mode: k })}>{label}</button>)}</div>
			<div className="fn-chips">{[['all', 'All'], ['G', 'GK'], ['D', 'DEF'], ['M', 'MID'], ['F', 'FWD']].map(([k, label]) =>
				<button key={k} type="button" aria-pressed={v.pos === k} onClick={() => change({ pos: k })}>{label}</button>)}
				<button type="button" id="fpl-myteam" aria-pressed={v.mine} disabled={busy} onClick={myTeam}>{busy ? 'Finding…' : 'My team'}</button></div>
			<div className="fn-chips fn-find"><input type="search" id="fpl-q" placeholder="Search player or club" aria-label="Search player or club" value={v.q} onChange={(e) => change({ q: e.currentTarget.value })} />
				<button type="button" id="fpl-sort" aria-pressed={v.price[1] != null || v.sort !== 'xp'} onClick={() => setSheet(true)}>
					{[v.sort !== 'xp' && sorted, v.price[1] != null && `≤ £${v.price[1].toFixed(1)}m`].filter(Boolean).join(' · ') || 'Price, sort'}</button></div>
			{asking && <form className="fn-ask" id="fpl-team-id" onSubmit={saveId}>
				<label htmlFor="fpl-entry">Your fantasy team ID</label>
				<input id="fpl-entry" inputMode="numeric" autoComplete="off" placeholder="1234567" value={typed} onChange={(e) => setTyped(e.currentTarget.value)} />
				<div className="fn-chips"><button type="submit" aria-pressed="true" disabled={busy}>Show my team</button><button type="button" onClick={() => { setAsking(false); setTeamMsg(''); }}>Cancel</button></div>
				<p>The number in the address of your team's Points page. It stays on this device.</p></form>}
			{teamMsg && <p className="fn-warn" role="alert">{teamMsg}</p>}
			{v.mine && squad && mine && <p className="fn-line" id="fpl-team-line">
				{!mine.ready ? 'Your players will show after tonight\'s update.' : `${squad.name || 'Your team'}: ${mine.matched} of ${squad.ids.length} players shown.`}{' '}
				<button type="button" className="fn-link" onClick={() => { setTyped(String(entry ?? '')); setTeamMsg(''); setAsking(true); }}>Change team ID</button></p>}
			{!one && v.mode !== '2' && <OddWeeks d={d} upTo={gws[span.length - 1].id} />}
			{metric === 'xp' && <div className="fn-key">{BAR_PARTS.map(([key, label]) => <span key={key}><i className={`fn-c-${key}`} />{label}</span>)}{owned && <span>% = teams that have him</span>}</div>}
			<div className="fn-card" id="fpl-list">
				{shown.map(row)}
				{!shown.length && <p className="fn-line">No players match.</p>}
			</div>
			{rows.length > FPL_SHOWN && <button type="button" className="fn-btn" id="fpl-more" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${rows.length}`}</button>}
			<details className="fn-about"><summary>How the points are worked out</summary>{about}</details>
		</section>

		{sheet && <Sheet label="Price and order" onClose={() => setSheet(false)}>
			{top >= 1 && <div className="fpl-price" id="fpl-price">
				<div className="age-head"><span>Price</span><span className="rng-val">{priceLabel(stops, 0, b)}</span></div>
				<div className="fpl-price-row">
					<button type="button" className="filter-chip fpl-price-step" aria-label="Maximum price: £0.1m less" disabled={b === 0} onClick={() => setMax(b - 1)}>−</button>
					<div className="age-slider"><div className="age-track"><div className={`age-fill sx-0 sr-${100 - at(b)}`}></div></div>
						<input type="range" min="0" max={top} step="1" value={b} aria-label="Maximum price" onChange={(e) => setMax(+e.currentTarget.value)} /></div>
					<button type="button" className="filter-chip fpl-price-step" aria-label="Maximum price: £0.1m more" disabled={b === top} onClick={() => setMax(b + 1)}>+</button></div>
			</div>}
			<div className="fn-chips fn-order" role="group" aria-label="Order by">{METRICS.filter(([k]) => k !== 'owned' || owned).map(([k, label]) =>
				<button key={k} type="button" aria-pressed={v.sort === k} onClick={() => change({ sort: k })}>{label}</button>)}</div>
			<button type="button" className="fn-btn" onClick={() => setSheet(false)}>Show {rows.length} players</button></Sheet>}
	</div>;

	// one player: tapped, where his points come from, his weeks and a way to his page
	function row(r: ListRow) {
		const on = open === r.p.player, many = !one && span.length > 1;
		const weeks = many && <span className="fn-weeks">{span.map((g) => {
			const cs = r.cells.filter((c) => c.gw === g);
			return <span key={g} className={cs.length > 1 ? 'double' : undefined}><small>{gwName(g)}</small><b>{cs.length ? cs.reduce((a, c) => a + c[metric], 0).toFixed(PLACES[metric]) : '–'}</b>
				<small>{cs.length ? cs.map((c) => oppCode(d, c) + (c.chance == null ? '' : '?')).join(' ') : 'none'}</small></span>;
		})}</span>;
		return <div key={r.p.player} className={`fn-p${on ? ' on' : ''}`}>
			<button type="button" className="fn-lr" aria-expanded={on} onClick={() => setOpen(on ? null : r.p.player)}>
				{shirt(r)}
				<span className="fn-n"><b>{shortName(r.p.name)}</b>{doubt(r)}<small>{[many ? teamOf(d, r.p.team) : against(d, r.cells), r.price > 0 && `£${r.price.toFixed(1)}m`, r.owned >= 0 && ownedLabel(r.owned)].filter(Boolean).join(' · ')}</small></span>
				<span className="fn-big fn-pts">{r[metric].toFixed(PLACES[metric])}</span>
				{metric === 'xp' && r.xp > 0 && <Bar d={d} r={r} of={most} />}
				{!phone && many && span.length <= 10 && !on && weeks}
			</button>
			{on && <div className="fn-more">
				{weeks}
				{partLines(d, r, FPL_PARTS).map((x) => <div key={x.label} className="fn-part"><span>{x.label.replace('FPL assists', 'Other assists')}</span><span>{x.figure}</span><b>{signed(x.value)}</b></div>)}
				{owner.known.get(r.p.player) && <a className="fn-link" href={pageHref('player', r.p.player)}>{r.p.name}'s page ›</a>}
			</div>}
		</div>;
	}
}
