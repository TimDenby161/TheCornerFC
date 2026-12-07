// The round card (T-130, owner's decision 2026-12-07): the player's round against the model as a
// picture to share, drawn here in the browser (nothing on the server, nothing stored), with their
// challenge link, so a friend who opens it plays against them. The phone's share sheet sends the
// picture where it can; otherwise the picture is saved, and WhatsApp and X get the words and link.
import { useEffect, useRef, useState } from 'react';
import { shareScore, shareText, shareVerdict, xPostUrl, challengeUrl, type BtmMatch } from '../../../web/src/lib/beatTheModel.ts';

const W = 1200, H = 675;                     // X's and WhatsApp's large picture
const PITCH = '#0e3b29', CHALK = '#f2f4ec', MINT = '#5cc08c', LINE = 'rgba(242,244,236,0.22)';
const FONT = '"Archivo", system-ui, -apple-system, "Segoe UI", sans-serif';

export function drawRoundCard(c: HTMLCanvasElement, round: number | null, name: string | null, s: ReturnType<typeof shareScore>) {
	const g = c.getContext('2d');
	if (!g) return;
	g.fillStyle = PITCH; g.fillRect(0, 0, W, H);
	// the pitch's halfway line and centre circle, faint
	g.strokeStyle = LINE; g.lineWidth = 3;
	g.beginPath(); g.moveTo(W / 2, 150); g.lineTo(W / 2, 520); g.stroke();
	g.beginPath(); g.arc(W / 2, 335, 92, 0, Math.PI * 2); g.stroke();
	g.textBaseline = 'alphabetic';
	// the name, top left; the game, top right
	g.textAlign = 'left'; g.fillStyle = CHALK; g.font = `800 40px ${FONT}`;
	g.fillText('TheCorner', 64, 92);
	const w = g.measureText('TheCorner ').width;
	g.fillStyle = MINT; g.fillText('FC', 64 + w, 92);
	g.textAlign = 'right'; g.fillStyle = CHALK; g.font = `700 26px ${FONT}`;
	g.fillText(`BEAT THE MODEL · ${round ? `ROUND ${round}` : 'THIS ROUND'}`, W - 64, 88);
	// the two scores either side of the halfway line
	g.textAlign = 'center';
	g.font = `900 200px ${FONT}`;
	g.fillStyle = s.you >= s.model ? MINT : CHALK; g.fillText(String(s.you), W / 4 + 20, 395);
	g.fillStyle = s.model > s.you ? MINT : CHALK; g.fillText(String(s.model), (3 * W) / 4 - 20, 395);
	g.fillStyle = CHALK; g.font = `700 30px ${FONT}`;
	g.fillText((name || 'Me').toUpperCase(), W / 4 + 20, 455);
	g.fillText('THE MODEL', (3 * W) / 4 - 20, 455);
	// the verdict, and what it's out of
	g.font = `800 40px ${FONT}`;
	g.fillText(shareVerdict(s), W / 2, 575);
	g.fillStyle = 'rgba(242,244,236,0.75)'; g.font = `600 26px ${FONT}`;
	g.fillText(`${s.done ? 'From' : 'So far, from'} ${s.marked} ${s.marked === 1 ? 'match' : 'matches'} · Can you beat us? thecornerfc.com`, W / 2, 625);
}

export function RoundCard({ round, matches, name, code }: { round: number | null; matches: BtmMatch[]; name: string | null; code: string | null }) {
	const s = shareScore(matches);
	const canvas = useRef<HTMLCanvasElement>(null);
	const [file, setFile] = useState<File | null>(null);
	const [saved, setSaved] = useState(false);
	const key = `${round}-${name}-${s.you}-${s.model}-${s.marked}-${s.done}`;
	useEffect(() => {
		const c = canvas.current;
		if (!c || !s.marked) return;
		let gone = false;
		// the site's own font, once loaded, so the picture matches the page
		void document.fonts.load(`900 200px ${FONT}`).catch(() => undefined).then(() => {
			if (gone) return;
			drawRoundCard(c, round, name, s);
			c.toBlob((b) => { if (!gone && b) setFile(new File([b], `beat-the-model-round-${round ?? ''}.png`, { type: 'image/png' })); }, 'image/png');
		});
		return () => { gone = true; };
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [key]);
	if (!s.marked) return null;
	const url = challengeUrl(location.origin, code);
	const text = shareText(round, s);
	const canFiles = !!file && typeof navigator.canShare === 'function' && navigator.canShare({ files: [file] });
	const shareCard = () => { if (file) void navigator.share({ files: [file], text: `${text}\n${url}` }).catch(() => { /* closed */ }); };
	const save = () => {
		if (!file) return;
		const a = document.createElement('a');
		a.href = URL.createObjectURL(file); a.download = file.name;
		a.click();
		setTimeout(() => URL.revokeObjectURL(a.href), 10000);
		setSaved(true);
	};
	return <div className="stats-card" id="btm-round-card">
		<div className="stats-label">Share your round</div>
		<canvas ref={canvas} width={W} height={H} className="btm-card-canvas" role="img" aria-label={`${text}`} />
		<div className="btm-name btm-share">
			{canFiles && <button type="button" className="mt-btn btm-save" id="btm-card-share" onClick={shareCard}>Share the card</button>}
			<button type="button" className={canFiles ? 'filter-chip' : 'mt-btn btm-save'} id="btm-card-save" disabled={!file} onClick={save}>{saved ? 'Saved' : 'Save the picture'}</button>
			<a className="filter-chip" href={`https://wa.me/?text=${encodeURIComponent(`${text}\n${url}`)}`} target="_blank" rel="noopener noreferrer">WhatsApp</a>
			<a className="filter-chip" id="btm-card-x" href={xPostUrl(text, url)} target="_blank" rel="noopener noreferrer">Post on X</a>
		</div>
		<div className="stats-note">Your link makes whoever plays from it your rival: after each round you'll both see who did better.</div>
	</div>;
}
