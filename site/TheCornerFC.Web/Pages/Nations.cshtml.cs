using System.Text.RegularExpressions;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// The national team ranking: the club Elo run over every men's international since 1872
// (web/src/routes/(app)/nations).
public sealed partial class NationsModel(Database db) : PageModel
{
    // the switch: ovr (Baseline, Gap, Current, 1 yr) or side (Attack, Defence, Style, Current), as on Clubs
    public static readonly (string Key, string Label, string Name, string[] Sorts)[] Views =
        [("ovr", "Strength", "Strength", ["current", "baseline", "gap", "change"]),
         ("side", "Att / Def", "Attack and defence", ["attack", "defence", "style", "current"])];
    public string View { get; private set; } = "ovr";
    public string Sort { get; private set; } = "current";
    public string Confed { get; private set; } = "all";
    public NationsDoc Doc { get; private set; } = null!;
    public List<Row> Rows { get; private set; } = [];

    public sealed record Row(string Name, string? Page, string? Flag, string? Confed, int Current, int Tier, int? Change, string Tip,
        int? Baseline, int BaselineTier, int? Gap, int? Attack, int AttackTier, int? Defence, int DefenceTier, int? Style);

    public async Task OnGet()
    {
        var docTask = db.KeptDoc<NationsDoc>("nations", TimeSpan.FromMinutes(5));
        // (the Players page's filters' read, kept for both: here, the nationalities the site has players from)
        var facetsTask = Players.Facets(db);
        await Task.WhenAll(docTask, facetsTask);
        var d = Doc = docTask.Result;
        var v = Request.Query["view"].ToString();
        View = Views.Any(x => x.Key == v) ? v : "ovr";
        var sorts = Views.First(x => x.Key == View).Sorts;
        var asked = Request.Query["sort"].ToString();
        Sort = sorts.Contains(asked) ? asked : sorts[0];
        var c = Request.Query["c"].ToString();
        Confed = NationsDoc.Confeds.Contains(c) ? c : "all";
        var worldRank = d.Nations.OrderByDescending(n => n.Current).Select((n, i) => (n.Name, i + 1)).ToDictionary(x => x.Name, x => x.Item2);
        // the colours compare each figure with every nation's
        List<double> Every(Func<NationsDoc.Nation, double?> f) => d.Nations.Select(f).OfType<double>().ToList();
        var baselines = Every(n => n.Baseline);
        var attacks = Every(n => n.Attack);
        var defences = Every(n => n.Defence);
        // the nationality page's name for a nation (the feed's), if the site has players from it
        var nats = facetsTask.Result.Nats.ToHashSet();
        string? PageName(string name) => new[] { name }.Concat(d.Aliases?.GetValueOrDefault(name) ?? []).FirstOrDefault(nats.Contains);
        if (!Visitor.Of(HttpContext).SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        ViewData["TabHead"] = TabHead.For("Nations", "nations");
        double? Key(NationsDoc.Nation n) => Sort switch
        {
            "baseline" => n.Baseline,
            "gap" => n.Current - n.Baseline,
            "change" => n.Current - n.YearAgo,
            "attack" => n.Attack,
            "defence" => n.Defence,
            "style" => n.Attack - n.Defence,
            _ => n.Current,
        };
        static int? R(double? x) => x is { } y ? Js.RoundInt(y) : null;
        Rows = d.Nations.Where(n => Confed == "all" || n.Confed == Confed)
            .OrderByDescending(n => Key(n) ?? double.NegativeInfinity).ThenByDescending(n => n.Current)
            .Select(n => new Row(n.Name, PageName(n.Name), FlagRe().IsMatch(n.Flag) ? n.Flag : null, n.Confed, Js.RoundInt(n.Current), d.Tier(n.Current),
                R(n.Current - n.YearAgo),
                $"World #{worldRank[n.Name]} · Last 12 months: {n.W}W {n.D}D {n.L}L · Last match: {n.Last.Gf}–{n.Last.Ga} v {n.Last.Opp} ({n.Last.Comp}, {NationsDoc.ShortDate(n.Last.Date)} {n.Last.Date[..4]}) · {n.Played} internationals rated",
                R(n.Baseline), n.Baseline is { } b ? NationsDoc.TierAmong(b, baselines) : 1, R(n.Current - n.Baseline),
                R(n.Attack), n.Attack is { } a ? NationsDoc.TierAmong(a, attacks) : 1,
                R(n.Defence), n.Defence is { } df ? NationsDoc.TierAmong(df, defences) : 1,
                R(n.Attack - n.Defence)))
            .ToList();
    }

    public string Address(string? c = null, string? sort = null, string? view = null)
    {
        c ??= Confed;
        view ??= View;
        sort ??= view == View ? Sort : null;
        var q = new Dictionary<string, string>();
        if (c != "all") q["c"] = c;
        if (view != "ovr") q["view"] = view;
        if (sort is not null && sort != Views.First(x => x.Key == view).Sorts[0]) q["sort"] = sort;
        return q.Count > 0 ? "?" + Markup.Query(q) : Request.Path.Value!;
    }

    [GeneratedRegex("^[a-z]{2}(-[a-z]{3})?$")] private static partial Regex FlagRe();
}
