// What the three fantasy pages share: the note anyone but the owner sees, a player's cell in their
// tables, and the first column that stays put as a table scrolls sideways
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { shortName } from '../../../web/src/lib/club.ts';
import { kitColours } from '../../../web/src/lib/fantasy.ts';
import { crestHue, crestInitials } from '../../../web/src/lib/site.ts';
import { pageHref } from '../../../web/src/lib/menu.ts';
import type { Owner } from './owner.ts';

// What an owner-only part shows anyone else: a short why, and a way to sign in (OwnerGate.svelte).
// The sign-in link opens the account box (AccountBox.tsx), or the account page before scripts run.
export function OwnerGate({ owner, label, signedIn, why = "it's built on FPL's own data (prices, positions, availability and gameweeks), which FPL's terms don't allow us to republish" }:
	{ owner: Owner; label: string; signedIn: boolean; why?: string }) {
	return <>
		<div className="stats-label">{label}</div>
		{signedIn && (owner.status === 'idle' || owner.status === 'busy')
			? <div className="stats-note">Loading…</div>
			: <>
				<div className="stats-note">Shown to the site owner only: {why}.</div>
				{!signedIn && <div className="mt-lock"><a role="button" className="mt-btn owner-signin" href="/account?view=signin">Sign in</a></div>}
				{owner.error && signedIn && <div className="stats-note mt-warn" role="alert">{owner.error}</div>}
			</>}
	</>;
}

// A player's cell in a fantasy table (FantasyWho.svelte): a circle in his club's home shirt colour
// with the club's initials as on its badge across the site (MU, NF; ARS for a one-word name) (a link to the club's page), then his surname (full name on hover, a link
// where he has a page here) and any doubt over him; below, `meta` (position, price) then his
// match, or his club. Without kit colours the circle takes the club's own shade.
export function FantasyWho({ owner, id, name, team, teamName, kit, tag, line, meta }:
	{ owner: Owner; id: number; name: string; team: number; teamName: string; kit?: [string, string | null] | null; tag: { text: string; title: string } | null; line: string; meta: ReactNode }) {
	const colours = kitColours(kit);
	// colours as custom properties set from script: the security policy forbids inline styles (XiPitch.tsx does the same)
	const paint = useCallback((el: HTMLElement | null) => {
		if (el && colours) { el.style.setProperty('--kit', colours.shirt); el.style.setProperty('--kit2', colours.text); }
	}, [colours?.shirt, colours?.text]); // eslint-disable-line react-hooks/exhaustive-deps
	return <td className="fpl-player"><div className="fpl-who"><span className="fpl-face">
		<a ref={paint} className={`fpl-club crest-h${crestHue(team)}${colours ? ' kit' : ''}`} href={pageHref('club', team)} title={teamName} aria-label={teamName}><b>{crestInitials(teamName, true)}</b></a></span>
		<div className="fpl-name"><div className="fpl-line"><span className="fpl-nm" title={name}>{owner.known.get(id) ? <a className="player-link" href={pageHref('player', id)}>{shortName(name)}</a> : shortName(name)}</span>{tag && <>{' '}<span className="bet-tag warn" title={tag.title}>{tag.text}</span></>}</div>
			<div className="fpl-match">{meta}{' · '}{line}</div></div></div></td>;
}

// The first column's width, for the second to stick beside it (frozenColumns in actions.ts)
export function useFrozenColumns() {
	return useCallback((table: HTMLTableElement | null) => {
		if (!table) return;
		const set = () => { const first = table.tHead?.rows[0]?.cells[0]; if (first) table.style.setProperty('--fz2', `${first.getBoundingClientRect().width}px`); };
		set();
		const watch = new ResizeObserver(set);
		watch.observe(table);
		return () => watch.disconnect();
	}, []);
}

// A choice on a fantasy page (its tab, filters, gameweek) kept for this tab's visit, so a player's
// page's Back link (site.js) returns to the page as it was left
export function useKept<T>(key: string, initial: T): [T, (v: T | ((x: T) => T)) => void] {
	const [v, setV] = useState<T>(() => {
		try { const s = sessionStorage.getItem(`fc.kept:${key}`); return s === null ? initial : JSON.parse(s) as T; } catch { return initial; }
	});
	useEffect(() => { try { sessionStorage.setItem(`fc.kept:${key}`, JSON.stringify(v)); } catch { /* kept until the page closes */ } }, [key, v]);
	return [v, setV];
}

