// A run-through of the pages in a real browser: headless Chrome, driven over its DevTools protocol
// (no test framework to install). It clicks, types and drags as a visitor would and checks what
// the page then shows and what its address says.
//   CHROME_MAP='thecornerfc.com 104.21.21.76': send a host to an address, to reach it before its DNS has settled
//   node scripts/browser-check.mjs [address]     default http://localhost:4517 (npm run preview -- --port 4517)
// It reads the live database through the app, so the names it expects are today's.
import { spawn } from 'node:child_process';
const port = 9333, base = (process.argv[2] || 'http://localhost:4517').replace(/\/$/, '');
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const chrome = spawn(CHROME, ['--headless=new', '--disable-gpu', `--remote-debugging-port=${port}`, '--window-size=1440,900', ...(process.env.CHROME_MAP ? [`--host-resolver-rules=MAP ${process.env.CHROME_MAP}`] : []), '--user-data-dir=/tmp/claude-cdp-' + Date.now(), 'about:blank'], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let target;
for (let i = 0; i < 40 && !target; i++) { await sleep(250); try { target = (await (await fetch(`http://localhost:${port}/json`)).json()).find((t) => t.type === 'page'); } catch {} }
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const waiting = new Map(); const errors = [];
ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); } if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error' && !/account\?\/signin/.test(m.params.entry.url || '')) errors.push(m.params.entry.text + ' ' + (m.params.entry.url || '')); };
const send = (method, params = {}) => new Promise((r) => { const n = ++id; waiting.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const run = async (expression) => { const m = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (m.result.exceptionDetails) throw new Error(m.result.exceptionDetails.exception?.description || 'eval failed'); return m.result.result.value; };
await send('Runtime.enable'); await send('Log.enable'); await send('Page.enable');
const open = async (path) => { await send('Page.navigate', { url: base + path }); await sleep(1800); };
const out = [];
const check = (name, ok, detail = '') => out.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`);
// wait for something to be so on the page (up to `ms`), in place of a fixed pause: a slow answer from
// the database then makes a step slower, not wrong
const until = async (expression, ms = 8000) => { for (let t = 0; t < ms; t += 250) { if (await run(expression)) return true; await sleep(250); } return false; };
const rows = () => run(`document.querySelectorAll('table.players tbody tr').length`);
const first = () => run(`document.querySelector('table.players .pn-full')?.textContent`);

try {
await open('/players');
check('opens with 100 rows', (await rows()) === 100, await first());
// scroll the list's box to its foot: more rows arrive
await run(`(() => { const b = document.querySelector('.table-scroll'); b.scrollTop = b.scrollHeight; window.scrollTo(0, document.body.scrollHeight); })()`); await until(`document.querySelectorAll('table.players tbody tr').length >= 200`);
check('more rows on scroll', (await rows()) >= 200, `${await rows()} rows`);

// age slider: drag the upper handle down to 21
await run(`(() => { const el = document.querySelector('#age-max'); el.value = 5; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); })()`); await until(`location.search.includes('age=-21') && document.querySelector('#age-filter .rng-val')?.textContent === '16–21'`);
check('age slider writes the address', (await run('location.search')).includes('age=-21'), await run('location.search'));
check('age label follows', (await run(`document.querySelector('#age-filter .rng-val')?.textContent`)) === '16–21');
check('the list is the under-21s', (await first()) === 'Lamine Yamal' && (await run(`[...document.querySelectorAll('table.players tbody tr td.col-age')].every((td) => Number(td.textContent) <= 21)`)), `${await rows()} rows`);
check('menu count follows the age', Number(await run(`document.querySelector('#table-filters .menu-trigger .cnt')?.textContent`)) < 2000, await run(`document.querySelector('#table-filters .menu-trigger .cnt')?.textContent`));

// position: press ST on the pitch
await run(`document.querySelector('#pos-filter .pos[value="ST"]')?.click()`); await until(`location.search.includes('pos=ST') && !!document.querySelector('th.col-posrank')`);
check('position pick in the address', (await run('location.search')).includes('pos=ST'), await run('location.search'));
check('"As ST" takes Ability\'s place', (await run(`document.querySelector('th.col-posrank')?.textContent.trim()`))?.startsWith('As ST'));

// skill: press Finishing, the list sorts by it with its column, the position kept; then clear it
await run(`document.querySelector('#skill-filter .skill-pick[value="k_finishing"]')?.click()`); await until(`location.search.includes('sort=k_finishing') && !!document.querySelector('th.col-skill')`);
check('skill pick sorts the list and adds its column', (await run('location.search')).includes('sort=k_finishing') && (await run('location.search')).includes('pos=ST')
	&& (await run(`document.querySelector('th.col-skill')?.textContent.trim()`)) === 'Finishing' && (await run(`document.querySelector('#skill-filter .skill-pick[value="k_finishing"]')?.getAttribute('aria-pressed')`)) === 'true', await run('location.search'));
await run(`document.querySelector('#skill-filter .pos-clear')?.click()`); await until(`!location.search.includes('sort=k_') && !document.querySelector('th.col-skill')`);
check('clearing the skill goes back to the position rank', !(await run('location.search')).includes('sort=k_') && !!(await run(`document.querySelector('th.col-posrank')`)));

// club box: focus, the list loads, open the first league, pick its first club
await send('Emulation.setFocusEmulationEnabled', { enabled: true }); await run(`document.querySelector('#club-input').focus()`); await until(`document.querySelectorAll('#club-menu .who-league').length > 10`);
check('club list opens with leagues', (await run(`document.querySelectorAll('#club-menu .who-league').length`)) > 10, `${await run(`document.querySelectorAll('#club-menu .who-league').length`)} leagues`);
await run(`document.querySelector('#club-menu .who-league')?.click()`); await sleep(300);
const clubName = await run(`document.querySelector('#club-menu .who-opt:not(.who-league) .nm')?.textContent`);
await run(`document.querySelector('#club-menu .who-opt:not(.who-league)')?.click()`); await until(`location.search.includes('club=') && !!document.querySelector('#who-chips .who-chip')`);
check('club pick in the address and as a chip', (await run('location.search')).includes('club=') && (await run(`document.querySelector('#who-chips .who-chip')?.textContent`))?.includes(clubName), `${clubName} · ${await run('location.search')}`);
check('list stays open for another pick', (await run(`document.querySelector('#club-menu').hidden`)) === false);
// type in the nationality box and press Enter on the best match
// (typed as keys: a value set from a script is what React's boxes, on the C# site, don't hear)
await run(`document.querySelector('#nat-input').focus()`); await send('Input.insertText', { text: 'engl' });
await until(`[...document.querySelectorAll('#nat-menu .who-opt .nm')].some((x) => x.textContent === 'England')`, 3000);
await run(`document.querySelector('#nat-input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))`); await until(`location.search.includes('nat=')`);
check('nationality typed and picked with Enter', decodeURIComponent(await run('location.search')).includes('nat=England'), decodeURIComponent(await run('location.search')));
// clear the picks
await run(`document.querySelector('#who-filter .pos-clear')?.click()`); await until(`!/club=|nat=/.test(location.search)`);
check('Clear drops both picks', !/club=|nat=/.test(await run('location.search')), await run('location.search'));

// search as typed
await open('/players');
await run(`(() => { const el = document.querySelector('#table-search'); el.focus(); el.value = 'haaland'; el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
// every row left is a Haaland (there is more than one: E. and, since December 2026, M.), Erling first
const allHaaland = `[...document.querySelectorAll('table.players tbody tr')].every((tr) => /haaland/i.test(tr.textContent))`;
await until(allHaaland);
check('search narrows as typed', (await rows()) >= 1 && (await run(allHaaland)) && (await run(`document.querySelector('table.players tbody tr .player-link')?.getAttribute('href')`)) === '/player/1100', `${await rows()} rows, first ${await first()}`);
// a season's rank says his clubs that season when the pointer is on it (fetched on the first hover)
await open('/players?c=39');
await run(`document.querySelector('table.players tbody tr td.tip-cell').dispatchEvent(new MouseEvent('mouseover', { bubbles: true }))`);
await until(`/ mins – /.test(document.querySelector('.col-tip')?.textContent || '')`);
check('season tip over a rank', /^Age \d+\n.+ – \d+\n[\d,]+ mins – \d+ G, \d+ A/.test(await run(`document.querySelector('.col-tip')?.textContent`)), JSON.stringify(await run(`document.querySelector('.col-tip')?.textContent`)));
// the other seasons
await open('/players?c=39');
await run(`document.querySelector('.years-btn')?.click()`); await until(`document.querySelectorAll('table.players.years thead th').length > 12`);
check('+ opens the other seasons', (await run(`document.querySelectorAll('table.players.years thead th').length`)) > 12, `${await run(`document.querySelectorAll('table.players thead th').length`)} columns`);
// a player's row opens his page; its tabs and the Stats switches are links
await open('/players?c=39');
await until(`!!document.querySelector('table.players tbody tr td:nth-child(3)')`);
await run(`document.querySelector('table.players tbody tr td:nth-child(3)')?.click()`); await until(`/^\\/player\\/\\d+$/.test(location.pathname) && !!document.querySelector('.page-tabs a')`);
check('a Players row opens the player page', /^\/player\/\d+$/.test(await run('location.pathname')), await run('location.pathname'));
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Stats')?.click()`); await sleep(1200);
await run(`[...document.querySelectorAll('.seg a')].find((a) => a.textContent === 'Per 90')?.click()`); await sleep(1200);
check('Stats tab, per 90', /\/stats$/.test(await run('location.pathname')) && (await run('location.search')) === '?per90=1' && /per 90 minutes/.test(await run(`document.querySelector('#pl-tab .page-note')?.textContent`)), await run('location.href'));
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Career')?.click()`); await sleep(1200);
check('Career chart drawn to its box', (await run(`document.querySelector('#pl-chart svg')?.getAttribute('viewBox')`)) !== '0 0 640 180' && (await run(`document.querySelectorAll('#pl-chart .season-dot').length`)) >= 2, await run(`document.querySelector('#pl-chart svg')?.getAttribute('viewBox')`));
// Home, the text pages, and links shared from the old site
await open('/');
await until(`document.querySelectorAll('.home-turn-list button').length >= 6`);
check('Home: a slide for each part of the site, the strongest clubs on the first', (await run(`document.querySelectorAll('.home-slide').length`)) >= 6 && (await run(`document.querySelectorAll('.home-slide .home-top')[0]?.children.length`)) === 7, `${await run(`document.querySelectorAll('.home-slide').length`)} slides`);
// the players on the Line-ups slide's pitch: no box (with its tick or cross, up to 6px outside a corner) over another, none off the pitch
await until(`document.querySelectorAll('.home-sample .pp-spot').length >= 11`);
const crowded = await run(`(() => { const pitch = document.querySelector('.home-sample .pitch'); if (!pitch) return 'no pitch'; const f = pitch.getBoundingClientRect();
	const b = [...pitch.querySelectorAll('.pp-spot')].map((s) => { const r = s.getBoundingClientRect(); return { n: s.querySelector('.pp-name').textContent, l: r.left, r: r.right + 6, t: r.top - 6, b: r.bottom + 6 }; });
	const bad = b.filter((x) => x.l < f.left || x.r > f.right + 6).map((x) => x.n + ' off the pitch');
	for (let i = 0; i < b.length; i++) for (let j = i + 1; j < b.length; j++) if (Math.min(b[i].r, b[j].r) - Math.max(b[i].l, b[j].l) > 0.5 && Math.min(b[i].b, b[j].b) - Math.max(b[i].t, b[j].t) > 0.5) bad.push(b[i].n + ' over ' + b[j].n);
	return bad.join(', '); })()`);
check('Home: no player on the Line-ups pitch overlaps another', crowded === '', crowded);
await run(`[...document.querySelectorAll('.home-turn-list button')].find((b) => b.textContent === 'Stats')?.click()`); await sleep(900);
check('picking a slide brings it up, and only it can be reached', (await run(`document.querySelector('.home-turn-list button[aria-current]')?.textContent`)) === 'Stats' && (await run(`[...document.querySelectorAll('.home-slide')].filter((s) => !s.inert).length`)) === 1);
// at a phone's or a tablet's width each slide is as tall as itself: no empty grass over or under the one that's up, and its rules stand over it
await send('Emulation.setDeviceMetricsOverride', { width: 402, height: 874, deviceScaleFactor: 2, mobile: true });
const fits = `(() => { const box = document.querySelector('.home-slides'), up = [...box.children].find((s) => !s.inert); return Math.abs(box.getBoundingClientRect().bottom - 4 - up.getBoundingClientRect().bottom) < 2 && document.querySelector('.home-turn').getBoundingClientRect().bottom <= up.getBoundingClientRect().top; })()`;
const fitStats = await until(fits, 3000);
await run(`[...document.querySelectorAll('.home-turn-list button')].find((b) => b.textContent === 'Players')?.click()`);
await until(`document.querySelector('.home-turn-list button[aria-current]')?.textContent === 'Players'`);
check('Home on a phone: the hero is as tall as the slide that\'s up, under its rules', fitStats && (await until(fits, 3000)));
// ... and the way into a free account (Play free) stands under the slides whichever is up (here Players), not only on the first
const joinUnder = await run(`(() => { const j = document.querySelector('.home-join'), box = document.querySelector('.home-slides'); if (!j) return 'no button'; document.querySelector('.home-hero').scrollIntoView(); /* the fantasy lead (2026-12-13) stands above the hero */ const r = j.getBoundingClientRect(); return { shown: getComputedStyle(j).display !== 'none' && r.height > 40, under: r.top >= box.getBoundingClientRect().bottom - 5, onSlide: [...document.querySelectorAll('.home-slide .home-actions .home-ghost')].filter((a) => getComputedStyle(a).display !== 'none').length }; })()`);
check('Home on a phone: "Play free" under the slides, on every one, and no strip above the hero', joinUnder.shown && joinUnder.under && joinUnder.onSlide === 0 && (await run(`document.querySelector('.home-join')?.textContent`)) === 'Play free' && (await run(`document.querySelector('.home-join')?.getAttribute('href')`)) === '/beat-the-model', JSON.stringify(joinUnder));
// ... and it doesn't move as the slides turn: on a phone each is as tall as the tallest
const joinTop = `Math.round(document.querySelector('.home-join').getBoundingClientRect().top - document.querySelector('.home-hero').getBoundingClientRect().top)`;
const joinAt = [await run(joinTop)];
for (const name of ['Matches', 'Clubs']) {
	await run(`[...document.querySelectorAll('.home-turn-list button')].find((b) => b.textContent === '${name}')?.click()`);
	await until(`document.querySelector('.home-turn-list button[aria-current]')?.textContent === '${name}'`);
	await sleep(700); joinAt.push(await run(joinTop));
}
check('Home on a phone: the button stays where it is from slide to slide', joinAt.every((y) => Math.abs(y - joinAt[0]) <= 1), joinAt.join(', '));
await send('Emulation.setDeviceMetricsOverride', { width: 820, height: 1180, deviceScaleFactor: 2, mobile: true });
check('Home on a tablet: the same', await until(fits, 3000));
await send('Emulation.clearDeviceMetricsOverride');
// under the hero, the subscription: a played match as subscribers saw it, what it adds, and the
// way to the Subscribe box (the prices only where the checkout is on)
const offer = await run(`(() => { const s = document.querySelector('.home-sub:not(.home-lead)'); if (!s) return null; const nums = [...s.querySelectorAll('.home-sub-nums dt')].map((d) => d.textContent);
	return { nums, reasons: s.querySelectorAll('.home-sub-sample .why-list li').length, match: s.querySelector('.home-sub-sample .home-board-more')?.getAttribute('href') || '', adds: s.querySelectorAll('.home-sub-list li').length,
		wide: s.scrollWidth <= s.clientWidth + 1, go: s.querySelector('.home-go')?.getAttribute('href') }; })()`);
check('Home: the subscription under the hero, with a played match as subscribers saw it', !!offer && offer.adds === 7 && offer.go === '/account?view=subscribe' && offer.wide
	&& (!offer.match || (offer.nums.length >= 2 && offer.nums.every((n) => /^\d+(\.\d)?–\d+(\.\d)?$/.test(n)) && offer.reasons >= 2 && /^\/match\/\d+$/.test(offer.match))), JSON.stringify(offer));
await run(`document.querySelector('.home-sub:not(.home-lead) .home-go')?.click()`);
check('... and its button opens the Subscribe box, with what a subscription adds', (await until(`document.querySelector('#account-title')?.textContent === 'Subscribe'`, 3000)) && (await run(`document.querySelectorAll('#account-body .sub-list li').length`)) === 7);
if (await run(`!/coming soon/.test(document.querySelector('#account-body')?.textContent || '')`))
	check('the Subscribe box: both plans, the year first with what it saves, and nothing to press before there is an account', (await run(`[...document.querySelectorAll('#account-body .account-plans .sub-plan')].map((p) => p.tagName + ':' + p.querySelector('.sub-plan-name').textContent.replace(/£[0-9]+/, '£')).join()`)) === 'DIV:YearlySave £,DIV:Monthly' && (await run(`document.querySelectorAll('.home-sub-price b').length`)) === 2);
await run(`document.querySelector('#account-modal .modal-close')?.click()`); await until(`!document.querySelector('#account-modal')`, 2000);
await run(`document.querySelector('.home-close .home-ghost')?.click()`); await until(`location.pathname === '/methodology' && !!document.querySelector('.stat-v')`);
check('How the models work: the text page with its live figures, and no menu', (await run('location.pathname')) === '/methodology' && (await run(`document.querySelectorAll('.stat-v').length`)) >= 4 && !(await run(`!!document.querySelector('nav.tabs')`)), `${await run(`document.querySelectorAll('.stat-v').length`)} figures`);
await run(`document.querySelector('.back a')?.click()`); await until(`location.pathname === '/' && !!document.querySelector('nav.tabs')`);
check('its way back loads the site afresh, in the site\'s own look', (await run('location.pathname')) === '/' && (await run(`getComputedStyle(document.querySelector('nav.tabs')).display`)) === 'flex');
await open('/terms');
check('terms: the old site\'s text, its links pointing here', (await run(`document.querySelector('h1')?.textContent`)) === 'Terms of use' && (await run(`!!document.querySelector('a[href="/privacy#corrections"]')`)));
await open('/#/club/42/matches');
await until(`location.pathname === '/club/42/matches'`);
check('a link shared from the old site opens the same page here', (await run('location.pathname')) === '/club/42/matches' && (await run('location.hash')) === '', await run('location.href'));
await open('/clubs');
check('Clubs opens sorted by Current, as on the old site', (await run(`document.querySelector('table.clubs th.active')?.textContent.trim()`)) === 'Current' && (await run('location.search')) === '', await run(`document.querySelector('table.clubs tbody .team-link')?.textContent`));
// it opens with the first 100 clubs drawn, the rest arriving as the list scrolls
const clubTotal = `JSON.parse(document.getElementById('clubs-views').textContent).r.length`;
check('Clubs opens with its first 100 drawn', await run(`document.querySelectorAll('table.clubs tbody tr').length === Math.min(100, ${clubTotal})`), await run(`document.querySelectorAll('table.clubs tbody tr').length + ' of ' + ${clubTotal}`));
await run(`(() => { const b = document.querySelector('.table-scroll'); b.scrollTop = b.scrollHeight; window.scrollTo(0, document.body.scrollHeight); })()`);
check('... and the rest as it scrolls, in order', await until(`document.querySelectorAll('table.clubs tbody tr').length >= Math.min(250, ${clubTotal}) && [...document.querySelectorAll('table.clubs tbody tr')].every((tr, i) => tr.cells[0].textContent.trim() === String(i + 1))`, 3000));
await run(`(() => { const b = document.querySelector('.table-scroll'); b.scrollTop = 0; window.scrollTo(0, 0); })()`);
// the OVR / ATT / DEF switch ranks the clubs by attack or defence, and back, in place: the page
// isn't loaded again (a mark left on it stays), the first 100 drawn and the rest on scroll
await run(`window.clubsMark = 1; [...document.querySelectorAll('#clubs-view a')].find(a => a.textContent === 'ATT')?.click()`);
await until(`location.search === '?view=att' && document.querySelector('table.clubs th.active')?.textContent.trim() === 'Attack'`);
check('Clubs: ATT ranks by attack without loading the page again', (await run('window.clubsMark')) === 1 && (await run(`document.querySelectorAll('table.clubs tbody tr').length === Math.min(100, JSON.parse(document.getElementById('clubs-views').textContent).r.length)`)), await run(`document.querySelectorAll('table.clubs tbody tr').length`));
await run(`(() => { const b = document.querySelector('.table-scroll'); b.scrollTop = b.scrollHeight; window.scrollTo(0, document.body.scrollHeight); })()`);
check('... and the rest of the list arrives as it scrolls', await until(`document.querySelectorAll('table.clubs tbody tr').length >= Math.min(250, JSON.parse(document.getElementById('clubs-views').textContent).r.length)`, 3000));
await run('history.back()');
check('... and Back goes to the overall table, still in place', await until(`location.search === '' && window.clubsMark === 1 && document.querySelector('table.clubs th.active')?.textContent.trim() === 'Current'`, 3000));
await run(`[...document.querySelectorAll('#clubs-view a')].find(a => a.textContent === 'DEF')?.click()`);
await until(`location.search === '?view=def' && document.querySelector('table.clubs th.active')?.textContent.trim() === 'Defence'`);
check('Clubs: DEF ranks by defence, the switch showing it', (await run(`document.querySelector('table.clubs th.active')?.textContent.trim()`)) === 'Defence' && (await run(`document.querySelector('#clubs-view a[aria-pressed="true"]')?.textContent`)) === 'DEF', await run('location.search'));
await run(`[...document.querySelectorAll('#clubs-view a')].find(a => a.textContent === 'OVR')?.click()`);
await until(`location.search === '' && document.querySelector('table.clubs th.active')?.textContent.trim() === 'Current'`);
check('Clubs: OVR goes back to the full table', (await run(`document.querySelectorAll('table.clubs thead th').length`)) === 9, await run('location.search'));
// a club opened from Clubs shows "← Clubs", kept across its tabs, and it steps back to the list
await run(`document.querySelector('table.clubs tbody .team-link')?.click()`);
await until(`/^\\/club\\/\\d+$/.test(location.pathname) && !!document.querySelector('.back-link')`);
check('a club opened from Clubs shows a way back to it', await until(`(() => { const b = document.querySelector('.back-link'); return !!b && !b.hidden && b.getAttribute('href') === '/clubs' && /Clubs/.test(b.textContent); })()`, 3000), await run(`document.querySelector('.back-link')?.outerHTML`));
await run(`[...document.querySelectorAll('nav.page-tabs a')].find(a => /matches$/.test(a.getAttribute('href') || ''))?.click()`);
await until(`/\\/matches$/.test(location.pathname)`);
check('... still there on the club\'s other tabs', await until(`(() => { const b = document.querySelector('.back-link'); return !!b && !b.hidden && b.getAttribute('href') === '/clubs'; })()`, 3000));
await run(`document.querySelector('.back-link')?.click()`);
check('... and it goes back to Clubs', await until(`location.pathname === '/clubs'`, 5000), await run('location.pathname'));
await open('/club/42');
check('a club opened straight from its address shows no back link', (await run(`document.querySelector('.back-link')?.hidden`)) === true);


// the Club Planner's chooser: a league at a time, a changed club at the top, and Back all the way out
await open('/club-planner');
await run(`localStorage.setItem('fc.planner.v1.42', '{"1":{"move":"Sell"}}')`);
await open('/club-planner');
await until(`document.querySelectorAll('.cp-pick section').length === 2`);
check('Club Planner: the changed club leads, then the Premier League without it', (await run(`[...document.querySelectorAll('.cp-pick section')].map(s => s.querySelector('h3').textContent + s.querySelectorAll('a').length).join('|')`)) === 'Changed 11|Premier League · not changed 1919', await run(`[...document.querySelectorAll('.cp-pick h3')].map(h => h.textContent).join('|')`));
await run(`[...document.querySelectorAll('.cp-leagues button')].find(b => b.textContent === 'League Two')?.click()`);
check('... and a league button shows its clubs', await until(`[...document.querySelectorAll('.cp-pick section:last-of-type a')].some(a => /Chesterfield/.test(a.textContent)) && !/Arsenal/.test(document.querySelector('.cp-pick section:last-of-type').textContent)`, 3000));
await run(`localStorage.removeItem('fc.planner.v1.42')`);
await run(`document.querySelector('.cp-pick a[href="/club/1345/planner"]')?.click()`);
await until(`location.pathname === '/club/1345/planner' && document.querySelector('.back-link')?.hidden === false`);
await run(`document.querySelector('.cp-heading > .team-link')?.click()`);
await until(`location.pathname === '/club-planner' && document.querySelector('.back-link')?.hidden === false`);
check('the club chooser goes back to the club it was opened from', (await run(`document.querySelector('.back-link').getAttribute('href')`)) === '/club/1345/planner', await run(`document.querySelector('.back-link').outerHTML`));
await run(`document.querySelector('.back-link').click()`);
check('... and from there back out, never bouncing between the two', await until(`location.pathname === '/club/1345/planner' && document.querySelector('.back-link')?.getAttribute('href') !== '/club-planner?change=true'`, 5000), await run(`document.querySelector('.back-link').outerHTML`));
// opened from the menu it is a first page: no Back until a link is followed from it
await open('/clubs');
await run(`document.querySelector('.menu-link[href="/club-planner"]').click()`);
await until(`location.pathname === '/club-planner' && !!document.querySelector('.cp-pick a[href^="/club/"]')`);
check('the Club Planner opened from the menu has no Back arrow', (await run(`[...document.querySelectorAll('[data-back-link]')].every(b => b.hidden)`)) === true);
await run(`document.querySelector('.cp-pick a[href^="/club/"]').click()`);
check('... a club chosen there goes back to it', await until(`/^\\/club\\/\\d+\\/planner$/.test(location.pathname) && document.querySelector('.back-link')?.hidden === false && document.querySelector('.back-link').getAttribute('href') === '/club-planner'`, 5000));
await run(`document.querySelector('.back-link').click()`);
check('... which is still a first page', await until(`location.pathname === '/club-planner' && [...document.querySelectorAll('[data-back-link]')].every(b => b.hidden)`, 5000));
// the squad's scores, or the offer where this visitor's ratings are hidden
await open('/club/1345/planner');
check('Club Planner: the squad has its overall, attack and defence scores', await until(`/^Overall\\s*\\d+\\.\\d.*Attack\\s*\\d+\\.\\d.*Defence\\s*\\d+\\.\\d/.test(document.querySelector('.sp-scores')?.textContent ?? '') || !!document.querySelector('.sp-season a[href="/account?view=subscribe"]')`, 5000), await run(`document.querySelector('.sp-scores')?.textContent`));

// on the smallest phone the rankings keep their names, each with its column to itself, and nothing runs off the side
await send('Emulation.setDeviceMetricsOverride', { width: 320, height: 640, deviceScaleFactor: 2, mobile: true });
for (const [path, what] of [['/clubs', 'Clubs'], ['/leagues', 'Leagues'], ['/nations', 'Nations'], ['/managers', 'Managers']]) {
	await open(path);
	await until(`document.querySelectorAll('table.clubs tbody tr').length > 5`);
	const named = await run(`(() => { const a = document.querySelector('table.clubs tbody .club-cell .team-link'), m = document.querySelector('main'); return { w: Math.round(a?.getBoundingClientRect().width || 0), over: m.scrollWidth - m.clientWidth }; })()`);
	check(`${what} at 320px: the names show and the page keeps to the screen`, named.w >= 40 && named.over <= 0, JSON.stringify(named));
}
// a page's tabs run wider than a phone: the one that's open is brought into view
await send('Emulation.setDeviceMetricsOverride', { width: 402, height: 874, deviceScaleFactor: 2, mobile: true });
await open('/club/42/history');
const tabSeen = `(() => { const n = document.querySelector('.page-tabs'), a = n?.querySelector('[aria-current="page"]'); if (!a) return false; const b = n.getBoundingClientRect(), r = a.getBoundingClientRect(); return r.left >= b.left - 1 && r.right <= b.right + 1; })()`;
check('a phone: the open tab is in view on arrival', await until(tabSeen, 3000), await run(`document.querySelector('.page-tabs [aria-current="page"]')?.textContent`));
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Overview')?.click()`);
await until(`location.pathname === '/club/42'`);
check('... and after a move to another tab', await until(tabSeen, 3000));
await send('Emulation.clearDeviceMetricsOverride');

// Matches: a day at a time, a round at a time for one competition. The day is the Saturday a week
// or more back: results stay on the site for 21 days, so a fixed date stops having any
const saturday = new Date(); saturday.setUTCDate(saturday.getUTCDate() - 7 - ((saturday.getUTCDay() + 1) % 7));
const matchDay = saturday.toISOString().slice(0, 10), dayAfter = new Date(saturday.getTime() + 864e5).toISOString().slice(0, 10);
await open(`/matches?d=${matchDay}`);
const dayCards = await run(`document.querySelectorAll('#matches-list .match-card').length`);
check('a day\'s matches by competition', dayCards > 20 && (await run(`document.querySelectorAll('#matches-list .comp-group').length`)) > 5, `${dayCards} matches`);
check('finished matches carry a prediction rating', (await run(`document.querySelectorAll('#matches-list .rating-badge').length`)) > 5);
await run(`document.querySelector('#matches-list .comp-group-header')?.click()`); await sleep(300);
check('a competition folds away', await run(`document.querySelector('#matches-list .comp-group')?.classList.contains('collapsed')`));
await run(`document.querySelector('.secondary-filters a[aria-label="Next day"]')?.click()`); await sleep(1800);
check('the next day has its own address', (await run('location.search')) === `?d=${dayAfter}`, await run('location.search'));
await open(`/matches?c=39&d=${matchDay}`);
check('one competition goes a round at a time', /^Round \d+/.test(await run(`document.querySelector('.secondary-filters select')?.selectedOptions[0]?.textContent`)) && (await run(`document.querySelectorAll('#matches-list .match-card').length`)) === 10, await run(`document.querySelector('.secondary-filters select')?.selectedOptions[0]?.textContent`));
// a phone: the round's ten matches are short rows on one screen; a tap on one opens that
// card's line-ups under it, and a second tap closes them (the same rows on a laptop)
await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
await open(`/matches?c=39&d=${matchDay}`);
const roundSpan = await run(`(() => { const c = [...document.querySelectorAll('#matches-list .match-card')]; return Math.round(c.at(-1).getBoundingClientRect().bottom - c[0].getBoundingClientRect().top); })()`);
check('a phone: the round\'s ten matches fit on one screen', roundSpan < 700, `${roundSpan}px`);
await run(`document.querySelector('#matches-list .match-card[data-lineups="1"] .match-teams')?.click()`);
check('a phone: a tap opens a match\'s line-ups under its row, with its buttons', await until(`(() => { const c = document.querySelector('#matches-list .match-card[data-lineups="1"]'), p = c?.querySelector('.fixture-lineup-panel'); return !!p && p.getBoundingClientRect().height > 0 && c.querySelector('.card-toggles').getBoundingClientRect().height > 0; })()`, 4000));
await run(`document.querySelector('#matches-list .match-card[data-lineups="1"] .match-teams')?.click()`);
check('... and a second tap closes them', await until(`!document.querySelector('#matches-list .fixture-lineup-panel')`, 3000));
await send('Emulation.clearDeviceMetricsOverride');
await open(`/matches?c=39&d=${matchDay}`);
const wideSpan = await run(`(() => { const c = [...document.querySelectorAll('#matches-list .match-card')]; return Math.round(c.at(-1).getBoundingClientRect().bottom - c[0].getBoundingClientRect().top); })()`);
check('a laptop: the round\'s ten matches as short rows', wideSpan < 600, `${wideSpan}px`);
// a finished match's card opens its line-ups (on a click anywhere on it) and its model detail: the
// latest round already played, in the first of these competitions to have one on the site (a
// round to come is no use: its line-ups are for subscribers)
for (const comp of [39, 40, 140, 78]) {
	if (comp !== 39) await open(`/matches?c=${comp}&d=${matchDay}`);
	const played = await run(`[...(document.querySelector('.secondary-filters select')?.options || [])].map((o) => o.value).filter((v) => v < new Date().toISOString().slice(0, 10)).pop() || null`);
	if (played) { await open(`/matches?c=${comp}&d=${played}`); break; }
}
await run(`document.querySelector('#matches-list .match-card .match-score')?.click()`); await sleep(2500);
check('a card opens its line-ups: two elevens on pitches', (await run(`document.querySelectorAll('#matches-list .fixture-lineup-panel .sp-pitch').length`)) === 2 && (await run(`document.querySelectorAll('#matches-list .fixture-lineup-panel .sp-box').length`)) === 22, `${await run(`document.querySelectorAll('#matches-list .fixture-lineup-panel .sp-box').length`)} players`);
await run(`document.querySelectorAll('#matches-list .match-card')[1]?.querySelector('.why-toggle')?.click()`); await sleep(1800);
check('opening another card\'s model detail closes the first card', (await run(`document.querySelectorAll('#matches-list .fixture-lineup-panel').length`)) === 0 && (await run(`document.querySelectorAll('#matches-list .why-detail .why-sec').length`)) >= 2, `${await run(`document.querySelectorAll('#matches-list .why-detail .why-sec').length`)} sections`);
// its detail works through the steps to the chances (written by the nightly export from 2026-10-18)
{
	const heads = await run(`[...document.querySelectorAll('#matches-list .why-detail .why-sec-hd')].map((h) => h.firstChild?.textContent?.trim()).join('|')`);
	check('a model detail works through the steps to the chances, where the export has written them', !/Chances/.test(heads) || (/Each side's usual goals/.test(heads) && /Projected goals/.test(heads)), /Chances/.test(heads) ? 'steps shown' : 'no steps written yet');
}
// a match's own page, from its card's link: the card with its line-ups and model detail open
const matchHref = await run(`document.querySelector('#matches-list .match-card .match-page-link')?.getAttribute('href') || ''`);
await run(`document.querySelector('.secondary-filters a.today-btn')?.click()`); await sleep(1800);
check('Next goes to the round to come, where the paid parts are locked', (await run('location.search')) === '?c=39' && (await run(`document.querySelectorAll('#matches-list .paid-lock').length`)) > 0);
await run(`document.querySelector('#matches-list .paid-lock a[href="/account?view=subscribe"]')?.click()`);
check('"What subscribers get" opens the account box there', (await until(`document.querySelector('#account-title')?.textContent === 'Subscribe'`, 3000)));
// signed out, with the checkout on: the price, Google coming back to the plans, and an account by
// email that does the same (the checkout is off where the server has no payments' secrets: coming soon)
if (await run(`!/coming soon/.test(document.querySelector('#account-body')?.textContent || '')`)) {
	check('the Subscribe box: Google comes back to the plans', (await run(`document.querySelector('#account-body input[name=back]')?.value`)) === '/account?view=subscribe');
	await run(`[...document.querySelectorAll('#account-body .account-links .link-btn')].find((b) => /Create an account/.test(b.textContent))?.click()`);
	check('... and an account made from it carries on to the plans', (await until(`document.querySelector('#account-title')?.textContent === 'Create an account'`, 3000)) && (await run(`document.querySelector('#account-body form.account-form input[name=then]')?.value`)) === 'subscribe' && (await run(`document.querySelector('#account-body input[name=back]')?.value`)) === '/account?view=subscribe');
} else check('the Subscribe box: subscriptions are coming soon here (no payments\' secrets)', true);
await run(`document.querySelector('#account-modal .modal-close')?.click()`); await sleep(300);
// "See an example": a finished match's own page, saying what it is an example of
const exampleHref = await run(`document.querySelector('#matches-list .paid-lock a[href="/match/example"]')?.getAttribute('href') || ''`);
if (exampleHref) await open(exampleHref);
check('"See an example" on a locked card opens a finished match as the example', exampleHref === '/match/example' && (await until(`/^\\/match\\/\\d+$/.test(location.pathname) && location.search === '?example=1' && !!document.querySelector('.match-example') && document.querySelector('.match-page .match-card')?.dataset.finished === '1'`)), `${await run('location.pathname + location.search')}`);
check('each card links to the match\'s own page', /^\/match\/\d+$/.test(matchHref), matchHref);
if (matchHref) await open(matchHref);
const matchPage = await until(`document.querySelectorAll('.match-page .fixture-lineup-panel .sp-box').length === 22 && document.querySelectorAll('.match-page .why-detail .why-sec').length >= 2`);
check('a match\'s own page: its card with the line-ups and model detail open, both sides in its name', matchPage && / v /.test(await run(`document.querySelector('h1.app-title')?.textContent`)) && / vs? .* · /.test(await run('document.title')), `${await run('location.pathname')} · ${await run('document.title')}`);

// Leagues: the list, a league's page and its tabs, a country's page
await open('/leagues');
check('the leagues list, strongest first', (await run(`document.querySelectorAll('table.clubs tbody tr').length`)) > 30 && (await run(`document.querySelector('table.clubs tbody .team-link')?.textContent`)) === 'Premier League', await run(`document.querySelector('table.clubs tbody .team-link')?.textContent`));
await run(`document.querySelector('table.clubs tbody .team-link')?.click()`);
for (let i = 0; i < 20 && !/^\/league\/\d+\/table$/.test(await run('location.pathname')); i++) await sleep(300);
await sleep(600);
check('a league opens on its standings', (await run('location.pathname')) === '/league/39/table' && (await run(`document.querySelectorAll('table.league-table tbody tr').length`)) === 20);
await run(`[...document.querySelectorAll('table.league-table th.sortable a')].find((a) => a.textContent.trim() === 'GD')?.click()`); await sleep(1200);
const gdFirst = await run(`document.querySelector('table.league-table tbody .lt-gd')?.textContent`);
await run(`[...document.querySelectorAll('table.league-table th.sortable a')].find((a) => a.textContent.trim().startsWith('GD'))?.click()`); await sleep(1200);
check('a column sorts, and the other way on a second press', (await run('location.search')) === '?sort=gd&rev=1' && gdFirst !== (await run(`document.querySelector('table.league-table tbody .lt-gd')?.textContent`)), `${gdFirst} then ${await run(`document.querySelector('table.league-table tbody .lt-gd')?.textContent`)}`);
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Projected table')?.click()`); await sleep(1500);
check('the projected table\'s headline for a visitor who isn\'t a subscriber', (await run(`document.querySelectorAll('#league-tab table.league-table tbody tr').length`)) === 20 && /for subscribers/.test(await run(`document.querySelector('#league-tab .page-note')?.textContent`)));
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Matches')?.click()`); await sleep(1500);
const roundNow = await run(`document.querySelector('#round-select')?.value`);
await run(`document.querySelector('.round-nav a[aria-label="Previous round"]')?.click()`); await sleep(1500);
check('a league\'s matches step a round at a time', (await run(`document.querySelectorAll('.lf-row').length`)) === 10 && (await run(`document.querySelector('#round-select')?.value`)) !== roundNow && (await run('location.search')).startsWith('?round='), `${roundNow} -> ${await run(`document.querySelector('#round-select')?.value`)}`);
await run(`document.querySelector('.pl-hero .nat-link')?.click()`);
for (let i = 0; i < 20 && !/^\/country\//.test(await run('location.pathname')); i++) await sleep(300);
await sleep(600);
check('its country\'s page: leagues, cups and clubs', (await run('location.pathname')) === '/country/England' && (await run(`document.querySelectorAll('.lg-card').length`)) >= 10 && (await run(`document.querySelectorAll('#country-clubs tbody tr').length`)) === 50);

// Nations: the ranking, a nation's page and its tabs
await open('/nations');
check('the national team ranking', (await run(`document.querySelectorAll('#nations-body tbody tr').length`)) > 150);
await run(`document.querySelector('#nation-filters button[value="CONMEBOL"]')?.click()`); await sleep(1500);
check('one confederation', (await run('location.search')) === '?c=CONMEBOL' && (await run(`document.querySelectorAll('#nations-body tbody tr').length`)) === 10, `${await run(`document.querySelectorAll('#nations-body tbody tr').length`)} nations`);
// Leagues: by continent, from the same menu
await open('/leagues');
await run(`document.querySelector('#league-filters button[value="Europe"]')?.click()`); await sleep(1500);
check('Leagues: one continent', (await run('location.search')) === '?c=Europe' && (await run(`document.querySelectorAll('#leagues-body tbody tr').length`)) >= 4, `${await run(`document.querySelectorAll('#leagues-body tbody tr').length`)} leagues`);
// Managers: the ranking, one league from the menu, then sorted by career +/- with the league kept
await open('/managers');
const managerRows = `document.querySelectorAll('#managers-body tbody tr').length`;
check('the manager ranking', await until(`${managerRows} > 10`), `${await run(managerRows)} managers`);
await run(`(() => { const s = document.querySelector('#managers-body select[name="c"]'); s.value = '39'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
const onePl = `location.search === '?c=39' && (() => { const lg = document.querySelector('#managers-body select[name="c"]').selectedOptions[0].textContent.replace(/ \\(\\d+\\)$/, ''), rows = [...document.querySelectorAll('#managers-body tbody tr')]; return rows.length > 3 && rows.every((r) => r.cells[2].textContent.includes(lg)); })()`;
check('one league\'s managers, chosen from the menu', await until(onePl), await run('location.search'));
await run(`[...document.querySelectorAll('#managers-body th a')].find((a) => a.textContent === 'Career +/-')?.click()`);
check('... sorted by career +/-, still that league', await until(`location.search === '?c=39&sort=gain' && document.querySelector('#managers-body th.active')?.textContent.trim() === 'Career +/-'`), await run('location.search'));
await open('/nation/England');
check('a nation\'s best players on a pitch, and every ranked player under it', (await run(`document.querySelectorAll('.dp-pitch .dp-row').length`)) > 20 && (await run(`document.querySelectorAll('#nat-tab .team-row').length`)) === 100, `${await run(`document.querySelectorAll('.dp-pitch .dp-row').length`)} on the pitch`);
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Predicted XI')?.click()`); await sleep(1800);
check('its predicted XI', (await run('location.pathname')) === '/nation/England/xi' && (await run(`document.querySelectorAll('#nat-tab .xi-spot').length`)) === 11);
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Formations')?.click()`); await sleep(1800);
await run(`document.querySelector('#nat-tab details.nat-match summary')?.click()`); await sleep(300);
check('formations, and a match opens to its starting XI', (await run(`document.querySelectorAll('#nat-tab .fm-card').length`)) >= 1 && (await run(`document.querySelectorAll('#nat-tab details[open] .nat-xi > span').length`)) === 11);
await run(`[...document.querySelectorAll('.page-tabs a')].find((a) => a.textContent === 'Players')?.click()`); await sleep(1800);
await run(`[...document.querySelectorAll('#nat-tab th.sortable a')].find((a) => a.textContent === 'G')?.click()`); await sleep(1500);
check('its players under the coach, sorted by goals', (await run('location.search')) === '?sort=goals' && Number(await run(`document.querySelector('#nat-tab tbody tr td:nth-child(6)')?.textContent`)) >= 3, `top scorer ${await run(`document.querySelector('#nat-tab tbody tr td:nth-child(6)')?.textContent`)}`);

// Stats and the Line-up record
await open('/stats');
const matches30 = await run(`document.querySelector('#stats-say')?.textContent.trim() ?? null`);
await run(`[...document.querySelectorAll('#stats-ranges a')].find((a) => a.textContent === '12 months')?.click()`); await sleep(1500);
check('Stats: the range changes the figures', (await run('location.search')) === '?r=365d' && /%/.test(await run(`document.querySelector('#stats-say .say-line b')?.textContent`)) && (await run(`document.querySelector('#stats-say')?.textContent.trim()`)) !== matches30 && (await run(`document.querySelectorAll('#stats-body .calib-table').length`)) >= 2, await run(`document.querySelector('#stats-say .say-line')?.textContent`));
await run(`document.querySelector('#stats-filters button[value="c:England"]')?.click()`); await sleep(1500);
check('Stats: a country\'s competitions together, the range kept', (await run('location.search')).includes('r=365d') && decodeURIComponent(await run('location.search')).includes('c=c:England') && (await run(`document.querySelectorAll('#stats-body .stats-card').length`)) >= 6, decodeURIComponent(await run('location.search')));
// Every change to the model, on How the models work (The Model, /model, retired 2026-12-14, sends
// its visitors there), or the note that the nightly run hasn't written it yet; never the Admin area
await open('/model');
await until(`location.pathname === '/methodology' && !!document.querySelector('#changes-live')`);
check('The Model sends its visitors to every change on How the models work', (await run(`location.hash === '#changes' && (document.querySelectorAll('#changes-live details').length > 0 || document.querySelector('#changes-live .muted') !== null) && !document.querySelector('#changes-live a[href^="/admin"]')`)), `${await run(`document.querySelectorAll('#changes-live tbody tr').length`)} changes`);
// The Prediction record (/record): every locked prediction beside its result, or the note that the
// nightly run hasn't written it yet; a month picked from the list comes back in the address
await open('/record');
await until(`document.querySelector('#record-rows') || document.querySelector('#record-empty') || document.querySelector('#record-none')`);
{
	const listed = await run(`document.querySelectorAll('#record-rows tbody tr').length`);
	check('The Prediction record lists the locked predictions, or says it is being prepared', listed > 0 ? (await run(`document.querySelectorAll('#record-tiles .stats-card').length`)) === 3 : await run(`!!document.querySelector('#record-empty')`), listed > 0 ? `${listed} matches` : 'being prepared');
	if (listed > 0) {
		await run(`(() => { const s = document.querySelector('#record-pick select[name="m"]'); s.value = s.options[1].value; document.querySelector('#record-pick').submit(); })()`);
		await until(`location.search.startsWith('?m=') && !!document.querySelector('#record-pick')`);
		check('... and a month picked from the list', (await run(`document.querySelector('#record-pick select[name="m"]').value === new URLSearchParams(location.search).get('m') && !!(document.querySelector('#record-rows') || document.querySelector('#record-none'))`)), await run('location.search'));
	}
}
await open('/lineups');
check('the line-up record saved before kick-off', (await run(`document.querySelectorAll('#lineup-body .stats-card').length`)) >= 8 && /of 11/.test(await run(`document.querySelector('#lineup-say .say-line b')?.textContent`)), await run(`document.querySelector('#lineup-say .say-line')?.textContent`));
await run(`[...document.querySelectorAll('#lineup-source a')].find((a) => a.textContent === 'Reconstructed history')?.click()`);
for (let i = 0; i < 30 && (await run('location.search')) !== '?src=history'; i++) await sleep(400);
await sleep(1200);
check('the reconstructed history, with more to list', (await run('location.search')) === '?src=history' && /Reconstructed, not a live record/.test(await run(`document.querySelector('#lineup-body')?.textContent`)) && (await run(`!!document.querySelector('#lineup-body .lr-more')`)), `${await run(`document.querySelector('#lineup-body .stats-value')?.textContent`)} line-ups`);

// The Admin area (the two betting pages and the Model Change Tracker) is the administrator's: a
// visitor who isn't signed in is sent to sign in from every address under /admin, the pages'
// old public addresses are gone, the public key can't read the bets, and the menu has no link
await open('/admin/simulation'); await until(`location.pathname === '/account'`);
check('a signed-out visitor is sent from the Admin area to sign in', (await run('location.pathname')) === '/account' && !(await run(`!!document.querySelector('#bets-body')`)), await run('location.pathname'));
const shut = await run(`Promise.all(['/admin', '/admin/changes', '/admin/changes/MC-0001', '/admin/model-vs-market', '/admin/posts', '/admin/simulation/__data.json', '/admin/changes/__data.json'].map((u) => fetch(u, { redirect: 'manual' }).then(async (r) => r.type === 'opaqueredirect' || r.status === 404 || /^\\{"type":"redirect","status":303,"location":"\\/account"\\}$/.test(await r.text()) ? '' : u + ' ' + r.status))).then((x) => x.filter(Boolean).join(', '))`);
check('every address under /admin is shut to a signed-out visitor, the data behind the pages too', shut === '', shut);
const gone = await run(`Promise.all(['/simulation', '/model-vs-market'].map((u) => fetch(u).then((r) => r.status))).then((x) => x.join())`);
check("the betting pages' old public addresses are gone", gone === '404,404', gone);
// (those two 404s were asked for: they are not the page going wrong)
for (let i = errors.length - 1; i >= 0; i--) if (/404 \([^)]*\).*\/(simulation|model-vs-market)$/.test(errors[i])) errors.splice(i, 1);
check('the menu has no Admin links for a visitor', !(await run(`[...document.querySelectorAll('#main-menu a')].some((a) => /Admin|Paper Simulation|Model vs Market|Model Change/.test(a.textContent) || a.getAttribute('href').startsWith('/admin'))`)));

// "What the numbers mean" sits at the foot of a page, under what it explains, and opens there
await open('/clubs?c=39'); await until(`!!document.querySelector('#tab-key summary')`);
const keyFoot = await run(`(() => { const k = document.querySelector('#tab-key'), h = document.querySelector('#tab-head'), panel = document.querySelector('main section.panel'), foot = document.querySelector('.site-links'); return !!k && !!h && !!panel && !!foot && !h.contains(k) && (panel.compareDocumentPosition(k) & 4) !== 0 && (k.compareDocumentPosition(foot) & 4) !== 0; })()`);
await run(`document.querySelector('#tab-key summary').click()`); await until(`document.querySelector('#tab-key').open`);
check('the key to the numbers is at the foot of the page and opens', keyFoot && (await run(`document.querySelectorAll('#tab-key-list dt').length > 0`)));

// an address with no page: the site's own error page, in plain words and with a way on, never the fault
await open('/no-such-page-here'); await until(`!!document.querySelector('.error-page h2')`);
check('an address with no page shows the error page, with no fault text', (await run(`document.querySelector('.error-page h2')?.textContent`)) === 'Page not found'
	&& (await run(`!!document.querySelector('.error-page a[href="/"]')`)) && !(await run(`/Error|stack|at https?:/i.test(document.querySelector('.error-page').textContent)`)), await run(`document.querySelector('.error-page')?.textContent`));
// (that 404 was asked for)
for (let i = errors.length - 1; i >= 0; i--) if (/404 \(Not Found\)|no-such-page-here/.test(errors[i])) errors.splice(i, 1);

// the account box: opens from the menu, shows the forms and the bot check, and answers in place
await open('/clubs?c=39');
await run(`document.querySelector('a.account-btn')?.click()`); await sleep(2500);
check('Sign in opens the account box', (await run(`document.querySelector('#account-title')?.textContent`)) === 'Sign in' && (await run(`!!document.querySelector('#account-modal form[action="/account?/signin"]')`)));
check('the bot check is drawn in the form', await run(`!!document.querySelector('#account-botcheck iframe, #account-botcheck input[name="cf-turnstile-response"]')`));
await run(`[...document.querySelectorAll('#account-body .link-btn')].find((b) => b.textContent === 'Create an account')?.click()`); await sleep(600);
check('Create an account view', (await run(`document.querySelector('#account-title')?.textContent`)) === 'Create an account' && (await run(`document.querySelector('#account-body input[name=password]')?.minLength`)) === 8);
check('... with the round email box, unticked (T-116)', (await run(`document.querySelector('#account-body #signup-weekly')?.checked`)) === false);
check('... and the site news box, its own and unticked (T-127)', (await run(`document.querySelector('#account-body #signup-news')?.checked`)) === false);
await run(`document.querySelector('#account-modal .modal-close')?.click()`); await sleep(300);
check('the box closes and stays on the page', !(await run(`!!document.querySelector('#account-modal')`)) && (await run('location.pathname')) === '/clubs');
// with no bot-check answer the server refuses, and says so in the box (asked as the form would)
check('a sign-in without the check is refused in words', await run(`fetch('/account?/signin', { method: 'POST', headers: { 'x-sveltekit-action': 'true', 'content-type': 'application/x-www-form-urlencoded' }, body: 'email=nobody%40example.com&password=wrong-password' }).then((r) => r.text()).then((t) => /Wait for the check/.test(t))`));
check('signed out: no session cookie is set', !(await run('document.cookie')).includes('auth-token'));

// a club row on Clubs opens its page
await open('/clubs?c=39');
await run(`document.querySelector('table.clubs tbody tr td:nth-child(4)')?.click()`);
for (let i = 0; i < 20 && !/^\/club\//.test(await run('location.pathname')); i++) await sleep(300); // (a club's page asks for its squad too)
await sleep(600);
check('a Clubs row opens the club page', /^\/club\/\d+$/.test(await run('location.pathname')), await run('location.pathname'));
check('the squad pitch is drawn, in the club\'s colours', (await run(`document.querySelectorAll('.dp-pitch .dp-row').length`)) > 11 && (await run(`getComputedStyle(document.querySelector('.dp-pitch')).getPropertyValue('--kit')`)).startsWith('#'), `${await run(`document.querySelectorAll('.dp-pitch .dp-row').length`)} players`);
check('Best players box beside the table', (await run(`document.querySelectorAll('.club-top .club-mini-table').length`)) === 2);
check('kick-off shown in local time after loading', await run(`!!document.querySelector('time[datetime]')`));

// the menu's My time / UK time: a visitor in New York sees their own times, UK time on choosing it
// (the cookie then holds the choice alone, not their zone), and their own again on choosing back
await send('Emulation.setTimezoneOverride', { timezoneId: 'America/New_York' });
await open('/matches');
const times = `[...document.querySelectorAll('time[datetime]')].map((t) => t.textContent).join('|')`;
const picked = (label) => `[...document.querySelectorAll('.time-pick button')].find((b) => b.textContent === '${label}')?.getAttribute('aria-pressed') === 'true'`;
await until(`document.cookie.includes('tz=America%2FNew_York') && ${picked('My time')}`);
const mine = await run(times);
await run(`[...document.querySelectorAll('.time-pick button')].find((b) => b.textContent === 'UK time')?.click()`);
check('UK time: the cookie keeps the choice, not the zone', await until(`document.cookie.includes('tz=off') && !document.cookie.includes('New_York') && ${picked('UK time')}`), await run('document.cookie'));
check('... and the times are written in UK time', await until(`${times} !== ${JSON.stringify(mine)}`) && mine.length > 0);
await open('/matches');
check('... and it holds on the next page', (await run(times)) !== mine && (await run('document.cookie')).includes('tz=off'));
await run(`[...document.querySelectorAll('.time-pick button')].find((b) => b.textContent === 'My time')?.click()`);
check('My time: the visitor\'s own times again', await until(`document.cookie.includes('tz=America%2FNew_York') && ${times} === ${JSON.stringify(mine)}`));
await send('Emulation.setTimezoneOverride', { timezoneId: '' });

// free with an account (T-095, T-104): signed out, each page says what it is and offers the way
// in, its React part draws without a fault, and its sign-in button opens the account box
for (const [path, body, words] of [['/beat-the-model', '#btm-body', 'free account']]) {
	await open(path);
	check(`${path}: says what it is and offers a sign-in`, await until(`(document.querySelector('${body}')?.textContent || '').includes('${words}') && !!document.querySelector('${body} a.owner-signin')`));
	check(`${path}: in the menu`, await run(`!!document.querySelector('a[href="${path}"]')`));
}
// Fantasy points and the Transfer planner are open to everyone (owner 2026-12-23): signed out, the
// table and the team ID box; or the way in, where the database still turns signed-out visitors away
await open('/fantasy-points');
check('/fantasy-points signed out: the points, or the way in', await until(`!!document.querySelector('#points-body #fpl-next') || !!document.querySelector('#points-body a.owner-signin')`), await run(`document.querySelector('#fpl-list') ? 'the points' : 'the way in'`));
await open('/transfer-planner');
check('/transfer-planner signed out: the team ID box, or the way in', await until(`!!document.querySelector('#mt-team-id') || !!document.querySelector('#myteam-body a.owner-signin')`), await run(`document.querySelector('#mt-team-id') ? 'the box' : 'the way in'`));
// trying it before signing up (T-120): signed out, Beat the Model shows the round's fixtures (or says
// there are none), asks only /btm/preview, keeps typed scores in the browser, and its button opens
// Create an account
await open('/beat-the-model');
check('Beat the Model signed out: the fixtures to try, from /btm/preview only', await until(`!!document.querySelector('#btm-try .btm-list') && performance.getEntriesByType('resource').some((e) => e.name.includes('/btm/preview')) && !performance.getEntriesByType('resource').some((e) => ['/btm/round', '/btm/pick', '/btm/board'].some((x) => e.name.includes(x)))`));
// the paid line-ups offer (owner 2026-12-20): signed out, under the round to try whenever the page
// says subscribing can be bought, its button the Subscribe view; otherwise not there
// (the island's data is gone once it has drawn, so the page is asked for again)
const btmOffer = await run(`fetch('/beat-the-model', { credentials: 'omit' }).then((r) => r.text()).then((t) => t.includes('"offer":true'))`);
check(`Beat the Model signed out: the line-ups offer ${btmOffer ? 'under the round, opening Subscribe' : 'not shown without payments'}`, btmOffer
	? await until(`!!document.querySelector('#btm-try + #btm-lineups-offer a[href="/account?view=subscribe"]') && !!document.querySelector('#btm-lineups-offer a[href="/predicted-lineups"]')`)
	: await run(`!document.querySelector('#btm-lineups-offer')`));
const tryRow = await run(`document.querySelector('#btm-try .btm-match')?.dataset.fixture || ''`);
if (tryRow) {
	await run(`(() => { const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; for (const [i, v] of [[0, '2'], [1, '1']]) { const b = document.querySelectorAll('#btm-try .btm-match input')[i]; set.call(b, v); b.dispatchEvent(new Event('input', { bubbles: true })); } })()`);
	check('... a typed score is kept in this browser and the button counts it', await until(`(localStorage.getItem('btm-draft') || '').includes('"${tryRow}":[2,1]') && /Save my 1 pick/.test(document.querySelector('#btm-join a')?.textContent || '')`));
	// the way in (T-132): the button stays in view once a score is typed, and opens the sign-up page
	// itself (then=play), whose form carries the typed scores with the sign-up
	check('... the save button stays in view once a score is typed', await run(`document.querySelector('#btm-join')?.classList.contains('btm-sticky') && getComputedStyle(document.querySelector('#btm-join')).position === 'sticky'`));
	await run(`document.querySelector('#btm-join a.owner-signin')?.click()`);
	check('... and opens the sign-up page, which carries the typed scores', await until(`location.pathname === '/account' && location.search.includes('then=play') && document.querySelector('#account-title')?.textContent === 'Create an account' && (document.querySelector('#signup-draft')?.value || '').includes('"${tryRow}":[2,1]')`));
	await run(`localStorage.removeItem('btm-draft')`);
} else {
	check('... no Premier League match to try just now', await run(`(document.querySelector('#btm-try')?.textContent || '').includes('No Premier League match')`));
	await run(`document.querySelector('#btm-join a.owner-signin')?.click()`);
	check('... and its button opens the sign-up page (then=play)', await until(`location.pathname === '/account' && location.search.includes('then=play') && document.querySelector('#account-title')?.textContent === 'Create an account'`));
}
// an invite link (T-121): the code is kept in this browser for after signing up and asked about by
// /btm/league/peek only; an unknown one shows no banner and the round to try still draws
await open('/beat-the-model?join=ZZZZZZZZZ1');
check('Beat the Model invite link: kept, asked of /btm/league/peek, the round still drawn', await until(`localStorage.getItem('btm-join') === 'ZZZZZZZZZ1' && performance.getEntriesByType('resource').some((e) => e.name.includes('/btm/league/peek?invite=ZZZZZZZZZ1')) && !!document.querySelector('#btm-try') && !document.querySelector('#btm-invite')`));
await run(`localStorage.removeItem('btm-join')`);
// a challenge link (T-124): the same, kept for after signing up and asked of /btm/challenge/peek only
await open('/beat-the-model?vs=ZZZZZZZZZ1');
check('Beat the Model challenge link: kept, asked of /btm/challenge/peek, the round still drawn', await until(`localStorage.getItem('btm-vs') === 'ZZZZZZZZZ1' && performance.getEntriesByType('resource').some((e) => e.name.includes('/btm/challenge/peek?vs=ZZZZZZZZZ1')) && !!document.querySelector('#btm-try') && !document.querySelector('#btm-vs')`));
await run(`localStorage.removeItem('btm-vs')`);
// the round email (T-116): the email's link opens a page with one button and changes nothing by
// itself (the sign-up form's box is checked with the account box, above)
await open('/email/unsubscribe?t=11111111-2222-3333-4444-555555555555');
check('Unsubscribe page: one button posting to /email/stop, nothing asked on opening', await until(`document.querySelector('#email-stop form')?.getAttribute('action') === '/email/stop?t=11111111-2222-3333-4444-555555555555' && !!document.querySelector('#email-stop-button')`)
	&& await run(`!performance.getEntriesByType('resource').some((e) => e.name.includes('/email/stop'))`));
// predicted line-ups (T-134): signed out, the round is listed with each match locked, the offer and
// its button lead to the Subscribe view, no eleven is in the page, and it is in the menu
await open('/predicted-lineups');
check('Predicted line-ups signed out: the round locked, no eleven, the offer to Subscribe', await until(`(document.querySelector('[data-tab="predictedlineups"]')?.textContent || '').includes('Premier League') && !document.querySelector('.plx-xi') && (!document.querySelector('.plx-match') || !!document.querySelector('.plx-locked, .plx-none')) && !!document.querySelector('.plx-offer a[href="/account?view=subscribe"]')`));
check('... in the menu', await run(`!!document.querySelector('nav a[href="/predicted-lineups"], a[href="/predicted-lineups"]')`));
// Who starts on the same page (2026-12-14): signed out nothing asks for the fantasy figures; the
// old address comes here; a finished match shows the eleven that started, marked against the prediction
check('Predicted line-ups signed out: no fantasy figures asked, header at the very top', await until(`!performance.getEntriesByType('resource').some((e) => e.name.includes('/fantasy/')) && !document.querySelector('#every-player') && Math.round(document.querySelector('header').getBoundingClientRect().top) === 0`));
check('... a finished match: its elevens that started, each box marked', await run(`[...document.querySelectorAll('.plx-match')].every((m) => !m.querySelector('.sp-pitch .sp-box') || !!m.querySelector('.sp-pitch .sp-box:is(.sp-hit, .sp-miss)') || !m.querySelector('.xi-score'))`));
await open('/who-starts');
check('/who-starts: sent on to Predicted line-ups', await until(`location.pathname === '/predicted-lineups'`));
await open('/predicted-lineups');
await run(`document.querySelector('.plx-offer a.mt-btn')?.click()`);
check('... and its button opens the Subscribe view', await until(`document.querySelector('#account-title')?.textContent === 'Subscribe' || location.search.includes('view=subscribe')`, 4000));
// ... and the invitations to them on Home, Players, Matches and a Premier League card to come (T-105)
await open('/');
check('Home: the Play free band names all three, each linking to its page', await until(`!!document.querySelector('.home-play a[href="/transfer-planner"]') && !!document.querySelector('.home-play a[href="/beat-the-model"]') && !!document.querySelector('.home-play a[href="/fantasy-points"]')`));
check('Home: the fantasy lead comes before the hero, with Predicted line-ups', await until(`(() => { const b = document.querySelector('.home-lead'), h = document.querySelector('.home-hero'); return !!b && !!h && !!(b.compareDocumentPosition(h) & Node.DOCUMENT_POSITION_FOLLOWING) && !!b.querySelector('a.home-go[href="/predicted-lineups"]'); })()`));
// Players opens on its list: the choices that stood over it are in Filters (owner 2026-12-23)
await open('/players');
check('Players: nothing over the list but the menu, the search and the shortlist', await until(`!document.querySelector('.play-banner') && !!document.querySelector('.scout-find #shortlist:not([hidden])') && !!document.querySelector('#more-panel #scout-picks a')`));
await open('/matches?c=39');
const plUpcoming = await until(`[...document.querySelectorAll('.match-card')].some((c) => c.dataset.finished !== "1")`, 4000);
check('Matches (Premier League): the Beat the Model banner and "Predict this score" on cards to come', !plUpcoming || await until(`!!document.querySelector('.play-banner a[href="/beat-the-model"]') && !!document.querySelector('.match-card:not([data-finished="1"]) a.play-link[href="/beat-the-model"]')`), plUpcoming ? '' : 'no match to come shown');

} catch (err) { out.push('STOPPED: ' + err.message.split('\n')[0]); out.push('at ' + await run('location.href') + ' · body: ' + (await run('document.body.innerText.slice(0, 300)'))); }
console.log(out.join('\n'));
console.log(errors.length ? 'PAGE ERRORS:\n' + [...new Set(errors)].join('\n') : 'no page errors');
ws.close(); chrome.kill();
process.exit(out.some((l) => !l.startsWith('ok')) || errors.length ? 1 : 0);
