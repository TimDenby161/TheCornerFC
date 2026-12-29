using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Home: the page that sells the site to someone new (owner's design, 2026-12-29). The round's free
// predicted team standing on the pitch, how those line-ups have done, a match to call, the fantasy
// captain (home.js asks for him: fantasy figures are never written here) and the membership.
// A signed-in visitor arriving at the bare address goes on to Matches; so does anyone who has closed
// Home on this device (home-first.js). The site's name in the menu still opens it.
public sealed class IndexModel(Database db, TimeProvider clock, IConfiguration settings, SiteEnvironment env) : PageModel
{
    public FrontPage.Team? Team { get; private set; }
    public PredictedLineups.RecordLine? Record { get; private set; }
    public FrontPage.Marked? Marked { get; private set; }
    public FrontPage.Call? Call { get; private set; }
    public KitsDoc Kits { get; private set; } = new(null);
    public bool SignedIn { get; private set; }
    public bool Subscriber { get; private set; }
    public DateTimeOffset Now { get; private set; }
    public AccountModel.PriceWords Prices => AccountModel.PricesAt(Now);
    public bool Founder => Payments.Founder(Now);
    public bool Pay => Payments.From(settings, env) is not null;
    public string Join { get; private set; } = "/account?view=subscribe";

    static async Task<T?> Quiet<T>(Task<T> t) where T : class
    {
        try { return await t; }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { return null; }
    }

    public async Task<IActionResult> OnGet()
    {
        var visitor = Visitor.Of(HttpContext);
        (SignedIn, Now) = (visitor.SignedIn, clock.GetUtcNow());
        var from = Request.Headers.Referer.ToString();
        if (SignedIn && !(Uri.TryCreate(from, UriKind.Absolute, out var r) && r.GetLeftPart(UriPartial.Authority) == $"{Request.Scheme}://{Request.Host}"))
            return Redirect("/matches");
        Join = PredictedLineups.SubscribeLink(Request.Query);
        var (dayFrom, dayTo) = PredictedLineups.Days(Now);
        // (the same kept answers as Predicted line-ups)
        var site = await db.KeptDoc<SiteDoc>("site");
        var answerTask = Quiet(db.KeptAsk<MatchesAnswer>("site_matches", new { p_from = dayFrom, p_to = dayTo, p_leagues = new[] { BeatTheModel.League } }, TimeSpan.FromMinutes(10)));
        var recordTask = Home.LineupDoc(db);
        var kitsTask = Quiet(db.KeptDoc<KitsDoc>("kits"));
        // the free match is the same for everyone: asked as a visitor who isn't signed in
        var freeTask = Quiet(db.KeptAsk<PredictedLineups.FreeXi>("site_free_xi", new { }, TimeSpan.FromMinutes(10)));
        var subTask = Subscription.Of(db, HttpContext);
        await Task.WhenAll(answerTask, recordTask, kitsTask, freeTask, subTask);
        Subscriber = subTask.Result?.Subscriber == true;
        Kits = kitsTask.Result ?? Kits;
        var round = site is not null && answerTask.Result is { Matches: not null } a ? BeatTheModel.PreviewRound(ClubData.MatchRows(site, a), Now)?.Matches ?? [] : [];
        var free = PredictedLineups.FreeOf(freeTask.Result, round, Now);
        if (site is not null)
        {
            if (free is { } id) Team = await FreeTeam(site, round, id, visitor.Zone.Tz);
            Team ??= await Before(site, visitor.Zone.Tz);
            Call = FrontPage.ToCall(round, free, site, Now);
            Record = PredictedLineups.Record(recordTask.Result, Now);
            Marked = FrontPage.Latest(recordTask.Result, site, Now);
        }
        Response.Headers.CacheControl = SignedIn ? "private, no-store" : "public, max-age=60";
        return Page();
    }

    async Task<FrontPage.Team?> FreeTeam(SiteDoc site, List<Match> round, int id, string tz)
    {
        if (await Quiet(db.KeptAsk<PredictedLineups.Answer>("site_lineups", new { p_fixture = id }, TimeSpan.FromMinutes(10))) is not { Locked: not true, Xi.Count: > 0 } a) return null;
        var pids = PredictedLineups.Pids([a]);
        var players = new Dictionary<int, Player>();
        if (await Quiet(db.KeptAsk<PlayersAnswer>("site_players", new { p_ids = pids, p_limit = pids.Length }, TimeSpan.FromMinutes(10))) is { } pa)
            foreach (var p in ClubData.Players(site, pa.Rows)) players[p.Id] = p;
        var m = PredictedLineups.Round(round.Where(x => x.Id == id).ToList(), site, new Dictionary<int, PredictedLineups.Answer?> { [id] = a }, Now, players);
        return FrontPage.Of(m.FirstOrDefault(), Now, tz);
    }

    // The last marked one. The database can take seconds over it when nobody has asked lately: the
    // page doesn't wait past two (the next visit has it)
    async Task<FrontPage.Team?> Before(SiteDoc site, string tz)
    {
        var rankings = await Quiet(db.KeptDoc<Rankings>("rankings"));
        if (rankings is null) return null;
        var ask = Quiet(Home.Xi(db, site, Data.Clubs.From(rankings), tz, Now)!);
        return await Task.WhenAny(ask, Task.Delay(TimeSpan.FromSeconds(2))) == ask ? FrontPage.Of(ask.Result) : null;
    }
}
