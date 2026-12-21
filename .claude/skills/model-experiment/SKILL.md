---
name: model-experiment
description: Change or test a model in The Corner FC (club rank, player ranks, line-ups, match predictions, betting, fantasy points) without breaking its evidence record - two commits, the evaluator registered before any result is seen, then the result, the model change and its fingerprints together. Use for any edit to a fingerprinted model file or any new experiment in experiments/.
---

# A model change or experiment

Seventeen files are fingerprinted: `source_digests()` in
`thecornerfc/evidence/model_versions.py` hashes their bytes into the model version id (list in
`tests/test_model_fingerprints.py`). Editing one is never housekeeping: it is a new model version.

The owner chose speed (2026-12-21): two commits per change, pushed to `staging` without asking
(`/pre-push`), and a stop for the owner only where a step below says so. The one thing that is
never shortened: **the evaluator is committed before any result is looked at.** That ordering is
what makes the public change record honest.

Read `guide/model-versions.md`, `guide/evaluation.md` or `experiments/prospective/PROTOCOLS.md`
only when the change needs something they hold (a prospective protocol, a new metric), not every
time.

## Commit 1: register (before any result)

1. `experiments/<name>/DESIGN.md`, short: hypothesis, metric, the comparison (new against
   current, on the same rows) and the pass rule. Ask the owner one plain question only if one of
   those is a real choice.
2. The evaluator (`run.py`), not yet run. A forward-looking test is instead the next `P` number
   in `experiments/prospective/PROTOCOLS.md`, blinded until its target is reached.
3. The next `experiments/changes/MC-0000.json` with the registration only (`kind: "experiment"`,
   `retrospective: false`, no events; `expected` empty unless a source records the number).
4. Commit these together and push to `staging`.

Cost: if the change needs new API-Football calls, new stored rows or longer job runs, say so
(`guide/costs.md`) and put it to the owner first. Otherwise say nothing.

## Run it

5. Run the evaluator. It reads the database read-only (production selected) and calls no API.
   Saved inputs (`inputs.json.gz`, pickles) stay gitignored. Never edit the evaluator after it
   has produced results; an amendment is a dated note in `PROTOCOLS.md`.

## Commit 2: result, decision and the change, together

6. Add the `result` event (naming `results.json`) to the experiment's MC file.
7. **Decision.** If it passed its pass rule and the owner asked for the change, add the
   `decision` event (`Accepted`, reason: passed its rule, owner's request) and carry on. If it
   failed, was mixed, or nobody asked for it: commit the result alone, push, and ask the owner
   one plain question. A result never accepts anything by itself.
8. If accepted, in the same commit:
   - the model file change, with a new name where the model registers itself
     (`register_model_version(...)`);
   - run only `python -m unittest tests.test_model_fingerprints`, copy the new hashes it prints
     into `FINGERPRINTS`, and check only the files you meant to change are listed (undo any
     other);
   - the export, the site and the guide page, if the output shape changed
     (`thecornerfc/publish/`, `web/src/lib/`);
   - a new MC file (`kind: "production change"`, no events), and a `released` event on the
     experiment's file (`"as"`: that id).
9. Commit and push to `staging`. GitHub runs the full test suite.

Tell the owner in one line which model versions will be new on the next run once it is promoted.

The `deployed` event is not written here: `/promote-production` adds it to every production
change that went live, in one commit after the promotion.

## Records

`experiments/changes/` files are added to, never rewritten: add events, never edit earlier ones
(the database keeps the first version). A mistake is a `correction` event.
`python -m thecornerfc changes` checks them.

Never: edit a fingerprinted file to tidy it, rename one, or add a `.py` file whose name matches
any other in the package.
