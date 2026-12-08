using System.Globalization;
using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The Predicted line-ups page (/predicted-lineups, T-134): the Premier League round's matches with
// the eleven the model expects each club to start. The elevens are the subscribers' (site_lineups,
// asked with the subscriber's own sign-in); everyone else sees the round, the model's record at
// naming Premier League starters, and an example from a match already played, which is free.
public static class PredictedLineups
{
    public const string Path = "/predicted-lineups";
    // the record shown: the live line-ups of the Premier League over this many days
    public const int RecordDays = 30;

    // What site_lineups answers for a match: the predicted elevens by club, or locked
    public sealed record Answer(bool? Locked, Dictionary<string, JsonElement[][]>? Xi);

    public sealed record Side(int Team, string Name, List<Lineups.XiRow>? Xi);
    public sealed record MatchXi(int Id, string Kickoff, Side Home, Side Away, bool Started);
    public sealed record RecordLine(int LineUps, string Average, int NineOrMore);

    // The model's record at naming Premier League starters, from the live record (saved before
    // kick-off): every line-up of the last RecordDays days, none picked out. Nothing: none yet.
    public static RecordLine? Record(LiveDoc? d, DateTimeOffset now)
    {
        if (d is null || d.Available == false) return null;
        var since = now - TimeSpan.FromDays(RecordDays);
        var rows = LineupRecord.LiveRows(d).Where(r => r.League == BeatTheModel.League && r.Time >= since && r.Time <= now).ToList();
        if (rows.Count == 0) return null;
        return new(rows.Count, Js.ToFixed((double)rows.Sum(r => r.Correct) / rows.Count, 1), rows.Count(r => r.Correct >= 9));
    }

    // One club's predicted eleven from the answer, in team-sheet order; null where there is none or
    // it is locked
    public static List<Lineups.XiRow>? XiOf(Answer? a, int team) =>
        a is { Locked: not true, Xi: { } xi } && xi.TryGetValue(team.ToString(CultureInfo.InvariantCulture), out var rows) && rows.Length > 0
            ? rows.Select(Lineups.ReadRow).ToList() : null;

    // The round's matches, each with its elevens where the answers have them (answers: by match id)
    public static List<MatchXi> Round(List<Match> matches, SiteDoc site, IReadOnlyDictionary<int, Answer?> answers, DateTimeOffset now) =>
        matches.Select(m =>
        {
            var a = answers.GetValueOrDefault(m.Id);
            var started = DateTimeOffset.TryParse(m.Kickoff, CultureInfo.InvariantCulture, DateTimeStyles.None, out var k) && k <= now;
            return new MatchXi(m.Id, m.Kickoff, new(m.Home, site.TeamName(m.Home), XiOf(a, m.Home)), new(m.Away, site.TeamName(m.Away), XiOf(a, m.Away)), started);
        }).ToList();
}
