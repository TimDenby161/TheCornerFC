// axe's serious and critical findings on the pages most visitors see.
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './visitor.js';

for (const path of ['/', '/clubs', '/players', '/matches', '/stats', '/methodology', '/beat-the-model', '/fantasy-points', '/predicted-lineups', '/account?view=signin', '/account?view=signup', '/account?view=subscribe']) {
	test(`${path} has no serious accessibility fault`, async ({ page }) => {
		await page.goto(path);
		// (the account forms' bot check, Cloudflare's own, never leaves the network idle; it isn't ours to mark)
		if (path.startsWith('/account')) await expect(page.locator('#account-body')).toBeVisible();
		else await page.waitForLoadState('networkidle');
		const { violations } = await new AxeBuilder({ page }).exclude('#account-botcheck').withTags(['wcag2a', 'wcag2aa']).analyze();
		const serious = violations.filter((v) => ['serious', 'critical'].includes(v.impact));
		expect(serious.map((v) => `${v.id} (${v.nodes.length}): ${v.nodes[0].target}`)).toEqual([]);
	});
}
