using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.PlayerTabs;

// His league record since our first season of it, his Ability over the seasons and a row for each
// with the shirt he wore. How strong his clubs were, and where he played, is in the working.
public sealed class CareerModel(Database db, IConfiguration settings, SiteEnvironment env) : PlayerPageModel(db, settings, env)
{
    public sealed record SpellView(int Team, string Name, double? ClubRank, int Minutes);
    public sealed record Row(int Y, string Label, int? Age, int? Ability, bool Est, PlayerView.Year? Played);
    public sealed record Working(string Label, string Where, List<SpellView> Spells);

    public PlayerPage.SeasonSum? Total { get; private set; }
    public int Since { get; private set; }
    public List<Row> Rows { get; private set; } = [];
    public List<(string, double)> Points { get; private set; } = [];
    public List<Working> Full { get; private set; } = [];

    protected override Task<IActionResult?> Load()
    {
        var years = PlayerView.Years(Lines);
        Total = PlayerPage.Sum(Lines);
        if (years.Count > 0) Since = years[^1].Y;
        var rated = Site.PlayerSeasons!;
        var by = P.Locked ? null : P.Seasons;
        // the seasons we rate, and any earlier one is only in the total
        Rows = rated.Select((y, k) =>
        {
            int? ability = by is not null && k < by.Length && by[k] is { } v ? Js.RoundInt(v) : null;
            return new Row(y, ClubPage.SeasonShort(y), P.Age is { } a ? a - (rated[0] - y) : null, ability, P.Estimated?.Contains(k) == true, years.FirstOrDefault(x => x.Y == y));
        }).Where(r => r.Played is not null || r.Ability is not null).ToList();
        Points = Enumerable.Reverse(Rows).Where(r => r.Ability is not null).Select(r => (r.Y == Year ? "Now" : r.Label, (double)r.Ability!.Value)).ToList();
        List<SpellView> Spells(string key) => PlayerFiles.Spells(Doc, key).Select(x => new SpellView(x.Team, ClubBrief(x.Team), x.ClubRank, x.Minutes ?? 0)).ToList();
        if (by is null) return Task.FromResult<IActionResult?>(null);
        foreach (var r in Rows.Where(r => r.Ability is not null))
        {
            var pos = Doc?.Positions?.GetValueOrDefault(r.Y.ToString()) is { } rows ? PlayerFiles.Roles(rows) : null;
            var where = pos is null ? "" : string.Join(", ", PlayerPage.PositionShares(pos).Select(s => $"{s.Label} {s.Pct}%"));
            if (PlayerPage.SeasonGroup(pos) is { } g) where = $"{(where == "" ? "R" : where + ", r")}ated as a {Names.GroupSingle[g]}".Replace("as a a", "as an a");
            if (Spells(r.Y.ToString()) is { Count: > 0 } sp) Full.Add(new(r.Label, where, sp));
        }
        if (Spells("now") is { Count: > 0 } last) Full.Insert(0, new("Now", "His last 20 matches, which his Ability today is built on", last));
        return Task.FromResult<IActionResult?>(null);
    }
}
