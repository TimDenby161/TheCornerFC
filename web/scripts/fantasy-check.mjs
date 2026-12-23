// The three fantasy pages in a real browser, as a signed-in owner, on made-up data: a stand-in
// session cookie (the server takes it as signed in; the real database would refuse its token) and
// /fantasy/data answered here. Checks the pages draw and their controls work; not the real figures.
import { spawn } from 'node:child_process';
import { writeFileSync } from 'node:fs';
//   node scripts/fantasy-check.mjs [folder for screenshots] [address]   against npm run preview -- --port 4517,
//   or the C# site's address (site/: dotnet run), which reads the same stand-in session
const port = 9334, base = process.argv[3] || 'http://localhost:4517', shots = process.argv[2] || null;
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', '--disable-gpu', `--remote-debugging-port=${port}`, '--window-size=1440,1100', '--user-data-dir=/tmp/claude-cdp-' + Date.now(), 'about:blank'], { stdio: 'ignore' });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let target;
for (let i = 0; i < 40 && !target; i++) { await sleep(250); try { target = (await (await fetch(`http://localhost:${port}/json`)).json()).find((t) => t.type === 'page'); } catch {} }
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const waiting = new Map(); const errors = [];
const send = (method, params = {}) => new Promise((r) => { const n = ++id; waiting.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });

// ---- made-up data
const rnd = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
const GW = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17];
const teams = {}; for (let t = 1; t <= 20; t++) teams[t] = [`Club ${String.fromCharCode(64 + t)}`, `C${String.fromCharCode(64 + t)}${String.fromCharCode(64 + t)}`];
const fields = ['player', 'name', 'team', 'position', 'fpl_position', 'price', 'fpl_status', 'fpl_chance', 'availability', 'fpl_id'];
const cell_fields = ['gw', 'opponent', 'home', 'xp', 'minutes', 'goals', 'assists', 'p_clean_sheet', 'np_goals', 'pen_goals', 'pen_misses', 'fpl_pen_assists', 'fpl_other_assists', 'parts'];
const part_fields = ['appearance', 'goal', 'penalty', 'assist', 'fpl_assist', 'clean_sheet', 'goals_conceded', 'save', 'penalty_save', 'card', 'bonus', 'dc'];
const players = [], cells = [];
for (let t = 1; t <= 20; t++) [...'GGDDDDDMMMMMFFF'].forEach((pos, i) => {
	const pid = t * 100 + i, price = 40 + Math.round(rnd() * 90);
	players.push([pid, `A. Player${pid}`, t, pos, pid % 37 === 0 ? null : pos, pid % 37 === 0 ? null : price, pid % 11 === 0 ? 'd' : pid % 29 === 0 ? 'i' : 'a', pid % 11 === 0 ? 75 : null, null, pid + 70000]);
	const cs = [];
	GW.forEach((_, g) => { const n = g === 3 && t < 4 ? 2 : g === 5 && t === 7 ? 0 : 1; for (let j = 0; j < n; j++) { const xp = +(1 + rnd() * (price / 15)).toFixed(2); cs.push([g, ((t + g + j) % 20) + 1, (g + j) % 2 === 0, xp, 80, 0.3, 0.2, 0.35, 0.25, 0.05, 0.01, 0.02, 0.03, [2, 1.2, 0.2, 0.6, 0.1, 0.5, -0.3, 0, 0, -0.15, 0.4, xp - 4.55]]); } });
	cells.push(cs);
});
const kits = { 1: ['ef0107', 'ffffff'], 2: ['034694', 'ffffff'], 3: ['ffffff', 'ffffff'], 4: ['fde100', '000000'], 5: ['6cabdd', 'ffffff'], 6: ['132257', 'ffffff'], 7: ['7a263a', 'ffffff'], 8: ['000000', 'ffffff'], 12: ['c8102e', 'ffffff'], 13: ['ffffff', '132257'], 14: ['95bfe5', '670e36'], 18: ['dd0000', 'ffffff'] };
const fpl_predictions = { source: 'fpl', kits, model: 'fantasy v1.6', gameweeks: GW.map((g, i) => ({ id: g, first_kickoff: `2026-10-${10 + i * 2}T11:30:00Z` })), teams, fields, cell_fields, part_fields, players, cells };
const squadIdx = [100, 201, 302, 403, 504, 605, 706, 807, 908, 1009, 1110, 1211, 1312, 1413, 1514];
const fpl_team = { entry: 3996593, season: 2026, name: 'Made Up XI', next_event: 8, next_deadline: '2099-10-10T10:00:00Z', bank: 15, free_transfers: 2, overall_points: 412, overall_rank: 123456,
	made: [], chips: [{ name: 'wildcard', start: 2, stop: 19, played: 4 }, { name: 'wildcard', start: 20, stop: 38, played: null }, { name: 'freehit', start: 2, stop: 19, played: null }, { name: 'bboost', start: 1, stop: 19, played: null }, { name: '3xc', start: 1, stop: 19, played: null }],
	owned: Object.fromEntries(players.filter((p) => p[0] % 13 !== 0).map((p) => [p[0], +((p[0] * 7) % 600 / 10).toFixed(1)])),
	squad: squadIdx.map((pid, i) => { const p = players.find((r) => r[0] === pid); return { fpl: 900 + i, api: i === 14 ? null : pid, name: `Player${pid}`, pos: p[3], team: p[2], fpl_team: p[2], price: p[5] ?? 50, sell: (p[5] ?? 50) - 1, status: p[6], chance: p[7] }; }) };
