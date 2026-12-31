# Running costs

The owner's rule: **no change may add cost.** Every change is checked against each paid or
metered service it touches before it is built, and a change that would push one onto a higher
plan, past its allowance or into overage is put to the owner first, as one plain question,
with the cost. The answer is usually a cheaper design, not a bigger bill.

## What is paid today

$54 a month, as the owner confirmed on 14 October 2026, before Supabase added $5 VAT in December:

| Service | Plan | Price | Allowance to stay within |
|---|---|---|---|
| **API-Football** | Pro | $19 a month | 7,500 calls a day, reset daily; the jobs keep `API_DAILY_RESERVE` (200) back |
| **PitchAPI** | Free | £0 | 15,000 calls a day; the nightly makes 27 plus one a new match, at most 2,000 a run (`pipeline/real_xg.py`) |
| **Supabase** (production) | Pro | $30 a month ($25 plus 20% VAT, charged since the 24 December 2026 invoice) | Its included disk, egress and the smallest compute (the credit covers it); Disk IO is the tightest limit. Anything above is billed as overage or needs a bigger compute size |

**API-Football is on Pro** ($19 a month, 7,500 calls a day), the step down the owner wanted on
14 October 2026. So every day's total, backfills included, has to stay under 7,500 less the
reserve; a change should bring the calls a day down, never up. The nightly alone uses about
2,100 to 2,600.

**Azure App Service B1** (Linux, UK South) runs the site, live and staging on one plan: about
$13 (£10) a month, the owner's yes on 2026-10-18; a budget emails at US$16 and a policy refuses
anything but that one plan.

Everything else is free: the staging Supabase project, Cloudflare (DNS, Access, the timer
Worker), GitHub (public repository) and Resend (the sign-up and reset emails and the owner's
morning report: free up to 100 emails a day and 3,000 a month) and Buffer (the X and Instagram posts:
free plan, 3 channels, 10 scheduled posts a channel at a time; API requests are counted for the whole
account: 150 a quarter-hour, 600 a day, and 1,000 per connected channel up to 3,000 per 30 days. The
match-day job's full-time posts make two lookups in a run with a result to post, plus one a post, and
none in a run without: about 400 to 500 a month). Check the providers' pages for the current figures before
relying on a number here.

## The services and what to watch

| Service | What it runs | What costs money | What to check |
|---|---|---|---|
| **API-Football** | Every fetch, in the GitHub jobs only | A bigger plan (Ultra, $29) if the calls outgrow 7,500 a day | New calls a run makes (per night, per match day, per backfill), whether an existing response already holds the data, `API_DAILY_RESERVE`, a backfill's `call_budget`. [API usage](api-usage.md) |
| **Supabase** (production) | The database the jobs write and the site reads | Overage above Pro's included disk and egress; a bigger compute size or add-ons if Disk IO or CPU run out | Rows and bytes a new table or column adds a season, indexes, how often a job rewrites a table whole, how much each page request reads (a function's joins, `limit`), egress from exports. It warned on Disk IO on 2026-10-05 |
| **Supabase** (staging) | Its own free project | Moving it to a paid project (about $10–25 a month) | Stays under 500 MB; it holds a few leagues, not everything. [Production and staging](environments.md#what-it-costs) |
| **Azure** | The site: web apps `thecornerfc` and `thecornerfc-staging` on one B1 plan | A second instance or a bigger plan (the policy refuses both); outbound data beyond the free allowance | Memory and CPU on the one B1 (1.75 GB, one core) shared by both apps, the budget's emails |
| **Cloudflare** | DNS, the proxy and cache in front of the site, Access, the timer Worker | Workers Paid ($5 a month) if the timer's free limits are passed | Caching that a change would turn off, Access up to 50 people |
| **GitHub** | The scheduled jobs and the tests | Nothing while the repository is public | A new workflow or a longer schedule is free only while the repository stays public |
| **Stripe** | The subscription checkout (live since 2026-11-03) and the daily report's read of the week's checkouts | A fee on each payment, as merchant of record; API calls cost nothing | Calls stay far under Stripe's rate limit; no new paid product (Tax, Radar extras) without the owner. [Paid tier](paid-tier.md) |

Not yet in use: AdSense (parked, [Paid tier](paid-tier.md)).

## Before building a change

1. Name each service the change touches.
2. For each, say what it adds: API calls a day, rows and megabytes a season, reads per page
   view, the server's CPU and memory, build minutes.
3. Prefer the design that adds nothing: reuse a response or table already there, ask for one
   item rather than a list, cache, run heavy sums in the browser, store less.
4. If anything would still raise a bill or move a plan, stop and ask the owner before building.

A change that saves cost is welcome and worth saying so.
