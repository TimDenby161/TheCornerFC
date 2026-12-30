using System.Globalization;
using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// What a player's pages draw (owner's design, 2026-12-29): what he is judged on by where he plays,
// his matches as shirts, his seasons, and where he'd play.
public static class PlayerView
{
    // Judged on his goals, on goals and assists together, or (a defender or a keeper) on keeping them out
    public enum Kind { Goals, Both, Defence }
    static string? Group(string? position) => position is null ? null : Names.GroupOf.GetValueOrDefault(position);
    public static Kind KindOf(string? position) => Group(position) switch { "GK" or "CB" or "FB" or "WB" => Kind.Defence, "DM" or "CM" => Kind.Both, _ => Kind.Goals };
    public static string Place(string? position) => PlayerSummary.Position(position) is var w ? char.ToUpperInvariant(w[0]) + w[1..] : "";

    public static string Count(int n, string one, string? many = null) => $"{Js.Num(n)} {(n == 1 ? one : many ?? one + "s")}";
    // a ball a goal and a boot an assist; more than three are counted
    static string Many(string icon, int n) => n > 3 ? $"{icon}×{n}" : string.Concat(Enumerable.Repeat(icon, n));
    public static string Icons(int goals, int assists) => Many("⚽", goals) + Many("👟", assists);

    // ---- his matches
    // his side let none in, and he was on for most of it
    public static bool Clean(Appearance m) => m.Ga == 0 && m.Minutes >= 60;
    public static bool Good(Appearance m, Kind k) => k switch { Kind.Goals => m.Goals > 0, Kind.Both => m.Goals + m.Assists > 0, _ => Clean(m) };
    // this season's league matches among his latest, first to last (his file holds only the latest)
    public static List<Appearance> Season(List<Appearance> newestFirst, int year, int? apps) =>
        newestFirst.Where(m => string.CompareOrdinal(m.Date, $"{year}-01-01") >= 0).Take(apps ?? 0).Reverse().ToList();
    public static string Title(List<Appearance> l, Kind k)
    {
        int n = l.Count(m => Good(m, k));
        return k switch { Kind.Goals => $"Scored in {n} of {l.Count}", Kind.Both => $"Goal or assist in {n} of {l.Count}", _ => $"{Count(n, "clean sheet")} in {l.Count}" };
    }
    public static string Said(Appearance m, Kind k) => k == Kind.Defence ? $"{Count(m.Ga, "goal")} let in"
        : k == Kind.Goals || m.Assists == 0 ? Count(m.Goals, "goal") : $"{(m.Goals > 0 ? Count(m.Goals, "goal") + ", " : "")}{Count(m.Assists, "assist")}";

    // ---- his seasons, newest first: every club's line in the league added up
    public sealed record Year(int Y, string Label, List<SeasonLine> Clubs, PlayerPage.SeasonSum Sum)
    {
        public int Contributions => (Sum.Goals ?? 0) + (Sum.Assists ?? 0);
    }
    public static List<Year> Years(List<SeasonLine> lines) => lines.GroupBy(l => l.Season).OrderByDescending(g => g.Key).Select(g =>
        new Year(g.Key, ClubPage.SeasonShort(g.Key), g.GroupBy(l => l.Team).Select(c =>
        {
            var s = PlayerPage.Sum(c.ToList())!;
            return c.First() with { Apps = s.Apps ?? 0, Starts = c.Any(l => l.Starts is null) ? null : s.Starts, Minutes = s.Minutes ?? 0, Goals = s.Goals, Assists = s.Assists, Yellow = s.Yellow, Red = s.Red };
        }).OrderByDescending(c => c.Minutes).ToList(), PlayerPage.Sum(g.ToList())!)).ToList();

    // the one large number of a season or a career, and what it is
    public static (int N, string What) Big(PlayerPage.SeasonSum s, Kind k) => k switch
    {
        Kind.Goals => (s.Goals ?? 0, s.Goals == 1 ? "league goal" : "league goals"),
        Kind.Both => ((s.Goals ?? 0) + (s.Assists ?? 0), "goals and assists"),
        _ => (s.Apps ?? 0, s.Apps == 1 ? "league match" : "league matches"),
    };

    // A line's points, oldest first, the last one "Now"; Every: his figure for 90 minutes, only for
    // seasons with enough of them to mean something
    public const int Enough = 450;
    public static List<(string, double)> Line(List<Year> newestFirst, int now, Func<Year, double?> of) =>
        Enumerable.Reverse(newestFirst).Select(y => (Label: y.Y == now ? "Now" : y.Label, V: of(y))).Where(p => p.V is not null).Select(p => (p.Label, p.V!.Value)).ToList();
    public static double? Every(Year y, Kind k) => y.Sum.Minutes is >= Enough and { } m ? 90.0 * (k == Kind.Goals ? y.Sum.Goals ?? 0 : y.Contributions) / m : null;

