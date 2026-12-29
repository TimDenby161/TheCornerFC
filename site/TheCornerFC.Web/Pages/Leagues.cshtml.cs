using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Every league with rated clubs, laid out like the Clubs ranking: strongest first by the average
// Current Strength of its clubs to start, or by another column
// (web/src/routes/(app)/leagues).
public sealed class LeaguesModel(Database db) : PageModel
{
    static readonly string[] Sorts = ["clubs", "lt", "trend", "current"];
    public string Sort { get; private set; } = "current";
    public List<Row> Rows { get; private set; } = [];
    public string Filter { get; private set; } = "all";   // or a continent, as the menu has it
    public FilterMenuModel Menu { get; private set; } = null!;
    public Dictionary<string, string> Keep => Sort == "current" ? [] : new() { ["sort"] = Sort };
    public string Address(string sort)
    {
        var q = new Dictionary<string, string>();
        if (Filter != "all") q["c"] = Filter;
        if (sort != "current") q["sort"] = sort;
        return q.Count > 0 ? "?" + Markup.Query(q) : Request.Path.Value!;
    }

    public sealed record Row(int Lid, string Name, string CountryKey, string Country, bool HasFlag, int Clubs, string Lt, int LtTier, double Trend, string Current, int CurrentTier);

    public async Task OnGet()
    {
        var siteTask = db.KeptDoc<SiteDoc>("site");
        var docTask = db.KeptDoc<Rankings>("rankings");
        await Task.WhenAll(siteTask, docTask);
        var all = Clubs.From(docTask.Result);
        var asked = Request.Query["sort"].ToString();
        Sort = Sorts.Contains(asked) ? asked : "current";
        var ltTier = Clubs.Tiers(all, "lt");
        var currentTier = Clubs.Tiers(all, "current");
        if (!Visitor.Of(HttpContext).SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        ViewData["TabHead"] = TabHead.For("Leagues", "leagues");
        double Key(Leagues.Average c) => Sort switch { "clubs" => c.Clubs, "trend" => c.Trend, "lt" => c.Lt, _ => c.Current };
        var every = Leagues.Averages(siteTask.Result, all);
        static string Continent(Leagues.Average c) => Names.ContinentOf(ClubTable.CountryDisplay(c.Country));
        var c0 = Request.Query["c"].ToString();
        Filter = Names.Continents.Contains(c0) ? c0 : "all";
        Menu = ClubTable.FlatMenu(Filter, [("all", "All", "Every league", every.Count),
            .. Names.Continents.Select(k => (k, k, $"Leagues in {k}", every.Count(c => Continent(c) == k))).Where(x => x.Item4 > 0 || x.Item1 == Filter)]);
        Rows = every.Where(c => Filter == "all" || Continent(c) == Filter).OrderByDescending(Key).ThenByDescending(c => c.Lt).Select(c =>
        {
            var country = ClubTable.CountryDisplay(c.Country);
            return new Row(c.Lid, c.Name, c.Country, country, Names.FlagCodes.ContainsKey(country), c.Clubs,
                Score.Text(c.Lt), ltTier(c.Lt), c.Trend, Score.Text(c.Current), currentTier(c.Current));
        }).ToList();
    }
}
