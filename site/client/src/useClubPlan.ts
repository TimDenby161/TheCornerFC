import { useEffect, useRef, useState } from 'react';
import type { Plan, Player } from './plan.ts';

export type Saved = { plan: Plan; revision: string | null };

function read(key: string): Plan {
	try {
		const plan = JSON.parse(localStorage.getItem(key) ?? '{}');
		if (plan && Object.values(plan).every(c => c && typeof c === 'object')) return plan;
	} catch { /* Storage can be disabled. */ }
	return {};
}

// The clubs a guest has a plan for in this browser
export function guestPlans(): number[] {
	try {
		return Object.keys(localStorage).flatMap(k => /^fc\.planner\.v1\.\d+$/.test(k) && Object.keys(read(k)).length ? [Number(k.slice(14))] : []);
	} catch { return []; }
}

// Keep guest edits on the device. Never import them into a signed-in account on a shared browser.
export function useClubPlan(club: number, account?: string, saved?: Saved) {
	const key = 'fc.planner.v1.' + club;
	const [plan, setPlan] = useState<Plan>(() => account ? saved?.plan ?? {} : read(key));
	const [status, setStatus] = useState<'ready' | 'saving' | 'failed' | 'conflict' | 'expired'>('ready');
	const revision = useRef(saved?.revision ?? null);
	const pending = useRef<{ plan: Plan; revision: string } | null>(null);
	const inflight = useRef<{ plan: Plan; revision: string } | null>(null);
	const busy = useRef(false);

	useEffect(() => {
		if (!account || status === 'ready') return;
		const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = true; };
		window.addEventListener('beforeunload', warn);
		return () => window.removeEventListener('beforeunload', warn);
	}, [account, status]);

	async function flush() {
		if (busy.current) return;
		busy.current = true;
		setStatus('saving');
		try {
			while (inflight.current || pending.current) {
				// Retry an unacknowledged revision before sending newer edits.
				const change = inflight.current ?? pending.current!;
				inflight.current = change;
				pending.current = null;
				const response = await fetch('/club-planner/' + club + '/save', {
					method: 'POST', headers: { 'Content-Type': 'application/json' }, keepalive: true,
					body: JSON.stringify({ account, previous: revision.current, ...change })
				});
				if (!response.ok || response.redirected) {
					setStatus(response.status === 409 ? 'conflict' : response.status === 401 ? 'expired' : 'failed');
					return;
				}
				revision.current = change.revision;
				inflight.current = null;
			}
			setStatus('ready');
		} catch { setStatus('failed'); }
		finally { busy.current = false; }
	}

	function save(next: Plan) {
		setPlan(next);
		if (account) {
			pending.current = { plan: next, revision: crypto.randomUUID() };
			void flush();
			return;
		}
		try {
			if (Object.keys(next).length) localStorage.setItem(key, JSON.stringify(next));
			else localStorage.removeItem(key);
			setStatus('ready');
		} catch { setStatus('failed'); }
	}
	return { plan, save, status, retry: flush };
}

export function useTargetProfiles(plan: Plan, initial: Player[] = []) {
	const [profiles, setProfiles] = useState(initial);
	const [ids] = useState(() => Object.values(plan)
		.flatMap(c => c.added && c.added.id > 0 && !initial.some(p => p.id === c.added?.id) ? [c.added.id] : []));
	useEffect(() => {
		if (!ids.length) return;
		const controller = new AbortController();
		fetch('/club-planner?handler=Targets&ids=' + ids.join(','), { signal: controller.signal })
			.then(r => r.ok ? r.json() : [])
			.then(list => { if (!controller.signal.aborted) setProfiles(old => [...old, ...list]); })
			.catch(() => { /* Keep the stored player names when ratings are unavailable. */ });
		return () => controller.abort();
	}, [ids]);
	return [profiles, setProfiles] as const;
}
