# The weekly model research: the brief

One page holding everything the weekly research session needs, so it reads this instead of the
whole guide. The full rules are in `/model-experiment` and `guide/admin-area.md`; this page follows
them. The tracker (`/admin/changes`) ranks what comes out.

## The week

Test up to four ideas from `experiments/ideas.json`, first queued first. Skip an idea already in
`experiments/changes`, or one that can't be tested with the data (say why in its note and set it
to `dropped`). For each idea:

1. **Register.** Write `experiments/<name>/DESIGN.md`: the hypothesis, the metric, production
   against the idea on the same rows, and the pass rule. Write `run.py`, not yet run, and the next
   `experiments/changes/MC-0000.json` (registration only: `kind` experiment, `retrospective`
   false, no events). Set the idea's `status` to `registered` with `"change": "MC-xxxx"`.
   Commit and push to `staging`. **No result is looked at before this push.**
2. **Run** `python experiments/<name>/run.py`. If it crashes, fix it in a new commit and push
   it before running again. Never change the pass rule, the metric or the rows after a result
   has been seen: that is a new experiment.
3. **Record** with `python experiments/research_record.py MC-xxxx experiments/<name>/run.py`.
   It copies the figures from the summary the evaluator wrote, and refuses unless the evaluator
   was pushed first, is unchanged, and wrote those results from fingerprinted data. A failure gets
   its Rejected decision. A pass stays waiting for the owner. Never type a figure into an MC file
   by hand.
4. Commit and push.

Then refill the queue to at least six ideas, spread across the models, best expected gain for
the effort first.

## What `run.py` must write

`results.json` beside it, holding:

- `generated_at`: the time of the run.
- `code_sha256`: sha256 of `run.py`'s own bytes.
- `input_sha256`: sha256 of the data it read.
- `summary`, with these fields:
  - `metric`: one of the register's metrics.
  - `evaluation`: `backtest` (held-out rows) or `prospective`.
  - `unseen`: `yes`, `partly` or `no`.
  - `label`: what was measured, on which rows.
  - `n`: the count of test rows.
  - `baseline`: production's figure.
  - `after`: the idea's figure.
  - `delta`: after minus baseline.
  - `interval`: [low, high], the 95% interval of the delta. Use a bootstrap clustered by
    week, as `possession_adjusted/run.py`'s `interval` does.
  - `passes`: true only when the registered rule is met. It can never be true with the
    interval across zero.

Print only the summary at the end, not row-by-row logs.

## Periods and rules for every test

- Walk-forward only: a prediction uses data from before its match.
- Choose settings on the period before 2024-07-01 (validation 2022-07 to 2024-06). Score once on
  2024-07-01 onwards, comparing production replayed through the same code with the idea.
- The pass rule is registered before any result. It needs the interval clear of zero, plus any
  minimum gain the design names (players: 0.5% of production's error on the main rows).

## Reuse, model by model

All data comes from one read-only extract per model per session, from production
(`python scripts/environment.py production` first). The extracts are gitignored. Never commit one.

| Model | Extract (run once) | Replay and helpers to import | Copy the shape of |
|---|---|---|---|
| Scores (match) | `research_frame/extract.py` | `research_frame/frame.py`, `features.py` (production's rank replay and probabilities, checked against stored ones); A18's trees: `a18_on_release/run.py` | `gap_ratings/run.py`, `a18_on_release/run.py` |
| Players | `club_level_speed/extract.py` | `player_club_strength/run.py` `replay`; `possession_adjusted/run.py` `fit`, `interval`, `match_loss`, `week`, `features`; `thecornerfc.models.player_ratings` as `pr` (patch its settings in memory, never edit the file) | `midfield_passing/run.py`, `xg_finishing/run.py` |
| Line-ups | `lineup_rotation/run.py`'s extract | `thecornerfc.evidence.lineup_snapshots`, `pr` | `lineup_rotation/run.py`, `lineup_slots/run.py` |
| Fantasy | Needs the owner's data, which the read-only login cannot read | | Leave queued, note "needs a session on the Mac" |

## Never

- Edit a fingerprinted model file (`tests/test_model_fingerprints.py` lists them), accept a
  change, or promote to `main`. A pass is the owner's decision.
- Write to any database, call API-Football, or add a cost.
- Copy private notes (`.claude/brain`, `audit/`) into this public repository.
