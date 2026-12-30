using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

// A club's matches to come by month with our chance that it wins, or its results
public sealed class MatchesModel(Database db, IConfiguration settings, SiteEnvironment env) : ClubPageModel(db, settings, env)
{
    const int Limit = 20;

    // Shots: the score its chances deserved, our own estimate from the shots. Strength: after the match
    public sealed record Result(string Day, int Gf, int Ga, int Opp, string Name, Shirt Shirt, string Where, string Comp, string? Shots, string Strength, double? Move);

    public string View { get; private set; } = "fixtures";
    public int ResultCount { get; private set; }
    public bool ShowAll { get; private set; }
    public List<(string Month, List<Coming> List)> Months { get; private set; } = [];
    public int NextCount { get; private set; }
    public bool Locked { get; private set; }
    public List<Result> Results { get; private set; } = [];

    protected override async Task<IActionResult?> Load()
    {
        var (matches, paywall) = await C.Fixtures(Db, Visitor.Token);
        var next = ClubData.Upcoming(matches).Select(m => Of(m, paywall)).ToList();
        var rows = C.Rows;
        // fixtures unless results are asked for, or there are only results
        View = Request.Query["view"] == "results" || (next.Count == 0 && rows.Count > 0) ? "results" : "fixtures";
        ShowAll = Request.Query["all"] == "1";
        NextCount = next.Count;
        ResultCount = rows.Count;
        Locked = next.Any(x => x.Locked);
        var tz = Visitor.Zone.Tz;
        // (the visitor's own months: a late kick-off can be the next day elsewhere)
        Months = next.GroupBy(x => Times.LocalDay(x.Kickoff, tz)[..7]).OrderBy(g => g.Key, StringComparer.Ordinal)
            .Select(g => (DateTime.ParseExact(g.Key + "-01", "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture).ToString("MMMM", System.Globalization.CultureInfo.GetCultureInfo("en-GB")), g.OrderBy(x => x.Kickoff).ToList())).ToList();
        if (View == "results")
            Results = rows.Select((m, i) => (M: m, Move: ClubPage.Move(rows, i, C.Doc?.Start))).Reverse().Take(ShowAll ? int.MaxValue : Limit).Select(x =>
            {
                var m = x.M;
                var name = C.Opponent(m.Opponent);
                return new Result(ClubPage.LongDate(m.Date), m.Gf, m.Ga, m.Opponent, FrontPage.Brief(name), ShirtOf(m.Opponent, name),
                    m.Home == 2 ? "Neutral" : m.Home != 0 ? "Home" : "Away", C.Site.CompLabel(m.League),
                    m.XgEst is not null and not 0 && m.Xgf is { } xf && m.Xga is { } xa ? $"{Js.ToFixed(xf, 1)}–{Js.ToFixed(xa, 1)}" : null,
                    Score.Text(m.Rank), x.Move is { } mv ? Score.Step(m.Rank, mv) : null);
            }).ToList();
        return null;
    }
}
