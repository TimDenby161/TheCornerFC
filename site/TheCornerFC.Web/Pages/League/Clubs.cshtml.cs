using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.League;

// The competition's clubs by Current Strength to start (# stays the Baseline rank), with their table position
public sealed class ClubsModel(Database db) : LeaguePage(db)
{
    public Leagues.Sort Sort { get; private set; } = new("current", -1);
    public List<Leagues.RatingRow> Rows { get; private set; } = [];
    public KitsDoc Kits { get; private set; } = new(null);

    protected override async Task<IActionResult?> Load()
    {
        Kits = await db.KeptDocOrNull<KitsDoc>("kits") ?? new(null);     // (none before the first export that writes it)
        var pos = L.Table.GroupBy(r => r.Team).ToDictionary(g => g.Key, g => g.Last().Rank);
        Sort = Leagues.PickSort(Leagues.StrengthCols, "current", Request.Query["sort"].FirstOrDefault(), Request.Query.ContainsKey("rev"));
        var rows = Leagues.RatingRows(L.All, L.Club)(Leagues.LeagueRanked(L.All, L.Id, L.Table, L.Fixtures),
            L.Table.Count > 0 ? r => pos.TryGetValue(r.Team, out var p) ? p : null : null, null);
        Rows = Leagues.SortRows(rows, Sort, Leagues.StrengthCols);
        return null;
    }
}
