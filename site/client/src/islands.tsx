import type { FunctionComponent } from 'react';
import { createRoot } from 'react-dom/client';
import { accountBox, type AccountProps } from './AccountBox.tsx';
import { draftOf, DRAFT_KEY } from '../../../web/src/lib/beatTheModel.ts';
import { DualRange, PlayerRanges } from './DualRange.tsx';
import { fitDrawnPitches } from './fit.ts';
import { matchCards } from './MatchCards.tsx';
import { RankChart } from './RankChart.tsx';
import { WhoPicker } from './WhoPicker.tsx';

// The page parts React takes over, by the name in their data-island. The server drew each one
// already (so the page reads the same before this runs, and to search engines); its props are the
// JSON in its first <script type="application/json">. When the page swaps in the server's answer
// to a new choice (table.js), each part is handed its new props in an "island-props" event.
// (each island takes its own props, from the page)
const ISLANDS: Record<string, FunctionComponent<any>> = {
	'rank-chart': RankChart,
	'player-ranges': PlayerRanges,
	'player-age': DualRange,
	'who-picker': WhoPicker
};

// The fantasy pages and the game, fetched only where one of them is on the page
const LATER: Record<string, () => Promise<FunctionComponent<any>>> = {
	'club-picker': () => import('./ClubPicker.tsx').then((m) => m.ClubPicker),
	'squad-pitch': () => import('./SquadPitch.tsx').then(m => m.SquadPitch),
	'club-planner': () => import('./ClubPlanner.tsx').then((m) => m.ClubPlanner),
	fantasyrecord: () => import('./FantasyRecord.tsx').then((m) => m.FantasyRecord),
	myteam: () => import('./MyTeamPage.tsx').then((m) => m.MyTeamPage),
	efl: () => import('./EflPage.tsx').then((m) => m.EflPage),
	'fantasy-points': () => import('./FantasyPointsPage.tsx').then((m) => m.FantasyPointsPage),
	'xi-figure': () => import('./XiStarts.tsx').then((m) => m.XiFigure),
	'xi-starts': () => import('./XiStarts.tsx').then((m) => m.XiStarts),
	btm: () => import('./BeatTheModelPage.tsx').then((m) => m.BeatTheModelPage)
};

async function mount(el: HTMLElement) {
	const name = el.dataset.island ?? '';
	const Island = ISLANDS[name] ?? (LATER[name] ? await LATER[name]() : null);
	const data = el.querySelector(':scope > script[type="application/json"]');
	if (!Island || !data) return;
	const root = createRoot(el);
	const draw = (props: Record<string, unknown>) => root.render(<Island {...props} />);
	draw(JSON.parse(data.textContent || '{}'));
	el.addEventListener('island-props', (e) => draw((e as CustomEvent<Record<string, unknown>>).detail));
}
for (const el of document.querySelectorAll<HTMLElement>('[data-island]')) void mount(el);

// Predicted line-ups' finished matches: every name on their pitches in full
fitDrawnPitches();

// Match cards: their line-ups, model detail and squads, wherever a page has them
matchCards();

// The account box, on every page: opened by the menu's button and the "What subscribers get" links
const account = document.getElementById('account-root');
const accountData = account?.querySelector(':scope > script[type="application/json"]');
if (account && accountData) accountBox(account, JSON.parse(accountData.textContent || '{}') as AccountProps);

// The sign-up page from Beat the Model's "Save my picks" (T-132): the scores typed there, from this
// browser, go with the sign-up, so they're waiting wherever the emailed link is opened
const draftField = document.getElementById('signup-draft') as HTMLInputElement | null;
if (draftField) {
	try {
		const d = draftOf(localStorage.getItem(DRAFT_KEY));
		if (Object.keys(d).length) draftField.value = JSON.stringify(d);
	} catch { /* private mode: nothing kept */ }
}
