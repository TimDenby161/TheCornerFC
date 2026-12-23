// A visitor with no account: every page opens, the lists fill, and the paid parts stay locked.
import { test, expect, fitsTheWidth } from './visitor.js';

for (const path of ['/', '/clubs', '/players', '/leagues', '/nations', '/managers', '/matches', '/stats', '/record', '/lineups', '/methodology', '/terms', '/privacy', '/beat-the-model', '/fantasy-points', '/transfer-planner', '/club-planner', '/predicted-lineups']) {
	test(`${path} opens and fits the width`, async ({ page, faults }) => {
		const response = await page.goto(path);
		expect(response.status()).toBe(200);
		await expect(page.locator('main, .text-page, article').first()).toBeVisible();
		expect(await fitsTheWidth(page)).toBe(true);
	});
}

test('manager names stay readable when the window narrows', async ({ page, faults }) => {
	await page.goto('/managers');
	const names = page.locator('table.managers .club-cell > .team-link');
	await expect(names.first()).toBeVisible();
	for (const width of [950, 640, 375]) {
		await page.setViewportSize({ width, height: 812 });
		expect(await names.evaluateAll(links => links.every(a =>
			a.clientWidth > 0 && a.scrollWidth <= a.clientWidth && a.scrollHeight <= a.clientHeight
		))).toBe(true);
	}
});

test('on a phone the managers list is name, rating, career and club +/-, with nothing off to the side', async ({ page, faults }) => {
	await page.setViewportSize({ width: 375, height: 812 });
	await page.goto('/managers');
	const heads = page.locator('table.managers thead th');
	await expect(heads.first()).toBeAttached();
	expect(await heads.evaluateAll(ths => ths.filter(th => th.offsetWidth > 0).map(th => th.textContent.trim())))
		.toEqual(['Manager', 'Rating', 'Career +/-', 'Club +/-']);
	expect(await page.locator('table.managers').evaluate(t => t.parentElement.scrollWidth <= t.parentElement.clientWidth)).toBe(true);
});

// Home leads with who starts (owner, 2026-12-13: FC becomes a fantasy team helper), on Predicted
// line-ups since 2026-12-14; the ratings are the first slide's button under it
test('the home page sends a visitor to Predicted line-ups, and to the ratings', async ({ page, faults }) => {
	await page.goto('/');
	await page.locator('.home-lead .home-go').click();
	await expect(page).toHaveURL(/\/predicted-lineups/);
	await expect(page.locator('.plx-offer')).toBeVisible();
	await page.goto('/');
	await page.locator('.home-slide .home-go[href="/clubs"]').first().click();
	await expect(page).toHaveURL(/\/clubs/);
	await expect(page.locator('table.clubs tbody tr').first()).toBeVisible();
});

// The first screen of a phone says what the site does, whole, with the way in on it (owner, 2026-12-23)
test('on a phone the home page says what the site does on its first screen', async ({ page, isMobile }) => {
	test.skip(!isMobile, 'the wide layout has it all on one screen');
	await page.goto('/');
	await expect(page.locator('.home-asks li')).toHaveCount(4);
	await expect(page.locator('.home-lead .home-go')).toBeInViewport({ ratio: 1 });
});

// Predicted line-ups opens on the round's biggest match; another is a tap away, or all of them (owner, 2026-12-23)
test('predicted line-ups shows one match at a time, picked from the round', async ({ page, faults }) => {
	await page.goto('/predicted-lineups');
	const chips = page.locator('.plx-pick .btm-chip'), open = page.locator('.plx-match:visible');
	test.skip(await chips.count() < 2, 'no round to pick from');
	await expect(open).toHaveCount(1);
	const other = page.locator('.plx-pick .btm-chip:not([aria-current])').first();
	const id = await other.getAttribute('data-plx');
	await other.click();
	await expect(open).toHaveCount(1);
	await expect(open).toHaveAttribute('data-match', id);
	await expect(page).toHaveURL(new RegExp(`m=${id}`));
	await page.reload();
	await expect(open).toHaveAttribute('data-match', id);
	await page.locator('.plx-pick a[data-plx="all"]').click();
	await expect(open).toHaveCount(await chips.count());
});

