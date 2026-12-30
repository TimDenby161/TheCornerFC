// Beat the Model as a signed-in player, with the round and the saving stood in for (no account, no
// pick in the database): a match's two line-ups are done side by side, from Scores and from
// Line-ups, in every league; and the predicted XIs email box goes away for good by its ×.
import { test, expect, fitsTheWidth, access } from './visitor.js';

const at = (hours) => new Date(Date.now() + hours * 3600e3).toISOString();
const squad = (team) => [...'GGDDDDDDMMMMMMFFFF'].map((g, i) => [team * 100 + i, `Player Surname${i}`, g]);

async function player(page, { comp = 39 } = {}) {
	const saved = [];
	const teams = { 1: 'Home Town United', 2: 'Away City Rovers', 3: 'Third Albion', 4: 'Fourth Wanderers' };
	const games = [{ id: 11, home: 1, away: 2, kickoff: at(48) }, { id: 12, home: 3, away: 4, kickoff: at(50) }];
	await page.route((u) => u.pathname === '/beat-the-model', async (route) => {
		const res = await route.fetch({ headers: { ...route.request().headers(), ...access } });
		await route.fulfill({ response: res, body: (await res.text()).replace('"email":null', '"email":"player@example.com"') });
	});
	await page.route((u) => u.pathname.startsWith('/btm/') || u.pathname === '/email/prefs', (route) => {
		const u = new URL(route.request().url()), body = route.request().postDataJSON?.();
		const json = (o) => route.fulfill({ json: o });
		if (u.pathname === '/email/prefs') return json({ ok: true, asked: true, weekly: true });
		if (u.pathname === '/btm/round') return json({ ok: true, season: 2026, round: 18, comp, name: 'Player', teams,
			matches: games.map((g) => ({ ...g, status: 'NS', hg: null, ag: null, pick: null, points: null, model: null, model_points: null })) });
		if (u.pathname === '/btm/pick') return json({ ok: true, model: '1-1' });
		if (u.pathname === '/btm/xi/round') return json({ ok: true, season: 2026, round: 18, comp, name: 'Player', teams,
			matches: games.map((g) => ({ ...g, status: 'NS', close: at(46), sides: {} })) });
		if (u.pathname === '/btm/xi/squad') return json({ ok: true, players: squad(Number(u.searchParams.get('team'))), formation: '4-2-3-1', kit: ['aa1111', 'ffffff'] });
		if (u.pathname === '/btm/xi/pick') { saved.push(body); return json({ ok: true, pick: body.players.map((id) => [id, `Player ${id}`]), formation: body.formation }); }
		return json({ ok: false, error: 'not in this test' });
	});
	return saved;
}

// fills one team's pitch as this screen does it: a list per place on a phone, the squad under the pitch on a wide one
async function fill(page, team) {
	const box = team.locator('.xi-picker');
	const phone = !(await box.locator('.xi-bench').isVisible());
	const id = Number(await team.getAttribute('data-team'));
	const names = squad(id).filter((_, i) => i === 0 || (i >= 2 && i < 12)).map((p) => p[1]);
	for (let i = 0; i < 11; i++) {
		await box.locator(`[data-slot="${i}"]`).click();
		if (phone) await page.locator('.xi-sheet-row').filter({ hasText: new RegExp(`${names[i]}$`) }).click();
		else await box.locator('.xi-chip').filter({ hasText: new RegExp(`${names[i]}$`) }).click();
	}
}
const sideBySide = async (teams) => {
	const [a, b] = [await teams.nth(0).locator('.xi-pick-pitch').boundingBox(), await teams.nth(1).locator('.xi-pick-pitch').boundingBox()];
	expect(Math.abs(a.y - b.y)).toBeLessThan(2);
	expect(b.x).toBeGreaterThanOrEqual(a.x + a.width);
};

