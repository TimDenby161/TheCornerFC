using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.NationTabs;

// Everyone who has played under the current coach: who scores, who makes them, who plays, and a
// table of the rest (minutes, cards, last match) that sorts
public sealed class PlayersModel(Database db, IConfiguration settings, SiteEnvironment env, TimeProvider clock) : NationPageModel(db, settings, env)
{
    public const int Few = 11;
    // Key: its button's; Word: what is counted
    public sealed record Board(string Key, string Label, string Word, List<(Nation.NatPlayer P, int N)> Men);

    public List<Board> Boards { get; private set; } = [];
    public string Sort { get; private set; } = "minutes";
    public bool Sorted { get; private set; }
    public bool AnyNoMins { get; private set; }
    public List<Nation.NatPlayer> Rows { get; private set; } = [];

    string year = "";
    public string Day(string d) => d[..4] == year ? ClubPage.ShortDate(d) : ClubPage.LongDate(d);

    protected override Task<IActionResult?> Load()
    {
        if (N.Team is not { } team || N.Spell is not { } spell) return Task.FromResult<IActionResult?>(null);
        year = clock.GetUtcNow().Year.ToString(System.Globalization.CultureInfo.InvariantCulture);
        var asked = Request.Query["sort"].ToString();
        Sorted = Nation.PlayerSorts.Contains(asked);
        Sort = Sorted ? asked : "minutes";
        List<Nation.NatPlayer> By(string sort) => Nation.Players(team, spell, id => N.Known.GetValueOrDefault(id)?.Position, sort);
        Rows = By(Sort);
        AnyNoMins = Rows.Any(p => p.NoMins > 0);
        Boards = new Board[]
        {
            new("g", "Goals", "goal", By("goals").Select(p => (p, p.Goals)).ToList()),
            new("a", "Assists", "assist", By("assists").Select(p => (p, p.Assists)).ToList()),
            new("m", "Matches", "match", By("apps").Select(p => (p, p.Apps)).ToList()),
        }.Select(b => b with { Men = b.Men.Where(x => x.N > 0).ToList() }).Where(b => b.Men.Count > 0).ToList();
        return Task.FromResult<IActionResult?>(null);
    }
}
