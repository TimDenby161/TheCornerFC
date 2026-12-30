using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.NationTabs;

// The best eleven with everyone else for each place, the stars, the last five, and every player we rate
public sealed class IndexModel(Database db, IConfiguration settings, SiteEnvironment env) : NationPageModel(db, settings, env)
{
    const int Few = 10, More = 100;
    static readonly Dictionary<string, string> Parts = new()
    {
        ["GK"] = "Keeper", ["CB"] = "Defence", ["LB"] = "Defence", ["RB"] = "Defence", ["LWB"] = "Defence", ["RWB"] = "Defence", ["DM"] = "Midfield", ["CM"] = "Midfield",
        ["LM"] = "Midfield", ["RM"] = "Midfield", ["AM"] = "Midfield", ["LW"] = "Wing", ["RW"] = "Wing", ["ST"] = "Striker",
    };

    public Nation.Overview? Shape { get; private set; }
    public List<List<(string Role, Nation.BoxPlayer Man)>> Best { get; private set; } = [];
    public int Placed => Best.Sum(l => l.Count);
    // the place open to start: the striker's, or else the first there is
    public string? Open { get; private set; }
    public List<Player> Stars { get; private set; } = [];
    public List<Player> Rows { get; private set; } = [];
    // what the button under the list asks for, and what it says
    public (string Query, string Label)? Next { get; private set; }

    public static string Part(Player p) => Parts.GetValueOrDefault(p.Position ?? "", "");

    protected override Task<IActionResult?> Load()
    {
        var list = N.List;
        if (list.Count > 0)
        {
            Shape = Nation.OverviewPitch(list, N.Team);
            Best = Nation.Best(Shape);
            Open = Shape.Boxes.FirstOrDefault(b => b.Label == "ST" && b.Players.Count > 0)?.Label ?? Shape.Boxes.FirstOrDefault(b => b.Players.Count > 0)?.Label;
        }
        // (a visitor's stars are the ones whose Ability everyone may see)
        Stars = list.Where(p => p.Rank is not null).Take(5).ToList();
        var show = Request.Query["all"] == "1" ? list.Count : Request.Query["more"] == "1" ? More : Few;
        Rows = list.Take(show).ToList();
        if (list.Count > Rows.Count) Next = show == Few && list.Count > More ? ("?more=1", "Show more") : ("?all=1", $"Show all {Js.Num(list.Count)}");
        return Task.FromResult<IActionResult?>(null);
    }
}
