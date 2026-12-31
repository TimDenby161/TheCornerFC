import { describe, expect, it } from 'vitest';
import { flow, happens, needsWindow, nextWindow, steps, windowBrief, windowLabel } from './windows.ts';

const day = (text: string) => new Date(text + 'T12:00:00');

describe('transfer windows', () => {
	it('finds the window open now, else the next one', () => {
		expect(['2026-12-31', '2027-01-20', '2027-02-02', '2027-02-03', '2027-06-30', '2027-08-20', '2027-09-02'].map(d => nextWindow(day(d))))
			.toEqual([2026.5, 2026.5, 2026.5, 2027, 2027, 2027, 2027.5]);
	});
	it('steps from today through every window of five seasons', () => {
		const list = steps(day('2026-12-31'), 2026, 5);
		expect(list[0]).toEqual({ at: 2026, today: true });
		expect(list.slice(1).map(s => windowBrief(s.at))).toEqual(['Jan 27', 'Summer 27', 'Jan 28', 'Summer 28', 'Jan 29', 'Summer 29', 'Jan 30', 'Summer 30']);
		expect(windowLabel(2026.5)).toBe('January 2027');
	});
	it('counts who comes and goes, without noughts', () => {
		expect([flow(1, 4), flow(0, 4), flow(2, 0), flow(0, 0)]).toEqual(['+1 −4', '−4', '+2', '']);
	});
	it('makes a move in its own window, or the next one if that has closed', () => {
		expect(happens({ move: 'Sell', start: 2026 }, 2026, 2026.5)).toBe(2026.5);
		expect(happens({ move: 'Sell' }, 2026, 2026.5)).toBe(2026.5);
		expect(happens({ move: 'Sell', start: 2028 }, 2026, 2026.5)).toBe(2028);
		expect([needsWindow({ move: 'Sell' }), needsWindow({ move: 'Renew' }), needsWindow({ position: 'CB' }), needsWindow()]).toEqual([true, false, false, false]);
	});
});