// Where the page and its tables were scrolled to (the site scrolls #main, not the window; an app
// page's tables scroll themselves), noted on leaving and put back once the page has drawn (ready)
const scrollBoxes = () => [document.getElementById('main'), ...document.querySelectorAll<HTMLElement>('.fx-pane[data-on] .fpl-scroll')];
export function useKeptScroll(key: string, ready: boolean) {
	const done = useRef(false);
	useEffect(() => {
		const save = () => { try { sessionStorage.setItem(`fc.scroll:${key}`, JSON.stringify(scrollBoxes().map((b) => b?.scrollTop ?? 0))); } catch { /* not kept */ } };
		addEventListener('pagehide', save);
		return () => removeEventListener('pagehide', save);
	}, [key]);
	useEffect(() => {
		if (!ready || done.current) return;
		done.current = true;
		let tops: number[] = [];
		try { tops = JSON.parse(sessionStorage.getItem(`fc.scroll:${key}`) || '[]') as number[]; } catch { return; }
		requestAnimationFrame(() => {
			scrollBoxes().forEach((b, i) => { if (b && tops[i]) b.scrollTop = tops[i]; });
		});
	}, [key, ready]);
}

// "Sat 10 Oct", in the browser's own zone, as the Svelte pages write a gameweek's day
export const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });

// A table that scrolls sideways on a narrow screen
export const Scroll = ({ children }: { children: ReactNode }) =>
	<div className="fpl-scroll" tabIndex={0} role="group" aria-label="Table: scrolls sideways">{children}</div>;

// ---- one screen on a phone (app pages: ViewData["AppPage"]) ----
// A page's parts become panes: a row of segments picks the one shown on a phone (at most 640px wide),
// the rest wait behind it. On a wider screen the segments are hidden and every pane shows, one under
// another, as before. Pane: a part of the page; on a phone only the chosen one, filling the screen.
export function Segments<K extends string>({ tabs, value, onChange, label }: { tabs: readonly (readonly [K, string])[]; value: K; onChange: (k: K) => void; label: string }) {
	return <div className="fx-seg" role="tablist" aria-label={label}>
		{tabs.map(([k, text]) => <button key={k} type="button" role="tab" aria-selected={value === k} onClick={() => onChange(k)}>{text}</button>)}
	</div>;
}
export const Pane = ({ on, name, className, children }: { on: boolean; name: string; className?: string; children: ReactNode }) =>
	<div className={`fx-pane${className ? ' ' + className : ''}`} data-pane={name} data-on={on || undefined} role="tabpanel">{children}</div>;

// A sheet that slides up from the foot of the screen (a box in the middle on a wide one): Escape,
// the close button or a tap outside it closes it
export function Sheet({ label, onClose, children, head }: { label: string; onClose: () => void; children: ReactNode; head?: ReactNode }) {
	const box = useRef<HTMLDivElement>(null);
	const close = useRef(onClose);
	close.current = onClose;
	useEffect(() => {
		const before = document.activeElement as HTMLElement | null;
		box.current?.focus();
		const key = (e: KeyboardEvent) => { if (e.key === 'Escape') close.current(); };
		window.addEventListener('keydown', key);
		return () => { window.removeEventListener('keydown', key); before?.focus?.(); };
	}, []);
	return <>
		<div className="fx-sheet-back" onClick={onClose} aria-hidden="true" />
		<div ref={box} className="fx-sheet" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1}>
			<div className="fx-sheet-head">
				<div className="fx-sheet-title">{head ?? label}</div>
				<button type="button" className="fx-sheet-close" aria-label="Close" onClick={onClose}>×</button>
			</div>
			<div className="fx-sheet-body">{children}</div>
		</div>
	</>;
}

// A phone (the width at which an app page is one screen): for parts that sit in a different place there
const PHONE = '(max-width: 640px)';
export function usePhone() {
	const [phone, setPhone] = useState(() => typeof matchMedia === 'function' && matchMedia(PHONE).matches);
	useEffect(() => {
		if (typeof matchMedia !== 'function') return;
		const q = matchMedia(PHONE), f = () => setPhone(q.matches);
		f();
		q.addEventListener('change', f);
		return () => q.removeEventListener('change', f);
	}, []);
	return phone;
}
