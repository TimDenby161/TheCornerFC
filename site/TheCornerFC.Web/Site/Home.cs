using System.Text.Json;
using System.Text.Json.Serialization;
using TheCornerFC.Web.Data;
using Match = TheCornerFC.Web.Data.Match;

namespace TheCornerFC.Web.Site;

// The Line-up record's live rows (the "lineups" row) and the reconstructed history's
// (site_lineup_history), as far as Home reads them (web/src/lib/lineupRecord.ts)
public sealed record LiveDoc(string[] Fields, JsonElement[][] Rows, bool? Available = null, List<LiveDoc.Version>? Versions = null,
    Dictionary<string, string>? Teams = null, Dictionary<string, string>? Players = null,
    [property: JsonPropertyName("excluded_no_official_xi")] int? ExcludedNoOfficialXi = null)
{
    public sealed record Version(string? Name, string? Registered);
}
public sealed record HistoryDoc(JsonElement[][]? Rows);
public sealed record LineupsAnswer(Dictionary<string, JsonElement[][]>? Actual, Dictionary<string, JsonElement[][]>? Prematch);

// Samples of the real thing, as a visitor who isn't signed in sees it, for the pages that show one
// (Home's own sums are FrontPage.cs); one that can't be had is left out (null).
public static class Home
{
    const int Top = 7; // rows in a sample list
    static async Task<T?> Quiet<T>(Task<T> t) where T : class
    {
        try { return await t; }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { return null; }
    }
    public static Task<LiveDoc?> LineupDoc(Database db) => Quiet(db.KeptDoc<LiveDoc>("lineups", TimeSpan.FromMinutes(5)));
    static List<Club> Strongest(List<Club> all) => all.OrderByDescending(x => x.Current).ToList();

    public static string PctText(double x, int d = 1) => $"{Js.ToFixed(100 * x, d)}%";

    // The first of the Players list, as it opens
    public sealed record PlayerRow(int Id, string Name, int? Team, string? TeamName, string League, string? Nat, string? Flag, string Pos, double Rank);
    static readonly Dictionary<string, string> PosLabel = new() { ["G"] = "GK", ["D"] = "DEF", ["M"] = "MID", ["F"] = "FWD" };
    public static async Task<List<PlayerRow>?> Players(Database db, SiteDoc site)
    {
        var d = await Quiet(db.KeptAsk<PlayersAnswer>("site_players", new { p_limit = Top }));
        var rows = d is null ? [] : ClubData.Players(site, d.Rows ?? []).Where(p => p.Seasons is { Length: > 0 } s && s[0] is not null).ToList();
        return rows.Count == 0 ? null : rows.Select(p => new PlayerRow(p.Id, p.Name, p.Team, p.Team is { } t and not 0 ? site.TeamName(t) : null,
            p.League is { } lg ? site.LeagueShort(lg) : "", p.Nationality, p.Nationality is { Length: > 0 } n ? Names.FlagCodes.GetValueOrDefault(n) : null,
            p.Position is { Length: > 0 } pos ? PosLabel.GetValueOrDefault(pos) ?? pos : "", p.Seasons![0]!.Value)).ToList();
    }

    // a club's matches as a visitor who isn't signed in sees them, oldest first
    static async Task<List<Match>?> Fixtures(Database db, SiteDoc site, int team)
    {
        var answer = await Quiet(db.KeptAsk<MatchesAnswer>("site_matches", new { p_team = team }));
        return answer is null ? null : ClubData.MatchRows(site, answer);
    }

