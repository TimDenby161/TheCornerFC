import { describe, expect, it } from 'vitest';
import { kitStyle } from './Crest.tsx';

describe('kitStyle', () => {
	it('gives the shirt and number colours', () => {
		expect(kitStyle('ef0107,ffffff')).toEqual({ '--kit': '#ef0107', '--kit2': '#ffffff' });
	});
	it('gives nothing for a missing or bad kit', () => {
		expect(kitStyle(undefined)).toBeUndefined();
		expect(kitStyle('ef0107')).toBeUndefined();
		expect(kitStyle('red,white')).toBeUndefined();
	});
});