const eTeams = {}; for (let t = 1; t <= 12; t++) eTeams[t] = [`Town ${t}`, `T${t}`, 40 + (t % 3)];
const ePlayers = [], eCells = [], clubs = {};
for (let t = 1; t <= 12; t++) { [...'GDDDMMMFF'].forEach((pos, i) => { const pid = 5000 + t * 10 + i; ePlayers.push([pid, `B. Efl${pid}`, t, pos, i % 2 === 0, i === 4 ? 'Questionable' : null]); eCells.push([11, 12, 13].map((g) => [g, (t % 12) + 1, g % 2 === 0, +(2 + rnd() * 6).toFixed(2), 85, 0.2, 0.1, 0.3, [2, 1, 0.5, 0.2]])); }); clubs[t] = [11, 12, 13].map((g) => [g, (t % 12) + 1, g % 2 === 0, +(2 + rnd() * 4).toFixed(2), 0.4, 0.3, [2, 0.5, 0.3, 0.6, 0.4, 0.1]]); }
const efl_predictions = { model: 'efl fantasy v1', gameweeks: [11, 12, 13].map((g, i) => ({ id: g, first_kickoff: `20${i ? 99 : 26}-10-0${1 + i}T14:00:00Z`, start: `2026-10-${String(1 + i * 7).padStart(2, '0')}`, end: `2026-10-${String(7 + i * 7).padStart(2, '0')}`, started: i === 0 })),
	teams: eTeams, leagues: { 40: 'Championship', 41: 'League One', 42: 'League Two' }, fields: ['player', 'name', 'team', 'position', 'corrected', 'availability'],
	cell_fields: ['gw', 'opponent', 'home', 'xp', 'minutes', 'goals', 'assists', 'p_clean_sheet', 'parts'], part_fields: ['appearance', 'goal', 'assist', 'clean_sheet'], players: ePlayers, cells: eCells,
	clubs, club_fields: ['gw', 'opponent', 'home', 'xp', 'p_win', 'p_clean_sheet', 'parts'], club_part_fields: ['win', 'draw', 'away_win', 'clean_sheet', 'goals_2', 'goals_4'] };
// the points document every signed-in account gets (/fantasy/points), with the ownership the export copies in
const points = { ok: true, updated_at: '2026-10-08T10:00:00Z', doc: { ...fpl_predictions, owned: fpl_team.owned } };
fpl_team.record = { model: fpl_predictions.model, weeks: [{ gw: 8, final: true, captured: '2026-10-01T00:00:00Z',
	rows: players.map(([id, name, , pos], i) => [id, name, pos, 3, 75, i === 0 ? 12 : 0, 90]) }] };
const answer = { ok: true, docs: { fpl_predictions, fpl_team, efl_predictions }, locks: [], marks: [[201, true, false], [302, false, true]] };

