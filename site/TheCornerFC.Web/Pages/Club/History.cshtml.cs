using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

// Season by season from the club's matches since 2020
public sealed class HistoryModel(Database db, IConfiguration settings, SiteEnvironment env) : ClubPageModel(db, settings, env)
{
    // LeagueName: said where the club has played in more than one
    public sealed record Row(ClubPage.Season S, string? LeagueName, double? Change);
    public List<Row> Seasons { get; private set; } = [];

    protected override Task<IActionResult?> Load()
    {
        var site = C.Site;
        var seasons = ClubPage.History(C.Rows, C.Doc?.Start, lg => site.Comp(lg)?.Type == "Cup");
        var several = seasons.Select(s => s.League).Distinct().Count() > 1;
        Seasons = seasons.Select(s => new Row(s, several ? s.League is { } l ? site.LeagueShort(l) is { Length: > 0 } n ? n : site.CompLabel(l) : "Cups only" : null,
            s.Start is { } st ? Score.Change(st, s.End) : null)).ToList();
        return Task.FromResult<IActionResult?>(null);
    }
}
