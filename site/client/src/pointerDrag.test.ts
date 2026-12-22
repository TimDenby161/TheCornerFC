import { describe, expect, it, vi } from 'vitest';
import { DRAG, DragSession, edgeSpeed, pressState, zoneOf, type DragEnv } from './pointerDrag.ts';

// a drop zone, enough of an element for the session: closest, dataset and attributes
function zone(name: string) {
	const attrs: Record<string, string> = {};
	const z = {
		dataset: { drop: name },
		attrs,
		setAttribute: (k: string, v: string) => { attrs[k] = v; },
		removeAttribute: (k: string) => { delete attrs[k]; },
		closest: (sel: string) => (sel === '[data-drop]' ? z : null)
	};
	return z;
}

function harness(kind: 'touch' | 'mouse', at: (x: number, y: number) => unknown = () => null) {
	const listeners = new Map<string, (e: never) => void>();
	const timers: (() => void)[] = [];
	const log: string[] = [];
	let ghost = 0;
	const env: DragEnv = {
		elementFromPoint: (x, y) => at(x, y) as Element | null,
		listen: (type, fn) => { listeners.set(type, fn); return () => listeners.delete(type); },
		setTimeout: (fn) => timers.push(fn),
		clearTimeout: () => { timers.length = 0; },
		vibrate: (ms) => log.push(`vibrate ${ms}`),
		ghost: () => { ghost++; return { move: () => {}, remove: () => { ghost--; } }; },
		active: (on) => log.push(`active ${on}`),
		swallowNextClick: () => log.push('swallow')
	};
	const ev = {
		start: () => log.push('start'),
		over: (t: string | null) => log.push(`over ${t}`),
		drop: (t: string) => log.push(`drop ${t}`),
		end: () => log.push('end')
	};
	const s = new DragSession(env, ev, { pointerId: 1, pointerType: kind, clientX: 100, clientY: 100 });
	const fire = (type: string, x = 100, y = 100, extra: object = {}) =>
		listeners.get(type)?.({ pointerId: 1, pointerType: kind, clientX: x, clientY: y, preventDefault() {}, ...extra } as never);
	return { s, log, fire, listeners, timers, ghosts: () => ghost };
}

describe('pressState', () => {
	it('starts a mouse drag after 4px', () => {
		expect(pressState('mouse', DRAG.mouseSlop, false)).toBe('wait');
		expect(pressState('mouse', DRAG.mouseSlop + 1, false)).toBe('drag');
	});
	it('makes a quick finger movement a swipe, and a held finger a drag', () => {
		expect(pressState('touch', 3, false)).toBe('wait');
		expect(pressState('touch', DRAG.touchSlop + 1, false)).toBe('abort');
		expect(pressState('touch', 40, true)).toBe('drag');
	});
});

describe('zoneOf', () => {
	it('finds the zone around what is under the finger', () => {
		const z = zone('bench');
		expect(zoneOf(z as unknown as Element)).toBe(z);
		expect(zoneOf(null)).toBeNull();
	});
});

describe('edgeSpeed', () => {
	it('scrolls near the edges of a list only', () => {
		expect(edgeSpeed(300, 0, 600)).toBe(0);
		expect(edgeSpeed(5, 0, 600)).toBeLessThan(0);
		expect(edgeSpeed(595, 0, 600)).toBeGreaterThan(0);
		expect(edgeSpeed(5, 0, 60)).toBe(0);
	});
});

describe('DragSession', () => {
	it('drags with a mouse to a zone and drops there', () => {
		const bench = zone('bench');
		const h = harness('mouse', (x) => (x > 150 ? bench : null));
		h.fire('pointermove', 102, 100);
		expect(h.s.state).toBe('wait');
		h.fire('pointermove', 120, 100);
		expect(h.log).toEqual(['active true', 'start']);
		h.fire('pointermove', 200, 100);
		expect(bench.attrs['data-drop-over']).toBe('true');
		h.fire('pointerup', 200, 100);
		expect(h.log.slice(2)).toEqual(['over bench', 'swallow', 'active false', 'end', 'drop bench']);
		expect(bench.attrs['data-drop-over']).toBeUndefined();
		expect(h.listeners.size).toBe(0);
		expect(h.ghosts()).toBe(0);
	});

	it('lets a quick tap through as a click', () => {
		const h = harness('touch');
		h.fire('pointerup');
		expect(h.log).toEqual([]);
		expect(h.listeners.size).toBe(0);
	});

	it('leaves a swipe to scroll the page', () => {
		const h = harness('touch');
		h.fire('pointermove', 100, 120);
		expect(h.s.state).toBe('done');
		expect(h.timers.length).toBe(0);
		expect(h.log).toEqual([]);
	});

	it('picks up a held finger, and stops the page scrolling under it', () => {
		const h = harness('touch');
		h.timers[0]();
		expect(h.s.state).toBe('drag');
		const e = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
		h.listeners.get('touchmove')?.(e as never);
		expect(e.defaultPrevented).toBe(true);
	});

	it('cancels on Escape and on pointercancel without dropping', () => {
		const bench = zone('bench');
		const h = harness('touch', () => bench);
		h.timers[0]();
		h.fire('keydown', 0, 0, { key: 'Escape' });
		expect(h.log).not.toContain('drop bench');
		expect(h.log).toContain('end');
		expect(h.listeners.size).toBe(0);

		const h2 = harness('touch', () => bench);
		h2.timers[0]();
		h2.fire('pointercancel');
		expect(h2.s.state).toBe('done');
		expect(h2.log).not.toContain('drop bench');
	});

	it('drops nowhere when let go outside every zone', () => {
		const h = harness('mouse');
		h.fire('pointermove', 150, 150);
		h.fire('pointerup', 150, 150);
		expect(h.log.some((l) => l.startsWith('drop'))).toBe(false);
		expect(h.log).toContain('end');
	});
});
