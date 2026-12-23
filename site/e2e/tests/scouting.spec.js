import { test, expect, fitsTheWidth } from './visitor.js';

test('scouting filters combine and a shortlist survives reloads', async ({ page, faults }) => {
	await page.goto('/players');
	const stars = page.locator('.scout-star');
	await stars.first().click();
	await stars.nth(1).click();
	await expect(page.locator('#shortlist')).toContainText('2');
	// (the quick choices are in Filters, a panel of its own below the wide layout)
	const filters = page.locator('#more-filters');
	if (await filters.isVisible()) await filters.click();
	await page.getByRole('link', { name: 'Under 21', exact: true }).click();
	await expect(page).toHaveURL(/age=-20/);
	await page.getByRole('link', { name: '900+ mins' }).click();
	await expect(page).toHaveURL(/mins=900-/);
	await expect(page.locator('.col-age').nth(1)).toBeVisible();
	expect(await page.locator('tbody .col-age').evaluateAll(cells => cells.every(c => Number(c.textContent) < 21))).toBe(true);
	expect(await fitsTheWidth(page)).toBe(true);
	await page.locator('.scout-reset').click();
	await expect(page).toHaveURL(/\/players$/);
	await page.reload();
	await page.locator('#shortlist').click();
	await expect(stars).toHaveCount(2);
	await expect(page.locator('.scout-star[aria-pressed="true"]')).toHaveCount(2);
	await page.locator('th.col-age a').click();
	await expect(stars).toHaveCount(2);
	await stars.first().click();
	await expect(stars).toHaveCount(1);
	await page.locator('.scout-active').click();
	await expect(page).not.toHaveURL(/list=/);
	await expect(page.locator('#shortlist')).toContainText('1');
});

test('skill sorting leaves room for names on small phones', async ({ page, faults }) => {
	await page.setViewportSize({ width: 340, height: 740 });
	await page.goto('/players?pos=ST&sort=k_finishing');
	await expect(page.locator('th.col-skill')).toBeVisible();
	expect(await page.locator('.pl-text').first().evaluate(el => el.clientWidth)).toBeGreaterThan(60);
	expect(await fitsTheWidth(page)).toBe(true);
});

test('opening a shared list leaves personal picks alone and search stays scoped', async ({ page, faults }) => {
	await page.goto('/players');
	const stars = page.locator('.scout-star');
	const shared = await stars.nth(1).getAttribute('data-save');
	await stars.first().click();
	await page.goto('/players?list=' + shared);
	await expect(stars).toHaveCount(1);
	await expect(stars).toHaveAttribute('aria-pressed', 'false');
	await page.locator('#table-search').fill('zzzzzzzzzz');
	await expect(page.locator('.empty-state')).toBeVisible();
	await page.locator('.scout-reset').click();
	await expect(stars).toHaveCount(1);
	await expect(stars).toHaveAttribute('data-save', shared);
	await page.locator('#shortlist').click();
	await expect(stars).toHaveAttribute('aria-pressed', 'true');
	await expect(stars).not.toHaveAttribute('data-save', shared);
});
