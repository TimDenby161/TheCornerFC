using Microsoft.AspNetCore.Html;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.NationTabs;

// A nation's page (owner's design, 2026-12-29; this folder is Pages/Nation): the header every tab
// shares (its shirt and head coach), then the tab.
public abstract class NationPageModel(Database db, IConfiguration settings, SiteEnvironment env) : PageModel
{
    protected Database Db { get; } = db;
    public NationBase N { get; private set; } = null!;
    public Shirt Shirt { get; private set; } = null!;
    // "Tuchel": as the pages call him; null where no team sheet names a coach
    public string? Coach { get; private set; }
    public string Under => Coach is null ? "" : $" under {Coach}";
    // the coach's matches, as clubs' shapes and records are counted
    protected List<ClubMatch> Games { get; private set; } = [];
    public int Won { get; private set; }
    // his matches, newest first
    public List<Nation.NatMatch> Latest { get; private set; } = [];
    // the first match counted, where there were earlier ones we have no line-ups for
    public string? CountedFrom { get; private set; }
    public string Join => PredictedLineups.SubscribeLink(Request.Query);
    public string Trial => Payments.From(settings, env) is not null ? $"{Payments.TrialDays} days free" : "What members get";
    protected Visitor Visitor => TheCornerFC.Web.Site.Visitor.Of(HttpContext);

    KitsDoc kits = new(null);
    readonly Dictionary<Shirt, int> worn = [];

    public async Task<IActionResult> OnGet(string name)
    {
        var kitsTask = Db.KeptDocOrNull<KitsDoc>("kits");     // (none before the first export that writes it)
        var n = await NationBase.Load(Db, name, Visitor.Token);
        kits = await kitsTask ?? kits;
        if (n is null) return NotFound();
        N = n;
        ViewData["Name"] = n.Name;
        Shirt = Shirts.For(n.Name, NationKits.For(n.Name));
        if (n.Spell is { } spell)
        {
            Coach = spell.Coach is { Length: > 0 } c ? ClubPage.ShortName(c) : null;
            Games = spell.Rows.Select(m => new ClubMatch(m.Date, 0, 0, 0, m.Gf, m.Ga, 0, m.Formation, null, null, null, null, null, null)).ToList();
            Won = spell.Rows.Count(m => m.Gf > m.Ga);
            Latest = Enumerable.Reverse(spell.Rows).ToList();
            CountedFrom = spell.Full ? null : ClubPage.LongDate(spell.Rows[0].Date);
        }
        if (!Visitor.SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        return await Load() ?? Page();
    }

    // the tab's own part; a result in place of the page where it has one
    protected abstract Task<IActionResult?> Load();

    public static string Matches(int n) => $"{n} match{(n == 1 ? "" : "es")}";
    public static string Where(string venue) => venue switch { "H" => "Home", "A" => "Away", _ => "Neutral" };
    public static string Cup(string? tournament) => (tournament ?? "").Replace("UEFA ", "").Replace(" - ", " ").Replace("Qualification", "qualifying");
    // his club, where the site has a name for it
    int? Team(int player) => N.Known.GetValueOrDefault(player)?.Team is { } t && N.Site.Teams.ContainsKey(t.ToString(System.Globalization.CultureInfo.InvariantCulture)) ? t : null;
    public string? ClubOf(int player) => Team(player) is { } t ? FrontPage.Brief(N.Site.TeamName(t)) : null;

    // A player in his club's shirt (his country's where we don't know the club). A page shows the
    // same shirt many times: it is drawn once, in the layout, after the tab has said which it wants
    public IHtmlContent Wears(int player)
    {
        var shirt = Team(player) is { } t ? Shirts.For(N.Site.TeamName(t), kits.Kit(t)) : Shirt;
        if (!worn.TryGetValue(shirt, out var i)) worn[shirt] = i = worn.Count;
        return new HtmlString($"<svg class=\"kf\" viewBox=\"0 0 48 42\" aria-hidden=\"true\" focusable=\"false\"><use href=\"#na-{i}\"/></svg>");
    }
    public IHtmlContent Worn => new HtmlString($"<svg class=\"shirt-defs\" width=\"0\" height=\"0\" aria-hidden=\"true\" focusable=\"false\">{string.Concat(worn.Select(w => Shirts.Symbol($"na-{w.Value}", w.Key)))}</svg>");

    // His Ability: the number, a lock where it is for subscribers, or nothing
    public IHtmlContent Ability(int player, string cls = "mz-big") => N.Known.GetValueOrDefault(player) switch
    {
        { Rank: { } r } => new HtmlString($"<span class=\"{cls}\" title=\"Ability out of 100\">{Js.RoundInt(r)}</span>"),
        { Locked: true } => new HtmlString("<span class=\"cb-lock\" role=\"img\" aria-label=\"Ability: for subscribers\">🔒</span>"),
        _ => HtmlString.Empty,
    };
}
