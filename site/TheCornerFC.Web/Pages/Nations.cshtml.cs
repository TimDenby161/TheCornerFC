using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// The national team ranking (owner's design, 2026-12-31): the club Elo run over every men's
// international since 1872.
public sealed partial class NationsModel(Database db) : PageModel
{
    // one table, no switch (owner, 2026-12-22): Attack, Defence, Style, Current, and 1 yr for how it's playing now
    public static readonly string[] Sorts = ["current", "attack", "defence", "style", "change"];
    public string Sort { get; private set; } = "current";
    public string Confed { get; private set; } = "all";
    public NationsDoc Doc { get; private set; } = null!;
    public StrengthList List { get; private set; } = null!;
    static readonly StrengthList.Col[] Cols =
    [
        new("current", "Now", "Now", "How good the team is now, out of 100. About 7 points is one goal a game on a neutral ground."),
        new("attack", "Attack", "Attack", "How well they score, out of 100. About 13 points over the other side's defence is one more goal a game."),
        new("defence", "Defence", "Defence", "How well they stop goals, out of 100."),
        new("style", "Style", "Style", "Attack minus defence. Above 0 is an attacking side, below 0 a defensive one."),
        new("change", "1 year", "1 year", "How far they have moved in the last 12 months."),
    ];
    // each confederation by its part of the world, as the other lists' menus name them
    static readonly Dictionary<string, string> Parts = new() { ["UEFA"] = "Europe", ["CONMEBOL"] = "South America", ["CONCACAF"] = "North America", ["CAF"] = "Africa", ["AFC"] = "Asia", ["OFC"] = "Oceania" };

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
        var menu = ClubTable.FlatMenu(Confed, [("all", "World", "Every nation", d.Nations.Count()),
            .. NationsDoc.Confeds.Select(k => (k, Parts[k], $"{Parts[k]} ({k})", d.Nations.Count(n => n.Confed == k)))]);
        var worldRank = d.Nations.OrderByDescending(n => n.Current).Select((n, i) => (n.Name, i + 1)).ToDictionary(x => x.Name, x => x.Item2);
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
        static StrengthList.Cell R(double? x) => new(x is { } y ? Score.Text(y, Score.Nation) : "–");
        // (the bars run up to the strongest shown from 30 points under it, or the weakest if nearer, so the gaps between them show)
        var shown = d.Nations.Where(n => Confed == "all" || n.Confed == Confed).Select(Key).OfType<double>().DefaultIfEmpty().ToList();
        double high = shown.Max(), low = Math.Max(shown.Min(), high - 30 * Score.Nation);
        var rows = d.Nations.Where(n => Confed == "all" || n.Confed == Confed)
            .OrderByDescending(n => Key(n) ?? double.NegativeInfinity).ThenByDescending(n => n.Current)
            .Select(n =>
            {
                var page = PageName(n.Name);
                return new StrengthList.Row(n.Name, page is null ? null : Site.Menu.PageHref("nation", page), FlagRe().IsMatch(n.Flag) ? n.Flag : null, Shirts.For(n.Name, NationKits.For(n.Name)), false,
                    n.W + n.D + n.L is var p and > 0 ? $"Won {n.W} of {p} in a year" : "No games this past year",
                    $"World #{worldRank[n.Name]} · Last 12 months: {n.W}W {n.D}D {n.L}L · Last match: {n.Last.Gf}–{n.Last.Ga} v {n.Last.Opp} ({n.Last.Comp}, {NationsDoc.ShortDate(n.Last.Date)} {n.Last.Date[..4]}) · {n.Played} internationals rated",
                    Sort is "current" or "attack" or "defence" && Key(n) is { } bar ? Math.Max(3, ClubPage.Pct(100 * (bar - low) / Math.Max(high - low, 1))) : 0,
                    [new(Score.Text(n.Current, Score.Nation)), R(n.Attack), R(n.Defence),
                        // (attacking isn't better than defending: no colour)
                        StrengthList.Moved(n.Attack is { } at && n.Defence is { } de ? Score.Change(de, at, Score.Nation) : null) with { Way = 0 },
                        StrengthList.Moved(n.YearAgo is { } then ? Score.Change(then, n.Current, Score.Nation) : null)]);
            }).ToList();
        List = new("nations-body", Confed == "all" ? "Nations" : Parts[Confed], "nations", menu, "nation-filters", "/nations", Sort == Sorts[0] ? [] : new() { ["sort"] = Sort }, Sort, k => Address(sort: k), Cols, rows);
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
