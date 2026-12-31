// Beat the Model (/beat-the-model, T-095): predict the score of every Premier League match of a
// round before kick-off; the model plays too. A pick is final once saved, and the model's score is
// shown at once (owner's decisions 2026-11-23). Line-ups (T-117, 2026-11-30): predict the starting XI
// of any of the round's teams, changeable until 90 minutes before kick-off, when the model's XI is
// shown. And the round email's question until answered (T-116), and its offer again once a pick is
// saved (T-123), a league joined or made, or the table opened (T-129). The round card to share (T-130,
// RoundCard.tsx). Everything is asked of the server as
// the visitor (Site/BeatTheModel.cs, Site/RoundEmail.cs), which asks the database with their own token.
import { Fragment, useCallback, useEffect, useRef, useState } from 'react';
import { remindAsk, remindMoment, REMIND_TEXT, REMIND_KEY, type EmailPrefs, boardRanks, challengeText, challengeUrl, VS_KEY, draftOf, draftToSave, DRAFT_KEY, AUTOSAVE_KEY, favourite, frac, goals, varietyBonus, COMPS, compName, compOf, compRounds, matchState, nameOk, pointsText, roundScore, scoreHeadline, xiRoundScore, xiState, xiVerdict, inviteCode, inviteText, inviteUrl, JOIN_KEY, leagueNameOk, type LeagueRef, type LeagueRow, type RemindMoment, type LeagueTable, type Board, type BoardRow, type BotRow, type BtmMatch, type BtmPreview, type BtmRound, type Draft, type XiMatch, type XiPlayer, type XiRound, type XiSide, withXi, xisPicked, xiRoundNames, tableIfPicks, type StandRow } from '../../../web/src/lib/beatTheModel.ts';
import { pageHref } from '../../../web/src/lib/menu.ts';
import { CLUB_SHORT } from '../../../web/src/lib/names.ts';
import { Crest, KitSide } from './Crest.tsx';
import { LocalTime } from './LocalTime.tsx';
import { RoundCard } from './RoundCard.tsx';
import { XiBoard, XiPicker } from './XiPicker.tsx';
// the phone's one-match-at-a-time round (Deck, at the foot)
import type { ReactNode, PointerEvent as ReactPointerEvent } from 'react';
import { crestInitials } from '../../../web/src/lib/site.ts';

