// A player's page: his chance of starting and his fantasy figures are asked for once the page is up
// (they are never written into it).
(async () => {
	const page = document.querySelector('.player-page');
	const next = page?.querySelector('[data-chances]'), box = page?.querySelector('[data-fantasy]');
	if (!next && !box) return;
	let d;
	try { const r = await fetch(`/player/${page.dataset.player}/figures`); d = r.ok ? await r.json() : null; } catch { d = null; }
	if (!d?.ok) return;
	const tile = (value, words) => { const t = document.createElement('div'), b = document.createElement('b'); b.className = 'mz-big'; b.textContent = value; t.append(b, words); return t; };
	if (next && d.start != null) {
		next.append(tile(`${d.start}%`, 'to start'));
		if (d.scorer) next.append(tile(d.scorer, 'most likely to score'));
		next.hidden = false;
		page.querySelector('[data-start-lock]')?.remove();
	}
	const three = [[d.points, 'points expected next'], [d.price, 'price'], [d.owned, 'of teams have him']].filter(([v]) => v != null);
	if (box && three.length) {
		const trio = box.querySelector('.cb-trio');
		if (three.length === 2) trio.classList.add('two');
		trio.append(...three.map(([v, w]) => tile(v, w)));
		box.hidden = false;
	}
})();
