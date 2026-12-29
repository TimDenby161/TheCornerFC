// The list pages' own script (Clubs, Leagues, Nations, Players; web/src/lib/actions.ts and the
// Svelte FilterMenu, ExcludeChips, Clubs and Players pages). Everything here adds to a page the
// server has already drawn whole: without it the menu, Exclude, sorting and search still work as
// ordinary links and forms.
(() => {
	const canHover = matchMedia('(hover: hover)');

	// ---- Column explanations: hover a heading (or reach it with the keyboard) that carries data-tip.
	// `cellTip` adds tips over cells marked tip-cell: it says what to show now, and `then` when
	// something it is fetching arrives (the tip is drawn again if it is still up).
	function columnTips(wrap, cellTip) {
		const tip = Object.assign(document.createElement('div'), { className: 'col-tip', hidden: true });
		tip.setAttribute('role', 'tooltip');
		document.body.appendChild(tip);
		const sel = cellTip ? 'th[data-tip], td.tip-cell' : 'th[data-tip]';
		let on = null;
		const draw = (h, text) => {
			tip.textContent = text;
			if (!text) return;
			tip.hidden = false;
			on = h;
			const b = h.getBoundingClientRect(), w = tip.offsetWidth;
			tip.style.left = `${Math.max(8, Math.min(b.left + b.width / 2 - w / 2, innerWidth - w - 8))}px`;
			tip.style.top = `${b.bottom + 6}px`;
		};
		const show = (e) => {
			// (not on touch screens: a tap sends mouseover too, and the tip would stay up)
			if (e.type === 'mouseover' && !canHover.matches) return;
			const h = e.target.closest(sel);
			if (!h) return;
			if (h.dataset.tip) { draw(h, h.dataset.tip); return; }
			if (!cellTip || h.tagName !== 'TD') return;
			const said = cellTip(h);
			draw(h, said.text);
			// "Loading…" until it's in, then the text if the tip is still on this cell
			said.then?.then(() => { if (!tip.hidden && on === h && h.isConnected) draw(h, cellTip(h).text); });
		};
		const hide = () => { tip.hidden = true; on = null; };
		wrap.addEventListener('mouseover', show);
		wrap.addEventListener('mouseout', (e) => {
			const from = e.target.closest(sel);
			if (from && e.relatedTarget?.closest?.(sel) !== from) hide();
		});
		wrap.addEventListener('focusin', (e) => { if (e.target.matches?.(':focus-visible')) show(e); });
		wrap.addEventListener('focusout', hide);
		wrap.addEventListener('scroll', hide, true);
	}

	// ---- The Players table's tip over a season's rank: his age that season, then each club he
	// played for with his rank there, minutes, goals and assists (seasonTipText in players.ts).
	// His clubs come from /players/seasons, fetched on the first hover over his row.
	function seasonTipText(age, back, estimated, spells, loaded) {
		if (!loaded) return 'Loading…';
		const ageLine = age != null ? `Age ${age - back}\n` : '';
		if (estimated) {
			const club = spells?.[0] ? `${spells[0][0]} – ${spells[0][1] ?? '–'}\n` : '';
			return `${ageLine}${club}Not in a covered league this season\nEstimated from his other seasons and age`;
		}
		if (!spells?.length) return `${ageLine}No minutes`;
		return ageLine + spells.map(([club, rank, minutes, goals, assists]) => `${club} – ${rank ?? '–'}\n${minutes.toLocaleString('en-GB')} mins – ${goals} G, ${assists} A`).join('\n\n');
	}
	const seasonFiles = new Map();
	function seasonTip(cell) {
		const id = cell.dataset.player, back = Number(cell.dataset.back);
		let f = seasonFiles.get(id);
		if (!f) {
			f = {};
			f.asked = fetch(`/players/seasons?id=${id}`).then((r) => (r.ok ? r.json() : {})).catch(() => ({})).then((d) => { f.data = d; });
			seasonFiles.set(id, f);
		}
		const ageText = cell.closest('tr').querySelector('.col-age')?.textContent.trim() ?? '';
		const age = /^\d+$/.test(ageText) ? Number(ageText) : null;
		const year = (cell.closest('table').dataset.seasons || '').split(',')[back];
		return { text: seasonTipText(age, back, !!cell.querySelector('.est'), f.data?.[year], !!f.data), then: f.data ? undefined : f.asked };
	}

	// ---- The Players table: his whole name where it fits, else "Bruno F.", else his surname: never cut
	// short with "…" (owner, 2026-12-23). All measured first, then written, so the page is laid out twice at most.
	function fitPlayers(rows) {
		const links = [...rows].flatMap((r) => [...r.querySelectorAll('.pl-name .player-link')]);
		for (const a of links) { const s = a.querySelector('.pn-full'); if (s?.dataset.full) { s.textContent = s.dataset.full; delete s.dataset.full; } }
		const cutShort = (a) => a.scrollWidth > a.clientWidth;
		const swap = (list, to) => {
			for (const a of list) {
				const s = a.querySelector('.pn-full'), full = s?.dataset.full || s?.textContent || '', name = to(full, a);
				if (name) { s.dataset.full = full; s.textContent = name; }
			}
		};
		const cut = links.filter(cutShort);
		swap(cut, (full) => { const w = full.split(' '); return w.length > 1 && w[0].length > 2 ? `${w[0]} ${w[w.length - 1][0]}.` : ''; });
		swap(cut.filter(cutShort), (full, a) => a.querySelector('.pn-short')?.textContent);
	}

	// ---- The club tables: each club one line. Where a name would be cut short, drop the league and
	// keep just the flag; where it still would be, use the club's short name (data-short); past that
	// it ends in "…" with the full name on hover. A list that spans leagues ("capped") sits in a box
	// no taller than the window, never showing fewer than its first ten rows.
	const TOP_ROWS = 10;
	function fitTable(wrap) {
		const capped = () => wrap.dataset.fitTable === 'capped';
		function fitNames() {
			fitPlayers(wrap.querySelectorAll('table.players tbody tr'));
			const names = [...wrap.querySelectorAll('table.clubs .club-cell > .team-link')];
			for (const a of names) {
				a.parentElement.classList.remove('flag-only');
				if (a.dataset.full) { a.textContent = a.dataset.full; delete a.dataset.full; }
				a.removeAttribute('title');
			}
			const cutShort = (a) => a.scrollWidth > a.clientWidth;
			const cut = names.filter(cutShort);
			for (const a of cut) a.parentElement.classList.add('flag-only');
			for (const a of cut.filter(cutShort)) {
				const full = a.textContent || '';
				if (a.dataset.short) { a.dataset.full = full; a.textContent = a.dataset.short; }
				a.title = full;
			}
		}
		function fitRows() {
			const box = wrap.querySelector('.table-scroll');
			if (!box) return;
			const rows = box.querySelectorAll('tbody tr');
			if (!capped() || rows.length <= TOP_ROWS) { box.style.maxHeight = 'none'; return; }
			let minH = box.querySelector('thead').offsetHeight;
			for (let i = 0; i < TOP_ROWS; i++) minH += rows[i].offsetHeight;
			const room = innerHeight - box.getBoundingClientRect().top - 12;
			box.style.maxHeight = `${Math.max(minH + 2, room)}px`;
		}
		// again whenever the table's width changes, not only the window's
		let width = -1;
		const seen = new ResizeObserver((entries) => {
			const w = Math.round(entries[0].contentRect.width);
			if (w === width) return;
			width = w;
			fitNames();
		});
		const again = () => { width = -1; fitNames(); fitRows(); const box = wrap.querySelector('.table-scroll'); seen.disconnect(); if (box) seen.observe(box); };
		again();
		addEventListener('resize', fitRows);
		wrap.fitAgain = again;
	}

	// ---- The country / league menu: on a narrow screen behind a button naming the selection; on a
	// wide one a group opens after a short hover. Picking a group keeps the menu open to go further
	// in; anything else closes it (the form then loads the choice).
	function filterMenu(wrap) {
		const trigger = wrap.querySelector('.menu-trigger'), groups = wrap.querySelector('.cgroups');
		const setOpen = (open) => { wrap.classList.toggle('menu-open', open); trigger.setAttribute('aria-expanded', String(open)); };
		trigger.addEventListener('click', () => setOpen(!wrap.classList.contains('menu-open')));
		document.addEventListener('click', (e) => { if (wrap.classList.contains('menu-open') && !wrap.contains(e.target)) setOpen(false); });
		wrap.querySelectorAll('button[name]').forEach((b) => b.addEventListener('click', () => { if (!b.dataset.group) setOpen(false); }));
		// a touch screen has no hover to open a group (England): its first tap opens it to show its
		// leagues, closing the others beside it, and a tap on it once open chooses the whole group
		wrap.querySelectorAll('.cgroup > button[data-group]').forEach((b) => b.addEventListener('click', (e) => {
			const g = b.parentElement;
			if (canHover.matches || g.classList.contains('open')) return;
			e.preventDefault();
			for (const s of g.parentElement.children) if (s !== g) s.classList?.remove('open');
			g.classList.add('open');
		}));
		let timer;
		wrap.querySelectorAll('.cgroup').forEach((g) => g.addEventListener('mouseenter', () => {
			if (!canHover.matches) return;
			clearTimeout(timer);
			timer = setTimeout(() => g.classList.add('hover-open'), 150);
		}));
		groups.addEventListener('mouseleave', () => {
			clearTimeout(timer);
			timer = setTimeout(() => wrap.querySelectorAll('.hover-open').forEach((g) => g.classList.remove('hover-open')), 300);
		});
	}

	// ---- Exclude: its chips open under the menu
	const more = document.getElementById('more-filters'), side = document.getElementById('table-side');
	more?.addEventListener('click', () => {
		const open = !side.classList.contains('filters-open');
		side.classList.toggle('filters-open', open);
		more.setAttribute('aria-expanded', String(open));
	});

	// ---- A row opens its club's page, wherever on it the click lands
	document.addEventListener('click', (e) => {
		const row = e.target.closest('tr[data-href]');
		if (row && !e.target.closest('a, button')) location.href = row.dataset.href;
	});

	// ---- The rest of a long list's rows arrive 100 at a time as its bottom scrolls into view, so
	// thousands of rows are never drawn at once: the server sends them as table rows, for the
	// page's own address with ?offset=
	function moreRows(wrap) {
		const sentinel = wrap.querySelector('[data-more-rows]');
		if (!sentinel) return;
		const box = sentinel.closest('.table-scroll'), body = box.querySelector('tbody'), total = Number(sentinel.dataset.total);
		let busy = false;
		const seen = new IntersectionObserver(async (entries) => {
			if (busy || !entries.some((e) => e.isIntersecting)) return;
			busy = true;
			const key = location.search, at = body.rows.length;
			try {
				const q = new URLSearchParams(location.search);
				q.set('offset', String(at));
				const r = await fetch(`${sentinel.dataset.moreRows}?${q}`);
				if (!r.ok) return;
				const rows = document.createElement('template');
				rows.innerHTML = await r.text();
				// (a list that has changed meanwhile keeps its own rows)
				if (location.search !== key || body.rows.length !== at || !sentinel.isConnected) return;
				const added = [...rows.content.querySelectorAll('tr')], got = added.length;
				paintShortlist(rows.content);
				body.append(rows.content);
				fitPlayers(added);
				if (!got || body.rows.length >= total) { seen.disconnect(); sentinel.remove(); return; }
			} catch { /* the list stays as it is; scrolling again asks again */ } finally { busy = false; }
			seen.unobserve(sentinel); seen.observe(sentinel); // still in view: load again
		}, { root: getComputedStyle(box).maxHeight === 'none' ? null : box, rootMargin: '0px 0px 600px 0px' });
		seen.observe(sentinel);
	}

	// ---- A new choice: the server draws the page for it (the same as following the link) and its
	// list, and the parts the section names in data-swap, are swapped in place, with the address
	// following. The React parts are handed their new props. The rest of the page (an open menu, a
	// box being typed in, where it is scrolled to) stays as it is.
	const section = document.querySelector('section[data-swap]');
	let asked = 0;
	// (a list's own start, run when it is drawn: Clubs sets it)
	let listDrawn = () => {};
	async function swapTo(url, { target = '#table-wrap', history: how = 'replace' } = {}) {
		const mine = ++asked;
		try {
			const r = await fetch(url, { headers: { accept: 'text/html' } });
			if (!r.ok) throw new Error(String(r.status));
			const page = new DOMParser().parseFromString(await r.text(), 'text/html');
			if (mine !== asked) return;
			const wrap = document.querySelector(target), fresh = page.querySelector(target);
			if (!wrap || !fresh) throw new Error('no list');
			wrap.innerHTML = fresh.innerHTML;
			wrap.dataset.fitTable = fresh.dataset.fitTable ?? '';
			for (const id of (section?.dataset.swap || '').split(' ').filter(Boolean)) {
				const old = document.getElementById(id), now = page.getElementById(id);
				if (!old || !now) continue;
				old.replaceWith(now);
				if (now.matches('[data-filter-menu]')) filterMenu(now);
			}
			for (const el of page.querySelectorAll('[data-island][id]')) {
				const props = el.querySelector(':scope > script[type="application/json"]');
				if (props) document.getElementById(el.id)?.dispatchEvent(new CustomEvent('island-props', { detail: JSON.parse(props.textContent || '{}') }));
			}
			const search = document.getElementById('table-search'), typed = page.getElementById('table-search');
			if (search && typed && document.activeElement !== search) search.value = typed.value;
			document.title = page.title;
			if (how === 'push') history.pushState({ swapped: true }, '', url);
			else if (how === 'replace') history.replaceState({ swapped: true }, '', url);
			paintShortlist();
			wrap.fitAgain?.();
			moreRows(wrap);
			listDrawn();
		} catch {
			location.assign(url);
		}
	}
	const address = (q) => { for (const [k, v] of [...q]) if (!v) q.delete(k); return `${location.pathname}${q.size ? `?${q}` : ''}`; };

	// Only IDs are saved. Opening the list asks the normal Players page for current,
	// access-controlled rows. A link from another scout never overwrites this browser's picks.
	const tools = document.getElementById('scout-tools');
	const storageKey = 'fc.shortlist';
	const saved = new Set();
	function paintShortlist(root = document) {
		if (!tools) return;
		for (const star of root.querySelectorAll('[data-save]')) {
			const on = saved.has(star.dataset.save);
			star.hidden = false;
			star.setAttribute('aria-pressed', String(on));
			star.textContent = on ? '★' : '☆';
		}
		const view = document.getElementById('shortlist');
		view.hidden = false;
		view.textContent = '★ ' + saved.size;
		view.setAttribute('aria-label', 'My shortlist: ' + saved.size);
		view.title = 'Show all players starred in this browser';
	}
	if (tools) {
		const note = document.getElementById('scout-note');
		const limit = Number(tools.dataset.limit);
		function readSaved() {
			try {
				const ids = (localStorage.getItem(storageKey) || '').split(',');
				saved.clear();
				for (const id of ids.slice(0, limit)) if (/^[1-9][0-9]{0,9}$/.test(id)) saved.add(id);
			} catch { /* storage unavailable */ }
			paintShortlist();
		}
		readSaved();
		addEventListener('pageshow', readSaved);
		addEventListener('storage', (e) => { if (e.key === storageKey || !e.key) readSaved(); });
		section.addEventListener('click', (e) => {
			const star = e.target.closest('[data-save]');
			const link = e.target.closest('#scout-summary a, #scout-picks a');
			if (link && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
				e.preventDefault();
				swapTo(link.href, { history: 'push' });
				return;
			}
			if (e.target.closest('#shortlist')) {
				if (!saved.size) { note.textContent = 'Star a player to save them in this browser.'; return; }
				note.textContent = '';
				swapTo('/players?list=' + [...saved].join(','), { history: 'push' });
				return;
			}
			if (!star) return;
			const id = star.dataset.save;
			const q = new URLSearchParams(location.search);
			const viewingOwn = q.get('list') === [...saved].join(',');
			note.textContent = '';
			if (saved.has(id)) saved.delete(id);
			else if (saved.size < limit) saved.add(id);
			else { note.textContent = 'Shortlist full. Remove a player to add another.'; return; }
			try { localStorage.setItem(storageKey, [...saved].join(',')); }
			catch { note.textContent = 'Browser storage unavailable. These stars last until you leave the page.'; }
			paintShortlist();
			if (viewingOwn) {
				if (saved.size) q.set('list', [...saved].join(','));
				else q.delete('list');
				swapTo(address(q));
			}
		});
	}

	// The search narrows the list as it is typed
	document.querySelectorAll('input[data-live-search]').forEach((input) => {
		let typing;
		input.addEventListener('input', () => {
			clearTimeout(typing);
			typing = setTimeout(() => {
				const form = input.form, q = new URLSearchParams(new FormData(form));
				if (!input.value.trim()) q.delete('q');
				swapTo(`${form.getAttribute('action')}${q.size ? `?${q}` : ''}`, { target: input.dataset.liveSearch });
			}, 200);
		});
	});
	if (section?.matches('[data-swap-forms]')) {
		// the menu, Exclude and the position pitch: forms whose button carries the choice
		section.addEventListener('submit', (e) => {
			const form = e.target;
			if (form.method !== 'get') return;
			e.preventDefault();
			swapTo(address(new URLSearchParams(new FormData(form, e.submitter))), { history: 'push' });
		});
		// a choice made in a React part ({key: value}, null to drop it), as the address has it
		document.addEventListener('choose', (e) => {
			const q = new URLSearchParams(location.search);
			for (const [k, v] of Object.entries(e.detail)) if (v == null || v === '') q.delete(k); else q.set(k, v);
			swapTo(address(q));
		});
		addEventListener('popstate', () => swapTo(location.href, { history: 'none' }));
	}

	// ---- The Matches page: a competition's (or a day's) matches fold away under its name; on
	// Model vs Market a day's competitions fold under the day
	document.querySelectorAll('.comp-group-header, .tip-day').forEach((h) => {
		const box = h.classList.contains('tip-day') ? h.nextElementSibling : h.parentElement;
		const fold = () => {
			const closed = box.classList.toggle('collapsed');
			h.setAttribute('aria-expanded', String(!closed));
			h.querySelector('.comp-group-caret').textContent = closed ? '▸' : '▾';
		};
		h.addEventListener('click', fold);
		h.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fold(); } });
	});

	// ---- Matches: each match is a short row (styles.css). A click on one opens its line-ups (the
	// card's own script, MatchCards.tsx); a match with none to show goes to its own page
	const list = document.getElementById('matches-list');
	if (list) list.addEventListener('click', (e) => {
		const card = e.target.closest('.match-card[data-fixture]');
		if (!card || card.dataset.lineups === '1' || e.target.closest('a, button, [data-card-panels]')) return;
		location.href = `/match/${card.dataset.fixture}`;
	});

	// ---- Clubs: laying out every club at once takes the browser over a second, so the page opens
	// with the first 100 in the table and the rest as text (#clubs-rest), built and drawn STEP at a time
	// as the list's bottom scrolls near. The OVR / ATT / DEF switch changes the table in place,
	// without loading the page again: the list carries every view's order, places and ratings
	// (#clubs-views, ClubsModel.ViewsData, redrawn with the list by the live search) and the other
	// views' headings, and a click redraws the first rows in the new order, their place and rating
	// cells drawn here. Without this the buttons are links.
	const viewSwitch = document.getElementById('clubs-view');
	if (viewSwitch) {
		const VIEWS = ['ovr', 'att', 'def'], MEASURE = { ovr: 'Current Strength', att: 'Attack', def: 'Defence' };
		const viewOf = (q) => (VIEWS.includes(q.get('view')) ? q.get('view') : 'ovr');
		const ordinal = (n) => {
			const s = ['th', 'st', 'nd', 'rd'], v = n % 100, i = (v - 20) % 10;
			return n + (i >= 1 && i <= 3 ? s[i] : v >= 1 && v <= 3 ? s[v] : s[0]);
		};
		const move = (v) => (v == null ? '' : v > 0 ? `<span class="form-up">+${v.toFixed(1)}</span>` : v < 0 ? `<span class="form-down">${v.toFixed(1)}</span>` : '0');
		const chip = (v, cls) => `<span class="rel-chip ${cls}">${v.toFixed(1)}</span>`;
		// Read once each time the list is drawn: its rows in the order the server drew them, the ones
		// still to show (`order` from `next`) and whether their cells must be redrawn (`filled`)
		function list() {
			const el = document.getElementById('clubs-views');
			if (!el) return null;
			if (!el.state) {
				const wrap = el.closest('#table-wrap'), table = wrap.querySelector('table.clubs'), rest = wrap.querySelector('#clubs-rest');
				const heads = {};
				for (const t of wrap.querySelectorAll('template[data-view-head]')) heads[t.dataset.viewHead] = t.content.firstElementChild;
				heads[el.dataset.view] = table.tHead.rows[0];
				const drawn = [...table.tBodies[0].rows], html = rest ? rest.textContent.split(/(?=<tr )/).filter((x) => x.trim()) : [];
				const trs = [...drawn, ...new Array(html.length)];
				const d = el.state = { ...JSON.parse(el.textContent), view: el.dataset.view, heads, wrap, table, trs, html,
					order: trs.map((_, i) => i), filled: false, next: drawn.length, first: drawn.length };
				watch(d);
				if (d.next < trs.length) d.seen.observe(table.tBodies[0].lastElementChild);
			}
			return el.state;
		}
		// the rows still text built, all in one go
		function build(d, rows) {
			const missing = rows.filter((i) => !d.trs[i]);
			if (!missing.length) return;
			const t = document.createElement('template');
			t.innerHTML = missing.map((i) => d.html[i - d.first]).join('');
			const made = t.content.children;
			missing.forEach((i, k) => { d.trs[i] = made[k]; });
		}
		function watch(d) {
			const box = d.table.closest('.table-scroll');
			d.seen?.disconnect();
			d.seen = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) more(d, STEP); },
				{ root: getComputedStyle(box).maxHeight === 'none' ? null : box, rootMargin: '0px 0px 600px 0px' });
		}
		// A row's place and rating cells for a view, `n` its position in the list
		function fill(d, view, i, n) {
			const tr = d.trs[i], r = d.r[i], cells = tr.cells, at = { ovr: 2, att: 4, def: 6 }[view], dom = r[at + 1];
			cells[0].textContent = n + 1;
			cells[3].textContent = r[at].toLocaleString('en-GB');
			cells[4].textContent = dom ?? '';
			if (dom != null) cells[4].title = `${ordinal(dom)} of ${r[1]} in the ${r[0]} by ${MEASURE[view]}`;
			else cells[4].removeAttribute('title');
			while (cells.length > 5) cells[5].remove();
			const rated = (v, tier, main = false) => `<td class="num">${v != null ? chip(v, d.heat ? `${main ? 'heat-main ' : ''}heat-${tier}` : `rel-${tier}`) : '<span class="u-muted">–</span>'}</td>`;
			tr.insertAdjacentHTML('beforeend', rated(r[8], r[9]) + rated(r[10], r[11]) + rated(r[12], r[13], true) + `<td class="num col-recent">${move(r[14])}</td>`);
			return tr;
		}
		// (FIRST as ClubsModel.First)
		const FIRST = 100, STEP = 150;
		function more(d, count) {
			const order = d.order, body = d.table.tBodies[0], end = Math.min(d.next + count, order.length), rows = document.createDocumentFragment();
			build(d, order.slice(d.next, end));
			for (let n = d.next; n < end; n++) rows.append(d.filled ? fill(d, d.view, order[n], n) : d.trs[order[n]]);
			body.append(rows);
			d.next = end;
			d.seen.disconnect();
			if (end < order.length) d.seen.observe(body.lastElementChild);
			d.wrap.fitAgain?.();
		}
		function show(view) {
			const d = list();
			if (!d || d.trs.length !== d.r.length) return false;
			// (sorted by Last 6 and back to the same view: the link loads it)
			if (d.view === view && new URLSearchParams(location.search).has('sort')) return false;
			if (d.view !== view) {
				d.table.tHead.replaceChildren(d.heads[view]);
				Object.assign(d, { view, order: d.o[view], filled: true, next: 0 });
				watch(d);
				d.table.tBodies[0].replaceChildren();
				d.table.closest('.table-scroll').scrollTop = 0;
				more(d, FIRST);
			}
			for (const a of viewSwitch.querySelectorAll('a[href]')) a.setAttribute('aria-pressed', String(viewOf(new URL(a.href).searchParams) === view));
			// the search, the menu and Exclude keep the view, and drop another view's sort, as the links do
			for (const f of document.querySelectorAll('form[action="/clubs"]')) {
				f.querySelectorAll('input[type="hidden"][name="sort"]').forEach((i) => i.remove());
				let i = f.querySelector('input[type="hidden"][name="view"]');
				if (view === 'ovr') i?.remove();
				else {
					if (!i) { i = Object.assign(document.createElement('input'), { type: 'hidden', name: 'view' }); f.prepend(i); }
					i.value = view;
				}
			}
			return true;
		}
		viewSwitch.addEventListener('click', (e) => {
			const a = e.target.closest('a[href]');
			if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
			const view = viewOf(new URL(a.href).searchParams);
			if (!show(view)) return;
			e.preventDefault();
			history.pushState({ clubsView: true }, '', addressFor(view));
			relink();
		});
		// Back and forward: the same list in another view changes in place; anything else loads
		const rest = (q) => [...q].filter(([k, v]) => v && k !== 'view').map(([k, v]) => `${k}=${v}`).sort().join('&');
		// A view's address from the address as it is now (a live search changes it), as the
		// server draws the links: another view's sort dropped
		const addressFor = (view) => {
			const q = new URLSearchParams(location.search);
			q.delete('sort');
			if (view === 'ovr') q.delete('view'); else q.set('view', view);
			return address(q);
		};
		const relink = () => { for (const a of viewSwitch.querySelectorAll('a[href]')) a.setAttribute('href', addressFor(viewOf(new URL(a.href).searchParams))); };
		listDrawn = () => { list(); relink(); };
		addEventListener('popstate', () => {
			const q = new URLSearchParams(location.search), form = document.querySelector('form[role="search"][action="/clubs"]');
			const drawn = form ? new URLSearchParams(new FormData(form)) : null;
			if (q.has('sort') || !drawn || rest(q) !== rest(drawn) || !show(viewOf(q))) location.reload();
		});
	}

	document.querySelectorAll('[data-column-tips]').forEach((wrap) => columnTips(wrap, wrap.matches('[data-season-tips]') ? seasonTip : undefined));
	document.querySelectorAll('[data-fit-table]').forEach(fitTable);
	document.querySelectorAll('[data-filter-menu]').forEach(filterMenu);
	document.querySelectorAll('#table-wrap').forEach(moreRows);
	listDrawn();
})();
