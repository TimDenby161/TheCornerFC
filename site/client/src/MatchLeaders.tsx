import { useMemo } from 'react';
import { shortName } from '../../../web/src/lib/club.ts';
import type { PredDoc } from '../../../web/src/lib/fantasy.ts';
import type { Side } from './MatchCards.tsx';
import { useMatchForecast } from './owner.ts';

type Starter = Pick<NonNullable<Side['small']>[number], 'id' | 'name' | 'rank'>;
type Team = Pick<Side, 'team'> & { small: Starter[] | null };

// A league fixture is unique by home and away club in the forecast window. Don't
// sum a double gameweek or take the player's next match against another opponent.
export function leaders(doc: PredDoc | null, sides: Team[]) {
	const fields = doc?.fields ?? [], cells = doc?.cell_fields ?? [];
	const pid = fields.indexOf('player'), team = fields.indexOf('team');
	const opp = cells.indexOf('opponent'), home = cells.indexOf('home');
	const g = cells.indexOf('goals'), a = cells.indexOf('assists');
	const groups = sides.map((side, i) => {
		const xi = new Map(side.small?.map((p) => [p.id, p]));
		const list = [];
		if (doc && side.team != null) {
			for (const [j, row] of doc.players.entries()) {
				if (row[team] !== side.team) continue;
				const player = xi.get(Number(row[pid]));
				if (!player) continue;
				const matches = doc.cells[j]?.filter((c) => c[opp] === sides[1 - i].team && c[home] === (i === 0));
				if (matches?.length !== 1) continue;
				const goals = matches[0][g], assists = matches[0][a];
				if (typeof goals !== 'number' || typeof assists !== 'number' || !Number.isFinite(goals + assists)) continue;
				list.push({ player, goals, assists, total: goals + assists });
			}
		}
		return list.sort((x, y) => y.total - x.total || y.goals - x.goals).slice(0, 3);
	});
	return groups.every((group) => group.length) ? groups : null;
}

export default function MatchLeaders({ sides, source }: { sides: Side[]; source?: 'fpl' | 'efl' }) {
	const doc = useMatchForecast(source);
	const forecasts = useMemo(() => leaders(doc, sides), [doc, sides]);
	const ranked = sides.map((s) => (s.small ?? []).filter((p) => s.ranks && p.rank != null)
		.sort((x, y) => y.rank! - x.rank!).slice(0, 3));
	if (!forecasts && ranked.some((group) => !group.length)) return null;
	const peak = Math.max(0.01, ...forecasts?.flat().map((p) => p.total) ?? []);
	return <section className="match-leaders">
		<h3>{forecasts ? 'Goal involvement' : 'Top rated starters'}</h3>
		{sides.map((side, i) => <div className="ml-group" key={side.team}>
			<div className="ml-head"><b>{side.name}</b>
				{forecasts ? <><span title="Expected goals">expG</span><span title="Expected assists">expA</span></> : <span>Ability</span>}
			</div>
			{forecasts ? forecasts[i].map(({ player, goals, assists }) =>
				<a key={player.id} href={`/player/${player.id}`} title={player.name}>
					<b>{shortName(player.name)}</b><span>{goals.toFixed(2)}</span><span>{assists.toFixed(2)}</span>
					<svg aria-hidden="true" viewBox="0 0 100 3" preserveAspectRatio="none">
						<rect width={100 * goals / peak} height="3" />
						<rect x={100 * goals / peak} width={100 * assists / peak} height="3" />
					</svg>
				</a>) : ranked[i].map((p) =>
				<a key={p.id} href={`/player/${p.id}`} title={p.name}><b>{shortName(p.name)}</b><span>{Math.round(p.rank!)}</span></a>)}
		</div>)}
	</section>;
}
