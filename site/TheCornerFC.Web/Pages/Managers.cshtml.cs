using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Managers: each club's current manager ranked by his career rating, or by how far his current
// club's strength has moved since he took over, less his league's own drift; ?m= shows one
// manager's career, club by club (Site/Managers.cs, site_clubs.manager_table).
public sealed class ManagersModel(Database db) : PageModel
{
    public string Sort { get; private set; } = "rating";
    public int? League { get; private set; }
    public string Who { get; private set; } = "";
    public List<(int Id, string Name, int Count)> Leagues { get; private set; } = [];
    public List<Managers.Row> Rows { get; private set; } = [];
    public (ManagersDoc.Manager Manager, List<Managers.CareerRow> Rows)? Career { get; private set; }

    public async Task OnGet()
    {
        var siteTask = db.KeptDoc<SiteDoc>("site");
        var docTask = db.KeptDocOrNull<ManagersDoc>("managers", TimeSpan.FromMinutes(5));
        var rankingsTask = db.KeptDocOrNull<Rankings>("rankings");
        await Task.WhenAll(siteTask, docTask, rankingsTask);
        // a rating takes the colour a club of that Current Strength has on the Clubs page
        // (no colour if the club ranking can't be read)
        Func<double, int> tier = rankingsTask.Result is { } rk ? Clubs.Tiers(Clubs.From(rk), "current") : _ => 0;
        // (none until the first export after this page went live: an empty list until then)
        var (site, doc) = (siteTask.Result, docTask.Result ?? new ManagersDoc([], [], 20));
        var asked = Request.Query["sort"].ToString();
        Sort = Managers.Sorts.Contains(asked) ? asked : "rating";
        Leagues = Managers.Leagues(doc, site);
        League = int.TryParse(Request.Query["c"], out var c) && Leagues.Any(l => l.Id == c) ? c : null;
        var who = Request.Query["w"].ToString();
        Who = Managers.Whos.Any(w => w.Key == who) ? who : "";
        Rows = Managers.Rows(doc, site, League, Sort, Who, tier);
        Career = int.TryParse(Request.Query["m"], out var m) ? Managers.Career(doc, site, m, tier) : null;
        if (!Visitor.Of(HttpContext).SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        ViewData["TabHead"] = TabHead.For("Managers", "managers");
    }

    public string Address(string? sort = null, int? league = -1, int? manager = null)
    {
        sort ??= Sort;
        var lg = league == -1 ? League : league;
        var q = new Dictionary<string, string>();
        if (lg is { } l) q["c"] = l.ToString();
        if (Who != "") q["w"] = Who;
        if (sort != "rating") q["sort"] = sort;
        if (manager is { } mg) q["m"] = mg.ToString();
        return q.Count > 0 ? "?" + Markup.Query(q) : Request.Path.Value!;
    }
}
