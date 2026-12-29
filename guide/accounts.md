# Accounts

Visitors can sign in with Google or with an email and password (Supabase Auth; **Sign in** in the
header). A free account unlocks [Beat the Model](beat-the-model.md); a
subscription unlocks the paid parts ([Paid tier](paid-tier.md)). The owner's pages are the
owner's: the FPL planner and My FPL team answer only the sign-in named in `fpl_team_owners`
([My FPL team](my-fpl-team.md)), and the Admin area answers only an address in `site_admins`
([The Admin area](admin-area.md)). The code is
Core's `AuthClient.cs` (`site/lib/Core`; FC's sign-up details in `Site/FcSite.cs`) (Supabase Auth: signing in, finishing a sign-in from an
emailed link or from Google, and reading who is signed in) and the account page,
`site/TheCornerFC.Web/Pages/Account.cshtml`.

- **Sign-in is the server's job.** The session (Supabase Auth's access and refresh tokens) is in
  a cookie the page's scripts can't read (`HttpOnly`, `Secure`, `SameSite=Lax`); nothing is kept
  in the browser's storage. The cookie is the visitor's to write, so only its token counts: the
  database checks the token on every request, and where the server acts with its own keys (the
  payments' actions) it first asks Supabase Auth whose token it is (`AuthClient.Whose`). The
  address in an emailed link is this site's own: a host name a request sends in
  `X-Forwarded-Host` is taken only when it is the site's (`Program.cs`). The libraries are the npm packages `@supabase/ssr` and
  `@supabase/supabase-js` in `web/package.json`, updated like any other dependency. A signed-in
  visitor's pages are answered `private, no-store`, and their database requests carry their own
  token (`askAs` in `web/src/lib/server/database.ts`).
- **Supabase settings** (Authentication): Google and Email providers on, with Confirm email;
  Site URL `https://thecornerfc.com`; Redirect URLs `https://thecornerfc.com/**` and the local
  preview address; custom SMTP for the emails. Google's OAuth client lives in the Google Cloud
  project "The Corner FC"; its secret is held by Supabase only.
- **Email links.** Supabase's default links only work in the browser that asked for them. To
  make them work anywhere, set these in Authentication → Emails → Templates:
  Confirm signup `{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=email`,
  Reset password `{{ .RedirectTo }}?token_hash={{ .TokenHash }}&type=recovery`.
- **From Beat the Model (T-132).** Its "Save my picks" opens the account page itself (not the box:
  a page of its own, so the owner's report counts its views) with `then=play`. The sign-up form carries
  the scores typed signed out (`draft`, filled from the browser by `islands.tsx`), and Supabase keeps
  them in the account's sign-up details (`btm_draft`, checked by `Site/SignupDraft.cs`: a fixture id
  and two scores of 0 to 20, at most 20). The emailed link comes back to `/beat-the-model`, whose
  `/btm/draft` reads them from the session's own access token (no database call) and offers them as
  picks, so they survive the link opening in another browser. Once they are saved or dropped,
  `/btm/draft/clear` removes them from the sign-up details (Supabase Auth's `PUT /user`). Signing in with `then=play` also comes
  back to the game.
- **Inside an app's browser** (X, Instagram, Facebook...: `SignupDraft.InAppBrowser`, `inApp.ts`),
  Google refuses to sign anyone in, so the forms say so and offer the email form instead of a Google
  button that can't work.
- **On the way to subscribing.** The Subscribe page (`/account?view=subscribe`, also reached as
  `/subscribe`; `Pages/_Subscribe.cshtml`) has the plan picked first, then Google, an account by
  email or signing in. The forms carry `then=subscribe` and the plan; Google is sent back to the
  page, and a new account's emailed link returns to `/subscribe` (an address with no `?` of its
  own, because the email template adds its token after one). The plan is kept meanwhile in this
  browser's `fc_plan` cookie (a day, `AccountModel.KeepPlan`); back and signed in, an account that
  has never subscribed goes straight on to the checkout, once (`Go`, `Assets/account.js`). One that
  has subscribed before is charged at once, so it always presses the button itself.
- **Deleting an account.** Account → Delete account calls `delete_my_account()`
  (`db/migrations/20261004_delete_my_account.sql`), which removes the caller's own row from
  Supabase Auth and nothing else.
- **Retention.** The nightly run deletes email sign-ups never confirmed within 7 days
  (`thecornerfc/privacy/accounts.py`; the privacy page promises the same). Confirmed accounts are kept
  until their owner deletes them.
- **Bot check (on since 2026-10-07, enforced by Supabase).** The sign-in, sign-up and reset
  forms carry a Cloudflare Turnstile check (`BotCheck` in `site/TheCornerFC.Web/Pages/Account.cshtml`, drawn by `AccountBox.tsx` in the sign-in box), whose
  token Supabase verifies before it acts. All three steps below are done. To set it up again,
  in this order:
  1. Cloudflare dashboard → Turnstile → add a widget for `thecornerfc.com` (and `localhost` for
     the local preview), mode Managed. It gives a site key (public) and a secret key.
  2. Put the site key in `Site/FcSite.cs` (production's `BotCheck`). The security policy in Core's `Gate.cs` (FC's allowances in `Site/FcSite.cs`) must
     allow `https://challenges.cloudflare.com` in `script-src` and `frame-src` (it does). The
     privacy page (`web/src/text/privacy.html`) says that the account forms load Cloudflare
     Turnstile, which sees the visitor's IP address and browser details. Deploy.
  3. Only once the site is live with the key: Supabase → Authentication → Attack Protection →
     Enable CAPTCHA protection, provider Turnstile, paste the secret key. From then Supabase
     refuses any of the three calls that comes without a token, so the other order locks
     everyone but Google sign-ins out until the site catches up.

  To turn it off, undo step 3 first, then step 2.

## The round email (T-116)

Before each Premier League round, one email to every account that asked for it
(`db/migrations/20261130_round_email.sql`, `thecornerfc/pipeline/round_email.py`).

- **Opt-in only** (UK GDPR consent and PECR): an unticked box when creating an account (kept in the
  account's sign-up details, `weekly_email`, and recorded in `email_prefs` the first time the
  account asks), a question on Beat the Model until answered, and a switch on the Account page.
  After that, Beat the Model offers it again to a player not getting it at the moments they care
  (T-123, T-129): a pick just saved, a league just joined or made, and the Leaderboard tab, where
  the results email sends them. One "Not now" (kept in the browser) covers all three for the
  round, so a player is asked at most once a round (`remindMoment` in `web/src/lib/beatTheModel.ts`).
  Google sign-ins are asked on Beat the Model or the Account page.
- **Sending.** The daily report's workflow (`.github/workflows/daily-report.yml`) runs
  `python -m thecornerfc round-email` each morning after the report. A round is due once its
  first match is less than three days away. Each account gets one email a round
  (`email_sends`), and the job sends at most 80 a day, so Resend's free 100 a day (shared with the
  sign-up and reset emails) is never used up; the rest go the next morning. It uses the report's
  Resend key. Its log holds counts only.
- **Unsubscribing.** The email's link (`/email/unsubscribe?t=`) opens a page with one button, so a
  mail scanner opening the link changes nothing. The button and mail apps' one-click unsubscribe
  (`List-Unsubscribe-Post`) post to `/email/stop?t=`, the one address besides Stripe's webhook that
  takes a post from outside the site (Core's `Sessions.cs` (`site/lib/Core`, with FC's own in `Site/FcSite.cs`)); it can only turn the email off, for the
  account whose random token it is given.
- **Cost.** Free while fewer than about 600 accounts have opted in (Resend's 3,000 a month); past
  that, Resend's paid plan (about $20 a month) or an email every other round: the owner's
  decision. The job prints a warning at 500.

## The results email (T-123)

After each Premier League round, one email to each account that played it in Beat the Model and
doesn't get the round email (`db/migrations/20261207_results_email.sql`,
`thecornerfc/pipeline/results_email.py`; owner's decision 2026-12-07).

- **Why no opt-in.** It is a service message: the player's own figures for a round they played,
  a link to the table, and nothing inviting them to play again or selling anything (PECR covers
  marketing, not this). Players who asked for the round email are left out, because it already
  gives them the same figures: nobody gets two emails a round.
- **Sending.** The same workflow runs `python -m thecornerfc results-email` after the round email.
  A round is due once every match of it (postponed ones aside) is finished and the last kicked off
  8 hours ago, for 5 days. One email a player a round (`email_results_sends`); both emails share the
  80 a day. Its log holds counts only.
- **Unsubscribing.** Its own token (`email_results`, written by the job before the first send) and
  the same two addresses with `&k=results`: `/email/unsubscribe?t=...&k=results` (a page with a
  button) and `/email/stop?t=...&k=results` (`email_results_stop`). It doesn't touch the round email.
- **Cost.** At most one email a player a round, so the round email's free ceiling holds (about
  600 people in all). The job warns past 500.

## The news email and the challenge lines (T-124)

Emails about a player's own private leagues and challenges
(`db/migrations/20261207_btm_challenges.sql`, `thecornerfc/pipeline/game_news.py` and
`game_lines.py`; owner's decision 2026-12-07). Service messages, like the results email: nothing
in them asks anyone to play.

- **The news, folded in (T-129, owner's decision 2026-12-07: nobody gets more than one email a
  round).** Someone joined one of the player's leagues after them, or took their challenge: the
  first lines of their next round or results email say so (`game_lines.news_sql`). Each email about
  their games (round, results, news; not the season's, round 0) marks the news before it as told,
  so the round and results emails log their sends at the run's time. News older than 14 days
  (`NEWS_FOR`) is never told.
- **The news email.** Only when the player's oldest untold news has waited a week (`HOLD`) with no
  email to tell it: an international break, or a player who neither plays nor gets the round
  email. So at most one a week. The daily report's workflow runs `python -m thecornerfc game-news`
  after the round and results emails, with whatever room they left under the 80 a day, and never
  past 2,300 emails to players in a calendar month (`MONTH_CAP`), so Resend's free 3,000 a month
  holds with room for sign-up and reset emails (cost-checker 2026-12-07). Each send is logged in
  `email_news_sends` at the run's time.
- **The lines in the results and round emails.** The player's place in each league they share
  with at least one other player on the board, and, for the round just played, their points
  against each rival who played it too and has a name. One query each for a whole run.
- **Round winners and milestones (T-125).** Also in those lines: who scored most in the round in
  each of the player's leagues (members who played it; none named when nobody scored), and two
  milestones: beating the model 2 or more score rounds running, and their best round yet once 3
  rounds came before. Two more queries a run, no more emails.
- **Unsubscribing.** The results email's token and switch (`email_results`, `&k=results`): one
  switch for the emails about your games. The unsubscribe page says so.

## The season email (T-126)

Once the Premier League's round 38 is all played, one email to each account that played Beat the
Model that season (`thecornerfc/pipeline/season_email.py`; owner's decision 2026-12-07): points
against the model on the same picks, the rounds they beat it in, their best round, correct starters,
their final place, their final place in each league and their won-drawn-lost record against each
rival (`game_lines.season_lines`). A service message: it never invites anyone to next season.

- **Who and when.** Everyone who played that season, round email or not, unless they stopped the
  results email (the same switch, `email_results`, `&k=results`; the job makes the token first).
  The daily report's workflow runs `python -m thecornerfc season-email` after the results email;
  it is due from 32 hours after round 38's last kick-off, for 10 mornings, and leaves anyone who got
  a results email that morning for the next one.
- **Log and caps.** Each send is a row in `email_results_sends` with round 0 (the season's row: no
  new table). It shares the 80 a day and the news email's 2,300 a month; when the day's room fills
  it says so in the log, the sign that a big list may not all go in 10 mornings (the owner's
  decision: Resend's paid plan).

## The site news (T-127)

News of new features and tips, about once a month, to the accounts that asked
(`db/migrations/20261207_site_news.sql`, `thecornerfc/pipeline/site_news.py`; owner's decision
2026-12-07). Marketing, so consent only: an unticked box at sign-up (`news_email` in the sign-up
details) and a switch on the Account page (`/email/news`, `email_site_news_get`/`_set`). Its own answer,
apart from the round email's. `email_site_news` keeps the latest answer with when and how it was
given (`signup`, `account`, `unsubscribe`): the record of consent (the latest answer is the one
relied on). A box ticked at sign-up is recorded when first seen, not as of the account's creation,
because an account can change its own sign-up details.

The wording agreed to, kept here so the consent can be shown (change it only with a new dated line):

| From | Where | Wording |
|---|---|---|
| 2026-12-07 | Sign-up box | Email me site news: new features and tips, about once a month. Unsubscribe any time. |
| 2026-12-07 | Account switch | Email me site news: new features and tips, about once a month |

- **An issue** is a file in `site-news/`, `YYYY-MM-DD-short-name.txt`: `Subject:`, optional
  `Headline:` and `Button: label | https://thecornerfc.com/...`, a blank line, then paragraphs.
  Written with the owner; it goes once it is on `main`, from its date for 14 days.
  `tests/test_site_news.py` refuses a badly written one before it can be pushed.
- **Sending.** `python -m thecornerfc site-news`, the very last step of the daily report's
  workflow: the newest issue due, once to each account that asked (`email_site_news_sends`), in
  whatever room the other emails left under the 80 a day and 2,300 a month. On mornings with no
  issue due it doesn't touch the database. If an issue's 14 days end with accounts unsent, the log
  says so (the owner's decision: Resend's paid plan).
- **Unsubscribing.** Its own token, `&k=news` on `/email/unsubscribe` and `/email/stop`
  (`email_site_news_stop`), and the Account page switch.

## The deadline-day email list (2026-12-22)

Two free predicted XIs about 24 hours before each FPL deadline, for anyone who leaves an address
in the box on the home page, Predicted line-ups or Beat the Model (`Pages/Shared/_XiEmailBox.cshtml`),
with or without an account (`db/migrations/20261222_xi_email_and_sources.sql`). Its × puts the box away
on every page for good on that device (`fc.xiEmailHidden`, `theme.js`).

- **Joining.** The box posts to `/email/xi/join` (`Site/XiEmail.cs`), which calls `xi_list_join`
  with the visitor's `?src=` (`Site/SourceTag.cs`). It answers the same whatever happened, has a
  hidden field robots fill, and stops taking addresses past 30 an hour or 200 a day.
- **Double opt-in (PECR/GDPR).** `python -m thecornerfc xi-email` sends one confirmation email
  (at most 20 a day, in the daily report's workflow and, with `--confirm-only`, after each FPL
  job, so it arrives within about six hours). Its link opens `/email/xi?t=...`, a page whose button
  calls `xi_list_confirm`. An address not confirmed within 14 days is deleted.
- **The XIs.** The same command, in the daily report, when the next round's first kick-off less 90
  minutes (FPL's deadline) is 13 to 37 hours away: the two matches whose predicted elevens rate
  highest together (`fixture_team_ratings`), the rest listed as locked, and a 7-day free trial link
  (`?src=email`). Logged in `xi_email_sends`, which counts in the emails' 80 a day.
- **Unsubscribing.** `&k=xi` on `/email/unsubscribe` and `/email/stop` (`xi_list_stop`). The row is
  kept, unsubscribed, so the address isn't emailed again; delete it in the SQL editor on request.

## How the emails look

Every email the jobs send to players is HTML in one design (drawn in Canva 2026-12-07), with the
same words as plain text beside it: `thecornerfc/pipeline/email_layout.py`. Real text, no pictures
(nothing to fetch or host), inline styles, one button, every value escaped. What else keeps them out
of spam: the sending domain is verified in Resend with SPF and DKIM, DMARC is `p=reject`, every
email has `List-Unsubscribe` one-click, and Resend's open and click tracking stay off.

Supabase's own sign-up and reset emails use the same design: `site/email-templates/` (made by
`email_layout.auth_template`, kept equal by `tests/test_email_layout.py`). They are pasted by hand
into Authentication → Emails → Templates on each project (staging first): Confirm signup takes
`confirm-signup.html`, subject "Confirm your TheCorner FC account"; Reset password takes
`reset-password.html`, subject "Reset your TheCorner FC password"; Change email address takes
`change-email.html`, subject "Confirm your new email for TheCorner FC"; Magic link takes
`magic-link.html`, subject "Your TheCorner FC sign-in link"; Reauthentication takes
`reauthentication.html` (a code, no link), subject "Your TheCorner FC confirmation code" (T-125).
Change them there only by changing them here first.

