using System.Text.Json.Serialization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// What the database says of a signed-in visitor's subscription (my_subscription); nothing about
// subscriptions shows unless its paywall is on
public sealed record Subscription(bool Paywall, [property: JsonPropertyName("signed_in")] bool SignedIn, bool Subscriber, string? Status, string? Plan,
    [property: JsonPropertyName("renews_at")] string? RenewsAt, bool Ends)
{
    // (asked once a request: the page and the layout's account box both want it)
    public static Task<Subscription?> Of(Database db, HttpContext context)
    {
        if (context.Items.TryGetValue(nameof(Subscription), out var kept) && kept is Task<Subscription?> t) return t;
        var asked = Ask(db, Visitor.Of(context));
        context.Items[nameof(Subscription)] = asked;
        return asked;
    }
    static async Task<Subscription?> Ask(Database db, Visitor visitor)
    {
        if (!visitor.SignedIn) return null;
        try { return await db.SiteAsk<Subscription?>("my_subscription", new { }, visitor.Token); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { return null; }
    }
}

// The account page (web/src/routes/(app)/account): sign in with Google or an email and password,
// create an account, reset a password, and for a signed-in visitor their profile, signing out and
// deleting the account. The same box the menu's button opens, as a page of its own: where a form
// lands when the page's script isn't running, and where an emailed link that failed, or a password
// reset, comes back to. Each form posts here; the box's script asks for its answer as JSON and shows
// it without leaving the page.
// (Forms here are checked as SvelteKit checks them, before any page runs: a post must come from
// this site's own pages, Core's Sessions.cs, site/lib/Core)
[IgnoreAntiforgeryToken]
public sealed class AccountModel(AuthClient auth, Database db, PaymentsClient payments, IConfiguration settings, SiteEnvironment env, TimeProvider clock) : PageModel
{
    public static readonly HashSet<string> Views = ["signin", "signup", "reset", "newpass", "subscribe", "delete"];
    public static readonly Dictionary<string, string> Titles = new()
    {
        ["signin"] = "Welcome back", ["signup"] = "Join free", ["reset"] = "New password", ["newpass"] = "New password",
        ["note"] = "Check your email", ["account"] = "Your account", ["delete"] = "Delete it?", ["subscribe"] = "Subscribe",
    };
    // whether subscriptions can be bought yet: the server has payments' secrets
    Payments? P => Payments.From(settings, env);
    public bool Pay => P is not null;
    // a creator's private free month (Site/FreeMonth.cs), in the address, then in the plans' form
    public string? GiftCode => Request.HasFormContentType ? Request.Form["gift"].ToString() : Request.Query["gift"].ToString();
    public string? Gift => giftSpent ? null : FreeMonth.Name(GiftCode, clock.GetUtcNow());
    bool giftSpent; // the page then offers the plans as usual
    public static readonly string GiftText = $"Your free month is ready: {FreeMonth.Days} days free, no card needed. Choose either plan to start it. If you don't add a card it simply ends and you pay nothing.";
    public const string GiftSignIn = "This link gives you a free month. Create an account or sign in first, then open the link again to start it.";
    // what a subscription costs, VAT included (owner, 2026-11-02): the words on the buttons; the charge
    // itself is the price set in Stripe, and the two must be changed together. Until the founder's
    // price ends (Payments.FounderEnds) the founder's price is shown, with the standard one beside it.
    // YearlyMonth is the yearly price as a month's ("£3.25 a month"), and YearlySave what a year costs
    // less than twelve monthly payments, in whole pounds rounded down ("£20"): both worked out from
    // the two prices, so neither can say more than is true.
    public sealed record PriceWords(string Monthly, string Yearly, string? Note, string YearlyMonth, string YearlySave);
    static string Pounds(decimal x, string format) => "£" + x.ToString(format, System.Globalization.CultureInfo.InvariantCulture);
    public static PriceWords Words(decimal monthly, decimal yearly, string? note) => new($"{Pounds(monthly, "0.00")} a month", $"{Pounds(yearly, "0.##")} a year", note,
        $"{Pounds(Math.Round(yearly / 12, 2, MidpointRounding.AwayFromZero), "0.00")} a month", Pounds(Math.Floor(12 * monthly - yearly), "0"));
    public static PriceWords PricesAt(DateTimeOffset now) => Payments.Founder(now)
        ? Words(4.99m, 39m, "Founder's price until 31 January 2027 (then £5.99 a month or £49 a year), kept for as long as you stay subscribed.")
        : Words(5.99m, 49m, null);
    public PriceWords Prices => PricesAt(clock.GetUtcNow());
    // (the promise is the terms', #subscriptions: a full refund within 14 days of first subscribing)
    public const string Promise = "Cancel whenever you like. Change your mind in the first 14 days and you get a full refund.";
    // the free trial, for an account that has never subscribed (Payments.TrialDays; the box's script
    // has the same words, AccountBox.tsx TRIAL)
    public static readonly string Trial = $"New subscribers get the first {Payments.TrialDays} days free, no card needed. Add a card before the {Payments.TrialDays} days are up to keep going; otherwise the trial simply ends and you pay nothing.";
    // ... and for an account that has subscribed before, which pays from the start
    public const string NoTrial = "This account has subscribed before, so there’s no free week: a new subscription is charged from the start.";
    // the day a week's trial begun now would end, UK time, as the page says it
    public DateOnly FreeUntil => DateOnly.FromDateTime(TimeZoneInfo.ConvertTime(clock.GetUtcNow(), TimeZoneInfo.FindSystemTimeZoneById("Europe/London")).AddDays(Payments.TrialDays).DateTime);
    public bool FounderNow => Payments.Founder(clock.GetUtcNow());
    // For its pictures: how the week's predicted line-ups did (null: not worth saying) and two
    // of the players everyone can see
    public string? Right { get; private set; }
    public List<Home.PlayerRow> Best { get; private set; } = [];
    public KitsDoc Kits { get; private set; } = new(null);

    // The plan picked before there was an account: kept in this browser while they sign in or join
    // (a cookie, so the addresses Google and the emailed link come back to stay as they are), then
    // the page goes straight on to the checkout (account.js), once. Only for a first subscription:
    // anyone else picks again, knowing what it charges.
    const string PlanCookie = "fc_plan";
    public static string? PlanOf(string? s) => s is "yearly" or "monthly" ? s : null;
    public string? Picked => PlanOf(Request.HasFormContentType ? Request.Form["plan"].ToString() : Request.Query["plan"].ToString());
    public bool Go { get; private set; }
    public string PlanShown { get; private set; } = "yearly";
    void KeepPlan()
    {
        if (Then && Picked is { } plan)
            Response.Cookies.Append(PlanCookie, plan, new CookieOptions { HttpOnly = true, Secure = Request.IsHttps, SameSite = SameSiteMode.Lax, Path = "/", MaxAge = TimeSpan.FromDays(1), IsEssential = true });
    }
    async Task Offer()
    {
        if (View != "subscribe") return;
        PlanShown = Picked ?? "yearly";
        if (Who.SignedIn && PlanOf(Request.Cookies[PlanCookie]) is { } plan)
        {
            PlanShown = plan;
            Go = HttpMethods.IsGet(Request.Method) && Pay && Sub is { Subscriber: false, Status: null } && Gift is null;
            Response.Cookies.Delete(PlanCookie, new CookieOptions { Path = "/" });
        }
        Kits = await db.KeptDocOrNull<KitsDoc>("kits") ?? new(null);
        var record = PredictedLineups.Record(await Home.LineupDoc(db), clock.GetUtcNow());
        Right = record is { Days: PredictedLineups.RecordDays } && double.Parse(record.Average, System.Globalization.CultureInfo.InvariantCulture) >= FrontPage.Worth ? record.Average : null;
        try { Best = await Home.Players(db, await db.KeptDoc<SiteDoc>("site")) ?? []; }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { }
    }
    // the buttons that lead to it (Home, Predicted line-ups)
    public static readonly string TrialButton = $"{Payments.TrialDays} days free, no card needed";
    // what a subscription's status is called on the profile
    public static string StatusName(string? status) => status switch { null => "active", "past_due" => "payment due", "trialing" => "free trial", _ => status };
    const string NoCheck = "Wait for the check above the button to finish, then try again.";

    public Visitor Who => Visitor.Of(HttpContext);
    public Subscription? Sub { get; private set; }
    public string? Asked { get; private set; }
    public string Message { get; private set; } = "";
    public bool MessageOk { get; private set; }
    public string Note { get; private set; } = "";
    public string Email { get; private set; } = "";
    // On the way to subscribing: a visitor who signs in or creates an account from the Subscribe
    // view carries then=subscribe (in the address, then in each form), and lands back on that view
    // with the plans to pick from, not on the page they began on
    public bool Then => ThenTo == "subscribe";
    // From Beat the Model's "Save my picks" (T-132): then=play, and the visitor comes back to the game
    // (the emailed link too) with the scores they typed carried in the sign-up (SignupDraft.cs)
    public bool Play => ThenTo == "play";
    string ThenTo => Request.HasFormContentType ? Request.Form["then"].ToString() : Request.Query["then"].ToString();
    public const string Subscribe = "/account?view=subscribe";
    public const string Game = "/beat-the-model";
    // Google refuses to sign in inside an app's browser (X's, Instagram's...): the forms say so instead
    public bool InApp => SignupDraft.InAppBrowser(Request.Headers.UserAgent.ToString());

    // what is shown: a signed-in visitor sees their profile unless choosing a password or deleting
    public string View => Asked == "subscribe" ? "subscribe" : Asked == "note" ? "note"
        : !Who.SignedIn ? (Asked is null or "delete" or "account" ? "signin" : Asked)
        : Asked is "newpass" or "delete" ? Asked : "account";

    async Task Load()
    {
        Sub = await Subscription.Of(db, HttpContext);
        ViewData["Title"] = $"{Titles[View]} · The Corner FC";
        await Offer();
    }

    public async Task OnGet()
    {
        var view = Request.Query["view"].ToString();
        Asked = Views.Contains(view) ? view : null;
        var failed = Request.Query["failed"].ToString();
        // back from Stripe's checkout: its webhook switches the subscription on, usually within seconds
        var paid = Request.Query.ContainsKey("paid");
        Message = failed != "" ? AuthClient.ErrorText(failed) : paid ? "Thank you. Your subscription is being switched on: it can take a minute to show here." : "";
        MessageOk = failed == "" && paid;
        await Load();
    }

    // ---- answers: JSON for the box's script, the page again for a form sent without it
    bool WantsJson => Request.Headers.Accept.ToString().Contains("application/json");
    async Task<IActionResult> Fail(string message, string view, string email = "", int status = 400)
    {
        if (WantsJson) return new JsonResult(new { type = "failure", data = new { message } }) { StatusCode = status };
        Asked = view; Message = message; Email = email;
        await Load();
        Response.StatusCode = status;
        return Page();
    }
    async Task<IActionResult> Done(string done, string? note = null, string? message = null)
    {
        if (WantsJson) return new JsonResult(new { type = "success", data = new { done, note } });
        if (note is not null) { Asked = "note"; Note = note; await Load(); return Page(); }
        if (message is not null) { Asked = done == "erased" ? "signin" : "account"; Message = message; MessageOk = true; await Load(); return Page(); }
        return Redirect(done == "signin" && Then ? Subscribe : done == "signin" && Play ? Game : "/account");
    }
    IActionResult Away(string to) => WantsJson ? new JsonResult(new { type = "redirect", location = to }) : Redirect(to);

    string Text(string name) => Request.Form[name].ToString();
    // the bot check's answer, which Supabase verifies before it acts (the widget puts it in the form)
    string? Captcha => Text("cf-turnstile-response") is { Length: > 0 } c ? c : null;
    string Origin => $"{Request.Scheme}://{Request.Host}";

    public async Task<IActionResult> OnPostSignin()
    {
        var email = Text("email").Trim();
        KeepPlan();
        if (Captcha is null) return await Fail(NoCheck, "signin", email);
        var a = await auth.SignIn(email, Text("password"), Captcha);
        if (!a.Ok || a.Session is null) return await Fail(AuthClient.ErrorText(a), "signin", email);
        Sessions.Keep(HttpContext, a.Session);
        return await Done("signin");
    }

    public async Task<IActionResult> OnPostSignup()
    {
        var email = Text("email").Trim();
        KeepPlan();
        if (Captcha is null) return await Fail(NoCheck, "signup", email);
        // (the emailed link comes back to Home, to /subscribe on the way to subscribing, or to Beat the
        // Model from its "Save my picks": an address with no "?" of its own, since the email's template
        // adds its token after one)
        var a = await auth.SignUp(email, Text("password"), Captcha, $"{Origin}{(Then ? "/subscribe" : Play ? Game : "/")}", Text("weekly") == "yes", Text("news") == "yes",
            SignupDraft.Parse(Text("draft")), CreatorRef.Kept(Request), SourceTag.Kept(Request));
        if (!a.Ok) return await Fail(AuthClient.ErrorText(a), "signup", email);
        // the same answer whether or not the email has an account, so the box can't be used to find out
        if (a.Session is { } s) { Sessions.Keep(HttpContext, s); return await Done("signin"); }
        return await Done("note", $"We've sent a link to {email}. Open it to finish creating your account{(Then ? " and start your free week" : Play ? ": your picks will be waiting on Beat the Model, in whichever browser opens it" : "")}.");
    }

    public async Task<IActionResult> OnPostReset()
    {
        var email = Text("email").Trim();
        if (Captcha is null) return await Fail(NoCheck, "reset", email);
        var a = await auth.Recover(email, Captcha, $"{Origin}/");
        if (!a.Ok) return await Fail(AuthClient.ErrorText(a), "reset", email);
        return await Done("note", $"If {email} has an account, we've sent it a link to choose a new password.");
    }

    public async Task<IActionResult> OnPostNewpass()
    {
        if (Who.Token is not { } token) return await Fail("That link has expired or has already been used. Ask for a new one.", "newpass", status: 401);
        var a = await auth.UpdatePassword(token, Text("password"));
        if (!a.Ok) return await Fail(AuthClient.ErrorText(a), "newpass");
        return await Done("newpass", message: "Your password has been changed.");
    }

    // on to Google, which sends the visitor back to the page they were on
    public IActionResult OnPostGoogle()
    {
        var back = Text("back") == "" && Then ? Subscribe : AuthClient.SafePath(Text("back"));
        KeepPlan();
        var (url, verifier) = auth.GoogleUrl($"{Origin}{back}");
        Sessions.KeepVerifier(HttpContext, verifier);
        return Away(url);
    }

    // this browser only
    public async Task<IActionResult> OnPostSignout()
    {
        if (Who.Token is { } token)
        {
            var a = await auth.SignOut(token);
            if (!a.Ok) return await Fail(AuthClient.ErrorText(a), "account");
        }
        FcSite.Forget(HttpContext);
        return await Done("signout");
    }

    // Whose account this is, for the payments' actions: asked of the sign-in service with the
    // visitor's own token. Those actions use the server's own keys, so the account they act on is
    // the token's, never the one the cookie names.
    async Task<(AuthClient.Account? Me, IActionResult? Refused)> Me(string view)
    {
        if (Who.Token is not { } token) return (null, await Fail("Sign in first.", view, status: 401));
        var (me, unreachable) = await auth.Whose(token);
        if (me is not null) return (me, null);
        return (null, unreachable ? await Fail("Something went wrong. Try again in a moment.", view, status: 502) : await Fail("Sign in first.", view, status: 401));
    }

    // removes the caller's own row from Supabase Auth and nothing else (delete_my_account)
    public async Task<IActionResult> OnPostErase()
    {
        if (Who.Token is not { } token) return await Fail("Sign in first.", "delete", status: 401);
        // a subscription still running is cancelled with Stripe first, so nothing more is charged
        if (P is { } p)
        {
            var (me, refused) = await Me("delete");
            if (me is null) return refused!;
            try
            {
                var kept = await payments.KeptFor(p, me.Id);
                if (kept?.ProviderSubscription is { Length: > 0 } running && kept.Status != "canceled")
                    await payments.Stripe(p, HttpMethod.Delete, $"subscriptions/{Uri.EscapeDataString(running)}");
            }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException or System.Text.Json.JsonException)
            {
                return await Fail("Your subscription couldn't be cancelled just now, so the account has been kept. Try again in a moment.", "delete", status: 502);
            }
        }
        try { await db.SiteCall("delete_my_account", new { }, token); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException) { return await Fail("Something went wrong. Try again in a moment.", "delete"); }
        await auth.SignOut(token);
        FcSite.Forget(HttpContext);
        return await Done("erased", message: "Your account has been deleted.");
    }

    // On to Stripe's checkout for the plan picked. The subscription it starts carries this account's
    // id, which is how the webhook knows whose it is.
    public async Task<IActionResult> OnPostSubscribe()
    {
        if (P is not { } p) return await Fail("Subscriptions are coming soon.", "subscribe");
        var (me, refused) = await Me("subscribe");
        if (me is null) return refused!;
        var userId = me.Id;
        var plan = Text("plan") == "yearly" ? "yearly" : "monthly";
        // the creator whose link the account came from, if any, so Stripe's records show it too
        var creator = Who.Token is { } token ? await CreatorRef.Of(db, token) : null;
        string to;
        try
        {
            var kept = await payments.KeptFor(p, userId);
            if (kept is not null && kept.Status != "canceled") return await Fail("This account already has a subscription.", "subscribe");
            var gift = Gift;
            if (GiftCode is { Length: > 0 } && (gift is null || await FreeMonth.Used(payments, p, gift)))
            {
                giftSpent = true;
                return await Fail("That free month link has already been used or has ended.", "subscribe");
            }
            var trial = kept is null || gift is not null;
            Dictionary<string, object?> Form(bool cardFree) => new()
            {
                ["mode"] = "subscription",
                ["line_items"] = new[] { new { price = p.PriceOf(plan, clock.GetUtcNow()), quantity = 1 } },
                // Stripe sells as the merchant of record and takes care of the VAT
                ["managed_payments"] = new { enabled = true },
                ["client_reference_id"] = userId,
                ["metadata"] = new { user_id = userId, @ref = creator },
                // a first subscription starts with a free trial (owner, 2026-12-08) that needs no card
                // (owner, 2026-12-22): one added before it ends is first charged then; with none, Stripe
                // cancels the subscription when the trial ends. Anyone who has subscribed before pays at once.
                ["subscription_data"] = new
                {
                    metadata = new { user_id = userId, @ref = creator, gift },
                    trial_period_days = gift is not null ? FreeMonth.Days : trial ? Payments.TrialDays : (int?)null,
                    trial_settings = cardFree ? new { end_behavior = new { missing_payment_method = "cancel" } } : null,
                },
                ["payment_method_collection"] = cardFree ? "if_required" : "always",
                // a returning subscriber keeps their record with Stripe
                [kept?.ProviderCustomer is { Length: > 0 } ? "customer" : "customer_email"] = kept?.ProviderCustomer is { Length: > 0 } customer ? customer : me.Email,
                ["success_url"] = $"{Origin}/account?paid=1",
                ["cancel_url"] = $"{Origin}/account?view=subscribe",
            };
            System.Text.Json.JsonElement session;
            try { session = await payments.Stripe(p, HttpMethod.Post, "checkout/sessions", Form(trial)); }
            // should Stripe refuse the card-free trial (Managed Payments may not take it), the trial
            // still opens, with the card taken at the start as before, rather than no checkout at all
            catch (HttpRequestException e) when (trial && e.StatusCode == System.Net.HttpStatusCode.BadRequest)
            {
                session = await payments.Stripe(p, HttpMethod.Post, "checkout/sessions", Form(false));
            }
            to = session.GetProperty("url").GetString()!;
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or System.Text.Json.JsonException or KeyNotFoundException or InvalidOperationException)
        {
            return await Fail("The checkout couldn't be opened just now. Try again in a moment.", "subscribe", status: 502);
        }
        return Away(to);
    }

    // On to Stripe's own page for a subscriber: change the card, see invoices, cancel
    public async Task<IActionResult> OnPostManage()
    {
        if (P is not { } p) return await Fail("Subscriptions are coming soon.", "account");
        var (me, refused) = await Me("account");
        if (me is null) return refused!;
        string to;
        try
        {
            var kept = await payments.KeptFor(p, me.Id);
            if (kept?.ProviderCustomer is not { Length: > 0 } customer) return await Fail("No subscription on this account.", "account");
            to = (await payments.Stripe(p, HttpMethod.Post, "billing_portal/sessions", new { customer, return_url = $"{Origin}/account" })).GetProperty("url").GetString()!;
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or System.Text.Json.JsonException or KeyNotFoundException or InvalidOperationException)
        {
            return await Fail("That page couldn't be opened just now. Try again in a moment.", "account", status: 502);
        }
        return Away(to);
    }
}