    // ---- where he'd play: attack at the top. Good: within five of his best
    public sealed record Spot(string Name, int Ability, bool Good);
    static readonly (string Group, string Name)[][] Rows =
    [
        [("ST", "Striker")], [("W", "Winger"), ("AM", "No. 10")], [("CM", "Centre mid"), ("DM", "Holding mid")],
        [("FB", "Full-back"), ("CB", "Centre-back"), ("WB", "Wing-back")],
    ];
    public static List<List<Spot>> Pitch(List<PlayerPage.Chip> chips)
    {
        if (chips.Count < 2) return [];
        var rank = chips.ToDictionary(c => c.Group, c => Js.RoundInt(c.Rank));
        var best = rank.Values.Max();
        return Rows.Select(r => r.Where(x => rank.ContainsKey(x.Group)).Select(x => new Spot(x.Name, rank[x.Group], rank[x.Group] >= best - 5)).ToList()).Where(r => r.Count > 0).ToList();
    }

    // ---- his next match and his place in the fantasy game. The browser asks: fantasy figures are never
    // written into a page. His chance of starting goes to a subscriber, or to anyone when it is the
    // round's free match; how likely he is to score only as his place among everyone in the match.
    public static (string? Price, double? Owned) Fantasy(JsonElement doc, int player)
    {
        var at = doc.GetProperty("fields").EnumerateArray().Select((f, i) => (f.GetString() ?? "", i)).ToDictionary(x => x.Item1, x => x.i);
        double? owned = doc.TryGetProperty("owned", out var o) && o.ValueKind == JsonValueKind.Object && o.TryGetProperty(player.ToString(CultureInfo.InvariantCulture), out var v) && v.ValueKind == JsonValueKind.Number ? v.GetDouble() : null;
        foreach (var p in doc.GetProperty("players").EnumerateArray())
            if (p[at["player"]].ValueKind == JsonValueKind.Number && p[at["player"]].GetInt32() == player)
                return (at.TryGetValue("price", out var i) && p[i].ValueKind == JsonValueKind.Number ? $"£{Js.ToFixed(p[i].GetDouble() / 10, 1)}m" : null, owned);
        return (null, owned);
    }

    public static void Map(WebApplication app)
    {
        app.MapGet("/player/{id:int}/figures", async (int id, HttpContext c, Database db, FantasyPointsCache cache, TimeProvider clock) =>
        {
            var none = Results.Json(new { ok = false }, Database.Json);
            var token = Visitor.Of(c).Token;
            var (stamp, no) = await FantasyDoor.Open(c, db);
            if (no is not null) return none;
            try
            {
                var copy = await cache.For(stamp, () => db.SiteAskText("fantasy_points_doc", new { }, token));
                using var doc = JsonDocument.Parse(copy.Plain);
                if (!doc.RootElement.TryGetProperty("doc", out var d)) return none;
                var all = WhoStarts.Read(d).Rows;
                var his = all.Where(r => r.Pid == id).ToList();
                if (his.Count == 0 || his[0].TeamId is not { } team) return none;
                var (price, owned) = Fantasy(d, id);

                var site = await db.KeptDoc<SiteDoc>("site");
                var answer = await db.AskAs<MatchesAnswer>(token, "site_matches", new { p_team = team });
                var now = clock.GetUtcNow();
                var next = ClubData.Upcoming(ClubData.MatchRows(site, answer)).FirstOrDefault();
                int? start = null, scorer = null;
                if (next is { Status: "NS" } m && m.League == BeatTheModel.League && DateTimeOffset.Parse(m.Kickoff, CultureInfo.InvariantCulture) > now
                    && (answer.Paywall != true || await MatchView.IsFree(db, m, now)))
                {
                    var (starts, scorers) = MatchView.Figures(all, m.Home, m.Away);
                    start = starts.TryGetValue(id, out var s) ? s : null;
                    scorer = scorers.FindIndex(x => x.Id == id) is >= 0 and var i ? i + 1 : null;
                }
                return Results.Json(new
                {
                    ok = true, start, scorer = scorer is { } k ? Markup.Ordinal(k) : null, price,
                    points = his.Any(r => r.Points is not null) ? Js.ToFixed(his.Sum(r => r.Points ?? 0), 1) : null,
                    owned = owned is { } w ? $"{Js.ToFixed(w, w < 10 ? 1 : 0)}%" : null,
                }, Database.Json);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException or KeyNotFoundException or InvalidOperationException) { return none; }
        });
    }
}
