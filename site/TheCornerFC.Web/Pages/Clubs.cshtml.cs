using System.Text.Json;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Clubs: every club ranked by strength, filtered by competition, country or region, with Exclude
// and a search, sorted by any rating column (web/src/routes/(app)/clubs). The OVR / ATT / DEF switch
// ranks them instead by the attack or defence rating (`view`), World and In lg then counting on it.
public sealed class ClubsModel(Database db) : PageModel
{
    // the rows drawn in the table as the page opens; the rest wait as text, built and drawn as the list
    // scrolls (table.js): laying out every club at once took the browser over a second
    public const int First = 100;
    public static readonly string[] Sorts = ["lt", "trend", "current", "form"];
    public static readonly (string Key, string Label, string Field, string Name)[] Views =
        [("ovr", "OVR", "current", "Overall"), ("att", "ATT", "attack", "Attack"), ("def", "DEF", "defence", "Defence")];

    // the switch's choice: ovr (the full table), att or def
    public string View { get; private set; } = "ovr";
    public (string Key, string Label, string Field, string Name) Shown => Views.First(v => v.Key == View);

    public string Sort { get; private set; } = "current";
    public string Filter { get; private set; } = "all";
    public string Search { get; private set; } = "";
    public bool Wide { get; private set; }
    public FilterMenuModel Menu { get; private set; } = null!;
    public List<string> Excluded { get; private set; } = [];
    public List<Row> Rows { get; private set; } = [];
    public KitsDoc Kits { get; private set; } = new(null);

    public sealed record Row(int Team, string Name, string? Short, int League, string LeagueName, string CountryKey, string Country,
        Place Place, string Lt, int LtTier, string Current, int CurrentTier, double Trend, double? Form, string? Side, int SideTier);

