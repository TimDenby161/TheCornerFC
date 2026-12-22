import { useCallback, useEffect, useRef, useState } from 'react';
import type { CSSProperties, PointerEvent as ReactPointerEvent } from 'react';

// Dragging with a finger as well as a mouse (Pointer Events), for the one-screen pages: the
// Club Planner's pitch and the fantasy pages. A draggable element takes dragProps(id) and the class
// .pdrag; a place it can be dropped carries data-drop="<target>". A quick tap stays a tap (it opens
// the player), a swipe still scrolls a list, and only a press held still for a moment picks the
// player up. Mouse: moving 4px picks it up. While dragging, a copy follows the finger, the zone
// under it gets data-drop-over="true", and letting go there calls onDrop(id, target).

export type DropTarget = string; // the value of data-drop on the zone element

export const DRAG = {
	mouseSlop: 4,      // px a mouse or pen moves before a drag starts
	touchDelay: 180,   // ms a finger is held before a drag starts
	touchSlop: 8,      // px a finger may wander in that time; more, and it's a swipe (scroll), not a drag
	edge: 40,          // px from a scrolling list's edge where dragging scrolls it
	clickGuard: 400    // ms after a drop in which the click that follows is swallowed
};

type Kind = 'mouse' | 'touch' | 'pen' | string;

/** What a press has become, given how far it has moved and whether the touch timer has run out. */
export function pressState(kind: Kind, dist: number, held: boolean): 'wait' | 'drag' | 'abort' {
	if (kind === 'touch') {
		if (held) return 'drag';
		return dist > DRAG.touchSlop ? 'abort' : 'wait';
	}
	return dist > DRAG.mouseSlop ? 'drag' : 'wait';
}

/** The drop zone an element under the finger is in, if any. */
export function zoneOf(el: Element | null): HTMLElement | null {
	return (el?.closest?.('[data-drop]') as HTMLElement | null) ?? null;
}

/** How fast (px a frame, negative up) to scroll a list whose edges are top..bottom, with the finger at y. */
export function edgeSpeed(y: number, top: number, bottom: number): number {
	if (bottom - top < DRAG.edge * 3) return 0;
	if (y < top + DRAG.edge) return -Math.ceil(((top + DRAG.edge - y) / DRAG.edge) * 12);
	if (y > bottom - DRAG.edge) return Math.ceil(((y - (bottom - DRAG.edge)) / DRAG.edge) * 12);
	return 0;
}

// --- one press, from pointerdown to release; everything it touches outside comes through env, so
// it can be tested without a browser ---

export interface DragEnv {
	elementFromPoint(x: number, y: number): Element | null;
	listen(type: string, fn: (e: never) => void, opts?: AddEventListenerOptions): () => void;
	setTimeout(fn: () => void, ms: number): unknown;
	clearTimeout(t: unknown): void;
	vibrate?(ms: number): void;
	ghost(): { move(x: number, y: number): void; remove(): void };
	active(on: boolean): void;            // the page-wide state: no scrolling, no selection
	swallowNextClick(): void;
	autoScroll?(x: number, y: number): void;
}

export interface DragEvents {
	start(): void;
	over(target: DropTarget | null): void;
	drop(target: DropTarget): void;
	end(): void;
}

interface PointerLike { pointerId: number; pointerType: string; clientX: number; clientY: number; preventDefault?(): void }

export class DragSession {
	state: 'wait' | 'drag' | 'done' = 'wait';
	private held = false;
	private timer: unknown = null;
	private zone: HTMLElement | null = null;
	private ghost: { move(x: number, y: number): void; remove(): void } | null = null;
	private off: (() => void)[] = [];
	private x: number;
	private y: number;

	constructor(private env: DragEnv, private ev: DragEvents, private down: PointerLike) {
		this.x = down.clientX;
		this.y = down.clientY;
		const on = <E>(type: string, fn: (e: E) => void, opts?: AddEventListenerOptions) =>
			this.off.push(env.listen(type, fn as (e: never) => void, opts));
		on<PointerLike>('pointermove', (e) => this.move(e));
		on<PointerLike>('pointerup', (e) => this.up(e));
		on<PointerLike>('pointercancel', (e) => { if (e.pointerId === down.pointerId) this.cancel(); });
		on<KeyboardEvent>('keydown', (e) => { if (e.key === 'Escape') this.cancel(); });
		on<Event>('blur', () => this.cancel());
		// a held finger must not scroll the page or open the browser's menu: these are the only
		// ways to stop that once the touch has begun (touch-action is read when it starts)
		on<Event>('touchmove', (e) => { if ((this.state === 'drag' || this.held) && e.cancelable !== false) e.preventDefault(); }, { passive: false });
		on<Event>('contextmenu', (e) => { if (down.pointerType !== 'mouse') e.preventDefault(); });
		on<Event>('selectstart', (e) => { if (this.state === 'drag' || this.held) e.preventDefault(); });
		if (down.pointerType === 'touch')
			this.timer = env.setTimeout(() => {
				this.timer = null;
				if (this.state !== 'wait') return;
				this.held = true;
				this.begin();
			}, DRAG.touchDelay);
	}

