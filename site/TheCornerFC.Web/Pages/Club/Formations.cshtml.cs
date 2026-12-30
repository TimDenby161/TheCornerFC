using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

// The shapes used since the manager took over and this season (league line-ups only: cup matches
// outside the player-data leagues have no formation)
public sealed class FormationsModel(Database db, IConfiguration settings, SiteEnvironment env) : ClubPageModel(db, settings, env)
{
    public sealed record Manager(string Name, string? Since, int Matches, int Won);

    public bool Any => Shapes.Count > 0;
    public Manager? Boss { get; private set; }
    public string Title { get; private set; } = "";
    public List<ClubPage.FormationUse> Shapes { get; private set; } = [];
    public List<ClubPage.FormationUse> Season { get; private set; } = [];
    // the shape shown first: the one used most this season
    public string? First { get; private set; }
    public int Missing { get; private set; }
    // how far it leans from defence to attack, in points of strength
    public double? Lean { get; private set; }

    protected override Task<IActionResult?> Load()
    {
        var rows = C.Rows;
        if (rows.Any(m => m.Formation is not null))
        {
            var coach = C.Doc?.Coach is { Name.Length: > 0 } c ? c : null;
            var seasons = ClubPage.SeasonsOf(rows);
            var season = seasons.Of(rows[^1]);
            var now = rows.Where(m => seasons.Of(m) == season).ToList();
            var since = coach?.Since is { } s ? rows.Where(m => string.CompareOrdinal(m.Date, s) >= 0).ToList() : [];
            List<ClubPage.FormationUse> Used(List<ClubMatch> list) => ClubPage.Formations(list.Where(m => m.Formation is not null).ToList());
            var under = since.Any(m => m.Formation is not null);
            var all = under ? since : now;
            Shapes = Used(all);
            Missing = all.Count(m => m.Formation is null);
            // (he took over before this season's first match and since the last one: the same list twice)
            Season = under && since.Count != now.Count ? Used(now) : [];
            First = (Season.FirstOrDefault(f => Shapes.Any(x => x.Formation == f.Formation)) ?? Shapes.FirstOrDefault())?.Formation;
            Title = under ? $"{ClubPage.ShortName(coach!.Name!)}’s shapes since {coach.Since![..4]}" : $"Shapes this season";
            if (coach is not null) Boss = new(coach.Name!, coach.Since is { } from ? ClubPage.LongDate(from) : null, since.Count, ClubView.Won(since.Count(m => m.Gf > m.Ga), since.Count));
        }
        if (C.Rank is { Attack: { } a, Defence: { } d }) Lean = Score.Move((a - d) / 2);
        return Task.FromResult<IActionResult?>(null);
    }
}
