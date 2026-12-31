using System.Text.Encodings.Web;
using System.Text.Unicode;
using Microsoft.AspNetCore.HttpOverrides;
using Microsoft.Extensions.WebEncoders;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

// Numbers and dates are written the British way whatever the server's own setting (1,234.5, not
// 1.234,5): the pages say what the current site says
System.Globalization.CultureInfo.DefaultThreadCurrentCulture = System.Globalization.CultureInfo.GetCultureInfo("en-GB");
System.Globalization.CultureInfo.DefaultThreadCurrentUICulture = System.Globalization.CultureInfo.GetCultureInfo("en-GB");

var builder = WebApplication.CreateBuilder(args);

// Which copy of the site this server is, production or staging: from the app's settings, or the
// file scripts/environment.py writes on this machine. None named: the server doesn't start.
var env = SiteEnvironment.Choose(builder.Configuration["SITE_ENV"], builder.Environment.ContentRootPath);
builder.Services.AddSingleton(env);
builder.Services.AddSingleton(TimeProvider.System);
builder.Services.AddSingleton<FantasyPointsCache>();
builder.Services.AddHttpClient<Database>(c => c.Timeout = TimeSpan.FromSeconds(10));
// one Database for the server, so the kept documents are shared between requests
builder.Services.AddSingleton(sp => new Database(
    sp.GetRequiredService<IHttpClientFactory>().CreateClient(nameof(Database)), env, sp.GetRequiredService<TimeProvider>()));
// sign-in: Supabase Auth's web addresses, asked from here (Core's AuthClient.cs, site/lib/Core)
builder.Services.AddHttpClient<AuthClient>(c => c.Timeout = TimeSpan.FromSeconds(10));
// payments: Stripe and the subscriptions table, with the server's own keys (Site/Payments.cs)
builder.Services.AddHttpClient<PaymentsClient>(c => c.Timeout = TimeSpan.FromSeconds(20));
// My team: a signed-in visitor's FPL squad, asked of FPL's public API (Site/FplSquad.cs); one
// client for the server, so the hour each team is kept is shared between requests
builder.Services.AddHttpClient(nameof(FplSquadClient), c =>
{
    c.BaseAddress = new Uri("https://fantasy.premierleague.com/api/");
    c.Timeout = TimeSpan.FromSeconds(10);
    c.DefaultRequestHeaders.UserAgent.ParseAdd("Mozilla/5.0 (compatible; site)");
});
builder.Services.AddSingleton(sp => new FplSquadClient(sp.GetRequiredService<IHttpClientFactory>().CreateClient(nameof(FplSquadClient))));
builder.Services.AddRazorPages();
// pages written in UTF-8 as they read (·, é, ’), not as character codes: only <, >, &, quotes are escaped
builder.Services.Configure<WebEncoderOptions>(o => o.TextEncoderSettings = new TextEncoderSettings(UnicodeRanges.All));
// Azure's front door and Cloudflare say which address and scheme the visitor used
builder.Services.Configure<ForwardedHeadersOptions>(o =>
{
    o.ForwardedHeaders = ForwardedHeaders.XForwardedFor | ForwardedHeaders.XForwardedProto | ForwardedHeaders.XForwardedHost;
    o.KnownIPNetworks.Clear();
    o.KnownProxies.Clear();
    // a visitor can send these headers too: the host one is taken only when it names this site,
    // so no request can make the server write another site's address into an email or a redirect
    o.AllowedHosts = [env.Host, $"www.{env.Host}"];
});

var app = builder.Build();
ClientAssets.Load(app.Environment.WebRootPath);   // the React parts' entry, by its hashed name

app.UseForwardedHeaders();
app.UseGate(env);
// A page that fails: the fault goes to the server's log, never onto the page
app.UseExceptionHandler("/error/500");
app.UseStatusCodePagesWithReExecute("/error/{0}");
// who is signed in, before any page runs (Core's Sessions.cs, site/lib/Core); after the error pages, so the Admin
// gate's "no such page" is the site's own not-found page
app.UseSessions();
app.UseRouting();
app.MapStaticAssets();
app.MapRazorPages().WithStaticAssets();

