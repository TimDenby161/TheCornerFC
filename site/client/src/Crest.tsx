import { useEffect, useState, type CSSProperties, type ReactNode } from 'react';
import { Shirt, type Parts } from './Shirt.tsx';

// Every ranked club's colours, {team: "shirt,number,fill,trim,pattern,pattern's fill"}, asked for once a
// page from /kits the first time a shirt is drawn (the server's own shirts are in the page)
let kits: Record<string, string> | null = null, parts: Parts | undefined;
let asked: Promise<void> | null = null;
const waiting = new Set<() => void>();

function loadKits() {
	asked ??= fetch('/kits?v=2').then((r) => (r.ok ? r.json() : {})).catch(() => ({}))
		.then(({ parts: p, ...k }: Record<string, string> & { parts?: Parts }) => { kits = k as Record<string, string>; parts = p; waiting.forEach((f) => f()); waiting.clear(); });
}

// A side's colours: the shirt behind, its text in the number's colour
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
	return kits?.[String(id)];
}

// A club's shirt (never its badge: those are trade marks). With `href` it opens that club's page;
// otherwise it is hidden from screen readers.
export function Crest({ id, name, href, size = 'club-logo' }: { id: number; name: string; href?: string; size?: string }) {
	const kit = useKit(id)?.split(',').slice(2), cls = `${size} shirt`;
	const shirt = <Shirt kit={kit?.length ? kit : undefined} parts={parts} />;
	return href
		? <a className={cls} href={href} title={name} aria-label={name}>{shirt}</a>
		: <span className={cls} title={name} aria-hidden="true">{shirt}</span>;
}

// A side of a match painted in its club's shirt, its text in the number's colour (Beat the Model)
export function KitSide({ id, className, children }: { id: number; className: string; children: ReactNode }) {
	return <div className={className} style={kitStyle(useKit(id))}>{children}</div>;
}
