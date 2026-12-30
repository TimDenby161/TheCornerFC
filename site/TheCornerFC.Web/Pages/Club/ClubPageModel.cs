using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;
using Match = TheCornerFC.Web.Data.Match;

namespace TheCornerFC.Web.Pages.ClubTabs;

// A club's page (owner's design, 2026-12-29; this folder is Pages/Club): the header every tab
// shares, in the club's colour, then the tab.
public abstract class ClubPageModel(Database db, IConfiguration settings, SiteEnvironment env) : PageModel
{
    protected Database Db { get; } = db;
    public ClubBase C { get; private set; } = null!;
    protected Visitor Visitor => TheCornerFC.Web.Site.Visitor.Of(HttpContext);

    public sealed record LeagueLink(int Id, string Name);
    public sealed record Standing(int Rank, int? Points, bool Played);
    public sealed record FormDot(char C, string Title);
    // a match to come from the club's side. Win: our chance that it wins; Locked: that is for subscribers
    public sealed record Coming(int Id, DateTimeOffset Kickoff, bool Live, bool Home, int Opp, string Name, Shirt Shirt, string Comp, int? Win, bool Locked);

    public string Brief => FrontPage.Brief(C.Name);
    public Shirt Shirt { get; private set; } = null!;
    public LeagueLink? League { get; private set; }
    public string? Coach { get; private set; }
    public Standing? Place { get; private set; }
    public int? World { get; private set; }
    // the place we expect at the season's end, and when that is
    public int? EndPlace { get; private set; }
    public string End { get; private set; } = "by May";
    public List<FormDot> Form { get; private set; } = [];
    public ClubView.Race? Race { get; private set; }
    public bool Pay => Payments.From(settings, env) is not null;
    public string Join => PredictedLineups.SubscribeLink(Request.Query);
    public string Trial(string what) => Pay ? $"{what}: {Payments.TrialDays} days free" : "What members get";
    public Shirt ShirtOf(int team, string name) => Shirts.For(name, C.Kit(team));

    public async Task<IActionResult> OnGet(string id)
    {
        var c = await ClubBase.Load(Db, id);
        if (c is null) return NotFound();
        C = c;
        ViewData["Name"] = c.Name;
        var (r, site) = (c.Rank, c.Site);
        Shirt = ShirtOf(c.Id, c.Name);
        Coach = c.Doc?.Coach?.Name;
        var lg = Table && r?.InLeague == true ? await LeagueFileOrNull(r.League) : null;
        if (!Visitor.SignedIn) Response.Headers.CacheControl = "public, max-age=60";

        if (r is not null)
        {
            World = c.All.Count(x => x.Current > r.Current) + 1;
            if (site.Comp(r.League) is not null) League = new(r.League, site.LeagueShort(r.League) is { Length: > 0 } s ? s : site.CompLabel(r.League));
        }
        // recent form: results in all competitions, newest first
        Form = c.Rows.TakeLast(6).Reverse().Select(m => new FormDot(ClubPage.Result(m.Gf, m.Ga),
            $"{ClubPage.ShortDate(m.Date)}: {m.Gf}–{m.Ga} {(m.Home != 0 ? "v" : "at")} {c.Opponent(m.Opponent)}, {site.CompLabel(m.League)}")).ToList();
        if (lg is not null)
        {
            if (LeagueFiles.TableRows(lg).FirstOrDefault(t => t.Team == c.Id) is { } me) Place = new(me.Rank, me.Points, me.Played is > 0);
            if (LeagueFiles.Headline(lg).FirstOrDefault(h => h.Team == c.Id) is { Left: > 0 } h) EndPlace = h.Place;
            if (ClubPage.SeasonsOf(c.Rows).Calendar) End = "at the end";
            Race = ClubView.RaceOf(lg, c.Id, t => FrontPage.Brief(lg.Teams?.GetValueOrDefault(t.ToString()) ?? site.TeamName(t)));
        }
        return await Load() ?? Page();
    }

    // the league as anyone sees it: the places and points by the end are in it (site_league)
    async Task<LeagueFile?> LeagueFileOrNull(int league)
    {
        try { return await Db.AskAs<LeagueFile?>(null, "site_league", new { p_id = league }); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { return null; }
    }

    protected Coming Of(Match m, bool paywall)
    {
        var home = m.Home == C.Id;
        var opp = home ? m.Away : m.Home;
        var name = C.Site.TeamName(opp);
        int? win = null;
        if (m.PHome is { } ph && m.PDraw is { } pd) { var p = Cards.ShownProbs(ph, pd); win = home ? p[0] : p[2]; }
        return new(m.Id, DateTimeOffset.Parse(m.Kickoff, System.Globalization.CultureInfo.InvariantCulture), ClubData.Live.Contains(m.Status), home, opp, FrontPage.Brief(name), ShirtOf(opp, name), C.Site.CompLabel(m.League), win, win is null && paywall);
    }

    // whether the tab shows the club's place in its league (a read of its own)
    protected virtual bool Table => true;

    // the tab's own part; a result in place of the page where it has one
    protected abstract Task<IActionResult?> Load();
}