	private begin() {
		this.state = 'drag';
		if (this.down.pointerType === 'touch') this.env.vibrate?.(10);
		this.ghost = this.env.ghost();
		this.ghost.move(this.x, this.y);
		this.env.active(true);
		this.ev.start();
		this.track();
	}

	private track() {
		const zone = zoneOf(this.env.elementFromPoint(this.x, this.y));
		if (zone === this.zone) return;
		this.zone?.removeAttribute('data-drop-over');
		zone?.setAttribute('data-drop-over', 'true');
		this.zone = zone;
		this.ev.over(zone?.dataset.drop ?? null);
	}

	move(e: PointerLike) {
		if (e.pointerId !== this.down.pointerId || this.state === 'done') return;
		this.x = e.clientX;
		this.y = e.clientY;
		if (this.state === 'wait') {
			const s = pressState(this.down.pointerType, Math.hypot(e.clientX - this.down.clientX, e.clientY - this.down.clientY), this.held);
			if (s === 'abort') return this.finish(false);
			if (s === 'drag') this.begin();
			return;
		}
		e.preventDefault?.();
		this.ghost?.move(this.x, this.y);
		this.env.autoScroll?.(this.x, this.y);
		this.track();
	}

	up(e: PointerLike) {
		if (e.pointerId !== this.down.pointerId || this.state === 'done') return;
		if (this.state !== 'drag') return this.finish(false);
		this.x = e.clientX;
		this.y = e.clientY;
		this.track();
		const target = this.zone?.dataset.drop;
		this.env.swallowNextClick();
		this.finish(true);
		if (target != null) this.ev.drop(target);
	}

	cancel() {
		if (this.state === 'done') return;
		if (this.state === 'drag') this.env.swallowNextClick();
		this.finish(true);
	}

	private finish(dragged: boolean) {
		const was = this.state;
		this.state = 'done';
		if (this.timer != null) this.env.clearTimeout(this.timer);
		this.timer = null;
		for (const off of this.off) off();
		this.off = [];
		this.zone?.removeAttribute('data-drop-over');
		this.zone = null;
		this.ghost?.remove();
		this.ghost = null;
		if (was === 'drag') this.env.active(false);
		if (dragged && was === 'drag') this.ev.end();
	}
}

// --- in the browser ---

// One touchmove listener for the page, there before any touch starts: a browser decides when a
// touch begins whether its moves can be stopped, so one added during the press may come too late
let holding = false;
let blocker = false;
function addBlocker() {
	if (blocker || typeof window === 'undefined') return;
	blocker = true;
	window.addEventListener('touchmove', (e) => { if (holding && e.cancelable) e.preventDefault(); }, { passive: false });
}

/** A copy of the element that follows the finger; in the element's own parent, so it keeps the
 * look its place in the page gives it, and placed against the screen however that parent is moved */
function makeGhost(el: HTMLElement, grabX: number, grabY: number) {
	const r = el.getBoundingClientRect();
	const g = el.cloneNode(true) as HTMLElement;
	for (const n of [g, ...g.querySelectorAll<HTMLElement>('[id],[data-drop],[data-dragging]')]) {
		n.removeAttribute('id');
		n.removeAttribute('data-drop');
		n.removeAttribute('data-dragging');
	}
	g.classList.add('pdrag-ghost');
	g.setAttribute('aria-hidden', 'true');
	Object.assign(g.style, { width: `${r.width}px`, height: `${r.height}px`, boxSizing: 'border-box', transition: 'none', animation: 'none' });
	(el.parentElement ?? document.body).appendChild(g);
	// where (0,0) of a fixed box really is: a transformed parent moves it, and scales it
	const at = g.getBoundingClientRect();
	const sx = at.width / r.width || 1;
	const sy = at.height / r.height || 1;
	const dx = grabX - r.left;
	const dy = grabY - r.top;
	return {
		move(x: number, y: number) {
			g.style.transform = `translate(${(x - dx - at.left) / sx}px, ${(y - dy - at.top) / sy}px) scale(1.06)`;
		},
		remove() { g.remove(); }
	};
}

