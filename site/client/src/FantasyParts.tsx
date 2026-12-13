// What the three fantasy pages share: the note anyone but the owner sees, a player's cell in their
// tables, and the first column that stays put as a table scrolls sideways
import { useCallback, type ReactNode } from 'react';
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

// "Sat 10 Oct", in the browser's own zone, as the Svelte pages write a gameweek's day
export const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });

// A table that scrolls sideways on a narrow screen
export const Scroll = ({ children }: { children: ReactNode }) =>
	<div className="fpl-scroll" tabIndex={0} role="group" aria-label="Table: scrolls sideways">{children}</div>;
