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
        new("changes", "Model Changes", "/admin/changes"),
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

    // Each page's small drawing in the menu, as lines on a 24 by 24 square
    static readonly Dictionary<string, string> Icons = new()
    {
        ["/matches"] = "M3 5h18v14H3zM12 5v14M12 9a3 3 0 0 1 0 6a3 3 0 0 1 0-6M3 9h3v6H3M21 9h-3v6h3",
        [PredictedLineups.Path] = "M8 3l-6 4l2 5l3-1v10h10V11l3 1l2-5l-6-4a4 4 0 0 1-8 0",
        ["/club-planner"] = "M4 5h16v16H4zM4 10h16M8 2v5M16 2v5M8 14h3M13 14h3M8 17.500h3",
        ["/clubs"] = "M12 2l8 3v7c0 5-4 8-8 10c-4-2-8-5-8-10V5z",
        ["/players"] = "M12 3a4 4 0 0 1 0 8a4 4 0 0 1 0-8M4 21c0-9 16-9 16 0",
        ["/leagues"] = "M7 3h10v7a5 5 0 0 1-10 0zM7 5H3c0 4 1 6 4 6M17 5h4c0 4-1 6-4 6M12 15v5M8 21h8",
        ["/nations"] = "M5 22V3M5 4c5-3 9 3 15 0v10c-6 3-10-3-15 0",
        [Managers.Path] = "M6 3h12v18H6zM9 3v3h6V3M9 11h6M9 15h4",
        ["/fantasy-points"] = "M12 2.500l3 6.200l6.700 1l-4.900 4.700l1.200 6.800L12 18l-6 3.200l1.200-6.800L2.300 9.700l6.700-1z",
        ["/transfer-planner"] = "M4 8h15M15 4l4 4l-4 4M20 16H5M9 12l-4 4l4 4",
        ["/efl-fantasy"] = "M12 3l9 9l-9 9l-9-9z",
        ["/stats"] = "M3 20h18M4 16l5-6l4 3l7-9",
        ["/lineups"] = "M4 12l5 5L20 6",
        ["/fantasy-record"] = "M4 12l5 5L20 6",
        ["/beat-the-model"] = "M12 3a9 9 0 0 1 0 18a9 9 0 0 1 0-18M12 8a4 4 0 0 1 0 8a4 4 0 0 1 0-8",
        ["/admin/changes"] = "M4 7h16M4 12h16M4 17h10",
    };
    public static string? Icon(string path) => Icons.GetValueOrDefault(path);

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
