using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

// The eleven we expect in the next match, and how we did last time. Predicted line-ups are for
// subscribers: anyone else is shown the shirts with no names.
public sealed class XiModel(Database db, TimeProvider clock, IConfiguration settings, SiteEnvironment env) : ClubPageModel(db, settings, env)
{
    public sealed record Last(int Fixture, string Name, Shirt Shirt, bool Home, string? Score, int Correct);

    public bool Locked { get; private set; }
    // attack at the top; StartPct: his chance of starting there
    public List<List<Lineups.XiRow>> Lines { get; private set; } = [];
    public bool ModelPicked { get; private set; }
    public Depth.Strength? Squad { get; private set; }
    public Coming? Next { get; private set; }
    public Last? Before { get; private set; }
    // "8.9 of 11" on average in the Premier League, while it is worth saying
    public string? Right { get; private set; }

    protected override async Task<IActionResult?> Load()
    {
        var now = clock.GetUtcNow();
        var squadTask = C.SquadFor(Db, Visitor.Token);
        var recordTask = Home.LineupDoc(Db);
        await Task.WhenAll(squadTask, recordTask);
        var squad = squadTask.Result;
        Locked = squad.Paywall;
        if (squad.Next is { } m) Next = Of(m, squad.Paywall);
        if (recordTask.Result is { } d && d.Available != false)
        {
            if (LineupRecord.LiveRows(d).Where(r => r.Team == C.Id && r.Time <= now).MaxBy(r => r.Time) is { } r)
            {
                var name = C.Opponent(r.Opponent);
                var played = C.Rows.LastOrDefault(x => x.Opponent == r.Opponent && x.Date == r.Kickoff[..10]);
                Before = new(r.Fixture, FrontPage.Brief(name), ShirtOf(r.Opponent, name), r.Home != 0, played is null ? null : $"{played.Gf}–{played.Ga}", r.Correct);
            }
            if (C.Rank?.League == BeatTheModel.League && PredictedLineups.Record(d, now) is { } record
                && double.Parse(record.Average, System.Globalization.CultureInfo.InvariantCulture) >= FrontPage.Worth) Right = record.Average;
        }
        if (Locked || squad.Depth is null && squad.Next is null) return null;
        // the model's XI for the next match, as its line-up panel shows and its after-match marks
        // score (owner, 2026-11-25); the squad's start chances only where the model has none stored
        var picked = squad.Next is { } next && !ClubData.Live.Contains(next.Status) ? await MatchEndpoints.ModelXi(Db, C.Site, Visitor.Token, next.Id, C.Id) : null;
        ModelPicked = picked is not null;
        var chance = squad.Depth?.StartChance.GroupBy(x => int.Parse(x.Key.Split(':')[1])).ToDictionary(g => g.Key, g => Math.Min(100, g.Sum(x => x.Value))) ?? [];
        var xi = picked?.Select(p => new Lineups.XiRow(p.Id, ClubPage.ShortName(p.Name), p.Label, p.Rank, StartPct: chance.TryGetValue(p.Id, out var v) && v >= 1 ? v : null))
            ?? Depth.PredictedXi(squad.Depth)?.Select(p => new Lineups.XiRow(p.P.Id, ClubPage.ShortName(p.P.Name), p.Box.Label, p.Rank, StartPct: p.Chance));
        if (xi is not null) Lines = ClubView.AttackFirst(xi);
        Squad = Depth.SquadStrength(squad.Depth);
        return null;
    }
}
