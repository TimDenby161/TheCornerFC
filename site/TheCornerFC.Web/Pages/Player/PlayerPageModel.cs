using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.PlayerTabs;

// A player's page (web/src/routes/(app)/player/[id]; this folder is Pages/Player): the header every
// tab shares, then the tab. It starts from his row in the Players list and his own file, both as
// this visitor may see them; a player who isn't in the current ranks has no page.
public abstract class PlayerPageModel(Database db, IConfiguration settings, SiteEnvironment env) : PageModel
{
    protected Database Db { get; } = db;
    protected Visitor Visitor => TheCornerFC.Web.Site.Visitor.Of(HttpContext);
    public int Id { get; private set; }
    public SiteDoc Site { get; private set; } = null!;
    public Player P { get; private set; } = null!;
    public PlayerDoc? Doc { get; private set; }
    // the database held back the paid fields for this visitor (his skill scores among them, even in the free slice)
    public bool Paywall { get; private set; }
    public List<SeasonLine> Lines { get; private set; } = [];
    public List<Appearance> Apps { get; private set; } = [];
    public PlayerPage.SeasonSum? Now { get; private set; }
    public int Year { get; private set; }

    public sealed record Link(int Id, string Name);
    public sealed record Nat(string Name, string? Flag);

    public Link? Team { get; private set; }
    public Link? League { get; private set; }
    public Nat? Nationality { get; private set; }
    public string? Born { get; private set; }
    public int? Rank { get; private set; }
    public string Season { get; private set; } = "";
    public string SeasonName { get; private set; } = "";
    public (int Place, int Of)? LeagueRank { get; private set; }
    // his place among every player we rate, only where his Ability shows
    public int? World { get; private set; }
    // the name on his shirt, his shirt, his place on the pitch in words, and what he is judged on
    public string Brief { get; private set; } = "";
    public Shirt Shirt { get; private set; } = null!;
    public string Place { get; private set; } = "";
    public PlayerView.Kind Kind { get; private set; }
    public bool Keeper { get; private set; }
    public bool Pay => Payments.From(settings, env) is not null;
    public string Join => PredictedLineups.SubscribeLink(Request.Query);
    public string Trial(string what) => Pay ? $"{what}: {Payments.TrialDays} days free" : "What members get";
    KitsDoc? kits;
    public Shirt ShirtOf(int team) => Shirts.For(Club(team), kits?.Kit(team));
    public string ClubBrief(int team) => FrontPage.Brief(Club(team));

    // a club's name as his file has it (clubs the names row doesn't hold), else the site's
    public string Club(int t) => Doc?.Teams?.GetValueOrDefault(t.ToString()) ?? Site.TeamName(t);

    // A player's row and file change only at the nightly export, so a signed-out visitor's answer is
    // kept for half an hour: his four tabs, and a search engine reading them, share one read
    static readonly TimeSpan PlayerKeep = TimeSpan.FromMinutes(30);

    public async Task<IActionResult> OnGet(string id)
    {
        if (id.Length is 0 or > 9 || !id.All(char.IsAsciiDigit)) return NotFound();
        Id = int.Parse(id);
        Site = await Db.KeptDoc<SiteDoc>("site");
        var answerTask = Db.AskAs<PlayersAnswer>(Visitor.Token, "site_players", new { p_ids = new[] { Id }, p_limit = 1 }, PlayerKeep);
        var docTask = DocOrNull();
        var kitsTask = Db.KeptDocOrNull<KitsDoc>("kits");
        await Task.WhenAll(answerTask, docTask, kitsTask);
        kits = kitsTask.Result;
        var p = ClubData.Players(Site, answerTask.Result.Rows).FirstOrDefault();
        Paywall = answerTask.Result.Paywall == true;
        if (p is null) return NotFound();
        P = p;
        Doc = docTask.Result;
        Year = Site.PlayerSeasons![0];
        Lines = PlayerFiles.Seasons(Doc);
        Apps = PlayerFiles.Appearances(Doc);
        // his league minutes and stats this season, all his clubs (none yet: zero minutes)
        Now = Doc is null ? null : PlayerPage.Sum(Lines.Where(r => r.Season == Year).ToList()) ?? new(null, null, 0, null, null, null, null);
        if (!Visitor.SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        ViewData["Name"] = p.Name;

        var league = p.Team is not null && p.League is { } lg ? Site.LeagueShort(lg) : "";
        Team = p.Team is { } t ? new(t, Club(t)) : null;
        League = league != "" && p.League is { } l2 ? new(l2, league) : null;
        Nationality = p.Nationality is { } n ? new(n, Names.FlagCodes.GetValueOrDefault(n) ?? Names.FlagCodes.GetValueOrDefault(ClubTable.CountryDisplay(n))) : null;
        Born = Doc?.Born is { } b ? ClubPage.LongDate(b) : null;
        Rank = p.Rank is { } r ? Js.RoundInt(r) : null;
        Season = ClubPage.SeasonShort(Year);
        SeasonName = $"{Year}/{(Year + 1).ToString()[2..]}";
        // his place by Ability among his league's players, counted by the export
        LeagueRank = p.LgN is > 0 && p.LgRank is { } lr ? (lr, p.LgN.Value) : null;
        World = Rank is not null && !p.Locked ? p.World : null;
        Brief = ClubPage.ShortName(p.Name);
        Shirt = p.Team is { } mine ? ShirtOf(mine) : Shirts.For("", null);
        Place = PlayerView.Place(p.Position);
        Kind = PlayerView.KindOf(p.Position);
        Keeper = p.Position is not null && Names.GroupOf.GetValueOrDefault(p.Position) == "GK";
        return await Load() ?? Page();
    }

    async Task<PlayerDoc?> DocOrNull()
    {
        try { return await Db.AskAs<PlayerDoc?>(Visitor.Token, "site_player_page", new { p_id = Id }, PlayerKeep); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { return null; }
    }

    // the tab's own part; a result in place of the page where it has one
    protected abstract Task<IActionResult?> Load();
}
