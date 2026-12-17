import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { createRoot } from 'react-dom/client';
import { rankTier, shortName } from '../../../web/src/lib/club.ts';
import type { DetailSection } from '../../../web/src/lib/matchDetail.ts';
import { DetailSections } from './DetailSections.tsx';
import { fitNames } from './fit.ts';
import { loadStarts, type StartsAnswer } from './starts.ts';
import { lines, slot, tier } from './pitchRows.ts';

// What opens from a match card (MatchCard.svelte): its line-ups, its model detail and how the
// prediction did, each in the place the server left for them ([data-card-panels]), and both clubs'
// expected squads beside their names once the card comes into view. The card itself is the
// server's; this adds what it asks /match/<id>/... for.

// a starter on the smaller pitch: his Ability, name, and his chance of starting or, once the
// match is played, whether the model named him and its pick instead
type Small = { id: number; name: string; role: string; rank: number | null; predicted: boolean | null; instead: { id: number; name: string; rank: number | null } | null; pct: number | null };
export type Side = { name: string; team: number | null; rating: string; ranks: boolean; small: Small[] | null; starts: boolean; note: string; score: { hits: number; of: number; cls: string } | null };
const MatchLeaders = lazy(() => import('./MatchLeaders.tsx'));
type Lineups = { forecast?: 'fpl' | 'efl'; locked?: boolean; sides?: Side[]; marked?: boolean; note?: string };
type Detail = { locked?: boolean; sections?: DetailSection[]; notes?: string[] };
type Squad = { attack: number; defence: number; strength: number; recent: number | null; trend: string };
type Rating = { score: number; label: string; factors: { label: string; weight: string; score: number | null }[] };

const get = async <T,>(id: number, part: string): Promise<T | null> => {
	try { const r = await fetch(`/match/${id}/${part}`); return r.ok ? await r.json() : null; } catch { return null; }
};
const Subscriber = () => <a className="link-btn" href="/account?view=subscribe">What subscribers get</a>;

// Which card has a panel open (its line-ups or its model detail). One card at a time in a list:
// opening one closes the last.
type Open = { id: number | null; lineups: boolean; why: boolean };
let open: Open = { id: null, lineups: false, why: false };
const listeners = new Set<() => void>();
function toggle(id: number, part: 'lineups' | 'why') {
	open = open.id !== id ? { id, lineups: false, why: false } : { ...open };
	open[part] = !open[part];
	for (const l of listeners) l();
}
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const useOpen = () => useSyncExternalStore(subscribe, () => open);

// Both clubs' elevens drawn as Predicted line-ups draws them (owner 2026-12-14): a row for each line
// of the formation, the two pitches' rows level, each box the player's Ability over his name, then
// his chance of starting for a match to come, or ringed green or red against the prediction with
// the model's pick under a miss once it is played
const Ab = ({ v, ranks }: { v: number | null; ranks: boolean }) => ranks ? <span className={`sp-ab rk-${rankTier(v ?? 0)}`}>{v == null ? '–' : Math.round(v)}</span> : null;
const pctOf = (p: number | null | undefined) => (p == null ? null : Math.round(p * 100));
function SmallPitch({ xi, rows, ranks, starts }: { xi: Small[]; rows: number; ranks: boolean; starts: StartsAnswer | null }) {
	const chance = new Map<number, number | null>();
	for (const r of starts?.ok ? starts.rows : []) if (r.pid != null && !chance.has(r.pid)) chance.set(r.pid, pctOf(r.start));
	const drawn = lines(xi, (s) => s.role);
	const marked = xi.some((s) => s.predicted != null);
	const pitch = useRef<HTMLDivElement>(null);
	useLayoutEffect(() => {
		const root = pitch.current;
		if (!root) return;
		fitNames(root);
		const watch = new ResizeObserver(() => fitNames(root));
		watch.observe(root);
		return () => watch.disconnect();
	}, [xi, starts]);
	return <div ref={pitch} className={`sp-pitch sp-rows-${rows}`} data-fit={marked ? '' : undefined}>
		<svg className="match-markings" aria-hidden="true" viewBox="0 0 340 340" preserveAspectRatio="none">
			<rect x="6" y="5" width="328" height="330" />
			<path d="M6 170H334M78 5V64H262V5M128 5V27H212V5M78 335V276H262V335M128 335V313H212V335" />
			<circle cx="170" cy="170" r="40" /><circle cx="170" cy="170" r="2" />
		</svg>
		{drawn.map((line, i) => <div key={i} className={`sp-line sp-slot-${slot(i, drawn.length, rows)}`}>
			{line.map((s) => {
				const pct = s.pct ?? chance.get(s.id) ?? null;
				const verdict = s.predicted === true ? ' · predicted' : s.predicted === false ? ' · not predicted' : '';
				return <div key={s.id} className="sp-spot">
					<a className={`sp-box${s.predicted === true ? ' sp-hit' : s.predicted === false ? ' sp-miss' : ''}`} href={`/player/${s.id}`}
						title={`${s.name} · ${s.role}${ranks && s.rank != null ? ` · Ability ${Math.round(s.rank)}` : ''}${pct != null ? ` · ${pct}% to start` : ''}${verdict}`}>
						<span className="sp-top"><Ab v={s.rank} ranks={ranks} /><span className="sp-name">{shortName(s.name)}</span></span>
						{pct != null && s.predicted == null && <span className={`sp-pct sc-${tier(pct)}`}>{pct}%</span>}
					</a>
					{s.instead && <a className="sp-alt sp-pick" href={`/player/${s.instead.id}`} title={`The model picked ${s.instead.name} here`}>
						<Ab v={s.instead.rank} ranks={ranks} /><span className="sp-name">{shortName(s.instead.name)}</span></a>}
				</div>;
			})}
		</div>)}
	</div>;
}