    public async Task OnGet()
    {
        var siteTask = db.KeptDoc<SiteDoc>("site");
        var docTask = db.KeptDoc<Rankings>("rankings");
        var cupsTask = Cups.Load(db);
        // (none until the first export that writes kits.json: the chips keep their own shade)
        var kitsTask = db.KeptDocOrNull<KitsDoc>("kits");
        await Task.WhenAll(siteTask, docTask, cupsTask, kitsTask);
        Kits = kitsTask.Result ?? new(null);
        var site = siteTask.Result;
        var all = Clubs.From(docTask.Result);
        var countries = ClubTable.Countries(site, all);

        var q = Request.Query;
        var asked = q["sort"].ToString();
        // (the table opens sorted by Current Strength, as on the old site)
        Sort = Sorts.Contains(asked) ? asked : "current";
        View = Views.Any(v => v.Key == q["view"]) ? q["view"].ToString() : "ovr";
        // (attack and defence have no baseline or movement to sort by: that view sorts on its own)
        if (View != "ovr") Sort = "current";
        var by = View == "ovr" ? Sort : Shown.Field;
        Filter = ClubTable.KnownFilter(q["c"], countries) ? q["c"].ToString() : "all";
        var excluded = q["ex"].ToString().Split('|').Where(ClubTable.IsExcludeKey).ToHashSet();
        Excluded = excluded.ToList();
        var search = q["q"].ToString();
        Search = search.Length > 80 ? search[..80] : search;

        var (rows, wide) = ClubTable.Rows(site, all, countries, cupsTask.Result, new(Filter, excluded, Search, by));
        Wide = wide;
        Menu = ClubTable.Menu(site, countries, Filter, ClubTable.Counts(site, all, countries, cupsTask.Result, excluded), ClubTable.ClubTitles);
        var places = Clubs.Places(all, View == "ovr" ? "current" : Shown.Field);
        var sideTier = View == "ovr" ? null : Clubs.Tiers(all, Shown.Field);
        var baseTier = Clubs.Tiers(all, "lt");
        var currentTier = Clubs.Tiers(all, "current");
        // the same answer for every visitor: a shared cache may keep it for a minute
        if (!Visitor.Of(HttpContext).SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        ViewData["TabHead"] = TabHead.For("Clubs", "clubs");

        Rows = rows.Select(r =>
        {
            var comp = site.Comp(r.League);
            return new Row(r.Team, site.TeamName(r.Team), Names.ClubShort.GetValueOrDefault(r.Team), r.League, site.LeagueShort(r.League),
                comp?.Country ?? "", comp is null ? "" : ClubTable.CountryDisplay(comp.Country), places[r.Team],
                Score.Text(r.Lt), baseTier(r.Lt), Score.Text(r.Current), currentTier(r.Current), r.Trend,
                r.Form is { } f ? Score.Step(r.Current, f) : null,
                r.Value(Shown.Field) is { } v && sideTier is not null ? Score.Text(v) : null,
                r.Value(Shown.Field) is { } w && sideTier is not null ? sideTier(w) : 0);
        }).ToList();
        ViewsJson = rows.Count > 0 ? ViewsData(site, all, rows) : "";
    }

    // Every view's order, places and ratings for the rows drawn, so the switch can change the table
    // in the browser without loading the page again (table.js). `o`: for each view the rows, as
    // indexes into the drawn order, highest first as that view sorts them; `r`: for each drawn row
    // [league, clubs in it, world and league place by current, by attack, by defence, baseline,
    // its tier, gap, current, its tier, last 6, attack, its tier, defence, its tier].
    public string ViewsJson { get; private set; } = "";

    static string ViewsData(SiteDoc site, List<Club> all, List<Club> rows)
    {
        var order = new Dictionary<int, int>();
        for (var i = 0; i < all.Count; i++) order.TryAdd(all[i].Team, i);
        var places = Views.Select(v => Clubs.Places(all, v.Field)).ToArray();
        Func<double, int> lt = Clubs.Tiers(all, "lt"), current = Clubs.Tiers(all, "current"),
            attack = Clubs.Tiers(all, "attack"), defence = Clubs.Tiers(all, "defence");
        double? Shown(double? v) => v is { } x ? Score.Of(x) : null;
        var o = Views.ToDictionary(v => v.Key, v => Enumerable.Range(0, rows.Count)
            // (ties in the order the server lists them, as ClubTable.Rows sorts)
            .OrderByDescending(i => rows[i].Value(v.Field) ?? -1e9).ThenBy(i => order.GetValueOrDefault(rows[i].Team)).ToArray());
        var r = rows.Select(c => new object?[]
        {
            site.LeagueShort(c.League), places[0][c.Team].DomOf,
            places[0][c.Team].World, places[0][c.Team].Dom, places[1][c.Team].World, places[1][c.Team].Dom, places[2][c.Team].World, places[2][c.Team].Dom,
            Score.Of(c.Lt), lt(c.Lt), c.Trend, Score.Of(c.Current), current(c.Current), c.Form is { } f ? Score.Step(c.Current, f) : null,
            Shown(c.Attack), c.Attack is { } a ? attack(a) : 0, Shown(c.Defence), c.Defence is { } d ? defence(d) : 0,
        }).ToList();
        return JsonSerializer.Serialize(new { o, r });
    }

    // The page's choices as they go in the address, a default left out; `without` drops some
    public Dictionary<string, string> Choices(params string[] without)
    {
        var all = new Dictionary<string, string>();
        if (Filter != "all") all["c"] = Filter;
        if (Excluded.Count > 0) all["ex"] = string.Join('|', Excluded);
        if (Search != "") all["q"] = Search;
        if (Sort != "current") all["sort"] = Sort;
        if (View != "ovr") all["view"] = View;
        foreach (var k in without) all.Remove(k);
        return all;
    }

    public string Address(Dictionary<string, string> q) => q.Count > 0 ? "?" + Markup.Query(q) : Request.Path.Value!;
}