function scrollParent(el: Element | null): HTMLElement | null {
	for (let n = el as HTMLElement | null; n && n !== document.body; n = n.parentElement) {
		const s = getComputedStyle(n);
		if (/(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight + 1) return n;
	}
	return null;
}

function browserEnv(el: HTMLElement, down: PointerLike): DragEnv {
	let frame = 0;
	let speed = 0;
	let box: HTMLElement | null = null;
	const tick = () => {
		if (!box || !speed) { frame = 0; return; }
		box.scrollTop += speed;
		frame = requestAnimationFrame(tick);
	};
	return {
		elementFromPoint: (x, y) => document.elementFromPoint(x, y),
		listen(type, fn, opts) {
			const target: Window = window;
			const o = { capture: true, ...opts };
			target.addEventListener(type, fn as EventListener, o);
			return () => target.removeEventListener(type, fn as EventListener, o);
		},
		setTimeout: (fn, ms) => window.setTimeout(fn, ms),
		clearTimeout: (t) => window.clearTimeout(t as number),
		vibrate: (ms) => { try { navigator.vibrate?.(ms); } catch { /* not allowed: no matter */ } },
		ghost: () => makeGhost(el, down.clientX, down.clientY),
		active(on) {
			holding = on;
			document.documentElement.classList.toggle('pdrag-active', on);
			if (!on) { cancelAnimationFrame(frame); frame = 0; speed = 0; box = null; }
		},
		swallowNextClick() {
			const swallow = (e: Event) => { e.stopPropagation(); e.preventDefault(); done(); };
			const done = () => { window.removeEventListener('click', swallow, true); window.clearTimeout(t); };
			window.addEventListener('click', swallow, true);
			const t = window.setTimeout(done, DRAG.clickGuard);
		},
		autoScroll(x, y) {
			box = scrollParent(document.elementFromPoint(x, y));
			if (!box) { speed = 0; return; }
			const r = box.getBoundingClientRect();
			speed = edgeSpeed(y, r.top, r.bottom);
			if (speed && !frame) frame = requestAnimationFrame(tick);
		}
	};
}

export function usePointerDrag(opts: { onDrop: (id: string, target: DropTarget) => void; canDrag?: (id: string) => boolean }): {
	dragProps: (id: string) => { onPointerDown: (e: ReactPointerEvent) => void; 'data-dragging'?: boolean; style?: CSSProperties };
	dragging: string | null;
	over: DropTarget | null;
} {
	const [dragging, setDragging] = useState<string | null>(null);
	const [over, setOver] = useState<DropTarget | null>(null);
	const latest = useRef(opts);
	latest.current = opts;
	const session = useRef<DragSession | null>(null);
	useEffect(() => {
		addBlocker();
		return () => session.current?.cancel();
	}, []);

	const onPointerDown = useCallback((id: string, e: ReactPointerEvent) => {
		if (!e.isPrimary || (e.pointerType === 'mouse' && e.button !== 0)) return;
		if (latest.current.canDrag && !latest.current.canDrag(id)) return;
		const el = e.currentTarget as HTMLElement;
		// a mouse on an element that also has HTML5 drag-and-drop: that one carries the drag
		if (e.pointerType === 'mouse' && el.closest('[draggable="true"]')) return;
		session.current?.cancel();
		const down: PointerLike = { pointerId: e.pointerId, pointerType: e.pointerType, clientX: e.clientX, clientY: e.clientY };
		const s: DragSession = new DragSession(browserEnv(el, down), {
			start: () => { setDragging(id); setOver(null); },
			over: (t) => setOver(t),
			drop: (t) => latest.current.onDrop(id, t),
			end: () => { if (session.current === s) session.current = null; setDragging(null); setOver(null); }
		}, down);
		session.current = s;
	}, []);

	const dragProps = useCallback((id: string) => {
		const on = dragging === id;
		return {
			onPointerDown: (e: ReactPointerEvent) => onPointerDown(id, e),
			'data-dragging': on ? true : undefined,
			style: on ? { touchAction: 'none' } as CSSProperties : undefined
		};
	}, [dragging, onPointerDown]);

	return { dragProps, dragging, over };
}
