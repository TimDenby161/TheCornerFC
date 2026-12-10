// The Beat the Model line-up picker (T-135): a formation (the club's usual one first), a pitch of
// places and the squad beside it (under it on a phone). A player is dragged from the squad onto a
// place, from place to place (the two swap), or off the pitch back to the squad; or tapped, then a
// place tapped. A finger has to rest on a player for a moment before he moves, so the squad still
// scrolls. Locked in as 11 ids in the formation's order with the formation (xiPicker.ts).
import { useEffect, useRef, useState } from 'react';
import { GROUPS, squadNames, xiNames, type SquadPlayer, type XiPlayer } from '../../../web/src/lib/beatTheModel.ts';
import { DEFAULT_FORMATION, drop, formationsFor, lift, linesOf, placedProblem, placeSaved, reshape, shortName, slotsOf, type Group, type Placed } from '../../../web/src/lib/xiPicker.ts';

const UNREACHABLE = "Couldn't reach the database just now.";
async function ask<T>(path: string, body?: unknown): Promise<T | { ok: false; error: string }> {
	try {
		const r = await fetch(path, body === undefined ? undefined
			: { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
		return (await r.json()) as T;
	} catch { return { ok: false, error: UNREACHABLE }; }
}
type Squad = { ok: boolean; error?: string; players?: SquadPlayer[]; formation?: string | null; kit?: string[] | null };

// the pitch's markings, as on the club pages' pitches
function Markings() {
	return <svg viewBox="0 0 68 88" preserveAspectRatio="none" aria-hidden="true" fill="none" stroke="rgba(255,255,255,0.18)" strokeWidth="0.6">
		<rect x="3" y="3" width="62" height="82" rx="1" /><line x1="3" y1="44" x2="65" y2="44" />
		<circle cx="34" cy="44" r="7" /><rect x="17" y="3" width="34" height="12" /><rect x="26" y="3" width="16" height="5" />
		<rect x="17" y="73" width="34" height="12" /><rect x="26" y="80" width="16" height="5" /></svg>;
}
// the club's colours on the pitch: set on the element (the page's rules allow this, not inline styles)
function useKit(kit: string[] | null | undefined) {
	const ref = useRef<HTMLDivElement>(null);
	useEffect(() => {
		if (!kit || !ref.current) return;
		ref.current.style.setProperty('--kit', `#${kit[0]}`);
		ref.current.style.setProperty('--kit2', `#${kit[1]}`);
	}, [kit]);
	return ref;
}

type Sel = { kind: 'player'; id: number } | { kind: 'slot'; i: number } | null;
type Drag = { id: number; from: number | null; x: number; y: number; pointer: number; on: boolean; timer: number | null; at: [number, number]; scroll: number | null };

export function XiPicker({ fixture, teamId, name, saved, savedFormation, onSaved }: {
	fixture: number; teamId: number; name: string; saved: number[]; savedFormation: string | null;
	onSaved: (p: XiPlayer[], formation: string | null) => void;
}) {
	const [squad, setSquad] = useState<SquadPlayer[] | null>(null);
	const [usual, setUsual] = useState<string | null>(null);
	const [kit, setKit] = useState<string[] | null>(null);
	const [formation, setFormation] = useState(DEFAULT_FORMATION);
	const [placed, setPlaced] = useState<Placed>(() => Array(11).fill(null));
	const [sel, setSel] = useState<Sel>(null);
	const [over, setOver] = useState<number | 'bench' | null>(null);
	const [dragging, setDragging] = useState<number | null>(null);
	const [msg, setMsg] = useState(''), [busy, setBusy] = useState(false);
	const pitch = useKit(kit);
	const ghost = useRef<HTMLDivElement>(null);
	const root = useRef<HTMLDivElement>(null);
	const drag = useRef<Drag | null>(null);
	const justDragged = useRef(false);
	const placedRef = useRef(placed);
	placedRef.current = placed;

	const savedKey = saved.join(',');
	useEffect(() => {
		const saved = savedKey ? savedKey.split(',').map(Number) : [];
		void ask<Squad>(`/btm/xi/squad?team=${teamId}`).then((r) => {
			if (!r.ok) { setMsg(r.error || UNREACHABLE); return; }
			const s = r as Squad;
			const players = squadNames(s.players || []);
			const shape = linesOf(savedFormation) ? savedFormation! : linesOf(s.formation) ? s.formation! : DEFAULT_FORMATION;
			const group = (id: number): Group => players.find((p) => p[0] === id)?.[2] ?? 'M';
			setSquad(players); setUsual(s.formation ?? null); setKit(s.kit ?? null); setFormation(shape);
			if (saved.length === 11) setPlaced(placeSaved(saved, savedFormation, group, shape));
		});
	}, [teamId, savedKey, savedFormation]);

	if (!squad) return <div className="xi-picker"><div className="stats-note">{msg || 'Loading the squad…'}</div></div>;
	if (!squad.length) return <div className="xi-picker"><div className="stats-note">No squad listed for {name} yet.</div></div>;

	const slots = slotsOf(formation);
	const nameOf = (id: number) => squad.find((p) => p[0] === id)?.[1] ?? '';
	const groupOf = (id: number): Group => squad.find((p) => p[0] === id)?.[2] ?? 'M';
	const count = placed.filter((x) => x !== null).length;
	const problem = placedProblem(placed, groupOf);
	const change = (p: Placed) => { setMsg(''); setPlaced(p); };

	// ---- tapping: a player then a place, or a place then a player (or another place, to swap) ----
	const tapSlot = (i: number) => {
		if (justDragged.current) return;
		if (sel?.kind === 'player') { change(drop(placed, sel.id, i)); setSel(null); return; }
		if (sel?.kind === 'slot') {
			if (sel.i !== i) {
				const a = placed[sel.i], b = placed[i];
				if (a !== null) change(drop(placed, a, i)); else if (b !== null) change(drop(placed, b, sel.i));
			}
			setSel(null); return;
		}
		setSel({ kind: 'slot', i });
	};
	const tapPlayer = (id: number) => {
		if (justDragged.current) return;
		if (sel?.kind === 'slot') { change(drop(placed, id, sel.i)); setSel(null); return; }
		if (placed.includes(id)) { change(lift(placed, id)); setSel(null); return; }
		setSel(sel?.kind === 'player' && sel.id === id ? null : { kind: 'player', id });
	};

	// ---- dragging, with a mouse at once, with a finger after resting on the player a moment ----
	const targetAt = (x: number, y: number): number | 'bench' | null => {
		const el = document.elementFromPoint(x, y)?.closest('[data-slot], [data-bench]') as HTMLElement | null;
		if (!el) return null;
		return el.dataset.slot !== undefined ? Number(el.dataset.slot) : 'bench';
	};
	const moveGhost = (x: number, y: number) => { if (ghost.current) ghost.current.style.transform = `translate(${x}px, ${y}px)`; };
	// what scrolls: the site scrolls its main area, not the window
	const scroller = (): Element | Window => {
		for (let el = root.current?.parentElement; el; el = el.parentElement) {
			if (/(auto|scroll)/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight) return el;
		}
		return window;
	};
	const begin = (d: Drag) => {
		d.on = true;
		setDragging(d.id); setSel(null);
		requestAnimationFrame(() => moveGhost(d.x, d.y));
		navigator.vibrate?.(10);
		// held near the top or foot of the screen, the page scrolls, so the pitch can be reached from
		// far down the squad on a phone (the foot allows for the Lock in bar)
		d.scroll = window.setInterval(() => {
			const [x, y] = d.at;
			const by = y < 70 ? -12 : y > window.innerHeight - 120 ? 12 : 0;
			if (!by) return;
			scroller().scrollBy(0, by);
			setOver(targetAt(x, y));
		}, 16);
	};
	const stopListening = () => {
		window.removeEventListener('pointermove', onMove);
		window.removeEventListener('pointerup', onUp);
		window.removeEventListener('pointercancel', onCancel);
		window.removeEventListener('touchmove', onTouchMove);
	};
	const end = () => {
		const d = drag.current;
		if (d?.timer) clearTimeout(d.timer);
		if (d?.scroll) clearInterval(d.scroll);
		drag.current = null;
		setDragging(null); setOver(null);
		stopListening();
	};
	function onTouchMove(e: TouchEvent) { if (drag.current?.on) e.preventDefault(); }
	function onMove(e: PointerEvent) {
		const d = drag.current;
		if (!d || e.pointerId !== d.pointer) return;
		const far = Math.hypot(e.clientX - d.x, e.clientY - d.y);
		if (!d.on) {
			if (e.pointerType === 'touch') { if (far > 8) end(); return; }   // a scroll, not a drag
			if (far < 5) return;
			begin(d);
		}
		d.at = [e.clientX, e.clientY];
		moveGhost(e.clientX, e.clientY);
		setOver(targetAt(e.clientX, e.clientY));
	}
	function onUp(e: PointerEvent) {
		const d = drag.current;
		if (!d || e.pointerId !== d.pointer) return;
		if (d.on) {
			const t = targetAt(e.clientX, e.clientY);
			if (typeof t === 'number') change(drop(placedRef.current, d.id, t));
			else if (t === 'bench' && d.from !== null) change(lift(placedRef.current, d.id));
			// the click that follows a drop isn't a tap
			justDragged.current = true;
			setTimeout(() => { justDragged.current = false; }, 0);
		}
		end();
	}
	function onCancel() { end(); }
	const press = (id: number | null, from: number | null) => (e: React.PointerEvent) => {
		if (id === null || e.button !== 0 || drag.current) return;
		const d: Drag = { id, from, x: e.clientX, y: e.clientY, pointer: e.pointerId, on: false, timer: null, at: [e.clientX, e.clientY], scroll: null };
		drag.current = d;
		if (e.pointerType === 'touch') d.timer = window.setTimeout(() => { if (drag.current === d) begin(d); }, 220);
		window.addEventListener('pointermove', onMove);
		window.addEventListener('pointerup', onUp);
		window.addEventListener('pointercancel', onCancel);
		window.addEventListener('touchmove', onTouchMove, { passive: false });
	};

	const save = async () => {
		if (problem) { setMsg(problem); return; }
		setBusy(true);
		const r = await ask<{ ok: boolean; error?: string; pick?: XiPlayer[]; formation?: string | null }>('/btm/xi/pick',
			{ fixture, team: teamId, players: placed, formation });
		setBusy(false);
		if (!r.ok) { setMsg(r.error || UNREACHABLE); return; }
		const ok = r as { pick: XiPlayer[]; formation?: string | null };
		onSaved(xiNames(ok.pick) || [], ok.formation ?? formation);
	};

	const hint = sel?.kind === 'player' ? `Now tap a place for ${nameOf(sel.id)}`
		: sel?.kind === 'slot' ? `Now tap a player for ${slots[sel.i].role}, or another place to swap`
		: 'Drag players onto the pitch, or tap a player then a place.';
	return <div ref={root} className={`xi-picker${dragging !== null ? ' dragging' : ''}`}>
		<div className="xi-bar">
			<label className="xi-shape"><span className="stats-label">Formation</span>
				<select className="xi-select" value={formation} onChange={(e) => { const to = e.currentTarget.value; change(reshape(placed, formation, to)); setFormation(to); setSel(null); }}>
					{formationsFor(usual).map((f) => <option key={f} value={f}>{f}{f === usual ? ' (usual)' : ''}</option>)}
				</select></label>
			<span className="xi-count" aria-live="polite"><b>{count}</b> of 11 placed</span>
			{count > 0 && <button type="button" className="filter-chip" onClick={() => { change(Array(11).fill(null)); setSel(null); }}>Clear</button>}
		</div>
		<div className="xi-board">
			<div ref={pitch} className={`pitch xi-pick-pitch${kit ? ' kit' : ''}`}>
				<Markings />
				{slots.map((s, i) => {
					const id = placed[i];
					const cls = `xi-slot sx-${s.x} sy-${s.y}${id !== null ? ' full' : ''}${over === i ? ' over' : ''}${sel?.kind === 'slot' && sel.i === i ? ' sel' : ''}${id !== null && id === dragging ? ' lifted' : ''}${s.group === 'G' ? ' gk' : ''}`;
					return <button type="button" key={`${formation}-${i}`} data-slot={i} className={cls}
						aria-label={id !== null ? `${s.role}: ${nameOf(id)}` : `${s.role}: empty`}
						onPointerDown={press(id, i)} onClick={() => tapSlot(i)}>
						{id !== null ? <span className="xi-slot-name">{shortName(nameOf(id))}</span> : <span className="xi-slot-plus" aria-hidden="true">+</span>}
						<span className="xi-slot-role">{s.role}</span>
					</button>;
				})}
			</div>
			<div className={`xi-bench${over === 'bench' ? ' over' : ''}`} data-bench="">
				<div className="stats-note xi-hint">{hint}</div>
				{(['G', 'D', 'M', 'F'] as const).map((g) => {
					const ps = squad.filter((p) => p[2] === g);
					return ps.length > 0 && <div className="xi-group" key={g} role="group" aria-label={GROUPS[g]}>
						<div className="stats-label">{GROUPS[g]}</div>
						<div className="xi-chips">{ps.map(([id, nm]) => {
							const on = placed.includes(id);
							return <button type="button" key={id} className={`filter-chip xi-chip${sel?.kind === 'player' && sel.id === id ? ' sel' : ''}${id === dragging ? ' lifted' : ''}`}
								aria-pressed={on} title={on ? 'On the pitch: tap to take him off' : undefined}
								onPointerDown={press(id, on ? placed.indexOf(id) : null)} onClick={() => tapPlayer(id)}>{nm}</button>;
						})}</div>
					</div>;
				})}
			</div>
		</div>
		<div className="xi-save">
			<span className="stats-note" aria-live="polite">{problem && count === 11 ? problem : count === 11 ? 'Ready to lock in' : problem}</span>
			<button type="button" className="mt-btn btm-save" disabled={busy || !!problem} onClick={() => void save()}>Lock in XI</button>
		</div>
		{msg && <div className="stats-note mt-warn" role="alert">{msg}</div>}
		{dragging !== null && <div ref={ghost} className="xi-ghost" aria-hidden="true">{shortName(nameOf(dragging))}</div>}
	</div>;
}

// An XI that can no longer change, on a pitch in its formation: the player's own, each place ringed
// green where he started and grey where not, once the match is played
export function XiBoard({ xi, formation, started, label }: { xi: XiPlayer[]; formation: string | null; started: number[] | null; label: string }) {
	const shape = linesOf(formation) ? formation! : null;
	if (!shape || xi.length !== 11) return null;
	const slots = slotsOf(shape);
	const hit = new Set(started || []);
	return <div className="xi-col">
		<div className="stats-label">{label} <span className="xi-shape-note">{shape}</span></div>
		<div className="pitch xi-pick-pitch xi-read">
			<Markings />
			{slots.map((s, i) => {
				const [id, nm] = xi[i];
				return <span key={id} className={`xi-slot full sx-${s.x} sy-${s.y}${started ? (hit.has(id) ? ' hit' : ' miss') : ''}`}>
					<span className="xi-slot-name">{shortName(nm)}</span>
					<span className="xi-slot-role">{started ? (hit.has(id) ? '✓ started' : 'did not start') : s.role}</span>
				</span>;
			})}
		</div>
	</div>;
}
