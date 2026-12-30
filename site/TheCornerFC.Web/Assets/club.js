// A club's or a nation's page: a tap on a place (Overview) or a shape (Shapes) shows its own part. Both parts are
// in the page already.
document.querySelectorAll('[data-places]').forEach((box) => {
	const buttons = [...box.querySelectorAll('button[data-place]')];
	const parts = [...box.closest('#club-tab, #nat-tab').querySelectorAll('[data-men]')];
	for (const b of buttons) b.addEventListener('click', () => {
		if (!parts.some((p) => p.dataset.men === b.dataset.place)) return;
		for (const x of buttons) x.setAttribute('aria-pressed', String(x.dataset.place === b.dataset.place));
		for (const p of parts) p.hidden = p.dataset.men !== b.dataset.place;
	});
});
