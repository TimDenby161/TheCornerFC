using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.League;

// One round at a time, opening on the round with the next fixture
public sealed class MatchesModel(Database db, TimeProvider clock, IConfiguration settings, SiteEnvironment env) : LeaguePage(db, settings, env)
{
    public sealed record Side(int Id, string Name, Shirt Shirt);
    // Chances: ours of a home win, a draw and an away win; Pick: the likeliest of the three
    public sealed record Row(int Id, DateTimeOffset Kickoff, bool Live, string? Off, Side Home, Side Away, string? Score, string? Pens, int[]? Chances, int Pick, bool Page);
    // a match has a page of its own while the site keeps it: the days the export writes to
    // site.matches (publish/site_matches.py), less a day at each end for the time of the export
    const int Before = 20, After = 59;

    public bool Any { get; private set; }
    public string Round { get; private set; } = "";
    public List<(string Key, string Label)> Rounds { get; private set; } = [];
    public string? Prev { get; private set; }
    public string? Next { get; private set; }
    public List<(string Name, List<Row> Matches)> Days { get; private set; } = [];

    protected override Task<IActionResult?> Load()
    {
        var (rounds, open) = Leagues.Rounds(L.Fixtures);
        Any = rounds.Count > 0;
        if (!Any) return Task.FromResult<IActionResult?>(null);
        var asked = Request.Query["round"].FirstOrDefault();
        Round = asked is not null && rounds.Contains(asked) ? asked : open!;
        var i = rounds.IndexOf(Round);
        Rounds = rounds.Select(r => (r, Leagues.RoundLabel(r))).ToList();
        Prev = i > 0 ? rounds[i - 1] : null;
        Next = i < rounds.Count - 1 ? rounds[i + 1] : null;
        var tz = Visitor.Zone.Tz;
        var now = clock.GetUtcNow();
        string today = Times.LocalDay(now, tz), tomorrow = Times.LocalDay(now.AddDays(1), tz);
        string Day(string day, IEnumerable<Fixture> fs) => day == tomorrow ? "Tomorrow" : day != today ? Times.DayName(day)
            : fs.All(f => TimeZoneInfo.ConvertTimeBySystemTimeZoneId(DateTimeOffset.Parse(f.Kickoff), tz).Hour >= 17) ? "Tonight" : "Today";
        Days = L.Fixtures.Where(f => (f.Round ?? "") == Round)
            .GroupBy(f => Times.LocalDay(DateTimeOffset.Parse(f.Kickoff), tz))
            .Select(g => (Day(g.Key, g), g.Select(f =>
            {
                var done = f.Hg is not null && (Leagues.Finished.Contains(f.Status) || Leagues.Live.Contains(f.Status));
                var chances = f.PHome is { } ph && f.PDraw is { } pd ? Cards.ShownProbs(ph, pd) : null;
                var home = new Side(f.Home, Brief(f.Home), ShirtOf(f.Home));
                return new Row(f.Id, DateTimeOffset.Parse(f.Kickoff), Leagues.Live.Contains(f.Status), Leagues.OffText(f.Status),
                    home, new(f.Away, Brief(f.Away), Shirts.Apart(home.Shirt, ShirtOf(f.Away))),
                    done ? $"{f.Hg}–{f.Ag}" : null, done && f.PenH is not null ? $"{f.PenH}–{f.PenA} on penalties" : null,
                    chances, chances is null ? 0 : Array.IndexOf(chances, chances.Max()),
                    DateTimeOffset.Parse(f.Kickoff) is var at && at > now.AddDays(-Before) && at < now.AddDays(After));
            }).ToList())).ToList();
        return Task.FromResult<IActionResult?>(null);
    }

    // this tab on another round (the round it opens on is left out of the address)
    public string Address(string? round) => round is null ? Request.Path.Value! : "?" + Markup.Query([new("round", round)]);
}
