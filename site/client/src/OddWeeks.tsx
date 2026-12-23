// The blank and double gameweeks ahead: which clubs have no match, or two, and how likely each is.
// Confirmed ones come from the fixtures, likely ones from our own look at the cups (double_gameweeks.py)
import { Fragment } from 'react';
import { codeOf, oddWeeks, type PredDoc } from '../../../web/src/lib/fantasy.ts';

const LEAST = 0.25;   // the chance a club is named from (every likely match counts in the points, however small)
const SHOWN = 10;     // clubs named a line; the rest are counted

export function OddWeeks({ d, upTo = Infinity }: { d: PredDoc; upTo?: number }) {
	const weeks = oddWeeks(d, LEAST).filter((w) => w.gw <= upTo);
	if (!weeks.length) return null;
	const clubs = (list: [number, number][]) => <span className="odd-clubs">{list.slice(0, SHOWN).map(([t, p]) =>
		<Fragment key={t}><span className="odd-club"><b>{codeOf(d, t)}</b> {p >= 0.995 ? '✓' : `${Math.round(100 * p)}%`}</span>{' '}</Fragment>)}
		{list.length > SHOWN && <span className="odd-more">+{list.length - SHOWN}</span>}</span>;
	const line = (gw: number, kind: 'Blank' | 'Double', list: [number, number][]) => list.length > 0 &&
		<li key={kind + gw} className={kind.toLowerCase()}><span className="odd-gw">GW{gw}</span><span className="odd-kind">{kind}</span>{clubs(list)}</li>;
	return <details className="mt-details odd-weeks"><summary>Blanks and doubles: {weeks.map((w) => `GW${w.gw}`).join(', ')}</summary>
		<ul>{weeks.map((w) => <Fragment key={w.gw}>{line(w.gw, 'Blank', w.blanks)}{line(w.gw, 'Double', w.doubles)}</Fragment>)}</ul>
		<div className="stats-note">A blank is no match that week, a double is two. ✓ is confirmed; a % is our own estimate (25% or more shown), from how far each club should go in the cups and which midweeks are free.</div>
	</details>;
}
