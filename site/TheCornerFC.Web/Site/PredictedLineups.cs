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
    // the record shown: the live line-ups of the Premier League over the last week (owner, 2026-12-23), or
    // the last 30 days when the week had under a round's half (an international break)
    public const int RecordDays = 7, QuietDays = 30, EnoughLineUps = 10;

    // What site_lineups answers for a match: the predicted elevens by club, or locked; for a
    // finished match also the elevens that started (Actual) and the ones predicted before the team
    // sheet (Prematch). Ability: the round's free match's 22, for a visitor who doesn't subscribe
    public sealed record Answer(bool? Locked, Dictionary<string, JsonElement[][]>? Xi,
        Dictionary<string, JsonElement[][]>? Actual = null, Dictionary<string, JsonElement[][]>? Prematch = null,
        Dictionary<string, double?>? Ability = null);

    // Started: a finished match's eleven
    // that started, each marked predicted or not with the model's pick beside each miss; Hits: how
    // many it named (null: no prediction to mark against)
    public sealed record Side(int Team, string Name, List<Lineups.XiRow>? Xi, List<Lineups.Starter>? Started = null, int? Hits = null);
    public sealed record MatchXi(int Id, string Kickoff, Side Home, Side Away, bool Started);
    public sealed record RecordLine(int LineUps, string Average, int NineOrMore, int Days);

    // One predicted XI a Premier League round is free for everyone, signed out too (owner,
    // 2026-12-22): the round's biggest match, chosen by the database (site.free_lineup_fixture,
    // migration 20261222_free_lineup_each_round.sql): of the next round's matches not yet kicked
    // off with a predicted XI for both clubs, the one whose two elevens have the highest average
    // player rank added together; ties go to the earlier kick-off. site_free_xi names it, and
    // site_lineups answers it unlocked to anyone.
    public sealed record FreeXi(int? Fixture);

    // The free match of the round shown, or null: none named, or not in this round, or kicked off
    public static int? FreeOf(FreeXi? free, IEnumerable<Match> round, DateTimeOffset now) =>
        free?.Fixture is { } id && round.FirstOrDefault(m => m.Id == id) is { } m
            && !(DateTimeOffset.TryParse(m.Kickoff, out var k) && k <= now) ? id : null;

    // The line under a locked match: the last round's real score, and the trial
    static readonly string[] Carried = ["ref", "src", "utm_source", "utm_medium", "utm_campaign", "utm_content"];
    public static string Unlock(LastRound? last) =>
        (last is { Of: > 0 } l ? $"We got {l.Correct} of {l.Of} starters right last round. " : "")
        + $"Unlock every XI: {Payments.TrialDays} days free";

    // The subscribe link, keeping where the visitor came from (a creator's ?ref=, an ad's src or
    // utm tags) so the trial is credited to it
    public static string SubscribeLink(IEnumerable<KeyValuePair<string, Microsoft.Extensions.Primitives.StringValues>> query)
    {
        var kept = query.Where(q => Carried.Contains(q.Key) && q.Value.ToString() is { Length: > 0 and <= 64 })
            .OrderBy(q => Array.IndexOf(Carried, q.Key))
            .Select(q => $"&{q.Key}={Uri.EscapeDataString(q.Value.ToString())}");
        return "/account?view=subscribe" + string.Concat(kept);
    }

    // The days asked for the round: a week back, so a round begun on the Saturday keeps its
    // Saturday matches once Sunday's have kicked off (Beat the Model's window starts yesterday), and
    // four weeks ahead. Finished rounds in it are passed over (BeatTheModel.PreviewRound)
    public static (string From, string To) Days(DateTimeOffset now)
    {
        var day = new DateTimeOffset(now.UtcDateTime.Date, TimeSpan.Zero);
        return (day.AddDays(-7).ToString("yyyy-MM-ddTHH:mm:ssZ"), day.AddDays(28).ToString("yyyy-MM-ddTHH:mm:ssZ"));
    }

    // The model's record at naming Premier League starters, from the live record (saved before
    // kick-off): every line-up of those days, none picked out. Nothing: none yet.
    public static RecordLine? Record(LiveDoc? d, DateTimeOffset now)
    {
        if (d is null || d.Available == false) return null;
        var days = RecordDays;
        List<LineupRecord.LiveRow> Of(int n) => LineupRecord.LiveRows(d).Where(r => r.League == BeatTheModel.League && r.Time >= now - TimeSpan.FromDays(n) && r.Time <= now).ToList();
        var rows = Of(days);
        if (rows.Count < EnoughLineUps) rows = Of(days = QuietDays);
        if (rows.Count == 0) return null;
        return new(rows.Count, Js.ToFixed((double)rows.Sum(r => r.Correct) / rows.Count, 1), rows.Count(r => r.Correct >= 9), days);
    }

    // The match shown first (owner, 2026-12-23: "the most exciting game"): the round's free match, which the
    // database picks as the two strongest elevens; for a subscriber the same sum over the elevens they have
    public static int? Biggest(IReadOnlyCollection<MatchXi> round, int? free) =>
        free is { } f && round.Any(m => m.Id == f) ? f
            : round.Where(m => !m.Started).DefaultIfEmpty(round.FirstOrDefault())
                .MaxBy(m => m is null ? 0 : Strength(m.Home) + Strength(m.Away))?.Id;
    static double Strength(Side s) => s.Xi is { Count: > 0 } xi ? xi.Average(p => p.Rank ?? 0) : 0;

    // The last Premier League round, scored (owner 2026-12-21: "how many I got right in the last
    // round, the amount and the percentage", with a button for every match): each side's starters
    // the model named before the team sheet, from the live record (the "lineups" doc the page
    // already reads), totalled over the round. A side the record has no row for (no official XI)
    // has Correct null and isn't counted.
    public sealed record LastSide(int Team, string Name, int? Correct);
    public sealed record LastMatch(int Fixture, string Kickoff, LastSide Home, LastSide Away);
    public sealed record LastRound(int? Round, int Correct, int Of, string Percent, List<LastMatch> Matches);

    public static int? RoundOf(string? r) =>
        r is not null && System.Text.RegularExpressions.Regex.Match(r, @"(\d+)\s*$") is { Success: true } m ? int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture) : null;

    // fixtures: the round's matches where the window of matches has them; otherwise the ten
    // Premier League fixtures last scored (a round's worth)
    public static LastRound? Last(LiveDoc? d, SiteDoc site, IReadOnlyCollection<int> fixtures, int? round, DateTimeOffset now)
    {
        if (d is null || d.Available == false) return null;
        var pl = LineupRecord.LiveRows(d).Where(r => r.League == BeatTheModel.League && r.Time <= now).ToList();
        var ids = fixtures.Count > 0 ? fixtures.ToHashSet()
            : pl.OrderByDescending(r => r.Time).Select(r => r.Fixture).Distinct().Take(10).ToHashSet();
        if (fixtures.Count == 0) round = null;
        var rows = pl.Where(r => ids.Contains(r.Fixture)).ToList();
        if (rows.Count == 0) return null;
        var matches = rows.GroupBy(r => r.Fixture).Select(g =>
        {
            var h = g.FirstOrDefault(r => r.Home != 0);
            var a = g.FirstOrDefault(r => r.Home == 0);
            var home = h?.Team ?? a!.Opponent;
            var away = a?.Team ?? h!.Opponent;
            return new LastMatch(g.Key, g.First().Kickoff, new(home, site.TeamName(home), h?.Correct), new(away, site.TeamName(away), a?.Correct));
        }).OrderBy(m => m.Kickoff, StringComparer.Ordinal).ThenBy(m => m.Fixture).ToList();
        var correct = rows.Sum(r => r.Correct);
        var of = 11 * rows.Count;
        return new(round, correct, of, $"{Js.RoundInt(100.0 * correct / of)}%", matches);
    }

    // One club's predicted eleven from the answer, in team-sheet order; null where there is none or
    // it is locked
    public static List<Lineups.XiRow>? XiOf(Answer? a, int team) =>
        a is { Locked: not true, Xi: { } xi } && xi.TryGetValue(team.ToString(CultureInfo.InvariantCulture), out var rows) && rows.Length > 0
            ? rows.Select(Lineups.ReadRow).ToList() : null;

    // A predicted eleven in the rows of its formation, keeper first, each row left to right: the
    // smaller pitch before the browser adds the chances (lines in XiStarts.tsx draws the same rows).
    // The rows: keeper, defence, holding midfield, midfield, attacking midfield and wide forwards,
    // strikers; the holding and central midfielders share a row when there are three or fewer. With a
    // back three the full-backs join the midfield row and the wide midfielders move up a row
    static readonly Dictionary<string, int> LineOf = new()
    {
        ["GK"] = 0, ["CB"] = 1, ["LB"] = 1, ["RB"] = 1, ["LWB"] = 1, ["RWB"] = 1, ["DM"] = 2, ["CM"] = 3, ["LM"] = 3, ["RM"] = 3,
        ["AM"] = 4, ["LW"] = 4, ["RW"] = 4, ["ST"] = 5,
    };
    public static List<List<Lineups.XiRow>> Lines(List<Lineups.XiRow> xi) => Lines(xi, r => r.Role ?? "CM");
    public static List<List<Lineups.Starter>> Lines(List<Lineups.Starter> xi) => Lines(xi, s => s.Label);
    static List<List<T>> Lines<T>(List<T> xi, Func<T, string> role)
    {
        var rows = Enumerable.Range(0, 6).Select(_ => new List<(T C, double X)>()).ToList();
        foreach (var p in Depth.XiSpots(xi, role)) rows[LineOf.GetValueOrDefault(role(p.C), 3)].Add((p.C, p.X));
        if (rows[2].Count + rows[3].Count <= 3) { rows[3].AddRange(rows[2]); rows[2].Clear(); }
        // a back three (owner 2026-12-14, Hull's 3-4-2-1): its full-backs and wing-backs move up into the
        // midfield row and the wide midfielders up a row, behind the striker
        if (rows[1].Count(p => role(p.C) == "CB") >= 3 && rows[1].Any(p => role(p.C) != "CB"))
        {
            rows[4].AddRange(rows[3].Where(p => role(p.C) is "LM" or "RM"));
            rows[3].RemoveAll(p => role(p.C) is "LM" or "RM");
            rows[3].AddRange(rows[1].Where(p => role(p.C) != "CB"));
            rows[1].RemoveAll(p => role(p.C) != "CB");
        }
        return rows.Where(r => r.Count > 0).Select(r => r.OrderBy(p => p.X).Select(p => p.C).ToList()).ToList();
    }

    // Both pitches of a match share their rows (owner 2026-12-14: each line level with the other
    // side's): as many rows as the side with more lines, 3 to 6. A side's lines fill the rows from
    // the top, its strikers always the bottom row, so keeper, defence, the next line and the
    // strikers are level across the match
    public static int RowsOf(Side s) => s.Started is { } st ? Lines(st).Count : s.Xi is { } x ? Lines(x).Count : 0;
    public static int Rows(MatchXi m) => Math.Clamp(Math.Max(RowsOf(m.Home), RowsOf(m.Away)), 3, 6);
    public static int Slot(int line, int count, int rows) => line == count - 1 ? rows : Math.Min(line + 1, rows);

    // Every player named in the answers' elevens, once each, lowest id first (the same question for the same elevens)
    public static int[] Pids(IEnumerable<Answer?> answers) =>
        answers.SelectMany(a => new[] { a?.Xi, a?.Actual, a?.Prematch }).SelectMany(d => d?.Values ?? Enumerable.Empty<JsonElement[][]>())
            .SelectMany(rows => rows ?? []).Select(r => r[0].GetInt32()).Distinct().Order().ToArray();

    // The round's matches, still to play first, each with its elevens where the answers have them (answers: by match id).
    // players: those in the elevens, as this visitor may see them. Each shows his Ability in the
    // position he is picked in or played, as his own page and a match card have it, for a finished
    // match too (owner 2026-12-14), and none where his page shows none. Never the rank from his last
    // 20 games that the answers carry (owner 2026-12-29: one number per player)
    public static List<MatchXi> Round(List<Match> matches, SiteDoc site, IReadOnlyDictionary<int, Answer?> answers, DateTimeOffset now,
                                      IReadOnlyDictionary<int, Data.Player> players) =>
        matches.Select(m =>
        {
            var a = answers.GetValueOrDefault(m.Id);
            var started = DateTimeOffset.TryParse(m.Kickoff, CultureInfo.InvariantCulture, DateTimeStyles.None, out var k) && k <= now;
            double? Ability(int pid, string? role) => Lineups.RankIn(players.GetValueOrDefault(pid), role);
            Side SideOf(int team)
            {
                var key = team.ToString(CultureInfo.InvariantCulture);
                if (started && a?.Actual?.GetValueOrDefault(key) is { Length: > 0 } sheet)
                {
                    var xiStarted = sheet.Select(Lineups.ReadRow).Select(r => r with { Role = r.Role is { Length: > 0 } role ? role : "CM" })
                        .Select(r => new Lineups.Starter(r.Pid, r.Name, r.Role!, Ability(r.Pid, r.Role))).ToList();
                    if (a.Prematch?.GetValueOrDefault(key) is not { Length: > 0 } pre) return new(team, site.TeamName(team), null, Started: xiStarted);
                    var picked = pre.Select(Lineups.ReadRow).Select(r => r with { Rank = Ability(r.Pid, r.Role) }).ToList();
                    var (marked, hits) = Lineups.MarkPredicted(xiStarted, picked);
                    return new(team, site.TeamName(team), null, Started: marked, Hits: hits);
                }
                var xi = XiOf(a, team);
                return new(team, site.TeamName(team), xi is null ? null : Lineups.WithSlotRank(xi, players, a?.Ability));
            }
            return new MatchXi(m.Id, m.Kickoff, SideOf(m.Home), SideOf(m.Away), started);
        })
        // the matches still to play first (owner 2026-12-14), then those played, each in kick-off order
        .OrderBy(x => x.Started).ToList();
}
