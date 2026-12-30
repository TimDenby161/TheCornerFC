using System.Collections.Concurrent;
using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.League;

// The projected table. The whole of it (the rest of the season played out from the model's
// predictions) is for subscribers; anyone else gets the headline the database sends: where the
// model expects each club to finish, and on how many points. The Svelte site plays the season out
// in the browser (its Worker has 10 ms of CPU a request); this server does it, once per
// competition and data, and keeps the answer.
public sealed class ProjectedModel(Database db, TimeProvider clock, IConfiguration settings, SiteEnvironment env) : LeaguePage(db, settings, env)
{
    // a club where we expect it at the end, on Points; Now: its points today; Moved: places up from today
    public sealed record Placed(int Place, int Team, string Name, Shirt Shirt, int Points, int Now, int Moved);
    // the clubs whose places bring the same thing
    public sealed record Part(string Title, List<Placed> Clubs);
    public sealed record ZoneCol(string Text, string Cls, List<int> Places);
    public sealed record Group(string Name, List<string> Zones, List<ZoneCol> Cols, List<Projection.Projected> Played);

    public bool Headline { get; private set; }
    public bool Several { get; private set; }
    public List<(string Name, List<Part> Parts)> Tables { get; private set; } = [];
    public List<Group> Groups { get; private set; } = [];
    public int Left { get; private set; }

    int top = 1;
    public int Width(int points) => Math.Clamp(Js.RoundInt(100.0 * points / top), 0, 100);

    static readonly ConcurrentDictionary<string, (DateTimeOffset At, List<Projection.Projected>[] Played)> Kept = new();

    protected override Task<IActionResult?> Load()
    {
        var groups = L.Table.Select(r => r.Group).Distinct().ToList();
        Several = groups.Count > 1;
        // the zone a place carries today, by group
        string ZoneAt(string? g, int place) => Leagues.ZoneOf(L.Zones, L.Table.FirstOrDefault(r => r.Group == g && r.Rank == place)?.Description);
        if (L.Lg?.Cut == true)
        {
            Headline = true;
            var list = LeagueFiles.Headline(L.Lg);
            Draw(groups, ZoneAt, g => list.Where(x => x.Group == g).OrderBy(x => x.Place).Select(x => (x.Team, x.Points)).ToList());
            return Task.FromResult<IActionResult?>(null);
        }
        var upcoming = Projection.Projectable(L.Fixtures);
        Left = upcoming.Count;
        if (Left == 0) return Task.FromResult<IActionResult?>(null);
        // played out once for this competition and these fixtures, then kept for ten minutes
        var key = $"{L.Id}:{L.Lg?.Season}:{string.Join(',', upcoming.Select(f => $"{f.Id}/{f.PHome}/{f.HomeXg}/{f.AwayXg}"))}:{string.Join(',', L.Table.Select(r => $"{r.Team}/{r.Points}/{r.Gd}"))}";
        var now = clock.GetUtcNow();
        if (!Kept.TryGetValue(key, out var have) || now - have.At > TimeSpan.FromMinutes(10))
        {
            have = (now, groups.Select(g => Projection.Group(L.Table.Where(r => r.Group == g).ToList(), upcoming)).ToArray());
            Kept[key] = have;
            foreach (var (k, v) in Kept) if (now - v.At > TimeSpan.FromMinutes(10)) Kept.TryRemove(k, out _);
        }
        Groups = groups.Select((g, k) =>
        {
            var rows = L.Table.Where(r => r.Group == g).ToList();
            // a zone's chance is the chance of finishing in any of the places carrying its note today
            var cols = L.Zones.Where(z => rows.Any(r => r.Description == z.Text))
                .Select(z => new ZoneCol(z.Text, z.Cls, rows.Where(r => r.Description == z.Text).Select(r => r.Rank - 1).ToList())).ToList();
            return new Group(g ?? "", rows.Select(r => ZoneAt(g, r.Rank)).ToList(), cols, have.Played[k]);
        }).ToList();
        Draw(groups, ZoneAt, g => have.Played[groups.IndexOf(g)].Select(x => (x.Team, Js.RoundInt(x.Pts))).ToList());
        return Task.FromResult<IActionResult?>(null);
    }

    // each table as we expect it, cut where what the places bring changes
    void Draw(List<string?> groups, Func<string?, int, string> zoneAt, Func<string?, List<(int Team, int Points)>> expected)
    {
        foreach (var g in groups)
        {
            var today = L.Table.Where(r => r.Group == g).ToDictionary(r => r.Team);
            var rows = expected(g).Select((x, i) => (Zone: zoneAt(g, i + 1), Club: new Placed(i + 1, x.Team, Brief(x.Team), ShirtOf(x.Team), x.Points,
                today.GetValueOrDefault(x.Team)?.Points ?? 0, Started && today.TryGetValue(x.Team, out var r) ? r.Rank - i - 1 : 0))).ToList();
            if (rows.Count == 0) continue;
            var parts = new List<Part>();
            string? last = null;
            // the places between: "Safe" where the ones below go down
            var down = rows.FindIndex(x => x.Zone.StartsWith("zone-down", StringComparison.Ordinal));
            foreach (var (zone, club) in rows)
            {
                if (zone != last) parts.Add(new(zone != "" ? L.Zones.First(z => z.Cls == zone).Text : rows.All(x => x.Zone == "") ? "" : club.Place <= down ? "Safe" : "The rest", []));
                last = zone;
                parts[^1].Clubs.Add(club);
            }
            if (Several) parts[0] = parts[0] with { Title = parts[0].Title == "" ? g ?? "" : $"{g}: {parts[0].Title}" };
            Tables.Add((g ?? "", parts));
        }
        top = Math.Max(1, (int)(Tables.SelectMany(t => t.Parts).SelectMany(p => p.Clubs).Select(c => c.Points).DefaultIfEmpty(1).Max() * 1.1));
    }
}
