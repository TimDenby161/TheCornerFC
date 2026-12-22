namespace TheCornerFC.Web.Site;

// The Corner FC on the family's shared security core (TimDenby161/Core, site/lib/Core): FC's two
// copies, what its pages may use beyond the site itself, and what FC does around the core's Gate and
// Sessions. The core was taken from FC's own Site/Gate.cs, Sessions.cs, Auth.cs and
// SiteEnvironment.cs, and FC now runs on it too, so a security fix lands
// once for every site.
public static class FcSite
{
    // The two copies, and which database each reads (guide/environments.md), as
    // web/src/lib/environments.ts has them. Nothing here is secret: a project's id and its
    // publishable key only identify it, and the database decides what the key may do. The Python
    // jobs name the same projects (PROJECTS in thecornerfc/config.py); a test holds the lists together.
    // Analytics: the live site's Cloudflare Web Analytics token (public: it is in every page), none
    // for staging, so testing there isn't counted.
    public static readonly SiteSettings Settings = new()
    {
        Name = "fc",
        Production = new("production", "thecornerfc.com", "bookkurhdabdeccckjbn", "sb_publishable_JZ_oJVHIO75SFbFc95LQew_3wmKuvM7",
            Analytics: "4abd63bf4c214b11a52e0977656d8d12"),
        Staging = new("staging", "staging.thecornerfc.com", "sjvzmlbdowebylnzvisa", "sb_publishable_eLnEE_9Qx_BLV4kWpSQACA_-xn1YXNj"),
        // Cloudflare's bot check (Turnstile) runs its script in a frame of its own
        ScriptSources = ["https://challenges.cloudflare.com"],
        FrameSources = ["https://challenges.cloudflare.com"],
        // the nations' flags
        ImageSources = ["https://flagcdn.com"],
        // a form may go on to Google's sign-in by way of the sign-in service (the core adds the
        // service itself), and to Stripe's checkout and its page for managing a subscription
        FormActions = ["https://accounts.google.com", "https://checkout.stripe.com", "https://billing.stripe.com"],
        // the only posts from outside: Stripe's webhook, known by its signature (Site/Payments.cs),
        // and the round email's one-click unsubscribe, which can only turn that email off
        // (Site/RoundEmail.cs)
        CrossSitePostPaths = [StripeWebhook.Path, RoundEmail.StopPath],
    };

    // Turnstile's site key for each copy: staging uses Turnstile's published test key, which always
    // passes (staging has no widget of its own)
    static readonly IReadOnlyDictionary<string, string> BotChecks = new Dictionary<string, string>
    {
        ["production"] = "0x4AAAAAAFQgIiqxiuE9dqIM",
        ["staging"] = "1x00000000000000000000AA",
    };

    // FC's names for the core's environment, as the rest of the site and its tests use them
    extension(SiteEnvironment env)
    {
        public string Url => env.SupabaseUrl;
        public string Key => env.SupabaseKey!;
        public string Project => env.SupabaseProject!;
        public string BotCheck => BotChecks[env.Name];

        public static IReadOnlyDictionary<string, SiteEnvironment> All => new Dictionary<string, SiteEnvironment>
        {
            ["production"] = Settings.Production,
            ["staging"] = Settings.Staging,
        };

