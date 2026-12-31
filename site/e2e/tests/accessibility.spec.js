// axe's serious and critical findings on the pages most visitors see.
import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './visitor.js';

// (`free`: the round's free match, the one match page open to everyone)
for (const path of ['free', '/club/42', '/club/42/matches', '/club/42/xi', '/club/42/formations', '/club/42/history', '/club/42/planner', '/club-planner', '/league/39/table', '/league/39/projected', '/league/39/matches', '/league/39/clubs', '/country/England', '/leagues', '/nations', '/nation/England', '/nation/England/xi', '/nation/England/formations', '/nation/England/players', '/player/1100', '/player/1100/stats', '/player/1100/matches', '/player/1100/career', '/', '/clubs', '/players', '/matches', '/stats', '/record', '/lineups?src=history', '/methodology', '/beat-the-model', '/fantasy-points', '/transfer-planner', '/predicted-lineups', '/account?view=signin', '/account?view=signup', '/account?view=subscribe']) {
	test(`${path} has no serious accessibility fault`, async ({ page }) => {
		if (path === 'free') {
			await page.goto('/predicted-lineups');
			await page.goto(await page.locator('main a[href^="/match/"]').first().getAttribute('href'));
			await expect(page.locator('.match-page')).toBeVisible();
		} else await page.goto(path);
		// (the account forms' bot check, Cloudflare's own, never leaves the network idle; it isn't ours to mark)
		if (path.startsWith('/account')) await expect(page.locator('#account-body')).toBeVisible();
		else await page.waitForLoadState('networkidle');
		const { violations } = await new AxeBuilder({ page }).exclude('#account-botcheck').withTags(['wcag2a', 'wcag2aa']).analyze();
		const serious = violations.filter((v) => ['serious', 'critical'].includes(v.impact));
		expect(serious.map((v) => `${v.id} (${v.nodes.length}): ${v.nodes[0].target}`)).toEqual([]);
	});
}
