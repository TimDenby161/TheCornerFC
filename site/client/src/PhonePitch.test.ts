import { describe, expect, it } from 'vitest';
import { layout, surname } from './PhonePitch.tsx';

describe('phone pitch', () => {
	it('keeps a surname with its particle', () => {
		expect(surname('Virgil van Dijk')).toBe('van Dijk');
		expect(surname('de Ligt')).toBe('de Ligt');
		expect(surname('Harry Kane')).toBe('Kane');
		expect(surname('Casemiro')).toBe('Casemiro');
	});
	it('stands four strikers two by two, and three in one column', () => {
		const at = (count: number) => layout(359, 461, [[{ role: 'GK', count: 3 }], [{ role: 'CB', count: 4 }], [{ role: 'ST', count }]]).bands[2][0];
		expect(at(4)).toMatchObject({ cols: 2, rows: 2 });
		expect(at(5)).toMatchObject({ cols: 2, rows: 3 });
		expect(at(3)).toMatchObject({ cols: 1, rows: 3 });
	});
	it('fits a 32-man squad on an iPhone SE pitch, never wider than the screen', () => {
		const bands = [[{ role: 'ST', count: 4 }], [{ role: 'LW', count: 4 }, { role: 'AM', count: 1 }, { role: 'RW', count: 2 }], [{ role: 'CM', count: 6 }],
			[{ role: 'LWB', count: 1 }, { role: 'LB', count: 1 }, { role: 'CB', count: 8 }, { role: 'RB', count: 2 }], [{ role: 'GK', count: 4 }]];
		const fit = layout(359, 461, bands);
		expect(fit.h).toBeGreaterThanOrEqual(30);
		expect(fit.w).toBeGreaterThanOrEqual(56);
		for (const band of fit.bands) {
			const cols = band.reduce((a, g) => a + g.cols, 0);
			expect(cols * fit.w + (cols - 1) * 4 + (band.length - 1) * 4).toBeLessThanOrEqual(359 - 16);
		}
	});
});