        // A server must say which it is. There is no default: one that names neither fails to start.
        public static SiteEnvironment Named(string? name) =>
            name is "production" or "staging"
                ? Settings.Choose(name)
                : throw new InvalidOperationException(
                    $"SITE_ENV must be \"production\" or \"staging\" (it is {(string.IsNullOrEmpty(name) ? "not set" : $"\"{name}\"")}): " +
                    "run python scripts/environment.py on this machine, or set it in the app's settings");

        // Which one this server is: SITE_ENV from the app's settings (Azure), or on this machine the
        // file scripts/environment.py writes beside the solution (site/environment.local). Never named
        // by hand.
        public static SiteEnvironment Choose(string? fromSettings, string contentRoot)
        {
            if (!string.IsNullOrEmpty(fromSettings)) return SiteEnvironment.Named(fromSettings);
            var file = Path.Combine(contentRoot, "..", "environment.local");
            var line = File.Exists(file)
                ? File.ReadLines(file).FirstOrDefault(l => l.StartsWith("SITE_ENV=", StringComparison.Ordinal))
                : null;
            return SiteEnvironment.Named(line?["SITE_ENV=".Length..].Trim());
        }
    }

    // Sign-up keeps FC's own details with the account: the round email's box and the site
    // news's, which email_prefs_get() and email_site_news_get() (or the site-news job) record
    // the first time, and the scores typed on Beat the Model before signing up (btm_draft,
    // SignupDraft.cs), and the creator's link it came from, which the database records as the account
    // is made (CreatorRef.cs)
    public static Task<AuthAnswer> SignUp(this AuthClient auth, string email, string password, string? captcha, string redirectTo,
        bool weeklyEmail, bool newsEmail = false, Dictionary<string, int[]>? draft = null, string? creator = null, string? src = null) =>
        auth.SignUp(email, password, captcha, redirectTo, new { weekly_email = weeklyEmail, news_email = newsEmail, btm_draft = draft, @ref = creator, src });

    // The scores carried by the sign-up let go once they've been offered back and used, so they
    // aren't kept with the account
    public static Task<AuthAnswer> ClearDraft(this AuthClient auth, string token) =>
        auth.UpdateData(token, new { btm_draft = (object?)null });

    // Signing out forgets the session and the owner cookie, so a signed-out browser's menu loses the
    // Fantasy links at once
    public static void Forget(HttpContext c)
    {
        Sessions.Forget(c);
        c.Response.Cookies.Delete("owner", new CookieOptions { Path = "/" });
    }

    // The core's Gate (headers, page policy, https and the site's own address, the other copy refused,
    // staging noindex), then the old site's files by their old names (/terms.html) to the page here
    public static IApplicationBuilder UseGate(this IApplicationBuilder app, SiteEnvironment env) =>
        app.UseGate(Settings, env).Use(async (context, next) =>
        {
            if (Menu.OldFile(context.Request.Path.Value ?? "/") is { } moved)
            {
                context.Response.StatusCode = 301;
                context.Response.Headers.Location = moved + context.Request.QueryString.Value;
                return;
            }
            await next(context);
        });

    // The core's Sessions (posts only from FC's own pages, emailed links and Google finished, the
    // session renewed, signed-in pages never cached), with FC's own around it
    public static IApplicationBuilder UseSessions(this IApplicationBuilder app) => app
        .Use(async (context, next) =>
        {
            // A form by the old site's addresses (/account?/signin, ?/switch: SvelteKit's form for an
            // action): the same page's handler here (?handler=signin)
            var request = context.Request;
            if (request.QueryString.Value is { } qs && qs.StartsWith("?/") && qs.Length > 2)
                request.QueryString = new QueryString($"?handler={Uri.EscapeDataString(qs[2..].Split('&')[0])}");
            await next(context);
        })
        .UseSessions(Settings)
        .Use(async (context, next) =>
        {
            // FC's visitor: their time zone, and their account where the session has an email
            var visitor = Visitor.For(context, TheCorner.Core.Visitor.Of(context).Session);
            context.Items[Visitor.Key] = visitor;
            // a creator's link (?ref=), kept for a sign-up, and claimed by a new account (Site/CreatorRef.cs)
            await CreatorRef.Note(context, visitor);
            // a post's or advert's link (?src=), the same way (Site/SourceTag.cs)
            await SourceTag.Note(context, visitor);
            // the fantasy points copy, fetched in the background after a restart (Site/FantasyPoints.cs):
            // on a page a browser opens, not on the asks its scripts make
            if (visitor.Token is { } token && HttpMethods.IsGet(context.Request.Method)
                && context.Request.Headers.Accept.ToString().Contains("text/html", StringComparison.OrdinalIgnoreCase))
                context.RequestServices.GetService<FantasyPointsCache>()?.Prime(context.RequestServices.GetRequiredService<TheCornerFC.Web.Data.Database>(), token);
            // nothing in the Admin area is kept, whoever asks; and it is the administrator's only,
            // checked here before any of it runs (Site/Admin.cs)
            if (Admin.IsAdminPath(context.Request.Path.Value ?? ""))
                context.Response.OnStarting(() => { context.Response.Headers.CacheControl = "private, no-store"; return Task.CompletedTask; });
            if (!await Admin.Gate(context)) return;
            await next(context);
        });
}