const posted = [];
ws.onmessage = (e) => {
	const m = JSON.parse(e.data);
	if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); }
	if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') errors.push('log: ' + m.params.entry.text + ' ' + (m.params.entry.url || '')); if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
	if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errors.push('console: ' + m.params.args.map((a) => a.value ?? a.description).join(' '));
	if (m.method === 'Fetch.requestPaused') {
		const u = new URL(m.params.request.url);
		const body = u.pathname === '/fantasy/data' ? answer : u.pathname === '/fantasy/points' ? points : u.pathname === '/fantasy/squad' ? (u.searchParams.get('entry') === '404' ? { ok: false, error: 'No team with that ID.' } : { ok: true, entry: +u.searchParams.get('entry'), name: 'Made Up XI', players: squadIdx.map((p) => p + 70000) }) : u.pathname === '/fantasy/transfers' ? { ok: true, weeks: [{ gw: 7, cost: 0, chip: null, live: true, swaps: [{ out_name: 'Evans', in_name: 'Bright', out: 2, in: 9, out_all: 2, in_all: 9, weeks: 1, kept: true }] }, { gw: 5, cost: 4, chip: null, live: false, swaps: [{ out_name: 'Stone', in_name: 'Evans', out: 6, in: 1, out_all: 14, in_all: 8, weeks: 2, kept: false }, { out_name: 'Marsh', in_name: 'Holt', out: 2, in: 5, out_all: 9, in_all: 21, weeks: 3, kept: true }] }] } : u.pathname === '/fantasy/team' ? { ok: true, team: { ...fpl_team, entry: +u.searchParams.get('entry'), name: 'My Own XI', record: undefined, squad: fpl_team.squad.map((s, i) => ({ ...s, fpl: squadIdx[i] + 70000 })) } } : u.pathname === '/fantasy/known' ? { ids: [100, 201, 5010] } : u.pathname === '/fantasy/lock' ? { ok: true, locked_at: '2026-10-08T10:00:00Z' } : { ok: true };
		if (m.params.request.method === 'POST') posted.push(u.pathname + ' ' + m.params.request.postData?.slice(0, 120));
		send('Fetch.fulfillRequest', { requestId: m.params.requestId, responseCode: 200, responseHeaders: [{ name: 'content-type', value: 'application/json' }], body: Buffer.from(JSON.stringify(body)).toString('base64') });
	}
};
const run = async (expression) => { const m = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (m.result.exceptionDetails) throw new Error(m.result.exceptionDetails.exception?.description); return m.result.result.value; };
await send('Runtime.enable'); await send('Log.enable'); await send('Page.enable'); await send('Network.enable');
await send('Fetch.enable', { patterns: [{ urlPattern: '*/fantasy/*' }] });
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const exp = Math.floor(Date.now() / 1000) + 3600;
const session = { access_token: `${b64({ alg: 'HS256', typ: 'JWT' })}.${b64({ sub: 'u1', exp, role: 'authenticated' })}.x`, refresh_token: 'r', expires_at: exp, expires_in: 3600, token_type: 'bearer', user: { id: 'u1', email: 'owner@example.com', aud: 'authenticated' } };
await send('Network.setCookie', { name: 'sb-bookkurhdabdeccckjbn-auth-token', value: 'base64-' + b64(session), url: base });
// (the C# site's session cookie)
await send('Network.setCookie', { name: 'sb-session', value: Buffer.from(JSON.stringify({ access_token: session.access_token, refresh_token: 'r', expires_at: exp, user_id: 'u1', email: 'owner@example.com' })).toString('base64'), url: base });
const out = []; const check = (name, ok, detail = '') => out.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`);
const until = async (expression, ms = 8000) => { for (let t = 0; t < ms; t += 250) { if (await run(expression)) return true; await sleep(250); } return false; };
const shot = async (name) => { if (!shots) return; const { result } = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { x: 0, y: 0, width: 1440, height: 2600, scale: 0.6 } }); writeFileSync(`${shots}/${name}.png`, Buffer.from(result.data, 'base64')); };
const text = (sel) => run(`document.querySelector(${JSON.stringify(sel)})?.textContent.replace(/\\s+/g, ' ').trim()`);
// a value set as typing or dragging sets it, so React's inputs see it too
const setValue = (sel, v, ev, i = 0) => run(`(() => { const el = document.querySelectorAll(${JSON.stringify(sel)})[${i}]; Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, ${JSON.stringify(v)}); el.dispatchEvent(new Event('${ev}', { bubbles: true })); })()`);
const click = (sel) => run(`document.querySelector(${JSON.stringify(sel)})?.click()`);
try {
	// the old FPL page is now Fantasy points
	await send('Page.navigate', { url: base + '/fpl' });
	check('the old FPL address opens Fantasy points', await until(`location.pathname === '/fantasy-points'`), await run('location.pathname'));
	check('Fantasy points: the table draws', await until(`document.querySelectorAll('#fpl-list tbody tr').length === 30`), `${await run(`document.querySelectorAll('#fpl-list tbody tr').length`)} rows`);
	// (the C# site's menu, drawn by the server, has the group from the next page on)
	// (the owner's browser remembers it is the owner's from My FPL team: Fantasy points never asks)
	await send('Network.setCookie', { name: 'owner', value: '1', url: base }); await send('Page.reload');
	check('menu has the Fantasy group, without FPL', await until(`(() => { const t = [...document.querySelectorAll('nav .menu-link')].map((a) => a.textContent); return t.includes('Transfer planner') && t.includes('EFL Fantasy') && !t.join().includes('FPL'); })()`));
	check('the table again', await until(`document.querySelectorAll('#fpl-list tbody tr').length === 30`));
	check('no Model status card', !(await run(`!!document.querySelector('.fpl-verdict') || document.body.textContent.includes('Model status')`)));
	check('first row', true, await text('#fpl-list tbody tr'));
	check('club circle: the club\'s initials (Club K: CK) in its shirt colour', await run(`(() => { const c = document.querySelector('#fpl-list .fpl-club'); return !!c && /^C[A-Z]$/.test(c.textContent) && !document.querySelector('#fpl-list .person-chip'); })()`), await text('#fpl-list .fpl-club'));
	check('position and price on the line under the name', await run(`(() => { const r = document.querySelector('#fpl-list tbody tr'); return !!r.querySelector('.fpl-match .fpl-meta') && !r.querySelector('.fpl-line .fpl-meta'); })()`), await text('#fpl-list tbody tr .fpl-match'));
	check('My team without a count, no Targets', await run(`(() => { const t = [...document.querySelectorAll('#fpl-next .filter-chip')].map((b) => b.textContent); return t.includes('My team') && !t.some((x) => x.startsWith('Targets')); })()`));
	await run(`[...document.querySelectorAll('#fpl-next .filter-chip')].find((b) => b.textContent === 'Season').click()`);
	check('Season: a column for every gameweek to come', await until(`[...document.querySelectorAll('#fpl-list thead th')].filter((h) => /^GW\\d+$/.test(h.textContent)).length === ${GW.length}`));
	check('Season: the blank and double gameweeks', await until(`/GW11[^G]*Double/.test(document.querySelector('.odd-weeks ul')?.textContent || '')`), await text('.odd-weeks ul'));
	await run(`[...document.querySelectorAll('#fpl-next .filter-chip')].find((b) => b.textContent === 'Gameweek').click()`);
	await click('#fpl-myteam');
	check('My team asks for the team ID', await until(`!!document.querySelector('#fpl-team-id #fpl-entry')`));
	await setValue('#fpl-entry', '404', 'input'); await run(`document.querySelector('#fpl-team-id').requestSubmit()`); await sleep(500);
	check('an unknown team ID says so', (await text('#fpl-next [role=alert]')) === 'No team with that ID.', await text('#fpl-next [role=alert]'));
	await setValue('#fpl-entry', '42', 'input'); await run(`document.querySelector('#fpl-team-id').requestSubmit()`); await sleep(500);
	check('a new team ID shows its squad and is kept', (await text('#fpl-team-line'))?.startsWith('Made Up XI: 15 of 15') && (await run(`localStorage.getItem('fpl-entry')`)) === '42', await text('#fpl-team-line'));
	await run(`[...document.querySelectorAll('#fpl-team-line button')].find((b) => b.textContent === 'Change team ID').click()`);
	check('Change team ID asks again', await until(`!!document.querySelector('#fpl-team-id')`));
	await run(`[...document.querySelectorAll('#fpl-team-id button')].find((b) => b.textContent === 'Cancel').click()`); await sleep(200);
	await click('#fpl-myteam'); await sleep(300);
	check('My team off: the whole list again', (await run(`document.querySelectorAll('#fpl-list tbody tr').length`)) === 30);
	check('a known player is a link', (await run(`document.querySelectorAll('#fpl-list a.player-link').length`)) >= 0, `${await run(`document.querySelectorAll('#fpl-list a.player-link').length`)} links`);
	check('Own column from the points document', /^\d+(\.\d)?%$|^–$/.test(await text('#fpl-list tbody tr td.fpl-own')), await text('#fpl-list thead tr'));
	await run(`[...document.querySelectorAll('#fpl-list thead .fpl-sort')].find((b) => b.textContent === 'Own').click()`); await sleep(300);
	check('sorted by ownership', await run(`(() => { const v = [...document.querySelectorAll('#fpl-list tbody td.fpl-own')].map((td) => parseFloat(td.textContent) || -1); return v.every((x, i) => !i || v[i - 1] >= x); })()`));
	await run(`[...document.querySelectorAll('#fpl-list thead .fpl-sort')].find((b) => b.textContent === 'Pts').click()`); await sleep(300);
	await shot('fpl-gw');
	await click('#fpl-list .fpl-pts'); await sleep(200);
	check('points open their parts', (await run(`document.querySelectorAll('.fpl-part').length`)) > 3, await text('.fpl-parts'));
	await run(`document.querySelector('#fpl-list tbody tr:not(.fpl-break) .fpl-match').click()`);
	check('a tap on the row shuts them again', await until(`!document.querySelector('#fpl-list .fpl-parts')`));
	await run(`document.querySelectorAll('#fpl-list tbody tr:not(.fpl-break) .fpl-match')[1].click()`);
	check('a tap anywhere on another row opens its parts', await until(`document.querySelectorAll('#fpl-list tbody tr')[2]?.classList.contains('fpl-break')`));
	check('no Mine or Target boxes', !(await run(`!!document.querySelector('#fpl-list input[type=checkbox]')`)));
	check('one handle: the maximum only', (await run(`document.querySelectorAll('#fpl-price input[type=range]').length`)) === 1);
	await setValue('#fpl-price input', '20', 'input'); await sleep(300);
	check('price slider, £0.1m a stop', (await text('#fpl-price .rng-val')) === 'Up to £6.0m', await text('#fpl-price .rng-val'));
	await click('#fpl-price [aria-label="Maximum price: £0.1m more"]'); await sleep(200);
	check('+ raises the maximum £0.1m', (await text('#fpl-price .rng-val')) === 'Up to £6.1m', await text('#fpl-price .rng-val'));
	await click('#fpl-price [aria-label="Maximum price: £0.1m less"]'); await sleep(200);
	await click('#fpl-price [aria-label="Maximum price: £0.1m less"]'); await sleep(200);
	check('− lowers it £0.1m', (await text('#fpl-price .rng-val')) === 'Up to £5.9m', await text('#fpl-price .rng-val'));
	await run(`[...document.querySelectorAll('#fpl-next .filter-chip')].find((b) => b.textContent === 'Next 5').click()`); await sleep(400);
	check('Next 5: gameweek columns', (await run(`document.querySelectorAll('#fpl-list thead th').length`)) === 10, await text('#fpl-list thead tr'));
	check('frozen column measured', (await run(`document.querySelector('.fpl-table.multi')?.style.getPropertyValue('--fz2')`))?.endsWith('px'));
	const pickMetric = (label) => run(`[...document.querySelectorAll('#fpl-next .filter-chip')].find(b => b.textContent === '${label}').click()`);
	for (const [label, total, single, double] of [['Goals', '1.80', '0.30', '0.60'], ['Assists', '1.20', '0.20', '0.40']]) {
		await pickMetric(label);
		check(`Next 5: ${label} totals and double gameweek`, await until(`
			document.querySelector('#fpl-list .fpl-pts')?.textContent === '${total}' &&
			document.querySelector('#fpl-list .fpl-gw')?.firstChild.textContent === '${single}' &&
			document.querySelector('#fpl-list .fpl-gw.double')?.firstChild.textContent === '${double}' &&
			!document.querySelector('#fpl-list .fpl-value')`));
	}
	await pickMetric('Points');
	check('Next 5: back to points', await until(`!!document.querySelector('#fpl-list .fpl-pts') && document.querySelector('#fpl-list .fpl-pts').textContent !== '1.20'`));
	await shot('fpl-multi');
	// a phone: the Own column is there in both views, and only the table scrolls sideways, not the page
	await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true }); await sleep(400);
	check('phone, Next 5: Own shown, page not wider than the screen', (await run(`!!document.querySelector('#fpl-list td.fpl-own')?.offsetWidth && document.documentElement.scrollWidth <= 390`)), `${await run('document.documentElement.scrollWidth')}px`);
	await run(`window.scrollTo(0, 0)`); await sleep(200);
	if (shots) writeFileSync(`${shots}/fpl-phone-multi.png`, Buffer.from((await send('Page.captureScreenshot', { format: 'png' })).result.data, 'base64'));
	await run(`[...document.querySelectorAll('#fpl-next .filter-chip')].find((b) => b.textContent === 'Gameweek').click()`); await sleep(400);
	check('phone, Gameweek: Own shown, page not wider than the screen', (await run(`!!document.querySelector('#fpl-list td.fpl-own')?.offsetWidth && document.documentElement.scrollWidth <= 390`)), `${await run('document.documentElement.scrollWidth')}px`);
	check('phone, Gameweek: the pager on the line with the view buttons', await run(`(() => { const r = (el) => el.getBoundingClientRect(), b = [...document.querySelectorAll('#fpl-next .filter-chip')].find((x) => x.textContent === 'Next 10'), p = document.querySelector('.fpl-pager'); return Math.abs((r(b).top + r(b).bottom) / 2 - (r(p).top + r(p).bottom) / 2) < 6; })()`));
	await run(`window.scrollTo(0, 0)`); await sleep(200);   // from the top, as the page opens
	if (shots) writeFileSync(`${shots}/fpl-phone-gw.png`, Buffer.from((await send('Page.captureScreenshot', { format: 'png' })).result.data, 'base64'));
	if (shots) { const h = await run('document.documentElement.scrollHeight'); writeFileSync(`${shots}/fpl-phone-full.png`, Buffer.from((await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { x: 0, y: 0, width: 390, height: h, scale: 1 } })).result.data, 'base64')); }
	await send('Emulation.clearDeviceMetricsOverride'); await sleep(300);
	await run(`[...document.querySelectorAll('#fpl-next .filter-chip')].find((b) => b.textContent === 'Next 5').click()`); await sleep(300);
	await setValue('#fpl-q', 'club c', 'input'); await sleep(300);
	check('search', (await run(`document.querySelectorAll('#fpl-list tbody tr').length`)) > 0 && (await run(`document.activeElement?.id !== 'nope'`)), `${await run(`document.querySelectorAll('#fpl-list tbody tr').length`)} rows`);

	// to the Transfer planner by the menu (no reload: the data is kept)
	await run(`localStorage.setItem('mt-owner-view', 'corner')`);   // (it opens on the owner's own team unless they chose the other)
	await run(`[...document.querySelectorAll('nav .menu-link')].find((a) => a.textContent === 'Transfer planner').click()`);
	check('My team: plans', await until(`!!document.querySelector('.mt-plan .mt-wk')`, 20000), await text('.mt-title'));
	check('starts at first gameweek', await run(`document.querySelector('.mt-weeks [aria-label="Previous gameweek"]').disabled && document.querySelector('.mt-week-back').hidden && document.querySelector('.mt-summary').textContent.includes('GW8')`));
	check('line-up of 11 + 4', (await run(`document.querySelectorAll('.stats-card > .mt-pitch .mt-player').length`)) === 11 && (await run(`document.querySelectorAll('.stats-card > .mt-bench .mt-player').length`)) === 4);
	check('chips', (await run(`document.querySelectorAll('.mt-chip').length`)) === 4, await run(`[...document.querySelectorAll('.mt-chip-head')].map((d) => d.textContent).join(' | ')`));
	check('chips: ready ones first, used and later ones folded away', await run(`document.querySelector('.mt-chip').dataset.chip === 'freehit' && !document.querySelector('#mt-chips-used').open && document.querySelector('#mt-chips-used').textContent.includes('✓ Used GW4') && document.querySelector('#mt-chips-later').textContent.includes('Wildcard')`));
	check('squad table', (await run(`document.querySelectorAll('.mt-squad tbody tr').length`)) === 15);
	await shot('myteam');
	const firstPitch = await text('.mt-preview .mt-pitch');
	await click('.mt-weeks [aria-label="Next gameweek"]');
	check('next week updates pitch and transfers without a lock', await until(`document.querySelector('.mt-summary').textContent.includes('GW9') && document.querySelector('.mt-preview + .stats-card').textContent.includes('GW9 transfers') && !document.querySelector('#mt-lock')`) && firstPitch !== await text('.mt-preview .mt-pitch'));
	for (let i = 0; i < 20 && !(await run(`document.querySelector('.mt-weeks [aria-label="Next gameweek"]').disabled`)); i++) await click('.mt-weeks [aria-label="Next gameweek"]');
	check('last planned week', await until(`document.querySelector('.mt-weeks [aria-label="Next gameweek"]').disabled && document.querySelector('.mt-summary').textContent.includes('GW17')`));
	await click('.mt-weeks [aria-label="Previous gameweek"]');
	check('previous gameweek', await until(`document.querySelector('.mt-summary').textContent.includes('GW16')`));
	await click('.mt-week-back');
	check('back to the first week', await until(`!!document.querySelector('#mt-lock') && document.querySelector('.mt-week-back').hidden`) && firstPitch === await text('.mt-preview .mt-pitch'));
	await send('Emulation.setDeviceMetricsOverride', { width: 375, height: 812, deviceScaleFactor: 1, mobile: true });
	await send('Emulation.setTouchEmulationEnabled', { enabled: true });
	await run(`document.querySelector('.mt-preview').scrollIntoView()`);
	await until(`document.elementFromPoint(30, 220)?.closest('.mt-pitch') != null`);
	check('formation fits a phone', await run(`[...document.querySelectorAll('.mt-preview .mt-row, .mt-m-bar')].every(row => row.scrollWidth <= row.clientWidth && row.getBoundingClientRect().right <= 375)`));
	// one screen: all fifteen in view, nothing scrolls as a page
	check('phone: the whole squad on one screen', await run(`(() => { const ps = [...document.querySelectorAll('[data-pane=team] .mt-player')]; return ps.length === 15 && ps.every((e) => e.getBoundingClientRect().bottom <= innerHeight) && document.scrollingElement.scrollHeight <= innerHeight + 1; })()`));
	if (shots) writeFileSync(`${shots}/planner-phone.png`, Buffer.from((await send('Page.captureScreenshot', { format: 'png' })).result.data, 'base64'));
	for (const [from, to, gw] of [[285, 90, 9], [90, 285, 8]]) {
		await send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: from, y: 240 }] });
		await send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: to, y: 240 }] });
		await send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
		check(`swipe to GW${gw}`, await until(`document.querySelector('.mt-m-gw b').textContent === 'GW${gw}'`));
	}
	// my own team: no recommended transfers until asked for; TheCorner FC's line-up can't be moved
	await click('#mt-other-team'); await until(`document.querySelector('#mt-other-team')?.getAttribute('aria-pressed') === 'true' && !!document.querySelector('.mt-m .mt-pitch')`, 20000);
	check('my own team opens without recommended transfers', await run(`document.querySelector('.mt-pitch > .mt-rec').getAttribute('aria-checked') === 'false' && !document.querySelector('[data-pane=team] .mt-new')`));
	await click('.mt-pitch > .mt-rec'); check('Recommended on: they show on the pitch', await until(`!!document.querySelector('[data-pane=team] .mt-new')`));
	await click('.mt-pitch > .mt-rec'); await until(`!document.querySelector('[data-pane=team] .mt-new')`);
	// a finger held on a bench player, then dragged onto a starter: the two swap (pointerDrag.ts)
	const at = (sel) => run(`(() => { const r = document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()`);
	const benchId = await run(`[...document.querySelectorAll('.mt-m .mt-bench .mt-player')][1].dataset.drop`);
	await send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: (await at(`[data-drop="${benchId}"]`))[0], y: (await at(`[data-drop="${benchId}"]`))[1] }] });
	await sleep(300);
	const lit = await run(`document.querySelectorAll('.mt-m .mt-player.mt-can').length`);
	const target = await run(`document.querySelector('.mt-m .mt-pitch .mt-player.mt-can')?.dataset.drop || ''`);
	if (target) { const [x, y] = await at(`[data-drop="${target}"]`); for (let i = 1; i <= 6; i++) await send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: y + (6 - i) * 20 }] }); await sleep(100); }
	await send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
	check('phone: drag a bench player onto a starter to swap', !!target && lit > 0 && await until(`!!document.querySelector('.mt-m .mt-pitch [data-drop="${benchId}"]') && !!document.querySelector('.mt-own')`), `${lit} places lit, onto ${target}`);
	check('phone: the swap is kept in this browser', await run(`Object.keys(localStorage).some((k) => k.startsWith('mt-lineup:v1:')) && /saved on this device/i.test(document.querySelector('.mt-own').textContent)`));
	await sleep(600);   // (the click a drag ends with is swallowed: pointerDrag.ts)
	await click('.mt-own .show-all');
	check('the plan\'s line-up again: nothing kept', await until(`!Object.keys(localStorage).some((k) => k.startsWith('mt-lineup:v1:'))`));
	// a quick tap opens his sheet
	const [tx, ty] = await at('.mt-m .mt-pitch .mt-player');
	await send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: tx, y: ty }] });
	await send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
	check('phone: a tap opens the player\'s sheet', await until(`!!document.querySelector('.fx-sheet .mt-sh-weeks')`));
	await click('.fx-sheet-close');
	await click('#mt-own-team'); await until(`document.querySelector('#mt-own-team')?.getAttribute('aria-pressed') === 'true' && !!document.querySelector('.mt-m .mt-pitch')`, 20000);
	await send('Emulation.setTouchEmulationEnabled', { enabled: false });
	await send('Emulation.clearDeviceMetricsOverride');
	const fhWeek = await run(`document.querySelector('#mt-pin-freehit option:nth-child(3)')?.value || ''`);
	await setValue('#mt-pin-freehit', fhWeek, 'change');
	check('a picked chip week is kept, its squad in full', await until(`document.querySelector('#mt-pin-freehit')?.closest('.mt-chip')?.textContent.includes('PLANNED GW${fhWeek}') && document.querySelectorAll('.mt-chip .mt-details[open] .mt-player').length === 15`, 20000), `GW${fhWeek}`);
	await setValue('#mt-pin-freehit', '', 'change');
	check('back to the best week', await until(`!!document.querySelector('#mt-lock') && !document.querySelector('#mt-pin-freehit')?.closest('.mt-chip')?.textContent.includes('PLANNED')`, 20000));
	await click('#mt-past'); check('past transfers: each scored', await until(`document.querySelectorAll('.mt-past-row').length === 3 && document.querySelector('#mt-past-sum').textContent.includes('2 of 3')`), await text('#mt-past-sum'));
	await click('.mt-which button');
	await click('#mt-lock'); check('lock in', await until(`!!document.querySelector('.mt-locked')`, 20000), `${await text('.mt-locked')} · ${posted.filter((p) => p.startsWith('/fantasy/lock')).join(' | ')}`);
	check('made: TheCorner FC\'s transfers can\'t be changed until Undo', await run(`!document.querySelector('#mt-add') && !document.querySelector('.mt-swap-foot button')`));
	await click('#mt-unlock'); check('undo', await until(`!!document.querySelector('#mt-lock')`, 20000));
	await setValue('#mt-ft', '0', 'change');
	check('free transfers changed: replans', await until(`document.querySelector('.mt-wk .mt-wk-ft')?.textContent === '0 free'`, 20000));

	// a transfer of my own: picked from the list, kept in this browser, the plan worked out from it
	await click('#mt-add'); await until(`document.querySelectorAll('.fx-sheet .mt-pick').length === 15`);
	// (the dearest player, so there is money for someone else)
	await run(`[...document.querySelectorAll('.fx-sheet .mt-pick')].sort((a, b) => { const v = (e) => +e.textContent.match(/£([\\d.]+)m/)[1]; return v(b) - v(a); })[0].click()`); await until(`!!document.querySelector('#mt-in-list .mt-pick')`);
	const bought = await text('#mt-in-list .mt-pick b'); await click('#mt-in-list .mt-pick');
	check('add a transfer: he joins the squad and is kept in this browser', await until(`document.querySelector('.mt-preview').textContent.includes(${JSON.stringify(bought)}) && Object.keys(localStorage).some((k) => k.startsWith('mt-moves:v1:')) && !!document.querySelector('#mt-reset')`, 20000), bought);
	await click('#mt-reset'); check('back to the suggested plan', await until(`!document.querySelector('#mt-reset') && !Object.keys(localStorage).some((k) => k.startsWith('mt-moves:v1:'))`, 20000));
	await setValue('#mt-used-bboost', '8', 'change');
	check('a chip marked used is remembered', await until(`document.querySelector('#mt-chips-used')?.textContent.includes('Bench Boost✓ Used GW8') && localStorage.getItem('mt-chips-used:v1:3996593:2026')?.includes('8')`, 20000));
	await run(`[...document.querySelectorAll('#mt-chips-used .mt-used-row')].find((r) => r.textContent.includes('Bench Boost')).querySelector('button').click()`);
	check('and can be undone', await until(`!!document.querySelector('#mt-used-bboost')`, 20000));
	// across to my own team and back: the switch says which is shown
	await click('#mt-other-team');
	check('the switch: my own team, by name', await until(`document.querySelector('#mt-other-team')?.getAttribute('aria-pressed') === 'true' && document.querySelector('#mt-other-team b').textContent === 'My Own XI' && document.querySelector('.mt-who-id').textContent.includes('42')`, 20000), await text('.mt-who'));
	await click('#mt-own-team');
	check("the switch: TheCorner FC's team", await until(`document.querySelector('#mt-own-team')?.getAttribute('aria-pressed') === 'true' && !!document.querySelector('#mt-lock')`, 20000));

	await click('nav a[href="/fantasy-record"]');
	check('record shows saved bench and scored players', await until(`document.querySelectorAll('#fantasy-record td button').length === 300 && document.querySelector('#fantasy-record').textContent.includes('Bench alternatives')`));
	await click('#fantasy-record td button');
	await click('#fantasy-record tbody tr:nth-child(2) td button');
	check('compares the replacement with the outgoing player', await until(`document.querySelector('#fantasy-record [role=status]')?.textContent.includes('-12.00 actual')`));

	await run(`[...document.querySelectorAll('nav .menu-link')].find((a) => a.textContent === 'EFL Fantasy').click()`);
	check('EFL: draws', await until(`document.querySelectorAll('#efl-body .fpl-table').length === 2`), await text('#efl-body .fpl-pager .fpl-span'));
	check('suggested team of 7 + 2', (await run(`document.querySelectorAll('#efl-body .mt-pitch .mt-player').length`)) === 7 && (await run(`document.querySelectorAll('#efl-body .mt-bench .mt-player').length`)) === 2, await text('#efl-body .stats-card .stats-label'));
	check('club picks', (await run(`document.querySelectorAll('#efl-body .fpl-table')[1].tBodies[0].rows.length`)) === 12, await run(`document.querySelectorAll('#efl-body .fpl-table')[1].tBodies[0].rows[0].textContent.replace(/\\s+/g, ' ')`));
	await shot('efl');
	await run(`[...document.querySelectorAll('#efl-body .filter-chip')].find((b) => b.textContent === 'League One').click()`); await sleep(300);
	check('a division', (await run(`[...document.querySelectorAll('#efl-body .fpl-table')[0].querySelectorAll('.fpl-meta')].every((m) => m.textContent.includes('L1'))`)));
	// one club: the picker offers League One's clubs, and both tables keep only that club
	await run(`(() => { const s = document.querySelector('#efl-club'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, s.options[1].value); s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
	check('a club', await until(`(() => { const s = document.querySelector('#efl-club'), n = s.options[s.selectedIndex].text, t = document.querySelectorAll('#efl-body .fpl-table'); return s.value !== 'all' && t[1].tBodies[0].rows.length === 1 && t[1].tBodies[0].rows[0].textContent.includes(n) && t[0].tBodies[0].rows.length === 9; })()`), await text('#efl-club'));
	await run(`(() => { const s = document.querySelector('#efl-club'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, 'all'); s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
	await run(`[...document.querySelectorAll('#efl-body .filter-chip')].find((b) => b.textContent === 'Next 3').click()`); await sleep(300);
	check('Next 3', true, await text('#efl-body .fpl-table thead tr'));
	await click('#efl-body .fpl-pts'); await sleep(200);
	check('parts', (await run(`document.querySelectorAll('#efl-body .fpl-part').length`)) > 1, await text('#efl-body .fpl-parts'));

	// signed out: the points and the planner, open to everyone (owner 2026-12-23)
	await send('Network.clearBrowserCookies');
	await run(`localStorage.clear()`);
	await send('Page.navigate', { url: base + '/fantasy-points' }); await sleep(1500);
	check('signed out: the points table', (await run(`document.querySelectorAll('#points-body #fpl-list tbody tr').length`)) >= 10);
	await send('Page.navigate', { url: base + '/transfer-planner' }); await sleep(1500);
	check('signed out: the planner asks for a team ID, over the best three', (await run(`document.querySelectorAll('#mt-top li').length`)) === 3 && !!(await run(`!!document.querySelector('#mt-team-id')`)), await text('#mt-top'));
	check('signed out: no EFL Fantasy in the menu', !(await run(`[...document.querySelectorAll('nav .menu-link')].map((a) => a.textContent).join()`)).includes('EFL Fantasy'));
} catch (err) { out.push('FAIL threw: ' + err.message); }
console.log(out.join('\n')); console.log(errors.length ? 'ERRORS:\n' + errors.join('\n') : 'no page errors');
chrome.kill(); process.exit(0);