function LineupsPanel({ id, finished }: { id: number; finished: boolean }) {
	// a line-up can change before kick-off, so it is asked for afresh each time it is opened
	const [d, setD] = useState<Lineups | null | 'loading'>('loading');
	const [starts, setStarts] = useState<StartsAnswer | null>(null);
	useEffect(() => { let live = true; get<Lineups>(id, 'lineups').then((x) => live && setD(x)); return () => { live = false; }; }, [id]);
	// the chances of starting, signed in, for a stored prediction (one question a page, /fantasy/starts)
	const ask = d && d !== 'loading' && (d.sides || []).some((s) => s.starts);
	useEffect(() => { let live = true; if (ask) void loadStarts().then((a) => live && setStarts(a)); return () => { live = false; }; }, [ask]);
	const sides = d && d !== 'loading' ? d.sides || [] : [];
	const panel = useRef<HTMLDivElement>(null);
	const [wide, setWide] = useState(false);
	useLayoutEffect(() => {
		const el = panel.current;
		if (!el?.closest('#matches-list, .match-page')) return;
		const observer = new ResizeObserver(([entry]) => setWide(entry.contentRect.width >= 640 && window.innerWidth >= 760));
		observer.observe(el);
		return () => observer.disconnect();
	}, []);
	// both pitches share their rows: as many as the side with more lines, 3 to 6
	const rows = Math.min(6, Math.max(3, ...sides.map((s) => (s.small ? lines(s.small, (p) => p.role).length : 0))));
	return (
		<div className="fixture-lineup-panel" ref={panel}>
			{d === 'loading' ? <div className="empty-state">Loading {finished ? 'actual line-ups' : 'predicted line-ups'}…</div>
				: !d ? <div className="empty-state">Couldn't load the line-ups. Try again in a moment.</div>
				: d.locked ? <p className="plx-locked"><span aria-hidden="true">🔒</span> Both predicted elevens are for subscribers. <Subscriber /></p>
				: <>
					{d.marked && <div className="xi-legend plx-legend"><span><i className="xi-key xi-hit"></i>Predicted to start</span><span><i className="xi-key xi-miss"></i>Not predicted, with the model's pick under him</span></div>}
					<div className={wide ? 'plx-sides match-wide' : 'plx-sides'}>
						{wide && sides.length === 2 && sides.every((s) => s.small?.length) &&
							<Suspense fallback={null}><MatchLeaders sides={sides} source={d.forecast} /></Suspense>}
						{sides.map((s) => (
							<div key={s.name} className="plx-side">
								<p className="plx-club">{s.team != null ? <a href={`/club/${s.team}`}>{s.name}</a> : <span>{s.name}</span>}
									{s.rating && <span className="plx-rating">{s.rating}</span>}
									{s.score && <span className={`xi-score xi-score-${s.score.cls}`} title="Starters the model predicted">{s.score.hits}/{s.score.of}</span>}</p>
								{s.small ? <SmallPitch xi={s.small} rows={rows} ranks={s.ranks} starts={starts} /> : <p className="plx-none">{s.note}</p>}
							</div>
						))}
					</div>
					{d.note && <div className="page-note">{d.note}</div>}
				</>}
		</div>
	);
}

// the model's detail is asked for once, the first time it is opened
const details = new Map<number, Promise<Detail | null>>();
function DetailPanel({ id }: { id: number }) {
	const [d, setD] = useState<Detail | null | 'loading'>('loading');
	useEffect(() => {
		let live = true;
		if (!details.has(id)) details.set(id, get<Detail>(id, 'detail'));
		details.get(id)!.then((x) => live && setD(x));
		return () => { live = false; };
	}, [id]);
	return (
		<div className="why-detail">
			{d === 'loading' ? <div className="why-note">Loading…</div>
				: !d ? <div className="why-note">Couldn't load the model detail. Try again in a moment.</div>
				: d.locked ? <div className="why-note">The model's detail is for subscribers. <Subscriber /></div>
				: <DetailSections sections={d.sections || []} notes={d.notes || []} />}
		</div>
	);
}

function CardPanels({ id, finished, rating, card }: { id: number; finished: boolean; rating: Rating | null; card: HTMLElement }) {
	const now = useOpen();
	const lineups = now.id === id && now.lineups, why = now.id === id && now.why;
	const [rated, setRated] = useState(false);
	// the server's buttons say whether their panel is open
	useEffect(() => {
		card.querySelector('.lineup-toggle')?.setAttribute('aria-expanded', String(lineups));
		card.querySelector('.why-toggle')?.setAttribute('aria-expanded', String(why));
	}, [card, lineups, why]);
	useEffect(() => {
		const badge = card.querySelector('.rating-badge');
		if (!badge) return;
		badge.setAttribute('aria-expanded', String(rated));
		const flip = () => setRated((r) => !r);
		badge.addEventListener('click', flip);
		return () => badge.removeEventListener('click', flip);
	}, [card, rated]);
	return (
		<>
			{lineups && <LineupsPanel id={id} finished={finished} />}
			{why && <DetailPanel id={id} />}
			{rating && rated && (
				<div className="rating-detail">
					<div className="factor"><span className="factor-name">Overall</span><span className="factor-score">{rating.score}/5 {rating.label}</span></div>
					{rating.factors.map((f) => (
						<div className="factor" key={f.label}><span className="factor-name">{f.label} <span className="factor-weight">{f.weight}</span></span><span className="factor-score">{f.score}/5</span></div>
					))}
				</div>
			)}
		</>
	);
}

// Both clubs' expected squads, beside their names (MatchHead.svelte): worked out from expected
// minutes, not a model input
function squadBadges(card: HTMLElement, squads: { home: Squad; away: Squad }) {
	const badge = (icon: string, value: number, label: string, cls = '') => {
		const b = document.createElement('span');
		b.className = `squad-badge ${cls}`.trim();
		b.title = `${label}: ${value}`;
		const ico = document.createElement('span');
		ico.className = 'ico';
		ico.textContent = icon;
		b.append(ico, String(value));
		return b;
	};
	const note = 'estimated on this page from expected minutes; not a model input';
	const [home, away] = card.querySelectorAll<HTMLElement>('.match-team');
	for (const [team, q, isHome] of [[home, squads.home, true], [away, squads.away, false]] as const) {
		if (!team) continue;
		const names = document.createElement('span');
		names.className = 'team-squad-badges';
		names.append(badge('🛡️', q.defence, `Defence (${note})`), badge('⚔️', q.attack, `Attack (${note})`));
		team.querySelector('.mt-name')?.append(names);
		const overall = document.createElement('span');
		overall.append(badge('⚽', q.strength, `Overall squad rating (${note})${q.recent == null ? '' : `; recent starting XIs ${q.recent}`}`, q.trend));
		const ranks = team.querySelector('.score-badges');
		if (isHome) ranks?.append(overall); else ranks?.prepend(overall);
	}
}

export function matchCards() {
	for (const card of document.querySelectorAll<HTMLElement>('.match-card[data-fixture]')) {
		const id = Number(card.dataset.fixture);
		const slot = card.querySelector<HTMLElement>(':scope > [data-card-panels]');
		// a match's own page: its line-ups and model detail open from the start
		if (slot && card.dataset.open === '1')
			open = { id, lineups: !!card.querySelector('.lineup-toggle'), why: !!card.querySelector('.why-toggle') };
		if (slot) {
			const data = slot.querySelector(':scope > script[type="application/json"]');
			const rating: Rating | null = data ? JSON.parse(data.textContent || 'null') : null;
			slot.hidden = false;
			createRoot(slot).render(<CardPanels id={id} finished={card.dataset.finished === '1'} rating={rating} card={card} />);
			card.querySelector('.lineup-toggle')?.addEventListener('click', () => toggle(id, 'lineups'));
			card.querySelector('.why-toggle')?.addEventListener('click', () => toggle(id, 'why'));
			// a card opens its line-ups wherever on it the click lands (not on a link or a button)
			if (card.dataset.lineups === '1')
				card.addEventListener('click', (e) => {
					if ((e.target as HTMLElement).closest('a, button, .fixture-lineup-panel, .why-detail, .rating-detail')) return;
					toggle(id, 'lineups');
				});
		}
		// the expected squads: once, when the card first comes into view
		if (card.dataset.squads === '1' && 'IntersectionObserver' in window) {
			const seen = new IntersectionObserver(async (entries) => {
				if (!entries.some((e) => e.isIntersecting)) return;
				seen.disconnect();
				const squads = await get<{ home: Squad; away: Squad } | null>(id, 'squads');
				if (squads) squadBadges(card, squads);
			}, { rootMargin: '200px' });
			seen.observe(card);
		}
	}
}