// Leagues and Nations are narrowed from the same menu as the other lists (owner, 2026-12-23)
test('leagues and nations are filtered by part of the world', async ({ page, faults }) => {
	for (const [path, menu, value] of [['/leagues', '#league-filters', 'Europe'], ['/nations', '#nation-filters', 'CONMEBOL']]) {
		await page.goto(path);
		const trigger = page.locator(`${menu} .menu-trigger`);
		if (await trigger.isVisible()) await trigger.click();
		await page.locator(`${menu} button[value="${value}"]`).click();
		await expect(page).toHaveURL(new RegExp(`c=${value}`));
		await expect(page.locator('table tbody tr').first()).toBeVisible();
	}
});

test('the clubs list fills and a club opens', async ({ page, faults }) => {
	await page.goto('/clubs');
	const rows = page.locator('table.clubs tbody tr');
	await expect(rows.first()).toBeVisible();
	expect(await rows.count()).toBeGreaterThan(10);
	await rows.first().locator('a').first().click();
	await expect(page).toHaveURL(/\/club\/\d+/);
	await expect(page.locator('h1, h2').first()).toBeVisible();
});

test('the players list keeps its order behind the paywall', async ({ page, faults }) => {
	await page.goto('/players');
	const rows = page.locator('table.players tbody tr');
	await expect(rows.first()).toBeVisible();
	expect(await rows.count()).toBeGreaterThan(50);
	const names = await rows.locator('td').nth(1).allInnerTexts();
	expect(names.length).toBeGreaterThan(0);
	// past the free part the list carries on, with the rating hidden and the row still there
	const last = await rows.last().innerText();
	expect(last.length).toBeGreaterThan(0);
	expect(last).toContain('–');
});

test('an address picks the position', async ({ page, faults }) => {
	await page.goto('/players?pos=GK');
	const rows = page.locator('table.players tbody tr');
	await expect(rows.first()).toBeVisible();
	await expect(rows.first()).toContainText('GK');
});

test('a match to come shows its chances and locks the paid parts', async ({ page, faults }) => {
	await page.goto('/matches');
	await expect(page.locator('#matches-list')).toBeVisible();
	const next = page.getByRole('link', { name: /next/i }).or(page.getByRole('button', { name: /next/i })).first();
	const locked = page.locator('#matches-list .paid-lock');
	for (let i = 0; i < 7 && !(await locked.count()); i += 1) {
		if (!(await next.count())) break;
		await next.click();
		await page.waitForLoadState('domcontentloaded');
	}
	// each match is a short row: a tap on a locked one opens its line-ups, which say they are for
	// subscribers; one with no line-ups goes to its own page, which shows what is locked
	const withXi = page.locator('#matches-list .match-card[data-lineups="1"]:has(.paid-lock) .match-teams');
	if (await withXi.count()) {
		await withXi.first().click();
		await expect(page.locator('#matches-list .fixture-lineup-panel').first()).toContainText('for subscribers');
	} else {
		await page.locator('#matches-list .match-card:has(.paid-lock) .match-teams').first().click();
		await expect(page).toHaveURL(/\/match\/\d+/);
		await expect(page.locator('.paid-lock').first()).toBeVisible();
	}
});

test('on a phone, a tap on a country in the league menu opens it, and a league in it is one tap away', async ({ page, isMobile }) => {
	test.skip(!isMobile, 'touch screens only: a mouse opens a country by hovering');
	await page.goto('/matches');
	await page.locator('#match-filters .menu-trigger').tap();
	const england = page.locator('#match-filters .cgroup > button[data-group]', { hasText: 'England' }).first();
	await england.tap();
	await expect(page).toHaveURL(/\/matches$/);
	await page.locator('#match-filters .league-list button', { hasText: 'League Two' }).first().tap();
	await expect(page).toHaveURL(/[?&]c=42\b/);
});

test('the free-account banner closes with its ×, and stays closed on the next page', async ({ page }) => {
	await page.goto('/matches?c=39');
	const banner = page.locator('.play-banner');
	test.skip(!(await banner.count()), 'no Premier League match to come on this round');
	await page.locator('.play-banner-close').click();
	await expect(banner).toBeHidden();
	await page.reload();
	await expect(banner).toBeHidden();
});

test('the Admin area sends a signed-out visitor to sign in', async ({ page, faults }) => {
	await page.goto('/admin');
	await expect(page).toHaveURL(/\/account/);
});

test('a page that does not exist says so in the site\'s own look', async ({ page }) => {
	const response = await page.goto('/no-such-page');
	expect(response.status()).toBe(404);
	await expect(page.locator('.not-found')).toBeVisible();
});
