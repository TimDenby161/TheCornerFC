import { describe, expect, it } from 'vitest';
import { needs } from './SquadPitch.tsx';

describe('needs', () => {
	it('counts a 4-3-3 with one winger a side', () => {
		expect(needs('4-3-3')).toEqual({ GK: 1, LB: 1, CB: 2, RB: 1, CM: 3, LW: 1, ST: 1, RW: 1 });
	});
	it('makes the wide midfielders of a back three wing-backs', () => {
		expect(needs('3-4-3')).toEqual({ GK: 1, CB: 3, LWB: 1, CM: 2, RWB: 1, LW: 1, ST: 1, RW: 1 });
		expect(needs('3-4-2-1')).toMatchObject({ LWB: 1, RWB: 1, AM: 2, ST: 1 });
	});
	it('counts holding midfielders with central ones', () => {
		expect(needs('4-2-3-1')).toEqual({ GK: 1, LB: 1, CB: 2, RB: 1, CM: 2, LW: 1, AM: 1, RW: 1, ST: 1 });
	});
	it('keeps wide midfielders in a flat four', () => {
		expect(needs('4-4-2')).toMatchObject({ LM: 1, CM: 2, RM: 1, ST: 2 });
		expect(needs('4-4-1-1')).toMatchObject({ LM: 1, RM: 1, AM: 1, ST: 1 });
	});
});
