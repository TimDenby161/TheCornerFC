"""A rolling record for the private owner team document. Never publish to site files."""
import json
from ..publish.site_fantasy import PUBLISHED_FANTASY_PARAMS


def record(conn, season):
    model = json.loads(PUBLISHED_FANTASY_PARAMS.read_text())['version_name']
    # Pick the snapshot before expanding its players. A corrected deadline invalidates
    # snapshots made for the old one. Never substitute a partial result for a final score.
    rows = conn.execute("""
        with chosen as (
            select distinct on (s.event_id) s.event_id, s.captured_at, s.snapshot_id, s.input_capture_id
            from fantasy_prediction_snapshots s join model_versions m using (model_version_id)
            join fpl_gameweek_deadlines d on d.season=s.season and d.event_id=s.event_id
            where s.source='prospective' and s.season=%s and m.version_name=%s
              and s.effective_at=d.deadline and s.created_at<d.deadline and s.captured_at<d.deadline
              and d.deadline<=now()
            order by s.event_id desc, s.captured_at desc, s.snapshot_id desc limit 12
        )
        select w.event_id, w.captured_at, final.result_capture_id is not null,
               (p->>'api_player_id')::int, st.web_name, st.position,
               (p->>'expected_points')::float, (p->>'exp_minutes')::float, r.total_points, r.minutes
        from chosen w join fantasy_prediction_snapshots s using(snapshot_id)
        left join lateral (select result_capture_id from fpl_result_captures rc
            where rc.season=s.season and rc.event_id=w.event_id and rc.data_checked
            order by rc.captured_at desc, rc.result_capture_id desc limit 1) final on true
        cross join lateral jsonb_array_elements(s.predictions) p
        left join fpl_player_states st on st.capture_id=w.input_capture_id and st.fpl_player_id=(p->>'fpl_player_id')::int
        left join fpl_player_results r on r.result_capture_id=final.result_capture_id and r.fpl_player_id=(p->>'fpl_player_id')::int
        order by w.event_id desc, st.web_name
    """, [season, model])
    weeks = {}
    for gw, captured, final, pid, name, pos, xp, mins, actual, played in rows:
        if pid is None:
            continue
        week = weeks.setdefault(gw, dict(gw=gw, captured=captured.isoformat(), final=final, rows=[]))
        week['rows'].append([pid, name or str(pid), pos, round(xp, 2), round(mins) if mins is not None else None,
                             actual, played])
    return dict(model=model, weeks=list(weeks.values()))
