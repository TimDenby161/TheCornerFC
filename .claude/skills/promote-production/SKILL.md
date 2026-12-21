---
name: promote-production
description: Promote what staging has tested to production for The Corner FC - check that main can move forward to staging's commit, that the commit holds its checks, list what goes live and any migration it needs, then stop for the owner before the one push that does it. Use when the owner asks to release, promote or go live.
---

# Promoting staging to production

Production is `main`: the C# site workflow deploys the live site from it (`site-csharp.yml`, to
the Azure web app `thecornerfc`) and the scheduled jobs run it.
Promotion moves `main` forward to the commit `staging` is on. It is never a merge and never new
work. GitHub refuses the push unless that commit passed `python`, `site` and `staging-check` and
was deployed to the `staging` environment; the checks below are so nothing is sent that would
be refused, and so the owner sees what is going live.

1. `git fetch origin`. Then `git merge-base --is-ancestor origin/main origin/staging`: if it
   fails, `main` has something `staging` lacks. Stop and say so; nothing is forced.
2. **What goes live.** `git log --oneline origin/main..origin/staging` and
   `git diff --stat origin/main..origin/staging`. If there is nothing, say so and stop.
3. **Other sessions.** Other Claude sessions edit this repository at the same time (owner,
   2026-12-14). Before going on, look for them: the sessions running on this machine
   (ListAgents), any commit in `git log origin/main..origin/staging --format='%h %an %ar %s'`
   this session did not make, and recent runs on `staging` for commits that aren't its own. If
   another session is active or has work on `staging` that isn't on `main`, say what it is (its
   commits and what they change) and ask the owner whether to promote it together, wait for it,
   or stop. Never promote another session's work without the owner's yes, and repeat this
   check before setting up a promotion that waits for checks to pass.
4. **The checks on that commit.** `gh` is not installed here: ask the owner to confirm, on
   GitHub's page for the commit, that `python`, `site` and `staging-check` are green; or read
   `https://api.github.com/repos/TimDenby161/TheCornerFC/commits/<sha>/check-runs`.
5. **Staging is serving it.** The staging site's `/version` should name that commit (it is
   behind Cloudflare Access: the owner opens it).
6. **Migrations.** For every file in `db/migrations/` that the diff adds or changes: has it
   been applied to staging, and to production? A migration the new Python needs must be applied
   to production before the push; one that needs the new Python, after. Say which.
7. **Model versions.** If a fingerprinted file is in the diff, say which model versions will be
   new on the next run.
8. **Cost.** Say what going live adds to each service (`guide/costs.md`): API-Football calls a
   day, database size and reads, the site's load on its one B1 plan. Anything that would raise a bill the
   owner has not agreed to holds the promotion.
9. **Report and stop.** The commits, the checks, the migrations in order, the cost, and what the push
   does. Push only if the owner asks for this promotion now.
10. **The push**, exactly: `git push origin origin/staging:main`. No other form reaches `main`.
   Fetch first: if `origin/staging` is no longer the commit whose checks were read, another
   push landed. Don't push; go back to step 2.
11. **Afterwards.** `https://thecornerfc.com/version` names the commit once the C# site workflow has deployed
   it (a few minutes). Then, in one commit pushed to `staging`, add a `deployed` event (today's
   date, the commit that changed the model, a one-line note) to every `production change` file
   in `experiments/changes/` that this promotion took live. Tell the owner to watch the next Match day run. If the site is wrong:
   run the "C# site" workflow on `main` at the last good commit (or redeploy it in Azure → thecornerfc
   → Deployment Center), then fix through `staging`. If
   a job is wrong: revert on `staging` and promote the revert.
