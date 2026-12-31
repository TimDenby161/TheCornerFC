// The Club Planner's transfer windows. A club can change its squad twice a season, in January and in
// the summer, so the plan moves a window at a time. A step in time is a number: 2027 is the summer
// window before 2027/28, and 2026.5 the January window in the middle of 2026/27. A saved plan keeps
// the same numbers as each move's start.
import type { Change } from './plan.ts';

export type Step = { at: number; today?: boolean };

const calendarYear = (at: number) => at % 1 ? Math.floor(at) + 1 : at;
// "January 2027", "August 2027": the summer window by the month it closes in (owner, 2026-12-31)
export const windowLabel = (at: number) => (at % 1 ? 'January ' : 'August ') + calendarYear(at);
// "Jan 27", "Aug 27", on a button
export const windowBrief = (at: number) => (at % 1 ? 'Jan ' : 'Aug ') + String(calendarYear(at)).slice(2);

// The next window a move can be made in, or the one open now. Leagues close theirs a few days apart:
// these are about when England's do.
export function nextWindow(date: Date): number {
	const year = date.getFullYear(), day = (date.getMonth() + 1) * 100 + date.getDate();
	return day <= 202 ? year - 0.5 : day <= 901 ? year : year + 0.5;
}

// Today's squad, then each window to the last season's summer. current: the July this season began.
export function steps(date: Date, current: number, seasons: number): Step[] {
	const list: Step[] = [{ at: current, today: true }];
	for (let at = nextWindow(date); at < current + seasons - 0.5; at += 0.5) list.push({ at });
	return list;
}

// "1 in, 4 out"
export const flow = (come: number, go: number) => [come && come + ' in', go && go + ' out'].filter(Boolean).join(', ');
// A sale, a loan or a signing needs a window; a new deal doesn't. A loan made permanent has no
// `added`: it follows the end of the loan.
export const needsWindow = (change?: Change) => !!change && (!!change.added || change.move === 'Sell' || change.move === 'Release' || change.move === 'Loan out');
// The window a planned move happens in: never one that has closed
export const happens = (change: Change, current: number, first: number) => Math.max(change.start ?? current, first);