// Which copy of the site answered, the commit it was built from and the database it reads: what
// the staging check and a promotion read to know what is really deployed (guide/environments.md).
app.MapGet("/version", (HttpContext c) =>
{
    c.Response.Headers.CacheControl = "no-store";
    return Results.Json(new { environment = env.Name, commit = builder.Configuration["COMMIT"] ?? "local", project = env.Project, site = "csharp" });
});
app.MapGet("/robots.txt", (HttpContext c) =>
{
    c.Response.Headers.CacheControl = "public, max-age=3600";
    return Results.Text(Crawlers.Robots(env, c.Request.Host.Host), "text/plain; charset=utf-8");
});
// The live site's sitemap. Anywhere else there is none.
app.MapGet("/sitemap.xml", async (HttpContext c, Database db, TimeProvider clock) =>
{
    if (!env.IsProduction || c.Request.Host.Host != env.Host) return Results.NotFound();
    var doc = await db.KeptDoc<Rankings>("rankings");
    // the last 7 days' and the next 7 days' matches; without them if the database doesn't answer
    IEnumerable<int> matches = [];
    try
    {
        var (from, to) = Crawlers.SitemapDays(clock.GetUtcNow());
        var site = await db.KeptDoc<SiteDoc>("site");
        var answer = await db.KeptAsk<MatchesAnswer>("site_matches", new { p_from = from, p_to = to }, TimeSpan.FromHours(6));
        if (site is not null && answer?.Matches is not null) matches = Crawlers.SitemapMatches(ClubData.MatchRows(site, answer)).ToList();
    }
    catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { }
    // the Premier League's players (T-091): their ids only, kept for a day; without them if the database doesn't answer
    IEnumerable<int> players = [];
    try
    {
        var teams = doc.Clubs().Where(t => t.League == Crawlers.SitemapPlayerLeague).Select(t => t.Team).Distinct().Order().ToArray();
        if (teams.Length > 0)
            players = await db.Kept("sitemap:players", TimeSpan.FromHours(24), async () =>
            {
                var site = await db.KeptDoc<SiteDoc>("site");
                var answer = await db.SiteAsk<PlayersAnswer?>("site_players", new { p_teams = teams, p_limit = 2000 });
                return site is null || answer?.Rows is null ? [] : Crawlers.SitemapPlayers(ClubData.Players(site, answer.Rows), teams).ToList();
            });
    }
    catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { }
    c.Response.Headers.CacheControl = "public, max-age=86400";
    return Results.Text(Crawlers.Sitemap($"https://{env.Host}", doc.Clubs(), matches, players), "application/xml; charset=utf-8");
});

// What the Players page's club and nationality boxes list, asked for when one is first opened
app.MapGet("/players/options", async (HttpContext c, Database db) =>
{
    var b = await Players.Load(db, c.Request.Query);
    c.Response.Headers.CacheControl = "public, max-age=300";
    return Results.Json(Players.Who(b.Site, b.Facets, b.Countries), Database.Json);
});
// Every ranked club's colours for what the browser draws itself (the pickers, Beat the Model), asked
// for once a page: {team: "shirt,number"} with the number readable on the shirt (KitsDoc), then the
// shirt as the server draws it, "fill,trim,pattern,pattern's fill" (Shirts); `parts` its outline and patterns
app.MapGet("/kits", async (HttpContext c, Database db) =>
{
    var (kits, site) = (await db.KeptDocOrNull<KitsDoc>("kits") ?? new(null), await db.KeptDoc<SiteDoc>("site"));
    c.Response.Headers.CacheControl = "public, max-age=3600";
    var all = kits.All().ToDictionary(k => k.Key, k => (object)$"{k.Value},{Shirts.For(site.TeamName(int.Parse(k.Key)), kits.Kit(int.Parse(k.Key))) switch { var s => $"{s.Fill},{s.Trim},{s.Pattern},{s.PatternFill}" }}");
    all["parts"] = Shirts.Parts;
    return Results.Json(all, Database.Json);
});
// A player's clubs season by season, for the tip over a season's rank in the Players table: asked
// for on the first hover over his row
app.MapGet("/players/seasons", async (HttpContext c, Database db) =>
{
    var id = c.Request.Query["id"].ToString();
    if (id.Length is 0 or > 9 || !id.All(char.IsAsciiDigit)) return Results.BadRequest();
    var token = Visitor.Of(c).Token;
    var siteTask = db.KeptDoc<SiteDoc>("site");
    var docTask = db.AskAs<PlayerDoc?>(token, "site_player_page", new { p_id = int.Parse(id) });
    try { await Task.WhenAll(siteTask, docTask); } catch (Exception) when (siteTask.IsCompletedSuccessfully) { } // (no file: no tip)
    if (token is null) c.Response.Headers.CacheControl = "public, max-age=300";
    return Results.Json(Players.SeasonSpells(siteTask.Result, docTask.IsCompletedSuccessfully ? docTask.Result : null), Database.Json);
});

// Subscribe, as an address of its own: the account page's Subscribe view. It is where the emailed
// link comes back to when an account was made on the way to subscribing (the email's template adds
// its token after a "?", so that address can't carry a choice of its own).
app.MapGet("/subscribe", (HttpContext c) =>
{
    c.Response.Headers["X-Robots-Tag"] = "noindex";
    return Results.Redirect("/account?view=subscribe");
});

// The owner's FPL page joined Fantasy points (owner's decision 2026-12-13): one fantasy points page
app.MapGet("/fpl", () => Results.Redirect("/fantasy-points", permanent: true));
// My FPL team became the Transfer planner, free with an account (2026-12-17)
app.MapGet("/my-fpl-team", () => Results.Redirect("/transfer-planner", permanent: true));

// The Model was retired (owner's decision 2026-12-14): its change register is on How the models work,
// its accuracy figures on Stats
app.MapGet("/model", () => Results.Redirect("/methodology#changes", permanent: true));

// What a match card asks for as it is opened or comes into view
MatchEndpoints.Map(app);
MatchView.Map(app);
PlayerView.Map(app);
ShareCards.Map(app);
ClubPlans.Map(app);
FantasyEndpoints.Map(app);
FantasyPointsCache.Map(app);
FplSquadClient.Map(app);
WhoStarts.Map(app);
BeatTheModel.Map(app);
RoundEmail.Map(app);
XiEmail.Map(app);
// Stripe's webhook: off until the server has payments' secrets
StripeWebhook.Map(app);

app.Run();

// so the tests can start the site (WebApplicationFactory)
public partial class Program;
