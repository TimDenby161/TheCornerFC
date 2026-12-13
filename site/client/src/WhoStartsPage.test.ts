import { describe, expect, it } from 'vitest';
import { pct, shown, verdict, type StartRow } from './WhoStartsPage.tsx';

const row = (name: string, position: string, start: number | null, team = 'Arsenal'): StartRow =>
	({ name, team, short: team.slice(0, 3).toUpperCase(), opponent: 'Leeds', home: true, position, start, sixty: start, minutes: 80, points: 5, news: null });

describe('Who starts', () => {
	const rows = [row('Saka', 'M', 0.95), row('Gvardiol', 'D', 0.6, 'Manchester City'), row('Locked', 'F', null)];
	it('keeps every row, locked ones too, in the order given', () => {
		expect(shown(rows, '', false, '').map((r) => r.name)).toEqual(['Saka', 'Gvardiol', 'Locked']);
	});
	it('narrows by position, doubts and search', () => {
		expect(shown(rows, 'D', false, '').map((r) => r.name)).toEqual(['Gvardiol']);
		expect(shown(rows, '', true, '').map((r) => r.name)).toEqual(['Gvardiol']);
		expect(shown(rows, '', false, 'city').map((r) => r.name)).toEqual(['Gvardiol']);
	});
	it('words the chance', () => {
		expect(pct(0.954)).toBe('95%');
		expect(pct(null)).toBe('');
		expect(verdict(0.9)).toBe('Likely');
		expect(verdict(0.6)).toBe('Rotation risk');
		expect(verdict(0.2)).toBe('Unlikely');
	});
});