const UNREACHABLE = "Couldn't reach the database just now.";
async function ask<T>(path: string, body?: unknown): Promise<T | { ok: false; error: string }> {
	try {
		const r = await fetch(path, body === undefined ? undefined
			: { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
		return (await r.json()) as T;
	} catch { return { ok: false, error: UNREACHABLE }; }
}

type XiRecord = { average: string; lineups: number };
export function BeatTheModelPage({ email, offer = false, pay = false, record = null }: { email: string | null; offer?: boolean; pay?: boolean; record?: XiRecord | null }) {
	const [round, setRound] = useState<BtmRound | null>(null);
	const [asked, setAsked] = useState<number | null>(null);
	const [game, pick] = useGame();
	const [comp, setCompRaw] = useComp();
	const setComp = (c: number) => { if (c !== comp) { setAsked(null); setCompRaw(c); } };
	const [focus, setFocus] = useState<number | null>(null);   // a league just joined or made
	const [prefs, setPrefs] = useState<EmailPrefs | null>(null);
	const [picked, setPicked] = useState(false);               // a pick saved on this visit
	const [joined, setJoined] = useState(false);               // a league joined or made on this visit
	const narrow = useNarrow();
	const [naming, setNaming] = useState(false);               // a phone's Scores: the name being changed
	useEffect(() => {
		if (email) void ask<{ ok: boolean } & EmailPrefs>('/email/prefs').then((r) => { if (r.ok) setPrefs(r as EmailPrefs); });
	}, [email]);
	const load = useCallback(async (r: number | null, c: number) => {
		setRound(null);
		setRound(await ask<BtmRound>(`/btm/round?c=${c}${r ? `&r=${r}` : ''}`));
	}, []);
	useEffect(() => { if (email) void load(asked, comp); }, [email, asked, comp, load]);

	if (!email) return <div id="btm-body"><InviteBanner /><ChallengeBanner /><Preview />{offer && <LineupsOffer pay={pay} record={record} />}</div>;
	if (!round) return <div id="btm-body"><div className="stats-card"><div className="stats-label">This round</div><div className="stats-note">Loading…</div></div></div>;
	if (!round.ok) return <div id="btm-body"><div className="stats-card"><div className="stats-label">This round</div>
		<div className="stats-note mt-warn" role="alert">{round.error || UNREACHABLE}</div></div></div>;

	const n = round.round ?? null;
	const put = (m: BtmMatch) => {
		setPicked(true);
		setRound((x) => x && { ...x, matches: (x.matches || []).map((y) => (y.id === m.id ? m : y)) });
	};
	// a phone's Scores is one screen: the player's name is in the round's own line there
	const oneScreen = narrow && game === 'scores' && !!round.matches?.length;
	const step = (by: number) => n && setAsked(Math.max(1, Math.min(compRounds(comp), n + by)));
	return <div id="btm-body">
		<EmailAsk prefs={prefs} setPrefs={setPrefs} n={n} />
		<JoinCard onJoined={(id) => { setFocus(id); setJoined(true); pick('leagues'); }} />
		<ChallengeCard picked={picked} />
		<DraftSave round={round} put={put} />
		{(!oneScreen || naming) && <Name key={naming ? 'naming' : 'name'} name={round.name ?? null} close={naming ? () => setNaming(false) : undefined}
			onSaved={(name) => { setNaming(false); setRound((x) => x && { ...x, name }); }} />}
		<div className="fpl-filters" id="btm-game" role="tablist" aria-label="Beat the Model">
			{TABS.map(([g, label]) => <button type="button" key={g} role="tab" id={`btm-tab-${g}`} className="filter-chip"
				aria-selected={game === g} aria-pressed={game === g} onClick={() => { setNaming(false); pick(g); }}>{label}</button>)}
		</div>
		<div role="tabpanel" aria-labelledby={`btm-tab-${game}`}>
			{game !== 'leagues' && game !== 'rules' && <CompSwitch comp={comp} setComp={setComp} />}
			{offer && (game === 'scores' || game === 'xi') && (picked || (round.matches || []).some((m) => m.pick)) && <LineupsOffer pay={pay} record={record} justPicked={picked} />}
			{game === 'scores' && <Round round={round} n={n} comp={comp} step={step} put={put} onXi={() => setPicked(true)} onName={() => setNaming(true)}>
				<PickedTable round={round} n={n} comp={comp} /><Card round={round} n={n} /><Challenge round={round} n={n} toLeagues={() => pick('leagues')} /></Round>}
			{game === 'xi' && <XiRoundCard asked={asked} comp={comp} step={(by) => step(by)} onPicked={() => setPicked(true)} />}
			{game === 'table' && <Leaderboard n={n} comp={comp} key={`board-${round.season}-${comp}-${n}`} />}
			{game === 'leagues' && <Leagues n={n} comp={comp} focus={focus} onMade={() => setJoined(true)} />}
			{game === 'rules' && <Rules />}
		</div>
		<Remind key={game} prefs={prefs} setPrefs={setPrefs} moment={remindMoment(game, picked, joined)} n={n} />
	</div>;
}

// ---- The table if your picks come true: the league now with the player's picks in the round
// shown added as results, asked once a visit (one copy kept for everyone) once there is a pick ----
const standAsked = new Map<number, Promise<StandRow[] | null>>();
function PickedTable({ round, n, comp }: { round: BtmRound; n: number | null; comp: number }) {
	const ms = round.matches || [];
	const [rows, setRows] = useState<StandRow[] | null>(null);
	const any = ms.some((m) => m.pick);
	useEffect(() => {
		if (!any) return;
		if (!standAsked.has(comp)) standAsked.set(comp, ask<{ ok: boolean; table?: StandRow[] }>(`/btm/standings?c=${comp}`)
			.then((r) => (r.ok ? (r as { table?: StandRow[] }).table ?? null : null)));
		let gone = false;
		void standAsked.get(comp)!.then((x) => { if (!gone) setRows(x); });
		return () => { gone = true; };
	}, [any, comp]);
	if (!any || !rows?.length) return null;
	const t = tableIfPicks(rows, ms);
	if (!t.used) return null;
	const team = (id: number) => round.teams?.[String(id)] || `Team ${id}`;
	const move = (by: number) => by > 0 ? <span className="btm-up" aria-label={`up ${by}`}>▲{by}</span>
		: by < 0 ? <span className="btm-down" aria-label={`down ${-by}`}>▼{-by}</span> : <span className="btm-same" aria-label="no change">–</span>;
	return <div className="stats-card" id="btm-picked-table">
		<div className="stats-label">{n ? `The table if your round ${n} picks come true` : 'The table if your picks come true'}</div>
		<div className="stats-note">The {compName(comp)} table now, with your {t.used} {t.used === 1 ? 'pick' : 'picks'} for matches not yet played added as results. Arrows show each club's move.</div>
		<div className="fpl-scroll"><table className="calib-table btm-table btm-league">
			<thead><tr><th>#</th><th>Club</th><th title="Places moved">+/–</th><th title="Played">P</th><th className="btm-wide" title="Won">W</th><th className="btm-wide" title="Drawn">D</th>
				<th className="btm-wide" title="Lost">L</th><th title="Goal difference">GD</th><th title="Points">Pts</th></tr></thead>
			<tbody>{t.rows.map((r) => <tr key={r.team} className={r.added ? 'picked' : undefined}>
				<td>{r.rank}</td>
				<td><div className="btm-side"><Crest id={r.team} name={team(r.team)} href={pageHref('club', r.team)} />
					<span title={team(r.team)}><span className="nm-full">{team(r.team)}</span><span className="nm-short">{CLUB_SHORT[r.team] || team(r.team)}</span></span></div></td>
				<td>{move(r.was - r.rank)}</td><td>{r.played}</td><td className="btm-wide">{r.won}</td><td className="btm-wide">{r.drawn}</td><td className="btm-wide">{r.lost}</td>
				<td>{r.gf - r.ga > 0 ? `+${r.gf - r.ga}` : r.gf - r.ga}</td><td><b>{r.pts}</b></td>
			</tr>)}</tbody></table></div>
	</div>;
}

// ---- The predicted line-ups, offered to a player without a subscription once they have picked
// (T-134), and to every signed-out visitor under the round to try (owner 2026-12-20): the model's
// elevens for the round are the subscribers'. With payments on, the button starts the free trial
// (the Subscribe view, which makes an account first for a signed-out visitor); the record, when
// there is one, says how often the elevens are right
function LineupsOffer({ pay, record, justPicked = false }: { pay: boolean; record: XiRecord | null; justPicked?: boolean }) {
	// once a pick is saved on this visit, the offer is the confirmation's next step (owner 2026-12-22)
	return <div className="stats-card" id="btm-lineups-offer">
		<div className="stats-label">{justPicked ? 'Picks saved. Want to know who actually starts?' : 'Pick with the team sheets in front of you'}</div>
		<div className="stats-note">{justPicked
			? <>Our predicted XIs for these games are ready now, hours before the clubs announce them.</>
			: <>The model has already predicted every starting eleven for this round. Subscribers see them now, hours before the clubs announce them.</>}
			{record && <> Over the last 30 days it named <b>{record.average} of 11</b> Premier League starters correctly on average, across {record.lineups} line-ups.</>}</div>
		<div className="mt-lock">
			<a role="button" className="mt-btn" href={withSource('/account?view=subscribe')}>{pay ? (justPicked ? 'Our predicted XIs for these games: 7 days free' : '7 days free for new subscribers') : 'What subscribers get'}</a>
			<a href="/predicted-lineups">See this round's line-ups</a>
		</div>
	</div>;
}

// A link that keeps where the visitor came from (?ref= a creator, ?src= a post or advert), so the
// trial it leads to is counted to them; the address unchanged when there is neither
function withSource(href: string): string {
	try {
		const here = new URLSearchParams(location.search);
		const keep = ['ref', 'src'].filter((k) => here.get(k)).map((k) => `${k}=${encodeURIComponent(here.get(k)!)}`);
		return keep.length ? `${href}${href.includes('?') ? '&' : '?'}${keep.join('&')}` : href;
	} catch { return href; }
}

// ---- Trying it before signing up (T-120) ----
// A signed-out visitor sees this round's fixtures and types scores, kept in this browser only; the
// account box (Create account first) saves them, and the page then offers them as picks.
const readDraft = (): Draft => { try { return draftOf(localStorage.getItem(DRAFT_KEY)); } catch { return {}; } };
function writeDraft(d: Draft) {
	try { if (Object.keys(d).length) localStorage.setItem(DRAFT_KEY, JSON.stringify(d)); else localStorage.removeItem(DRAFT_KEY); } catch { /* private mode: kept for this visit only */ }
}

function Preview() {
	const [p, setP] = useState<BtmPreview | null>(null);
	const narrow = useNarrow();                                // a phone: one match at a time (Deck)
	const [at, setAt] = useState<number | null>(null);         // the match shown there
	const [boxes, setBoxes] = useState<Record<string, [string, string]>>(() =>
		Object.fromEntries(Object.entries(readDraft()).map(([k, [h, a]]) => [k, [String(h), String(a)]])));
	useEffect(() => { void ask<BtmPreview>('/btm/preview').then(setP); }, []);
	const ms = (p?.ok && p.matches) || [];
	const now = Date.now();
	const open = ms.filter((m) => matchState({ ...m, hg: null, ag: null, pick: null, points: null, model: null, model_points: null }, now) === 'open');
	// the scores typed in full, for matches still open
	const done: Draft = {};
	for (const m of open) {
		const [h, a] = boxes[String(m.id)] || ['', ''];
		const hg = goals(h), ag = goals(a);
		if (hg !== null && ag !== null) done[String(m.id)] = [hg, ag];
	}
	const n = Object.keys(done).length;
	const type = (id: number, side: 0 | 1, text: string) => setBoxes((b) => {
		const was = b[String(id)] || ['', ''];
		const next = { ...b, [String(id)]: (side === 0 ? [text, was[1]] : [was[0], text]) as [string, string] };
		const keep: Draft = {};
		for (const [k, [h, a]] of Object.entries(next)) { const hg = goals(h), ag = goals(a); if (hg !== null && ag !== null) keep[k] = [hg, ag]; }
		writeDraft(keep);
		return next;
	});
	// a stepper touched makes the match a score: the other side starts at 0
	const stepTo = (id: number, side: 0 | 1, text: string) => {
		const [h, a] = boxes[String(id)] || ['', ''];
		if (at === null) setAt(shown);     // the match stays put while its score is set
		type(id, side, text);
		if ((side === 0 ? a : h) === '') type(id, side === 0 ? 1 : 0, '0');
	};
	const deck = narrow && !!p?.ok && open.length > 0;
	const shown = deck ? Math.min(at ?? Math.max(0, open.findIndex((m) => !done[String(m.id)])), open.length - 1) : 0;
	const team = (id: number) => p?.teams?.[String(id)] || `Team ${id}`;
	// a match to call: the whole card on a phone, one of a grid of them on a wider screen
	const card = (m: (typeof open)[number]) => {
		const [h, a] = boxes[String(m.id)] || ['', ''];
		return <div className="btm-face" data-fixture={m.id} key={m.id}>
			<div className="btm-when"><LocalTime iso={m.kickoff} show="day" /> · <LocalTime iso={m.kickoff} show="time" /></div>
			<FaceTeams home={m.home} away={m.away} homeName={team(m.home)} awayName={team(m.away)}
				steps={{ value: [h, a], set: (side, v) => stepTo(m.id, side, v) }} />
			<Elevens home={m.home} away={m.away} homeName={CLUB_SHORT[m.home] || team(m.home)} awayName={CLUB_SHORT[m.away] || team(m.away)} chances={m.chances} />
			{deck && <Pays />}
		</div>;
	};
	return <div className="stats-card" id="btm-try">
		<h1 className="btm-versus"><span>You</span> <span className="sr-only">against</span> <em>The Model</em></h1>
		<div className="stats-label">{p?.ok && p.round ? `Round ${p.round} · predict the scores and line-ups` : 'This round'}</div>
		{!deck && <Pays />}
		{!p ? <div className="stats-note">Loading…</div>
			: !p.ok ? <div className="stats-note mt-warn" role="alert">{p.error || UNREACHABLE}</div>
			: deck ? <Deck index={shown} setIndex={setAt} label={`Round ${p.round ?? ''} matches`}
				chips={open.map((m) => {
					const d = done[String(m.id)];
					return { home: team(m.home), away: team(m.away), mid: d ? `${d[0]}–${d[1]}` : 'v', cls: d ? 'is-picked' : 'is-open' };
				})}>
				{card(open[shown])}
			</Deck>
			: open.length ? <div className="btm-cards">{open.map(card)}</div>
			: <div className="stats-note">No Premier League match to pick just now: create a free account and we'll have the next round ready.</div>}
		{/* the way on stays in view once a score is typed (T-132), and opens the sign-up page itself,
		    which comes back here with the scores (then=play) */}
		<div className={`mt-lock${n ? ' btm-sticky' : ''}`} id="btm-join">
			<a role="button" className="mt-btn owner-signin" data-page="" href="/account?view=signup&then=play" onClick={markAutosave}>{n ? `Save my ${n} ${n === 1 ? 'pick' : 'picks'} & see how I rank` : 'Create a free account to play'}</a>
			<div className="stats-note">{n ? 'A free account, no card: your picks are saved the moment you sign in.' : 'Free, no card.'} Already have an account? <a data-page="" href="/account?view=signin&then=play" onClick={markAutosave}>Sign in</a></div>
		</div>
	</div>;
}

// Under a match, signed in: your score beside the model's, which is hidden until the pick is locked in
const resultOf = (h: number, a: number, home: string, away: string) => h > a ? `${home} win` : a > h ? `${away} win` : 'Draw';
// What a right call is worth, in both games
const Pays = () => <ul className="btm-pays" aria-label="Points">
	<li><b>3 points</b> <span>Exact score</span></li><li><b>1 point</b> <span>Right result</span></li><li><b>1 point</b> <span>Each right starter</span></li></ul>;
// The line-ups to predict, under a match to try: each club's eleven in its shirts, opening the free
// account they need, and who the model favours
const SPOTS = [[8, 30], [26, 9], [26, 23], [26, 37], [26, 51], [48, 14], [48, 30], [48, 46], [70, 12], [70, 30], [70, 48]];
function Elevens({ home, away, homeName, awayName, chances }: { home: number; away: number; homeName: string; awayName: string; chances?: [number, number, number] | null }) {
	const fav = favourite(chances);
	const side = (id: number) => <KitSide id={id} className="btm-eleven">
		<span><b>Line-up</b> <i>Pick their 11</i></span>
		<svg viewBox="0 0 80 60" aria-hidden="true">{SPOTS.map(([x, y]) => <circle key={`${x}-${y}`} cx={x} cy={y} r="5.5" />)}</svg></KitSide>;
	return <>
		<a className="btm-elevens owner-signin" data-page="" href="/account?view=signup&then=play" onClick={markAutosave} aria-label={`Predict the ${homeName} and ${awayName} line-ups with a free account`}>
			{side(home)}{side(away)}</a>
		{fav && <div className="btm-says">Our computer says <b>{fav.side === 'draw' ? 'Draw' : `${fav.side === 'home' ? homeName : awayName} win`}, {fav.pct}%</b></div>}
	</>;
}
function Duel({ pick, model, points = null, modelPoints = null, home, away }: { pick: [number, number] | null;
	model?: string | null; points?: number | null; modelPoints?: number | null; home: string; away: string }) {
	const theirs = model?.split('-').map(Number);
	const pts = (n: number | null) => n != null && <> <span className={`btm-pts p${n}`}>{pointsText(n)}</span></>;
	return <div className="btm-duel">
		<div className="btm-duel-row">
			<div className="btm-duel-you"><span>You say{pts(points)}</span>{' '}
				<b>{pick ? resultOf(pick[0], pick[1], home, away) : 'Your call'}</b>{' '}
				<i>{pick ? `${pick[0]}–${pick[1]}` : 'Set the score'}</i></div>
			<div className="btm-duel-model"><span>Our computer says{pts(modelPoints)}</span>{' '}
				<b>{theirs?.length === 2 ? resultOf(theirs[0], theirs[1], home, away) : 'Hidden'}</b>{' '}
				<i>{theirs?.length === 2 ? `${theirs[0]}–${theirs[1]}` : 'Lock in to see'}</i></div>
		</div>
	</div>;
}
// Pressing "Save my picks" (or Sign in) from the try-it list: the picks are saved once signed in
function markAutosave() { try { localStorage.setItem(AUTOSAVE_KEY, '1'); } catch { /* private mode: the Save button still shows */ } }
function takeAutosave(): boolean {
	try { const on = localStorage.getItem(AUTOSAVE_KEY) === '1'; localStorage.removeItem(AUTOSAVE_KEY); return on; } catch { return false; }
}

// Signed in with scores kept from before: offered as picks (each final once saved, as usual). When
// the visitor pressed "Save my picks" to sign up, or the sign-up carried them, they're saved at once
function DraftSave({ round, put }: { round: BtmRound; put: (m: BtmMatch) => void }) {
	const [draft, setDraft] = useState<Draft>(readDraft);
	// the scores the sign-up carried (T-132), for when the emailed link opened in another browser:
	// this browser's own come first; once saved or dropped they're cleared from the account
	const [carried, setCarried] = useState(false);
	useEffect(() => {
		void ask<{ ok: boolean; draft?: Record<string, unknown> }>('/btm/draft').then((r) => {
			if (!r.ok) return;
			const kept = draftOf(JSON.stringify((r as { draft?: unknown }).draft ?? {}));
			if (Object.keys(kept).length) { setCarried(true); setDraft((d) => ({ ...kept, ...d })); }
		});
	}, []);
	const letGo = () => { if (carried) { setCarried(false); void ask('/btm/draft/clear', {}); } };
	const [busy, setBusy] = useState(false), [msg, setMsg] = useState('');
	const ms = round.matches || [];
	const todo = draftToSave(draft, ms, Date.now());
	// what can no longer be saved (this round's matches kicked off or already picked) is let go; a
	// score for another round's match waits until that round is shown
	useEffect(() => {
		const now = Date.now();
		const stale = ms.filter((m) => draft[String(m.id)] && matchState(m, now) !== 'open').map((m) => String(m.id));
		if (!stale.length) return;
		const keep = Object.fromEntries(Object.entries(draft).filter(([k]) => !stale.includes(k)));
		writeDraft(keep); setDraft(keep);
	}, [draft, ms]);
	const save = async () => {
		setBusy(true); setMsg('');
		const left: Draft = {};
		for (const { m, pick } of todo) {
			const r = await ask<{ ok: boolean; error?: string; model?: string | null }>('/btm/pick', { fixture: m.id, home: pick[0], away: pick[1] });
			if (r.ok) put({ ...m, pick, model: (r as { model?: string | null }).model ?? null });
			else { left[String(m.id)] = pick; setMsg(r.error || UNREACHABLE); }
		}
		writeDraft(left); setDraft(left); setBusy(false);
		if (!Object.keys(left).length) letGo();
	};
	const drop = () => { writeDraft({}); setDraft({}); letGo(); };
	// saved straight away when they asked for it before signing in (once a visit)
	const auto = useRef<boolean | null>(null), fired = useRef(false);
	if (auto.current === null) auto.current = takeAutosave();
	useEffect(() => {
		if (fired.current || !todo.length || busy || !(auto.current || carried)) return;
		fired.current = true;
		void save();
	// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [todo.length, carried]);
	if (!todo.length) return null;
	return <div className="stats-card" id="btm-draft">
		<div className="stats-label">Your picks from before you signed in</div>
		<div className="stats-note">{todo.map(({ m, pick }) => `${round.teams?.[String(m.home)] || m.home} ${pick[0]}–${pick[1]} ${round.teams?.[String(m.away)] || m.away}`).join(' · ')}</div>
		<div className="stats-note">A pick is final once saved, and you'll see the model's score straight away.</div>
		<div className="btm-name">
			<button type="button" className="mt-btn btm-save" disabled={busy} onClick={() => void save()}>{`Save my ${todo.length} ${todo.length === 1 ? 'pick' : 'picks'}`}</button>
			<button type="button" className="filter-chip" disabled={busy} onClick={drop}>Start again</button>
		</div>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div>;
}

// ---- Private leagues (T-121) ----
// An invite arrives as /beat-the-model?join=CODE: kept in this browser until the visitor has an
// account and has said yes or no, so it survives signing up.
function pendingInvite(): string | null {
	const fromUrl = inviteCode(new URLSearchParams(location.search).get('join'));
	try {
		if (fromUrl) localStorage.setItem(JOIN_KEY, fromUrl);
		return fromUrl || inviteCode(localStorage.getItem(JOIN_KEY));
	} catch { return fromUrl; }
}
function dropInvite() {
	try { localStorage.removeItem(JOIN_KEY); } catch { /* nothing kept */ }
	const u = new URL(location.href);
	if (u.searchParams.has('join')) { u.searchParams.delete('join'); history.replaceState(null, '', u); }
}
type Peek = { ok: boolean; error?: string; name?: string; members?: number };
function usePeek(code: string | null): Peek | null {
	const [p, setP] = useState<Peek | null>(null);
	useEffect(() => { if (code) void ask<Peek>(`/btm/league/peek?invite=${code}`).then(setP); }, [code]);
	return p;
}
const players = (n: number) => `${n} ${n === 1 ? 'player' : 'players'}`;

// Signed out, with an invite: whose league it is, above the round to try
function InviteBanner() {
	const [code] = useState(pendingInvite);
	const p = usePeek(code);
	if (!code || !p?.ok) return null;
	return <div className="stats-card" id="btm-invite">
		<div className="stats-label">You're invited</div>
		<div className="btm-head">Join “{p.name}”<span className="btm-invite-long"> on Beat the Model</span></div>
		<div className="stats-note">{players(p.members ?? 0)} so far. <span className="btm-invite-long">Type your scores below, then create a free account to join the league and save them.</span><span className="btm-invite-short">Set a score, then sign up free to join.</span></div>
	</div>;
}

// Signed in, with an invite: join it, or not
function JoinCard({ onJoined }: { onJoined: (league: number) => void }) {
	const [code, setCode] = useState(pendingInvite);
	const p = usePeek(code);
	const [msg, setMsg] = useState(''), [busy, setBusy] = useState(false);
	if (!code || !p) return null;
	if (!p.ok) { dropInvite(); return null; }
	const join = async () => {
		setBusy(true);
		const r = await ask<{ ok: boolean; error?: string; league?: number }>('/btm/league/join', { code });
		setBusy(false);
		if (!r.ok) { setMsg(r.error || UNREACHABLE); return; }
		dropInvite(); setCode(null);
		onJoined((r as { league: number }).league);
	};
	return <div className="stats-card" id="btm-join-league">
		<div className="stats-label">You're invited</div>
		<div className="btm-head">Join “{p.name}”</div>
		<div className="stats-note">{players(p.members ?? 0)} so far. Its table ranks you against them by the same rating as the leaderboard.</div>
		<div className="btm-name">
			<button type="button" className="mt-btn btm-save" disabled={busy} onClick={() => void join()}>Join the league</button>
			<button type="button" className="filter-chip" disabled={busy} onClick={() => { dropInvite(); setCode(null); }}>No thanks</button>
		</div>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div>;
}

// Sharing: the phone's own share sheet where there is one, WhatsApp always, and copying the link
function ShareButtons({ text, url, what }: { text: string; url: string; what: string }) {
	const [copied, setCopied] = useState(false);
	const canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function';
	return <div className="btm-name btm-share">
		{canShare && <button type="button" className="mt-btn btm-save" onClick={() => { void navigator.share({ text, url }).catch(() => { /* closed */ }); }}>{what}</button>}
		<a className={canShare ? 'filter-chip' : 'mt-btn btm-save'} href={`https://wa.me/?text=${encodeURIComponent(`${text}\n${url}`)}`} target="_blank" rel="noopener noreferrer">WhatsApp</a>
		<button type="button" className="filter-chip" onClick={() => { void navigator.clipboard?.writeText(url).then(() => setCopied(true)).catch(() => { /* not allowed */ }); }}>{copied ? 'Link copied' : 'Copy link'}</button>
	</div>;
}

// ---- Challenges (T-124) ----
// A challenge arrives as /beat-the-model?vs=CODE (the sender's code): kept in this browser until the
// visitor has an account and saves a pick, which takes it. The two are then rivals: each sees how they
// did against the other in the emails after each round.
function pendingChallenge(): string | null {
	const fromUrl = inviteCode(new URLSearchParams(location.search).get('vs'));
	try {
		if (fromUrl) localStorage.setItem(VS_KEY, fromUrl);
		return fromUrl || inviteCode(localStorage.getItem(VS_KEY));
	} catch { return fromUrl; }
}
function dropChallenge() {
	try { localStorage.removeItem(VS_KEY); } catch { /* nothing kept */ }
	const u = new URL(location.href);
	if (u.searchParams.has('vs')) { u.searchParams.delete('vs'); history.replaceState(null, '', u); }
}
type VsPeek = { ok: boolean; error?: string; name?: string | null };
function useVs(code: string | null): VsPeek | null {
	const [p, setP] = useState<VsPeek | null>(null);
	useEffect(() => { if (code) void ask<VsPeek>(`/btm/challenge/peek?vs=${code}`).then(setP); }, [code]);
	return p;
}

// Signed out, with a challenge: who sent it, above the round to try
function ChallengeBanner() {
	const [code] = useState(pendingChallenge);
	const p = useVs(code);
	if (!code || !p?.ok) return null;
	return <div className="stats-card" id="btm-vs">
		<div className="stats-label">You've been challenged</div>
		<div className="btm-head">{p.name || 'A friend'} challenged you to beat their picks</div>
		<div className="stats-note">Type your scores below, then create a free account to save them and take the challenge.</div>
	</div>;
}

// Signed in, with a challenge: taken with the first pick saved
function ChallengeCard({ picked }: { picked: boolean }) {
	const [code, setCode] = useState(pendingChallenge);
	const p = useVs(code);
	const [taken, setTaken] = useState<string | null>(null), [msg, setMsg] = useState('');
	useEffect(() => {
		if (!code || !picked || !p?.ok) return;
		void ask<VsPeek>('/btm/challenge/take', { code }).then((r) => {
			if (r.ok) { dropChallenge(); setCode(null); setTaken((r as VsPeek).name || 'your friend'); }
			else if (r.error === UNREACHABLE) setMsg(r.error);
			else { dropChallenge(); setCode(null); }     // their own, or no longer there
		});
	}, [code, picked, p]);
	if (taken) return <div className="stats-card" id="btm-vs">
		<div className="stats-label">Challenge taken</div>
		<div className="stats-note">You're on against {taken}. After each round you'll see who did better, in your results email.</div>
	</div>;
	if (!code || !p) return null;
	if (!p.ok) { dropChallenge(); return null; }
	return <div className="stats-card" id="btm-vs">
		<div className="stats-label">You've been challenged</div>
		<div className="btm-head">{p.name || 'A friend'} challenged you to beat their picks</div>
		<div className="stats-note">Save a pick below to take the challenge.</div>
		<div className="btm-name"><button type="button" className="filter-chip" onClick={() => { dropChallenge(); setCode(null); }}>No thanks</button></div>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div>;
}

// Under the round, once a pick is in: challenge friends with the picks, by a link with the player's
// own code
function Card({ round, n }: { round: BtmRound; n: number | null }) {
	const ms = round.matches || [];
	const code = useChallengeCode(ms.some((m) => m.pick));
	return <RoundCard round={n} matches={ms} name={round.name ?? null} code={code} />;
}

// The player's challenge code, asked for once a visit, once they have a pick (the challenge card and
// the round card both carry it)
let codeAsked: Promise<string | null> | null = null;
function useChallengeCode(any: boolean): string | null {
	const [code, setCode] = useState<string | null>(null);
	useEffect(() => {
		if (!any) return;
		codeAsked ??= ask<{ ok: boolean; code?: string }>('/btm/challenge/code').then((r) => (r.ok ? (r as { code?: string }).code ?? null : null));
		void codeAsked.then(setCode);
	}, [any]);
	return code;
}

function Challenge({ round, n, toLeagues }: { round: BtmRound; n: number | null; toLeagues: () => void }) {
	const mine = (round.matches || []).filter((m) => m.pick);
	const code = useChallengeCode(mine.length > 0);
	if (!mine.length) return null;
	const name = (id: number) => round.teams?.[String(id)] || `Team ${id}`;
	const text = challengeText(n, mine.map((m) => ({ home: name(m.home), away: name(m.away), pick: m.pick as [number, number] })));
	return <div className="stats-card" id="btm-challenge">
		<div className="stats-label">Challenge your mates</div>
		<div className="stats-note">Send them your picks and see who beats the model. A friend who takes your challenge is your rival: after each round you'll both see who did better. For a table of your own, <button type="button" className="link-btn" onClick={toLeagues}>make a league</button>.</div>
		<ShareButtons text={text} url={challengeUrl(location.origin, code)} what="Share my picks" />
	</div>;
}

function Leagues({ n, comp, focus, onMade }: { n: number | null; comp: number; focus: number | null; onMade: () => void }) {
	const [list, setList] = useState<LeagueRef[] | null>(null);
	const [err, setErr] = useState('');
	const [chosen, setChosen] = useState<number | null>(focus);
	const load = useCallback(async () => {
		const r = await ask<{ ok: boolean; error?: string; leagues?: LeagueRef[] }>('/btm/leagues');
		if (!r.ok) { setErr(r.error || UNREACHABLE); return; }
		const ls = (r as { leagues: LeagueRef[] }).leagues || [];
		setList(ls);
		setChosen((c) => (c && ls.some((l) => l[0] === c) ? c : ls[0]?.[0] ?? null));
	}, []);
	useEffect(() => { void load(); }, [load]);
	if (err) return <div className="stats-card" id="btm-leagues"><div className="stats-note mt-warn" role="alert">{err}</div></div>;
	if (!list) return <div className="stats-card" id="btm-leagues"><div className="stats-note">Loading…</div></div>;
	return <div id="btm-leagues">
		<div className="stats-card">
			<div className="stats-label">Your leagues</div>
			<div className="stats-note">A table for you and your friends: make a league, send the link to your group chat, and anyone who joins is ranked against you by the leaderboard's rating.</div>
			{list.length > 0 && <div className="fpl-filters" role="group" aria-label="Your leagues">
				{list.map((l) => <button type="button" key={l[0]} className="filter-chip" aria-pressed={chosen === l[0]} onClick={() => setChosen(l[0])}>{l[1]}</button>)}
			</div>}
			<NewLeague onMade={(id) => { setChosen(id); onMade(); void load(); }} />
		</div>
		{chosen != null && <LeagueCard key={chosen} id={chosen} n={n} comp={comp} onLeft={() => { setChosen(null); void load(); }} />}
	</div>;
}

function NewLeague({ onMade }: { onMade: (id: number) => void }) {
	const [name, setName] = useState('');
	const [msg, setMsg] = useState(''), [busy, setBusy] = useState(false);
	const make = async () => {
		if (!leagueNameOk(name)) { setMsg('A name of 3 to 30 letters or numbers (spaces and . \' & ! ? _ - allowed).'); return; }
		setBusy(true);
		const r = await ask<{ ok: boolean; error?: string; league?: number }>('/btm/league/create', { name: name.trim() });
		setBusy(false);
		if (!r.ok) { setMsg(r.error || UNREACHABLE); return; }
		setName(''); setMsg('');
		onMade((r as { league: number }).league);
	};
	return <form className="btm-name" id="btm-new-league" onSubmit={(e) => { e.preventDefault(); void make(); }}>
		<input className="table-search" maxLength={30} value={name} placeholder="League name" aria-label="New league's name" onChange={(e) => setName(e.currentTarget.value)} />
		<button type="submit" className="mt-btn btm-save" disabled={busy}>Make a league</button>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</form>;
}

function LeagueCard({ id, n, comp, onLeft }: { id: number; n: number | null; comp: number; onLeft: () => void }) {
	const [which, setWhich] = useState<'season' | 'round'>('season');
	const [t, setT] = useState<LeagueTable | null>(null);
	const [leaving, setLeaving] = useState(false);
	useEffect(() => {
		let gone = false;
		setT(null);
		void ask<LeagueTable>(`/btm/league?id=${id}${which === 'round' && n ? `&r=${n}&c=${comp}` : ''}`).then((x) => { if (!gone) setT(x); });
		return () => { gone = true; };
	}, [id, which, n, comp]);
	const leave = async () => {
		const r = await ask<{ ok: boolean }>('/btm/league/leave', { league: id });
		if (r.ok) onLeft();
	};
	const row = (r: LeagueRow, i: number) => <tr key={i} className={r[12] ? 'me' : undefined}>
		<td>{r[0] ?? '–'}</td><td className="fpl-player">{r[1]}</td><td>{r[2] != null && <b>{r[2].toFixed(1)}</b>}</td>
		<td>{frac(r[3], r[4] * 11)}</td><td>{frac(r[6], r[8])}</td><td>{frac(r[7], r[8])}</td>
	</tr>;
	if (!t) return <div className="stats-card" id="btm-league"><div className="stats-note">Loading…</div></div>;
	if (!t.ok) return <div className="stats-card" id="btm-league"><div className="stats-note mt-warn" role="alert">{t.error || UNREACHABLE}</div></div>;
	const url = inviteUrl(location.origin, t.code || '');
	return <div className="stats-card" id="btm-league">
		<div className="fpl-filters"><span className="stats-label">{t.name}</span>
			<button type="button" className="filter-chip" aria-pressed={which === 'season'} onClick={() => setWhich('season')}>Season</button>
			{n && <button type="button" className="filter-chip" aria-pressed={which === 'round'} onClick={() => setWhich('round')}>{compName(comp)} round {n}</button>}
		</div>
		<div className="fpl-scroll"><table className="calib-table btm-table btm-board">
			<thead><tr><th>#</th><th>Player</th><th title="Out of 100">Rating</th><th title="Correct starters out of 11 a XI">Starters</th>
				<th title="Exact scores out of matches picked">Exact</th><th title="Right results out of matches picked">Results</th></tr></thead>
			<tbody>{(t.top || []).map(row)}</tbody></table></div>
		<div className="stats-note">{players(t.members ?? 0)}. Members without a scored pick yet are listed last.</div>
		<div className="stats-label">Invite friends</div>
		<div className="stats-note btm-link">{url}</div>
		<ShareButtons text={inviteText(t.name || '')} url={url} what="Invite friends" />
		<div className="btm-name">
			{leaving
				? <><span className="stats-note">Leave “{t.name}”?</span>
					<button type="button" className="filter-chip" onClick={() => void leave()}>Yes, leave</button>
					<button type="button" className="filter-chip" onClick={() => setLeaving(false)}>Stay</button></>
				: <button type="button" className="filter-chip" onClick={() => setLeaving(true)}>Leave this league</button>}
		</div>
	</div>;
}

// The tab shown, kept in the address (?game=xi for Line-ups, ?game=table for the Leaderboard,
// ?game=rules for the Rules) so a
// link or a reload keeps it; Scores has no parameter
type Game = 'scores' | 'xi' | 'table' | 'leagues' | 'rules';
const TABS: [Game, string][] = [['scores', 'Scores'], ['xi', 'Line-ups'], ['table', 'Leaderboard'], ['leagues', 'Leagues'], ['rules', 'Rules']];
function useGame(): [Game, (g: Game) => void] {
	const [game, setGame] = useState<Game>(() => {
		const g = new URLSearchParams(window.location.search).get('game');
		return g === 'xi' || g === 'table' || g === 'leagues' || g === 'rules' ? g : 'scores';
	});
	return [game, (g) => {
		setGame(g);
		const u = new URL(window.location.href);
		if (g === 'scores') u.searchParams.delete('game'); else u.searchParams.set('game', g);
		window.history.replaceState(null, '', u);
	}];
}

// The round email's question (T-116), until answered: an answer is needed before it is ever sent
type PrefsProps = { prefs: EmailPrefs | null; setPrefs: (p: EmailPrefs) => void; n: number | null };
const readDeclined = () => { try { return localStorage.getItem(REMIND_KEY); } catch { return null; } };
const declineFor = (n: number | null) => { try { if (n !== null) localStorage.setItem(REMIND_KEY, String(n)); } catch { /* private mode */ } };

async function setWeekly(weekly: boolean): Promise<string | null> {
	const r = await ask<{ ok: boolean; error?: string }>('/email/prefs', { weekly });
	return r.ok ? null : (r as { error?: string }).error || UNREACHABLE;
}

function EmailAsk({ prefs, setPrefs, n }: PrefsProps) {
	const [said, setSaid] = useState<'yes' | 'no' | null>(null);
	const [msg, setMsg] = useState('');
	const answer = async (weekly: boolean) => {
		const fault = await setWeekly(weekly);
		if (fault) { setMsg(fault); return; }
		if (!weekly) declineFor(n);     // just said no: not asked again after a pick this round
		setSaid(weekly ? 'yes' : 'no');
		setPrefs({ asked: true, weekly });
	};
	if (said) return <div className="stats-note" id="btm-email">{said === 'yes'
		? "Done: we'll email you before each round. Switch it off any time on your Account page."
		: 'No emails. You can switch them on any time on your Account page.'}</div>;
	if (!prefs || prefs.asked !== false) return null;
	return <div className="stats-card" id="btm-email">
		<div className="stats-label">An email before each round? <span className="btm-unsub">Unsubscribe any time.</span></div>
		<div className="stats-note">A reminder when a Premier League round is about to start, with how you did in the last one against the model. One a round, no other mail, unsubscribe in one click.</div>
		<div className="btm-name">
			<button type="button" className="mt-btn btm-save" onClick={() => void answer(true)}>Yes, email me</button>
			<button type="button" className="filter-chip" onClick={() => void answer(false)}>No thanks</button>
		</div>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div>;
}

// The round email offered to a player not getting it at the moments they care: a pick saved (T-123),
// a league joined or made, or the table opened, where the results email sends them (T-129). "Not now"
// keeps it away everywhere for the rest of the round, so it's asked at most once a round.
function Remind({ prefs, setPrefs, moment, n }: PrefsProps & { moment: RemindMoment | null }) {
	const [state, setState] = useState<'ask' | 'yes' | 'later'>('ask');
	const [msg, setMsg] = useState('');
	if (state === 'later') return null;
	if (state === 'yes') return <div className="stats-note" id="btm-remind">Done: we'll email you before each round. Switch it off any time on your Account page.</div>;
	if (!moment || !remindAsk(prefs, true, n, readDeclined())) return null;
	const [head, note] = REMIND_TEXT[moment](n);
	const yes = async () => {
		const fault = await setWeekly(true);
		if (fault) { setMsg(fault); return; }
		setState('yes');
		setPrefs({ asked: true, weekly: true });
	};
	return <div className="stats-card" id="btm-remind">
		<div className="stats-label">{head} <span className="btm-unsub">Unsubscribe any time.</span></div>
		<div className="stats-note">{note}</div>
		<div className="btm-name">
			<button type="button" className="mt-btn btm-save" id="btm-remind-yes" onClick={() => void yes()}>Yes, remind me</button>
			<button type="button" className="filter-chip" id="btm-remind-later" onClick={() => { declineFor(n); setState('later'); }}>Not now</button>
		</div>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div>;
}

function Name({ name, onSaved, close }: { name: string | null; onSaved: (name: string) => void; close?: () => void }) {
	const [editing, setEditing] = useState(!name || !!close);
	const [text, setText] = useState(name || '');
	const [msg, setMsg] = useState('');
	const save = async () => {
		if (!nameOk(text)) { setMsg('3 to 20 letters or numbers (spaces, dots, dashes and underscores allowed).'); return; }
		const r = await ask<{ ok: boolean; error?: string; name?: string }>('/btm/name', { name: text.trim() });
		if (!r.ok) { setMsg(r.error || UNREACHABLE); return; }
		setMsg(''); setEditing(false); onSaved((r as { name: string }).name);
	};
	if (!editing) return <div className="stats-note" id="btm-name">Playing as <b>{name}</b>{' '}
		<button type="button" className="filter-chip" onClick={() => setEditing(true)}>Change</button></div>;
	return <div className="stats-card" id="btm-name">
		<div className="stats-label">Your name in the table</div>
		<div className="stats-note">Shown to other players instead of your email. You can pick matches without one, but you won't be in the table.</div>
		<form className="btm-name" onSubmit={(e) => { e.preventDefault(); void save(); }}>
			<input className="table-search" id="btm-name-input" maxLength={20} value={text} aria-label="Your name in the table" onChange={(e) => setText(e.currentTarget.value)} />
			<button type="submit" className="mt-btn btm-save">Save name</button>
			{close && <button type="button" className="filter-chip" onClick={close}>Not now</button>}
		</form>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div>;
}

function Round({ round, n, comp, step, put, onXi, onName, children }: { round: BtmRound; n: number | null; comp: number; step: (by: number) => void; put: (m: BtmMatch) => void; onXi: () => void; onName: () => void; children: ReactNode }) {
	const narrow = useNarrow();
	// a match's line-ups, done from here too (owner, 2026-12-23): asked for once the first is opened
	const { shown: xis, set: setXis } = useOpenXis();
	const { round: xiRound, saved: xiSaved } = useXiRound(Object.keys(xis).length > 0, n, comp, onXi);
	const xiOf = (id: number) => xiRound?.matches?.find((x) => x.id === id);
	const under = (m: BtmMatch) => m.id in xis && <ScoreXis key={`xis-${m.id}`} id={m.id} round={xiRound} team={team} open={xis[m.id]} saved={xiSaved} />;
	const ms = round.matches || [];
	const score = roundScore(ms);
	const team = (id: number) => round.teams?.[String(id)] || `Team ${id}`;
	// on a phone: one match at a time, the round as a strip under it, and what the picks make (the
	// table, the card to share, the challenge: `children`) behind a button. The scores being set are
	// kept here, so moving between matches doesn't lose them
	const [typed, setTyped] = useState<Record<number, [string, string]>>({});
	const [at, setAt] = useState<number | null>(null);
	const [more, setMore] = useState(false);
	const deck = narrow && ms.length > 0;
	const now = Date.now();
	const first = ms.findIndex((m) => matchState(m, now) === 'open');
	const shown = Math.min(at ?? Math.max(0, first), ms.length - 1);
	const nextOpen = (from: number, list: BtmMatch[]) => {
		for (let k = 1; k <= list.length; k++) { const j = (from + k) % list.length; if (matchState(list[j], Date.now()) === 'open') return j; }
		return from;
	};
	const doing = ms.find((m) => xis[m.id]);
	const turn = (by: number) => { setAt(null); setTyped({}); setMore(false); step(by); };
	const card = (m: BtmMatch, typing: boolean) => <MatchCard key={m.id} m={m} home={team(m.home)} away={team(m.away)} typing={typing}
		value={typed[m.id]} setValue={(v) => setTyped((x) => ({ ...x, [m.id]: v }))}
		put={(p) => { put(p); if (deck) setAt(nextOpen(shown, ms.map((y) => (y.id === p.id ? p : y)))); }}
		xiText={xiButton(!deck && !!xis[m.id], xiOf(m.id))} xiOpen={!deck && !!xis[m.id]}
		onXi={() => { if (deck) setAt(shown); setXis(m.id, deck || !xis[m.id]); }} />;
	const pager = n && <span className="fpl-pager">
		<button type="button" className="filter-chip" aria-label="Previous round" disabled={n <= 1} onClick={() => turn(-1)}>◀</button>
		<button type="button" className="filter-chip" aria-label="Next round" disabled={n >= compRounds(comp)} onClick={() => turn(1)}>▶</button></span>;
	if (deck) return <div className="stats-card" id="btm-round">
		<div className="fpl-filters">
			<span className="stats-label">{n ? `Round ${n}` : 'No round to play yet'}</span>
			<span className={`btm-mini${score.you > score.model ? ' ahead' : ''}`} title={score.marked > 0 ? scoreHeadline(score) : undefined}>
				<button type="button" className="link-btn" aria-label={round.name ? `Playing as ${round.name}: change your name` : 'Add your name'} onClick={onName}>{round.name || 'Add your name'}</button>
				{score.marked > 0 && <>{round.name ? ' ' : ' · You '}<b>{score.you}</b> · Model <b>{score.model}</b></>}</span>
			{pager}
		</div>
		{/* the line-ups, or what the picks make, take the match's place on a phone, with the way back */}
		{doing && <div className="btm-xis-head">
			<button type="button" className="filter-chip" onClick={() => { setAt(shown); setXis(doing.id, false); }}>← Scores</button>
			<b>{CLUB_SHORT[doing.home] || team(doing.home)} v {CLUB_SHORT[doing.away] || team(doing.away)}</b>
		</div>}
		{ms.map(under)}
		{!doing && more && <><div className="btm-xis-head">
			<button type="button" className="filter-chip" onClick={() => setMore(false)}>← Scores</button>
			<b>{n ? `Your round ${n}` : 'Your round'}</b>
		</div>{children}</>}
		{!doing && !more && <Deck index={shown} setIndex={setAt} label={n ? `Round ${n} matches` : 'Matches'}
			extra={ms.some((m) => m.pick) && <button type="button" className="filter-chip" id="btm-more" onClick={() => { setAt(shown); setMore(true); }}>Table &amp; share</button>}
			chips={ms.map((m) => {
				const st = matchState(m, now);
				const t = typed[m.id];
				const mid = st === 'done' || st === 'live' ? `${m.hg ?? 0}–${m.ag ?? 0}` : m.pick ? `${m.pick[0]}–${m.pick[1]}` : st === 'off' ? 'P' : t && t[0] !== '' ? `${t[0]}–${t[1]}` : 'v';
				const cls = st === 'done' ? `is-done${m.points != null ? ` p${m.points}` : ''}` : st === 'live' ? 'is-live' : m.pick ? 'is-picked' : st === 'open' ? (t ? 'is-typed' : 'is-open') : 'is-shut';
				return { home: team(m.home), away: team(m.away), mid, cls };
			})}>
			{card(ms[shown], false)}
		</Deck>}
	</div>;
	return <><div className="stats-card" id="btm-round">
		<div className="fpl-filters">
			<span className="stats-label">{n ? `${compName(comp)} round ${n}` : 'No round to play yet'}</span>
			{pager}
		</div>
		{score.marked > 0 && <div className={`btm-total${score.you > score.model ? ' ahead' : ''}`}>
			<div className="btm-head">{scoreHeadline(score)}</div>
			<div className="stats-note">You <b>{score.you}</b> · The Model <b>{score.model}</b>, from {score.marked} finished {score.marked === 1 ? 'match' : 'matches'}</div></div>}
		{ms.length ? <><Pays /><div className="btm-cards">{ms.map((m) => <Fragment key={m.id}>{card(m, true)}{under(m)}</Fragment>)}</div></>
			: <div className="stats-note">No {compName(comp)} matches listed for this round yet.</div>}
	</div>{children}</>;
}

// A match of the round, signed in: its two clubs in their shirts with the score to set (steppers, and
// on a wider screen typed too), you beside the model, and its line-ups. The model's score is there
// only once the pick is saved
function MatchCard({ m, home, away, put, typing, value, setValue, xiText, xiOpen, onXi }: { m: BtmMatch; home: string; away: string; put: (m: BtmMatch) => void;
	typing: boolean; value?: [string, string]; setValue: (v: [string, string]) => void; xiText: string; xiOpen: boolean; onXi: () => void }) {
	const state = matchState(m, Date.now());
	const [h, a] = value ?? ['', ''];
	const [msg, setMsg] = useState(''), [busy, setBusy] = useState(false);
	const save = async (thenXi = false) => {
		const hg = goals(h), ag = goals(a);
		if (hg === null || ag === null) { setMsg('Enter both scores, 0 to 20.'); return; }
		setBusy(true);
		const r = await ask<{ ok: boolean; error?: string; model?: string | null }>('/btm/pick', { fixture: m.id, home: hg, away: ag });
		setBusy(false);
		if (!r.ok) { setMsg(r.error || UNREACHABLE); return; }
		setMsg('');
		put({ ...m, pick: [hg, ag], model: (r as { model?: string | null }).model ?? null });
		if (thenXi) onXi();
	};
	const open = state === 'open', played = state === 'done' || state === 'live';
	const when = state === 'done' ? 'Full time' : state === 'live' || state === 'missed' ? 'Kicked off' : state === 'off' ? 'Postponed'
		: <><LocalTime iso={m.kickoff} show="day" /> · <LocalTime iso={m.kickoff} show="time" />{open && ' · Final once locked in'}</>;
	// a stepper touched makes the other side 0; a typed side leaves the other to be typed
	const stepTo = (side: 0 | 1, v: string) => setValue(side === 0 ? [v, a === '' ? '0' : a] : [h === '' ? '0' : h, v]);
	const typeTo = (side: 0 | 1, v: string) => setValue(side === 0 ? [v, a] : [h, v]);
	const ready = goals(h) !== null && goals(a) !== null, form = `btm-form-${m.id}`;
	const sides = { home: CLUB_SHORT[m.home] || home, away: CLUB_SHORT[m.away] || away };
	return <div className="btm-face" data-fixture={m.id}>
		<div className="btm-when">{when}</div>
		<FaceTeams home={m.home} away={m.away} homeName={home} awayName={away} 
			fixed={played ? [m.hg ?? 0, m.ag ?? 0] : m.pick} played={played} steps={open ? { value: [h, a], set: stepTo, ...(typing && { type: typeTo, form }) } : null} />
		{open && <Duel pick={ready ? [goals(h)!, goals(a)!] : null} {...sides} />}
		{m.pick && <Duel pick={m.pick} model={m.model} points={m.points} modelPoints={m.model_points} {...sides} />}
		{!m.pick && !open && <div className="btm-line">No pick{m.model && <> · Model <b>{m.model.replace('-', '–')}</b>{m.model_points != null && <> <span className={`btm-pts p${m.model_points}`}>{pointsText(m.model_points)}</span></>}</>}</div>}
		{(open || state === 'picked') && <form className="btm-face-form" id={form} onSubmit={(e) => { e.preventDefault(); void save(); }}>
			{open && <button type="submit" className="mt-btn btm-lock" disabled={busy || (h === '' && a === '')}>{ready ? `Lock in ${h}–${a}` : h === '' && a === '' ? 'Set your score' : 'Lock in'}</button>}
			{ready && open && !typing ? <button type="button" className="filter-chip btm-do-xi" disabled={busy} onClick={() => void save(true)}>Lock in and do the line-ups</button>
				: <button type="button" className="filter-chip btm-do-xi" aria-expanded={typing ? xiOpen : undefined} aria-label={`${home} v ${away}: ${xiText}`} onClick={onXi}>{xiText}</button>}
		</form>}
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
	</div>;
}


// ---- Line-ups (T-117) ----

// The round's line-ups, for the Line-ups tab and under a match on Scores: asked for once wanted, and
// kept up to date with each XI saved
function useXiRound(want: boolean, asked: number | null, comp: number, onPicked: () => void) {
	const [round, setRound] = useState<XiRound | null>(null);
	useEffect(() => {
		if (!want) return;
		let gone = false;
		setRound(null);
		void ask<XiRound>(`/btm/xi/round?c=${comp}${asked ? `&r=${asked}` : ''}`).then((r) => { if (!gone) setRound(xiRoundNames(r)); });
		return () => { gone = true; };
	}, [want, asked, comp]);
	const saved = (match: number, team: number, pick: XiPlayer[], formation: string | null) => {
		onPicked();
		setRound((x) => x && withXi(x, match, team, pick, formation));
	};
	return { round, saved };
}
type XiSaved = (match: number, team: number, pick: XiPlayer[], formation: string | null) => void;

// Which matches' line-ups are open, by match: once opened they stay drawn, only hidden, so an XI
// half picked isn't lost by putting it away
function useOpenXis() {
	const [shown, setShown] = useState<Record<number, boolean>>({});
	return { shown, set: (id: number, on: boolean) => setShown((x) => ({ ...x, [id]: on })) };
}
const xiButton = (open: boolean, m: XiMatch | undefined) => {
	const n = xisPicked(m);
	return open ? 'Hide line-ups' : n ? `Line-ups: ${n} of 2 picked` : 'Do the line-ups';
};

function XiRoundCard({ asked, comp, step, onPicked }: { asked: number | null; comp: number; step: (by: number) => void; onPicked: () => void }) {
	const { round, saved } = useXiRound(true, asked, comp, onPicked);
	const { shown, set } = useOpenXis();
	if (!round) return <div className="stats-card" id="btm-xi"><div className="stats-label">Line-ups</div><div className="stats-note">Loading…</div></div>;
	if (!round.ok) return <div className="stats-card" id="btm-xi"><div className="stats-label">Line-ups</div>
		<div className="stats-note mt-warn" role="alert">{round.error || UNREACHABLE}</div></div>;
	const n = round.round ?? null;
	const ms = round.matches || [];
	const team = (id: number) => round.teams?.[String(id)] || `Team ${id}`;
	const score = xiRoundScore(ms);
	return <div className="stats-card" id="btm-xi">
		<div className="fpl-filters">
			<span className="stats-label">{n ? `${compName(comp)} round ${n} line-ups` : 'No round to play yet'}</span>
			{n && <span className="fpl-pager">
				<button type="button" className="filter-chip" aria-label="Previous round" disabled={n <= 1} onClick={() => step(-1)}>◀</button>
				<button type="button" className="filter-chip" aria-label="Next round" disabled={n >= compRounds(comp)} onClick={() => step(1)}>▶</button></span>}
		</div>
		{score.xis > 0 && <div className={`btm-total${score.you > score.model ? ' ahead' : ''}`}>
			<div className="btm-head">{score.you > score.model ? `You've beaten the model by ${score.you - score.model}` : score.you === score.model ? 'Level with the model' : `The model leads you by ${score.model - score.you}`}</div>
			<div className="stats-note">Correct starters: you <b>{score.you}</b> · The Model <b>{score.model}</b>, over {score.xis} {score.xis === 1 ? 'XI' : 'XIs'}</div></div>}
		<div className="stats-note">Pick the starting XI of any team you like: a point for each correct starter, against the model's XI. You can change an XI until 90 minutes before kick-off, when the model's is shown.</div>
		<div className="btm-list">
			{ms.length ? ms.map((m) => {
				const can = xiState(m, Date.now()) === 'open', open = can && !!shown[m.id];
				return <div className="xi-match" key={m.id} data-fixture={m.id}>
					<div className="xi-match-head">
						<div className="btm-when"><LocalTime iso={m.kickoff} show="day" /> · <LocalTime iso={m.kickoff} show="time" /></div>
						{can && <button type="button" className="filter-chip xi-open" aria-expanded={open} aria-label={`${team(m.home)} v ${team(m.away)}: ${xiButton(open, m)}`} onClick={(e) => {
							set(m.id, !open);
							// a phone: the match to the top, so both pitches are on the screen
							const box = e.currentTarget.closest('.xi-match');
							if (!open && matchMedia(NARROW).matches) requestAnimationFrame(() => box?.scrollIntoView({ block: 'start' }));
						}}>{xiButton(open, m)}</button>}
					</div>
					<XiTeams m={m} team={team} drawn={can && m.id in shown} open={open} saved={saved} />
				</div>;
			}) : <div className="stats-note">No {compName(comp)} matches listed for this round yet.</div>}
		</div>
	</div>;
}

// A match's two teams, side by side; while picking, a pitch for each, both on the screen at once
// (owner, 2026-12-23), on a phone too
function XiTeams({ m, team, drawn, open, saved }: { m: XiMatch; team: (id: number) => string; drawn: boolean; open: boolean; saved: XiSaved }) {
	return <div className={`xi-teams${open ? ' open' : ''}`}>
		{[m.home, m.away].map((t) => <XiTeam key={t} m={m} teamId={t} name={team(t)} drawn={drawn} open={open} onSaved={(p, f) => saved(m.id, t, p, f)} />)}
	</div>;
}

// The same two pitches under a match on Scores
function ScoreXis({ id, round, team, open, saved }: { id: number; round: XiRound | null; team: (id: number) => string; open: boolean; saved: XiSaved }) {
	const m = round?.matches?.find((x) => x.id === id);
	return <div className="btm-xis" data-xis={id} hidden={!open}>
		{!round ? <div className="stats-note">Loading the line-ups…</div>
			: !round.ok ? <div className="stats-note mt-warn" role="alert">{round.error || UNREACHABLE}</div>
			: !m ? <div className="stats-note">No line-ups to pick for this match yet.</div>
			: <XiTeams m={m} team={team} drawn={xiState(m, Date.now()) === 'open'} open={xiState(m, Date.now()) === 'open'} saved={saved} />}
	</div>;
}

function XiTeam({ m, teamId, name, drawn, open, onSaved }: { m: XiMatch; teamId: number; name: string; drawn: boolean; open: boolean; onSaved: (p: XiPlayer[], formation: string | null) => void }) {
	const side: XiSide = m.sides?.[teamId] || { pick: null, model: null, started: null, mine: null, model_points: null };
	const state = xiState(m, Date.now());
	const started = new Set(side.started || []);
	const list = (who: string, xi: XiPlayer[] | null, cls: string) => <div className={`xi-col ${cls}`}>
		<div className="stats-label">{who}</div>
		{xi ? <ol className="xi-names">{xi.map(([id, nm]) => <li key={id} className={side.started ? (started.has(id) ? 'xi-hit' : 'xi-miss') : undefined}>
			{nm}{side.started && <span className="sr-only">{started.has(id) ? ' (started)' : ' (did not start)'}</span>}</li>)}</ol>
			: <div className="stats-note">{cls === 'xi-mine' ? 'No XI picked' : 'Shown 90 minutes before kick-off'}</div>}
	</div>;
	return <div className="xi-team" data-team={teamId}>
		<div className="xi-head">
			<div className="btm-side"><Crest id={teamId} name={name} href={pageHref('club', teamId)} />
				<span title={name}><span className="nm-full">{name}</span><span className="nm-short">{CLUB_SHORT[teamId] || name}</span></span></div>
			{state === 'open' && !open && side.pick && <span className="btm-pts p1">Picked</span>}
			{state === 'done' && side.mine != null && side.model_points != null && <span className="btm-line"><b>{xiVerdict(side.mine, side.model_points)}</b></span>}
			{state === 'off' && <span className="btm-when">Postponed</span>}
		</div>
		{drawn && state === 'open' && <div hidden={!open}><XiPicker fixture={m.id} teamId={teamId} name={name} saved={(side.pick || []).map((p) => p[0])} savedFormation={side.formation ?? null} onSaved={onSaved} /></div>}
		{state !== 'open' && (side.pick || side.model) && <div className="xi-cols">
			{side.pick && side.formation ? <XiBoard xi={side.pick} formation={side.formation} started={side.started} label="Your XI" /> : list('Your XI', side.pick, 'xi-mine')}
			{list("The model's XI", side.model, 'xi-model')}</div>}
	</div>;
}

// The one leaderboard: the most accurate guesser, not the busiest (owner, 2026-11-30)
function Leaderboard({ n, comp }: { n: number | null; comp: number }) {
	const [which, setWhich] = useState<'season' | 'round'>('season');
	const [t, setT] = useState<Board | null>(null);
	useEffect(() => {
		let gone = false;
		setT(null);
		void ask<Board>(`/btm/board${which === 'round' && n ? `?r=${n}&c=${comp}` : ''}`).then((x) => { if (!gone) setT(x); });
		return () => { gone = true; };
	}, [which, n, comp]);
	const bonus = (teams: number, leagues?: number) => varietyBonus(teams, leagues ?? 1) > 0 && <div className="btm-vs">+{varietyBonus(teams, leagues ?? 1)}%</div>;
	const row = (r: BoardRow, rank: number | null) => <tr key={`${r[0]}-${r[1]}`} className={r[12] ? 'me' : undefined}>
		<td>{rank ?? '–'}</td><td className="fpl-player">{r[1]}</td><td><b>{r[2].toFixed(1)}</b></td>
		<td>{frac(r[3], r[4] * 11)}</td><td>{frac(r[6], r[8])}</td><td>{frac(r[7], r[8])}</td>
		<td className="btm-wide">{r[11]}</td><td className="btm-wide">{r[13] ?? 1}{bonus(r[11], r[13])}</td>
	</tr>;
	// a bot: rated and ranked as a player, quietly tagged; its rule shows on a tap
	const bot = (r: BotRow, rank: number) => <BotLine key={`bot-${r[0]}`} r={r} rank={rank} />;
	const model = (mm: NonNullable<Board['model']>, rank: number | null) => <tr className="model" key="model"><td>{rank ?? ''}</td><td className="fpl-player">The Model</td>
		<td>{mm[6] != null && <b>{mm[6].toFixed(1)}</b>}</td>
		<td>{frac(mm[0], mm[1] * 11)}</td><td>{frac(mm[2], mm[4])}</td><td>{frac(mm[3], mm[4])}</td><td className="btm-wide">{mm[5]}</td>
		<td className="btm-wide">{mm[7] ?? 1}{bonus(mm[5], mm[7])}</td></tr>;
	const shown = t?.top || [];
	const m = t?.model;
	return <div className="stats-card" id="btm-board">
		<div className="fpl-filters"><span className="stats-label">Leaderboard</span>
			<button type="button" className="filter-chip" aria-pressed={which === 'season'} onClick={() => setWhich('season')}>Season</button>
			{n && <button type="button" className="filter-chip" aria-pressed={which === 'round'} onClick={() => setWhich('round')}>{compName(comp)} round {n}</button>}
		</div>
		{!t ? <div className="stats-note">Loading…</div>
			: !t.ok ? <div className="stats-note mt-warn" role="alert">{t.error || UNREACHABLE}</div>
			: <div className="fpl-scroll"><table className="calib-table btm-table btm-board">
				<thead><tr><th>#</th><th>Player</th><th title="Out of 100">Rating</th><th title="Correct starters out of 11 a XI">Starters</th>
					<th title="Exact scores out of matches picked">Exact</th><th title="Right results out of matches picked">Results</th><th className="btm-wide" title="Different teams picked an XI for">Teams</th><th className="btm-wide" title="Leagues played, and the bonus for breadth">Leagues</th></tr></thead>
				<tbody>
					{/* The Model at the top, unnumbered, until it has a rating to be ranked by */}
					{m && m[6] == null && model(m, null)}
					{shown.length || t.bots?.length
						? boardRanks(shown, t.bots || [], m).map((x) => (x.kind === 'bot' ? bot(x.row, x.rank) : x.kind === 'model' ? model(x.row, x.rank) : row(x.row, x.rank)))
						: <tr><td colSpan={8}>No picks scored yet: the table fills as matches are played.</td></tr>}
					{t.me && !shown.some((r) => r[12]) && row(t.me, null)}
				</tbody></table></div>}
		{t?.ok && !!t.players && <div className="stats-note">{t.players} {t.players === 1 ? 'player' : 'players'} with a name. Ties split by correct starters, then results. Everyone is ranked by rating: players, The Model and the bots, which play every match by a fixed rule (tap one to see it).</div>}
	</div>;
}

// A bot's row: a small grey 'bot' after its name, and its rule under it once the name is tapped
function BotLine({ r, rank }: { r: BotRow; rank: number }) {
	const [open, setOpen] = useState(false);
	return <tr className="bot">
		<td>{rank}</td>
		<td className="fpl-player">
			<button type="button" className="btm-bot-name" aria-expanded={open} onClick={() => setOpen(!open)}>{r[0]} <span className="btm-bot">bot</span></button>
			{open && <div className="btm-vs">{r[1]}</div>}
		</td>
		<td><b>{r[2].toFixed(1)}</b></td>
		<td>{frac(r[3], r[4] * 11)}</td><td>{frac(r[6], r[8])}</td><td>{frac(r[7], r[8])}</td><td className="btm-wide">{r[11]}</td>
		<td className="btm-wide">{r[12] ?? 1}{varietyBonus(r[11], r[12] ?? 1) > 0 && <div className="btm-vs">+{varietyBonus(r[11], r[12] ?? 1)}%</div>}</td>
	</tr>;
}

// The rules (owner, 2026-12-10): nobody has to play everything; the rating is accuracy, with a
// little more for accuracy over more teams and leagues. Their own tab since 2026-12-22 (owner: not
// inside the leaderboard).
function Rules() {
	return <div className="stats-card btm-rules" id="btm-rules">
		<div className="stats-label">Rules</div>
		<ul className="stats-note">
			<li>Play as much or as little as you like: you don't have to predict every match, every team or every league. You're rated on how accurate your picks are, not on how many you make.</li>
			<li>A score is final once locked in, and you'll see the model's score straight away. Picks close at kick-off.</li>
			<li>Scores: 3 points for the exact score, 1 for the right result. Line-ups: a point for each correct starter.</li>
			<li>Your rating is the average of your three accuracies (correct starters, exact scores, right results), out of 100. With only a few picks it is pulled toward everyone's average, so one lucky guess can't top the table.</li>
			<li>Accuracy over more teams and leagues scores higher: +1% for each different team you pick an XI for after the first (up to +10%), and +2% for each league you play after the first (up to +6%).</li>
			<li>One table for the season across all four leagues: {COMPS.map((c) => c[1]).join(', ').replace(/, ([^,]*)$/, ' and $1')}. Each league has its own rounds.</li>
			<li>Your name in the table is seen by everyone: rude names aren't allowed, and one that gets through is removed (your picks are kept).</li>
		</ul>
	</div>;
}

// The league being played, kept in the address (?c=40; none for the Premier League)
function useComp(): [number, (c: number) => void] {
	const [comp, setC] = useState<number>(() => compOf(new URLSearchParams(window.location.search).get('c')));
	return [comp, (c) => {
		setC(c);
		const u = new URL(window.location.href);
		if (c === 39) u.searchParams.delete('c'); else u.searchParams.set('c', String(c));
		window.history.replaceState(null, '', u);
	}];
}

function CompSwitch({ comp, setComp }: { comp: number; setComp: (c: number) => void }) {
	return <div className="fpl-filters" id="btm-comp" role="group" aria-label="League">
		<span className="stats-label">League</span>
		{COMPS.map(([c, name]) => <button type="button" key={c} className="filter-chip" aria-pressed={comp === c} onClick={() => setComp(c)}>{name}</button>)}
	</div>;
}

// ---- On a phone (owner, 2026-12-22: a page like this fits one screen): the round as a strip of
// chips, every match at a glance, and one match at a time below it, moved by a swipe, the arrows or
// a chip. Wider screens have a grid of the same cards ----
const NARROW = '(max-width: 640px)';
function useNarrow(): boolean {
	const [narrow, setNarrow] = useState(() => typeof matchMedia === 'function' && matchMedia(NARROW).matches);
	useEffect(() => {
		if (typeof matchMedia !== 'function') return;
		const q = matchMedia(NARROW);
		const f = () => setNarrow(q.matches);
		f();
		q.addEventListener('change', f);
		return () => q.removeEventListener('change', f);
	}, []);
	return narrow;
}

type Chip = { home: string; away: string; mid: string; cls: string };
function Deck({ chips, index, setIndex, label, extra, children }: { chips: Chip[]; index: number; setIndex: (i: number) => void; label: string; extra?: ReactNode; children: ReactNode }) {
	const [press] = useState<{ current: { x: number; y: number; id: number } | null }>(() => ({ current: null }));   // the finger down, for a swipe
	const go = (i: number) => setIndex(Math.max(0, Math.min(chips.length - 1, i)));
	const down = (e: ReactPointerEvent) => { press.current = { x: e.clientX, y: e.clientY, id: e.pointerId }; };
	const up = (e: ReactPointerEvent) => {
		const p = press.current;
		press.current = null;
		if (!p || p.id !== e.pointerId) return;
		const dx = e.clientX - p.x, dy = e.clientY - p.y;
		if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.5) go(index + (dx < 0 ? 1 : -1));
	};
	return <div className="btm-deck">
		<div className="btm-card" onPointerDown={down} onPointerUp={up} onPointerCancel={() => { press.current = null; }}>{children}</div>
		<div className="btm-deck-nav">
			<button type="button" className="filter-chip" aria-label="Previous match" disabled={index <= 0} onClick={() => go(index - 1)}>◀</button>
			<span aria-live="polite">Match {index + 1} of {chips.length}</span>
			{extra}
			<button type="button" className="filter-chip" aria-label="Next match" disabled={index >= chips.length - 1} onClick={() => go(index + 1)}>▶</button>
		</div>
		<ol className={`btm-strip per-${chips.length > 8 || chips.length === 5 ? 5 : chips.length > 6 || chips.length === 4 ? 4 : 3}`} aria-label={label}>
			{chips.map((c, i) => <li key={i}><button type="button" className={`btm-chip ${c.cls}`} aria-current={i === index ? 'true' : undefined}
				aria-label={`${c.home} ${c.mid} ${c.away}`} onClick={() => go(i)}>
				<span>{crestInitials(c.home, true)}</span><b>{c.mid}</b><span>{crestInitials(c.away, true)}</span></button></li>)}
		</ol>
	</div>;
}

// A match's two halves, with the score being set, or large and fixed: the pick once locked in, the
// match's own score once it has kicked off. Set by the steppers, and typed where `type` is given (into `form`, so Enter locks it in)
type Steps = { value: [string, string]; set: (side: 0 | 1, v: string) => void; type?: (side: 0 | 1, v: string) => void; form?: string };
function FaceTeams({ home, away, homeName, awayName, fixed = null, played = false, steps = null }: { home: number; away: number; homeName: string; awayName: string; 
	fixed?: [number, number] | null; played?: boolean; steps?: Steps | null }) {
	const side = (id: number, name: string, at: 0 | 1) => <KitSide id={id} className="btm-face-side">
		<a className="btm-face-name" href={pageHref('club', id)} title={name}>{CLUB_SHORT[id] || name}</a>
		{steps && <Stepper value={steps.value[at]} label={`${name} goals`} set={(v) => steps.set(at, v)} type={steps.type && ((v) => steps.type!(at, v))} form={steps.form} />}
		{fixed && <b className="btm-face-fixed" aria-hidden="true">{fixed[at]}</b>}</KitSide>;
	return <div className="btm-face-teams">{side(home, homeName, 0)}{fixed && played && <span className="sr-only">{fixed[0]}–{fixed[1]}</span>}{side(away, awayName, 1)}</div>;
}
function Stepper({ value, set, label, type, form }: { value: string; set: (v: string) => void; label: string; type?: (v: string) => void; form?: string }) {
	const n = goals(value);
	return <div className="btm-step" role="group" aria-label={label}>
		<button type="button" aria-label={`${label}: one fewer`} disabled={n === 0} onClick={() => set(String(Math.max(0, (n ?? 1) - 1)))}>−</button>
		{type ? <input className={value.length > 1 ? 'two' : undefined} inputMode="numeric" maxLength={2} autoComplete="off" placeholder="0" value={value} form={form} aria-label={label}
			onFocus={(e) => e.currentTarget.select()} onChange={(e) => type(e.currentTarget.value)} />
			: <output className={n === null ? 'unset' : undefined} aria-live="polite">{n ?? 0}</output>}
		<button type="button" aria-label={`${label}: one more`} disabled={n === 20} onClick={() => set(String(Math.min(20, (n ?? 0) + 1)))}>+</button>
	</div>;
}
