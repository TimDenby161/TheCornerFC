import { useEffect, useState, type CSSProperties, type ReactNode } from 'react';
import { crestHue, crestInitials } from '../../../web/src/lib/site.ts';

// Every ranked club's kit colours, {team: "shirt,number"}, asked for once a page from /kits the
// first time a chip is drawn (kits.json; the server's chips carry theirs in the page)
let kits: Record<string, string> | null = null;
let asked: Promise<void> | null = null;
const waiting = new Set<() => void>();

function loadKits() {
	asked ??= fetch('/kits').then((r) => (r.ok ? r.json() : {})).catch(() => ({}))
		.then((k: Record<string, string>) => { kits = k; waiting.forEach((f) => f()); waiting.clear(); });
}

// The chip's colours: the shirt behind, the initials in the number's colour (styles.css .crest.kit)
export function kitStyle(kit: string | undefined): CSSProperties | undefined {
	const [shirt, number] = (kit ?? '').split(',');
	return /^[0-9a-f]{6}$/i.test(shirt) && /^[0-9a-f]{6}$/i.test(number ?? '')
		? ({ '--kit': `#${shirt}`, '--kit2': `#${number}` } as CSSProperties) : undefined;
}

function useKit(id: number) {
	const [, redraw] = useState(0);
	useEffect(() => {
		if (kits) return;
		const f = () => redraw((n) => n + 1);
		waiting.add(f);
		loadKits();
		return () => { waiting.delete(f); };
	}, []);
	return kitStyle(kits?.[String(id)]);
}

// A club's chip: its initials on its kit colours, or on a colour of its own where we have none
// (Crest.svelte; no badges: those are trade marks). With `href` it opens that club's page;
// otherwise it is hidden from screen readers.
export function Crest({ id, name, href, size = 'club-logo' }: { id: number; name: string; href?: string; size?: string }) {
	const style = useKit(id);
	const cls = `${size} crest crest-h${crestHue(id)}${style ? ' kit' : ''}`, text = <b>{crestInitials(name, true)}</b>;
	return href
		? <a className={cls} style={style} href={href} title={name} aria-label={name}>{text}</a>
		: <span className={cls} style={style} title={name} aria-hidden="true">{text}</span>;
}

// A side of a match painted in its club's shirt, its text in the number's colour (Beat the Model)
export function KitSide({ id, className, children }: { id: number; className: string; children: ReactNode }) {
	return <div className={className} style={useKit(id)}>{children}</div>;
}
