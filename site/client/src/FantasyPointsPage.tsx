// The Fantasy points page (/fantasy-points, T-104): every Premier League player's expected points
// by round, for anyone since 2026-12-23 (the owner's FPL page joined it 2026-12-13), with My team (the
// visitor's own squad by their team ID) and ownership, without the game's name (owner's decisions 2026-11-23, 2026-12-13).
import { Predictions } from './FplPage.tsx';
import { usePhone } from './FantasyParts.tsx';
import { usePoints } from './owner.ts';

// how the points are worked out: a card under the list, or a sheet on a phone
const about = <>
	<div className="stats-note">Each player's points are our model's prediction for his position under the usual fantasy scoring: minutes, goals, assists,
		clean sheets, goals conceded, saves, penalties, cards, bonus and defensive contributions. Goals come from our match predictions, shared out by each
		player's shots and chances; minutes from how often he starts and how long he plays; injured and suspended players count as out until they are due back,
		and doubtful ones at their chance of playing. Prices, positions and injury news are updated every night. Tap a player to see where his points come from.
		In the multi-round view, capitals are home games and lower case away, and a ? marks a match a cup tie may move: its points count in both rounds by how likely each is. Further ahead assumes today's form and fitness: a guide, not a pick list.</div>
	<div className="stats-note">The Corner FC is not affiliated with the Premier League or any fantasy football game.</div>
</>;

export function FantasyPointsPage({ email }: { email: string | null }) {
	const owner = usePoints();
	const phone = usePhone();
	return <div id="points-body">
		{owner.points !== 'ok'
			? <div className="stats-card"><div className="stats-label">Expected points</div>
				{owner.points === 'idle' || owner.points === 'busy'
					? <div className="stats-note">Loading…</div>
					: <>
						<div className="stats-note">Every Premier League player's expected fantasy points for every round left this season, with price, position and injury news. Free with an account.</div>
						{!email && <div className="mt-lock"><a role="button" className="mt-btn owner-signin" href="/account?view=signup">Create a free account</a></div>}
						{email && <div className="stats-note mt-warn" role="alert">{owner.error || "Couldn't load the points just now."}</div>}
					</>}
			</div>
			: <>
				<Predictions owner={owner} about={about} />
				{!phone && <div className="stats-card">
					<div className="stats-label">How the points are worked out</div>
					{about}
				</div>}
			</>}
	</div>;
}
