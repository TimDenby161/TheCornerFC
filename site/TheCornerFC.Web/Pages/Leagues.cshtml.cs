using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Every league with rated clubs (owner's design, 2026-12-31): strongest first by the average Current
// Strength of its clubs to start, or by another column.
public sealed class LeaguesModel(Database db) : PageModel
{
    static readonly string[] Sorts = ["current", "lt", "trend", "clubs"];
    public string Sort { get; private set; } = "current";
    public StrengthList List { get; private set; } = null!;
    public string Filter { get; private set; } = "all";   // or a continent, as the menu has it
    static readonly StrengthList.Col[] Cols =
    [
        new("current", "Now", "Now", "How good the league's clubs are now, on average, out of 100."),
        new("lt", "Long run", "Long run", "How good its clubs usually are, on average, out of 100."),
        new("trend", "Change", "Change", "Now against the long run: + means its clubs are better than they usually are."),
        new("clubs", "Clubs", "Clubs", "How many of its clubs we rate this season."),
    ];
    string Address(string sort)
    {
        var q = new Dictionary<string, string>();
        if (Filter != "all") q["c"] = Filter;
        if (sort != "current") q["sort"] = sort;
        return q.Count > 0 ? "?" + Markup.Query(q) : Request.Path.Value!;
    }

    public async Task OnGet()
    {
        var siteTask = db.KeptDoc<SiteDoc>("site");
        var docTask = db.KeptDoc<Rankings>("rankings");
        var kitsTask = db.KeptDocOrNull<KitsDoc>("kits");     // (none before the first export that writes it)
        await Task.WhenAll(siteTask, docTask, kitsTask);
        var (site, kits) = (siteTask.Result, kitsTask.Result ?? new(null));
        var all = Clubs.From(docTask.Result);
        var asked = Request.Query["sort"].ToString();
        Sort = Sorts.Contains(asked) ? asked : "current";
        if (!Visitor.Of(HttpContext).SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        ViewData["TabHead"] = TabHead.For("Leagues", "leagues");
        double Key(Leagues.Average c) => Sort switch { "clubs" => c.Clubs, "trend" => c.Trend, "lt" => c.Lt, _ => c.Current };
        var every = Leagues.Averages(site, all);
        static string Continent(Leagues.Average c) => Names.ContinentOf(ClubTable.CountryDisplay(c.Country));
        var c0 = Request.Query["c"].ToString();
        Filter = Names.Continents.Contains(c0) ? c0 : "all";
        var menu = ClubTable.FlatMenu(Filter, [("all", "All", "Every league", every.Count),
            .. Names.Continents.Select(k => (k, k, $"Leagues in {k}", every.Count(c => Continent(c) == k))).Where(x => x.Item4 > 0 || x.Item1 == Filter)]);
        var rows = every.Where(c => Filter == "all" || Continent(c) == Filter).OrderByDescending(Key).ThenByDescending(c => c.Lt).Select(c =>
        {
            var country = ClubTable.CountryDisplay(c.Country);
            var best = Leagues.LeagueClubs(all, c.Lid).MaxBy(x => x.Current)!;
            // (the bar on the country pages' scale: 450 an empty one, 1050 a full one)
            return new StrengthList.Row(c.Name, $"/league/{c.Lid}", Names.FlagCodes.GetValueOrDefault(country), Shirts.For(site.TeamName(best.Team), kits.Kit(best.Team)), true,
                $"{country}, best is {FrontPage.Brief(site.TeamName(best.Team))}", null, Sort is "current" or "lt" ? Math.Max(3, ClubPage.Pct((Key(c) - 450) / 6)) : 0,
                [new(Score.Text(c.Current)), new(Score.Text(c.Lt)), StrengthList.Moved(c.Trend), new(c.Clubs.ToString())]);
        }).ToList();
        List = new("leagues-body", Filter == "all" ? "Leagues" : Filter, "leagues", menu, "league-filters", "/leagues", Sort == "current" ? [] : new() { ["sort"] = Sort }, Sort, Address, Cols, rows);
    }
}
