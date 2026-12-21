using System.Text.RegularExpressions;

namespace TheCornerFC.Web.Site;

// Tab is the name the stylesheet uses for body[data-tab].
public sealed record Section(string Tab, string Label, string Path);
public sealed record MenuGroup(string Label, IReadOnlyList<Section> Sections);

public static partial class Menu
{
    static readonly MenuGroup Primary = new("", [
        new("matches", "Matches", "/matches"),
        new("predictedlineups", "Predicted line-ups", PredictedLineups.Path),
        new("clubplanner", "Club Planner", "/club-planner"),
    ]);
    static readonly MenuGroup Ratings = new("Ratings", [
        new("table", "Clubs", "/clubs"),
        new("table", "Players", "/players"),
        new("leagues", "Leagues", "/leagues"),
        new("nations", "Nations", "/nations"),
        new("managers", "Managers", Managers.Path),
    ]);
    static readonly Section Points = new("fantasypoints", "Fantasy points", "/fantasy-points");
    static readonly Section Efl = new("efl", "EFL Fantasy", "/efl-fantasy");
    static readonly Section Transfers = new("myteam", "Transfer planner", "/transfer-planner");
    static readonly MenuGroup Fantasy = new("Fantasy", [Points, Transfers]);
    static readonly MenuGroup OwnerFantasy = new("Fantasy", [Points, Efl, Transfers]);
    static readonly MenuGroup Stats = new("Stats", [
        new("stats", "Stats", "/stats"),
        new("lineups", "Line-up record", "/lineups"),
    ]);
    static readonly MenuGroup OwnerStats = new("Stats", [
        .. Stats.Sections, new("fantasyrecord", "Fantasy record", "/fantasy-record"),
    ]);
    static readonly MenuGroup Games = new("Games", [
        new("btm", "Beat the Model", "/beat-the-model"),
    ]);
    static readonly MenuGroup Results = new("Results", [
        new("changes", "Model Change Tracker", "/admin/changes"),
    ]);

    public static IEnumerable<MenuGroup> For(bool owner, bool admin)
    {
        yield return Primary;
        yield return Ratings;
        yield return owner || admin ? OwnerFantasy : Fantasy;
        yield return owner || admin ? OwnerStats : Stats;
        yield return Games;
        if (admin) yield return Results;
    }

    // Pages kept but not in any menu (owner, 2026-12-14: the Prediction record, reached from How the
    // models work, X posts and search), still named as their own section.
    public static readonly MenuGroup Unlisted = new("", [
        new("record", "Prediction record", "/record"),
    ]);

    static readonly Section[] Every = For(owner: true, admin: true).Append(Unlisted)
        .SelectMany(g => g.Sections).ToArray();

    // The section a page belongs to: its menu entry, or for a club's, player's, competition's,
    // country's, nation's or match's page "club"; anything else is "home".
    public static string TabFor(string path)
    {
        foreach (var s in Every)
            if (path == s.Path || path.StartsWith(s.Path + "/", StringComparison.Ordinal)) return s.Tab;
        return OwnPage().IsMatch(path) ? "club" : "home";
    }

    public static Section? Current(string path) =>
        Every.FirstOrDefault(s => path.StartsWith(s.Path, StringComparison.Ordinal));

    // A link to a club's, competition's, country's, player's or nation's page.
    public static string PageHref(string kind, string id) => $"/{kind}/{Js.EncodeUriComponent(id)}";
    public static string MethodologyHref(string section) => $"/methodology#{section}";

    // The old site's files by their own names (/terms.html, /index.html): where each is here, or
    // null for any other path.
    public static string? OldFile(string path)
    {
        var m = OldFiles().Match(path);
        return !m.Success ? null : m.Groups[1].Value == "index" ? "/" : $"/{m.Groups[1].Value}";
    }

    [GeneratedRegex(@"^/(club|player|league|country|nation|match)/")]
    private static partial Regex OwnPage();

    [GeneratedRegex(@"^/(index|methodology|terms|privacy)\.html$")]
    private static partial Regex OldFiles();
}