test('Scores on a phone: the match, its button and the round fit one screen, the rest behind Table & share', async ({ page, faults }) => {
	test.skip(page.viewportSize().width > 640, 'a phone');
	await player(page);
	await page.goto('/beat-the-model');
	await page.getByRole('button', { name: 'Home Town United goals: one more' }).click();
	await page.getByRole('button', { name: 'Lock in 1–0', exact: true }).click();
	const body = page.locator('#btm-body');
	await expect(body.locator('.btm-chip').first()).toContainText('1–0');
	expect(await body.evaluate((d) => d.scrollHeight - d.clientHeight)).toBeLessThanOrEqual(0);
	await page.getByRole('button', { name: 'Table & share' }).click();
	await expect(page.locator('#btm-challenge')).toBeVisible();
	await page.getByRole('button', { name: '← Scores' }).click();
	await expect(body.locator('.btm-face')).toBeVisible();
});

test('Scores: a score, then both line-ups under it, side by side', async ({ page, faults }) => {
	const saved = await player(page);
	await page.goto('/beat-the-model');
	const phone = await page.locator('.btm-deck').isVisible({ timeout: 100 }).catch(() => false) || (page.viewportSize().width <= 640);
	if (phone) {
		await page.getByRole('button', { name: 'Home Town United goals: one more' }).click();
		await page.getByRole('button', { name: 'Lock in and do the line-ups' }).click();
	} else {
		const row = page.locator('.btm-face[data-fixture="11"]');
		// the model's score is never there before the pick is
		await expect(row.locator('.btm-duel-model')).toContainText('Lock in to see');
		await row.locator('input').nth(0).fill('1');
		await row.locator('input').nth(1).fill('0');
		await row.getByRole('button', { name: 'Lock in 1–0', exact: true }).click();
		await expect(row.locator('.btm-duel-you')).toContainText('1–0');
		await expect(row.locator('.btm-duel-model')).toContainText('1–1');
		await row.locator('.btm-do-xi').click();
	}
	const teams = page.locator('.btm-xis[data-xis="11"] .xi-team');
	await expect(teams.locator('.xi-pick-pitch')).toHaveCount(2);
	await sideBySide(teams);
	expect(await fitsTheWidth(page)).toBe(true);
	await fill(page, teams.nth(0));
	// the other team's half-done XI stays while the first is locked in
	await teams.nth(0).locator('.btm-save').click();
	await expect(teams.nth(0).locator('.btm-save')).toHaveText('Locked in ✓');
	await fill(page, teams.nth(1));
	await expect(teams.nth(0).locator('.xi-slot.full')).toHaveCount(11);
	await teams.nth(1).locator('.btm-save').click();
	await expect(teams.nth(1).locator('.btm-save')).toHaveText('Locked in ✓');
	expect(saved.map((s) => [s.fixture, s.team, new Set(s.players).size])).toEqual([[11, 1, 11], [11, 2, 11]]);
	// put away and back: nothing lost
	if (phone) {
		await page.getByRole('button', { name: '← Scores' }).click();
		await expect(page.locator('.btm-face .btm-duel-you')).toContainText('1–0');
	} else await page.locator('.btm-face[data-fixture="11"] .btm-do-xi').click();
	await expect(teams.first()).toBeHidden();
	await expect(page.locator('.btm-do-xi').first()).toHaveText('Line-ups: 2 of 2 picked');
	await page.locator('.btm-do-xi').first().click();
	await expect(teams.nth(1).locator('.xi-slot.full')).toHaveCount(11);
});

for (const comp of [39, 40, 41, 42]) test(`Line-ups, league ${comp}: a match opens both teams side by side`, async ({ page, faults }) => {
	await player(page, { comp });
	await page.goto(`/beat-the-model?game=xi${comp === 39 ? '' : `&c=${comp}`}`);
	const match = page.locator('.xi-match[data-fixture="12"]');
	await match.locator('.xi-open').click();
	await expect(match.locator('.xi-pick-pitch')).toHaveCount(2);
	await sideBySide(match.locator('.xi-team'));
	expect(await fitsTheWidth(page)).toBe(true);
});

test('the predicted XIs email box is put away for good by its ×', async ({ page, faults }) => {
	await page.goto('/predicted-lineups');
	await expect(page.locator('#xi-email')).toBeVisible();
	await page.locator('[data-xi-email-close]').click();
	await expect(page.locator('#xi-email')).toBeHidden();
	for (const path of ['/beat-the-model', '/predicted-lineups', '/']) {
		await page.goto(path);
		await expect(page.locator('#xi-email')).toBeHidden();
	}
});
