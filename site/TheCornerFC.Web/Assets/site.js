// Every page's own small script: the menu, the theme and kick-off time choices, the visitor's time
// zone, and the old site's #/ links. The interactive pieces with more to them are React (step by
// step, audit/csharp-rebuild-plan.md).
(() => {
	const body = document.body;
	const menuBtn = document.querySelector('.menu-btn');
	const backdrop = document.querySelector('.menu-backdrop');
	const main = document.getElementById('main');
	const setMenu = (open) => {
		body.classList.toggle('menu-open', open);
		menuBtn?.setAttribute('aria-expanded', String(open));
		if (backdrop) backdrop.hidden = !open;
		if (main) main.inert = open;
	};
	menuBtn?.addEventListener('click', () => setMenu(!body.classList.contains('menu-open')));
	backdrop?.addEventListener('click', () => setMenu(false));
	document.querySelectorAll('.menu-link').forEach((a) => a.addEventListener('click', () => setMenu(false)));
	addEventListener('keydown', (e) => { if (e.key === 'Escape') setMenu(false); });

	// Light, Dark, or the device's own (theme.js applies it before the page draws)
	const themeButtons = document.querySelectorAll('[data-theme-pick]');
	const showTheme = (to) => themeButtons.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.themePick === to)));
	let kept = '';
	try { kept = localStorage.getItem('fc.theme') || ''; } catch { /* storage blocked: follow the device */ }
	showTheme(kept === 'light' || kept === 'dark' ? kept : '');
	themeButtons.forEach((b) => b.addEventListener('click', () => {
		const to = b.dataset.themePick;
		if (to) document.documentElement.dataset.theme = to; else delete document.documentElement.dataset.theme;
		try { if (to) localStorage.setItem('fc.theme', to); else localStorage.removeItem('fc.theme'); } catch { /* lasts for this visit */ }
		showTheme(to);
	}));

	// The free-account banner's ×: hides it for 12 hours on this device (theme.js keeps it hidden
	// on the pages after); then it shows again
	document.querySelectorAll('[data-banner-close]').forEach((b) => b.addEventListener('click', () => {
		document.documentElement.dataset.noBanner = '1';
		try { localStorage.setItem('fc.bannerHiddenUntil', String(Date.now() + 12 * 3600e3)); } catch { /* hidden for this page only */ }
	}));

	// The predicted XIs email box's ×: put away on every page, for good on this device (theme.js)
	document.querySelectorAll('[data-xi-email-close]').forEach((b) => b.addEventListener('click', () => {
		document.documentElement.dataset.noXiEmail = '1';
		try { localStorage.setItem('fc.xiEmailHidden', '1'); } catch { /* hidden for this page only */ }
	}));

	// The time zone cookie: the browser's own zone, or "off" for a visitor who chose UK time (then
	// only the choice is kept). The server writes days and times in it.
	const keepZone = (value) => {
		document.cookie = `tz=${encodeURIComponent(value)}; path=/; max-age=31536000; samesite=lax${location.protocol === 'https:' ? '; secure' : ''}`;
	};
	const mine = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
	const ukTime = body.dataset.ukTime === '1';
	document.querySelectorAll('[data-uk-time]').forEach((b) => {
		if (b.tagName !== 'BUTTON') return;
		b.addEventListener('click', () => {
			const uk = b.dataset.ukTime === '1';
			if (uk === ukTime) return;
			keepZone(uk ? 'off' : mine);
			location.reload();
		});
	});
	// The server wrote this page's days and times in the zone it had for this visitor. Tell it the
	// browser's own; where that is a different one, ask for the page again. Not for a visitor who
	// chose UK time.
	if (!ukTime && mine && mine !== body.dataset.tz) { keepZone(mine); location.reload(); return; }

	// A menu of choices, or a date, that loads its choice as soon as it is picked (a league's
	// rounds, the Matches page's day): a date box emptied loads nothing
	document.querySelectorAll('[data-submit-on-change]').forEach((s) => s.addEventListener('change', () => { if (s.value) s.form.requestSubmit(); }));

	// A page's tabs (a club's, a league's): on a phone the row can run wider than the screen, so
	// the tab that's open is brought into view
	document.querySelectorAll('nav.page-tabs').forEach((nav) => {
		const a = nav.querySelector('[aria-current="page"]');
		if (!a) return;
		const box = nav.getBoundingClientRect(), r = a.getBoundingClientRect();
		if (r.left < box.left || r.right > box.right) nav.scrollLeft += r.left - box.left - (box.width - r.width) / 2;
	});

	// A pitch or a club's chip in the club's own kit colours: they can't be classes, so they are
	// set here, on the page as drawn and on rows swapped in later (filters, more rows on scroll)
	const KIT = '.pitch[data-kit], .crest[data-kit]';
	const paintKit = (p) => {
		const [shirt, number] = p.dataset.kit.split(',');
		if (/^[0-9a-f]{6}$/i.test(shirt) && /^[0-9a-f]{6}$/i.test(number)) { p.style.setProperty('--kit', `#${shirt}`); p.style.setProperty('--kit2', `#${number}`); }
	};
	document.querySelectorAll(KIT).forEach(paintKit);
	new MutationObserver((changes) => {
		for (const c of changes) for (const n of c.addedNodes) {
			if (n.nodeType !== 1) continue;
			if (n.matches(KIT)) paintKit(n);
			n.querySelectorAll(KIT).forEach(paintKit);
		}
	}).observe(document.body, { childList: true, subtree: true });

	// The Back link (the bar's arrow on a phone, over the page on a wider screen), on every page
	// reached from another page here. The pages of this tab's visit are kept as a trail ([{ url, name }], oldest first): a link adds to it, and going back (this link
	// or the browser's) cuts it to the page returned to, so Back never bounces between two pages. A
	// club's, player's or competition's own tabs count as one page: Back leaves the club.
	// The Club Planner opened from the menu is a first page, with no Back until a link is followed
	// from it (owner, 2026-12-23); it may land on /club-planner or on the visitor's own club.
	document.addEventListener('click', (e) => {
		if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !e.target.closest?.('.menu-link[href="/club-planner"]')) return;
		try { sessionStorage.setItem('fc.first', '1'); } catch { /* the arrow shows instead */ }
	});
	const backs = document.querySelectorAll('[data-back-link]');
	const placeOf = (url) => {
		const [path, query = ''] = url.split('?');
		// the Club Planner's squad, contracts and plan are pages of their own
		if (/^\/club\/\d+\/planner$/.test(path)) return path + (/(?:^|&)(edit|list)=true/.exec(query)?.[1] ?? '');
		return /^\/(?:club|player|league|country|nation)\/[^/]+/.exec(path)?.[0] ?? path;
	};
	const nameOf = () => {
		const heading = placeOf(location.pathname + location.search).replace(/^.*\/planner/, '');
		return heading === 'edit' ? 'Edit plan' : heading === 'list' ? 'Contracts' : (document.title.split(' · ')[0] || '').trim();
	};
	const showBack = (arrived) => {
		const here = location.pathname + location.search;
		const lastAt = (url) => trail.findLastIndex((t) => placeOf(t.url) === placeOf(url));
		let referrer = '', trail = [], returning = false, first = false;
		try { const r = new URL(document.referrer); if (r.origin === location.origin) referrer = r.pathname + r.search; } catch { /* no page before */ }
		try { trail = JSON.parse(sessionStorage.getItem('fc.trail') || '[]'); returning = sessionStorage.getItem('fc.returning') === here; sessionStorage.removeItem('fc.returning'); first = arrived && !!sessionStorage.getItem('fc.first'); sessionStorage.removeItem('fc.first'); } catch { /* storage blocked: only the page before */ }
		if (!Array.isArray(trail)) trail = [];
		if (arrived && !referrer) trail = [];   // a typed address or another site: a new visit
		if (arrived && referrer && !returning) {
			// the page before as it was left (its filters may have changed its address since)
			const from = lastAt(referrer);
			if (from < 0) trail.push({ url: referrer, name: '' });
			else { trail.length = from + 1; trail[from].url = referrer; }
		}
		const at = lastAt(here);
		if (at >= 0 && (!arrived || returning || at === trail.length - 1)) { first ||= !!trail[at].first; trail.length = at; }
		trail.push({ url: here, name: nameOf(), first: first || undefined });
		trail = trail.slice(-30);
		try { sessionStorage.setItem('fc.trail', JSON.stringify(trail)); } catch { /* not kept */ }
		const to = trail[trail.length - 2];
		for (const back of backs) {
			back.hidden = !to || first || location.pathname === '/';
			if (!to) continue;
			back.href = to.url;
			back.querySelector('.back-name').textContent = to.name || 'Back';
			back.setAttribute('aria-label', to.name ? `Back to ${to.name}` : 'Back');
			// straight after the click, step back in the browser's history: that page comes back as it was left
			back.onclick = (e) => {
				if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
				if (referrer === to.url && history.length > 1) { e.preventDefault(); history.back(); return; }
				try { sessionStorage.setItem('fc.returning', to.url); } catch { /* the trail grows instead */ }
			};
		}
	};
	showBack(performance.getEntriesByType('navigation')[0]?.type === 'navigate');
	addEventListener('pageshow', (e) => { if (e.persisted) showBack(false); });

	// Predicted line-ups: the round's matches, one open at a time or all of them, switched without
	// asking the server again (every eleven the visitor may see is already in the page)
	document.addEventListener('click', (e) => {
		const link = e.target.closest?.('a[data-plx]');
		if (!link || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
		e.preventDefault();
		const id = link.dataset.plx;
		for (const m of document.querySelectorAll('.plx-match')) m.hidden = id !== 'all' && m.dataset.match !== id;
		for (const a of document.querySelectorAll('a[data-plx]')) a === link ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current');
		document.querySelector('.plx-matches')?.classList.toggle('plx-one', id !== 'all');
		history.replaceState(history.state, '', link.href);
	});

	// A link shared from the old site (thecornerfc.com/#/club/42/matches) names its page after a #,
	// which the server never sees: go to the same address here.
	const old = /^#\/(clubs|players|leagues|nations|matches|stats|lineups|fpl|my-fpl-team|efl-fantasy|(?:club|player|league|country|nation)\/[^?#]+)(\?[^#]*)?$/.exec(location.hash);
	if (old) location.replace(`/${old[1].replace(/^((?:club|player|nation)\/[^/]+)\/overview$/, '$1')}${old[2] ?? ''}`);
})();
