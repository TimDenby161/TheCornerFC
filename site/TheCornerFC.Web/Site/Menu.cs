using System.Text.RegularExpressions;

namespace TheCornerFC.Web.Site;

// The menu, in the old site's groups (web/src/lib/menu.ts). `Tab` is the name the stylesheet
// knows the section by (body[data-tab]).
public sealed record Section(string Tab, string Label, string Path);
public sealed record MenuGroup(string Label, IReadOnlyList<Section> Sections);

public static partial class Menu
{
    public static readonly IReadOnlyList<MenuGroup> Main =
    [
        // the fantasy team helper first (owner, 2026-12-13: FC's focus); Predicted line-ups (with
        // Who starts on it since 2026-12-14) is paid, the rest free with an account (T-095, T-104)
        new("Fantasy", [
            new("predictedlineups", "Predicted line-ups", PredictedLineups.Path),
            // free with an account since 2026-12-17 (owner's decision 2026-12-13: the planner is free)
            new("myteam", "Transfer planner", "/transfer-planner"),
            new("fantasypoints", "Fantasy points", "/fantasy-points"),
            new("btm", "Beat the Model", "/beat-the-model"),
        ]),
        new("Predictions", [
            new("matches", "Matches", "/matches"),
            new("stats", "Stats", "/stats"),
            new("lineups", "Line-up record", "/lineups"),
        ]),
        new("Ratings", [
            new("table", "Clubs", "/clubs"),
            new("clubplanner", "Club Planner", "/club-planner"),
            new("table", "Players", "/players"),
            new("leagues", "Leagues", "/leagues"),
            new("nations", "Nations", "/nations"),
        ]),
    ];

    // The Admin area is the site administrator's: in the menu for them only, and every address
    // under /admin is refused to anyone else by the server and by the database.
    // (Research merged into the tracker; Model vs Market, Paper Simulation and X posts retired:
    // owner, 2026-12-14)
    public static readonly MenuGroup Admin = new("Admin", [
        new("changes", "Model Change Tracker", "/admin/changes"),
    ]);

    // EFL Fantasy is the site owner's: in the menu for the owner only.
    public static readonly MenuGroup Owner = new("Fantasy", [
        new("efl", "EFL Fantasy", "/efl-fantasy"),
    ]);

    // Pages kept but not in any menu (owner, 2026-12-14: the Prediction record, reached from How the
    // models work, X posts and search), still named as their own section.
    public static readonly MenuGroup Unlisted = new("", [
        new("record", "Prediction record", "/record"),
    ]);

    static IEnumerable<Section> Every => Main.Append(Owner).Append(Admin).Append(Unlisted).SelectMany(g => g.Sections);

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
