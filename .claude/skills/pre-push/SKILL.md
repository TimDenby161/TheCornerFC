---
name: pre-push
description: Push The Corner FC's work to staging fast - check the branch, run public-repo-guard, push, then read GitHub's checks (Tests, C# site, staging-check) instead of running the suites locally. Use whenever work is ready, or the owner asks for a push.
---

# Pushing to staging

Work goes to `staging`, which deploys the staging site (behind Cloudflare Access, so a broken
staging site only reaches the owner). `main` is production: it moves only by
`/promote-production`, and GitHub refuses that unless the commit passed `python`, `site` and
`staging-check`. Those GitHub checks are the gate. The owner chose speed over local checks
(2026-12-21): don't run the test suites, type checks or browser check on this machine before a
push, because CI runs all of them straight after it.

The owner has given a standing yes to push finished work to `staging` without asking each time
(2026-12-21). Never force-push, and never push to `main` this way.

1. **Where this is.** `git status --short` and `git log --oneline origin/staging..HEAD`. The
   branch must be `staging`; if not, say so and stop. Other sessions edit this repository at the
   same time: stage and commit only this session's own lines.
2. **Nothing private.** Run the `public-repo-guard` agent on what the push carries. This
   repository is public and a pushed secret can't be taken back: any finding stops the push
   until it is fixed. Nothing from `audit/` or the brain, no `.env`, no saved feed data, no
   FPL-derived data in a public file.
3. **Cost, only when it can cost.** If the diff touches a scheduled job, the database (a
   migration or a new query pattern) or hosting, run the `cost-checker` agent and stop if it
   says the change adds cost the owner has not agreed to. Skip it for page, style, text and
   model-logic changes.
4. **Push**: `git push origin staging`.
5. **Read the result.** The `Tests`, `C# site` and `Staging` (`staging-check`) runs for the
   commit, about 5 minutes (`gh run list --branch staging`, or
   `https://api.github.com/repos/TimDenby161/TheCornerFC/commits/<sha>/check-runs`). If one
   fails, fix it with another push to `staging`; run that suite locally only to debug the
   failure.

Say in the reply, one line each: the guard's verdict, the cost-checker's (or "skipped"), what was
pushed, and the checks' result once known.

Still say so when it applies: a model file changed (which model versions will be new; the
fingerprint test in CI fails unless its table was updated on purpose), or a migration is waiting
(whether it is applied to staging, and whether the Python it needs is on `main`).
