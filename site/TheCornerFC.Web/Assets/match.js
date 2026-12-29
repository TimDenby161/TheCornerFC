// A match's page: a tap on a player shows him in the middle of the pitch, the players' figures are
// asked for once the page is up (they are never written into it), and the working when it is opened.
(() => {
	const page = document.querySelector('.match-page');
	if (!page) return;
	const id = page.dataset.fixture;
	const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
	const get = async (part) => { try { const r = await fetch(`/match/${id}/${part}`); return r.ok ? await r.json() : null; } catch { return null; } };

	const who = page.querySelector('[data-who]');
	const men = [...page.querySelectorAll('button[data-man]')];
	let start = {}, shown = null;
	const show = (b) => {
		shown = b;
		for (const m of men) m.setAttribute('aria-pressed', String(m === b));
		const about = el('span');
		about.append(el('b', '', b.querySelector('b').textContent), b.dataset.role);
		const card = [b.querySelector('svg').cloneNode(true), about];
		const figure = (value, words) => { const d = el('div'); d.append(el('b', 'mz-big', value), words); card.push(d); };
		if (b.dataset.ability) figure(b.dataset.ability, 'Ability');
		if (start[b.dataset.man] != null) figure(`${start[b.dataset.man]}%`, 'to start');
		const more = el('a', 'mz-more', '›');
		more.href = `/player/${b.dataset.man}`;
		more.setAttribute('aria-label', `${b.querySelector('b').textContent}'s page`);
		card.push(more);
		who.classList.add('on');
		who.replaceChildren(...card);
	};
	if (who && men.length) {
		for (const b of men) b.addEventListener('click', () => show(b));
		// opens on the best of the two teams
		show(men.reduce((a, b) => (Number(b.dataset.ability || 0) > Number(a.dataset.ability || 0) ? b : a)));
		get('figures').then((d) => {
			if (!d?.ok) return;
			start = d.start;
			show(shown);
			const box = page.querySelector('[data-scorers]');
			if (!box || !d.scorers.length) return;
			box.querySelector('ol').append(...d.scorers.map((s) => {
				const li = el('li'), a = el('a', '', s.name), bar = el('i', 'mz-bar'), fill = el('i');
				a.href = `/player/${s.id}`;
				fill.style.width = `${s.of100}%`;
				bar.append(fill);
				const words = el('span');
				words.append(a, bar);
				li.append(box.querySelector(`template[data-shirt="${s.home ? 'h' : 'a'}"]`).content.cloneNode(true), words);
				return li;
			}));
			box.hidden = false;
		});
	}

	const working = page.querySelector('details[data-working]');
	working?.addEventListener('toggle', async () => {
		const at = working.querySelector('[data-sections]');
		if (!working.open || at.dataset.asked) return;
		at.dataset.asked = '1';
		const d = await get('detail');
		if (!d || d.locked) {
			at.replaceChildren(el('p', 'why-note', d ? 'The full working is for subscribers.' : "Couldn't load it. Close this and open it again in a moment."));
			if (!d) delete at.dataset.asked;
			return;
		}
		const zone = document.body.dataset.tz || undefined;
		const when = (iso) => new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: zone }).format(new Date(iso));
		at.replaceChildren(...d.sections.map((s) => {
			const box = el('div', 'why-sec'), hd = el('div', 'why-sec-hd', s.title);
			if (s.unit) hd.append(' ', el('span', 'why-unit', s.unit));
			box.append(hd, ...s.rows.map((r) => {
				const row = el('div', `why-row${r.teams ? ' why-teams' : ''}`);
				if (r.tip) row.title = r.tip;
				row.append(el('span', '', r.label), el('b', '', typeof r.value === 'string' ? r.value : when(r.value.when)));
				return row;
			}));
			if (s.note) box.append(el('div', 'why-note', s.note));
			return box;
		}), ...d.notes.map((n) => el('div', 'why-note', n)));
	});
})();
