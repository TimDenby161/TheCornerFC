// Each Premier League player's chance of starting the next round, with his expected goals and assists (owner 2026-12-13): the figures
// under the predicted elevens on Predicted line-ups (XiStarts.tsx). The server answers
// /fantasy/starts with every player in order; a free account gets the figures for the top three
// only (the rest locked, never reordered or dropped), a subscriber all of them.
export type StartRow = {
	name: string; team: string; short: string; opponent: string; home: boolean; position: string;
	start: number | null; sixty: number | null; minutes: number | null; points: number | null; news: string | null;
	pid?: number | null; teamId?: number | null; goals?: number | null; assists?: number | null;
};
export type StartsAnswer = { ok: boolean; error?: string; round: number | null; kickoff: string | null; entitled: boolean; total: number; rows: StartRow[] };

const FAILED: StartsAnswer = { ok: false, error: "Couldn't load the figures just now.", round: null, kickoff: null, entitled: false, total: 0, rows: [] };
// One question a page: every pitch shares it
let asked: Promise<StartsAnswer> | null = null;
export function loadStarts(): Promise<StartsAnswer> {
	asked ??= fetch('/fantasy/starts', { credentials: 'same-origin' }).then((r) => r.json() as Promise<StartsAnswer>).catch(() => FAILED);
	return asked;
}
