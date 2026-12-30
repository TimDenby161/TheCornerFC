using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.League;

// A competition's page (owner's design, 2026-12-29): the header every tab shares, then the tab.
// Each tab loads the competition (LeagueBase) and adds its own part.
public abstract class LeaguePage(Database db, IConfiguration settings, SiteEnvironment env) : PageModel
{
    public sealed record Step(int Team, string Name, Shirt Shirt, int Points);

    protected Database Db { get; } = db;
    public LeagueBase L { get; private set; } = null!;
    public string Name { get; private set; } = "";
    public string Label { get; private set; } = "";
    public string CountryKey { get; private set; } = "";
    public string Country { get; private set; } = "";
    public string? Flag { get; private set; }
    public List<(string Key, string Label)> Tabs { get; private set; } = [];
    public string Tab { get; private set; } = "";
    // the tab the competition opens on has the large header
    public bool First => Tab == (L.Table.Count > 0 ? "table" : "matches");
    // the season's end as a tab: "By May", or "At the end" for a cup or a season inside one year
    public string End { get; private set; } = "";
    public bool Started { get; private set; }
    // how far in it is: "17 of 38 played"
    public string? Played { get; private set; }
    public List<Step> Podium { get; private set; } = [];
    public bool Pay => Payments.From(settings, env) is not null;
    public string Join => PredictedLineups.SubscribeLink(Request.Query);
    public string Trial => Pay ? $"{Payments.TrialDays} days free" : "What members get";
    protected Visitor Visitor => Site.Visitor.Of(HttpContext);

    KitsDoc kits = new(null);
    public string Brief(int team) => FrontPage.Brief(L.Club(team));
    // a name with a word too long for a phone's columns is drawn narrower, never cut
    public static string? Narrow(string name) => name.Split(' ', '-').Any(w => w.Length > 12) ? "lw" : null;
    public Shirt ShirtOf(int team) => Shirts.For(L.Club(team), kits.Kit(team));

    public async Task<IActionResult> OnGet(string id)
    {
        var kitsTask = Db.KeptDocOrNull<KitsDoc>("kits");     // (none before the first export that writes it)
        var l = await LeagueBase.Load(Db, id, Visitor.Token);
        kits = await kitsTask ?? kits;
        if (l is null) return NotFound();
        L = l;
        if (!Visitor.SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        Name = l.Comp?.Name ?? l.Site.CompLabel(l.Id);
        Label = l.Site.CompLabel(l.Id);
        CountryKey = l.Comp?.Country ?? "World";
        Country = ClubTable.CountryDisplay(CountryKey);
        Flag = Names.FlagCodes.GetValueOrDefault(Country);
        var league = l.Comp?.Type == "League";
        End = league && DateTime.TryParse(l.Lg?.Start, CultureInfo.InvariantCulture, out var from) && from.Month < 6 || !league ? "At the end" : "By May";
        // a cup without a table has no standings and nothing to project
        Tabs = new List<(string, string)> { ("table", "Table"), ("projected", End), ("matches", "Matches"), ("clubs", "Strength") }
            .Where(t => (t.Item1 != "table" && t.Item1 != "projected") || l.Table.Count > 0).ToList();
        Tab = (Request.Path.Value ?? "").Split('/').ElementAtOrDefault(3) ?? "";
        ViewData["Name"] = Name;
        Started = l.Table.Any(r => r.Played > 0);
        if (Started && l.Table.Select(r => r.Group).Distinct().Count() == 1)
        {
            var top = l.Table[0];
            var left = l.Fixtures.Count(f => (f.Home == top.Team || f.Away == top.Team) && !Leagues.Finished.Contains(f.Status) && f.Status is not ("CANC" or "ABD"));
            Played = league && left > 0 ? $"{top.Played} of {top.Played + left} played" : $"{top.Played} played";
            if (l.Table.Count >= 3) Podium = l.Table.Take(3).Select(r => new Step(r.Team, Brief(r.Team), ShirtOf(r.Team), r.Points ?? 0)).ToList();
        }
        return await Load() ?? Page();
    }

    // the tab's own part; a result in place of the page where it has one (a redirect)
    protected abstract Task<IActionResult?> Load();
}
