using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// The national team ranking: the club Elo run over every men's international since 1872
// (web/src/routes/(app)/nations).
public sealed partial class NationsModel(Database db) : PageModel
{
    // one table, no switch (owner, 2026-12-22): Attack, Defence, Style, Current, and 1 yr for how it's playing now
    public static readonly string[] Sorts = ["current", "attack", "defence", "style", "change"];
    public string Sort { get; private set; } = "current";
    public string Confed { get; private set; } = "all";
    public NationsDoc Doc { get; private set; } = null!;
    public List<Row> Rows { get; private set; } = [];
    public FilterMenuModel Menu { get; private set; } = null!;
    public Dictionary<string, string> Keep => Sort == Sorts[0] ? [] : new() { ["sort"] = Sort };
    // each confederation by its part of the world, as the other lists' menus name them
    static readonly Dictionary<string, string> Parts = new() { ["UEFA"] = "Europe", ["CONMEBOL"] = "South America", ["CONCACAF"] = "North America", ["CAF"] = "Africa", ["AFC"] = "Asia", ["OFC"] = "Oceania" };

    public sealed record Row(string Name, string? Page, string? Flag, string? Confed, string Current, int Tier, double? Change, string Tip,
        string? Attack, int AttackTier, string? Defence, int DefenceTier, double? Style);

    public async Task OnGet()
    {
        var docTask = db.KeptDoc<NationsDoc>("nations", TimeSpan.FromMinutes(5));
        // (the Players page's filters' read, kept for both: here, the nationalities the site has players from)
        var facetsTask = Players.Facets(db);
        await Task.WhenAll(docTask, facetsTask);
        var d = Doc = docTask.Result;
        var asked = Request.Query["sort"].ToString();
        Sort = Sorts.Contains(asked) ? asked : Sorts[0];
        var c = Request.Query["c"].ToString();
        Confed = NationsDoc.Confeds.Contains(c) ? c : "all";
        Menu = ClubTable.FlatMenu(Confed, [("all", "World", "Every nation", d.Nations.Count()),
            .. NationsDoc.Confeds.Select(k => (k, Parts[k], $"{Parts[k]} ({k})", d.Nations.Count(n => n.Confed == k)))]);
        var worldRank = d.Nations.OrderByDescending(n => n.Current).Select((n, i) => (n.Name, i + 1)).ToDictionary(x => x.Name, x => x.Item2);
        // the colours compare each figure with every nation's
        List<double> Every(Func<NationsDoc.Nation, double?> f) => d.Nations.Select(f).OfType<double>().ToList();
        var attacks = Every(n => n.Attack);
        var defences = Every(n => n.Defence);
        // the nationality page's name for a nation (the feed's), if the site has players from it
        var nats = facetsTask.Result.Nats.ToHashSet();
        string? PageName(string name) => new[] { name }.Concat(d.Aliases?.GetValueOrDefault(name) ?? []).FirstOrDefault(nats.Contains);
        if (!Visitor.Of(HttpContext).SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        ViewData["TabHead"] = TabHead.For("Nations", "nations");
        double? Key(NationsDoc.Nation n) => Sort switch
        {
            "change" => n.Current - n.YearAgo,
            "attack" => n.Attack,
            "defence" => n.Defence,
            "style" => n.Attack - n.Defence,
            _ => n.Current,
        };
        static string? R(double? x) => x is { } y ? Score.Text(y, Score.Nation) : null;
        Rows = d.Nations.Where(n => Confed == "all" || n.Confed == Confed)
            .OrderByDescending(n => Key(n) ?? double.NegativeInfinity).ThenByDescending(n => n.Current)
            .Select(n => new Row(n.Name, PageName(n.Name), FlagRe().IsMatch(n.Flag) ? n.Flag : null, n.Confed, Score.Text(n.Current, Score.Nation), d.Tier(n.Current),
                n.YearAgo is { } then ? Score.Change(then, n.Current, Score.Nation) : null,
                $"World #{worldRank[n.Name]} · Last 12 months: {n.W}W {n.D}D {n.L}L · Last match: {n.Last.Gf}–{n.Last.Ga} v {n.Last.Opp} ({n.Last.Comp}, {NationsDoc.ShortDate(n.Last.Date)} {n.Last.Date[..4]}) · {n.Played} internationals rated",
                R(n.Attack), n.Attack is { } a ? NationsDoc.TierAmong(a, attacks) : 1,
                R(n.Defence), n.Defence is { } df ? NationsDoc.TierAmong(df, defences) : 1,
                n.Attack is { } at && n.Defence is { } de ? Score.Change(de, at, Score.Nation) : null))
            .ToList();
    }

    public string Address(string? c = null, string? sort = null)
    {
        c ??= Confed;
        sort ??= Sort;
        var q = new Dictionary<string, string>();
        if (c != "all") q["c"] = c;
        if (sort != Sorts[0]) q["sort"] = sort;
        return q.Count > 0 ? "?" + Markup.Query(q) : Request.Path.Value!;
    }

    [GeneratedRegex("^[a-z]{2}(-[a-z]{3})?$")] private static partial Regex FlagRe();
}
