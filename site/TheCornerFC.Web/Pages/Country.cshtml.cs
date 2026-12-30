using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// A country (owner's design, 2026-12-29): its leagues, strongest first, the clubs too good for
// theirs, its strongest clubs, its cups and its national team.
public sealed class CountryModel(Database db) : PageModel
{
    const int Few = 10, Table = 50, Good = 3;

    // Best: its strongest club, whose shirt it wears; Width: its bar
    public sealed record League(int Id, string Name, int Clubs, string? Best, Shirt? Shirt, string? Strength, int Width);
    public sealed record Club(int Rank, int Team, string Name, string League, Shirt Shirt, double Now, double? Move, int Width);

    public string Name { get; private set; } = "";
    public string? Flag { get; private set; }
    public Shirt Shirt { get; private set; } = null!;
    public List<(int N, string Word)> Facts { get; private set; } = [];
    public List<League> Leagues { get; private set; } = [];
    public List<(int Id, string Name)> Cups { get; private set; } = [];
    public List<Club> TooGood { get; private set; } = [];
    public List<Club> Clubs { get; private set; } = [];
    public (string Name, int Rank)? Team { get; private set; }
    public List<Site.Leagues.RatingRow> Rows { get; private set; } = [];
    public Site.Leagues.Sort Sort { get; private set; } = new("current", -1);
    public bool Sorted { get; private set; }
    public int Total { get; private set; }

    public async Task<IActionResult> OnGet(string name)
    {
        var siteTask = db.KeptDoc<SiteDoc>("site");
        var docTask = db.KeptDoc<Rankings>("rankings");
        var kitsTask = db.KeptDocOrNull<KitsDoc>("kits");     // (none before the first export that writes it)
        var nationsTask = NationBase.Ranking(db);
        await Task.WhenAll(siteTask, docTask, kitsTask, nationsTask);
        var (site, kits) = (siteTask.Result, kitsTask.Result ?? new(null));
        var comps = site.Competitions.Where(kv => kv.Value.Country == name && kv.Value.Type != "International")
            .Select(kv => (Lid: int.Parse(kv.Key), Comp: kv.Value)).ToList();
        if (comps.Count == 0) return NotFound();
        var all = Data.Clubs.From(docTask.Result);
        ViewData["Name"] = Name = ClubTable.CountryDisplay(name);
        Flag = Names.FlagCodes.GetValueOrDefault(Name);
        Shirt = Shirts.For(Name, NationKits.For(Name));
        Shirt ShirtOf(int team) => Shirts.For(site.TeamName(team), kits.Kit(team));
        string Brief(int team) => FrontPage.Brief(site.TeamName(team));

        var leagues = comps.Where(c => c.Comp.Type == "League")
            .Select(c => { var clubs = Site.Leagues.LeagueClubs(all, c.Lid); return (c.Lid, c.Comp.Name, Clubs: clubs, Avg: Site.Leagues.AvgRating(clubs)); })
            .OrderByDescending(c => c.Avg ?? -1).ToList();
        Leagues = leagues.Select(l =>
        {
            var best = l.Clubs.MaxBy(c => c.Current);
            // (one scale for every country: 450 an empty bar, 1050 a full one)
            return new League(l.Lid, l.Name, l.Clubs.Count, best is null ? null : Brief(best.Team), best is null ? null : ShirtOf(best.Team),
                l.Avg is { } a ? Score.Text(a) : null, l.Avg is { } v ? Math.Max(3, ClubPage.Pct((v - 450) / 6)) : 0);
        }).ToList();
        int Order(int lid) { var k = Names.GroupOrder.ToList().IndexOf(lid); return k < 0 ? 999 : k; }
        Cups = comps.Where(c => c.Comp.Type != "League").OrderBy(c => Order(c.Lid)).Select(c => (c.Lid, c.Comp.Name)).ToList();

        var list = leagues.SelectMany(c => c.Clubs).OrderByDescending(r => r.Current).ToList();
        Total = list.Count;
        Facts = new[] { (leagues.Count, "league"), (Cups.Count, "cup"), (Total, "club") }.Where(x => x.Item1 > 0).Select(x => (x.Item1, x.Item2 + (x.Item1 == 1 ? "" : "s"))).ToList();
        var showAll = Request.Query["all"] == "1";
        if (list.Count > 0)
        {
            // the bars start a little below the last club shown, so the gaps between them show
            var shown = showAll ? list : list.Take(Few).ToList();
            double high = list[0].Current, low = shown[^1].Current, from = low - Math.Max(high - low, 25) * .5;
            Club Of(Data.Club c, int rank) => new(rank, c.Team, Brief(c.Team), site.LeagueShort(c.League), ShirtOf(c.Team), c.Current,
                c.Form is { } f ? Score.Step(c.Current, f) : null, ClubPage.Pct(100 * (c.Current - from) / Math.Max(high - from, 1)));
            Clubs = shown.Select((c, i) => Of(c, i + 1)).ToList();
            TooGood = Site.Leagues.TooGood(leagues.Select(l => (l.Clubs, l.Avg)).ToList(), Good).Select(c => Of(c, list.IndexOf(c) + 1)).ToList();
        }
        var asked = Request.Query["sort"].FirstOrDefault();
        Sorted = asked is not null || Request.Query.ContainsKey("rev");
        Sort = Site.Leagues.PickSort(Site.Leagues.StrengthCols, "current", asked, Request.Query.ContainsKey("rev"));
        var rows = Site.Leagues.SortRows(Site.Leagues.RatingRows(Brief)(list, null, null), Sort, Site.Leagues.StrengthCols);
        Rows = showAll ? rows : rows.Take(Table).ToList();
        if (nationsTask.Result is { } ranking && Nation.For(ranking, Name) is { } n) Team = (n.Name, ranking.Nations.Count(x => x.Current > n.Current) + 1);
        if (!Visitor.Of(HttpContext).SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        return Page();
    }
}
