using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.League;

// The competition's clubs by strength now, where that and the table disagree, and who has moved
public sealed class ClubsModel(Database db, IConfiguration settings, SiteEnvironment env) : LeaguePage(db, settings, env)
{
    // Place: its place in the table; Move: strength over the last six matches, as shown
    public sealed record Club(int Rank, int Team, string Name, Shirt Shirt, int? Place, double Now, double? Move, int Width);
    const int Few = 3, Enough = 5;   // names a card; matches before the table says much

    public Leagues.Sort Sort { get; private set; } = new("current", -1);
    public bool Sorted { get; private set; }
    public List<Club> Clubs { get; private set; } = [];
    public List<Leagues.RatingRow> Rows { get; private set; } = [];
    public List<Club> Better { get; private set; } = [];
    public List<Club> Worse { get; private set; } = [];
    public List<Club> Up { get; private set; } = [];
    public List<Club> Down { get; private set; } = [];

    protected override Task<IActionResult?> Load()
    {
        var one = L.Table.Select(r => r.Group).Distinct().Count() == 1;
        var place = L.Table.GroupBy(r => r.Team).ToDictionary(g => g.Key, g => g.Last().Rank);
        var asked = Request.Query["sort"].FirstOrDefault();
        Sorted = asked is not null || Request.Query.ContainsKey("rev");
        Sort = Leagues.PickSort(Leagues.StrengthCols, "current", asked, Request.Query.ContainsKey("rev"));
        var rows = Leagues.RatingRows(Brief)(Leagues.LeagueRanked(L.All, L.Id, L.Table, L.Fixtures),
            one ? r => place.TryGetValue(r.Team, out var p) ? p : null : null, null);
        Rows = Leagues.SortRows(rows, Sort, Leagues.StrengthCols);
        if (rows.Count == 0) return Task.FromResult<IActionResult?>(null);
        // the bars start a little below the weakest club, so the gaps between them show
        double high = rows.Max(r => r.Current), low = rows.Min(r => r.Current), from = low - Math.Max(high - low, 25) * .15;
        Clubs = rows.Select(r => new Club(r.I, r.Team, r.Name, ShirtOf(r.Team), r.Pos, r.Current, r.Form is { } f ? Score.Step(r.Current, f) : null,
            Js.RoundInt(100 * (r.Current - from) / Math.Max(high - from, 1)))).ToList();
        if (one && L.Table.Count >= 8 && L.Table.Max(r => r.Played) >= Enough)
        {
            Better = Clubs.Where(c => c.Place > c.Rank).OrderByDescending(c => c.Place - c.Rank).Take(Few).ToList();
            Worse = Clubs.Where(c => c.Place < c.Rank).OrderByDescending(c => c.Rank - c.Place).Take(Few).ToList();
        }
        Up = Clubs.Where(c => c.Move > 0).OrderByDescending(c => c.Move).Take(Few).ToList();
        Down = Clubs.Where(c => c.Move < 0).OrderBy(c => c.Move).Take(Few).ToList();
        return Task.FromResult<IActionResult?>(null);
    }
}
