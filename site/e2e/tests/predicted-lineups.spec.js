// Predicted line-ups as a subscriber, with the round's elevens and figures stood in for (no account):
// one switch changes the figure under every player, and stays in view down the matches.
import { test, expect, fitsTheWidth, access } from './visitor.js';

const ROLES = ['GK', 'RB', 'CB', 'CB', 'LB', 'DM', 'CM', 'AM', 'RW', 'ST', 'LW'];
const MATCHES = 6;
const island = (name, props, cls = '') => `<div class="${cls}" data-island="${name}"><script type="application/json">${JSON.stringify(props)}</script></div>`;
const side = (t) => `<div class="plx-side"><p class="plx-club"><a href="/clubs">Club ${t}</a></p>${island('xi-starts', { email: 'player@example.com', rows: 5, xi: ROLES.map((r, i) => [t * 100 + i, `Player Surname${i}`, r, 70 + i]) })}</div>`;
const body = `<nav class="plx-pick"><p class="plx-pick-head"><span class="stats-label">Premier League round 18</span><a href="?m=all" data-plx="all" aria-current="true">Show all ${MATCHES}</a></p></nav>
	${island('xi-figure', {}, 'plx-figure')}
	<div class="stats-card plx-round"><ul class="plx-matches">${Array.from({ length: MATCHES }, (_, m) => `<li class="plx-match" data-match="${m}"><p class="plx-head"><a href="/matches">Club ${2 * m + 1} <i>v</i> Club ${2 * m + 2}</a><span class="plx-when">Sat 26 Dec · 15:00</span></p><div class="plx-sides">${side(2 * m + 1)}${side(2 * m + 2)}</div></li>`).join('')}</ul></div>
	<div class="stats-card plx-last"><div class="stats-label">Last round · Round 17</div><p class="plx-last-total"><b>176/220</b> starters predicted <span class="xi-score xi-score-good">80%</span></p>
	<details class="plx-last-all"><summary class="mt-btn">Show all 10 results</summary></details></div>`;

test('one switch turns every pitch from chance of starting to goals to assists', async ({ page, faults }) => {
	await page.route((u) => u.pathname === '/predicted-lineups', async (route) => {
		const res = await route.fetch({ headers: { ...route.request().headers(), ...access } });
		await route.fulfill({ response: res, body: (await res.text()).replace(/(<section class="panel" data-tab="predictedlineups"[^>]*>)[\s\S]*?<\/section>/, (_, open) => `${open}${body}</section>`) });
	});
	await page.route((u) => u.pathname === '/fantasy/starts', (route) => route.fulfill({ json: { ok: true, round: 18, kickoff: null, entitled: true, total: 1,
		rows: Array.from({ length: MATCHES * 2 }, (_, t) => ROLES.map((r, i) => ({ name: `Player Surname${i}`, pid: (t + 1) * 100 + i, start: 0.9, goals: i / 20, assists: 0.12 }))).flat() } }));
	await page.goto('/predicted-lineups');
	const seg = page.locator('.plx-figure'), figures = page.locator('.sp-pct'), all = MATCHES * 22;
	const is = (name) => expect(seg.getByRole('button', { name })).toHaveAttribute('aria-pressed', 'true');
	await is('Start %');
	await expect(figures.filter({ hasText: /^90%$/ })).toHaveCount(all);
	if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/top-${test.info().project.name}.png` });

	await page.locator('.plx-match').nth(MATCHES - 2).locator('.plx-sides').scrollIntoViewIfNeeded();
	await page.locator('#main').evaluate((m) => m.scrollBy(0, 200));
	await expect(seg).toBeInViewport({ ratio: 1 });
	await seg.getByRole('button', { name: 'Goals' }).click();
	await is('Goals');
	await expect(figures.filter({ hasText: /^0\.\d\d$/ })).toHaveCount(all);
	if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/down-${test.info().project.name}.png` });
	await seg.getByRole('button', { name: 'Assists' }).click();
	await expect(figures.filter({ hasText: /^0\.12$/ })).toHaveCount(all);
	expect(await fitsTheWidth(page)).toBe(true);

	// kept for the visit
	await page.reload();
	await is('Assists');
	await expect(figures.filter({ hasText: /^0\.12$/ })).toHaveCount(all);
});
