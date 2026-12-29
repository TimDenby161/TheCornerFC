// Home: its × (kept on this device, home-first.js), the call carried into Beat the Model, and the
// fantasy captain, asked for once the page is up (never written into the page by the server).
(() => {
	document.querySelectorAll('[data-home-close]').forEach((x) => x.addEventListener('click', () => {
		try { localStorage.setItem('fc.homeClosed', '1'); } catch { /* it opens again next time */ }
	}));

	// The call as a score to start from in Beat the Model, where it can be changed before it is saved
	// (its own draft, btm-draft in beatTheModel.ts: a score already typed there stays)
	const call = document.querySelector('.hm-call');
	call?.addEventListener('click', (e) => {
		if (!e.target.closest('a')) return;
		const pick = call.querySelector(':checked')?.value, id = call.dataset.fixture;
		try {
			const draft = JSON.parse(localStorage.getItem('btm-draft') || '{}');
			if (!pick || draft[id]) return;
			draft[id] = { home: [1, 0], draw: [1, 1], away: [0, 1] }[pick];
			localStorage.setItem('btm-draft', JSON.stringify(draft));
		} catch { /* the game opens without it */ }
	});

	const box = document.querySelector('[data-captain]');
	const none = () => box.closest('.hm-captain').classList.add('off'); // the words stand without him
	if (box) fetch('/fantasy/captain').then((r) => (r.ok ? r.json() : null)).then((a) => {
		if (!a?.ok) return none();
		document.querySelector('[data-captain-shirt]').innerHTML = a.shirt;
		const small = document.createElement('small');
		small.textContent = `${a.name}, ${a.home ? 'home to' : 'away at'} ${a.opponent}`;
		box.append(a.points, small);
		box.hidden = false;
	}).catch(none);
})();
