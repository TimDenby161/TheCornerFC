using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.PlayerTabs;

// One season, all his clubs added up (league matches: appearances, minutes, goals, assists and
// cards only, the feed's other counts aren't published), then lines over every season
public sealed class StatsModel(Database db, IConfiguration settings, SiteEnvironment env) : PlayerPageModel(db, settings, env)
{
    public List<PlayerView.Year> Years { get; private set; } = [];
    public PlayerView.Year Shown { get; private set; } = null!;
    // league goals (and assists) for every 90 minutes, and the season's own figure, over the seasons
    public List<(string, double)> Every { get; private set; } = [];
    public List<(string, double)> Each { get; private set; } = [];
    public List<string> Penalties { get; private set; } = [];

    protected override Task<IActionResult?> Load()
    {
        Years = PlayerView.Years(Lines);
        if (Years.Count == 0) return Task.FromResult<IActionResult?>(null);
        var asked = int.TryParse(Request.Query["s"], out var a) ? a : 0;
        Shown = Years.FirstOrDefault(y => y.Y == asked) ?? Years[0];
        if (Kind != PlayerView.Kind.Defence) Every = PlayerView.Line(Years, Year, y => PlayerView.Every(y, Kind));
        Each = PlayerView.Line(Years, Year, y => PlayerView.Big(y.Sum, Kind).N);
        Penalties = PlayerPage.Penalties(Doc?.Penalties, Year);
        return Task.FromResult<IActionResult?>(null);
    }

    // this tab at a season; the latest is the plain address
    public string Address(int year) => year == Years[0].Y ? Request.Path.Value! : $"?s={year}";
}