    // The example line-up: the XI that started, on a pitch, marked against the one the model
    // predicted for it. Always a club in the world's top ten, so a name a visitor knows: its latest
    // match where the model named nine or ten of the eleven, not all of them, so the slide shows a
    // miss marked too. From the Line-up record where it has one (the last three weeks); where it
    // doesn't, as while the record is new, from the reconstructed history's last 30 days, and the
    // slide says so. No top-ten club with a nine or a ten there: the latest of theirs with all
    // eleven, then their latest of any. None at all: left out.
    const int XiClubs = 10, XiRight = 9, XiDays = 30;
    static bool Fair(int right) => right >= XiRight && right < 11;
    public sealed record XiSlide(string What, int Hits, int Of, string Cls, bool Bare, List<Lineups.Spot> Spots, string Note,
        int? Team = null, string? TeamName = null, List<Lineups.Starter>? Xi = null);
    public static async Task<XiSlide?> Xi(Database db, SiteDoc site, List<Club> all, string tz, DateTimeOffset now)
    {
        var top = Strongest(all).Take(XiClubs).ToList();
        var known = top.Select(x => x.Team).ToHashSet();
        Task<LineupsAnswer?> LineupsOf(int fixture) => Quiet(db.KeptAsk<LineupsAnswer?>("site_lineups", new { p_fixture = fixture }, TimeSpan.FromMinutes(5)));
        static List<Lineups.Starter> Cells(JsonElement[][] started) => started.Select(Lineups.ReadRow)
            .Select(r => new Lineups.Starter(r.Pid, r.Name, r.Role is { Length: > 0 } role ? role : "CM", r.Rank)).ToList();
        XiSlide Draw(int team, int opponent, bool home, string kickoff, List<Lineups.Starter> xi, string note)
        {
            var hits = xi.Count(c => c.Predicted == true);
            return new($"{site.TeamName(team)} {(home ? "v" : "at")} {site.TeamName(opponent)} · {Matchday.DayName(Matchday.LocalDay(DateTimeOffset.Parse(kickoff), tz))}",
                hits, xi.Count, hits >= 9 ? "good" : hits >= 7 ? "ok" : "poor", !xi.Any(c => c.Rank is not null), Lineups.Spots(xi), note, team, site.TeamName(team), xi);
        }

        var rec = await Quiet(db.KeptDoc<LiveDoc>("lineups", TimeSpan.FromMinutes(5)));
        var live = (rec?.Rows ?? []).Select(r => new Named(rec!.Fields, r))
            .Select(n => (Fixture: n.I("fixture") ?? 0, Team: n.I("team") ?? 0, Opponent: n.I("opponent") ?? 0, Home: n.I("home") ?? 0,
                Correct: n.I("correct") ?? 0, Kickoff: n.S("kickoff") ?? ""))
            .Where(x => x.Kickoff != "" && known.Contains(x.Team) && Fair(x.Correct) && DateTimeOffset.Parse(x.Kickoff) > now - TimeSpan.FromDays(20))
            .Select((x, i) => (x, i)).OrderByDescending(t => DateTimeOffset.Parse(t.x.Kickoff)).ThenBy(t => t.i).Select(t => t.x).ToList();
        if (live.Count > 0)
        {
            var l = live[0];
            var fx = await LineupsOf(l.Fixture);
            var started = fx?.Actual?.GetValueOrDefault(l.Team.ToString());
            var predicted = fx?.Prematch?.GetValueOrDefault(l.Team.ToString());
            if (started is { Length: > 0 } && predicted is { Length: > 0 })
            {
                var (xi, _) = Lineups.MarkPredicted(Cells(started), predicted.Select(Lineups.ReadRow).ToList());
                // no room here for the model's other pick under each miss
                return Draw(l.Team, l.Opponent, l.Home != 0, l.Kickoff, xi.Select(c => c with { Instead = null }).ToList(), "");
            }
        }
        // the history's rows, newest first: [date, team, opponent, home, competition, right, missed]
        var leagues = top.Select(x => x.League).Distinct().ToArray();
        var hist = await Quiet(db.KeptAsk<HistoryDoc>("site_lineup_history", new { p_days = XiDays, p_limit = 300, p_leagues = leagues }, TimeSpan.FromMinutes(30)));
        var rows = (hist?.Rows ?? []).Where(x => known.Contains(x[1].GetInt32())).ToList();
        var r = rows.FirstOrDefault(x => Fair(x[5].GetInt32())) ?? rows.FirstOrDefault(x => x[5].GetInt32() >= XiRight) ?? rows.FirstOrDefault();
        if (r is null) return null;
        var (day, team, opponent, home) = (r[0].GetString()!, r[1].GetInt32(), r[2].GetInt32(), r[3].GetInt32() != 0);
        var missed = r[6].EnumerateArray().Select(e => e.GetInt32()).ToHashSet();
        var fixtures = await Fixtures(db, site, team);
        var dayAt = DateTimeOffset.Parse(day.Length == 10 ? $"{day}T00:00:00Z" : day);
        var m = fixtures?.FirstOrDefault(x => x.Home == (home ? team : opponent) && x.Away == (home ? opponent : team)
            && (DateTimeOffset.Parse(x.Kickoff) - dayAt).Duration() < TimeSpan.FromDays(2));
        var startedXi = m is null ? null : (await LineupsOf(m.Id))?.Actual?.GetValueOrDefault(team.ToString());
        if (m is null || startedXi is not { Length: > 0 }) return null;
        return Draw(team, opponent, home, m.Kickoff, Cells(startedXi).Select(c => c with { Predicted = !missed.Contains(c.Id) }).ToList(),
            "Reconstructed afterwards from pre-match data.");
    }
}
